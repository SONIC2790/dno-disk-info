"""Disk discovery and SMART normalization for Windows and Linux."""
from __future__ import annotations

import json
import select
from pathlib import Path
from backend import smart as query_smart, windows_disks
import os
import shutil
import subprocess
import atexit
from dataclasses import dataclass, field
from typing import Any


NVME_NAMES = {
    "critical_warning": (0x01, "Критическое предупреждение"),
    "temperature": (0x02, "Составная температура"),
    "available_spare": (0x03, "Доступный запас"),
    "available_spare_threshold": (0x04, "Порог доступного запаса"),
    "percentage_used": (0x05, "Процент использования"),
    "data_units_read": (0x06, "Единицы данных — чтение"),
    "data_units_written": (0x07, "Единицы данных — запись"),
    "host_reads": (0x08, "Команды хост-чтения"),
    "host_writes": (0x09, "Команды хост-записи"),
    "controller_busy_time": (0x0A, "Время работы контроллера"),
    "power_cycles": (0x0B, "Включения/отключения"),
    "power_on_hours": (0x0C, "Часы работы"),
    "unsafe_shutdowns": (0x0D, "Небезопасные отключения"),
    "media_errors": (0x0E, "Ошибки целостности носителя и данных"),
    "num_err_log_entries": (0x0F, "Записи в журнале ошибок"),
    "warning_temp_time": (0x10, "Время при предупреждающей температуре"),
    "critical_comp_time": (0x11, "Время при критической температуре"),
}

SATA_NAMES = {
    1: "Ошибки чтения", 3: "Время раскрутки", 4: "Запуски/остановки",
    5: "Переназначенные сектора", 7: "Ошибки позиционирования",
    9: "Часы работы", 10: "Повторные попытки раскрутки",
    12: "Число включений", 184: "Ошибки сквозного канала",
    187: "Неисправимые ошибки", 188: "Тайм-аут команды",
    190: "Температура воздушного потока", 194: "Температура",
    196: "События переназначения", 197: "Нестабильные сектора",
    198: "Неисправимые сектора", 199: "Ошибки интерфейса UDMA",
    202: "Остаток ресурса", 231: "Остаток ресурса",
    233: "Износ носителя", 241: "Всего хост-записей",
    242: "Всего хост-чтений",
}


@dataclass
class Attribute:
    number: int
    name: str
    raw: int | None
    current: int | None = None
    worst: int | None = None
    threshold: int | None = None
    alarm: bool = False


@dataclass
class Drive:
    path: str
    size: int = 0
    model: str = ""
    serial: str = ""
    firmware: str = ""
    interface: str = ""
    device_type: str = ""
    transfer: str = ""
    mounts: list[str] = field(default_factory=list)
    standard: str = ""
    features: str = ""
    capabilities: dict = field(default_factory=dict)
    limited: bool = False
    read_gb: float | None = None
    written_gb: float | None = None
    rpm: int | None = None
    cycles: int | None = None
    hours: int | None = None
    temperature: int | None = None
    temperature_trip: int | None = None
    health_percent: int | None = None
    health: str = "unknown"  # good, caution, bad, unknown
    nvme: bool = False
    attributes: list[Attribute] = field(default_factory=list)
    error: str = ""
    limits: tuple | None = None
    tests: list = field(default_factory=list)
    mode: str | None = None
    skipped: bool = False
    test_block: str = ""
    usb_no_smart: bool = False
    crc_total: int | None = None
    crc_delta: int = 0


def _integer(value: Any) -> int | None:
    """Accept smartctl's integers and decimal strings, but never invent zero."""
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        return None
    try:
        return int(value)
    except ValueError:
        return None


def _object(value: Any) -> dict[str, Any]:
    """Normalize optional JSON objects; smartctl versions may emit null or scalars."""
    return value if isinstance(value, dict) else {}


def _mounts(node: dict[str, Any]) -> list[str]:
    found: list[str] = []
    for mount in node.get("mountpoints") or [node.get("mountpoint")]:
        if mount and mount not in found:
            found.append(mount)
    for child in node.get("children") or []:
        for mount in _mounts(child):
            if mount not in found:
                found.append(mount)
    return found


def parse_lsblk(data: dict[str, Any]) -> list[Drive]:
    drives = []
    for node in data.get("blockdevices", []):
        if node.get("type") != "disk":
            continue
        path = node.get("path") or ("/dev/" + str(node.get("name", "")))
        if not path.startswith("/dev/"):
            continue
        drives.append(Drive(path=path, size=_integer(node.get("size")) or 0,
                            model=(node.get("model") or "").strip(),
                            interface=(node.get("tran") or "").upper(),
                            device_type=(node.get("tran") or "").lower(),
                            serial=(node.get("serial") or "").strip(), mounts=_mounts(node)))
    return drives


def _raw_value(attribute: dict[str, Any]) -> int | None:
    raw = attribute.get("raw", {})
    if isinstance(raw, dict):
        return _integer(raw.get("value"))
    return _integer(raw)


def read_capabilities(drive, data):
    """Distinguish support from current enablement and missing fields."""
    caps = {}
    def add(key, supported, enabled=None):
        if supported is True:
            caps[key] = "Включено" if enabled is True else "Выключено" if enabled is False else "Поддерживается"
        else:
            caps[key] = "Не поддерживается" if supported is False else "Нет данных"

    smart = _object(data.get("smart_support"))
    add("S.M.A.R.T.", bool(data.get("smart_status")) or smart.get("available"), smart.get("enabled"))
    if drive.nvme:
        admin = _object(data.get("nvme_optional_admin_commands"))
        nvm = _object(data.get("nvme_optional_nvm_commands"))
        for key, name in (("DSM","dataset_management"),("Write Zeroes","write_zeroes"),
                          ("Compare","compare"),("Verify","verify")):
            add(key, nvm.get(name))
        add("Self-test", admin.get("self_test"))
        add("FW Download", admin.get("firmware_download"))
    elif data.get("ata_smart_attributes") or _object(data.get("device")).get("protocol") == "ATA" or drive.interface in ("ATA","SATA"):
        words = _object(data.get("_identify")) if not drive.limited else {}
        def flag(word, bit):
            value = words.get(str(word))
            if value is None or value == 0xffff or (word in (76,78,79) and not value):
                return None
            if word in (82,83) and (words.get("83",0) & 0xc000) != 0x4000:
                return None
            if word in (85,86) and (words.get("87",0) & 0xc000) != 0x4000:
                return None
            return bool(value & (1 << bit))
        add("APM",flag(83,3),flag(86,3))
        add("AAM",flag(83,9),flag(86,9))
        add("NCQ",flag(76,8))
        trim = _object(data.get("trim")).get("supported")
        add("TRIM", None if drive.limited else trim if trim is not None else flag(169,0))
        add("DevSleep",flag(78,8),flag(79,8))
        add("Write Cache",flag(82,5),flag(85,5))
        add("Read Ahead",flag(82,6),flag(85,6))
        add("Self-test",_object(_object(data.get("ata_smart_data")).get("capabilities")).get("self_tests_supported"))
    drive.capabilities = caps
    drive.features = ", ".join(k for k,v in caps.items() if v in ("Включено", "Поддерживается", "Выключено"))


def apply_smart(drive: Drive, data: dict[str, Any]) -> Drive:
    capacity = _integer(_object(data.get("user_capacity")).get("bytes"))
    if not drive.size and capacity is not None and capacity > 0:
        drive.size = capacity
    drive.model = str(data.get("model_name") or data.get("model_number") or data.get("product") or drive.model)
    drive.serial = str(data.get("serial_number") or drive.serial)
    drive.firmware = str(data.get("firmware_version") or "")
    drive.nvme = bool(data.get("nvme_smart_health_information_log")) or "nvme" in drive.path or drive.interface == "NVME"
    if drive.nvme:
        drive.interface = "USB / NVMe" if drive.device_type == "usb" else "NVM Express"
    elif drive.interface in ("IDE","ATA","SCSI","") and data.get("sata_version"):
        drive.interface = "SATA"
    elif not drive.interface:
        drive.interface = _object(data.get("device")).get("protocol","")
    drive.rpm = _integer(data.get("rotation_rate"))
    temperature = _object(data.get("temperature"))
    drive.temperature = _integer(temperature.get("current"))
    drive.temperature_trip = _integer(temperature.get("drive_trip"))
    power_cycles = data.get("power_cycle_count")
    drive.cycles = _integer(_object(power_cycles).get("value") if isinstance(power_cycles, dict) else power_cycles)
    power_time = data.get("power_on_time")
    drive.hours = _integer(_object(power_time).get("hours") if isinstance(power_time, dict) else power_time)
    smart = _object(data.get("smart_status"))
    drive.health = "good" if smart.get("passed") is True else "bad" if smart.get("passed") is False else "unknown"
    drive.limited = bool(data.get("_limited"))
    read_capabilities(drive, data)
    drive.test_block = data.get("_test_block", "")
    ata = _object(data.get("ata_smart_self_test_log"))
    for source in (ata.get("standard"), ata.get("extended"), data.get("nvme_self_test_log")):
        for entry in _object(source).get("table") or []:
            kind = entry.get("type") or entry.get("self_test_code")
            status = entry.get("status") or entry.get("self_test_result")
            drive.tests.append([entry.get("lifetime_hours",entry.get("power_on_hours","—")),
                                _object(kind).get("string","—"), _object(status).get("string","—")])
    protocol = _object(data.get("device")).get("protocol")
    if protocol == "SCSI":
        drive.standard = str(data.get("scsi_version") or "SCSI")
        drive.interface = drive.interface or "SCSI"
        for number, key in enumerate(("scsi_grown_defect_list", "scsi_non_medium_error_count"), 1):
            value = _integer(data.get(key))
            if value is not None:
                drive.attributes.append(Attribute(number, key, value, alarm=value > 0))
                if value and drive.health != "bad":
                    drive.health = "caution"
        for number, action in enumerate(("read", "write", "verify"), 3):
            counters = _object(_object(data.get("scsi_error_counter_log")).get(action))
            errors = _integer(counters.get("total_uncorrected_errors"))
            if errors is not None:
                drive.attributes.append(Attribute(number, f"SCSI {action}: uncorrected",errors,alarm=errors>0))
                if errors and drive.health != "bad":
                    drive.health = "caution"
        return drive
    if drive.nvme:
        log = _object(data.get("nvme_smart_health_information_log"))
        version = data.get("nvme_version") or {}
        if isinstance(version, dict):
            version = version.get("string") or version.get("value") or ""
        drive.standard = "NVM Express " + str(version) if version else "NVM Express"
        speed = _object(data.get("interface_speed"))
        drive.transfer = str(_object(speed.get("current")).get("string") or speed.get("string") or "")
        if drive.temperature is None:
            drive.temperature = _integer(log.get("temperature"))
        for key, target in (("power_cycles","cycles"), ("power_on_hours","hours")):
            if _integer(log.get(key)) is not None:
                setattr(drive, target, _integer(log[key]))
        used = _integer(log.get("percentage_used"))
        drive.health_percent = max(0, 100 - used) if used is not None else None
        warning = _integer(log.get("critical_warning")) or 0
        spare = _integer(log.get("available_spare"))
        threshold = _integer(log.get("available_spare_threshold"))
        if warning:
            drive.health = "bad"
        elif spare is not None and threshold is not None and spare <= threshold:
            drive.health = "caution" if drive.health != "bad" else "bad"
        if drive.health != "bad" and (drive.health_percent == 0 or (_integer(log.get("media_errors")) or 0) > 0):
            drive.health = "caution"
        for key, (number, name) in NVME_NAMES.items():
            value = _integer(log.get(key))
            if value is not None:
                drive.attributes.append(Attribute(number, name, value,
                                                  alarm=(key in ("critical_warning","media_errors") and value != 0) or (key == "available_spare" and threshold is not None and value <= threshold) or (key == "percentage_used" and value >= 100)))
        for index, value in enumerate(log.get("temperature_sensors") or [], start=1):
            value = _integer(value)
            if value is not None:
                drive.attributes.append(Attribute(0x11 + index, f"Температурный сенсор {index}", value))
        for offset, key, name in [(0x1A, "thermal_mgmt_temp1_transition_count", "Переходы к температурному управлению 1"),
                                  (0x1B, "thermal_mgmt_temp2_transition_count", "Переходы к температурному управлению 2"),
                                  (0x1C, "thermal_mgmt_temp1_total_time", "Время температурного управления 1"),
                                  (0x1D, "thermal_mgmt_temp2_total_time", "Время температурного управления 2")]:
            value = _integer(log.get(key))
            if value is not None:
                drive.attributes.append(Attribute(offset, name, value))
        # NVMe data units are 1000 × 512 bytes, per the NVMe specification.
        for key, target in (("data_units_read", "read_gb"), ("data_units_written", "written_gb")):
            units = _integer(log.get(key))
            if units is not None:
                setattr(drive, target, units * 512_000 / 1_000_000_000)
    else:
        drive.standard = str(_object(data.get("ata_version")).get("string") or "")
        sata = _object(data.get("sata_version"))
        speed = _object(data.get("interface_speed"))
        def link_mode(key):
            row = _object(speed.get(key))
            rate = (_integer(row.get("bits_per_unit")) or 0) * (_integer(row.get("units_per_second")) or 0)
            return {1500000000:"SATA/150",3000000000:"SATA/300",6000000000:"SATA/600"}.get(rate,row.get("string"))
        current_speed, max_speed = link_mode("current"), link_mode("max")
        if current_speed or max_speed:
            drive.transfer = f"{current_speed or '—'} | {max_speed or '—'}"
        if not drive.standard:
            drive.standard = str(sata.get("string") or "")
        table = _object(data.get("ata_smart_attributes")).get("table") or []
        for row in table:
            if not isinstance(row, dict):
                continue
            number = _integer(row.get("id"))
            if number is None:
                continue
            current, worst, threshold = (_integer(row.get(key)) for key in ("value", "worst", "thresh"))
            name = SATA_NAMES.get(number, str(row.get("name") or f"Атрибут {number}"))
            raw = _raw_value(row)
            alarm = threshold is not None and threshold > 0 and current is not None and current <= threshold
            label = str(row.get("name") or "")
            if alarm:
                drive.health = "bad"
            if number == 199 and label.startswith(("UDMA_CRC", "CRC_Error")):
                drive.crc_total = raw
            suspect = number in (5, 197, 198) and raw is not None and raw > 0 and (
                label.startswith(("Reallocated_Sector", "Reallocated_Event", "Current_Pending",
                                  "Offline_Uncorrectable")))
            if label in ("SSD_Life_Left", "Percent_Lifetime_Remain", "Percent_Lifetime_Remaining",
                         "Remaining_Lifetime_Perc", "Media_Wearout_Indicator"):
                if current is not None and 0 <= current <= 100:
                    drive.health_percent = current
                    suspect |= current <= 10
            elif label in ("Percent_Lifetime_Used", "Percentage_Used") and raw is not None and 0 <= raw <= 255:
                drive.health_percent = max(0, 100 - raw)
                suspect |= raw >= 90
            elif number in (202, 231, 233):
                name = label or "ATA %d" % number
            if suspect and drive.health != "bad":
                drive.health = "caution"
            drive.attributes.append(Attribute(number, name, raw, current, worst, threshold, alarm or suspect))
            if number == 9 and drive.hours is None:
                drive.hours = raw
            if number == 12 and drive.cycles is None:
                drive.cycles = raw
            # ATA IDs are vendor specific. Convert only counters with explicit units.
            if raw is not None and row.get("name") == "Host_Writes_GiB":
                drive.written_gb = raw * (1024 ** 3) / 1_000_000_000
            if raw is not None and row.get("name") == "Host_Reads_GiB":
                drive.read_gb = raw * (1024 ** 3) / 1_000_000_000
            if number == 194 and drive.temperature is None:
                raw_text = _object(row.get("raw")).get("string", "")
                try:
                    drive.temperature = int(str(raw_text).split()[0], 0)
                except (ValueError, IndexError):
                    drive.temperature = raw & 0xFF if raw is not None else None

    return drive


def temperature_limits(drive: Drive) -> tuple[int, int]:
    """Monitoring defaults for drives without a reported temperature limit."""
    if drive.nvme:
        warning, critical = 70, 80
    elif drive.rpm == 0:
        warning, critical = 55, 70
    else:
        warning, critical = 45, 55
    if drive.limits:
        warning, critical = drive.limits
    if drive.temperature_trip is not None and 20 < drive.temperature_trip < critical:
        critical = drive.temperature_trip
        warning = min(warning, critical - 5)
    return warning, critical


def temperature_state(drive: Drive | None) -> str:
    if drive is None or drive.temperature is None:
        return "unknown"
    warning, critical = temperature_limits(drive)
    if drive.temperature >= critical:
        return "bad"
    if drive.temperature >= warning:
        return "caution"
    return "good"


def _run(command: list[str], input_text: str | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, input=input_text, text=True, capture_output=True, timeout=60, check=False)


def _find_system_tool(name: str) -> str | None:
    """Desktop launchers may have a reduced PATH; check standard system locations too."""
    found = shutil.which(name)
    if found:
        return found
    for candidate in (f"/usr/sbin/{name}", f"/sbin/{name}", f"/usr/bin/{name}", f"/bin/{name}", f"/usr/local/sbin/{name}", f"/usr/local/bin/{name}"):
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    return None


_smart_session = None
_session_attempted = False
_session_error = ""
_HELPER = "/usr/share/dno-driveinfo/driveinfo-smart-session"


def _close_smart_session() -> None:
    if _smart_session is not None and _smart_session.stdin is not None:
        try:
            _smart_session.stdin.close()
        except OSError:
            pass


atexit.register(_close_smart_session)


def _read_smart_session(request) -> dict:
    global _smart_session, _session_attempted, _session_error
    if not _session_attempted:
        _session_attempted = True
        pkexec = _find_system_tool("pkexec")
        if not os.access(_HELPER, os.X_OK) or not pkexec:
            _session_error = "Для авторизации нужен установленный RPM DriveInfo и PolicyKit."
        else:
            try:
                _smart_session = subprocess.Popen(
                    [pkexec, "--disable-internal-agent", _HELPER],
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                )
            except OSError as exc:
                _session_error = f"Не удалось запустить SMART: {exc}"

    if _smart_session is None or _session_error:
        return {"error": _session_error}
    try:
        _smart_session.stdin.write(json.dumps(request) + "\n")
        _smart_session.stdin.flush()
        if not select.select([_smart_session.stdout], [], [], 90)[0]:
            raise TimeoutError()
        line = _smart_session.stdout.readline()
        if line:
            return _object(json.loads(line))
    except (OSError, ValueError):
        pass
    _close_smart_session()
    _session_error = "Сеанс SMART завершён или авторизация отменена. Для нового запроса перезапустите DriveInfo."
    return {"error": _session_error}


def binary():
    if os.name == "nt":
        exe = Path(__file__).with_name("smartctl.exe")
        return str(exe if exe.is_file() else exe.parent / "build/smart/bin/smartctl.exe")
    return _find_system_tool("smartctl")


def privileged():
    return (os.name != "nt" and os.geteuid() != 0 and os.access(_HELPER, os.X_OK)
            and Path(__file__).resolve().parent == Path(_HELPER).parent)


def self_test(drive, kind):
    if kind not in ("short", "long") or not drive.serial:
        raise ValueError("Device identity required")
    if privileged():
        return _read_smart_session({"action": kind, "path": drive.path, "serial": drive.serial})
    entry = query_smart(binary(), drive.path, mode=drive.mode)
    if entry["data"].get("serial_number") != drive.serial:
        raise ValueError("Device identity changed")
    if entry["data"].get("_test_block"):
        return {"block": entry["data"]["_test_block"]}
    return query_smart(binary(), drive.path, test=kind, mode=drive.mode)


def discover_drives(background=False, skip=(), modes=None) -> list[Drive]:
    if os.name == "nt":
        listing = windows_disks()
    else:
        result = _run([_find_system_tool("lsblk"), "-J", "-b", "-o",
                       "NAME,PATH,TYPE,SIZE,MODEL,TRAN,SERIAL,MOUNTPOINTS"])
        if result.returncode:
            raise RuntimeError(result.stderr.strip() or "lsblk")
        listing = json.loads(result.stdout)
    drives = sorted(parse_lsblk(listing), key=lambda d: d.path)
    use_session = privileged()
    session = _read_smart_session({"action": "background" if background else "refresh",
                                   "skip": list(skip)}) if use_session else {}
    for drive in drives:
        if drive.path in skip:
            drive.skipped = True
            continue
        try:
            if use_session:
                entry = session.get("disks", {}).get(drive.path, {})
            else:
                entry = query_smart(binary(), drive.path, drive.device_type == "usb", background,
                                    mode=(modes or {}).get(drive.path))
            drive.skipped = entry.get("skip", False)
            drive.mode = entry.get("mode")
            apply_smart(drive, entry.get("data") or {})
            if not drive.attributes and drive.health == "unknown":
                drive.error = entry.get("error") or session.get("error") or "SMART unavailable"
                if "unknown usb bridge" in drive.error.lower():
                    drive.usb_no_smart = True
                    drive.error = "Не удалось получить данные SMART через USB."
        except (OSError, subprocess.TimeoutExpired, ValueError, TypeError) as exc:
            drive.error = str(exc)
    return drives


def format_host_total(gigabytes: float | None) -> str:
    """Display a decimal SMART host read/write total in GB or TB."""
    if gigabytes is None:
        return "—"
    if gigabytes >= 1000:
        return f"{gigabytes / 1000:.2f} TB"
    return f"{gigabytes:.1f} GB"


def format_size(size: int) -> str:
    return f"{size / 1_000_000_000:.1f}".replace(".", ",") + " GB" if size else "—"


def format_raw(value: int | None, hex_mode: bool = True) -> str:
    if value is None:
        return "—"
    return f"{value:016X}" if hex_mode else str(value)
