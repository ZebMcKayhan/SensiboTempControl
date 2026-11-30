"""Thread-safe shared application state."""

import threading


class SharedState:
    """Thread-safe container for the latest telemetry and regulation status."""

    def __init__(self):
        self._lock = threading.Lock()
        self._state: dict = {}

    def update(self, **kwargs) -> None:
        with self._lock:
            self._state.update(kwargs)

    def get(self) -> dict:
        with self._lock:
            return dict(self._state)
