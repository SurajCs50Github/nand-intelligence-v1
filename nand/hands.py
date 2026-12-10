"""Universal eyes and hands: see the real screen and use the mouse and keyboard like a person.

These work in every app, including ones with no accessibility tree or API (games,
canvas apps, remote desktops, custom UIs). The model sees a screenshot and gives
positions in that image's pixels; NAND maps them back to the real screen.

The screenshot goes to the main model, so this needs a model that can see images
(on by default for OpenAI; set NAND_VISION=1 for your own vision-capable server).
"""

from __future__ import annotations

import base64
import ctypes
import io
import os
import time
from ctypes import wintypes

from .uia_tools import ToolError

user32 = ctypes.windll.user32
MAX_EDGE = int(os.environ.get("NAND_SCREENSHOT_EDGE", "1600"))

# Where the last screenshot came from: screen position of its top-left corner and
# how much it was shrunk. Mouse positions are given in that screenshot's pixels.
_view = {"left": 0, "top": 0, "scale": 1.0, "width": 0, "height": 0, "hwnd": 0, "title": ""}


def vision_enabled() -> bool:
    from . import prompt_cache

    choice = os.environ.get("NAND_VISION", "").strip()
    if choice in ("0", "1"):
        return choice == "1"
    return "api.openai.com" in prompt_cache.BASE_URL


def _rect(hwnd: int) -> tuple[int, int, int, int]:
    r = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


def _title(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(256)
    user32.GetWindowTextW(hwnd, buf, 256)
    return buf.value


def _find(window: str) -> tuple[int, str]:
    """The app window the model named (desktop apps before browser tabs)."""
    from . import uia_tools

    ctrl = uia_tools._window(window)
    hwnd = ctrl.NativeWindowHandle
    return hwnd, _title(hwnd)


def _focus(window: str) -> tuple[int, str]:
    """Find the named app, bring it to the front and check that it is in front."""
    from . import uia_tools

    hwnd, title = _find(window)
    uia_tools.bring_to_front(hwnd, title)
    return hwnd, title


def _root_at(sx: int, sy: int) -> int:
    return user32.GetAncestor(user32.WindowFromPoint(wintypes.POINT(sx, sy)), 2)  # 2 = GA_ROOT


def screenshot(window: str = "") -> tuple[str, str]:
    """Capture the whole screen (all monitors) or one window. Returns (text, image data URL)."""
    from PIL import ImageDraw, ImageGrab

    hwnd, title = (_focus(window) if window else (0, ""))
    bbox = _rect(hwnd) if hwnd else None
    if bbox:
        time.sleep(0.15)  # let it repaint after coming to the front
        image = ImageGrab.grab(bbox=bbox, all_screens=True)
        left, top = bbox[0], bbox[1]
    else:
        image = ImageGrab.grab(all_screens=True)
        left, top = user32.GetSystemMetrics(76), user32.GetSystemMetrics(77)  # virtual screen origin
    # Draw the mouse pointer so the model knows where it is.
    pt = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(pt))
    cx, cy = pt.x - left, pt.y - top
    if 0 <= cx < image.width and 0 <= cy < image.height:
        ImageDraw.Draw(image).polygon([(cx, cy), (cx, cy + 18), (cx + 5, cy + 14), (cx + 12, cy + 14)],
                                      fill="white", outline="black")
    scale = min(1.0, MAX_EDGE / max(image.width, image.height))
    if scale < 1.0:
        image = image.resize((round(image.width * scale), round(image.height * scale)))
    _view.update(left=left, top=top, scale=scale, width=image.width, height=image.height, hwnd=hwnd, title=title)
    buf = io.BytesIO()
    image.convert("RGB").save(buf, "JPEG", quality=80)
    url = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
    what = f"app window '{title}'" if bbox else "whole screen"
    return (f"Screenshot of the {what}, {image.width}x{image.height} pixels, attached below as an image. "
            "Give mouse positions in this image's pixels."), url


def _to_screen(x: float, y: float) -> tuple[int, int]:
    if not _view["width"]:
        raise ToolError("Take a screenshot first, so positions have something to refer to.")
    if not (0 <= x <= _view["width"] and 0 <= y <= _view["height"]):
        raise ToolError(f"({x}, {y}) is outside the last screenshot ({_view['width']}x{_view['height']}).")
    left, top = _view["left"], _view["top"]
    if _view["hwnd"] and user32.IsWindow(_view["hwnd"]):
        left, top = _rect(_view["hwnd"])[:2]  # the window may have moved since the screenshot
    return round(left + x / _view["scale"]), round(top + y / _view["scale"])


def _element_center(element_id: str) -> tuple[int, int]:
    from . import uia_tools

    element = uia_tools._registry.get(element_id.strip())
    if element is None:
        raise ToolError(f"No element {element_id}; read the window again.")
    r = element.BoundingRectangle
    if r.width() <= 0 or r.height() <= 0:
        raise ToolError(f"Element {element_id} is not visible on screen.")
    return (r.left + r.right) // 2, (r.top + r.bottom) // 2


def target_name(x: float | None, y: float | None, element_id: str = "") -> str:
    """Name of the control under a position (used by the send guard before clicking)."""
    import uiautomation as auto

    try:
        if element_id:
            from . import uia_tools

            element = uia_tools._registry.get(element_id.strip())
            return (element.Name or "") if element else ""
        if x is None or y is None:
            return ""
        sx, sy = _to_screen(x, y)
        ctrl = auto.ControlFromPoint(sx, sy)
        return f"{ctrl.Name or ''} {ctrl.HelpText or ''}" if ctrl else ""
    except Exception:
        return ""


_FLAGS = {"left": (0x0002, 0x0004), "right": (0x0008, 0x0010), "middle": (0x0020, 0x0040)}


def _button(button: str, down: bool) -> None:
    user32.mouse_event(_FLAGS[button][0 if down else 1], 0, 0, 0, 0)


def mouse(action: str, x: float | None = None, y: float | None = None, to_x: float | None = None,
          to_y: float | None = None, element_id: str = "", amount: int = 3, window: str = "") -> str:
    """click | double_click | right_click | middle_click | move | drag | scroll_up | scroll_down | scroll_left | scroll_right.

    Before acting, the target app is brought to the front and checked: the app named in
    `window`, else the app of the last window screenshot. Nothing is clicked if that fails
    or if the position is covered by another window.
    """
    target, title = 0, ""
    if window:
        target, title = _focus(window)
        if _view["hwnd"] not in (0, target) and x is not None and not element_id:
            raise ToolError(f"'{title}' is in front now, but the last screenshot wasn't of it. "
                            f"Take screenshot(window='{window}') and click using that.")
    elif _view["hwnd"] and user32.IsWindow(_view["hwnd"]) and not element_id:
        target, title = _view["hwnd"], _view["title"]
        from . import uia_tools

        uia_tools.bring_to_front(target, title)
    if element_id:
        sx, sy = _element_center(element_id)
    elif x is not None and y is not None:
        sx, sy = _to_screen(x, y)
    elif action.startswith("scroll"):
        pt = wintypes.POINT()
        user32.GetCursorPos(ctypes.byref(pt))
        sx, sy = pt.x, pt.y
    else:
        raise ToolError("Give x and y (pixels in the last screenshot) or an element_id.")
    if target:
        under = _root_at(sx, sy)
        if under != target:
            raise ToolError(f"That position is over '{_title(under) or 'another window'}', not '{title}', so nothing was clicked. "
                            f"Take screenshot(window='{title}') again.")
    user32.SetCursorPos(sx, sy)
    time.sleep(0.05)
    if action in ("click", "double_click", "right_click", "middle_click"):
        button = {"right_click": "right", "middle_click": "middle"}.get(action, "left")
        for _ in range(2 if action == "double_click" else 1):
            _button(button, True)
            _button(button, False)
            time.sleep(0.05)
    elif action == "drag":
        if to_x is None or to_y is None:
            raise ToolError("drag needs to_x and to_y.")
        ex, ey = _to_screen(to_x, to_y)
        _button("left", True)
        for i in range(1, 21):
            user32.SetCursorPos(sx + (ex - sx) * i // 20, sy + (ey - sy) * i // 20)
            time.sleep(0.015)
        _button("left", False)
    elif action.startswith("scroll"):
        wheel = 120 * max(1, int(amount))
        if action in ("scroll_up", "scroll_down"):
            user32.mouse_event(0x0800, 0, 0, wheel if action == "scroll_up" else -wheel, 0)
        else:
            user32.mouse_event(0x01000, 0, 0, wheel if action == "scroll_right" else -wheel, 0)
    elif action != "move":
        raise ToolError("action: click, double_click, right_click, middle_click, move, drag, scroll_up/down/left/right.")
    time.sleep(0.35)  # let the app react before the next look
    where = f"in '{title}' (checked it was in front)" if target else f"over '{_title(_root_at(sx, sy))}'"
    return (f"Did {action.replace('_', ' ')} at screen ({sx}, {sy}) {where}. "
            f"Foreground window now: '{_title(user32.GetForegroundWindow())}'. Take a screenshot to see the result.")


def type_text(text: str, window: str = "") -> str:
    """Type text with the real keyboard. With `window`, that app is brought to the front and
    checked first; without it, the text goes to whatever has focus (never NAND's own box)."""
    from .abilities import _send
    from .uia_tools import SELF_TITLE

    if window:
        hwnd, _title_ = _focus(window)
    elif _title(user32.GetForegroundWindow()) == SELF_TITLE:
        raise ToolError("NAND's own command box has the keyboard. Pass window='<app>' so the text goes to that app.")
    else:
        hwnd = user32.GetForegroundWindow()
    start = hwnd

    unicode, keyup = 0x0004, 0x0002
    for ch in text:
        if user32.GetForegroundWindow() != start and user32.GetAncestor(user32.GetForegroundWindow(), 3) != start:
            raise ToolError(f"Stopped typing: another window came to the front ('{_title(user32.GetForegroundWindow())}').")
        if ch == "\n":
            _send((0x0D, 0, 0), (0x0D, 0, keyup))
        elif ch == "\t":
            _send((0x09, 0, 0), (0x09, 0, keyup))
        elif ch != "\r":
            units = ch.encode("utf-16-le")
            for i in range(0, len(units), 2):
                code = int.from_bytes(units[i:i + 2], "little")
                _send((0, code, unicode), (0, code, unicode | keyup))
        time.sleep(0.004)
    buf = ctypes.create_unicode_buffer(256)
    user32.GetWindowTextW(user32.GetForegroundWindow(), buf, 256)
    return f"Typed {len(text)} characters into '{buf.value}'."
