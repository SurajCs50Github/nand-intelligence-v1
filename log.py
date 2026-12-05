"""Add to the learning log.

    python log.py works "WhatsApp draft in 0.3 s" "After caching the message box."
    python log.py breaks "Typed into the wrong window" "Windows blocked switching focus."
    python log.py                      # show the last entries

Kinds: works, breaks, surprise, decision, measurement, idea.
"""

import sys

from nand.learning_log import KINDS, add_entry, recent


def main() -> None:
    args = sys.argv[1:]
    if not args:
        print(recent(10))
        return
    if args[0].lower() not in KINDS or len(args) < 2:
        print(__doc__)
        sys.exit(1)
    print(add_entry(args[0], args[1], " ".join(args[2:])))


if __name__ == "__main__":
    main()
