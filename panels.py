"""Per-device monitoring, history and diagnostics panels."""
import json
import sys
import os
from pathlib import Path
from qt import *
from drive_info import temperature_limits
from history import identity, report, stamp


def chart(rows, metric):
    canvas = QPixmap(740, 152)
    canvas.fill(QColor("#161d27"))
    points = [(row[0], row[metric]) for row in rows if row[metric] is not None]
    if not points:
        return canvas
    p = QPainter(canvas)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    low = min(v for _, v in points) - 1
    high = max(v for _, v in points) + 1
    start, end = points[0][0], points[-1][0]
    for i in range(3):
        y = 12 + i * 54
        p.setPen(QColor("#324358"))
        p.drawLine(50, y, 726, y)
        p.setPen(QColor("#aec4dd"))
        p.drawText(8, y+5, f"{high-i*(high-low)/2:g}")
    p.drawText(50, 143, stamp(start))
    p.drawText(586, 143, stamp(end))
    p.setPen(QPen(QColor("#55b9ff" if metric == 1 else "#59d9ad"), 2))
    last = None
    for t, value in points:
        pos = (50 + int(676*(t-start)/max(1,end-start)), 120 - int(108*(value-low)/(high-low)))
        if last:
            p.drawLine(*last, *pos)
        else:
            p.drawEllipse(*pos, 4, 4)
        last = pos
    p.end()
    return canvas


def grid(headers):
    table = QTableWidget(0,len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.verticalHeader().hide()
    table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
    return table


def fill(table, rows):
    table.setRowCount(len(rows))
    for i, row in enumerate(rows):
        for j, value in enumerate(row):
            table.setItem(i,j,QTableWidgetItem("—" if value is None else str(value)))


TEST_HINTS = {
    "admin": "Для самотестирования нужны права администратора. Откройте программу от имени администратора и выберите диск заново.",
    "unsupported": "Накопитель или контроллер не поддерживает самотестирование.",
    "running": "Самотест уже выполняется. Обновите данные по F5 позже.",
    "identity": "Нет серийного номера для проверки устройства. Запуск теста недоступен.",
    "command": "Запуск теста не подтверждён. Ошибка команды SMART или контрольной суммы данных.",
    "failed": "Не удалось подтвердить запуск теста.",
}


def can_elevate():
    if os.name != "nt" or not getattr(sys, "frozen", False):
        return False
    import ctypes
    return not ctypes.windll.shell32.IsUserAnAdmin()


def restart_elevated(tray=False):
    import ctypes
    launch = ctypes.windll.shell32.ShellExecuteW
    launch.restype = ctypes.c_ssize_t
    options = "--tray" if tray else None
    return (launch(None, "runas", sys.executable, options, str(Path(sys.executable).parent), 1) or 0) > 32


FEATURE_INFO = {
    "S.M.A.R.T.": "Самодиагностика и контроль состояния диска",
    "APM": "Управление энергопотреблением",
    "AAM": "Регулировка шума при перемещении головок",
    "NCQ": "Оптимизация очереди команд",
    "TRIM": "Передача диску списка свободных блоков",
    "DevSleep": "Режим глубокого сна устройства",
    "Write Cache": "Кэширование записи",
    "Read Ahead": "Упреждающее чтение",
    "Self-test": "Встроенная проверка накопителя",
    "DSM": "Управление диапазонами блоков NVMe",
    "Write Zeroes": "Заполнение блоков нулями",
    "Compare": "Сравнение данных с содержимым блоков",
    "Verify": "Проверка целостности блоков",
    "FW Download": "Загрузка микропрограммы в контроллер",
}
LIMITED = "Windows ограничила доступ. Для полного опроса откройте «Сервис» и перезапустите программу от имени администратора."


class Panels:
    def elevate_app(self):
        if restart_elevated():
            self._quit_application()

    def capability_lines(self, drive):
        return [f"{name} — {self.tr(FEATURE_INFO[name])} · {self.tr(state)}"
                for name, state in drive.capabilities.items()]

    def show_capabilities(self):
        d = self.selected_disk()
        if not d:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(self.tr("Возможности накопителя"))
        dialog.resize(720,460)
        layout = QVBoxLayout(dialog)
        title = QLabel(f"{d.model or d.path}   ·   {d.interface}")
        title.setTextFormat(Qt.TextFormat.PlainText)
        title.setObjectName("aboutName")
        layout.addWidget(title)
        if d.capabilities and not d.usb_no_smart:
            table = grid([self.tr("Функция"), self.tr("Состояние"), self.tr("Назначение")])
            table.horizontalHeader().setSectionResizeMode(0,QHeaderView.ResizeMode.ResizeToContents)
            table.horizontalHeader().setSectionResizeMode(1,QHeaderView.ResizeMode.ResizeToContents)
            table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
            fill(table,[(k,self.tr(v),self.tr(FEATURE_INFO[k])) for k,v in d.capabilities.items()])
            for i,state in enumerate(d.capabilities.values()):
                shade = {"Включено":"#73dfb0","Поддерживается":"#79c5ff","Выключено":"#e7bf74"}.get(state,"#a7b4bd")
                table.item(i,1).setForeground(QColor(shade))
            table.resizeRowsToContents()
            layout.addWidget(table)
        else:
            layout.addWidget(QLabel(self.tr(d.error or "Накопитель не сообщил о поддержке функций.")))
        if d.limited:
            hint = QLabel(self.tr(LIMITED))
            hint.setWordWrap(True)
            layout.addWidget(hint)
        bar = QHBoxLayout()
        if d.limited and can_elevate():
            button = QPushButton(self.tr("Перезапустить от имени администратора"))
            button.clicked.connect(lambda: (dialog.accept(), self.elevate_app()))
            bar.addWidget(button)
        bar.addStretch()
        close = QPushButton(self.tr("Закрыть"))
        close.clicked.connect(dialog.accept)
        bar.addWidget(close)
        layout.addLayout(bar)
        dialog.exec()

    def selected_disk(self):
        if not self.drives:
            QMessageBox.information(self, "DNO.Disk Info", self.tr("Накопители не обнаружены"))
            return None
        return self.drives[self.selected]

    def disk_settings(self):
        d = self.selected_disk()
        if not d:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(d.model or d.path)
        layout = QGridLayout(dialog)
        prefix = "device/" + identity(d) + "/"
        custom = QCheckBox(self.tr("Свои пороги температуры"))
        custom.setChecked(bool(d.limits))
        layout.addWidget(custom,0,0,1,2)
        boxes = []
        for i, (name, value) in enumerate(zip(("Предупреждение", "Критично"), temperature_limits(d)),1):
            box = QSpinBox()
            box.setRange(1,110)
            box.setSuffix(" °C")
            box.setValue(value)
            box.setEnabled(custom.isChecked())
            custom.toggled.connect(box.setEnabled)
            layout.addWidget(QLabel(self.tr(name)), i,0)
            layout.addWidget(box,i,1)
            boxes.append(box)
        interval = QComboBox()
        for n in (0,1,2,5,10,15,30,60):
            interval.addItem(self.tr("{count} мин").format(count=n) if n else self.tr("Общий интервал"),n)
        interval.setCurrentIndex(max(0,interval.findData(self.settings.value(prefix+"minutes",0,type=int))))
        layout.addWidget(QLabel(self.tr("Интервал фоновой проверки")),3,0)
        layout.addWidget(interval,3,1)
        save = QPushButton(self.tr("Сохранить"))
        save.clicked.connect(dialog.accept)
        layout.addWidget(save,4,0,1,2)
        while dialog.exec():
            warn, crit = (b.value() for b in boxes)
            if custom.isChecked() and warn >= crit:
                QMessageBox.warning(self, "°C", self.tr("Предупреждение") + " < " + self.tr("Критично"))
                continue
            self.settings.setValue(prefix+"minutes",interval.currentData())
            self.settings.setValue(prefix+"warn",warn if custom.isChecked() else 0)
            self.settings.setValue(prefix+"crit",crit)
            d.limits = (warn,crit) if custom.isChecked() else None
            self._set_monitor_interval(self.settings.value("monitor/interval",1,type=int))
            self._rebuild_tabs()
            self.show_drive()
            self.update_tray(self.drives)
            break

    def show_history(self):
        d = self.selected_disk()
        if not d or not self.history:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(self.tr("История и графики") + " · " + (d.model or d.path))
        layout = QVBoxLayout(dialog)
        bar = QHBoxLayout()
        metric, period = QComboBox(), QComboBox()
        metric.addItems([self.tr("Температура")+" · °C", self.tr("Остаток ресурса")+" · %"])
        for n in (1,7,30,90,365):
            period.addItem(self.tr("{n} дн.").format(n=n),n)
        bar.addWidget(metric,1)
        bar.addWidget(period)
        layout.addLayout(bar)
        graph = QLabel()
        layout.addWidget(graph)
        layout.addWidget(QLabel(self.tr("Сравнить замеры")))
        selectors = QHBoxLayout()
        a,b = QComboBox(),QComboBox()
        selectors.addWidget(a)
        selectors.addWidget(b)
        layout.addLayout(selectors)
        comparison = grid(["ID", "A", "B", "Δ"])
        layout.addWidget(comparison)
        events = grid([self.tr("Время"),self.tr("Событие")])
        events.setMaximumHeight(126)
        layout.addWidget(events)
        rows = []

        def compare():
            if min(a.currentIndex(),b.currentIndex()) < 0:
                return
            def values(index):
                row = rows[index]
                return {"°C":row[1], "%":row[2], **json.loads(row[4] or "{}")}
            left, right = values(a.currentData()),values(b.currentData())
            data = []
            for key in dict.fromkeys([*left,*right]):
                x,y = left.get(key), right.get(key)
                data.append((key,x,y,y-x if None not in (x,y) else None))
            fill(comparison,data)

        def reload():
            rows[:] = self.history.rows(identity(d), period.currentData())
            graph.setPixmap(chart(rows,metric.currentIndex()+1))
            fill(events,[(stamp(r[0]),r[6]) for r in reversed(rows) if r[6]][:500])
            for box in (a,b):
                box.blockSignals(True)
                box.clear()
                stride = max(1,len(rows)//5000)
                for i,row in enumerate(rows):
                    if row[3] and (i % stride == 0 or i == len(rows)-1 or row[6]):
                        box.addItem(stamp(row[0]),i)
                box.blockSignals(False)
            comparison.setRowCount(0)
            b.setCurrentIndex(b.count()-1)
            compare()
        period.currentIndexChanged.connect(reload)
        metric.currentIndexChanged.connect(lambda: graph.setPixmap(chart(rows,metric.currentIndex()+1)))
        a.currentIndexChanged.connect(compare)
        b.currentIndexChanged.connect(compare)
        reload()
        dialog.exec()

    def diagnostics(self):
        d = self.selected_disk()
        if not d:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(self.tr("Самотестирование") + " · " + (d.model or d.path))
        dialog.resize(690,340)
        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel(self.tr("Журнал самотестирования накопителя")))
        table = grid([self.tr("ч"),self.tr("Тип"),self.tr("Результат")])
        log = list(d.tests)
        if self.history:
            for row in self.history.tests(identity(d)):
                for test in json.loads(row[0]):
                    if test not in log:
                        log.append(test)
        fill(table,log)
        layout.addWidget(table)
        block = d.test_block or ("failed" if d.error else "" if d.serial else "identity")
        if block:
            hint = QLabel(self.tr(d.error) if block == "failed" else self.tr(TEST_HINTS[block]))
            hint.setTextFormat(Qt.TextFormat.PlainText)
            hint.setWordWrap(True)
            layout.addWidget(hint)
        if block in ("", "admin") and can_elevate():
            elevate = QPushButton(self.tr("Перезапустить от имени администратора"))
            def restart():
                if restart_elevated():
                    dialog.accept()
                    self._quit_application()
            elevate.clicked.connect(restart)
            layout.addWidget(elevate)
        bar = QHBoxLayout()
        def start(kind, label):
            if QMessageBox.question(dialog,label,(d.model or d.path)+" · "+label+"?") == QMessageBox.StandardButton.Yes:
                dialog.accept()
                self.start_test(d,kind)
        for k,name in (("short","Короткий тест"),("long","Расширенный тест")):
            button = QPushButton(self.tr(name))
            button.setEnabled(not block)
            button.clicked.connect(lambda checked=False,kind=k,label=self.tr(name):start(kind,label))
            bar.addWidget(button)
        layout.addLayout(bar)
        dialog.exec()

    def save_report(self):
        if not self.selected_disk():
            return
        path, selected = QFileDialog.getSaveFileName(self,self.tr("Сохранить отчёт"),"DNO-Disk",
                                                       "TXT (*.txt);;CSV (*.csv);;HTML (*.html)")
        if path:
            kind = selected.split()[0].lower()
            if not path.lower().endswith("."+kind):
                path += "."+kind
            try:
                Path(path).write_text(report(self.report_lines(),kind),encoding="utf-8-sig")
            except OSError as exc:
                QMessageBox.warning(self,"DNO.Disk Info",str(exc))
