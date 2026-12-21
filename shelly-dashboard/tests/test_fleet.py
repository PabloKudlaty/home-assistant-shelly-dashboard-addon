from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import Event
from time import time
from unittest.mock import Mock

import pytest
import requests

from app.api import create_app
from app.client import Client, DeviceError, status_fields
from app.config import Config
from app.fleet import Fleet, OperationError
from app.models import Device
from app.store import RETENTION, Store

IP = "192.0.2.10"


@pytest.fixture
def fleet():
    client = Client(Config(use_mdns=False))
    client.get = Mock(
        side_effect=lambda d, path: {
            "shelly": {"mac": "001122334455", "type": "SHSW-1", "fw": "1.0"},
            "settings": {"name": "Desk", "relays": [{"name": "Lamp"}]},
            "status": {
                "uptime": 321,
                "relays": [{"ison": False}],
                "meters": [{"power": 7, "total": 600}],
            },
            "ota/check": {"has_update": False},
            "relay/0?turn=on": {},
        }[path]
    )
    client.web = Mock(return_value={"web_status": "ok", "web_latency_ms": 50})
    instance = Fleet(client, Store(":memory:"))
    instance.add(IP, refresh=False)
    yield instance
    instance.close()


def test_gen1_timeouts_are_not_latest(fleet):
    def failure(d, path):
        raise DeviceError("Timeout", False)

    fleet.run_one(IP, "refresh")
    fleet.client.get.side_effect = failure
    with pytest.raises(OperationError, match="Timeout"):
        fleet.run_one(IP, "firmware")
    d = fleet.snapshot()["devices"][0]
    assert d["firmware_status"] == "error"
    assert d["has_update"] is None
    assert "fw_check_error" in d["health_issues"]


def test_cached_status_and_partial_failure(fleet):
    d = fleet.run_one(IP, "refresh")
    assert (d["uptime"], d["total_power_w"], d["energy_wh"]) == (321, 7, 10)
    assert d["switches"][0]["name"] == "Lamp"
    fleet.client.get.reset_mock()
    fleet.run_one(IP, "refresh")
    assert [c.args[1] for c in fleet.client.get.call_args_list] == ["status"]
    fleet.client.get.side_effect = DeviceError("HTTP 401")
    degraded = fleet.run_one(IP, "refresh")
    assert degraded["status"] == "degraded" and degraded["error"] == "HTTP 401"
    assert degraded["total_power_w"] == 7
    assert fleet.snapshot()["summary"]["power"] is None
    fleet.client.get.side_effect = DeviceError("Timeout", False)
    offline = fleet.run_one(IP, "refresh")
    assert (
        offline["status"] == "offline" and offline["last_seen"] == degraded["last_seen"]
    )


def test_overlapping_command_and_refresh(fleet):
    fleet.run_one(IP, "refresh")
    entered, release = Event(), Event()

    def read(d):
        entered.set()
        assert release.wait(3)
        return {"switches": [{"id": 0, "is_on": True}]}

    fleet.client.status = read
    with ThreadPoolExecutor() as pool:
        result = pool.submit(fleet.run_one, IP, "relay", 0, "on")
        try:
            assert entered.wait(3)
            assert fleet.snapshot()["devices"][0]["pending"] == "relay"
            with pytest.raises(OperationError, match="busy"):
                fleet.run_one(IP, "refresh")
        finally:
            release.set()
        assert result.result()["switches"][0]["is_on"] is True
    assert not fleet.pending
    assert fleet.history(IP)["events"][0]["kind"] == "relay"


def test_failed_relay_reports_http_error(fleet):
    fleet.run_one(IP, "refresh")
    client = create_app(fleet).test_client()
    fleet.client.relay = Mock(side_effect=DeviceError("Timeout"))
    url = f"/api/device/{IP}/relay/0/"
    assert client.post(url + "invalid").status_code == 400
    response = client.post(url + "on")
    assert response.status_code == 502 and not response.json["success"]
    assert not fleet.pending
    assert fleet.get(IP).status == "degraded"


def test_empty_gen1_update_and_invalid_status(fleet):
    fleet.run_one(IP, "refresh")
    fleet.client.get.side_effect = lambda d, path: {}
    result = fleet.run_one(IP, "firmware")
    assert result["firmware_status"] == "unknown" and result["has_update"] is None
    fleet.client.get.side_effect = lambda d, path: {"relays": [{}]}
    d = fleet.run_one(IP, "refresh")
    assert d["status"] == "degraded"
    assert d["switches"][0]["name"] == "Lamp"


def test_repeated_restarts_affect_diagnostics_not_health(fleet):
    fleet.run_one(IP, "refresh")
    for uptime in [100, 50]:
        old = fleet.get(IP)
        fleet.commit(
            old,
            replace(old, last_seen=old.last_seen + 1, uptime=uptime),
            "refresh",
            None,
        )
    d = fleet.snapshot()["devices"][0]
    assert d["incidents_24h"] == {"restarts": 2, "outages": 0}
    assert "restarts" in d["health_issues"] and d["health_score"] == 100
    assert fleet.store.incidents(time() + 86401) == {}


def test_reschedule_backoff_and_checks(fleet):
    fleet.run_one(IP, "refresh")
    d = fleet.get(IP)
    fleet.enqueue = Mock()
    fleet.devices[IP] = replace(d, online=False, failures=3)
    fleet.tick(d.last_attempt + 119)
    fleet.enqueue.assert_not_called()
    fleet.tick(d.last_attempt + 120)
    fleet.enqueue.assert_called_once_with(IP, "refresh")
    fleet.devices[IP] = replace(d, web_checked_at=d.last_attempt - 301)
    fleet.tick(d.last_attempt + 1)
    fleet.enqueue.assert_called_with(IP, "web")
    fleet.devices[IP] = replace(d, firmware_checked_at=d.last_attempt - 21601)
    fleet.tick(d.last_attempt + 1)
    fleet.enqueue.assert_called_with(IP, "firmware")


def test_firmware_pending_and_busy_batch(fleet):
    fleet.run_one(IP, "refresh")
    entered, release = Event(), Event()

    def check(device):
        entered.set()
        assert release.wait(3)
        return "latest", None

    fleet.client.firmware = check
    c = create_app(fleet).test_client()
    try:
        assert c.post("/api/firmware/check").status_code == 202
        assert entered.wait(3)
        assert c.post("/api/refresh").status_code == 409
        d = c.get("/api/devices").json["devices"][0]
        assert d["firmware_status"] == "checking" and d["has_update"] is None
    finally:
        release.set()
    fleet.jobs.submit(lambda: None).result(timeout=3)
    assert not fleet.pending and not fleet.batch


def test_export_excludes_ignored_devices(fleet):
    fleet.run_one(IP, "refresh")
    fleet.edit(IP, {"alias": "=Test"})
    c = create_app(fleet).test_client()
    assert c.get("/api/export.json").json[0]["alias"] == "=Test"
    assert "'=Test" in c.get("/api/export.csv").text
    fleet.edit(IP, {"ignored": True})
    assert c.get("/api/export.json").json == []


def test_move_preserves_history_and_preferences(fleet):
    fleet.run_one(IP, "refresh")
    fleet.edit(IP, {"room": "Living", "favorite": True})
    new = "192.0.2.11"
    fleet.add(new, refresh=False)
    fleet.run_one(new, "refresh")
    assert set(fleet.devices) == {new}
    assert fleet.get(new).room == "Living" and fleet.get(new).favorite
    assert {e["kind"] for e in fleet.history(new)["events"]} >= {
        "status",
        "ip",
        "firmware",
    }
    fleet.edit(new, {"ignored": True})
    assert not fleet.snapshot()["devices"]
    assert fleet.store.load()[new].ignored
    fleet.edit(new, None)
    assert fleet.store.load() == {}


def test_history_sampling_restarts_and_retention(tmp_path):
    path = tmp_path / "test.sqlite3"
    store = Store(str(path))
    first = Device(
        IP,
        uid="abcd",
        last_attempt=300,
        last_seen=300,
        online=True,
        uptime=1000,
        total_power_w=2,
    )
    second = Device(
        IP,
        uid="abcd",
        last_attempt=350,
        last_seen=350,
        online=True,
        uptime=10,
        total_power_w=3,
    )
    store.save(Device(IP), first, 300)
    store.save(first, second, 350)
    store.db.close()
    store = Store(str(path))
    assert store.load()[IP].total_power_w == 3
    history = store.history(second, 400)
    assert len(history["samples"]) == 1 and history["events"][0]["kind"] == "restart"
    store.prune(RETENTION + 351)
    assert store.history(second, 400) == {"events": [], "samples": []}
    store.db.close()


def test_ethernet_and_maintenance_do_not_reduce_operational_health():
    d = Device(
        IP,
        online=True,
        last_attempt=42,
        eth_ip=IP,
        web_auth_required=True,
        web_status="ok",
        web_latency_ms=42,
        firmware_status="update_available",
        uptime=20,
    )
    assert d.public()["health_score"] == 100
    assert d.public()["health_issues"] == ["fw_update"]


def test_gen2_actual_wire_responses(monkeypatch):
    responses = {
        "shelly": {"id": "shellypro-test", "gen": 2, "ver": "1.0", "model": "SPSW"},
        "rpc/Shelly.GetConfig": {
            "sys": {"device": {"name": "Kitchen"}},
            "switch:0": {"name": "Desk"},
        },
        "rpc/Shelly.GetStatus": {
            "eth": {"ip": IP},
            "sys": {"uptime": 45},
            "switch:0": {"output": True, "apower": 23, "aenergy": {"total": 400}},
        },
        "rpc/Shelly.CheckForUpdate": {"stable": {"version": "1.1"}},
        "": {},
    }

    def get(session, url, **kwargs):
        path = url.split(IP + "/")[1]
        if path not in responses:
            raise requests.Timeout()
        r = Mock(status_code=200)
        r.json.return_value = responses[path]
        return r

    monkeypatch.setattr(requests.Session, "get", get)
    fleet = Fleet(Client(Config()), Store(":memory:"))
    try:
        fleet.add(IP, refresh=False)
        d = fleet.run_one(IP, "refresh")
        assert (d["firmware_latest"], d["has_update"], d["energy_wh"]) == (
            "1.1",
            True,
            400,
        )
        assert d["switches"][0]["name"] == "Desk"
        responses["rpc/Shelly.CheckForUpdate"] = {}
        assert fleet.run_one(IP, "firmware")["firmware_status"] == "latest"
        del responses["rpc/Shelly.GetStatus"]
        assert fleet.run_one(IP, "refresh")["status"] == "offline"
    finally:
        fleet.close()


def test_access_and_validation(fleet):
    fleet.cfg = Config(read_only=True, direct_access=False)
    c = create_app(fleet).test_client()
    assert c.get("/api/devices").status_code == 403
    c.environ_base["REMOTE_ADDR"] = "172.30.32.2"
    assert c.get("/api/devices").status_code == 200
    assert c.post(f"/api/device/{IP}/relay/0/on").status_code == 403
    assert c.delete(f"/api/device/{IP}").status_code == 403
    fleet.cfg = Config()
    assert c.post("/api/devices/add", json={"ip": "invalid"}).status_code == 400
    assert c.patch(f"/api/device/{IP}", json={"uid": "other"}).status_code == 400
    assert c.post("/api/device/192.0.2.99/web/check").status_code == 404


def test_partial_meter_data():
    status = status_fields(
        {"emeters": [{"total": 123}, {"power": 2}], "uptime": 5}, 1, {}
    )
    assert status["energy_wh"] == 123 and status["total_power_w"] == 2
    assert status_fields({"sys": {"uptime": 12}}, 3, {})["total_power_w"] is None
