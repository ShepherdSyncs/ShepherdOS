"""Signing in to ShepherdSyncs, the locked screen, and picking a church service."""
import datetime as dt
import threading
import webbrowser

from PyQt6.QtCore import QObject, Qt, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices, QFont
from PyQt6.QtWidgets import (
    QDialog, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton, QVBoxLayout,
)

from . import cloud

APP = "ShepherdPresents"


class Bg(QObject):
    """Run a blocking call on a thread and get the result back on the GUI thread."""
    done = pyqtSignal(object, object)

    def __init__(self, fn, on_done, parent=None):
        super().__init__(parent)
        self.done.connect(on_done)
        threading.Thread(target=self._run, args=(fn,), daemon=True).start()

    def _run(self, fn):
        try:
            self.done.emit(fn(), None)
        except Exception as e:      # noqa: BLE001 — shown to the person
            self.done.emit(None, e)


def open_url(url):
    if not QDesktopServices.openUrl(QUrl(url)):
        webbrowser.open(url)


def _btn(text, slot, primary=False):
    b = QPushButton(text); b.clicked.connect(slot)
    if primary:
        b.setObjectName("primary"); b.setDefault(True)
    return b


class SignInDialog(QDialog):
    """Shows a code, opens ShepherdSyncs in the browser, and waits for the person to approve."""
    def __init__(self, account, parent=None, allow_quit=True):
        super().__init__(parent)
        self.account = account
        self.flow = None
        self.setWindowTitle(f"Sign in to {APP}")
        self.setMinimumWidth(520)
        v = QVBoxLayout(self); v.setContentsMargins(28, 24, 28, 22); v.setSpacing(12)
        t = QLabel("Sign in with your church’s ShepherdSyncs account"); t.setObjectName("panelTitle")
        t.setStyleSheet("font-size: 18px;"); t.setWordWrap(True)
        v.addWidget(t)
        about = QLabel("ShepherdPresents uses your church’s ShepherdSyncs account, so your songs, services and "
                       "media are the same on every computer your team uses. Each person signs in as themselves.")
        about.setWordWrap(True); about.setObjectName("hint"); v.addWidget(about)
        self.code = QLabel("…"); self.code.setAlignment(Qt.AlignmentFlag.AlignCenter)
        f = QFont("Inter"); f.setPointSize(30); f.setBold(True); f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 6)
        self.code.setFont(f); self.code.setStyleSheet("background:#0B2A33;border:1px solid #1d4f5a;border-radius:12px;padding:14px;color:#ffffff;")
        v.addWidget(self.code)
        self.msg = QLabel("Getting a sign-in code…"); self.msg.setWordWrap(True); v.addWidget(self.msg)
        row = QHBoxLayout()
        self.open_btn = _btn("Open sign-in page", self._open, True); self.open_btn.setEnabled(False)
        row.addWidget(self.open_btn)
        self.retry_btn = _btn("New code", self._start); self.retry_btn.setVisible(False); row.addWidget(self.retry_btn)
        row.addStretch(1)
        row.addWidget(_btn("Quit" if allow_quit else "Cancel", self.reject))
        v.addLayout(row)
        foot = QLabel("No account yet? Your church admin can add you in ShepherdSyncs. New church? "
                      "<a style='color:#38C6D7' href='https://shepherdsyncs.com/signup'>Create a free church account</a> "
                      "(ShepherdPresents is free for 30 days, then included in Growth or $300/year).")
        foot.setWordWrap(True); foot.setObjectName("hint"); foot.setOpenExternalLinks(True); v.addWidget(foot)
        self.timer = QTimer(self); self.timer.setInterval(3000); self.timer.timeout.connect(self._poll)
        self.polling = False
        self._start()

    def _start(self):
        self.timer.stop(); self.retry_btn.setVisible(False); self.open_btn.setEnabled(False)
        self.code.setText("…"); self.msg.setText("Getting a sign-in code…")
        self._bg = Bg(cloud.SignIn, self._started, self)

    def _started(self, flow, err):
        if err:
            self.msg.setText(str(err)); self.retry_btn.setText("Try again"); self.retry_btn.setVisible(True); return
        self.flow = flow
        self.code.setText(flow.code)
        self.msg.setText("Click Open sign-in page, sign in to ShepherdSyncs, and check that the code matches. "
                         "This window continues by itself once you approve.")
        self.open_btn.setEnabled(True)
        self.timer.start()
        self._open()

    def _open(self):
        if self.flow:
            open_url(self.flow.url)

    def _poll(self):
        if not self.flow or self.polling:
            return
        self.polling = True
        self._pbg = Bg(lambda: self.flow.poll(self.account), self._polled, self)

    def _polled(self, status, err):
        self.polling = False
        if err:
            if getattr(err, "code", "") != "offline":
                self.msg.setText(str(err))
            return
        if status == "approved":
            self.timer.stop(); self.accept()
        elif status == "expired":
            self.timer.stop()
            self.msg.setText("That code expired. Click New code to get another one.")
            self.retry_btn.setText("New code"); self.retry_btn.setVisible(True); self.open_btn.setEnabled(False)


class LockedDialog(QDialog):
    """The church's trial has ended (or the account can't be checked for too long)."""
    def __init__(self, account, reason, parent=None):
        super().__init__(parent)
        self.account = account
        self.result_action = None
        self.setWindowTitle(APP); self.setMinimumWidth(500)
        v = QVBoxLayout(self); v.setContentsMargins(28, 24, 28, 22); v.setSpacing(12)
        t = QLabel(); t.setObjectName("panelTitle"); t.setStyleSheet("font-size: 18px;"); t.setWordWrap(True)
        body = QLabel(); body.setWordWrap(True)
        church = account.church_name or "Your church"
        if reason == "stale":
            t.setText("Connect to the internet to keep using ShepherdPresents")
            body.setText(f"ShepherdPresents checks {church}’s account at least every {cloud.OFFLINE_DAYS} days. "
                         "Connect this computer to the internet and click Check again.")
        else:
            t.setText(f"{church}’s free trial has ended")
            body.setText("ShepherdPresents is included in the ShepherdSyncs Growth plan, or $300/year on any other plan. "
                         "A church admin can add it on the Plans page. Your songs and services are kept.")
        v.addWidget(t); v.addWidget(body)
        self.msg = QLabel(""); self.msg.setObjectName("hint"); self.msg.setWordWrap(True); v.addWidget(self.msg)
        row = QHBoxLayout()
        if reason != "stale":
            row.addWidget(_btn("Open Plans", lambda: open_url(cloud.WEBSITE + "/pricing"), True))
        self.check_btn = _btn("Check again", self._check, reason == "stale"); row.addWidget(self.check_btn)
        row.addStretch(1)
        row.addWidget(_btn("Sign out", self._sign_out))
        row.addWidget(_btn("Quit", self.reject))
        v.addLayout(row)

    def _check(self):
        self.check_btn.setEnabled(False); self.msg.setText("Checking…")
        self._bg = Bg(self.account.refresh, self._checked, self)

    def _checked(self, _, err):
        self.check_btn.setEnabled(True)
        if err:
            if getattr(err, "code", "") == "signed_out":
                self.result_action = "signed_out"; self.accept(); return
            self.msg.setText(str(err)); return
        ok, _reason = self.account.usable()
        if ok:
            self.result_action = "ok"; self.accept()
        else:
            self.msg.setText("Still not active. If you just added it, wait a minute and check again.")

    def _sign_out(self):
        self.account.sign_out(); self.result_action = "signed_out"; self.accept()


def gate(account, parent=None):
    """Make sure someone is signed in and the church has ShepherdPresents. False = quit."""
    while True:
        if not account.signed_in:
            if SignInDialog(account, parent).exec() != QDialog.DialogCode.Accepted:
                return False
            continue
        try:
            account.refresh()
        except cloud.CloudError as e:
            if e.code == "signed_out":
                account.sign_out(); continue
            if e.code == "not_allowed":
                account.data["access"] = {"allowed": False, "mode": "not_allowed"}
            # offline: carry on with what we knew, within the offline allowance
        ok, reason = account.usable()
        if ok:
            return True
        if account.access.get("mode") == "not_allowed":
            from PyQt6.QtWidgets import QMessageBox
            QMessageBox.information(parent, APP, "Your ShepherdSyncs account doesn't have ShepherdPresents access. "
                                    "Ask your church admin to give you the ShepherdPresents permission, then sign in again.")
            account.sign_out(); continue
        d = LockedDialog(account, reason, parent)
        if d.exec() != QDialog.DialogCode.Accepted:
            return False
        if d.result_action == "ok":
            return True


class ServicePicker(QDialog):
    """Choose one of the church's services (planned here or on the ShepherdSyncs website)."""
    def __init__(self, store, parent=None):
        super().__init__(parent)
        self.chosen = None
        self.import_file = False
        self.setWindowTitle("Open service"); self.resize(520, 520)
        v = QVBoxLayout(self); v.setContentsMargins(18, 16, 18, 16)
        t = QLabel("Your church’s services"); t.setObjectName("panelTitle"); v.addWidget(t)
        hint = QLabel("Services planned on the ShepherdSyncs website show up here too."); hint.setObjectName("hint"); v.addWidget(hint)
        self.list = QListWidget(); v.addWidget(self.list, 1)
        today = dt.date.today().isoformat()
        for sid, name, date in store.services():
            try:
                d = dt.date.fromisoformat(date)
                pretty = f"{d:%A, %B} {d.day}, {d.year}"
            except (ValueError, TypeError):
                pretty = date or ""
            it = QListWidgetItem(f"{name}\n{pretty}{'   (upcoming)' if date and date >= today else ''}")
            it.setData(Qt.ItemDataRole.UserRole, sid); self.list.addItem(it)
        if not self.list.count():
            self.list.addItem("No services yet. Click New service to plan one.")
        self.list.itemDoubleClicked.connect(lambda *_: self._ok())
        row = QHBoxLayout()
        row.addWidget(_btn("Open", self._ok, True))
        row.addWidget(_btn("Import a file…", self._file))
        row.addStretch(1); row.addWidget(_btn("Cancel", self.reject))
        v.addLayout(row)

    def _ok(self):
        it = self.list.currentItem()
        if it and it.data(Qt.ItemDataRole.UserRole):
            self.chosen = it.data(Qt.ItemDataRole.UserRole); self.accept()

    def _file(self):
        self.import_file = True; self.accept()
