#!/usr/bin/env python3
"""NetScanner — window app. Command-line version: netscan.py"""
import ipaddress
from argparse import Namespace
from datetime import datetime
from pathlib import Path
from tkinter import filedialog

import customtkinter as ctk

import background
import netscan
from gui_common import MUTED, ToolPage, open_path, run_app
from i18n import _

UPDATE_REPO = "Cr1stal17/net-scanner"  # where new versions are published (GitHub Releases)
APP_NAME, VERSION = "NetScanner", "1.6.0"

DEVICES_SCHEMA = "CREATE TABLE IF NOT EXISTS devices (key TEXT PRIMARY KEY, label TEXT NOT NULL);"


class NetworkPage(ToolPage):
    nav_key = "nav_network"

    def build(self):
        try:
            auto = str(netscan.local_network())
        except Exception:
            auto = "192.168.1.0/24"
        self.net = self.entry_row(_("gui.subnet"), self.app.db.get("subnet", auto), width=200)
        self.interval = self.entry_row(_("gui.interval_s"), "60", width=120)
        self.misses = self.entry_row(_("gui.misses"), "2", width=120)
        self.fast, self.notify_new = self.checks_row([(_("gui.fast"), False), (_("gui.notify_new"), False)])
        self.button(_("gui.scan"), self.scan)
        self.b_mon = self.button(_("gui.start_mon"), self.monitor)
        self.b_stop = self.button(_("gui.stop"), self.stop, color="danger")
        self.b_stop.configure(state="disabled")
        self.button(_("gui.export_excel"), self.export, color="secondary")
        self.tree = self.make_tree({"ip": ("IP", 105), "mac": ("MAC", 135), "vendor": (_("net.col_vendor"), 200),
                                    "name": (_("net.col_name"), 150), "label": (_("gui.col_label"), 110),
                                    "rtt": (_("net.col_rtt"), 65)}, height=8)
        self.tree.bind("<Double-1>", self.set_label)
        self._hint = self.glass_text(self.extra, _("gui.watched_hint"))
        self._hint.grid(row=1, column=0, sticky="ew")
        self.devs, self.history = [], []
        self.monitoring = False
        if self.app.db.get("auto_monitor") == "1":  # start watching right after launch (e.g. with the system)
            self.after(1500, self.monitor)

    # --- watched devices in SQLite
    def labels(self):
        return {r["key"]: r["label"] for r in self.app.db.q("SELECT * FROM devices", fetch=True)}

    def save_label(self, key, label):
        if label:
            self.app.db.q("INSERT INTO devices(key, label) VALUES(?, ?) "
                          "ON CONFLICT(key) DO UPDATE SET label=excluded.label", (key, label))
        else:
            self.app.db.q("DELETE FROM devices WHERE key=?", (key,))

    def network(self):
        try:
            n = ipaddress.ip_network(self.net.get().strip(), strict=False)
        except ValueError:
            self.error(_("gui.bad_subnet"))
            return None
        if n.num_addresses > 4096:
            self.error(_("net.too_big"))
            return None
        self.app.db.set("subnet", str(n))
        return n

    def fill(self, devs):
        self.devs = devs
        labels = self.labels()
        self.tree.delete(*self.tree.get_children())
        for d in devs:
            self.tree.insert("", "end", values=(d["ip"], d["mac"] or "—", d.get("vendor") or "—", d["name"],
                                                labels.get(d["mac"]) or labels.get(d["ip"]) or "",
                                                f"{d['rtt']:.0f} ms" if d["rtt"] is not None else "—"))
        self.resort(self.tree)

    def scan(self):
        n = self.network()
        if n:
            fast = self.fast.get()

            netscan.STOP.clear()

            def job():
                print(_("net.scanning", net=n))
                devs = netscan.scan(n, deep=not fast)
                print(_("net.found", n=len(devs)))
                return devs
            self.run(job, _("gui.scan"), done=self.fill)

    def monitor(self):
        n = self.network()
        if not n:
            return
        try:
            interval, misses = max(10, int(self.interval.get())), max(1, int(self.misses.get()))
        except ValueError:
            return self.error(_("gui.bad_number"))
        tok, chat = self.app.tg()
        a = Namespace(fast=self.fast.get(), interval=interval, misses=misses, notify_new=self.notify_new.get(),
                      tg_token=tok, tg_chat=chat, excel=None)
        netscan.STOP.clear()
        labels = self.labels()

        def on_update(online, history):
            self.history = history
            self.call_ui(self.fill, list(online))
        self.monitoring = True
        self.app.tray.refresh_menu()
        self.run(lambda: netscan.monitor(n, a, labels, on_update, on_event=lambda kind, msg: self.app.tray.notify(msg)),
                 _("gui.start_mon"))

    def stop(self):
        netscan.STOP.set()
        self.write(_("gui.stopping") + "\n")

    def on_busy(self, busy):
        self.b_stop.configure(state="normal" if busy else "disabled")
        self.b_mon.configure(state="disabled" if busy else "normal")
        if not busy:
            netscan.STOP.clear()
            self.monitoring = False
            self.app.tray.refresh_menu()

    def toggle_monitor(self):
        """Tray menu: start or stop monitoring."""
        if self.busy():
            self.stop()
        else:
            self.monitor()

    def set_label(self, event):
        item = self.tree.identify_row(event.y)
        if not item:
            return
        ip, mac, _vendor, name, _lab, _rtt = self.tree.item(item, "values")
        key = mac if mac and mac != "—" else ip
        val = ctk.CTkInputDialog(title=_("gui.label_title"), text=_("gui.label_text", dev=f"{ip}  {mac}  {name}")).get_input()
        if val is not None:
            self.save_label(key, val.strip())
            self.fill(self.devs)

    def export(self):
        if not self.devs:
            return self.info(_("gui.scan_first"))
        p = filedialog.asksaveasfilename(parent=self, defaultextension=".xlsx", filetypes=[("Excel", "*.xlsx")],
                                         initialfile=f"network_{datetime.now():%Y-%m-%d_%H-%M}.xlsx")
        if p:
            devs, hist, labels = list(self.devs), list(self.history), self.labels()
            self.run(lambda: netscan.save_excel(devs, Path(p), hist, labels), _("gui.export_excel"),
                     done=lambda r: open_path(p))


def setup(app):
    def mon_text():
        page = app.pages.get("network")
        return _("gui.tray_mon_stop") if page is not None and page.busy() else _("gui.tray_mon_start")
    background.setup(app, items=[(mon_text, lambda: app.pages["network"].toggle_monitor())])


def settings_extra(page):
    background.settings_section(page, extra_checks=[(_("gui.auto_monitor"), "auto_monitor", "0")])


KW = dict(app_name=APP_NAME, version=VERSION, update_repo=UPDATE_REPO, accent=("#14b3ad", "#0f9893", "#ffffff"), pages=[("network", NetworkPage, "🌐")], telegram=True,
          extra_schema=DEVICES_SCHEMA, stop_events=[netscan.STOP], size="1100x780",
          setup=setup, close_hook=background.close_hook, settings_extra=settings_extra)


if __name__ == "__main__":
    run_app(single_instance=True, **KW)
