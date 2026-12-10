"""NAND's 'whole computer' abilities, the ones you can reshape by talking.

Routines: named multi-step recipes saved in routines.json (edit by voice or by hand).
Scenes: snapshots of the whole vibe (wallpaper, theme, sound, power, open apps) in scenes.json.
Timers: run any command later ("in 10 minutes ...", "at 7:30 ...").
Window choreography: tile, stack, focus, maximise, minimise app windows.
Eyes: screenshot + vision model answers questions about the screen.
Clipboard brain, ghost typing (letter-by-letter into the app you were using), and a voice.
"""

from __future__ import annotations

import base64
import ctypes
import datetime as dt
import io
import json
import os
import subprocess
import threading
import time
from ctypes import wintypes

import psutil

from . import system_tools as st
from .paths import data_file
from .uia_tools import SELF_TITLE, ToolError

user32 = ctypes.windll.user32
ROUTINES_FILE = data_file("routines.json")
SCENES_FILE = data_file("scenes.json")

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(1)  # real pixel coordinates for window moves and screenshots
except Exception:
    pass


# ------------------------------------------------------------------ files you can edit

STARTER_ROUTINES = {
    "good night": ["switch to dark mode", "set the volume to 5", "set power mode to efficiency", "say: good night"],
    "study time": ["focus mode for 25 minutes, closing WhatsApp and Spotify if they are open", "say: study mode on, good luck"],
}


def _read(path: str, default: dict) -> dict:
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        _write(path, default)
        return dict(default)
    except ValueError as exc:
        raise ToolError(f"{os.path.basename(path)} has a typo (not valid JSON): {exc}") from exc


def _write(path: str, data: dict) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def _key(name: str) -> str:
    return " ".join(name.lower().split())


# ------------------------------------------------------------------ routines

def routine_names() -> list[str]:
    try:
        return list(_read(ROUTINES_FILE, STARTER_ROUTINES))
    except ToolError:
        return []


def save_routine(name: str, steps: list[str]) -> str:
    steps = [s.strip() for s in steps if s and s.strip()]
    if not steps:
        raise ToolError("A routine needs at least one step.")
    data = _read(ROUTINES_FILE, STARTER_ROUTINES)
    existed = _key(name) in data
    data[_key(name)] = steps
    _write(ROUTINES_FILE, data)
    return f"{'Updated' if existed else 'Saved'} routine '{_key(name)}' with {len(steps)} steps. Say '{_key(name)}' to run it."


def list_routines() -> str:
    data = _read(ROUTINES_FILE, STARTER_ROUTINES)
    if not data:
        return "No routines yet."
    return "\n".join(f"{name}: " + " → ".join(steps) for name, steps in data.items()) + f"\n(File: {ROUTINES_FILE})"


def run_routine(name: str) -> str:
    data = _read(ROUTINES_FILE, STARTER_ROUTINES)
    steps = data.get(_key(name))
    if steps is None:
        close = [n for n in data if _key(name) in n or n in _key(name)]
        if len(close) == 1:
            name, steps = close[0], data[close[0]]
        else:
            raise ToolError(f"No routine called '{name}'. Routines: {', '.join(data) or 'none'}.")
    numbered = "\n".join(f"{i}. {s}" for i, s in enumerate(steps, 1))
    return f"Routine '{_key(name)}'. Carry out these steps now, in order, with your tools:\n{numbered}"


def delete_routine(name: str) -> str:
    data = _read(ROUTINES_FILE, STARTER_ROUTINES)
    if data.pop(_key(name), None) is None:
        raise ToolError(f"No routine called '{name}'.")
    _write(ROUTINES_FILE, data)
    return f"Deleted routine '{_key(name)}'."


# ------------------------------------------------------------------ scenes

_SKIP_APPS = {"explorer.exe", "python.exe", "pythonw.exe", "applicationframehost.exe", "textinputhost.exe",
              "searchhost.exe", "startmenuexperiencehost.exe", "shellexperiencehost.exe", "systemsettings.exe"}


def _open_apps() -> list[dict]:
    import win32gui
    import win32process

    apps: dict[str, dict] = {}

    def visit(hwnd, _):
        title = win32gui.GetWindowText(hwnd)
        if not title or title == SELF_TITLE or not win32gui.IsWindowVisible(hwnd):
            return True
        try:
            proc = psutil.Process(win32process.GetWindowThreadProcessId(hwnd)[1])
            exe, pname = proc.exe(), proc.name().lower()
        except (psutil.Error, OSError):
            return True
        if pname not in _SKIP_APPS and exe not in apps:
            apps[exe] = {"name": pname.removesuffix(".exe"), "exe": exe}
        return True

    win32gui.EnumWindows(visit, None)
    return list(apps.values())


def save_scene(name: str, include_apps: bool = True) -> str:
    vol, muted = st._volume_state()
    scene = {
        "wallpaper": st._current_wallpaper(),
        "theme": "light" if st._theme_is_light() else "dark",
        "volume": vol, "muted": muted,
        "brightness": st._brightness(),
        "power": st._power_mode_now(),
        "apps": _open_apps() if include_apps else [],
        "saved": dt.datetime.now().isoformat(timespec="minutes"),
    }
    data = _read(SCENES_FILE, {})
    data[_key(name)] = scene
    _write(SCENES_FILE, data)
    apps = ", ".join(a["name"] for a in scene["apps"]) or "no apps"
    return f"Saved scene '{_key(name)}': {scene['theme']} theme, volume {vol}%, {scene['power']} power, apps: {apps}."


def _launch(app: dict) -> bool:
    exe, name = app.get("exe", ""), app.get("name", "")
    if "whatsapp" in name.lower():
        subprocess.Popen(["powershell", "-NoProfile", "-Command", "Start-Process 'whatsapp:'"], creationflags=subprocess.CREATE_NO_WINDOW)
        return True
    try:
        if "WindowsApps" in exe:
            subprocess.Popen(["powershell", "-NoProfile", "-Command", f"Start-Process '{name}'"], creationflags=subprocess.CREATE_NO_WINDOW)
        else:
            subprocess.Popen([exe], creationflags=subprocess.DETACHED_PROCESS)
        return True
    except OSError:
        return False


def load_scene(name: str) -> str:
    data = _read(SCENES_FILE, {})
    scene = data.get(_key(name))
    if scene is None:
        raise ToolError(f"No scene called '{name}'. Scenes: {', '.join(data) or 'none'}.")
    done = []
    for label, fn in [
        ("wallpaper", lambda: scene.get("wallpaper") and st.set_wallpaper(scene["wallpaper"])),
        ("theme", lambda: st.set_theme(scene["theme"])),
        ("sound", lambda: st.set_volume(scene.get("volume"), scene.get("muted"))),
        ("brightness", lambda: scene.get("brightness") is not None and st.set_brightness(scene["brightness"])),
        ("power", lambda: scene.get("power") in st.POWER_MODES and st.set_power_mode(scene["power"])),
    ]:
        try:
            fn()
            done.append(label)
        except Exception:
            pass
    running = {(p.info["exe"] or "").lower() for p in psutil.process_iter(["exe"])}
    launched = [a["name"] for a in scene.get("apps", []) if a.get("exe", "").lower() not in running and _launch(a)]
    return f"Loaded scene '{_key(name)}': set {', '.join(done)}" + (f"; opened {', '.join(launched)}." if launched else ".")


def list_scenes() -> str:
    data = _read(SCENES_FILE, {})
    return "\n".join(f"{n}: {s['theme']}, volume {s['volume']}%, {s['power']} power, apps {', '.join(a['name'] for a in s['apps']) or 'none'}"
                     for n, s in data.items()) or "No scenes yet."


# ------------------------------------------------------------------ timers

_runner = None  # set by the Agent: runs a command and reports the result
_timers: dict[int, tuple[threading.Timer, str, dt.datetime]] = {}
_next_timer = 1


def set_runner(fn) -> None:
    global _runner
    _runner = fn


def schedule_command(command: str, in_minutes: float | None = None, at_time: str | None = None) -> str:
    global _next_timer
    now = dt.datetime.now()
    if at_time:
        try:
            hh, mm = [int(x) for x in at_time.strip().lower().replace("am", "").replace("pm", "").split(":")]
        except ValueError as exc:
            raise ToolError("at_time must look like 07:30 or 19:30.") from exc
        if "pm" in at_time.lower() and hh < 12:
            hh += 12
        when = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
        if when <= now:
            when += dt.timedelta(days=1)
    elif in_minutes is not None:
        when = now + dt.timedelta(minutes=float(in_minutes))
    else:
        raise ToolError("Say when: in_minutes or at_time.")
    timer_id = _next_timer
    _next_timer += 1

    def fire():
        _timers.pop(timer_id, None)
        if _runner is not None:
            _runner(command)

    t = threading.Timer((when - now).total_seconds(), fire)
    t.daemon = True
    t.start()
    _timers[timer_id] = (t, command, when)
    return f"Timer #{timer_id}: at {when:%H:%M} I'll do: {command}. (Keep NAND open until then.)"


def list_scheduled() -> str:
    return "\n".join(f"#{i} at {w:%H:%M}: {c}" for i, (_t, c, w) in sorted(_timers.items())) or "Nothing scheduled."


def cancel_scheduled(timer_id: int) -> str:
    entry = _timers.pop(int(timer_id), None)
    if entry is None:
        raise ToolError(f"No timer #{timer_id}.")
    entry[0].cancel()
    return f"Cancelled timer #{timer_id} ({entry[1]})."


# ------------------------------------------------------------------ the app you were using

_last_app = 0


def _watch_foreground() -> None:
    global _last_app
    console = ctypes.windll.kernel32.GetConsoleWindow()
    buf = ctypes.create_unicode_buffer(256)
    while True:
        hwnd = user32.GetForegroundWindow()
        if hwnd and hwnd != console:
            user32.GetWindowTextW(hwnd, buf, 256)
            if buf.value and buf.value != SELF_TITLE and buf.value != "Program Manager":
                _last_app = hwnd
        time.sleep(0.25)


threading.Thread(target=_watch_foreground, daemon=True, name="nand-last-app").start()


def last_app_title() -> str:
    if not _last_app or not user32.IsWindow(_last_app):
        return ""
    buf = ctypes.create_unicode_buffer(256)
    user32.GetWindowTextW(_last_app, buf, 256)
    return buf.value


def _focus_last_app() -> int:
    from .uia_tools import _force_foreground

    if not _last_app or not user32.IsWindow(_last_app):
        raise ToolError("I don't know which app you were in. Click into it once, then ask again.")
    if not _force_foreground(_last_app):
        raise ToolError("Windows wouldn't switch back to your app, so nothing was typed.")
    time.sleep(0.08)
    return _last_app


# ------------------------------------------------------------------ window choreography

def _windows_for(query: str) -> list[int]:
    import win32gui
    import win32process

    q = query.lower().removesuffix(".exe")
    found = []

    def visit(hwnd, _):
        title = win32gui.GetWindowText(hwnd)
        if not title or title == SELF_TITLE or not win32gui.IsWindowVisible(hwnd):
            return True
        try:
            pname = psutil.Process(win32process.GetWindowThreadProcessId(hwnd)[1]).name().lower().removesuffix(".exe")
        except psutil.Error:
            pname = ""
        if q in title.lower() or q == pname:
            found.append((hwnd, pname))
        return True

    win32gui.EnumWindows(visit, None)
    # Desktop apps first: a browser tab that mentions the app only counts if nothing else matched
    # (or the user asked for the browser itself).
    from .uia_tools import BROWSERS

    apps = [h for h, p in found if p not in BROWSERS or p == q]
    return apps or [h for h, _p in found]


def arrange_windows(apps: list[str], layout: str) -> str:
    import win32api
    import win32con
    import win32gui

    layout = layout.lower().replace(" ", "_").replace("-", "_")
    hwnds, missing = [], []
    for app in apps:
        match = _windows_for(app)
        (hwnds.append(match[0]) if match else missing.append(app))
    if not hwnds and layout != "minimize_all":
        raise ToolError(f"No open windows for: {', '.join(apps)}.")
    anchor = hwnds[0] if hwnds else user32.GetForegroundWindow()
    left, top, right, bottom = win32api.GetMonitorInfo(win32api.MonitorFromWindow(anchor, win32con.MONITOR_DEFAULTTONEAREST))["Work"]
    width, height = right - left, bottom - top

    def place(hwnd, x, y, w, h):
        win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
        win32gui.SetWindowPos(hwnd, win32con.HWND_TOP, int(x), int(y), int(w), int(h), win32con.SWP_SHOWWINDOW)

    if layout in ("side_by_side", "columns", "split"):
        for i, h in enumerate(hwnds):
            place(h, left + i * width / len(hwnds), top, width / len(hwnds), height)
    elif layout in ("stack", "rows"):
        for i, h in enumerate(hwnds):
            place(h, left, top + i * height / len(hwnds), width, height / len(hwnds))
    elif layout == "grid":
        for i, h in enumerate(hwnds[:4]):
            place(h, left + (i % 2) * width / 2, top + (i // 2) * height / 2, width / 2, height / 2)
    elif layout in ("center", "centre"):
        place(hwnds[0], left + width * 0.15, top + height * 0.1, width * 0.7, height * 0.8)
    elif layout in ("maximize", "maximise", "fullscreen"):
        for h in hwnds:
            win32gui.ShowWindow(h, win32con.SW_MAXIMIZE)
    elif layout in ("minimize", "minimise", "hide"):
        for h in hwnds:
            win32gui.ShowWindow(h, win32con.SW_MINIMIZE)
    elif layout in ("focus", "minimize_all"):
        keep = set(hwnds)

        def hide(hwnd, _):
            if hwnd not in keep and win32gui.IsWindowVisible(hwnd) and win32gui.GetWindowText(hwnd) \
                    and win32gui.GetWindowText(hwnd) not in (SELF_TITLE, "Program Manager") \
                    and not win32gui.GetWindow(hwnd, win32con.GW_OWNER) and not win32gui.IsIconic(hwnd):
                win32gui.ShowWindow(hwnd, win32con.SW_MINIMIZE)
                MINIMIZED.append(hwnd)  # "undo" brings these back
            return True

        win32gui.EnumWindows(hide, None)
        for h in hwnds:
            win32gui.ShowWindow(h, win32con.SW_MAXIMIZE)
    else:
        raise ToolError("Layouts: side_by_side, stack, grid, center, maximize, minimize, focus, minimize_all.")
    note = f" (not open: {', '.join(missing)})" if missing else ""
    return f"Arranged {len(hwnds)} window(s): {layout.replace('_', ' ')}{note}."


MINIMIZED: list[int] = []


def restore_minimized() -> int:
    """Bring back the windows NAND minimized (for "undo"). Returns how many."""
    import win32con
    import win32gui

    count = 0
    for hwnd in reversed(MINIMIZED):
        if win32gui.IsWindow(hwnd) and win32gui.IsIconic(hwnd):
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
            count += 1
    MINIMIZED.clear()
    return count


# ------------------------------------------------------------------ eyes

def look_at_screen(question: str, target: str = "screen") -> str:
    """Answer a question about the screen without anything leaving the computer.

    With the vision add-on (mmproj) loaded, the local model looks at a screenshot.
    Without it, NAND reads the window's accessibility tree (every visible text,
    button and field) and returns it, so the model can answer from the text.
    """
    from . import local_server

    hwnd = _last_app if target == "last_app" and _last_app and user32.IsWindow(_last_app) else user32.GetForegroundWindow()
    if local_server.has_vision():
        from PIL import ImageGrab

        bbox = None
        if target == "last_app" and hwnd:
            r = wintypes.RECT()
            user32.GetWindowRect(hwnd, ctypes.byref(r))
            bbox = (r.left, r.top, r.right, r.bottom)
        return _ask_image(ImageGrab.grab(bbox=bbox), question)
    return _screen_text(hwnd, question)


def _screen_text(hwnd: int, question: str) -> str:
    from . import uia_tools

    buf = ctypes.create_unicode_buffer(256)
    user32.GetWindowTextW(hwnd, buf, 256)
    title = buf.value or "the screen"
    if title == SELF_TITLE:
        title = last_app_title() or title
    try:
        text = uia_tools.read_window(title, max_items=150)
    except Exception as exc:
        text = f"(couldn't read the window: {exc})"
    return (f"SCREEN TEXT (no image model loaded, so this is the window's readable content). "
            f"Answer the user's question “{question}” from it in one sentence.\n{text[:9000]}")


def _ask_image(image, question: str) -> str:
    """Ask the local model about a screenshot (needs the vision add-on loaded in llama-server)."""
    from . import prompt_cache

    image.thumbnail((1280, 1280))
    buf = io.BytesIO()
    image.convert("RGB").save(buf, "JPEG", quality=80)
    url = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
    reply = prompt_cache.make_client().chat.completions.create(
        model="local",
        messages=[{"role": "user", "content": [
            {"type": "text", "text": f"This is a screenshot of my computer screen. {question}\nAnswer in 1-3 short sentences, plain text."},
            {"type": "image_url", "image_url": {"url": url}},
        ]}],
        **{k: v for k, v in prompt_cache.request_extras().items() if k != "max_tokens"}, max_tokens=200)
    return (reply.choices[0].message.content or "").strip() or "I couldn't make out anything."


# ------------------------------------------------------------------ clipboard brain & ghost typing

def get_clipboard() -> str:
    import uiautomation as auto

    text = auto.GetClipboardText() or ""
    return f"Clipboard ({len(text)} chars):\n{text[:6000]}" if text else "The clipboard is empty (or holds no text)."


def set_clipboard(text: str, paste: bool = False) -> str:
    import uiautomation as auto

    auto.SetClipboardText(text)
    if not paste:
        return "Copied to the clipboard."
    hwnd = _focus_last_app()
    auto.SendKeys("{Ctrl}v", interval=0.005, waitTime=0.1)
    return f"Pasted into '{last_app_title()[:60]}'." if user32.GetForegroundWindow() == hwnd else "Copied; paste may not have landed."


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _INPUT(ctypes.Structure):
    class _U(ctypes.Union):
        _fields_ = [("ki", _KEYBDINPUT), ("mi", _MOUSEINPUT)]

    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _U)]


def _send(*events: tuple[int, int, int]) -> None:
    arr = (_INPUT * len(events))()
    for i, (vk, scan, flags) in enumerate(events):
        arr[i].type = 1  # INPUT_KEYBOARD
        arr[i].ki = _KEYBDINPUT(vk, scan, flags, 0, 0)
    user32.SendInput(len(events), arr, ctypes.sizeof(_INPUT))


NOTE_PREFIX = "nand-note-"
NOTES_DIR = os.path.join(os.path.expanduser("~"), "Documents", "NAND Notes")


def new_note(title: str = "") -> str:
    """Create a fresh, empty text file and open it in Notepad, so NAND writes into its
    own document and never into one of the user's (Windows 11 Notepad restores old tabs)."""
    import re as _re

    os.makedirs(NOTES_DIR, exist_ok=True)
    slug = _re.sub(r"[^a-z0-9]+", "-", (title or "note").lower()).strip("-")[:40] or "note"
    path = os.path.join(NOTES_DIR, f"{NOTE_PREFIX}{slug}-{dt.datetime.now():%Y%m%d-%H%M%S}.txt")
    with open(path, "w", encoding="utf-8"):
        pass
    subprocess.Popen(["notepad.exe", path], creationflags=subprocess.DETACHED_PROCESS)
    window_title = os.path.basename(path)
    for _ in range(40):
        time.sleep(0.25)
        buf = ctypes.create_unicode_buffer(512)
        hwnd = user32.GetForegroundWindow()
        user32.GetWindowTextW(hwnd, buf, 512)
        if window_title[:-4] in buf.value:
            break
    return (f"Opened a fresh note: window title contains '{window_title[:-4]}'. "
            f"Use find_elements on that window (control_type Document or Edit), then set_text. File: {path}")


def ghost_type(text: str, chars_per_second: float = 30) -> str:
    """Type text letter by letter into the app you were using. New lines use Shift+Enter (never sends a chat)."""
    hwnd = _focus_last_app()
    delay = 1.0 / max(5.0, min(float(chars_per_second), 200.0))
    unicode, keyup = 0x0004, 0x0002
    typed = 0
    for ch in text:
        if user32.GetForegroundWindow() != hwnd:
            return f"Stopped after {typed} characters because you switched windows."
        if ch == "\n":
            _send((0x10, 0, 0), (0x0D, 0, 0), (0x0D, 0, keyup), (0x10, 0, keyup))
        elif ch != "\r":
            units = ch.encode("utf-16-le")
            for i in range(0, len(units), 2):
                code = int.from_bytes(units[i:i + 2], "little")
                _send((0, code, unicode), (0, code, unicode | keyup))
        typed += 1
        time.sleep(delay)
    return f"Typed {typed} characters into '{last_app_title()[:60]}'."


# ------------------------------------------------------------------ voice

VOICE_REPLIES = False
_speech_lock = threading.Lock()


def speak(text: str, wait: bool = False) -> str:
    def run():
        import pythoncom
        import win32com.client

        from . import media

        if media.natural_voice_available():
            try:
                with _speech_lock:
                    media.speak_natural(text)
                return
            except Exception:
                pass  # fall back to the Windows voice
        pythoncom.CoInitialize()
        with _speech_lock:
            voice = win32com.client.Dispatch("SAPI.SpVoice")
            wanted = os.environ.get("NAND_VOICE", "Zira").lower()
            voices = voice.GetVoices()
            for i in range(voices.Count):
                if wanted in voices.Item(i).GetDescription().lower():
                    voice.Voice = voices.Item(i)
                    break
            voice.Speak(text)

    th = threading.Thread(target=run, daemon=True)
    th.start()
    if wait:
        th.join()
    return f"Said: “{text[:120]}”"


def talk_back(on: bool) -> str:
    global VOICE_REPLIES
    VOICE_REPLIES = bool(on)
    return "I'll speak my answers out loud." if on else "Voice replies off."
