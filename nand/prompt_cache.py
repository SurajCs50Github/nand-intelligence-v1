"""Keep the local model's prompt cache and context checkpoints working.

Every NAND request starts with the same fixed block: the system instructions and
the tool list (~6,700 tokens in the full build). Reading it from scratch takes
the local GPU several seconds, so NAND follows five rules:

1. APPEND-ONLY. Earlier messages are never edited. Each request's messages begin
   exactly with the previous request's messages, so llama.cpp re-uses everything
   already read (measured: 6,672 of ~6,900 prompt tokens re-used per step).
   Changing text, like the "screen right now" note, only ever goes at the end of
   the newest message.
2. WARM-UP. When NAND starts, the fixed block is read once (~7 s)...
3. ...AND SAVED TO DISK. The warmed state is saved (~330 MB, 0.7 s) and restored
   on the next start (0.7 s) instead of being re-read. The file name is a hash of
   the fixed block, so changing the instructions or tools starts fresh.
4. CAPPED CONTEXT. Once the conversation passes the limit, the oldest whole
   commands are dropped at a command boundary (one cache miss, then stable again).
5. THINKING OFF and low temperature for fast, reliable tool calls.

Everything goes to llama-server on 127.0.0.1: NAND is local-only.
"""

from __future__ import annotations

import hashlib
import json
import os

from . import local_server

BASE_URL = os.environ.get("NAND_BASE_URL", "").strip() or local_server.BASE_URL + "/v1"
CONTEXT_LIMIT_TOKENS = int(os.environ.get("NAND_CONTEXT_TOKENS", "32000"))
WARMUP = os.environ.get("NAND_WARMUP", "1") != "0"
MAX_REPLY_TOKENS = int(os.environ.get("NAND_MAX_REPLY_TOKENS", "1024"))
CHARS_PER_TOKEN = 3.8


def is_local() -> bool:
    return any(h in BASE_URL for h in ("127.0.0.1", "localhost", "[::1]"))


def make_client(_key: str | None = None):
    import openai  # used only as an HTTP client for llama-server's OpenAI-compatible API

    return openai.OpenAI(base_url=BASE_URL, api_key="local", max_retries=0, timeout=300)


def estimate_tokens(obj) -> int:
    return int(len(json.dumps(obj, ensure_ascii=False, default=str)) / CHARS_PER_TOKEN)


def cache_key(system_prompt: str, tools: list) -> str:
    """Same fixed block -> same key; any change to instructions or tools -> new key."""
    digest = hashlib.sha256((system_prompt + json.dumps(tools, sort_keys=True)).encode("utf-8")).hexdigest()
    return "nand-" + digest[:16]


def request_extras(system_prompt: str = "", tools: list | None = None) -> dict:
    """Settings sent with every request to the local server."""
    cfg = local_server.CONFIG
    return {
        "temperature": cfg["temperature"],
        "top_p": cfg["top_p"],
        "max_tokens": MAX_REPLY_TOKENS,
        "extra_body": {"top_k": cfg["top_k"], "cache_prompt": True,
                       "chat_template_kwargs": {"enable_thinking": False}},
    }


def trim_history(messages: list[dict], limit_tokens: int = CONTEXT_LIMIT_TOKENS) -> tuple[list[dict], int]:
    """Drop the oldest whole commands until the conversation fits in ~70% of the limit.

    Only cuts at a user message (the start of a command), so a tool call is never
    separated from its result. Returns (messages, number of messages dropped).
    """
    if estimate_tokens(messages) <= limit_tokens:
        return messages, 0
    target = int(limit_tokens * 0.7)
    starts = [i for i, m in enumerate(messages) if m.get("role") == "user" and i > 0]
    for start in starts:
        if estimate_tokens(messages[start:]) <= target:
            return messages[start:], start
    return (messages[starts[-1]:], starts[-1]) if starts else (messages, 0)


def warm_up(client, model: str, system_prompt: str, tools: list) -> dict:
    """Read the fixed block once so the cache/checkpoints are ready before the first command."""
    kwargs = dict(model=model, tools=tools, tool_choice="auto",
                  messages=[{"role": "system", "content": system_prompt},
                            {"role": "user", "content": "Startup check: reply with the single word ready. Do not use tools."}],
                  **request_extras())
    kwargs["max_tokens"] = 8
    try:
        response = client.chat.completions.create(**kwargs)
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    usage = getattr(response, "usage", None)
    return {"ok": True, "prompt_tokens": getattr(usage, "prompt_tokens", None)}


def prepare(client, model: str, system_prompt: str, tools: list, on_status=lambda s: None) -> dict:
    """Start the local server if needed, then restore the saved warm prompt or create and save it."""
    local_server.ensure_running(on_status)
    key = cache_key(system_prompt, tools)
    if local_server.restore_warm_prompt(key):
        return {"ok": True, "restored": True}
    on_status("Reading NAND's instructions (first start only)")
    result = warm_up(client, model, system_prompt, tools)
    if result.get("ok"):
        result["saved"] = local_server.save_warm_prompt(key)
    return result


def is_prefix(earlier: list[dict], later: list[dict]) -> bool:
    """True if `later` starts with exactly `earlier` (the append-only rule)."""
    if len(later) < len(earlier):
        return False
    dump = lambda ms: [json.dumps(m, sort_keys=True, ensure_ascii=False, default=str) for m in ms]  # noqa: E731
    return dump(later[: len(earlier)]) == dump(earlier)
