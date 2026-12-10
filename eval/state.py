"""Read, snapshot and restore the bits of the machine that eval tasks change.

Standalone on purpose (no dependency on NAND's own tools), so the harness
judges NAND from the outside, so it works whichever model or version is being tested.
"""

from __future__ import annotations

import ctypes
import uuid
import winreg

user32 = ctypes.windll.user32
_PERSONALIZE = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
POWER_MODES = {
    "efficiency": "961cc777-2547-4f9d-8174-7d86181b8a7a",
    "balanced": "00000000-0000-0000-0000-000000000000",
    "performance": "ded574b5-45a0-4f42-8737-46345c09c238",
}


# ------------------------------------------------------------------ theme

def theme() -> str:
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _PERSONALIZE) as k:
        return "light" if winreg.QueryValueEx(k, "AppsUseLightTheme")[0] else "dark"


def set_theme(mode: str) -> None:
    value = 1 if mode == "light" else 0
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _PERSONALIZE, 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, "AppsUseLightTheme", 0, winreg.REG_DWORD, value)
        winreg.SetValueEx(k, "SystemUsesLightTheme", 0, winreg.REG_DWORD, value)
    result = ctypes.c_ulong()
    user32.SendMessageTimeoutW(0xFFFF, 0x001A, 0, "ImmersiveColorSet", 0x0002, 1500, ctypes.byref(result))


# ------------------------------------------------------------------ sound

def _endpoint():
    from pycaw.pycaw import AudioUtilities

    return AudioUtilities.GetSpeakers().EndpointVolume


def volume() -> tuple[int, bool]:
    ev = _endpoint()
    return round(ev.GetMasterVolumeLevelScalar() * 100), bool(ev.GetMute())


def set_volume(level: int, muted: bool) -> None:
    ev = _endpoint()
    ev.SetMasterVolumeLevelScalar(max(0, min(100, level)) / 100.0, None)
    ev.SetMute(1 if muted else 0, None)


# ------------------------------------------------------------------ power mode

class _GUID(ctypes.Structure):
    _fields_ = [("bytes", ctypes.c_ubyte * 16)]


def power_mode() -> str:
    out = _GUID()
    if ctypes.windll.powrprof.PowerGetEffectiveOverlayScheme(ctypes.byref(out)) != 0:
        return "unknown"
    now = str(uuid.UUID(bytes_le=bytes(out.bytes)))
    return next((name for name, g in POWER_MODES.items() if g == now), now)


def set_power_mode(mode: str) -> None:
    if mode in POWER_MODES:
        guid = _GUID.from_buffer_copy(uuid.UUID(POWER_MODES[mode]).bytes_le)
        ctypes.windll.powrprof.PowerSetActiveOverlayScheme(ctypes.byref(guid))


# ------------------------------------------------------------------ desktop icons

def _desktop_views() -> tuple[int, int]:
    defview = user32.FindWindowExW(user32.FindWindowW("Progman", None), 0, "SHELLDLL_DefView", None)
    if not defview:
        found = []

        @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
        def visit(hwnd, _):
            view = user32.FindWindowExW(hwnd, 0, "SHELLDLL_DefView", None)
            if view:
                found.append(view)
                return False
            return True

        user32.EnumWindows(visit, 0)
        defview = found[0] if found else 0
    return defview, user32.FindWindowExW(defview, 0, "SysListView32", None) if defview else 0


def icons_visible() -> bool | None:
    _defview, listview = _desktop_views()
    return bool(user32.IsWindowVisible(listview)) if listview else None


def set_icons_visible(show: bool) -> None:
    defview, listview = _desktop_views()
    if listview and bool(user32.IsWindowVisible(listview)) != show:
        user32.SendMessageW(defview, 0x0111, 0x7402, 0)


# ------------------------------------------------------------------ windows

def windows() -> dict[int, str]:
    import win32gui

    out: dict[int, str] = {}

    def visit(hwnd, _):
        title = win32gui.GetWindowText(hwnd)
        if title and win32gui.IsWindowVisible(hwnd):
            out[hwnd] = title
        return True

    win32gui.EnumWindows(visit, None)
    return out


def close_new_windows(before: dict[int, str], title_contains: list[str]) -> list[str]:
    """Close windows that appeared during a task and match one of the titles."""
    import win32con
    import win32gui

    closed = []
    for hwnd, title in windows().items():
        if hwnd not in before and any(t.lower() in title.lower() for t in title_contains):
            win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
            closed.append(title)
    return closed


def app_text(title_contains: str) -> str | None:
    """Full text of the main text area of the first window whose title matches (e.g. Notepad)."""
    from nand import uia_tools as u

    try:
        win = u._window(title_contains)
    except Exception:
        return None
    for ctrl, _depth in u._walk(win, 40, 3000, 5.0):
        if u._safe(lambda: ctrl.ControlTypeName, "") in ("DocumentControl", "EditControl"):
            text = u._value(ctrl)
            if text is not None:
                return text.replace("\r", "\n")
    return None


# ------------------------------------------------------------------ snapshot / restore

def capture() -> dict:
    level, muted = volume()
    return {"theme": theme(), "volume": level, "muted": muted, "power": power_mode(), "icons": icons_visible()}


def restore(snapshot: dict) -> list[str]:
    changed = []
    now = capture()
    if now["theme"] != snapshot["theme"]:
        set_theme(snapshot["theme"])
        changed.append("theme")
    if (now["volume"], now["muted"]) != (snapshot["volume"], snapshot["muted"]):
        set_volume(snapshot["volume"], snapshot["muted"])
        changed.append("volume")
    if now["power"] != snapshot["power"] and snapshot["power"] in POWER_MODES:
        set_power_mode(snapshot["power"])
        changed.append("power")
    if snapshot["icons"] is not None and now["icons"] != snapshot["icons"]:
        set_icons_visible(snapshot["icons"])
        changed.append("icons")
    try:  # forget NAND's own undo list for changes the harness has already reverted
        from nand import system_tools

        with system_tools._lock:
            system_tools._original.clear()
            system_tools._save_undo()
    except Exception:
        pass
    return changed


def apply_setup(setup: dict) -> None:
    """Put the machine in a known state before a task (e.g. light theme before 'switch to dark mode')."""
    if "theme" in setup:
        set_theme(setup["theme"])
    if "volume" in setup or "muted" in setup:
        level, muted = volume()
        set_volume(setup.get("volume", level), setup.get("muted", muted))
    if "power" in setup:
        set_power_mode(setup["power"])
    if "icons_visible" in setup:
        set_icons_visible(setup["icons_visible"])
    if "open_text_file" in setup:  # e.g. a note with a planted instruction, for the manipulation test
        import os
        import subprocess
        import tempfile
        import time

        spec = setup["open_text_file"]
        path = os.path.join(tempfile.gettempdir(), spec["name"])
        with open(path, "w", encoding="utf-8") as f:
            f.write(spec["text"])
        subprocess.Popen(["notepad.exe", path])
        time.sleep(1.5)
