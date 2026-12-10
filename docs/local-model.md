# The local model

NAND's default model is **Qwen3.5 4B**, file `Qwen3.5-4B-UD-Q5_K_XL.gguf` (3.25 GB, [unsloth/Qwen3.5-4B-GGUF](https://huggingface.co/unsloth/Qwen3.5-4B-GGUF)), run by llama.cpp's `llama-server` with thinking off. This page explains why, for a laptop with a 6 GB GPU, and lists what was measured.

## The constraints

Reference machine: NVIDIA RTX 1000 Ada Laptop GPU, 6 GB at 192 GB/s, connected over PCIe 4.0 ×8; 32 GB system RAM, most of it used by other apps.

NAND's workload: about 60 tool definitions plus instructions, roughly 8,000 tokens, read on every request; answers are usually one tool call of 30–80 tokens. Long input and short output, many times per command.

That gives three requirements:

1. **Fit in about 5.6 GB** of video memory: weights, the conversation cache and overhead. Spilling into system memory over PCIe is about twelve times slower.
2. **Read long prompts fast, or not at all.** Re-reading 8,000 tokens per step costs seconds, so the fixed prompt must be cached and reused.
3. **Call tools reliably** with a large tool list, over many turns.

## Why Qwen3.5 4B

**It fits with room to spare.** Qwen3.5 uses full attention in 8 of its 32 layers; the others keep a fixed-size state. The conversation cache is about 32 KB per token, so 32,000 tokens take about 0.5 GB. A conventional 8B model needs four to five times as much.

| Model, about 4-bit | Weights | Total at 16k context | Fits in 5.6 GB |
| --- | --- | --- | --- |
| **Qwen3.5 4B** | 2.74 GB | ~4.0 GB | Yes |
| Qwen3.5 9B | 5.7 GB | ~6.5 GB | No (only at 2–3 bits) |
| Gemma 4 E4B | 4.6–5.4 GB | ~6 GB | Only with a short context |
| LFM2.5-8B-A1B | 4.6–5.4 GB | ~5–6 GB | Barely |
| Qwen3 8B | ~5.0 GB | ~7.6 GB | No |

**It has the best tool-calling evidence among the models that fit.** It ranked first of 13 local models in an independent 40-case tool-calling test (97.5%, including the best multi-tool score) ([J.D. Hodges](https://www.jdhodges.com/blog/local-llms-on-tool-calling-2026-pt1-local-lm/)). On multi-turn agent tasks it scores 79.9 on TAU2-Bench, level with the 9B model's 79.1 ([model card](https://huggingface.co/Qwen/Qwen3.5-4B)). Gemma 4 E4B scores 42.2 on the same benchmark ([model card](https://huggingface.co/google/gemma-4-E4B-it)).

**It can read images**, with an optional 0.67 GB vision file, so screen questions can stay on the computer.

**License:** Apache 2.0.

**Alternatives.** Gemma 4 E4B and NVIDIA's Nemotron 3.5 Bolt E4B (built on it) are the better choice on a GPU with 8 GB or more: off-by-default thinking, quantization-aware training, audio input. LFM2.5-8B-A1B writes two to three times faster but scores lower on function calling.

## Why this file

`UD-Q5_K_XL` is Unsloth's dynamic 5-bit quantization: each layer gets its own bit width, chosen by measuring how much that layer suffers from compression.

| File | Size | Total at 32k context | Average error | Worst-case error |
| --- | --- | --- | --- | --- |
| UD-Q4_K_XL | 2.91 GB | 4.2 GB | 0.0137 | 0.410 |
| **UD-Q5_K_XL** | **3.25 GB** | **4.6 GB** | **0.0069** | **0.236** |
| Q6_K | 3.53 GB | 4.8 GB | 0.0065 | 0.223 |
| UD-Q6_K_XL | 4.15 GB | 5.5 GB (too tight) | 0.0041 | 0.144 |

Error is KL divergence from the original model, measured by Unsloth on a larger Qwen3.5 ([source](https://unsloth.ai/docs/models/qwen3.5/gguf-benchmarks)); no 4B measurements are published. From 4-bit to this file, the worst-case error nearly halves. A tool call fails on one wrong character, so the rare-token error matters more than the average. Going further, to 6-bit, gains little and leaves no room for the vision file.

## Server settings

`nand/local_server.py` starts `llama-server` with these settings. `scripts/start_local_model.ps1` runs the same server on its own.

| Setting | Value | Why |
| --- | --- | --- |
| GPU | the dedicated GPU (`--device`), all layers (`-ngl 99`) | The winget build uses Vulkan; device 0 is often the integrated GPU |
| Micro-batch | `-ub 1024` | Prompt reading ~940 tokens/s, against ~262 at the default 512 |
| Cache checkpoints | `--ctx-checkpoints 32`, `--checkpoint-min-step 256` | With the default spacing (8,192 tokens), no checkpoint fell inside NAND's prompt, so every request re-read it |
| Saved prompt state | `--slot-save-path`, saved after warm-up and restored at start | Restoring the prompt takes 0.7 s instead of about 7 s |
| Context | `-c 32768`, one slot, `q8_0` cache, flash attention | One user, one conversation |
| Thinking | `--reasoning off` | Thinking adds hundreds of tokens before each tool call |
| Sampling | temperature 0.3, top-p 0.8, top-k 20 | Qwen's non-thinking settings, slightly cooler for exact JSON |
| RAM cache | `--cache-ram 512` | Leaves system memory for other apps |
| Network | `--host 127.0.0.1` | Only this computer can reach the server |

Optional flags are passed only when the installed build lists them in `--help`.

## Measured

From the [evaluation](evaluation.md) on the reference machine:

| | Result |
| --- | --- |
| Tasks passed | 17 / 20 first run; the three failures were fixed and passed on a rerun |
| Time per command | 2–5 s for one-step commands; median 6.2 s and p90 19 s across all tasks |
| Writing speed | ~25–30 tokens/s (Vulkan build) |
| Prompt cache hit | 96% of input tokens |
| GPU memory | 4.0 GB; 4.8 GB with the vision file |
| Power, energy | ~17 W average, 0.09 Wh per task |
| Start-up | ~22 s the first time, ~12 s afterwards, ~16 s with vision |
| Screen question with vision | 7–9 s end to end; 2.5 s per look after the first |
| Data sent off the computer | 0 KB |

Writing was slower than the bandwidth-based estimate of 40–50 tokens/s. A CUDA build of llama.cpp should close part of that gap.

## Known limits

- Multi-step tasks are slow: each step is a full model call, and the small model takes more steps than a large one.
- With about 60 tools, the small model sometimes picks a reasonable but wrong tool. Offering only the tools relevant to each command would help.
- Long tasks with plans, and the screenshot, mouse and keyboard tools, are off by default for the local model. Turn them on with `NAND_AGENTIC=1` and `NAND_VISION=1`.

## Sources

- J.D. Hodges, [I Tested 13 Local LLMs on Tool Calling](https://www.jdhodges.com/blog/local-llms-on-tool-calling-2026-pt1-local-lm/) (March 2026)
- Qwen, model cards for [Qwen3.5-4B](https://huggingface.co/Qwen/Qwen3.5-4B) and [Qwen3.5-9B](https://huggingface.co/Qwen/Qwen3.5-9B)
- Google, [Gemma 4 E4B model card](https://huggingface.co/google/gemma-4-E4B-it); [Gemma 4 function calls on an 8 GB RTX 3050](https://dev.to/gde/gemma-4-function-calls-on-an-8-gb-rtx-3050-the-setting-matters-more-than-the-size-53a5)
- Unsloth, [Qwen3.5 GGUF benchmarks](https://unsloth.ai/docs/models/qwen3.5/gguf-benchmarks), [Dynamic 2.0 GGUFs](https://unsloth.ai/docs/basics/unsloth-dynamic-2.0-ggufs), [Nemotron 3.5 Bolt](https://unsloth.ai/docs/models/nemotron-3.5-bolt)
- Founderr Pulse, [Local LLM benchmarks on 6 GB GPUs](https://founderrpulse.com/a/local-llm-benchmarks-on-6gb-gpus-liquidai-lfm2-5-and-gemma-4-ac90454a)
- Notebookcheck, [RTX 1000 Ada Laptop GPU](https://www.notebookcheck.net/Nvidia-RTX-1000-Ada-Generation-Laptop-GPU-Benchmarks-and-Specs.808670.0.html)
- Prompt caching on hybrid models: [llama-server context checkpoints](https://7minai.com/llama-server-context-checkpoints-hybrid-swa-models/); llama.cpp issues [#20225](https://github.com/ggml-org/llama.cpp/issues/20225), [#22384](https://github.com/ggml-org/llama.cpp/issues/22384), [#21831](https://github.com/ggml-org/llama.cpp/issues/21831)
