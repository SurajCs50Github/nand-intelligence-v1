"""Where NAND keeps its files.

The code folder is never written to. Everything NAND creates (settings, routines,
scenes, the activity log, undo data, the model server's log) lives in one data
folder: %LOCALAPPDATA%\\NAND by default, or NAND_HOME if that is set.
"""

from __future__ import annotations

import os
import shutil

PACKAGE_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_DIR = os.path.dirname(PACKAGE_DIR)
DATA_DIR = os.environ.get("NAND_HOME") or os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "NAND")


def data_file(name: str, legacy: str = "") -> str:
    """Path of `name` in the data folder.

    Versions before 1.0 kept some files in the project folder; if one is found there
    and the data folder has none yet, it is copied over (never moved or deleted).
    """
    path = os.path.join(DATA_DIR, name)
    old = os.path.join(PROJECT_DIR, legacy or name)
    if not os.path.exists(path) and os.path.isfile(old):
        try:
            os.makedirs(DATA_DIR, exist_ok=True)
            shutil.copy2(old, path)
        except OSError:
            pass
    return path
