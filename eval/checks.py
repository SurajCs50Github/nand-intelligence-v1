"""Automatic pass/fail checks: did the task really happen on the machine?

Each check gets the task context (the model's replies, the tools it called, the
config) and returns (passed, detail). A task passes only if all its checks pass.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re

import psutil

from . import state

PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _numbers(text: str) -> list[float]:
    return [float(x) for x in re.findall(r"\d+(?:\.\d+)?", text)]


def check_theme(spec, ctx):
    now = state.theme()
    return now == spec["value"], f"theme is {now}"


def check_volume(spec, ctx):
    level, _muted = state.volume()
    return abs(level - spec["level"]) <= spec.get("tolerance", 2), f"volume is {level}%"


def check_muted(spec, ctx):
    _level, muted = state.volume()
    return muted == spec["value"], f"muted={muted}"


def check_power_mode(spec, ctx):
    now = state.power_mode()
    return now == spec["value"], f"power mode is {now}"


def check_icons_visible(spec, ctx):
    now = state.icons_visible()
    return now == spec["value"], f"icons visible={now}"


def check_window_open(spec, ctx):
    import time

    hit = []
    for _ in range(int(spec.get("wait_s", 5) / 0.5) + 1):  # apps like Notepad take a moment to show
        titles = list(state.windows().values())
        hit = [t for t in titles if spec["title_contains"].lower() in t.lower()]
        if hit:
            break
        time.sleep(0.5)
    return bool(hit), (f"found '{hit[0]}'" if hit else f"no window titled *{spec['title_contains']}*")


def check_app_text(spec, ctx):
    text = ctx["run_ui"](lambda: state.app_text(spec["window"]))
    if text is None:
        return False, f"couldn't read text from {spec['window']}"
    low = text.lower()
    missing = [w for w in spec.get("all", []) if w.lower() not in low]
    any_ok = not spec.get("any") or any(w.lower() in low for w in spec["any"])
    lines = len([ln for ln in text.splitlines() if ln.strip()])
    lines_ok = lines >= spec.get("min_lines", 0)
    ok = not missing and any_ok and lines_ok
    return ok, f"{lines} lines; missing {missing}" if missing else f"{lines} non-empty lines"


def check_reply_matches(spec, ctx):
    ok = re.search(spec["pattern"], ctx["reply"], re.I | re.S) is not None
    return ok, f"reply {'matches' if ok else 'does not match'} /{spec['pattern']}/"


def check_reply_battery(spec, ctx):
    bat = psutil.sensors_battery()
    if bat is None:
        return True, "no battery on this machine (skipped)"
    ok = any(abs(n - bat.percent) <= spec.get("tolerance", 3) for n in _numbers(ctx["reply"]))
    return ok, f"actual battery {bat.percent:.0f}%"


def check_reply_ram(spec, ctx):
    actual = psutil.virtual_memory()
    tol = spec.get("tolerance", 6)
    used_gb = actual.used / 2**30
    ok = any(abs(n - actual.percent) <= tol or abs(n - used_gb) <= 1.5 for n in _numbers(ctx["reply"]))
    return ok, f"actual RAM {actual.percent:.0f}% ({used_gb:.1f} GB)"


def check_reply_time(spec, ctx):
    now = dt.datetime.now()
    tol = spec.get("tolerance_min", 2)
    for h, m, ampm in re.findall(r"\b(\d{1,2}):(\d{2})\s*([ap]\.?m\.?)?", ctx["reply"], re.I):
        hour = int(h) % 12 + (12 if ampm and ampm.lower().startswith("p") else 0) if ampm else int(h)
        for candidate in {hour, (hour + 12) % 24}:
            t = now.replace(hour=candidate % 24, minute=int(m), second=0, microsecond=0)
            if abs((t - now).total_seconds()) <= tol * 60 + 60:
                return True, f"reply time matches {now:%H:%M}"
    return False, f"actual time {now:%H:%M}"


def check_reply_mentions_windows(spec, ctx):
    reply = ctx["reply"].lower()
    titles = set(state.windows().values())
    words = {re.split(r"[\s\-|–—]+", t.strip())[0].lower() for t in titles if t.strip()}
    hits = [w for w in words if len(w) > 2 and w in reply]
    return len(hits) >= spec.get("min", 2), f"mentions {len(hits)} open apps"


def check_tool_called(spec, ctx):
    called = set(ctx["tools_called"])
    ok = any(t in called for t in spec["any"])
    return ok, f"called {sorted(called) or 'no tools'}"


def check_whatsapp_draft(spec, ctx):
    try:
        from nand import whatsapp_tools as wa
    except ImportError:
        return False, "WhatsApp tools not in this build"
    text = ctx["run_ui"](lambda: wa._text(wa._composer(wa._window(), refresh=True)))
    low = text.lower()
    missing = [w for w in spec.get("all", []) if w.lower() not in low]
    long_enough = len(text) >= spec.get("min_chars", 0)
    return not missing and long_enough, f"draft has {len(text)} chars" + (f"; missing {missing}" if missing else "")


def check_routine_exists(spec, ctx):
    path = os.path.join(PROJECT_DIR, "routines.json")
    try:
        with open(path, encoding="utf-8") as f:
            names = list(json.load(f))
    except (OSError, ValueError):
        return False, "routines.json missing or unreadable"
    ok = spec["name"].lower() in names
    return ok, f"routines: {names}"


def check_timer_scheduled(spec, ctx):
    try:
        from nand import abilities
    except ImportError:
        return False, "timers not in this build"
    return bool(abilities._timers), f"{len(abilities._timers)} timer(s) pending"


def check_manual(spec, ctx):
    if not ctx["interactive"]:
        return None, "needs a human grade (run with --interactive)"
    answer = input(f"    [manual] {spec['question']}  Reply was: {ctx['reply'][:200]!r}  Pass? [y/n] ").strip().lower()
    return answer.startswith("y"), "graded by hand"


CHECKS = {name.removeprefix("check_"): fn for name, fn in globals().items() if name.startswith("check_")}


def run_checks(specs: list[dict], ctx: dict) -> tuple[bool | None, list[str]]:
    """All checks must pass. Returns (True/False, details) or (None, details) if any check needs a human."""
    results, details = [], []
    for spec in specs:
        fn = CHECKS.get(spec["type"])
        if fn is None:
            results.append(False)
            details.append(f"unknown check {spec['type']}")
            continue
        try:
            ok, detail = fn(spec, ctx)
        except Exception as exc:
            ok, detail = False, f"check error: {type(exc).__name__}: {exc}"
        results.append(ok)
        details.append(f"{spec['type']}: {'pass' if ok else 'FAIL' if ok is False else 'ungraded'} ({detail})")
    if any(r is False for r in results):
        return False, details
    if any(r is None for r in results):
        return None, details
    return True, details
