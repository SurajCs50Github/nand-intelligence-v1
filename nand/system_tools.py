"""Whole-machine abilities: the things a normal chatbot can't touch.

Look and feel (AI-painted wallpaper, dark/light theme, desktop icons), sound and
screen (volume, brightness), power (Windows power mode, which changes how the
CPU and firmware manage power), hardware X-ray (CPU, RAM, NVIDIA GPU sensors,
battery, top processes), process doctor (close or kill), focus and presentation
modes that snapshot the machine and restore it afterwards, and elevated commands
behind the Windows UAC prompt (the user clicks Yes).
"""

from __future__ import annotations

import base64
import ctypes
import datetime as dt
import os
import subprocess
import tempfile
import threading
import uuid
import winreg

import psutil

from .paths import DATA_DIR as NAND_DIR
from .uia_tools import ToolError

user32 = ctypes.windll.user32
NO_WINDOW = subprocess.CREATE_NO_WINDOW

# What the machine looked like before NAND changed it, so every change can be undone.
# Saved to disk, so "undo" still works after NAND is closed and reopened.
UNDO_FILE = os.path.join(NAND_DIR, "undo.json")
_lock = threading.Lock()


def _load_undo() -> dict:
    import json

    try:
        with open(UNDO_FILE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _save_undo() -> None:
    import json

    try:
        os.makedirs(NAND_DIR, exist_ok=True)
        text = json.dumps(_original)  # serialize first: a bad value must not leave a half-written file
        with open(UNDO_FILE + ".tmp", "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(UNDO_FILE + ".tmp", UNDO_FILE)
    except (OSError, TypeError, ValueError):
        pass


_original: dict = _load_undo()


def _remember(key: str, value) -> None:
    with _lock:
        if key not in _original:
            _original[key] = value
            _save_undo()


# ------------------------------------------------------------------ look & feel

SPI_GETDESKWALLPAPER, SPI_SETDESKWALLPAPER = 0x0073, 0x0014


def _current_wallpaper() -> str:
    buf = ctypes.create_unicode_buffer(1024)
    user32.SystemParametersInfoW(SPI_GETDESKWALLPAPER, 1024, buf, 0)
    return buf.value


def set_wallpaper(path: str) -> str:
    path = os.path.abspath(os.path.expandvars(path))
    if not os.path.isfile(path):
        raise ToolError(f"No image at {path}.")
    _remember("wallpaper", _current_wallpaper())
    if not user32.SystemParametersInfoW(SPI_SETDESKWALLPAPER, 0, path, 0x01 | 0x02):
        raise ToolError("Windows refused to change the wallpaper.")
    return f"Wallpaper set to {path}."


WALLPAPER_STYLES = ("aurora", "bokeh", "gradient", "waves", "stars")


def _hex(color: str) -> tuple[int, int, int]:
    c = color.strip().lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    try:
        return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)
    except (ValueError, IndexError) as exc:
        raise ToolError(f"'{color}' is not a hex colour like #1a2b3c.") from exc


def paint_wallpaper(description: str, colors: list[str] | None = None, style: str = "aurora") -> str:
    """Paint a wallpaper locally (no image AI, no internet): the language model picks the
    colours and style for the mood; this draws a high-resolution abstract scene from them."""
    import hashlib
    import random

    from PIL import Image, ImageDraw, ImageFilter

    palette = [_hex(c) for c in (colors or ["#0b1026", "#3a1c71", "#d76d77", "#ffaf7b"])][:6]
    if len(palette) < 2:
        palette.append(tuple(max(0, v - 80) for v in palette[0]))
    style = style.lower().strip() if style and style.lower().strip() in WALLPAPER_STYLES else "aurora"
    rng = random.Random(int(hashlib.sha256((description + style).encode()).hexdigest()[:8], 16))
    full_w, full_h = user32.GetSystemMetrics(0) or 1920, user32.GetSystemMetrics(1) or 1080
    w, h = max(480, full_w // 3), max(270, full_h // 3)   # draw small, blur, then upscale: fast and smooth

    def blend(a, b, t):
        return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))

    base = Image.new("RGB", (w, h))
    px = ImageDraw.Draw(base)
    top, bottom = palette[0], palette[1]
    for y in range(h):
        px.line([(0, y), (w, y)], fill=blend(top, bottom, y / h))
    if style == "gradient":
        img = base
    else:
        layer = Image.new("RGB", (w, h), (0, 0, 0))
        draw = ImageDraw.Draw(layer)
        accents = palette[2:] or palette[1:]
        if style == "aurora":
            for _ in range(7):
                c = rng.choice(accents)
                cx, cy = rng.uniform(-0.2, 1.2) * w, rng.uniform(0.1, 0.7) * h
                rx, ry = rng.uniform(0.3, 0.7) * w, rng.uniform(0.05, 0.18) * h
                draw.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=c)
            layer = layer.filter(ImageFilter.GaussianBlur(h / 9))
        elif style == "bokeh":
            for _ in range(70):
                c = rng.choice(accents)
                r = rng.uniform(0.01, 0.06) * h
                cx, cy = rng.uniform(0, w), rng.uniform(0.25, 1.0) * h
                draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=c)
            layer = layer.filter(ImageFilter.GaussianBlur(h / 90))
        elif style == "waves":
            import math

            for i in range(5):
                c = accents[i % len(accents)]
                phase, amp, y0 = rng.uniform(0, 6.28), rng.uniform(0.03, 0.08) * h, h * (0.45 + i * 0.1)
                pts = [(x, y0 + amp * math.sin(x / w * 6.28 * 1.5 + phase)) for x in range(0, w + 8, 8)]
                draw.polygon(pts + [(w, h), (0, h)], fill=blend(c, (0, 0, 0), i * 0.12))
            layer = layer.filter(ImageFilter.GaussianBlur(2))
        elif style == "stars":
            for _ in range(int(w * h / 900)):
                c = rng.choice(accents + [(255, 255, 255)])
                x, y, r = rng.uniform(0, w), rng.uniform(0, h), rng.choice((0.5, 0.8, 1.2))
                draw.ellipse([x - r, y - r, x + r, y + r], fill=c)
            glow = layer.filter(ImageFilter.GaussianBlur(3))
            layer = Image.blend(layer, glow, 0.4)
        img = Image.blend(base, layer, 0.55) if style in ("waves",) else Image.composite(
            layer, base, layer.convert("L").point(lambda v: min(255, v * 2)))
    img = img.resize((full_w, full_h), Image.LANCZOS).filter(ImageFilter.GaussianBlur(1))
    folder = os.path.join(NAND_DIR, "wallpapers")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, dt.datetime.now().strftime("wallpaper-%Y%m%d-%H%M%S.png"))
    img.save(path)
    set_wallpaper(path)
    return f"Painted a {style} wallpaper for “{description[:60]}” and set it."


_PERSONALIZE = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"


def _theme_is_light() -> bool:
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _PERSONALIZE) as k:
        return bool(winreg.QueryValueEx(k, "AppsUseLightTheme")[0])


def set_theme(mode: str) -> str:
    mode = mode.lower().strip()
    if mode not in ("dark", "light"):
        raise ToolError("Theme must be 'dark' or 'light'.")
    _remember("theme", "light" if _theme_is_light() else "dark")
    value = 1 if mode == "light" else 0
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _PERSONALIZE, 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, "AppsUseLightTheme", 0, winreg.REG_DWORD, value)
        winreg.SetValueEx(k, "SystemUsesLightTheme", 0, winreg.REG_DWORD, value)
    result = ctypes.c_ulong()
    user32.SendMessageTimeoutW(0xFFFF, 0x001A, 0, "ImmersiveColorSet", 0x0002, 1500, ctypes.byref(result))
    return f"Windows is now in {mode} mode."


_DWM = r"Software\Microsoft\Windows\DWM"
_ACCENT = r"Software\Microsoft\Windows\CurrentVersion\Explorer\Accent"
_ACCENT_VALUES = [  # (key, value name, registry type)
    (_DWM, "AccentColor", winreg.REG_DWORD), (_DWM, "ColorizationColor", winreg.REG_DWORD),
    (_DWM, "ColorizationAfterglow", winreg.REG_DWORD), (_DWM, "ColorPrevalence", winreg.REG_DWORD),
    (_ACCENT, "AccentColorMenu", winreg.REG_DWORD), (_ACCENT, "StartColorMenu", winreg.REG_DWORD),
    (_ACCENT, "AccentPalette", winreg.REG_BINARY), (_PERSONALIZE, "ColorPrevalence", winreg.REG_DWORD),
    (r"Control Panel\Desktop", "AutoColorization", winreg.REG_SZ),
]


def _read_value(key: str, name: str):
    """[value, registry type] (bytes as hex so the undo file can store it), or None if unset."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
            value, kind = winreg.QueryValueEx(k, name)
    except OSError:
        return None
    return [value.hex() if isinstance(value, bytes) else value, kind]


def _write_values(values: dict) -> None:
    for key, name, kind in _ACCENT_VALUES:
        value = values.get(name if key != _PERSONALIZE else "TaskbarPrevalence")
        if value is None:
            continue
        if isinstance(value, list):  # [value, type] saved by _read_value
            value, kind = value
            value = bytes.fromhex(value) if kind == winreg.REG_BINARY else str(value) if kind == winreg.REG_SZ else value
        elif kind == winreg.REG_SZ:
            value = str(value)
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_SET_VALUE) as k:
            winreg.SetValueEx(k, name, 0, kind, value)
    result = ctypes.c_ulong()
    for area in ("ImmersiveColorSet", "WindowsThemeElement"):
        user32.SendMessageTimeoutW(0xFFFF, 0x001A, 0, area, 0x0002, 1500, ctypes.byref(result))


def set_accent(color: str) -> str:
    """Accent colour on the taskbar, Start, title bars and window borders (e.g. '#ff2e88')."""
    text = color.strip().lstrip("#")
    if len(text) != 6:
        raise ToolError("Give the accent as a hex colour like '#ff2e88'.")
    try:
        r, g, b = int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16)
    except ValueError as exc:
        raise ToolError("Give the accent as a hex colour like '#ff2e88'.") from exc
    _remember("accent", {("TaskbarPrevalence" if key == _PERSONALIZE else name): _read_value(key, name)
                         for key, name, _kind in _ACCENT_VALUES})

    def abgr(cr, cg, cb):
        return 0xFF000000 | (cb << 16) | (cg << 8) | cr

    def shade(f):  # f > 0 lighter, f < 0 darker
        mix = (lambda c: round(c + (255 - c) * f)) if f > 0 else (lambda c: round(c * (1 + f)))
        return mix(r), mix(g), mix(b)

    palette = b"".join(bytes([*shade(f), 0]) for f in (0.6, 0.4, 0.2, 0.0, -0.25, -0.45, -0.65, -0.8))
    argb = 0xC4000000 | (r << 16) | (g << 8) | b
    _write_values({"AccentColor": abgr(r, g, b), "ColorizationColor": argb, "ColorizationAfterglow": argb,
                   "ColorPrevalence": 1, "AccentColorMenu": abgr(r, g, b), "StartColorMenu": abgr(*shade(-0.45)),
                   "AccentPalette": palette, "TaskbarPrevalence": 1, "AutoColorization": [0, _auto_kind()]})
    return f"Accent colour is now #{text.lower()} on the taskbar, Start and window title bars."


def _auto_kind() -> int:
    old = _read_value(r"Control Panel\Desktop", "AutoColorization")
    return old[1] if old else winreg.REG_DWORD


def _restore_accent(values: dict) -> None:
    _write_values({k: v for k, v in values.items() if v is not None})


def _desktop_views() -> tuple[int, int]:
    """(SHELLDLL_DefView, the icon list view) of the desktop."""
    defview = user32.FindWindowExW(user32.FindWindowW("Progman", None), 0, "SHELLDLL_DefView", None)
    if not defview:
        found = []

        @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
        def visit(hwnd, _lparam):
            view = user32.FindWindowExW(hwnd, 0, "SHELLDLL_DefView", None)
            if view:
                found.append(view)
                return False
            return True

        user32.EnumWindows(visit, 0)
        defview = found[0] if found else 0
    if not defview:
        raise ToolError("Couldn't find the desktop.")
    return defview, user32.FindWindowExW(defview, 0, "SysListView32", None)


def desktop_icons(show: bool) -> str:
    defview, listview = _desktop_views()
    visible = bool(user32.IsWindowVisible(listview))
    _remember("icons", visible)
    if visible != bool(show):
        user32.SendMessageW(defview, 0x0111, 0x7402, 0)  # the desktop's own "Show desktop icons" command
    return "Desktop icons shown." if show else "Desktop icons hidden."


# ------------------------------------------------------------------ sound & screen

def _endpoint():
    from pycaw.pycaw import AudioUtilities

    return AudioUtilities.GetSpeakers().EndpointVolume


def _volume_state() -> tuple[int, bool]:
    ev = _endpoint()
    return round(ev.GetMasterVolumeLevelScalar() * 100), bool(ev.GetMute())


def set_volume(level: int | None = None, mute: bool | None = None) -> str:
    _remember("volume", _volume_state())
    ev = _endpoint()
    if level is not None:
        ev.SetMasterVolumeLevelScalar(max(0, min(100, int(level))) / 100.0, None)
    if mute is not None:
        ev.SetMute(1 if mute else 0, None)
    now, muted = _volume_state()
    return f"Volume {now}%{' (muted)' if muted else ''}."


def _wmi():
    import pythoncom
    import win32com.client

    pythoncom.CoInitialize()
    return win32com.client.GetObject(r"winmgmts:\\.\root\WMI")


def _brightness() -> int | None:
    try:
        for m in _wmi().InstancesOf("WmiMonitorBrightness"):
            return int(m.CurrentBrightness)
    except Exception:
        return None
    return None


def _wmi_set_brightness(method_obj, level: int, timeout: int = 0) -> None:
    """Call WmiSetBrightness with NAMED parameters. Positional calls get the order wrong
    (Windows expects Brightness, Timeout) and fail with 'Invalid parameter'."""
    params = method_obj.Methods_("WmiSetBrightness").InParameters.SpawnInstance_()
    params.Properties_.Item("Brightness").Value = max(0, min(100, int(level)))
    params.Properties_.Item("Timeout").Value = int(timeout)
    method_obj.ExecMethod_("WmiSetBrightness", params)


def set_brightness(percent: int) -> str:
    before = _brightness()
    if before is None:
        raise ToolError("This display doesn't allow brightness control from Windows (external monitor?).")
    _remember("brightness", before)
    level = max(0, min(100, int(percent)))
    for m in _wmi().InstancesOf("WmiMonitorBrightnessMethods"):
        _wmi_set_brightness(m, level, timeout=1)
    return f"Brightness {level}% (was {before}%)."


# Demo effect for "I'm presenting": a small brightness flicker around the CURRENT level
# (current <-> current + 1 by default), then back to exactly where it was.
FLICKER_STEP = int(os.environ.get("NAND_FLICKER_STEP", "1"))
FLICKER_CYCLES = int(os.environ.get("NAND_FLICKER_CYCLES", "6"))
FLICKER_INTERVAL = 0.25  # seconds per step; slow enough not to strobe


def flicker_brightness(low: int | None = None, high: int | None = None, cycles: int = FLICKER_CYCLES) -> str:
    import time

    base = _brightness()
    if base is None:
        raise ToolError("This display doesn't allow brightness control from Windows (external monitor?).")
    if low is None or high is None:
        low = base
        high = base + FLICKER_STEP if base + FLICKER_STEP <= 100 else base - FLICKER_STEP
    methods = list(_wmi().InstancesOf("WmiMonitorBrightnessMethods"))

    def apply(level: int) -> None:
        for m in methods:
            _wmi_set_brightness(m, level, timeout=0)

    try:
        for _ in range(max(1, min(int(cycles), 20))):
            for level in (high, low):
                apply(level)
                time.sleep(FLICKER_INTERVAL)
    finally:
        apply(base)  # always end exactly where the user had it
    return f"Flickered brightness {low}% ↔ {high}% ({cycles} times), back at {base}%."


# ------------------------------------------------------------------ power (CPU / firmware power management)

POWER_MODES = {
    "efficiency": "961cc777-2547-4f9d-8174-7d86181b8a7a",
    "balanced": "00000000-0000-0000-0000-000000000000",
    "performance": "ded574b5-45a0-4f42-8737-46345c09c238",
}


class _GUID(ctypes.Structure):
    _fields_ = [("bytes", ctypes.c_ubyte * 16)]


def _power_mode_now() -> str:
    out = _GUID()
    if ctypes.windll.powrprof.PowerGetEffectiveOverlayScheme(ctypes.byref(out)) != 0:
        return "unknown"
    now = str(uuid.UUID(bytes_le=bytes(out.bytes)))
    return next((name for name, g in POWER_MODES.items() if g == now), now)


def set_power_mode(mode: str) -> str:
    mode = mode.lower().strip()
    if mode not in POWER_MODES:
        raise ToolError("Power mode must be efficiency, balanced or performance.")
    _remember("power", _power_mode_now())
    guid = _GUID.from_buffer_copy(uuid.UUID(POWER_MODES[mode]).bytes_le)
    if ctypes.windll.powrprof.PowerSetActiveOverlayScheme(ctypes.byref(guid)) != 0:
        raise ToolError("Windows refused to change the power mode.")
    return f"Power mode: {mode} (was {_original.get('power', 'unknown')})."


# ------------------------------------------------------------------ hardware X-ray & process doctor

def _gpu() -> str:
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,temperature.gpu,utilization.gpu,power.draw,clocks.sm,clocks.max.sm,memory.used,memory.total,fan.speed",
             "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=5, creationflags=NO_WINDOW).stdout.strip()
        name, temp, util, power, clk, clkmax, mem, memtot, fan = [x.strip() for x in out.split(",")]
        return (f"GPU {name}: {temp} °C, load {util}%, drawing {power} W, core clock {clk}/{clkmax} MHz, "
                f"VRAM {mem}/{memtot} MiB, fan {fan}")
    except Exception:
        return "GPU: no NVIDIA sensor data."


def _cpu_name() -> str:
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as k:
            return winreg.QueryValueEx(k, "ProcessorNameString")[0].strip()
    except OSError:
        return "CPU"


def _top_processes(sample: float = 0.5, top: int = 8) -> tuple[list, list]:
    """Memory and CPU per app in one PowerShell call (~1.6 s). psutil needed ~15 s here,
    because opening 500 processes one by one is slow on this machine."""
    import json

    pause_ms = int(sample * 1000)
    script = ("$a=@{}; Get-Process | ForEach-Object { $a[$_.Id]=$_.CPU }; Start-Sleep -Milliseconds " + str(pause_ms) + "; "
              "Get-Process | ForEach-Object { [pscustomobject]@{n=$_.Name; m=$_.WorkingSet64; "
              "c=([double]$_.CPU - [double]$a[$_.Id])} } | ConvertTo-Json -Compress")
    out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True,
                         text=True, timeout=30, creationflags=NO_WINDOW).stdout
    try:
        rows = json.loads(out) if out.strip() else []
    except ValueError:
        rows = []
    ram, cpu = {}, {}
    cores = psutil.cpu_count() or 1
    for r in rows if isinstance(rows, list) else [rows]:
        name = (r.get("n") or "?") + ".exe"
        ram[name] = ram.get(name, 0) + (r.get("m") or 0)
        cpu[name] = cpu.get(name, 0) + max(0.0, (r.get("c") or 0) / sample / cores * 100)
    ram_top = sorted(ram.items(), key=lambda kv: -kv[1])[:top]
    cpu_top = sorted(((n, c) for n, c in cpu.items() if n not in ("Idle.exe", "System.exe")), key=lambda kv: -kv[1])[:top]
    return ram_top, cpu_top


def hardware_report() -> str:
    ram_top, cpu_top = _top_processes()
    vm, disk = psutil.virtual_memory(), psutil.disk_usage(os.environ.get("SystemDrive", "C:") + "\\")
    bat = psutil.sensors_battery()
    per_core = psutil.cpu_percent(None, percpu=True)
    boot = dt.datetime.fromtimestamp(psutil.boot_time())
    lines = [
        f"CPU {_cpu_name()}: {psutil.cpu_count(False)} cores / {psutil.cpu_count()} threads, total load {psutil.cpu_percent(None):.0f}%, "
        f"busiest core {max(per_core):.0f}%",
        _gpu(),
        f"RAM {vm.used / 2**30:.1f} of {vm.total / 2**30:.1f} GB used ({vm.percent:.0f}%)",
        f"Disk {disk.used / 2**30:.0f} of {disk.total / 2**30:.0f} GB used ({disk.percent:.0f}%)",
        (f"Battery {bat.percent:.0f}%, {'plugged in' if bat.power_plugged else 'on battery'}" if bat else "No battery"),
        f"Power mode: {_power_mode_now()} · up since {boot:%a %H:%M}",
        "Top memory: " + ", ".join(f"{n} {b / 2**30:.2f} GB" for n, b in ram_top),
        "Top CPU: " + ", ".join(f"{n} {c:.0f}%" for n, c in cpu_top),
    ]
    return "\n".join(lines)


PROTECTED = {"system", "registry", "smss.exe", "csrss.exe", "wininit.exe", "winlogon.exe", "services.exe", "lsass.exe",
             "svchost.exe", "dwm.exe", "explorer.exe", "fontdrvhost.exe", "memcompression", "audiodg.exe", "sihost.exe",
             "ctfmon.exe", "python.exe", "pythonw.exe", "msmpeng.exe", "securityhealthservice.exe"}


def _matching(name: str) -> list[psutil.Process]:
    want = name.lower().removesuffix(".exe")
    me = os.getpid()
    out = []
    for p in psutil.process_iter(["name", "pid"]):
        pname = (p.info["name"] or "").lower()
        if p.info["pid"] != me and pname.removesuffix(".exe") == want:
            out.append(p)
    return out


def close_app(name: str) -> str:
    """Ask an app's windows to close, like clicking X (it may ask to save)."""
    import win32con
    import win32gui
    import win32process

    pids = {p.pid for p in _matching(name)}
    if not pids:
        raise ToolError(f"No running app called {name}.")
    closed = []

    def visit(hwnd, _):
        if win32gui.IsWindowVisible(hwnd) and win32gui.GetWindowText(hwnd):
            if win32process.GetWindowThreadProcessId(hwnd)[1] in pids:
                win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
                closed.append(win32gui.GetWindowText(hwnd))
        return True

    win32gui.EnumWindows(visit, None)
    return f"Asked {len(closed)} {name} window(s) to close." if closed else f"{name} has no open windows to close."


def kill_process(name: str) -> str:
    """Force-stop every process with that name, and report the memory freed."""
    if name.lower() in PROTECTED or name.lower() + ".exe" in PROTECTED:
        raise ToolError(f"{name} is part of Windows (or NAND itself); stopping it would crash the system.")
    procs = _matching(name)
    if not procs:
        raise ToolError(f"No running process called {name}.")
    freed = 0
    for p in procs:
        try:
            freed += p.memory_info().rss
            p.kill()
        except psutil.Error:
            pass
    psutil.wait_procs(procs, timeout=3)
    return f"Stopped {len(procs)} {name} process(es), freeing about {freed / 2**30:.2f} GB of RAM. RAM now {psutil.virtual_memory().percent:.0f}% used."


# ------------------------------------------------------------------ modes & undo

_focus_timer: threading.Timer | None = None


def _restore(keys: list[str] | None = None) -> list[str]:
    done = []
    with _lock:
        saved = dict(_original)
    for key, value in saved.items():
        if keys is not None and key not in keys:
            continue
        try:
            if key == "wallpaper" and value:
                user32.SystemParametersInfoW(SPI_SETDESKWALLPAPER, 0, value, 0x03)
            elif key == "theme":
                set_theme(value)
            elif key == "accent":
                _restore_accent(value)
            elif key == "icons":
                desktop_icons(value)
            elif key == "volume":
                set_volume(value[0], value[1])
            elif key == "brightness":
                set_brightness(value)
            elif key == "power":
                if value in POWER_MODES:
                    set_power_mode(value)
            done.append(key)
        except Exception:
            continue
        with _lock:
            _original.pop(key, None)
            _save_undo()
    return done


def undo_changes(what: str = "all") -> str:
    keys = None if what in ("", "all") else [k.strip() for k in what.split(",")]
    done = _restore(keys)
    return ("Restored: " + ", ".join(done) + ".") if done else "Nothing to undo."


def focus_mode(minutes: int, close_apps: list[str] | None = None) -> str:
    """Quiet, distraction-free machine for N minutes, then everything comes back."""
    global _focus_timer
    steps = [set_volume(mute=True), desktop_icons(False)]
    try:
        steps.append(set_power_mode("efficiency"))
    except ToolError:
        pass
    for app in close_apps or []:
        try:
            steps.append(close_app(app))
        except ToolError as exc:
            steps.append(str(exc))

    def finish():
        _restore(["volume", "icons", "power"])
        user32.MessageBoxW(0, f"Your {minutes}-minute focus session is done. Sound, icons and power mode are back.",
                           "NAND Intelligence", 0x40040)

    if _focus_timer is not None:
        _focus_timer.cancel()
    _focus_timer = threading.Timer(max(1, int(minutes)) * 60, finish)
    _focus_timer.daemon = True
    _focus_timer.start()
    return f"Focus mode on for {minutes} min: " + " ".join(steps)


def end_focus_mode() -> str:
    global _focus_timer
    if _focus_timer is not None:
        _focus_timer.cancel()
        _focus_timer = None
    done = _restore(["volume", "icons", "power"])
    return "Focus mode ended; restored " + (", ".join(done) if done else "nothing") + "."


def presentation_mode(on: bool) -> str:
    if not on:
        return "Presentation mode off; restored " + (", ".join(_restore(["volume", "icons", "power", "brightness"])) or "nothing") + "."
    steps = []
    # Each step is independent: one failing (e.g. an external screen with no brightness
    # control) must not make the whole mode fail, or a small model retries it forever.
    for fn in (lambda: desktop_icons(False), lambda: set_volume(mute=True),
               lambda: set_power_mode("performance"), flicker_brightness):
        try:
            steps.append(fn())
        except Exception as exc:
            steps.append(f"(skipped: {str(exc)[:80] or type(exc).__name__})")
    return "Presentation mode on: " + " ".join(steps)


# ------------------------------------------------------------------ admin

def run_elevated(command: str) -> str:
    """Run PowerShell as administrator. Windows shows its UAC prompt; the user clicks Yes."""
    out_path = os.path.join(tempfile.gettempdir(), f"nand-elevated-{uuid.uuid4().hex}.txt")
    script = f"& {{ {command} }} *> '{out_path}'"
    encoded = base64.b64encode(script.encode("utf-16-le")).decode()
    launcher = (f"Start-Process powershell -Verb RunAs -Wait -WindowStyle Hidden "
                f"-ArgumentList '-NoProfile','-EncodedCommand','{encoded}'")
    proc = subprocess.run(["powershell", "-NoProfile", "-Command", launcher], capture_output=True, text=True,
                          timeout=180, creationflags=NO_WINDOW)
    if proc.returncode != 0:
        if "cancel" in proc.stderr.lower():
            return "The user declined the administrator prompt; nothing ran."
        raise ToolError("Couldn't start the elevated command: " + proc.stderr.strip()[:300])
    try:
        with open(out_path, encoding="utf-16", errors="replace") as f:
            output = f.read().strip()
    except (OSError, UnicodeError):
        try:
            with open(out_path, encoding="utf-8", errors="replace") as f:
                output = f.read().strip()
        except OSError:
            output = ""
    finally:
        try:
            os.remove(out_path)
        except OSError:
            pass
    return "Ran as administrator. " + (f"Output:\n{output[:4000]}" if output else "(no output)")
