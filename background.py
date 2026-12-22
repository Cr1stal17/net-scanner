"""
Background mode shared by AutoBackup, NetScanner and FileToolkit:
tray icon (Windows/Linux) or Dock (macOS), hide-on-close, start with the system, system notifications.
"""
import os
import sys
import threading
import tkinter as tk

import customtkinter as ctk

import autostart
from gui_common import resource
from i18n import _

IS_MAC = sys.platform == "darwin"


class Tray:
    """Tray icon with a menu. items: [(text_function, callback)] shown between "Open" and "Quit"."""

    def __init__(self, app, items=()):
        self.app, self.icon, self.ok = app, None, False
        if IS_MAC:  # the Dock icon is used instead
            return
        try:
            pystray = self._load_pystray()
            from PIL import Image
            image = Image.open(resource("icon.png"))
            entries = [pystray.MenuItem(lambda item: _("gui.tray_open", app=app.app_name), self._open, default=True)]
            for text, callback in items:
                entries.append(pystray.MenuItem(lambda item, t=text: t(), self._ui(callback)))
            entries += [pystray.Menu.SEPARATOR, pystray.MenuItem(lambda item: _("gui.tray_quit"), self._ui(app.quit_app))]
            self.icon = pystray.Icon(app.app_name, image, app.app_name, pystray.Menu(*entries))
            threading.Thread(target=self._run, daemon=True).start()
            self.ok = True
        except Exception as e:  # no tray on this system: the window simply closes as usual
            print(f"tray: {e}")

    @staticmethod
    def _load_pystray():
        """Default backend first; on Linux fall back to plain X11 if GTK/AppIndicator is missing."""
        try:
            import pystray
            return pystray
        except Exception:
            if sys.platform.startswith("linux") and os.environ.get("PYSTRAY_BACKEND") != "xorg":
                for m in [m for m in sys.modules if m.startswith("pystray")]:
                    del sys.modules[m]
                os.environ["PYSTRAY_BACKEND"] = "xorg"
                import pystray
                return pystray
            raise

    def _run(self):
        try:
            self.icon.run()
        except Exception as e:
            self.ok = False
            print(f"tray: {e}")

    def _ui(self, fn):
        """Menu callbacks come from the tray thread: run them in the window thread."""
        return lambda icon=None, item=None: self.app.ui_calls.put(fn)

    def _open(self, icon=None, item=None):
        self.app.ui_calls.put(self.app.show_window)

    def refresh_menu(self):
        if self.icon is not None and self.ok:
            try:
                self.icon.update_menu()
            except Exception:
                pass

    def notify(self, text):
        """System notification (Windows toast). On macOS/without tray: nothing, Telegram still works."""
        if self.icon is not None and self.ok:
            try:
                self.icon.notify(text[:250], self.app.app_name)
            except Exception:
                pass

    def stop(self):
        """Never blocks closing the app (on desktops without a tray pystray can wait for a long time)."""
        if self.icon is not None:
            def _stop():
                try:
                    self.icon.stop()
                except Exception:
                    pass
            threading.Thread(target=_stop, daemon=True).start()


def default_close_to_tray():
    # Linux desktops do not always show tray icons (e.g. GNOME without an extension), so there it is opt-in
    return "0" if sys.platform.startswith("linux") else "1"


def available(app):
    return IS_MAC or app.tray.ok


def close_hook(app):
    """Close button: hide to the tray/Dock instead of quitting (if enabled)."""
    if app.db.get("close_to_tray", default_close_to_tray()) != "1" or not available(app):
        return False
    if app.db.get("bg_hint_shown") != "1":
        app.db.set("bg_hint_shown", "1")
        from tkinter import messagebox
        messagebox.showinfo(app.app_name, _("gui.bg_hint_mac" if IS_MAC else "gui.bg_hint", app=app.app_name), parent=app)
    app.hide_window()
    app.tray.notify(_("gui.tray_hidden", app=app.app_name))
    return True


def settings_section(page, with_autostart=True, extra_checks=()):
    """Rows on the Settings page. extra_checks: [(text, db_key, default)]"""
    app = page.app
    r = page.next_row()
    ctk.CTkLabel(page.form, text=_("gui.bg_section"), font=ctk.CTkFont(size=15, weight="bold")).grid(
        row=r, column=0, columnspan=2, sticky="w", padx=12, pady=(14, 2))
    r = page.next_row()
    f = ctk.CTkFrame(page.form, fg_color="transparent")
    f.grid(row=r, column=1, columnspan=2, sticky="w", pady=4)
    v_bg = tk.BooleanVar(value=app.db.get("close_to_tray", default_close_to_tray()) == "1" and available(app))
    cb = ctk.CTkCheckBox(f, text=_("gui.close_to_tray_mac" if IS_MAC else "gui.close_to_tray", app=app.app_name),
                         variable=v_bg, command=lambda: app.db.set("close_to_tray", "1" if v_bg.get() else "0"))
    cb.pack(anchor="w", pady=2)
    if not available(app):
        cb.configure(state="disabled")
    if with_autostart:
        v_auto = tk.BooleanVar(value=autostart.is_enabled(app.app_name))

        def toggle_auto():
            try:
                if v_auto.get():
                    autostart.enable(app.app_name)
                    page.write(_("gui.autostart_on") + "\n")
                else:
                    autostart.disable(app.app_name)
                    page.write(_("gui.autostart_off") + "\n")
            except Exception as e:
                v_auto.set(not v_auto.get())
                page.error(_("gui.autostart_fail", err=e))
        ctk.CTkCheckBox(f, text=_("gui.autostart"), variable=v_auto, command=toggle_auto).pack(anchor="w", pady=2)
    for text, key, default in extra_checks:
        v = tk.BooleanVar(value=app.db.get(key, default) == "1")
        ctk.CTkCheckBox(f, text=text, variable=v,
                        command=lambda v=v, key=key: app.db.set(key, "1" if v.get() else "0")).pack(anchor="w", pady=2)
    if not available(app):
        page.hint_row(_("gui.no_tray", app=app.app_name))


def setup(app, items=()):
    """Call from the app's setup(): tray, Dock behaviour on macOS, start hidden with --minimized."""
    app.tray = Tray(app, items)
    app.quit_hooks.append(app.tray.stop)
    if IS_MAC:  # Dock icon click shows the window, Cmd+Q really quits
        try:
            app.createcommand("::tk::mac::ReopenApplication", app.show_window)
            app.createcommand("::tk::mac::Quit", app.quit_app)
        except Exception:
            pass
    if app.minimized:
        app.after(10, app.hide_window if available(app) else app.iconify)
