"""Start NAND Intelligence from a source checkout: same as `python -m nand` (see nand/cli.py)."""

import sys

from nand.cli import main

if __name__ == "__main__":
    sys.exit(main())
