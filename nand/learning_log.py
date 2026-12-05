"""The learning log: a dated entry each time something works, breaks or surprises you.

Entries are appended to docs/learning-log.md, which becomes the backbone of the
final report. Add entries three ways:
    python log.py surprise "WhatsApp ignores SetValue" "Text showed up but Send stayed grey."
    typing  "log: ..."  or  "log breaks: ..."  in the NAND command box (no AI call)
    automatically, when the eval harness finishes a run
"""

from __future__ import annotations

import datetime as dt
import os

PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOG_FILE = os.path.join(PROJECT_DIR, "docs", "learning-log.md")
KINDS = ("works", "breaks", "surprise", "decision", "measurement", "idea")

HEADER = """# NAND Intelligence: learning log

A dated entry each time something works, breaks or surprises me, plus decisions and measurements.
This log is the raw material for the final report.

| Kind | Use it when |
| --- | --- |
| works | Something worked, especially the first time |
| breaks | Something failed; what broke and what fixed it |
| surprise | Reality differed from what I expected |
| decision | I chose one approach over another, and why |
| measurement | A number from a benchmark or eval run |
| idea | Something to try later |

Add an entry: `python log.py <kind> "title" "details"`, or type `log <kind>: title` in the NAND command box.
"""


def add_entry(kind: str, title: str, details: str = "", when: dt.datetime | None = None) -> str:
    kind = kind.lower().strip()
    if kind not in KINDS:
        kind = "idea" if not kind else kind
    when = when or dt.datetime.now()
    os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)
    new_file = not os.path.exists(LOG_FILE)
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        if new_file:
            f.write(HEADER)
        f.write(f"\n## {when:%Y-%m-%d %H:%M} · {kind} · {title.strip()}\n")
        if details.strip():
            f.write(f"\n{details.strip()}\n")
    return f"Logged ({kind}): {title.strip()}"


def parse_command(text: str) -> tuple[str, str] | None:
    """'log: X' -> ('idea', 'X'); 'log breaks: X' -> ('breaks', 'X'). None if not a log command."""
    stripped = text.strip()
    if not stripped.lower().startswith("log"):
        return None
    head, sep, body = stripped.partition(":")
    if not sep or not body.strip():
        return None
    words = head.split()
    if words[0].lower() != "log" or len(words) > 2:
        return None
    kind = words[1].lower() if len(words) == 2 else "idea"
    return (kind if kind in KINDS else "idea"), body.strip()


def recent(n: int = 5) -> str:
    if not os.path.exists(LOG_FILE):
        return "The log is empty."
    with open(LOG_FILE, encoding="utf-8") as f:
        entries = [line.strip() for line in f if line.startswith("## ")]
    return "\n".join(e[3:] for e in entries[-n:]) or "The log is empty."
