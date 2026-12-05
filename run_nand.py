"""Start NAND Intelligence (local-only: the brain runs on this computer's GPU).

    python run_nand.py            # floating command box
    python run_nand.py --ask      # ask before sends, key presses and system commands
    python run_nand.py --cli      # type commands in this terminal instead
    python run_nand.py --check    # check llama.cpp, the model, the GPU and the local server
    python run_nand.py --browser  # open NAND's Chrome on Outlook to sign in once
    python run_nand.py --server   # run only the local brain, in this window (for testing)

NAND starts llama-server itself (and stops it when NAND closes) using the
settings in nand/local_server.py and nand_local.json.
"""

import argparse
import atexit
import sys


def main() -> None:
    parser = argparse.ArgumentParser(description="NAND Intelligence (local)")
    parser.add_argument("--cli", action="store_true", help="use the terminal instead of the floating box")
    parser.add_argument("--ask", action="store_true", help="confirm risky actions before running them")
    parser.add_argument("--check", action="store_true", help="check llama.cpp, model, GPU and server")
    parser.add_argument("--browser", action="store_true", help="open NAND's Chrome window on Outlook so you can sign in once")
    parser.add_argument("--server", action="store_true", help="run only the local llama-server in this window (Ctrl+C stops it)")
    args = parser.parse_args()
    autonomy = "ask" if args.ask else "full"

    if args.browser:
        from nand import browser_tools

        print(browser_tools.open_url("https://outlook.office.com/mail/"))
        print("Sign in there once (and to any other sites you want NAND to use). The sign-in is remembered.")
        return

    from nand import local_server

    if args.check:
        print(local_server.describe())
        return

    if args.server:
        import subprocess

        exe, model = local_server.find_llama_server(), local_server.find_model()
        cmd = [exe] + local_server.server_args(exe, model)
        print(" ".join(cmd))
        print()
        print(f"Local brain at {local_server.BASE_URL}/v1 (Ctrl+C to stop)")
        try:
            return subprocess.call(cmd)
        except KeyboardInterrupt:
            return 0

    atexit.register(local_server.stop)

    if args.cli:
        from nand.agent import Agent

        def confirm(text: str) -> bool:
            return input(f"Allow? {text} [y/N] ").strip().lower() == "y"

        agent = Agent(on_status=lambda s: print(f"  … {s}"), confirm=confirm, autonomy=autonomy)
        print("NAND Intelligence, local (terminal mode). Type a command, 'new' to reset, Ctrl+C to quit.")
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
        from nand.command_box import CommandBox

        CommandBox(autonomy=autonomy).run()


if __name__ == "__main__":
    sys.exit(main())
