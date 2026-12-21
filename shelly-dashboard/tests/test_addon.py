import json
import sys
from pathlib import Path
from unittest.mock import patch

import yaml

from app.config import Config
from app.main import main

ROOT = Path(__file__).resolve().parents[1]


def test_addon_manifest():
    manifest = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    options = manifest["options"]
    assert Config(**options) == Config()
    assert manifest["schema"].keys() == options.keys()
    assert manifest["ingress_port"] == manifest["ports"]["5000/tcp"]
    for lang in ("en", "pl"):
        labels = yaml.safe_load(
            (ROOT / "translations" / f"{lang}.yaml").read_text(encoding="utf-8")
        )
        assert labels["configuration"].keys() == options.keys()
    assert f"## {manifest['version']}" in (ROOT / "CHANGELOG.md").read_text(
        encoding="utf-8"
    )


def test_boot_from_supervisor_options(tmp_path, monkeypatch):
    path = tmp_path / "options.json"
    path.write_text(
        json.dumps(
            {"use_mdns": False, "password": "dummy with spaces", "devices": None}
        )
    )
    monkeypatch.setattr(
        sys, "argv", ["dashboard", "--options", str(path), "--database", ":memory:"]
    )
    with patch("app.main.serve") as serve, patch("app.main.Client") as client:
        client.return_value.cfg = Config(use_mdns=False)
        main()
        assert client.call_args.args[0].password == "dummy with spaces"
        assert serve.call_args.args[0].test_client().get("/").status_code == 200
