"""WhatsApp Desktop fast path: open a chat, write or rewrite the draft, send, in one call.

The generic UI Automation tools can do all of this too, but they need the AI to
make 6-8 separate decisions. This module knows WhatsApp's layout, so one tool
call does the whole job in about a second.
"""

from __future__ import annotations

import subprocess
import time

import uiautomation as auto

from . import uia_tools as u
from .uia_tools import ToolError, _safe

COMPOSER_PREFIX = "Type a message"


def _window() -> auto.Control:
    """The WhatsApp Desktop window (title 'WhatsApp' or '(12) WhatsApp'); launches it if needed."""
    cached = _cache.get("win")
    if cached is not None and _safe(lambda: cached.Name, "").endswith("WhatsApp"):
        return cached
    for attempt in range(40):
        for w in u._top_windows():
            title = _safe(lambda: w.Name, "")
            if title == "WhatsApp" or (title.endswith(") WhatsApp") and title.startswith("(")):
                _cache["win"] = w
                return w
        if attempt == 0:
            subprocess.Popen(["powershell", "-NoProfile", "-Command", "Start-Process 'whatsapp:'"],
                             creationflags=subprocess.CREATE_NO_WINDOW)
        time.sleep(0.25)
    raise ToolError("WhatsApp Desktop did not open.")


_cache: dict[str, auto.Control] = {}


def _is_edit(ctrl: auto.Control | None) -> bool:
    return ctrl is not None and _safe(lambda: ctrl.ControlTypeName, "") == "EditControl"


def _composer(win: auto.Control, refresh: bool = False) -> auto.Control | None:
    """The message box. Cached; re-found (searching from the bottom of the window) when stale."""
    cached = _cache.get("composer")
    if not refresh and _is_edit(cached) and _safe(lambda: cached.Name, "").startswith(COMPOSER_PREFIX):
        return cached
    for ctrl, _ in u._walk(win, 60, 6000, 5.0, from_end=True):
        if _is_edit(ctrl) and _safe(lambda: ctrl.Name, "").startswith(COMPOSER_PREFIX):
            _cache["composer"] = ctrl
            return ctrl
    return None


def _search_box(win: auto.Control) -> auto.Control | None:
    """The chat search box (top-left). It loses its label when minimized, so it is 'the Edit that isn't the composer'."""
    cached = _cache.get("search")
    if _is_edit(cached) and not _safe(lambda: cached.Name, "").startswith(COMPOSER_PREFIX):
        return cached
    for ctrl, _ in u._walk(win, 60, 6000, 5.0):
        if _is_edit(ctrl) and not _safe(lambda: ctrl.Name, "").startswith(COMPOSER_PREFIX):
            _cache["search"] = ctrl
            return ctrl
    return None


def _edits(win: auto.Control, refresh: bool = False) -> tuple[auto.Control | None, auto.Control | None]:
    return _composer(win, refresh), _search_box(win)


def _chat_name(composer: auto.Control | None) -> str:
    name = _safe(lambda: composer.Name, "") if composer is not None else ""
    return name[len(COMPOSER_PREFIX):].removeprefix(" to ").strip()


def _text(ctrl: auto.Control) -> str:
    return (u._value(ctrl) or "").replace("\r", "").strip()


def _norm(text: str) -> str:
    return " ".join(text.replace("↵", " ").split())


def _landed(composer: auto.Control, text: str) -> bool:
    """True when the box holds exactly our text (whitespace-insensitive), or is empty when clearing."""
    now = _norm(_text(composer))
    want = _norm(text)
    return now == want or (bool(want) and now.startswith(want[:60]) and len(now) <= len(want) + 5)


def _matching_rows(win: auto.Control, needle: str) -> list[tuple[int, str, auto.Control]]:
    """Chat rows whose name contains the needle, best first (name starts with it > contains it)."""
    found = []
    for ctrl, _ in u._walk(win, 60, 6000, 6.0):
        if _safe(lambda: ctrl.ControlTypeName, "") != "DataItemControl":
            continue
        name = _safe(lambda: ctrl.Name, "")
        low = name.lower()
        if needle not in low or ctrl.GetPattern(auto.PatternId.SelectionItemPattern) is None:
            continue
        rank = 0 if low.startswith(needle + " ") or low == needle else 1 if low.startswith(needle) else 2
        found.append((rank, name, ctrl))
    found.sort(key=lambda r: r[0])
    return found


def open_chat(contact: str, force_search: bool = False) -> tuple[auto.Control, str]:
    """Make `contact`'s chat the open one. Returns (composer, chat name)."""
    win = _window()
    needle = contact.strip().lower()
    composer, search = _edits(win)
    current = _chat_name(composer)
    if composer is not None and needle and needle in current.lower() and not force_search:
        return composer, current
    if search is None:
        raise ToolError("Couldn't find WhatsApp's search box. Is WhatsApp signed in?")
    u._paste_into(search, contact.strip())
    rows = []
    for _ in range(4):  # results usually appear within 0.25 s
        time.sleep(0.1)
        rows = _matching_rows(win, needle)
        if rows:
            break
    if not rows:
        u._paste_into(search, "")
        raise ToolError(f"No WhatsApp chat matches '{contact}'.")
    _, row_name, row = rows[0]
    u.invoke(u._register(row))
    for _ in range(20):
        time.sleep(0.08)
        composer = _composer(win, refresh=True)
        chat = _chat_name(composer).lower()
        if chat and (needle in chat or row_name.lower().startswith(chat)):
            return composer, _chat_name(composer)
    raise ToolError(f"Found '{row_name[:40]}' but its chat did not open.")


def _send(win: auto.Control, composer: auto.Control, chat: str) -> str:
    button = None
    for _ in range(10):
        for ctrl, _ in u._walk(win, 60, 6000, 4.0, from_end=True):
            if _safe(lambda: ctrl.ControlTypeName, "") == "ButtonControl" and _safe(lambda: ctrl.Name, "") == "Send":
                button = ctrl
                break
        if button is not None:
            break
        time.sleep(0.1)
    if button is None:
        raise ToolError("There is no draft to send (WhatsApp shows no Send button).")
    u.invoke(u._register(button))
    for _ in range(20):
        time.sleep(0.1)
        if not _norm(_text(composer)):
            return f"Sent to {chat}."
    raise ToolError("Pressed Send, but the draft is still in the box; it may not have sent.")


def message(contact: str, text: str, send: bool) -> str:
    """Open `contact`'s chat (or stay in the current one if contact is empty), write `text`, optionally send."""
    if contact.strip():
        composer, chat = open_chat(contact)
    else:
        composer, _search = _edits(_window())
        chat = _chat_name(composer)
        if composer is None:
            raise ToolError("No WhatsApp chat is open; say who to message.")
    u._paste_into(composer, text)
    if not _landed(composer, text):
        time.sleep(0.15)  # give the page a moment to update its text
        if not _landed(composer, text):
            raise ToolError(f"The message box doesn't show the new text; it reads: '{_text(composer)[:150]}'")
    if send:
        return _send(_window(), composer, chat)
    return f"Draft ready in {chat}'s chat."


def send_current() -> str:
    win = _window()
    composer, _search = _edits(win)
    if composer is None:
        raise ToolError("No WhatsApp chat is open.")
    return _send(win, composer, _chat_name(composer))
