"""Exponential moving average (EMA) room temperature filter."""

import math
import threading

from sensibo_reg.config import ConfigManager
from sensibo_reg.defaults import SLOW_TAU


class TemperatureFilter:
    """Integrates room temperature samples into an exponential moving average."""

    def __init__(self, config_manager: ConfigManager):
        self.config = config_manager
        self._lock = threading.Lock()
        self.avg_temp: float | None = None
        self.last_sample_epoch: float | None = None

    def update(self, room_temp: float, now_epoch: float) -> float:
        """
        Integrates room temperature into the exponential moving average (EMA) filter:
          AvgTemp = Temp * ALPHA + AvgTemp * (1 - ALPHA)
          ALPHA = 1 - exp(-duration_min / SLOW_TAU)
        On startup / first sample, ALPHA = 1 so AvgTemp is initialized to room_temp.
        """
        slow_tau = self.config.get("SLOW_TAU", SLOW_TAU)
        with self._lock:
            if self.avg_temp is None or self.last_sample_epoch is None:
                self.avg_temp = float(room_temp)
            else:
                duration_min = max(0.0, (now_epoch - self.last_sample_epoch) / 60.0)
                alpha = 1.0 - math.exp(-duration_min / slow_tau)
                self.avg_temp = room_temp * alpha + self.avg_temp * (1.0 - alpha)
            self.last_sample_epoch = now_epoch
            return self.avg_temp
