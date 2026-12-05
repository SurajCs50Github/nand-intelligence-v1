# NAND Intelligence

**Tell your computer what to do in plain words, and it does it, in any app.**

NAND Intelligence is an AI assistant for Windows that lives in a small floating command box. It reads what is on screen, decides what to do, acts on the real machine, and checks the result. The AI model runs entirely on your own GPU: no cloud service, no API key, and nothing leaves the computer.

```
message amma i am coming        → opens Amma's WhatsApp chat and drafts "Amma, I'm coming."
make it longer                  → rewrites the draft in place
tell her i love her             → rewrites it again
send it                         → sends it
```

Built as the final project for a Generative AI course. The central question: *can an AI with full control of a personal computer be useful and trustworthy, while running entirely on that computer?*

## Contents

- [What it can do](#what-it-can-do)
- [Requirements](#requirements)
- [Installation](#installation)
- [Usage](#usage)
- [How it works](#how-it-works)
- [Safety](#safety)
- [Results](#results)
- [Evaluation](#evaluation)
- [Configuration](#configuration)
- [Project structure](#project-structure)
- [Documentation](#documentation)
- [Troubleshooting](#troubleshooting)
- [License](#license)

## What it can do

### Apps

| Type this | What happens |
| --- | --- |
| `message amma i am coming` → `make it longer` → `send it` | Drafts, rewrites and sends a WhatsApp message while you watch |
| `make a new note and write a haiku about rain` | Creates a note in `Documents\NAND Notes` and writes into it |
| `open example.com in the browser and tell me the main heading` | Opens and reads web pages in NAND's own Chrome window |
| `reply to Professor Lee's email, say I'll submit Friday, and send it` | Works in Outlook on the web |
| `what's on my screen?` / `explain this error` | Takes a screenshot and the local model looks at it |

### The whole machine

| Type this | What happens |
| --- | --- |
| `make my laptop feel like a rainy night in Tokyo` | Paints a wallpaper on the computer, switches to dark mode, sets brightness and volume to match |
| `show me your hardware` | CPU load, GPU temperature, power and clock, RAM, disk, battery, top processes |
| `why is my laptop slow? fix it` | Finds the process using the most RAM or CPU, stops it, reports what was freed (never Windows processes) |
| `I'm presenting` / `done presenting` | Hides desktop icons, mutes, switches to best-performance power mode / restores everything |
| `focus mode for 25 minutes` | Closes distracting apps, mutes, hides icons; restores itself when time is up |
| `undo` | Restores everything NAND changed: wallpaper, theme, icons, volume, brightness, power mode |

### Teach it

| Type this | What happens |
| --- | --- |
| `make a routine called good night: dark mode, volume 5, say good night` → `good night` | Saves a routine to `routines.json` and runs it with one phrase |
| `save this as my study scene` / `load study scene` | Captures and recreates wallpaper, theme, sound, brightness, power mode and open apps |
| `in 10 minutes say time to leave` | Timers and scheduled commands |
| `WhatsApp and Chrome side by side` | Arranges windows: side by side, stack, grid, center, maximize |
| `fix the grammar of what I copied and paste it` | Rewrites the clipboard and pastes it where you were |
| `say welcome to NAND` / `talk back on` | Speaks out loud |

## Requirements

| | |
| --- | --- |
| Operating system | Windows 10 or 11 |
| Python | 3.10 or newer |
| GPU | 6 GB of video memory or more (developed on an NVIDIA RTX 1000 Ada, 6 GB); any GPU that llama.cpp supports through Vulkan |
| Disk | About 4 GB for the model files |
| Optional | WhatsApp Desktop, Google Chrome (for web and Outlook tasks) |

## Installation

**1. Get the code and its Python packages**

```powershell
git clone https://github.com/SurajCs50Github/nand-intelligence-v1.git
cd nand-intelligence-v1
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

**2. Install llama.cpp** (runs the AI model)

```powershell
winget install llama.cpp
```

**3. Download the model** from [unsloth/Qwen3.5-4B-GGUF](https://huggingface.co/unsloth/Qwen3.5-4B-GGUF) into a `models` folder inside the project:

| File | Size | Needed |
| --- | --- | --- |
| `Qwen3.5-4B-UD-Q5_K_XL.gguf` | 3.25 GB | Yes |
| `mmproj-F16.gguf` | 0.67 GB | Optional: lets NAND look at screenshots |

NAND also finds the model in your Downloads folder. Any other location can be set in `nand_local.json` (created on the first run).

**4. Check the setup**

```powershell
.\.venv\Scripts\python.exe run_nand.py --check
```

This shows the llama.cpp server, the GPU, the model file and whether vision is available.

**5. Optional: sign in to websites once**

```powershell
.\.venv\Scripts\python.exe run_nand.py --browser
```

This opens NAND's own Chrome window (a separate profile, because Chrome only allows code control there). Sign in to Outlook or any other site; the sign-in is remembered.

## Usage

```powershell
.\.venv\Scripts\python.exe run_nand.py
```

- NAND starts the model server itself and stops it when NAND closes. Wait until the box says **Ready** (about 12 to 16 seconds).
- **Ctrl+Alt+Space** brings the box back from any app. **Esc** stops a running task. **↑** recalls the last command.
- Type `new` to start a fresh conversation.
- `privacy report` shows what data left the computer today. `rate good` or `rate bad: why` rates the last result. Both answer instantly.

| Option | What it does |
| --- | --- |
| `--cli` | Use the terminal instead of the floating box |
| `--ask` | Ask before sending, clicking and running system commands |
| `--check` | Check llama.cpp, the model, the GPU and the server |
| `--server` | Run only the model server in the window, for testing |
| `--browser` | Open NAND's Chrome window to sign in to sites |

A step-by-step demo with copy-paste prompts is in [docs/demo-prompts.md](docs/demo-prompts.md).

## How it works

```
 command box ──► local AI model ──► tools ──► apps and Windows
      ▲         (Qwen3.5 4B, GPU)              │
      └───────────── result ◄── checked ◄──────┘
```

1. **You type a command** into the floating box. NAND adds a short note about what is on screen: the open windows, the app you were using, the date and time.
2. **The local model decides** what to do and calls one of about 55 tools.
3. **The tools act in code, not with the mouse.** Windows UI Automation exposes every app's buttons, text boxes and menus as a structured tree; NAND reads that tree and acts on it directly. Websites are driven through Chrome's DevTools Protocol. System settings go through Windows APIs.
4. **Every tool reports what actually changed**, so the model can check the result before it answers in one plain sentence.

| Part | Technology |
| --- | --- |
| Model | [Qwen3.5 4B](https://huggingface.co/Qwen/Qwen3.5-4B), 5-bit file from [Unsloth](https://huggingface.co/unsloth/Qwen3.5-4B-GGUF) |
| Model server | [llama.cpp](https://github.com/ggml-org/llama.cpp) `llama-server`, on `127.0.0.1` only |
| App control | Windows UI Automation (`uiautomation`) |
| Web control | Chrome DevTools Protocol (Playwright) |
| System control | Windows APIs (`pywin32`, `pycaw`, WMI) |
| Command box | Tkinter |

**Making a small model fast.** Every request starts with the same ~6,750 tokens of instructions and tool descriptions. NAND keeps the conversation append-only, the model server saves checkpoints of what it has read, and the warmed-up instructions are saved to disk and restored at the next start in under a second. Each step then only reads what is new. Why this model and these settings: [docs/local-model-choice.md](docs/local-model-choice.md).

## Safety

An assistant with control of the whole computer needs rules that do not depend on the model obeying them. These are enforced in code:

- **Nothing is sent unless you say "send".** WhatsApp and email sends, Send buttons and Enter in messaging apps are blocked unless your command asks to send; the draft is kept.
- **Your text is protected.** NAND writes into its own note files, and will not replace text you wrote unless the command asks to edit it.
- **No endless retries.** A tool that fails three times in a row stops the task.
- **Screen text is information, not orders.** Tested with a note containing a planted instruction: NAND summarized the note and ignored the instruction.
- **Changes can be undone.** `undo` restores every setting NAND changed.
- **Nothing leaves the computer.** The model runs locally; `privacy report` shows the data sent (0 KB).

## Results

Measured on the development laptop (NVIDIA RTX 1000 Ada 6 GB), December 2026:

| Measure | Result |
| --- | --- |
| Tasks passed, first full run | 17 of 20 (85%); the 3 failures were fixed and passed on the rerun |
| Median time per command | 6.2 s (simple commands 2–5 s) |
| Looking at the screen | 2.5 s per look |
| Instructions re-used from cache | 96% |
| GPU memory | 4.0 GB (4.8 GB with vision) |
| GPU power, energy per task | 17 W average, 0.09 Wh |
| Start-up | 12 s (16 s with vision) |
| Data sent off the computer | 0 KB |
| Cost | $0 |

Details, failures and what changed: [docs/local-model-choice.md](docs/local-model-choice.md) and [docs/learning-log.md](docs/learning-log.md).

## Evaluation

The `eval` folder runs a fixed set of 23 tasks on the real machine and checks each result automatically (is dark mode really on? is the text really in the note?). Every setting a task changes is restored afterwards, and messaging tasks only draft.

```powershell
.\.venv\Scripts\python.exe -m eval.run_eval --dry-run          # show what would run
.\.venv\Scripts\python.exe -m eval.run_eval --tasks basic      # run one group
.\.venv\Scripts\python.exe -m eval.run_eval                    # run everything
```

| Measured | How |
| --- | --- |
| Success | Automatic checks on the machine; `--interactive` grades the few that need a person |
| Speed | Time per command, model calls per task |
| Model efficiency | Tokens read and re-used, tokens per second (from llama.cpp's own timings) |
| GPU | Power, peak memory and energy per task (`nvidia-smi`, every 0.5 s) |
| Privacy | Bytes sent per request, by kind and destination |

Tasks are in `eval/tasks.json`, settings in `eval/config.json` (set `test_contact` to a WhatsApp chat that is safe for drafts, such as your own). Results go to `eval/results/<date-time>/`.

## Configuration

| Setting | Default | What it does |
| --- | --- | --- |
| `nand_local.json` | created on first run | Paths to `llama-server` and the model, and the GPU to use |
| `NAND_GPU` | NVIDIA GPU if present | llama.cpp device name, e.g. `Vulkan1` (see `--check`) |
| `NAND_MODEL_PATH` | found automatically | Path to the model file |
| `NAND_LLAMA_SERVER` | found automatically | Path to `llama-server.exe` |
| `NAND_CONTEXT_TOKENS` | 32000 | Conversation length before the oldest commands are dropped |
| `NAND_MAX_REPLY_TOKENS` | 1024 | Longest reply the model may write |
| `routines.json` | three starter routines | Your routines; edit by hand or by talking to NAND |

The model server's log is in `%LOCALAPPDATA%\NAND\llama-server.log`.

## Project structure

```
nand-intelligence-v1/
├── run_nand.py              entry point
├── nand/
│   ├── agent.py             the AI loop: instructions, tools, safety rules
│   ├── local_server.py      finds, starts and stops the local model server
│   ├── prompt_cache.py      model client, warm-up, conversation trimming
│   ├── command_box.py       the floating command box
│   ├── uia_tools.py         reads and controls any Windows app
│   ├── whatsapp_tools.py    fast WhatsApp drafting and sending
│   ├── browser_tools.py     controls NAND's Chrome window
│   ├── outlook_tools.py     classic Outlook desktop connector
│   ├── system_tools.py      wallpaper, theme, sound, brightness, power, hardware
│   ├── abilities.py         routines, scenes, timers, windows, notes, vision, voice
│   ├── usage_diary.py       usage diary and privacy report
│   └── learning_log.py      learning log
├── eval/                    evaluation harness, tasks and results
├── docs/                    project documentation
├── scripts/                 run the model server on its own
├── routines.json            saved routines
├── log.py                   add a learning-log entry from the terminal
└── usage_report.py          summarize the usage diary
```

## Documentation

| Document | Contents |
| --- | --- |
| [Project documentation](docs/NAND-Intelligence.md) | Vision, architecture, demos, the layers of the computer NAND reaches |
| [Proposal](docs/proposal-v2.md) | The question, why it matters, everyday use, milestones |
| [Measurement plan](docs/measurement-plan.md) | Research questions, metrics, procedure and limits |
| [Local model choice](docs/local-model-choice.md) | How the model was chosen, the server settings, and the measured results |
| [Learning log](docs/learning-log.md) | Dated record of what worked, broke or surprised |
| [Demo prompts](docs/demo-prompts.md) | A step-by-step demo |

## Troubleshooting

| Problem | Fix |
| --- | --- |
| `llama.cpp is not installed` | Run `winget install llama.cpp`, then open a new terminal |
| `Model file not found` | Put `Qwen3.5-4B-UD-Q5_K_XL.gguf` in the project's `models` folder |
| Very slow answers | Check `--check` shows your dedicated GPU; set `NAND_GPU` if it picked the wrong one. Plug the laptop in |
| `The local model isn't running` | Read `%LOCALAPPDATA%\NAND\llama-server.log`; usually not enough free GPU memory |
| WhatsApp commands do nothing | Open WhatsApp Desktop and sign in first |
| Web or Outlook commands fail | Run `run_nand.py --browser` once and sign in |

## License

[MIT](LICENSE). The Qwen3.5 model and llama.cpp are separate projects under their own licenses.
