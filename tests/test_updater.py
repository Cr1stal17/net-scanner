"""Online updates: versions, download check, replacing the program, source updates."""
import hashlib
import sys
import zipfile
from pathlib import Path

import pytest

import updater


@pytest.mark.parametrize("a,b,newer", [
    ("v1.6.0", "1.5.0", True), ("1.10.0", "1.9.9", True), ("v2.0", "1.99.99", True),
    ("1.5.0", "1.5.0", False), ("v1.4.9", "1.5.0", False), ("1.6.0-beta", "1.5.0", True), ("", "1.0.0", False),
])
def test_version_comparison(a, b, newer):
    assert updater.is_newer(a, b) is newer


def test_platform_names():
    assert updater.platform_key() in ("windows", "macos", "linux")


def info_with(assets):
    return {"version": "9.9.9", "notes": "", "page": "", "zipball": "", "assets": assets}


def test_asset_choice_and_digest():
    name = f"App-{updater.platform_key()}.zip"
    info = info_with({name: {"url": "u", "size": 5, "digest": "sha256:ABC"}, "App-other.zip": {"url": "x", "size": 1, "digest": ""}})
    assert updater.asset_for(info, "App") == ("u", "abc", 5)
    assert updater.asset_for(info_with({}), "App") is None


def test_checksum_file_is_used_when_no_digest(tmp_path):
    name = f"App-{updater.platform_key()}.zip"
    (tmp_path / "sum").write_text("deadbeef  App.zip\n")
    info = info_with({name: {"url": "u", "size": 5, "digest": ""},
                      name + ".sha256": {"url": (tmp_path / "sum").as_uri(), "size": 9, "digest": ""}})
    assert updater.asset_for(info, "App")[1] == "deadbeef"


def test_download_verifies_checksum(tmp_path):
    src = tmp_path / "file.bin"
    src.write_bytes(b"x" * 100_000)
    good = hashlib.sha256(src.read_bytes()).hexdigest()
    seen = []
    updater.download(src.as_uri(), tmp_path / "ok.bin", good, progress=lambda d, t: seen.append(d))
    assert (tmp_path / "ok.bin").read_bytes() == src.read_bytes() and seen[-1] == 100_000
    with pytest.raises(ValueError):
        updater.download(src.as_uri(), tmp_path / "bad.bin", "0" * 64)
    assert not (tmp_path / "bad.bin").exists()


def make_zip(path, files: dict, mode=0o755):
    with zipfile.ZipFile(path, "w") as z:
        for name, data in files.items():
            info = zipfile.ZipInfo(name)
            info.external_attr = (mode & 0xFFFF) << 16
            z.writestr(info, data)
    return path


@pytest.mark.skipif(sys.platform == "darwin", reason="macOS replaces the .app bundle (tested on a Mac)")
def test_frozen_update_replaces_program_and_keeps_old(tmp_path, monkeypatch):
    suffix = ".exe" if sys.platform == "win32" else ""
    exe = tmp_path / "app" / f"MyApp{suffix}"
    exe.parent.mkdir()
    exe.write_text("old version")
    (exe.parent / f"MyApp-cli{suffix}").write_text("old cli")
    monkeypatch.setattr(sys, "executable", str(exe))
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    archive = make_zip(tmp_path / "u.zip", {f"MyApp{suffix}": "new version", f"MyApp-cli{suffix}": "new cli"})
    cmd = updater.install_frozen(archive, "MyApp")
    assert exe.read_text() == "new version"
    assert (exe.parent / f"MyApp-cli{suffix}").read_text() == "new cli"
    assert (exe.parent / f"MyApp{suffix}.old").read_text() == "old version"
    assert cmd == [str(exe.resolve()), "--updated"]
    if sys.platform != "win32":
        assert exe.stat().st_mode & 0o111  # still executable


def test_frozen_update_without_program_in_archive_changes_nothing(tmp_path, monkeypatch):
    exe = tmp_path / ("MyApp.exe" if sys.platform == "win32" else "MyApp")
    exe.write_text("old")
    monkeypatch.setattr(sys, "executable", str(exe))
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    if sys.platform == "darwin":
        pytest.skip("macOS layout")
    with pytest.raises(FileNotFoundError):
        updater.install_frozen(make_zip(tmp_path / "u.zip", {"Other": "x"}), "MyApp")
    assert exe.read_text() == "old"


def test_old_program_is_cleaned_up(tmp_path, monkeypatch):
    import time
    exe = tmp_path / "MyApp"
    exe.write_text("new")
    (tmp_path / "MyApp.old").write_text("old")
    (tmp_path / "notes.old").write_text("user file")  # not ours: must stay
    monkeypatch.setattr(sys, "executable", str(exe))
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    updater.cleanup_old("MyApp")
    for _ in range(50):
        if not (tmp_path / "MyApp.old").exists():
            break
        time.sleep(0.1)
    assert not (tmp_path / "MyApp.old").exists() and (tmp_path / "notes.old").exists()


def test_source_update_copies_files_and_protects_venv(tmp_path):
    app = tmp_path / "app"
    (app / ".venv").mkdir(parents=True)
    (app / ".venv" / "keep.txt").write_text("libs")
    (app / "app.py").write_text("old")
    (app / "requirements.txt").write_text("a\n")
    archive = make_zip(tmp_path / "src.zip", {"Owner-repo-abc123/app.py": "new", "Owner-repo-abc123/new_module.py": "x",
                                              "Owner-repo-abc123/requirements.txt": "a\nb\n",
                                              "Owner-repo-abc123/.venv/evil.txt": "no"}, mode=0o644)
    changed = updater.install_source(archive, app)
    assert changed is True
    assert (app / "app.py").read_text() == "new" and (app / "new_module.py").exists()
    assert (app / ".venv" / "keep.txt").read_text() == "libs" and not (app / ".venv" / "evil.txt").exists()
    assert updater.install_source(archive, app) is False  # same requirements the second time


def test_unsafe_archive_paths_are_skipped(tmp_path):
    archive = make_zip(tmp_path / "evil.zip", {"../outside.txt": "x", "ok.txt": "y"}, mode=0o644)
    updater.extract(archive, tmp_path / "t")
    assert (tmp_path / "t" / "ok.txt").exists() and not (tmp_path / "outside.txt").exists()


def test_update_dialog_appears_when_newer(monkeypatch):
    pytest.importorskip("customtkinter")
    import tkinter as tk
    try:
        tk.Tk().destroy()
    except tk.TclError:
        pytest.skip("no display")
    import app
    import gui_common
    if not app.KW.get("update_repo"):
        pytest.skip("no update repository")
    info = {"version": "99.0.0", "tag": "v99.0.0", "notes": "New things", "page": "https://example.org",
            "zipball": "", "assets": {}}
    monkeypatch.setattr(updater, "fetch_latest", lambda repo: info)
    w = gui_common.ShellApp(lang="en", **app.KW)
    try:
        gui_common.check_updates(w, manual=True)
        import time
        end = time.time() + 5
        dialogs = []
        while time.time() < end and not dialogs:
            w.update()
            w._pump()
            dialogs = [c for c in w.winfo_children() if isinstance(c, gui_common.UpdateDialog)]
            time.sleep(0.05)
        assert dialogs and "99.0.0" in dialogs[0].info["version"]
        dialogs[0].skip()
        assert w.db.get("upd_skip") == "99.0.0"
        reports = []
        monkeypatch.setattr(updater, "fetch_latest", lambda repo: dict(info, version=app.VERSION))
        gui_common.check_updates(w, manual=True, report=reports.append)
        end = time.time() + 5
        while time.time() < end and not reports:
            w.update()
            w._pump()
            time.sleep(0.05)
        assert reports and app.VERSION in reports[0]
    finally:
        w.quit_app(ask=False)
