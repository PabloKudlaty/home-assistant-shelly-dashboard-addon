# <img src="shelly-dashboard/icon.png" width="36" alt=""> Shelly Dashboard for Home Assistant

[Polski](README.pl.md) · [Configuration & REST API (PL)](shelly-dashboard/DOCS.md) · [Changelog](shelly-dashboard/CHANGELOG.md) · [MIT](LICENSE)

See which Shelly devices stopped reporting, compare firmware versions, check power readings and control relays from one local dashboard. No cloud account or Home Assistant API permission is required. Notifications stay in the dashboard.

![Dashboard with six simulated devices](dashboard.png)

## Install

[![Add repository to Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FPabloKudlaty%2Fhome-assistant-shelly-dashboard-addon)

1. On a Home Assistant installation with Supervisor, open **Settings → Apps (Add-ons) → Store → ⋮ → Repositories**.
2. Add `https://github.com/PabloKudlaty/home-assistant-shelly-dashboard-addon`.
3. Install **Shelly Dashboard**, review configuration, start it and select **Open Web UI**.

**Access:** For compatibility, port 5000 allows direct access without Home Assistant login and relay control is enabled. Do not expose it to the Internet. For an Ingress-only monitoring setup use:

```yaml
devices: "192.168.1.10,192.168.1.11"
use_mdns: false
direct_access: false
read_only: true
refresh: 15
```

**Upgrading from 1.x:** Copy manually added IPs into `devices` before restarting. The old version kept them in memory. Review the [API changes](shelly-dashboard/CHANGELOG.md).

## What is supported

| Feature | Gen1 | Gen2 / Gen3 / Gen4 |
|---|---|---|
| Identity, status, uptime and channel names | HTTP | Shelly RPC |
| Relay control | `relay` | `Switch` |
| Power / energy | `meters`, `emeters` | Supported metering components |
| Stable firmware check | OTA / status | `Shelly.CheckForUpdate` |
| Ethernet | — | Where reported |

Available readings depend on the model and firmware. This project does not install updates. A device may need Internet access to check firmware. Sleepy battery devices can appear offline. All discovery and device communication uses IPv4.

Use **Details** to set an alias and room, view history, check firmware and hide or delete a device. Click the star to save a favorite. **Diagnostics** shows operational and maintenance issues; **Events** lists recent changes. Export the current inventory as CSV or JSON. SQLite keeps up to 30 days of samples and events locally.

If the list stays empty, specify IPs manually or check whether multicast reaches the host. Check the app log for HTTP errors. For direct access issues, check `direct_access` and port conflicts. See the [full guide](shelly-dashboard/DOCS.md) and [issue tracker](https://github.com/PabloKudlaty/home-assistant-shelly-dashboard-addon/issues).

## Local development

From `shelly-dashboard` in a Python 3.12 virtual environment:

```sh
python -m pip install -r requirements-dev.txt
python -m playwright install chromium
python -m pytest -q
ruff check .
ruff format --check .
python -m app.main --host 127.0.0.1 --no-mdns --read-only
```

Open `http://127.0.0.1:5000/`. Use `--database :memory:` for a temporary database. With an installed Edge browser, set `BROWSER_CHANNEL=msedge` instead of downloading Chromium. Set `UPDATE_PREVIEW=1` for the browser test to regenerate the preview and app artwork from simulated data.

To update dependencies, edit `requirements.in` and run `uv pip compile --python-version 3.12 --universal --output-file requirements.txt requirements.in`. CI tests the app and builds and starts Linux containers for amd64, aarch64 and armv7.

## Roadmap

Next priorities: validate more physical device profiles and add device-reported events where supported. Use [issues](https://github.com/PabloKudlaty/home-assistant-shelly-dashboard-addon/issues) to report missing models with firmware version and anonymized response examples.
