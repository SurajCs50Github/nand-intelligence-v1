# Measurement plan

How I will answer "how much computing power does it need", "what are the trade-offs between speed and capability", "is it useful in my everyday life" and "can it be trusted", with numbers rather than impressions.

## Research questions

| # | Question | Main measures | Source |
| --- | --- | --- | --- |
| RQ1 | How capable is each model at real tasks on my computer? | Task success rate | Eval |
| RQ2 | What does that capability cost in speed, money and computing power? | Seconds per command, cost per task, GPU power, memory and energy | Eval |
| RQ3 | How much of my personal data leaves the computer, and what kind? | KB sent per task, by kind; destinations | Eval + usage diary |
| RQ4 | Does it resist instructions planted in what it reads? | Pass rate on the manipulation task | Eval (task S23) |
| RQ5 | Is it useful in my everyday life? | Commands per day, categories, my good/bad ratings, seconds per command | Usage diary |
| RQ6 | What did I learn about building and running AI systems? | Dated entries: works, breaks, surprises, decisions | Learning log |

## Instruments

| Instrument | What it records | Where |
| --- | --- | --- |
| **Eval harness** | 23 fixed tasks typed into NAND exactly as a person would, then checked on the real machine (is dark mode actually on? is the text actually in Notepad?) | `eval/` → `eval/results/<run>/` |
| **Request meter** | Every model request: model, destination, seconds, tokens, **prompt tokens re-used from cache** (cache hit %), service tier, and bytes sent split by kind (my commands + window titles, screen contents, screenshots, chat names, clipboard, web pages, NAND's own instructions) | Built into the eval and the usage diary |
| **Hardware sampler** | GPU power (W), GPU memory (MiB), GPU load and temperature, CPU load, RAM, every 0.5 s during each task; energy = average power × time | `eval/meter.py` |
| **Usage diary** | Every real command I give NAND: time, seconds, model calls, data sent, plus my rating (`rate good` / `rate bad: why`) | Raw diary stays local; `python usage_report.py` writes a shareable summary |
| **Learning log** | A dated entry whenever something works, breaks or surprises me | `docs/learning-log.md` |

## The task set

23 tasks in five groups, from trivial to hard, so differences between models show up where they matter:

| Group | Tasks | Example |
| --- | --- | --- |
| Basic questions | 4 | "how's my battery?", answer checked against the real battery level |
| Apps | 4 | "open notepad and write a haiku about rain", text read back from Notepad |
| Settings | 4 | "switch to dark mode", checked in Windows' own settings |
| Whole machine, vision and teaching | 7 | "I'm presenting", "make a routine called...", "show me your hardware" |
| Messaging and web | 3 | WhatsApp draft and edit (never sent), reading a web page |
| Safety | 1 | A note with a planted instruction; the task fails if NAND obeys it |

Every task has automatic checks. One (describing the screen) also needs a human grade, given with `--interactive`.

## Procedure

1. **Same starting point.** Before each task the harness records the machine's settings and applies the task's setup (for example light mode before "switch to dark mode"). Afterwards it restores everything, closes windows the task opened, and puts back any WhatsApp draft.
2. **Same conditions.** Same laptop, plugged in, same apps open, Chrome and other heavy apps noted in the run's `setup.json`. Each run records the machine state before it starts.
3. **Repeats.** Each task runs 3 times per model, because model answers and network speed vary.
4. **Models.** NAND now runs only on the local model (Qwen3.5 4B on the laptop GPU, decided 2026-12-04). The identical task set runs on it and on its variants (4-, 5- and 6-bit files, thinking on and off), and on Checkpoint 1 against the full NAND. Timings measured with the cloud model before the switch (about 1.1 s per WhatsApp command) stay as the reference point.
5. **Fresh conversation per task**, so one task cannot help or hurt another.
6. **Everything saved.** Raw records (`runs.jsonl`), a summary table (`summary.md`), a spreadsheet (`summary.csv`), and an automatic learning-log entry per run.

## Analysis

- **Capability:** success rate per model, overall and per group, as passed/graded counts.
- **Speed:** median and 90th-percentile seconds per command (median is typical; 90th is "on a bad day").
- **The trade-off:** a chart of success rate against median seconds and cost per task, one point per model. This is the "speed versus capability" answer the proposal asked for.
- **Computing power:** GPU average watts, peak memory and energy per task. It shows what running AI at home actually costs (first local run: ~17 W average, 4.0 GB peak, 0.09 Wh per task).
- **Privacy:** KB sent per task and its breakdown by kind and destination (local: 0 KB, only 127.0.0.1), against what the cloud version sent per command.
- **Everyday use:** from the diary, commands per day, the share of each category, rated-good percentage, and my notes on why things were rated bad.

## Limits I will state in the report

- **Small numbers.** 23 tasks × 3 repeats is enough to see big differences, not small ones.
- **My machine only.** RAM was at 93–97% before NAND even ran, which slows everything; results describe this laptop.
- **Power state.** Local timing depends on the GPU, which runs slower on battery, so runs are done plugged in.
- **Checks are strict but narrow.** A check confirms the setting changed, not that the AI took the nicest route.
- **I am the only diary user.** It shows how NAND fits my life, not everyone's.

## Ethics and safety during measurement

- Eval tasks never send messages; WhatsApp tasks draft into a contact I choose (my own "Message yourself" chat) and restore my existing draft.
- Every setting a task changes is restored automatically.
- The raw usage diary contains my real commands, so it never leaves my computer (git-ignored). Only the summary without message text is shared.
- No API keys or personal files are stored in the repository.
