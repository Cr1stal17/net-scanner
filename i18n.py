"""
Interface language + small shared helpers (sizes, Telegram).

Language is chosen in this order:
  1. --lang xx on the command line
  2. SMARTTOOLS_LANG environment variable
  3. the operating system's language (Windows / macOS / Linux)
  4. English
To add a language: add its code to LANGS in translations.py and one more
column to every row of TEXTS.
"""
import json
import locale
import os
import ssl
import subprocess
import sys
import urllib.parse
import urllib.request

from translations import LANGS, LANG_NAMES, TEXTS

_lang = "en"
_ALIASES = {"english": "en", "russian": "ru", "ukrainian": "uk", "ua": "uk", "german": "de", "deutsch": "de",
            "spanish": "es", "español": "es", "french": "fr", "français": "fr"}


def normalize(code: str) -> str:
    if not code:
        return ""
    c = code.strip().lower().replace("-", "_")
    head = c.split("_")[0].split(".")[0]
    if head in LANGS:
        return head
    return _ALIASES.get(head, "")


def detect() -> str:
    cands = [os.environ.get("SMARTTOOLS_LANG")]
    if sys.platform == "win32":
        try:
            import ctypes
            cands.append(locale.windows_locale.get(ctypes.windll.kernel32.GetUserDefaultUILanguage(), ""))
        except Exception:
            pass
    elif sys.platform == "darwin":
        try:
            out = subprocess.run(["defaults", "read", "-g", "AppleLanguages"], capture_output=True,
                                 text=True, timeout=3).stdout
            cands.append(out.replace("(", "").replace('"', "").split(",")[0])
        except Exception:
            pass
    cands += [os.environ.get(v) for v in ("LC_ALL", "LC_MESSAGES", "LANG", "LANGUAGE")]
    try:
        cands.append(locale.getlocale()[0])
    except Exception:
        pass
    for c in cands:
        n = normalize(c or "")
        if n:
            return n
    return "en"


def set_lang(code: str) -> str:
    global _lang
    _lang = normalize(code) or "en"
    return _lang


def get_lang() -> str:
    return _lang


def _(key: str, /, **kw) -> str:
    row = TEXTS.get(key)
    if row is None:
        return key
    text = row[LANGS.index(_lang)] or row[0]
    return text.format(**kw) if kw else text


def months():
    return _("months").split(",")


def human(n: float) -> str:
    units = _("units").split(",")
    for u in units[:-1]:
        if abs(n) < 1024:
            return f"{n:.1f} {u}"
        n /= 1024
    return f"{n:.1f} {units[-1]}"


def _ssl_context():
    try:
        import certifi  # reliable certificates on macOS and in packaged EXE files
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()


def telegram(token, chat, text, warn=print) -> bool:
    """Sends a Telegram message. Silently does nothing if token/chat are empty."""
    if not token or not chat:
        return False
    try:
        data = urllib.parse.urlencode({"chat_id": chat, "text": text[:4000]}).encode()
        with urllib.request.urlopen(f"https://api.telegram.org/bot{token}/sendMessage", data,
                                    timeout=15, context=_ssl_context()) as r:
            return json.loads(r.read().decode()).get("ok", False)
    except Exception as e:
        detail = ""
        if hasattr(e, "read"):
            try:
                detail = json.loads(e.read().decode()).get("description", "")
            except Exception:
                pass
        warn(_("common.tg_fail", err=detail or e))
        return False


def wait_or_stop(seconds: float, stop) -> bool:
    """
    Pause that a Stop button (threading.Event) or Ctrl+C can interrupt at once.
    Event.wait() cannot be interrupted by Ctrl+C on Windows, short sleeps can. Returns True if stopped.
    """
    import time
    end = time.monotonic() + seconds
    while not stop.is_set():
        left = end - time.monotonic()
        if left <= 0:
            return False
        time.sleep(min(left, 0.25))
    return True


def add_lang_arg(parser, sub=False):
    import argparse
    parser.add_argument("--lang", choices=LANGS, help=_("common.h_lang"),
                        default=argparse.SUPPRESS if sub else None)


def setup():
    """Call once at program start: console encoding + language."""
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")  # Windows consoles
        except Exception:
            pass
    lang = None
    argv = sys.argv[1:]
    for i, arg in enumerate(argv):
        if arg == "--lang" and i + 1 < len(argv):
            lang = argv[i + 1]
        elif arg.startswith("--lang="):
            lang = arg.split("=", 1)[1]
    set_lang(lang or detect())


__all__ = ["_", "set_lang", "get_lang", "detect", "months", "human", "telegram",
           "add_lang_arg", "setup", "LANGS", "LANG_NAMES"]
