#!/bin/sh
# Publishes a ShepherdOS update to site/updates/ (served at
# https://shepherdos.shepherdsyncs.com/updates/). Commit and push afterwards;
# Vercel puts it online and every ShepherdOS computer sees it within hours.
#
#   updates/publish.sh <version> <notes-file>
#
# Needs the ShepherdOS Updates signing key in gpg (the workflow imports it from
# the SHEPHERDOS_UPDATES_KEY secret). Keeps the newest 3 packages.
set -e
ROOT=$(cd "$(dirname "$0")/.." && pwd)
V="$1"; NOTES="$2"
[ -n "$V" ] && [ -f "$NOTES" ] || { echo "usage: $0 <version> <notes-file>"; exit 1; }
KEY=726D1EACD3E53329EBB45FFE3ECA028F44F8AE0A
gpg --list-secret-keys "$KEY" >/dev/null 2>&1 || { echo "The ShepherdOS Updates signing key isn't loaded"; exit 1; }
R="$ROOT/site/updates"; mkdir -p "$R"

# version must go up, or computers won't see it as an update
if ls "$R"/shepherdos-desktop_*.deb >/dev/null 2>&1; then
  LAST=$(ls "$R"/shepherdos-desktop_*.deb | sed 's/.*desktop_\(.*\)_[a-z0-9]*.deb/\1/' | sort -V | tail -1)
  dpkg --compare-versions "$V" gt "$LAST" || { echo "Version $V must be higher than the last published version, $LAST"; exit 1; }
fi

"$ROOT/updates/build-deb.sh" "$V" "$R" >/dev/null
ls "$R"/shepherdos-desktop_*.deb | sort -V | head -n -3 | xargs -r rm -f

python3 - "$R/history.json" "$V" "$(cat "$ROOT/CODENAME")" "$NOTES" <<'PY'
import json, sys, datetime
path, v, codename, notes = sys.argv[1:5]
try:
    hist = json.load(open(path))
except Exception:
    hist = []
hist = [h for h in hist if str(h.get("version")) != v]
hist.insert(0, {"version": v, "codename": codename,
                "date": datetime.date.today().strftime("%B %-d, %Y"),
                "notes": open(notes).read().strip()})
json.dump(hist[:30], open(path, "w"), indent=1)
json.dump(hist[0], open(path.replace("history.json", "latest.json"), "w"), indent=1)
PY

# flat repository: computers use  URIs: https://shepherdos.shepherdsyncs.com/  Suites: updates/
# so package paths in Packages are relative to the site root (updates/<file>.deb)
cd "$R/.."
apt-ftparchive packages updates > updates/Packages
cd "$R"
gzip -9nkf Packages
# shepherdos.shepherdsyncs.com/offline-update always downloads the newest update file
python3 - "$ROOT/site/vercel.json" "$(ls "$R"/shepherdos-desktop_*.deb | sort -V | tail -1 | xargs basename)" <<'PY'
import json, sys
path, deb = sys.argv[1:3]
cfg = json.load(open(path))
cfg["redirects"] = [r for r in cfg.get("redirects", []) if r.get("source") != "/offline-update"]
cfg["redirects"].append({"source": "/offline-update", "destination": "/updates/" + deb, "permanent": False})
json.dump(cfg, open(path, "w"), indent=2)
PY
apt-ftparchive -o APT::FTPArchive::Release::Origin=ShepherdOS -o APT::FTPArchive::Release::Label="ShepherdOS updates" \
  -o APT::FTPArchive::Release::Suite=updates -o APT::FTPArchive::Release::Description="ShepherdOS updates" release . > Release.tmp
mv Release.tmp Release
rm -f InRelease Release.gpg
gpg --batch --yes -u "$KEY" --clearsign -o InRelease Release
gpg --batch --yes -u "$KEY" -abs -o Release.gpg Release
echo "Published ShepherdOS $V in site/updates. Commit and push to put it online."
