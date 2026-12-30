"""Offscreen UI integration check. Never initiates a disk self-test."""
import os
os.environ["QT_QPA_PLATFORM"]="offscreen"
import sys
import tempfile
import app
from qt import QApplication, QTimer, QDialog, QStandardPaths, QSettings
from drive_info import Drive,apply_smart

_test_settings=tempfile.TemporaryDirectory(prefix="DNO-smoke-")
QSettings.setDefaultFormat(QSettings.Format.IniFormat)
QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, _test_settings.name)
QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.SystemScope, _test_settings.name)
q=QApplication([])
QStandardPaths.setTestModeEnabled(True)
q.setApplicationName("DNO-smoke")
app.MainWindow.refresh=lambda *args,**kwargs: None
w=app.MainWindow()
w.setWindowIcon(app.QIcon(str(app.artwork("dno-driveinfo.svg"))))
available = w.screen().availableGeometry()
assert (w.width(), w.height()) == (min(722, available.width()), min(994, available.height()))
w.show()
w.tray.hide()
q.processEvents()
for temp in [33,37,41]:
    d=apply_smart(Drive("/dev/sda",model="Example SATA SSD",serial="example"),{
        "smart_status":{"passed":True},"temperature":{"current":temp},
        "ata_smart_attributes":{"table":[{"id":194,"raw":{"value":temp}}]}})
    w._loaded([d,Drive("/dev/sdb")])
w.select_drive(1)
w.select_drive(0)
assert w.table.rowCount()==1
assert w.history and len(w.history.rows(app.identity(d),1))>=3
assert "41" in str(w.report_lines())
disks = [Drive(f"/dev/sd{i}",model="Example",health="good",temperature=36,mounts=[f"{letter}:"])
         for i,letter in enumerate("GECDFHIJ")]
w.resize(800,700)
w._loaded(disks)
q.processEvents()
strip=w.tabs
assert strip.left.isVisible() and not strip.left.isEnabled()
assert strip.right.isEnabled() and not strip.cards[-1].isVisible()
for _ in range(len(disks)):
    if not strip.right.isEnabled():
        break
    strip.right.click()
assert strip.cards[-1].isVisible() and w.selected == 0
w._loaded(disks)
assert strip.cards[-1].isVisible()
for _ in range(len(disks)):
    if not strip.left.isEnabled():
        break
    strip.left.click()
assert strip.cards[0].isVisible()
w.select_drive(len(disks)-1)
assert strip.cards[-1].isVisible() and not strip.right.isEnabled()
w.resize(2400,760)
q.processEvents()
assert strip.left.isHidden() and strip.right.isHidden()
assert all(c.isVisible() and c.width() == c.compact_width for c in strip.cards)
w.resize(720,760)
q.processEvents()
assert strip.cards[-1].isVisible()
assert all(strip.rect().contains(c.geometry()) for c in strip.cards if c.isVisible())
usb=Drive("/dev/pd4",usb_no_smart=True,error="Не удалось получить данные SMART через USB.")
w._loaded([usb])
assert "SMART" in w.health_label.text() and "USB" in w.smart_error.text()
assert not w.tabs.left.isVisible()
assert w.tabs.cards[0].badge is None
for temp, state in [(None,"Unknown"),(35,"Good"),(57,"Caution"),(75,"Bad")]:
    w._loaded([Drive("/dev/sda",health="good",temperature=temp,limits=(55,70))])
    card=w.tabs.cards[0]
    assert card.badge.objectName()==w.temp_label.objectName()=="temp"+state
    assert w.health_label.objectName()=="healthGood"
    assert card.rect().contains(card.badge.geometry())
w._loaded(disks)
for lang in ["ru","en","de"]:
    w.language=lang
    w._retranslate()
    for handler in [w.disk_settings,w.show_capabilities,w.show_history,w.diagnostics,w.show_monitor_settings,w.show_about]:
        QTimer.singleShot(60,lambda: q.activeModalWidget().reject())
        handler()
w._quit_application()
print("UI OK")
