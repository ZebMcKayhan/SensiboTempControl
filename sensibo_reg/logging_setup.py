"""Logging setup for Sensibo Temperature Regulator."""

import logging


def setup_logging() -> logging.Logger:
    """Configure console logging and return the application logger."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    return logging.getLogger("sensibo_reg")
