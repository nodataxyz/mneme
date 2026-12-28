"""Puts memo's lib/ (todo_format: the TODO.md format; places: where stores, clones and
notebooks are; focus: the focus list; declarations: what a note declares) on the import path;
imported first by the modules that need it."""

import sys
from pathlib import Path

LIB = Path(__file__).resolve().parents[3] / "lib"
if str(LIB) not in sys.path:
    sys.path.insert(0, str(LIB))
