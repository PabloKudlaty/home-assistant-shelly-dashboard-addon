from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .models import Device


def health(d: "Device") -> dict:
    issues = []
    if d.status == "offline":
        issues.append("offline")
    if d.status == "degraded":
        issues.append("api_error")
    availability = {"waiting": None, "offline": 0, "degraded": 50, "online": 100}[
        d.status
    ]
    link = []
    if d.online:
        if d.eth_ip:
            link.append(100)
        elif d.wifi_rssi is not None:
            link.append(max(0, min(100, (d.wifi_rssi + 90) * 3)))
            if d.wifi_rssi <= -70:
                issues.append("wifi_weak")
        if d.web_status in ("timeout", "error"):
            link.append(0)
            issues.append("web_error")
        elif d.web_latency_ms is not None:
            link.append(
                100 if d.web_latency_ms < 500 else 70 if d.web_latency_ms < 1000 else 30
            )
            if d.web_latency_ms >= 1000:
                issues.append("web_slow")
    connectivity = round(sum(link) / len(link)) if link else None
    if d.firmware_status in ("update_available", "error"):
        issues.append(
            "fw_update" if d.firmware_status == "update_available" else "fw_check_error"
        )
    score = (
        availability
        if connectivity is None or availability is None
        else round((2 * availability + connectivity) / 3)
    )
    level = (
        "unknown"
        if score is None
        else "good"
        if score >= 85
        else "warn"
        if score >= 60
        else "bad"
    )
    return dict(
        availability=availability,
        connectivity=connectivity,
        maintenance=d.firmware_status,
        health_score=score,
        health_level=level,
        health_issues=issues,
        completeness=25
        * sum(
            (
                bool(d.last_seen and not d.error and d.online),
                bool(d.config_at and not d.config_error),
                d.web_status == "ok",
                d.firmware_status in ("latest", "update_available"),
            )
        ),
    )


def summary(devices: list[dict]) -> dict:
    scores = [d["health_score"] for d in devices if d["health_score"] is not None]
    powers = [
        d["total_power_w"]
        for d in devices
        if d["online"] and not d["error"] and d["total_power_w"] is not None
    ]
    return dict(
        total=len(devices),
        online=sum(d["online"] for d in devices),
        offline=sum(d["status"] == "offline" for d in devices),
        power=round(sum(powers), 2) if powers else None,
        power_devices=len(powers),
        updates=sum(d["has_update"] is True for d in devices),
        latest=sum(d["firmware_status"] == "latest" for d in devices),
        web_ok=sum(d["web_status"] == "ok" for d in devices),
        web_bad=sum(d["web_status"] in ("timeout", "error") for d in devices),
        health_avg=round(sum(scores) / len(scores), 1) if scores else None,
        health_issues=sum(bool(d["health_issues"]) for d in devices),
    )
