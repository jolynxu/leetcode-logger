#!/usr/bin/env bash
# Build ~/Applications/lctool.app: a double-click launcher that opens lctool in its own window.
# The app runs the code in this project folder with this project's .venv. If you move the
# project folder or recreate .venv, run this again. Logs go to ~/Library/Logs/lctool.log.
#
# The bundle holds its own copy of the Python executable (re-signed ad hoc), so macOS sees the
# running process as lctool.app (its own name and icon, one Dock icon), not as Python.app.
set -euo pipefail
PROJECT="$(cd "$(dirname "$0")/.." && pwd)"
APP="${LCTOOL_APP_DIR:-$HOME/Applications}/lctool.app"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

VENV_PY="$PROJECT/.venv/bin/python"
if [[ ! -x "$VENV_PY" ]]; then
  echo "No .venv yet. Run ./run.sh once first." >&2; exit 1
fi
read -r PY_BIN SITE < <("$VENV_PY" - <<'PY'
import os, sys, sysconfig
exe = os.path.join(sys.base_prefix, "Resources/Python.app/Contents/MacOS/Python")  # python.org framework build
print(exe if os.path.exists(exe) else "", sysconfig.get_paths()["purelib"])
PY
)

rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"

# Icon: assets/icon.png -> .icns
ICONSET="$TMP/lctool.iconset"; mkdir -p "$ICONSET"
for s in 16 32 128 256 512; do
  sips -z $s $s "$PROJECT/assets/icon.png" --out "$ICONSET/icon_${s}x${s}.png" >/dev/null
  sips -z $((s*2)) $((s*2)) "$PROJECT/assets/icon.png" --out "$ICONSET/icon_${s}x${s}@2x.png" >/dev/null
done
iconutil -c icns "$ICONSET" -o "$APP/Contents/Resources/lctool.icns"

cat > "$APP/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>lctool</string>
  <key>CFBundleDisplayName</key><string>lctool</string>
  <key>CFBundleIdentifier</key><string>local.lctool</string>
  <key>CFBundleExecutable</key><string>lctool</string>
  <key>CFBundleIconFile</key><string>lctool</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>1.0</string>
  <key>LSMinimumSystemVersion</key><string>12.0</string>
  <key>NSHighResolutionCapable</key><true/>
</dict></plist>
PLIST

if [[ -n "$PY_BIN" ]]; then
  cp "$PY_BIN" "$APP/Contents/MacOS/python"
  RUN_LINE='cd "$PROJECT" && PYTHONPATH="$PROJECT:$SITE" exec "$(dirname "$0")/python" -m lctool desktop >> "$LOG" 2>&1'
else
  # Not a python.org framework build: fall back to run.sh (works, but the Dock may show Python).
  RUN_LINE='exec "$PROJECT/run.sh" desktop >> "$LOG" 2>&1'
fi

cat > "$APP/Contents/MacOS/lctool" <<LAUNCHER
#!/usr/bin/env bash
PROJECT="$PROJECT"
SITE="$SITE"
LOG="\$HOME/Library/Logs/lctool.log"
if [[ ! -x "\$PROJECT/run.sh" || ! -d "\$SITE" ]]; then
  osascript -e "display alert \"lctool\" message \"Can't find the project or its .venv at \$PROJECT. If you moved it, run ./run.sh make-app again from the new folder.\""
  exit 1
fi
echo "--- \$(date) launching" >> "\$LOG"
$RUN_LINE
LAUNCHER
chmod +x "$APP/Contents/MacOS/lctool"
codesign --force --deep --sign - "$APP" 2>/dev/null || codesign --force --sign - "$APP"
touch "$APP"   # make Finder/Dock pick up the new icon
echo "Built $APP"
echo "Open it from Finder (Applications in your home folder) or Spotlight, and drag it to the Dock to keep it there."
