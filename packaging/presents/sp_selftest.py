"""ShepherdPresents self-test, for the Windows/Mac test workflow only (not shipped).

Built with PyInstaller exactly like the release app, then started with:
  SP_TEST_MODE=signin   -> no account: the sign-in window must show a code from ShepherdSyncs
  SP_TEST_MODE=full     -> signs in like a church does (the code is written to code.txt for someone
                           to approve), then drives the real app through a service
Results go to $SP_TEST_OUT/results.json plus screenshots of each step.
"""
import json
import os
import sys
import time
import traceback

base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("SP_SYSTEM_DATA", os.path.join(base, "data"))
os.environ.setdefault("SP_FONTS_DIR", os.path.join(base, "fonts"))
os.environ.setdefault("SP_APP_ICON", os.path.join(base, "shepherdpresents.png"))
OUT = os.environ.get("SP_TEST_OUT", os.path.abspath("sp-test-out"))
MODE = os.environ.get("SP_TEST_MODE", "full")
os.makedirs(OUT, exist_ok=True)

from PyQt6.QtCore import QTimer  # noqa: E402
from PyQt6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from shepherdpresents import account_ui, app, cloud, model  # noqa: E402

results = {"mode": MODE, "platform": sys.platform, "checks": [], "info": {}}


def check(name, ok, detail=""):
    results["checks"].append({"name": name, "ok": bool(ok), "detail": str(detail)[:500]})
    print(("PASS " if ok else "FAIL ") + name + (f" — {detail}" if detail else ""), flush=True)


def save():
    with open(os.path.join(OUT, "results.json"), "w") as f:
        json.dump(results, f, indent=1)


def shot(name, widget):
    try:
        widget.grab().save(os.path.join(OUT, f"{len(os.listdir(OUT)):02d}-{name}.png"))
    except Exception as e:      # noqa: BLE001
        check(f"screenshot {name}", False, e)


def nonblank(widget):
    img = widget.grab().toImage()
    w, h = img.width(), img.height()
    colors = {img.pixel(int(w * x / 40), int(h * y / 40)) for x in range(1, 40) for y in range(1, 40)}
    return len(colors) > 2


def finish():
    save()
    QApplication.instance().quit()
    os._exit(0 if all(c["ok"] for c in results["checks"]) else 1)


# Message boxes would wait for a click forever: record them instead.
def _msg(*a, **k):
    results["info"].setdefault("message_boxes", []).append(str(a[2] if len(a) > 2 else a)[:300])
    return QMessageBox.StandardButton.Yes
for _n in ("information", "warning", "question", "critical"):
    setattr(QMessageBox, _n, staticmethod(_msg))


def steps(w):
    """Generator of test steps; yield = wait that many milliseconds."""
    yield 4000
    shot("main-window", w)
    check("main window opened", w.isVisible())

    # 1. first sync with the church account
    t0 = time.time()
    while time.time() - t0 < 90 and not w.sync_label.text().startswith("Synced"):
        yield 1000
    check("synced with ShepherdSyncs", w.sync_label.text().startswith("Synced"), w.sync_label.text())
    yield 2000
    titles = [s.title for s in w.ctx.songs.songs.values()]
    check("church song in library", "Cloud Test Song" in titles, f"{len(titles)} songs")
    check("built-in hymns in library", "Amazing Grace" in titles)
    if w.service.name != "Desktop Test Service":
        for sid, name, _d in w.store.services():
            if name == "Desktop Test Service":
                w._load_cloud_service(sid)
    check("church service opened", w.service.name == "Desktop Test Service", w.service.name)
    check("service items", len(w.service.items) >= 3, [i.title(w.ctx) for i in w.service.items])
    media = w.store.media_files()
    check("church media downloaded", any(os.path.getsize(p) > 1000 for p in media), media)
    shot("service-loaded", w)

    # 2. present a song
    w.svc_list.setCurrentRow(0); yield 500
    check("slides for first item", w.slide_grid.count() > 0, w.slide_grid.count())
    shot("slides", w)
    w.go_live(0, 0); yield 800
    check("song is live", w.live["item"] == 0 and w.live["index"] == 0)
    check("live preview drawn", nonblank(w.live_view))
    check("audience output drawn", nonblank(w.output))
    shot("audience-output", w.output)
    w.next_slide(); yield 500
    check("next slide", w.live["index"] == 1, w.live["index"])
    w.prev_slide(); yield 300
    check("previous slide", w.live["index"] == 0, w.live["index"])
    w.set_state("black", True); yield 300
    check("black screen", w.state == "black")
    w.set_state("black", False); yield 300
    w.confidence.resize(1280, 720)
    check("confidence monitor drawn", nonblank(w.confidence))
    shot("confidence", w.confidence)

    # 3. projector windows on this computer's screens
    w.toggle_output(True); yield 2500
    results["info"]["screens"] = len(QApplication.screens())
    check("show on screens did not crash", True, f"{len(QApplication.screens())} screen(s)")
    w.toggle_output(False); yield 500

    # 4. Bible
    w.lib.setCurrentIndex(1); w.ref.setText("John 3:16"); w._bible_preview(); yield 800
    check("Bible lookup", w.bible_list.count() > 0 and "God so loved" in w.bible_list.item(0).text(),
          w.bible_list.item(0).text()[:60] if w.bible_list.count() else "none")
    w.show_scripture_now(); yield 800
    live_item = w.service.items[w.live["item"]] if w.live["item"] is not None else None
    check("verse shown now", live_item is not None and live_item.kind == "scripture")
    shot("scripture-live", w.output)

    # 5. video background (FFmpeg on Windows/Mac)
    loop = os.path.join(model.SYSTEM_DATA, "loops", "Soft Light.mp4")
    pos = w._add_item(model.ServiceItem("media", path=loop)); w.go_live(pos, 0)
    t0 = time.time()
    while time.time() - t0 < 15 and w.video.image is None:
        yield 500
    check("video background plays", w.video.image is not None)
    yield 1500
    shot("video-live", w.output)
    w.video.stop()

    # 6. stage message
    w.stage_msg.setText("One more chorus"); w.send_stage(); yield 500
    shot("stage-message", w.confidence)
    check("stage message sent", "One more chorus" in (w.stage_state.text() + str(getattr(w.confidence, "message", ""))),
          w.stage_state.text())

    # 7. a song made on this computer goes to the church
    s = model.Song({"title": f"Made on {sys.platform}"}); s.set_lyrics_text("[Verse 1]\nWritten in the desktop test")
    s.save(); w.ctx.songs.reload(); w._fill_songs()
    results["info"]["new_song_id"] = s.id
    w._add_item(model.ServiceItem("song", song_id=s.id)); w._changed()
    w._sync(manual=True)
    t0 = time.time()
    while time.time() - t0 < 60 and (w._syncing or w.store.state["dirty_songs"] or w.store.state["dirty_services"]):
        yield 1000
    check("new song and service change uploaded", not w.store.state["dirty_songs"] and not w.store.state["dirty_services"],
          (w.store.state["dirty_songs"], w.store.state["dirty_services"]))

    # 8. upload a picture to the church's media
    pic = os.path.join(model.SYSTEM_DATA, "backgrounds", "Dawn.jpg")
    try:
        mid = cloud.Syncer(w.account, w.store, w.ctx.songs.get).upload_media(pic)
        check("media upload", bool(mid), mid); results["info"]["uploaded_media"] = mid
    except Exception as e:      # noqa: BLE001
        check("media upload", False, e)

    # 9. wait for the other computer's song (Windows and Mac sync with each other)
    other = "Made on " + os.environ.get("SP_TEST_OTHER", "darwin" if sys.platform == "win32" else "win32")
    t0 = time.time()
    if other.endswith("none"):
        t0 -= 1000
    while time.time() - t0 < 240 and not any(x.title == other for x in w.ctx.songs.songs.values()):
        w._sync(); yield 5000
    results["info"]["saw_other_computer"] = any(x.title == other for x in w.ctx.songs.songs.values())
    if not other.endswith("none"):
        check("song from the other computer arrived", results["info"]["saw_other_computer"], other)
    w.ctx.songs.reload(); w._fill_songs()
    shot("final", w)

    # 10. settings window opens
    d = app.SettingsDialog(w.ctx, w); d.show(); yield 800
    shot("settings", d); d.close()
    check("settings window", True)


def start_full(w):
    gen = steps(w)

    def tick():
        try:
            delay = next(gen)
            QTimer.singleShot(delay, tick)
        except StopIteration:
            finish()
        except Exception:       # noqa: BLE001
            check("test crashed", False, traceback.format_exc()[-1500:])
            shot("crash", w); finish()
    QTimer.singleShot(0, tick)


if MODE == "signin":
    orig = account_ui.SignInDialog.__init__

    def patched(self, *a, **k):
        orig(self, *a, **k)
        def look():
            code = self.code.text()
            check("sign-in window shows a code from ShepherdSyncs", len(code) == 9 and code[4] == "-", code)
            check("sign-in page address", bool(self.flow and self.flow.url.startswith("https://app.shepherdsyncs.com/presents/link?code=")),
                  self.flow.url if self.flow else None)
            shot("sign-in-window", self)
            finish()
        QTimer.singleShot(12000, look)
    account_ui.SignInDialog.__init__ = patched
    account_ui.open_url = lambda url: results["info"].__setitem__("opened_url", url)
else:
    # sign in the normal way: show the code (written to code.txt) and wait for someone to approve it
    orig_si = account_ui.SignInDialog.__init__

    def patched_si(self, *a, **k):
        orig_si(self, *a, **k)
        def publish():
            if self.flow:
                with open(os.path.join(OUT, "code.txt"), "w") as f:
                    f.write(self.flow.code)
                shot("sign-in-waiting", self)
            else:
                QTimer.singleShot(1000, publish)
        QTimer.singleShot(2000, publish)
    account_ui.SignInDialog.__init__ = patched_si
    account_ui.open_url = lambda url: results["info"].__setitem__("opened_url", url)
    orig_init = app.Main.__init__

    def patched_main(self, *a, **k):
        orig_init(self, *a, **k)
        start_full(self)
    app.Main.__init__ = patched_main

def _deadline():
    QTimer.singleShot(600_000, lambda: (check("finished in time", False), finish()))


_orig_qapp = app.QApplication


class _App(_orig_qapp):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        _deadline()


app.QApplication = _App
app.main()
