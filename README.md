# ShepherdOS

A calm, modern computer for churches. ShepherdOS is a free desktop operating system for church offices, ministries and families, built on Debian 13 with a Mac-style desktop and **ShepherdSyncs built in**.

Website: https://shepherdos.shepherdsyncs.com

## Download

Get the latest ISO from [Releases](https://github.com/ShepherdSyncs/ShepherdOS/releases).

| | |
|---|---|
| Version | 0.2 "Genesis" (early preview) |
| File | ShepherdOS-0.2.iso (2.1 GB) |
| SHA-256 | [ShepherdOS-0.2.iso.sha256](https://github.com/ShepherdSyncs/ShepherdOS/releases/download/v0.2/ShepherdOS-0.2.iso.sha256) |
| Needs | 64-bit PC, 4 GB memory, 20 GB disk |

## What's in this repository

- `site/`: the website at shepherdos.shepherdsyncs.com (static HTML, deployed by Vercel)
- `os/`: the live-build configuration that produces the ISO (`sudo ./os/build.sh`). GitHub Actions builds it and attaches it to a Release whenever a `v*` tag is pushed
- `apps/shepherdsyncs/`: the built-in ShepherdSyncs desktop app (Python + Qt WebEngine)
- `branding/`: logo and wallpaper source art

## Coming next

**ShepherdPresents**: worship presentation software with song lyrics and CCLI numbers, Bible verses (KJV, WEB, YLT), dual-screen output, and media and announcements.

Questions: info@shepherdsyncs.com
