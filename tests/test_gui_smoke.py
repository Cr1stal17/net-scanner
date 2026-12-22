"""Opens the window, visits every page in every language, closes. Skipped where no screen is available."""
import pytest

ctk = pytest.importorskip("customtkinter")


@pytest.fixture
def tk_available():
    import tkinter as tk
    try:
        r = tk.Tk()
        r.destroy()
    except tk.TclError as e:
        pytest.skip(f"no display: {e}")


def test_window_opens_and_all_pages_work_in_all_languages(tk_available):
    import app
    import gui_common
    import i18n
    w = gui_common.ShellApp(lang="en", **app.KW)
    try:
        for lang in i18n.LANGS:
            w.change_lang(lang)
            for key in list(w.pages):
                w.show(key)
                w.update()
            assert w.title().startswith(app.APP_NAME)
    finally:
        w.quit_app(ask=False)


def test_column_sorting_understands_ip_numbers_and_empty_cells():
    import gui_common
    key = gui_common.ToolPage.sort_key
    values = ["192.168.1.100", "—", "192.168.1.9", "10.0.0.1", "192.168.1.21"]
    assert sorted(values, key=key) == ["10.0.0.1", "192.168.1.9", "192.168.1.21", "192.168.1.100", "—"]
    assert sorted(["12 ms", "3 ms", "100 ms"], key=key) == ["3 ms", "12 ms", "100 ms"]
    assert sorted(["xiaomi", "Apple", "MikroTik"], key=key) == ["Apple", "MikroTik", "xiaomi"]


def test_table_split_and_sorting_in_window(tk_available):
    import app
    import gui_common
    w = gui_common.ShellApp(lang="en", **app.KW)
    try:
        page = next((p for p in w.pages.values() if hasattr(p, "tree") and p.nav_key != "nav_history"), None)
        page = page or w.pages["history"]
        w.show([k for k, p in w.pages.items() if p is page][0])
        w.update()
        tree = page.tree
        for ip in ("192.168.1.30", "192.168.1.4", "192.168.1.200"):
            tree.insert("", "end", values=(ip,) + ("x",) * (len(tree["columns"]) - 1))
        first = tree["columns"][0]
        page.sort_tree(tree, first)
        assert [tree.set(i, first) for i in tree.get_children()][:3] in (
            ["192.168.1.4", "192.168.1.30", "192.168.1.200"], ["192.168.1.30", "192.168.1.4", "192.168.1.200"])
        if page.nav_key != "nav_history":
            import types
            w.geometry("1100x800")
            w.update()
            before_table = tree.winfo_height()
            page._grip_press(types.SimpleNamespace(y_root=500))
            page._grip_drag(types.SimpleNamespace(y_root=400))  # drag the bar up: log grows by 100
            page._grip_release(None)
            w.update()
            assert page.log_h > 200
            page._grip_press(types.SimpleNamespace(y_root=400))
            page._grip_drag(types.SimpleNamespace(y_root=5000))  # far down: log at its minimum, table grows
            page._grip_release(None)
            w.update()
            assert page.log_h == page.LOG_MIN and tree.winfo_height() > before_table
            page.toggle_log()
            w.update()
            assert not page.con_frame.winfo_ismapped() and w.db.get(f"log_hidden_{page.nav_key}") == "1"
            page.toggle_log()
            w.update()
            assert page.con_frame.winfo_ismapped()
    finally:
        w.quit_app(ask=False)


def test_window_size_is_remembered(tk_available):
    import app
    import gui_common
    w = gui_common.ShellApp(lang="en", **app.KW)
    w.geometry("920x660+40+50")
    w.update()
    if w.state() != "normal":  # e.g. a CI machine whose screen is smaller than the window
        w.quit_app(ask=False)
        pytest.skip(f"window state is {w.state()!r} on this screen")
    shown = w.geometry()  # the system may adjust the size a little (macOS menu bar, window frame)
    w.quit_app(ask=False)
    w2 = gui_common.ShellApp(lang="en", **app.KW)
    try:
        w2.update()
        assert w2.db.get("win_geometry") == shown
    finally:
        w2.quit_app(ask=False)
