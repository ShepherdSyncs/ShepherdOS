"""ShepherdPresents cloud: signing in to a church's ShepherdSyncs account and syncing.

Each person signs in as themselves; the computer gets a device token that only the
ShepherdPresents sync service accepts. Songs, services and media live in the church's
ShepherdSyncs account (shared with the website's Service Plan pages) and are cached here,
so a service still runs if the internet drops during worship.

Layout of the cache, per church:  <USER_DATA>/cloud/<church id>/
    songs/<uuid>.json          services/<uuid>.spservice       media/<uuid>.<ext>
    state.json  (what changed here and still has to be sent, and the last sync time)
"""
import datetime as dt
import json
import os
import re
import socket
import ssl
import threading
import time
import urllib.error
import urllib.request
import uuid

from . import model

API = os.environ.get("SP_CLOUD_API", "https://nzodqfzbowhyrnuauzzr.supabase.co/functions/v1/presents")
WEBSITE = "https://app.shepherdsyncs.com"
OFFLINE_DAYS = 14          # keep working without internet this long after the last successful check
UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)
SONG_NS = uuid.UUID("6f1d3a52-8c1e-4f4e-9a52-5e8b7f2c0d11")


class CloudError(Exception):
    def __init__(self, message, code="error", status=0):
        super().__init__(message)
        self.code, self.status = code, status


def _ssl_context():
    try:
        import certifi            # bundled in the Windows and Mac apps
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


_CTX = _ssl_context()


def call(action, token=None, timeout=30, **body):
    data = json.dumps({"action": action, **body}).encode()
    req = urllib.request.Request(API, data=data, method="POST",
                                 headers={"Content-Type": "application/json", "User-Agent": "ShepherdPresents"})
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=_CTX) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            j = json.loads(e.read() or b"{}")
        except ValueError:
            j = {}
        raise CloudError(j.get("error") or f"ShepherdSyncs answered {e.code}.", j.get("code", "error"), e.code)
    except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError, ssl.SSLError) as e:
        raise CloudError("Can't reach ShepherdSyncs. Check the internet connection.", "offline") from e


def _put_file(url, path, timeout=600):
    import mimetypes
    ctype = mimetypes.guess_type(path)[0] or "application/octet-stream"
    with open(path, "rb") as f:
        req = urllib.request.Request(url, data=f.read(), method="PUT",
                                     headers={"Content-Type": ctype, "x-upsert": "true"})
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=_CTX) as r:
            r.read()
    except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError, ssl.SSLError) as e:
        raise CloudError("Upload failed. Check the internet connection.", "offline") from e


def _download(url, dest, timeout=600):
    tmp = dest + ".part"
    try:
        with urllib.request.urlopen(url, timeout=timeout, context=_CTX) as r, open(tmp, "wb") as f:
            while True:
                chunk = r.read(1 << 20)
                if not chunk:
                    break
                f.write(chunk)
        os.replace(tmp, dest)
    except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError, ssl.SSLError, OSError) as e:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise CloudError("Download failed.", "offline") from e


def device_name():
    try:
        return socket.gethostname().split(".")[0][:60] or "ShepherdPresents"
    except OSError:
        return "ShepherdPresents"


def now_iso():
    return dt.datetime.now(dt.timezone.utc).isoformat()


# ------------------------------------------------------------------ account
class Account:
    """Who is signed in on this computer, and whether the church has ShepherdPresents."""
    path = os.path.join(model.USER_DATA, "account.json")

    def __init__(self):
        self.data = {}
        try:
            with open(self.path) as f:
                self.data = json.load(f)
        except (OSError, ValueError):
            pass

    def save(self):
        model.ensure_dirs()
        tmp = self.path + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(self.data, f)
        os.replace(tmp, self.path)

    @property
    def token(self):
        return self.data.get("token")

    @property
    def signed_in(self):
        return bool(self.token and self.church_id)

    @property
    def church_id(self):
        return (self.data.get("church") or {}).get("id")

    @property
    def church_name(self):
        return (self.data.get("church") or {}).get("name", "")

    @property
    def user_name(self):
        return (self.data.get("user") or {}).get("name", "")

    @property
    def access(self):
        return self.data.get("access") or {}

    def apply_profile(self, p):
        for k in ("user", "church", "access", "admin_session"):
            if k in p:
                self.data[k] = p[k]
        self.data["checked_at"] = time.time()
        self.save()

    def refresh(self):
        """Ask ShepherdSyncs who we are and what the church has. Raises CloudError."""
        self.apply_profile(call("me", self.token))
        return self.access

    def usable(self):
        """(ok, reason) for running ShepherdPresents right now, including offline."""
        if not self.signed_in:
            return False, "signed_out"
        if not self.access.get("allowed"):
            return False, "locked"
        ends = self.access.get("trial_ends")
        if self.access.get("mode") == "trial" and ends:
            try:
                if dt.datetime.fromisoformat(ends.replace("Z", "+00:00")) < dt.datetime.now(dt.timezone.utc):
                    return False, "locked"
            except ValueError:
                pass
        if time.time() - self.data.get("checked_at", 0) > OFFLINE_DAYS * 86400:
            return False, "stale"
        return True, ""

    def sign_out(self):
        try:
            if self.token:
                call("sign_out", self.token, timeout=10)
        except CloudError:
            pass
        self.data = {}
        try:
            os.remove(self.path)
        except OSError:
            pass


class SignIn:
    """Start a sign-in: a code to show and a page to open; then poll() until approved."""
    def __init__(self):
        r = call("link_start", device_name=device_name())
        self.code, self.url, self.poll_token = r["code"], r["url"], r["poll_token"]
        self.expires = time.time() + int(r.get("expires_in", 900))

    def poll(self, account):
        """'waiting', 'expired' or 'approved' (account is then signed in)."""
        if time.time() > self.expires:
            return "expired"
        r = call("link_poll", poll_token=self.poll_token, timeout=15)
        if r.get("status") == "approved":
            account.data = {"token": r["device_token"]}
            account.apply_profile(r)
            return "approved"
        return r.get("status", "waiting")


# ------------------------------------------------------------------ local cache for one church
class Store:
    def __init__(self, church_id):
        self.dir = os.path.join(model.USER_DATA, "cloud", church_id)
        self.songs_dir = os.path.join(self.dir, "songs")
        self.services_dir = os.path.join(self.dir, "services")
        self.media_dir = os.path.join(self.dir, "media")
        for d in (self.songs_dir, self.services_dir, self.media_dir):
            os.makedirs(d, exist_ok=True)
        self.state_path = os.path.join(self.dir, "state.json")
        self.lock = threading.RLock()
        self.state = {"since": None, "dirty_songs": [], "dirty_services": [], "deletes": [], "media": {},
                      "imported_local": False, "last_service": None}
        try:
            with open(self.state_path) as f:
                self.state.update(json.load(f))
        except (OSError, ValueError):
            pass

    def save_state(self):
        with self.lock:
            tmp = self.state_path + ".tmp"
            with open(tmp, "w") as f:
                json.dump(self.state, f)
            os.replace(tmp, self.state_path)

    def mark(self, kind, item_id):
        with self.lock:
            key = "dirty_songs" if kind == "song" else "dirty_services"
            if item_id not in self.state[key]:
                self.state[key].append(item_id)
            self.save_state()

    def mark_deleted(self, kind, item_id):
        with self.lock:
            key = "dirty_songs" if kind == "song" else "dirty_services" if kind == "service" else None
            if key and item_id in self.state[key]:
                self.state[key].remove(item_id)
            if UUID_RE.match(item_id):
                self.state["deletes"].append({"kind": kind, "id": item_id})
            self.save_state()

    def song_path(self, sid):
        return os.path.join(self.songs_dir, sid + ".json")

    def service_path(self, sid):
        return os.path.join(self.services_dir, sid + ".spservice")

    def media_file(self, mid):
        m = self.state["media"].get(mid)
        if not m:
            return None
        p = os.path.join(self.media_dir, m["file"])
        return p if os.path.exists(p) else None

    def media_files(self):
        out = []
        for mid, m in sorted(self.state["media"].items(), key=lambda kv: kv[1].get("name", "").lower()):
            p = os.path.join(self.media_dir, m["file"])
            if os.path.exists(p):
                out.append(p)
        return out

    def media_id_for(self, path):
        base = os.path.basename(path)
        for mid, m in self.state["media"].items():
            if m.get("file") == base and os.path.dirname(os.path.abspath(path)) == os.path.abspath(self.media_dir):
                return mid
        return None

    def services(self):
        """[(id, name, date)] newest first."""
        out = []
        for fn in os.listdir(self.services_dir):
            if fn.endswith(".spservice"):
                try:
                    with open(os.path.join(self.services_dir, fn), encoding="utf-8") as f:
                        d = json.load(f)
                    out.append((d.get("id") or fn[:-10], d.get("name", "Service"), d.get("date", "")))
                except (OSError, ValueError):
                    pass
        return sorted(out, key=lambda x: (x[2], x[1]), reverse=True)


# ------------------------------------------------------------------ format conversions
def song_cloud_id(store_church, local_id):
    """Cloud id for a song: its own id if it's already one, else a stable id per church."""
    if UUID_RE.match(local_id or ""):
        return local_id
    return str(uuid.uuid5(SONG_NS, f"{store_church}:{local_id}"))


def song_to_cloud(d):
    return {
        "id": d["id"], "title": d.get("title") or "Untitled song", "artist": d.get("author") or None,
        "ccli_number": d.get("ccli") or None, "copyright": d.get("copyright") or None,
        "lyrics": d.get("sections") or [],
        "presents_theme": {"order": d.get("order") or [], "year": d.get("year", ""), "source": d.get("source", "")},
        "base": d.get("base"),
    }


def song_from_cloud(r):
    theme = r.get("presents_theme") or {}
    sections = [{"label": str(s.get("label") or "Verse"), "text": str(s.get("text") or "")}
                for s in (r.get("lyrics") or []) if isinstance(s, dict)]
    return {
        "id": r["id"], "title": r.get("title") or "Untitled song", "author": r.get("artist") or "",
        "year": theme.get("year", ""), "copyright": r.get("copyright") or "", "ccli": r.get("ccli_number") or "",
        "sections": sections, "order": theme.get("order") or [s["label"] for s in sections],
        "source": theme.get("source", ""), "base": r.get("updated_at"),
    }


MEDIA_KEYS = ("path", "background")


def _ref_to_cloud(p, store, uploads):
    """A local file path → a reference other computers can resolve."""
    if not p:
        return p
    sysdir = os.path.abspath(model.SYSTEM_DATA)
    ap = os.path.abspath(p)
    if ap.startswith(sysdir + os.sep):
        return "sys:" + os.path.relpath(ap, sysdir).replace(os.sep, "/")
    mid = store.media_id_for(ap)
    if mid:
        return "cloud:" + mid
    if os.path.exists(ap):
        uploads.append(ap)
        return "upload:" + ap
    return p


def _ref_to_local(ref, store):
    if not isinstance(ref, str):
        return ref
    if ref.startswith("sys:"):
        return os.path.join(model.SYSTEM_DATA, *ref[4:].split("/"))
    if ref.startswith("cloud:"):
        mid = ref[6:]
        m = store.state["media"].get(mid)
        return os.path.join(store.media_dir, m["file"]) if m else ""
    return ref


def _walk_refs(items, fn):
    out = []
    for it in items:
        it = json.loads(json.dumps(it))
        for k in MEDIA_KEYS:
            if it.get(k):
                it[k] = fn(it[k])
        for s in it.get("slides") or []:
            if isinstance(s, dict) and s.get("image"):
                s["image"] = fn(s["image"])
        for k in ("overlay", "stream"):          # picture on top of slides; lower-third graphic
            sub = it.get(k)
            if isinstance(sub, dict):
                for kk in ("ref", "image"):
                    if sub.get(kk):
                        sub[kk] = fn(sub[kk])
        out.append(it)
    return out


def merge_web_songs(items, songs):
    """The website changed which songs a service has: keep the slide items, swap in the new song list."""
    new_ids = [s["song_id"] for s in sorted(songs, key=lambda s: s.get("position") or 0) if s.get("song_id")]
    have = [i.get("song_id") for i in items if i.get("kind") == "song"]
    if have == new_ids:
        return items
    old = {i.get("song_id"): i for i in items if i.get("kind") == "song"}
    queue = list(new_ids)
    out = []
    for it in items:
        if it.get("kind") != "song":
            out.append(it)
        elif queue:
            sid = queue.pop(0)
            out.append(dict(old.get(sid) or {"kind": "song"}, song_id=sid))
    for sid in queue:
        out.append(dict(old.get(sid) or {"kind": "song"}, song_id=sid))
    return out


def service_from_cloud(r, store):
    items = r.get("presents_items")
    if not isinstance(items, list):
        # Planned on the website: songs in order, then the announcements.
        items = [{"kind": "song", "song_id": s["song_id"]}
                 for s in sorted(r.get("songs") or [], key=lambda s: s.get("position") or 0) if s.get("song_id")]
        ann = [a for a in (r.get("announcements") or []) if isinstance(a, dict) and (a.get("text") or a.get("title"))]
        if ann:
            items.append({"kind": "announcements", "name": "Announcements", "seconds": 8,
                          "slides": [{"title": a.get("title", ""), "body": a.get("text", ""), "image": ""} for a in ann]})
    else:
        items = merge_web_songs([i for i in items if isinstance(i, dict) and i.get("kind")], r.get("songs") or [])
    return {
        "format": "shepherdpresents-service/1", "id": r["id"], "name": r.get("title") or "Service",
        "date": r.get("service_date") or dt.date.today().isoformat(),
        "items": _walk_refs(items, lambda ref: _ref_to_local(ref, store)), "base": r.get("updated_at"),
    }


# ------------------------------------------------------------------ syncing
class Syncer:
    """One sync pass: send what changed here, then take what changed elsewhere."""
    def __init__(self, account, store, library_songs):
        self.account, self.store = account, store
        self.library_songs = library_songs    # callable: local song id → model.Song (built-in or cached)

    def _read(self, path):
        try:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return None

    def _write(self, path, d):
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, indent=1, ensure_ascii=False)
        os.replace(tmp, path)

    def _upload(self, local_path):
        name = os.path.basename(local_path)
        r = call("media_upload", self.account.token, name=name, size=os.path.getsize(local_path))
        _put_file(r["upload_url"], local_path)
        call("media_commit", self.account.token, id=r["id"], path=r["path"], name=name, size=os.path.getsize(local_path))
        ext = os.path.splitext(name)[1].lower()
        dest = os.path.join(self.store.media_dir, r["id"] + ext)
        try:
            if os.path.abspath(local_path) != os.path.abspath(dest):
                import shutil
                shutil.copy2(local_path, dest)
        except OSError:
            pass
        with self.store.lock:
            self.store.state["media"][r["id"]] = {"name": name, "file": r["id"] + ext, "kind": r.get("kind", "image")}
            self.store.save_state()
        return r["id"]

    def upload_media(self, local_path):
        return self._upload(local_path)

    def push(self):
        st = self.store
        with st.lock:
            dirty_songs = list(st.state["dirty_songs"])
            dirty_services = list(st.state["dirty_services"])
            deletes = list(st.state["deletes"])
        services, songs = [], []
        for sid in dirty_services:
            d = self._read(st.service_path(sid))
            if not d:
                continue
            uploads = []
            items = _walk_refs(d.get("items") or [], lambda p: _ref_to_cloud(p, st, uploads))
            done = {}
            for p in uploads:
                done[p] = self._upload(p)
            items = _walk_refs(items, lambda ref: ("cloud:" + done[ref[7:]]) if isinstance(ref, str) and ref.startswith("upload:") and ref[7:] in done else ref)
            # songs the service uses must be in the church's library
            for it in items:
                if it.get("kind") == "song" and it.get("song_id") and not UUID_RE.match(it["song_id"]):
                    src = self.library_songs(it["song_id"])
                    cid = song_cloud_id(self.account.church_id, it["song_id"])
                    if src and not os.path.exists(st.song_path(cid)):
                        sd = src.to_dict(); sd.update(id=cid, source=it["song_id"])
                        self._write(st.song_path(cid), sd)
                        if cid not in dirty_songs:
                            dirty_songs.append(cid)
                    it["song_id"] = cid
            services.append({"id": sid, "base": d.get("base"), "title": d.get("name"), "service_date": d.get("date"),
                             "presents_items": items})
        for sid in dirty_songs:
            d = self._read(st.song_path(sid))
            if d:
                songs.append(song_to_cloud(d))
        if not (songs or services or deletes):
            return 0
        r = call("push", self.account.token, songs=songs, services=services, deletes=deletes, timeout=120)
        saved, conflicts = r.get("saved") or {}, set(r.get("conflicts") or [])
        with st.lock:
            for kind, ids, key in (("song", dirty_songs, "dirty_songs"), ("service", dirty_services, "dirty_services")):
                for sid in ids:
                    if sid in saved or sid in conflicts:
                        if sid in st.state[key]:
                            st.state[key].remove(sid)
                        path = st.song_path(sid) if kind == "song" else st.service_path(sid)
                        d = self._read(path)
                        if d is not None and sid in saved:
                            d["base"] = saved[sid]
                            if kind == "service":
                                # keep the cloud song ids the service now uses
                                d["items"] = [dict(it, song_id=song_cloud_id(self.account.church_id, it["song_id"]))
                                              if it.get("kind") == "song" and it.get("song_id") else it for it in d.get("items", [])]
                            self._write(path, d)
            st.state["deletes"] = [x for x in st.state["deletes"] if x not in deletes]
            st.save_state()
        return len(saved)

    def pull(self, progress=None):
        st = self.store
        r = call("pull", self.account.token, since=st.state.get("since"), timeout=120)
        changed = {"songs": 0, "services": [], "media": 0, "deleted": 0}
        with st.lock:
            dirty_songs = set(st.state["dirty_songs"])
            dirty_services = set(st.state["dirty_services"])
        for row in r.get("media") or []:
            ext = os.path.splitext(row.get("name") or "")[1].lower() or ".bin"
            with st.lock:
                st.state["media"].setdefault(row["id"], {})
                st.state["media"][row["id"]].update(name=row.get("name"), kind=row.get("kind"), file=row["id"] + ext)
            changed["media"] += 1
        for row in r.get("songs") or []:
            if row["id"] in dirty_songs:
                continue
            self._write(st.song_path(row["id"]), song_from_cloud(row))
            changed["songs"] += 1
        for row in r.get("services") or []:
            if row["id"] in dirty_services:
                continue
            self._write(st.service_path(row["id"]), service_from_cloud(row, st))
            changed["services"].append(row["id"])
        for d in r.get("deletions") or []:
            kind, iid = d.get("kind"), d.get("item_id")
            path = {"song": st.song_path, "service": st.service_path}.get(kind)
            if path:
                try:
                    os.remove(path(iid)); changed["deleted"] += 1
                except OSError:
                    pass
            elif kind == "media":
                with st.lock:
                    m = st.state["media"].pop(iid, None)
                if m:
                    try:
                        os.remove(os.path.join(st.media_dir, m["file"])); changed["deleted"] += 1
                    except OSError:
                        pass
        if r.get("full"):
            # a full pull lists everything: drop cached items the church no longer has
            keep_songs = {x["id"] for x in r.get("songs") or []} | dirty_songs
            keep_services = {x["id"] for x in r.get("services") or []} | dirty_services
            for folder, keep, ext in ((st.songs_dir, keep_songs, ".json"), (st.services_dir, keep_services, ".spservice")):
                for fn in os.listdir(folder):
                    if fn.endswith(ext) and fn[:-len(ext)] not in keep:
                        try:
                            os.remove(os.path.join(folder, fn))
                        except OSError:
                            pass
            with st.lock:
                ids = {x["id"] for x in r.get("media") or []}
                st.state["media"] = {k: v for k, v in st.state["media"].items() if k in ids}
        with st.lock:
            st.state["since"] = r.get("server_time")
            st.save_state()
        # fetch media files this computer doesn't have yet
        for mid, m in list(st.state["media"].items()):
            dest = os.path.join(st.media_dir, m["file"])
            if not os.path.exists(dest):
                try:
                    url = call("media_url", self.account.token, id=mid)["url"]
                    if progress:
                        progress(f"Downloading {m.get('name', 'media')}…")
                    _download(url, dest)
                    changed["media"] += 1
                except CloudError:
                    pass
        return changed

    def run(self, progress=None):
        pushed = self.push()
        changed = self.pull(progress)
        changed["pushed"] = pushed
        return changed


def import_local_library(store, church_id):
    """First sign-in on this computer: copy the songs and services made here into the church's account."""
    if store.state.get("imported_local"):
        return 0
    n = 0
    songs_dir = os.path.join(model.USER_DATA, "songs")
    remap = {}
    if os.path.isdir(songs_dir):
        for fn in sorted(os.listdir(songs_dir)):
            if not fn.endswith(".json"):
                continue
            try:
                with open(os.path.join(songs_dir, fn), encoding="utf-8") as f:
                    d = json.load(f)
            except (OSError, ValueError):
                continue
            old = d.get("id") or fn[:-5]
            cid = song_cloud_id(church_id, old)
            remap[old] = cid
            if not os.path.exists(store.song_path(cid)):
                d.update(id=cid, source=old if old.startswith("pd-") else "")
                with open(store.song_path(cid), "w", encoding="utf-8") as f:
                    json.dump(d, f, indent=1, ensure_ascii=False)
                store.mark("song", cid); n += 1
    services_dir = os.path.join(model.USER_DATA, "services")
    if os.path.isdir(services_dir):
        for fn in sorted(os.listdir(services_dir)):
            if not fn.endswith(".spservice"):
                continue
            try:
                with open(os.path.join(services_dir, fn), encoding="utf-8") as f:
                    d = json.load(f)
            except (OSError, ValueError):
                continue
            d["id"] = d.get("id") if UUID_RE.match(d.get("id") or "") else str(uuid.uuid4())
            for it in d.get("items", []):
                if it.get("kind") == "song" and it.get("song_id") in remap:
                    it["song_id"] = remap[it["song_id"]]
            with open(store.service_path(d["id"]), "w", encoding="utf-8") as f:
                json.dump(d, f, indent=1, ensure_ascii=False)
            store.mark("service", d["id"]); n += 1
    with store.lock:
        store.state["imported_local"] = True
        store.save_state()
    return n
