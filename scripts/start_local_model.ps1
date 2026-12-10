# Run only NAND's local brain (llama-server + Qwen3.5 4B) in this window, for testing or benchmarking.
#
# You normally do NOT need this: `nand` starts and stops the server by itself.
# Both use exactly the same settings, which live in one place: nand/local_server.py
# (paths and GPU in %LOCALAPPDATA%\NAND\config.json, created on the first run).
#
# Usage, from the project folder:
#   .\scripts\start_local_model.ps1          # start the server, Ctrl+C to stop
#   .\scripts\start_local_model.ps1 -Check   # only check llama.cpp, the model file and the GPU
#
# Settings and why (docs/local-model-choice.md, "Now running locally"):
#   -ngl 99, --device <NVIDIA>   whole model on the 6 GB NVIDIA GPU, not the Intel one
#   -c 32768, -np 1              one 32k conversation; NAND trims history at that limit
#   -ub 1024                     reads the fixed prompt ~3.5x faster than the default 512 on Vulkan
#   KV cache q8_0, -fa on        half the conversation memory
#   --ctx-checkpoints 32, --checkpoint-min-step 256
#                                snapshots so the hybrid model re-uses the cached prompt
#   --cache-ram 512              RAM for checkpoints, small because RAM is nearly full
#   --reasoning off              no hidden thinking (short, fast tool calls)
#   --slot-save-path             saves the warmed-up prompt to disk; the next start restores it in <1 s
#   --host 127.0.0.1             only this computer can reach it

param([switch]$Check)

$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) { $python = "python" }
$runner = Join-Path $root "run_nand.py"
if ($Check) { & $python $runner --check } else { & $python $runner --server }
