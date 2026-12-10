# Architecture

## Overview

```
                ┌──────────────┐
  you ────────► │ command box  │  command_box.py (Tk, always on top, Ctrl+Alt+Space)
                └──────┬───────┘
                       │ command
                ┌──────▼───────┐       ┌──────────────────────────┐
                │    Agent     │ ◄───► │ model                    │  prompt_cache.py
                │  agent.py    │       │ llama-server (local)     │  local_server.py
                └──────┬───────┘       │ or any OpenAI-compatible │
                       │ tool calls    └──────────────────────────┘
      ┌────────────┬───┴────────┬─────────────┬──────────────┐
  uia_tools    browser_tools  system_tools   abilities     hands, media
  any app      Chrome, OWA    Windows        routines,     screen, mouse,
  (UIA)        (Playwright)   settings       scenes, notes keyboard, sound
```

## The agent loop

`Agent.run` (in `agent.py`) handles one command:

1. Adds the command and a short **screen note** to the conversation: the foreground app, the open windows, the date and time.
2. Sends the conversation, the fixed instructions and the tool definitions to the model.
3. Runs every tool call the model returns, and adds each result to the conversation.
4. Repeats until the model answers in text, the user presses Esc, or a guard stops the task.

All UI Automation runs on one worker thread (`_ui_thread`) that owns the COM apartment, so the box stays responsive while a task runs.

The conversation is **append-only**: earlier messages are never rewritten, so the model server can reuse its cache of everything before the newest message. When it grows past `NAND_CONTEXT_TOKENS`, whole commands are dropped from the oldest end (`prompt_cache.trim_history`). The cut is always at a user message, so a tool call is never separated from its result.

## Tools

About 60 tools are defined in `agent.py` and dispatched in `_execute`. Which ones the model gets depends on the model:

| Set | When |
| --- | --- |
| Core: apps, windows, settings, routines, notes, browser, WhatsApp, Outlook | always |
| `screenshot`, `mouse`, `type_text`, `send_keys` at coordinates | vision models (`NAND_VISION`, on by default with OpenAI) |
| `update_plan` and the keep-going rules for long tasks | cloud models (`NAND_AGENTIC`) |
| `generate_image`, natural voice | OpenAI |

Every tool returns a short text describing what actually changed, for example "Dark mode on (was light)". The model is told to check that text before answering, so a silent failure becomes a visible one.

### Finding and operating apps (`uia_tools.py`)

`find_window` ranks every top-level window against the name the model gave:

1. Exact title, ignoring unread counts such as "(21)".
2. Process name.
3. Title prefix, then title words.
4. Browser windows rank below desktop apps, so "WhatsApp" finds the app, not a tab whose title mentions WhatsApp.

Windows hidden in the tray are found through `EnumWindows` and restored. `focus_window` brings the window to the front, working around Windows' foreground lock, and checks the result. Before any coordinate click, `hands.py` checks that the target window is in front and that `WindowFromPoint` at the click point belongs to it. If either check fails, nothing is clicked.

Controls are found by name and type, ranked the same way, and operated through their UIA patterns (Invoke, Toggle, Value, SelectionItem, ExpandCollapse), with a real click as the last resort.

### Websites (`browser_tools.py`)

NAND starts Chrome with its own profile and DevTools on port 9222, and connects with Playwright over CDP. The page is described to the model as an accessibility snapshot rather than HTML, which is shorter and lists only what can be clicked or read. Sign-ins made with `nand --browser` persist in that profile.

`outlook_new_email` uses classic Outlook through COM when it is running, and otherwise Outlook on the web (`browser_tools.outlook_email`). On the web it types each name into the To box, waits until the suggestion list has been the same for three polls in a row, and picks the suggestion whose first name matches exactly, before prefix matches. It returns the address it chose, so a wrong pick is visible.

### WhatsApp (`whatsapp_tools.py`)

WhatsApp Desktop and WhatsApp Beta are WebView2 apps, and their UIA trees are partial. `whatsapp_message` switches the chat list to "All", searches, chooses the row whose name matches best (falling back to a real click on contact-only rows), writes the draft into the compose box, and reads it back to confirm. It sends only when `send=true`, and the send guard allows that only when the user's own command asked to send.

### Windows settings (`system_tools.py`)

| Setting | Route |
| --- | --- |
| Wallpaper | `SystemParametersInfo`; pictures generated locally with Pillow, or by an image model in OpenAI mode |
| Light and dark mode | `Personalize` registry values plus a `WM_SETTINGCHANGE` broadcast |
| Accent colour | `DWM` and `Explorer\Accent` registry values, with a shade palette computed from one colour |
| Volume, mute | Core Audio through pycaw |
| Brightness | WMI `WmiMonitorBrightnessMethods` |
| Power mode | `powercfg` overlay schemes |

Before NAND changes a setting, the old value goes into an undo store (`%LOCALAPPDATA%\NAND\undo.json`). The store is written atomically, and binary registry values are saved as hex. `undo` restores every saved value and brings back windows NAND minimized, also after a restart.

## Safety rules in code

The rules below don't depend on the model following its instructions:

| Rule | Where |
| --- | --- |
| A send is blocked unless the user's command asks to send | `_is_send_action` and the send check in `Agent._run_tool` |
| Coordinate clicks only in the intended window | `hands.py` foreground and `WindowFromPoint` checks |
| No overwriting text the user wrote | `Agent._protect_user_text`, and the `new_note` tool |
| A tool that keeps failing ends the task | failure counter in `Agent._loop` |
| Windows processes can't be killed | protected list in `system_tools.kill_process` |
| `--ask` mode confirms sends, clicks, keystrokes, browser actions and shell commands | `RISKY` and `_is_send_action` |

## The local model server (`local_server.py`)

`nand` starts llama.cpp's `llama-server` on `127.0.0.1:8080` and stops it on exit. It finds the server binary (the winget install, `PATH`, or `NAND_LLAMA_SERVER`), the model (`models/`, Downloads, `%LOCALAPPDATA%\NAND\models`, or `NAND_MODEL_PATH`), and the dedicated GPU.

The fixed part of every request (instructions and tool definitions) is about 8,000 tokens. On the first start NAND sends it once and saves the server's state for it to disk (about 330 MB, 0.7 s). Later starts restore that file in under a second instead of reading the prompt again (about 7 s). Optional server flags are used only when the installed build lists them in `--help`, so a llama.cpp update can't stop NAND from starting.

Model choice and every server setting are explained, with measurements, in [local-model.md](local-model.md).

## Files NAND writes

| Location | Contents |
| --- | --- |
| `%LOCALAPPDATA%\NAND` (or `NAND_HOME`) | `config.json`, `routines.json`, `scenes.json`, `activity.jsonl`, `usage-summary.md`, `undo.json`, the server log and saved prompt state |
| `Documents\NAND Notes` | notes NAND writes |
| `Music\NAND Music`, `Pictures\NAND Pictures` | music and pictures NAND makes |
| NAND's Chrome profile | sign-ins made with `nand --browser` |

`activity.jsonl` records each command, its timing, the tools it used, the bytes sent off the computer, and any `rate` feedback. It never leaves the computer; `nand --usage-report` summarizes it without command text. Turn it off with `NAND_ACTIVITY_LOG=0`.
