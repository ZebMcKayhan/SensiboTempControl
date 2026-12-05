"""Flask application factory."""

from flask import Flask

from sensibo_reg.config import ConfigManager
from sensibo_reg.defaults import SESSION_SECRET_KEY
from sensibo_reg.log_manager import LogManager
from sensibo_reg.sensibo_client import SensiboClient
from sensibo_reg.state import SharedState
from sensibo_reg.web.routes import register_routes


def create_app(
    config_manager: ConfigManager,
    shared_state: SharedState,
    log_manager: LogManager,
    outdoor_enabled: bool,
    client: SensiboClient | None = None,
    device_id: str = "",
) -> Flask:
    """Create and configure the Flask web application."""
    app = Flask(
        __name__,
        template_folder="templates",
        static_folder="static",
    )
    app.secret_key = config_manager.get("SESSION_SECRET_KEY", SESSION_SECRET_KEY)

    register_routes(
        app,
        config_manager,
        shared_state,
        log_manager,
        outdoor_enabled,
        client=client,
        device_id=device_id,
    )
    return app
