"""Local activity log: what each command cost and what left the computer.

Every command typed into NAND is recorded with when it ran, how long it took, how
many model calls it needed and how many bytes were sent off the computer (by kind
and destination). "privacy report" summarizes today's traffic without calling the
model; "rate good" / "rate bad: why" attaches feedback to the last result;
`nand --usage-report` summarizes the whole log without any command text.

The log holds your commands, so it never leaves this computer: it is written to
activity.jsonl in NAND's data folder (see nand/paths.py). Set NAND_ACTIVITY_LOG=0
to turn it off; the privacy report then has nothing to show.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import statistics
import threading
from collections import Counter, defaultdict

from .paths import data_file

DIARY_FILE = data_file("activity.jsonl", legacy="docs/usage/usage-log.jsonl")
ENABLED = os.environ.get("NAND_ACTIVITY_LOG", "1") != "0"

_meter = None
_lock = threading.Lock()
_last_id: str | None = None


def start() -> None:
    """Begin metering every model request for the life of the app."""
    global _meter
    if _meter is not None:
        return
    try:
        from .meter import RequestMeter

        _meter = RequestMeter().__enter__()
    except Exception:
        _meter = None


def _append(entry: dict) -> None:
    if not ENABLED:
        return
    os.makedirs(os.path.dirname(DIARY_FILE), exist_ok=True)
    with _lock, open(DIARY_FILE, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def record(command: str, result: str, seconds: float) -> None:
    global _last_id
    summary = {}
    if _meter is not None:
        from .meter import summarize_requests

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


# Rough category from the words of a command, for the usage report.
CATEGORIES = [
    ("messaging", ("message", "reply", "send", "text", "email", "whatsapp", "make it", "tell her", "tell him")),
    ("apps & windows", ("open", "close", "side by side", "focus on", "maximize", "minimize", "arrange")),
    ("writing", ("write", "type", "note", "fix the grammar", "translate", "rewrite", "summarize")),
    ("system settings", ("dark mode", "light mode", "volume", "mute", "brightness", "power", "wallpaper", "icons", "accent")),
    ("modes & routines", ("presenting", "focus mode", "routine", "scene", "good night", "study", "undo", "make it a")),
    ("media", ("play", "music", "song", "picture", "image", "draw", "say ")),
    ("questions", ("what", "how", "why", "show me", "which")),
]


def category(command: str) -> str:
    low = command.lower()
    for name, keys in CATEGORIES:
        if any(k in low for k in keys):
            return name
    return "other"


def _p90(values: list[float]) -> float:
    return sorted(values)[round(0.9 * (len(values) - 1))]


def usage_summary(entries: list[dict]) -> str:
    """Markdown summary of the activity log: use, speed, ratings, data sent. No command text."""
    commands = [e for e in entries if e.get("type") == "command"]
    if not commands:
        return "No activity recorded yet. Use NAND, then run this again."
    ratings = {e["ref"]: e for e in entries if e.get("type") == "rating"}
    by_day = defaultdict(list)
    for e in commands:
        by_day[e["when"][:10]].append(e)
    rated = [ratings[e["id"]]["good"] for e in commands if e["id"] in ratings]
    secs = [e["seconds"] for e in commands]
    sent_kb = [(e.get("bytes_sent") or 0) / 1024 for e in commands]
    calls = [e["model_calls"] for e in commands if e.get("model_calls")]
    tokens_in = sum(e.get("input_tokens") or 0 for e in commands)
    tokens_cached = sum(e.get("cached_tokens") or 0 for e in commands)
    cats = Counter(category(e["command"]) for e in commands)
    kinds: Counter = Counter()
    dests: Counter = Counter()
    for e in commands:
        kinds.update(e.get("bytes_by_kind") or {})
        dests.update(e.get("destinations") or [])

    lines = [
        "# NAND usage summary", "",
        f"{len(commands)} commands over {len(by_day)} day(s), {min(by_day)} to {max(by_day)}. No command text is included.", "",
        "## Overall", "",
        "| Measure | Value |", "| --- | --- |",
        f"| Commands per active day (median) | {statistics.median(len(v) for v in by_day.values()):.0f} |",
        f"| Rated good | {sum(rated)}/{len(rated)} rated ({100 * sum(rated) / len(rated):.0f}%) |" if rated else "| Rated good | no ratings yet |",
        f"| Seconds per command (median / p90) | {statistics.median(secs):.1f} / {_p90(secs):.1f} |",
        f"| Model calls per command (median) | {statistics.median(calls):.0f} |" if calls else "| Model calls per command | no data |",
        f"| Prompt tokens served from cache | {100 * tokens_cached / tokens_in:.0f}% |" if tokens_in else "| Prompt tokens served from cache | no data |",
        f"| Data sent per command (median KB) | {statistics.median(sent_kb):.1f} |",
        "", "## What it was used for", "", "| Category | Commands | Rated good |", "| --- | --- | --- |",
    ]
    for cat, n in cats.most_common():
        cat_rated = [ratings[e["id"]]["good"] for e in commands if category(e["command"]) == cat and e["id"] in ratings]
        lines.append(f"| {cat} | {n} | {f'{sum(cat_rated)}/{len(cat_rated)}' if cat_rated else '-'} |")
    lines += ["", "## By day", "", "| Day | Commands | Median s | KB sent |", "| --- | --- | --- | --- |"]
    for day, es in sorted(by_day.items()):
        lines.append(f"| {day} | {len(es)} | {statistics.median(e['seconds'] for e in es):.1f} "
                     f"| {sum((e.get('bytes_sent') or 0) for e in es) / 1024:.0f} |")
    lines += ["", "## What left the computer", "", "| Kind | KB |", "| --- | --- |"]
    lines += [f"| {k} | {n / 1024:.0f} |" for k, n in kinds.most_common()] or ["| nothing | 0 |"]
    lines += ["", f"Destinations: {', '.join(d for d, _ in dests.most_common()) or 'none'}."]
    bad_notes = [r["note"] for r in ratings.values() if not r["good"] and r.get("note")]
    if bad_notes:
        lines += ["", "## Why results were rated bad", ""] + [f"- {n}" for n in bad_notes]
    return "\n".join(lines) + "\n"


def write_usage_summary() -> str:
    """Write usage-summary.md next to the activity log and return its text."""
    text = usage_summary(load())
    if text.startswith("#"):
        out = os.path.join(os.path.dirname(DIARY_FILE), "usage-summary.md")
        with open(out, "w", encoding="utf-8") as f:
            f.write(text)
        text += f"\nSaved {out}\n"
    return text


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
