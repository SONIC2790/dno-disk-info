"""Local time series and event log. Device identifiers are hashed."""
import csv
import hashlib
import html
import io
import json
import sqlite3
import time
from drive_info import temperature_state
from datetime import datetime


def identity(d):
    uid = d.serial or d.path
    return hashlib.sha256((uid + "|" + d.model).encode()).hexdigest()


def stamp(t):
    return datetime.fromtimestamp(t).strftime("%Y-%m-%d %H:%M:%S")


class History:
    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS samples (
          device TEXT, t INTEGER, temp INTEGER, life INTEGER, health TEXT,
          attrs TEXT, tests TEXT, event TEXT, thermal TEXT);
        CREATE INDEX IF NOT EXISTS series ON samples(device,t);
        CREATE INDEX IF NOT EXISTS expiry ON samples(t);
        """)
        if "thermal" not in {row[1] for row in self.db.execute("PRAGMA table_info(samples)")}:
            self.db.execute("ALTER TABLE samples ADD COLUMN thermal TEXT")
        self.connected = None

    def record(self, drives, days=90):
        t = int(time.time())
        present = {identity(d): d for d in drives}
        changes = []
        with self.db:
            self.db.execute("DELETE FROM samples WHERE t < ?", (t - days * 86400,))
            if self.connected is not None:
                for key in self.connected.keys() - present.keys():
                    changes.append(("-", self.connected[key].model or self.connected[key].path))
                    self.db.execute("INSERT INTO samples(device,t,event) VALUES(?,?,?)", (key,t,"−"))
            for key, d in present.items():
                if d.skipped:
                    continue
                events = []
                if self.connected is not None and key not in self.connected:
                    events.append("+")
                    changes.append(("+", d.model or d.path))
                attrs = {f"{a.number:02X}": a.raw for a in d.attributes}
                prev = self.db.execute("""SELECT health,attrs,tests,thermal FROM samples
                    WHERE device=? AND health IS NOT NULL ORDER BY t DESC,rowid DESC LIMIT 1""",(key,)).fetchone()
                old = json.loads(prev[1]) if prev else {}
                if d.crc_total is not None and prev:
                    baseline = old.get("C7")
                    if baseline is None:
                        # A skipped or incomplete SMART read is not a counter reset.
                        for (raw,) in self.db.execute("""SELECT attrs FROM samples WHERE device=?
                                AND attrs LIKE '%"C7"%' ORDER BY t DESC,rowid DESC""", (key,)):
                            baseline = json.loads(raw).get("C7")
                            if baseline is not None:
                                break
                    if baseline is not None and d.crc_total > baseline:
                        d.crc_delta = d.crc_total - baseline
                        events.append(f"C7 +{d.crc_delta}")
                        if d.health != "bad":
                            d.health = "caution"
                tests = json.dumps(d.tests, ensure_ascii=False)
                thermal = temperature_state(d)
                if thermal in ("caution","bad") and (not prev or prev[3] != thermal):
                    events.append(f"{d.temperature} °C · {thermal}")
                if prev:
                    if prev[0] != d.health:
                        events.append(prev[0] + " → " + d.health)
                    for k in (("0E",) if d.nvme else ("05","C5","C6")):
                        if old.get(k) is not None and attrs.get(k) is not None and attrs[k] > old[k]:
                            events.append(f"{k} +{attrs[k]-old[k]}")
                    if d.tests and tests != prev[2]:
                        events.append("SMART test")
                self.db.execute("INSERT INTO samples VALUES(?,?,?,?,?,?,?,?,?)",
                    (key,t,d.temperature,d.health_percent,d.health,json.dumps(attrs),tests,", ".join(events),thermal))
        self.connected = present
        return changes

    def tests(self, device):
        return self.db.execute("SELECT DISTINCT tests FROM samples WHERE device=? AND tests != '[]'",(device,))

    def rows(self, device, days):
        return self.db.execute("""SELECT t,temp,life,health,attrs,NULL,event FROM samples
            WHERE device=? AND t>=? ORDER BY t,rowid""",
            (device,int(time.time()) - days * 86400)).fetchall()


def report(lines, kind):
    if kind == "html":
        return '<!doctype html><meta charset="utf-8"><title>DNO.Disk Info</title><pre>' + html.escape("\n".join(lines)) + "</pre>"
    if kind == "csv":
        output = io.StringIO()
        writer = csv.writer(output, delimiter=";")
        for line in lines:
            key, _, value = line.partition(": ")
            writer.writerow(["'" + s if s.lstrip().startswith(("=", "+", "-", "@")) else s for s in (key,value)])
        return output.getvalue()
    return "\n".join(lines)
