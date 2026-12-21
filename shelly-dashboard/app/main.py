import argparse
import json
import logging
from pathlib import Path

from waitress import serve

from .api import create_app
from .client import Client
from .config import Config
from .fleet import Fleet
from .store import Store


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--options", type=Path)
    parser.add_argument("--database", default="shelly.sqlite3")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=5000)
    options = parser.add_argument_group("options")
    for name in ("devices", "network", "user", "password", "log-level"):
        options.add_argument("--" + name)
    for name in ("timeout", "refresh", "mdns-timeout"):
        options.add_argument("--" + name, type=int)
    options.add_argument(
        "--no-mdns", action="store_false", dest="use_mdns", default=None
    )
    options.add_argument("--read-only", action="store_true", default=None)
    args = vars(parser.parse_args())
    path = args.pop("options")
    database, host, port = args.pop("database"), args.pop("host"), args.pop("port")
    config = json.loads(path.read_text(encoding="utf-8")) if path else {}
    config.update({k: v for k, v in args.items() if v is not None})
    cfg = Config(**{k: v for k, v in config.items() if v is not None})
    logging.basicConfig(
        level=cfg.log_level.upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    fleet = Fleet(Client(cfg), Store(database))
    try:
        fleet.start()
        serve(create_app(fleet), host=host, port=port, threads=8)
    finally:
        fleet.close()


if __name__ == "__main__":
    main()
