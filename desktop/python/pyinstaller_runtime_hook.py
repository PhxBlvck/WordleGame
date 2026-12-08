import os
import sys


if hasattr(sys, "_MEIPASS"):
    base = sys._MEIPASS
    if base not in sys.path:
        sys.path.insert(0, base)
    os.environ.setdefault("TCL_LIBRARY", os.path.join(base, "_tcl_data"))
    os.environ.setdefault("TK_LIBRARY", os.path.join(base, "_tk_data"))
