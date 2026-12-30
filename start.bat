@echo off
rem (c) 2026 Dennis Hermann - Alle Rechte vorbehalten. Siehe LICENSE.
rem Zack starten (Windows)
cd /d %~dp0
if not exist .venv python -m venv .venv
call .venv\Scripts\activate
pip install -q -U pip flask "yt-dlp[default]" imageio-ffmpeg shazamio mutagen pillow numpy
python app.py
pause
