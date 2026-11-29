"""Outdoor temperature fetcher (Open-Meteo API)."""

import logging
import threading
from datetime import datetime, timedelta

import requests

log = logging.getLogger("sensibo_reg")

_OUTDOOR_TEMP_MAX_AGE = 3600   # seconds — readings older than this are not logged or shown


def outdoor_feature_enabled(lat: float, lon: float) -> bool:
    """Feature is active when either coordinate is outside the ±0.001° dead-band."""
    return abs(lat) > 0.001 or abs(lon) > 0.001


class OutdoorTempFetcher:
    """
    Fetches outdoor temperature from the Open-Meteo API once per regulation cycle.

    Timestamp handling
    ------------------
    Open-Meteo returns a 'current.time' field that may be in the past (a recent
    measurement) or the future (a forecast for the next interval).  To avoid
    overwriting a usable past reading with a future one, readings are stored in
    a dict keyed by their API timestamp.  Each unique timestamp is an independent
    slot; same-timestamp fetches overwrite (temp update for the same interval).
    A new future timestamp from the API does NOT overwrite a different timestamp
    already stored (e.g. a past reading that is still being logged consecutively).
    A reading is eligible for logging at the first regulation cycle whose
    wall-clock time is >= the reading's API timestamp AND the reading is no more
    than _OUTDOOR_TEMP_MAX_AGE (1 h) old.
    """

    OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
    MAX_AGE_SECONDS = _OUTDOOR_TEMP_MAX_AGE

    def __init__(self, latitude: float, longitude: float):
        self.latitude  = round(latitude,  2)
        self.longitude = round(longitude, 2)
        self._lock = threading.Lock()
        # {api_time (datetime) -> {"temp": float, "fetch_time": datetime}}
        self._readings: dict = {}
        # Latest raw fetch result — always updated, used for the status widget
        self._last_fetch_temp: float | None = None
        self._last_fetch_api_time: datetime | None = None

    def fetch(self, now: datetime) -> None:
        """
        Call the Open-Meteo API and store the result keyed by its API timestamp.
        On failure, logs a warning but does not raise.
        """
        try:
            resp = requests.get(
                self.OPEN_METEO_URL,
                params={
                    "latitude":  self.latitude,
                    "longitude": self.longitude,
                    "current":   "temperature_2m",
                    "timezone":  "auto",
                },
                timeout=10,
            )
            resp.raise_for_status()
            data    = resp.json()
            current = data.get("current", {})
            temp_raw = current.get("temperature_2m")
            time_raw = current.get("time")
            if temp_raw is None or time_raw is None:
                log.warning("Outdoor temp: unexpected Open-Meteo response (missing fields)")
                return
            # API returns "YYYY-MM-DDTHH:MM" (no seconds component)
            api_time = datetime.strptime(time_raw, "%Y-%m-%dT%H:%M")
            temp     = float(temp_raw)

            with self._lock:
                # Same-timestamp fetches overwrite; different timestamps coexist
                self._readings[api_time] = {"temp": temp, "fetch_time": now}
                self._last_fetch_temp     = temp
                self._last_fetch_api_time = api_time
                # Prune readings too old to ever be useful (> MAX_AGE + 10 min buffer)
                cutoff = now - timedelta(seconds=self.MAX_AGE_SECONDS + 600)
                self._readings = {t: v for t, v in self._readings.items() if t >= cutoff}

        except requests.RequestException as exc:
            log.warning("Outdoor temp fetch failed: %s", exc)
        except (ValueError, KeyError, AttributeError) as exc:
            log.warning("Outdoor temp parse error: %s", exc)

    def get_loggable_temp(self, now: datetime) -> float | None:
        """
        Return the temperature value to write to the log this cycle, or None.

        Selects the most recent API timestamp that is <= now (past or present) and
        no more than MAX_AGE_SECONDS old.  Future-timestamped readings are skipped
        (not yet due).  Consecutive cycles with no new past timestamp keep returning
        the same reading until it ages out at MAX_AGE_SECONDS.
        """
        with self._lock:
            past = {t: v for t, v in self._readings.items() if t <= now}
            if not past:
                return None
            best_time = max(past.keys())
            age = (now - best_time).total_seconds()
            if age > self.MAX_AGE_SECONDS:
                return None
            return past[best_time]["temp"]

    def get_status(self) -> tuple[float | None, datetime | None]:
        """
        Return (latest_temp, latest_api_time) for the status widget.
        Always returns the most recent fetch result regardless of timestamp age.
        The caller is responsible for the >1 h staleness check.
        """
        with self._lock:
            return self._last_fetch_temp, self._last_fetch_api_time
