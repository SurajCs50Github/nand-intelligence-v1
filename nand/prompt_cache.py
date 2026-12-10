"""The model client, and the rules that keep the server's prompt cache working.

Every NAND request starts with the same fixed block: the system instructions and
the tool list (about 8,000 tokens). Reading it from scratch takes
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

By default everything goes to llama-server on 127.0.0.1: nothing leaves the computer.
Bring your own model: set NAND_BASE_URL to any OpenAI-compatible server (another
llama.cpp, Ollama, LM Studio or a cloud provider), NAND_MODEL to its model name and,
if it needs one, NAND_API_KEY. NAND then uses that server and does not start its own.
"""

from __future__ import annotations

import hashlib
import json
import os
import re

from . import local_server

CUSTOM_URL = os.environ.get("NAND_BASE_URL", "").strip()
BASE_URL = CUSTOM_URL or local_server.BASE_URL + "/v1"
API_KEY = os.environ.get("NAND_API_KEY", "").strip() or "local"
CONTEXT_LIMIT_TOKENS = int(os.environ.get("NAND_CONTEXT_TOKENS", "32000"))
WARMUP = os.environ.get("NAND_WARMUP", "1") != "0"
MAX_REPLY_TOKENS = int(os.environ.get("NAND_MAX_REPLY_TOKENS", "1024"))
CHARS_PER_TOKEN = 3.8


def is_local() -> bool:
    """True when NAND runs its own llama-server (no NAND_BASE_URL set)."""
    return not CUSTOM_URL


def make_client(_key: str | None = None):
    import openai  # used only as an HTTP client for the OpenAI-compatible API

    return openai.OpenAI(base_url=BASE_URL, api_key=API_KEY, max_retries=0 if is_local() else 2, timeout=300)


IMAGE_TOKENS = 1600  # a screenshot costs about this much, however long its base64 text is


def estimate_tokens(obj) -> int:
    text = json.dumps(obj, ensure_ascii=False, default=str)
    images = len(re.findall(r"data:image/", text))
    text = re.sub(r"data:image/[^\"]*", "", text)
    return int(len(text) / CHARS_PER_TOKEN) + images * IMAGE_TOKENS


def cache_key(system_prompt: str, tools: list) -> str:
    """Same fixed block -> same key; any change to instructions or tools -> new key."""
    digest = hashlib.sha256((system_prompt + json.dumps(tools, sort_keys=True)).encode("utf-8")).hexdigest()
    return "nand-" + digest[:16]


def request_extras(system_prompt: str = "", tools: list | None = None) -> dict:
    """Settings sent with every request. Your own server gets none: providers differ
    in which sampling settings they accept, so their defaults are used."""
    if not is_local():
        # OpenAI's GPT-5 models think before answering unless told not to; "none" is the
        # fastest setting for tool calls. NAND_EFFORT overrides it ("off" sends nothing).
        effort = os.environ.get("NAND_EFFORT", "").strip()
        if not effort and "api.openai.com" in BASE_URL and os.environ.get("NAND_MODEL", "").startswith("gpt-5"):
            effort = "none"
        return {"reasoning_effort": effort} if effort and effort != "off" else {}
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


def uses_responses(model: str) -> bool:
    """OpenAI's GPT-6 models only accept tools together with thinking through the
    Responses API, so NAND talks to them that way. NAND_API=chat|responses overrides."""
    choice = os.environ.get("NAND_API", "").strip().lower()
    if choice in ("chat", "responses"):
        return choice == "responses"
    return "api.openai.com" in BASE_URL and model.startswith("gpt-6")


def _responses_input(messages: list[dict]) -> list[dict]:
    """NAND's chat-style history -> Responses API input items."""
    items: list[dict] = []
    for m in messages:
        role = m.get("role")
        if role == "system":
            continue
        if role == "tool":
            items.append({"type": "function_call_output", "call_id": m["tool_call_id"], "output": m.get("content") or ""})
        elif role == "assistant":
            if m.get("_responses_output"):  # the model's own output items, including its encrypted reasoning
                items.extend(m["_responses_output"])
                continue
            if m.get("content"):
                items.append({"role": "assistant", "content": m["content"]})
            for call in m.get("tool_calls") or []:
                items.append({"type": "function_call", "call_id": call["id"], "name": call["function"]["name"],
                              "arguments": call["function"]["arguments"]})
        elif isinstance(m.get("content"), list):  # text + screenshots
            items.append({"role": role, "content": [
                {"type": "input_image", "image_url": p["image_url"]["url"], "detail": p["image_url"].get("detail", "high")}
                if p.get("type") == "image_url" else {"type": "input_text", "text": p.get("text", "")}
                for p in m["content"]]})
        else:
            items.append({"role": role, "content": m.get("content") or ""})
    return items


def responses_complete(client, model: str, system_prompt: str, messages: list[dict], tools: list):
    """One Responses API call, returned in the same shape as a chat completion so the
    agent loop doesn't change. The model thinks with effort NAND_EFFORT (default low)."""
    from types import SimpleNamespace

    effort = os.environ.get("NAND_EFFORT", "").strip() or "low"
    kwargs = dict(model=model, instructions=system_prompt, input=_responses_input(messages), store=False,
                  include=["reasoning.encrypted_content"], prompt_cache_key=cache_key(system_prompt, tools))
    if effort != "off":
        kwargs["reasoning"] = {"effort": effort}
    if tools:
        kwargs["tools"] = [{"type": "function", "name": t["function"]["name"], "strict": False,
                            "description": t["function"].get("description", ""),
                            "parameters": t["function"]["parameters"]} for t in tools]
    response = client.responses.create(**kwargs)
    raw = [item.model_dump(exclude_none=True) for item in response.output]
    calls = [SimpleNamespace(id=item.call_id, function=SimpleNamespace(name=item.name, arguments=item.arguments))
             for item in response.output if item.type == "function_call"]
    message = SimpleNamespace(content=response.output_text or "", tool_calls=calls or None, refusal=None, raw_items=raw)
    finish = "length" if getattr(response, "status", "") == "incomplete" else "stop"
    return SimpleNamespace(choices=[SimpleNamespace(message=message, finish_reason=finish)], usage=response.usage)


def warm_up(client, model: str, system_prompt: str, tools: list) -> dict:
    """Read the fixed block once so the cache/checkpoints are ready before the first command."""
    if uses_responses(model):
        try:
            response = responses_complete(client, model, system_prompt, [
                {"role": "user", "content": "Startup check: reply with the single word ready. Do not use tools."}], tools)
        except Exception as exc:
            return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
        return {"ok": True, "prompt_tokens": getattr(response.usage, "input_tokens", None)}
    kwargs = dict(model=model,
                  messages=[{"role": "system", "content": system_prompt},
                            {"role": "user", "content": "Startup check: reply with the single word ready. Do not use tools."}],
                  **request_extras())
    if tools:
        kwargs.update(tools=tools, tool_choice="auto")
    if is_local():
        kwargs["max_tokens"] = 8
    try:
        response = client.chat.completions.create(**kwargs)
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    usage = getattr(response, "usage", None)
    return {"ok": True, "prompt_tokens": getattr(usage, "prompt_tokens", None)}


def prepare(client, model: str, system_prompt: str, tools: list, on_status=lambda s: None) -> dict:
    """Start the local server if needed, then restore the saved warm prompt or create and save it.
    With your own server, only check that it answers."""
    if not is_local():
        on_status("Connecting to your model server")
        return warm_up(client, model, system_prompt, tools)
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
