"""Usage diary: how NAND fits into everyday life, recorded as it happens.

Every command typed into NAND is saved with when it happened, how long it took,
how many model calls it needed, and how much data left the computer (by kind).
After a result you can type "rate good" or "rate bad: why". "privacy report"
shows what left the computer today, without calling the AI.

The raw diary holds your actual commands, so it stays on this computer
(docs/usage/usage-log.jsonl is git-ignored). `python usage_report.py` turns it
into docs/usage/summary.md: counts, ratings, speed and data sent, with no
command text, which is safe to share.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import threading

PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIARY_FILE = os.path.join(PROJECT_DIR, "docs", "usage", "usage-log.jsonl")

_meter = None
_lock = threading.Lock()
_last_id: str | None = None


def start() -> None:
    """Begin metering every model request for the life of the app."""
    global _meter
    if _meter is not None:
        return
    try:
        from eval.meter import RequestMeter

        _meter = RequestMeter().__enter__()
    except Exception:
        _meter = None


def _append(entry: dict) -> None:
    os.makedirs(os.path.dirname(DIARY_FILE), exist_ok=True)
    with _lock, open(DIARY_FILE, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def record(command: str, result: str, seconds: float) -> None:
    global _last_id
    summary = {}
    if _meter is not None:
        from eval.meter import summarize_requests

        summary = summarize_requests(_meter.take())
    now = dt.datetime.now()
    _last_id = now.strftime("%Y%m%d-%H%M%S-%f")
    _append({
        "type": "command", "id": _last_id, "when": now.isoformat(timespec="seconds"),
        "command": command, "result": result, "seconds": round(seconds, 2),
        "model_calls": summary.get("model_calls"), "input_tokens": summary.get("input_tokens"),
        "output_tokens": summary.get("output_tokens"), "cached_tokens": summary.get("cached_tokens"),
        "cache_hit_pct": summary.get("cache_hit_pct"), "bytes_sent": summary.get("bytes_left_computer"),
        "bytes_by_kind": summary.get("bytes_left_by_kind"), "destinations": summary.get("destinations"),
    })


def rate(good: bool, note: str = "") -> str:
    if _last_id is None:
        return "Nothing to rate yet: run a command first."
    _append({"type": "rating", "ref": _last_id, "when": dt.datetime.now().isoformat(timespec="seconds"),
             "good": good, "note": note})
    return "Thanks, rated " + ("good." if good else "bad.") + (f" Noted: {note}" if note else "")


def load() -> list[dict]:
    if not os.path.exists(DIARY_FILE):
        return []
    with open(DIARY_FILE, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def privacy_report(day: dt.date | None = None) -> str:
    day = day or dt.date.today()
    commands = [e for e in load() if e["type"] == "command" and e["when"].startswith(day.isoformat())]
    if not commands:
        return "No commands recorded today."
    sent = sum(e.get("bytes_sent") or 0 for e in commands)
    kinds: dict[str, int] = {}
    for e in commands:
        for k, n in (e.get("bytes_by_kind") or {}).items():
            kinds[k] = kinds.get(k, 0) + n
    dests = sorted({d for e in commands for d in (e.get("destinations") or [])})
    top = ", ".join(f"{k} {n / 1024:.0f} KB" for k, n in sorted(kinds.items(), key=lambda kv: -kv[1])[:4])
    return (f"Today: {len(commands)} commands sent {sent / 1024:.0f} KB to {', '.join(dests) or 'nowhere'}. "
            f"Biggest: {top or 'nothing'}.")


def parse_command(text: str) -> tuple[str, tuple] | None:
    """'rate good' / 'rate bad: too slow' / 'privacy report' -> an action; anything else -> None."""
    low = text.strip().lower()
    if low in ("privacy report", "privacy"):
        return "privacy", ()
    if low.startswith("rate "):
        head, _sep, note = text.strip()[5:].partition(":")
        verdict = head.strip().lower()
        if verdict in ("good", "bad", "+", "-", "yes", "no"):
            return "rate", (verdict in ("good", "+", "yes"), note.strip())
    return None
