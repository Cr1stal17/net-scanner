import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import i18n  # noqa: E402


def _retry_tk_start():
    """
    GitHub's Windows machines sometimes fail to read Tk's init.tcl for a moment ("couldn't read file ...
    No error", likely a virus scan of freshly unpacked files). Try again instead of failing the test.
    """
    try:
        import tkinter
        import time
    except ImportError:
        return
    original = tkinter.Tk.__init__

    def patient_init(self, *args, **kwargs):
        for attempt in range(4):
            try:
                return original(self, *args, **kwargs)
            except tkinter.TclError as e:
                if "init.tcl" not in str(e) or attempt == 3:
                    raise
                time.sleep(1.5)
    tkinter.Tk.__init__ = patient_init


_retry_tk_start()

APP_NAMES = ("SMARTSORTER", "AUTOBACKUP", "NETSCANNER", "REPORTGENERATOR", "FILETOOLKIT")


@pytest.fixture(autouse=True)
def english_and_isolated(monkeypatch, tmp_path):
    """Every test: English messages and its own empty data folder (never the user's real one)."""
    i18n.set_lang("en")
    for name in APP_NAMES:
        monkeypatch.setenv(f"{name}_DATA", str(tmp_path / "appdata"))
    clear_stop_flags()
    yield
    clear_stop_flags()  # closing a test window sets them, like closing the real app
    i18n.set_lang("en")
    # Free closed windows' Tk objects here, in the main thread. If Python collects them later inside a
    # worker thread (backup, tray), Tk is called from the wrong thread and that thread can hang.
    import gc
    gc.collect()


def clear_stop_flags():
    for mod in ("backup", "netscan", "filetools"):
        m = sys.modules.get(mod)
        if m is not None and hasattr(m, "STOP"):
            m.STOP.clear()


@pytest.fixture
def make_files():
    """make_files(folder, {"a.txt": "text", "sub/b.bin": b"bytes"}) -> folder"""
    def make(folder: Path, files: dict):
        for rel, content in files.items():
            p = folder / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(content, bytes):
                p.write_bytes(content)
            else:
                p.write_text(content, encoding="utf-8")
        return folder
    return make
