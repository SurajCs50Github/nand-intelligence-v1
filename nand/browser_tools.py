"""Code-level Chrome control over the Chrome DevTools Protocol (via Playwright).

Instead of reading the screen, NAND talks to Chrome's engine directly: it reads
the page's accessibility tree as text, clicks and fills elements by role and
name, and can run JavaScript in the page. Actions take milliseconds.

Chrome only allows this on a separate profile, so NAND runs its own Chrome
window (profile in %LOCALAPPDATA%\\NAND\\chrome-profile). Sign in to Outlook,
Gmail etc. there once; the sign-in is remembered.
"""

from __future__ import annotations

import os
import queue
import socket
import subprocess
import threading
import time
from concurrent.futures import Future

from .uia_tools import ToolError

CDP_PORT = int(os.environ.get("NAND_CDP_PORT", "9222"))
PROFILE_DIR = os.path.join(os.environ.get("LOCALAPPDATA", "."), "NAND", "chrome-profile")
CHROME_PATHS = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
]
ACTION_TIMEOUT_MS = 6000
MAX_SNAPSHOT = 14000


def _port_open() -> bool:
    try:
        with socket.create_connection(("127.0.0.1", CDP_PORT), timeout=0.3):
            return True
    except OSError:
        return False


def _launch_chrome(url: str = "about:blank") -> None:
    exe = next((p for p in CHROME_PATHS if os.path.exists(p)), None)
    if exe is None:
        raise ToolError("Google Chrome is not installed.")
    os.makedirs(PROFILE_DIR, exist_ok=True)
    subprocess.Popen([exe, f"--remote-debugging-port={CDP_PORT}", f"--user-data-dir={PROFILE_DIR}",
                      "--no-first-run", "--no-default-browser-check", url])
    for _ in range(60):
        if _port_open():
            return
        time.sleep(0.15)
    raise ToolError("NAND's Chrome window did not start.")


class _Browser(threading.Thread):
    """Playwright's sync API must stay on one thread, so every browser call runs here."""

    def __init__(self) -> None:
        super().__init__(daemon=True, name="nand-browser")
        self.jobs: queue.Queue = queue.Queue()
        self.pw = None
        self.browser = None
        self.page = None
        self.start()

    def run(self) -> None:
        from playwright.sync_api import sync_playwright

        self.pw = sync_playwright().start()
        while True:
            fn, fut = self.jobs.get()
            try:
                fut.set_result(fn())
            except Exception as exc:  # surfaced to the agent as a tool error
                fut.set_exception(exc)

    def call(self, fn, timeout: float = 45.0):
        fut: Future = Future()
        self.jobs.put((fn, fut))
        return fut.result(timeout=timeout)

    # -- runs on the browser thread --------------------------------------
    def ensure(self):
        if self.browser is None or not self.browser.is_connected():
            if not _port_open():
                _launch_chrome()
            self.browser = self.pw.chromium.connect_over_cdp(f"http://127.0.0.1:{CDP_PORT}")
            self.page = None
        ctx = self.browser.contexts[0] if self.browser.contexts else self.browser.new_context()
        pages = [p for p in ctx.pages if not p.url.startswith("devtools://")]
        if self.page is None or self.page.is_closed():
            self.page = pages[-1] if pages else ctx.new_page()
        return ctx

    def current(self):
        self.ensure()
        return self.page


_browser: _Browser | None = None
_lock = threading.Lock()


def _b() -> _Browser:
    global _browser
    with _lock:
        if _browser is None:
            _browser = _Browser()
    return _browser


def _locator(page, role: str, name: str, nth: int):
    if role:
        loc = page.get_by_role(role, name=name or None) if name else page.get_by_role(role)
    else:
        loc = page.get_by_text(name)
    count = loc.count()
    if count == 0:
        raise ToolError(f"Nothing on the page matches role='{role}' name='{name}'. Take a browser_snapshot to see the exact names.")
    return loc.nth(min(nth, count - 1)), count


def _where(page) -> str:
    return f"[{page.title()[:80]}] {page.url[:150]}"


# ---------------------------------------------------------------- tools

def open_url(url: str, new_tab: bool = False) -> str:
    def job():
        b = _b()
        ctx = b.ensure()
        if new_tab or b.page is None:
            b.page = ctx.new_page()
        b.page.goto(url if "://" in url else "https://" + url, wait_until="domcontentloaded", timeout=30000)
        b.page.bring_to_front()
        return "Opened " + _where(b.page)
    return _b().call(job)


def tabs() -> str:
    def job():
        b = _b()
        ctx = b.ensure()
        lines = []
        for i, p in enumerate(ctx.pages):
            mark = " (current)" if p == b.page else ""
            lines.append(f"{i}: [{p.title()[:70]}] {p.url[:120]}{mark}")
        return "\n".join(lines) or "No tabs."
    return _b().call(job)


def switch_tab(index: int) -> str:
    def job():
        b = _b()
        ctx = b.ensure()
        if not 0 <= int(index) < len(ctx.pages):
            raise ToolError(f"No tab {index}.")
        b.page = ctx.pages[int(index)]
        b.page.bring_to_front()
        return "Now on " + _where(b.page)
    return _b().call(job)


def snapshot(scope: str = "") -> str:
    """The page as an accessibility tree in text: roles, names and values, ready for get_by_role."""
    def job():
        page = _b().current()
        target = page.locator(scope).first if scope else page.locator("body")
        text = target.aria_snapshot(timeout=ACTION_TIMEOUT_MS)
        if len(text) > MAX_SNAPSHOT:
            text = text[:MAX_SNAPSHOT] + "\n... (truncated; pass scope='main' or another CSS selector to narrow it)"
        return _where(page) + "\n" + text
    return _b().call(job)


def click(role: str, name: str, nth: int = 0) -> str:
    def job():
        page = _b().current()
        loc, count = _locator(page, role, name, nth)
        loc.click(timeout=ACTION_TIMEOUT_MS)
        return f"Clicked {role or 'text'} '{name}' ({count} match{'es' if count > 1 else ''}). Now: {_where(page)}"
    return _b().call(job)


def fill(role: str, name: str, text: str, nth: int = 0) -> str:
    def job():
        page = _b().current()
        loc, _count = _locator(page, role, name, nth)
        loc.fill(text, timeout=ACTION_TIMEOUT_MS)
        try:
            now = loc.input_value(timeout=500)
        except Exception:
            now = loc.inner_text(timeout=500)
        return f"Filled {role} '{name}'. It now reads: '{now[:300]}'"
    return _b().call(job)


def press(key: str) -> str:
    def job():
        page = _b().current()
        page.keyboard.press(key)
        return f"Pressed {key}. Now: {_where(page)}"
    return _b().call(job)


def run_js(code: str) -> str:
    def job():
        page = _b().current()
        result = page.evaluate(code)
        return str(result)[:MAX_SNAPSHOT]
    return _b().call(job)
