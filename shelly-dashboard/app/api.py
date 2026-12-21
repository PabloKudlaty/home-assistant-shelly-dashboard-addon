import csv
import io

from flask import Flask, Response, jsonify, render_template, request
from werkzeug.exceptions import HTTPException

from .config import address
from .fleet import Fleet, OperationError


def body() -> dict:
    data = request.get_json()
    if not isinstance(data, dict):
        raise OperationError("Expected a JSON object", 400)
    return data


def create_app(fleet: Fleet) -> Flask:
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = 8192

    @app.before_request
    def access():
        if not fleet.cfg.direct_access and request.remote_addr != "172.30.32.2":
            raise OperationError("Ingress only", 403)
        if request.method in ("POST", "DELETE", "PATCH"):
            if request.headers.get("Sec-Fetch-Site") == "cross-site":
                raise OperationError("Cross-site request denied", 403)
            if fleet.cfg.read_only and request.endpoint not in (
                "batch",
                "firmware",
                "web",
            ):
                raise OperationError("Read-only dashboard", 403)

    @app.errorhandler(OperationError)
    def failure(e):
        return jsonify(success=False, error=str(e), message=str(e)), e.status

    @app.errorhandler(HTTPException)
    def http_error(e):
        return jsonify(success=False, error=e.description), e.code

    @app.after_request
    def headers(response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; object-src 'none'; base-uri 'none'"
        )
        return response

    @app.get("/")
    def home():
        return render_template("index.html", refresh=fleet.cfg.refresh)

    @app.get("/api/devices")
    def devices():
        return jsonify(fleet.snapshot())

    @app.get("/api/summary")
    def summary():
        return jsonify(fleet.snapshot()["summary"])

    @app.get("/api/export.<fmt>")
    def export(fmt):
        rows = fleet.snapshot()["devices"]
        if fmt == "json":
            response = jsonify(rows)
        elif fmt == "csv":
            stream = io.StringIO()
            fields = (
                "uid",
                "ip",
                "alias",
                "room",
                "favorite",
                "device_name",
                "model",
                "generation",
                "status",
                "last_seen",
                "total_power_w",
                "energy_wh",
                "wifi_rssi",
                "uptime",
                "firmware_current",
                "firmware_latest",
                "firmware_status",
                "health_score",
            )
            writer = csv.writer(stream)
            writer.writerow(fields)
            for row in rows:
                writer.writerow(
                    [
                        "'" + v
                        if isinstance(v, str)
                        and v.lstrip().startswith(("=", "+", "-", "@"))
                        else v
                        for v in (row[k] for k in fields)
                    ]
                )
            response = Response(stream.getvalue(), mimetype="text/csv")
        else:
            raise OperationError("Unknown format", 404)
        response.headers["Content-Disposition"] = f'attachment; filename="shelly.{fmt}"'
        return response

    @app.post("/api/refresh", defaults={"task": "refresh"})
    @app.post("/api/discover", defaults={"task": "discover"})
    @app.post("/api/firmware/check", defaults={"task": "firmware"})
    def batch(task):
        fleet.start_batch(task)
        return jsonify(ok=True), 202

    @app.post("/api/devices/add")
    def add():
        try:
            ip = address(body().get("ip", ""))
        except ValueError as e:
            raise OperationError(str(e), 400) from e
        fleet.add(ip)
        return jsonify(ok=True), 202

    @app.route("/api/device/<ip>", methods=["PATCH", "DELETE"])
    def edit(ip):
        changes = None
        if request.method == "PATCH":
            changes = body()
            if not changes or changes.keys() - {"alias", "room", "favorite", "ignored"}:
                raise OperationError("Unknown or missing field", 400)
            for key, value in changes.items():
                if key in ("alias", "room"):
                    if not isinstance(value, str) or len(value) > 80:
                        raise OperationError("Expected text up to 80 characters", 400)
                    changes[key] = value.strip()
                elif not isinstance(value, bool):
                    raise OperationError("Expected a boolean", 400)
        fleet.edit(ip, changes)
        return jsonify(ok=True)

    @app.get("/api/device/<ip>/history")
    def history(ip):
        return jsonify(fleet.history(ip))

    @app.post("/api/device/<ip>/firmware/check")
    def firmware(ip):
        return jsonify(fleet.run_one(ip, "firmware"))

    @app.post("/api/device/<ip>/web/check")
    def web(ip):
        return jsonify(fleet.run_one(ip, "web"))

    @app.post("/api/device/<ip>/relay/<int:rid>/<action>")
    def relay(ip, rid, action):
        if action not in ("on", "off", "toggle"):
            raise OperationError("Unknown action", 400)
        fleet.run_one(ip, "relay", rid, action)
        return jsonify(success=True, message="OK")

    return app
