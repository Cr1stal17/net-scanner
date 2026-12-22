"""
Online updates from GitHub Releases.

How it works
  1. The app asks https://api.github.com/repos/<owner>/<repo>/releases/latest for the newest release.
  2. If its tag (v1.6.0) is newer than the app's VERSION, the user sees what is new and can update.
  3. Built app (EXE / .app / Linux binary): the archive for this system is downloaded from the release,
     its SHA-256 is checked, the running program is renamed to *.old, the new one is put in its place,
     and the app restarts. The *.old file is removed on the next start.
     Running from source (python app.py): the release source code is downloaded and copied over the
     program folder (your .venv and data are not touched); new libraries are installed if needed.
Releases are produced by GitHub Actions (.github/workflows/build.yml) when a version tag is pushed.
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import zipfile
from pathlib import Path

API = "https://api.github.com/repos/{repo}/releases/latest"
TIMEOUT = 15


# ---------------------------------------------------------------- versions
def parse_version(text: str) -> tuple:
    """'v1.10.2' -> (1, 10, 2). Anything after a '-' (like -beta) is ignored."""
    text = str(text).strip().lstrip("vV").split("-")[0].split("+")[0]
    parts = []
    for p in text.split("."):
        digits = "".join(ch for ch in p if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts[:3])


def is_newer(latest: str, current: str) -> bool:
    return parse_version(latest) > parse_version(current)


def platform_key() -> str:
    return "windows" if sys.platform == "win32" else "macos" if sys.platform == "darwin" else "linux"


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


# ---------------------------------------------------------------- network
def _context():
    import ssl
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()


def _request(url, accept="application/vnd.github+json"):
    return urllib.request.Request(url, headers={"Accept": accept, "User-Agent": "SmartTools-updater",
                                                "X-GitHub-Api-Version": "2022-11-28"})


def fetch_latest(repo: str) -> dict:
    """Newest release of a public repository. Raises LookupError if there is none yet."""
    try:
        with urllib.request.urlopen(_request(API.format(repo=repo)), timeout=TIMEOUT, context=_context()) as r:
            data = json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise LookupError("no releases") from e
        raise
    assets = {a["name"]: {"url": a["browser_download_url"], "size": a.get("size", 0), "digest": a.get("digest") or ""}
              for a in data.get("assets", [])}
    return {"tag": data.get("tag_name", ""), "version": data.get("tag_name", "").lstrip("vV"),
            "notes": (data.get("body") or "").strip(), "page": data.get("html_url", ""),
            "zipball": data.get("zipball_url", ""), "assets": assets}


def asset_for(info: dict, app_name: str):
    """(archive url, expected sha256 or '', size) of the build for this system, or None."""
    name = f"{app_name}-{platform_key()}.zip"
    a = info["assets"].get(name)
    if not a:
        return None
    sha = a["digest"].split(":", 1)[1] if a["digest"].startswith("sha256:") else ""
    if not sha and name + ".sha256" in info["assets"]:
        with urllib.request.urlopen(_request(info["assets"][name + ".sha256"]["url"], "*/*"),
                                    timeout=TIMEOUT, context=_context()) as r:
            sha = r.read().decode().split()[0].strip()
    return a["url"], sha.lower(), a["size"]


def download(url: str, dest: Path, sha256: str = "", progress=None, stop=None) -> Path:
    """Downloads to dest. progress(done_bytes, total_bytes). Checks SHA-256 when given."""
    h = hashlib.sha256()
    with urllib.request.urlopen(_request(url, "application/octet-stream"), timeout=TIMEOUT, context=_context()) as r, \
            open(dest, "wb") as out:
        total = int(r.headers.get("Content-Length") or 0)
        done = 0
        while chunk := r.read(1 << 16):
            if stop is not None and stop.is_set():
                raise InterruptedError("cancelled")
            out.write(chunk)
            h.update(chunk)
            done += len(chunk)
            if progress:
                progress(done, total)
    if sha256 and h.hexdigest().lower() != sha256.lower():
        dest.unlink(missing_ok=True)
        raise ValueError("checksum mismatch: the download is damaged, try again")
    return dest


# ---------------------------------------------------------------- installing
def extract(zip_path: Path, target: Path):
    """Unzip keeping the 'executable' permission of files (zipfile itself forgets it)."""
    with zipfile.ZipFile(zip_path) as z:
        for info in z.infolist():
            out = (target / info.filename).resolve()
            if target.resolve() not in out.parents and out != target.resolve():
                continue  # unsafe path in the archive
            z.extract(info, target)
            mode = (info.external_attr >> 16) & 0o777
            if mode and not info.is_dir():
                try:
                    os.chmod(out, mode)
                except OSError:
                    pass


def _replace(old: Path, new: Path):
    """Put new where old is. The running program can be renamed (not overwritten) on every system."""
    backup = old.with_name(old.name + ".old")
    if backup.exists():
        shutil.rmtree(backup, ignore_errors=True) if backup.is_dir() else backup.unlink(missing_ok=True)
    if old.exists():
        old.rename(backup)
    try:
        shutil.move(str(new), str(old))
    except Exception:
        if backup.exists() and not old.exists():
            backup.rename(old)  # put the working version back
        raise


def install_frozen(zip_path: Path, app_name: str) -> list:
    """Installs a downloaded build over the running one. Returns the command that starts the new version."""
    work = Path(tempfile.mkdtemp(prefix=f"{app_name}-update-"))
    extract(zip_path, work)
    exe = Path(sys.executable).resolve()
    if sys.platform == "darwin" and ".app/Contents/MacOS" in str(exe):
        bundle = exe.parents[2]
        _replace(bundle, work / f"{app_name}.app")
        cli_new = work / f"{app_name}-cli"
        if cli_new.exists() and (bundle.parent / f"{app_name}-cli").exists():
            _replace(bundle.parent / f"{app_name}-cli", cli_new)
        return ["open", "-n", str(bundle), "--args", "--updated"]
    suffix = ".exe" if sys.platform == "win32" else ""
    new = work / f"{app_name}{suffix}"
    if not new.exists():
        raise FileNotFoundError(f"{new.name} is not in the update archive")
    _replace(exe, new)
    cli_old = exe.with_name(f"{app_name}-cli{suffix}")
    cli_new = work / f"{app_name}-cli{suffix}"
    if cli_new.exists() and cli_old.exists():
        _replace(cli_old, cli_new)
    if sys.platform != "win32":
        os.chmod(exe, 0o755)
    return [str(exe), "--updated"]


PROTECTED = {".venv", "venv", ".git", "dist", "build", "release", "__pycache__", ".pytest_cache"}


def install_source(zip_path: Path, app_dir: Path) -> bool:
    """Copies the release source over the program folder. Returns True if requirements.txt changed."""
    work = Path(tempfile.mkdtemp(prefix="update-src-"))
    extract(zip_path, work)
    roots = [p for p in work.iterdir() if p.is_dir()]
    src = roots[0] if len(roots) == 1 else work  # GitHub puts everything in one "owner-repo-sha" folder
    req_old = (app_dir / "requirements.txt").read_text(encoding="utf-8") if (app_dir / "requirements.txt").exists() else ""
    for path in src.rglob("*"):
        rel = path.relative_to(src)
        if any(part in PROTECTED for part in rel.parts) or path.is_dir():
            continue
        dst = app_dir / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, dst)
    req_new = (app_dir / "requirements.txt").read_text(encoding="utf-8") if (app_dir / "requirements.txt").exists() else ""
    shutil.rmtree(work, ignore_errors=True)
    return req_new != req_old


def pip_install(app_dir: Path, log=print) -> bool:
    cmd = [sys.executable, "-m", "pip", "install", "-q", "-r", str(app_dir / "requirements.txt")]
    r = subprocess.run(cmd, capture_output=True, text=True, creationflags=0x08000000 if sys.platform == "win32" else 0)
    if r.returncode != 0:
        log((r.stdout + r.stderr)[-800:])
    return r.returncode == 0


def source_command(app_dir: Path) -> list:
    py = Path(sys.executable)
    if sys.platform == "win32" and py.name.lower() == "python.exe" and py.with_name("pythonw.exe").exists():
        py = py.with_name("pythonw.exe")  # no console window
    return [str(py), str(app_dir / "app.py"), "--updated"]


def launch(cmd: list):
    kw = {"close_fds": True}
    if sys.platform == "win32":
        kw["creationflags"] = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    else:
        kw["start_new_session"] = True
    subprocess.Popen(cmd, **kw)


def cleanup_old(app_name: str):
    """Removes the <app>*.old program left by the previous update (in the background, retrying for a while)."""
    if not is_frozen():
        return
    exe = Path(sys.executable).resolve()
    base = exe.parents[2] if sys.platform == "darwin" and ".app/Contents/MacOS" in str(exe) else exe

    def work():
        for _ in range(30):  # Windows releases the old EXE only after the previous process has exited
            left = list(base.parent.glob(f"{app_name}*.old"))
            for p in left:
                try:
                    shutil.rmtree(p) if p.is_dir() else p.unlink()
                except OSError:
                    pass
            if not any(p.exists() for p in left):
                return
            time.sleep(2)
    threading.Thread(target=work, daemon=True).start()
