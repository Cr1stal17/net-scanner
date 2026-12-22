"""Checks shared by every app: translations, language helpers, local database."""
import re
import string
from pathlib import Path

import pytest

import db
import i18n
from translations import LANG_NAMES, LANGS, TEXTS

ROOT = Path(__file__).resolve().parents[1]
FMT = string.Formatter()


def fields(text):
    return sorted({f for _lit, f, _spec, _conv in FMT.parse(text) if f is not None})


def test_six_languages():
    assert LANGS == ["en", "ru", "uk", "de", "es", "fr"]
    assert set(LANG_NAMES) == set(LANGS)


@pytest.mark.parametrize("key", sorted(TEXTS))
def test_every_text_is_translated_with_same_placeholders(key):
    row = TEXTS[key]
    assert len(row) == len(LANGS), f"{key}: {len(row)} languages"
    for lang, text in zip(LANGS, row):
        assert text.strip(), f"{key}: empty {lang}"
        assert fields(text) == fields(row[0]), f"{key} [{lang}] placeholders differ"
        if ".h_" in key:  # argparse help: a single % breaks --help
            assert not re.search(r"%(?!%)", text.replace("%%", "")), f"{key} [{lang}] needs %%"


def test_all_texts_used_in_code_exist():
    src = "\n".join(p.read_text(encoding="utf-8") for p in ROOT.glob("*.py") if p.name != "translations.py")
    # every quoted text key anywhere in the code, also inside  _("a" if x else "b")
    used = set(re.findall(r'''["']((?:gui|net|ft|rep|backup|sorter|common|cat)\.[A-Za-z0-9_]+)["']''', src))
    used = {k for k in used if not k.endswith("_")  # prefixes built in code, e.g. "gui.nav_" + key
            and k.rsplit(".", 1)[1] not in ("log", "json", "py", "zip", "db")}  # file names like backup.log
    missing = sorted(k for k in used if k not in TEXTS)
    assert not missing, missing


def test_all_languages_format_without_errors():
    for lang in LANGS:
        i18n.set_lang(lang)
        for key, row in TEXTS.items():
            names = fields(row[0])
            specs = [spec for _l, f, spec, _c in FMT.parse(row[0]) if f is not None]
            # texts that only *show* template syntax ({n:03}, {"id": …}) are printed as they are
            if names and all(n.isidentifier() for n in names) and not any(specs):
                i18n._(key, **{n: "x" for n in names})
            else:
                i18n._(key)
        assert len(i18n.months()) == 12
        assert len(i18n._("units").split(",")) == 5


@pytest.mark.parametrize("code,expected", [
    ("ru_RU.UTF-8", "ru"), ("uk-UA", "uk"), ("de_DE", "de"), ("Russian_Russia", "ru"), ("French_France.1252", "fr"),
    ("es", "es"), ("ja_JP", ""), ("", ""), ("C", ""),
])
def test_language_codes(code, expected):
    assert i18n.normalize(code) == expected


def test_unknown_language_falls_back_to_english():
    assert i18n.set_lang("xx") == "en"
    assert i18n._("no.such.key") == "no.such.key"


def test_human_sizes():
    assert i18n.human(512) == "512.0 B"
    assert i18n.human(1536) == "1.5 KB"
    i18n.set_lang("ru")
    assert i18n.human(3 * 1024 ** 3) == "3.0 ГБ"


def test_telegram_does_nothing_without_settings():
    assert i18n.telegram("", "", "hi") is False


def test_database_settings_and_history(tmp_path):
    d = db.DB("TestApp", path=tmp_path / "t.db")
    assert d.get("lang") is None and d.get("lang", "en") == "en"
    d.set("lang", "de")
    d.set("lang", "fr")
    assert d.get("lang") == "fr"
    d.add_history("Tool", "Action", "ok", "x" * 5000)
    d.add_history("Tool", "Other", "error")
    h = d.history()
    assert [r["action"] for r in h] == ["Other", "Action"]
    assert len(h[1]["details"]) == 2000
    d.clear_history()
    assert d.history() == []


def test_data_folder_override(tmp_path, monkeypatch):
    monkeypatch.setenv("SOMEAPP_DATA", str(tmp_path / "x"))
    assert db.data_dir("SomeApp") == tmp_path / "x"
    assert (tmp_path / "x").is_dir()


def test_pause_can_be_stopped_quickly():
    import threading
    import time
    stop = threading.Event()
    threading.Timer(0.3, stop.set).start()
    t = time.monotonic()
    assert i18n.wait_or_stop(30, stop) is True
    assert time.monotonic() - t < 2
    assert i18n.wait_or_stop(0.1, threading.Event()) is False
