"""ShepherdStream studio: a small local web server that hosts the studio screen (opened in Chromium as an
app window) and turns the program feed into a livestream and a recording with FFmpeg."""
import asyncio
import datetime as dt
import json
import os
import re
import secrets
import shutil
import signal
import socket
import subprocess
import sys

from aiohttp import WSMsgType, web

HERE = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(HERE, "static")
CONF_DIR = os.path.join(os.environ.get("XDG_CONFIG_HOME", os.path.expanduser("~/.config")), "shepherdstream")
SETTINGS = os.path.join(CONF_DIR, "settings.json")
LOGO = os.path.join(CONF_DIR, "logo.png")
BACKGROUNDS = os.environ.get("SS_BACKGROUNDS", "/usr/share/shepherdpresents/backgrounds")
PRESENTS_SHARE = os.path.dirname(BACKGROUNDS)
# The studio's code is written here so ShepherdPresents on this computer can link to it by itself.
STUDIO_FILE = os.path.join(CONF_DIR, "studio.json")

DEFAULTS = {
    "church_name": "",
    "quality": "720",                 # 720 or 1080
    "video_kbps": 4500,
    "destinations": {
        "youtube": {"enabled": False, "key": ""},
        "facebook": {"enabled": False, "key": ""},
        "custom": {"enabled": False, "url": "", "key": ""},
    },
    "record_dir": os.path.join(os.path.expanduser("~"), "Videos", "ShepherdStream"),
    "lower_third_style": "dark",
    "logo_corner": "top-right",
    "title_text": "Our service will begin shortly",
    "title_background": "ShepherdSyncs Teal.jpg",
}

RTMP = {
    "youtube": "rtmps://a.rtmps.youtube.com:443/live2/{key}",
    "facebook": "rtmps://live-api-s.facebook.com:443/rtmp/{key}",
}


def load_settings():
    s = json.loads(json.dumps(DEFAULTS))
    try:
        with open(SETTINGS) as f:
            saved = json.load(f)
        for k, v in saved.items():
            if k == "destinations" and isinstance(v, dict):
                for d, dv in v.items():
                    s["destinations"].setdefault(d, {}).update(dv)
            else:
                s[k] = v
    except (OSError, ValueError):
        pass
    return s


def save_settings(s):
    os.makedirs(CONF_DIR, exist_ok=True)
    tmp = SETTINGS + ".tmp"
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        json.dump(s, f, indent=1)
    os.replace(tmp, SETTINGS)


def destination_urls(s):
    out = []
    d = s["destinations"]
    for name in ("youtube", "facebook"):
        if d.get(name, {}).get("enabled") and d[name].get("key", "").strip():
            out.append((name, RTMP[name].format(key=d[name]["key"].strip())))
    c = d.get("custom", {})
    if c.get("enabled") and c.get("url", "").strip():
        url = c["url"].strip().rstrip("/")
        if c.get("key", "").strip():
            url += "/" + c["key"].strip()
        out.append(("custom", url))
    return out


def redact(text):
    return re.sub(r"(rtmps?://[^/\s]+/[^/\s]+/)[^\s|\]]+", r"\1••••", text)


class Output:
    """One FFmpeg process fed by WebM/MP4 chunks from the studio's MediaRecorder."""

    def __init__(self, kind, settings, mime, ws):
        self.kind, self.settings, self.mime, self.ws = kind, settings, mime, ws
        self.proc = None
        self.file = None
        self.errors = []
        self.started = None

    def command(self):
        s = self.settings
        h = 1080 if str(s.get("quality")) == "1080" else 720
        w = 1920 if h == 1080 else 1280
        base = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-stats", "-stats_period", "1",
                "-fflags", "+genpts+discardcorrupt", "-thread_queue_size", "1024", "-i", "pipe:0"]
        if self.kind == "record":
            os.makedirs(os.path.expanduser(s["record_dir"]), exist_ok=True)
            stamp = dt.datetime.now().strftime("%Y-%m-%d %H-%M")
            ext = "mp4" if "mp4" in self.mime or "avc1" in self.mime or "h264" in self.mime else "mkv"
            self.file = os.path.join(os.path.expanduser(s["record_dir"]), f"Service {stamp}.{ext}")
            n = 2
            while os.path.exists(self.file):
                self.file = os.path.join(os.path.expanduser(s["record_dir"]), f"Service {stamp} ({n}).{ext}"); n += 1
            extra = ["-movflags", "+faststart"] if ext == "mp4" else []
            # The recording keeps the studio's own encoding: no quality loss, very little CPU.
            audio = ["-c:a", "aac", "-b:a", "192k"] if ext == "mp4" else ["-c:a", "copy"]   # AAC plays in every editor
            return base + ["-map", "0:v", "-map", "0:a?", "-c:v", "copy"] + audio + extra + [self.file]
        urls = destination_urls(s)
        if not urls:
            raise ValueError("Turn on at least one destination in Settings, and enter its stream key.")
        kbps = int(s.get("video_kbps") or (6000 if h == 1080 else 4500))
        tee = "|".join(f"[f=flv:onfail=ignore:flvflags=no_duration_filesize]{u}" for _, u in urls)
        return base + [
            "-map", "0:v", "-map", "0:a",
            "-vf", f"fps=30,scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,format=yuv420p",
            "-c:v", "libx264", "-preset", "veryfast", "-tune", "zerolatency", "-profile:v", "high",
            "-b:v", f"{kbps}k", "-maxrate", f"{kbps}k", "-bufsize", f"{kbps * 2}k", "-g", "60", "-keyint_min", "60", "-sc_threshold", "0",
            "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2",
            "-f", "tee", tee]

    async def start(self):
        cmd = self.command()
        self.proc = await asyncio.create_subprocess_exec(*cmd, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.DEVNULL,
                                                         stderr=asyncio.subprocess.PIPE)
        self.started = dt.datetime.now()
        asyncio.ensure_future(self.watch())
        names = [n for n, _ in destination_urls(self.settings)] if self.kind == "stream" else []
        await self.status(state="starting", destinations=names, file=self.file)

    async def status(self, **kw):
        try:
            await self.ws.send_json({"type": "status", "kind": self.kind, **kw})
        except Exception:
            pass

    async def watch(self):
        buf = b""
        while True:
            chunk = await self.proc.stderr.read(512)
            if not chunk:
                break
            buf += chunk
            parts = re.split(rb"[\r\n]", buf)
            buf = parts.pop()
            for line in parts:
                line = line.decode(errors="replace").strip()
                if not line:
                    continue
                m = re.search(r"frame=\s*(\d+).*?fps=\s*([\d.]+).*?time=\s*([\d:.-]+).*?bitrate=\s*([\d.]+\w+/s|N/A).*?speed=\s*([\d.]+x|N/A)", line)
                m2 = re.search(r"size=\s*(\S+).*?time=\s*([\d:.-]+).*?bitrate=\s*(\S+)", line)
                if m:
                    await self.status(state="running", fps=float(m.group(2)), time=m.group(3), bitrate=m.group(4), speed=m.group(5))
                elif m2:
                    await self.status(state="running", time=m2.group(2), bitrate=m2.group(3), size=m2.group(1))
                else:
                    msg = redact(line)
                    self.errors.append(msg)
                    await self.status(state="warning", message=msg)
        code = await self.proc.wait()
        await self.status(state="stopped", code=code, file=self.file,
                          message=(None if code == 0 else (self.errors[-1] if self.errors else f"FFmpeg stopped (code {code})")))

    def write(self, data):
        if self.proc and self.proc.stdin and not self.proc.stdin.is_closing():
            self.proc.stdin.write(data)

    async def stop(self):
        if not self.proc:
            return
        try:
            if self.proc.stdin and not self.proc.stdin.is_closing():
                await self.proc.stdin.drain()
                self.proc.stdin.close()
            await asyncio.wait_for(self.proc.wait(), 20)
        except (asyncio.TimeoutError, ConnectionResetError, BrokenPipeError):
            self.proc.send_signal(signal.SIGINT)
            try:
                await asyncio.wait_for(self.proc.wait(), 5)
            except asyncio.TimeoutError:
                self.proc.kill()


def make_app(token):
    app = web.Application(client_max_size=20 * 1024 * 1024)

    def check(req):
        if req.query.get("t") != token and req.headers.get("X-SS-Token") != token:
            raise web.HTTPForbidden(text="Open ShepherdStream from the ShepherdOS menu.")

    async def index(req):
        check(req)
        with open(os.path.join(STATIC, "index.html"), encoding="utf-8") as f:
            html = f.read().replace("__TOKEN__", token)
        return web.Response(text=html, content_type="text/html", headers={"Cache-Control": "no-store"})

    async def get_settings(req):
        check(req)
        s = load_settings()
        s["ffmpeg"] = bool(shutil.which("ffmpeg"))
        s["backgrounds"] = sorted(f for f in os.listdir(BACKGROUNDS) if f.lower().endswith((".jpg", ".png"))) if os.path.isdir(BACKGROUNDS) else []
        s["has_logo"] = os.path.exists(LOGO)
        return web.json_response(s)

    async def put_settings(req):
        check(req)
        body = await req.json()
        s = load_settings()
        for k in DEFAULTS:
            if k in body:
                s[k] = body[k]
        save_settings(s)
        return web.json_response({"ok": True})

    async def put_logo(req):
        check(req)
        data = await req.read()
        os.makedirs(CONF_DIR, exist_ok=True)
        if not data:
            if os.path.exists(LOGO):
                os.remove(LOGO)
        else:
            with open(LOGO, "wb") as f:
                f.write(data)
        return web.json_response({"ok": True})

    async def get_logo(req):
        check(req)
        if not os.path.exists(LOGO):
            raise web.HTTPNotFound()
        return web.FileResponse(LOGO, headers={"Cache-Control": "no-store"})

    async def background(req):
        name = os.path.basename(req.match_info["name"])
        p = os.path.join(BACKGROUNDS, name)
        if not os.path.exists(p):
            raise web.HTTPNotFound()
        return web.FileResponse(p)

    async def presents_asset(req):
        # ShepherdPresents' built-in backgrounds and loops, served from here so the program picture stays same-origin
        kind = req.match_info["kind"]
        if kind not in ("backgrounds", "loops"):
            raise web.HTTPNotFound()
        p = os.path.join(PRESENTS_SHARE, kind, os.path.basename(req.match_info["name"]))
        if not os.path.isfile(p):
            raise web.HTTPNotFound()
        return web.FileResponse(p)

    async def studio_code(req):
        check(req)
        body = await req.json()
        code = re.sub(r"[^A-Z0-9]", "", str(body.get("code", "")).upper())[:16]
        os.makedirs(CONF_DIR, exist_ok=True)
        tmp = STUDIO_FILE + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump({"code": code, "pid": os.getpid()}, f)
        os.replace(tmp, STUDIO_FILE)
        return web.json_response({"ok": True})

    async def open_folder(req):
        check(req)
        d = os.path.expanduser(load_settings()["record_dir"])
        os.makedirs(d, exist_ok=True)
        subprocess.Popen(["xdg-open", d], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return web.json_response({"ok": True})

    async def output_ws(req):
        check(req)
        ws = web.WebSocketResponse(max_msg_size=32 * 1024 * 1024, heartbeat=20)
        await ws.prepare(req)
        out = None
        try:
            async for msg in ws:
                if msg.type == WSMsgType.TEXT:
                    m = json.loads(msg.data)
                    if m.get("type") == "start":
                        try:
                            out = Output(m.get("kind", "stream"), load_settings(), m.get("mime", "video/webm"), ws)
                            await out.start()
                        except (ValueError, OSError) as e:
                            await ws.send_json({"type": "status", "kind": m.get("kind"), "state": "error", "message": str(e)})
                            out = None
                    elif m.get("type") == "stop" and out:
                        await out.stop()
                        out = None
                elif msg.type == WSMsgType.BINARY and out:
                    out.write(msg.data)
                    try:
                        await out.proc.stdin.drain()
                    except (ConnectionResetError, BrokenPipeError):
                        pass
        finally:
            if out:
                await out.stop()
        return ws

    app.router.add_get("/", index)
    app.router.add_get("/api/settings", get_settings)
    app.router.add_post("/api/settings", put_settings)
    app.router.add_post("/api/logo", put_logo)
    app.router.add_get("/api/logo", get_logo)
    app.router.add_post("/api/open-recordings", open_folder)
    app.router.add_get("/backgrounds/{name}", background)
    app.router.add_get("/presents-assets/{kind}/{name}", presents_asset)
    app.router.add_post("/api/studio-code", studio_code)
    app.router.add_get("/ws/output", output_ws)
    app.router.add_static("/static/", STATIC, append_version=False)
    return app


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


def browser():
    for b in ("chromium", "google-chrome", "google-chrome-stable", "chromium-browser"):
        if shutil.which(b):
            return b
    return None


async def run(open_window=True, port=None):
    token = os.environ.get("SS_TOKEN") or secrets.token_urlsafe(18)
    port = port or int(os.environ.get("SS_PORT", 0)) or free_port()
    runner = web.AppRunner(make_app(token))
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", port).start()
    url = f"http://127.0.0.1:{port}/?t={token}"
    print(f"ShepherdStream studio at {url}", flush=True)
    if not open_window:
        await asyncio.Event().wait()
        return
    b = browser()
    if not b:
        print("Chromium isn't installed.", file=sys.stderr); return
    profile = os.path.join(CONF_DIR, "browser")
    proc = await asyncio.create_subprocess_exec(
        b, f"--app={url}", f"--user-data-dir={profile}", "--class=ShepherdStream", "--name=ShepherdStream",
        "--no-first-run", "--no-default-browser-check", "--start-maximized",
        "--autoplay-policy=no-user-gesture-required",
        # keep the program feed running even when the window is covered or minimized
        "--disable-background-timer-throttling", "--disable-renderer-backgrounding", "--disable-backgrounding-occluded-windows",
        # find phones on the local network by address, not by hidden .local names
        "--disable-features=WebRtcHideLocalIpsWithMdns,CalculateNativeWinOcclusion",
    )
    await proc.wait()
    await runner.cleanup()


def main():
    open_window = "--no-window" not in sys.argv
    try:
        asyncio.run(run(open_window))
    except KeyboardInterrupt:
        pass
