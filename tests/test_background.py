"""Background mode (tray / Dock, hide on close). Only for the apps that have it."""
import pytest

pytest.importorskip("customtkinter")
background = pytest.importorskip("background")


@pytest.fixture
def window():
    import tkinter as tk
    try:
        r = tk.Tk()
        r.destroy()
    except tk.TclError as e:
        pytest.skip(f"no display: {e}")
    import app
    import gui_common
    w = gui_common.ShellApp(lang="en", **app.KW)
    w.update()
    yield w
    try:
        w.quit_app(ask=False)
    except Exception:
        pass


def test_close_hides_window_when_background_mode_is_on(window, monkeypatch):
    monkeypatch.setattr(window.tray, "ok", True)
    window.db.set("close_to_tray", "1")
    window.db.set("bg_hint_shown", "1")
    window.on_close()
    window.update()
    assert window.state() == "withdrawn"  # hidden, still running
    window.show_window()
    window.update()
    assert window.state() in ("normal", "zoomed")  # macOS reports "zoomed" when the window fills a small screen


def test_close_quits_when_background_mode_is_off(window, monkeypatch):
    monkeypatch.setattr(window.tray, "ok", True)
    window.db.set("close_to_tray", "0")
    called = []
    monkeypatch.setattr(window, "quit_app", lambda ask=True: called.append(True))
    window.on_close()
    assert called


def test_no_tray_means_normal_close(window, monkeypatch):
    monkeypatch.setattr(window.tray, "ok", False)
    monkeypatch.setattr(background, "IS_MAC", False)
    window.db.set("close_to_tray", "1")
    assert background.close_hook(window) is False


def test_tray_menu_actions_run_in_window_thread(window):
    done = []
    window.tray._ui(lambda: done.append("ran"))()
    window._pump()
    assert done == ["ran"]


def test_settings_page_has_background_section(window):
    window.show("settings")
    window.update()
    texts = []

    def walk(w):
        for c in w.winfo_children():
            try:
                texts.append(str(c.cget("text")))
            except Exception:
                pass
            walk(c)
    walk(window.pages["settings"])
    assert any("Background mode" in t for t in texts)
