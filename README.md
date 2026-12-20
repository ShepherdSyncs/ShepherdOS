# ShepherdOS

A calm, modern computer for churches. ShepherdOS is a free desktop operating system for church offices, ministries and families, built on Debian 13 with a Mac-style desktop and **ShepherdSyncs built in**.

Website: https://shepherdos.shepherdsyncs.com

## Download

Get the latest ISO from [Releases](https://github.com/ShepherdSyncs/ShepherdOS/releases).

| | |
|---|---|
| Version | 0.5 "Numbers" (early preview) |
| File | ShepherdOS-0.5.iso (2.1 GB) |
| SHA-256 | [ShepherdOS-0.5.iso.sha256](https://github.com/ShepherdSyncs/ShepherdOS/releases/download/v0.5/ShepherdOS-0.5.iso.sha256) |
| Needs | 64-bit PC, 4 GB memory, 20 GB disk |

## What's in this repository

- `site/`: the website at shepherdos.shepherdsyncs.com (static HTML, deployed by Vercel)
- `os/`: the live-build configuration that produces the ISO (`sudo ./os/build.sh`). GitHub Actions builds it and attaches it to a Release whenever a `v*` tag is pushed
- `apps/shepherdsyncs/`: the built-in ShepherdSyncs desktop app (Python + Qt WebEngine)
- `cam/`: ShepherdStream Camera, the phone camera web app at cam.shepherdsyncs.com (deployed by Vercel)
- `branding/`: logo, wallpaper and icon source art, and `colors.md`: the ShepherdSyncs color scheme ShepherdOS uses
- `tools/`: rebuild the themes (`make-gtk-themes.py`) and brand images (`make-brand-assets.sh`)

## ShepherdPresents

Worship presentation software built into ShepherdOS (new in 0.3):

- Song library with sections and song order, optional CCLI Song # and license number shown on slides when entered, SongSelect lyrics (.txt) import, and a CCLI usage report
- Bible lookup in KJV, WEB and YLT (all public domain), e.g. `John 3:16-18`, `Ps 23`, `Rom 8:28, 31`
- Three screens: the operator's computer (live and next previews, stage messages), the full-screen audience output, and a confidence monitor for the stage (current and next lyrics, clock, service timer, messages)
- Still and moving backgrounds, your own pictures and videos, looping announcement slides
- Comes with 12 public-domain hymns, 7 original backgrounds and 2 original motion loops

Source: `os/config/includes.chroot_after_packages/usr/lib/shepherdpresents/` (Python + Qt 6). Data: `.../usr/share/shepherdpresents/`.

Questions: info@shepherdsyncs.com

## ShepherdStream

Livestream studio built into ShepherdOS (new in 0.4):

- Phones become cameras through the ShepherdStream Camera web app (`cam/`, at cam.shepherdsyncs.com). Phones and studio find each other through a Supabase Realtime channel (project "ShepherdStream"); video goes directly over WebRTC on the local network.
- Preview/program switching with cuts and fades, lower thirds, logo, title card, USB cameras and window capture (e.g. the ShepherdPresents output), audio mixer with USB audio inputs and phone mics
- Streams to YouTube, Facebook and any RTMP server at once (FFmpeg, H.264/AAC), and records to `~/Videos/ShepherdStream`
- Source: `os/config/includes.chroot_after_packages/usr/lib/shepherdstream/` (Python aiohttp server + studio page opened in Chromium)

## Also in 0.4

- Chromium is the built-in browser; "Install Google Chrome" adds Google's repository and installs Chrome
- Drivers & Hardware: hardware is checked at every boot for missing drivers and firmware (including NVIDIA and Broadcom Wi-Fi) with one-click installs
- NetworkManager runs wired and Wi-Fi connections from boot

## Colors (0.5)

ShepherdOS uses the ShepherdSyncs color scheme throughout: the desktop theme (ShepherdOS-Dark, with a ShepherdOS-Light option in Appearance), boot screens, login, installer, dock, and every built-in app. See `branding/colors.md`.
