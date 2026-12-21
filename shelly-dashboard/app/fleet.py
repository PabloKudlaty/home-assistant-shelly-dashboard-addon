import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

from .client import Client, DeviceError
from .discovery import discover
from .health import summary
from .models import Device, iso
from .store import Store

log = logging.getLogger(__name__)
WEB_INTERVAL = 300
CONFIG_INTERVAL = 1800
DISCOVERY_INTERVAL = 1800
FIRMWARE_INTERVAL = 6 * 3600


class OperationError(Exception):
    def __init__(self, message: str, status: int = 409):
        super().__init__(message)
        self.status = status


class Fleet:
    def __init__(self, client: Client, store: Store):
        self.client = client
        self.cfg = client.cfg
        self.store = store
        self.lock = threading.RLock()
        self.devices = store.load()
        self.pending: dict[str, str] = {}
        self.batch = None
        self.job_error = None
        self.last_refresh = None
        self.last_fw = max(
            (d.firmware_checked_at for d in self.devices.values()), default=0
        )
        self.workers = ThreadPoolExecutor(max_workers=16, thread_name_prefix="device")
        self.jobs = ThreadPoolExecutor(max_workers=1, thread_name_prefix="batch")
        self.stop = threading.Event()
        self.scheduler = threading.Thread(target=self.loop, daemon=True)

    def start(self):
        for ip in self.cfg.addresses():
            self.add(ip, refresh=False)
        self.scheduler.start()

    def close(self):
        self.stop.set()
        if self.scheduler.is_alive():
            self.scheduler.join()
        self.jobs.shutdown()
        self.workers.shutdown()
        self.store.db.close()

    def snapshot(self) -> dict:
        with self.lock:
            incidents = self.store.incidents(time.time())
            devices = []
            for d in self.devices.values():
                if d.ignored:
                    continue
                item = d.public(self.pending.get(d.ip))
                item["incidents_24h"] = incidents.get(
                    d.key, {"restarts": 0, "outages": 0}
                )
                for kind, count in item["incidents_24h"].items():
                    if count >= 2:
                        item["health_issues"].append(kind)
                devices.append(item)
            ignored = [d.ip for d in self.devices.values() if d.ignored]
            return dict(
                devices=devices,
                ignored=ignored,
                summary=summary(devices),
                last_refresh=iso(self.last_refresh),
                last_firmware_check=iso(self.last_fw),
                refreshing=self.batch in ("refresh", "discover")
                or "refresh" in self.pending.values(),
                firmware_checking="firmware" in self.pending.values(),
                job=self.batch,
                job_error=self.job_error,
                read_only=self.cfg.read_only,
                events=self.store.events(time.time()),
            )

    def get(self, ip: str) -> Device:
        if ip not in self.devices:
            raise OperationError("Device not found", 404)
        return self.devices[ip]

    def add(self, ip: str, refresh=True):
        with self.lock:
            if ip in self.devices:
                if refresh:
                    raise OperationError("Device already exists or is ignored")
                return
            device = Device(ip)
            self.store.save(device, device, time.time())
            self.devices[ip] = device
            if refresh:
                self.enqueue(ip, "refresh")

    def edit(self, ip: str, changes: dict | None):
        with self.lock:
            d = self.get(ip)
            if ip in self.pending:
                raise OperationError("Device busy")
            if changes is None:
                self.store.remove(d)
                del self.devices[ip]
                return
            updated = replace(d, **changes)
            self.store.save(d, updated, time.time())
            self.devices[ip] = updated
            if d.ignored and not updated.ignored:
                self.enqueue(ip, "refresh")

    def history(self, ip: str):
        with self.lock:
            return self.store.history(self.get(ip), time.time())

    def reserve(self, ip: str, operation: str) -> Device:
        with self.lock:
            d = self.get(ip)
            if d.ignored or ip in self.pending:
                raise OperationError("Device ignored or busy")
            self.pending[ip] = operation
            return d

    def enqueue(self, ip: str, operation: str):
        d = self.reserve(ip, operation)
        return self.workers.submit(self.execute, d, operation)

    def run_one(self, ip: str, operation: str, rid: int = 0, action: str = "") -> dict:
        return self.execute(self.reserve(ip, operation), operation, rid, action)

    def execute(
        self, old: Device, operation: str, rid: int = 0, action: str = ""
    ) -> dict:
        try:
            return self.perform(old, operation, rid, action)
        except OperationError:
            raise
        except Exception:
            log.exception("Unexpected %s failure for %s", operation, old.ip)
            with self.lock:
                self.job_error = f"{operation}: {old.ip}"
            raise
        finally:
            with self.lock:
                self.pending.pop(old.ip, None)

    def perform(self, old: Device, operation: str, rid: int, action: str) -> dict:
        now = time.time()
        d = old
        command = None
        error = None
        if operation == "relay":
            channel = next((s for s in d.switches if str(s["id"]) == str(rid)), None)
            if not d.online or d.error or not channel:
                raise OperationError("No current reading for this channel")
            try:
                if self.client.identify(d.ip)["uid"] != d.uid:
                    with self.lock:
                        if self.devices.get(d.ip) is d:
                            self.devices[d.ip] = replace(
                                d, online=False, error="Device identity changed"
                            )
                    raise OperationError("Device identity changed; refresh first")
                self.client.relay(d, rid, action)
                command = f"{rid}: {action}"
            except DeviceError as e:
                log.warning("Command failed for %s: %s", d.ip, e)
                failed = replace(
                    d, error=f"Relay: {e}", online=e.reachable, last_attempt=now
                )
                self.commit(old, failed, operation, f"{rid}: {action} ({e})")
                raise OperationError(str(e), 502) from e
        if operation in ("refresh", "relay"):
            d = self.read(d, now, operation == "relay")
            if command and d.error:
                error = "Command sent; cannot confirm state: " + d.error
            elif command and not any(
                str(s["id"]) == str(rid)
                and (action == "toggle" or s["is_on"] == (action == "on"))
                for s in d.switches
            ):
                error = "Command sent; unexpected relay state"
            if command and error:
                command = f"{command} ({error})"
        elif not d.uid:
            raise OperationError("Device identity not confirmed")
        automatic = operation == "refresh" and d.online and d.uid and not d.error
        if operation == "firmware" or (
            automatic and now - d.firmware_checked_at >= FIRMWARE_INTERVAL
        ):
            with self.lock:
                self.pending[d.ip] = "firmware"
            try:
                status, latest = self.client.firmware(d)
                d = replace(
                    d,
                    firmware_status=status,
                    firmware_latest=latest,
                    firmware_error=None,
                )
            except DeviceError as e:
                log.warning("Firmware %s: %s", d.ip, e)
                d = replace(
                    d,
                    firmware_status="error",
                    firmware_error=str(e),
                    firmware_latest=None,
                )
                error = str(e)
            d = replace(d, firmware_checked_at=time.time())
        if operation == "web" or (automatic and now - d.web_checked_at >= WEB_INTERVAL):
            d = replace(d, **self.client.web(d), web_checked_at=time.time())
            if d.web_error:
                log.warning("Web UI %s: %s", d.ip, d.web_error)
                error = d.web_error
        d = self.commit(old, d, operation, command)
        if error and operation != "refresh":
            raise OperationError(error, 502)
        return d.public()

    def commit(
        self, old: Device, d: Device, operation: str, command: str | None
    ) -> Device:
        with self.lock:
            # Immutable snapshots double as revision tokens when DHCP moves a device.
            if self.devices.get(old.ip) is not old:
                raise OperationError("Superseded reading")
            previous = old
            if d.uid and d.uid != old.uid:
                previous = next(
                    (other for other in self.devices.values() if other.uid == d.uid),
                    Device(d.ip, uid=d.uid) if old.uid else old,
                )
                if previous.ip != d.ip:
                    d = replace(
                        d,
                        alias=previous.alias,
                        room=previous.room,
                        favorite=previous.favorite,
                        ignored=previous.ignored,
                    )
            self.store.save(previous, d, time.time(), command)
            if previous.ip != d.ip:
                del self.devices[previous.ip]
            self.devices[d.ip] = d
            if operation == "refresh":
                self.last_refresh = time.time()
            if d.firmware_checked_at != old.firmware_checked_at:
                self.last_fw = d.firmware_checked_at
            return d

    def read(self, d: Device, now: float, relay: bool) -> Device:
        try:
            if not relay and (
                not d.uid
                or not d.online
                or d.error
                or now - d.config_at >= CONFIG_INTERVAL
            ):
                info = self.client.identify(d.ip)
                if d.uid and d.uid != info["uid"]:
                    d = Device(d.ip)
                if info["firmware_current"] != d.firmware_current:
                    d = replace(
                        d,
                        firmware_checked_at=0,
                        firmware_status="unknown",
                        firmware_latest=None,
                        firmware_error=None,
                    )
                d = replace(d, **info)
                try:
                    d = replace(
                        d, **self.client.configure(d), config_at=now, config_error=None
                    )
                except DeviceError as e:
                    log.warning("Configuration %s: %s", d.ip, e)
                    d = replace(d, config_at=now, config_error=str(e))
            fields = self.client.status(d)
            return replace(
                d,
                **fields,
                online=True,
                error=None,
                last_seen=time.time(),
                last_attempt=now,
                failures=0,
            )
        except DeviceError as e:
            log.warning("Status %s: %s", d.ip, e)
            return replace(
                d,
                online=bool(d.uid and e.reachable),
                error=str(e),
                last_attempt=now,
                failures=d.failures + 1,
            )

    def start_batch(self, operation: str):
        with self.lock:
            if self.batch:
                raise OperationError("Another job is running")
            self.batch = operation
            self.job_error = None
            self.jobs.submit(self.batch_run, operation)

    def batch_run(self, operation: str):
        try:
            if operation == "discover":
                with self.lock:
                    known = set(self.devices)
                for ip in discover(self.client, known):
                    self.add(ip, refresh=False)
            task = "firmware" if operation == "firmware" else "refresh"
            with self.lock:
                futures = [
                    self.enqueue(ip, task)
                    for ip, d in self.devices.items()
                    if not d.ignored
                    and ip not in self.pending
                    and (task != "firmware" or d.uid)
                ]
            for future in futures:
                try:
                    future.result()
                except OperationError as e:
                    log.warning("%s: %s", operation, e)
        except Exception:
            log.exception("Batch %s failed", operation)
            with self.lock:
                self.job_error = operation
        finally:
            with self.lock:
                self.batch = None

    def tick(self, now: float):
        with self.lock:
            for ip, d in self.devices.items():
                if d.ignored or ip in self.pending:
                    continue
                interval = max(
                    self.cfg.refresh,
                    min(300, self.cfg.refresh * 2 ** min(d.failures, 8)),
                )
                if now - d.last_attempt >= interval:
                    self.enqueue(ip, "refresh")
                elif (
                    d.online
                    and not d.error
                    and d.uid
                    and now - d.web_checked_at >= WEB_INTERVAL
                ):
                    self.enqueue(ip, "web")
                elif (
                    d.online
                    and not d.error
                    and d.uid
                    and now - d.firmware_checked_at >= FIRMWARE_INTERVAL
                ):
                    self.enqueue(ip, "firmware")

    def loop(self):
        next_discovery = next_prune = 0
        while not self.stop.is_set():
            try:
                now = time.time()
                with self.lock:
                    if now >= next_prune:
                        self.store.prune(now)
                        next_prune = now + 3600
                    if (
                        now >= next_discovery
                        and not self.batch
                        and (self.cfg.network or self.cfg.use_mdns)
                    ):
                        self.start_batch("discover")
                        next_discovery = now + DISCOVERY_INTERVAL
                self.tick(now)
            except Exception:
                log.exception("Scheduler failure")
                with self.lock:
                    self.job_error = "scheduler"
            self.stop.wait(1)
