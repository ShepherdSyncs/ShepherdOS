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


class OutputWindow(SlideView):
    """Full-screen audience output on the projector or TV."""

    def __init__(self, ctx, video):
        super().__init__(ctx, video, None, letterbox=True, fade_ms=350)
        self.setWindowTitle("ShepherdPresents output")
        self.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint)
        self.setCursor(Qt.CursorShape.BlankCursor)

    def screen_index(self):
        screens = QGuiApplication.screens()
        want = int(self.ctx.settings.get("output_screen", -1))
        if 0 <= want < len(screens):
            return want
        return 1 if len(screens) > 1 else 0

    def go(self):
        screens = QGuiApplication.screens()
        idx = self.screen_index()
        scr = screens[idx]
        self.hide()
        self.setScreen(scr)
        self.setGeometry(scr.geometry())
        if len(screens) > 1:
            self.showFullScreen()
        else:
            # one screen: show as a window so the operator can still work (useful for rehearsing)
            self.setWindowFlags(Qt.WindowType.Window)
            self.resize(960, 540)
            self.show()
        self.raise_()
