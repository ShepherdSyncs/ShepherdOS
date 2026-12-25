"""The audience screen, the live/preview monitors, and moving backgrounds."""
from PyQt6.QtCore import QObject, QRectF, Qt, QUrl, QVariantAnimation, QEasingCurve, pyqtSignal
from PyQt6.QtGui import QGuiApplication, QImage, QPainter, QColor
from PyQt6.QtMultimedia import QAudioOutput, QMediaPlayer, QVideoSink
from PyQt6.QtWidgets import QWidget

from . import render
from .model import VIDEO_EXT


class VideoBackground(QObject):
    """Plays one looping video and hands every frame to whoever is showing it."""
    frame = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.audio.setVolume(1.0)
        self.audio.setMuted(True)
        self.player.setAudioOutput(self.audio)
        self.sink = QVideoSink(self)
        self.player.setVideoOutput(self.sink)
        self.player.setLoops(QMediaPlayer.Loops.Infinite)
        self.sink.videoFrameChanged.connect(self._on_frame)
        self.current = None
        self.image = None

    def _on_frame(self, f):
        img = f.toImage()
        if not img.isNull():
            self.image = img
            self.frame.emit()

    def play(self, path, sound=False):
        if path == self.current:
            self.audio.setMuted(not sound)
            return
        self.current = path
        self.image = None
        self.audio.setMuted(not sound)
        if path:
            self.player.setSource(QUrl.fromLocalFile(path))
            self.player.play()
        else:
            self.player.stop()
            self.player.setSource(QUrl())

    def stop(self):
        self.play(None)


class SlideView(QWidget):
    """Draws a slide at 16:9, with a short cross-fade when it changes."""

    def __init__(self, ctx, video=None, parent=None, letterbox=True, fade_ms=280):
        super().__init__(parent)
        self.ctx = ctx
        self.video = video
        self.slide = None
        self.state = "black"
        self.letterbox = letterbox
        self.fade_ms = fade_ms
        self._old = None
        self._alpha = 0.0
        self._anim = QVariantAnimation(self, duration=fade_ms, startValue=1.0, endValue=0.0)
        self._anim.setEasingCurve(QEasingCurve.Type.InOutQuad)
        self._anim.valueChanged.connect(self._fade_step)
        self.logo = None
        if video:
            video.frame.connect(self._video_frame)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.keep_ratio = False

    def hasHeightForWidth(self):
        return self.keep_ratio

    def heightForWidth(self, w):
        return int(w * 9 / 16)

    def uses_video(self):
        bg = (self.slide or {}).get("background") or self.ctx.settings.get("default_background")
        return self.state in ("normal", "clear") and self.slide is not None and bool(bg) and bg.lower().endswith(VIDEO_EXT)

    def _video_frame(self):
        if self.uses_video() and self.isVisible():
            self.update()

    def _fade_step(self, v):
        self._alpha = v
        self.update()

    def show_slide(self, slide, state="normal", animate=True):
        if animate and self.fade_ms and self.isVisible() and self.width() > 0:
            snap = QImage(self.size() * self.devicePixelRatio(), QImage.Format.Format_ARGB32_Premultiplied)
            snap.setDevicePixelRatio(self.devicePixelRatio())
            snap.fill(Qt.GlobalColor.black)
            p = QPainter(snap); self._paint(p); p.end()
            self._old = snap
            self._anim.stop(); self._anim.start()
        self.slide, self.state = slide, state
        self.update()

    def target_rect(self):
        r = QRectF(self.rect())
        if not self.letterbox:
            return r
        w, h = r.width(), r.height()
        if w / h > 16 / 9:
            nw = h * 16 / 9; return QRectF((w - nw) / 2, 0, nw, h)
        nh = w * 9 / 16
        return QRectF(0, (h - nh) / 2, w, nh)

    def _paint(self, p):
        p.fillRect(self.rect(), QColor("black"))
        frame = self.video.image if (self.video and self.uses_video()) else None
        render.render(p, self.target_rect(), self.slide, self.ctx.settings, self.state, frame, self.logo)

    def paintEvent(self, _):
        p = QPainter(self)
        self._paint(p)
        if self._old is not None and self._anim.state() == QVariantAnimation.State.Running:
            p.setOpacity(self._alpha)
            p.drawImage(0, 0, self._old)
        elif self._old is not None:
            self._old = None
        p.end()


def place_on_screen(win, idx, fallback_size):
    """Full screen on screen idx; if that screen doesn't exist, open as a normal window (for rehearsing)."""
    screens = QGuiApplication.screens()
    win.hide()
    if 0 <= idx < len(screens) and idx != 0:
        scr = screens[idx]
        # Cover exactly that screen ourselves instead of asking the window manager for
        # "full screen": some setups stretch a full-screen window across every monitor,
        # and a full-screen window takes the keyboard away from the operator.
        win.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint
                           | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.X11BypassWindowManagerHint
                           | Qt.WindowType.WindowDoesNotAcceptFocus)
        win.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        win.setScreen(scr)
        win.setGeometry(scr.geometry())
        win.show()
        win.setGeometry(scr.geometry())
        return True
    win.setWindowFlags(Qt.WindowType.Window)
    win.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, False)
    win.resize(*fallback_size)
    win.show()
    return False


def auto_screens(settings):
    """Returns (audience_screen, confidence_screen). Screen 1 is the operator's computer."""
    n = len(QGuiApplication.screens())
    a = int(settings.get("output_screen", -1))
    c = int(settings.get("confidence_screen", -1))
    if not 0 <= a < n:
        a = 1 if n > 1 else -1
    if not 0 <= c < n:
        c = next((i for i in range(1, n) if i != a), -1)
    return a, c


class ConfidenceWindow(QWidget):
    """The stage screen: what's showing now, what's next, the time, and messages from the booth."""

    def __init__(self, ctx):
        super().__init__(None)
        self.ctx = ctx
        self.setWindowTitle("ShepherdPresents confidence monitor")
        self.setCursor(Qt.CursorShape.BlankCursor)
        self.current = None
        self.next = None
        self.audience_state = "normal"
        self.message = ""
        self.started = None
        self._flash = False
        from PyQt6.QtCore import QTimer
        self.tick = QTimer(self); self.tick.timeout.connect(self._on_tick); self.tick.start(500)

    def _on_tick(self):
        self._flash = not self._flash
        if self.isVisible():
            self.update()

    def set_slides(self, current, nxt, audience_state):
        import time
        if current is not None and self.started is None:
            self.started = time.time()
        self.current, self.next, self.audience_state = current, nxt, audience_state
        self.update()

    def set_message(self, text):
        self.message = text.strip()
        self.update()

    def reset_timer(self):
        self.started = None
        self.update()

    @staticmethod
    def slide_text(s):
        if not s:
            return ""
        if s.get("kind") == "announcement":
            return "\n".join(x for x in (s.get("title", ""), s.get("text", "")) if x)
        if s.get("kind") == "media":
            return "▶ " + s.get("label", "Media")
        if s.get("kind") == "blank":
            return "(background only)"
        return s.get("text", "")

    def paintEvent(self, _):
        import time
        from PyQt6.QtGui import QFont, QFontMetricsF
        from PyQt6.QtCore import QRectF
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        W, H = self.width(), self.height()
        p.fillRect(self.rect(), QColor("black"))
        u = H / 1080.0                     # scale everything to the screen height
        fam = self.ctx.settings.get("font_family", "Inter")
        def font(px, bold=False):
            f = QFont(fam); f.setPixelSize(max(8, int(px * u))); f.setBold(bold); return f
        pad = 48 * u

        # top bar: label · elapsed · clock
        p.setFont(font(54, True)); p.setPen(QColor("#D4A843"))
        label = (self.current or {}).get("label", "") or "Waiting for the first slide"
        p.drawText(QRectF(pad, pad * 0.6, W * 0.6, 80 * u), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), label)
        now = time.strftime("%I:%M %p").lstrip("0")
        p.setFont(font(64, True)); p.setPen(QColor("white"))
        p.drawText(QRectF(W * 0.55, pad * 0.6, W * 0.45 - pad, 80 * u), int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter), now)
        if self.started:
            el = int(time.time() - self.started)
            p.setFont(font(40)); p.setPen(QColor("#9DA7AC"))
            p.drawText(QRectF(W * 0.55, pad * 0.6 + 80 * u, W * 0.45 - pad, 50 * u),
                       int(Qt.AlignmentFlag.AlignRight), f"Service {el // 3600}:{el % 3600 // 60:02d}:{el % 60:02d}")
        state_note = {"black": "AUDIENCE SCREEN IS BLACK", "clear": "WORDS HIDDEN ON AUDIENCE SCREEN", "logo": "LOGO ON AUDIENCE SCREEN"}.get(self.audience_state)
        if state_note:
            p.setFont(font(36, True)); p.setPen(QColor("#ff6b5e"))
            p.drawText(QRectF(pad, pad * 0.6 + 80 * u, W * 0.55, 50 * u), int(Qt.AlignmentFlag.AlignLeft), state_note)

        msg_h = 150 * u if self.message else 0
        top = pad + 150 * u
        bottom = H - pad - msg_h
        avail = bottom - top
        cur_box = QRectF(pad, top, W - 2 * pad, avail * 0.64)
        nxt_box = QRectF(pad, top + avail * 0.68, W - 2 * pad, avail * 0.32)

        # current slide, as large as it fits
        text = self.slide_text(self.current)
        size = 110
        flags = int(Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        while size > 28:
            f = font(size, True)
            if QFontMetricsF(f).boundingRect(cur_box, flags, text).height() <= cur_box.height():
                break
            size -= 4
        p.setFont(font(size, True)); p.setPen(QColor("white"))
        p.drawText(cur_box, flags, text)

        # divider + next slide
        p.fillRect(QRectF(pad, top + avail * 0.655, W - 2 * pad, 3 * u), QColor("#145B66"))
        nlabel = ("Next: " + self.next.get("label", "")) if self.next else "End of service"
        p.setFont(font(40, True)); p.setPen(QColor("#9DA7AC"))
        p.drawText(QRectF(pad, nxt_box.top(), W - 2 * pad, 56 * u), int(Qt.AlignmentFlag.AlignLeft), nlabel)
        nb = QRectF(pad, nxt_box.top() + 60 * u, W - 2 * pad, nxt_box.height() - 60 * u)
        ntext = self.slide_text(self.next)
        size = 64
        while size > 22:
            if QFontMetricsF(font(size)).boundingRect(nb, int(Qt.TextFlag.TextWordWrap), ntext).height() <= nb.height():
                break
            size -= 3
        p.setFont(font(size)); p.setPen(QColor("#D1D5D9"))
        p.drawText(nb, int(Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop), ntext)

        # message from the booth
        if self.message:
            r = QRectF(0, H - msg_h, W, msg_h)
            p.fillRect(r, QColor("#e5383b") if self._flash else QColor("#a8262a"))
            p.setFont(font(72, True)); p.setPen(QColor("white"))
            p.drawText(r, int(Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap), self.message)
        p.end()


class OutputWindow(SlideView):
    """Full-screen audience output on the projector or TV."""

    def __init__(self, ctx, video):
        super().__init__(ctx, video, None, letterbox=True, fade_ms=350)
        self.setWindowTitle("ShepherdPresents output")
        self.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint)
        self.setCursor(Qt.CursorShape.BlankCursor)

    def go(self):
        a, _ = auto_screens(self.ctx.settings)
        return place_on_screen(self, a, (960, 540))
