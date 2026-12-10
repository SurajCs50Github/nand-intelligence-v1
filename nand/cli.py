"""Command-line entry point.

    nand                 floating command box (local model)
    nand --openai        use OpenAI's API (needs OPENAI_API_KEY)
    nand --cli           type commands in the terminal instead
    nand --ask           confirm sends, clicks and system commands first
    nand --check         check the model server, model file and GPU
    nand --browser       open NAND's Chrome window to sign in to sites once
    nand --usage-report  summarize the local activity log (no command text)
    nand --server        run only the local model server in this window

`python -m nand` and `python run_nand.py` do the same.
"""

import argparse
import atexit
import os
import sys

from . import __version__

OPENAI_URL = "https://api.openai.com/v1"
OPENAI_DEFAULT_MODEL = "gpt-6.2-sol"


def openai_key() -> str:
    """OPENAI_API_KEY from this terminal, or from the Windows user settings where setx saves it."""
    key = os.environ.get("OPENAI_API_KEY", "").strip()
    if key:
        return key
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as env:
            return str(winreg.QueryValueEx(env, "OPENAI_API_KEY")[0]).strip()
    except OSError:
        return ""


def main() -> int:
    parser = argparse.ArgumentParser(prog="nand", description="NAND Intelligence: tell your Windows computer what to do.")
    parser.add_argument("--cli", action="store_true", help="use the terminal instead of the floating box")
    parser.add_argument("--ask", action="store_true", help="confirm risky actions before running them")
    parser.add_argument("--check", action="store_true", help="check llama.cpp, model, GPU and server")
    parser.add_argument("--browser", action="store_true", help="open NAND's Chrome window on Outlook so you can sign in once")
    parser.add_argument("--server", action="store_true", help="run only the local llama-server in this window (Ctrl+C stops it)")
    parser.add_argument("--openai", action="store_true", help="use OpenAI's API instead of the local model")
    parser.add_argument("--model", default="", help=f"model name for --openai (default {OPENAI_DEFAULT_MODEL})")
    parser.add_argument("--usage-report", action="store_true", help="summarize the local activity log (no command text)")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    args = parser.parse_args()
    autonomy = "ask" if args.ask else "full"

    if args.openai:
        key = openai_key()
        if not key:
            print('No OpenAI key found. Run:  setx OPENAI_API_KEY "your-key"  and open a new terminal.', file=sys.stderr)
            return 1
        # Set before any nand module is imported: they read these settings once.
        os.environ["NAND_BASE_URL"] = OPENAI_URL
        os.environ["NAND_API_KEY"] = key
        os.environ["NAND_MODEL"] = args.model or os.environ.get("NAND_MODEL", "").strip() or OPENAI_DEFAULT_MODEL

    if args.usage_report:
        from . import activity

        print(activity.write_usage_summary())
        return 0

    if args.browser:
        from . import browser_tools

        print(browser_tools.open_url("https://outlook.office.com/mail/"))
        print("Sign in there once (and to any other sites you want NAND to use). The sign-in is remembered.")
        return 0

    from . import local_server

    if args.check:
        from . import prompt_cache

        if prompt_cache.is_local():
            print(local_server.describe())
        else:
            from .agent import MODEL

            print(f"Your model server: {prompt_cache.BASE_URL}  model: {MODEL}  "
                  f"API key: {'set' if prompt_cache.API_KEY != 'local' else 'not set'}")
            print(prompt_cache.warm_up(prompt_cache.make_client(), MODEL, "You are a test.", []))
        return 0

    if args.server:
        import subprocess

        exe, model = local_server.find_llama_server(), local_server.find_model()
        cmd = local_server.server_args(exe, model)
        print(" ".join(cmd))
        print()
        print(f"Local brain at {local_server.BASE_URL}/v1 (Ctrl+C to stop)")
        try:
            return subprocess.call(cmd)
        except KeyboardInterrupt:
            return 0

    atexit.register(local_server.stop)

    if args.cli:
        from .agent import Agent

        def confirm(text: str) -> bool:
            return input(f"Allow? {text} [y/N] ").strip().lower() == "y"

        agent = Agent(on_status=lambda s: print(f"  … {s}"), confirm=confirm, autonomy=autonomy)
        print("NAND Intelligence (terminal mode). Type a command, 'new' to reset, Ctrl+C to quit.")
        while True:
            try:
                command = input("\n> ").strip()
            except (EOFError, KeyboardInterrupt):
                break
            if not command:
                continue
            if command.lower() in ("new", "reset"):
                agent.reset()
                print("New conversation.")
                continue
            print(agent.run(command))
    else:
        from .command_box import CommandBox

        CommandBox(autonomy=autonomy).run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
