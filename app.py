# © 2026 Dennis Hermann · Alle Rechte vorbehalten.
# Kopieren, Ändern, Weitergeben oder Verkaufen nur mit schriftlicher Erlaubnis. Siehe LICENSE.
"""
Zack – Alles-Downloader
Lädt Videos von TikTok, YouTube, Instagram & über 1000 weiteren Seiten
und wandelt sie auf Wunsch in MP3 / M4A um. Bedienung im Browser (auch iPhone).
"""
import os
import platform
import re
import shutil
import socket
import subprocess
import threading
import time
import uuid
from pathlib import Path

from flask import Flask, jsonify, request, send_file, send_from_directory
from werkzeug.utils import secure_filename
import yt_dlp

import library
import updater

tiktok_photo = library.tiktok_photo

VERSION = "4.6"
CHANGELOG = [
    {"version": "4.6", "date": "31.12.2026", "items": [
        "Neu: Cover-Macher – aus dem 9:16-Foto von TikTok wird automatisch ein quadratisches Cover",
        "Bild mit eigenem Titel: wird passend zugeschnitten (Gesicht und Schrift bleiben drin)",
        "Foto ohne Schrift: gestaltetes Cover mit unscharfem Hintergrund, Foto-Karte, Titel und Interpret",
        "Beim Bearbeiten von Titel/Interpret wird das gestaltete Cover automatisch mit angepasst",
        "In den Einstellungen wählbar: Automatisch, Zuschneiden oder Gestalten",
    ]},
    {"version": "4.5", "date": "31.12.2026", "items": [
        "Automatische Updates kommen jetzt schnell: Zack schaut alle 15 Minuten nach (vorher alle 6 Stunden)",
        "Die Seite auf dem iPhone lädt sich nach einem Update von selbst neu",
    ]},
    {"version": "4.4", "date": "31.12.2026", "items": [
        "Kein Hineinzoomen mehr beim Doppeltippen oder beim Tippen in Eingabefelder auf dem iPhone",
    ]},
    {"version": "4.3", "date": "31.12.2026", "items": [
        "„Wer singt das?“ fragt bei TikTok nicht mehr Shazam, sondern nimmt die TikTok-Angaben und den Text auf dem Cover",
        "Shazam riet dort oft komplett falsche Songs",
    ]},
    {"version": "4.2", "date": "31.12.2026", "items": [
        "Shazam ist jetzt standardmäßig aus – erkannte bei Remixen und KI-Songs oft das falsche Original",
        "Zack liest Titel und Interpret aus dem Videobild: „Remix DJ Rus“ → Interpret DJ Rus, Titel „… (DJ Rus Remix)“",
        "Werbezeilen wie „Понравился трек? Подпишись“ werden ignoriert",
        "Cover wird klug zugeschnitten: Gesicht und Titel bleiben drin statt stumpf die Mitte",
        "Shazam lässt sich in den Einstellungen wieder einschalten, „Wer singt das?“ bleibt",
    ]},
    {"version": "4.1", "date": "31.12.2026", "items": [
        "Neu: „TikTok-Angaben übernehmen“ – Titel, Interpret und Cover kommen direkt von TikTok",
        "Ideal für KI- und selbst gesungene Songs, die Shazam nicht kennt",
        "Eigener Ton: Videobild als Cover · bekannter Song: Song-Cover von TikTok",
        "Cover werden quadratisch und dauerhaft gespeichert",
    ]},
    {"version": "4.0", "date": "31.12.2026", "items": [
        "Neu: Update-Knopf auf der Startseite – erscheint, sobald eine neue Version da ist",
        "Ein Tipp auf „Aktualisieren“ genügt, Zack startet neu und lädt die Seite selbst",
    ]},
    {"version": "3.9", "date": "31.12.2026", "items": [
        "Bessere Song-Erkennung: Zack prüft mehrere Stellen und nimmt nur Treffer, die sich bestätigen",
        "Erkennt jetzt auch „sped up“- und „slowed“-Versionen von TikTok",
        "Kein „Originalton – Nutzername“, keine Hashtags und Emojis mehr in Titel und Interpret",
        "Cover in höherer Auflösung (1000×1000)",
    ]},
    {"version": "3.8", "date": "31.12.2026", "items": [
        "Neu: TikTok-Foto-Slideshows – Zack holt den Song daraus (MP3/M4A)",
        "Bei „Video“ baut Zack aus den Fotos und dem Song ein MP4",
        "„Wer singt das?“ funktioniert jetzt auch bei Slideshows",
    ]},
    {"version": "3.7", "date": "30.12.2026", "items": [
        "Neu: Automatische Updates – Zack holt sich neue Versionen selbst von GitHub",
        "In den Einstellungen: „Automatisch aktualisieren“ und „Nach Updates suchen“",
        "Einstellungen, Cookies, Verlauf und Songs bleiben beim Update erhalten",
    ]},
    {"version": "3.6", "date": "30.12.2026", "items": [
        "Neu: „Song löschen“ im Bearbeiten-Fenster – Datei kommt in den Papierkorb des Mac (wiederherstellbar)",
        "Behoben: Der Player schaute auf dem iPhone manchmal zwischen den Kacheln durch",
    ]},
    {"version": "3.5", "date": "27.12.2026", "items": [
        "Neu: Cover beim Bearbeiten ändern – aufs Bild tippen und ein Foto wählen",
        "Bilder werden automatisch quadratisch zugeschnitten (1:1, max. 1000×1000)",
    ]},
    {"version": "3.4", "date": "25.12.2026", "items": [
        "„Bearbeiten“ gibt es jetzt bei allen Songs – auf den Karten und im Verlauf (Stift-Symbol)",
    ]},
    {"version": "3.3", "date": "24.12.2026", "items": [
        "Neu: Knopf „Kaffee spendieren“ mit „Über mich“ – unten auf der Startseite und in den Einstellungen",
    ]},
    {"version": "3.2", "date": "24.12.2026", "items": [
        "Neu: Der TikTok-Abspann (Logo mit Jingle am Ende) wird bei gespeicherten TikTok-Videos automatisch abgeschnitten",
        "Sanftes Ausblenden statt hartem Schnitt; Schalter in den Einstellungen",
    ]},
    {"version": "3.1", "date": "24.12.2026", "items": [
        "Neu: Nicht erkannte Songs bekommen das Cover aus dem Video – ohne TikTok-Wasserzeichen",
        "Neu: Titel und Interpret werden aus dem Text im Videobild gelesen (auch Russisch)",
        "Neu: „Bearbeiten“ – Titel und Interpret von Hand ändern, Datei wird mit umbenannt",
    ]},
    {"version": "3.0", "date": "23.12.2026", "items": [
        "Neu: „Alle Songs angleichen“ – bringt alle Songs auf der Festplatte auf dieselbe Lautstärke",
        "Songs, die schon passen, bleiben unverändert; Tags und Cover bleiben erhalten",
    ]},
    {"version": "2.9", "date": "23.12.2026", "items": [
        "Neu: Lautstärke angleichen – leise Songs werden auf ein einheitliches Niveau gebracht (ohne Übersteuern)",
        "Schalter dafür in den Einstellungen (standardmäßig an)",
    ]},
    {"version": "2.8", "date": "23.12.2026", "items": [
        "Das Glas-Design ist zurück – mit Pink-Violett-Verlauf wie am Anfang",
        "Neu: Design wählbar in den Einstellungen – Glas oder Terminal",
        "Neue Akzentfarbe „Original“ (Pink → Violett)",
    ]},
    {"version": "2.7", "date": "23.12.2026", "items": [
        "Behoben: „Sichern“ öffnet kein leeres Browserfenster mehr",
        "Klappt das Teilen nicht, zeigt Zack den Grund und bietet „Nochmal teilen“ an",
    ]},
    {"version": "2.6", "date": "23.12.2026", "items": [
        "Neu: Play-Knopf auf dem Cover – Songs direkt in Zack anhören, mit Mini-Player unten",
        "Steuerung auch auf dem Sperrbildschirm",
        "Updates kommen sofort an – das iPhone speichert die Seite nicht mehr zwischen",
    ]},
    {"version": "2.5", "date": "23.12.2026", "items": [
        "Neu: Musik suchen – Interpret oder Titel eintippen, Treffer von YouTube oder SoundCloud direkt laden",
    ]},
    {"version": "2.4", "date": "22.12.2026", "items": [
        "Rechte-Hinweis jetzt auch ganz unten auf der Startseite",
    ]},
    {"version": "2.3", "date": "22.12.2026", "items": [
        "Neu: Verlauf – deine letzten Downloads bleiben sichtbar, mit „Nochmal laden“",
        "Neu: Statusleiste – Songs heute, insgesamt und freier Platz auf der Festplatte",
    ]},
    {"version": "2.2", "date": "22.12.2026", "items": [
        "Rechte-Hinweis: © 2026 Dennis Hermann · Alle Rechte vorbehalten",
    ]},
    {"version": "2.1", "date": "22.12.2026", "items": [
        "Neu: Darstellung wählbar – Automatisch, Hell oder Dunkel",
        "Neu: 15 Akzentfarben wie in Fixora (Signalgelb bis Graphit)",
    ]},
    {"version": "2.0", "date": "21.12.2026", "items": [
        "Neues Design im Fixora-Stil „Terminal“ – hell und dunkel passend zum iPhone",
        "Keine Emojis mehr in der Oberfläche",
    ]},
    {"version": "1.9", "date": "21.12.2026", "items": [
        "Neuer Name: Zack (vorher Grabbit – den Namen gab es schon)",
        "Neues Icon",
        "Einrichtungsskript: Updates mit einem einzigen Befehl",
    ]},
    {"version": "1.8", "date": "21.12.2026", "items": [
        "Neu: „Wer singt das?“ – Song erkennen, bevor du ihn speicherst",
        "Bessere Erkennung: Zack hört an mehreren Stellen rein (gut bei TikToks mit Gerede am Anfang)",
    ]},
    {"version": "1.7", "date": "21.12.2026", "items": [
        "Behoben: „Sichern“ öffnet jetzt zuverlässig das Teilen-Menü statt einer Vorschau ohne Zurück-Knopf",
    ]},
    {"version": "1.6", "date": "21.12.2026", "items": [
        "Neu: Login per Cookie-Datei (cookies.txt) – funktioniert trotz macOS-Datenschutz",
    ]},
    {"version": "1.5", "date": "21.12.2026", "items": [
        "Neu: Login für altersbeschränkte Videos auch aus Firefox – ohne Festplattenvollzugriff",
    ]},
    {"version": "1.4", "date": "20.12.2026", "items": [
        "Neu: „Sichern“ öffnet das Teilen-Menü – kein Hängenbleiben mehr in der Vorschau",
        "Neu: Altersbeschränkte TikToks über deinen Safari-Login laden (Zahnrad oben rechts)",
        "Grabbit holt sich ein aktuelles Python – damit immer die neueste yt-dlp-Version",
        "Verständlichere Fehlermeldungen auf Deutsch",
    ]},
    {"version": "1.3", "date": "20.12.2026", "items": [
        "Neu: Songs werden automatisch erkannt (Interpret, Titel, Album, Jahr, Cover)",
        "Neu: MP3s landen sortiert auf der externen Festplatte – Interpret/Interpret - Titel.mp3",
        "Neu: Einstellungen (Zahnrad oben rechts) – Festplatte, Ordner und Erkennung auswählen",
    ]},
    {"version": "1.2", "date": "20.12.2026", "items": [
        "Neu: Eigene Videos vom iPhone hochladen und in MP3, M4A oder MP4 umwandeln",
        "Neu: Änderungsverlauf in der App (tippe auf die Versionsnummer)",
    ]},
    {"version": "1.1", "date": "20.12.2026", "items": [
        "Neuer Name: Grabbit (vorher Saugnapf)",
        "ffmpeg wird mitgeliefert – kein Homebrew mehr nötig",
        "Läuft auf Apple-Chip (M1) und Intel",
    ]},
    {"version": "1.0", "date": "20.12.2026", "items": [
        "Erste Version: Links von TikTok, YouTube, Instagram & über 1000 Seiten laden",
        "Umwandlung in MP3 (mit Cover und Titel), M4A oder Video",
        "Bedienung per iPhone, als App auf dem Home-Bildschirm",
    ]},
]

BASE = Path(__file__).resolve().parent
DL_DIR = BASE / "downloads"
STATIC = BASE / "static"
DL_DIR.mkdir(exist_ok=True)

PORT = int(os.environ.get("PORT", 8765))
MAX_AGE = 60 * 60  # fertige Dateien nach 1 Stunde löschen
THUMB_EXT = {".jpg", ".jpeg", ".png", ".webp"}


def find_ffmpeg():
    """Systemweites ffmpeg nutzen – sonst das mitgelieferte aus imageio-ffmpeg."""
    if shutil.which("ffmpeg"):
        return None, True
    try:
        import imageio_ffmpeg
        bdir = Path(imageio_ffmpeg.__file__).parent / "binaries"
        found = sorted(f for f in bdir.glob("ffmpeg*") if f.is_file()) if bdir.exists() else []
        exe = found[0] if found else Path(imageio_ffmpeg.get_ffmpeg_exe())
        if os.name != "nt":
            exe.chmod(exe.stat().st_mode | 0o111)
        bin_dir = BASE / "bin"
        bin_dir.mkdir(exist_ok=True)
        link = bin_dir / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg")
        if link.exists() or link.is_symlink():
            link.unlink()
        try:
            link.symlink_to(exe)
        except OSError:
            shutil.copy2(exe, link)
        return str(bin_dir), True
    except Exception:  # noqa: BLE001
        return None, False


FFMPEG_DIR, HAS_FFMPEG = find_ffmpeg()

app = Flask(__name__, static_folder=None)
app.config["MAX_CONTENT_LENGTH"] = 4 * 1024 ** 3  # Uploads bis 4 GB
jobs = {}


# ---------------------------------------------------------------- yt-dlp ---

LOUDNORM = ["-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-ar", "44100"]


def build_opts(out_dir: Path, fmt: str, quality: str, job: dict, with_thumb=True):
    def progress(d):
        if d["status"] == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate")
            if total:
                job["progress"] = round(d.get("downloaded_bytes", 0) / total * 100, 1)
            job["phase"] = "Lade herunter"
        elif d["status"] == "finished":
            job["progress"] = 100
            job["phase"] = "Verarbeite"

    def pp(d):
        if d["status"] == "started":
            names = {
                "ExtractAudio": f"Wandle in {fmt.upper()} um" + (" · gleiche Lautstärke an" if library.load_settings().get("normalize", True) else ""),
                "Merger": "Füge Bild und Ton zusammen",
                "EmbedThumbnail": "Füge Cover ein",
            }
            job["phase"] = names.get(d.get("postprocessor"), "Verarbeite")

    opts = {
        "outtmpl": str(out_dir / "%(title).90B [%(id)s].%(ext)s"),
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "windowsfilenames": True,
        "concurrent_fragment_downloads": 4,
        "progress_hooks": [progress],
        "postprocessor_hooks": [pp],
    }
    if FFMPEG_DIR:
        opts["ffmpeg_location"] = FFMPEG_DIR
    browser = library.load_settings().get("cookie_browser")
    if browser == "file":
        if library.COOKIE_FILE.exists():
            opts["cookiefile"] = str(library.COOKIE_FILE)
    elif browser:
        opts["cookiesfrombrowser"] = (browser,)

    if fmt in ("mp3", "m4a"):
        pps = [{
            "key": "FFmpegExtractAudio",
            "preferredcodec": fmt,
            "preferredquality": quality if fmt == "mp3" else "0",
        }, {"key": "FFmpegMetadata"}]
        if with_thumb:
            pps.append({"key": "EmbedThumbnail"})
            opts["writethumbnail"] = True
        opts.update(format="bestaudio/best", postprocessors=pps)
        if library.load_settings().get("normalize", True):
            opts["postprocessor_args"] = {"extractaudio": LOUDNORM}
    else:  # mp4 – iPhone-kompatibel (H.264 + AAC) bevorzugen
        opts.update(
            format="bv*[ext=mp4][vcodec^=avc]+ba[ext=m4a]/b[ext=mp4]/bv*+ba/b",
            merge_output_format="mp4",
            postprocessors=[{"key": "FFmpegMetadata"}],
        )
    return opts


def find_result(out_dir: Path, fmt: str):
    files = [f for f in out_dir.iterdir() if f.is_file() and f.suffix.lower() not in THUMB_EXT]
    exact = [f for f in files if f.suffix.lower() == f".{fmt}"]
    pool = exact or files
    return max(pool, key=lambda f: f.stat().st_size) if pool else None


def friendly_error(msg: str) -> str:
    low = msg.lower()
    if "operation not permitted" in low or ("cookies" in low and "permission" in low) \
            or "could not find firefox" in low:
        return ("macOS lässt Zack den Browser-Login nicht lesen. Wähl in den Einstellungen bei „Login“ "
                "„Datei“ und lade eine cookies.txt hoch.")
    if "log in for access" in low or "login required" in low or "comfortable for some audiences" in low \
            or "sign in to confirm your age" in low or "age-restricted" in low:
        b = library.load_settings().get("cookie_browser")
        if b == "file":
            return ("Das Video ist altersbeschränkt und der Login in der Cookie-Datei passt nicht. "
                    "Exportiere die cookies.txt neu (bei der Seite angemeldet) und lade sie in den Einstellungen hoch.")
        return "Das Video ist altersbeschränkt. Wähl in den Einstellungen bei „Login“ „Datei“ und lade eine cookies.txt hoch."
    if "private" in low:
        return "Das Video ist privat und kann nicht geladen werden."
    if "unsupported url" in low and "/photo/" in low:
        return "TikTok-Fotos konnten nicht geladen werden – bitte später nochmal versuchen."
    if "unsupported url" in low:
        return "Diese Seite wird nicht unterstützt."
    if "unable to download webpage" in low or "timed out" in low or "network" in low:
        return "Keine Verbindung zur Seite – Internet am Mac mini prüfen."
    if "not available" in low or "removed" in low or "404" in low:
        return "Das Video ist nicht (mehr) verfügbar."
    return msg


def _cookie_file():
    st = library.load_settings()
    return library.COOKIE_FILE if st.get("cookie_browser") == "file" else None


def _convert_audio(src: Path, out: Path, fmt, quality):
    """Ton aus einer TikTok-Slideshow in MP3/M4A umwandeln (mit Lautstärke-Angleich)."""
    codec = (["-c:a", "libmp3lame"] + (["-q:a", "0"] if quality == "0" else ["-b:a", f"{quality}k"])
             if fmt == "mp3" else ["-c:a", "aac", "-b:a", "256k"])
    norm = LOUDNORM if library.load_settings().get("normalize", True) else []
    subprocess.run([ffmpeg_bin(), "-hide_banner", "-y", "-i", str(src), "-vn", *norm, *codec, str(out)],
                   check=True, capture_output=True)
    return out


def run_slideshow(job, url, out_dir: Path, fmt, quality):
    """Notweg für TikTok-Fotos: Song (und Bilder) direkt von der Seite holen."""
    job.update(phase="Lade Slideshow", progress=20)
    audio, images, info = tiktok_photo.fetch_slideshow(url, out_dir, _cookie_file())
    name = re.sub(r'[\\/:*?"<>|\n\r]+', " ", (info.get("track") or info.get("title") or "TikTok"))[:80].strip()
    name = f"{name or 'TikTok'} [{info.get('id') or 'foto'}]"
    if fmt == "mp4":
        if not images:
            raise RuntimeError("Die Bilder der Slideshow konnten nicht geladen werden.")
        job.update(phase="Baue Video aus den Fotos", progress=60)
        out = tiktok_photo.make_video(ffmpeg_bin(), images, audio, out_dir / f"{name}.mp4")
    else:
        job.update(phase=f"Wandle in {fmt.upper()} um", progress=60)
        out = _convert_audio(audio, out_dir / f"{name}.{fmt}", fmt, quality)
    audio.unlink(missing_ok=True)
    return out, info


def run_job(job_id, url, fmt, quality):
    job = jobs[job_id]
    out_dir = DL_DIR / job_id
    out_dir.mkdir(exist_ok=True)

    def attempt(with_thumb):
        with yt_dlp.YoutubeDL(build_opts(out_dir, fmt, quality, job, with_thumb)) as ydl:
            return ydl.extract_info(url, download=True)

    try:
        url, is_photo = tiktok_photo.resolve(url, _cookie_file())
        result = None
        try:
            try:
                info = attempt(True)
            except Exception:
                if fmt == "mp4" or is_photo:
                    raise
                # Falls nur das Cover-Einbetten scheitert: ohne Cover nochmal
                shutil.rmtree(out_dir, ignore_errors=True)
                out_dir.mkdir()
                info = attempt(False)
            result = find_result(out_dir, fmt)
            if is_photo and fmt == "mp4":
                result = None  # yt-dlp liefert bei Fotos nur Ton – Video aus den Bildern bauen
        except Exception:
            if not is_photo:
                raise
        if is_photo and not result:
            shutil.rmtree(out_dir, ignore_errors=True)
            out_dir.mkdir()
            result, info = run_slideshow(job, url, out_dir, fmt, quality)
        if not result:
            raise RuntimeError("Keine Datei erzeugt.")
        result = library.process(result, info, info.get("title") or result.stem, job)
        job.update(
            status="fertig", phase="Fertig", progress=100,
            title=job.get("song") or info.get("title") or result.stem,
            uploader=job.get("artist") or info.get("uploader") or info.get("channel") or "",
            site=info.get("extractor_key", ""),
            thumb=job.get("cover") or info.get("thumbnail", ""),
            file=str(result), filename=result.name,
            size=result.stat().st_size,
        )
        library.add_history(job)
    except Exception as e:  # noqa: BLE001
        msg = str(e).replace("ERROR: ", "")
        job.update(status="fehler", phase="Fehler", error=friendly_error(msg)[:400])


def identify_tiktok(job, url, is_photo, out_dir: Path):
    """„Wer singt das?“ bei TikTok: Angaben von TikTok + Text auf dem Cover – ohne Shazam."""
    job.update(phase="Lese Angaben von TikTok", progress=30)
    info = None
    try:
        opts = build_opts(out_dir, "m4a", "0", job)
        opts.pop("postprocessors", None)
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)
    except Exception:
        if not is_photo:
            raise
    if info is None:
        _a, imgs, info = tiktok_photo.fetch_slideshow(url, out_dir, _cookie_file())
    info.setdefault("extractor_key", "TikTok")
    tt = library.tiktok_meta(info, info.get("title") or "TikTok")
    weak = tt.pop("weak", False)
    thumb = tt.get("cover") or ""
    job.update(phase="Lese Text auf dem Cover", progress=70)
    try:
        data, _m = library._cover_bytes(tt.get("cover"))
        if data:
            from PIL import Image
            import io
            loc = library.save_smart_cover(Image.open(io.BytesIO(data)), library.COVERS_DIR / f"{job['id']}.jpg")
            thumb = f"/api/cover/{job['id']}"
            sugg = library.suggest_from_lines(library._last_lines.pop(str(loc), []))
            if weak and sugg.get("title"):
                tt.update(sugg)
    except Exception:  # noqa: BLE001
        pass
    found = bool(tt.get("title"))
    job.update(status="erkannt", phase="Von TikTok" if found else "Nicht erkannt", recognized=found,
               source="tiktok", progress=100, song=tt.get("title") or "", artist=tt.get("artist") or "",
               album=tt.get("album") or "", year="", thumb=thumb,
               title=tt.get("title") or url, uploader=tt.get("artist") or "")


def run_identify(job_id, url):
    """Nur den Ton laden und den Song erkennen – ohne zu speichern."""
    job = jobs[job_id]
    out_dir = DL_DIR / job_id
    out_dir.mkdir(exist_ok=True)
    try:
        url, is_photo = tiktok_photo.resolve(url, _cookie_file())
        if library._tt_is_tiktok(url) and library.load_settings().get("tiktok_meta", True):
            return identify_tiktok(job, url, is_photo, out_dir)
        opts = build_opts(out_dir, "m4a", "0", job)
        opts.pop("postprocessors", None)
        opts.pop("writethumbnail", None)
        opts["format"] = "bestaudio/best"
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=True)
        except Exception:
            if not is_photo:
                raise
            shutil.rmtree(out_dir, ignore_errors=True)
            out_dir.mkdir()
            _audio, _imgs, info = tiktok_photo.fetch_slideshow(url, out_dir, _cookie_file())
            for im in _imgs:
                im.unlink(missing_ok=True)
        files = [f for f in out_dir.iterdir() if f.is_file() and f.suffix.lower() not in THUMB_EXT]
        if not files:
            raise RuntimeError("Kein Ton gefunden.")
        tr = info.get("track")
        meta = library.recognize(files[0], job, {"title": tr} if tr and not library._ORIGINAL.search(tr) else None)
        meta.pop("key", None)
        meta.pop("unsure", None)
        src = library.from_source(info, info.get("title") or "")
        job.update(status="erkannt", phase="Erkannt" if meta else "Nicht erkannt",
                   recognized=bool(meta), progress=100,
                   song=meta.get("title") or "", artist=meta.get("artist") or "",
                   album=meta.get("album") or "", year=meta.get("year") or "",
                   thumb=meta.get("cover") or info.get("thumbnail", ""),
                   title=meta.get("title") or src.get("title") or url,
                   uploader=meta.get("artist") or src.get("artist") or "")
    except Exception as e:  # noqa: BLE001
        job.update(status="fehler", phase="Fehler", error=friendly_error(str(e).replace("ERROR: ", ""))[:400])
    finally:
        shutil.rmtree(out_dir, ignore_errors=True)


def cleanup_loop():
    while True:
        now = time.time()
        for d in DL_DIR.iterdir():
            if d.is_dir() and now - d.stat().st_mtime > MAX_AGE:
                shutil.rmtree(d, ignore_errors=True)
                jobs.pop(d.name, None)
        time.sleep(600)


def ffmpeg_bin():
    if FFMPEG_DIR:
        return str(Path(FFMPEG_DIR) / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg"))
    return shutil.which("ffmpeg") or "ffmpeg"


library.FFMPEG = ffmpeg_bin()


def media_duration(path: Path) -> float:
    r = subprocess.run([ffmpeg_bin(), "-hide_banner", "-i", str(path)],
                       capture_output=True, text=True, errors="ignore")
    m = re.search(r"Duration: (\d+):(\d+):(\d+\.?\d*)", r.stderr)
    return int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3]) if m else 0.0


def run_upload(job_id, src: Path, fmt, quality, nice_name):
    job = jobs[job_id]
    out = src.with_name(nice_name + "." + fmt)
    if fmt == "mp3":
        codec = ["-vn", "-c:a", "libmp3lame"] + (["-q:a", "0"] if quality == "0" else ["-b:a", f"{quality}k"])
    elif fmt == "m4a":
        codec = ["-vn", "-c:a", "aac", "-b:a", "256k"]
    else:  # mp4 – iPhone-kompatibel
        codec = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
                 "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart"]
    try:
        dur = media_duration(src)
        st = library.load_settings()
        cut = None
        if st.get("trim_outro", True):
            job.update(phase="Suche TikTok-Abspann")
            cut = library.tiktok_outro_start(src) or library.detect_outro(src)
            if cut:
                job["trimmed"] = round(dur - cut, 1)
                dur = cut
        filters = []
        if cut:
            filters.append(f"afade=t=out:st={max(0, cut - 0.4):.2f}:d=0.4")
        if st.get("normalize", True):
            filters.append("loudnorm=I=-14:TP=-1.5:LRA=11")
        pre = (["-t", f"{cut:.2f}"] if cut else []) + (["-af", ",".join(filters)] if filters else [])
        if st.get("normalize", True):
            pre += ["-ar", "44100"]
        codec = pre + codec
        job.update(phase=f"Wandle in {fmt.upper()} um" + (" · ohne TikTok-Abspann" if cut else ""), progress=0)
        cmd = [ffmpeg_bin(), "-hide_banner", "-y", "-i", str(src), *codec,
               "-progress", "pipe:1", "-nostats", str(out)]
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        for line in proc.stdout:
            if line.startswith("out_time_us=") and dur:
                try:
                    job["progress"] = min(99, round(int(line.split("=")[1]) / 1e6 / dur * 100, 1))
                except ValueError:
                    pass
        if proc.wait() != 0 or not out.exists():
            raise RuntimeError("ffmpeg konnte die Datei nicht umwandeln – ist es ein Video oder Audio?")
        out = library.process(out, {}, nice_name, job, video=src)
        src.unlink(missing_ok=True)
        job.update(thumb=job.get("cover", ""))
        job.update(status="fertig", phase="Fertig", progress=100, title=job.get("song") or nice_name, uploader=job.get("artist", ""),
                   site="Eigene Datei", file=str(out), filename=out.name, size=out.stat().st_size)
        library.add_history(job)
    except Exception as e:  # noqa: BLE001
        job.update(status="fehler", phase="Fehler", error=str(e)[:400])


# ---------------------------------------------------------------- Routen ---

@app.get("/")
def index():
    return send_from_directory(STATIC, "index.html")


@app.get("/static/<path:name>")
def static_files(name):
    return send_from_directory(STATIC, name)


@app.get("/manifest.webmanifest")
def manifest():
    return jsonify({
        "name": "Zack", "short_name": "Zack",
        "start_url": "/", "display": "standalone",
        "background_color": "#0b0d12", "theme_color": "#0b0d12",
        "icons": [{"src": "/static/icon-512.png", "sizes": "512x512", "type": "image/png"}],
    })


@app.post("/api/start")
def start():
    data = request.get_json(force=True, silent=True) or {}
    url = (data.get("url") or "").strip()
    fmt = data.get("format", "mp3")
    quality = str(data.get("quality", "320"))
    if not url.startswith(("http://", "https://")):
        return jsonify(error="Bitte einen gültigen Link einfügen."), 400
    if fmt not in ("mp3", "m4a", "mp4"):
        fmt = "mp3"
    if quality not in ("0", "320", "192", "128"):
        quality = "320"

    job_id = uuid.uuid4().hex[:12]
    jobs[job_id] = {"id": job_id, "url": url, "format": fmt, "status": "läuft",
                    "phase": "Starte", "progress": 0}
    threading.Thread(target=run_job, args=(job_id, url, fmt, quality), daemon=True).start()
    return jsonify(id=job_id)


def _fmt_dur(sec):
    try:
        sec = int(sec)
    except (TypeError, ValueError):
        return ""
    h, m, s_ = sec // 3600, sec % 3600 // 60, sec % 60
    return f"{h}:{m:02d}:{s_:02d}" if h else f"{m}:{s_:02d}"


@app.get("/api/search")
def search():
    q = (request.args.get("q") or "").strip()
    src = request.args.get("src", "yt")
    if not q:
        return jsonify(error="Bitte Interpret oder Titel eingeben."), 400
    prefix = "scsearch15" if src == "sc" else "ytsearch15"
    opts = {"quiet": True, "no_warnings": True, "extract_flat": "in_playlist", "skip_download": True}
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            res = ydl.extract_info(f"{prefix}:{q}", download=False)
    except Exception as e:  # noqa: BLE001
        return jsonify(error=friendly_error(str(e).replace("ERROR: ", ""))[:300]), 502
    items = []
    for en in (res or {}).get("entries") or []:
        if not en:
            continue
        url = en.get("url") or en.get("webpage_url") or ""
        if src != "sc" and en.get("id") and "watch" not in url:
            url = f"https://www.youtube.com/watch?v={en['id']}"
        if not url.startswith("http"):
            continue
        thumb = ""
        if src != "sc" and en.get("id"):
            thumb = f"https://i.ytimg.com/vi/{en['id']}/mqdefault.jpg"
        elif en.get("thumbnails"):
            thumb = en["thumbnails"][-1].get("url", "")
        items.append({
            "title": en.get("title") or "",
            "channel": en.get("channel") or en.get("uploader") or "",
            "duration": _fmt_dur(en.get("duration")),
            "url": url,
            "thumb": thumb,
        })
    return jsonify(items=items)


@app.post("/api/identify")
def identify():
    data = request.get_json(force=True, silent=True) or {}
    url = (data.get("url") or "").strip()
    if not url.startswith(("http://", "https://")):
        return jsonify(error="Bitte einen gültigen Link einfügen."), 400
    job_id = uuid.uuid4().hex[:12]
    jobs[job_id] = {"id": job_id, "url": url, "kind": "identify", "format": "mp3",
                    "status": "läuft", "phase": "Lade Ton", "progress": 0}
    threading.Thread(target=run_identify, args=(job_id, url), daemon=True).start()
    return jsonify(id=job_id)


@app.post("/api/upload")
def upload():
    f = request.files.get("file")
    fmt = request.form.get("format", "mp3")
    quality = request.form.get("quality", "320")
    if not f or not f.filename:
        return jsonify(error="Keine Datei ausgewählt."), 400
    if fmt not in ("mp3", "m4a", "mp4"):
        fmt = "mp3"
    if quality not in ("0", "320", "192", "128"):
        quality = "320"
    job_id = uuid.uuid4().hex[:12]
    out_dir = DL_DIR / job_id
    out_dir.mkdir()
    orig = Path(f.filename)
    nice_name = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", orig.stem).strip(" .") or "Video"
    src = out_dir / ("upload." + (secure_filename(orig.suffix.lstrip(".")) or "mov"))
    f.save(src)
    jobs[job_id] = {"id": job_id, "url": f.filename, "title": Path(f.filename).stem,
                    "format": fmt, "status": "läuft", "phase": "Starte", "progress": 0}
    threading.Thread(target=run_upload, args=(job_id, src, fmt, quality, nice_name), daemon=True).start()
    return jsonify(id=job_id)


@app.errorhandler(413)
def too_big(_):
    return jsonify(error="Datei ist zu groß (max. 4 GB)."), 413


@app.get("/api/status/<job_id>")
def status(job_id):
    job = jobs.get(job_id)
    if not job:
        return jsonify(error="Unbekannter Auftrag"), 404
    return jsonify({k: v for k, v in job.items() if k != "file"})


@app.get("/api/file/<job_id>")
def file(job_id):
    job = jobs.get(job_id)
    if not job or job.get("status") != "fertig" or not Path(job["file"]).exists():
        return "Datei nicht (mehr) vorhanden", 404
    return send_file(job["file"], as_attachment=True, download_name=job["filename"])


@app.get("/api/settings")
def get_settings():
    st = library.load_settings()
    tgt = library.target_dir(st)
    return jsonify(settings=st, volumes=library.list_volumes(), target=str(tgt) if tgt else "",
                   cookies=library.cookie_info())


@app.post("/api/cookies")
def upload_cookies():
    f = request.files.get("file")
    if not f:
        return jsonify(error="Keine Datei ausgewählt."), 400
    try:
        library.save_cookie_file(f.read(5 * 1024 * 1024))
    except ValueError as e:
        return jsonify(error=str(e)), 400
    library.save_settings({"cookie_browser": "file"})
    return jsonify(cookies=library.cookie_info())


@app.post("/api/settings")
def set_settings():
    st = library.save_settings(request.get_json(force=True, silent=True) or {})
    tgt = library.target_dir(st)
    return jsonify(settings=st, volumes=library.list_volumes(), target=str(tgt) if tgt else "")


@app.get("/api/play/<job_id>")
def play(job_id):
    """Datei zum Anhören – aus laufenden Aufträgen, sonst aus dem Verlauf (Festplatte zuerst)."""
    cands = []
    job = jobs.get(job_id)
    if job and job.get("status") == "fertig":
        cands += [job.get("file"), job.get("saved_to")]
    for e in library.load_history():
        if e.get("id") == job_id:
            cands += [e.get("saved_to"), e.get("file")]
            break
    for c in cands:
        if c and Path(c).is_file():
            return send_file(c, conditional=True)
    return jsonify(error="Datei nicht mehr vorhanden."), 404


@app.after_request
def no_cache(resp):
    if request.path == "/" or request.path.endswith((".html", ".webmanifest")):
        resp.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    return resp


@app.get("/api/optimize")
def optimize_status():
    return jsonify(library.opt_state)


@app.post("/api/optimize/start")
def optimize_start():
    library.start_optimize()
    return jsonify(library.opt_state)


@app.post("/api/optimize/stop")
def optimize_stop():
    library.opt_state["stop"] = True
    return jsonify(library.opt_state)


@app.post("/api/cover/<job_id>")
def cover_upload(job_id):
    f = request.files.get("file")
    if not f:
        return jsonify(error="Kein Bild ausgewählt."), 400
    try:
        library.save_cover_upload(job_id, f.read(25 * 1024 * 1024))
    except Exception:  # noqa: BLE001
        return jsonify(error="Das Bild konnte nicht gelesen werden. Bitte JPG oder PNG nehmen."), 400
    return jsonify(preview=f"/api/cover/{job_id}?new=1&v={int(time.time())}")


@app.get("/api/cover/<job_id>")
def cover(job_id):
    name = Path(job_id).name + (".new" if request.args.get("new") else "")
    f = library.COVERS_DIR / f"{name}.jpg"
    if not f.is_file():
        return "", 404
    return send_file(f, mimetype="image/jpeg", max_age=3600)


@app.post("/api/retag/<job_id>")
def retag(job_id):
    data = request.get_json(force=True, silent=True) or {}
    title, artist = (data.get("title") or "").strip(), (data.get("artist") or "").strip()
    if not title:
        return jsonify(error="Bitte einen Titel eingeben."), 400
    entry = dict(jobs.get(job_id) or {})
    if not entry:
        entry = next((e for e in library.load_history() if e.get("id") == job_id), {})
    if not entry:
        return jsonify(error="Song nicht gefunden."), 404
    entry["id"] = job_id
    try:
        ch = library.retag(entry, title, artist, new_cover=bool(data.get("new_cover")))
    except Exception as e:  # noqa: BLE001
        return jsonify(error=f"Ändern fehlgeschlagen: {e}"), 500
    if job_id in jobs:
        jobs[job_id].update(ch)
    return jsonify(ok=True, **{k: v for k, v in ch.items() if k not in ("file", "saved_to", "cover_local")})


@app.post("/api/delete/<job_id>")
def delete(job_id):
    entry = dict(jobs.get(job_id) or {})
    hist = next((e for e in library.load_history() if e.get("id") == job_id), {})
    for k in ("file", "saved_to"):
        entry.setdefault(k, hist.get(k))
        if not entry.get(k):
            entry[k] = hist.get(k)
    if not entry and not hist:
        return jsonify(error="Song nicht gefunden."), 404
    entry["id"] = job_id
    n = library.delete_song(entry)
    jobs.pop(job_id, None)
    return jsonify(ok=True, deleted=n)


@app.get("/api/history")
def history():
    h = library.load_history()
    today = time.strftime("%Y-%m-%d")
    n_today = sum(1 for e in h if time.strftime("%Y-%m-%d", time.localtime(e.get("ts", 0))) == today)
    items = []
    for e in h[:50]:
        e = dict(e)
        e["playable"] = any(p and Path(p).is_file() for p in (e.get("saved_to"), e.get("file")))
        e.pop("file", None)
        items.append(e)
    return jsonify(items=items, total=len(h), today=n_today, library=library.library_stats())


@app.delete("/api/history")
def history_clear():
    library.clear_history()
    return jsonify(ok=True)


def _busy():
    return any(j.get("status") == "läuft" for j in list(jobs.values())) or library.opt_state.get("running")


def _update_info():
    st = updater.state
    return dict(current=VERSION, latest=st["latest"], date=st["date"], items=st["items"],
                newer=updater.is_newer(st["latest"], VERSION), checked=st["checked"], error=st["error"],
                installing=st["installing"], busy=bool(_busy()),
                auto=library.load_settings().get("auto_update", True))


@app.get("/api/update")
def update_status():
    return jsonify(_update_info())


@app.post("/api/update/check")
def update_check():
    updater.check(VERSION)
    return jsonify(_update_info())


@app.post("/api/update/install")
def update_install():
    if _busy():
        return jsonify(error="Gerade läuft noch ein Download – bitte kurz warten."), 409
    if not updater.is_newer(updater.state["latest"], VERSION) and not updater.check(VERSION):
        return jsonify(error="Zack ist schon aktuell."), 400
    threading.Thread(target=updater.install, args=(VERSION,), daemon=True).start()
    return jsonify(ok=True)


@app.get("/api/info")
def info():
    return jsonify(version=VERSION, changelog=CHANGELOG, ytdlp=yt_dlp.version.__version__,
                   python=platform.python_version(), ffmpeg=HAS_FFMPEG)


# ---------------------------------------------------------------- Start ---

def local_ips():
    ips = set()
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ips.add(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    return sorted(ips)


if __name__ == "__main__":
    if not HAS_FFMPEG:
        print("\nffmpeg fehlt – bitte start.command nochmal ausführen\n")
    elif FFMPEG_DIR:
        print("\nNutze mitgeliefertes ffmpeg")
    threading.Thread(target=cleanup_loop, daemon=True).start()
    threading.Thread(target=updater.loop, daemon=True, args=(
        VERSION, _busy, lambda: library.load_settings().get("auto_update", True))).start()
    print(f"\nZack {VERSION} läuft (yt-dlp {yt_dlp.version.__version__})")
    print(f"   Am Mac:     http://localhost:{PORT}")
    for ip in local_ips():
        print(f"   Im WLAN:    http://{ip}:{PORT}")
    print(f"   Tailscale:  http://<Name-des-Macs>:{PORT}\n")
    app.run(host="0.0.0.0", port=PORT, threaded=True)
