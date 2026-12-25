#!/bin/sh
# Builds the shepherdos-desktop package: every ShepherdOS file (apps, themes,
# settings) plus the setup script, so installed computers can be updated.
#   updates/build-deb.sh <version> [output-dir]
set -e
ROOT=$(cd "$(dirname "$0")/.." && pwd)
V="$1"; OUT="${2:-$ROOT/updates/out}"
[ -n "$V" ] || { echo "usage: $0 <version> [output-dir]"; exit 1; }
C=$(cat "$ROOT/CODENAME")
SRC="$ROOT/os/config/includes.chroot_after_packages"
W=$(mktemp -d); P="$W/pkg"
mkdir -p "$P/DEBIAN" "$OUT"

# /usr files go in as they are; /etc files are kept as defaults under /usr and
# copied into place by postinst (so updates never stop to ask about config files)
cp -a "$SRC/." "$P/"
mkdir -p "$P/usr/share/shepherdos/defaults"
mv "$P/etc" "$P/usr/share/shepherdos/defaults/etc"
rm -rf "$P/usr/share/shepherdos/defaults/etc/calamares"     # installer-only
rm -f "$P/usr/share/shepherdos/defaults/etc/xdg/autostart/shepherdos-live-nolock.desktop"
find "$P" -name __pycache__ -prune -exec rm -rf {} +
# Broadcom wl driver for the kernels ShepherdOS has shipped (built by the ISO's
# 8900-broadcom-wl hook), so computers without internet get Wi-Fi from an update file
if [ -d "$ROOT/updates/wl" ]; then
  for k in "$ROOT"/updates/wl/*/; do
    kv=$(basename "$k"); mkdir -p "$P/usr/lib/shepherdos/wl/$kv"
    xz -dc "$k/wl.ko.xz" > "$P/usr/lib/shepherdos/wl/$kv/wl.ko"
    cp "$k/depends" "$k/LICENSE" "$P/usr/lib/shepherdos/wl/$kv/" 2>/dev/null || true
  done
  install -m 755 "$ROOT/updates/wl/sign-file" "$P/usr/lib/shepherdos/sign-file"
fi
echo "$V" > "$P/usr/share/shepherdos/version"
echo "$C" > "$P/usr/share/shepherdos/codename"

# Debian packages ShepherdOS uses, from the ISO package list. Recommends, so a
# new version that adds an app installs it; leaves out live-USB/installer pieces
# and boot loader packages (those are set up once, by the installer).
RECS=$(grep -vE '^\s*(#|$)' "$ROOT/os/config/package-lists/shepherdos.list.chroot" \
  | grep -vE '^(live-|calamares|shim-|grub-|mokutil|efibootmgr|linux-image)' | tr '\n' ' ' | sed 's/ *$//; s/ /, /g')

SIZE=$(du -sk "$P" | cut -f1)
cat > "$P/DEBIAN/control" <<CTL
Package: shepherdos-desktop
Version: $V
Architecture: amd64
Maintainer: ShepherdSyncs <updates@shepherdsyncs.com>
Installed-Size: $SIZE
Depends: python3, python3-pyqt6, libnotify-bin, policykit-1 | pkexec, apt
Recommends: $RECS
Section: misc
Priority: optional
Homepage: https://shepherdos.shepherdsyncs.com
Description: ShepherdOS $V ($C) desktop
 ShepherdOS apps (ShepherdPresents, ShepherdStream, ShepherdSyncs, Drivers,
 Updates), themes, settings and system setup.
CTL

cat > "$P/DEBIAN/postinst" <<'PI'
#!/bin/sh
set -e
if [ "$1" = configure ]; then
  D=/usr/share/shepherdos/defaults/etc
  OLDSPLASH=$(md5sum /usr/share/plymouth/themes/shepherdos/shepherdos.script 2>/dev/null || true)
  OLDGRUB=$(cat /etc/default/grub.d/shepherdos.cfg 2>/dev/null | md5sum)
  cp -a "$D/." /etc/
  # skel only affects new accounts; keep the live-USB-only entry out of installed systems
  [ -d /run/live/medium ] || rm -f /etc/xdg/autostart/shepherdos-live-nolock.desktop
  NEWGRUB=$(cat /etc/default/grub.d/shepherdos.cfg 2>/dev/null | md5sum)
  [ "$OLDSPLASH" = "$(md5sum /usr/share/plymouth/themes/shepherdos/shepherdos.script 2>/dev/null || true)" ] || export SHEPHERDOS_SPLASH_CHANGED=1
  /usr/lib/shepherdos/apply-config || true
  if [ "$OLDGRUB" != "$NEWGRUB" ] && [ -d /boot/grub ] && [ ! -d /run/live/medium ] && command -v update-grub >/dev/null; then
    update-grub >/dev/null 2>&1 || true
  fi
fi
exit 0
PI
chmod 755 "$P/DEBIAN/postinst"
DEB="$OUT/shepherdos-desktop_${V}_amd64.deb"
dpkg-deb --root-owner-group -Zxz --build "$P" "$DEB" >/dev/null
rm -rf "$W"
echo "$DEB"
