import os
import threading
import time
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock

from playwright.sync_api import expect, sync_playwright
from werkzeug.middleware.dispatcher import DispatcherMiddleware
from werkzeug.serving import make_server
from werkzeug.wrappers import Response

from app.api import create_app
from app.client import Client, DeviceError
from app.config import Config
from app.fleet import Fleet
from app.models import Device
from app.store import Store


def demo():
    fleet = Fleet(Client(Config(use_mdns=False)), Store(":memory:"))
    now = time.time()
    for i, (name, model, power) in enumerate(
        [
            ("Coffee machine", "Shelly Plus Plug S", 823),
            ("Desk lamp", "Shelly 1PM", 12.4),
            ("Garden lights", "Shelly Plus 1PM", 0),
            ("Hallway", "Shelly Pro 1PM", 9),
            ("Kitchen lights", "Shelly Plus 1PM", 24),
            ("Living room", "Shelly Pro 2PM", 51.2),
        ]
    ):
        ip = f"192.0.2.{10 + i}"
        d = Device(
            ip,
            uid=f"DEMO{i}",
            model=model,
            generation=1 if i == 1 else 2,
            device_name=name,
            online=i != 2,
            favorite=i == 0,
            last_attempt=now,
            last_seen=now - 3600 if i == 2 else now,
            config_at=now,
            wifi_rssi=None if i in (3, 5) else -46 - i * 3,
            eth_ip=ip if i in (3, 5) else None,
            total_power_w=power,
            energy_wh=1254 + i * 326,
            uptime=96012 + 5000 * i,
            firmware_current="1.14.0" if i == 1 else "1.6.2",
            firmware_checked_at=now,
            firmware_latest="1.7.0" if i == 0 else None,
            firmware_status="update_available" if i == 0 else "latest",
            web_status="ok",
            web_code=200,
            web_latency_ms=23 + i * 4,
            web_checked_at=now,
            switches=[{"id": 0, "name": "Power", "is_on": bool(power)}],
        )
        fleet.devices[ip] = d
        prev = replace(d, last_seen=now - 300, last_attempt=now - 300, total_power_w=0)
        fleet.store.save(Device(ip), prev, now - 300)
        fleet.store.save(prev, d, now)
    fleet.last_refresh = now
    fleet.client.identify = Mock(return_value={"uid": "DEMO0"})
    fleet.client.relay = Mock(side_effect=DeviceError("Timeout"))
    return fleet


def test_browser():
    fleet = demo()
    app = DispatcherMiddleware(
        Response(status=404), {"/ingress/test": create_app(fleet)}
    )
    server = make_server("127.0.0.1", 0, app)
    thread = threading.Thread(target=server.serve_forever)
    thread.start()
    errors = []
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel=os.getenv("BROWSER_CHANNEL"))
            page = browser.new_page(
                locale="en-US", viewport={"width": 1440, "height": 1020}
            )
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(f"http://127.0.0.1:{server.server_port}/ingress/test/")
            expect(page.locator("article")).to_have_count(6)
            expect(page.locator("#warning")).to_be_hidden()
            if os.getenv("UPDATE_PREVIEW") == "1":
                root = Path(__file__).resolve().parents[1]
                page.screenshot(path=root.parent / "dashboard.png", full_page=True)
                page.locator(".brand").screenshot(path=root / "logo.png")
                page.locator(".brand img").evaluate(
                    "(img)=>{img.width=128;img.height=128}"
                )
                page.locator(".brand img").screenshot(path=root / "icon.png")
                page.reload()
            page.get_by_role("switch").first.click()
            expect(page.locator("#toast")).to_contain_text("Timeout")
            page.get_by_text("Details").first.click()
            expect(page.locator("canvas")).to_have_count(2)
            page.locator("dialog input").first.fill("Studio <light>")
            page.get_by_text("Save", exact=True).click()
            expect(page.get_by_text("Studio <light>", exact=True)).to_be_visible()
            page.locator("#lang").select_option("pl")
            page.locator("[data-tab=issues]").click()
            expect(page.locator("article")).to_have_count(2)
            page.locator("[data-tab=all]").click()
            page.locator("#search").fill("Studio")
            expect(page.locator("article")).to_have_count(1)
            page.locator("#search").fill("")
            page.set_viewport_size({"width": 360, "height": 800})
            for view in ("list", "small", "large"):
                page.locator(f"[data-view={view}]").click()
                assert page.evaluate(
                    "document.documentElement.scrollWidth <= innerWidth"
                )
            page.locator("[data-tab=events]").click()
            expect(page.locator(".event").first).to_be_visible()
            assert not errors
            browser.close()
    finally:
        server.shutdown()
        thread.join()
        server.server_close()
        fleet.close()
