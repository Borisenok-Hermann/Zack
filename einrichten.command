#!/bin/bash
# © 2026 Dennis Hermann · Alle Rechte vorbehalten. Siehe LICENSE.
# Zack installieren oder aktualisieren (Mac).
# Aufruf:  bash ~/Downloads/Zack/einrichten.command
# Übernimmt automatisch eine alte Grabbit-Installation (Einstellungen + Cookie-Datei).

SRC="$(cd "$(dirname "$0")" && pwd)"
DEST="$HOME/Zack"
PLIST="$HOME/Library/LaunchAgents/de.hermann.zack.plist"
DOMAIN="gui/$(id -u)"

echo "⚡ Zack einrichten …"

# 1) Alte Grabbit-Installation übernehmen
if [ -d "$HOME/Grabbit" ] && [ ! -d "$DEST" ]; then
  echo "   Übernehme Grabbit → Zack (Einstellungen und Cookie-Datei bleiben erhalten)"
  launchctl bootout "$DOMAIN/de.hermann.grabbit" 2>/dev/null
  rm -f "$HOME/Library/LaunchAgents/de.hermann.grabbit.plist"
  sleep 2
  mv "$HOME/Grabbit" "$DEST"
  rm -rf "$DEST/.venv" "$DEST/bin"   # Pfade haben sich geändert – wird neu angelegt
fi

# 2) Programmdateien kopieren
mkdir -p "$DEST"
if [ "$SRC" != "$DEST" ]; then
  cp -R "$SRC/app.py" "$SRC/library.py" "$SRC/updater.py" "$SRC/version.json" "$SRC/start.command" "$SRC/static" "$SRC/LICENSE" "$DEST/" || {
    echo "❌ Kopieren fehlgeschlagen."; exit 1; }
fi
chmod +x "$DEST/start.command"

# 3) Autostart (läuft im Hintergrund und nach jedem Neustart)
mkdir -p "$HOME/Library/LaunchAgents"
cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>de.hermann.zack</string>
  <key>ProgramArguments</key>
  <array><string>/bin/bash</string><string>$DEST/start.command</string></array>
  <key>WorkingDirectory</key><string>$DEST</string>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>StandardOutPath</key><string>$DEST/zack.log</string>
  <key>StandardErrorPath</key><string>$DEST/zack.log</string>
</dict>
</plist>
EOF

# 4) Neu starten
launchctl bootout "$DOMAIN/de.hermann.zack" 2>/dev/null
sleep 2
if launchctl bootstrap "$DOMAIN" "$PLIST" 2>/dev/null || launchctl load "$PLIST"; then
  echo "✅ Fertig! Zack startet im Hintergrund."
  echo "   Beim ersten Mal dauert es 2–5 Minuten, danach ist es sofort da."
  echo "   iPhone: http://<Tailscale-Adresse>:8765"
  echo "   Probleme? → tail -20 ~/Zack/zack.log"
else
  echo "❌ Autostart konnte nicht gestartet werden."
fi
