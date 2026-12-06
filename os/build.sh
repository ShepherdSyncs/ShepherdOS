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
lb clean
lb config   # re-reads the saved config in config/ and marks it ready
lb build
mv ShepherdOS-*-amd64.hybrid.iso ShepherdOS.iso
sha256sum ShepherdOS.iso > ShepherdOS.iso.sha256
