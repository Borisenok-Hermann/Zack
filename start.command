#!/bin/bash
# © 2026 Dennis Hermann · Alle Rechte vorbehalten. Siehe LICENSE.
# Zack starten (Mac). Holt sich bei Bedarf ein aktuelles Python (über uv)
# und aktualisiert yt-dlp bei jedem Start – wichtig, weil TikTok & Co. sich oft ändern.
cd "$(dirname "$0")"
export PATH="$HOME/.local/bin:$PATH"

# uv installieren (kleiner Paketmanager, bringt aktuelles Python mit)
command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh

# alte Umgebung mit zu altem Python (< 3.10) ersetzen
if [ -x .venv/bin/python ] && ! .venv/bin/python -c 'import sys; sys.exit(sys.version_info < (3, 10))'; then
  echo "Ersetze altes Python …"
  rm -rf .venv
fi

PKGS=(flask "yt-dlp[default]" requests imageio-ffmpeg shazamio mutagen pillow pillow-heif numpy send2trash pyobjc-framework-Vision)
if command -v uv >/dev/null; then
  [ -d .venv ] || uv venv -q --python 3.12 .venv
  uv pip install -q -U --python .venv/bin/python "${PKGS[@]}"
else
  [ -d .venv ] || python3 -m venv .venv
  .venv/bin/pip install -q -U pip "${PKGS[@]}"
fi
exec .venv/bin/python app.py
