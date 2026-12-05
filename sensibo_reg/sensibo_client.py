"""Sensibo API client."""

import logging
import time

import requests

log = logging.getLogger("sensibo_reg")

SENSIBO_API_BASE = "https://home.sensibo.com/api/v2"

# Map integer fan speeds to Sensibo API string values
INT_TO_FAN = {
    1: "quiet",
    2: "low",
    3: "medium_low",
    4: "medium",
    5: "medium_high",
    6: "high",
}


class SensiboError(Exception):
    pass


class SensiboClient:
    def __init__(self, api_key: str):
        self.api_key = api_key
        self.session = requests.Session()
        self.session.params = {"apiKey": api_key}  # type: ignore[assignment]

    def _request(self, method: str, path: str, **kwargs) -> dict:
        url = SENSIBO_API_BASE + path
        last_exc: Exception | None = None
        for attempt in range(3):
            try:
                resp = self.session.request(method, url, timeout=15, **kwargs)
                if resp.status_code >= 500:
                    raise SensiboError(f"Server error {resp.status_code}")
                resp.raise_for_status()
                data = resp.json()
                if data.get("status") != "success":
                    raise SensiboError(f"API error: {data}")
                return data
            except (requests.RequestException, SensiboError) as exc:
                last_exc = exc
                if attempt < 2:
                    wait = 2 ** attempt
                    log.warning("API call failed (attempt %d/3): %s — retrying in %ds", attempt + 1, exc, wait)
                    time.sleep(wait)
        raise SensiboError(f"API call failed after 3 attempts: {last_exc}") from last_exc

    def list_devices(self) -> list[dict]:
        data = self._request("GET", "/users/me/pods", params={"fields": "id,room"})
        return data.get("result", [])

    def get_pod_data(self, device_id: str) -> dict:
        """
        Fetch current acState and measurements in one API call.
        Both are embedded directly in the pod object — there is no separate
        working /acStates or /measurements endpoint for current readings.
        """
        data = self._request(
            "GET", "/users/me/pods",
            params={"fields": "id,acState,measurements"},
        )
        for pod in data.get("result", []):
            if pod.get("id") == device_id:
                return pod
        raise SensiboError(f"Device '{device_id}' not found in account")

    def set_ac_state_fields(self, device_id: str, current_state: dict, updates: dict) -> dict:
        """
        Apply *updates* to the AC state in a single API call.

        Sends the full acState with the requested fields overridden.  This
        avoids multiple round-trips (and multiple AC beeps) when we need to
        change both targetTemperature and fanLevel simultaneously.
        """
        new_state = dict(current_state)
        new_state.pop("timestamp", None)
        new_state.update(updates)
        return self._request(
            "POST",
            f"/pods/{device_id}/acStates",
            json={"acState": new_state},
        )

    def set_ac_state_field(self, device_id: str, field: str, value) -> None:
        """Change a single field of the AC state (e.g. targetTemperature, fanLevel)."""
        self._request(
            "PATCH",
            f"/pods/{device_id}/acStates/{field}",
            json={"newValue": value},
        )

    def pick_device_interactive(self) -> str:
        """Print available devices and prompt the user to choose one."""
        devices = self.list_devices()
        if not devices:
            raise SensiboError("No devices found on this account.")
        print("\n=== Sensibo Device Picker ===")
        for i, d in enumerate(devices, 1):
            name = d.get("room", {}).get("name", "Unknown")
            print(f"  {i}. {name}  (ID: {d['id']})")
        while True:
            try:
                choice = int(input(f"Select device [1-{len(devices)}]: "))
                if 1 <= choice <= len(devices):
                    chosen = devices[choice - 1]
                    dev_id = chosen["id"]
                    name = chosen.get("room", {}).get("name", "Unknown")
                    print(f"\nUsing: {name} ({dev_id})")
                    print(f"SENSIBO_DEVICE_ID = \"{dev_id}\" will be added to the config file.\n")
                    return dev_id
            except ValueError:
                pass
            print("Invalid choice, try again.")
