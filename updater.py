# © 2026 Dennis Hermann · Alle Rechte vorbehalten. Siehe LICENSE.
"""Automatisches Update von GitHub (Borisenok-Hermann/Zack).

Schaut beim Start und alle 15 Minuten nach einer neuen Version, lädt sie herunter,
ersetzt nur die Programmdateien (Einstellungen, Cookies, Verlauf und Cover bleiben)
und startet Zack neu.
"""
import ast
import io
import json
import os
import re
import shutil
import ssl
import tempfile
import threading
import time
import urllib.request
import zipfile
from pathlib import Path

REPO = "Borisenok-Hermann/Zack"
VERSION_URL = f"https://raw.githubusercontent.com/{REPO}/main/version.json"
ZIP_URL = f"https://codeload.github.com/{REPO}/zip/refs/heads/main"
BASE = Path(__file__).resolve().parent
FILES = ["app.py", "library.py", "updater.py", "start.command", "einrichten.command", "LICENSE", "version.json"]
DIRS = ["static"]
INTERVAL = 15 * 60  # alle 15 Minuten nachsehen

state = {"latest": "", "date": "", "items": [], "checked": 0, "error": "", "installing": False, "done": ""}
_lock = threading.Lock()


def _ctx():
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:  # noqa: BLE001
        return ssl.create_default_context()


def _get(url, timeout=20, limit=60 * 1024 * 1024):
    req = urllib.request.Request(url, headers={"User-Agent": "Zack-Updater", "Cache-Control": "no-cache"})
    with urllib.request.urlopen(req, timeout=timeout, context=_ctx()) as r:
        data = r.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Update-Datei ist zu groß")
    return data


def vtuple(v):
    return tuple(int(x) for x in re.findall(r"\d+", str(v))) or (0,)


def is_newer(latest, current):
    return bool(latest) and vtuple(latest) > vtuple(current)


def check(current):
    try:
        info = json.loads(_get(VERSION_URL + f"?t={int(time.time())}", timeout=15, limit=200_000))
        state.update(latest=str(info.get("version", "")), date=info.get("date", ""),
                     items=list(info.get("items", []))[:20], error="")
    except Exception as e:  # noqa: BLE001
        state["error"] = "Noch keine Version auf GitHub" if "404" in str(e) else \
            "Keine Verbindung zu GitHub" if "urlopen" in repr(e) or "timed out" in str(e) else str(e)[:200]
    state["checked"] = int(time.time())
    return is_newer(state["latest"], current)


def _restart():
    """Zack neu starten – start.command installiert dabei auch neue Pakete."""
    time.sleep(1.5)
    os.chmod(BASE / "start.command", 0o755)
    os.closerange(3, 4096)  # offenen Port & Dateien freigeben, sonst ist 8765 noch belegt
    os.execv("/bin/bash", ["/bin/bash", str(BASE / "start.command")])


def install(current):
    if not _lock.acquire(blocking=False):
        return False
    state.update(installing=True, error="")
    try:
        data = _get(ZIP_URL, timeout=120)
        with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(io.BytesIO(data)) as z:
            for n in z.namelist():  # Schutz vor Pfaden außerhalb des Ordners
                if n.startswith("/") or ".." in Path(n).parts:
                    raise ValueError("Ungültige Update-Datei")
            z.extractall(tmp)
            tops = [p for p in Path(tmp).iterdir() if p.is_dir()]
            src = tops[0] if len(tops) == 1 else Path(tmp)
            for f in ("app.py", "library.py", "static/index.html"):
                if not (src / f).exists():
                    raise ValueError(f"Update unvollständig ({f} fehlt)")
            for py in src.glob("*.py"):  # nur einspielen, wenn der Code fehlerfrei ist
                ast.parse(py.read_text(encoding="utf-8"))
            new_ver = json.loads((src / "version.json").read_text()).get("version", "") \
                if (src / "version.json").exists() else ""
            if new_ver and not is_newer(new_ver, current):
                raise ValueError("Keine neuere Version gefunden")
            names = set(FILES) | {p.name for p in src.glob("*.py")}
            for f in sorted(names):
                if (src / f).exists():
                    tmpf = BASE / (f + ".neu")
                    shutil.copy2(src / f, tmpf)
                    os.replace(tmpf, BASE / f)
            for d in DIRS:
                if (src / d).is_dir():
                    new, old = BASE / (d + ".neu"), BASE / (d + ".alt")
                    shutil.rmtree(new, ignore_errors=True)
                    shutil.rmtree(old, ignore_errors=True)
                    shutil.copytree(src / d, new)
                    if (BASE / d).exists():
                        os.replace(BASE / d, old)
                    os.replace(new, BASE / d)
                    shutil.rmtree(old, ignore_errors=True)
        state["done"] = new_ver or state["latest"]
        print(f"\nUpdate auf Zack {state['done']} eingespielt – starte neu …\n", flush=True)
        threading.Thread(target=_restart, daemon=True).start()
        return True
    except Exception as e:  # noqa: BLE001
        state.update(installing=False, error=f"Update fehlgeschlagen: {str(e)[:200]}")
        _lock.release()
        return False


def loop(current, busy, auto_enabled):
    """Hintergrund-Prüfung. busy(): läuft gerade ein Download? auto_enabled(): Einstellung an?"""
    time.sleep(30)
    while True:
        try:
            if check(current) and auto_enabled():
                while busy():
                    time.sleep(30)
                install(current)
        except Exception:  # noqa: BLE001
            pass
        time.sleep(INTERVAL)
