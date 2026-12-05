# Choosing the local model for NAND

*Written 2026-12-04. Reasoning before measurement: every number marked "estimate" is a prediction the eval harness will check when the local model is plugged in.*

## The answer

**Qwen3.5 4B, run on the laptop's GPU with thinking mode off; the exact file is `Qwen3.5-4B-UD-Q5_K_XL.gguf` (3.25 GB, [details below](#the-exact-file-qwen35-4b-ud-q5_k_xlgguf)).** It is the best fit for this laptop, and the earlier suggestion was right. But three conditions decide whether it works well in NAND:

1. **Thinking mode off.** It is on by default and adds hundreds of tokens of reasoning before every tool call.
2. **Reuse the fixed part of the prompt between requests** (prompt caching). Otherwise every command first re-reads about 6,750 tokens of instructions.
3. **Give it fewer tools at once.** Small models are tested on around 8 tools; full NAND offers 55.

The runner-up for raw speed is **LFM2.5-8B-A1B**, and the challenger to test against is **Nemotron 3.5 Bolt E4B**.

**With the full NAND (all 55 tools, about 6,750 tokens every request), the pick stays the same and gets stronger:** its small working memory matters even more with a long prompt, while conventional models stop fitting. But expectations drop: generic multi-step tasks get slower, and accuracy will likely fall below the headline 97.5%. Prompt caching goes from "nice" to essential. See [the stress case](#stress-case-the-full-6750-token-nand).

## Step 1: what this laptop can actually do (measured)

| Part | Measured | Why it matters |
| --- | --- | --- |
| GPU | NVIDIA RTX 1000 Ada, **6 GB** video memory (6,141 MiB), all free when idle because the screen runs on the Intel graphics | The whole model plus its working memory must fit in about **5.6 GB** (some is reserved by the driver) |
| GPU memory speed | 16 Gbps on a 96-bit bus = **192 GB/s** ([Notebookcheck](https://www.notebookcheck.net/Nvidia-RTX-1000-Ada-Generation-Laptop-GPU-Benchmarks-and-Specs.808670.0.html)) | Sets the speed limit: to write each word, the GPU reads the whole model once |
| Link between GPU and system memory | PCIe Gen 4 ×8 (about 16 GB/s) | Twelve times slower than the GPU's own memory, so a model that spills out of video memory gets very slow |
| System RAM | 32 GB DDR5-5600, but **1.2 GB free** when measured (Chrome alone used about 17 GB in an earlier check) | Running a bigger model partly on the CPU is not realistic as the laptop is used today |
| NPU | Intel AI Boost, present | Too slow and too weakly supported for an agent that calls tools; maybe later for tiny always-on tasks |
| Disk | 43 GB free | Room for a few model files of 3–6 GB each |

## Step 2: what NAND asks of a model (measured)

| | Full NAND | Checkpoint 1 |
| --- | --- | --- |
| Tools offered on every request | 55 | 11 |
| Fixed instructions + tool descriptions | **about 6,750 tokens** | about 1,150 tokens |
| Typical answer per step | One tool call, 30–80 tokens | Same |

So NAND's workload is **long input, short output, many times per command**. That shapes everything below. A model that writes essays fast but reads slowly would feel sluggish in NAND.

## Step 3: the three hard limits

### Limit 1: it must fit in about 5.6 GB

Memory needed = model weights + the model's working memory for the conversation (the "KV cache") + a few hundred MB of overhead.

The working memory is where model design matters. Qwen3.5 uses full attention in only 8 of its 32 layers; the other 24 keep a small fixed-size state. From the dimensions on its model card, that works out to about **32 KB per token**, so a 16,000-token conversation needs about **0.5 GB**. A conventional 8B model with full attention in all 36 layers needs roughly 4–5 times as much, about 2.3 GB for the same conversation, which no longer fits beside its weights.

| Model (about 4-bit) | Weights | Working memory at 16k tokens | Total with overhead | Fits in ~5.6 GB? |
| --- | --- | --- | --- | --- |
| Qwen3.5 4B | 2.74 GB (Q4_K_M, text only) | ~0.5 GB | **~4.0 GB** | Yes, with room to spare |
| Qwen3.5 9B | 5.7 GB ([IQ4_NL file](https://huggingface.co/bartowski/Qwen_Qwen3.5-9B-GGUF)) | ~0.5 GB | ~6.5 GB | **No** (only at 2–3 bits, which hurts accuracy) |
| Qwen3 8B (older) | ~5.0 GB | ~2.3 GB | ~7.6 GB | No |
| LFM2.5-8B-A1B | 4.6–5.4 GB | small | ~5–6 GB | Barely |
| Nemotron 3.5 Bolt E4B | ~4 GB target | small | ~4.5 GB | Yes |
| GPT-OSS 20B | ~12 GB | – | – | No (would need system RAM, which is full) |

*Working-memory figures are calculated from published model dimensions; they are estimates until measured.*

**Correction (2026-12-04): the real file sizes.** Qwen's official download is **9.34 GB**, but those are the original weights at 16 bits per number, used for retraining, not for running. Runnable copies store about 4–6 bits per number ([file list](https://huggingface.co/unsloth/Qwen3.5-4B-GGUF/tree/main)):

| Version | File | Fits 6 GB with a 32k conversation? |
| --- | --- | --- |
| Original 16-bit weights | 9.34 GB | No |
| 8-bit (Q8_0) | 4.48 GB | Only with ~16k context |
| **6-bit (Q6_K)** | **3.53 GB** | **Yes** (~4.8–5.3 GB in total) |
| 5-bit (Q5_K_M) | 3.14 GB | Yes |
| **4-bit (Q4_K_M)** | **2.74 GB** | **Yes** (~4.5 GB in total) |
| Vision add-on (only to read images) | +0.67 GB | Optional |

Earlier versions of this document used 3.4 GB for the 4-bit model. That figure, from the 13-model test, turns out to be the 4-bit model **plus** the vision add-on, which NAND's text commands don't need. Every estimate below uses the corrected 2.74 GB.

### Limit 2: it must be fast enough to feel instant

**Writing speed (decode).** To write each token, the GPU reads the whole model once, so the ceiling is roughly memory speed ÷ model size. For the 2.74 GB 4-bit model that is 192 ÷ 2.74 ≈ **70 tokens per second**. Real software reaches about 60–75% of that, so expect **about 45–50 tokens/s** (estimate); the 6-bit version (3.53 GB) about 35–40. A 40-token tool call then takes **under 1 second**.

**Reading speed (prefill), the real bottleneck.** Before answering, the model must read NAND's 6,750 tokens of instructions. GPUs read much faster than they write: probably 1,000–2,000 tokens/s for a 4B model on this GPU (estimate). Even so, that is **3–7 seconds per request** if the whole prompt is re-read every time.

The fix is **prompt caching**: the instructions and tool list are identical on every request, so the runtime keeps the processed version and only reads the new part (the command, about 100–500 tokens, under 0.5 s). With caching, a WhatsApp command should take about **1.5–2.5 seconds locally** (estimate), against 1.1 seconds measured on the cloud model. Without caching it would be 5–8 seconds.

**Thinking mode.** Qwen3.5 thinks by default ([model card](https://huggingface.co/Qwen/Qwen3.5-4B)). At 35 tokens/s, 300 tokens of thinking adds about 9 seconds. One Gemma 4 tester saw the same effect: **10 seconds per tool call with thinking, 1.2 seconds without**, and 9/10 correct instead of 10/10 ([note.com](https://note.com/hacklog_stealth/n/n18d9fcd81b2b?hl=en)). For NAND, thinking off is the right trade.

### Limit 3: it must call tools reliably

This decides between the models that fit.

| Model | Evidence on tool calling | Verdict |
| --- | --- | --- |
| **Qwen3.5 4B** | **97.5%** on a 40-case independent test (8 tools, single and multi-tool, no-tool cases), **ranked 1st of 13**, including the best multi-tool score, 7/8 ([J.D. Hodges, Mar 2026](https://www.jdhodges.com/blog/local-llms-on-tool-calling-2026-pt1-local-lm/)). Official: TAU2-Bench 79.9 (multi-turn agent tasks, the closest thing to NAND), BFCL-V4 50.3 ([model card](https://huggingface.co/Qwen/Qwen3.5-4B)). Can also see images. Apache-2.0 license. | **Pick** |
| Qwen3.5 9B | Stronger on broad function calling (BFCL-V4 **66.1** vs 50.3) but **equal on TAU2-Bench (79.1 vs 79.9)** ([model card](https://huggingface.co/Qwen/Qwen3.5-9B)) | Best if it fit; it doesn't at a sensible quality |
| Nemotron Nano 4B | 95.0% in the same independent test, but slower (44 vs 48 tok/s) and larger (4.2 vs 3.4 GB) | Good fallback |
| Nemotron 3.5 Bolt E4B (Nov 2026) | Built by NVIDIA for fast agents with tool calling, 4 GB target, works in llama.cpp ([Unsloth guide](https://unsloth.ai/docs/models/nemotron-3.5-bolt), [model](https://huggingface.co/nvidia/NVIDIA-Nemotron-3.5-Bolt-E4B-4GB-DFlash)). Based on Gemma 4 E4B, whose tool calling is sensitive to thinking settings ([dev.to](https://dev.to/gde/gemma-4-function-calls-on-an-8-gb-rtx-3050-the-setting-matters-more-than-the-size-53a5)). **Too new for independent tool-calling results.** | **Challenger:** test it against Qwen |
| LFM2.5-8B-A1B | Only about 1B of its 8B parameters work per token, so it writes **2–3× faster**: 102–121 tokens/s on a 6 GB RTX 4050 ([Founderr Pulse](https://founderrpulse.com/a/local-llm-benchmarks-on-6gb-gpus-liquidai-lfm2-5-and-gemma-4-ac90454a)). But BFCL-v3 is only 64.4, one tester saw it "drop files" mid-task, and memory is tight ([llmhardware.io](https://llmhardware.io/guides/lfm2-5-8b-a1b-hardware-requirements)). License has conditions. | **Runner-up for speed** |
| Qwen3 8B (2025) | 85% in the independent test, but **2/8 on multi-tool**; doesn't fit with a long prompt | No |
| GPT-OSS 20B | 85%, also 2/8 on multi-tool; needs 12 GB | No |
| Phi-4 Mini, Gemma 3 4B | 57.5% and 55% in the independent test | No |
| Tool-calling specialists (xLAM-2 8B, Hammer 2.1 7B) | 15–20% through a standard API, mostly from output-format mismatches | No |

**The pattern:** model size did not predict tool-calling quality. A 3.4 GB model beat models up to 25 GB. Recent training mattered more than size, which is exactly the "small models are getting good enough" claim in the proposal.

## Step 4: why Qwen3.5 4B wins

1. **Best evidence for the job.** Top independent tool-calling score, best at multi-tool steps, and on multi-turn agent tasks (TAU2) it matches its own 9B sibling.
2. **Fits with room to spare.** About 4.0 GB of 5.6 GB at 4-bit, thanks to a 2.74 GB file and small working memory. The spare room allows the **higher-quality 6-bit version (3.53 GB)** and a long context.
3. **Fast enough.** About 1 second to write a tool call; about 2 seconds per WhatsApp command with prompt caching (estimate).
4. **It can see.** It reads images (OSWorld 35.6, ScreenSpot Pro 60.3 on the model card), so "what's on my screen?" could later run locally too, and screenshots would never leave the laptop.
5. **Open license (Apache-2.0)**, free to use in a class project and beyond.
6. **Same family as the cloud's best small models**, so the comparison in the report is fair.

## Step 5: what could prove this wrong

| Risk | Why it might happen | What the eval will show |
| --- | --- | --- |
| 55 tools overwhelm a 4B model | Independent tests used 8 tools | Success on full NAND compared with Checkpoint 1 (11 tools). If it drops, NAND should give the local model only the tools relevant to each command. |
| Prompt caching doesn't work well with Qwen3.5's mixed design | Its 24 fixed-state layers are harder to cache than standard attention | Seconds for the first request against later ones in the same session |
| 4-bit quantization costs accuracy | Smaller numbers, less precision | Run both 4-bit and 6-bit through the same tasks: a direct speed-versus-capability measurement |
| Chrome leaves too little memory | RAM is at 93–97% | Watch for slowdowns; record free RAM in each run |

## Stress case: the full 6,750-token NAND

What changes if the local model gets everything: all 55 tools and the full instructions on every request, with no trimming.

### Memory: still fits, and the gap with other models widens

The fixed prompt is only the start: each command adds to the conversation. A WhatsApp command adds about 400 tokens. A generic app task can add much more, because one `read_window` result alone can be up to 20,000 characters (about 5,300 tokens). A session of ten mixed commands can reach 30,000+ tokens.

| Conversation length | Qwen3.5 4B working memory | Conventional 8B working memory |
| --- | --- | --- |
| 6,750 (just the fixed prompt) | 0.2 GB | 0.9 GB |
| 16,000 | 0.5 GB | 2.2 GB |
| 32,000 | 1.0 GB (0.5 GB compressed) | 4.4 GB: impossible next to its weights |

*Calculated from published model dimensions: 32 KB per token for Qwen3.5, against 144 KB for a standard 8B design.*

Qwen3.5 4B at 4-bit with a 32,000-token limit comes to about **2.74 + 1.0 + ~0.8 overhead ≈ 4.5 GB**: it fits comfortably. Two consequences:

- **6-bit fits too.** The 6-bit version (3.53 GB) comes to about 5.3 GB at 32k, or about 4.8 GB with the launcher's compressed working memory (q8). Only 8-bit (4.48 GB) is limited to about a 16,000-token conversation. *(Corrected 2026-12-04: an earlier version said full NAND forced 4-bit, based on an overstated 3.4 GB file size.)*
- **Cap the conversation at about 32,000 tokens** and start fresh (or summarize) after that. Long sessions would otherwise run out of memory.

### Speed: fine for one-step commands, slow for multi-step ones, and dependent on caching

Reading the full prompt from scratch takes about **3.4–6.8 seconds** (estimate, at 1,000–2,000 tokens/s). Whether that happens once or on every step decides everything:

- **When caching works**, llama.cpp keeps "checkpoints" of the processed prompt and only reads what's new. One user measured just **25–34 tokens re-read per turn on a 7,300-token prompt**, almost exactly NAND's size ([guide](https://7minai.com/llama-server-context-checkpoints-hybrid-swa-models/)).
- **When it doesn't**, the whole prompt is re-read on every step. That's a known weak spot for Qwen3.5's mixed design, with open llama.cpp bugs ([#20225](https://github.com/ggml-org/llama.cpp/issues/20225), [#22384](https://github.com/ggml-org/llama.cpp/issues/22384)). In a similar agent, the cause was inserting changing text earlier in the prompt ([qwen-code #14203](https://github.com/QwenLM/qwen-code/issues/14203)).

| Kind of command | Model calls | With working cache (estimate) | If the cache breaks (estimate) | Cloud (measured) |
| --- | --- | --- | --- | --- |
| WhatsApp draft, dark mode, volume | 1 | **~2 s** | 5–9 s | 1.1 s |
| Generic app task (e.g. haiku in Notepad) | 4–6, each reading results of 1,000–5,000 tokens | **10–20 s** | 25–55 s | not yet measured |
| First command after NAND starts | 1 + reading the whole prompt | +3.4–6.8 s once | same | – |

**Good news:** NAND already does the two things that keep the cache working. It only ever *adds* to the conversation (it never edits earlier messages), and its changing "screen right now" note goes at the end of each new message. Thinking off helps too, because thinking text that gets dropped from the history is a classic cause of cache misses.

### Accuracy: likely lower than the headline numbers

The 97.5% result came from a test with **8 tools**. NAND offers 55, and research consistently finds that tool-choice accuracy falls as the tool list grows. One study found every model best at small tool sets ([Linköping thesis](https://liu.diva-portal.org/smash/get/diva2:2072520/FULLTEXT01.pdf)); another measured exact tool-name choice falling from 63–75% at 15 tools to 20–25% at 150 ([arXiv 2605.07990](https://arxiv.org/html/2605.07990v3)).

NAND's tool list has clusters of look-alikes, which is exactly where a small model is likely to slip:

| Job | Look-alike tools in full NAND |
| --- | --- |
| Writing text | 5: `set_text`, `ghost_type`, `set_clipboard`, `whatsapp_message`, `browser_fill` |
| Reading the screen | 7: `read_window`, `find_elements`, `read_element`, `look_at_screen`, `browser_snapshot`, `get_clipboard`, `list_windows` |
| Pressing things | 4: `invoke`, `browser_click`, `send_keys`, `browser_press` |

There is also a **safety** side. Rules like "only send when the user says send" live inside the 6,750-token instructions, and a small model follows long instructions less reliably. For a local model, the rules that protect the user should also be **enforced in code**, not only written in the prompt. For example, the WhatsApp send action could refuse unless the user's own command contained "send".

### What this changes in the plan

| | With fewer tools | With the full NAND |
| --- | --- | --- |
| Model | Qwen3.5 4B | **Qwen3.5 4B (unchanged)** |
| Precision | 4-bit, 6-bit worth testing | **4-bit or 6-bit** (both fit at 32k; 8-bit only at ~16k) |
| Prompt caching | Strongly recommended | **Required**: check it works on the exact llama.cpp build, and measure the first request against later ones |
| Pre-reading the prompt at startup | Optional | **Recommended**: NAND already warms up the connection, so reading the fixed prompt at launch spares the first command 3–7 s |
| Conversation length | Not a concern | **Cap at ~32k tokens** |
| Send/safety rules | In the prompt | **In the prompt and in code** |
| Expected success | Close to the published 97.5% | **Lower; measure it.** If it falls well below the cloud model, give the local model only the tools each command needs (tool routing), which would also cut the prompt to about 1,500–2,500 tokens |

**Why the alternatives don't overtake it in the stress case:** conventional 7–9B models can't hold a 32,000-token conversation in 6 GB at all; Qwen3.5 9B was already too big; LFM2.5-8B-A1B also has small working memory and stays the speed option, but its weaker tool-calling scores matter even more with 55 tools; Nemotron Bolt E4B (Gemma 4-based, which also has a mixed design) has the same caching sensitivity and no independent tool-calling evidence yet.

## The exact file: `Qwen3.5-4B-UD-Q5_K_XL.gguf`

**Pick: `Qwen3.5-4B-UD-Q5_K_XL.gguf`, 3.25 GB, from [unsloth/Qwen3.5-4B-GGUF](https://huggingface.co/unsloth/Qwen3.5-4B-GGUF/tree/main).** It gives near-6-bit quality, fits full NAND's 32k conversations with about 1 GB to spare, writes faster than 6-bit, and leaves room for the vision add-on.

### Decoding the name

| Piece | Meaning |
| --- | --- |
| `Qwen3.5-4B` | Model family, version 3.5, about 4 billion parameters |
| `.gguf` | The file format llama.cpp runs |
| `Q5` | **Q**uantized to about **5 bits** per number (the original uses 16) |
| `_K` | **K-quant**: numbers stored in blocks of 256, each small group with its own scale. Better than the older `_0` (one scale per 32 numbers) and `_1` (scale + offset) formats at the same size |
| `_S` / `_M` / `_L` / `_XL` | **Small / Medium / Large / Extra-large mix**: how many of the most sensitive weights get extra bits (for example, `Q4_K_M` keeps some attention and feed-forward weights at 6-bit) |
| `UD` | **Unsloth Dynamic**: each layer gets its own bit-width, chosen by measuring how much that layer suffers when compressed, guided by calibration text. Matters for Qwen3.5, whose mixed design has parts Unsloth found especially sensitive |
| `IQ…` | **Importance quants**: codebook methods built for squeezing **below 4 bits**; not needed with this much headroom |
| `BF16` / `F16` / `F32` | Uncompressed originals (16- or 32-bit) |
| `mmproj` | The separate vision add-on (needed only to read images) |

The real bits per number are higher than the name suggests, because Qwen's 248,000-word vocabulary tables stay at higher precision: `Q4_K_M` works out to **5.2 bits**, `UD-Q5_K_XL` to 6.2, and `Q6_K` to 6.7 (file size ÷ the 4.21 billion text parameters).

### Every option on this laptop

Total = file + 0.5 GB working memory (32k conversation, compressed q8) + ~0.8 GB overhead. Speed ceiling = 192 GB/s ÷ file size.

| File | Size | Real bits | Total at 32k | Fits ~5.6 GB? | Speed ceiling |
| --- | --- | --- | --- | --- | --- |
| Q4_K_M | 2.74 GB | 5.2 | 4.0 GB | Yes | 70 tok/s |
| UD-Q4_K_XL | 2.91 GB | 5.5 | 4.2 GB | Yes | 66 |
| Q5_K_M | 3.14 GB | 6.0 | 4.4 GB | Yes | 61 |
| **UD-Q5_K_XL** | **3.25 GB** | **6.2** | **4.6 GB** | **Yes** | **59** |
| Q6_K | 3.53 GB | 6.7 | 4.8 GB | Yes | 54 |
| UD-Q6_K_XL | 4.15 GB | 7.9 | 5.5 GB | Too tight at 32k | 46 |
| Q8_0 | 4.48 GB | 8.5 | 5.8 GB | No | 43 |

### How much quality each level loses

Measured by Unsloth on a larger Qwen3.5 (35B class); no 4B measurements are published. "Error" is how far the compressed model's next-word predictions drift from the original's (KL divergence; lower is better) ([Unsloth](https://unsloth.ai/docs/models/qwen3.5/gguf-benchmarks)):

| Unsloth file | Average error | Worst-case error (rarest 0.1% of words) |
| --- | --- | --- |
| Q4_K_M | 0.0192 | 0.548 |
| UD-Q4_K_XL | 0.0137 | 0.410 |
| **UD-Q5_K_XL** | **0.0069** | **0.236** |
| Q6_K_S | 0.0065 | 0.223 |
| UD-Q6_K_XL | 0.0041 | 0.144 |
| UD-Q8_K_XL | 0.0026 | 0.103 |

### Why this file

1. **The quality curve bends at 5-bit.** From 4-bit to `UD-Q5_K_XL` the error falls 2–3× and the worst case nearly halves. Beyond that, 6-bit is only about 6% better while being 9% bigger and slower.
2. **Worst-case errors matter most for NAND.** A tool call must get every character of its JSON right; a rare wrong word in an argument breaks the call. `UD-Q5_K_XL` cuts that worst case from 0.410 to 0.236 compared with the 4-bit file previously downloaded (`UD-Q4_K_XL`).
3. **Fits with headroom**: about 4.6 GB at 32k, leaving roughly 1 GB.
4. **Faster than 6-bit**: a ~59 tok/s ceiling, about 38–44 in practice (estimate; Unsloth notes calibrated quants can run 5–10% slower).
5. **Room for vision**: with the 0.67 GB add-on it's still about 5.2 GB in total, so screen reading could run locally; 6-bit plus vision would not fit at 32k.

**Max-quality mode:** `UD-Q6_K_XL` (4.15 GB) has the lowest worst-case error that fits, but only with the conversation capped at 16k (`NAND_CONTEXT_TOKENS=16000`), which means more frequent trimming. **The eval decides between them:** run `UD-Q4_K_XL`, `UD-Q5_K_XL` and `UD-Q6_K_XL` through the same tasks to measure whether the quality gains show up as more passed tasks, and what they cost in seconds.

## Head-to-head: Qwen3.5 4B vs Gemma 4 E4B

Gemma 4 E4B is Google's small agent-capable model. The "E" means *effective*: it has 4.5 billion working parameters but 8 billion in total, because each layer also has its own lookup table of word embeddings ("per-layer embeddings"). It's the strongest alternative family, and NVIDIA's Nemotron 3.5 Bolt E4B is built on it.

| | Qwen3.5 4B | Gemma 4 E4B | Edge |
| --- | --- | --- | --- |
| File at about 4-bit | 2.74 GB (Q4_K_M, text only) | 4.6 GB (Google's quantization-trained Q4_0) to 5.4 GB (Q4_K_M) ([GGUF listings](https://huggingface.co/ggml-org/gemma-4-e4b-it-GGUF)) | Qwen |
| Fits in ~5.6 GB? | Yes: ~4.0 GB at 16k context, ~4.5 GB at 32k | **Barely or not.** Measured at 6,430 MiB while serving on an 8 GB RTX 3050 at 128k context ([dev.to](https://dev.to/gde/gemma-4-function-calls-on-an-8-gb-rtx-3050-the-setting-matters-more-than-the-size-53a5)). Fits only with a short context, or with the embedding tables moved to system RAM (about 2 GB, more than is free) | **Qwen, decisively** |
| Writing speed (estimate) | ~36 tokens/s | ~40 tokens/s (scaled from 25 tok/s measured on an Apple M4) | Even |
| Multi-turn agent tasks (closest to NAND) | TAU2-Bench 79.9 ([card](https://huggingface.co/Qwen/Qwen3.5-4B)) | tau2 42.2 ([card](https://huggingface.co/google/gemma-4-E4B-it)) | **Qwen** (setups differ slightly; the gap is large) |
| Single-turn function calls | 97.5% on a 40-case, 8-tool test | 90.2% (thinking off) to 91.7% (on) on 840 BFCL v3 problems at temperature 0 | Both strong; different tests, not directly comparable |
| Declining when no tool fits | 8/8 | 209/240 | Both good |
| Thinking | On by default; NAND turns it off | Off by default | Gemma |
| Quality at 4-bit | Quantized after training | Trained for 4-bit (QAT), so it loses less accuracy | Gemma |
| Inputs | Text, images | Text, images, **audio** | Gemma |
| Prompt caching in llama.cpp | Needs context checkpoints | Needs checkpoints too; `--swa-full` restores normal caching but costs memory this laptop doesn't have | Even |
| License | Apache 2.0 | Apache 2.0 | Even |

**One real-world comparison** used both in a deployed home-automation agent: Qwen3.5 4B was the best local model at understanding requests, and Gemma 4 E4B was best at carrying out device actions. The authors flag that Gemma's quantization-trained builds may have helped it ([arXiv 2610.09021](https://arxiv.org/pdf/2610.09021)). Anecdotal reports credit Gemma 4 with slightly more reliable tool-call formatting ([LLMCheck](https://llmcheck.net/blog/gemma-4-vs-qwen-35-apple-silicon/)).

**A warning from the Gemma tests:** settings matter as much as the model. With Google's recommended sampling (temperature 1.0) and thinking off, E4B lost 60 of 840 problems and often answered in text instead of calling a tool. At temperature 0 with thinking off it was fine. For NAND that means temperature 0 if Gemma is ever used.

**Verdict: Qwen3.5 4B stays the pick for this laptop.** The deciding factor is the 6 GB GPU: Gemma 4 E4B is the stronger *package* (thinking off by default, trained for 4-bit, audio input), but it doesn't fit comfortably with NAND's long prompt. Qwen also has far better evidence on multi-turn agent tasks, which is what NAND does. Gemma 4 E4B (or Nemotron Bolt E4B, its agent-tuned version) becomes the better choice on an 8 GB+ GPU, or if Chrome is closed and its embedding tables can sit in system RAM. It stays in the eval as the challenger, run at temperature 0 with thinking off, Q4_0 and a 16k context.

**Not to confuse with EmbeddingGemma**, Google's separate ~300M-parameter model that turns text into numbers for search. It can't chat or call tools, so it can't run NAND. It could help in another way, though: it could pick the 10 most relevant of NAND's 55 tools for each command (tool routing), shrinking the prompt for whichever small model runs NAND.

## What the code now does about it (built 2026-12-04)

The stress case turned three "nice to haves" into requirements. They are now in the code, in both the full NAND and Checkpoint 1. The model has not changed: the cloud model is still the default, and every change below also helps it, because OpenAI caches repeated prompts too.

| Requirement | What NAND does | Where | Checked by |
| --- | --- | --- | --- |
| Re-use the fixed prompt instead of re-reading it | **Append-only conversation**: each request starts with exactly the previous request's messages; changing text (the screen note) only goes at the end of the newest message | `nand/agent.py`, `nand/prompt_cache.py` | Self-test: 4 requests over 2 commands, each an exact extension of the one before |
| Have the cache/checkpoint ready before the first command | **Warm-up at startup**: sends the fixed block (instructions + tools) once, with a one-word answer | `prompt_cache.warm_up` | Self-test: the warm-up's fixed block is byte-identical to real requests |
| Route cloud requests to the same cache | **Stable cache key** derived from the fixed block; changes automatically if the instructions or tools change | `prompt_cache.cache_key` | Self-test: same key on every request |
| Don't let long sessions overflow 6 GB | **Conversation cap** (default 32,000 tokens): the oldest whole commands are dropped at a command boundary (one cache miss, then stable again) | `prompt_cache.trim_history` | Self-test: 62,250 → 20,752 tokens, cut at a command, no tool call separated from its result |
| Thinking off for local models | Sent with every local request (`enable_thinking: false`), plus the launcher sets it on the server | `prompt_cache.request_extras`, launcher | Self-test against a fake local server |
| Safety rules not only in a long prompt | **Send rule enforced in code**: WhatsApp/Outlook sends, a "Send" button, Ctrl+Enter, or Enter in a messaging app only go through if the user's own command (or a routine step) said "send". Otherwise the draft is kept and NAND says so | `agent._is_send_action`, `agent._run_tool` | Self-test: blocked without "send", draft kept, allowed with "send" |
| Know whether caching actually works | The meter records **prompt tokens re-used from cache** (OpenAI's cached tokens, llama.cpp's reused tokens), shown as **"Prompt cache hit %"** in eval reports and the usage diary | `eval/meter.py`, `eval/run_eval.py`, `usage_report.py` | Self-test: fake llama.cpp reply read as 6,760 of 6,800 tokens re-used (99.4%), 0 bytes left the computer |
| Run the local model with checkpoints | `scripts/start_local_model.ps1` starts llama.cpp's server on this computer only, whole model on the GPU, 32k context, compressed working memory, flash attention, **context checkpoints**, small RAM cache, thinking off. Each optional setting is used only if that llama.cpp build supports it, with a warning if checkpoints are missing | `scripts/start_local_model.ps1` | Syntax check; dry run against a fake server confirms every argument arrives intact |

**Update, later the same day:** NAND is now local-only (next section). The environment variables above are no longer needed; NAND starts the server itself.

## Now running locally: the architecture and the measured results (2026-12-04)

### The new architecture

| Before (cloud) | Now (local only) |
| --- | --- |
| OpenAI `gpt-5.4-mini` over the internet, API key in the environment | Qwen3.5 4B (`Qwen3.5-4B-UD-Q5_K_XL.gguf`) in llama.cpp's `llama-server` on this laptop's NVIDIA GPU, `127.0.0.1` only |
| You start nothing; the cloud is always there | `nand/local_server.py` finds llama.cpp (winget install), the model file and the NVIDIA GPU, starts the server when NAND opens and stops it when NAND closes |
| AI-painted wallpapers (OpenAI image model) | Wallpapers painted on the computer: procedural aurora, bokeh, gradient, waves or stars, in colors the model picks |
| Screenshot sent to a vision model | The window's text read through accessibility; real vision only if the optional add-on file (`mmproj-F16.gguf`) is present |
| Same tool-calling loop | Same tool-calling loop: llama-server speaks the OpenAI API, so `nand/agent.py` barely changed |

### Server settings, and why each one

| Setting | Value | Why (measured where possible) |
| --- | --- | --- |
| GPU | `--device` = the NVIDIA card (Vulkan1), all layers (`-ngl 99`) | The winget build is Vulkan; Vulkan0 is the Intel GPU, which would be far slower |
| Batch size | `-ub 1024` | Prompt reading **~940 tokens/s vs ~262** with the default 512 on this card |
| Checkpoint spacing | `--ctx-checkpoints 32`, `--checkpoint-min-step 256` | The default spacing (8,192 tokens) is longer than NAND's whole prompt, so no checkpoint was ever saved and every request re-read everything |
| Warm prompt on disk | `--slot-save-path` + save after warm-up, restore at start | Restoring the ~6,750-token prompt takes **0.67 s** (file ~320 MB) instead of re-reading it |
| Conversation | `-c 32768`, `-np 1`, KV cache `q8_0`, `-fa on` | One user, one conversation; 8-bit working memory |
| Thinking | `--reasoning off` | Short tool calls; the per-request template switch is deprecated in this build |
| Sampling | temperature 0.3, top_p 0.8, top_k 20 | Qwen's suggested non-thinking settings, a bit cooler for exact tool JSON |
| RAM cache | `--cache-ram 512` | RAM is nearly full |

Every optional flag is used only if the installed build lists it in `--help`, so a llama.cpp update can't break start-up.

### Measured (eval runs `20261204-100126-local-first` and `20261204-101452-local-rerun`)

| | Prediction (Step 6) | Measured |
| --- | --- | --- |
| Success | ≥ 80% of basic tasks | **17/20** graded tasks on the first run; the 3 failures were fixed and passed on the rerun (6/6) |
| Speed, one-step command | 1.5–2.5 s | **2–5 s** (median across all tasks 6.2 s, p90 19 s): slower than predicted |
| Writing speed | 45–50 tokens/s | **~25–30 tokens/s** (Vulkan build; the CUDA build should be faster) |
| Prompt re-use | needed for speed | **96%** of input tokens from the cache |
| Peak GPU memory | under 5.5 GB | **4.0 GB** |
| Energy | (not predicted) | ~17 W average, **0.09 Wh per task** |
| Data off the computer | 0 KB | **0 KB** (only destination 127.0.0.1) |
| Start-up | (not predicted) | ~22 s the first time, ~12 s after (server load + 0.67 s prompt restore); ~16 s with the vision add-on |
| Vision (screen questions) | (not predicted) | **2.5 s** per look after a 17 s first look; 4.8 GB GPU memory with the add-on; "what's on my screen?" end to end 7-9 s |

What failed on the first run, and what changed:

| Task | What happened | Fix |
| --- | --- | --- |
| B04 "what time is it?" | The small model said it couldn't know | The screen note now carries the date and time; it answers directly |
| B05 "open notepad" | Notepad opened, but the check looked before the window appeared | The check now waits up to 5 s |
| A22 read example.com's heading | Said the page had no h1 (it read the snapshot wrong) | Passed on the rerun; a small-model reading slip, not a code bug |
| A16 "I'm presenting" | Looped 40 calls: brightness raised a Windows error every time | Brightness is now set with named WMI parameters, and a **loop guard** stops after the same tool fails 3 times |

**Biggest lesson:** the small model needs the code to be stricter than the cloud model did. It retried a failing tool forever, wrote markdown lists into a one-line box, and once typed into a Notepad tab that was not its own. Each of these became a rule in code (loop guard, `_tidy`, `_protect_user_text` plus the `new_note` tool), not just a line in the prompt.

## Step 6: how the eval will settle it

When the local model step comes, the same 23 tasks run on:

| Run | Purpose |
| --- | --- |
| Qwen3.5 4B, UD-Q5_K_XL, thinking off | The main pick |
| Qwen3.5 4B, UD-Q4_K_XL and UD-Q6_K_XL (16k cap), thinking off | Does more precision buy accuracy, and what does it cost in speed? |
| Qwen3.5 4B, thinking on | How much accuracy does thinking add, and how much time? |
| Nemotron 3.5 Bolt E4B | The newest challenger |
| LFM2.5-8B-A1B | Speed runner-up |
| gpt-5.4-mini (cloud) | The baseline |

**Predictions to check:** Qwen3.5 4B passes at least 80% of the basic tasks, takes 1.5–2.5 s per one-step command with caching, keeps peak GPU memory under 5.5 GB, and sends **0 KB** off the computer.

**The key experiment for the full NAND:** run the same basic tasks on Checkpoint 1 (11 tools, ~1,150-token prompt) and on the full NAND (55 tools, ~6,750 tokens) with the same local model. The difference in success rate and speed is the measured cost of a big tool list on a small model. The prediction is that full NAND scores lower and runs slower.

**Runtime:** llama.cpp's server (`llama-server`, CUDA build, `--jinja` for tool calls). It speaks the same API as OpenAI, so NAND only needs a different address, and the eval's meter automatically counts its traffic as "stayed on this computer". LM Studio is the easier, point-and-click alternative.

## Sources

- J.D. Hodges, [I Tested 13 Local LLMs on Tool Calling (March 2026)](https://www.jdhodges.com/blog/local-llms-on-tool-calling-2026-pt1-local-lm/)
- Unsloth, [Qwen3.5 GGUF benchmarks](https://unsloth.ai/docs/models/qwen3.5/gguf-benchmarks) and [Dynamic 2.0 GGUFs](https://unsloth.ai/docs/basics/unsloth-dynamic-2.0-ggufs); Localbench, [Qwen 3.5 9B GGUF quality benchmark](https://localbench.substack.com/p/qwen-3-5-9b-gguf-quality-benchmark)
- Qwen, model cards for [Qwen3.5-4B](https://huggingface.co/Qwen/Qwen3.5-4B) and [Qwen3.5-9B](https://huggingface.co/Qwen/Qwen3.5-9B)
- [bartowski/Qwen_Qwen3.5-9B-GGUF](https://huggingface.co/bartowski/Qwen_Qwen3.5-9B-GGUF) (file sizes); [unsloth/Qwen3.5-4B-GGUF](https://huggingface.co/unsloth/Qwen3.5-4B-GGUF)
- Notebookcheck, [RTX 1000 Ada Laptop GPU specs](https://www.notebookcheck.net/Nvidia-RTX-1000-Ada-Generation-Laptop-GPU-Benchmarks-and-Specs.808670.0.html)
- Founderr Pulse, [Local LLM benchmarks on 6GB GPUs (Aug 2026)](https://founderrpulse.com/a/local-llm-benchmarks-on-6gb-gpus-liquidai-lfm2-5-and-gemma-4-ac90454a)
- [LFM2.5-8B-A1B hardware guide](https://llmhardware.io/guides/lfm2-5-8b-a1b-hardware-requirements)
- Unsloth, [Nemotron 3.5 Bolt guide](https://unsloth.ai/docs/models/nemotron-3.5-bolt); NVIDIA, [Nemotron-3.5-Bolt-E4B-4GB](https://huggingface.co/nvidia/NVIDIA-Nemotron-3.5-Bolt-E4B-4GB-DFlash)
- [Gemma 4 function calls on an 8 GB RTX 3050](https://dev.to/gde/gemma-4-function-calls-on-an-8-gb-rtx-3050-the-setting-matters-more-than-the-size-53a5); [Gemma 4 E4B: thinking on/off timing](https://note.com/hacklog_stealth/n/n18d9fcd81b2b?hl=en)
- Docker, [Local LLM tool calling: a practical evaluation](https://www.docker.com/blog/local-llm-tool-calling-a-practical-evaluation/)
- Gemma 4 E4B: [model card](https://huggingface.co/google/gemma-4-E4B-it); [BFCL v3 on an RTX 3050](https://dev.to/gde/gemma-4-function-calls-on-an-8-gb-rtx-3050-the-setting-matters-more-than-the-size-53a5); [thinking on/off timing](https://note.com/hacklog_stealth/n/n18d9fcd81b2b?hl=en); [home-automation study](https://arxiv.org/pdf/2610.09021); [GGUF sizes](https://huggingface.co/ggml-org/gemma-4-e4b-it-GGUF); comparisons by [LLMCheck](https://llmcheck.net/blog/gemma-4-vs-qwen-35-apple-silicon/), [ai.rs](https://ai.rs/ai-developer/gemma-4-vs-qwen-3-5-vs-llama-4-compared), [XDA](https://www.xda-developers.com/ran-gemma-4-and-qwen-35-for-same-local-tasks-one-pulled-ahead/)
- Tool count and accuracy: [Linköping University thesis](https://liu.diva-portal.org/smash/get/diva2:2072520/FULLTEXT01.pdf); [Tool Calling is Linearly Readable and Steerable in Language Models](https://arxiv.org/html/2605.07990v3)
- Prompt caching on hybrid models: [llama-server context checkpoints guide](https://7minai.com/llama-server-context-checkpoints-hybrid-swa-models/); llama.cpp issues [#20225](https://github.com/ggml-org/llama.cpp/issues/20225), [#22384](https://github.com/ggml-org/llama.cpp/issues/22384), [#21831](https://github.com/ggml-org/llama.cpp/issues/21831); [qwen-code #14203](https://github.com/QwenLM/qwen-code/issues/14203)
