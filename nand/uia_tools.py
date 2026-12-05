"""Programmatic control of any Windows app through UI Automation.

The AI never guesses from pixels here. Every window exposes an accessibility
tree (buttons, text boxes, list items...). We read that tree, give each element
a short id (e1, e2, ...), and act on elements through their UI Automation
patterns: ValuePattern.SetValue to write text, InvokePattern.Invoke to press a
button, SelectionItemPattern.Select to pick a list item. Mouse clicks are only a
last-resort fallback, and the result says when one was used.
"""

from __future__ import annotations

import threading
import time

import uiautomation as auto

SELF_TITLE = "NAND Intelligence"  # our own command box; never acted on
ACTION_WAIT = 0.05  # seconds uiautomation waits after each action (default is 0.5)

_registry: dict[str, auto.Control] = {}
_next_id = 1
_lock = threading.Lock()

# Patterns we report and use, in the order invoke() tries them.
_PATTERNS = [
    ("invoke", auto.PatternId.InvokePattern),
    ("value", auto.PatternId.ValuePattern),
    ("toggle", auto.PatternId.TogglePattern),
    ("select", auto.PatternId.SelectionItemPattern),
    ("expand", auto.PatternId.ExpandCollapsePattern),
]

# Containers with no name and no actions are flattened out of tree dumps.
_LAYOUT_TYPES = {"GroupControl", "PaneControl", "CustomControl", "DocumentControl"}


class ToolError(Exception):
    """An error the agent should see and can recover from."""


# ---------------------------------------------------------------- helpers

def _register(ctrl: auto.Control) -> str:
    global _next_id
    with _lock:
        if len(_registry) > 20000:
            _registry.clear()
        eid = f"e{_next_id}"
        _next_id += 1
        _registry[eid] = ctrl
    return eid


def _element(eid: str) -> auto.Control:
    ctrl = _registry.get(str(eid).strip())
    if ctrl is None:
        raise ToolError(f"Unknown element id '{eid}'. Call read_window or find_elements again to get fresh ids.")
    return ctrl


def _safe(fn, default=""):
    try:
        return fn()
    except Exception:
        return default


def _clip(text: str, n: int) -> str:
    text = (text or "").replace("\r", " ").replace("\n", " ↵ ")
    return text if len(text) <= n else text[: n - 1] + "…"


def _patterns(ctrl: auto.Control) -> list[str]:
    found = []
    for label, pid in _PATTERNS:
        if _safe(lambda: ctrl.GetPattern(pid), None) is not None:
            found.append(label)
    return found


def _value(ctrl: auto.Control) -> str | None:
    vp = _safe(lambda: ctrl.GetPattern(auto.PatternId.ValuePattern), None)
    if vp is not None:
        return _safe(lambda: vp.Value, "")
    tp = _safe(lambda: ctrl.GetPattern(auto.PatternId.TextPattern), None)
    if tp is not None:
        return _safe(lambda: tp.DocumentRange.GetText(4000), "")
    return None


def _describe(ctrl: auto.Control, eid: str, pats: list[str] | None = None) -> str:
    ctype = _safe(lambda: ctrl.ControlTypeName, "?").replace("Control", "")
    name = _clip(_safe(lambda: ctrl.Name, ""), 90)
    aid = _safe(lambda: ctrl.AutomationId, "")
    pats = _patterns(ctrl) if pats is None else pats
    parts = [eid, ctype]
    if name:
        parts.append(f"'{name}'")
    if aid and not aid.isdigit() and len(aid) < 60:
        parts.append(f"id={aid}")
    if "value" in pats or ctype in ("Edit", "Document"):
        val = _value(ctrl)
        if val:
            parts.append(f"value='{_clip(val, 160)}'")
    if _safe(lambda: ctrl.HasKeyboardFocus, False):
        parts.append("(focused)")
    if pats:
        parts.append("[" + ",".join(pats) + "]")
    return " ".join(parts)


def _top_windows() -> list[auto.Control]:
    wins = []
    for w in auto.GetRootControl().GetChildren():
        title = _safe(lambda: w.Name, "")
        if not title or title == SELF_TITLE:
            continue
        if _safe(lambda: w.IsOffscreen, False) and _safe(lambda: w.ControlTypeName, "") != "WindowControl":
            continue
        wins.append(w)
    return wins


def _window(window: str | int) -> auto.Control:
    """Resolve a window by handle (number) or by a piece of its title."""
    text = str(window).strip()
    if text.isdigit():
        ctrl = auto.ControlFromHandle(int(text))
        if ctrl is None:
            raise ToolError(f"No window with handle {text}.")
        return ctrl
    needle = text.lower()
    matches = [w for w in _top_windows() if needle in _safe(lambda: w.Name, "").lower()]
    if not matches:
        titles = ", ".join(f"'{_safe(lambda: w.Name, '')}'" for w in _top_windows()[:25])
        raise ToolError(f"No open window title contains '{text}'. Open windows: {titles}")
    return matches[0]


def _walk(root: auto.Control, max_depth: int, max_nodes: int, time_limit: float, from_end: bool = False):
    """Depth-first walk yielding (control, depth). from_end=True visits the last children first
    (things at the bottom of a window, like a chat's message box, are reached much sooner)."""
    start = time.time()
    stack = [(root, 0)]
    seen = 0
    visited: set[tuple] = set()  # Chromium apps expose some subtrees twice
    while stack:
        ctrl, depth = stack.pop()
        rid = tuple(_safe(ctrl.GetRuntimeId, []) or ())
        if rid:
            if rid in visited:
                continue
            visited.add(rid)
        yield ctrl, depth
        seen += 1
        if seen >= max_nodes or time.time() - start > time_limit:
            return
        if depth >= max_depth:
            continue
        children = _safe(ctrl.GetChildren, [])
        for child in (children if from_end else reversed(children)):
            stack.append((child, depth + 1))


# ---------------------------------------------------------------- tools

def list_windows() -> str:
    lines = []
    for w in _top_windows():
        hwnd = _safe(lambda: w.NativeWindowHandle, 0)
        title = _clip(_safe(lambda: w.Name, ""), 100)
        ctype = _safe(lambda: w.ControlTypeName, "").replace("Control", "")
        framework = _safe(lambda: w.FrameworkId, "")
        lines.append(f"handle={hwnd} {ctype} '{title}' framework={framework}")
    fg = auto.GetForegroundWindow()
    return f"Foreground window handle: {fg}\n" + ("\n".join(lines) or "No windows found.")


def read_window(window: str, max_depth: int = 30, max_items: int = 250) -> str:
    """Dump the actionable / named parts of a window's accessibility tree."""
    root = _window(window)
    max_items = max(20, min(int(max_items), 600))
    out = [f"Window '{_clip(_safe(lambda: root.Name, ''), 80)}' handle={_safe(lambda: root.NativeWindowHandle, 0)}"]
    shown = 0
    for ctrl, depth in _walk(root, int(max_depth), max_nodes=4000, time_limit=12.0):
        if depth == 0:
            continue
        ctype = _safe(lambda: ctrl.ControlTypeName, "")
        name = _safe(lambda: ctrl.Name, "")
        pats = _patterns(ctrl)
        if ctype in _LAYOUT_TYPES and not name and not pats:
            continue  # flatten anonymous layout containers
        if ctype == "TextControl" and not name:
            continue
        out.append("  " * min(depth, 12) + _describe(ctrl, _register(ctrl), pats))
        shown += 1
        if shown >= max_items:
            out.append(f"... stopped at {max_items} elements; use find_elements to search for something specific.")
            break
    return "\n".join(out)


def find_elements(window: str, name_contains: str = "", control_type: str = "",
                  automation_id: str = "", max_results: int = 15) -> str:
    """Search a window's whole tree for elements matching name / type / automation id."""
    root = _window(window)
    needle = (name_contains or "").lower()
    want_type = (control_type or "").lower().replace("control", "")
    want_aid = (automation_id or "").lower()
    results = []
    for ctrl, depth in _walk(root, 60, max_nodes=8000, time_limit=15.0):
        if depth == 0:
            continue
        if needle and needle not in _safe(lambda: ctrl.Name, "").lower():
            continue
        if want_type and want_type != _safe(lambda: ctrl.ControlTypeName, "").lower().replace("control", ""):
            continue
        if want_aid and want_aid not in _safe(lambda: ctrl.AutomationId, "").lower():
            continue
        results.append(_describe(ctrl, _register(ctrl)))
        if len(results) >= int(max_results):
            break
    if not results:
        return "No matching elements. Try a shorter name, no control_type, or read_window to see what is there."
    return "\n".join(results)


def focus_window(window: str) -> str:
    win = _window(window)
    hwnd = _safe(lambda: win.NativeWindowHandle, 0)
    if hwnd:
        auto.ShowWindow(hwnd, auto.SW.Restore) if _safe(lambda: auto.IsIconic(hwnd), False) else None
        auto.SwitchToThisWindow(hwnd)
        auto.SetForegroundWindow(hwnd)
    _safe(win.SetFocus, False)
    time.sleep(0.2)
    return f"Focused '{_safe(lambda: win.Name, '')}'."


def _force_foreground(hwnd: int) -> bool:
    """Bring a window to the front even when Windows' focus-stealing protection objects."""
    import ctypes

    user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
    if user32.GetForegroundWindow() == hwnd:
        return True
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE
    me = kernel32.GetCurrentThreadId()
    fg_thread = user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), None)
    target_thread = user32.GetWindowThreadProcessId(hwnd, None)
    for _ in range(3):
        attached = [t for t in {fg_thread, target_thread} if t and t != me and user32.AttachThreadInput(me, t, True)]
        try:
            user32.keybd_event(0x12, 0, 0, 0)  # a bare Alt tap lifts the foreground lock
            user32.keybd_event(0x12, 0, 2, 0)
            user32.BringWindowToTop(hwnd)
            user32.SetForegroundWindow(hwnd)
        finally:
            for t in attached:
                user32.AttachThreadInput(me, t, False)
        time.sleep(0.05)
        if user32.GetForegroundWindow() == hwnd:
            return True
    return False


def _paste_into(ctrl: auto.Control, text: str) -> None:
    """Focus the element, select everything in it, and paste the text in one go.

    Keystrokes go to whatever window is in front, so this refuses to type unless
    the element's own window is in front and the element itself has focus.
    """
    top = _safe(ctrl.GetTopLevelControl, None)
    hwnd = _safe(lambda: top.NativeWindowHandle, 0) if top is not None else 0
    if not hwnd or not _force_foreground(hwnd):
        raise ToolError("Windows would not bring that app to the front, so nothing was typed. Try again, or click the app once.")
    if not _safe(ctrl.SetFocus, False):
        raise ToolError("Could not focus that text box, so nothing was typed.")
    time.sleep(0.06)
    focused = _safe(auto.GetFocusedControl, None)
    focused_pid = _safe(lambda: focused.ProcessId, -1) if focused is not None else -1
    if focused_pid != _safe(lambda: ctrl.ProcessId, -2):
        raise ToolError("Keyboard focus is not in that app, so nothing was typed.")
    previous = _safe(auto.GetClipboardText, "")
    try:
        auto.SendKeys("{Ctrl}a", interval=0.005, waitTime=0.02)
        if text:
            auto.SetClipboardText(text)
            auto.SendKeys("{Ctrl}v", interval=0.005, waitTime=0.12)
        else:
            auto.SendKeys("{Delete}", interval=0.005, waitTime=0.06)
    finally:
        if previous:
            _safe(lambda: auto.SetClipboardText(previous), False)


def set_text(element_id: str, text: str) -> str:
    """Replace an element's whole text with `text`, then read it back to confirm."""
    ctrl = _element(element_id)
    framework = _safe(lambda: ctrl.FrameworkId, "")
    method = None
    vp = _safe(lambda: ctrl.GetPattern(auto.PatternId.ValuePattern), None)
    # Web-based apps (Chromium / WebView2, e.g. WhatsApp, new Outlook) accept
    # SetValue on screen but their JavaScript never sees it, so Send stays
    # disabled. For those we paste instead, which the page treats as real input.
    if vp is not None and framework != "Chrome" and not _safe(lambda: vp.IsReadOnly, False):
        if _safe(lambda: vp.SetValue(text, waitTime=ACTION_WAIT), False):
            method = "ValuePattern.SetValue"
    readback = _value(ctrl)
    if method is None or (readback is not None and readback.strip() != text.strip()):
        _paste_into(ctrl, text)
        method = "focus + select all + paste"
        readback = _value(ctrl)
    shown = "(app does not report its text)" if readback is None else f"'{_clip(readback, 400)}'"
    return f"Wrote text via {method}. Element now reads: {shown}"


def invoke(element_id: str) -> str:
    """Press / activate an element through its UI Automation pattern."""
    ctrl = _element(element_id)
    label = _clip(_safe(lambda: ctrl.Name, ""), 60) or element_id
    attempts = [
        ("InvokePattern.Invoke", auto.PatternId.InvokePattern, lambda p: p.Invoke(waitTime=ACTION_WAIT)),
        ("SelectionItemPattern.Select", auto.PatternId.SelectionItemPattern, lambda p: p.Select(waitTime=ACTION_WAIT)),
        ("TogglePattern.Toggle", auto.PatternId.TogglePattern, lambda p: p.Toggle(waitTime=ACTION_WAIT)),
        ("ExpandCollapsePattern.Expand", auto.PatternId.ExpandCollapsePattern, lambda p: p.Expand(waitTime=ACTION_WAIT)),
        ("LegacyIAccessible.DoDefaultAction", auto.PatternId.LegacyIAccessiblePattern, lambda p: p.DoDefaultAction(waitTime=ACTION_WAIT)),
    ]
    if _safe(lambda: ctrl.FrameworkId, "") == "Chrome":
        # In web apps a select/toggle changes UIA state without firing the page's
        # click handler; the legacy default action dispatches a real click event.
        attempts.insert(1, attempts.pop(4))
    for name, pid, action in attempts:
        pattern = _safe(lambda: ctrl.GetPattern(pid), None)
        if pattern is None:
            continue
        try:
            action(pattern)
            return f"Activated '{label}' via {name}."
        except Exception as exc:  # try the next pattern
            last = exc
    # Last resort: a real click at the element's centre.
    rect = _safe(lambda: ctrl.BoundingRectangle, None)
    if rect is not None and rect.width() > 0 and rect.height() > 0:
        _safe(lambda: ctrl.Click(simulateMove=False, waitTime=ACTION_WAIT), None)
        return f"Activated '{label}' with a mouse click (no UI Automation pattern available)."
    raise ToolError(f"'{label}' supports no action pattern and has no on-screen position.")


def read_element(element_id: str) -> str:
    """Read an element's full text, plus its children's names (for message lists)."""
    ctrl = _element(element_id)
    lines = [_describe(ctrl, element_id)]
    val = _value(ctrl)
    if val:
        lines.append("Text: " + _clip(val, 3000))
    kids = []
    for child, depth in _walk(ctrl, 6, max_nodes=300, time_limit=5.0):
        if depth == 0:
            continue
        name = _safe(lambda: child.Name, "")
        if name:
            kids.append("  " * min(depth, 6) + _clip(name, 200))
        if len(kids) >= 80:
            break
    if kids:
        lines.append("Contents:\n" + "\n".join(kids))
    return "\n".join(lines)


def send_keys(keys: str) -> str:
    """Send keystrokes to the focused window, in uiautomation syntax."""
    auto.SendKeys(keys, waitTime=ACTION_WAIT)
    return f"Sent keys {keys!r} to the foreground window."
