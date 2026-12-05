"""Backend connector for classic Outlook through its COM object model.

This is the "fast path": no screen reading at all. It works with classic
Outlook (OUTLOOK.EXE). The new Outlook app has no COM interface; for it the
agent falls back to UI Automation like any other app.
"""

from __future__ import annotations

import html

from .uia_tools import ToolError

OL_FOLDER_INBOX = 6
OL_FOLDER_SENT = 5
OL_MAIL_ITEM = 43


def _outlook():
    try:
        import pythoncom
        import win32com.client
    except ImportError as exc:  # pragma: no cover
        raise ToolError("pywin32 is not installed.") from exc
    import subprocess

    running = subprocess.run(["tasklist", "/FI", "IMAGENAME eq OUTLOOK.EXE", "/NH"], capture_output=True, text=True).stdout
    if "OUTLOOK.EXE" not in running.upper():
        raise ToolError("The classic Outlook desktop app is not running. Use Outlook in the browser with the UI Automation tools.")
    pythoncom.CoInitialize()
    try:
        app = win32com.client.Dispatch("Outlook.Application")
        return app, app.GetNamespace("MAPI")
    except Exception as exc:
        raise ToolError(
            "Classic Outlook is not available through COM (it may be the new Outlook, or not signed in). "
            "Use the UI Automation tools on the Outlook window instead."
        ) from exc


def _folder(ns, which: str):
    return ns.GetDefaultFolder(OL_FOLDER_SENT if which.lower().startswith("sent") else OL_FOLDER_INBOX)


def list_messages(folder: str = "inbox", from_contains: str = "", subject_contains: str = "", limit: int = 10) -> str:
    _, ns = _outlook()
    items = _folder(ns, folder).Items
    items.Sort("[ReceivedTime]", True)
    want_from, want_subj = from_contains.lower(), subject_contains.lower()
    out, scanned = [], 0
    item = items.GetFirst()
    while item is not None and len(out) < int(limit) and scanned < 500:
        scanned += 1
        if getattr(item, "Class", None) == OL_MAIL_ITEM:
            sender = f"{item.SenderName} <{getattr(item, 'SenderEmailAddress', '')}>"
            to = getattr(item, "To", "")
            who = (sender + " " + to).lower()
            if (not want_from or want_from in who) and (not want_subj or want_subj in item.Subject.lower()):
                body = " ".join((item.Body or "").split())[:300]
                out.append(
                    f"entry_id={item.EntryID}\n  from: {sender}\n  to: {to}\n  subject: {item.Subject}\n"
                    f"  received: {item.ReceivedTime}\n  preview: {body}"
                )
        item = items.GetNext()
    return "\n".join(out) if out else "No matching messages."


def _html_body(text: str) -> str:
    return "<div style='font-family:Calibri,Arial,sans-serif;font-size:11pt'>" + html.escape(text).replace("\n", "<br>") + "</div>"


def reply(entry_id: str, body: str, reply_all: bool = False, send: bool = False) -> str:
    _, ns = _outlook()
    try:
        original = ns.GetItemFromID(entry_id)
    except Exception as exc:
        raise ToolError("No message with that entry_id; call outlook_list_messages again.") from exc
    msg = original.ReplyAll() if reply_all else original.Reply()
    msg.HTMLBody = _html_body(body) + msg.HTMLBody  # keep the quoted original below
    if send:
        msg.Send()
        return f"Reply sent to {original.SenderName} (subject: {msg.Subject})."
    msg.Display()
    return f"Reply drafted and opened on screen for {original.SenderName} (not sent)."


def new_email(to: str, subject: str, body: str, send: bool = False) -> str:
    app, _ = _outlook()
    msg = app.CreateItem(0)
    msg.To, msg.Subject = to, subject
    msg.HTMLBody = _html_body(body)
    if send:
        msg.Send()
        return f"Email sent to {to}."
    msg.Display()
    return f"Email to {to} drafted and opened on screen (not sent)."
