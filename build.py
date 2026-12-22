#!/usr/bin/env python3
"""
Builds NetScanner into a single executable with PyInstaller.

  python build.py            # window app        -> dist/NetScanner(.exe / .app)
  python build.py --cli      # + command-line tool -> dist/NetScanner-cli(.exe)
  python build.py --zip      # + archive for publishing -> release/NetScanner-<os>.zip

PyInstaller does not cross-compile: build the Windows EXE on Windows, the macOS app on macOS,
the Linux binary on Linux (or let GitHub Actions build all three, see .github/workflows/build.yml).
"""
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

NAME = "NetScanner"
DATA = ['oui.tsv.gz', 'background.png']  # extra files bundled into the executable
CLI_NAME = "NetScanner-cli"
HERE = Path(__file__).resolve().parent
SEP = os.pathsep  # ';' on Windows, ':' elsewhere


def pyinstaller(args):
    print(">", "pyinstaller", " ".join(args))
    subprocess.run([sys.executable, "-m", "PyInstaller", *args], check=True, cwd=HERE)


def main():
    try:
        import PyInstaller  # noqa
    except ImportError:
        sys.exit("pip install pyinstaller")
    icon = "icon.ico" if sys.platform == "win32" else "icon.png"
    common = ["--noconfirm", "--clean", "--onefile", "--icon", icon,
              "--add-data", f"icon.png{SEP}.", "--add-data", f"icon.ico{SEP}.", "--hidden-import", "translations"]
    for f in DATA:
        common += ["--add-data", f"{f}{SEP}."]
    # pystray picks its tray backend at run time, so PyInstaller has to be told about it
    if sys.platform == "win32":
        common += ["--hidden-import", "pystray._win32"]
    elif sys.platform.startswith("linux"):
        common += ["--hidden-import", "pystray._xorg", "--hidden-import", "pystray._appindicator",
                   "--hidden-import", "pystray._gtk"]
    pyinstaller(["app.py", "--name", NAME, "--windowed", "--collect-data", "customtkinter", *common])
    if "--cli" in sys.argv:
        pyinstaller(["netscan.py", "--name", CLI_NAME, "--console", *common])
    if "--zip" in sys.argv:
        osname = {"Windows": "windows", "Darwin": "macos"}.get(platform.system(), "linux")
        rel = HERE / "release"
        rel.mkdir(exist_ok=True)
        stage = HERE / "build" / "zip"
        shutil.rmtree(stage, ignore_errors=True)
        stage.mkdir(parents=True)
        for p in (HERE / "dist").iterdir():
            if p.suffix == ".app" or p.is_file():
                dst = stage / p.name
                shutil.copytree(p, dst, symlinks=True) if p.is_dir() else shutil.copy2(p, dst)
        archive = shutil.make_archive(str(rel / f"{NAME}-{osname}"), "zip", stage)
        print("Archive:", archive)
    print("Done. See the dist folder.")


if __name__ == "__main__":
    main()
