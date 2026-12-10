"""WhatsApp Desktop fast path: open a chat, write or rewrite the draft, send, in one call.

The generic UI Automation tools can do all of this too, but they need the AI to
make 6-8 separate decisions. This module knows WhatsApp's layout, so one tool
call does the whole job in about a second.
"""

from __future__ import annotations

import ctypes
import re
import subprocess
import time

import uiautomation as auto

from . import uia_tools as u
from .uia_tools import ToolError, _safe

COMPOSER_PREFIX = "Type a message"


APPS = ("WhatsApp", "WhatsApp Beta")  # both are WhatsApp.Root apps with the same layout


def _app_window(app: str) -> auto.Control | None:
    """The desktop window of WhatsApp or WhatsApp Beta (also when hidden in the tray), or None."""
    try:
        ctrl = u._window(app)
    except ToolError:
        return None
    hwnd = _safe(lambda: ctrl.NativeWindowHandle, 0)
    title = u._strip_count(_safe(lambda: ctrl.Name, ""))
    if not hwnd or title != app.lower() or u.process_name(hwnd) in u.BROWSERS:
        return None
    return ctrl


def running_apps() -> list[str]:
    return [app for app in APPS if _app_window(app) is not None]


def use_app(app: str) -> auto.Control:
    """Switch to WhatsApp or WhatsApp Beta: show it, bring it to the front, reset cached controls."""
    match = next((a for a in APPS if a.lower() == app.strip().lower()), None)
    if match is None:
        raise ToolError(f"Unknown app '{app}'. Use one of: {', '.join(APPS)}.")
    win = _app_window(match)
    if win is None:
        if match == "WhatsApp":
            return _window()
        raise ToolError(f"{match} isn't open. Open it once, then try again.")
    if _cache.get("app") != match:
        _cache.clear()
        _cache["app"] = match
    u.bring_to_front(win.NativeWindowHandle, match)
    _cache["win"] = win
    return win


def _window() -> auto.Control:
    """The WhatsApp window in use (WhatsApp or WhatsApp Beta); launches WhatsApp if none is open."""
    cached = _cache.get("win")
    if cached is not None and u._strip_count(_safe(lambda: cached.Name, "")) in ("whatsapp", "whatsapp beta"):
        return cached
    for attempt in range(40):
        for app in APPS:
            w = _app_window(app)
            if w is not None:
                if _cache.get("app") != app:
                    _cache.clear()
                    _cache["app"] = app
                if not ctypes.windll.user32.IsWindowVisible(w.NativeWindowHandle):  # hidden in the tray
                    u.bring_to_front(w.NativeWindowHandle, app)
                _cache["win"] = w
                return w
        if attempt == 0:
            subprocess.Popen(["powershell", "-NoProfile", "-Command", "Start-Process 'whatsapp:'"],
                             creationflags=subprocess.CREATE_NO_WINDOW)
        time.sleep(0.25)
    raise ToolError("WhatsApp Desktop did not open.")


_cache: dict[str, auto.Control] = {}
_home: dict[str, str] = {}  # contact -> the WhatsApp app their chat was found in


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


_CHAT_ROW = re.compile(r"\d{1,2}:\d{2}|\d{1,2}/\d{1,2}/\d{2,4}|yesterday|monday|tuesday|wednesday|thursday|friday|saturday|sunday",
                       re.IGNORECASE)


def _matching_rows(win: auto.Control, needle: str) -> list[tuple[int, str, auto.Control]]:
    """Result rows whose name contains the needle, best first. An existing chat (its row shows a
    time or date) beats a contact with no chat; a name that starts with the needle beats one that contains it."""
    found = []
    for ctrl, _ in u._walk(win, 60, 6000, 6.0):
        if _safe(lambda: ctrl.ControlTypeName, "") != "DataItemControl":
            continue
        name = _safe(lambda: ctrl.Name, "")
        low = name.lower()
        if needle not in low or ctrl.GetPattern(auto.PatternId.SelectionItemPattern) is None:
            continue
        rank = 0 if low.startswith(needle + " ") or low == needle else 1 if low.startswith(needle) else 2
        if not _CHAT_ROW.search(name):
            rank += 3  # a contact without a chat yet
        found.append((rank, name, ctrl))
    found.sort(key=lambda r: r[0])
    return found


def _button(win: auto.Control, label: str) -> auto.Control | None:
    for ctrl, _ in u._walk(win, 60, 6000, 4.0):
        if _safe(lambda: ctrl.ControlTypeName, "") == "ButtonControl" and _safe(lambda: ctrl.Name, "") == label:
            return ctrl
    return None


def _click(ctrl: auto.Control) -> None:
    """A real click at the control's centre (the window is in front: use_app checked that)."""
    _safe(lambda: ctrl.Click(simulateMove=False, waitTime=0.05), None)


def _show_all_chats(win: auto.Control) -> None:
    """Leave Archived / Status / a Favorites filter: the search must cover every chat and contact."""
    for label in ("Chats", "All"):
        button = _button(win, label)
        if button is not None:
            _click(button)
            time.sleep(0.15)
    _cache.pop("search", None)
    _cache.pop("composer", None)


def _search(win: auto.Control, contact: str) -> list[tuple[int, str, auto.Control]]:
    _composer_box, search = _edits(win, refresh=True)
    if search is None:
        raise ToolError("Couldn't find WhatsApp's search box. Is WhatsApp signed in?")
    u._paste_into(search, contact.strip())
    rows = []
    for _ in range(8):  # results usually appear within 0.3 s
        time.sleep(0.1)
        rows = _matching_rows(win, contact.strip().lower())
        if rows:
            break
    return rows


def open_chat(contact: str, force_search: bool = False) -> tuple[auto.Control, str]:
    """Make `contact`'s chat the open one. Returns (composer, chat name)."""
    win = _window()
    needle = contact.strip().lower()
    composer, _search_box_ = _edits(win)
    current = _chat_name(composer)
    if composer is not None and needle and needle in current.lower() and not force_search:
        return composer, current
    _show_all_chats(win)
    rows = _search(win, contact)
    if not rows:
        u._paste_into(_search_box(win), "")
        raise ToolError(f"No WhatsApp chat or contact matches '{contact}'.")
    _, row_name, row = rows[0]

    def opened() -> tuple[auto.Control, str] | None:
        for _ in range(8):
            time.sleep(0.08)
            box = _composer(win, refresh=True)
            chat = _chat_name(box).lower()
            if chat and (needle in chat or row_name.lower().startswith(chat)):
                return box, _chat_name(box)
        return None

    u.invoke(u._register(row))
    result = opened()
    if result is None:  # contacts without a chat only open on a real click
        _click(row)
        result = opened()
    if result is None:
        raise ToolError(f"Found '{row_name[:40]}' but its chat did not open.")
    return result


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


def _open_in_any_app(contact: str, app: str) -> tuple[auto.Control, str]:
    """Open the chat in the named app, else in whichever WhatsApp has that contact
    (the app in use first, then the others that are open)."""
    if app:
        use_app(app)
        return open_chat(contact)
    order = running_apps() or ["WhatsApp"]
    known = _home.get(contact.strip().lower())
    if known in order:  # found this person before: go straight there
        order.remove(known)
        order.insert(0, known)
    elif len(order) > 1:
        # Both are open: use the one where this person has an existing chat (best-ranked result).
        best = {}
        for name in order:
            try:
                win = use_app(name)
                _show_all_chats(win)
                rows = _search(win, contact)
                u._paste_into(_search_box(win), "")
                if rows:
                    best[name] = rows[0][0]
            except ToolError:
                continue
        if best:
            order = sorted(best, key=lambda n: (best[n], order.index(n)))
    errors = []
    for name in order:
        try:
            use_app(name)
            result = open_chat(contact)
            _home[contact.strip().lower()] = name
            return result
        except ToolError as exc:
            errors.append(f"{name}: {exc}")
    raise ToolError(" | ".join(errors))


def message(contact: str, text: str, send: bool, app: str = "") -> str:
    """Open `contact`'s chat (or stay in the current one if contact is empty), write `text`, optionally send.
    `app` is 'WhatsApp' or 'WhatsApp Beta'; empty = whichever has that contact."""
    if contact.strip():
        composer, chat = _open_in_any_app(contact, app)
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
    where = _cache.get("app", "WhatsApp")
    if send:
        return _send(_window(), composer, chat) + f" ({where})"
    return f"Draft ready in {chat}'s chat in {where}."


def send_current() -> str:
    win = _window()
    composer, _search = _edits(win)
    if composer is None:
        raise ToolError("No WhatsApp chat is open.")
    return _send(win, composer, _chat_name(composer))
