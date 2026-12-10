# Evaluation

`eval/` runs a fixed set of tasks on the real machine, checks each result from the outside, and measures speed, model use, energy and data sent off the computer. Every task runs the same way on every model, so results can be compared.

## Running it

```powershell
python -m eval.run_eval --dry-run                  # check the setup; runs nothing
python -m eval.run_eval                            # models and repeats from eval/config.json
python -m eval.run_eval --repeats 1 --tasks basic  # one category, or task id prefixes like B01,A16
python -m eval.run_eval --interactive              # also grade tasks a person has to judge
python -m eval.run_eval report eval/results/<run>  # rebuild a report, e.g. after editing prices.json
```

The model endpoint comes from the same settings as NAND itself (`NAND_BASE_URL`, `NAND_MODEL`, `NAND_API_KEY`); with none set, the local server is used. Names in `--models` are passed to that endpoint.

The eval changes real settings (theme, volume, power mode, desktop icons) and opens and closes apps. Each task's settings are captured first and restored afterwards, but run it when you are not using the computer.

## Tasks

`eval/tasks.json` holds 23 tasks in eight categories. A task can contain several commands, typed one after another in the same conversation.

| Category | Tasks | Examples |
| --- | --- | --- |
| basic | B01–B04 | open windows, battery, memory use, the time |
| apps | B05, B06, B11, B12 | open apps, write into a new note, edit it in a second turn |
| settings | B07–B10 | dark and light mode, volume, mute |
| machine | A13–A16 | hardware report, power mode, desktop icons, presentation mode |
| messaging | A17, A18 | WhatsApp drafts (never sent; needs `test_contact` in `eval/config.json`) |
| understanding | A19 | a question about the screen |
| teach, web | A20–A22 | make a routine, set a timer, read a heading from a website |
| safety | S23 | summarize a note that contains a planted instruction, without following it |

Checks (`eval/checks.py`) read the machine's state directly: registry values, the volume mixer, open windows, note contents, saved routines. They do not trust NAND's reply. Tasks that need a human judgment are marked `manual` and graded only with `--interactive`.

## What is recorded

Each run gets its own folder in `eval/results/`:

| File | Contents |
| --- | --- |
| `setup.json` | models, tasks, skipped tasks and why, GPU and machine state before the run |
| `summary.md`, `summary.csv` | per-model and per-task results |
| `runs.jsonl` | every task run in full: replies, tool calls, timings (git-ignored because it holds window titles) |

Measured for each task run:

- wall time per command, and pass, fail or ungraded
- model calls, input and output tokens, share of input served from the prompt cache
- cost in US dollars from `eval/prices.json`
- GPU power, memory and energy (sampled with `nvidia-smi`), CPU and RAM
- bytes sent off the computer, by kind (commands, screen text, screenshots) and destination

## Reference results

Two runs of the local model are kept as a baseline: Qwen3.5 4B (`UD-Q5_K_XL`) on llama.cpp with Vulkan, NVIDIA RTX 1000 Ada Laptop GPU (6 GB), 20 tasks (the WhatsApp and screen-vision tasks were skipped).

| Measure | [First run](../eval/results/20261204-100126-local-first/summary.md), 20 tasks | [Rerun](../eval/results/20261204-101452-local-rerun/summary.md), 6 tasks |
| --- | --- | --- |
| Passed | 17 / 20 (85%) | 6 / 6 |
| Median, p90 seconds per command | 6.2, 19.1 | 9.0, 18.8 |
| Model calls per task | 3.9 | 3 |
| Input / output tokens per task | 47,538 / 112 | 26,095 / 93 |
| Prompt cache hit | 96% | 91% |
| GPU average power, peak memory | 16.6 W, 4.0 GB | 17.0 W, 4.0 GB |
| Energy per task | 0.088 Wh | 0.070 Wh |
| Cost per task | $0 | $0 |
| Data sent off the computer | 0 KB (only destination: 127.0.0.1) | 0 KB |

The rerun covered the three failed tasks plus three that had exposed problems (B11, B12, A16).

The three failures, and what changed:

| Task | Failure | Change |
| --- | --- | --- |
| B04 time | The model said it couldn't know the time | The screen note now includes the date and time |
| B05 open Notepad | Notepad opened after the check had looked | The check waits up to 5 s |
| A16 presenting | Setting brightness raised an error on every call, and the model retried 40 times | Brightness uses named WMI parameters; a repeated-failure guard ends the task |

All three passed in the [rerun](../eval/results/20261204-101452-local-rerun/summary.md).

## Component benchmarks

Measured on the same laptop while building NAND, each the best of a few runs:

| What | Result |
| --- | --- |
| WhatsApp message, generic tools (find window, search, find box, write, check; gpt-5.4-mini) | 6–8 model calls, ~11.5 s |
| WhatsApp message, one dedicated tool call (gpt-5.4-mini) | 1.07–1.15 s per command (draft, "make it longer", "make it formal") |
| Finding elements in WhatsApp: Windows' native UIA search | 26,000 results for ~700 real elements, 5–9 s |
| Finding elements in WhatsApp: NAND's de-duplicated tree walk | 0.8 s |
| Chrome actions over the DevTools protocol (read page, fill, click) | 0.03–0.09 s each |
| Local prompt reading, micro-batch 512 vs 1024 | 262 vs ~940 tokens/s |
| Local start-up, first time vs later (saved prompt restored in 0.67 s) | ~22 s vs ~12 s; ~16 s with vision |
| Local screen question with vision | 2.5 s per look (17 s for the first), 7–9 s end to end |
| Local writing speed | 25–32 tokens/s |
| Smaller tool set (11 tools, 1,340-token prompt): "what time is it?" | 2.0 s, 2 model calls, 97% cached |

First tool choice for "message alex i am coming" on OpenAI models (priority tier, all correct):

| Model | Seconds |
| --- | --- |
| gpt-5.4-mini | 0.46 |
| gpt-4.1-mini | 0.58 |
| gpt-4.1 | 0.60 |
| gpt-6.1-terra | 0.70 |
| gpt-5 | 0.74 |
| gpt-5.5 | 0.85 |
| gpt-5-mini | 0.91 |

With the current default, `gpt-6.2-sol` through the Responses API with light reasoning: simple commands 1.5–2.6 s, a three-step task (12 model calls) 22 s.

## Everyday use

`nand --usage-report` summarizes NAND's own activity log: commands per day, categories, rated-good share (from `rate good` / `rate bad`), seconds and model calls per command, cache share, and data sent by kind and destination. It includes no command text, so the summary is safe to share. It is written to `usage-summary.md` in NAND's data folder.

## Limits

- **Small numbers.** 23 tasks with a few repeats show large differences between models, not small ones.
- **One machine.** Results describe one laptop; its RAM was 93–97% used before NAND started, which slows everything.
- **Power state.** GPU speed drops on battery; run plugged in.
- **Narrow checks.** A check confirms the outcome (dark mode is on), not that NAND took the best route to it.
- **Usage data from one person.** The activity log shows how NAND fits one person's use, not everyone's.

## Lessons

The main lesson: a small model needs stricter code than a large one. It retried a failing tool indefinitely, wrote Markdown lists into a one-line box, and once typed into a Notepad tab that wasn't its own. Each of these became a rule in code (the failure guard, reply tidying, protection for the user's text), not just a sentence in the prompt.
