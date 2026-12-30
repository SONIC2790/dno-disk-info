"""Qt front end for DriveInfo. All widgets are built here; disk I/O is in drive_info.py."""

from __future__ import annotations

import sys
from pathlib import Path

from qt import *
import os
import time
import sqlite3
import platform
import PySide6
from PySide6.QtCore import qVersion
from PySide6.QtWidgets import QFrame, QScrollArea
from history import History, identity, report
from panels import Panels, TEST_HINTS, can_elevate, restart_elevated, LIMITED
from drive_info import self_test
from drive_info import Drive, _find_system_tool, discover_drives, format_host_total, format_raw, format_size, temperature_limits, temperature_state
from ui_strings import LANGUAGES, translate


APP_NAME = "DNO.Disk Info"
APP_VERSION = "2.1.5"


def artwork(name: str) -> Path:
    source_asset = Path(__file__).with_name("packaging") / name
    if source_asset.is_file():
        return source_asset
    if name == "dno-driveinfo.svg":
        return Path("/usr/share/icons/hicolor/scalable/apps") / name
    return Path(__file__).with_name(name)


STYLE = """
QMainWindow, QWidget { background: #171b22; color: #e2ebf7; font-size: 12px; }
QWidget#windowTitleBar { background: #080a0d; border-bottom: 1px solid #262d38; }
QWidget#windowTitleBar QLabel { background: transparent; color: #e2ebf7; }
QPushButton#windowControl, QPushButton#windowClose { background: transparent; border: none; border-radius: 0; padding: 0; font-size: 14px; }
QPushButton#windowControl:hover { background: #293442; }
QPushButton#windowClose:hover { background: #b73547; color: white; }
QWidget#appHeader { background: #191d24; border-bottom: 2px solid #288de0; }
QWidget#appHeader QLabel, QMenuBar { background: transparent; }
QLabel#appBrand { color: #f2f7ff; font-size: 18px; }
QLabel#headerStatus { color: #aabbd1; font-size: 11px; }
QMenuBar::item { padding: 8px 9px; }
QMenuBar::item:selected, QMenu::item:selected { background: #254561; }
QPushButton#headerControl { background: transparent; border: 1px solid transparent; padding: 0; font-size: 17px; }
QPushButton#headerControl:hover, QPushButton#headerControl:checked { background: #254561; border-color: #3874a5; }
QPushButton#headerControl:disabled { color: #718197; }
QMenu { background: #202630; border: 1px solid #354457; padding: 4px; }
QPushButton { background: #242d39; border: 1px solid #394a5e; border-radius: 4px; padding: 5px 9px; }
QPushButton:hover { background: #274765; border-color: #459eea; }
QPushButton:disabled { color: #718197; background: #1d232d; }
QPushButton#driveCard { padding: 3px 8px; text-align: left; border: 1px solid #354457; background: #212a36; }
QPushButton#driveCard:checked { background: #21364c; border-bottom: 3px solid #36a2fc; }
QLabel#title { font-size: 21px; font-weight: 600; }
QLabel#sectionLabel, QLabel#aboutLabel { color: #aabbd1; }
QLabel#aboutHeading { color: #6dbbfb; font-size: 14px; border-bottom: 1px solid #3a83c1; padding-bottom: 8px; }
QLabel#aboutName { font-size: 24px; font-weight: 700; }
QPushButton#primary { background: #2173b8; border-color: #42a1ed; }
QLabel#healthGood, QLabel#tempGood { background: #223e58; border: 1px solid #468dc9; color: #a6dbff; }
QLabel#healthCaution, QLabel#tempCaution { background: #47381f; border: 1px solid #b78336; color: #ffe0a0; }
QLabel#healthBad, QLabel#tempBad { background: #48262e; border: 1px solid #bc596d; color: #ffc2ca; }
QLabel#healthUnknown, QLabel#tempUnknown { background: #252e3a; border: 1px solid #435168; color: #bbc9da; }
QLabel[badge="true"] { border-radius: 4px; font-size: 11px; font-weight: bold; }
QLabel[reading="true"] { border-radius: 5px; font-size: 17px; font-weight: bold; }
QLineEdit { background: #202833; border: 1px solid #354457; border-radius: 3px; padding: 2px 5px; min-height: 20px; }
QTableWidget { background: #191f28; alternate-background-color: #202833; border: 1px solid #354457; gridline-color: #2d3949; selection-background-color: #28567e; selection-color: #f1f7ff; }
QHeaderView::section { color: #cfdef2; background: #273442; border: 0; border-right: 1px solid #364455; padding: 5px; }
QPushButton#stripArrow { padding: 0; font-size: 24px; color: #83caff; }
QPushButton#stripArrow:disabled { color: #536379; background: #1b222d; }
QToolTip { background: #273442; color: #eef6ff; border: 1px solid #4f6887; }
"""

COLORS = {"good": "#5DADE2", "caution": "#e9bd3f", "bad": "#dc6262", "unknown": "#a7b4bd"}
HEALTH_TEXT = {"good": "Хорошо", "caution": "Тревога", "bad": "Плохо", "unknown": "Нет данных"}


class RefreshWorker(QThread):
    done = Signal(object)
    failed = Signal(str)

    tested = Signal(object)
    test = None
    background = False
    skip = ()
    modes = None

    def run(self) -> None:
        try:
            if self.test:
                self.tested.emit(self_test(*self.test))
            else:
                self.done.emit(discover_drives(self.background,self.skip,self.modes))
        except Exception as exc:  # The GUI must recover even from unexpected utility output.
            self.failed.emit(str(exc))


class WindowTitleBar(QWidget):
    def __init__(self, window: QMainWindow) -> None:
        super().__init__(window)
        self.owner = window
        self.drag_offset = None
        self.setObjectName("windowTitleBar")
        self.setFixedHeight(30)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 0, 0, 1)
        layout.setSpacing(0)
        icon = QLabel()
        icon.setPixmap(QIcon(str(artwork("dno-driveinfo.svg"))).pixmap(15, 15))
        title = QLabel(window.windowTitle())
        for label in (icon, title):
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        layout.addWidget(icon)
        layout.addSpacing(6)
        layout.addWidget(title)
        layout.addStretch()
        self.minimize = self._button(layout, "−", window.showMinimized)
        self.maximize = self._button(layout, "□", self.toggle_maximize)
        self.close_button = self._button(layout, "×", window.close)
        self.close_button.setObjectName("windowClose")

    def _button(self, layout, glyph, handler):
        button = QPushButton(glyph)
        button.setObjectName("windowControl")
        button.setFixedSize(38, 29)
        button.clicked.connect(handler)
        layout.addWidget(button)
        return button

    def toggle_maximize(self) -> None:
        if self.owner.isMaximized():
            self.owner.showNormal()
        else:
            self.owner.showMaximized()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            handle = self.owner.windowHandle()
            if handle is not None and handle.startSystemMove():
                event.accept()
                return
            if not self.owner.isMaximized():
                self.drag_offset = event.globalPosition().toPoint() - self.owner.pos()
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self.drag_offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.owner.move(event.globalPosition().toPoint() - self.drag_offset)
            event.accept()
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self.drag_offset = None
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.drag_offset = None
            self.toggle_maximize()
            event.accept()
        else:
            super().mouseDoubleClickEvent(event)


class DriveStrip(QWidget):
    """Show only whole cards. Browsing the row does not change the active disk."""
    def __init__(self):
        super().__init__()
        self.setFixedHeight(48)
        self.cards = []
        self.first = 0
        self.selected = 0
        self.left = QPushButton("‹", self)
        self.right = QPushButton("›", self)
        for button, step in ((self.left, -1), (self.right, 1)):
            button.setObjectName("stripArrow")
            button.setAutoRepeat(True)
            button.clicked.connect(lambda checked=False, offset=step: self.move_row(offset))
            button.hide()

    def move_row(self, step):
        self.first += step
        self.arrange()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.arrange(reveal=True)

    def arrange(self, reveal=False):
        count = len(self.cards)
        gap, side = 4, 34
        # Keep each card close to its text width, even on a wide screen.
        widths = [card.compact_width for card in self.cards]
        overflow = sum(widths) + gap * (count - 1) > self.width()
        inset = side if overflow else 0
        available = self.width() - 2 * inset

        def first_that_fits(end):
            start = end
            remaining = available
            while start and widths[start-1] <= remaining:
                start -= 1
                remaining -= widths[start] + gap
            return start

        if reveal and count:
            self.first = max(first_that_fits(self.selected + 1), min(self.first, self.selected))
        last_start = first_that_fits(count)
        self.first = max(0, min(self.first, last_start))
        self.left.setGeometry(0, 0, side - gap, self.height())
        self.right.setGeometry(self.width() - side + gap, 0, side - gap, self.height())
        self.left.setEnabled(self.first > 0)
        self.right.setEnabled(self.first < last_start)
        self.left.setVisible(overflow)
        self.right.setVisible(overflow)
        x = inset
        end = self.first
        while end < count and x + widths[end] <= self.width() - inset:
            card, width = self.cards[end], widths[end]
            end += 1
            card.setGeometry(x, 0, width, self.height())
            x += width + gap
            if card.badge is not None:
                card.badge.move(width - card.badge.width() - 6, 5)
            location = card.fontMetrics().elidedText(card.location, Qt.TextElideMode.ElideMiddle, width - 34)
            card.setText(f"{card.heading}\n    {location}".replace("&", "&&"))
            card.show()
        for card in self.cards[:self.first] + self.cards[end:]:
            card.hide()


class MainWindow(QMainWindow, Panels):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint)
        self.setWindowTitle(APP_NAME)
        self.settings = QSettings("DNO-iT", "Disk Info")
        self.language = self.settings.value("language", "ru", type=str)
        if self.language not in LANGUAGES:
            self.language = "ru"
        self.translatable = []
        self.is_loading = False
        available = self.screen().availableGeometry()
        self.setMinimumSize(min(720, available.width()), min(540, available.height()))
        self.resize(min(722, available.width()), min(994, available.height()))
        self.setStyleSheet(STYLE)
        self.drives: list[Drive] = []
        self.selected = 0
        self.hex_mode = True
        self.worker: RefreshWorker | None = None
        self._closing = False
        self._quitting = False
        self._alert_levels: dict[tuple[str, str], int] = {}
        self.monitor_timer = QTimer(self)
        self.monitor_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.monitor_timer.timeout.connect(self.background_refresh)
        self.last_read = {}
        self.history = None
        try:
            folder = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation))
            folder.mkdir(parents=True,exist_ok=True)
            self.history = History(folder/"history.sqlite3")
        except (OSError, sqlite3.Error) as exc:
            QMessageBox.warning(self, APP_NAME, str(exc))
        self._build_menu()
        self._build_ui()
        self._build_tray()
        self._retranslate()
        self._set_monitor_interval(self.settings.value("monitor/interval", 1, type=int))
        self.refresh()

    def tr(self, source: str) -> str:
        return translate(self.language, source)

    def _bind_text(self, widget, source: str) -> None:
        self.translatable.append((widget.setText, source))

    def _retranslate(self) -> None:
        for setter, source in self.translatable:
            setter(self.tr(source))
        self.table.setHorizontalHeaderLabels(
            [self.tr(text) for text in ("", "ID", "Атрибут", "Текущее", "Наихудшее", "Порог", "Raw-значения")]
        )
        self._rebuild_tabs()
        self.show_drive()
        self._show_status()
        self._sync_window_controls()

    def _set_language(self, language: str) -> None:
        self.language = language
        self.settings.setValue("language", language)
        self._retranslate()

    def _build_menu(self) -> None:
        top = QWidget()
        top_layout = QVBoxLayout(top)
        top_layout.setContentsMargins(0, 0, 0, 0)
        top_layout.setSpacing(0)
        self.title_bar = WindowTitleBar(self)
        top_layout.addWidget(self.title_bar)
        header = QWidget()
        header.setObjectName("appHeader")
        header.setMinimumHeight(48)
        layout = QGridLayout(header)
        layout.setContentsMargins(12, 4, 10, 6)
        layout.setSpacing(8)
        layout.setColumnStretch(2, 1)
        brand = QLabel("DNO.<b>Disk Info</b>")
        brand.setObjectName("appBrand")
        layout.addWidget(brand, 0, 0)
        bar = QMenuBar(header)
        bar.setNativeMenuBar(False)
        self.header_menu = bar
        self.header_layout = layout
        self.header_brand = brand
        self.header_compact = None
        self.header_status = QLabel()
        self.header_status.setObjectName("headerStatus")
        layout.addWidget(self.header_status, 0, 3)
        top_layout.addWidget(header)
        self.setMenuWidget(top)

        def menu(caption):
            item = bar.addMenu("")
            self.translatable.append((item.setTitle, caption))
            return item

        def action(parent, caption, handler, shortcut=None):
            item = parent.addAction("")
            self._bind_text(item, caption)
            if shortcut:
                item.setShortcut(QKeySequence(shortcut))
            item.triggered.connect(handler)
            return item

        file_menu = menu("Файл")
        self.refresh_action = action(file_menu, "Обновить", self.refresh, "F5")
        action(file_menu, "Сохранить отчёт", self.save_report, "Ctrl+S")
        action(file_menu, "О программе", self.show_about)
        file_menu.addSeparator()
        action(file_menu, "Выход", self._quit_application)
        action(menu("Правка"), "Копировать отчёт", self.copy_report, "Ctrl+Shift+C")

        service_menu = menu("Сервис")
        service_menu.addAction(self.refresh_action)
        action(service_menu, "Настройки мониторинга…", self.show_monitor_settings)
        action(service_menu, "Настройки диска", self.disk_settings)
        action(service_menu, "История и графики", self.show_history, "Ctrl+H")
        action(service_menu, "Самотестирование", self.diagnostics)
        action(service_menu, "Возможности накопителя", self.show_capabilities, "Ctrl+I")
        if can_elevate():
            action(service_menu, "Перезапустить от имени администратора", self.elevate_app)
        self.hex_action = service_menu.addAction("")
        self._bind_text(self.hex_action, "HEX-формат Raw-значений")
        self.hex_action.setCheckable(True)
        self.hex_action.setChecked(True)
        self.hex_action.toggled.connect(self._set_hex)
        service_menu.addSeparator()
        action(service_menu, "Редактор разделов…", self.open_partition_editor)

        self.disk_menu = menu("Диск")
        language_menu = menu("Язык")
        choices = QActionGroup(language_menu)
        for code, label in LANGUAGES.items():
            item = language_menu.addAction(label)
            item.setCheckable(True)
            choices.addAction(item)
            item.setChecked(code == self.language)
            item.triggered.connect(lambda checked=False, lang=code: self._set_language(lang) if checked else None)

        refresh = QPushButton("↻")
        refresh.clicked.connect(self.refresh_action.trigger)
        self.refresh_action.changed.connect(lambda: refresh.setEnabled(self.refresh_action.isEnabled()))
        self.translatable.append((refresh.setToolTip, "Обновить"))
        self.translatable.append((refresh.setAccessibleName, "Обновить"))

        refresh.setObjectName("headerControl")
        refresh.setFixedSize(30, 30)
        layout.addWidget(refresh, 0, 4)

    def _arrange_header(self) -> None:
        # Give translated menus their own row when the current font needs more room.
        required = (self.header_brand.sizeHint().width() + self.header_menu.sizeHint().width()
                    + self.header_status.sizeHint().width() + 92)
        compact = required > self.width()
        if compact == self.header_compact:
            return
        self.header_compact = compact
        self.header_layout.removeWidget(self.header_menu)
        if compact:
            self.header_layout.addWidget(self.header_menu, 1, 0, 1, 5)
        else:
            self.header_layout.addWidget(self.header_menu, 0, 1)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if hasattr(self, "header_compact"):
            self._arrange_header()

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange and hasattr(self, "title_bar"):
            self._sync_window_controls()

    def _sync_window_controls(self) -> None:
        self.statusBar().setSizeGripEnabled(not self.isMaximized())
        self.title_bar.maximize.setText("❐" if self.isMaximized() else "□")
        for button, caption in (
            (self.title_bar.minimize, "Свернуть"),
            (self.title_bar.maximize, "Восстановить размер" if self.isMaximized() else "Развернуть"),
            (self.title_bar.close_button, "Закрыть"),
        ):
            button.setToolTip(self.tr(caption))
            button.setAccessibleName(self.tr(caption))

    def open_partition_editor(self) -> None:
        title = self.tr("Редактор разделов…")
        if os.name == "nt":
            system = Path(os.environ["SystemRoot"])/"System32"
            QProcess.startDetached(str(system/"mmc.exe"),[str(system/"diskmgmt.msc")])
            return
        for executable in ("partitionmanager", "gparted"):
            path = _find_system_tool(executable)
            if path:
                started, _ = QProcess.startDetached(path, [])
                if not started:
                    QMessageBox.warning(self, title, self.tr("Не удалось открыть {name}.").format(name=executable))
                return
        QMessageBox.information(self, title, self.tr("Установите KDE Partition Manager или GParted."))

    def _build_tray(self) -> None:
        self.tray = QSystemTrayIcon(self.windowIcon(), self)
        self.tray.setToolTip(APP_NAME)
        self.tray_menu = QMenu(self)
        self.tray_menu.setStyleSheet(STYLE)
        show_action = self.tray_menu.addAction("")
        self._bind_text(show_action, "Открыть окно")
        show_action.triggered.connect(self._restore_window)
        self.tray_menu.addAction(self.refresh_action)
        self.tray_menu.addSeparator()
        quit_action = self.tray_menu.addAction("")
        self._bind_text(quit_action, "Выход")
        quit_action.triggered.connect(self._quit_application)
        self.tray.setContextMenu(self.tray_menu)
        self.tray.activated.connect(self._tray_activated)
        self.tray.messageClicked.connect(self._restore_window)
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray.show()

    def _restore_window(self) -> None:
        self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
        self.show()
        self.raise_()
        self.activateWindow()

    def _tray_activated(self, reason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self._restore_window()

    def _set_monitor_interval(self, minutes: int) -> None:
        self.monitor_timer.stop()
        if minutes > 0:
            self.monitor_timer.start(60_000)

    @staticmethod
    def _autostart_file() -> Path:
        if os.name == "nt":
            return Path(os.environ["APPDATA"])/"Microsoft/Windows/Start Menu/Programs/Startup/DNO.Disk Info.lnk"
        config = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.GenericConfigLocation)
        return Path(config) / "autostart" / "dno-driveinfo.desktop"

    def show_monitor_settings(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle(self.tr("Настройки мониторинга…"))
        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel(self.tr("Интервал фоновой проверки")))
        interval = QComboBox()
        for minutes in (0, 1, 2, 5, 10, 15, 30, 60):
            caption = self.tr("Выключено") if minutes == 0 else self.tr("{count} мин").format(count=minutes)
            interval.addItem(caption, minutes)
        index = interval.findData(self.settings.value("monitor/interval", 1, type=int))
        interval.setCurrentIndex(index if index >= 0 else 1)
        layout.addWidget(interval)
        hide = QCheckBox(self.tr("При закрытии сворачивать в трей"))
        hide.setChecked(self.settings.value("monitor/closeToTray", True, type=bool))
        layout.addWidget(hide)
        autostart = QCheckBox(self.tr("Запускать при входе в систему в трее"))
        launcher = self._autostart_file()
        autostart.setChecked(launcher.is_file())
        autostart.setEnabled(os.name != "nt" or getattr(sys,"frozen",False))
        days = QSpinBox()
        days.setRange(1,365)
        days.setValue(self.settings.value("monitor/days",90,type=int))
        layout.addWidget(QLabel(self.tr("Хранить историю, дней")))
        layout.addWidget(days)
        sleep = QCheckBox(self.tr("Пропускать спящие диски"))
        sleep.setChecked(self.settings.value("monitor/sleep",True,type=bool))
        layout.addWidget(sleep)
        layout.addWidget(autostart)
        buttons = QHBoxLayout()
        buttons.addStretch()
        save = QPushButton(self.tr("Сохранить"))
        save.setObjectName("primary")
        save.clicked.connect(dialog.accept)
        cancel = QPushButton(self.tr("Отмена"))
        cancel.clicked.connect(dialog.reject)
        buttons.addWidget(save)
        buttons.addWidget(cancel)
        layout.addLayout(buttons)

        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            if autostart.isEnabled() and autostart.isChecked() != launcher.is_file():
                if autostart.isChecked():
                    launcher.parent.mkdir(parents=True, exist_ok=True)
                    if os.name == "nt":
                        from backend import run
                        exe = sys.executable.replace("'", "''")
                        link = str(launcher).replace("'", "''")
                        shell = Path(os.environ["SystemRoot"])/"System32/WindowsPowerShell/v1.0/powershell.exe"
                        result = run([str(shell),"-NoProfile","-NonInteractive","-Command",
                            f"$ErrorActionPreference='Stop'; $s=(New-Object -ComObject WScript.Shell).CreateShortcut('{link}'); "
                            f"$s.TargetPath='{exe}'; $s.Arguments='--tray'; $s.Save()"])
                        if result.returncode:
                            raise OSError(result.stderr)
                    else:
                        launcher.write_text(
                            "[Desktop Entry]\nType=Application\nName=DNO.Disk Info\n"
                            "Exec=/usr/bin/driveinfo --tray\nIcon=dno-driveinfo\nTerminal=false\n",
                            encoding="utf-8",
                        )
                else:
                    launcher.unlink(missing_ok=True)
        except OSError as exc:
            QMessageBox.warning(self, dialog.windowTitle(), str(exc))
            return
        self.settings.setValue("monitor/days",days.value())
        self.settings.setValue("monitor/sleep",sleep.isChecked())
        minutes = interval.currentData()
        self.settings.setValue("monitor/interval", minutes)
        self.settings.setValue("monitor/closeToTray", hide.isChecked())
        self._set_monitor_interval(minutes)

    def _notify_alerts(self, drives: list[Drive]) -> None:
        previous = self._alert_levels
        self._alert_levels = {}
        if not self.tray.isVisible():
            return
        severity = {"good": 0, "caution": 1, "bad": 2}
        for drive in drives:
            alert_lines = []
            critical = False
            device = drive.serial or f"{drive.path}:{drive.model}"
            for metric, state, message in (
                ("health", drive.health, self.tr(HEALTH_TEXT[drive.health])),
                ("temperature", temperature_state(drive), f"{drive.temperature} °C"),
            ):
                key = (device, metric)
                if state == "unknown":
                    if key in previous:
                        self._alert_levels[key] = previous[key]
                    continue
                level = severity[state]
                self._alert_levels[key] = level
                if level > previous.get(key, 0):
                    caption = self.tr("Техсостояние" if metric == "health" else "Температура")
                    if metric == "health" and drive.crc_delta:
                        message += f" · C7 +{drive.crc_delta}"
                    alert_lines.append(f"{caption}: {message}")
                    critical = critical or level == 2
            if alert_lines:
                icon = QSystemTrayIcon.MessageIcon.Critical if critical else QSystemTrayIcon.MessageIcon.Warning
                self.tray.showMessage(drive.model or drive.path, "\n".join(alert_lines), icon)

    def _about_dialog(self) -> QDialog:
        def t(ru, en, de):
            return {"ru": ru, "en": en, "de": de}.get(self.language, ru)

        dialog = QDialog(self)
        dialog.setWindowTitle(f"{t('Информация о программе', 'About the application', 'Programminformation')} · {APP_NAME}")
        dialog.setMinimumSize(520, 390)
        dialog.resize(780, 510)
        dialog.setStyleSheet(STYLE)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(12)

        banner = QHBoxLayout()
        banner.setSpacing(16)
        icon = QLabel()
        icon.setObjectName("aboutAppIcon")
        icon.setPixmap(QIcon(str(artwork("dno-driveinfo.svg"))).pixmap(60, 60))
        icon.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)
        banner.addWidget(icon)
        identity = QVBoxLayout()
        identity.setSpacing(5)
        name = QLabel(APP_NAME)
        name.setObjectName("aboutName")
        identity.addWidget(name)
        version = QLabel(self.tr("Версия {version}").format(version=APP_VERSION))
        version.setStyleSheet("color: #6dbbfb; font-weight: bold;")
        identity.addWidget(version)
        identity.addWidget(QLabel(self.tr("Разработчик") + ": DNO-iT"))
        url = QLabel('<a style="color:#6dbbfb;" href="https://dno-it.ru">https://dno-it.ru</a>')
        url.setObjectName("aboutSiteLink")
        url.setOpenExternalLinks(True)
        identity.addWidget(url)
        banner.addLayout(identity, 1)
        logo = QLabel()
        logo.setObjectName("aboutBrandLogo")
        logo.setPixmap(QPixmap(str(artwork("dno_logo.png"))).scaled(
            110, 110, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        banner.addWidget(logo)
        layout.addLayout(banner)
        divider = QFrame()
        divider.setFrameShape(QFrame.Shape.HLine)
        divider.setStyleSheet("color: #394a5e;")
        layout.addWidget(divider)

        rows = (
            (self.tr("Назначение"), t("Просмотр состояния накопителей, атрибутов S.M.A.R.T., температуры и ресурса.", "View drive health, S.M.A.R.T. attributes, temperature and endurance.", "Anzeige von Laufwerkszustand, S.M.A.R.T.-Attributen, Temperatur und Lebensdauer.")),
            (self.tr("Язык интерфейса"), "Русский / English / Deutsch"),
            (self.tr("Платформа"), f"{platform.system()} / {platform.machine()}" + (" (ROSA Linux)" if os.name != "nt" else "")),
            (t("Язык разработки", "Development language", "Entwicklungssprache"), f"Python {platform.python_version()}"),
            (t("Библиотеки", "Libraries", "Bibliotheken"), f"Qt {qVersion()} / PySide6 {PySide6.__version__} · SQLite {sqlite3.sqlite_version}\nsmartctl (smartmontools; " + (t("в комплекте", "bundled", "enthalten") if os.name == "nt" else t("системный пакет", "system package", "Systempaket")) + ")"),
            (t("Модули программы", "Application modules", "Programmmodule"), t("SMART, мониторинг накопителей, графики и история, уведомления, самотесты с подтверждением, экспорт отчётов.", "SMART, drive monitoring, charts and history, alerts, confirmed self-tests, report export.", "SMART, Laufwerksüberwachung, Diagramme und Verlauf, Warnmeldungen, bestätigte Selbsttests, Berichtexport.")),
            (t("Лицензия", "License", "Lizenz"), t("Freeware + restricted Source Available (No Derivatives). Бесплатное использование; сторонние компоненты сохраняют свои лицензии.", "Freeware + restricted Source Available (No Derivatives). Free use; third-party components retain their own licenses.", "Freeware + restricted Source Available (No Derivatives). Kostenlose Nutzung; Drittanbieterkomponenten behalten ihre eigenen Lizenzen.")),
            (t("Конфиденциальность", "Privacy", "Datenschutz"), t("Данные накопителей и история хранятся локально; программа не отправляет их в облако.", "Drive data and history are stored locally; the application does not send them to the cloud.", "Laufwerksdaten und Verlauf werden lokal gespeichert und nicht in die Cloud übertragen.")),
        )
        body = QWidget()
        details = QGridLayout(body)
        details.setContentsMargins(0, 0, 6, 0)
        details.setHorizontalSpacing(14)
        details.setVerticalSpacing(9)
        details.setColumnStretch(1, 1)
        for row, (caption, value) in enumerate(rows):
            label = QLabel(caption)
            label.setObjectName("aboutLabel")
            value_label = QLabel(value)
            value_label.setWordWrap(True)
            value_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            details.addWidget(label, row, 0, Qt.AlignmentFlag.AlignTop)
            details.addWidget(value_label, row, 1)
        details.setRowStretch(len(rows), 1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(body)
        layout.addWidget(scroll, 1)

        buttons = QHBoxLayout()
        website = QPushButton(self.tr("Открыть сайт dno-it.ru"))
        website.setObjectName("aboutSiteButton")
        website.clicked.connect(lambda: QDesktopServices.openUrl(QUrl("https://dno-it.ru")))
        buttons.addWidget(website)
        licenses = QPushButton(t("Лицензии", "Licenses", "Lizenzen"))
        licenses.setObjectName("aboutLicensesButton")
        def open_licenses():
            candidates = (
                Path(sys.executable).parent / "licenses" if getattr(sys, "frozen", False) else Path(__file__).parent / "licenses" / APP_VERSION,
                Path("/usr/share/licenses/dno-disk-info"),
            )
            for directory in candidates:
                if directory.is_dir():
                    if QDesktopServices.openUrl(QUrl.fromLocalFile(str(directory))):
                        return
                    break
            QMessageBox.information(dialog, licenses.text(), t("Документы лицензий входят в комплект программы.", "License documents are included with the application.", "Die Lizenzdokumente sind im Programmpaket enthalten."))
        licenses.clicked.connect(open_licenses)
        buttons.addWidget(licenses)
        buttons.addStretch()
        close = QPushButton(self.tr("Закрыть"))
        close.setObjectName("primary")
        close.setDefault(True)
        close.clicked.connect(dialog.accept)
        buttons.addWidget(close)
        layout.addLayout(buttons)
        return dialog

    def show_about(self) -> None:
        self._about_dialog().exec()

    def _build_ui(self) -> None:
        root = QWidget()
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(8, 4, 8, 8)
        outer.setSpacing(8)

        self.tabs = DriveStrip()
        outer.addWidget(self.tabs)

        title_row = QHBoxLayout()
        self.previous_button = QPushButton("‹")
        self.previous_button.setFixedWidth(34)
        self.previous_button.clicked.connect(lambda: self.select_drive(self.selected - 1))
        self.next_button = QPushButton("›")
        self.next_button.setFixedWidth(34)
        self.next_button.clicked.connect(lambda: self.select_drive(self.selected + 1))
        self.title = QLabel("Поиск накопителей…")
        self.title.setTextFormat(Qt.TextFormat.PlainText)
        self.title.setObjectName("title")
        self.title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title_row.addWidget(self.previous_button)
        title_row.addWidget(self.title, 1)
        title_row.addWidget(self.next_button)
        outer.addLayout(title_row)

        summary = QHBoxLayout()
        summary.setSpacing(10)
        status_col = QVBoxLayout()
        status_col.setSpacing(5)
        label = QLabel()
        self._bind_text(label, "Техсостояние")
        label.setObjectName("sectionLabel")
        status_col.addWidget(label)
        self.health_label = QLabel("—")
        self.health_label.setObjectName("healthUnknown")
        self.health_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.health_label.setProperty("reading", True)
        self.health_label.setFixedSize(138, 67)
        status_col.addWidget(self.health_label)
        label = QLabel()
        self._bind_text(label, "Температура")
        label.setObjectName("sectionLabel")
        status_col.addSpacing(8)
        status_col.addWidget(label)
        self.temp_label = QLabel("—")
        self.temp_label.setObjectName("tempUnknown")
        self.temp_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.temp_label.setProperty("reading", True)
        self.temp_label.setFixedSize(138, 49)
        status_col.addWidget(self.temp_label)
        self.smart_error = QLabel("")
        self.smart_error.setWordWrap(True)
        self.smart_error.setMaximumWidth(138)
        status_col.addWidget(self.smart_error)
        status_col.addStretch()
        summary.addLayout(status_col)

        self.fields: dict[str, QLineEdit] = {}
        self.field_captions: dict[str, str] = {}
        center = QGridLayout()
        center.setHorizontalSpacing(6)
        center.setVerticalSpacing(5)
        for row, (key, caption) in enumerate([
            ("firmware", "Прошивка"), ("serial", "Серийный номер"),
            ("interface", "Интерфейс"), ("transfer", "Режим передачи"),
            ("mounts", "Разделы /\nточки\nмонтирования"),
            ("standard", "Стандарт"), ("features", "Возможности"),
        ]):
            name = QLabel()
            self._bind_text(name, caption)
            self.field_captions[key] = caption
            name.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            field = QLineEdit()
            field.setReadOnly(True)
            field.setMinimumWidth(135)
            self.fields[key] = field
            center.addWidget(name, row, 0)
            if key == "features":
                feature_row = QHBoxLayout()
                feature_row.setSpacing(4)
                feature_row.addWidget(field,1)
                self.feature_button = QPushButton("…")
                self.feature_button.setFixedWidth(34)
                self.feature_button.clicked.connect(self.show_capabilities)
                self.translatable.append((self.feature_button.setToolTip,"Подробнее о возможностях"))
                self.translatable.append((self.feature_button.setAccessibleName,"Подробнее о возможностях"))
                feature_row.addWidget(self.feature_button)
                center.addLayout(feature_row,row,1)
            else:
                center.addWidget(field, row, 1)
        center.setColumnStretch(1, 1)
        summary.addLayout(center, 3)

        right = QGridLayout()
        right.setHorizontalSpacing(6)
        right.setVerticalSpacing(5)
        for row, (key, caption) in enumerate([
            ("read", "Всего хост-чтений"), ("written", "Всего хост-записей"),
            ("rpm", "Скорость вращения"), ("cycles", "Число включений"),
            ("hours", "Общее время работы"),
        ]):
            name = QLabel()
            self._bind_text(name, caption)
            self.field_captions[key] = caption
            name.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            field = QLineEdit()
            field.setReadOnly(True)
            field.setAlignment(Qt.AlignmentFlag.AlignRight)
            field.setMinimumWidth(96)
            self.fields[key] = field
            right.addWidget(name, row, 0)
            right.addWidget(field, row, 1)
        right.setColumnStretch(1, 1)
        summary.addLayout(right, 2)
        outer.addLayout(summary)

        self.table = QTableWidget(0, 7)
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.verticalHeader().setVisible(False)
        header = self.table.horizontalHeader()
        header.setMinimumSectionSize(24)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        for i in range(3, 7):
            header.setSectionResizeMode(i, QHeaderView.ResizeMode.ResizeToContents)
        self.table.setColumnWidth(0, 28)
        self.table.setColumnWidth(1, 38)
        outer.addWidget(self.table, 1)

    def background_refresh(self):
        default = self.settings.value("monitor/interval",1,type=int)
        skip = []
        for d in self.drives:
            key = identity(d)
            minutes = self.settings.value("device/"+key+"/minutes",0,type=int) or default
            if key in self.last_read and time.monotonic() - self.last_read[key] < minutes*60-10:
                skip.append(d.path)
        self.refresh(background=self.settings.value("monitor/sleep",True,type=bool),skip=skip)

    def start_test(self, drive, kind):
        if self.worker and self.worker.isRunning():
            QMessageBox.information(self,APP_NAME,self.tr("Чтение…"))
            return
        self.refresh(test=(drive,kind))

    def test_result(self,result):
        self.is_loading = False
        self._show_status()
        drive, kind = self.worker.test
        box = QMessageBox(self)
        box.setWindowTitle(self.tr("Самотестирование"))
        box.setTextFormat(Qt.TextFormat.PlainText)
        title = self.tr("Короткий тест" if kind == "short" else "Расширенный тест")
        box.setText(f"{drive.model} ({drive.path}) · {title}")
        code = result.get("code", 0)
        detail = result.get("error") or result.get("message") or ""
        if result.get("ok"):
            box.setIcon(QMessageBox.Icon.Information)
            summary = self.tr("Тест запущен")
        else:
            box.setIcon(QMessageBox.Icon.Warning)
            reason = result.get("block") or ("command" if code & 4 else "failed")
            if "admin rights" in detail.lower():
                reason = "admin"
            summary = self.tr(TEST_HINTS[reason])
            if code:
                summary += f"\nsmartctl · {code}"
        box.setInformativeText(summary + ("\n\n" + detail if detail else ""))
        box.exec()

    def refresh(self, checked=False, *, background=False, skip=(), test=None) -> None:
        if self._quitting or (self.worker and self.worker.isRunning()):
            return
        self.refresh_action.setEnabled(False)
        self.is_loading = True
        self.show_drive()
        self._show_status()
        if self.worker:
            self.worker.deleteLater()
        self.worker = RefreshWorker(self)
        self.worker.background = background
        self.worker.skip = skip
        self.worker.modes = {d.path:d.mode for d in self.drives} if background else {}
        self.worker.test = test
        self.worker.tested.connect(self.test_result)
        self.worker.done.connect(self._loaded)
        self.worker.failed.connect(self._failed)
        self.worker.finished.connect(lambda: self.refresh_action.setEnabled(True))
        self.worker.start()

    def _loaded(self, drives: list[Drive]) -> None:
        self.is_loading = False
        previous_path = self.drives[self.selected].path if self.drives and self.selected < len(self.drives) else ""
        old = {d.path:d for d in self.drives}
        for i,d in enumerate(drives):
            if d.skipped and d.path in old and (not d.serial or old[d.path].serial == d.serial):
                from dataclasses import replace
                drives[i] = replace(old[d.path],skipped=True,error=d.error or old[d.path].error)
                continue
            key = identity(d)
            self.last_read[key] = time.monotonic()
            prefix = "device/"+key+"/"
            warn = self.settings.value(prefix+"warn",0,type=int)
            if warn:
                d.limits = (warn,self.settings.value(prefix+"crit",80,type=int))
        self.drives = drives
        if self.history:
            try:
                changes = self.history.record(drives,self.settings.value("monitor/days",90,type=int))
                if self.tray.isVisible() and changes:
                    self.tray.showMessage(APP_NAME,"\n".join(sign+" "+name for sign,name in changes))
            except sqlite3.Error as exc:
                self.history = None
                QMessageBox.warning(self,APP_NAME,str(exc))
        self.update_tray(drives)
        self.selected = next((i for i, d in enumerate(drives) if d.path == previous_path), 0)
        self._rebuild_tabs()
        self._rebuild_disk_menu()
        self.show_drive()
        self._show_status()
        if not self._quitting:
            self._notify_alerts(drives)

    def update_tray(self,drives):
        measured = [d for d in drives if d.temperature is not None]
        if not measured:
            self.tray.setIcon(self.windowIcon())
            self.tray.setToolTip(APP_NAME)
            return
        hottest = max(measured,key=lambda d:d.temperature)
        image = QPixmap(64,64)
        image.fill(QColor(COLORS[temperature_state(hottest)]))
        painter = QPainter(image)
        painter.setPen(QColor("#111820"))
        font = painter.font()
        font.setPixelSize(34 if hottest.temperature >= 100 else 44)
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(image.rect(),Qt.AlignmentFlag.AlignCenter,str(hottest.temperature))
        painter.end()
        self.tray.setIcon(QIcon(image))
        self.tray.setToolTip("\n".join(f"{d.model or d.path} · {d.temperature} °C" for d in measured))

    def _show_status(self) -> None:
        caption = "Чтение…" if self.is_loading else "Диски: {count}"
        self.header_status.setText(self.tr(caption).format(count=len(self.drives)))
        self._arrange_header()
        if self.is_loading:
            message = self.tr("Чтение данных накопителей…")
        elif self.drives:
            errors = [f"{drive.path}: {self.tr(drive.error)}" for drive in self.drives if drive.error and not drive.usb_no_smart]
            message = " | ".join(errors) or self.tr("Найдено накопителей: {count}").format(count=len(self.drives))
            if can_elevate():
                message += "   ·   " + self.tr("Ограниченный доступ к SMART")
        else:
            message = self.tr("Накопители не обнаружены")
        self.statusBar().showMessage(message)

    def _failed(self, message: str) -> None:
        self.is_loading = False
        self.show_drive()
        self.statusBar().showMessage(message)
        if self.isVisible() and not self._quitting:
            QMessageBox.warning(self, self.tr("Ошибка обновления"), message)

    def _rebuild_tabs(self) -> None:
        strip = self.tabs
        for button, text in ((strip.left, "Диски слева"), (strip.right, "Диски справа")):
            button.setToolTip(self.tr(text))
            button.setAccessibleName(self.tr(text))
        for card in strip.cards:
            card.hide()
            card.deleteLater()
        strip.cards.clear()
        for index, drive in enumerate(self.drives):
            label = self.tr("SMART недоступен" if drive.usb_no_smart else HEALTH_TEXT[drive.health])
            temp = f"{drive.temperature} °C" if drive.temperature is not None else "— °C"
            location = ", ".join(drive.mounts[:2]) if drive.mounts else drive.path
            card = QPushButton(strip)
            card.heading = f"●  {label}"
            card.location = location
            card.setToolTip(f"{drive.model or drive.path} · {location}")
            card.setObjectName("driveCard")
            card.setCheckable(True)
            card.setStyleSheet(f"QPushButton#driveCard {{ color: {COLORS[drive.health]}; }}")
            card.ensurePolished()
            card.badge = None
            extra = 0
            if not drive.usb_no_smart:
                badge = QLabel(temp, card)
                badge.setObjectName("temp" + temperature_state(drive).capitalize())
                badge.setProperty("badge", True)
                badge.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
                badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
                badge.ensurePolished()
                badge.setFixedSize(badge.fontMetrics().horizontalAdvance(temp) + 10, 20)
                card.badge = badge
                extra = badge.width()
                card.setAccessibleName(f"{label} · {temp} · {location}")
            card.compact_width = max(118, card.fontMetrics().horizontalAdvance(card.heading) + 20 + extra)
            card.clicked.connect(lambda _=False, i=index: self.select_drive(i))
            strip.cards.append(card)
        reveal = strip.selected != self.selected
        strip.selected = self.selected
        strip.arrange(reveal=reveal)

    def _rebuild_disk_menu(self) -> None:
        self.disk_menu.clear()
        for index, drive in enumerate(self.drives):
            action = self.disk_menu.addAction(f"({index + 1}) {drive.model or drive.path} : {format_size(drive.size)} [{drive.path}]")
            action.setCheckable(True)
            action.setChecked(index == self.selected)
            action.triggered.connect(lambda _=False, i=index: self.select_drive(i))

    def select_drive(self, index: int) -> None:
        if 0 <= index < len(self.drives):
            self.selected = index
            self.tabs.selected = index
            self.tabs.arrange(reveal=True)
            self.show_drive()
            self._rebuild_disk_menu()

    @staticmethod
    def _number(value: int | None, suffix: str) -> str:
        return f"{value} {suffix}" if value is not None else "—"

    def show_drive(self) -> None:
        drive = self.drives[self.selected] if self.drives else None
        for index, card in enumerate(self.tabs.cards):
            card.setChecked(index == self.selected)
        self.previous_button.setEnabled(bool(drive and self.selected > 0))
        self.next_button.setEnabled(bool(drive and self.selected < len(self.drives) - 1))
        if drive:
            self.title.setText(f"{drive.model or drive.path} : {format_size(drive.size)}")
        else:
            self.title.setText(self.tr("Поиск накопителей…" if self.is_loading else "Накопители не обнаружены"))
        self.feature_button.setEnabled(bool(drive))
        self.title.setToolTip(f"{drive.size:,} {self.tr('байт')}".replace(",", " ") if drive and drive.size else "")
        health = drive.health if drive else "unknown"
        percent = f"\n{drive.health_percent} %" if drive and drive.health_percent is not None else ""
        status = "SMART недоступен" if drive and drive.usb_no_smart else HEALTH_TEXT[health]
        self.health_label.setText(self.tr(status).replace("SMART ", "SMART\n") + percent)
        self.health_label.setObjectName("health" + health.capitalize())
        temperature = drive.temperature if drive else None
        temp_state = temperature_state(drive)
        self.temp_label.setText(f"{temperature} °C" if temperature is not None else "—")
        if drive is not None:
            warning, critical = temperature_limits(drive)
            self.temp_label.setToolTip(self.tr("Жарко от {warning} °C, критично от {critical} °C").format(
                warning=warning, critical=critical,
            ))
        else:
            self.temp_label.setToolTip("")
        self.temp_label.setObjectName("temp" + temp_state.capitalize())
        # Qt recomputes selectors when the dynamic object name changes.
        for widget in (self.health_label, self.temp_label):
            widget.style().unpolish(widget)
            widget.style().polish(widget)
        details = []
        warning = False
        if drive:
            if drive.error:
                details.append(self.tr(drive.error))
                warning = not drive.usb_no_smart
            for attr in drive.attributes:
                if attr.alarm:
                    details.append(f"{attr.number:02X} {self.tr(attr.name)} ({format_raw(attr.raw,False)})")
                    warning = True
                elif attr.number == 199 and drive.crc_total:
                    text = self.tr("C7 · Всего ошибок связи: {n}").format(n=drive.crc_total)
                    if drive.crc_delta:
                        text += f" (+{drive.crc_delta})"
                        warning = True
                    details.append(text)
        detail = "\n".join(details)
        color = "#f4b583" if warning else COLORS["unknown"]
        self.smart_error.setStyleSheet(f"color: {color}; font-size: 11px;")
        self.smart_error.setTextFormat(Qt.TextFormat.PlainText)
        self.smart_error.setText(detail)
        self.smart_error.setToolTip(detail)
        self.smart_error.setVisible(bool(detail))
        values = {
            "firmware": drive.firmware if drive else "", "serial": drive.serial if drive else "",
            "interface": drive.interface if drive else "", "transfer": drive.transfer if drive else "",
            "mounts": ", ".join(drive.mounts) if drive else "", "standard": drive.standard if drive else "",
            "features": drive.features if drive else "",
            "read": format_host_total(drive.read_gb) if drive else "—",
            "written": format_host_total(drive.written_gb) if drive else "—",
            "rpm": (f"{drive.rpm} {self.tr('об/мин')}" if drive.rpm else "---- (SSD)" if drive.rpm == 0 or drive.nvme else "—") if drive else "—",
            "cycles": self._number(drive.cycles, self.tr("раз")) if drive else "—",
            "hours": self._number(drive.hours, self.tr("ч")) if drive else "—",
        }
        for key, field in self.fields.items():
            value = values.get(key) or "—"
            field.setText(value)
            hint = value if value != "—" else ""
            if drive and key == "features":
                hint = self.tr(drive.error) if drive.usb_no_smart else "\n".join(self.capability_lines(drive))
                if drive.limited:
                    hint += "\n\n" + self.tr(LIMITED)
            elif drive and key in ("rpm","transfer","standard") and not hint and drive.limited:
                hint = self.tr(LIMITED)
            elif drive and key == "transfer" and hint:
                hint = self.tr("Текущий режим и максимум интерфейса") + "\n" + hint
            field.setToolTip(hint)
            field.setCursorPosition(0)
        self._fill_table(drive)

    def _fill_table(self, drive: Drive | None) -> None:
        self.table.setRowCount(0)
        nvme = bool(drive and drive.nvme)
        for column in (3, 4, 5):
            self.table.setColumnHidden(column, nvme)
        if not drive:
            return
        self.table.setRowCount(len(drive.attributes))
        for row, attr in enumerate(drive.attributes):
            dot = QTableWidgetItem("●")
            state = "bad" if attr.alarm else "good"
            if attr.number == 199 and drive.crc_total and not attr.alarm:
                state = "caution" if drive.crc_delta else "unknown"
            dot.setForeground(QColor(COLORS[state]))
            dot.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            cells = [dot, QTableWidgetItem(f"{attr.number:02X}"), QTableWidgetItem(self.tr(attr.name))]
            for value in (attr.current, attr.worst, attr.threshold):
                cells.append(QTableWidgetItem(str(value) if value is not None else "—"))
            cells.append(QTableWidgetItem(format_raw(attr.raw, self.hex_mode)))
            for column, item in enumerate(cells):
                if column >= 3:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.table.setItem(row, column, item)
        self.table.resizeRowsToContents()

    def _set_hex(self, checked: bool) -> None:
        self.hex_mode = checked
        self._fill_table(self.drives[self.selected] if self.drives else None)

    def report_lines(self):
        if not self.drives:
            return
        drive = self.drives[self.selected]
        lines = [
            self.title.text(),
            f"{self.tr('Устройство')}: {drive.path}",
            f"{self.tr('Техсостояние')}: {self.health_label.text().replace(chr(10), ' ')}",
            f"{self.tr('Температура')}: {self.temp_label.text()}",
        ]
        if self.smart_error.text():
            lines.append(self.smart_error.text())
        for key, field in self.fields.items():
            caption = self.tr(self.field_captions[key]).replace("\n", " ")
            lines.append(f"{caption}: {field.text()}")
        if drive.capabilities and not drive.usb_no_smart:
            lines += ["",self.tr("Возможности накопителя"),*self.capability_lines(drive)]
        if drive.limited:
            lines.append(self.tr(LIMITED))
        lines += ["", "S.M.A.R.T.:"]
        lines += [f"{attr.number:02X}  {self.tr(attr.name)}: {format_raw(attr.raw, self.hex_mode)}"
                  for attr in drive.attributes]
        lines.extend(" · ".join(map(str,row)) for row in drive.tests)
        return lines

    def copy_report(self):
        if not self.drives:
            return
        QApplication.clipboard().setText("\n".join(self.report_lines()))
        self.statusBar().showMessage(self.tr("Отчёт скопирован в буфер обмена"), 4000)

    def _quit_application(self) -> None:
        self._quitting = True
        self.monitor_timer.stop()
        self.close()

    def closeEvent(self, event) -> None:
        if not self._quitting and self.tray.isVisible() and self.settings.value("monitor/closeToTray", True, type=bool):
            self.hide()
            event.ignore()
            return
        # QThread must finish before its parent window can be destroyed.
        self._quitting = True
        self.monitor_timer.stop()
        if self.worker and self.worker.isRunning():
            event.ignore()
            if not self._closing:
                self._closing = True
                self.statusBar().showMessage(self.tr("Завершение чтения данных…"))
                self.worker.finished.connect(self.close)
        else:
            self.tray.hide()
            event.accept()
            QTimer.singleShot(0, QApplication.instance().quit)


def request_startup_access(args):
    # The elevated process already has administrator privileges. Cancellation
    # continues in the original process without retrying on each refresh.
    if "--check" in args or "--about-check" in args or not can_elevate():
        return False
    return restart_elevated(tray="--tray" in args)


def main() -> int:
    if request_startup_access(sys.argv[1:]):
        return 0
    check = "--check" in sys.argv
    about_check = "--about-check" in sys.argv
    check_settings = None
    if check or about_check:
        import tempfile
        check_settings = tempfile.TemporaryDirectory(prefix="DNO-check-")
        QSettings.setDefaultFormat(QSettings.Format.IniFormat)
        QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, check_settings.name)
        QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.SystemScope, check_settings.name)
        os.environ["QT_QPA_PLATFORM"]="offscreen"
        QStandardPaths.setTestModeEnabled(True)
    start_in_tray = "--tray" in sys.argv[1:]
    app = QApplication([arg for arg in sys.argv if arg != "--tray"])
    app.setApplicationName("DNO-Check" if check or about_check else APP_NAME)
    app.setDesktopFileName("dno-driveinfo")
    app.setApplicationDisplayName(APP_NAME)
    app.setWindowIcon(QIcon(str(artwork("dno-driveinfo.svg"))))
    if about_check:
        MainWindow.refresh = lambda *args, **kwargs: None
        if os.name == "nt":
            from PySide6.QtGui import QFont, QFontDatabase
            QFontDatabase.addApplicationFont(str(Path(os.environ["WINDIR"]) / "Fonts/segoeui.ttf"))
            QFontDatabase.addApplicationFont(str(Path(os.environ["WINDIR"]) / "Fonts/segoeuib.ttf"))
            app.setFont(QFont("Segoe UI", 10))
    window = MainWindow()
    if about_check:
        window.tray.hide()
        output = Path(sys.argv[sys.argv.index("--about-check") + 1])
        for lang in LANGUAGES:
            window.language = lang
            dialog = window._about_dialog()
            dialog.show()
            app.processEvents()
            if any(dialog.findChild(QLabel, key).pixmap().isNull() for key in ("aboutAppIcon", "aboutBrandLogo")):
                return 2
            if not all(dialog.findChild(QPushButton, key).isVisible() for key in ("aboutSiteButton", "aboutLicensesButton")):
                return 2
            if lang == "ru" and not dialog.grab().save(str(output)):
                return 3
            dialog.close()
        return 0
    if check:
        window.tray.hide()
        QTimer.singleShot(100000,lambda:app.exit(3))
        def finish():
            if window.worker.isRunning() or window.is_loading:
                QTimer.singleShot(100,finish)
                return
            app.exit(0 if window.drives and window.history and not app.windowIcon().isNull() else 2)
        QTimer.singleShot(100,finish)
    elif not (start_in_tray and window.tray.isVisible()):
        window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
