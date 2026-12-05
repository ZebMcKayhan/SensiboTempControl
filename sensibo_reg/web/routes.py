"""Flask routes and API endpoints."""

import logging
import math
from datetime import datetime
from functools import wraps

from flask import Flask, jsonify, redirect, render_template, request, session, url_for

from sensibo_reg.config import ConfigManager
from sensibo_reg.defaults import (
    AC_TEMP_MAX,
    AC_TEMP_MAX_REL,
    AC_TEMP_MIN,
    AC_TEMP_MIN_REL,
    TARGET_ROOM_TEMP,
    WEB_PASSWORD,
    WEB_USERNAME,
)
from sensibo_reg.log_manager import LogManager
from sensibo_reg.sensibo_client import SensiboClient, SensiboError
from sensibo_reg.state import SharedState

log = logging.getLogger("sensibo_reg")


def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get("logged_in"):
            return redirect(url_for("login_page", next=request.url))
        return f(*args, **kwargs)
    return decorated


def register_routes(
    app: Flask,
    config_manager: ConfigManager,
    shared_state: SharedState,
    log_manager: LogManager,
    outdoor_enabled: bool,
    client: SensiboClient | None = None,
    device_id: str = "",
) -> None:
    """Register all web and API routes on the given Flask app."""

    @app.route("/login", methods=["GET", "POST"])
    def login_page():
        error = None
        if request.method == "POST":
            web_user = config_manager.get("WEB_USERNAME", WEB_USERNAME)
            web_pass = config_manager.get("WEB_PASSWORD", WEB_PASSWORD)
            if (request.form.get("username") == web_user and
                    request.form.get("password") == web_pass):
                session["logged_in"] = True
                return redirect(request.args.get("next") or url_for("dashboard"))
            error = "Invalid username or password."
        return render_template("login.html", error=error)

    @app.route("/logout")
    def logout():
        session.clear()
        return redirect(url_for("login_page"))

    @app.route("/")
    @login_required
    def dashboard():
        s = shared_state.get()
        rows = log_manager.read_event_rows(max_rows=20)   # only rows where something changed

        cfg = config_manager.get_all()
        target_temp = cfg.get("TARGET_ROOM_TEMP", TARGET_ROOM_TEMP)
        base = math.floor(target_temp)
        dyn_min = max(cfg.get("AC_TEMP_MIN", AC_TEMP_MIN), base + cfg.get("AC_TEMP_MIN_REL", AC_TEMP_MIN_REL))
        dyn_max = min(cfg.get("AC_TEMP_MAX", AC_TEMP_MAX), base + cfg.get("AC_TEMP_MAX_REL", AC_TEMP_MAX_REL))

        # Outdoor temp display values for initial page render
        outdoor_temp_display = "—"
        outdoor_temp_time_display = ""
        if outdoor_enabled:
            od_temp = s.get("outdoor_temp")
            od_time_iso = s.get("outdoor_temp_time")
            if od_temp is not None and od_time_iso is not None:
                try:
                    od_time_dt = datetime.strptime(od_time_iso, "%Y-%m-%dT%H:%M")
                    age_secs = (datetime.now() - od_time_dt).total_seconds()
                    outdoor_temp_time_display = od_time_dt.strftime("%H:%M")
                    outdoor_temp_display = "N/A" if age_secs > 3600 else f"{od_temp:.1f}"
                except (ValueError, TypeError):
                    pass

        return render_template(
            "dashboard.html",
            s=s,
            rows=rows,
            target=target_temp,
            dyn_min=dyn_min,
            dyn_max=dyn_max,
            cfg=cfg,
            outdoor_enabled=outdoor_enabled,
            outdoor_temp_display=outdoor_temp_display,
            outdoor_temp_time_display=outdoor_temp_time_display,
        )

    @app.route("/api/status")
    @login_required
    def api_status():
        s = shared_state.get()
        s["target_room_temp"] = config_manager.get("TARGET_ROOM_TEMP", TARGET_ROOM_TEMP)
        return jsonify(s)

    @app.route("/api/target_temp", methods=["POST"])
    @login_required
    def api_target_temp():
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return jsonify({"error": "Invalid JSON body"}), 400

        min_temp = config_manager.get("AC_TEMP_MIN", AC_TEMP_MIN)
        max_temp = config_manager.get("AC_TEMP_MAX", AC_TEMP_MAX)

        if "delta" in payload:
            try:
                delta = float(payload["delta"])
            except (ValueError, TypeError):
                return jsonify({"error": "Invalid delta value"}), 400
            try:
                new_target = config_manager.adjust_target_temp(delta)
            except ValueError as exc:
                return jsonify({"error": str(exc)}), 400
            except Exception as exc:
                log.error("Failed to persist target temperature update: %s", exc)
                return jsonify({"error": f"Failed to persist configuration: {exc}"}), 500
        elif "target_room_temp" in payload or "target_temp" in payload:
            raw_val = payload.get("target_room_temp", payload.get("target_temp"))
            try:
                target_val = round(float(raw_val), 1)
            except (ValueError, TypeError):
                return jsonify({"error": "Invalid target temperature value"}), 400
            if target_val < min_temp or target_val > max_temp:
                return jsonify({
                    "error": f"Target temperature {target_val:.1f}°C is outside limits ({min_temp}°C - {max_temp}°C)"
                }), 400
            try:
                config_manager.update_config({"TARGET_ROOM_TEMP": target_val})
                new_target = target_val
            except ValueError as exc:
                return jsonify({"error": str(exc)}), 400
            except Exception as exc:
                log.error("Failed to persist target temperature update: %s", exc)
                return jsonify({"error": f"Failed to persist configuration: {exc}"}), 500
        elif payload.get("action") == "increase":
            try:
                new_target = config_manager.adjust_target_temp(0.1)
            except ValueError as exc:
                return jsonify({"error": str(exc)}), 400
            except Exception as exc:
                log.error("Failed to persist target temperature update: %s", exc)
                return jsonify({"error": f"Failed to persist configuration: {exc}"}), 500
        elif payload.get("action") == "decrease":
            try:
                new_target = config_manager.adjust_target_temp(-0.1)
            except ValueError as exc:
                return jsonify({"error": str(exc)}), 400
            except Exception as exc:
                log.error("Failed to persist target temperature update: %s", exc)
                return jsonify({"error": f"Failed to persist configuration: {exc}"}), 500
        else:
            return jsonify({"error": "Missing delta, target_room_temp, or action"}), 400

        return jsonify({
            "status": "ok",
            "target_room_temp": new_target,
            "min": min_temp,
            "max": max_temp,
        })

    @app.route("/api/force_update", methods=["POST"])
    @login_required
    def api_force_update():
        """Re-send the current Sensibo acState to the AC unit."""
        if client is None or not device_id:
            return jsonify({"error": "Sensibo client not configured"}), 503

        try:
            pod = client.get_pod_data(device_id)
            ac_state = pod.get("acState", {})
            if not ac_state:
                raise SensiboError("No acState returned from Sensibo")

            resp = client.set_ac_state_fields(device_id, ac_state, {})
        except SensiboError as exc:
            log.error("Force update failed: %s", exc)
            return jsonify({"error": str(exc)}), 502

        ac_set_temp = ac_state.get("targetTemperature")
        ac_mode = str(ac_state.get("mode", "")).lower()
        ac_on = ac_state.get("on", False)
        ac_fan = ac_state.get("fanLevel", "")
        shared_state.update(
            ac_set_temp=ac_set_temp,
            ac_mode=ac_mode,
            ac_on=ac_on,
            ac_fan=ac_fan,
        )

        result = resp.get("result", {}) if isinstance(resp, dict) else {}
        changed_props = result.get("changedProperties", [])
        cmd_status = result.get("status", "unknown")
        log.info(
            "Force update sent to Sensibo (on=%s, mode=%s, target=%s°C, fan=%s) — status=%s, changedProperties=%s",
            ac_on, ac_mode, ac_set_temp, ac_fan, cmd_status, changed_props,
        )

        return jsonify({
            "status": "ok",
            "command_status": cmd_status,
            "changed_properties": changed_props,
            "ac_state": {
                "on": ac_on,
                "mode": ac_mode,
                "targetTemperature": ac_set_temp,
                "fanLevel": ac_fan,
            },
        })

    @app.route("/api/config", methods=["GET", "POST"])
    @login_required
    def api_config():
        if request.method == "GET":
            cfg = config_manager.get_all()
            # Credentials are kept confidential
            safe_cfg = {
                k: v for k, v in cfg.items()
                if k not in ("SENSIBO_API_KEY", "WEB_PASSWORD", "SESSION_SECRET_KEY")
            }
            return jsonify(safe_cfg)

        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return jsonify({"error": "Invalid JSON body"}), 400

        allowed_runtime_fields = {"TARGET_ROOM_TEMP", "ROOM_TEMP_OFFSET"}
        updates = {k: v for k, v in payload.items() if k in allowed_runtime_fields}
        if not updates:
            return jsonify({"error": "No valid runtime configuration fields provided for update"}), 400

        try:
            config_manager.update_config(updates)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        except Exception as exc:
            log.error("Failed to persist configuration update: %s", exc)
            return jsonify({"error": f"Failed to persist configuration: {exc}"}), 500

        return jsonify({"status": "ok", "updated": updates})

    @app.route("/api/chart")
    @login_required
    def api_chart():
        """
        Return chart data for the requested time window.

        Query parameters:
          view — '24h' (default), 'day', 'week', 'month'
          date — 'YYYY-MM-DD' anchor date (default: today)
        """
        view = request.args.get("view", "").strip().lower()
        if view not in ("24h", "day", "week", "month"):
            view = "24h"

        date_str = request.args.get("date")
        data = log_manager.read_chart_data(view=view, date_str=date_str)
        return jsonify(data)

    @app.route("/api/events")
    @login_required
    def api_events():
        """Return the most-recent event rows (changed=='yes') as JSON for live table refresh."""
        rows = log_manager.read_event_rows(max_rows=20)
        return jsonify(rows)

    @app.route("/log")
    @login_required
    def log_view():
        rows = log_manager.read_log_rows(max_rows=500)
        return render_template("log.html", rows=rows)
