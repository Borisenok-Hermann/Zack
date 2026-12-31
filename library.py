# © 2026 Dennis Hermann · Alle Rechte vorbehalten.
# Kopieren, Ändern, Weitergeben oder Verkaufen nur mit schriftlicher Erlaubnis. Siehe LICENSE.
"""
Zack – Musik-Bibliothek
Erkennt Songs (Shazam), schreibt Tags + Cover und legt die Datei sortiert
als  <Ziel>/<Interpret>/<Interpret> - <Titel>.mp3  auf der Festplatte ab.
"""
import asyncio
import json
import os
import re
import shutil
import subprocess
import tempfile
import urllib.request
from pathlib import Path

BASE = Path(__file__).resolve().parent
SETTINGS_FILE = BASE / "settings.json"
COOKIE_FILE = BASE / "cookies.txt"
HISTORY_FILE = BASE / "history.json"
DEFAULTS = {"auto_save": False, "recognize": False, "volume": "", "subfolder": "Musik", "cookie_browser": "", "mode": "auto", "accent": "original", "design": "glass", "normalize": True, "trim_outro": True, "auto_update": True, "tiktok_meta": True, "shazam_off_v41": False, "cover_style": "auto"}
AUDIO_EXT = {".mp3", ".m4a"}
ACCENTS = {"original", "signal", "phosphor", "mint", "aurora", "terra", "honey", "sky", "teal",
           "blue", "indigo", "violet", "rose", "orange", "green", "black"}
FFMPEG = "ffmpeg"  # wird von app.py gesetzt


# ---------------------------------------------------------- Einstellungen ---

def load_settings():
    try:
        raw = json.loads(SETTINGS_FILE.read_text())
    except Exception:  # noqa: BLE001
        raw = {}
    if raw and "design" not in raw:          # Update von 2.x: Glas-Design mit Original-Farben zurückholen
        raw.update(design="glass", accent="original")
    s = {**DEFAULTS, **raw}
    if not s.get("shazam_off_v41"):  # ab 4.2: Shazam aus – erkennt Remixe/KI-Songs oft falsch
        s.update(recognize=False, shazam_off_v41=True)
        try:
            SETTINGS_FILE.write_text(json.dumps(s, indent=2, ensure_ascii=False))
        except Exception:  # noqa: BLE001
            pass
    if s.pop("safari_cookies", False) and not s.get("cookie_browser"):
        s["cookie_browser"] = "safari"  # alte Einstellung übernehmen
    if s.get("cookie_browser") not in ("", "file", "firefox", "safari"):
        s["cookie_browser"] = ""
    if s.get("mode") not in ("auto", "light", "dark"):
        s["mode"] = "auto"
    if s.get("accent") not in ACCENTS:
        s["accent"] = "original"
    if s.get("design") not in ("glass", "terminal"):
        s["design"] = "glass"
    return s


def save_settings(data):
    s = load_settings()
    for k in DEFAULTS:
        if k in data:
            s[k] = data[k]
    s["subfolder"] = clean(str(s.get("subfolder", "")).strip("/ ")) if s.get("subfolder") else ""
    SETTINGS_FILE.write_text(json.dumps(s, indent=2, ensure_ascii=False))
    return s


def cookie_info():
    if not COOKIE_FILE.exists():
        return {"has": False}
    import time as _t
    txt = COOKIE_FILE.read_text(errors="ignore")
    domains = sorted({l.split("\t")[0].lstrip(".").replace("#HttpOnly_", "").lstrip(".")
                      for l in txt.splitlines() if l.count("\t") >= 6})
    return {"has": True, "date": _t.strftime("%d.%m.%Y %H:%M", _t.localtime(COOKIE_FILE.stat().st_mtime)),
            "domains": domains[:8]}


def save_cookie_file(data: bytes):
    txt = data.decode("utf-8", errors="ignore")
    lines = [l for l in txt.splitlines() if l.count("\t") >= 6]
    if not lines:
        raise ValueError("Das ist keine cookies.txt-Datei (Netscape-Format).")
    if not txt.lstrip().startswith("# "):
        txt = "# Netscape HTTP Cookie File\n" + txt
    COOKIE_FILE.write_text(txt)
    COOKIE_FILE.chmod(0o600)


def target_dir(s=None):
    s = s or load_settings()
    if not s.get("volume"):
        return None
    p = Path(s["volume"])
    return p / s["subfolder"] if s.get("subfolder") else p


def list_volumes():
    vols = []
    root = Path("/Volumes")
    if root.exists():
        for v in sorted(root.iterdir()):
            try:
                if not v.is_dir() or os.path.realpath(v) == "/":
                    continue  # interne Festplatte überspringen
                usage = shutil.disk_usage(v)
                vols.append({"name": v.name, "path": str(v),
                             "free": usage.free, "total": usage.total})
            except OSError:
                continue
    return vols


# ---------------------------------------------------------- Erkennung ---

def clean(name: str) -> str:
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", name or "")
    name = re.sub(r"\s+", " ", name).strip(" .")
    return name[:120] or "Unbekannt"


def duration(path: Path) -> float:
    r = subprocess.run([FFMPEG, "-hide_banner", "-i", str(path)], capture_output=True, text=True, errors="ignore")
    m = re.search(r"Duration: (\d+):(\d+):(\d+\.?\d*)", r.stderr)
    return int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3]) if m else 0.0


def _hq(url):
    """Apple-Cover in groß (1000×1000) statt 400×400."""
    return re.sub(r"/\d{2,4}x\d{2,4}(bb|cc)?\.(jpg|png)$", r"/1000x1000\1.\2", url) if url else url


def _parse(res: dict) -> dict:
    t = (res or {}).get("track") or {}
    if not t.get("title"):
        return {}
    imgs = t.get("images") or {}
    meta = {"title": t.get("title"), "artist": t.get("subtitle"), "key": str(t.get("key") or ""),
            "cover": _hq(imgs.get("coverarthq") or imgs.get("coverart")),
            "genre": (t.get("genres") or {}).get("primary")}
    for sec in t.get("sections") or []:
        for m in sec.get("metadata") or []:
            key = (m.get("title") or "").lower()
            if key == "album":
                meta["album"] = m.get("text")
            elif key in ("released", "veröffentlicht"):
                meta["year"] = m.get("text")
    return {k: v for k, v in meta.items() if v}


def _norm(x):
    return re.sub(r"[^\w]+", "", (x or "").lower())


def _same(meta, hint):
    """Passt ein Shazam-Treffer zu dem, was TikTok/YouTube selbst über den Song sagt?"""
    if not hint or not hint.get("title"):
        return False
    a, b = _norm(meta.get("title")), _norm(hint.get("title"))
    return bool(a and b and (a in b or b in a))


# Tempo-Varianten für „sped up“/„slowed“-Versionen (TikTok!): Tonhöhe + Tempo zurückdrehen
_VARIANTS = [0.8, 0.87, 1.15, 1.25]


def recognize(path: Path, job: dict | None = None, hint: dict | None = None) -> dict:
    """Song per Shazam erkennen. Prüft mehrere Stellen und nimmt den Treffer, der am häufigsten
    vorkommt (ein einzelner Zufallstreffer wird so aussortiert). Findet sich nichts, wird es mit
    zurückgedrehtem Tempo nochmal versucht (für „sped up“-Versionen). {} wenn nichts gefunden."""
    try:
        from shazamio import Shazam
    except ImportError:
        return {}
    dur = duration(path)
    starts = [0.0] if dur <= 20 else sorted({round(dur * f, 1) for f in (0.1, 0.35, 0.6, 0.85)})
    mid = round(dur * 0.4, 1) if dur > 20 else 0.0
    with tempfile.TemporaryDirectory() as tmp:
        def cut(name, st, rate=None):
            clip = Path(tmp) / name
            af = ["-af", f"aresample=44100,asetrate={int(44100 * rate)},aresample=16000"] if rate else []
            r = subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-ss", str(st), "-t", "15",
                                "-i", str(path), "-vn", "-ac", "1", *af, "-ar", "16000", str(clip)])
            return clip if r.returncode == 0 and clip.exists() else None

        async def run():
            shz = Shazam()

            async def ask(clip):
                try:
                    return _parse(await asyncio.wait_for(shz.recognize(str(clip)), timeout=25))
                except Exception:  # noqa: BLE001
                    return {}
            try:
                hits = []
                for n, st in enumerate(starts, 1):
                    if job is not None:
                        job["phase"] = f"Erkenne Song ({n}/{len(starts)})"
                    clip = cut(f"c{n}.wav", st)
                    m = await ask(clip) if clip else {}
                    if m:
                        hits.append(m)
                        if _same(m, hint):
                            return m  # passt zu den Angaben von TikTok – sicher
                        if sum(h.get("key") == m.get("key") for h in hits) >= 2:
                            return m  # zweimal derselbe Song – sicher
                if hits:
                    best = max(hits, key=lambda h: sum(x.get("key") == h.get("key") for x in hits))
                    agree = sum(x.get("key") == best.get("key") for x in hits)
                    # nur einer von vielen Ausschnitten traf etwas Unterschiedliches → unsicher
                    if agree >= 2 or len(hits) == 1 or len(starts) == 1:
                        return best
                for i, rate in enumerate(_VARIANTS):
                    if job is not None:
                        job["phase"] = "Erkenne Song (Tempo angepasst)"
                    clip = cut(f"v{i}.wav", mid, rate)
                    m = await ask(clip) if clip else {}
                    if m:
                        return m
                if hits:  # widersprüchlich: ersten Treffer nehmen, aber als unsicher markieren
                    return {**hits[0], "unsure": True}
                return {}
            finally:
                try:
                    await shz.close()
                except Exception:  # noqa: BLE001
                    pass

        try:
            return asyncio.run(run())
        except Exception:  # noqa: BLE001
            return {}


_ORIGINAL = re.compile(r"original\s*sound|originalton|оригинальный\s*звук|оригінальний\s*звук|son\s*original|"
                       r"sonido\s*original|som\s*original|suono\s*originale|orijinal\s*ses|dźwięk\s*oryginalny|"
                       r"originele\s*geluid|^sound\s*-|^звук\s*-|^contains music from", re.I)
_EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u200d]+")


def clean_caption(text):
    """Hashtags, @Erwähnungen, Emojis und Links aus einer Video-Beschreibung entfernen."""
    t = re.sub(r"https?://\S+|[#@][\w.\-]+", " ", text or "")
    t = _EMOJI.sub(" ", t)
    t = re.sub(r"\s+", " ", t).strip(" -|·•:,.!")
    return t[:80].strip()


def from_source(info: dict, fallback_title: str) -> dict:
    """Metadaten aus der Quelle (TikTok/YouTube) als Notlösung – ohne „Originalton“-Müll."""
    info = info or {}
    site = (info.get("extractor_key") or info.get("extractor") or "").lower()
    track, artist = info.get("track"), info.get("artist") or info.get("creator")
    if track and _ORIGINAL.search(track):
        track = artist = None  # „Originalton – nutzername“ ist kein Song
    title = track or info.get("title") or fallback_title
    uploader = info.get("uploader") or info.get("channel")
    if "tiktok" in site:
        title = track or clean_caption(info.get("title") or info.get("description")) or fallback_title
        uploader = None  # TikTok-Nutzername ist fast nie der Interpret
    elif uploader:
        uploader = re.sub(r"\s*-\s*Topic$|VEVO$", "", uploader).strip()
    cover = info.get("thumbnail")
    return {k: v for k, v in {
        "title": clean_caption(title) or title,
        "artist": artist or uploader,
        "album": info.get("album"),
        "year": str(info.get("release_year") or "") or None,
        "cover": None if "tiktok" in site and not track else cover,
    }.items() if v}


def _tt_music_page(url):
    """Musikangaben (Titel, Interpret, Cover) von der TikTok-Seite – Zusatzinfo, darf scheitern."""
    try:
        sess = _tt_session(COOKIE_FILE if load_settings().get("cookie_browser") == "file" else None)
        item = _tt_item(sess.get(url, timeout=10).text)
        return item.get("music") or {}, item
    except Exception:  # noqa: BLE001
        return {}, {}


def tiktok_meta(info: dict, fallback_title: str) -> dict:
    """Titel, Interpret und Cover so, wie sie auf TikTok stehen – für KI- und selbst gesungene Songs,
    die Shazam nicht kennt. Bei „Originalton“ ohne eigenen Namen wird die Video-Beschreibung zum Titel."""
    info = info or {}
    track = info.get("track") or ""
    artist = info.get("artist") or (info.get("artists") or [None])[0] or ""
    mcover, original = info.get("music_cover"), info.get("music_original")
    if mcover is None and info.get("webpage_url"):
        music, item = _tt_music_page(info["webpage_url"])
        if music:
            track = music.get("title") or track
            artist = music.get("authorName") or artist
            mcover = music.get("coverLarge") or music.get("coverMedium")
            original = bool(music.get("original"))
    default_name = bool(track) and bool(_ORIGINAL.search(track))
    title = (clean_caption(track) if track and not default_name else "") \
        or clean_caption(info.get("description") or info.get("title")) or fallback_title
    if not artist or default_name:
        artist = artist or info.get("uploader") or info.get("creator") or ""
    # Eigener Ton (KI/selbst gesungen): Videobild als Cover – sonst das Song-Cover von TikTok
    if original or default_name:
        cover = info.get("thumbnail") or info.get("first_image") or mcover
    else:
        cover = mcover or info.get("thumbnail") or info.get("first_image")
    weak = not (track and not default_name)   # kein eigener Soundname → Text auf dem Bild ist besser
    return {k: v for k, v in {"title": title, "artist": clean_caption(artist) or artist,
                              "album": info.get("album"), "cover": cover, "weak": weak}.items() if v}


# ---------------------------------------------------------- Tags ---

def fetch(url):
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.read(), r.headers.get_content_type()
    except Exception:  # noqa: BLE001
        return None, None


def _cover_bytes(src):
    if not src:
        return None, None
    if str(src).startswith("/") and Path(src).is_file():
        data = Path(src).read_bytes()
        return data, "image/png" if str(src).lower().endswith(".png") else "image/jpeg"
    return fetch(src)


def write_tags(path: Path, meta: dict):
    cover, mime = _cover_bytes(meta.get("cover"))
    if path.suffix.lower() == ".mp3":
        from mutagen.id3 import APIC, ID3, ID3NoHeaderError, TALB, TCON, TDRC, TIT2, TPE1
        try:
            tags = ID3(path)
        except ID3NoHeaderError:
            tags = ID3()
        tags.setall("TIT2", [TIT2(encoding=3, text=meta.get("title", ""))])
        if meta.get("artist"):
            tags.setall("TPE1", [TPE1(encoding=3, text=meta["artist"])])
        if meta.get("album"):
            tags.setall("TALB", [TALB(encoding=3, text=meta["album"])])
        if meta.get("year"):
            tags.setall("TDRC", [TDRC(encoding=3, text=str(meta["year"]))])
        if meta.get("genre"):
            tags.setall("TCON", [TCON(encoding=3, text=meta["genre"])])
        if cover:
            tags.delall("APIC")
            tags.add(APIC(encoding=3, mime=mime or "image/jpeg", type=3, desc="Cover", data=cover))
        tags.save(path, v2_version=3)
    elif path.suffix.lower() == ".m4a":
        from mutagen.mp4 import MP4, MP4Cover
        f = MP4(path)
        f["\xa9nam"] = meta.get("title", "")
        if meta.get("artist"):
            f["\xa9ART"] = meta["artist"]
        if meta.get("album"):
            f["\xa9alb"] = meta["album"]
        if meta.get("year"):
            f["\xa9day"] = str(meta["year"])
        if meta.get("genre"):
            f["\xa9gen"] = meta["genre"]
        if cover:
            fmt = MP4Cover.FORMAT_PNG if mime == "image/png" else MP4Cover.FORMAT_JPEG
            f["covr"] = [MP4Cover(cover, imageformat=fmt)]
        f.save()


# ---------------------------------------------------------- Ablegen ---

def unique(path: Path) -> Path:
    if not path.exists():
        return path
    i = 2
    while True:
        p = path.with_name(f"{path.stem} ({i}){path.suffix}")
        if not p.exists():
            return p
        i += 1


def _fallback_picture(job: dict, info: dict, video: Path | None):
    """Cover für nicht erkannte Songs: aus dem Video (sauber, ohne Wasserzeichen) oder dem Vorschaubild."""
    COVERS_DIR.mkdir(exist_ok=True)
    dest = COVERS_DIR / f"{job['id']}.jpg"
    try:
        if video and Path(video).is_file() and cover_from_video(Path(video), dest):
            return dest
        thumb = (info or {}).get("thumbnail")
        if thumb:
            data, _ = fetch(thumb)
            if data:
                from PIL import Image
                import io
                return save_smart_cover(Image.open(io.BytesIO(data)), dest)
    except Exception:  # noqa: BLE001
        pass
    return None


def process(path: Path, info: dict, fallback_title: str, job: dict, video: Path | None = None):
    """Erkennen → taggen → umbenennen → auf Festplatte kopieren."""
    s = load_settings()
    if path.suffix.lower() not in AUDIO_EXT:
        return path

    meta = {}
    site = ((info or {}).get("extractor_key") or (info or {}).get("extractor") or "").lower()
    if "tiktok" in site and s.get("tiktok_meta", True):
        job["phase"] = "Übernehme Angaben von TikTok"
        tt = tiktok_meta(info, fallback_title)
        if tt.get("title") and tt.get("artist"):
            job.update(source="tiktok", editable=True, recognized=False)
            try:  # Cover lokal ablegen – TikTok-Bildlinks laufen nach ein paar Tagen ab
                data, _m = _cover_bytes(tt.get("cover"))
                if data:  # quadratisch (1:1), klug zugeschnitten, als JPEG
                    from PIL import Image
                    import io
                    loc = save_smart_cover(Image.open(io.BytesIO(data)), COVERS_DIR / f"{job['id']}.jpg")
                    tt["cover"] = job["cover_local"] = str(loc)
                    sugg = suggest_from_lines(_last_lines.pop(str(loc), []))
                    if tt.pop("weak", False) and sugg.get("title"):
                        tt.update(sugg)
                        job["ocr"] = True
            except Exception:  # noqa: BLE001
                pass
            tt.pop("weak", None)
            return _finish(path, tt, fallback_title, job, s)
    src_meta = from_source(info, fallback_title)
    hint = {"title": info.get("track")} if info and info.get("track") and not _ORIGINAL.search(info["track"]) else None
    if s.get("recognize"):
        job["phase"] = "Erkenne Song"
        meta = recognize(path, job, hint)
        job["recognized"] = bool(meta)
    if meta:
        meta.pop("key", None)
        if meta.pop("unsure", False):
            job["editable"] = True
            job["unsure"] = True
        meta = {**src_meta, **meta}
    else:
        # Nicht erkannt: Cover aus dem Video/Vorschaubild nehmen und den Text darauf lesen
        job["phase"] = "Lese Cover und Text"
        meta = dict(src_meta)
        pic = _fallback_picture(job, info, video)
        if pic:
            meta["cover"] = str(pic)
            job["cover_local"] = str(pic)
            sugg = analyze_picture(pic)
            if sugg.get("title"):
                meta.update(sugg)
                job["ocr"] = True
        job["editable"] = True

    return _finish(path, meta, fallback_title, job, s)


def _finish(path: Path, meta: dict, fallback_title: str, job: dict, s: dict):
    """Tags schreiben, umbenennen und auf die Festplatte kopieren."""
    cov = meta.get("cover")
    if isinstance(cov, str) and cov.startswith(str(COVERS_DIR)):
        try:
            job["phase"] = "Gestalte Cover"
            render_cover(Path(cov), meta.get("title") or fallback_title, meta.get("artist"))
        except Exception:  # noqa: BLE001
            pass
    job["phase"] = "Schreibe Tags"
    try:
        write_tags(path, meta)
    except Exception:  # noqa: BLE001
        pass

    artist = clean(meta.get("artist", "Unbekannt"))
    title = clean(meta.get("title", fallback_title))
    nice = path.with_name(f"{artist} - {title}{path.suffix.lower()}")
    if nice != path:
        path = Path(shutil.move(path, nice))
    cover_url = f"/api/cover/{job['id']}" if job.get("cover_local") else meta.get("cover", "")
    job.update(artist=meta.get("artist", ""), song=meta.get("title", ""),
               cover=cover_url, filename=path.name, file=str(path))

    if s.get("auto_save"):
        dest_root = target_dir(s)
        if not dest_root or not Path(s["volume"]).exists():
            job["save_error"] = "Festplatte nicht angeschlossen – nur zum Sichern bereit."
        else:
            job["phase"] = "Speichere auf Festplatte"
            try:
                dest = unique(dest_root / artist / path.name)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, dest)
                job["saved_to"] = str(dest)
            except PermissionError:
                job["save_error"] = "Kein Zugriff auf die Festplatte (macOS-Freigabe fehlt)."
            except OSError as e:
                job["save_error"] = f"Speichern fehlgeschlagen: {e.strerror or e}"
    return path


# ---------------------------------------------------------- Verlauf ---

import threading as _th
import time as _time

_hlock = _th.Lock()
_lib_cache = {"t": 0, "key": None, "val": None}


def load_history():
    try:
        return json.loads(HISTORY_FILE.read_text())
    except Exception:  # noqa: BLE001
        return []


def add_history(job: dict):
    entry = {k: job.get(k) for k in ("id", "url", "format", "title", "uploader", "thumb", "size", "saved_to", "site", "file", "editable", "ocr", "cover_local")}
    entry["ts"] = int(_time.time())
    if entry.get("site") == "Eigene Datei":
        entry["url"] = ""
    with _hlock:
        h = [e for e in load_history() if e.get("id") != entry["id"]]
        h.insert(0, entry)
        HISTORY_FILE.write_text(json.dumps(h[:200], ensure_ascii=False))


def clear_history():
    with _hlock:
        HISTORY_FILE.write_text("[]")


def library_stats():
    """Songs auf der Festplatte zählen + freien Platz – 60 s zwischengespeichert."""
    s = load_settings()
    tgt = target_dir(s)
    if not tgt or not Path(s.get("volume", "")).exists():
        return None
    key = str(tgt)
    if _lib_cache["key"] == key and _time.time() - _lib_cache["t"] < 60:
        return _lib_cache["val"]
    songs = 0
    if tgt.exists():
        for _root, _dirs, files in os.walk(tgt):
            songs += sum(1 for f in files if os.path.splitext(f)[1].lower() in AUDIO_EXT and not f.startswith("._"))
    try:
        free = shutil.disk_usage(s["volume"]).free
    except OSError:
        free = 0
    val = {"songs": songs, "free": free, "name": Path(s["volume"]).name}
    _lib_cache.update(t=_time.time(), key=key, val=val)
    return val


# ---------------------------------------------------------- Alle Songs angleichen ---

OPTIMIZED_FILE = BASE / "optimiert.json"
TARGET_LUFS = -14.0
TOLERANCE = 1.5
opt_state = {"running": False, "stop": False, "total": 0, "done": 0, "changed": 0, "ok": 0,
             "failed": 0, "current": "", "finished": None, "error": ""}


def _load_optimized():
    try:
        return json.loads(OPTIMIZED_FILE.read_text())
    except Exception:  # noqa: BLE001
        return {}


def _measure(path: Path):
    """Integrierte Lautheit (LUFS) und Audio-Bitrate (kbit/s) messen."""
    r = subprocess.run([FFMPEG, "-hide_banner", "-nostats", "-i", str(path), "-map", "0:a:0",
                        "-af", "ebur128=framelog=quiet", "-f", "null", "-"],
                       capture_output=True, text=True, errors="ignore")
    m = re.findall(r"I:\s+(-?\d+(?:\.\d+)?) LUFS", r.stderr)
    b = re.search(r"Audio:.*?(\d+) kb/s", r.stderr)
    return (float(m[-1]) if m else None), (int(b.group(1)) if b else None)


def _normalize_file(path: Path, kbps):
    ext = path.suffix.lower()
    tmp = path.with_name(f".zack-tmp-{path.stem}{ext}")
    if ext == ".mp3":
        br = min(320, max(128, kbps or 320))
        codec = ["-c:a", "libmp3lame", "-b:a", f"{br}k", "-id3v2_version", "3"]
    else:
        br = min(320, max(128, kbps or 256))
        codec = ["-c:a", "aac", "-b:a", f"{br}k"]
    cmd = [FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-i", str(path),
           "-map", "0:a:0", "-map", "0:v?", "-c:v", "copy", "-disposition:v", "attached_pic",
           "-map_metadata", "0", "-af", f"loudnorm=I={TARGET_LUFS}:TP=-1.5:LRA=11", "-ar", "44100",
           *codec, str(tmp)]
    r = subprocess.run(cmd, capture_output=True, text=True, errors="ignore")
    if r.returncode != 0 or not tmp.exists() or tmp.stat().st_size < 1000:
        tmp.unlink(missing_ok=True)
        raise RuntimeError((r.stderr or "ffmpeg-Fehler").strip()[-200:])
    os.replace(tmp, path)   # erst wenn die neue Datei fertig ist, wird das Original ersetzt


def _optimize_worker():
    st = opt_state
    s = load_settings()
    root = target_dir(s)
    try:
        if not root or not Path(s.get("volume", "")).exists() or not root.exists():
            raise RuntimeError("Keine Festplatte ausgewählt oder nicht angeschlossen.")
        files = sorted(p for p in root.rglob("*")
                       if p.is_file() and p.suffix.lower() in AUDIO_EXT and not p.name.startswith((".", "._")))
        done_map = _load_optimized()
        st.update(total=len(files))
        for p in files:
            if st["stop"]:
                break
            st["current"] = p.name
            key = str(p)
            try:
                if done_map.get(key) == p.stat().st_mtime:
                    st["ok"] += 1
                else:
                    lufs, kbps = _measure(p)
                    if lufs is None:
                        raise RuntimeError("Lautheit nicht messbar")
                    if abs(lufs - TARGET_LUFS) > TOLERANCE:
                        _normalize_file(p, kbps)
                        st["changed"] += 1
                    else:
                        st["ok"] += 1
                    done_map[key] = p.stat().st_mtime
            except Exception:  # noqa: BLE001
                st["failed"] += 1
            st["done"] += 1
            if st["done"] % 10 == 0:
                OPTIMIZED_FILE.write_text(json.dumps(done_map))
        OPTIMIZED_FILE.write_text(json.dumps(done_map))
    except Exception as e:  # noqa: BLE001
        st["error"] = str(e)
    finally:
        st.update(running=False, current="", finished=int(_time.time()))
        _lib_cache["t"] = 0


def start_optimize():
    if opt_state["running"]:
        return False
    opt_state.update(running=True, stop=False, total=0, done=0, changed=0, ok=0, failed=0,
                     current="", finished=None, error="")
    _th.Thread(target=_optimize_worker, daemon=True).start()
    return True


# ---------------------------------------------------------- Cover + Text aus dem Videobild ---

COVERS_DIR = BASE / "covers"
JUNK = re.compile(r"tik\s*tok|@\w|user\d{3,}|parental|advisory|explicit|content|ai[- ]?generated|capcut|"
                  r"subscribe|подпиш|понрав|лайк|like|follow|official\s+video|lyrics?$|^\W*$|"
                  r"трек\?|ставь|сохрани|коммент|ссылк|link in bio|max\.?$|^мах\.?$", re.I)
# Zusätze wie „в новом звучании“ / „new version“ – gehören nicht in den Titel
VERSION_PHRASE = re.compile(r"в\s+новом\s+звучании|нов(ая|ой)\s+верси|new\s+version|sped\s*up|slowed|"
                            r"speed\s*up|reverb|nightcore|cover\s+version|ai\s+cover|ии\s+кавер", re.I)
REMIX = re.compile(r"^(?:.*?\b)?(remix|ремикс|rmx|edit|mix|bootleg)\b\s*(?:[:.\-–]|by\b|от\b)?\s*(.+)$|^(.+?)\s+(remix|ремикс|rmx|edit)\b", re.I)


def tiktok_outro_start(video: Path):
    """Startzeit des TikTok-Abspanns (dunkelblauer Hintergrund mit Logo, ca. 3–5 s am Ende) – sonst None."""
    import numpy as np
    dur = duration(video)
    if dur < 8:
        return None
    win = min(10.0, dur - 3)
    start = dur - win
    r = subprocess.run([FFMPEG, "-v", "error", "-ss", f"{start:.2f}", "-i", str(video), "-vf", "fps=10,scale=48:48",
                        "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True)
    if r.returncode != 0 or not r.stdout:
        return None
    fr = np.frombuffer(r.stdout, np.uint8)
    fr = fr[: len(fr) // (48 * 48 * 3) * 48 * 48 * 3].reshape(-1, 48, 48, 3).astype(np.int16)
    if len(fr) < 20:
        return None
    dark = (fr.max(axis=3) < 45).mean(axis=(1, 2))
    col = fr.reshape(len(fr), -1, 3).mean(axis=1)
    flag = (dark >= 0.7) & (col[:, 2] - col[:, 0] >= 6) & (fr.mean(axis=(1, 2, 3)) < 45)
    if flag[-3:].sum() < 2:
        return None
    i = len(flag) - 1
    gap = 0
    while i > 0:
        if flag[i - 1]:
            gap = 0
        else:
            gap += 1
            if gap > 1:
                break
        i -= 1
    i += gap
    if i <= 0:
        return None                                   # alles dunkel – kein eindeutiger Abspann
    cut = start + i / 10
    return cut if 1.5 <= dur - cut <= 6.5 else None


def _frames(video: Path, n=12):
    """Bilder aus dem Video: einige aus den ersten Sekunden (dort sitzt das TikTok-Logo noch woanders)
    und der Rest gleichmäßig über das ganze Video verteilt."""
    from PIL import Image
    dur = duration(video) or 1.0
    try:
        dur = tiktok_outro_start(video) or dur          # Abspann nicht als Cover verwenden
    except Exception:  # noqa: BLE001
        pass
    early = [t for t in (0.3, 1.5, 3.0, 4.5, 6.0) if t < dur * 0.5]
    times = early + [dur * (i + 0.5) / n for i in range(n)]
    out = []
    with tempfile.TemporaryDirectory() as tmp:
        for i, t in enumerate(times):
            f = Path(tmp) / f"f{i}.png"
            subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{t:.2f}", "-i", str(video),
                            "-frames:v", "1", str(f)])
            if f.exists():
                out.append(Image.open(f).convert("RGB").copy())
    return out


def _clean_still(frames):
    """Standbild-Video: wandernde Wasserzeichen entfernen. Wo sich die Bilder unterscheiden,
    wird je Bildblock das Bild mit der wenigsten weißen Logo-Schrift genommen."""
    import numpy as np
    size = frames[0].size
    arr = np.stack([np.asarray(f.resize(size)) for f in frames]).astype(np.int16)
    med = np.median(arr, axis=0)
    dev = np.abs(arr - med).mean(axis=3)                  # Abweichung je Bild und Pixel
    if float(np.median(dev)) > 6 or float(np.mean(dev > 25)) > 0.25:
        return None                                       # bewegtes Video – kein Standbild
    out = med.copy()
    spread = (arr.max(axis=0) - arr.min(axis=0)).mean(axis=2) > 40   # dort wandert etwas
    white = arr.min(axis=3) > 225                          # fast weiße Pixel je Bild
    H, W = spread.shape
    bs = 24
    for y in range(0, H, bs):
        for x in range(0, W, bs):
            if spread[y:y + bs, x:x + bs].mean() < 0.01:
                continue
            counts = white[:, y:y + bs, x:x + bs].reshape(len(arr), -1).sum(axis=1)
            best = counts.min()
            pick = [i for i in range(len(arr)) if counts[i] <= best + 2]
            out[y:y + bs, x:x + bs] = np.median(arr[pick, y:y + bs, x:x + bs], axis=0)
    return out.astype("uint8")


def cover_from_video(video: Path, dest: Path):
    """Sauberes Cover aus dem Video: Text auf dem ganzen Bild lesen, dann klug quadratisch zuschneiden.
    Die erkannten Textzeilen landen in _last_lines[dest] für den Titel-Vorschlag."""
    from PIL import Image
    frames = _frames(video)
    if not frames:
        return None
    still = _clean_still(frames) if len(frames) >= 4 else None
    img = Image.fromarray(still) if still is not None else frames[len(frames) // 2]
    return save_smart_cover(img, dest)


_last_lines = {}


def save_smart_cover(img, dest: Path):
    """Bild (PIL) lesen + klug quadratisch zuschneiden + als JPEG speichern."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    full = dest.with_name(dest.stem + ".src.jpg")      # Original (9:16) für den Cover-Macher
    img.convert("RGB").save(full, "JPEG", quality=95)
    try:
        lines = ocr_lines(full)
    except Exception:  # noqa: BLE001
        lines = []
    _last_lines[str(dest)] = lines
    try:
        dest.with_name(dest.stem + ".lines.json").write_text(json.dumps(lines, ensure_ascii=False))
    except Exception:  # noqa: BLE001
        pass
    sq = smart_square(img.convert("RGB"), lines)
    if sq.width > 1000:
        sq = sq.resize((1000, 1000))
    sq.save(dest, "JPEG", quality=92)
    return dest


def _ocr_vision(img: Path):
    import Vision                                     # pyobjc – nur auf dem Mac
    from Foundation import NSURL
    req = Vision.VNRecognizeTextRequest.alloc().init()
    req.setRecognitionLevel_(Vision.VNRequestTextRecognitionLevelAccurate)
    req.setRecognitionLanguages_(["ru-RU", "uk-UA", "de-DE", "en-US"])
    req.setUsesLanguageCorrection_(True)
    handler = Vision.VNImageRequestHandler.alloc().initWithURL_options_(NSURL.fileURLWithPath_(str(img)), None)
    handler.performRequests_error_([req], None)
    lines = []
    for obs in req.results() or []:
        cand = obs.topCandidates_(1)
        if not cand:
            continue
        bb = obs.boundingBox()                         # normiert, Ursprung unten links
        lines.append({"text": str(cand[0].string()).strip(), "conf": float(cand[0].confidence()),
                      "h": float(bb.size.height), "y": 1 - float(bb.origin.y + bb.size.height),
                      "x": float(bb.origin.x), "w": float(bb.size.width)})
    return lines


def _ocr_tesseract(img: Path):
    """Notlösung (z. B. Linux/Test): tesseract, falls installiert."""
    from PIL import Image
    if not shutil.which("tesseract"):
        return []
    W, H = Image.open(img).size
    r = subprocess.run(["tesseract", str(img), "-", "-l", "rus+eng+deu", "--psm", "11", "tsv"],
                       capture_output=True, text=True, errors="ignore")
    words = {}
    for row in r.stdout.splitlines()[1:]:
        c = row.split("\t")
        if len(c) < 12 or not c[11].strip() or float(c[10]) < 40:
            continue
        key = (c[2], c[3], c[4])
        x, y, w, h = map(int, c[6:10])
        words.setdefault(key, []).append((x, y, w, h, c[11]))
    lines = []
    for ws in words.values():
        x0 = min(a[0] for a in ws); y0 = min(a[1] for a in ws)
        x1 = max(a[0] + a[2] for a in ws); y1 = max(a[1] + a[3] for a in ws)
        lines.append({"text": " ".join(a[4] for a in ws), "conf": 1.0, "h": (y1 - y0) / H, "y": y0 / H,
                      "x": x0 / W, "w": (x1 - x0) / W})
    return lines


def ocr_lines(img: Path):
    try:
        return _ocr_vision(img)
    except Exception:  # noqa: BLE001
        return _ocr_tesseract(img)


def _nice(t: str) -> str:
    t = re.sub(r"\s+", " ", t).strip(" .·-–—|•\"'")
    letters = [c for c in t if c.isalpha()]
    if letters and sum(c.isupper() for c in letters) / len(letters) > 0.8 and len(letters) > 3:
        t = t[:1].upper() + t[1:].lower()          # „КАЗАХСТАН“ → „Казахстан“
    return t


def _remixer(text):
    m = REMIX.match(text.strip())
    if not m:
        return None
    who = (m.group(2) or m.group(3) or "").strip(" .·-–—|:")
    who = re.sub(r"^(by|от)\s+", "", who, flags=re.I)
    return _nice(who) if 2 <= len(who) <= 40 else None


def important_lines(lines):
    return [l for l in lines if len(re.sub(r"\W", "", l["text"])) >= 2 and not JUNK.search(l["text"])
            and l.get("conf", 1) >= 0.3]


def suggest_from_lines(lines):
    """Größte Schrift = Titel (Wörter in derselben Höhe werden zusammengefügt).
    „Remix DJ X“ → Interpret DJ X, Titel „… (DJ X Remix)“. Sonst: größter Name darunter = Interpret."""
    good = important_lines(lines)
    if not good:
        return {}
    plain = [l for l in good if not VERSION_PHRASE.search(l["text"]) and not _remixer(l["text"])]
    remix = next((r for r in (_remixer(l["text"]) for l in sorted(good, key=lambda l: -l["h"])) if r), None)
    if not plain:
        return {"artist": remix} if remix else {}
    plain.sort(key=lambda l: -l["h"])
    big = plain[0]
    # Titel: alle Zeilen in ähnlicher Schriftgröße, die direkt beieinander stehen (z. B. „Седая“ + „ночь“)
    def overlap(l):  # wie viel der Zeile liegt in der Höhe des großen Titels
        o = min(l["y"] + l["h"], big["y"] + big["h"]) - max(l["y"], big["y"])
        return o / max(min(l["h"], big["h"]), 1e-6)
    group = [l for l in plain if l is big or (l["h"] >= big["h"] * 0.35 and overlap(l) >= 0.5)
             or (l["h"] >= big["h"] * 0.55 and abs((l["y"] + l["h"] / 2) - (big["y"] + big["h"] / 2)) < big["h"] * 1.6)]
    group.sort(key=lambda l: (round((l["y"] + l["h"] / 2) / max(big["h"], 0.01)), l["x"]))
    title = " ".join(_nice(l["text"]) for l in group)
    title = title[:1].upper() + title[1:] if title else title
    used = {id(l) for l in group}
    # Unterzeile direkt unter dem Titel (z. B. „моя родина“ unter „КАЗАХСТАН“)
    bottom = max(l["y"] + l["h"] for l in group)
    below = [l for l in plain if id(l) not in used and 0 <= l["y"] - bottom < big["h"] * 0.9
             and l["h"] >= big["h"] * 0.35 and l["x"] < big["x"] + big["w"] and l["x"] + l["w"] > big["x"]]
    if below:
        sub = min(below, key=lambda l: l["y"])
        title = f"{title} {_nice(sub['text']).lower() if sub['text'].islower() else _nice(sub['text'])}"
        used.add(id(sub))
    artist = remix
    if remix:
        if not re.search(r"remix|ремикс", title, re.I):
            title = f"{title} ({remix} Remix)"
    else:
        rest = [l for l in plain if id(l) not in used and l["h"] >= big["h"] * 0.25
                and len(l["text"].split()) <= 4]
        low = [l for l in rest if l["y"] > big["y"]] or rest
        artist = _nice(max(low, key=lambda l: l["h"])["text"]) if low else ""
    return {k: v for k, v in {"title": title[:100], "artist": (artist or "")[:80]}.items() if v}


def smart_square(img, lines):
    """Quadratischer Ausschnitt aus einem Hochformat-Bild: so, dass Titel/Interpret drin sind und
    darüber möglichst viel vom Bild (Gesicht) – statt stumpf die Mitte."""
    w, h = img.size
    if abs(w - h) / max(w, h) <= 0.12:
        return img
    if w > h:
        x = (w - h) // 2
        return img.crop((x, 0, x + h, h))
    S = w
    key = [l for l in important_lines(lines or []) if l["h"] * h >= h * 0.015]
    if key:
        top_t = min(l["y"] for l in key) * h
        bot_t = max(l["y"] + l["h"] for l in key) * h
        if bot_t - top_t <= S * 0.95:
            top = bot_t + 0.03 * h - S             # Text unten im Quadrat, darüber das Bild
            top = min(top, top_t - 0.02 * h)
        else:                                        # zu viel Text: auf die größte Zeile zentrieren
            big = max(key, key=lambda l: l["h"])
            top = (big["y"] + big["h"] / 2) * h - S / 2
    else:
        top = (h - S) * 0.4
    top = int(max(0, min(h - S, top)))
    return img.crop((0, top, S, top + S))


def analyze_picture(img: Path) -> dict:
    try:
        lines = _last_lines.pop(str(img), None)
        return suggest_from_lines(lines if lines is not None else ocr_lines(img))
    except Exception:  # noqa: BLE001
        return {}



# ---------------------------------------------------------- Titel/Interpret von Hand ändern ---

def _move_unique(src: Path, dest: Path) -> Path:
    dest = unique(dest) if dest != src else dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest != src:
        shutil.move(str(src), str(dest))
    return dest


def retag(entry: dict, title: str, artist: str, new_cover: bool = False) -> dict:
    """Tags neu schreiben, Datei umbenennen und auf der Festplatte in den richtigen Interpreten-Ordner legen."""
    title, artist = title.strip()[:100], artist.strip()[:80]
    meta = {"title": title, "artist": artist}
    extra = {}
    newc = COVERS_DIR / f"{Path(entry.get('id', '')).name}.new.jpg"
    if new_cover and newc.is_file():
        final = COVERS_DIR / f"{Path(entry['id']).name}.jpg"
        os.replace(newc, final)
        entry["cover_local"] = str(final)
        extra = {"cover_local": str(final), "thumb": f"/api/cover/{entry['id']}?v={int(_time.time())}"}
    if entry.get("cover_local") and Path(entry["cover_local"]).is_file():
        meta["cover"] = entry["cover_local"]
        if not (new_cover and extra):
            try:
                if render_cover(Path(entry["cover_local"]), title, artist):
                    extra = {"thumb": f"/api/cover/{entry['id']}?v={int(_time.time())}"}
            except Exception:  # noqa: BLE001
                pass
    name = f"{clean(artist or 'Unbekannt')} - {clean(title)}"
    changes = {"title": title, "uploader": artist, "song": title, "artist": artist, **extra}
    root = target_dir()
    for key in ("file", "saved_to"):
        p = Path(entry[key]) if entry.get(key) else None
        if not p or not p.is_file():
            continue
        write_tags(p, meta)
        if key == "saved_to" and root and str(p).startswith(str(root)):
            old_dir = p.parent
            newp = _move_unique(p, root / clean(artist or "Unbekannt") / f"{name}{p.suffix}")
            try:
                if old_dir != newp.parent and not any(old_dir.iterdir()):
                    old_dir.rmdir()                       # leeren alten Interpreten-Ordner aufräumen
            except OSError:
                pass
        else:
            newp = _move_unique(p, p.with_name(f"{name}{p.suffix}"))
        changes[key] = str(newp)
        if key == "file":
            changes["filename"] = newp.name
    changes["ocr"] = False
    with _hlock:
        h = load_history()
        for e in h:
            if e.get("id") == entry.get("id"):
                e.update({k: v for k, v in changes.items() if k in ("title", "uploader", "file", "saved_to", "ocr", "thumb", "cover_local")})
        HISTORY_FILE.write_text(json.dumps(h[:200], ensure_ascii=False))
    _lib_cache["t"] = 0
    return changes


# ---------------------------------------------------------- TikTok-Abspann erkennen ---

def detect_outro(video: Path):
    """Findet den TikTok-Abspann am Ende (einfarbiger Hintergrund mit Logo + Benutzername).
    Gibt die Zeit zurück, ab der abgeschnitten werden soll – oder None."""
    dur = duration(video)
    if dur < 6:
        return None
    start = max(0.0, dur - 10.0)
    fps, S = 10, 64
    r = subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-ss", f"{start:.2f}", "-i", str(video),
                        "-vf", f"fps={fps},scale={S}:{S},format=gray", "-f", "rawvideo", "-"],
                       capture_output=True)
    data = r.stdout
    n = len(data) // (S * S)
    if n < 10:
        return None
    import numpy as np
    frames = np.frombuffer(data[: n * S * S], dtype=np.uint8).reshape(n, S * S).astype(np.int16)

    def card(f):
        med = np.median(f)
        return float(np.mean(np.abs(f - med) < 18)) > 0.78   # fast alles eine Farbe → Abspann

    flags = [card(f) for f in frames]
    if not flags[-1]:
        return None
    i = n - 1
    while i > 0 and flags[i - 1]:
        i -= 1
    length = (n - i) / fps
    if not (1.0 <= length <= 8.0) or i == 0:
        return None                                    # zu kurz/zu lang oder das ganze Video ist einfarbig
    if card(frames[max(0, i - 5)]):
        return None
    return round(start + i / fps, 2)


# ---------------------------------------------------------- Eigenes Cover hochladen ---

def save_cover_upload(job_id: str, data: bytes) -> Path:
    """Bild annehmen, mittig quadratisch zuschneiden, auf max. 1000×1000 verkleinern.
    Wird erst beim Speichern übernommen (bis dahin <id>.new.jpg)."""
    from PIL import Image, ImageOps
    import io
    try:
        import pillow_heif                         # iPhone-Fotos im HEIC-Format
        pillow_heif.register_heif_opener()
    except Exception:  # noqa: BLE001
        pass
    img = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
    w, h = img.size
    s_ = min(w, h)
    img = img.crop(((w - s_) // 2, (h - s_) // 2, (w - s_) // 2 + s_, (h - s_) // 2 + s_))
    if s_ > 1000:
        img = img.resize((1000, 1000), Image.LANCZOS)
    COVERS_DIR.mkdir(exist_ok=True)
    dest = COVERS_DIR / f"{Path(job_id).name}.new.jpg"
    img.save(dest, "JPEG", quality=92)
    return dest


# ---------------------------------------------------------- Song löschen (in den Papierkorb) ---

def _to_trash(p: Path):
    try:
        from send2trash import send2trash        # macOS: echter Papierkorb, wiederherstellbar
        send2trash(str(p))
    except Exception:  # noqa: BLE001
        p.unlink(missing_ok=True)


def delete_song(entry: dict) -> int:
    """Datei(en) in den Papierkorb, Eintrag aus dem Verlauf entfernen. Gibt Anzahl gelöschter Dateien zurück."""
    n = 0
    root = target_dir()
    for key in ("file", "saved_to"):
        p = Path(entry[key]) if entry.get(key) else None
        if p and p.is_file():
            parent = p.parent
            _to_trash(p)
            n += 1
            try:                                   # leeren Interpreten-Ordner auf der Festplatte aufräumen
                if key == "saved_to" and root and parent != root and str(parent).startswith(str(root)) \
                        and not any(x for x in parent.iterdir() if not x.name.startswith(".")):
                    for x in parent.iterdir():
                        x.unlink(missing_ok=True)
                    parent.rmdir()
            except OSError:
                pass
    _cid = Path(entry.get('id', '')).name
    for c in (COVERS_DIR / f"{_cid}.jpg", COVERS_DIR / f"{_cid}.new.jpg", COVERS_DIR / f"{_cid}.src.jpg",
              COVERS_DIR / f"{_cid}.lines.json"):
        c.unlink(missing_ok=True)
    with _hlock:
        h = [e for e in load_history() if e.get("id") != entry.get("id")]
        HISTORY_FILE.write_text(json.dumps(h, ensure_ascii=False))
    _lib_cache["t"] = 0
    return n


# ------------------------------------------- TikTok-Foto-Slideshows ---
# yt-dlp kennt keine /photo/-Adressen: erst als /video/ versuchen, sonst den Song
# direkt aus den Seitendaten holen.
import http.cookiejar as _cj
import subprocess as _sp
from types import SimpleNamespace as _NS
from urllib.parse import urlparse as _urlparse
import requests as _rq



_tt_UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 "
      "(KHTML, like Gecko) Version/18.0 Safari/605.1.15")
_tt_SHORT_HOSTS = {"vm.tiktok.com", "vt.tiktok.com"}


def _tt_session(cookie_file=None):
    s = _rq.Session()
    s.headers.update({"User-Agent": _tt_UA, "Accept-Language": "de-DE,de;q=0.9,en;q=0.8",
                      "Referer": "https://www.tiktok.com/"})
    if cookie_file and Path(cookie_file).exists():
        try:
            jar = _cj.MozillaCookieJar(str(cookie_file))
            jar.load(ignore_discard=True, ignore_expires=True)
            s.cookies.update(jar)
        except Exception:  # noqa: BLE001
            pass
    return s


def _tt_is_tiktok(url):
    host = (_urlparse(url).hostname or "").lower()
    return host == "tiktok.com" or host.endswith(".tiktok.com")


def _tt_resolve(url, cookie_file=None):
    """Kurzlink auflösen. Gibt (url, ist_foto) zurück; Foto-Adressen werden zu /video/."""
    if not _tt_is_tiktok(url):
        return url, False
    host = (_urlparse(url).hostname or "").lower()
    final = url
    if host in _tt_SHORT_HOSTS or _urlparse(url).path.startswith("/t/"):
        try:
            r = _tt_session(cookie_file).get(url, allow_redirects=True, timeout=15, stream=True)
            final = r.url
            r.close()
        except Exception:  # noqa: BLE001
            return url, False
    m = re.search(r"tiktok\.com/@([^/?#]*)/photo/(\d+)", final)
    if m:
        return f"https://www.tiktok.com/@{m.group(1)}/video/{m.group(2)}", True
    return final, False


def _tt_item(html):
    m = re.search(r'<script[^>]+id="__UNIVERSAL_DATA_FOR_REHYDRATION__"[^>]*>(.*?)</script>', html, re.S)
    if not m:
        raise RuntimeError("TikTok hat keine Daten geliefert – später nochmal versuchen.")
    data = json.loads(m.group(1))
    scope = data.get("__DEFAULT_SCOPE__", {})
    detail = scope.get("webapp.video-detail") or scope.get("webapp.reflow.video.detail") or {}
    item = (detail.get("itemInfo") or {}).get("itemStruct")
    if not item:
        code = detail.get("statusCode")
        if code in (10204, 10216):
            raise RuntimeError("Das Video ist privat oder nicht mehr verfügbar.")
        raise RuntimeError("Die Slideshow wurde nicht gefunden.")
    return item


def _tt_fetch_slideshow(url, out_dir: Path, cookie_file=None):
    """Lädt Song (und Bilder) einer Slideshow. Gibt (audio_pfad, bilder, info) zurück."""
    s = _tt_session(cookie_file)
    page = s.get(url.replace("/video/", "/photo/"), timeout=20)
    page.raise_for_status()
    item = _tt_item(page.text)
    music = item.get("music") or {}
    play = music.get("playUrl")
    if not play:
        raise RuntimeError("Diese Slideshow hat keinen Song.")
    audio = out_dir / "slideshow_ton"
    r = s.get(play, timeout=60)
    r.raise_for_status()
    audio.write_bytes(r.content)

    images = []
    for i, img in enumerate((item.get("imagePost") or {}).get("images") or []):
        urls = ((img.get("imageURL") or {}).get("urlList")) or []
        for u in urls:
            try:
                ir = s.get(u, timeout=30)
                ir.raise_for_status()
                p = out_dir / f"bild_{i:02d}.jpg"
                p.write_bytes(ir.content)
                images.append(p)
                break
            except Exception:  # noqa: BLE001
                continue

    author = item.get("author") or {}
    cover = music.get("coverLarge") or music.get("coverMedium") or ""
    info = {
        "id": item.get("id"),
        "title": item.get("desc") or music.get("title") or "TikTok-Slideshow",
        "track": music.get("title") or None,
        "artist": music.get("authorName") or None,
        "album": music.get("album") or None,
        "uploader": author.get("nickname") or author.get("uniqueId"),
        "thumbnail": cover,
        "music_cover": cover,
        "music_original": bool(music.get("original")),
        "first_image": next((((im.get("imageURL") or {}).get("urlList") or [None])[0]
                             for im in (item.get("imagePost") or {}).get("images") or []), None),
        "extractor_key": "TikTok",
    }
    return audio, images, info


def _tt_make_video(ffmpeg, images, audio: Path, out: Path):
    """Bilder + Song als iPhone-taugliches MP4 (1080×1920)."""
    dur = 0.0
    try:
        p = _sp.run([ffmpeg, "-i", str(audio)], capture_output=True, text=True)
        m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", p.stderr)
        if m:
            dur = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    except Exception:  # noqa: BLE001
        pass
    per = max(2.0, (dur or 3.0 * len(images)) / len(images))
    lst = out.parent / "bilder.txt"
    lst.write_text("".join(f"file '{p.name}'\nduration {per:.2f}\n" for p in images)
                   + f"file '{images[-1].name}'\n")
    vf = ("scale=1080:1920:force_original_aspect_ratio=decrease,"
          "pad=1080:1920:(ow-iw)/2:(oh-ih)/2:color=black,format=yuv420p,fps=30")
    _sp.run([ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-i", str(audio),
                    "-vf", vf, "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
                    "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", str(out)],
                   check=True, capture_output=True, cwd=str(out.parent))
    return out


tiktok_photo = _NS(resolve=_tt_resolve, fetch_slideshow=_tt_fetch_slideshow, make_video=_tt_make_video)


# ----------------------------------------------------- Cover-Macher ---
FONT_DIR = Path(__file__).resolve().parent / "static" / "fonts"


def _font(weight, size):
    from PIL import ImageFont
    for f in ([FONT_DIR / f"Montserrat_{weight}.ttf"] +
              [Path(p) for p in ("/System/Library/Fonts/Supplemental/Arial Bold.ttf",
                                 "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")]):
        if f.exists():
            return ImageFont.truetype(str(f), size)
    return ImageFont.load_default()


def has_big_text(lines):
    """Steht auf dem Bild schon ein richtiger Titel (große Schrift)? Dann lieber zuschneiden."""
    return any(l["h"] >= 0.035 for l in important_lines(lines or []))


def _accent(img):
    """Kräftigste Farbe im Bild – für den kleinen Farbstrich unter dem Titel."""
    import colorsys
    small = img.convert("RGB").resize((48, 48))
    best, score = (255, 64, 129), 0
    for r, g, b in small.getdata():
        h_, s_, v_ = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
        sc = s_ * v_ * (0.4 + v_)
        if sc > score and v_ > 0.35:
            best, score = (r, g, b), sc
    h_, s_, v_ = colorsys.rgb_to_hsv(*(c / 255 for c in best))
    return tuple(int(c * 255) for c in colorsys.hsv_to_rgb(h_, max(s_, 0.55), max(v_, 0.85)))


def _wrap(draw, text, font, width, max_lines, split=True):
    words, lines_, cur = [], [], ""
    for w in text.split():                       # überlange Einzelwörter teilen
        while split and draw.textlength(w, font=font) > width and len(w) > 4:
            k = len(w)
            while k > 3 and draw.textlength(w[:k] + "-", font=font) > width:
                k -= 1
            words.append(w[:k] + "-")
            w = w[k:]
        words.append(w)
    for w in words:
        t = (cur + " " + w).strip()
        if draw.textlength(t, font=font) <= width or not cur:
            cur = t
        else:
            lines_.append(cur)
            cur = w
    if cur:
        lines_.append(cur)
    if len(lines_) > max_lines:
        lines_ = lines_[:max_lines]
        while lines_[-1] and draw.textlength(lines_[-1] + "…", font=font) > width:
            lines_[-1] = lines_[-1][:-1]
        lines_[-1] = lines_[-1].rstrip() + "…"
    return lines_


def design_cover(img, title, artist, size=1000):
    """Quadratisches Cover aus einem 9:16-Foto: unscharfer Hintergrund, Foto als Karte links,
    Titel und Interpret rechts."""
    from PIL import Image, ImageDraw, ImageFilter, ImageOps
    img = img.convert("RGB")
    S = size
    bg = ImageOps.fit(img, (S, S), Image.LANCZOS).filter(ImageFilter.GaussianBlur(S // 22))
    shade = Image.new("L", (1, 256))
    shade.putdata([int(55 + 105 * (i / 255)) for i in range(256)])  # oben heller, unten dunkler
    bg = Image.composite(Image.new("RGB", (S, S), (0, 0, 0)), bg, shade.resize((S, S)))

    # Foto-Karte
    ch = int(S * 0.84)
    cw = int(ch * img.width / img.height)
    cw = min(cw, int(S * 0.5))
    card = ImageOps.fit(img, (cw, ch), Image.LANCZOS, centering=(0.5, 0.4))
    r = int(S * 0.035)
    mask = Image.new("L", (cw, ch), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, cw - 1, ch - 1), r, fill=255)
    x0, y0 = int(S * 0.07), (S - ch) // 2
    shadow = Image.new("L", (S, S), 0)
    ImageDraw.Draw(shadow).rounded_rectangle((x0 + 6, y0 + 14, x0 + cw + 6, y0 + ch + 14), r, fill=170)
    bg.paste((0, 0, 0), (0, 0), shadow.filter(ImageFilter.GaussianBlur(S // 40)))
    bg.paste(card, (x0, y0), mask)
    ImageDraw.Draw(bg).rounded_rectangle((x0, y0, x0 + cw - 1, y0 + ch - 1), r,
                                         outline=(255, 255, 255, 90), width=max(2, S // 400))

    # Text rechts
    d = ImageDraw.Draw(bg)
    tx = x0 + cw + int(S * 0.06)
    tw = S - tx - int(S * 0.06)
    title = (title or "").strip() or "Ohne Titel"
    for fs in range(int(S * 0.085), int(S * 0.036), -2):
        tf = _font("800ExtraBold", fs)
        last = fs <= int(S * 0.04)
        tl = _wrap(d, title, tf, tw, 5, split=last)
        fits = all(d.textlength(x, font=tf) <= tw for x in tl)
        if (fits and not tl[-1].endswith("…")) or last:
            break
    af = _font("600SemiBold", max(int(fs * 0.55), int(S * 0.03)))
    al = _wrap(d, (artist or "").strip(), af, tw, 2) if artist else []
    lh, alh, gap = int(fs * 1.12), int(af.size * 1.25), int(S * 0.035)
    total = len(tl) * lh + (gap + int(S * 0.008) + gap + len(al) * alh if al else 0)
    y = (S - total) // 2
    for line in tl:
        d.text((tx, y), line, font=tf, fill=(255, 255, 255))
        y += lh
    if al:
        y += gap
        d.rounded_rectangle((tx, y, tx + int(S * 0.09), y + int(S * 0.008)), int(S * 0.004), fill=_accent(img))
        y += int(S * 0.008) + gap
        for line in al:
            d.text((tx, y), line, font=af, fill=(235, 235, 240))
            y += alh
    return bg


def render_cover(dest: Path, title, artist, style=None):
    """Cover neu bauen: „auto“ = Bild mit eigenem Titel klug zuschneiden, Foto ohne Schrift gestalten."""
    from PIL import Image
    src = dest.with_name(dest.stem + ".src.jpg")
    if not src.is_file():
        return False
    style = style or load_settings().get("cover_style", "auto")
    try:
        lines = json.loads(dest.with_name(dest.stem + ".lines.json").read_text())
    except Exception:  # noqa: BLE001
        lines = []
    img = Image.open(src).convert("RGB")
    portrait = img.height > img.width * 1.15
    if style == "design" or (style == "auto" and portrait and not has_big_text(lines)):
        out = design_cover(img, title, artist)
    else:
        out = smart_square(img, lines)
        if out.width > 1000:
            out = out.resize((1000, 1000))
    out.save(dest, "JPEG", quality=92)
    return True
