#!/bin/sh
# Builds the ShepherdOS ISO. Run on Debian 13 (or Ubuntu 24.04 with Debian's live-build 20250814+) as root.
set -e
cd "$(dirname "$0")"
GRUB_VER=2.12-9+deb13u4
for p in grub-pc grub-pc-bin; do
  [ -f config/packages.binary/${p}_${GRUB_VER}_amd64.deb ] || \
    curl -fsSL -o config/packages.binary/${p}_${GRUB_VER}_amd64.deb \
      http://deb.debian.org/debian/pool/main/g/grub2/${p}_${GRUB_VER}_amd64.deb
done
# Version: VERSION env (the workflow's input) or the VERSION file
ROOT=$(cd .. && pwd)
V="${VERSION:-$(cat "$ROOT/VERSION")}"; C=$(cat "$ROOT/CODENAME")
echo "Building ShepherdOS $V ($C)"
sed -i "s/^LB_IMAGE_NAME=.*/LB_IMAGE_NAME=\"ShepherdOS-$V\"/" config/common
sed -i "s/^LB_ISO_VOLUME=.*/LB_ISO_VOLUME=\"ShepherdOS $V\"/" config/binary
mkdir -p config/includes.chroot_after_packages/usr/share/shepherdos
echo "$V" > config/includes.chroot_after_packages/usr/share/shepherdos/version
echo "$C" > config/includes.chroot_after_packages/usr/share/shepherdos/codename
# the same update package installed computers get, so the ISO and updates match
mkdir -p config/packages.chroot
rm -f config/packages.chroot/shepherdos-desktop_*.deb
"$ROOT/updates/build-deb.sh" "$V" config/packages.chroot

lb clean
lb config   # re-reads the saved config in config/ and marks it ready
lb build
mv ShepherdOS-*-amd64.hybrid.iso ShepherdOS.iso
sha256sum ShepherdOS.iso > ShepherdOS.iso.sha256
