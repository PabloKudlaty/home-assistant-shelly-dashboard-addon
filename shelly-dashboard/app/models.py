from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone

from .health import health


def iso(ts: float | None) -> str | None:
    return (
        datetime.fromtimestamp(ts, timezone.utc).isoformat(timespec="seconds")
        if ts
        else None
    )


@dataclass(frozen=True)
class Device:
    ip: str
    uid: str = ""
    generation: int | None = None
    model: str = ""
    hostname: str = ""
    device_name: str = ""
    alias: str = ""
    room: str = ""
    favorite: bool = False
    ignored: bool = False
    channel_names: dict[str, str] = field(default_factory=dict)
    online: bool = False
    error: str | None = None
    config_error: str | None = None
    last_seen: float | None = None
    last_attempt: float = 0
    config_at: float = 0
    failures: int = 0
    uptime: int | None = None
    wifi_ssid: str | None = None
    wifi_rssi: int | None = None
    eth_supported: bool = False
    eth_ip: str | None = None
    temperature: float | None = None
    total_power_w: float | None = None
    energy_wh: float | None = None
    switches: list[dict] = field(default_factory=list)
    firmware_current: str | None = None
    firmware_latest: str | None = None
    firmware_status: str = "unknown"
    firmware_error: str | None = None
    firmware_checked_at: float = 0
    web_status: str | None = None
    web_code: int | None = None
    web_auth_required: bool = False
    web_latency_ms: int | None = None
    web_checked_at: float = 0
    web_error: str | None = None

    @property
    def key(self) -> str:
        return self.uid or self.ip

    @property
    def status(self) -> str:
        if not self.last_attempt:
            return "waiting"
        if not self.online:
            return "offline"
        return "degraded" if self.error or self.config_error else "online"

    def public(self, pending: str | None = None) -> dict:
        data = asdict(self)
        for key in (
            "last_seen",
            "last_attempt",
            "config_at",
            "firmware_checked_at",
            "web_checked_at",
        ):
            data[key] = iso(data[key])
        data.update(
            status=self.status,
            eth_connected=bool(self.eth_ip),
            firmware=self.firmware_current,
            pending=pending,
            has_update={"latest": False, "update_available": True}.get(
                self.firmware_status
            ),
        )
        data.update(health(self))
        if pending == "firmware":
            data.update(firmware_status="checking", has_update=None)
        return data
