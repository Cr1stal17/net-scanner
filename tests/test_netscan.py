import ipaddress
import types
from argparse import Namespace

import pytest

import i18n
import netscan

PING = {
    ("Windows", "ru"): ("Ответ от 192.168.1.1: число байт=32 время=3мс TTL=64", 0, 3.0),
    ("Windows", "en"): ("Reply from 192.168.1.1: bytes=32 time<1ms TTL=64", 0, 1.0),
    ("Windows", "de"): ("Antwort von 192.168.1.1: Bytes=32 Zeit=12ms TTL=64", 0, 12.0),
    ("Darwin", "en"): ("64 bytes from 192.168.1.1: icmp_seq=0 ttl=64 time=4.123 ms", 0, 4.123),
    ("Linux", "en"): ("64 bytes from 192.168.1.1: icmp_seq=1 ttl=64 time=0.512 ms", 0, 0.512),
}


@pytest.fixture
def fake_run(monkeypatch):
    def install(os_name, out, code):
        monkeypatch.setattr(netscan, "SYSTEM", os_name)
        monkeypatch.setattr(netscan, "IS_WIN", os_name == "Windows")
        calls = []

        def run(cmd, **kw):
            calls.append(cmd)
            return types.SimpleNamespace(returncode=code, stdout=out.encode())
        monkeypatch.setattr(netscan.subprocess, "run", run)
        return calls
    return install


@pytest.mark.parametrize("case", sorted(PING))
def test_ping_reply_parsing(fake_run, case):
    out, code, expected = PING[case]
    calls = fake_run(case[0], out, code)
    assert netscan.ping("192.168.1.1") == pytest.approx(expected)
    flag = {"Windows": "-n", "Darwin": "-c", "Linux": "-c"}[case[0]]
    assert flag in calls[0]


def test_windows_unreachable_is_not_alive(fake_run):
    fake_run("Windows", "Reply from 192.168.1.5: Destination host unreachable.", 0)
    assert netscan.ping("192.168.1.9") is None


def test_ping_failure(fake_run):
    fake_run("Linux", "", 1)
    assert netscan.ping("10.0.0.1") is None


def test_arp_table_all_formats(fake_run, monkeypatch):
    out = """
Interface: 192.168.1.10 --- 0x5
  192.168.1.1           aa-bb-cc-dd-ee-0f     dynamic
  192.168.1.255         ff-ff-ff-ff-ff-ff     static
  224.0.0.22            01-00-5e-00-00-16     static
? (192.168.1.20) at a:b:c:d:e:f on en0 ifscope [ethernet]
? (192.168.1.30) at 11:22:33:44:55:66 [ether] on eth0
"""
    fake_run("Linux", out, 0)
    monkeypatch.setattr(netscan, "Path", lambda *a: types.SimpleNamespace(exists=lambda: False))
    assert netscan.arp_table() == {"192.168.1.1": "AA:BB:CC:DD:EE:0F", "192.168.1.20": "0A:0B:0C:0D:0E:0F",
                                   "192.168.1.30": "11:22:33:44:55:66"}


@pytest.mark.parametrize("mac,vendor", [
    ("3C:22:FB:9E:01:7C", "Apple"), ("B8:27:EB:12:34:56", "Raspberry Pi"), ("74:4D:28:D9:EA:BA", "MikroTik"),
    ("00:11:32:8F:4A:20", "Synology"), ("b8-27-eb-00-00-01", "Raspberry Pi"), ("54:EF:44:24:30:51", "Aqara"), ("", ""),
])
def test_vendor_lookup(mac, vendor):
    assert netscan.vendor(mac) == vendor


def test_random_private_mac():
    assert netscan.vendor("DA:A1:19:00:00:01") == "Random MAC (privacy)"
    i18n.set_lang("de")
    assert netscan.vendor("DA:A1:19:00:00:01") == "Zufällige MAC (Datenschutz)"


def test_vendor_database_is_large():
    assert len(netscan._oui_table()) > 30000


@pytest.mark.parametrize("raw,short", [
    ("TP-LINK TECHNOLOGIES CO.,LTD.", "TP-Link"), ("Apple, Inc.", "Apple"), ("XEROX CORPORATION", "XEROX"),
    ("Samsung Electronics Co.,Ltd", "Samsung"), ("Synology Incorporated", "Synology"),
    ("Routerboard.com", "MikroTik"), ("Lumi United Technology Co., Ltd", "Aqara"),
    ("Beijing Xiaomi Mobile Software Co., Ltd", "Xiaomi"), ("Canonical Ltd", "Canonical"),
    ("Some Unknown Maker GmbH", "Some Unknown Maker"),
])
def test_vendor_names_are_shortened(raw, short):
    assert netscan.short_vendor(raw) == short


def test_mac_normalisation():
    assert netscan.norm_mac("a-b-c-d-e-f") == "0A:0B:0C:0D:0E:0F"


def run_monitor(monkeypatch, sequence, labels, notify_new=True):
    it = iter(sequence)

    def fake_scan(net, deep=True):
        try:
            return next(it)
        except StopIteration:
            netscan.STOP.set()
            return sequence[-1]
    sent = []
    monkeypatch.setattr(netscan, "scan", fake_scan)
    monkeypatch.setattr(i18n, "telegram", lambda t, c, m, *a: sent.append(m))
    netscan.STOP.clear()
    a = Namespace(fast=True, interval=0.01, misses=2, notify_new=notify_new, tg_token="t", tg_chat="c", excel=None)
    updates = []
    netscan.monitor(ipaddress.ip_network("10.0.0.0/24"), a, labels, on_update=lambda o, h: updates.append(len(o)))
    netscan.STOP.clear()
    return sent, updates


def dev(ip, mac, name=""):
    return {"ip": ip, "mac": mac, "vendor": "", "name": name, "rtt": 1}


def test_monitor_lost_back_and_new(monkeypatch):
    A, B, C = dev("10.0.0.2", "AA:AA:AA:AA:AA:AA"), dev("10.0.0.3", "BB:BB:BB:BB:BB:BB"), dev("10.0.0.9", "CC:CC:CC:CC:CC:CC")
    seq = [[A, B], [A], [A], [A, B, C]]
    sent, updates = run_monitor(monkeypatch, seq, {"BB:BB:BB:BB:BB:BB": "Printer", "10.0.0.77": "NAS"})
    assert any("NAS" in m for m in sent)                                  # missing at start
    assert any("left the network" in m and "Printer" in m for m in sent)  # after 2 missed checks
    assert any("back online" in m and "Printer" in m for m in sent)
    assert any("New device" in m for m in sent)
    assert updates[0] == 2


def test_monitor_ignores_one_missed_check(monkeypatch):
    A, B = dev("10.0.0.2", "AA:AA:AA:AA:AA:AA"), dev("10.0.0.3", "BB:BB:BB:BB:BB:BB")
    sent, _ = run_monitor(monkeypatch, [[A, B], [A], [A, B]], {"BB:BB:BB:BB:BB:BB": "Printer"})
    assert not any("left the network" in m for m in sent)


def test_excel_report(tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    devs = [dev("192.168.1.1", "3C:22:FB:9E:01:7C", "mac.lan")]
    path = tmp_path / "net.xlsx"
    netscan.save_excel(devs, path, history=[["2026-01-01 10:00:00", "lost", "1.2.3.4", "", "x"]],
                       labels={"3C:22:FB:9E:01:7C": "My Mac"})
    wb = openpyxl.load_workbook(path)
    assert wb.sheetnames == ["Devices", "Log"]
    row = [c.value for c in wb["Devices"][4]]
    assert row[1:6] == ["192.168.1.1", "3C:22:FB:9E:01:7C", "Apple", "mac.lan", "My Mac"]


def test_stop_button_ends_a_scan_at_once(monkeypatch):
    import threading
    import time
    monkeypatch.setattr(netscan, "ping", lambda ip, timeout_ms=800: time.sleep(0.5))  # slow, never answers
    monkeypatch.setattr(netscan, "tcp_probe", lambda ip, **kw: False)
    netscan.STOP.clear()
    threading.Timer(0.3, netscan.STOP.set).start()
    t = time.monotonic()
    try:
        assert netscan.scan(ipaddress.ip_network("10.9.0.0/22"), workers=16) == []
    finally:
        netscan.STOP.clear()
    assert time.monotonic() - t < 3


def test_tray_can_start_and_stop_monitoring(monkeypatch):
    pytest.importorskip("customtkinter")
    import time
    import tkinter as tk
    try:
        tk.Tk().destroy()
    except tk.TclError:
        pytest.skip("no display")
    import app
    import gui_common
    monkeypatch.setattr(netscan, "scan", lambda net, deep=True: [dev("10.0.0.2", "AA:AA:AA:AA:AA:AA")])
    w = gui_common.ShellApp(lang="en", **app.KW)
    try:
        page = w.pages["network"]
        page.net.set("10.0.0.0/30")
        page.interval.set("10")
        page.toggle_monitor()          # tray: "Start monitoring"
        end = time.time() + 5
        while time.time() < end and not page.tree.get_children():
            w.update()
            time.sleep(0.05)
        assert page.busy() and page.tree.get_children()
        page.toggle_monitor()          # tray: "Stop monitoring"
        end = time.time() + 5
        while time.time() < end and page.busy():
            w.update()
            time.sleep(0.05)
        assert not page.busy()
    finally:
        w.quit_app(ask=False)
