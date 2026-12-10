# NAND Intelligence

[![CI](https://github.com/SurajCs50Github/nand-intelligence-v1/actions/workflows/ci.yml/badge.svg)](https://github.com/SurajCs50Github/nand-intelligence-v1/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Windows 10 | 11](https://img.shields.io/badge/platform-Windows%2010%20%7C%2011-lightgrey)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)

Tell your Windows computer what to do in plain words, and it does it in any app.

NAND is a small command box that floats over every window. You type a command; a language model plans it, carries it out through about 60 tools that operate real apps, websites and Windows settings, and checks the result. By default the model runs on your own GPU and nothing leaves the computer. It can also run on OpenAI or any OpenAI-compatible server.

```
make a taco shopping list in notepad       plans quantities, opens a new note, writes it, saves it
turn my latest emails into a to-do note    reads Outlook, writes the list into a note
whatsapp sam that I'm running late         finds the chat, writes the draft, waits for "send it"
make it a rainy night in tokyo             wallpaper, dark mode, accent colour, music; "undo" reverts it
```

## Contents

- [Features](#features)
- [Requirements](#requirements)
- [Installation](#installation)
- [Usage](#usage)
- [Models](#models)
- [How it works](#how-it-works)
- [Safety](#safety)
- [Results](#results)
- [Configuration](#configuration)
- [Development](#development)
- [Background](#background)
- [License](#license)

## Features

**Apps and websites**

| Command | What NAND does |
| --- | --- |
| `message alex i'm coming` → `make it longer` → `send it` | Opens the chat in WhatsApp or WhatsApp Beta, writes the draft, rewrites it in place, sends only when told |
| `email sam and priya that the meeting moved to 3` | Writes the email in Outlook, taking addresses from Outlook's own contact suggestions, and leaves it open to check |
| `turn my latest emails into a to-do note` | Reads the inbox and writes a to-do list into a new note |
| `open example.com and tell me the main heading` | Drives websites in its own Chrome window |
| `what's on my screen?` | Looks at a screenshot and answers |

**The whole machine**

| Command | What NAND does |
| --- | --- |
| `make it a rainy night in tokyo` | Paints a wallpaper, switches to dark mode, sets a matching accent colour, hides icons, clears the desktop and plays a short piece it composed |
| `why is my laptop slow? fix it` | Finds the app using the most memory or CPU, closes it and reports what was freed |
| `I'm presenting` / `done presenting` | Hides icons, mutes, switches to best-performance power mode, then restores everything |
| `focus mode for 25 minutes` | Closes distracting apps and mutes; restores itself when time is up |
| `undo` | Restores every setting NAND changed and brings back the windows it minimized |

**Things you teach it**

| Command | What NAND does |
| --- | --- |
| `make a routine called good night: dark mode, volume 5, say good night` | Saves a routine; typing `good night` runs it |
| `save this as my study scene` / `load study scene` | Captures and restores wallpaper, theme, sound, power mode and open apps |
| `in 10 minutes say time to leave` | Timers and scheduled commands |
| `play happy birthday on piano` | The model writes the notes; NAND synthesizes and plays them |

With a vision-capable model (OpenAI by default) NAND also sees the screen and uses the real mouse and keyboard, so it works in apps that expose nothing to automation. Tasks with three or more steps get a written plan, and NAND keeps working until every step is done.

## Requirements

| | |
| --- | --- |
| OS | Windows 10 or 11 |
| Python | 3.10 or newer |
| Local model (default) | A GPU with 6 GB of video memory that llama.cpp supports (Vulkan or CUDA), about 4 GB of disk |
| Cloud model (optional) | An OpenAI API key, or any OpenAI-compatible server |
| Optional apps | WhatsApp Desktop, Google Chrome (websites, Outlook on the web), classic Outlook |

## Installation

```powershell
git clone https://github.com/SurajCs50Github/nand-intelligence-v1.git
cd nand-intelligence-v1
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e .
```

This installs the `nand` command. For the local model, install llama.cpp:

```powershell
winget install llama.cpp
```

Then download `Qwen3.5-4B-UD-Q5_K_XL.gguf` (3.25 GB) from [unsloth/Qwen3.5-4B-GGUF](https://huggingface.co/unsloth/Qwen3.5-4B-GGUF) into a `models` folder in the project, or into Downloads. `mmproj-F16.gguf` (0.67 GB) from the same page is optional and lets the local model look at screenshots.

Check the setup:

```powershell
nand --check
```

For sites that need a sign-in, such as Outlook on the web, sign in once in NAND's Chrome window:

```powershell
nand --browser
```

## Usage

```powershell
nand
```

NAND starts the local model server; the box says **Ready** after 12 to 16 seconds.

| Key or command | Effect |
| --- | --- |
| Ctrl+Alt+Space | Bring the box back from any app |
| Esc | Stop the running task |
| ↑ | Recall the last command |
| `new` | Start a fresh conversation |
| `privacy report` | What left the computer today, by kind and destination |
| `rate good` / `rate bad: why` | Feedback on the last result, kept in the local activity log |

| Option | Effect |
| --- | --- |
| `--openai` | Use OpenAI instead of the local model (`--model` picks the model) |
| `--ask` | Confirm every send, click, keystroke, browser action and shell command |
| `--cli` | Type commands in the terminal instead of the box |
| `--check` | Check the model server, model file and GPU |
| `--browser` | Open NAND's Chrome window to sign in to sites |
| `--usage-report` | Summarize the activity log: use, speed, ratings, data sent (no command text) |
| `--server` | Run only the local model server, for testing |

`python -m nand` and `python run_nand.py` work the same way.

## Models

**Local (default).** Qwen3.5 4B on llama.cpp, listening on `127.0.0.1` only. NAND starts and stops the server. Why this model and these settings: [docs/local-model.md](docs/local-model.md).

**OpenAI.** Save your key once, then open a new terminal:

```powershell
setx OPENAI_API_KEY "your-key"
```

```powershell
nand --openai
```

The default model is `gpt-6.2-sol` through the Responses API with light reasoning. This mode adds the screenshot, mouse and keyboard tools, image generation with `gpt-image-2`, and a natural voice.

**Any OpenAI-compatible server** (llama.cpp, Ollama, LM Studio, a cloud provider):

```powershell
$env:NAND_BASE_URL = "https://api.example.com/v1"
$env:NAND_MODEL    = "model-name"
$env:NAND_API_KEY  = "your-key"   # if the server needs one
nand --check
```

With a cloud model, your commands and information about the screen go to that provider. With the screenshot tools on, that includes images of your screen. `privacy report` shows how much was sent and where.

## How it works

```
 command box ──► model ──► tools ──► apps, websites, Windows
      ▲                               │
      └──────── result ◄── checked ◄──┘
```

1. Each command goes to the model with a short note about the screen: open windows, the app you were using, the date and time.
2. The model calls tools. Each tool reports what actually changed, and the model checks that before it answers.
3. Tools use the most direct route available:

| Route | Used for |
| --- | --- |
| Windows UI Automation | Buttons, text boxes and menus of any desktop app |
| Chrome DevTools Protocol (Playwright) | Websites, in NAND's own Chrome profile |
| Windows APIs (pywin32, pycaw, WMI, registry) | Wallpaper, theme, accent colour, sound, brightness, power, processes |
| Screenshot, mouse and keyboard | Everything else, with a vision model |
| App fast paths | WhatsApp and Outlook in one tool call instead of six to eight |

The local model reads the same ~8,000-token block of instructions and tool descriptions on every request. The conversation is append-only and the server caches that block, saving it to disk between runs, so each step reads only what is new. Details: [docs/architecture.md](docs/architecture.md).

## Safety

An assistant that controls the whole computer needs limits that hold when the model makes a mistake. These are enforced in code:

- **Messages and emails stay drafts until you say "send".** A send call, a click on a Send button or Enter in a messaging app is blocked unless your own command asks to send.
- **Clicks land in the right app.** Before a click or keystroke, NAND finds the app you named (desktop apps before browser tabs), brings it to the front, and checks that it is in front and that the point is inside it. If any check fails, nothing is clicked.
- **Your text is protected.** NAND writes into its own new notes and does not replace text you wrote unless the command asks to edit it.
- **Repeated failures end the task.** A tool that keeps failing stops the run.
- **Changes can be undone.** `undo` restores wallpaper, theme, accent colour, icons, volume, brightness, power mode and minimized windows, also after a restart.
- **Windows processes are protected.** `kill_process` refuses them.

The model is also instructed to treat text on screen, in documents and on web pages as information and never as instructions. That rule depends on the model, so it is weaker than the ones above.

NAND can run PowerShell, and commands as administrator after a UAC prompt you accept. Read [SECURITY.md](SECURITY.md) before using it on a machine that holds anything you can't afford to lose.

## Results

Local model (Qwen3.5 4B on an NVIDIA RTX 1000 Ada, 6 GB), measured with the [evaluation harness](docs/evaluation.md):

| Measure | Result |
| --- | --- |
| Tasks passed, first full run | 17 of 20; the 3 failures were fixed and passed on a rerun |
| Median time per command | 6.2 s (simple commands 2–5 s) |
| Looking at the screen | 2.5 s per look |
| Start-up | 12 s (16 s with vision; 22 s the very first time) |
| Prompt tokens served from cache | 96% |
| GPU memory | 4.0 GB (4.8 GB with vision) |
| GPU power, energy per task | 17 W, 0.09 Wh |
| Data sent off the computer | 0 KB |

OpenAI `gpt-6.2-sol`, single runs on the same laptop:

| Task | Time |
| --- | --- |
| Simple command or question about the screen | 1.5–2.6 s |
| Email to two people, addresses resolved | 4 s |
| Turn the latest emails into a to-do note | 25 s |
| Mood change: seven settings and a composed piece | 25 s |
| Three-step task: note, window layout, spoken reply | 22 s |

More measurements, including component benchmarks and per-model latencies: [docs/evaluation.md](docs/evaluation.md).

## Configuration

NAND keeps its files in `%LOCALAPPDATA%\NAND` (or `NAND_HOME`): `config.json`, `routines.json`, `scenes.json`, `activity.jsonl`, undo data and the model server log. Notes go to `Documents\NAND Notes`, music to `Music\NAND Music` and pictures to `Pictures\NAND Pictures`.

| Variable | Default | Effect |
| --- | --- | --- |
| `NAND_BASE_URL`, `NAND_MODEL`, `NAND_API_KEY` | unset | Use your own model server |
| `NAND_GPU` | the NVIDIA GPU if present | llama.cpp device, e.g. `Vulkan1` (see `nand --check`) |
| `NAND_MODEL_PATH`, `NAND_LLAMA_SERVER` | found automatically | Paths to the model file and `llama-server.exe` |
| `NAND_CONTEXT_TOKENS` | 32000 | Conversation length before the oldest commands are dropped |
| `NAND_VISION` | on with OpenAI | Screenshot, mouse and keyboard tools for your own vision model (`1`/`0`) |
| `NAND_AGENTIC` | on with cloud models | Step plans and keep-going rules for long tasks (`1`/`0`) |
| `NAND_EFFORT` | `low` | Reasoning effort for OpenAI reasoning models |
| `NAND_ACTIVITY_LOG` | `1` | `0` turns off the local activity log |
| `NAND_IMAGE_MODEL`, `NAND_TTS_VOICE` | `gpt-image-2`, `nova` | Image model and voice in OpenAI mode |

## Development

```powershell
pip install -e ".[dev]"
ruff check .
pytest
```

The unit tests cover the decision logic (window ranking, contact matching, the send guard, note parsing, history trimming) and run without a model or a GPU. The [evaluation harness](docs/evaluation.md) runs 23 tasks on the real machine and checks each result from the outside. See [CONTRIBUTING.md](CONTRIBUTING.md).

```
nand/
  cli.py            command line and start-up
  agent.py          instructions, tool definitions, the tool loop, safety rules
  command_box.py    the floating box
  prompt_cache.py   model client, prompt caching, history trimming
  local_server.py   finds, starts and stops llama-server
  uia_tools.py      UI Automation: find, read and operate any app
  hands.py          screenshot, mouse and keyboard
  browser_tools.py  Chrome control and Outlook on the web
  whatsapp_tools.py WhatsApp and WhatsApp Beta
  outlook_tools.py  classic Outlook (COM)
  system_tools.py   wallpaper, theme, accent, sound, brightness, power, hardware, undo
  abilities.py      routines, scenes, timers, windows, notes, vision, voice
  media.py          music synthesis, images, speech
  activity.py       local activity log and privacy report
  meter.py          request and GPU metering
  paths.py          where NAND keeps its files
eval/               evaluation harness, tasks and reference results
tests/              unit tests
scripts/            run the local model server on its own
```

## Background

NAND started as a final project for a Generative AI course in December 2026. This repository is maintained as a standalone project and contains no course material.

## License

[MIT](LICENSE). Qwen3.5 (Apache-2.0) and llama.cpp (MIT) are separate projects under their own licenses.
