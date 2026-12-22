#!/usr/bin/env python3
"""
Local network scanner / Сканер локальной сети.

  python netscan.py                              # network detected automatically
  python netscan.py --net 192.168.1.0/24 --excel report.xlsx
  python netscan.py --monitor --interval 60 --tg-token TOKEN --tg-chat CHAT
  python netscan.py --monitor --watch devices.json --excel live.xlsx

devices.json (optional): {"AA:BB:CC:DD:EE:FF": "Printer", "192.168.1.10": "NAS"}
"""
import argparse
import ipaddress
import json
import platform
import re
import socket
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import datetime
from pathlib import Path

import i18n
from i18n import _

SYSTEM = platform.system()
IS_WIN = SYSTEM == "Windows"
NO_WINDOW = 0x08000000 if IS_WIN else 0  # don't flash console windows on Windows
STOP = threading.Event()  # set() stops monitoring (used by the GUI)
MAC_RE = re.compile(r"([0-9a-fA-F]{1,2}[:-]){5}[0-9a-fA-F]{1,2}")


_OUI = None
_SUFFIXES = (", inc.", " inc.", " inc", ", ltd.", " co., ltd.", " co.,ltd.", " co., ltd", " co.,ltd", " ltd.", " ltd",
             " corporation", " corporate", " corp.", " corp", " gmbh", " llc", " s.a.", " ag", " limited", " technologies",
             " technology", " electronics", " international", " incorporated", " co.", " co", " nv", " b.v.", " bv")


def _oui_table() -> dict:
    """Offline IEEE OUI registry (MAC prefix -> manufacturer), bundled as oui.tsv.gz."""
    global _OUI
    if _OUI is None:
        import gzip
        _OUI = {}
        base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
        try:
            with gzip.open(base / "oui.tsv.gz", "rt", encoding="utf-8") as f:
                for line in f:
                    k, _sep, v = line.rstrip("\n").partition("\t")
                    _OUI[k] = v
        except OSError:
            pass
    return _OUI


# Registry names that people do not recognise -> the brand on the box
VENDOR_ALIASES = [
    ("routerboard", "MikroTik"), ("mikrotik", "MikroTik"), ("lumi united", "Aqara"), ("xiaomi", "Xiaomi"),
    ("huawei device", "Huawei"), ("huawei technologies", "Huawei"), ("honor device", "Honor"),
    ("hon hai precision", "Foxconn"), ("amazon technologies", "Amazon"), ("google", "Google"),
    ("espressif", "Espressif (ESP32/ESP8266)"), ("tuya", "Tuya (smart home)"), ("raspberry pi", "Raspberry Pi"),
    ("tp-link", "TP-Link"), ("tp link", "TP-Link"), ("zte corporation", "ZTE"), ("guangdong oppo", "OPPO"),
    ("vivo mobile", "vivo"), ("oneplus", "OnePlus"), ("realme", "realme"), ("murata manufacturing", "Murata (Wi-Fi module)"),
    ("azurewave", "AzureWave (Wi-Fi module)"), ("liteon", "Lite-On (Wi-Fi module)"), ("intel corporate", "Intel"),
    ("microsoft", "Microsoft"), ("sony interactive", "Sony PlayStation"), ("nintendo", "Nintendo"),
    ("hikvision", "Hikvision"), ("dahua", "Dahua"), ("ubiquiti", "Ubiquiti"), ("keenetic", "Keenetic"),
    ("zyxel", "Zyxel"), ("asustek", "ASUS"), ("d-link", "D-Link"), ("netgear", "Netgear"), ("synology", "Synology"),
    ("qnap", "QNAP"), ("hewlett packard", "HP"), ("seiko epson", "Epson"), ("canon inc", "Canon"), ("brother industries", "Brother"),
    ("lg electronics", "LG"), ("samsung", "Samsung"), ("yandex", "Yandex"),
]


def short_vendor(name: str) -> str:
    low = name.lower()
    for key, brand in VENDOR_ALIASES:
        if key in low:
            return brand
    n = name.strip()
    changed = True
    while changed:
        changed = False
        for suf in _SUFFIXES:
            if n.lower().endswith(suf) and len(n) > len(suf) + 2:
                n = n[: -len(suf)].rstrip(" ,")
                changed = True
    return n.title() if n.isupper() and " " in n else n


def vendor(mac: str) -> str:
    """Manufacturer by MAC address. Phones/PCs with 'private address' use random MACs."""
    if not mac:
        return ""
    hexs = mac.replace(":", "").replace("-", "").upper()
    if len(hexs) < 6:
        return ""
    if int(hexs[:2], 16) & 0x02:  # locally administered bit
        return _("net.random_mac")
    name = _oui_table().get(hexs[:6])
    return short_vendor(name) if name else ""


def norm_mac(s: str) -> str:
    return ":".join(x.zfill(2) for x in re.split("[:-]", s)).upper()


def local_network() -> ipaddress.IPv4Network:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))  # no packets are sent; only picks the interface
        ip = s.getsockname()[0]
    except OSError:
        ip = socket.gethostbyname(socket.gethostname())
    finally:
        s.close()
    return ipaddress.ip_network(f"{ip}/24", strict=False)


def ping(ip: str, timeout_ms: int = 800):
    if IS_WIN:
        cmd = ["ping", "-n", "1", "-w", str(timeout_ms), ip]
    elif SYSTEM == "Darwin":
        cmd = ["ping", "-c", "1", "-W", str(timeout_ms), ip]       # macOS: milliseconds
    else:
        cmd = ["ping", "-c", "1", "-W", str(max(1, timeout_ms // 1000)), ip]  # Linux: seconds
    t = time.perf_counter()
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=timeout_ms / 1000 + 2, creationflags=NO_WINDOW)
    except Exception:
        return None
    out = r.stdout.decode(errors="ignore")
    # Windows returns 0 even for "Destination host unreachable"; a real reply has TTL=
    if r.returncode != 0 or (IS_WIN and "TTL=" not in out.upper()):
        return None
    m = re.search(r"[=<]\s*([\d.,]+)\s*(?:ms|мс)", out, re.I)
    return float(m.group(1).replace(",", ".")) if m else round((time.perf_counter() - t) * 1000, 1)


def tcp_probe(ip: str, ports=(80, 443, 445, 22, 139, 62078, 8080), timeout=0.4) -> bool:
    """Many phones and PCs ignore ping: try to open a common port."""
    for p in ports:
        if STOP.is_set():
            return False
        try:
            with socket.create_connection((ip, p), timeout=timeout):
                return True
        except ConnectionRefusedError:
            return True  # a refusal also means the device is alive
        except OSError:
            continue
    return False


def arp_table() -> dict:
    out = {}
    try:
        txt = subprocess.run(["arp", "-a"], capture_output=True, timeout=10,
                             creationflags=NO_WINDOW).stdout.decode(errors="ignore")
    except Exception:
        txt = ""
    for line in txt.splitlines():
        ipm = re.search(r"(\d+\.\d+\.\d+\.\d+)", line)
        mm = MAC_RE.search(line)
        if ipm and mm:
            mac = norm_mac(mm.group(0))
            if mac not in ("FF:FF:FF:FF:FF:FF", "00:00:00:00:00:00") and not mac.startswith("01:00:5E"):
                out[ipm.group(1)] = mac
    p = Path("/proc/net/arp")  # Linux without the arp tool
    if p.exists():
        for line in p.read_text().splitlines()[1:]:
            f = line.split()
            if len(f) >= 4 and f[3] != "00:00:00:00:00:00":
                out.setdefault(f[0], f[3].upper())
    return out


def own_ips() -> set:
    ips = set()
    try:
        ips.update(i[4][0] for i in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET))
    except OSError:
        pass
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.connect(("8.8.8.8", 80))
        ips.add(s.getsockname()[0]); s.close()
    except OSError:
        pass
    return ips


def hostname(ip: str) -> str:
    try:
        return socket.gethostbyaddr(ip)[0]
    except Exception:
        return ""


def scan(net: ipaddress.IPv4Network, workers: int = 128, deep: bool = True) -> list:
    def check(ip):
        if STOP.is_set():  # Stop pressed: skip the remaining addresses
            return ip, None
        rtt = ping(ip)
        if rtt is None and deep and tcp_probe(ip):
            rtt = -1
        return ip, rtt

    found = {}
    ex = ThreadPoolExecutor(workers)
    try:
        futures = [ex.submit(check, str(h)) for h in net.hosts()]
        pending = set(futures)
        while pending:  # short waits: Ctrl+C is noticed at once, also on Windows
            _done, pending = wait(pending, timeout=0.25)
            if STOP.is_set():  # Stop button: don't wait for the hosts still being checked
                ex.shutdown(wait=False, cancel_futures=True)
                return []
        for f in futures:
            ip, rtt = f.result()
            if rtt is not None:
                found[ip] = rtt
    except KeyboardInterrupt:
        STOP.set()
        ex.shutdown(wait=False, cancel_futures=True)
        raise
    finally:
        ex.shutdown(wait=False)
    arp = arp_table()
    for ip in arp:  # in the ARP table but silent: still on the network
        if ip not in found and ipaddress.ip_address(ip) in net:
            found[ip] = -1
    mine = own_ips()
    with ThreadPoolExecutor(32) as ex:
        names = dict(zip(found, ex.map(hostname, found)))
    devs = [{"ip": ip, "mac": arp.get(ip, ""), "vendor": vendor(arp.get(ip, "")),
             "name": names.get(ip, "") or (_("net.this_pc") if ip in mine else ""),
             "rtt": None if rtt == -1 else rtt} for ip, rtt in found.items()]
    return sorted(devs, key=lambda d: ipaddress.ip_address(d["ip"]))


def print_table(devs):
    print(f"\n{'IP':<16}{'MAC':<19}{_('net.col_vendor'):<22}{_('net.col_rtt'):>9}  {_('net.col_name')}")
    print("-" * 90)
    for d in devs:
        rtt = f"{d['rtt']:.0f} ms" if d["rtt"] is not None else "—"
        print(f"{d['ip']:<16}{d['mac'] or '—':<19}{(d.get('vendor') or '—')[:21]:<22}{rtt:>9}  {d['name']}")
    print("\n" + _("net.found", n=len(devs)))


def save_excel(devs, path: Path, history=None, labels=None):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    labels = labels or {}
    wb = Workbook()
    ws = wb.active
    ws.title = _("net.sheet_devices")[:31]
    ws.append([_("net.xl_title", t=f"{datetime.now():%Y-%m-%d %H:%M}")])
    ws["A1"].font = Font(bold=True, size=14)
    ws.append([])
    ws.append(["#", _("net.xl_ip"), _("net.xl_mac"), _("net.col_vendor"), _("net.col_name"), _("net.xl_label"),
               _("net.xl_rtt"), _("net.xl_status")])
    for c in ws[3]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="305496")
        c.alignment = Alignment(horizontal="center")
    for i, d in enumerate(devs, 1):
        label = labels.get(d["mac"]) or labels.get(d["ip"]) or ""
        ws.append([i, d["ip"], d["mac"], d.get("vendor") or vendor(d["mac"]), d["name"], label, d["rtt"], _("net.online")])
    for col, w in enumerate([5, 16, 20, 26, 32, 18, 12, 12], 1):
        ws.column_dimensions[get_column_letter(col)].width = w
    ws.freeze_panes = "A4"
    if history:
        hs = wb.create_sheet(_("net.sheet_log")[:31])
        hs.append([_("net.xl_time"), _("net.xl_event"), "IP", "MAC", _("net.xl_device")])
        for c in hs[1]:
            c.font = Font(bold=True)
        for row in history:
            hs.append(row)
        for col, w in zip("ABCDE", [20, 16, 16, 20, 30]):
            hs.column_dimensions[col].width = w
    tmp = path.with_name(path.stem + ".tmp.xlsx")
    wb.save(tmp)
    try:
        tmp.replace(path)
    except PermissionError:  # file is open in Excel (Windows)
        print(_("net.xl_locked", path=path))
        return
    print(_("net.xl_saved", path=path))


def monitor(net, a, labels, on_update=None, on_event=None):
    print(_("net.mon_start", net=net, sec=a.interval))
    known, misses, history = {}, {}, []
    first = True

    def title(d):
        return labels.get(d["mac"]) or labels.get(d["ip"]) or d["name"] or d.get("vendor") or d["ip"]

    def watched(d):
        return not labels or d["mac"] in labels or d["ip"] in labels

    def event(kind, icon, d, notify):
        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        msg = f"{icon} " + _(f"net.ev_{kind}", dev=title(d), ip=d["ip"], mac=d["mac"] or "?")
        print(ts, msg)
        history.append([ts, _(f"net.evname_{kind}"), d["ip"], d["mac"], title(d)])
        if notify:
            i18n.telegram(a.tg_token, a.tg_chat, msg)
            if on_event:
                on_event(kind, msg)

    try:
        while not STOP.is_set():
            devs = scan(net, deep=not a.fast)
            if STOP.is_set():
                break
            now = {(d["mac"] or d["ip"]): d for d in devs}
            for k, d in now.items():
                if misses.get(k, 0) >= a.misses:
                    event("back", "🟢", d, watched(d))
                elif k not in known and not first:
                    event("new", "🆕", d, a.notify_new)
                misses.pop(k, None)
                known[k] = d
            for k, d in known.items():
                if k not in now:
                    misses[k] = misses.get(k, 0) + 1
                    if misses[k] == a.misses:  # N silent checks in a row: no false alarms
                        event("lost", "🔴", d, watched(d))
            if first:
                print(_("net.mon_initial", n=len(now)))
                for lk, name in labels.items():
                    if not any(lk in (d["mac"], d["ip"]) for d in devs):
                        msg = "🔴 " + _("net.ev_absent", dev=name, key=lk)
                        print(msg)
                        i18n.telegram(a.tg_token, a.tg_chat, msg)
                        if on_event:
                            on_event("absent", msg)
                first = False
            online = [d for k, d in known.items() if misses.get(k, 0) == 0]
            if a.excel:
                save_excel(online, Path(a.excel), history, labels)
            if on_update:
                on_update(online, history)
            if i18n.wait_or_stop(a.interval, STOP):
                break
    except KeyboardInterrupt:
        print("\n" + _("common.stopped"))


def main():
    ap = argparse.ArgumentParser(description=_("net.desc"))
    ap.add_argument("--net", help=_("net.h_net"))
    ap.add_argument("--excel", help=_("net.h_excel"))
    ap.add_argument("--fast", action="store_true", help=_("net.h_fast"))
    ap.add_argument("--monitor", action="store_true", help=_("net.h_monitor"))
    ap.add_argument("--interval", type=int, default=60, help=_("net.h_interval"))
    ap.add_argument("--misses", type=int, default=2, help=_("net.h_misses"))
    ap.add_argument("--watch", help=_("net.h_watch"))
    ap.add_argument("--notify-new", action="store_true", help=_("net.h_notify_new"))
    ap.add_argument("--tg-token", help=_("common.h_tg_token"))
    ap.add_argument("--tg-chat", help=_("common.h_tg_chat"))
    i18n.add_lang_arg(ap)
    a = ap.parse_args()

    net = ipaddress.ip_network(a.net, strict=False) if a.net else local_network()
    if net.num_addresses > 4096:
        sys.exit(_("net.too_big"))
    labels = {}
    if a.watch:
        raw = json.loads(Path(a.watch).expanduser().read_text(encoding="utf-8"))
        labels = {(norm_mac(k) if MAC_RE.fullmatch(k) else k): v for k, v in raw.items()}
    if a.monitor:
        print(_("common.ctrl_c"))
        return monitor(net, a, labels)
    print(_("net.scanning", net=net))
    t = time.time()
    devs = scan(net, deep=not a.fast)
    print_table(devs)
    print(_("net.elapsed", sec=f"{time.time() - t:.1f}"))
    if a.excel:
        save_excel(devs, Path(a.excel), labels=labels)


if __name__ == "__main__":
    i18n.setup()
    main()
