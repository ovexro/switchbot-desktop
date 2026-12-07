#!/usr/bin/env python3
"""SwitchBot Desktop: control a SwitchBot Bot from the Linux desktop."""

import asyncio
import datetime
import os
import signal
import sys
import threading

from PyQt5.QtCore import QEvent, QLockFile, QObject, QRectF, Qt, QTime, QTimer, pyqtSignal
from PyQt5.QtGui import QColor, QFont, QIcon, QPainter, QPen
from PyQt5.QtNetwork import QLocalServer, QLocalSocket
from PyQt5.QtWidgets import (
    QAbstractButton, QAction, QApplication, QCheckBox, QComboBox, QFrame,
    QHBoxLayout, QLabel, QLineEdit, QMenu, QMessageBox, QPushButton, QScrollArea,
    QStackedWidget, QSystemTrayIcon, QTimeEdit, QVBoxLayout, QWidget,
)

import bot_ble
import core

BG, CARD, LINE = "#0f1115", "#171a21", "#262b35"
TEXT, MUTED = "#e8eaf0", "#8b92a3"
ACCENT, WARN, BAD = "#5eead4", "#fbbf24", "#f87171"

STYLE = f"""
QWidget#root, QWidget#page {{ background: {BG}; }}
QScrollArea {{ background: {BG}; border: none; }}
QScrollBar:vertical {{ background: {BG}; width: 8px; }}
QScrollBar::handle:vertical {{ background: {LINE}; border-radius: 4px; min-height: 30px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: none; }}
QLabel, QCheckBox {{ color: {TEXT}; background: transparent; }}
QLabel[muted="true"] {{ color: {MUTED}; }}
QFrame#card {{ background: {CARD}; border: 1px solid {LINE}; border-radius: 14px; }}
QLineEdit, QComboBox, QTimeEdit {{
    background: {CARD}; color: {TEXT}; border: 1px solid {LINE};
    border-radius: 8px; padding: 7px 9px; selection-background-color: {ACCENT};
    selection-color: {BG};
}}
QLineEdit:focus, QComboBox:focus, QTimeEdit:focus {{ border-color: {ACCENT}; }}
QComboBox QAbstractItemView {{ background: {CARD}; color: {TEXT}; }}
QPushButton {{
    background: {CARD}; color: {TEXT}; border: 1px solid {LINE};
    border-radius: 8px; padding: 7px 14px;
}}
QPushButton:hover {{ border-color: {ACCENT}; }}
QPushButton:checked, QPushButton#primary {{
    background: {ACCENT}; color: {BG}; border-color: {ACCENT};
}}
QPushButton#day {{ padding: 6px 0; }}
QCheckBox {{ spacing: 9px; padding: 3px 0; }}
QCheckBox::indicator {{
    width: 16px; height: 16px; border-radius: 5px;
    border: 1px solid {MUTED}; background: {CARD};
}}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}
"""


def label(text="", size=10, muted=False, bold=False):
    widget = QLabel(text)
    font = QFont()
    font.setPointSize(size)
    font.setBold(bold)
    widget.setFont(font)
    widget.setProperty("muted", muted)
    widget.setWordWrap(True)
    return widget


class Worker(QObject):
    """One asyncio loop in a background thread; BLE jobs run one at a time."""

    done = pyqtSignal(object, object, object)  # callback, result, error

    def __init__(self):
        super().__init__()
        self.loop = asyncio.new_event_loop()
        self.ble_lock = asyncio.Lock()
        self.done.connect(lambda callback, result, error: callback(result, error))
        threading.Thread(target=self.loop.run_forever, daemon=True).start()

    def run(self, coroutine, callback):
        async def wrapper():
            try:
                self.done.emit(callback, await coroutine, None)
            except Exception as e:
                self.done.emit(callback, None, e)

        asyncio.run_coroutine_threadsafe(wrapper(), self.loop)

    async def locked(self, coroutine):
        async with self.ble_lock:
            return await coroutine


class PowerButton(QAbstractButton):
    """Large round button with a power glyph and a spinner while busy."""

    def __init__(self):
        super().__init__()
        self.setFixedSize(190, 190)
        self.setCursor(Qt.PointingHandCursor)
        self.setAttribute(Qt.WA_Hover)
        self.lit = False
        self.busy = False
        self._angle = 0
        self._spin = QTimer(self)
        self._spin.timeout.connect(self._rotate)

    def _rotate(self):
        self._angle = (self._angle + 6) % 360
        self.update()

    def set_busy(self, busy):
        self.busy = busy
        self._spin.start(16) if busy else self._spin.stop()
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        ring = QRectF(8, 8, 174, 174)
        accent = QColor(ACCENT if self.isEnabled() or self.busy else MUTED)

        face = QColor(CARD)
        if self.isDown():
            face = face.darker(125)
        elif self.underMouse() and self.isEnabled():
            face = face.lighter(125)
        p.setPen(Qt.NoPen)
        p.setBrush(face)
        p.drawEllipse(ring)

        p.setBrush(Qt.NoBrush)
        if self.lit and not self.busy:
            glow = QColor(accent)
            glow.setAlpha(45)
            p.setPen(QPen(glow, 14))
            p.drawEllipse(ring)
        p.setPen(QPen(accent if self.lit and not self.busy else QColor(LINE), 3))
        p.drawEllipse(ring)
        if self.busy:
            p.setPen(QPen(accent, 4, Qt.SolidLine, Qt.RoundCap))
            p.drawArc(ring, -self._angle * 16, 80 * 16)

        p.setPen(QPen(accent, 7, Qt.SolidLine, Qt.RoundCap))
        p.drawArc(QRectF(63, 66, 64, 64), 125 * 16, 290 * 16)
        p.drawLine(95, 58, 95, 92)
        if self.hasFocus():
            p.setPen(QPen(accent, 1, Qt.DotLine))
            p.drawEllipse(ring.adjusted(7, 7, -7, -7))


class Window(QWidget):
    def __init__(self, tray_icon):
        super().__init__()
        self.setObjectName("root")
        self.setWindowTitle(core.APP_NAME)
        self.setWindowIcon(tray_icon)
        self.setFixedSize(360, 560)
        self.icon = tray_icon
        self.settings = core.load_settings()
        self.t = core.translator(self.settings["language"])
        self.worker = Worker()
        self.info = None
        self.host_state = None
        self.busy = False
        self.scanning_status = False
        self.misses = 0
        self.last_schedule = None
        self.told_about_tray = False
        self.quitting = False
        self.generation = 0  # drops results that belong to old settings

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.stack = QStackedWidget()
        layout.addWidget(self.stack)

        self.tray = QSystemTrayIcon(tray_icon, self)
        self.tray.activated.connect(self._tray_clicked)
        self._build_ui()
        self.tray.show()

        for interval, slot in ((15_000, self.check_host), (120_000, self.check_bot),
                               (20_000, self.check_schedule)):
            timer = QTimer(self)
            timer.timeout.connect(slot)
            timer.start(interval)
        self.check_host()
        self.check_bot()
        if not self.settings["address"]:
            self.open_settings()

    # ---- UI --------------------------------------------------------------
    def _build_ui(self):
        t = self.t
        while self.stack.count():
            page = self.stack.widget(0)
            self.stack.removeWidget(page)
            page.deleteLater()
        self.stack.addWidget(self._main_page())
        self.stack.addWidget(self._settings_page())

        old_menu = self.tray.contextMenu()
        menu = QMenu(self)
        self.act_press = menu.addAction(t("press"), self.trigger)
        menu.addAction(t("show"), self.show_window)
        menu.addSeparator()
        self.act_autostart = QAction(t("autostart_opt"), menu, checkable=True)
        self.act_autostart.setChecked(core.autostart_enabled())
        self.act_autostart.toggled.connect(self.toggle_autostart)
        menu.addAction(self.act_autostart)
        menu.addSeparator()
        menu.addAction(t("quit"), self.quit)
        self.tray.setContextMenu(menu)
        if old_menu:
            old_menu.deleteLater()
        self.refresh()

    def _main_page(self):
        page = QWidget(objectName="page")
        v = QVBoxLayout(page)
        v.setContentsMargins(24, 20, 24, 24)

        head = QHBoxLayout()
        head.addWidget(label("SwitchBot", 15, bold=True))
        head.addStretch()
        gear = QPushButton(self.t("settings"))
        gear.clicked.connect(self.open_settings)
        head.addWidget(gear)
        v.addLayout(head)
        v.addStretch()

        self.button = PowerButton()
        self.button.clicked.connect(self.trigger)
        v.addWidget(self.button, alignment=Qt.AlignHCenter)
        v.addSpacing(18)
        self.title = label(size=17, bold=True)
        self.status = label(size=10, muted=True)
        self.message = label(size=10)
        self.message.setFixedHeight(40)
        for widget in (self.title, self.status, self.message):
            widget.setAlignment(Qt.AlignHCenter)
            v.addWidget(widget)
        v.addStretch()

        card = QFrame(objectName="card")
        row = QHBoxLayout(card)
        self.stats = {}
        for key in ("battery", "signal", "mode"):
            column = QVBoxLayout()
            value = label("–", 12, bold=True)
            caption = label(self.t(key), 8, muted=True)
            for widget in (value, caption):
                widget.setAlignment(Qt.AlignHCenter)
                column.addWidget(widget)
            row.addLayout(column)
            self.stats[key] = value
        v.addWidget(card)
        return page

    def _settings_page(self):
        t = self.t
        body = QWidget(objectName="page")
        v = QVBoxLayout(body)
        v.setContentsMargins(24, 20, 24, 20)
        v.setSpacing(8)

        head = QHBoxLayout()
        head.addWidget(label(t("settings"), 15, bold=True))
        head.addStretch()
        back = QPushButton(t("back"))
        back.clicked.connect(lambda: self.stack.setCurrentIndex(0))
        head.addWidget(back)
        v.addLayout(head)

        v.addWidget(label(t("bot"), muted=True))
        row = QHBoxLayout()
        self.bot_box = QComboBox()
        row.addWidget(self.bot_box, 1)
        self.scan_button = QPushButton(t("scan"))
        self.scan_button.clicked.connect(self.scan_for_bots)
        row.addWidget(self.scan_button)
        v.addLayout(row)

        v.addWidget(label(t("password"), muted=True))
        self.password_edit = QLineEdit()
        self.password_edit.setEchoMode(QLineEdit.Password)
        v.addWidget(self.password_edit)

        v.addWidget(label(t("host"), muted=True))
        self.host_edit = QLineEdit()
        self.host_edit.setPlaceholderText("192.168.1.50")
        v.addWidget(self.host_edit)
        v.addWidget(label(t("host_hint"), 8, muted=True))
        v.addSpacing(6)

        self.schedule_check = QCheckBox(t("schedule_opt"))
        v.addWidget(self.schedule_check)
        self.time_edit = QTimeEdit()
        self.time_edit.setDisplayFormat("HH:mm")
        self.time_edit.setButtonSymbols(QTimeEdit.NoButtons)
        v.addWidget(self.time_edit)
        days = QHBoxLayout()
        days.setSpacing(4)
        self.day_buttons = []
        for name in t("days").split():
            button = QPushButton(name, objectName="day", checkable=True)
            days.addWidget(button)
            self.day_buttons.append(button)
        v.addLayout(days)
        v.addWidget(label(t("schedule_hint"), 8, muted=True))
        v.addSpacing(6)

        self.confirm_check = QCheckBox(t("confirm_opt"))
        self.close_check = QCheckBox(t("close_opt"))
        self.notify_check = QCheckBox(t("notify_opt"))
        self.autostart_check = QCheckBox(t("autostart_opt"))
        for check in (self.confirm_check, self.close_check, self.notify_check,
                      self.autostart_check):
            v.addWidget(check)

        v.addWidget(label(t("language"), muted=True))
        self.language_box = QComboBox()
        for code, name in (("auto", t("auto")), ("en", "English"), ("ro", "Română")):
            self.language_box.addItem(name, code)
        v.addWidget(self.language_box)

        scroll = QScrollArea()
        scroll.setWidget(body)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        page = QWidget(objectName="page")
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)
        save = QPushButton(t("save"), objectName="primary")
        save.clicked.connect(self.save)
        wrap = QHBoxLayout()
        wrap.setContentsMargins(24, 8, 24, 16)
        wrap.addWidget(save)
        outer.addLayout(wrap)
        return page

    def open_settings(self):
        s = self.settings
        self.bot_box.clear()
        if s["address"]:
            self.bot_box.addItem(s["address"], s["address"])
        self.password_edit.setText(s["password"])
        self.host_edit.setText(s["host"])
        self.schedule_check.setChecked(s["schedule_on"])
        self.time_edit.setTime(QTime.fromString(s["schedule_time"], "HH:mm"))
        for day, button in enumerate(self.day_buttons):
            button.setChecked(day in s["schedule_days"])
        self.confirm_check.setChecked(s["confirm"])
        self.close_check.setChecked(s["close_to_tray"])
        self.notify_check.setChecked(s["notifications"])
        self.autostart_check.setChecked(core.autostart_enabled())
        self.language_box.setCurrentIndex(max(0, self.language_box.findData(s["language"])))
        self.stack.setCurrentIndex(1)
        if not s["address"]:
            self.scan_for_bots()

    def save(self):
        self.settings.update(
            address=self.bot_box.currentData() or "",
            password=self.password_edit.text(),
            host=self.host_edit.text().strip(),
            language=self.language_box.currentData(),
            confirm=self.confirm_check.isChecked(),
            close_to_tray=self.close_check.isChecked(),
            notifications=self.notify_check.isChecked(),
            schedule_on=self.schedule_check.isChecked(),
            schedule_time=self.time_edit.time().toString("HH:mm"),
            schedule_days=[d for d, b in enumerate(self.day_buttons) if b.isChecked()],
        )
        core.save_settings(self.settings)
        core.set_autostart(self.autostart_check.isChecked())
        self.t = core.translator(self.settings["language"])
        self.generation += 1
        self.info = self.host_state = None
        self.misses = 0
        self.scanning_status = False
        self._build_ui()
        self.check_host()
        self.check_bot()

    def toggle_autostart(self, on):
        core.set_autostart(on)
        self.autostart_check.setChecked(on)

    # ---- state -----------------------------------------------------------
    def intent(self):
        """What the button will do: 'on'/'off' when the state is known."""
        if self.info and self.info.switch_mode:
            return "off" if self.info.is_on else "on"
        if self.host_state is None:
            return "press"
        return "off" if self.host_state else "on"

    def refresh(self):
        t, intent = self.t, self.intent()
        has_bot = bool(self.settings["address"])
        action = t({"press": "press", "on": "turn_on", "off": "turn_off"}[intent])
        if self.busy:
            title = t("working")
        elif not has_bot:
            title = t("no_bot")
        else:
            title = action
        self.title.setText(title)

        if not has_bot:
            status = t("choose_bot")
        elif self.host_state is not None:
            status = t("state_on" if self.host_state else "state_off")
        elif self.info:
            status = t("ready")
        else:
            status = t("out_of_range" if self.misses else "searching")
        self.status.setText(status)

        self.button.lit = intent == "off"
        self.button.setEnabled(has_bot and not self.busy)
        self.button.set_busy(self.busy)
        self.button.setAccessibleName(action)
        self.act_press.setText(action)
        self.act_press.setEnabled(has_bot and not self.busy)

        info = self.info
        self.stats["battery"].setText(f"{info.battery}%" if info else "–")
        self.stats["signal"].setText(f"{info.rssi} dBm" if info else "–")
        self.stats["mode"].setText(
            t("mode_switch" if info.switch_mode else "mode_press") if info else "–")
        low = info and info.battery < 20
        self.stats["battery"].setStyleSheet(f"color: {BAD};" if low else "")
        self.tray.setToolTip(f"{core.APP_NAME}\n{status}")

    def say(self, key, color=ACCENT, notify=False):
        text = self.t(key)
        self.message.setStyleSheet(f"color: {color};")
        self.message.setText(text)
        hidden = not self.isVisible() or self.isMinimized()
        if notify and hidden and self.settings["notifications"]:
            self.tray.showMessage(core.APP_NAME, text, self.icon, 5000)

    def check_host(self):
        host, generation = self.settings["host"], self.generation
        if not host or self.busy:
            return

        def done(result, _):
            if generation == self.generation and not self.busy:
                self.host_state = result
                self.refresh()

        self.worker.run(asyncio.to_thread(core.is_reachable, host), done)

    def check_bot(self):
        address, generation = self.settings["address"], self.generation
        if not address or self.busy or self.scanning_status:
            return
        self.scanning_status = True

        def done(bots, _):
            if generation != self.generation:
                return
            self.scanning_status = False
            found = next((b for b in bots or [] if b.address == address), None)
            self.misses = 0 if found else self.misses + 1
            # one missed advertisement is normal; keep the last reading
            if found or self.misses > 1:
                self.info = found
            self.refresh()

        self.worker.run(self.worker.locked(bot_ble.scan(6)), done)

    def scan_for_bots(self):
        self.scan_button.setEnabled(False)
        self.scan_button.setText(self.t("scanning"))
        button, box = self.scan_button, self.bot_box

        def done(bots, error):
            if button is not self.scan_button:  # UI was rebuilt meanwhile
                return
            button.setEnabled(True)
            button.setText(self.t("scan"))
            if error:
                self.say("err_scan", BAD)
                box.setToolTip(str(error))
                return
            current = box.currentData()
            box.clear()
            for b in bots:
                box.addItem(f"{b.address}  ·  {b.battery}%  ·  {b.rssi} dBm", b.address)
            if current and box.findData(current) < 0:
                box.addItem(current, current)
            if current:
                box.setCurrentIndex(box.findData(current))
            if not box.count():
                box.addItem(self.t("none_found"), "")

        self.worker.run(self.worker.locked(bot_ble.scan(8)), done)

    # ---- actions ---------------------------------------------------------
    def trigger(self):
        if self.busy or not self.settings["address"]:
            return
        intent = self.intent()
        if self.settings["confirm"]:
            answer = QMessageBox.question(
                self if self.isVisible() else None, core.APP_NAME, self.t("confirm_q"))
            if answer != QMessageBox.Yes or self.busy:
                return
        self.start_action(intent)

    def start_action(self, intent):
        s = dict(self.settings)
        switch_mode = bool(self.info and self.info.switch_mode)
        self.busy = True
        self.message.setText("")
        self.refresh()
        self.worker.run(self.perform(s, intent, switch_mode), self.finished)

    async def perform(self, s, intent, switch_mode):
        """Returns (message key, new host state or None)."""
        if switch_mode:
            await self.worker.locked(bot_ble.send(s["address"], intent, s["password"]))
            return "sent", None
        want = {"on": True, "off": False}.get(intent)
        before = await asyncio.to_thread(core.is_reachable, s["host"])
        if before is not None and want is not None and before == want:
            return "already_on" if want else "already_off", before
        await self.worker.locked(bot_ble.send(s["address"], "press", s["password"]))
        if before is None:
            return "sent", None
        want = not before
        # stay busy until the device follows, so nobody presses twice
        for _ in range(30):
            await asyncio.sleep(2)
            if await asyncio.to_thread(core.is_reachable, s["host"]) == want:
                return "turned_on" if want else "turned_off", want
        return "no_response", before

    def finished(self, result, error):
        self.busy = False
        if error:
            key = error.code if isinstance(error, bot_ble.BotError) else "err_send"
            self.say(key, BAD, notify=True)
            self.message.setToolTip(str(error))
        else:
            key, state = result
            if state is not None:
                self.host_state = state
            self.say(key, WARN if key == "no_response" else ACCENT, notify=True)
            self.message.setToolTip("")
        self.refresh()
        QTimer.singleShot(1500, self.check_bot)

    def check_schedule(self):
        now = datetime.datetime.now()
        if self.busy or not self.settings["address"]:
            return
        if core.schedule_due(self.settings, now, self.last_schedule):
            self.last_schedule = now.date()
            # always "on": perform() skips the press if it is already on
            self.start_action("on")

    # ---- window / tray ---------------------------------------------------
    def show_window(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()
        self.check_host()
        self.check_bot()

    def _tray_clicked(self, reason):
        if reason == QSystemTrayIcon.Trigger:
            if self.isVisible() and not self.isMinimized():
                self.hide()
            else:
                self.show_window()

    def closeEvent(self, event):
        if (not self.quitting and self.settings["close_to_tray"]
                and QSystemTrayIcon.isSystemTrayAvailable()):
            event.ignore()
            self.hide()
            if not self.told_about_tray and self.settings["notifications"]:
                self.told_about_tray = True
                self.tray.showMessage(core.APP_NAME, self.t("still_running"), self.icon, 4000)
        else:
            event.accept()
            self.quit()

    def changeEvent(self, event):
        if (event.type() == QEvent.WindowStateChange and self.isMinimized()
                and QSystemTrayIcon.isSystemTrayAvailable()):
            QTimer.singleShot(0, self.hide)
        super().changeEvent(event)

    def quit(self):
        self.quitting = True
        self.tray.hide()
        QApplication.quit()


def single_instance(app):
    """(lock, server) for the first instance; None after waking a running one."""
    directory = os.path.dirname(core.settings_path())
    os.makedirs(directory, mode=0o700, exist_ok=True)
    name = f"{core.APP_ID}-{os.getuid()}"
    lock = QLockFile(os.path.join(directory, "app.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(200):
        socket = QLocalSocket()
        socket.connectToServer(name)
        socket.waitForConnected(1500)
        socket.disconnectFromServer()
        return None
    QLocalServer.removeServer(name)
    server = QLocalServer(app)
    server.listen(name)
    return lock, server


def main():
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling)
    app = QApplication(sys.argv)
    app.setApplicationName(core.APP_ID)
    app.setDesktopFileName(core.APP_ID)
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    app.setQuitOnLastWindowClosed(False)
    instance = single_instance(app)
    if instance is None:
        return 0

    window = Window(QIcon(os.path.join(core.APP_DIR, "icon.svg")))
    instance[1].newConnection.connect(window.show_window)

    if "--minimized" not in sys.argv:
        window.show()
    else:
        # at login the panel may appear after us
        def ensure_visible():
            if not QSystemTrayIcon.isSystemTrayAvailable():
                window.show()

        QTimer.singleShot(15_000, ensure_visible)
    return app.exec_()


if __name__ == "__main__":
    sys.exit(main())
