#!/usr/bin/env python3
"""Builds the ShepherdOS-Dark and ShepherdOS-Light GTK/Xfwm themes from Orchis (GPL-3.0) in the
ShepherdSyncs colors. Usage: make-gtk-themes.py <extracted orchis /usr/share/themes> <output themes dir>"""
import os, re, shutil, subprocess, sys

SRC, OUT = sys.argv[1], sys.argv[2]

def tint(v):  # neutral grey -> ShepherdSyncs deep teal of similar brightness
    return "#%02x%02x%02x" % (min(255, round(v * 0.33)), min(255, round(v * 1.02)), min(255, round(v * 1.22)))

def recolor_dark(t):
    t = re.sub(r"#3281ea", "#2fa4b5", t, flags=re.I)
    t = re.sub(r"rgba\(50,\s*129,\s*234", "rgba(47, 164, 181", t)
    def grey(m):
        h = m.group(1)
        r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
        if r == g == b and 0x12 <= r <= 0x70:
            return tint(r)
        return m.group(0)
    return re.sub(r"#([0-9a-fA-F]{6})\b", grey, t)

def recolor_light(t):
    t = re.sub(r"#1a73e8", "#0086a8", t, flags=re.I)
    t = re.sub(r"rgba\(26,\s*115,\s*232", "rgba(0, 134, 168", t)
    return t

for src_name, dst_name, fn in (("Orchis-Dark", "ShepherdOS-Dark", recolor_dark), ("Orchis-Light", "ShepherdOS-Light", recolor_light)):
    dst = os.path.join(OUT, dst_name)
    shutil.rmtree(dst, ignore_errors=True)
    shutil.copytree(os.path.join(SRC, src_name), dst, symlinks=True,
                    ignore=shutil.ignore_patterns("gnome-shell", "cinnamon", "metacity-1", "plank"))
    for root, _, files in os.walk(dst):
        for f in files:
            p = os.path.join(root, f)
            if os.path.islink(p):
                continue
            if f.endswith((".css", ".svg", ".xpm", "gtkrc", ".rc", "themerc", ".theme", ".xml")):
                with open(p, encoding="utf-8", errors="surrogateescape") as fh:
                    t = fh.read()
                t2 = fn(t).replace(src_name, dst_name)
                if f == "index.theme":
                    t2 = re.sub(r"(?m)^Name=.*", f"Name={dst_name}", t2)
                    t2 = re.sub(r"(?m)^Comment=.*", "Comment=ShepherdOS theme in the ShepherdSyncs colors (based on Orchis, GPL-3.0)", t2)
                if t2 != t:
                    with open(p, "w", encoding="utf-8", errors="surrogateescape") as fh:
                        fh.write(t2)
            elif f.endswith(".png"):
                # shift Orchis blue to ShepherdSyncs teal; greys are untouched by a hue shift
                subprocess.run(["convert", p, "-modulate", "100,100,84", p], check=True)
    with open(os.path.join(dst, "NOTICE"), "w") as fh:
        fh.write("Based on the Orchis theme by vinceliuice (https://github.com/vinceliuice/Orchis-theme), GPL-3.0.\n"
                 "Recolored for ShepherdOS in the ShepherdSyncs color scheme.\n")
print("built")
