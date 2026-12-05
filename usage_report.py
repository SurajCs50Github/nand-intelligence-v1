"""Summarize the usage diary into docs/usage/summary.md (no command text, safe to share).

    python usage_report.py
"""

import datetime as dt
import os
import statistics
from collections import Counter, defaultdict

from nand.usage_diary import DIARY_FILE, load

# Rough category from the first words of a command; edit freely.
CATEGORIES = [
    ("messaging", ("message", "reply", "send", "text", "email", "whatsapp", "make it", "tell her", "tell him")),
    ("apps & windows", ("open", "close", "side by side", "focus on", "maximize", "minimize", "arrange")),
    ("writing", ("write", "type", "fix the grammar", "translate", "rewrite", "summarize")),
    ("system settings", ("dark mode", "light mode", "volume", "mute", "brightness", "power", "wallpaper", "icons")),
    ("modes & routines", ("presenting", "focus mode", "routine", "scene", "good night", "study", "undo")),
    ("questions", ("what", "how", "why", "show me", "which")),
]


def _cache_share(commands: list[dict]) -> str:
    inp = sum(e.get("input_tokens") or 0 for e in commands)
    cached = sum(e.get("cached_tokens") or 0 for e in commands)
    return f"{100 * cached / inp:.0f}%" if inp else "no data yet"


def category(command: str) -> str:
    low = command.lower()
    for name, keys in CATEGORIES:
        if any(k in low for k in keys):
            return name
    return "other"


def main() -> None:
    entries = load()
    commands = [e for e in entries if e["type"] == "command"]
    ratings = {e["ref"]: e for e in entries if e["type"] == "rating"}
    if not commands:
        print(f"No diary yet ({DIARY_FILE}). Use NAND, then run this again.")
        return

    by_day = defaultdict(list)
    for e in commands:
        by_day[e["when"][:10]].append(e)
    rated = [ratings[e["id"]]["good"] for e in commands if e["id"] in ratings]
    secs = [e["seconds"] for e in commands]
    sent_kb = [(e.get("bytes_sent") or 0) / 1024 for e in commands]
    cats = Counter(category(e["command"]) for e in commands)
    kinds: Counter = Counter()
    for e in commands:
        kinds.update(e.get("bytes_by_kind") or {})

    lines = [
        "# NAND usage diary: summary", "",
        f"Generated {dt.datetime.now():%Y-%m-%d %H:%M} from {len(commands)} commands over {len(by_day)} day(s). "
        "No command text is included.", "",
        "## Overall", "",
        "| Measure | Value |", "| --- | --- |",
        f"| Commands per active day (median) | {statistics.median(len(v) for v in by_day.values()):.0f} |",
        f"| Rated good | {sum(rated)}/{len(rated)} rated ({100 * sum(rated) / len(rated):.0f}%) |" if rated else "| Rated good | no ratings yet |",
        f"| Seconds per command (median / p90) | {statistics.median(secs):.1f} / {sorted(secs)[round(0.9 * (len(secs) - 1))]:.1f} |",
        f"| Data sent per command (median KB) | {statistics.median(sent_kb):.1f} |",
        f"| Prompt tokens re-used from cache | {_cache_share(commands)} |",
        "", "## What I used it for", "", "| Category | Commands | Rated good |", "| --- | --- | --- |",
    ]
    for cat, n in cats.most_common():
        cat_rated = [ratings[e["id"]]["good"] for e in commands if category(e["command"]) == cat and e["id"] in ratings]
        lines.append(f"| {cat} | {n} | {f'{sum(cat_rated)}/{len(cat_rated)}' if cat_rated else '-'} |")
    lines += ["", "## By day", "", "| Day | Commands | Median s | KB sent |", "| --- | --- | --- | --- |"]
    for day, es in sorted(by_day.items()):
        lines.append(f"| {day} | {len(es)} | {statistics.median(e['seconds'] for e in es):.1f} "
                     f"| {sum((e.get('bytes_sent') or 0) for e in es) / 1024:.0f} |")
    lines += ["", "## What left the computer (total KB, by kind)", "", "| Kind | KB |", "| --- | --- |"]
    lines += [f"| {k} | {n / 1024:.0f} |" for k, n in kinds.most_common()]
    bad_notes = [r["note"] for r in ratings.values() if not r["good"] and r.get("note")]
    if bad_notes:
        lines += ["", "## Why results were rated bad (my own notes)", ""] + [f"- {n}" for n in bad_notes]

    out = os.path.join(os.path.dirname(DIARY_FILE), "summary.md")
    with open(out, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print("\n".join(lines))
    print(f"\nSaved {out}")


if __name__ == "__main__":
    main()
