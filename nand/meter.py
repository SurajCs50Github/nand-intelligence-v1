"""What each task costs: model calls, tokens, time, data sent off the computer, GPU and CPU load.

RequestMeter wraps the OpenAI SDK's request methods for the whole process, so it
sees every call NAND makes (the agent loop, screen vision, image generation)
without changing NAND's code. For each request it records the destination,
latency, tokens, and how many bytes of each kind of data were sent.

HardwareSampler polls nvidia-smi and psutil in the background while a task runs.
"""

from __future__ import annotations

import json
import subprocess
import threading
import time
from urllib.parse import urlparse

import psutil

# What each tool's output contains, for the "what left the computer" report.
TOOL_DATA_KIND = {
    "list_windows": "window titles",
    "read_window": "screen contents",
    "find_elements": "screen contents",
    "read_element": "screen contents",
    "browser_snapshot": "web page contents",
    "browser_tabs": "web page contents",
    "browser_js": "web page contents",
    "browser_open": "web page contents",
    "get_clipboard": "clipboard text",
    "whatsapp_message": "chat names",
    "whatsapp_send": "chat names",
    "hardware_report": "system info",
    "system_info": "system info",
    "look_at_screen": "screen description",
    "outlook_list_messages": "email contents",
}
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "0.0.0.0"}


def _size(obj) -> int:
    return len(json.dumps(obj, default=str, ensure_ascii=False).encode("utf-8"))


def _classify(messages: list) -> dict[str, int]:
    """Bytes per kind of data in one request's messages."""
    kinds: dict[str, int] = {}
    tool_names: dict[str, str] = {}

    def add(kind: str, n: int) -> None:
        kinds[kind] = kinds.get(kind, 0) + n

    for m in messages:
        m = m if isinstance(m, dict) else getattr(m, "model_dump", lambda: {})()
        role = m.get("role")
        content = m.get("content")
        for call in m.get("tool_calls") or []:
            fn = call.get("function", {}) if isinstance(call, dict) else {}
            tool_names[call.get("id", "") if isinstance(call, dict) else ""] = fn.get("name", "")
            add("model's own earlier replies", _size(call))
        if role == "system":
            add("NAND instructions", _size(content))
        elif role == "tool":
            add(TOOL_DATA_KIND.get(tool_names.get(m.get("tool_call_id", ""), ""), "other tool results"), _size(content))
        elif role == "assistant":
            add("model's own earlier replies", _size(content))
        elif isinstance(content, list):
            for part in content:
                if isinstance(part, dict) and part.get("type") == "image_url":
                    add("screenshots", _size(part))
                else:
                    add("your commands + open window titles", _size(part))
        else:
            add("your commands + open window titles", _size(content))
    return kinds


class RequestMeter:
    """Records every OpenAI request made while active. Use as a context manager."""

    def __init__(self) -> None:
        self.records: list[dict] = []
        self._lock = threading.Lock()
        self._originals: list[tuple[type, str, object]] = []

    def _record(self, rec: dict) -> None:
        with self._lock:
            self.records.append(rec)

    def __enter__(self) -> RequestMeter:
        from openai.resources.chat.completions import Completions
        from openai.resources.images import Images

        meter = self

        def host_of(resource) -> str:
            try:
                return urlparse(str(resource._client.base_url)).hostname or "?"
            except Exception:
                return "?"

        orig_chat = Completions.create

        def chat_create(self_, *args, **kwargs):
            messages = kwargs.get("messages") or []
            start = time.perf_counter()
            error = None
            try:
                response = orig_chat(self_, *args, **kwargs)
                return response
            except Exception as exc:
                error, response = type(exc).__name__, None
                raise
            finally:
                usage = getattr(response, "usage", None)
                details = getattr(usage, "prompt_tokens_details", None)
                # Tokens re-used from the prompt cache: OpenAI reports cached_tokens;
                # llama.cpp's server reports timings.cache_n (re-used) and prompt_n (newly read).
                timings = getattr(response, "timings", None) or (getattr(response, "model_extra", None) or {}).get("timings") or {}
                if not isinstance(timings, dict):
                    timings = getattr(timings, "__dict__", {}) or {}
                cached = max(getattr(details, "cached_tokens", 0) or 0, int(timings.get("cache_n") or 0))
                meter._record({
                    "kind": "chat",
                    "model": kwargs.get("model"),
                    "host": host_of(self_),
                    "seconds": round(time.perf_counter() - start, 3),
                    "service_tier": getattr(response, "service_tier", None),
                    "input_tokens": max(getattr(usage, "prompt_tokens", 0) or 0, cached + int(timings.get("prompt_n") or 0)),
                    "cached_tokens": cached,
                    "prompt_read_ms": timings.get("prompt_ms"),
                    "prompt_tokens_read": timings.get("prompt_n"),
                    "prompt_read_tok_s": timings.get("prompt_per_second"),
                    "gen_tok_s": timings.get("predicted_per_second"),
                    "output_tokens": getattr(usage, "completion_tokens", 0) or 0,
                    "bytes_sent": _size({"messages": messages, "tools": kwargs.get("tools")}),
                    "bytes_by_kind": _classify(messages),
                    "error": error,
                })

        orig_images = Images.generate

        def images_generate(self_, *args, **kwargs):
            start = time.perf_counter()
            error = None
            try:
                return orig_images(self_, *args, **kwargs)
            except Exception as exc:
                error = type(exc).__name__
                raise
            finally:
                prompt = kwargs.get("prompt", "")
                meter._record({
                    "kind": "image", "model": kwargs.get("model"), "host": host_of(self_),
                    "seconds": round(time.perf_counter() - start, 3), "service_tier": None,
                    "input_tokens": 0, "cached_tokens": 0, "output_tokens": 0, "images": kwargs.get("n", 1) or 1,
                    "bytes_sent": _size(prompt), "bytes_by_kind": {"image prompts": _size(prompt)}, "error": error,
                })

        from openai.resources.responses import Responses

        orig_responses = Responses.create

        def responses_create(self_, *args, **kwargs):
            start = time.perf_counter()
            error = None
            try:
                response = orig_responses(self_, *args, **kwargs)
                return response
            except Exception as exc:
                error, response = type(exc).__name__, None
                raise
            finally:
                usage = getattr(response, "usage", None)
                details = getattr(usage, "input_tokens_details", None)
                as_chat = [{"role": "system", "content": kwargs.get("instructions") or ""}]
                for item in kwargs.get("input") or []:
                    if item.get("type") == "function_call_output":
                        as_chat.append({"role": "tool", "tool_call_id": item.get("call_id"), "content": item.get("output")})
                    elif item.get("type") == "function_call":
                        as_chat.append({"role": "assistant", "content": "", "tool_calls": [
                            {"id": item.get("call_id"), "function": {"name": item.get("name"), "arguments": item.get("arguments")}}]})
                    elif item.get("role") == "user":
                        as_chat.append({"role": "user", "content": item.get("content")})
                    else:
                        as_chat.append({"role": "assistant", "content": item})
                meter._record({
                    "kind": "chat", "model": kwargs.get("model"), "host": host_of(self_),
                    "seconds": round(time.perf_counter() - start, 3), "service_tier": getattr(response, "service_tier", None),
                    "input_tokens": getattr(usage, "input_tokens", 0) or 0,
                    "cached_tokens": getattr(details, "cached_tokens", 0) or 0,
                    "prompt_read_ms": None, "prompt_tokens_read": None, "prompt_read_tok_s": None, "gen_tok_s": None,
                    "output_tokens": getattr(usage, "output_tokens", 0) or 0,
                    "bytes_sent": _size({"input": kwargs.get("input"), "instructions": kwargs.get("instructions"),
                                         "tools": kwargs.get("tools")}),
                    "bytes_by_kind": _classify(as_chat),
                    "error": error,
                })

        self._originals = [(Completions, "create", orig_chat), (Images, "generate", orig_images),
                           (Responses, "create", orig_responses)]
        Completions.create = chat_create
        Images.generate = images_generate
        Responses.create = responses_create
        return self

    def __exit__(self, *exc) -> None:
        for cls, name, original in self._originals:
            setattr(cls, name, original)

    def take(self) -> list[dict]:
        """Return and clear the records collected so far."""
        with self._lock:
            out, self.records = self.records, []
        return out


def summarize_requests(records: list[dict]) -> dict:
    left = [r for r in records if r["host"] not in LOCAL_HOSTS]
    by_kind: dict[str, int] = {}
    for r in left:
        for k, n in r["bytes_by_kind"].items():
            by_kind[k] = by_kind.get(k, 0) + n
    input_total = sum(r["input_tokens"] for r in records)
    cached_total = sum(r["cached_tokens"] for r in records)
    return {
        "cache_hit_pct": round(100 * cached_total / input_total, 1) if input_total else None,
        "model_calls": sum(1 for r in records if r["kind"] == "chat"),
        "image_calls": sum(1 for r in records if r["kind"] == "image"),
        "model_seconds": round(sum(r["seconds"] for r in records), 3),
        "input_tokens": sum(r["input_tokens"] for r in records),
        "cached_tokens": sum(r["cached_tokens"] for r in records),
        "output_tokens": sum(r["output_tokens"] for r in records),
        "bytes_left_computer": sum(r["bytes_sent"] for r in left),
        "bytes_left_by_kind": dict(sorted(by_kind.items(), key=lambda kv: -kv[1])),
        "destinations": sorted({r["host"] for r in records}),
        "service_tiers": sorted({str(r["service_tier"]) for r in records if r["service_tier"]}),
        "errors": [r["error"] for r in records if r["error"]],
    }


class HardwareSampler:
    """Samples GPU (nvidia-smi) and CPU/RAM (psutil) every `interval` seconds while running."""

    QUERY = "power.draw,memory.used,utilization.gpu,temperature.gpu"

    def __init__(self, interval: float = 0.5) -> None:
        self.interval = interval
        self.samples: list[dict] = []
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.gpu_available = self.read_gpu() is not None

    @classmethod
    def read_gpu(cls) -> dict | None:
        try:
            out = subprocess.run(["nvidia-smi", f"--query-gpu={cls.QUERY}", "--format=csv,noheader,nounits"],
                                 capture_output=True, text=True, timeout=3,
                                 creationflags=subprocess.CREATE_NO_WINDOW).stdout.strip().splitlines()[0]
            power, mem, util, temp = [float(x.strip()) if x.strip() not in ("[N/A]", "N/A") else None for x in out.split(",")]
            return {"gpu_w": power, "gpu_mem_mib": mem, "gpu_util": util, "gpu_c": temp}
        except Exception:
            return None

    def _run(self) -> None:
        psutil.cpu_percent(None)
        while not self._stop.is_set():
            sample = {"t": time.perf_counter(), "cpu": psutil.cpu_percent(None), "ram": psutil.virtual_memory().percent}
            if self.gpu_available:
                sample.update(self.read_gpu() or {})
            self.samples.append(sample)
            self._stop.wait(self.interval)

    def __enter__(self) -> HardwareSampler:
        self.samples = []
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True, name="nand-eval-sampler")
        self._thread.start()
        return self

    def __exit__(self, *exc) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=5)

    def summary(self, seconds: float) -> dict:
        def stat(key: str, fn):
            values = [s[key] for s in self.samples if s.get(key) is not None]
            return round(fn(values), 2) if values else None

        avg = lambda v: sum(v) / len(v)  # noqa: E731
        gpu_avg = stat("gpu_w", avg)
        return {
            "samples": len(self.samples),
            "gpu_power_avg_w": gpu_avg,
            "gpu_power_max_w": stat("gpu_w", max),
            "gpu_mem_max_mib": stat("gpu_mem_mib", max),
            "gpu_util_max_pct": stat("gpu_util", max),
            "gpu_temp_max_c": stat("gpu_c", max),
            "gpu_energy_wh": round(gpu_avg * seconds / 3600, 4) if gpu_avg is not None else None,
            "cpu_avg_pct": stat("cpu", avg),
            "ram_max_pct": stat("ram", max),
        }


def cost_usd(records: list[dict], prices: dict) -> float | None:
    """Dollar cost from token counts and eval/prices.json. None if any model's price is unknown."""
    total = 0.0
    for r in records:
        if r["host"] in LOCAL_HOSTS:
            continue
        p = prices.get(r["model"] or "")
        if not p:
            return None
        if r["kind"] == "image":
            if p.get("per_image") is None:
                return None
            total += p["per_image"] * r.get("images", 1)
            continue
        if r.get("service_tier") == "priority" and p.get("priority"):
            p = {**p, **p["priority"]}
        if None in (p.get("input"), p.get("output")):
            return None
        cached_price = p.get("cached_input") if p.get("cached_input") is not None else p["input"]
        uncached = r["input_tokens"] - r["cached_tokens"]
        total += (uncached * p["input"] + r["cached_tokens"] * cached_price + r["output_tokens"] * p["output"]) / 1_000_000
    return round(total, 6)
