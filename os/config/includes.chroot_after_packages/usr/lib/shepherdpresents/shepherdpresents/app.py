"""ShepherdPresents — worship presentation for ShepherdOS."""
import datetime as dt
import os
import shutil
import sys
import time

from PyQt6.QtCore import QProcess, QSize, Qt, QTimer, QRectF, QUrl
from PyQt6.QtGui import QAction, QColor, QDesktopServices, QFont, QGuiApplication, QIcon, QImage, QKeySequence, QPainter, QPixmap
from PyQt6.QtWidgets import (
    QAbstractItemView, QApplication, QCheckBox, QComboBox, QDateEdit, QDialog, QDialogButtonBox, QFileDialog,
    QFontComboBox, QFormLayout, QFrame, QGridLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QMainWindow, QMessageBox, QPlainTextEdit, QPushButton, QSizePolicy, QSpinBox, QSplitter,
    QStatusBar, QTableWidget, QTableWidgetItem, QTabWidget, QToolBar, QToolButton, QVBoxLayout, QWidget, QMenu,
)

from . import account_ui, cloud, model, render, stream_link
from .model import Context, Service, ServiceItem, Song, SYSTEM_DATA, USER_DATA, VIDEO_EXT, IMAGE_EXT
from .output import ConfidenceWindow, OutputWindow, SlideView, VideoBackground, auto_screens, place_on_screen

APP = "ShepherdPresents"
THUMB = QSize(256, 144)

STYLE = """
* { color: #D1D5D9; }
QMainWindow, QDialog, QWidget { background: #071920; }
QToolBar { background: #0B2A33; border: 0; border-bottom: 1px solid #12404b; spacing: 6px; padding: 6px 10px; }
QToolBar QWidget { background: transparent; }
QToolBar QToolButton { background: transparent; padding: 6px 12px; border-radius: 8px; font-weight: 500; color: #D1D5D9; }
QToolBar QToolButton:hover { background: #12404b; }
QToolBar QToolButton:checked { background: #2FA4B5; color: #071920; }
QToolButton#danger:checked { background: #e5383b; color: white; }
QLabel { background: transparent; }
QLabel#panelTitle { font-family: Montserrat; font-weight: 700; font-size: 13px; color: #ffffff; padding: 2px 2px 6px 2px; }
QLabel#hint { color: #9DA7AC; }
QListWidget, QPlainTextEdit, QLineEdit, QTableWidget {
  background: #0B2A33; border: 1px solid #12404b; border-radius: 8px; padding: 4px; color: #D1D5D9;
  selection-background-color: #1F7A8C; selection-color: #ffffff; }
QComboBox, QSpinBox, QDateEdit, QFontComboBox { background: #0B2A33; border: 1px solid #12404b; border-radius: 6px; padding: 4px 8px; color: #D1D5D9; }
QComboBox QAbstractItemView { background: #0B2A33; color: #D1D5D9; selection-background-color: #1F7A8C; }
QListWidget::item { padding: 6px; border-radius: 6px; }
QListWidget::item:selected { background: #145B66; color: #ffffff; }
QListWidget#slides::item { padding: 4px; margin: 4px; border: 2px solid transparent; border-radius: 8px; }
QListWidget#slides::item:selected { background: transparent; border: 2px solid #38C6D7; }
QPushButton { background: #0B2A33; border: 1px solid #1d4f5a; border-radius: 8px; padding: 6px 12px; color: #D1D5D9; }
QPushButton:hover { background: #12404b; }
QPushButton#primary { background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #1F7A8C, stop:1 #2FA4B5); color: white; border: 0; font-weight: 600; }
QPushButton#primary:hover { background: #2FA4B5; }
QCheckBox { background: transparent; }
QTabWidget::pane { border: 0; }
QTabBar::tab { padding: 7px 14px; border: 0; color: #9DA7AC; font-weight: 500; background: transparent; }
QTabBar::tab:selected { color: #ffffff; border-bottom: 2px solid #D4A843; }
QHeaderView::section { background: #0B2A33; color: #9DA7AC; border: 0; padding: 4px; }
QSplitter::handle { background: #0B2A33; }
QStatusBar { background: #0B2A33; color: #9DA7AC; }
QScrollBar:vertical { background: #071920; width: 10px; } QScrollBar::handle:vertical { background: #145B66; border-radius: 5px; min-height: 24px; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; }
QFrame#card { background: #0B2A33; border: 1px solid #12404b; border-radius: 12px; }
QLabel#liveTag { background: #e5383b; color: white; border-radius: 4px; padding: 1px 8px; font-weight: 700; }
QLabel#nextTag { background: #145B66; color: white; border-radius: 4px; padding: 1px 8px; font-weight: 700; }
"""


SHORT_NAMES = {"New service": "New", "Open…": "Open", "CCLI report": "CCLI", "Settings": "⚙", "Logo": "Logo",
               "Clear words": "Clear", "Save": "Save", "Black": "Black"}

NAV_KEYS = (Qt.Key.Key_Space, Qt.Key.Key_Right, Qt.Key.Key_Left, Qt.Key.Key_PageDown, Qt.Key.Key_PageUp, Qt.Key.Key_Escape)


def thumb(ctx, slide, size=THUMB):
    img = QImage(size, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.black)
    p = QPainter(img)
    render.render(p, QRectF(0, 0, size.width(), size.height()), slide, ctx.settings, "normal")
    p.end()
    return QPixmap.fromImage(img)


def media_thumb(path, size=QSize(160, 90)):
    img = render.load_image(path)
    pm = QPixmap(size); pm.fill(QColor("#0B2A33"))
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    render.draw_cover(p, img, QRectF(0, 0, size.width(), size.height()))
    if path.lower().endswith(VIDEO_EXT):
        p.setPen(Qt.PenStyle.NoPen); p.setBrush(QColor(0, 0, 0, 140))
        p.drawRoundedRect(QRectF(6, size.height() - 24, 46, 18), 4, 4)
        p.setPen(QColor("white")); f = QFont(); f.setPixelSize(11); f.setBold(True); p.setFont(f)
        p.drawText(QRectF(6, size.height() - 24, 46, 18), int(Qt.AlignmentFlag.AlignCenter), "▶ Video")
    p.end()
    return pm


def panel(title, *widgets, hint=None):
    w = QWidget(); lay = QVBoxLayout(w); lay.setContentsMargins(10, 10, 10, 10); lay.setSpacing(8)
    t = QLabel(title); t.setObjectName("panelTitle"); lay.addWidget(t)
    if hint:
        h = QLabel(hint); h.setObjectName("hint"); h.setWordWrap(True); lay.addWidget(h)
    for x in widgets:
        if isinstance(x, QWidget):
            lay.addWidget(x)
        else:
            lay.addLayout(x)
    return w


def row(*widgets, stretch_first=False):
    h = QHBoxLayout(); h.setSpacing(6)
    for i, w in enumerate(widgets):
        h.addWidget(w, 1 if (stretch_first and i == 0) else 0)
    if not stretch_first:
        h.addStretch(1)
    return h


def button(text, slot, primary=False, tip=None):
    b = QPushButton(text)
    if primary:
        b.setObjectName("primary")
    if tip:
        b.setToolTip(tip)
    b.clicked.connect(slot)
    return b


# ------------------------------------------------------------------ dialogs
class SongEditor(QDialog):
    def __init__(self, ctx, song, parent=None):
        super().__init__(parent)
        self.ctx, self.song = ctx, song
        self.setWindowTitle("Edit song" if song.sections else "New song")
        self.resize(900, 680)
        f = QFormLayout()
        self.title = QLineEdit(song.title); self.author = QLineEdit(song.author)
        self.copyright = QLineEdit(song.copyright); self.ccli = QLineEdit(song.ccli)
        self.ccli.setPlaceholderText("Optional. If you have it, it shows on the slide")
        self.copyright.setPlaceholderText("e.g. 2004 Example Music Publishing, or Public Domain")
        f.addRow("Title", self.title); f.addRow("Written by", self.author)
        f.addRow("Copyright", self.copyright); f.addRow("CCLI Song # (optional)", self.ccli)
        self.lyrics = QPlainTextEdit(song.lyrics_text() or "[Verse 1]\n\n\n[Chorus]\n")
        self.lyrics.setFont(QFont("DejaVu Sans Mono", 11))
        self.order = QLineEdit(", ".join(song.order))
        self.order.setPlaceholderText("Verse 1, Chorus, Verse 2, Chorus")
        self.preview = QListWidget(); self.preview.setViewMode(QListWidget.ViewMode.IconMode)
        self.preview.setIconSize(QSize(208, 117)); self.preview.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.preview.setSpacing(4); self.preview.setMinimumWidth(250)
        self.lyrics.textChanged.connect(self._refresh); self.order.textChanged.connect(self._refresh)
        left = QVBoxLayout(); left.addLayout(f)
        lab = QLabel("Lyrics. Start each part with a heading in brackets, like [Verse 1] or [Chorus]."); lab.setObjectName("hint")
        left.addWidget(lab); left.addWidget(self.lyrics, 1)
        left.addWidget(QLabel("Order (leave blank to use the order above)")); left.addWidget(self.order)
        body = QHBoxLayout(); body.addLayout(left, 3)
        pv = QVBoxLayout(); pv.addWidget(QLabel("Slides")); pv.addWidget(self.preview); body.addLayout(pv, 2)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self._save); bb.rejected.connect(self.reject)
        lay = QVBoxLayout(self); lay.addLayout(body, 1); lay.addWidget(bb)
        self._refresh()

    def _apply(self, s):
        s.title = self.title.text().strip() or "Untitled song"
        s.author = self.author.text().strip(); s.copyright = self.copyright.text().strip()
        s.ccli = "".join(ch for ch in self.ccli.text() if ch.isdigit())
        s.set_lyrics_text(self.lyrics.toPlainText())
        wanted = [x.strip() for x in self.order.text().split(",") if x.strip()]
        labels = [x["label"] for x in s.sections]
        if wanted:
            s.order = [x for x in wanted if x in labels] or labels

    def _refresh(self):
        tmp = Song(self.song.to_dict()); self._apply(tmp)
        self.preview.clear()
        for sl in tmp.slides(self.ctx.settings):
            it = QListWidgetItem(QIcon(thumb(self.ctx, sl, QSize(208, 117))), sl["label"]); self.preview.addItem(it)

    def _save(self):
        self._apply(self.song)
        if not self.song.sections:
            QMessageBox.warning(self, APP, "Add some lyrics before saving."); return
        self.song.save(); self.accept()


class AnnouncementsEditor(QDialog):
    def __init__(self, ctx, item, parent=None):
        super().__init__(parent)
        self.ctx, self.item = ctx, item
        self.setWindowTitle("Announcements"); self.resize(880, 560)
        self.slides = [dict(s) for s in item.data.get("slides", [])] or [{"title": "", "body": "", "image": ""}]
        self.name = QLineEdit(item.data.get("name", "Announcements"))
        self.list = QListWidget(); self.list.currentRowChanged.connect(self._load)
        self.t = QLineEdit(); self.b = QPlainTextEdit(); self.img = QLineEdit(); self.img.setReadOnly(True)
        self.t.setPlaceholderText("Youth group, Wednesday 7 PM")
        self.b.setPlaceholderText("Details people need: where, when, who to contact.")
        for w in (self.t, self.img):
            w.textChanged.connect(self._store)
        self.b.textChanged.connect(self._store)
        self.preview = SlideView(ctx, None, fade_ms=0); self.preview.setMinimumSize(384, 216)
        form = QFormLayout(); form.addRow("Title", self.t); form.addRow("Details", self.b)
        form.addRow("Picture", row(self.img, button("Choose…", self._pick), button("Remove", lambda: self.img.setText("")), stretch_first=True))
        left = QVBoxLayout(); left.addWidget(QLabel("Slides")); left.addWidget(self.list, 1)
        left.addLayout(row(button("Add slide", self._add), button("Delete slide", self._del)))
        right = QVBoxLayout(); right.addLayout(form); right.addWidget(self.preview, 1)
        body = QHBoxLayout(); body.addLayout(left, 1); body.addLayout(right, 2)
        self.secs = QSpinBox(); self.secs.setRange(3, 120); self.secs.setValue(int(item.data.get("seconds", ctx.settings.get("announcement_seconds", 8))))
        self.secs.setSuffix(" seconds per slide")
        top = QFormLayout(); top.addRow("Name", self.name); top.addRow("When live, advance every", self.secs)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self._save); bb.rejected.connect(self.reject)
        lay = QVBoxLayout(self); lay.addLayout(top); lay.addLayout(body, 1); lay.addWidget(bb)
        self._fill(); self.list.setCurrentRow(0)

    def _fill(self):
        cur = max(0, self.list.currentRow())
        self.list.blockSignals(True); self.list.clear()
        for i, s in enumerate(self.slides):
            self.list.addItem(s.get("title") or f"Slide {i + 1}")
        self.list.blockSignals(False); self.list.setCurrentRow(min(cur, len(self.slides) - 1))

    def _load(self, i):
        if i < 0: return
        s = self.slides[i]
        for w, k in ((self.t, "title"), (self.img, "image")):
            w.blockSignals(True); w.setText(s.get(k, "")); w.blockSignals(False)
        self.b.blockSignals(True); self.b.setPlainText(s.get("body", "")); self.b.blockSignals(False)
        self._show()

    def _store(self):
        i = self.list.currentRow()
        if i < 0: return
        self.slides[i] = {"title": self.t.text(), "body": self.b.toPlainText(), "image": self.img.text()}
        self.list.item(i).setText(self.t.text() or f"Slide {i + 1}")
        self._show()

    def _show(self):
        i = self.list.currentRow(); s = self.slides[i]
        self.preview.show_slide({"kind": "announcement", "title": s["title"], "text": s["body"], "image": s.get("image", ""),
                                 "background": self.item.data.get("background")}, animate=False)

    def _pick(self):
        p, _ = QFileDialog.getOpenFileName(self, "Choose a picture", os.path.expanduser("~/Pictures"), "Images (*.png *.jpg *.jpeg *.webp)")
        if p: self.img.setText(p)

    def _add(self):
        self.slides.append({"title": "", "body": "", "image": ""}); self._fill(); self.list.setCurrentRow(len(self.slides) - 1); self.t.setFocus()

    def _del(self):
        if len(self.slides) > 1:
            self.slides.pop(self.list.currentRow()); self._fill(); self._load(self.list.currentRow())

    def _save(self):
        self.item.data.update(name=self.name.text() or "Announcements", seconds=self.secs.value(),
                              slides=[s for s in self.slides if s["title"] or s["body"] or s.get("image")])
        self.accept()


class SettingsDialog(QDialog):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx; s = ctx.settings
        self.setWindowTitle("Settings"); self.resize(620, 640)
        self.church = QLineEdit(s["church_name"]); self.lic = QLineEdit(s["ccli_license"])
        self.lic.setPlaceholderText("Optional. Your church's CCLI license number")
        self.show_ccli = QCheckBox("Show the song's CCLI information on song slides"); self.show_ccli.setChecked(bool(s["show_ccli"]))
        self.logo = QLineEdit(s.get("logo", "")); self.logo.setReadOnly(True)
        self.font = QFontComboBox(); self.font.setCurrentFont(QFont(s["font_family"]))
        self.size = QSpinBox(); self.size.setRange(40, 160); self.size.setValue(int(s["max_font_px"])); self.size.setSuffix(" px (largest)")
        self.bold = QCheckBox("Bold lyrics"); self.bold.setChecked(int(s["font_weight"]) >= 600)
        self.color = QComboBox(); self.color.addItems(["Automatic (light or dark to suit the background)", "White", "Black"])
        self.color.setCurrentIndex({"auto": 0, "#ffffff": 1, "#000000": 2}.get(s["text_color"], 0))
        self.shadow = QCheckBox("Soft shadow behind words"); self.shadow.setChecked(bool(s["text_shadow"]))
        self.lines = QSpinBox(); self.lines.setRange(1, 12); self.lines.setValue(int(s["lines_per_slide"])); self.lines.setSuffix(" lines")
        self.tr = QComboBox()
        for code, name in ctx.bible.translations:
            self.tr.addItem(f"{code} — {name}", code)
        self.tr.setCurrentIndex(max(0, self.tr.findData(s["translation"])))
        self.screen = QComboBox(); self.screen.addItem("Automatic (second screen)", -1)
        self.conf = QComboBox(); self.conf.addItem("Automatic (third screen)", -1)
        for i, scr in enumerate(QGuiApplication.screens()):
            g = scr.geometry(); name = f"Screen {i + 1}: {scr.name()} ({g.width()}×{g.height()})" + ("  — this computer" if i == 0 else "")
            self.screen.addItem(name, i); self.conf.addItem(name, i)
        self.screen.setCurrentIndex(max(0, self.screen.findData(int(s["output_screen"]))))
        self.conf.setCurrentIndex(max(0, self.conf.findData(int(s.get("confidence_screen", -1)))))
        self.use_conf = QCheckBox("Use a confidence monitor (lyrics, next slide, clock and messages for the stage)")
        self.use_conf.setChecked(bool(s.get("use_confidence", True)))
        f = QFormLayout(self)
        f.addRow(QLabel("<b>Church</b>")); f.addRow("Church name", self.church)
        f.addRow("Logo", row(self.logo, button("Choose…", self._pick), button("Remove", lambda: self.logo.setText("")), stretch_first=True))
        f.addRow(QLabel("<b>Copyright</b>")); f.addRow("CCLI License # (optional)", self.lic); f.addRow("", self.show_ccli)
        f.addRow(QLabel("<b>Words on screen</b>")); f.addRow("Font", self.font); f.addRow("Size", self.size); f.addRow("", self.bold)
        f.addRow("Color", self.color); f.addRow("", self.shadow); f.addRow("Lyrics per slide, up to", self.lines)
        f.addRow("Default Bible", self.tr)
        f.addRow(QLabel("<b>Screens</b>")); f.addRow("Audience (projector or TV)", self.screen)
        f.addRow("", self.use_conf); f.addRow("Confidence monitor", self.conf)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self._save); bb.rejected.connect(self.reject); f.addRow(bb)

    def _pick(self):
        p, _ = QFileDialog.getOpenFileName(self, "Choose your church logo", os.path.expanduser("~/Pictures"), "Images (*.png *.jpg *.jpeg *.svg *.webp)")
        if p: self.logo.setText(p)

    def _save(self):
        s = self.ctx.settings
        s.update(church_name=self.church.text().strip(), ccli_license="".join(c for c in self.lic.text() if c.isdigit()),
                 show_ccli=self.show_ccli.isChecked(), logo=self.logo.text(), font_family=self.font.currentFont().family(),
                 max_font_px=self.size.value(), font_weight=700 if self.bold.isChecked() else 500,
                 text_color=["auto", "#ffffff", "#000000"][self.color.currentIndex()], text_shadow=self.shadow.isChecked(),
                 lines_per_slide=self.lines.value(), translation=self.tr.currentData(), output_screen=self.screen.currentData(),
                 confidence_screen=self.conf.currentData(), use_confidence=self.use_conf.isChecked())
        s.save(); self.accept()


class CCLIReport(QDialog):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setWindowTitle("CCLI song report"); self.resize(640, 520)
        self.since = QDateEdit(dt.date.today() - dt.timedelta(days=180)); self.since.setCalendarPopup(True)
        self.since.dateChanged.connect(self._fill)
        self.table = QTableWidget(0, 3); self.table.setHorizontalHeaderLabels(["Song", "CCLI Song #", "Times used"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().hide(); self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        hint = QLabel("ShepherdPresents counts each song once per day it's shown. Copy these totals into your "
                      "CCLI reporting when CCLI asks for them. Public-domain songs aren't listed.")
        hint.setWordWrap(True); hint.setObjectName("hint")
        lay = QVBoxLayout(self); lay.addWidget(hint); lay.addLayout(row(QLabel("Songs used since"), self.since))
        lay.addWidget(self.table, 1)
        lay.addLayout(row(button("Save as spreadsheet (CSV)…", self._export), button("Close", self.accept)))
        self._fill()

    def _fill(self):
        rows = self.ctx.usage.summary(self.since.date().toString("yyyy-MM-dd"))
        self.table.setRowCount(len(rows))
        for i, (t, n, c) in enumerate(rows):
            for j, v in enumerate((t, n, str(c))):
                self.table.setItem(i, j, QTableWidgetItem(v))
        self.rows = rows

    def _export(self):
        p, _ = QFileDialog.getSaveFileName(self, "Save report", os.path.expanduser(f"~/Documents/CCLI report {dt.date.today()}.csv"), "CSV (*.csv)")
        if p:
            import csv
            with open(p, "w", newline="") as f:
                w = csv.writer(f); w.writerow(["Song", "CCLI Song #", "Times used"]); w.writerows(self.rows)


# ------------------------------------------------------------------ main window
def media_choices(files, images_only=True):
    out = []
    for f in files:
        if images_only and f.lower().endswith(VIDEO_EXT):
            continue
        out.append((model.media_name(f), f))
    return out


class StreamDialog(QDialog):
    """Link to ShepherdStream by its phone code."""
    def __init__(self, main):
        super().__init__(main)
        self.main = main
        self.setWindowTitle("Lyrics and lower thirds on your livestream"); self.setMinimumWidth(620)
        lay = QVBoxLayout(self)
        t = QLabel("Send the lyrics and Bible verses on screen, lower thirds and pictures to your livestream. "
                   "ShepherdStream can be on this computer or another one. In ShepherdStream, the code is next to "
                   "<b>Phone code</b> at the top.")
        t.setWordWrap(True); lay.addWidget(t)
        self.code = QLineEdit(stream_link.pretty_code(main.stream.code)); self.code.setPlaceholderText("ABCD-EFGH")
        f = self.code.font(); f.setPointSize(f.pointSize() + 6); self.code.setFont(f); self.code.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.code.textEdited.connect(lambda t: self.code.setText(stream_link.pretty_code(stream_link.clean_code(t))))
        lay.addWidget(self.code)
        local = stream_link.local_studio_code()
        if local:
            b = QPushButton(f"Use ShepherdStream on this computer ({stream_link.pretty_code(local)})")
            b.clicked.connect(lambda: self.code.setText(stream_link.pretty_code(local))); lay.addWidget(b)
        # churches that stream with OBS, vMix, Ecamm…: a web page that shows just the words and lower thirds
        h = QLabel("<b>With OBS, vMix, Ecamm or another streaming app</b>"); lay.addSpacing(8); lay.addWidget(h)
        self.obs_hint = QLabel("Get a web address to add to your streaming app. It shows just the words, lower thirds "
                               "and pictures, over a see-through or green background.")
        self.obs_hint.setObjectName("hint"); self.obs_hint.setWordWrap(True); lay.addWidget(self.obs_hint)
        self.obs_url = QLineEdit(); self.obs_url.setReadOnly(True)
        self.obs_copy = QPushButton("Copy"); self.obs_copy.clicked.connect(self._copy)
        self.obs_green = QPushButton("Open green-screen window"); self.obs_green.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl(stream_link.lower_thirds_url(self.obs_code, "green"))))
        self.obs_setup = QPushButton("Set up lower thirds for my streaming app"); self.obs_setup.clicked.connect(self._setup_obs)
        lay.addLayout(row(self.obs_url, self.obs_copy, stretch_first=True)); lay.addLayout(row(self.obs_green, self.obs_setup))
        self.obs_code = main.stream_obs_code()
        self._show_obs(main.stream.code and main.stream.code == self.obs_code)
        self.state = QLabel(""); self.state.setObjectName("hint"); self.state.setWordWrap(True); lay.addWidget(self.state)
        main.stream.status.connect(self._show); self._show({"state": main.stream._cur, "studio": main.stream.studio})
        bb = QDialogButtonBox()
        unlink = bb.addButton("Unlink", QDialogButtonBox.ButtonRole.DestructiveRole); unlink.clicked.connect(self._unlink)
        unlink.setVisible(bool(main.stream.code))
        link = bb.addButton("Link", QDialogButtonBox.ButtonRole.AcceptRole); link.setObjectName("primary"); link.clicked.connect(self._link)
        bb.addButton(QDialogButtonBox.StandardButton.Close).clicked.connect(self.reject)
        lay.addWidget(bb)
        if not main.stream.available:
            self.state.setText("This copy of ShepherdPresents can't link to ShepherdStream. Install the latest update.")
            link.setEnabled(False)

    def _show_obs(self, on):
        if on:
            self.obs_url.setText(stream_link.lower_thirds_url(self.obs_code))
            self.obs_hint.setText("Add this address as a <b>Browser source</b> (1920 × 1080). Its background is see-through, so the "
                                  "words sit over your camera. No browser source? Open the green-screen window and use a window "
                                  "capture with a chroma key.")
        for w in (self.obs_url, self.obs_copy, self.obs_green):
            w.setVisible(bool(on))
        self.obs_setup.setVisible(not on)

    def _setup_obs(self):
        self.obs_code = self.main.stream_obs_code(create=True)
        self.main.link_stream(self.obs_code, obs=True)
        self.code.setText(stream_link.pretty_code(self.obs_code))
        self._show_obs(True)

    def _copy(self):
        QApplication.clipboard().setText(self.obs_url.text()); self.obs_copy.setText("Copied")

    def _show(self, st):
        lt = (st.get("studio") or {}).get("kind") == "lowerthirds"
        self.state.setText({"off": "Not linked.", "connecting": "Connecting…",
                            "waiting": "Looking for ShepherdStream or the lower-thirds page with that code… Make sure it's open.",
                            "linked": "Linked to the lower-thirds page." if lt else "Linked. ShepherdStream is getting what you show.",
                            "error": "Can't reach the connection service. Check the internet."}.get(st.get("state"), ""))

    def _link(self):
        c = stream_link.clean_code(self.code.text())
        if len(c) != 8:
            self.state.setText("The code has 8 letters and numbers, like ABCD-EFGH."); return
        self.main.link_stream(c); self.accept()

    def _unlink(self):
        self.main.link_stream(""); self.accept()

    def done(self, r):
        try:
            self.main.stream.status.disconnect(self._show)
        except TypeError:
            pass
        super().done(r)


class LowerThirdDialog(QDialog):
    def __init__(self, main, data=None):
        super().__init__(main)
        self.main = main
        self.setWindowTitle("Lower third for the livestream"); self.setMinimumWidth(560)
        d = data or {}
        lay = QVBoxLayout(self)
        t = QLabel("Shows at the bottom of the livestream picture, over the camera. It isn't shown on the projector.")
        t.setObjectName("hint"); t.setWordWrap(True); lay.addWidget(t)
        self.l1 = QLineEdit(d.get("line1", "")); self.l1.setPlaceholderText("Name, e.g. Pastor Jane Smith")
        self.l2 = QLineEdit(d.get("line2", "")); self.l2.setPlaceholderText("Second line, e.g. Sermon: The Good Shepherd")
        self.img = QComboBox(); self.img.addItem("No graphic, use the words above", "")
        for name, f in media_choices(main.media_files()):
            self.img.addItem(name, f)
        if d.get("image"):
            i = self.img.findData(d["image"])
            if i < 0:
                self.img.addItem(model.media_name(d["image"]), d["image"]); i = self.img.count() - 1
            self.img.setCurrentIndex(i)
        form = QFormLayout(); form.addRow("First line", self.l1); form.addRow("Second line", self.l2)
        form.addRow("Or your own graphic", self.img)
        lay.addLayout(form)
        h = QLabel("A PNG with a see-through background works best; a 16:9 one covers the whole picture.")
        h.setObjectName("hint"); h.setWordWrap(True); lay.addWidget(h)
        self.preview = SlideView(main.ctx, None, fade_ms=0); self.preview.setMinimumSize(480, 270); lay.addWidget(self.preview, 1)
        for w in (self.l1, self.l2):
            w.textChanged.connect(self._show)
        self.img.currentIndexChanged.connect(self._show)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self._save); bb.rejected.connect(self.reject); lay.addWidget(bb)
        self._show()

    def values(self):
        return {"line1": self.l1.text().strip(), "line2": self.l2.text().strip(), "image": self.img.currentData() or ""}

    def _show(self):
        self.preview.show_slide({"kind": "lowerthird", **self.values()}, animate=False)

    def _save(self):
        v = self.values()
        if v["line1"] or v["line2"] or v["image"]:
            self.accept()


class OverlayDialog(QDialog):
    """A picture or logo on top of an item's slides."""
    def __init__(self, main, item):
        super().__init__(main)
        self.main, self.item = main, item
        self.setWindowTitle("Picture on top of the slides"); self.setMinimumWidth(600)
        ov = item.data.get("overlay") or {}
        lay = QVBoxLayout(self)
        t = QLabel(f"Puts a picture or logo over the words of “{item.title(main.ctx)}”."); t.setObjectName("hint"); lay.addWidget(t)
        self.pic = QComboBox(); self.pic.addItem("No picture", "")
        for name, f in media_choices(main.media_files()):
            self.pic.addItem(name, f)
        if ov.get("ref"):
            i = self.pic.findData(ov["ref"])
            if i < 0:
                self.pic.addItem(model.media_name(ov["ref"]), ov["ref"]); i = self.pic.count() - 1
            self.pic.setCurrentIndex(i)
        self.pos = QComboBox()
        for label, v in (("Top right", "tr"), ("Top left", "tl"), ("Bottom right", "br"), ("Bottom left", "bl"), ("Middle", "center")):
            self.pos.addItem(label, v)
        self.pos.setCurrentIndex(max(0, self.pos.findData(ov.get("pos", "tr"))))
        self.size = QSpinBox(); self.size.setRange(5, 100); self.size.setSuffix(" % of the width"); self.size.setValue(int(ov.get("size", 20)))
        form = QFormLayout(); form.addRow("Picture", self.pic); form.addRow("Where", self.pos); form.addRow("Size", self.size)
        lay.addLayout(form)
        self.preview = SlideView(main.ctx, None, fade_ms=0); self.preview.setMinimumSize(480, 270); lay.addWidget(self.preview, 1)
        self.pic.currentIndexChanged.connect(self._show); self.pos.currentIndexChanged.connect(self._show); self.size.valueChanged.connect(self._show)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self._save); bb.rejected.connect(self.reject); lay.addWidget(bb)
        self._show()

    def value(self):
        ref = self.pic.currentData()
        return {"ref": ref, "pos": self.pos.currentData(), "size": self.size.value()} if ref else None

    def _show(self):
        slides = self.item.slides(self.main.ctx)
        sl = dict(slides[0]) if slides else {"kind": "blank"}
        sl.pop("overlay", None)
        if self.value():
            sl["overlay"] = self.value()
        self.preview.show_slide(sl, animate=False)

    def _save(self):
        v = self.value()
        if v:
            self.item.data["overlay"] = v
        else:
            self.item.data.pop("overlay", None)
        self.accept()


class Main(QMainWindow):
    def __init__(self, account=None):
        super().__init__()
        self.account = account
        self.store = model.CLOUD
        self._syncing = False
        self._pending_lock = None
        self.ctx = Context()
        self.setWindowTitle(APP); self.setWindowIcon(QIcon.fromTheme("shepherdpresents"))
        self.resize(1600, 960)
        self.video = VideoBackground(self)
        self.output = OutputWindow(self.ctx, self.video)
        self.confidence = ConfidenceWindow(self.ctx)
        self.service = Service()
        self.live = {"item": None, "slides": [], "index": -1}
        self.state = "normal"
        self.loop_timer = QTimer(self); self.loop_timer.timeout.connect(self._loop_next)
        who = (account.user_name if account is not None and account.signed_in else "") or "ShepherdPresents"
        self.stream = stream_link.StreamLink(f"{who} ({cloud.device_name()})", cloud._CTX)
        self.stream_lower = None      # the lower third on the livestream: {"key", "line1", "line2", "image"}
        self.stream_full = None       # picture or video over the camera: {"ref", "fit"}
        self._url_cache = {}
        self._build_ui()
        self.stream.status.connect(self._stream_status)
        self._load_logo()
        self._open_last()
        self.statusBar().showMessage("Ready. Click a slide to put it on screen. Space or → for next, ← for previous.")
        if self.store is not None:
            self.sync_timer = QTimer(self); self.sync_timer.setInterval(20000); self.sync_timer.timeout.connect(self._sync)
            self.sync_timer.start(); QTimer.singleShot(500, lambda: self._sync(manual=True))
        # link to ShepherdStream: the code used last time, or ShepherdStream open on this computer
        self.stream_conf = os.path.join(USER_DATA, "stream.json")
        self._auto_stream()
        self.stream_timer = QTimer(self); self.stream_timer.setInterval(10000); self.stream_timer.timeout.connect(self._auto_stream)
        self.stream_timer.start()

    # ---------- layout
    def _build_ui(self):
        tb = QToolBar(); tb.setMovable(False); tb.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        tb.setIconSize(QSize(18, 18)); self.addToolBar(tb)
        def act(text, icon, slot, keys=None, checkable=False, tip=None):
            a = QAction(QIcon.fromTheme(icon), text, self); a.triggered.connect(slot); a.setCheckable(checkable)
            if keys: a.setShortcut(QKeySequence(keys))
            if tip: a.setToolTip(tip)
            tb.addAction(a); return a
        self.a_new = act("New service", "document-new", self.new_service, "Ctrl+N")
        self.a_open = act("Open…", "document-open", self.open_service, "Ctrl+O")
        self.a_save = act("Save", "document-save", self.save_service, "Ctrl+S")
        tb.addSeparator()
        self.a_output = act("Show on screens", "video-display", self.toggle_output, "Ctrl+Return", True,
                            "Open the audience screen and the confidence monitor")
        tb.addSeparator()
        self.a_black = act("Black", "media-playback-stop", lambda c: self.set_state("black", c), "B", True, "Black screen (B)")
        self.a_clear = act("Clear words", "edit-clear", lambda c: self.set_state("clear", c), "C", True, "Hide the words, keep the background (C)")
        self.a_logo = act("Logo", "emblem-favorite", lambda c: self.set_state("logo", c), "L", True, "Show your church logo (L)")
        tb.widgetForAction(self.a_black).setObjectName("danger")
        tb.addSeparator()
        self.a_stream = act("Stream", "network-transmit", self.open_stream, None, False,
                            "Send lyrics, lower thirds and pictures to ShepherdStream")
        spacer = QWidget(); spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred); tb.addWidget(spacer)
        self.a_ccli = act("CCLI report", "x-office-spreadsheet", self.ccli_report)
        self.a_settings = act("Settings", "preferences-system", self.open_settings, "Ctrl+,")
        self._toolbar = tb
        if self.account is not None and self.account.signed_in:
            self.sync_label = QLabel(""); self.sync_label.setObjectName("hint")
            name = self.account.church_name or "Church"
            ab = QToolButton(); ab.setText(f"{name[:22] + '…' if len(name) > 23 else name}  ▾")
            self.account_btn = ab
            ab.setIcon(QIcon.fromTheme("avatar-default")); ab.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            ab.setToolTip(f"Signed in as {self.account.user_name}")
            ab.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
            m = QMenu(ab)
            who = m.addAction(f"{self.account.user_name} · {self.account.church_name}"); who.setEnabled(False)
            acc = self.account.access
            if self.account.data.get("admin_session"):
                t = m.addAction("Global admin training session"); t.setEnabled(False)
            if acc.get("mode") == "trial" and acc.get("trial_ends"):
                try:
                    ends = dt.datetime.fromisoformat(acc["trial_ends"].replace("Z", "+00:00")).date()
                    t = m.addAction(f"Free trial until {ends:%B} {ends.day}"); t.setEnabled(False)
                except ValueError:
                    pass
            m.addSeparator()
            m.addAction("Sync now", lambda: self._sync(manual=True))
            m.addAction("Edit songs and media on ShepherdSyncs…", lambda: account_ui.open_url(cloud.WEBSITE + "/presents"))
            m.addSeparator()
            m.addAction("Sign out", self._sign_out)
            ab.setMenu(m); tb.addWidget(ab)

        # library (left)
        self.lib = QTabWidget()
        # songs
        self.song_search = QLineEdit(); self.song_search.setPlaceholderText("Search titles, lyrics or CCLI #")
        self.song_search.textChanged.connect(self._fill_songs)
        self.song_list = QListWidget(); self.song_list.itemDoubleClicked.connect(lambda *_: self.add_song())
        songs_tab = panel("Songs", self.song_search, self.song_list,
                          row(button("Add to service", self.add_song, True), button("New", self.new_song),
                              button("Edit", self.edit_song)),
                          row(button("Import…", self.import_song,
                              tip="Import a lyrics .txt file, including SongSelect downloads"), button("Delete", self.delete_song)))
        self.lib.addTab(songs_tab, "Songs")
        # bible
        self.tr_box = QComboBox()
        for code, name in self.ctx.bible.translations:
            self.tr_box.addItem(code, code); self.tr_box.setItemData(self.tr_box.count() - 1, name, Qt.ItemDataRole.ToolTipRole)
        self.tr_box.setCurrentIndex(max(0, self.tr_box.findData(self.ctx.settings["translation"])))
        self.ref = QLineEdit(); self.ref.setPlaceholderText("John 3:16-18, Psalm 23, Rom 8:28")
        self.ref.returnPressed.connect(self._bible_preview); self.ref.textChanged.connect(lambda: QTimer.singleShot(250, self._bible_preview))
        self.tr_box.currentIndexChanged.connect(self._bible_preview)
        self.per = QSpinBox(); self.per.setRange(1, 6); self.per.setValue(int(self.ctx.settings["verses_per_slide"])); self.per.setSuffix(" verse(s) per slide")
        self.per.valueChanged.connect(self._bible_preview)
        self.bible_msg = QLabel(""); self.bible_msg.setObjectName("hint"); self.bible_msg.setWordWrap(True)
        self.bible_list = QListWidget(); self.bible_list.setWordWrap(True)
        bible_tab = panel("Bible", row(self.ref, self.tr_box, stretch_first=True), self.per, self.bible_msg, self.bible_list,
                          row(button("Add to service", self.add_scripture, True), button("Show now", self.show_scripture_now)),
                          hint="KJV, WEB and YLT are public domain, so they're free to display.")
        self.lib.addTab(bible_tab, "Bible")
        # media
        self.media_list = QListWidget(); self.media_list.setViewMode(QListWidget.ViewMode.IconMode)
        self.media_list.setIconSize(QSize(160, 90)); self.media_list.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.media_list.setSpacing(6); self.media_list.setWordWrap(True)
        self.media_list.itemDoubleClicked.connect(lambda *_: self.media_background())
        media_tab = panel("Backgrounds and media", self.media_list,
                          row(button("Use behind selected item", self.media_background, True),
                              button("Add to service", self.media_add)),
                          row(button("Add over background", self.media_add_contain, tip="Show the picture over the slide background, not filling the screen"),
                              button("Show on stream", self.media_to_stream, tip="Full screen over the camera on the livestream")),
                          row(button("Make default background", self.media_default), button("Add your own…", self.media_import)),
                          hint="Videos marked ▶ loop quietly behind the words. Add a video to the service on its own to play it with sound.")
        self.lib.addTab(media_tab, "Media")

        # service (middle-left)
        self.svc_name = QLineEdit(); self.svc_name.textEdited.connect(self._rename_service)
        self.svc_list = QListWidget(); self.svc_list.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.svc_list.model().rowsMoved.connect(self._service_reordered)
        self.svc_list.currentRowChanged.connect(self._select_item)
        self.svc_list.itemDoubleClicked.connect(self._edit_item)
        svc = panel("Service plan", self.svc_name, self.svc_list,
                    row(button("+ Announcements", self.add_announcements), button("+ Blank", self.add_blank)),
                    row(button("+ Lower third", self.add_lower_third, tip="A name or title for the livestream"),
                        button("Picture on top…", self.edit_overlay, tip="Put a picture or logo on top of this item's slides")),
                    row(button("Edit", lambda: self._edit_item(None)), button("Remove", self.remove_item),
                        button("↑", lambda: self.move_item(-1)), button("↓", lambda: self.move_item(1))))

        # slides (center)
        self.slide_title = QLabel(""); self.slide_title.setObjectName("panelTitle")
        self.slide_grid = QListWidget(); self.slide_grid.setObjectName("slides")
        self.slide_grid.setViewMode(QListWidget.ViewMode.IconMode); self.slide_grid.setIconSize(THUMB)
        self.slide_grid.setResizeMode(QListWidget.ResizeMode.Adjust); self.slide_grid.setMovement(QListWidget.Movement.Static)
        self.slide_grid.setSpacing(6); self.slide_grid.setUniformItemSizes(True)
        self.slide_grid.itemClicked.connect(lambda it: self.go_live(self.svc_list.currentRow(), self.slide_grid.row(it)))
        center = QWidget(); cl = QVBoxLayout(center); cl.setContentsMargins(10, 10, 10, 10)
        self.slide_stream_btn = button("Show on stream", self._slide_stream_clicked, True); self.slide_stream_btn.hide()
        cl.addLayout(row(self.slide_title, self.slide_stream_btn, stretch_first=True)); cl.addWidget(self.slide_grid, 1)
        hint = QLabel("Click a slide to show it. Space or → next, ← previous, B black, C clear, L logo.")
        hint.setObjectName("hint"); hint.setWordWrap(True); cl.addWidget(hint)

        # monitors (right)
        self.live_view = SlideView(self.ctx, self.video, fade_ms=200); self.live_view.setMinimumSize(320, 180)
        self.next_view = SlideView(self.ctx, None, fade_ms=0); self.next_view.setMinimumSize(240, 135)
        for v in (self.live_view, self.next_view):
            v.keep_ratio = True; v.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.live_label = QLabel("Nothing on screen yet"); self.live_label.setObjectName("hint")
        self.next_label = QLabel(""); self.next_label.setObjectName("hint")
        self.loop_label = QLabel(""); self.loop_label.setObjectName("hint")
        lt = QLabel("LIVE"); lt.setObjectName("liveTag"); nt = QLabel("NEXT"); nt.setObjectName("nextTag")
        right = QWidget(); rl = QVBoxLayout(right); rl.setContentsMargins(10, 10, 10, 10)
        rl.addLayout(row(lt, self.live_label)); rl.addWidget(self.live_view)
        rl.addLayout(row(button("◀ Previous", self.prev_slide), button("Next ▶", self.next_slide, True), self.loop_label))
        rl.addSpacing(12); rl.addLayout(row(nt, self.next_label)); rl.addWidget(self.next_view)
        st = QLabel("STAGE"); st.setObjectName("nextTag")
        self.stage_msg = QLineEdit(); self.stage_msg.setPlaceholderText("Message for the stage, e.g. “One more chorus”")
        self.stage_msg.returnPressed.connect(self.send_stage)
        self.stage_state = QLabel(""); self.stage_state.setObjectName("hint")
        rl.addSpacing(12); rl.addLayout(row(st, self.stage_state))
        rl.addLayout(row(self.stage_msg, button("Send", self.send_stage), button("Clear", self.clear_stage), stretch_first=True))
        rl.addLayout(row(button("Restart service timer", self.confidence.reset_timer)))
        sg = QLabel("STREAM"); sg.setStyleSheet("background:#2fb36c;color:white;border-radius:4px;padding:1px 8px;font-weight:700;")
        self.stream_state = QLabel("Not linked"); self.stream_state.setObjectName("hint")
        self.stream_lyrics = QCheckBox("Lyrics and Bible verses on the stream")
        self.stream_lyrics.setChecked(bool(self.ctx.settings.get("stream_lyrics", True)))
        self.stream_lyrics.toggled.connect(self._stream_lyrics_toggled)
        self.stream_lower_label = QLabel(""); self.stream_lower_label.setObjectName("hint")
        self.stream_full_label = QLabel(""); self.stream_full_label.setObjectName("hint")
        self.stream_lower_btn = button("Hide", lambda: self._set_stream_lower(None))
        self.stream_full_btn = button("Clear", lambda: self._set_stream_full(None))
        self.stream_box = QWidget(); sb = QVBoxLayout(self.stream_box); sb.setContentsMargins(0, 0, 0, 0)
        sb.addLayout(row(sg, self.stream_state)); sb.addWidget(self.stream_lyrics)
        sb.addLayout(row(self.stream_lower_label, self.stream_lower_btn, stretch_first=True))
        sb.addLayout(row(self.stream_full_label, self.stream_full_btn, stretch_first=True))
        rl.addSpacing(12); rl.addWidget(self.stream_box)
        rl.addStretch(1)

        split = QSplitter(Qt.Orientation.Horizontal)
        for w in (self.lib, svc, center, right):
            split.addWidget(w)
        for w in (self.lib, svc, center, right):
            w.setMinimumWidth(220)
        svc.setMinimumWidth(255)
        split.setSizes([300, 265, 345, 350])
        split.setChildrenCollapsible(False)
        self.setCentralWidget(split)
        self.setStatusBar(QStatusBar())
        if hasattr(self, "sync_label"):
            self.statusBar().addPermanentWidget(self.sync_label)
        self._fill_songs(); self._fill_media()

    # ---------- library: songs
    def _fill_songs(self):
        cur = self.current_song()
        self.song_list.clear()
        for s in self.ctx.songs.sorted(self.song_search.text()):
            sub = "Public domain" if s.copyright == "Public Domain" else (f"CCLI # {s.ccli}" if s.ccli else s.author)
            it = QListWidgetItem(f"{s.title}\n{sub}"); it.setData(Qt.ItemDataRole.UserRole, s.id)
            self.song_list.addItem(it)
            if cur and cur.id == s.id:
                self.song_list.setCurrentItem(it)

    def current_song(self):
        it = self.song_list.currentItem() if hasattr(self, "song_list") else None
        return self.ctx.songs.songs.get(it.data(Qt.ItemDataRole.UserRole)) if it else None

    def add_song(self):
        s = self.current_song()
        if s: self._add_item(ServiceItem("song", song_id=s.id))

    def new_song(self):
        s = Song({"title": ""})
        if SongEditor(self.ctx, s, self).exec():
            self.ctx.songs.reload(); self._fill_songs(); self._refresh_service()

    def edit_song(self, song=None):
        s = song or self.current_song()
        if not s: return
        copy = Song(s.to_dict(), s.path)
        if SongEditor(self.ctx, copy, self).exec():
            self.ctx.songs.reload(); self._fill_songs(); self._refresh_service()

    def import_song(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Import songs", os.path.expanduser("~/Downloads"), "Lyrics (*.txt)")
        n = 0
        for p in paths:
            try:
                with open(p, encoding="utf-8-sig", errors="replace") as f:
                    s = model.parse_song_text(f.read(), os.path.splitext(os.path.basename(p))[0])
                s.save(); n += 1
            except OSError as e:
                QMessageBox.warning(self, APP, f"Couldn't read {os.path.basename(p)}: {e}")
        if n:
            self.ctx.songs.reload(); self._fill_songs()
            self.statusBar().showMessage(f"Imported {n} song{'s' if n > 1 else ''}.", 8000)

    def delete_song(self):
        s = self.current_song()
        if not s: return
        if s.builtin:
            QMessageBox.information(self, APP, "This song comes with ShepherdPresents and can't be deleted."); return
        if QMessageBox.question(self, APP, f"Delete “{s.title}” from your song library?") == QMessageBox.StandardButton.Yes:
            self.ctx.songs.delete(s); self._fill_songs()

    # ---------- library: bible
    def _bible_preview(self):
        self.bible_list.clear()
        ref = self.ref.text().strip()
        if not ref:
            self.bible_msg.setText(""); return
        try:
            slides, display = self.ctx.bible.slides(ref, self.tr_box.currentData(), self.per.value())
        except ValueError as e:
            self.bible_msg.setText(str(e)); return
        self.bible_msg.setText(f"{display} — {len(slides)} slide{'s' if len(slides) != 1 else ''}")
        for s in slides[:60]:
            self.bible_list.addItem(f"{s['label']}\n{s['text']}")

    def _scripture_item(self):
        ref = self.ref.text().strip()
        try:
            _, display = self.ctx.bible.slides(ref, self.tr_box.currentData(), self.per.value())
        except ValueError as e:
            self.bible_msg.setText(str(e)); return None
        return ServiceItem("scripture", ref=ref, display=display, tr=self.tr_box.currentData(), per=self.per.value())

    def add_scripture(self):
        it = self._scripture_item()
        if it: self._add_item(it)

    def show_scripture_now(self):
        it = self._scripture_item()
        if it:
            self.go_live(self._add_item(it), 0)

    # ---------- library: media
    def _fill_media(self):
        self.media_list.clear()
        files = (model.list_media(os.path.join(SYSTEM_DATA, "backgrounds")) + model.list_media(os.path.join(SYSTEM_DATA, "loops"))
                 + model.list_media(os.path.join(USER_DATA, "media"))
                 + (self.store.media_files() if self.store is not None else []))
        files = [f for f in files if not (f.lower().endswith(".jpg") and os.path.exists(os.path.splitext(f)[0] + ".mp4"))]
        for f in files:
            it = QListWidgetItem(QIcon(media_thumb(f)), model.media_name(f))
            it.setData(Qt.ItemDataRole.UserRole, f); it.setToolTip(f)
            self.media_list.addItem(it)

    def media_files(self):
        files = (model.list_media(os.path.join(SYSTEM_DATA, "backgrounds")) + model.list_media(os.path.join(SYSTEM_DATA, "loops"))
                 + model.list_media(os.path.join(USER_DATA, "media"))
                 + (self.store.media_files() if self.store is not None else []))
        return [f for f in files if not (f.lower().endswith(".jpg") and os.path.exists(os.path.splitext(f)[0] + ".mp4"))]

    def media_add_contain(self):
        p = self._media_path()
        if not p: return
        if p.lower().endswith(VIDEO_EXT):
            self.statusBar().showMessage("Videos fill the screen. Use Add to service for a video.", 6000); return
        self._add_item(ServiceItem("media", path=p, fit="contain"))

    def media_to_stream(self):
        p = self._media_path()
        if p: self._set_stream_full(None if self.stream_full and self.stream_full["ref"] == p else {"ref": p})

    def _media_path(self):
        it = self.media_list.currentItem()
        return it.data(Qt.ItemDataRole.UserRole) if it else None

    def media_background(self):
        p = self._media_path(); i = self.svc_list.currentRow()
        if not p: return
        if i < 0:
            self.statusBar().showMessage("Choose an item in the service plan first, or use Make default background.", 6000); return
        self.service.items[i].data["background"] = p
        self._changed(); self._select_item(i)
        if self.live["item"] == i:
            self.go_live(i, max(0, self.live["index"]))

    def media_add(self):
        p = self._media_path()
        if p: self._add_item(ServiceItem("media", path=p))

    def media_default(self):
        p = self._media_path()
        if p:
            self.ctx.settings["default_background"] = p; self.ctx.settings.save()
            self._refresh_service(); self.statusBar().showMessage("Default background changed.", 4000)

    def media_import(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Add pictures or videos", os.path.expanduser("~"),
                                                "Pictures and videos (" + " ".join("*" + e for e in IMAGE_EXT + VIDEO_EXT) + ")")
        if paths and self.store is not None:
            self.statusBar().showMessage(f"Uploading {len(paths)} file(s) to {self.account.church_name}…")
            syncer = cloud.Syncer(self.account, self.store, self.ctx.songs.get)
            def up():
                return [syncer.upload_media(p) for p in paths]
            def done(_, err):
                self._fill_media()
                self.statusBar().showMessage(str(err) if err else "Uploaded. It's on every computer at your church now.", 8000)
            self._up_bg = account_ui.Bg(up, done, self)
            return
        for p in paths:
            shutil.copy2(p, os.path.join(USER_DATA, "media", os.path.basename(p)))
        if paths: self._fill_media()

    # ---------- service plan
    def _add_item(self, item):
        i = self.svc_list.currentRow()
        pos = i + 1 if i >= 0 else len(self.service.items)
        self.service.items.insert(pos, item)
        if self.live["item"] is not None and self.live["item"] >= pos:
            self.live["item"] += 1
        self._changed(); self.svc_list.setCurrentRow(pos)
        return pos

    def add_announcements(self):
        item = ServiceItem("announcements", name="Announcements", slides=[], seconds=self.ctx.settings["announcement_seconds"],
                           background=os.path.join(SYSTEM_DATA, "loops", "Soft Light.mp4"))
        if AnnouncementsEditor(self.ctx, item, self).exec():
            self._add_item(item)

    def add_blank(self):
        self._add_item(ServiceItem("blank", name="Background only"))

    def _edit_item(self, _):
        i = self.svc_list.currentRow()
        if i < 0: return
        it = self.service.items[i]
        if it.kind == "song":
            s = self.ctx.songs.get(it.data.get("song_id"))
            if s: self.edit_song(s)
        elif it.kind == "announcements":
            if AnnouncementsEditor(self.ctx, it, self).exec():
                self._changed(); self._select_item(i)
        elif it.is_lower_third:
            d = LowerThirdDialog(self, it.data["stream"])
            if d.exec():
                was = self.stream_lower and self.stream_lower["key"] == self._lower_key(it)
                self.service.items[i] = ServiceItem.lower_third(**d.values())
                self._changed(); self._select_item(i)
                if was: self._toggle_lower(self.service.items[i], force=True)
        elif it.kind == "media":
            if it.data.get("fit") == "contain":
                it.data.pop("fit", None)
            elif not it.data.get("path", "").lower().endswith(VIDEO_EXT):
                it.data["fit"] = "contain"
            self._changed(); self._select_item(i)
            self.statusBar().showMessage("Shown over the background." if it.data.get("fit") else "Fills the screen.", 4000)
        elif it.kind == "scripture":
            self.lib.setCurrentIndex(1); self.ref.setText(it.data["ref"])
            self.tr_box.setCurrentIndex(max(0, self.tr_box.findData(it.data.get("tr"))))

    def remove_item(self):
        i = self.svc_list.currentRow()
        if i < 0: return
        self.service.items.pop(i)
        if self.live["item"] == i:
            self.live["item"] = None
        elif self.live["item"] is not None and self.live["item"] > i:
            self.live["item"] -= 1
        self._changed(); self.svc_list.setCurrentRow(min(i, len(self.service.items) - 1))

    def move_item(self, d):
        i = self.svc_list.currentRow(); j = i + d
        if i < 0 or not 0 <= j < len(self.service.items): return
        items = self.service.items; items[i], items[j] = items[j], items[i]
        if self.live["item"] in (i, j):
            self.live["item"] = j if self.live["item"] == i else i
        self._changed(); self.svc_list.setCurrentRow(j)

    def _service_reordered(self, *_):
        ids = [self.svc_list.item(r).data(Qt.ItemDataRole.UserRole) for r in range(self.svc_list.count())]
        live_obj = self.service.items[self.live["item"]] if self.live["item"] is not None else None
        self.service.items = [self.service.items[k] for k in ids]
        if live_obj is not None:
            self.live["item"] = self.service.items.index(live_obj)
        self._changed(rebuild=True)

    def _refresh_service(self):
        cur = self.svc_list.currentRow()
        self.svc_list.blockSignals(True); self.svc_list.clear()
        for k, it in enumerate(self.service.items):
            mark = "●  " if k == self.live["item"] else ""
            li = QListWidgetItem(f"{mark}{it.title(self.ctx)}\n{it.subtitle()}"); li.setData(Qt.ItemDataRole.UserRole, k)
            if k == self.live["item"]:
                li.setForeground(QColor("#38C6D7"))
            self.svc_list.addItem(li)
        self.svc_list.blockSignals(False)
        self.svc_name.setText(self.service.name)
        if 0 <= cur < self.svc_list.count():
            self.svc_list.setCurrentRow(cur)
        self._select_item(self.svc_list.currentRow())

    def _changed(self, rebuild=True):
        self._refresh_service()
        try:
            if self.service.cloud:
                self.service.save()
                with self.store.lock:
                    self.store.state["last_service"] = self.service.id
                    self.store.save_state()
            else:
                self.service.save(os.path.join(USER_DATA, "last.spservice")) if not self.service.path else self.service.save()
        except OSError:
            pass

    def _rename_service(self, t):
        self.service.name = t

    def _select_item(self, i):
        self.slide_grid.clear()
        if i < 0 or i >= len(self.service.items):
            self.slide_title.setText(""); self.slide_stream_btn.hide(); return
        item = self.service.items[i]
        self.slide_title.setText(item.title(self.ctx))
        self._update_slide_stream_btn()
        for k, sl in enumerate(item.slides(self.ctx)):
            li = QListWidgetItem(QIcon(thumb(self.ctx, sl)), sl.get("label", ""))
            self.slide_grid.addItem(li)
            if self.live["item"] == i and k == self.live["index"]:
                li.setSelected(True)

    def add_lower_third(self):
        d = LowerThirdDialog(self)
        if d.exec():
            self._add_item(ServiceItem.lower_third(**d.values()))

    def edit_overlay(self):
        i = self.svc_list.currentRow()
        if i < 0 or self.service.items[i].is_lower_third:
            self.statusBar().showMessage("Choose a song, verse or other item in the service plan first.", 5000); return
        if OverlayDialog(self, self.service.items[i]).exec():
            self._changed(); self._select_item(i)
            if self.live["item"] == i:
                self.live["slides"] = self.service.items[i].slides(self.ctx); self._present()

    # ---------- livestream (ShepherdStream)
    def open_stream(self):
        StreamDialog(self).exec()

    def _read_stream_conf(self):
        try:
            import json
            with open(self.stream_conf, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}

    def stream_obs_code(self, create=False):
        """The code of this computer's lower-thirds page for streaming apps (kept, so the address stays the same)."""
        c = self._read_stream_conf().get("obs") or ""
        if not c and create:
            import secrets
            c = "".join(secrets.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(8))
        return c

    def link_stream(self, code, obs=False):
        import json
        conf = self._read_stream_conf()
        try:
            with open(self.stream_conf, "w", encoding="utf-8") as f:
                json.dump({"code": code, "auto": False, "obs": code if obs else conf.get("obs", "")}, f)
        except OSError:
            pass
        if code: self.stream.link(code)
        else: self.stream.unlink()

    def _auto_stream(self):
        if not self.stream.available:
            return
        if self.stream.up and time.time() - getattr(self, "_lib_at", 0) > 3600:
            self._send_library()          # web links to church uploads last a few hours
        conf = self._read_stream_conf()
        code = conf.get("code") if "code" in conf else None
        if code == "" and not conf.get("auto", True):
            return                     # unlinked on purpose
        local = stream_link.local_studio_code()
        want = code or local
        if want and want != self.stream.code:
            self.stream.link(want)
        elif not want and local and self.stream.code != local:
            self.stream.link(local)

    def _stream_status(self, st):
        state = st.get("state")
        studio = st.get("studio") or {}
        text = {"off": "Not linked", "connecting": "Connecting…", "waiting": "Waiting for ShepherdStream or the lower-thirds page…",
                "linked": "Linked to the lower-thirds page" if studio.get("kind") == "lowerthirds" else "Linked to ShepherdStream",
                "error": "Can't reach the connection service"}.get(state, "")
        if state == "linked" and studio.get("allow") is False:
            text += " · it has turned off pictures and lower thirds from here"
        elif state == "linked" and studio.get("lyrics") is False and self.stream_lyrics.isChecked():
            text += " · it has turned off lyrics"
        self.stream_state.setText(text)
        self.a_stream.setText("Stream ●" if state == "linked" else "Stream")
        if state in ("waiting", "linked") and not getattr(self, "_lib_sent", False):
            self._lib_sent = True; self._send_library()
        if state in ("off", "error"):
            self._lib_sent = False
        self._update_stream_labels()

    def _stream_lyrics_toggled(self, on):
        self.ctx.settings["stream_lyrics"] = bool(on); self.ctx.settings.save()
        self._stream_lyrics()

    def _stream_lyrics(self):
        if not hasattr(self, "stream"): return
        slide = self.live["slides"][self.live["index"]] if self.live["slides"] and 0 <= self.live["index"] < len(self.live["slides"]) else None
        lyr = None
        if slide and self.state == "normal" and self.stream_lyrics.isChecked() and slide.get("text"):
            if slide.get("kind") == "song":
                lyr = {"kind": "song", "text": slide["text"]}
            elif slide.get("kind") == "scripture":
                lyr = {"kind": "scripture", "text": slide["text"], "ref": slide.get("footer") or slide.get("label", "")}
        self.stream.update(lyrics=lyr)

    def _ref(self, path):
        """A local file → how ShepherdStream finds it: sys:… (comes with ShepherdPresents) or cloud:<id> (church upload)."""
        if not path: return None
        if self.store is not None:
            r = cloud._ref_to_cloud(path, self.store, [])
        else:
            sysdir = os.path.abspath(SYSTEM_DATA)
            r = "sys:" + os.path.relpath(os.path.abspath(path), sysdir).replace(os.sep, "/") if os.path.abspath(path).startswith(sysdir + os.sep) else None
        return r if r and (r.startswith("sys:") or r.startswith("cloud:")) else None

    def _media_payload(self, path, extra=None, url=None):
        ref = self._ref(path)
        if not ref: return None
        kind = "video" if path.lower().endswith(VIDEO_EXT) else "image"
        d = {"id": ref, "ref": ref, "kind": kind, "name": model.media_name(path), **(extra or {})}
        if url:
            d["url"] = url
        return d

    def _signed_url(self, ref):
        """Signed web address for a church upload (ShepherdStream fetches it); runs on a background thread."""
        hit = self._url_cache.get(ref)
        if hit and hit[1] > time.time():
            return hit[0]
        r = cloud.call("media_url", self.account.token, id=ref[6:])
        self._url_cache[ref] = (r.get("url"), time.time() + 5 * 3600)
        return r.get("url")

    def _with_url(self, path, extra, apply):
        """Build what ShepherdStream needs for a file, fetching a web link for church uploads first."""
        ref = self._ref(path)
        if not ref:
            self.statusBar().showMessage("ShepherdStream can only show pictures that come with ShepherdPresents or are uploaded to your church.", 8000)
            return
        if ref.startswith("cloud:") and self.account is not None and self.account.signed_in:
            def done(url, err):
                if err: self.statusBar().showMessage(str(err), 6000)
                apply(self._media_payload(path, extra, url))
            self._bg_url = account_ui.Bg(lambda: self._signed_url(ref), done, self)
        else:
            apply(self._media_payload(path, extra))

    def _send_library(self):
        if self.account is None or not self.account.signed_in:
            return
        self._lib_at = time.time()
        files = [f for f in self.media_files() if self._ref(f)]
        def work():
            out = []
            for f in files[:150]:
                ref = self._ref(f)
                url = self._signed_url(ref) if ref.startswith("cloud:") else None
                d = self._media_payload(f, None, url)
                if f.lower().endswith(VIDEO_EXT) and ref.startswith("sys:"):
                    d["poster"] = ref[:-4] + ".jpg"
                out.append(d)
            return out
        self._bg_lib = account_ui.Bg(work, lambda lib, err: lib and self.stream.library(lib), self)

    def _lower_key(self, item):
        import json
        return json.dumps(item.data.get("stream"), sort_keys=True)

    def _toggle_lower(self, item, force=False):
        key = self._lower_key(item)
        if self.stream_lower and self.stream_lower["key"] == key and not force:
            self._set_stream_lower(None)
        else:
            st = item.data["stream"]
            self._set_stream_lower({"key": key, "line1": st.get("line1", ""), "line2": st.get("line2", ""), "image": st.get("image", "")})
        if not self.stream.up:
            self.statusBar().showMessage("Link ShepherdStream (Stream at the top) to show lower thirds on the livestream.", 8000)

    def _set_stream_lower(self, lower):
        self.stream_lower = lower
        if lower is None:
            self.stream.update(lower=None)
        elif lower.get("image"):
            self._with_url(lower["image"], {"line1": lower["line1"], "line2": lower["line2"]}, lambda d: self.stream.update(lower=d) if self.stream_lower is lower else None)
        else:
            self.stream.update(lower={"line1": lower["line1"], "line2": lower["line2"]})
        self._update_stream_labels(); self._update_slide_stream_btn()

    def _set_stream_full(self, full):
        self.stream_full = full
        if full is None:
            self.stream.update(full=None)
        else:
            self._with_url(full["ref"], {"fit": full.get("fit") or "cover"}, lambda d: self.stream.update(full=d) if self.stream_full is full else None)
        self._update_stream_labels(); self._update_slide_stream_btn()

    def _update_stream_labels(self):
        up = self.stream.up
        self.stream_lyrics.setEnabled(up)
        lw = self.stream_lower
        self.stream_lower_label.setText(f"Lower third: {lw['line1'] or model.media_name(lw['image'])}" if lw else "")
        self.stream_lower_btn.setVisible(bool(lw))
        fw = self.stream_full
        self.stream_full_label.setText(f"Over the camera: {model.media_name(fw['ref'])}" if fw else "")
        self.stream_full_btn.setVisible(bool(fw))

    def _update_slide_stream_btn(self):
        i = self.svc_list.currentRow()
        it = self.service.items[i] if 0 <= i < len(self.service.items) else None
        if it is not None and it.is_lower_third:
            on = bool(self.stream_lower and self.stream_lower["key"] == self._lower_key(it))
            self.slide_stream_btn.setText("Hide from stream" if on else "Show on stream"); self.slide_stream_btn.show()
        elif it is not None and it.kind == "media":
            on = bool(self.stream_full and self.stream_full["ref"] == it.data.get("path"))
            self.slide_stream_btn.setText("Take off stream" if on else "Show on stream"); self.slide_stream_btn.show()
        else:
            self.slide_stream_btn.hide()

    def _slide_stream_clicked(self):
        i = self.svc_list.currentRow()
        if not 0 <= i < len(self.service.items): return
        it = self.service.items[i]
        if it.is_lower_third:
            self._toggle_lower(it)
        elif it.kind == "media":
            p = it.data.get("path")
            self._set_stream_full(None if self.stream_full and self.stream_full["ref"] == p else {"ref": p, "fit": it.data.get("fit")})

    # ---------- going live
    def go_live(self, item_idx, slide_idx):
        if item_idx is None or item_idx < 0 or item_idx >= len(self.service.items):
            return
        item = self.service.items[item_idx]
        if item.is_lower_third:      # for the livestream only; the projector stays as it is
            self._toggle_lower(item); return
        slides = item.slides(self.ctx)
        if not slides: return
        slide_idx = max(0, min(slide_idx, len(slides) - 1))
        prev_item = self.live["item"]
        self.live = {"item": item_idx, "slides": slides, "index": slide_idx}
        for a in (self.a_black, self.a_clear, self.a_logo):
            a.setChecked(False)
        self.state = "normal"
        self._present()
        if item.kind == "song":
            self.ctx.usage.record(self.ctx.songs.get(item.data.get("song_id")))
        if item.kind == "announcements" and len(slides) > 1:
            self.loop_timer.start(int(item.data.get("seconds", 8)) * 1000)
            self.loop_label.setText(f"Looping every {item.data.get('seconds', 8)} s")
        else:
            self.loop_timer.stop(); self.loop_label.setText("")
        if prev_item != item_idx:
            self._refresh_service()
        if self.svc_list.currentRow() == item_idx:
            self.slide_grid.setCurrentRow(slide_idx)

    def _present(self):
        slide = self.live["slides"][self.live["index"]] if self.live["slides"] else None
        bg = (slide or {}).get("background") or self.ctx.settings.get("default_background")
        item = self.service.items[self.live["item"]] if self.live["item"] is not None and self.live["item"] < len(self.service.items) else None
        if slide and bg and bg.lower().endswith(VIDEO_EXT) and self.state in ("normal", "clear"):
            self.video.play(bg, sound=bool(item and item.kind == "media"))
        else:
            self.video.stop()
        for v in (self.output, self.live_view):
            v.logo = self.logo_img
            v.show_slide(slide, self.state)
        self.live_label.setText(slide.get("label", "") if slide else "")
        nxt = self._peek_next()
        self.next_view.show_slide(nxt, "normal", animate=False)
        self.next_label.setText(nxt.get("label", "") if nxt else "End of service")
        self.confidence.set_slides(slide, nxt, self.state)
        self._stream_lyrics()

    def _peek_next(self):
        if self.live["item"] is None: return None
        if self.live["index"] + 1 < len(self.live["slides"]):
            return self.live["slides"][self.live["index"] + 1]
        nxt = self._step_item(self.live["item"], 1)
        if nxt is not None:
            s = self.service.items[nxt].slides(self.ctx)
            return s[0] if s else None
        return None

    def next_slide(self):
        if self.live["item"] is None:
            if self.service.items: self.go_live(max(0, self.svc_list.currentRow()), 0)
            return
        if self.live["index"] + 1 < len(self.live["slides"]):
            self.go_live(self.live["item"], self.live["index"] + 1)
        else:
            n = self._step_item(self.live["item"], 1)
            if n is not None:
                self.svc_list.setCurrentRow(n)
                self.go_live(n, 0)

    def prev_slide(self):
        if self.live["item"] is None: return
        if self.live["index"] > 0:
            self.go_live(self.live["item"], self.live["index"] - 1)
        else:
            n = self._step_item(self.live["item"], -1)
            if n is not None:
                self.svc_list.setCurrentRow(n)
                self.go_live(n, len(self.service.items[n].slides(self.ctx)) - 1)

    def _step_item(self, i, d):
        """The next (d=1) or previous (d=-1) item to show, skipping lower thirds (they're for the livestream)."""
        n = i + d
        while 0 <= n < len(self.service.items) and self.service.items[n].is_lower_third:
            n += d
        return n if 0 <= n < len(self.service.items) else None

    def _loop_next(self):
        n = len(self.live["slides"])
        if n:
            self.live["index"] = (self.live["index"] + 1) % n
            self._present()
            if self.svc_list.currentRow() == self.live["item"]:
                self.slide_grid.setCurrentRow(self.live["index"])

    def set_state(self, state, on):
        for a, s in ((self.a_black, "black"), (self.a_clear, "clear"), (self.a_logo, "logo")):
            if s != state: a.setChecked(False)
        self.state = state if on else "normal"
        self._present()

    def send_stage(self):
        self.confidence.set_message(self.stage_msg.text())
        self.stage_state.setText("Showing on the confidence monitor" if self.stage_msg.text().strip() else "")

    def clear_stage(self):
        self.stage_msg.clear(); self.send_stage()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        # on smaller screens, show toolbar buttons as icons only (names stay as tooltips),
        # least-used first, so Show on screens and the church menu always fit
        if not hasattr(self, "_toolbar"):
            return
        tiers = [(1500, ("a_ccli", "a_settings", "a_logo")),
                 (1250, ("a_new", "a_open", "a_save")),
                 (1100, ("a_black", "a_clear"))]
        for width, names in tiers:
            compact = self.width() < width
            for n in names:
                a = getattr(self, n, None)
                w = self._toolbar.widgetForAction(a) if a is not None else None
                if w is None:
                    continue
                full = a.property("full_text") or a.text()
                a.setProperty("full_text", full)
                w.setToolTip(full + (f"  ({a.shortcut().toString()})" if not a.shortcut().isEmpty() else ""))
                if a.icon().isNull():      # no icon to fall back on: use a shorter name instead
                    a.setText(SHORT_NAMES.get(full, full) if compact else full)
                else:
                    w.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly if compact else Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        if hasattr(self, "account_btn"):
            name = self.account.church_name or "Church"
            limit = 22 if self.width() >= 1250 else 12
            self.account_btn.setText(f"{name[:limit] + '…' if len(name) > limit + 1 else name}  ▾")

    def _fit_to(self, home, fill, tries=4):
        """Keep this window inside `home`. With fill, make it cover the screen's free area."""
        a = home.availableGeometry()
        f = self.frameGeometry()
        if a.contains(f) and (not fill or f.width() >= a.width() - 8):
            return
        if self.isMaximized():
            self.showNormal()
            if tries > 0:
                QTimer.singleShot(300, lambda: self._fit_to(home, fill, tries - 1))
            return
        fw = max(0, f.width() - self.geometry().width())
        fh = max(0, f.height() - self.geometry().height()) or 32
        top = max(f.top(), a.top()) if a.contains(f.topLeft()) else a.top()
        if fill:
            self.setGeometry(a.left() + fw // 2, top + fh - fw // 2, a.width() - fw, a.bottom() + 1 - top - fh)
        else:
            self.setGeometry(a.adjusted(40, 40 + fh, -40, -40))
        if tries > 0:
            QTimer.singleShot(400, lambda: self._fit_to(home, fill, tries - 1))

    def toggle_output(self, on):
        if not on and self._pending_lock:
            QTimer.singleShot(300, lambda: self._lost_access(self._pending_lock))
        if not on:
            self.output.hide(); self.confidence.hide(); return
        n = len(QGuiApplication.screens())
        a, c = auto_screens(self.ctx.settings)
        notes = []
        # keep this window on a screen that isn't showing the audience or stage view
        used = {i for i in (a, c) if i is not None and i >= 0}
        free = [i for i in range(n) if i not in used] or [0]
        mine = QGuiApplication.screens().index(self.screen()) if self.screen() in QGuiApplication.screens() else 0
        spills = not QGuiApplication.screens()[mine].availableGeometry().contains(self.frameGeometry())
        if mine in used or spills:
            home = QGuiApplication.screens()[free[0] if mine in used else mine]
            was_max = self.isMaximized()
            self.showNormal()
            g = home.availableGeometry()
            self.setGeometry(g.adjusted(40, 40, -40, -40))
            if was_max:
                self.showMaximized()
            # the window manager may maximize across every monitor or push the window under a panel;
            # check where it really landed and fit it inside the free screen
            QTimer.singleShot(350, lambda: self._fit_to(home, was_max))
        if place_on_screen(self.output, a, (960, 540)):
            notes.append(f"Audience on screen {a + 1}")
        else:
            notes.append("Audience in a window (connect a projector or TV for full screen)")
        if self.ctx.settings.get("use_confidence", True):
            if place_on_screen(self.confidence, c, (960, 540)):
                notes.append(f"confidence monitor on screen {c + 1}")
            else:
                notes.append("confidence monitor in a window (connect a third screen for full screen)")
        self.statusBar().showMessage(f"{n} screen{'s' if n != 1 else ''} connected. " + "; ".join(notes) + ".", 10000)
        self.activateWindow(); self.raise_()

    def eventFilter(self, obj, e):
        from PyQt6.QtCore import QEvent
        if e.type() == QEvent.Type.KeyPress and QApplication.activeWindow() in (self, self.output, self.confidence) and not e.modifiers() & ~Qt.KeyboardModifier.KeypadModifier:
            if e.key() in NAV_KEYS and not self._typing():
                self.keyPressEvent(e); return True
        return False

    def keyPressEvent(self, e):
        k = e.key()
        if k in (Qt.Key.Key_Space, Qt.Key.Key_Right, Qt.Key.Key_PageDown) and not self._typing():
            self.next_slide()
        elif k in (Qt.Key.Key_Left, Qt.Key.Key_PageUp) and not self._typing():
            self.prev_slide()
        elif k == Qt.Key.Key_Escape:
            self.set_state("clear", False)
        else:
            super().keyPressEvent(e)

    def _typing(self):
        w = QApplication.focusWidget()
        return isinstance(w, (QLineEdit, QPlainTextEdit, QSpinBox, QComboBox, QDateEdit))

    # ---------- files
    def new_service(self):
        self.service = Service(); self.live = {"item": None, "slides": [], "index": -1}
        self.loop_timer.stop(); self._present(); self._changed()

    def open_service(self):
        if self.store is not None:
            d = account_ui.ServicePicker(self.store, self)
            if not d.exec(): return
            if d.chosen:
                self._load_cloud_service(d.chosen); return
        p, _ = QFileDialog.getOpenFileName(self, "Open service", os.path.join(USER_DATA, "services"), "Services (*.spservice)")
        if p:
            try:
                self.service = Service.load(p)
            except (OSError, ValueError) as e:
                QMessageBox.warning(self, APP, f"Couldn't open that service: {e}"); return
            if self.store is not None:     # an imported file becomes one of the church's services
                import uuid as _uuid
                self.service.id, self.service.base, self.service.path = str(_uuid.uuid4()), None, None
                self._changed()
            self.live = {"item": None, "slides": [], "index": -1}; self._refresh_service()

    def save_service(self):
        if self.service.cloud:
            self._changed(); self._sync(manual=True)
            self.statusBar().showMessage(f"Saved to {self.account.church_name}. It syncs to every computer.", 5000)
            return
        if not self.service.path or self.service.path.endswith("last.spservice"):
            p, _ = QFileDialog.getSaveFileName(self, "Save service", os.path.join(USER_DATA, "services",
                                               f"{self.service.date} {model.slugify(self.service.name)}.spservice"), "Services (*.spservice)")
            if not p: return
            self.service.save(p if p.endswith(".spservice") else p + ".spservice")
        else:
            self.service.save()
        self.statusBar().showMessage(f"Saved {os.path.basename(self.service.path)}", 4000)

    def _load_cloud_service(self, sid, keep_live=False):
        try:
            svc = Service.load(self.store.service_path(sid))
        except (OSError, ValueError):
            return False
        old_live = self.live
        self.service = svc
        if keep_live and old_live["item"] is not None and old_live["item"] < len(svc.items):
            self.live = old_live
            self.live["slides"] = svc.items[old_live["item"]].slides(self.ctx)
            self.live["index"] = min(self.live["index"], len(self.live["slides"]) - 1)
        else:
            self.live = {"item": None, "slides": [], "index": -1}
        with self.store.lock:
            self.store.state["last_service"] = sid; self.store.save_state()
        self._refresh_service()
        if self.service.items and self.svc_list.currentRow() < 0: self.svc_list.setCurrentRow(0)
        return True

    def _open_last(self):
        if self.store is not None:
            sid = self.store.state.get("last_service")
            if sid and self._load_cloud_service(sid):
                return
            today = dt.date.today().isoformat()
            upcoming = [x for x in self.store.services() if x[2] >= today]
            if upcoming and self._load_cloud_service(upcoming[-1][0]):
                return
            self.service = Service()
            self.service.date = (dt.date.today() + dt.timedelta(days=(6 - dt.date.today().weekday()) % 7)).isoformat()
            self._refresh_service(); return
        last = os.path.join(USER_DATA, "last.spservice")
        if os.path.exists(last):
            try:
                self.service = Service.load(last); self.service.path = None
            except (OSError, ValueError):
                pass
        if not self.service.items:
            self.service = self._sample_service()
        self._refresh_service()
        if self.service.items: self.svc_list.setCurrentRow(0)

    def _sample_service(self):
        s = Service()
        s.items = [
            ServiceItem("announcements", name="Welcome", seconds=8, background=os.path.join(SYSTEM_DATA, "loops", "Soft Light.mp4"),
                        slides=[{"title": "Welcome!", "body": "We're glad you're here. Service begins in a few minutes.", "image": ""},
                                {"title": "New here?", "body": "Stop by the welcome desk after the service. We'd love to meet you.", "image": ""}]),
            ServiceItem("song", song_id="pd-holy-holy-holy"),
            ServiceItem("song", song_id="pd-amazing-grace", background=os.path.join(SYSTEM_DATA, "backgrounds", "Dawn.jpg")),
            ServiceItem("scripture", ref="Psalm 23", display="Psalms 23:1-6", tr=self.ctx.settings["translation"], per=1,
                        background=os.path.join(SYSTEM_DATA, "backgrounds", "Pasture.jpg")),
            ServiceItem("song", song_id="pd-it-is-well-with-my-soul", background=os.path.join(SYSTEM_DATA, "loops", "Living Water.mp4")),
            ServiceItem("song", song_id="pd-doxology"),
        ]
        return s

    # ---------- cloud sync
    def _set_sync(self, text):
        if hasattr(self, "sync_label"):
            self.sync_label.setText(text)

    def _sync(self, manual=False):
        if self.store is None or self._syncing:
            return
        self._syncing = True
        if manual: self._set_sync("Syncing…")
        syncer = cloud.Syncer(self.account, self.store, self.ctx.songs.get)
        self._sync_bg = account_ui.Bg(syncer.run, self._synced, self)

    def _synced(self, changed, err):
        self._syncing = False
        if err:
            code = getattr(err, "code", "")
            if code in ("locked", "not_allowed", "signed_out"):
                self._lost_access(code)
            else:
                self._set_sync("Offline · changes sync later")
            return
        self.account.data["checked_at"] = time.time(); self.account.save()
        self._set_sync("Synced " + dt.datetime.now().strftime("%I:%M %p").lstrip("0"))
        if changed.get("songs") or changed.get("deleted") or changed.get("pushed"):
            self.ctx.songs.reload(); self._fill_songs()
        if changed.get("media") or changed.get("deleted"):
            self._fill_media()
        sid = self.service.id
        placeholder = not self.service.items and not os.path.exists(self.store.service_path(sid or "-"))
        if placeholder and changed.get("services"):
            today = dt.date.today().isoformat()
            upcoming = [x for x in self.store.services() if x[2] >= today] or self.store.services()
            if upcoming:
                self._load_cloud_service((upcoming[-1] if upcoming[-1][2] >= today else upcoming[0])[0])
                self.statusBar().showMessage(f"Opened {self.service.name} from {self.account.church_name}.", 6000)
                return
        if sid and sid in changed.get("services", []) and sid not in self.store.state["dirty_services"]:
            self._load_cloud_service(sid, keep_live=True)
            if self.live["item"] is not None: self._present()
            self.statusBar().showMessage("This service was updated on another computer.", 6000)
        elif changed.get("songs") or changed.get("deleted"):
            self._refresh_service()

    def _lost_access(self, code):
        self.sync_timer.stop()
        msg = {"locked": "Your church's ShepherdPresents trial has ended.",
               "not_allowed": "Your account no longer has ShepherdPresents access.",
               "signed_out": "This computer was signed out of ShepherdSyncs."}[code]
        if code == "locked":
            self.account.data["access"] = {"allowed": False, "mode": "locked"}; self.account.save()
        self._set_sync("Not syncing")
        if self.a_output.isChecked():
            # never interrupt a service in progress
            self.statusBar().showMessage(msg + " You can finish this service; ShepherdPresents will ask when you're done.")
            self._pending_lock = code
            return
        QMessageBox.information(self, APP, msg)
        self._restart()

    def _sign_out(self):
        if QMessageBox.question(self, APP, f"Sign out of {self.account.church_name} on this computer?") != QMessageBox.StandardButton.Yes:
            return
        self.account.sign_out(); self._restart()

    def _restart(self):
        self.close()
        args = sys.argv[1:] if getattr(sys, "frozen", False) else ["-m", "shepherdpresents"] + sys.argv[1:]
        QProcess.startDetached(sys.executable, args)
        QApplication.instance().quit()

    # ---------- dialogs
    def open_settings(self):
        if SettingsDialog(self.ctx, self).exec():
            render._image_cache.clear(); self._load_logo()
            self._refresh_service()
            if self.live["item"] is not None:
                self.live["slides"] = self.service.items[self.live["item"]].slides(self.ctx); self._present()

    def ccli_report(self):
        CCLIReport(self.ctx, self).exec()

    def _load_logo(self):
        p = self.ctx.settings.get("logo")
        self.logo_img = QImage(p) if p and os.path.exists(p) else None

    def closeEvent(self, e):
        self.output.close(); self.confidence.close(); self.video.stop()
        self.stream.stop()
        self._changed()
        super().closeEvent(e)


def main():
    os.environ.setdefault("QT_MEDIA_BACKEND", "ffmpeg")
    # ShepherdPresents draws everything itself and never needs OpenGL. With OpenGL on,
    # Qt converts each video-background frame through the graphics driver, and on
    # some systems that leaks memory until the computer freezes (several GB within
    # minutes). Converting on the processor is steady and fast enough for 1080p loops.
    os.environ.setdefault("QT_XCB_GL_INTEGRATION", "none")
    app = QApplication(sys.argv)
    app.setApplicationName(APP); app.setDesktopFileName("shepherdpresents")
    app.setWindowIcon(QIcon.fromTheme("shepherdpresents"))
    # Windows and Mac: fonts and icon bundled with the app (ShepherdOS has them installed)
    fonts = os.environ.get("SP_FONTS_DIR")
    if fonts and os.path.isdir(fonts):
        from PyQt6.QtGui import QFontDatabase
        for fn in os.listdir(fonts):
            if fn.lower().endswith((".ttf", ".otf")):
                QFontDatabase.addApplicationFont(os.path.join(fonts, fn))
    if os.environ.get("SP_APP_ICON") and os.path.exists(os.environ["SP_APP_ICON"]):
        app.setWindowIcon(QIcon(os.environ["SP_APP_ICON"]))
    app.setStyleSheet(STYLE)
    f = QFont("Inter"); f.setPointSize(10); app.setFont(f)
    # ShepherdPresents requires a church's ShepherdSyncs account (and keeps working offline for a while).
    account = cloud.Account()
    if not account_ui.gate(account):
        sys.exit(0)
    model.CLOUD = cloud.Store(account.church_id)
    n = cloud.import_local_library(model.CLOUD, account.church_id)
    if n:
        QMessageBox.information(None, APP, f"Copied {n} song(s) and service(s) from this computer into "
                                f"{account.church_name}'s account, so your team has them everywhere.")
    w = Main(account); app.installEventFilter(w)
    g = app.primaryScreen().availableGeometry()
    if g.width() < 1640 or g.height() < 1000:
        w.showMaximized()          # laptop screens (1366×768, 1280×800, ...)
        # with several monitors some window managers maximize across all of them
        QTimer.singleShot(600, lambda: w._fit_to(app.primaryScreen(), True))
    else:
        w.show()
    sys.exit(app.exec())
