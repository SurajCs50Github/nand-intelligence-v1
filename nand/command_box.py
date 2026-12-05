"""The floating command box: a small always-on-top bar you type commands into.

Ctrl+Alt+Space brings it to the front from any app. Enter runs the command;
Esc stops a running task. Type "new" to start a fresh conversation.
"""

from __future__ import annotations

import ctypes
import queue
import threading
import tkinter as tk
from ctypes import wintypes
from tkinter import messagebox

from . import abilities, usage_diary
from .agent import Agent
from .uia_tools import SELF_TITLE

BG, PANEL, FG, MUTED, ACCENT, ERR = "#15171c", "#1f2229", "#f2f3f5", "#9aa0aa", "#7aa2ff", "#ff8a80"
PLACEHOLDER = "Tell your computer what to do…"
SPINNER = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"


def _dpi_aware() -> None:
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass


def _hotkey_listener(callback) -> None:
    """Ctrl+Alt+Space anywhere in Windows calls `callback`."""
    MOD_ALT, MOD_CONTROL, MOD_NOREPEAT, VK_SPACE, WM_HOTKEY = 0x1, 0x2, 0x4000, 0x20, 0x0312
    user32 = ctypes.windll.user32
    if not user32.RegisterHotKey(None, 1, MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, VK_SPACE):
        return
    msg = wintypes.MSG()
    while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) != 0:
        if msg.message == WM_HOTKEY:
            callback()


class CommandBox:
    def __init__(self, autonomy: str = "full"):
        _dpi_aware()
        self.root = tk.Tk()
        self.root.title(SELF_TITLE)
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.attributes("-alpha", 0.97)
        self.root.configure(bg=BG)
        self.events: queue.Queue = queue.Queue()
        self.busy = False
        self._spin = 0
        usage_diary.start()
        self.agent = Agent(on_status=lambda s: self.events.put(("status", s)), confirm=self._confirm_from_worker,
                           autonomy=autonomy, on_result=lambda r: self.events.put(("timer", r)))
        self._build()
        self._place()
        threading.Thread(target=_hotkey_listener, args=(lambda: self.events.put(("summon", None)),), daemon=True).start()
        self.root.after(60, self._pump)

    # ------------------------------------------------------------ layout
    def _build(self) -> None:
        frame = tk.Frame(self.root, bg=BG, highlightthickness=1, highlightbackground="#2c313a")
        frame.pack(fill="both", expand=True)

        top = tk.Frame(frame, bg=BG)
        top.pack(fill="x", padx=12, pady=(10, 4))
        self.logo = tk.Label(top, text="◆ NAND", fg=ACCENT, bg=BG, font=("Segoe UI Semibold", 10))
        self.logo.pack(side="left")
        for widget in (top, self.logo):
            widget.bind("<ButtonPress-1>", self._drag_start)
            widget.bind("<B1-Motion>", self._drag_move)
        close = tk.Label(top, text="✕", fg=MUTED, bg=BG, font=("Segoe UI", 10), cursor="hand2")
        close.pack(side="right")
        close.bind("<Button-1>", lambda _e: self.root.destroy())
        new = tk.Label(top, text="new chat", fg=MUTED, bg=BG, font=("Segoe UI", 9), cursor="hand2")
        new.pack(side="right", padx=(0, 12))
        new.bind("<Button-1>", lambda _e: self._new_session())

        box = tk.Frame(frame, bg=PANEL)
        box.pack(fill="x", padx=12)
        self.entry = tk.Entry(box, bg=PANEL, fg=MUTED, insertbackground=FG, relief="flat",
                              font=("Segoe UI", 13), width=44)
        self.entry.pack(fill="x", padx=10, pady=8)
        self.entry.insert(0, PLACEHOLDER)
        self.entry.bind("<FocusIn>", self._clear_placeholder)
        self.entry.bind("<Return>", self._submit)
        self.entry.bind("<Up>", self._recall)
        self.root.bind("<Escape>", self._stop)

        self.status = tk.Label(frame, text="Ready.  Ctrl+Alt+Space from any app · Esc to stop", fg=MUTED, bg=BG,
                               font=("Segoe UI", 9), anchor="w", justify="left", wraplength=520)
        self.status.pack(fill="x", padx=14, pady=(6, 10))
        self.last_command = ""

    def _place(self) -> None:
        self.root.update_idletasks()
        w, h = 580, self.root.winfo_reqheight()
        x = (self.root.winfo_screenwidth() - w) // 2
        y = self.root.winfo_screenheight() - h - 90
        self.root.geometry(f"{w}x{h}+{x}+{y}")

    def _drag_start(self, e) -> None:
        self._dx, self._dy = e.x_root - self.root.winfo_x(), e.y_root - self.root.winfo_y()

    def _drag_move(self, e) -> None:
        self.root.geometry(f"+{e.x_root - self._dx}+{e.y_root - self._dy}")

    # ------------------------------------------------------------ input
    def _clear_placeholder(self, _e=None) -> None:
        if self.entry.get() == PLACEHOLDER:
            self.entry.delete(0, "end")
            self.entry.config(fg=FG)

    def _recall(self, _e=None) -> None:
        if self.last_command and not self.busy:
            self._clear_placeholder()
            self.entry.delete(0, "end")
            self.entry.insert(0, self.last_command)

    def _submit(self, _e=None) -> None:
        command = self.entry.get().strip()
        if self.busy or not command or command == PLACEHOLDER:
            return
        if command.lower() in ("new", "new chat", "reset", "clear"):
            self.entry.delete(0, "end")
            self._new_session()
            return
        from .learning_log import add_entry, parse_command

        log_entry = parse_command(command)
        if log_entry is not None:  # "log: ..." / "log breaks: ..." goes straight to the learning log
            self.entry.delete(0, "end")
            self._set_status(add_entry(*log_entry), MUTED)
            return
        diary_action = usage_diary.parse_command(command)
        if diary_action is not None:  # "rate good/bad: ..." and "privacy report" answer instantly, no AI call
            self.entry.delete(0, "end")
            kind, args = diary_action
            self._set_status(usage_diary.privacy_report() if kind == "privacy" else usage_diary.rate(*args), MUTED)
            return
        self.last_command = command
        self.entry.delete(0, "end")
        self.busy = True
        self._set_status(f"“{command}”", MUTED)
        threading.Thread(target=self._work, args=(command,), daemon=True).start()

    def _work(self, command: str) -> None:
        import time

        started = time.perf_counter()
        try:
            result = self.agent.run(command)
            self.events.put(("done", result))
        except Exception as exc:
            result = f"{type(exc).__name__}: {exc}"
            self.events.put(("error", result))
        try:
            usage_diary.record(command, result, time.perf_counter() - started)
        except Exception:
            pass  # the diary must never break the assistant

    def _stop(self, _e=None) -> None:
        if self.busy:
            self.agent.cancel()
            self._set_status("Stopping…", MUTED)

    def _new_session(self) -> None:
        if not self.busy:
            self.agent.reset()
            self._set_status("New conversation. What next?", MUTED)

    # ------------------------------------------------------------ ask mode
    def _confirm_from_worker(self, text: str) -> bool:
        answer: dict = {}
        done = threading.Event()
        self.events.put(("confirm", (text, answer, done)))
        done.wait()
        return answer.get("ok", False)

    # ------------------------------------------------------------ event pump
    def _set_status(self, text: str, color: str = FG) -> None:
        self.status.config(text=text, fg=color)

    def _summon(self) -> None:
        self.root.deiconify()
        self.root.lift()
        self.root.attributes("-topmost", True)
        self.root.focus_force()
        self.entry.focus_set()

    def _pump(self) -> None:
        try:
            while True:
                kind, payload = self.events.get_nowait()
                if kind == "status" and (payload.startswith("Ready.") or payload.startswith("Local brain failed")):
                    if not self.busy:
                        self._set_status(payload, MUTED if payload.startswith("Ready.") else ERR)
                elif kind == "status":
                    self._spin = (self._spin + 1) % len(SPINNER)
                    self._set_status(f"{SPINNER[self._spin]}  {payload}…", ACCENT)
                elif kind == "done":
                    self.busy = False
                    self._set_status(payload, FG)
                    self._summon()
                    if abilities.VOICE_REPLIES:
                        abilities.speak(payload)
                elif kind == "timer":
                    self._set_status(payload, ACCENT)
                    if abilities.VOICE_REPLIES:
                        abilities.speak(payload.lstrip("⏰ "))
                elif kind == "error":
                    self.busy = False
                    self._set_status(payload, ERR)
                elif kind == "summon":
                    self._summon()
                elif kind == "confirm":
                    text, answer, done = payload
                    answer["ok"] = messagebox.askyesno(SELF_TITLE, f"Allow this action?\n\n{text}", parent=self.root)
                    done.set()
        except queue.Empty:
            pass
        self.root.after(60, self._pump)

    def run(self) -> None:
        self._summon()
        self.root.mainloop()
