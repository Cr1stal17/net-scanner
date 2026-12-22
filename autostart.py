"""
Start the app automatically when the user logs in (no admin rights needed).

  Windows: registry  HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run
  macOS:   ~/Library/LaunchAgents/com.<app>.plist   (takes effect at the next login)
  Linux:   ~/.config/autostart/<app>.desktop
The app is started with --minimized, so it goes straight to the tray / Dock.
"""
import os
import shlex
import sys
from pathlib import Path


def command(app_script: Path = None) -> list:
    if getattr(sys, "frozen", False):  # built with PyInstaller
        exe = Path(sys.executable)
        return [str(exe), "--minimized"]
    py = Path(sys.executable)
    if sys.platform == "win32":  # pythonw.exe = no console window
        w = py.with_name("pythonw.exe")
        py = w if w.exists() else py
    script = Path(app_script or Path(__file__).with_name("app.py")).resolve()
    return [str(py), str(script), "--minimized"]


def _mac_plist(app: str) -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"com.{app.lower()}.app.plist"


def _linux_desktop(app: str) -> Path:
    base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / "autostart" / f"{app.lower()}.desktop"


def is_enabled(app: str) -> bool:
    if sys.platform == "win32":
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as k:
                winreg.QueryValueEx(k, app)
                return True
        except OSError:
            return False
    if sys.platform == "darwin":
        return _mac_plist(app).exists()
    return _linux_desktop(app).exists()


def enable(app: str, app_script: Path = None):
    cmd = command(app_script)
    if sys.platform == "win32":
        import subprocess
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0,
                            winreg.KEY_SET_VALUE) as k:
            winreg.SetValueEx(k, app, 0, winreg.REG_SZ, subprocess.list2cmdline(cmd))
    elif sys.platform == "darwin":
        import plistlib
        p = _mac_plist(app)
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "wb") as f:
            plistlib.dump({"Label": f"com.{app.lower()}.app", "ProgramArguments": cmd,
                           "RunAtLoad": True, "ProcessType": "Interactive"}, f)
    else:
        p = _linux_desktop(app)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("[Desktop Entry]\nType=Application\n"
                     f"Name={app}\nExec={shlex.join(cmd)}\n"
                     "X-GNOME-Autostart-enabled=true\nTerminal=false\n", encoding="utf-8")


def disable(app: str):
    if sys.platform == "win32":
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0,
                                winreg.KEY_SET_VALUE) as k:
                winreg.DeleteValue(k, app)
        except OSError:
            pass
    elif sys.platform == "darwin":
        _mac_plist(app).unlink(missing_ok=True)
    else:
        _linux_desktop(app).unlink(missing_ok=True)
