"""SMART transport. Only system-enumerated paths reach smartctl."""
import json
import os
import re
import subprocess
from pathlib import Path


def run(args, timeout=25):
    return subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True,
                          encoding="utf-8", errors="replace", timeout=timeout,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def windows_disks():
    ps = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    script = """
    $ErrorActionPreference='Stop'
    [Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
    $storage=@{}
    try {
        foreach ($disk in (Get-Disk)) { $storage[[int]$disk.Number]=$disk }
    } catch { }
    $items = @(Get-CimInstance Win32_DiskDrive | ForEach-Object {
        $d=$_
        $modern=$storage[[int]$d.Index]
        $bus=$d.InterfaceType
        $size=$d.Size
        if ($bus -eq 'IDE') { $bus='ATA' }
        if ($modern) {
            if ($modern.BusType -and $modern.BusType -ne 'Unknown') { $bus=$modern.BusType.ToString() }
            if ($modern.Size -gt 0) { $size=$modern.Size }
        }
        $letters=@(Get-CimAssociatedInstance -InputObject $d -ResultClassName Win32_DiskPartition |
            ForEach-Object {Get-CimAssociatedInstance -InputObject $_ -ResultClassName Win32_LogicalDisk} |
            ForEach-Object {$_.DeviceID})
        @{path="/dev/pd$($d.Index)";type="disk";tran=$bus;size=$size;
          model=$d.Model;mountpoints=$letters;serial=$d.SerialNumber}
    })
    ConvertTo-Json -InputObject @{blockdevices=$items} -Depth 5 -Compress
    """
    result = run([str(ps), "-NoProfile", "-NonInteractive", "-Command", script])
    if result.returncode:
        raise RuntimeError(result.stderr[:500])
    return json.loads(result.stdout)


def smart(binary, path, usb=False, standby=False, test=None, mode=None):
    if test not in (None, "short", "long"):
        raise ValueError("Invalid self-test")
    modes = [mode] if mode or test or standby or not usb else [None, "sat", "scsi"]
    for driver in modes:
        args = [binary, "--json=o"]
        if driver:
            args += ["-d", driver]
        if test:
            args += ["-t", test]
        else:
            if standby:
                args += ["-n", "standby,3"]
            args += ["-a", "-l", "selftest", "--identify=w"]
        result = run(args + [path])
        data = json.loads(result.stdout or "{}")
        info = data.get("smartctl", {})
        lines = [line.strip() for line in info.get("output", []) if line.strip()]
        messages = [m.get("string", "") for m in info.get("messages", [])]
        detail = "\n".join(messages) or result.stderr.strip()
        if standby and result.returncode == 3 and any(k in detail.upper() for k in ("STANDBY", "SLEEP")):
            return {"skip": True, "error": detail}
        if test:
            output = [line for line in lines if not line.startswith(("smartctl ", "Copyright ", "==="))]
            message = "\n".join(dict.fromkeys([*messages, *output, result.stderr.strip()])).strip()
            return {"ok": result.returncode == 0, "code": result.returncode, "message": message}
        # Keep the diagnostic flags, not the complete textual duplicate of SMART data.
        info.pop("output", None)
        data["_test_block"] = test_block(data, lines)
        data["_limited"] = any("missing admin rights" in line.lower() for line in lines)
        # --identify=w emits hex words in smartctl.output, not the structured JSON.
        # Only keep the capability words. A restricted Windows query synthesizes zeroes.
        if not data["_limited"]:
            data["_identify"] = identify_words(lines)
        entry = {"data": data, "error": detail, "mode": driver}
        if any(data.get(k) for k in ("smart_status", "ata_smart_attributes",
                                     "nvme_smart_health_information_log", "temperature")):
            return entry
        if driver is None:
            first = entry
    return first if len(modes) > 1 else entry

def test_block(data, lines):
    ata = data.get("ata_smart_data") or {}
    caps = ata.get("capabilities") or {}
    output = "\n".join(lines).lower()
    if caps.get("self_tests_supported") is False or "self-tests not supported" in output:
        return "unsupported"
    status = ((ata.get("self_test") or {}).get("status") or {}).get("value")
    nvme = data.get("nvme_self_test_log") or {}
    operation = (nvme.get("current_self_test_operation") or {}).get("value")
    if (isinstance(status, int) and status >> 4 == 15) or operation:
        return "running"
    if "requires admin rights" in output or "missing admin rights" in output:
        return "admin"
    return ""

def identify_words(lines):
    words = {}
    for line in lines:
        match = re.match(r"^(76|78|79|82|83|85|86|87|169)\s+-\s+0x([0-9a-fA-F]{4})\b", line.strip())
        if match:
            words[match[1]] = int(match[2],16)
    return words
