"""The built-in local model server: llama.cpp's llama-server on this computer.

Used unless NAND_BASE_URL (or --openai) points NAND at another server. Requests go
to 127.0.0.1 only, so nothing leaves the computer. This module finds llama-server
and the model, picks the dedicated GPU, starts the server with settings tuned for
NAND, and keeps the long fixed prompt warm across restarts:

  first start : read the ~6,700-token fixed prompt once (~7 s), then save that
                state to disk (~330 MB, 0.7 s)
  later starts: restore the saved state (0.7 s) instead of re-reading it

Settings live in config.json in NAND's data folder (created on first run, see
nand/paths.py) and can be overridden with environment variables:
  NAND_LLAMA_SERVER  path to llama-server.exe
  NAND_MODEL_PATH    path to the .gguf model
  NAND_GPU           llama.cpp device name, e.g. Vulkan1 or CUDA0
"""

from __future__ import annotations

import glob
import json
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.request

from .paths import DATA_DIR as NAND_DIR
from .paths import PROJECT_DIR, data_file

CONFIG_FILE = data_file("config.json", legacy="nand_local.json")
SLOT_DIR = os.path.join(NAND_DIR, "slots")
LOG_FILE = os.path.join(NAND_DIR, "llama-server.log")
MODEL_NAME = "Qwen3.5-4B-UD-Q5_K_XL.gguf"

DEFAULTS = {
    "host": "127.0.0.1",
    "port": 8080,
    "context_tokens": 32768,      # NAND trims its conversation at NAND_CONTEXT_TOKENS (32k)
    "ubatch": 1024,               # measured: ~940 tok/s prompt reading vs ~260 at the default 512
    "checkpoints": 32,            # snapshots that let a hybrid model re-use the cached prompt
    "checkpoint_min_step": 256,   # default 8192 is far too sparse for NAND's short turns
    "cache_ram_mib": 512,         # RAM is nearly full on this laptop; keep the host cache small
    "temperature": 0.3,           # low for reliable tool calls
    "top_p": 0.8,
    "top_k": 20,
}


class LocalServerError(RuntimeError):
    pass


# ------------------------------------------------------------------ configuration

def _load_config() -> dict:
    cfg = dict(DEFAULTS)
    try:
        with open(CONFIG_FILE, encoding="utf-8") as f:
            cfg.update(json.load(f))
    except (OSError, ValueError):
        pass
    for key, env in (("llama_server", "NAND_LLAMA_SERVER"), ("model_path", "NAND_MODEL_PATH"), ("gpu", "NAND_GPU")):
        if os.environ.get(env):
            cfg[key] = os.environ[env]
    return cfg


CONFIG = _load_config()
BASE_URL = f"http://{CONFIG['host']}:{CONFIG['port']}"


def save_config(updates: dict) -> None:
    current = {}
    try:
        with open(CONFIG_FILE, encoding="utf-8") as f:
            current = json.load(f)
    except (OSError, ValueError):
        pass
    current.update(updates)
    os.makedirs(os.path.dirname(CONFIG_FILE), exist_ok=True)
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(current, f, indent=2)
    CONFIG.update(updates)


def find_llama_server() -> str:
    if CONFIG.get("llama_server") and os.path.isfile(CONFIG["llama_server"]):
        return CONFIG["llama_server"]
    local = os.environ.get("LOCALAPPDATA", "")
    candidates = [shutil.which("llama-server"), shutil.which("llama-server.exe")]
    candidates += glob.glob(os.path.join(local, "Microsoft", "WinGet", "Packages", "ggml.llamacpp*", "**", "llama-server.exe"), recursive=True)
    candidates += [os.path.join(local, "Microsoft", "WinGet", "Links", "llama-server.exe"), r"C:\llama.cpp\llama-server.exe"]
    for path in candidates:
        if path and os.path.isfile(path):
            save_config({"llama_server": path})
            return path
    raise LocalServerError("llama.cpp is not installed. Install it with:  winget install llama.cpp")


def find_model() -> str:
    if CONFIG.get("model_path") and os.path.isfile(CONFIG["model_path"]):
        return CONFIG["model_path"]
    home = os.path.expanduser("~")
    for folder in (os.path.join(PROJECT_DIR, "models"), os.path.join(NAND_DIR, "models"), os.path.join(home, "Downloads"),
                   os.path.join(home, "models"), r"C:\models", PROJECT_DIR):
        for path in [os.path.join(folder, MODEL_NAME)] + sorted(glob.glob(os.path.join(folder, "Qwen3.5-4B*.gguf"))):
            if os.path.isfile(path) and "mmproj" not in os.path.basename(path).lower():
                save_config({"model_path": path})
                return path
    raise LocalServerError(f"Model file not found. Download {MODEL_NAME} from huggingface.co/unsloth/Qwen3.5-4B-GGUF "
                           f"into the project's models folder (or Downloads), or set model_path in {CONFIG_FILE}.")


def find_mmproj(model_path: str) -> str | None:
    """Optional vision add-on next to the model (lets NAND read screenshots locally)."""
    if CONFIG.get("mmproj_path") and os.path.isfile(CONFIG["mmproj_path"]):
        return CONFIG["mmproj_path"]
    folder = os.path.dirname(model_path)
    for pattern in ("mmproj*Qwen3.5-4B*.gguf", "Qwen3.5-4B*mmproj*.gguf", "mmproj-F16.gguf", "mmproj-BF16.gguf"):
        hits = glob.glob(os.path.join(folder, pattern))
        if hits:
            return hits[0]
    return None


def _help_text(exe: str) -> str:
    return subprocess.run([exe, "--help"], capture_output=True, text=True, timeout=30,
                          creationflags=subprocess.CREATE_NO_WINDOW).stdout


def pick_gpu(exe: str) -> str | None:
    """The dedicated NVIDIA GPU, never the Intel graphics that share system RAM."""
    if CONFIG.get("gpu"):
        return CONFIG["gpu"]
    out = subprocess.run([exe, "--list-devices"], capture_output=True, text=True, timeout=60,
                         creationflags=subprocess.CREATE_NO_WINDOW)
    devices = re.findall(r"^\s*(\w+\d+):\s*(.+?)\s*\((\d+) MiB", out.stdout + out.stderr, re.M)
    if not devices:
        return None
    preferred = [d for d in devices if re.search(r"nvidia|geforce|rtx|quadro", d[1], re.I)]
    name = (preferred or sorted(devices, key=lambda d: -int(d[2])))[0][0]
    save_config({"gpu": name})
    return name


def server_args(exe: str, model: str) -> list[str]:
    help_text = _help_text(exe)
    has = lambda flag: flag in help_text  # noqa: E731
    args = [exe, "-m", model, "--host", CONFIG["host"], "--port", str(CONFIG["port"]), "-ngl", "99",
            "-c", str(CONFIG["context_tokens"]), "-np", "1", "--jinja"]
    gpu = pick_gpu(exe)
    if gpu and has("--device"):
        args += ["--device", gpu]
    if has("--flash-attn"):
        args += ["-fa", "on"] if re.search(r"flash-attn\s+\[?on\|off", help_text) else ["-fa"]
    if has("--cache-type-k"):
        args += ["-ctk", "q8_0", "-ctv", "q8_0"]
    if has("--ubatch-size"):
        args += ["-ub", str(CONFIG["ubatch"]), "-b", str(max(2048, CONFIG["ubatch"]))]
    if has("--ctx-checkpoints"):
        args += ["--ctx-checkpoints", str(CONFIG["checkpoints"])]
    if has("--checkpoint-min-step"):
        args += ["--checkpoint-min-step", str(CONFIG["checkpoint_min_step"])]
    if has("--cache-ram"):
        args += ["--cache-ram", str(CONFIG["cache_ram_mib"])]
    if re.search(r"--reasoning \[on\|off", help_text):
        args += ["--reasoning", "off"]
    elif has("--reasoning-budget"):
        args += ["--reasoning-budget", "0"]
    if has("--slot-save-path"):
        os.makedirs(SLOT_DIR, exist_ok=True)
        args += ["--slot-save-path", SLOT_DIR]
    mmproj = find_mmproj(model)
    if mmproj and has("--mmproj"):
        args += ["--mmproj", mmproj]
    return args


# ------------------------------------------------------------------ lifecycle

def _get(path: str, timeout: float = 2.0) -> dict:
    return json.load(urllib.request.urlopen(BASE_URL + path, timeout=timeout))


def _post(path: str, body: dict, timeout: float = 120.0) -> dict:
    req = urllib.request.Request(BASE_URL + path, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=timeout))


def is_healthy() -> bool:
    try:
        return _get("/health").get("status") == "ok"
    except Exception:
        return False


def has_vision() -> bool:
    try:
        props = _get("/props", timeout=5)
        return bool((props.get("modalities") or {}).get("vision"))
    except Exception:
        return False


_process: subprocess.Popen | None = None
_lock = threading.Lock()
status = {"state": "stopped", "detail": ""}


def ensure_running(on_status=lambda s: None, timeout: float = 240.0) -> None:
    """Start llama-server if it isn't already answering on the configured port."""
    global _process
    with _lock:
        if is_healthy():
            status.update(state="ready", detail="already running")
            return
        exe, model = find_llama_server(), find_model()
        on_status("Starting the local brain")
        status.update(state="starting", detail=os.path.basename(model))
        os.makedirs(NAND_DIR, exist_ok=True)
        _process = subprocess.Popen(server_args(exe, model), stdout=subprocess.DEVNULL, stderr=open(LOG_FILE, "w", encoding="utf-8"),
                                    creationflags=subprocess.CREATE_NO_WINDOW)
        started = time.time()
        while time.time() - started < timeout:
            if _process.poll() is not None:
                raise LocalServerError(f"llama-server stopped while starting; see {LOG_FILE}")
            if is_healthy():
                status.update(state="ready", detail=f"started in {time.time() - started:.1f}s")
                return
            time.sleep(0.5)
        raise LocalServerError(f"llama-server did not become ready within {timeout:.0f}s; see {LOG_FILE}")


def stop() -> None:
    """Stop the server only if NAND started it."""
    global _process
    if _process is not None and _process.poll() is None:
        _process.terminate()
        try:
            _process.wait(timeout=15)
        except subprocess.TimeoutExpired:
            _process.kill()
    _process = None
    status.update(state="stopped", detail="")


# ------------------------------------------------------------------ warm prompt saved on disk

def _slot_file(key: str) -> str:
    return f"{key}.bin"


def restore_warm_prompt(key: str) -> bool:
    """Load a previously saved warm prompt for this exact instruction+tool block."""
    path = os.path.join(SLOT_DIR, _slot_file(key))
    if not os.path.isfile(path):
        return False
    try:
        out = _post("/slots/0?action=restore", {"filename": _slot_file(key)})
        return bool(out.get("n_restored"))
    except Exception:
        return False


def save_warm_prompt(key: str) -> bool:
    """Save the warm prompt to disk and delete saves for older instruction/tool versions."""
    try:
        out = _post("/slots/0?action=save", {"filename": _slot_file(key)})
    except Exception:
        return False
    for old in glob.glob(os.path.join(SLOT_DIR, "nand-*.bin")):
        if os.path.basename(old) != _slot_file(key):
            try:
                os.remove(old)
            except OSError:
                pass
    return bool(out.get("n_saved"))


def describe() -> str:
    """One paragraph for `nand --check`."""
    lines = []
    try:
        exe = find_llama_server()
        lines.append(f"llama-server: {exe}")
        lines.append(f"GPU device:   {pick_gpu(exe) or 'default'}")
    except LocalServerError as exc:
        lines.append(f"llama-server: MISSING ({exc})")
    try:
        model = find_model()
        lines.append(f"model:        {model} ({os.path.getsize(model) / 1e9:.2f} GB)")
        lines.append(f"vision add-on: {find_mmproj(model) or 'not found (optional)'}")
    except LocalServerError as exc:
        lines.append(f"model:        MISSING ({exc})")
    lines.append(f"server:       {'running' if is_healthy() else 'not running'} at {BASE_URL}")
    saves = glob.glob(os.path.join(SLOT_DIR, "nand-*.bin"))
    lines.append(f"warm prompt on disk: {', '.join(os.path.basename(s) for s in saves) or 'none yet'}")
    return "\n".join(lines)
