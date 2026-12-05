# NAND Intelligence: learning log

A dated entry each time something works, breaks or surprises me, plus decisions and measurements.
This log is the raw material for the final report.

| Kind | Use it when |
| --- | --- |
| works | Something worked, especially the first time |
| breaks | Something failed; what broke and what fixed it |
| surprise | Reality differed from what I expected |
| decision | I chose one approach over another, and why |
| measurement | A number from a benchmark or eval run |
| idea | Something to try later |

Add an entry: `python log.py <kind> "title" "details"`, or type `log <kind>: title` in the NAND command box.

## 2026-11-29 · decision · Control apps in code, not by reading pixels

The first prototype read the screen with OCR and typed with simulated keys. v1 instead reads each app's accessibility tree (UI Automation) and acts on elements directly: SetValue to write text, Invoke to press a button. It is faster, does not depend on screen layout, and the result can be read back to verify.

## 2026-11-29 · works · Wrote text and pressed Send in a test app with no mouse

On a test window, ValuePattern.SetValue wrote text (including emoji and Telugu), a second command rewrote it in place, and InvokePattern pressed Send. Nothing moved on screen except the result.

## 2026-11-29 · surprise · WhatsApp Desktop is a web app inside

About 97% of WhatsApp's 1,400 interface elements come from Chromium (WebView2). Setting text through UI Automation made it appear in the box, but WhatsApp's own code never noticed: the Send button stayed off. Focus + select all + paste is treated as real input, and the Send button switching on became my proof that the app registered it.

## 2026-11-29 · decision · Use OpenAI's API for the first build; local model is the last step

Getting the full loop working (command box, agent, tools) comes first. The cloud model is the baseline; a local model will be swapped in at the end and measured against it with the same tasks.

## 2026-11-29 · measurement · Model speed on the first step of "message amma i am coming"

Time for the model to choose the right tool call, priority tier, best of 2: gpt-5.4-mini 0.46 s, gpt-4.1-mini 0.58 s, gpt-4.1 0.60 s, gpt-6.1-terra 0.70 s, gpt-5 0.74 s, gpt-5-mini 0.91 s, gpt-5.5 0.85 s. All seven made the correct call; gpt-6.2-sol rejected the request format. The smallest recent model was the fastest, with no loss on this task.

## 2026-11-29 · measurement · One tool call instead of eight: about 1.1 s per WhatsApp command

The generic route (list windows, search, find the box, write, verify...) needed 6–8 model calls and took about 11.5 s. A dedicated WhatsApp action that does the whole job in one call, returning its result straight to the box, took 1.07–1.15 s per command for draft, "make it longer" and "make it formal".

## 2026-11-29 · surprise · Chrome reports each element dozens of times

Windows' built-in search over WhatsApp's tree returned 26,000 elements for about 700 real ones and took 5–9 s. Walking the tree myself and skipping duplicates took 0.8 s. The "faster" native API was ten times slower on Chromium apps.

## 2026-11-29 · breaks · The paste landed in the wrong window

Windows refused to bring WhatsApp to the front (focus-stealing protection), so Ctrl+A and Ctrl+V went to whatever window was active. Worse, my check only asked "is the box non-empty?", and an old draft made it pass. Fix: force the window to the front, confirm the focused element belongs to the target app, refuse to type otherwise, and check the box holds exactly my text.

## 2026-11-29 · breaks · The second command was ten times slower than the first

Each command ran on a new thread that started and stopped Windows' automation connection, which invalidated the elements NAND had remembered. Running all app control on one long-lived thread fixed it: every command now takes about the same time.

## 2026-11-29 · measurement · Chrome through its DevTools protocol: 0.03–0.09 s per action

Reading a page took 0.04 s, filling a text box 0.04 s, pressing Send 0.03 s. Talking to the browser engine directly is roughly ten times faster than going through the accessibility tree.

## 2026-11-29 · surprise · The laptop was already near its limits

Hardware X-ray: RAM 93–97% used, with Chrome alone using 17 GB. NVIDIA GPU idle at about 3.3 W and 50 °C. Useful baseline for the local-model step, which will compete with Chrome for memory.

## 2026-11-29 · breaks · Closing NAND mid-demo left the desktop changed

Presentation mode hid the icons, muted the sound and switched power mode; closing NAND lost its memory of what to undo. Fix: the undo list is saved to disk, so "undo" works after a restart.

## 2026-12-01 · decision · Measure methodically, as the instructors asked

Proposal feedback asked how I will measure computing power and the speed/capability trade-off, and how I will capture learning. Added an eval harness (about 20 fixed tasks, automatic pass/fail checks, speed, GPU power and memory, cost, and data sent off the computer) and this learning log.

## 2026-12-02 00:04 · decision · Reframed the project: can an AI with master access be useful and trusted?

Answered the proposal feedback point by point (docs/proposal-v2.md): a measurement plan with six research questions, a report template, concrete everyday scenarios, a testable argument for local AI (small models good enough, data that never leaves can't leak, no cost per action), and a societal lens: privacy and manipulation risk of agents with master access, plus accessibility. Added a usage diary with ratings and a privacy report, and a safety eval task with a planted instruction.

## 2026-12-04 08:51 · decision · Local model pick: Qwen3.5 4B (thinking off, prompt caching, fewer tools)

Measured: 6 GB GPU at 192 GB/s, PCIe Gen4 x8, RAM 1.2 GB free, NAND sends ~6,750 prompt tokens per request (Checkpoint 1: ~1,150). Qwen3.5 4B fits with room to spare (~4.3 GB incl. working memory, thanks to only 8 of 32 layers keeping a growing KV cache), tops an independent 13-model tool-calling test (97.5%, best multi-tool), and matches its 9B sibling on multi-turn agent tasks (TAU2 79.9 vs 79.1). Surprise: the bottleneck is reading the long prompt, not writing answers, so prompt caching matters more than raw speed. Runner-up for speed: LFM2.5-8B-A1B; challenger: Nemotron 3.5 Bolt E4B. Full reasoning: docs/local-model-choice.md.

## 2026-12-04 08:54 · surprise · Full NAND on a local model: memory is fine, caching and tool count are the real risks

Stress case with all 55 tools and the ~6,750-token prompt: Qwen3.5 4B still fits (about 5.2 GB at a 32k-token cap) because its working memory is 32 KB/token vs ~144 KB for a standard 8B, which could not hold a 32k conversation in 6 GB at all. But re-reading the prompt costs 3.4-6.8 s if prompt caching breaks, and caching on Qwen3.5 hybrid models has open llama.cpp bugs; NAND's append-only messages help. Accuracy likely drops below the 97.5% headline (that test used 8 tools; NAND has clusters of 4-7 look-alike tools). Plan: 4-bit not 6-bit, required caching, warm the prompt at startup, cap context, enforce the send rule in code, and compare Checkpoint 1 vs full NAND on the same local model.

## 2026-12-04 09:08 · works · NAND is now built to re-use its prompt (cache/checkpoint friendly) and enforces sending in code

Turned the stress-case conclusions into code (nand/prompt_cache.py, agent.py): append-only conversation, startup warm-up of the fixed ~6,750-token block, stable cache key, 32k-token cap at command boundaries, thinking off for local models, and a send rule checked in code (WhatsApp/Outlook sends, Send buttons, Ctrl+Enter, Enter in messaging apps). Meter now records prompt tokens re-used. Self-tests with a fake model: 4 requests each an exact extension of the last; trim 62,250 -> 20,752 tokens with tool pairs intact; fake llama.cpp reply read as 99.4% re-used, 0 bytes off the computer. scripts/start_local_model.ps1 adds llama.cpp context checkpoints. Surprise: Windows PowerShell 5.1 strips the quotes inside JSON arguments passed to programs, so the launcher escapes them.

## 2026-12-04 09:18 · decision · Qwen3.5 4B vs Gemma 4 E4B: Qwen stays, decided by the 6 GB GPU

Gemma 4 E4B is the stronger package (thinking off by default, trained for 4-bit, audio input, 90-92% on 840 BFCL v3 problems at temperature 0) but is 8B in total with per-layer embeddings: 4.6-5.4 GB files and 6,430 MiB measured while serving, so it does not fit NAND's long prompt in ~5.6 GB without moving its embedding tables to RAM, which is nearly full. Qwen3.5 4B fits (~4.3-5.2 GB) and has much stronger multi-turn agent evidence (TAU2 79.9 vs tau2 42.2). Gemma stays in the eval as the challenger at temperature 0, thinking off, Q4_0, 16k context. Lesson: on a small GPU, the model that fits beats the model that scores better on paper. EmbeddingGemma (~300M, search only) could do tool routing instead.

## 2026-12-04 09:28 · surprise · Qwen3.5 4B is 9.34 GB on Hugging Face, but the file NAND runs is 2.74 GB

The official download is the original 16-bit weights (5.33 + 3.99 GB), used for retraining. Runnable GGUF copies: 4-bit Q4_K_M 2.74 GB, 5-bit 3.14 GB, 6-bit 3.53 GB, 8-bit 4.48 GB, plus an optional 0.67 GB vision add-on. Correction to my own analysis: the 3.4 GB I had been using (from the 13-model test) was 4-bit PLUS the vision add-on. With the real 2.74 GB, NAND fits in about 4.0 GB at 16k and 4.5 GB at 32k, the speed ceiling rises to about 70 tokens/s (45-50 expected), and the 6-bit version now fits even with full NAND's 32k conversations. Lesson: check the actual file list before reasoning from a size quoted in someone else's test.

## 2026-12-04 09:31 · decision · Exact local model file: Qwen3.5-4B-UD-Q5_K_XL.gguf (3.25 GB)

Decoded the GGUF names (Q = bits, _K = block-wise k-quant, _S/_M/_XL = how many sensitive weights get extra bits, UD = Unsloth Dynamic per-layer bit choices, IQ = codebook quants for below 4 bits, mmproj = vision add-on). Real bits are higher than the names because the 248k-word vocabulary stays precise (Q4_K_M = 5.2 bits). Unsloth's KL-divergence data on a larger Qwen3.5 shows the quality curve bending at 5-bit: UD-Q4_K_XL 0.0137 avg / 0.410 worst-case vs UD-Q5_K_XL 0.0069 / 0.236, and 6-bit only ~6% better. Worst-case errors matter most for exact tool-call JSON. UD-Q5_K_XL fits full NAND at 32k (~4.6 GB), writes faster than 6-bit (~59 tok/s ceiling) and leaves room for the vision add-on. Max-quality mode: UD-Q6_K_XL with a 16k cap. Caveat: no 4B-specific measurements exist; the eval compares Q4/Q5/Q6 directly.

## 2026-12-04 10:08 · measurement · Eval run 20261204-100126-local-first: 20 tasks × 1 models × 1 repeats

Results: eval/results/20261204-100126-local-first/summary.md

| local | 17/20 (85%) | 6.21 | 19.11 | 3.9 | 47538 / 112 | 96% | 0.00000 | 16.588 | 4041.0 | 0.0881 | 0.0 |

## 2026-12-04 10:16 · measurement · Eval run 20261204-101452-local-rerun: 6 tasks × 1 models × 1 repeats

Results: eval/results/20261204-101452-local-rerun/summary.md

| local | 6/6 (100%) | 9.01 | 18.75 | 3 | 26095 / 93 | 91% | 0.00000 | 16.9667 | 3991.0 | 0.0702 | 0.0 |

## 2026-12-04 10:19 · decision · NAND is now local-only: Qwen3.5 4B in llama.cpp on the laptop GPU

Removed the OpenAI connection entirely. nand/local_server.py finds llama.cpp (winget Vulkan build), the model file and the NVIDIA GPU, starts llama-server when NAND opens and stops it when NAND closes. The agent loop is the same code because llama-server speaks the OpenAI API. Wallpapers are now painted on the computer (procedural art) and 'what is on my screen' reads the window's text unless the optional vision add-on is present. 0 bytes leave the computer, cost 0.

## 2026-12-04 10:19 · surprise · Three server settings mattered more than the model

1) Batch size 1024 instead of 512 read the prompt ~3.5x faster on Vulkan (940 vs 262 tokens/s). 2) The default checkpoint spacing (8,192 tokens) is longer than NAND's whole prompt, so nothing was ever re-used until I set it to 256. 3) Saving the warmed-up prompt to disk and restoring it at start takes 0.67 s instead of re-reading 6,750 tokens, so later start-ups take ~12 s instead of ~22 s. Writing speed is ~25-30 tokens/s, below my 45-50 prediction.

## 2026-12-04 10:19 · breaks · The local model typed into one of my own Notepad tabs

In the first local eval, 'open notepad and write a haiku' landed in a restored Notepad tab of mine (Windows 11 Notepad reopens old tabs) and the next task replaced its text. The file on disk was untouched; only unsaved tab state changed. Fixes in code: a new_note tool that creates NAND's own file in Documents/NAND Notes, a guard that refuses to replace text in any editor that is not a NAND note unless the command says to edit it, ghost typing only into the app I was using, and eval writing tasks now use NAND notes. Lesson: an agent with master access needs its own workspace.

## 2026-12-04 10:19 · breaks · Brightness error made the small model loop 40 times

'I'm presenting' failed because WmiSetBrightness was called with its two arguments in the wrong order (Windows expects Brightness, Timeout), raising 'Invalid parameter'. Qwen 4B retried it 40 times instead of stopping. Fixed the call (named WMI parameters) and added a loop guard: the same tool failing 3 times in a row stops the task. Each presentation step now fails on its own without stopping the rest.

## 2026-12-04 10:19 · works · Local rerun of the failed tasks: 6/6

After the fixes (time in the screen note, window check waits 5 s, brightness, loop guard, notes in NAND's own files) the rerun of B04, B05, B11, B12, A16, A22 passed 6/6: 91% prompt re-use, 4.0 GB GPU memory, 0.07 Wh per task, 0 KB sent. Brightness ended exactly where it was.

## 2026-12-04 10:24 · works · Checkpoint 1 is local-only too, and the smaller prompt is faster

Ported the local brain to Checkpoint 1 (same server and cache code; Notepad opens a fresh NAND note; loop guard and text protection). Its fixed prompt is 1,340 tokens vs ~6,750 for the full NAND. First test: start-up 16 s including the one-time prompt read, 'what time is it?' 2.0 s (2 model calls, 97% re-used), 'what windows are open?' 4.1 s, 'open notepad and write a haiku about rain' 11.9 s (4 calls, written into nand-note-..., not my tabs). Generation 25-32 tokens/s, 0 bytes off the computer. First hint for the key experiment: fewer tools means less to read per step.

## 2026-12-04 10:30 · works · Local vision works: NAND looks at the screen on the GPU

Downloaded the vision add-on (mmproj-F16.gguf, 672,423,616 bytes, SHA-256 matches Hugging Face). The server loads it automatically: start-up ~16 s instead of ~12 s, GPU memory 4.8 GB instead of 4.0. A look takes 2.5 s (17 s for the first one after start). Surprise: the small model answered 'what's on my screen?' from window titles without looking, so NAND now takes the look itself in code for screen questions and hands the model what it saw (7-9 s end to end). The look replaces the server's cached prompt, but the RAM cache restores it: the next step still re-used 6,999 tokens. Limit: asked to 'explain this error' with no error on screen, it described a made-up error.
