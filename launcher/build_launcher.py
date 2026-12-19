"""Builds dist/SPMSS.AP.Launcher.exe: a single self-contained installer & launcher bundling:
  - The GUI launcher & installer (launcher.py + ui.py)
  - The patched Zakuro PC Recomp executable with built-in Archipelago client (zakuro.exe)
  - sticker_star.apworld (1,671 checks)
  - Paper Mario Sticker Star.yaml (template player options)
  - Open-source license notices

Nothing from the copyrighted 3DS ROM is included.
Usage:
    python launcher/build_launcher.py
"""
import os
import shutil
import subprocess
import sys

import PyInstaller.__main__

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BUILD = os.path.join(ROOT, "build", "launcher_build")
DIST = os.environ.get("SPMSS_DIST_DIR") or os.path.join(ROOT, "dist")
os.makedirs(BUILD, exist_ok=True)
os.makedirs(DIST, exist_ok=True)

# 1. Repackage sticker_star.apworld and keep a copy at repo root as well as dist/
subprocess.run([sys.executable, os.path.join(ROOT, "tools", "package_apworld.py")], check=True)
dist_apw = os.path.join(DIST, "sticker_star.apworld")
root_apw = os.path.join(ROOT, "sticker_star.apworld")
if os.path.isfile(dist_apw):
    shutil.copy2(dist_apw, root_apw)

# 2. Generate multi-size .ico directly from ui.icon()
sys.path.insert(0, HERE)
import ui  # noqa: E402

ico_path = os.path.abspath(os.path.join(BUILD, "launcher.ico"))
ui.icon().save(ico_path, sizes=[(n, n) for n in (16, 24, 32, 48, 64, 128, 256)])

# 3. Verify zakuro.exe is built and present
zakuro_exe = os.path.join(ROOT, "zakuro.exe")
if not os.path.isfile(zakuro_exe):
    raise FileNotFoundError(f"Missing {zakuro_exe}! Build zakuro.exe first.")

data = [
    ("zakuro.exe", "."),
    ("sticker_star.apworld", "."),
    ("Paper Mario Sticker Star.yaml", "."),
    ("LICENSE", "."),
]
if os.path.isfile(os.path.join(ROOT, "LICENSE-zakuro.txt")):
    data.append(("LICENSE-zakuro.txt", "."))

args = [
    os.path.join(HERE, "launcher.py"),
    "--name",
    "SPMSS.AP.Launcher",
    "--onefile",
    "--windowed",
    "--noconfirm",
    "--clean",
    "--icon",
    ico_path,
    "--paths",
    HERE,
    "--hidden-import",
    "ui",
    "--exclude-module",
    "numpy",
    "--distpath",
    DIST,
    "--workpath",
    BUILD,
    "--specpath",
    BUILD,
]
for source, target in data:
    src_abs = os.path.join(ROOT, *source.split("/"))
    args += ["--add-data", f"{src_abs}{os.pathsep}{target}"]

PyInstaller.__main__.run(args)
print("Built:", os.path.join(DIST, "SPMSS.AP.Launcher.exe"))
