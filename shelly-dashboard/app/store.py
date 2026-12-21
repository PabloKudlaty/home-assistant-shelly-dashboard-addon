import json
import sqlite3
from dataclasses import asdict, replace

from .models import Device, iso

RETENTION = 30 * 86400


class Store:
    """All database access is serialized by the fleet lock."""

    def __init__(self, path: str):
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            PRAGMA journal_mode=WAL;
            PRAGMA synchronous=NORMAL;
            CREATE TABLE IF NOT EXISTS devices (
                uid TEXT PRIMARY KEY, ip TEXT NOT NULL UNIQUE, snapshot TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS samples (
                uid TEXT, at INTEGER, power REAL, energy REAL, rssi INTEGER, online INTEGER,
                PRIMARY KEY(uid,at)
            );
            CREATE TABLE IF NOT EXISTS events (
                uid TEXT, at REAL, kind TEXT, value TEXT
            );
            CREATE INDEX IF NOT EXISTS device_events ON events(uid,at);
            CREATE INDEX IF NOT EXISTS event_times ON events(at);
            CREATE INDEX IF NOT EXISTS sample_times ON samples(at);
        """)

    def load(self) -> dict[str, Device]:
        devices = {}
        for row in self.db.execute("SELECT snapshot FROM devices"):
            device = Device(**json.loads(row[0]))
            devices[device.ip] = replace(device, online=False, last_attempt=0)
        return devices

    def prune(self, now: float):
        with self.db:
            self.db.execute("DELETE FROM samples WHERE at < ?", (now - RETENTION,))
            self.db.execute("DELETE FROM events WHERE at < ?", (now - RETENTION,))

    def remove(self, d: Device):
        with self.db:
            self.db.execute("DELETE FROM devices WHERE uid=?", (d.key,))
            self.db.execute("DELETE FROM events WHERE uid=?", (d.key,))
            self.db.execute("DELETE FROM samples WHERE uid=?", (d.key,))

    def save(self, old: Device, d: Device, now: float, command: str | None = None):
        events = []
        if old.ip != d.ip:
            events.append(("ip", d.ip))
        if d.status != old.status and d.status != "waiting":
            events.append(("status", d.status))
        if (
            d.last_seen != old.last_seen
            and d.uptime is not None
            and old.uptime is not None
            and d.uptime < old.uptime
        ):
            events.append(("restart", str(d.uptime)))
        if d.firmware_current and d.firmware_current != old.firmware_current:
            events.append(("firmware", d.firmware_current))
        if (d.firmware_status, d.firmware_latest) != (
            old.firmware_status,
            old.firmware_latest,
        ):
            events.append(("update", d.firmware_status))
        if command:
            events.append(("relay", command))
        # Avoid rewriting the snapshot on every poll on SD-card installations.
        sample = bool(
            d.last_attempt
            and (
                not old.last_attempt
                or int(d.last_attempt // 300) != int(old.last_attempt // 300)
            )
        )
        if (
            not sample
            and not events
            and old.last_attempt != d.last_attempt
            and old.key == d.key
            and old.config_at == d.config_at
            and old.web_checked_at == d.web_checked_at
            and old.firmware_checked_at == d.firmware_checked_at
        ):
            return
        with self.db:
            if old.key != d.key:
                self.db.execute("DELETE FROM devices WHERE uid=?", (old.key,))
                self.db.execute("UPDATE events SET uid=? WHERE uid=?", (d.key, old.key))
                self.db.execute(
                    "UPDATE OR IGNORE samples SET uid=? WHERE uid=?", (d.key, old.key)
                )
                self.db.execute("DELETE FROM samples WHERE uid=?", (old.key,))
            self.db.execute(
                "INSERT OR REPLACE INTO devices VALUES (?,?,?)",
                (d.key, d.ip, json.dumps(asdict(d))),
            )
            self.db.executemany(
                "INSERT INTO events VALUES (?,?,?,?)",
                [(d.key, now, k, v) for k, v in events],
            )
            if sample:
                fresh = d.online and not d.error
                self.db.execute(
                    """INSERT OR IGNORE INTO samples VALUES (?,?,?,?,?,?)""",
                    (
                        d.key,
                        int(now // 300) * 300,
                        d.total_power_w if fresh else None,
                        d.energy_wh if fresh else None,
                        d.wifi_rssi if fresh else None,
                        int(d.online),
                    ),
                )

    def history(self, d: Device, now: float) -> dict:
        samples = [
            dict(row)
            for row in self.db.execute(
                "SELECT at,power,energy,rssi,online FROM samples WHERE uid=? AND at>=? ORDER BY at",
                (d.key, now - RETENTION),
            )
        ]
        events = self.events(now, d.key)
        return {"samples": samples, "events": events}

    def incidents(self, now: float) -> dict[str, dict]:
        rows = self.db.execute(
            """
            SELECT uid, sum(kind='restart') AS restarts, sum(kind='status') AS outages
            FROM events
            WHERE at >= ? AND (kind='restart' OR (kind='status' AND value='offline'))
            GROUP BY uid
        """,
            (now - 86400,),
        )
        return {
            r["uid"]: {"restarts": r["restarts"], "outages": r["outages"]} for r in rows
        }

    def events(self, now: float, uid: str | None = None) -> list[dict]:
        sql = "SELECT uid,at,kind,value FROM events WHERE at>=?"
        args: tuple[float | str, ...] = (now - RETENTION,)
        if uid:
            sql += " AND uid=?"
            args += (uid,)
        rows = self.db.execute(
            sql + " ORDER BY at DESC, rowid DESC LIMIT ?", (*args, 500 if uid else 50)
        )
        return [dict(row) | {"at": iso(row["at"])} for row in rows]
