#!/bin/bash
# Regenerates every ShepherdOS brand image from branding/ (logo.svg, wallpaper.svg, icons/*.svg).
# Needs rsvg-convert, ImageMagick and python3-pil; fonts Inter and Montserrat installed. Version text: $1 (e.g. '0.5 "Numbers"').
set -e
VER="${1:?usage: make-brand-assets.sh '0.5 \"Numbers\"'}"
R="$(cd "$(dirname "$0")/.." && pwd)"; B="$R/branding"; C="$R/os/config"; I="$C/includes.chroot_after_packages"
W=$(mktemp -d); trap 'rm -rf "$W"' EXIT
cp "$B/logo.svg" "$B/wallpaper.svg" "$W/"
rsvg-convert -w 3840 -h 2160 "$W/wallpaper.svg" -o "$W/wallpaper.png"
cat > "$W/wordmark.svg" <<SVG
<svg xmlns="http://www.w3.org/2000/svg" width="760" height="160" viewBox="0 0 760 160">
  <image href="logo.svg" x="0" y="8" width="144" height="144"/>
  <text x="172" y="106" font-family="Montserrat" font-weight="700" font-size="76" fill="#ffffff" letter-spacing="-1">Shepherd<tspan font-weight="400" fill="#38C6D7">OS</tspan></text>
</svg>
SVG
cat > "$W/splash.svg" <<SVG
<svg xmlns="http://www.w3.org/2000/svg" width="1920" height="1080" viewBox="0 0 1920 1080">
  <image href="wallpaper.png" width="1920" height="1080"/>
  <rect width="1920" height="1080" fill="#050f14" opacity="0.55"/>
  <image href="wordmark.svg" x="580" y="250" width="760" height="160"/>
  <text x="960" y="460" text-anchor="middle" font-family="Inter" font-size="28" fill="#D4A843">$VER</text>
</svg>
SVG
rsvg-convert "$W/wordmark.svg" -o "$W/wordmark.png"
rsvg-convert "$W/splash.svg" -o "$W/splash.png"
# desktop, login, installed-system GRUB
convert "$W/wallpaper.png" -resize 3840x2160 "$I/usr/share/backgrounds/shepherdos/default.png"
convert "$W/splash.png" "$I/usr/share/shepherdos/splash-1920.png"
cp "$W/wordmark.png" "$I/usr/share/shepherdos/wordmark.png"
cp "$B/logo.svg" "$I/usr/share/shepherdos/logo.svg"; rsvg-convert -w 256 "$B/logo.svg" -o "$I/usr/share/shepherdos/logo-256.png"
cp "$I/usr/share/shepherdos/logo-256.png" "$I/usr/share/pixmaps/shepherdos-logo.png"
# icons
for name in shepherdos-logo:$B/logo.svg shepherdpresents:$B/icons/shepherdpresents.svg shepherdstream:$B/icons/shepherdstream.svg shepherdos-drivers:$B/icons/shepherdos-drivers.svg shepherdos-updates:$B/icons/shepherdos-updates.svg; do
  n=${name%%:*}; f=${name#*:}
  cp "$f" "$I/usr/share/icons/hicolor/scalable/apps/$n.svg"
  for s in 48 128 256; do rsvg-convert -w $s -h $s "$f" -o "$I/usr/share/icons/hicolor/${s}x${s}/apps/$n.png"; done
done
# live boot menus
convert "$W/splash.png" "$C/bootloaders/grub-pc/splash.png"
for d in syslinux_common isolinux; do convert "$W/splash.png" -resize 640x480! "$C/bootloaders/$d/splash.png"; done
# boot splash (Plymouth)
P="$I/usr/share/plymouth/themes/shepherdos"
rsvg-convert -w 160 -h 160 "$B/logo.svg" -o "$P/logo.png"
cat > "$W/pw.svg" <<'SVG'
<svg xmlns="http://www.w3.org/2000/svg" width="440" height="70"><text x="220" y="52" text-anchor="middle" font-family="Montserrat" font-weight="700" font-size="44" fill="#ffffff">Shepherd<tspan font-weight="400" fill="#38C6D7">OS</tspan></text></svg>
SVG
rsvg-convert "$W/pw.svg" -o "$P/wordmark.png"
python3 - "$P/dot.png" <<'PY'
import sys
from PIL import Image, ImageDraw
im = Image.new("RGBA", (14, 14), (0, 0, 0, 0)); ImageDraw.Draw(im).ellipse((1, 1, 12, 12), fill=(56, 198, 215, 255)); im.save(sys.argv[1])
PY
# installer
A="$I/etc/calamares/branding/shepherdos-assets"
cp "$I/usr/share/shepherdos/logo-256.png" "$A/logo.png"
convert "$W/splash.png" -resize 800x450 "$A/welcome.png"
python3 - "$W/wallpaper.png" "$A" <<'PY'
import sys
from PIL import Image, ImageDraw, ImageFont
wp, A = sys.argv[1], sys.argv[2]
base = Image.blend(Image.open(wp).convert("RGB").resize((800, 440)), Image.new("RGB", (800, 440), (5, 15, 20)), 0.55)
import subprocess
mf = subprocess.run(["fc-match", "-f", "%{file}", "Montserrat:bold"], capture_output=True, text=True).stdout
h = ImageFont.truetype(mf, 36)
try: h.set_variation_by_axes([700])
except Exception: pass
b = ImageFont.truetype("/usr/share/fonts/opentype/inter/Inter-Regular.otf", 20)
slides = [("Welcome to ShepherdOS", "A calm, simple computer for churches, ministries and families."),
          ("Everything you need", "ShepherdSyncs, Chromium web browser, office suite and an App Store."),
          ("ShepherdPresents", "Lyrics, scripture and announcements on the big screen, built in."),
          ("ShepherdStream", "Livestream your service with phones as cameras. Almost done installing!")]
for i, (t, s) in enumerate(slides, 1):
    im = base.copy(); d = ImageDraw.Draw(im)
    d.text((400, 188), t, font=h, fill=(255, 255, 255), anchor="mm"); d.text((400, 246), s, font=b, fill=(56, 198, 215), anchor="mm")
    im.save(f"{A}/slide{i}.png")
PY
# ShepherdPresents gets the wallpaper as a background, named for ShepherdSyncs
convert "$W/wallpaper.png" -resize 1920x1080 -quality 88 "$I/usr/share/shepherdpresents/backgrounds/ShepherdSyncs Teal.jpg"
echo "Brand assets rebuilt for $VER"
