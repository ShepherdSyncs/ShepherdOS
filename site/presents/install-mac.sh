#!/bin/bash
# Installs ShepherdPresents on a Mac: picks the Apple silicon or Intel version, copies it into
# Applications and opens it. Installing this way skips the "can't check for malicious software"
# warning that downloads from the website show while the app isn't notarized by Apple yet.
#   curl -fsSL https://shepherdos.shepherdsyncs.com/presents/install-mac.sh | bash
set -euo pipefail
VERSION="1.0.2"
case "$(uname -m)" in
  arm64) FILE=ShepherdPresents-mac-apple-silicon.dmg; KIND="Apple silicon" ;;
  *)     FILE=ShepherdPresents-mac-intel.dmg; KIND="Intel" ;;
esac
URL="https://github.com/ShepherdSyncs/ShepherdOS/releases/download/presents-$VERSION/$FILE"
TMP=$(mktemp -d)
cleanup() { hdiutil detach "$TMP/mnt" -quiet 2>/dev/null || true; rm -rf "$TMP"; }
trap cleanup EXIT

echo "Downloading ShepherdPresents $VERSION for $KIND Macs…"
curl -fL --progress-bar -o "$TMP/ShepherdPresents.dmg" "$URL"
hdiutil attach "$TMP/ShepherdPresents.dmg" -nobrowse -quiet -mountpoint "$TMP/mnt"

DEST=/Applications
[ -w "$DEST" ] || DEST="$HOME/Applications"
mkdir -p "$DEST"
pkill -x ShepherdPresents 2>/dev/null || true
rm -rf "$DEST/ShepherdPresents.app"
cp -R "$TMP/mnt/ShepherdPresents.app" "$DEST/"
xattr -dr com.apple.quarantine "$DEST/ShepherdPresents.app" 2>/dev/null || true

echo "ShepherdPresents is installed in $DEST. Opening it now…"
open "$DEST/ShepherdPresents.app"
