"""Tests run without a model server, a GPU or any app open: they cover the pure logic
that decides what NAND does, not the Windows automation itself."""

import os

os.environ.setdefault("NAND_WARMUP", "0")
