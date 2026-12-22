"""
Local SQLite database of the app: settings, operation history (+ app-specific tables).

The file lives in the user's data folder, so the program works from any location
(Program Files, a read-only USB stick, etc.):
  Windows: %APPDATA%\\<AppName>\\data.db
  macOS:   ~/Library/Application Support/<AppName>/data.db
  Linux:   ~/.local/share/<appname>/data.db
Override with the <APPNAME>_DATA environment variable.
"""
import os
import sqlite3
import sys
import threading
from datetime import datetime
from pathlib import Path


def data_dir(app_name: str) -> Path:
    env = os.environ.get(f"{app_name.upper()}_DATA")
    if env:
        d = Path(env)
    elif sys.platform == "win32":
        d = Path(os.environ.get("APPDATA", Path.home())) / app_name
    elif sys.platform == "darwin":
        d = Path.home() / "Library" / "Application Support" / app_name
    else:
        d = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / app_name.lower()
    d.mkdir(parents=True, exist_ok=True)
    return d


BASE_SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL, tool TEXT NOT NULL, action TEXT, status TEXT, details TEXT);
CREATE INDEX IF NOT EXISTS idx_history_ts ON history(ts);
"""


class DB:
    def __init__(self, app_name: str, extra_schema: str = "", path: Path = None):
        self.path = Path(path) if path else data_dir(app_name) / "data.db"
        self._lock = threading.Lock()
        self.conn = sqlite3.connect(self.path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        with self._lock:
            self.conn.executescript(BASE_SCHEMA + extra_schema)
            self.conn.commit()

    def q(self, sql, args=(), fetch=False):
        with self._lock:
            cur = self.conn.execute(sql, args)
            self.conn.commit()
            return [dict(r) for r in cur.fetchall()] if fetch else cur.lastrowid

    # --- settings
    def get(self, key, default=None):
        r = self.q("SELECT value FROM settings WHERE key=?", (key,), True)
        return r[0]["value"] if r else default

    def set(self, key, value):
        self.q("INSERT INTO settings(key, value) VALUES(?, ?) "
               "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, str(value)))

    # --- history
    def add_history(self, tool, action, status, details=""):
        self.q("INSERT INTO history(ts, tool, action, status, details) VALUES(?,?,?,?,?)",
               (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), tool, action, status, str(details)[:2000]))

    def history(self, limit=500):
        return self.q("SELECT * FROM history ORDER BY id DESC LIMIT ?", (limit,), True)

    def clear_history(self):
        self.q("DELETE FROM history")
