"""Application startup and subsystem wiring."""

import os
import sys
import threading

from sensibo_reg.config import ConfigManager, ConfigurationError
from sensibo_reg.defaults import (
    CONFIG_FILENAME,
    OUTDOOR_LATITUDE,
    OUTDOOR_LONGITUDE,
    SENSIBO_API_KEY,
    SENSIBO_DEVICE_ID,
    WEB_HOST,
    WEB_PORT,
    WEB_USERNAME,
)
from sensibo_reg.log_manager import LogManager
from sensibo_reg.logging_setup import setup_logging
from sensibo_reg.outdoor_temp import OutdoorTempFetcher, outdoor_feature_enabled
from sensibo_reg.regulation import regulation_loop
from sensibo_reg.sensibo_client import SensiboClient, SensiboError
from sensibo_reg.state import SharedState
from sensibo_reg.temperature_filter import TemperatureFilter
from sensibo_reg.web.app import create_app


def _prompt_for_api_key() -> tuple[str, SensiboClient]:
    """Prompt the user for a Sensibo API key until a working key is provided."""
    print("\n=== Sensibo API Key Setup ===")
    print("No Sensibo API key is configured.")
    while True:
        candidate = input("Enter your Sensibo API key (Ctrl+C to exit): ").strip()
        if not candidate or candidate == "YOUR_API_KEY_HERE":
            print("API key cannot be empty. Please try again.")
            continue
        client = SensiboClient(candidate)
        try:
            client.list_devices()
            return candidate, client
        except SensiboError as exc:
            print(f"API key did not work ({exc}). Please try again (Ctrl+C to exit).\n")


def main() -> None:
    log = setup_logging()
    root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    config_path = os.path.join(root_dir, CONFIG_FILENAME)

    try:
        config_manager = ConfigManager(config_path)

        api_key = config_manager.get("SENSIBO_API_KEY", SENSIBO_API_KEY).strip()
        if api_key == "YOUR_API_KEY_HERE" or not api_key:
            api_key, client = _prompt_for_api_key()
            config_manager.update_config({"SENSIBO_API_KEY": api_key})
            print(f"API key saved to {CONFIG_FILENAME}\n")
        else:
            client = SensiboClient(api_key)

        # Device picker
        device_id = config_manager.get("SENSIBO_DEVICE_ID", SENSIBO_DEVICE_ID).strip()
        if not device_id:
            try:
                device_id = client.pick_device_interactive()
                config_manager.update_config({"SENSIBO_DEVICE_ID": device_id})
                print(f"Device ID '{device_id}' saved to {CONFIG_FILENAME}\n")
            except SensiboError as exc:
                print(f"ERROR: {exc}")
                sys.exit(1)

        shared_state = SharedState()
        temp_filter = TemperatureFilter(config_manager)
        log_manager = LogManager(config_manager, root_dir)

        outdoor_lat = config_manager.get("OUTDOOR_LATITUDE", OUTDOOR_LATITUDE)
        outdoor_lon = config_manager.get("OUTDOOR_LONGITUDE", OUTDOOR_LONGITUDE)
        if outdoor_feature_enabled(outdoor_lat, outdoor_lon):
            outdoor_fetcher: OutdoorTempFetcher | None = OutdoorTempFetcher(outdoor_lat, outdoor_lon)
            log.info(
                "Outdoor temperature feature enabled (lat=%.2f, lon=%.2f)",
                outdoor_lat, outdoor_lon,
            )
        else:
            outdoor_fetcher = None
            log.info("Outdoor temperature feature disabled (OUTDOOR_LATITUDE/LONGITUDE not configured)")

        # Start regulation loop in a daemon thread
        reg_thread = threading.Thread(
            target=regulation_loop,
            args=(
                client,
                device_id,
                config_manager,
                shared_state,
                temp_filter,
                log_manager,
                outdoor_fetcher,
            ),
            daemon=True,
            name="regulation-loop",
        )
        reg_thread.start()

        # Start Flask (blocking, main thread)
        app = create_app(
            config_manager=config_manager,
            shared_state=shared_state,
            log_manager=log_manager,
            outdoor_enabled=outdoor_fetcher is not None,
            client=client,
            device_id=device_id,
        )
        web_host = config_manager.get("WEB_HOST", WEB_HOST)
        web_port = int(config_manager.get("WEB_PORT", WEB_PORT))
        web_user = config_manager.get("WEB_USERNAME", WEB_USERNAME)

        log.info("Web dashboard: http://localhost:%d", web_port)
        log.info("Login with username '%s'", web_user)
        app.run(host=web_host, port=web_port, debug=False, use_reloader=False)

    except KeyboardInterrupt:
        print("\nExiting.")
        sys.exit(0)
    except ConfigurationError as exc:
        log.critical("Configuration error: %s", exc)
        print(f"\nFATAL CONFIGURATION ERROR: {exc}\n", file=sys.stderr)
        sys.exit(1)
