import logging
import math
import threading
import time
from functools import wraps

import requests

from .config import Config
from .models import Device

log = logging.getLogger(__name__)


class DeviceError(Exception):
    def __init__(self, message: str, reachable: bool = True):
        super().__init__(message)
        self.reachable = reachable


def validate_response(parse):
    @wraps(parse)
    def checked(*args, **kwargs):
        try:
            return parse(*args, **kwargs)
        except (TypeError, KeyError, AttributeError, ValueError, OverflowError) as e:
            raise DeviceError(f"Malformed {parse.__name__} data") from e

    return checked


def total(values) -> float | None:
    numbers = [v for v in values if type(v) in (int, float) and math.isfinite(v)]
    return round(sum(numbers), 3) if numbers else None


@validate_response
def status_fields(data: dict, generation: int, names: dict) -> dict:
    switches = []
    if generation == 1:
        wifi = data.get("wifi_sta") or {}
        for i, relay in enumerate(data.get("relays") or []):
            switches.append({"id": i, "is_on": relay["ison"]})
        meters = data.get("emeters") or data.get("meters") or []
        power = total(m.get("power") for m in meters)
        energy = total(m.get("total") for m in meters)
        # Gen1 meters use watt-minutes, emeters report watt-hours.
        if energy is not None and not data.get("emeters"):
            energy = round(energy / 60, 3)
        uptime = data.get("uptime")
        temperature = data.get("temperature")
    else:
        wifi = data.get("wifi") or {}
        uptime = (data.get("sys") or {}).get("uptime")
        powers, energies = [], []
        temperature = None
        for key, component in data.items():
            kind, _, index = key.partition(":")
            if kind in ("switch", "pm1", "cover", "light", "em1"):
                powers.append(component.get("apower", component.get("act_power")))
                energies.append((component.get("aenergy") or {}).get("total"))
                temperature = (component.get("temperature") or {}).get(
                    "tC", temperature
                )
            if kind == "switch":
                switches.append(
                    {
                        "id": index,
                        "is_on": component["output"],
                        "power_w": component.get("apower"),
                    }
                )
            elif kind == "em":
                powers.append(component.get("total_act_power"))
            elif kind in ("emdata", "em1data"):
                energies.append(
                    component.get("total_act", component.get("total_act_energy"))
                )
        power, energy = total(powers), total(energies)
    if uptime is None and not switches and power is None and not wifi:
        raise DeviceError("Missing status fields")
    if (uptime is not None and type(uptime) is not int) or any(
        type(s["is_on"]) is not bool for s in switches
    ):
        raise DeviceError("Invalid device status")
    for switch in switches:
        if name := names.get(f"switch:{switch['id']}"):
            switch["name"] = name
    rssi = wifi.get("rssi")
    return dict(
        wifi_ssid=wifi.get("ssid"),
        wifi_rssi=rssi if type(rssi) is int and rssi < 0 else None,
        uptime=uptime,
        eth_ip=(data.get("eth") or {}).get("ip"),
        eth_supported="eth" in data,
        switches=switches,
        total_power_w=power,
        energy_wh=energy,
        temperature=temperature,
    )


class Client:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.local = threading.local()

    def request(self, ip: str, path: str, generation: int = 0):
        if not hasattr(self.local, "session"):
            self.local.session = requests.Session()
            self.local.session.trust_env = False
        auth = None
        if self.cfg.password:
            if generation >= 2:
                auth = requests.auth.HTTPDigestAuth("admin", self.cfg.password)
            elif generation == 1 and self.cfg.user:
                auth = (self.cfg.user, self.cfg.password)
        try:
            return self.local.session.get(
                f"http://{ip}/{path}",
                timeout=self.cfg.timeout,
                auth=auth,
                allow_redirects=False,
            )
        except requests.Timeout as e:
            raise DeviceError("Timeout", False) from e
        except requests.RequestException as e:
            raise DeviceError(type(e).__name__, False) from e

    def get(self, d: Device, path: str) -> dict:
        response = self.request(d.ip, path, d.generation or 0)
        if response.status_code != 200:
            raise DeviceError(f"{path}: HTTP {response.status_code}")
        try:
            body = response.json()
        except ValueError as e:
            raise DeviceError(f"{path}: invalid JSON") from e
        if not isinstance(body, dict) or body.get("error") or "code" in body:
            raise DeviceError(f"{path}: invalid response or RPC error")
        return body

    @validate_response
    def identify(self, ip: str) -> dict:
        info = self.get(Device(ip), "shelly")
        mac = info.get("mac")
        uid = mac.replace(":", "").upper() if isinstance(mac, str) else info.get("id")
        gen = info.get("gen", 1)
        if (
            not isinstance(uid, str)
            or not uid
            or type(gen) is not int
            or gen < 1
            or not (info.get("type") or info.get("model") or info.get("app"))
        ):
            raise DeviceError("Unrecognized Shelly identity", False)
        return dict(
            uid=uid,
            generation=gen,
            model=str(info.get("type") or info.get("model") or info.get("app")),
            hostname=str(info.get("id") or info.get("hostname") or uid),
            firmware_current=info.get("ver")
            or info.get("fw_id")
            or info.get("fw")
            or None,
        )

    @validate_response
    def configure(self, d: Device) -> dict:
        if d.generation == 1:
            cfg = self.get(d, "settings")
            name = cfg.get("name")
            hostname = (cfg.get("device") or {}).get("hostname")
            names = {
                f"switch:{i}": r["name"]
                for i, r in enumerate(cfg.get("relays") or [])
                if r.get("name")
            }
        else:
            try:
                cfg = self.get(d, "rpc/Shelly.GetConfig")
            except DeviceError as e:
                log.warning("%s: %s, trying Sys.GetConfig", d.ip, e)
                cfg = {"sys": self.get(d, "rpc/Sys.GetConfig")}
            device = (cfg.get("sys") or {}).get("device") or {}
            name, hostname = device.get("name"), device.get("hostname")
            names = {
                k: v["name"]
                for k, v in cfg.items()
                if k.startswith(("switch:", "input:", "cover:", "light:"))
                and v.get("name")
            }
        return dict(
            device_name=str(name or hostname or d.hostname or d.model),
            hostname=str(hostname or d.hostname),
            channel_names=names,
        )

    def status(self, d: Device) -> dict:
        data = self.get(d, "status" if d.generation == 1 else "rpc/Shelly.GetStatus")
        return status_fields(data, d.generation or 1, d.channel_names)

    @validate_response
    def firmware(self, d: Device) -> tuple[str, str | None]:
        if d.generation != 1:
            body = self.get(d, "rpc/Shelly.CheckForUpdate")
            if "stable" not in body:
                # The RPC returns {} when no update is available.
                return ("latest" if not body or "beta" in body else "unknown"), None
            stable = body["stable"] or {}
            latest = stable.get("version") or stable.get("ver") or stable.get("fw_id")
            if not latest:
                return "unknown", None
            return (
                "latest" if latest == d.firmware_current else "update_available"
            ), latest
        error = None
        for path in ("ota/check", "ota", "status"):
            try:
                data = self.get(d, path)
            except DeviceError as e:
                error = e
                log.warning("%s: %s: %s", d.ip, path, e)
                continue
            update = data.get("update", data)
            if not isinstance(update, dict):
                continue
            if update.get("status") in ("checking", "updating", "pending"):
                continue
            if update.get("status") in ("error", "failed"):
                error = DeviceError("Update check failed")
                continue
            latest = update.get("new_version") or update.get("version")
            has = update.get("has_update")
            if type(has) is bool:
                return ("update_available" if has else "latest"), latest
            current = (
                update.get("old_version")
                or update.get("current_version")
                or d.firmware_current
            )
            if current and latest:
                return ("latest" if current == latest else "update_available"), latest
        if error:
            raise error
        return "unknown", None

    def web(self, d: Device) -> dict:
        start = time.monotonic()
        code, error = None, None
        try:
            code = self.request(d.ip, "", d.generation or 0).status_code
            status = "ok" if 200 <= code < 400 or code == 401 else "error"
            if status == "error":
                error = f"HTTP {code}"
        except DeviceError as e:
            error = str(e)
            status = "timeout" if error == "Timeout" else "error"
        return dict(
            web_status=status,
            web_code=code,
            web_auth_required=code == 401,
            web_latency_ms=round((time.monotonic() - start) * 1000),
            web_error=error,
        )

    def relay(self, d: Device, rid: int, action: str):
        if d.generation == 1:
            path = f"relay/{rid}?turn={action}"
        elif action == "toggle":
            path = f"rpc/Switch.Toggle?id={rid}"
        else:
            path = f"rpc/Switch.Set?id={rid}&on={'true' if action == 'on' else 'false'}"
        self.get(d, path)
