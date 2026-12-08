# -*- mode: python ; coding: utf-8 -*-

from pathlib import Path
import sys

root = Path.cwd()
python_root = Path(sys.base_prefix)
data_files = [
    path
    for path in (root / "data").iterdir()
    if path.name != "words_alpha_raw.txt" and path.suffix in {".txt", ".md", ".json"}
]
tkinter_dir = python_root / "Lib" / "tkinter"
tkinter_files = list(tkinter_dir.glob("*.py")) if tkinter_dir.exists() else []
tcl_candidates = [
    (python_root / "Library" / "lib" / "tcl8.6", "_tcl_data"),
    (python_root / "tcl" / "tcl8.6", "_tcl_data"),
]
tk_candidates = [
    (python_root / "Library" / "lib" / "tk8.6", "_tk_data"),
    (python_root / "tcl" / "tk8.6", "_tk_data"),
]
tk_dll_candidates = [
    python_root / "Library" / "bin" / "tcl86t.dll",
    python_root / "DLLs" / "tcl86t.dll",
    python_root / "Library" / "bin" / "tk86t.dll",
    python_root / "DLLs" / "tk86t.dll",
]
tk_binaries = [(str(path), ".") for path in tk_dll_candidates if path.exists()]
tk_datas = [
    (str(path), target)
    for path, target in [*tcl_candidates, *tk_candidates]
    if path.exists()
]

a = Analysis(
    ["run_gui.py"],
    pathex=[str(root)],
    binaries=tk_binaries,
    datas=[
        *((str(path), "data") for path in data_files),
        *((str(path), "tkinter") for path in tkinter_files),
        *tk_datas,
    ],
    hiddenimports=["tkinter", "_tkinter"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=["pyinstaller_runtime_hook.py"],
    excludes=["pytest", "unittest"],
    noarchive=False,
    optimize=1,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="WordleSolver",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
