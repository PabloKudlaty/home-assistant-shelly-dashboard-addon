#!/bin/sh
set -eu
exec python -m app.main --options /data/options.json --database /data/shelly.sqlite3
