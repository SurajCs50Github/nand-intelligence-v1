# Security

NAND controls a Windows computer on your behalf. It can click, type, send messages and email, change settings, close apps and run PowerShell. This page describes what limits it, what it stores and sends, and how to report a problem.

## Reporting a vulnerability

Report through [GitHub's private vulnerability reporting](https://github.com/SurajCs50Github/nand-intelligence-v1/security/advisories/new). Please don't open a public issue. Useful reports include a way to make NAND:

- send a message or email the user did not ask to send
- act on instructions planted in a web page, email, document or window
- click or type into a window other than the one it meant to
- reveal files, keys or screen contents to a destination the user did not choose

Expect a reply within a week. Only the latest release is supported.

## Threat model

The model is not trusted to follow its instructions. It can misread a command, pick the wrong contact or window, or be steered by text it reads on screen. The rules that matter most are therefore enforced in code, outside the model:

| Risk | Control in code |
| --- | --- |
| Sending something unasked | Send tool calls, clicks on Send buttons and Enter in messaging apps are blocked unless the user's own command asks to send. Drafts are left open for review. |
| Clicking in the wrong app | Before a coordinate click or keystroke, the target window must be in front and must own the pixel under the click point. |
| Overwriting the user's text | NAND writes into its own new notes and refuses to replace text it did not write, unless the command asks to edit it. |
| Runaway loops | A tool that keeps failing ends the task. Esc stops any task. |
| Breaking Windows | `kill_process` refuses core Windows processes. Changed settings are saved first and restored with `undo`. |
| Prompt injection | The model is instructed to treat on-screen and web text as data. This depends on the model and is not a guarantee; the send and click controls above still apply. |

`--ask` mode adds a confirmation before every send, click, keystroke, browser action and shell command.

**Not limited:** `run_powershell` runs any command the model writes, with your user rights, and `run_elevated` does the same as administrator after a UAC prompt you accept. If that is too much for your machine, use `--ask`, or remove those tools from `nand/agent.py`.

## Data

**Local model (default).** Requests go only to `127.0.0.1`. Nothing leaves the computer.

**Cloud or custom endpoint.** Each request sends your command, the conversation so far, a note listing your open windows and the foreground app, and the results of tools (window text, web page snapshots, email subjects and bodies NAND read). With the vision tools on, screenshots are sent too. The provider's data policy applies. `privacy report` lists today's bytes sent, by kind and destination.

**Stored on this computer**, in `%LOCALAPPDATA%\NAND`:

| File | Contents |
| --- | --- |
| `activity.jsonl` | Each command, its timing, the tools used and bytes sent (turn off with `NAND_ACTIVITY_LOG=0`) |
| `undo.json` | Previous values of settings NAND changed |
| `routines.json`, `scenes.json` | What you taught NAND |
| `config.json` | Local model paths and GPU |

NAND's Chrome profile keeps the sign-ins you made with `nand --browser`. NAND never stores API keys; it reads them from environment variables.
