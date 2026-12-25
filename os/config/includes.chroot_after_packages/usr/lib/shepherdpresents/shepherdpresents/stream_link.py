"""Link to a ShepherdStream studio, so the livestream can show the lyrics and Bible verses on screen,
lower thirds and pictures sent from here.

ShepherdStream and its phone cameras meet on a channel named after the studio's phone code; this joins
the same channel (Supabase Realtime) and sends "presents" messages. The studio answers "presents-ack".
When ShepherdStream runs on this computer, its code is read from ~/.config/shepherdstream/studio.json."""
import asyncio
import json
import os
import random
import re
import threading
import time

from PyQt6.QtCore import QObject, pyqtSignal

try:
    import aiohttp
except ImportError:          # older installs: the link just isn't offered
    aiohttp = None

URL = "wss://cxerdjxnevhsxwjhtdoj.supabase.co/realtime/v1/websocket"
KEY = "sb_publishable_MgGGZAH9Kh93eGlukuQV8g_edGysqZU"


def clean_code(c):
    return re.sub(r"[^A-Z0-9]", "", str(c or "").upper())[:8]


def pretty_code(c):
    return c[:4] + "-" + c[4:] if len(c) > 4 else c


def lower_thirds_url(code, bg=None):
    """The web page that shows lyrics and lower thirds in OBS, vMix and other streaming apps."""
    return f"https://app.shepherdsyncs.com/presents/lower-thirds?code={code}" + (f"&bg={bg}" if bg else "")


def local_studio_code():
    """The phone code of a ShepherdStream studio running on this computer, if any."""
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    try:
        with open(os.path.join(base, "shepherdstream", "studio.json"), encoding="utf-8") as f:
            d = json.load(f)
        pid = int(d.get("pid") or 0)
        if pid and os.name == "posix":
            os.kill(pid, 0)          # is that ShepherdStream still open?
        code = clean_code(d.get("code"))
        return code if len(code) == 8 else ""
    except (OSError, ValueError, TypeError):
        return ""


class StreamLink(QObject):
    """status(dict): {"state": off|connecting|waiting|linked|error, "code": str, "studio": dict|None}"""
    status = pyqtSignal(dict)

    def __init__(self, name, ssl_context=None):
        super().__init__()
        self.available = aiohttp is not None
        self.name = name
        self.id = "presents-" + "".join(random.choice("abcdefghijklmnopqrstuvwxyz0123456789") for _ in range(8))
        self.ssl = ssl_context
        self.code = ""
        self.state = {"lyrics": None, "lower": None, "full": None}
        self.lib = []
        self.studio = None
        self.last_ack = 0
        self._loop = None
        self._task = None
        self._ws = None
        self._ref = 0
        self._join_ref = "1"
        self._thread = None
        self._cur = "off"

    # ---- called from the Qt thread
    def link(self, code):
        code = clean_code(code)
        if not self.available:
            self._emit("error"); return
        self._ensure_thread()
        self._loop.call_soon_threadsafe(self._restart, code)

    def unlink(self):
        if self._loop:
            self._loop.call_soon_threadsafe(self._restart, "")

    def update(self, **patch):
        changed = any(json.dumps(patch[k], sort_keys=True) != json.dumps(self.state.get(k), sort_keys=True) for k in patch)
        self.state.update(patch)
        if changed and self._loop:
            self._loop.call_soon_threadsafe(self._send_state, False)

    def library(self, items):
        self.lib = items
        if self._loop:
            self._loop.call_soon_threadsafe(self._send_state, True)

    @property
    def linked(self):
        return self._cur == "linked"

    @property
    def up(self):
        return self._cur in ("waiting", "linked")

    def stop(self):
        if self._loop:
            self._loop.call_soon_threadsafe(self._restart, "")
            time.sleep(0.3)
            self._loop.call_soon_threadsafe(self._loop.stop)

    # ---- the link's own thread
    def _ensure_thread(self):
        if self._thread:
            return
        ready = threading.Event()

        def run():
            self._loop = asyncio.new_event_loop()
            asyncio.set_event_loop(self._loop)
            ready.set()
            self._loop.run_forever()
        self._thread = threading.Thread(target=run, name="stream-link", daemon=True)
        self._thread.start()
        ready.wait(5)

    def _emit(self, state):
        self._cur = state
        self.status.emit({"state": state, "code": self.code, "studio": self.studio})

    def _restart(self, code):
        if self._task:
            self._send_raw_goodbye()
            self._task.cancel()
            self._task = None
        self.code, self.studio, self.last_ack = code, None, 0
        if len(code) != 8:
            self._emit("off"); return
        self._task = self._loop.create_task(self._run())

    def _topic(self):
        return "realtime:studio:" + self.code

    def _next_ref(self):
        self._ref += 1
        return str(self._ref)

    def _send(self, msg):
        ws = self._ws
        if ws is not None and not ws.closed:
            self._loop.create_task(ws.send_str(json.dumps(msg)))

    def _broadcast(self, event, payload):
        self._send({"topic": self._topic(), "event": "broadcast", "ref": self._next_ref(), "join_ref": self._join_ref,
                    "payload": {"type": "broadcast", "event": event, "payload": payload}})

    def _send_state(self, with_library):
        payload = {"from": self.id, "name": self.name, **self.state}
        if with_library:
            payload["library"] = self.lib
        self._broadcast("presents", payload)

    def _send_raw_goodbye(self):
        self._broadcast("presents", {"from": self.id, "name": self.name, "lyrics": None, "lower": None, "full": None})

    async def _run(self):
        backoff = 2
        while True:
            self._emit("connecting")
            try:
                async with aiohttp.ClientSession(trust_env=True) as session:
                    async with session.ws_connect(f"{URL}?apikey={KEY}&vsn=1.0.0", ssl=self.ssl, heartbeat=None,
                                                  timeout=aiohttp.ClientWSTimeout(ws_close=5)) as ws:
                        self._ws = ws
                        self._join_ref = self._next_ref()
                        self._send({"topic": self._topic(), "event": "phx_join", "ref": self._join_ref, "join_ref": self._join_ref,
                                    "payload": {"config": {"broadcast": {"ack": False, "self": False}, "presence": {"key": ""},
                                                           "postgres_changes": [], "private": False}}})
                        beat = self._loop.create_task(self._beat())
                        try:
                            async for msg in ws:
                                if msg.type != aiohttp.WSMsgType.TEXT:
                                    continue
                                self._on_message(json.loads(msg.data))
                        finally:
                            beat.cancel()
                            self._ws = None
            except asyncio.CancelledError:
                raise
            except Exception:  # network trouble: try again in a moment
                pass
            self._emit("error")
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 30)

    async def _beat(self):
        n = 0
        while True:
            await asyncio.sleep(5)
            n += 1
            if n % 5 == 0:
                self._send({"topic": "phoenix", "event": "heartbeat", "payload": {}, "ref": self._next_ref()})
            self._send_state(n % 12 == 0)       # the studio forgets a ShepherdPresents it hasn't heard from in 30 s
            if self.last_ack and time.time() - self.last_ack > 20 and self._cur == "linked":
                self.studio = None
                self._emit("waiting")

    def _on_message(self, m):
        ev, payload = m.get("event"), m.get("payload") or {}
        if ev == "phx_reply" and m.get("topic") == self._topic() and m.get("ref") == self._join_ref:
            if payload.get("status") == "ok":
                self._emit("waiting")
                self._send_state(True)
            return
        if ev != "broadcast":
            return
        inner_ev, inner = payload.get("event"), payload.get("payload") or {}
        if inner_ev == "presents-ack" and inner.get("to") == self.id:
            self.last_ack = time.time()
            self.studio = inner
            self._emit("linked")
        elif inner_ev == "studio-hello":
            self._send_state(True)
