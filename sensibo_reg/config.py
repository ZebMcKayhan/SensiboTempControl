"""Configuration manager for Sensibo Temperature Regulator."""

import copy
import json
import logging
import os
import tempfile
import threading

from sensibo_reg.defaults import DEFAULT_CONFIG

log = logging.getLogger("sensibo_reg")


class ConfigurationError(Exception):
    """Raised when the configuration file is invalid, corrupted, or unreadable."""
    pass


class ConfigManager:
    """
    Central runtime configuration manager.
    Maintains one active configuration used by the running script, thread-safely,
    and persists updates atomically to sensibo_temp_reg_setting.json.
    """

    def __init__(self, config_path: str):
        self.config_path = config_path
        self._lock = threading.Lock()
        self._config: dict = {}
        self._initialize()

    def _atomic_write(self, data: dict) -> None:
        """Safely write data to a temporary file and atomically replace target."""
        dir_name = os.path.dirname(self.config_path) or "."
        os.makedirs(dir_name, exist_ok=True)
        serializable_data = {}
        for k, v in data.items():
            if k in ("FAN_SPEED_TABLE", "FAN_SPEED_TABLE_REL") and isinstance(v, dict):
                # Serialise integer keys to strings for JSON (prefix + for positive offsets)
                serializable_data[k] = {
                    (f"+{fk}" if fk > 0 else str(fk)): fv
                    for fk, fv in v.items()
                }
            else:
                serializable_data[k] = v

        fd, tmp_path = tempfile.mkstemp(
            prefix="sensibo_cfg_",
            suffix=".tmp",
            dir=dir_name,
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(serializable_data, f, indent=2)
                f.write("\n")
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_path, self.config_path)
        except Exception:
            if os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass
            raise

    def _normalize(self, raw_cfg: dict) -> dict:
        """Normalize types (e.g. FAN_SPEED_TABLE_REL keys to int, numbers to float/int)."""
        cfg = dict(raw_cfg)
        if "FAN_SPEED_TABLE" in cfg and isinstance(cfg["FAN_SPEED_TABLE"], dict):
            # Legacy field — normalize if present but do not use it for regulation
            cfg["FAN_SPEED_TABLE"] = {int(k): int(v) for k, v in cfg["FAN_SPEED_TABLE"].items()}
        if "FAN_SPEED_TABLE_REL" in cfg and isinstance(cfg["FAN_SPEED_TABLE_REL"], dict):
            # Keys are signed offset integers; strip optional leading "+" before int()
            cfg["FAN_SPEED_TABLE_REL"] = {
                int(k): int(v) for k, v in cfg["FAN_SPEED_TABLE_REL"].items()
            }
        if "TARGET_ROOM_TEMP" in cfg:
            cfg["TARGET_ROOM_TEMP"] = round(float(cfg["TARGET_ROOM_TEMP"]), 1)
        if "ROOM_TEMP_OFFSET" in cfg:
            cfg["ROOM_TEMP_OFFSET"] = round(float(cfg["ROOM_TEMP_OFFSET"]), 2)
        if "FAST_THRESHOLD" in cfg:
            cfg["FAST_THRESHOLD"] = round(float(cfg["FAST_THRESHOLD"]), 2)
        if "SLOW_THRESHOLD" in cfg:
            cfg["SLOW_THRESHOLD"] = round(float(cfg["SLOW_THRESHOLD"]), 2)
        if "SLOW_TAU" in cfg:
            cfg["SLOW_TAU"] = int(cfg["SLOW_TAU"])
        if "AC_TEMP_MIN" in cfg:
            cfg["AC_TEMP_MIN"] = int(cfg["AC_TEMP_MIN"])
        if "AC_TEMP_MAX" in cfg:
            cfg["AC_TEMP_MAX"] = int(cfg["AC_TEMP_MAX"])
        if "AC_TEMP_MIN_REL" in cfg:
            cfg["AC_TEMP_MIN_REL"] = int(cfg["AC_TEMP_MIN_REL"])
        if "AC_TEMP_MAX_REL" in cfg:
            cfg["AC_TEMP_MAX_REL"] = int(cfg["AC_TEMP_MAX_REL"])
        if "READ_INTERVAL_MINUTES" in cfg:
            cfg["READ_INTERVAL_MINUTES"] = int(cfg["READ_INTERVAL_MINUTES"])
        if "CHECK_INTERVAL_MINUTES" in cfg:
            cfg["CHECK_INTERVAL_MINUTES"] = int(cfg["CHECK_INTERVAL_MINUTES"])
        if "WEB_PORT" in cfg:
            cfg["WEB_PORT"] = int(cfg["WEB_PORT"])
        if "OUTDOOR_LATITUDE" in cfg:
            cfg["OUTDOOR_LATITUDE"] = round(float(cfg["OUTDOOR_LATITUDE"]), 2)
        if "OUTDOOR_LONGITUDE" in cfg:
            cfg["OUTDOOR_LONGITUDE"] = round(float(cfg["OUTDOOR_LONGITUDE"]), 2)
        return cfg

    def _validate(self, cfg: dict) -> None:
        """Validate configuration values before applying or saving."""
        ac_min = cfg.get("AC_TEMP_MIN")
        ac_max = cfg.get("AC_TEMP_MAX")
        if not isinstance(ac_min, (int, float)) or not isinstance(ac_max, (int, float)):
            raise ValueError("AC_TEMP_MIN and AC_TEMP_MAX must be numeric.")
        if ac_min >= ac_max:
            raise ValueError(f"AC_TEMP_MIN ({ac_min}) must be less than AC_TEMP_MAX ({ac_max}).")

        rel_min = cfg.get("AC_TEMP_MIN_REL")
        rel_max = cfg.get("AC_TEMP_MAX_REL")
        if not isinstance(rel_min, (int, float)) or not isinstance(rel_max, (int, float)):
            raise ValueError("AC_TEMP_MIN_REL and AC_TEMP_MAX_REL must be numeric.")
        if rel_min >= rel_max:
            raise ValueError(f"AC_TEMP_MIN_REL ({rel_min}) must be less than AC_TEMP_MAX_REL ({rel_max}).")

        target = cfg.get("TARGET_ROOM_TEMP")
        if not isinstance(target, (int, float)):
            raise ValueError("TARGET_ROOM_TEMP must be numeric.")
        if target < ac_min or target > ac_max:
            raise ValueError(
                f"TARGET_ROOM_TEMP ({target}°C) must be between AC_TEMP_MIN ({ac_min}°C) and AC_TEMP_MAX ({ac_max}°C)."
            )

        offset = cfg.get("ROOM_TEMP_OFFSET")
        if not isinstance(offset, (int, float)):
            raise ValueError("ROOM_TEMP_OFFSET must be numeric.")

        for param in ("FAST_THRESHOLD", "SLOW_THRESHOLD", "SLOW_TAU", "READ_INTERVAL_MINUTES", "CHECK_INTERVAL_MINUTES"):
            val = cfg.get(param)
            if not isinstance(val, (int, float)) or val <= 0:
                raise ValueError(f"{param} must be a positive number.")

        # Validate FAN_SPEED_TABLE_REL (the active relative fan-speed table)
        fan_rel_table = cfg.get("FAN_SPEED_TABLE_REL")
        if not isinstance(fan_rel_table, dict):
            raise ValueError("FAN_SPEED_TABLE_REL must be a dictionary.")
        for offset_k, speed_v in fan_rel_table.items():
            if not isinstance(offset_k, int) or not isinstance(speed_v, int):
                raise ValueError("FAN_SPEED_TABLE_REL keys and values must be integers.")
            if speed_v not in range(1, 7):
                raise ValueError(f"Invalid fan speed {speed_v} for offset {offset_k:+d}; must be 1-6.")

        # Legacy FAN_SPEED_TABLE — validate only if present (unused by regulation)
        fan_table = cfg.get("FAN_SPEED_TABLE")
        if fan_table is not None:
            if not isinstance(fan_table, dict):
                raise ValueError("FAN_SPEED_TABLE must be a dictionary.")
            for temp_k, speed_v in fan_table.items():
                if not isinstance(temp_k, int) or not isinstance(speed_v, int):
                    raise ValueError("FAN_SPEED_TABLE keys and values must be integers.")
                if speed_v not in range(1, 7):
                    raise ValueError(f"Invalid fan speed {speed_v} for temp {temp_k}; must be 1-6.")

        port = cfg.get("WEB_PORT")
        if not isinstance(port, int) or not (1 <= port <= 65535):
            raise ValueError("WEB_PORT must be an integer between 1 and 65535.")

    def _initialize(self) -> None:
        """
        Load configuration from disk, creating default or filling missing keys as needed.
        """
        with self._lock:
            if not os.path.exists(self.config_path):
                log.info("Configuration file '%s' not found. Creating with default settings.", self.config_path)
                default_data = copy.deepcopy(DEFAULT_CONFIG)
                self._validate(default_data)
                self._atomic_write(default_data)
                self._config = self._normalize(default_data)
                return

            try:
                with open(self.config_path, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
            except Exception as exc:
                log.error("Failed to read configuration file '%s': %s", self.config_path, exc)
                raise ConfigurationError(
                    f"Configuration file '{self.config_path}' is invalid or cannot be read: {exc}"
                ) from exc

            if not isinstance(loaded, dict):
                raise ConfigurationError(
                    f"Configuration file '{self.config_path}' must contain a JSON object, got {type(loaded).__name__}."
                )

            # Check for missing parameters and fill them from defaults
            missing_keys = [k for k in DEFAULT_CONFIG if k not in loaded]
            if missing_keys:
                log.info(
                    "Populating missing configuration parameters from defaults in '%s': %s",
                    self.config_path, ", ".join(missing_keys),
                )
                for k in missing_keys:
                    loaded[k] = copy.deepcopy(DEFAULT_CONFIG[k])

            normalized = self._normalize(loaded)
            self._validate(normalized)

            # If there were missing parameters, persist the completed configuration back to file
            if missing_keys:
                self._atomic_write(normalized)

            self._config = normalized
            log.info("Configuration loaded successfully from '%s'.", self.config_path)

    def get(self, key: str, default=None):
        with self._lock:
            return self._config.get(key, default)

    def get_all(self) -> dict:
        with self._lock:
            return copy.deepcopy(self._config)

    def update_config(self, updates: dict) -> dict:
        """
        Thread-safely update configuration parameters.
        Validates candidate, saves atomically to disk, and updates active config.
        """
        with self._lock:
            candidate = copy.deepcopy(self._config)
            for k, v in updates.items():
                candidate[k] = v
            normalized = self._normalize(candidate)
            self._validate(normalized)
            self._atomic_write(normalized)
            self._config = normalized
            log.info("Active configuration updated and saved: %s", list(updates.keys()))
            return copy.deepcopy(self._config)

    def adjust_target_temp(self, delta: float) -> float:
        """Adjust TARGET_ROOM_TEMP by delta (e.g. +0.1 or -0.1) atomically."""
        with self._lock:
            cur_target = self._config.get("TARGET_ROOM_TEMP", 22.4)
            new_target = round(cur_target + delta, 1)
            min_temp = self._config.get("AC_TEMP_MIN", 8)
            max_temp = self._config.get("AC_TEMP_MAX", 30)
            if new_target < min_temp or new_target > max_temp:
                raise ValueError(
                    f"Target temperature {new_target:.1f}°C is outside limits ({min_temp}°C - {max_temp}°C)"
                )
            candidate = copy.deepcopy(self._config)
            candidate["TARGET_ROOM_TEMP"] = new_target
            normalized = self._normalize(candidate)
            self._validate(normalized)
            self._atomic_write(normalized)
            self._config = normalized
            log.info("Target room temperature adjusted to %.1f°C", new_target)
            return new_target
