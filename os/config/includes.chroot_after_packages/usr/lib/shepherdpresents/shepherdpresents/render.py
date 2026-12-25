"""Draws a slide. Everything is laid out on a 1920×1080 canvas and scaled to the target."""
import os

from PyQt6.QtCore import QRectF, Qt, QPointF
from PyQt6.QtGui import QColor, QFont, QFontMetricsF, QImage, QLinearGradient, QPainter, QRadialGradient, QTextOption

from .model import VIDEO_EXT

W, H = 1920, 1080
_image_cache = {}
_lum_cache = {}


def load_image(path):
    if not path:
        return None
    if path in _image_cache:
        return _image_cache[path]
    img = None
    if path.lower().endswith(VIDEO_EXT):
        poster = os.path.splitext(path)[0] + ".jpg"
        if os.path.exists(poster):
            img = QImage(poster)
    elif os.path.exists(path):
        img = QImage(path)
    if img is not None and img.isNull():
        img = None
    if img is not None and img.width() > 2560:
        img = img.scaledToWidth(2560, Qt.TransformationMode.SmoothTransformation)
    _image_cache[path] = img
    return img


def luminance(img, key=None):
    if img is None:
        return 0.1
    if key and key in _lum_cache:
        return _lum_cache[key]
    small = img.scaled(24, 14, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
    tot = 0.0
    # weight the middle band, where the words sit
    for y in range(3, 11):
        for x in range(24):
            c = QColor(small.pixel(x, y))
            tot += 0.2126 * c.redF() + 0.7152 * c.greenF() + 0.0722 * c.blueF()
    lum = tot / (8 * 24)
    if key:
        _lum_cache[key] = lum
    return lum


def draw_cover(p, img, rect):
    if img is None:
        g = QLinearGradient(rect.topLeft(), rect.bottomLeft())
        g.setColorAt(0, QColor("#071920")); g.setColorAt(1, QColor("#0B2A33"))
        p.fillRect(rect, g)
        return
    iw, ih = img.width(), img.height()
    s = max(rect.width() / iw, rect.height() / ih)
    sw, sh = rect.width() / s, rect.height() / s
    src = QRectF((iw - sw) / 2, (ih - sh) / 2, sw, sh)
    p.drawImage(rect, img, src)


def fit_font(text, family, weight, max_px, box, min_px=28, keep_lines=False):
    size = max_px
    opt = Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignCenter
    if keep_lines:
        # Lyrics: shrink a little so each written line stays on one line, rather than leaving a word on its own
        lines = [l for l in text.splitlines() if l.strip()]
        floor = max(min_px, int(max_px * 0.62))
        s = max_px
        while s >= floor:
            f = QFont(family); f.setPixelSize(int(s)); f.setWeight(QFont.Weight(weight))
            fm = QFontMetricsF(f)
            if all(fm.horizontalAdvance(l) <= box.width() for l in lines) and fm.lineSpacing() * len(lines) <= box.height():
                return f
            s -= 3
    while size > min_px:
        f = QFont(family); f.setPixelSize(int(size)); f.setWeight(QFont.Weight(weight))
        r = QFontMetricsF(f).boundingRect(box, int(opt), text)
        if r.height() <= box.height() and r.width() <= box.width():
            return f
        size -= 3
    f = QFont(family); f.setPixelSize(min_px); f.setWeight(QFont.Weight(weight))
    return f


def draw_text(p, rect, text, font, color, shadow, align=Qt.AlignmentFlag.AlignCenter):
    flags = int(Qt.TextFlag.TextWordWrap | align)
    p.setFont(font)
    if shadow:
        sc = QColor(0, 0, 0, 150) if color.lightnessF() > 0.5 else QColor(255, 255, 255, 110)
        p.setPen(sc)
        for dx, dy in ((0, 3), (2, 3), (-2, 3), (0, 5)):
            p.drawText(rect.translated(dx, dy), flags, text)
    p.setPen(color)
    p.drawText(rect, flags, text)


def draw_contain(p, img, box):
    s = min(box.width() / img.width(), box.height() / img.height())
    r = QRectF(0, 0, img.width() * s, img.height() * s); r.moveCenter(box.center())
    p.drawImage(r, img)
    return r


def draw_overlay(p, ov):
    """A picture or logo on top of a slide: pos tl|tr|bl|br|center, size = % of the width."""
    img = load_image(ov.get("ref"))
    if img is None:
        return
    m = 60
    w = max(5, min(100, float(ov.get("size") or 20))) * W / 100
    h = img.height() * w / img.width()
    if h > H - 2 * m:
        h = H - 2 * m; w = img.width() * h / img.height()
    pos = ov.get("pos") or "tr"
    x = m if pos in ("tl", "bl") else (W - w) / 2 if pos == "center" else W - m - w
    y = m if pos in ("tl", "tr") else (H - h) / 2 if pos == "center" else H - m - h
    p.drawImage(QRectF(x, y, w, h), img)


def draw_lower_third_preview(p, slide):
    """How a lower third will look on the livestream, over a stand-in for the camera picture."""
    g = QRadialGradient(QPointF(W / 2, H * 0.4), W * 0.6)
    g.setColorAt(0, QColor("#3a4a52")); g.setColorAt(1, QColor("#11191d"))
    p.fillRect(QRectF(0, 0, W, H), g)
    f = QFont("Inter"); f.setPixelSize(34); f.setWeight(QFont.Weight.DemiBold)
    p.setFont(f); p.setPen(QColor(255, 255, 255, 140))
    p.drawText(QRectF(40, 24, W - 80, 60), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), "Livestream only · not on the projector")
    img = load_image(slide.get("image")) if slide.get("image") else None
    if img is not None:
        if abs(img.width() / img.height() - 16 / 9) < 0.02:
            p.drawImage(QRectF(0, 0, W, H), img)
        else:
            s = min(W * 0.6 / img.width(), H * 0.24 / img.height())
            p.drawImage(QRectF(W * 0.06, H * 0.92 - img.height() * s, img.width() * s, img.height() * s), img)
        return
    l1, l2 = slide.get("line1", ""), slide.get("line2", "")
    if not (l1 or l2):
        return
    x, y, h1, h2 = W * 0.06, H * 0.74, H * 0.072, H * 0.05
    f1 = QFont("Inter"); f1.setPixelSize(int(h1 * 0.56)); f1.setWeight(QFont.Weight.Bold)
    f2 = QFont("Inter"); f2.setPixelSize(int(h2 * 0.58)); f2.setWeight(QFont.Weight.Medium)
    bw = max(QFontMetricsF(f1).horizontalAdvance(l1), QFontMetricsF(f2).horizontalAdvance(l2)) + H * 0.07
    bh = h1 + (h2 if l2 else 0)
    p.fillRect(QRectF(x, y, bw, bh), QColor(7, 25, 32, 230))
    p.fillRect(QRectF(x, y, H * 0.008, bh), QColor("#2FA4B5"))
    p.setFont(f1); p.setPen(QColor("white"))
    p.drawText(QRectF(x + H * 0.035, y, bw, h1), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), l1)
    if l2:
        p.setFont(f2); p.setPen(QColor("#c9d3e6"))
        p.drawText(QRectF(x + H * 0.035, y + h1 - h2 * 0.08, bw, h2), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), l2)


def render(p: QPainter, target: QRectF, slide, settings, state="normal", video_frame=None, logo=None):
    """state: normal | clear (background only) | black | logo"""
    _render(p, target, slide, settings, state, video_frame, logo)
    ov = (slide or {}).get("overlay")
    if state == "normal" and isinstance(ov, dict) and ov.get("ref") and slide.get("kind") != "lowerthird":
        p.save()
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.setClipRect(target); p.translate(target.topLeft()); p.scale(target.width() / W, target.height() / H)
        draw_overlay(p, ov)
        p.restore()


def _render(p, target, slide, settings, state, video_frame, logo):
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    p.setClipRect(target)
    p.translate(target.topLeft())
    p.scale(target.width() / W, target.height() / H)
    canvas = QRectF(0, 0, W, H)

    if state == "black" or slide is None:
        p.fillRect(canvas, QColor("black"))
        p.restore(); return
    if state == "logo":
        p.fillRect(canvas, QColor("black"))
        if logo is not None and not logo.isNull():
            s = min(900 / logo.width(), 560 / logo.height())
            r = QRectF(0, 0, logo.width() * s, logo.height() * s); r.moveCenter(canvas.center())
            p.drawImage(r, logo)
        elif settings.get("church_name"):
            f = QFont(settings.get("font_family")); f.setPixelSize(96); f.setWeight(QFont.Weight.Bold)
            draw_text(p, canvas, settings["church_name"], f, QColor("white"), False)
        p.restore(); return

    if slide.get("kind") == "lowerthird":
        draw_lower_third_preview(p, slide)
        p.restore(); return

    bg_path = slide.get("background") or settings.get("default_background")
    if slide.get("kind") == "media" and video_frame is None and bg_path and not bg_path.lower().endswith(VIDEO_EXT):
        pass
    img = video_frame if video_frame is not None and not video_frame.isNull() else load_image(bg_path)
    draw_cover(p, img, canvas)
    if slide.get("kind") == "picture" and state != "clear":
        pic = load_image(slide.get("image"))
        if pic is not None:
            draw_contain(p, pic, QRectF(110, 80, W - 220, H - 160))
    if state == "clear" or slide.get("kind") in ("media", "blank", "picture"):
        p.restore(); return

    tc = settings.get("text_color", "auto")
    if tc == "auto":
        dark_bg = luminance(img, None if img is video_frame else bg_path) < 0.6
        color = QColor("white") if dark_bg else QColor("#16202e")
    else:
        color = QColor(tc)
    shadow = settings.get("text_shadow", True)
    fam, wt = settings.get("font_family", "Inter"), int(settings.get("font_weight", 600))
    maxpx = int(settings.get("max_font_px", 84))

    footer = slide.get("footer", "")
    footer_h = 110 if "\n" in footer else 70
    margin_x, margin_y = 150, 110

    if slide.get("kind") == "announcement":
        image = load_image(slide.get("image")) if slide.get("image") else None
        text_box = QRectF(margin_x, margin_y, W - 2 * margin_x, H - 2 * margin_y)
        if image is not None:
            img_box = QRectF(W * 0.55, margin_y, W * 0.45 - margin_x, H - 2 * margin_y)
            s = min(img_box.width() / image.width(), img_box.height() / image.height())
            r = QRectF(0, 0, image.width() * s, image.height() * s); r.moveCenter(img_box.center())
            p.drawImage(r, image)
            text_box.setWidth(W * 0.5 - margin_x)
        title, body = slide.get("title", ""), slide.get("text", "")
        tf = fit_font(title, fam, 800, 110, QRectF(0, 0, text_box.width(), 300), 40)
        th = QFontMetricsF(tf).boundingRect(QRectF(0, 0, text_box.width(), 400), int(Qt.TextFlag.TextWordWrap), title).height() if title else 0
        body_box = QRectF(text_box.left(), text_box.top() + th + 40, text_box.width(), text_box.height() - th - 40)
        bf = fit_font(body, fam, 500, 64, body_box, 26) if body else None
        bh = QFontMetricsF(bf).boundingRect(body_box, int(Qt.TextFlag.TextWordWrap), body).height() if body else 0
        total = th + (40 + bh if body else 0)
        top = text_box.top() + (text_box.height() - total) / 2
        align = Qt.AlignmentFlag.AlignLeft if image is not None else Qt.AlignmentFlag.AlignHCenter
        if title:
            draw_text(p, QRectF(text_box.left(), top, text_box.width(), th), title, tf, color, shadow, align | Qt.AlignmentFlag.AlignTop)
        if body:
            accent = QColor("#D4A843") if color.lightnessF() > 0.5 else QColor("#1F7A8C")
            p.fillRect(QRectF(text_box.left() if image is not None else W / 2 - 60, top + th + 16, 120, 6), accent)
            draw_text(p, QRectF(text_box.left(), top + th + 40, text_box.width(), bh), body, bf, color, shadow, align | Qt.AlignmentFlag.AlignTop)
        p.restore(); return

    text = slide.get("text", "")
    box = QRectF(margin_x, margin_y, W - 2 * margin_x, H - 2 * margin_y - footer_h)
    if slide.get("kind") == "scripture":
        font = fit_font(text, fam, max(400, wt - 100), min(maxpx, 76), box)
    else:
        font = fit_font(text, fam, wt, maxpx, box, keep_lines=True)
    draw_text(p, box, text, font, color, shadow)

    if footer:
        ff = QFont(fam); ff.setPixelSize(26 if slide.get("kind") == "song" else 34); ff.setWeight(QFont.Weight.Medium)
        fc = QColor(color); fc.setAlphaF(0.85)
        frect = QRectF(margin_x, H - margin_y / 2 - footer_h, W - 2 * margin_x, footer_h)
        al = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom if slide.get("kind") == "song" else Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom
        draw_text(p, frect, footer, ff, fc, shadow, al)
    p.restore()
