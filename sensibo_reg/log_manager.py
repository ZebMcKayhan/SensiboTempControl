"""CSV logging, event retrieval, and chart data aggregation."""

import calendar
import csv
import itertools
import os
import threading
from datetime import datetime, timedelta

from sensibo_reg.config import ConfigManager
from sensibo_reg.defaults import LOG_FILE, TARGET_ROOM_TEMP

LOG_FIELDS = [
    "timestamp",
    "target_room_temp",
    "room_temp",
    "average_temp",
    "ac_set_temp",
    "ac_action",
    "fan_action",
    "changed",
    "outdoor_temp",
]


class LogManager:
    """Thread-safe CSV log reader/writer and chart data extractor."""

    def __init__(self, config_manager: ConfigManager, root_dir: str):
        self.config = config_manager
        self.root_dir = root_dir
        self._lock = threading.Lock()

    def _log_file_path(self) -> str:
        log_file = self.config.get("LOG_FILE", LOG_FILE)
        # If explicit path exists, use it directly
        if os.path.exists(log_file):
            return log_file
        # Check if a file with the same basename exists in the root directory
        local_path = os.path.join(self.root_dir, os.path.basename(log_file))
        if os.path.exists(local_path):
            return local_path
        if os.path.isabs(log_file):
            return log_file
        return os.path.join(self.root_dir, log_file)

    def append_log_row(self, row: dict) -> None:
        """Append one CSV row to the log file (thread-safe)."""
        path = self._log_file_path()
        log_dir = os.path.dirname(path)
        if log_dir:
            os.makedirs(log_dir, exist_ok=True)
        write_header = not os.path.exists(path)
        with self._lock:
            with open(path, "a", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=LOG_FIELDS)
                if write_header:
                    writer.writeheader()
                writer.writerow(row)

    def read_log_rows(self, max_rows: int = 200) -> list[dict]:
        """Return up to *max_rows* most-recent log rows, newest first."""
        path = self._log_file_path()
        if not os.path.exists(path):
            return []
        with self._lock:
            with open(path, "r", newline="", encoding="utf-8") as f:
                rows = list(csv.DictReader(f))
        return list(reversed(rows[-max_rows:]))

    def read_event_rows(self, max_rows: int = 50) -> list[dict]:
        """
        Return up to *max_rows* most-recent log rows where something changed
        (changed == 'yes'), newest first.  Falls back to all rows if the
        'changed' column is absent (old log files without that column).
        """
        path = self._log_file_path()
        if not os.path.exists(path):
            return []
        with self._lock:
            with open(path, "r", newline="", encoding="utf-8") as f:
                rows = list(csv.DictReader(f))
        # If old log file has no 'changed' column, return everything
        if rows and "changed" not in rows[0]:
            return list(reversed(rows[-max_rows:]))
        event_rows = [r for r in rows if r.get("changed") == "yes"]
        return list(reversed(event_rows[-max_rows:]))

    def read_chart_data(self, view: str = "24h", date_str: str | None = None) -> dict:
        """
        Return chart points and metadata for the requested view and date.

        Views:
          - '24h': rolling 24 hours ending now
          - 'day': single calendar day (00:00 to 24:00)
          - 'week': Monday 00:00 to Sunday 24:00
          - 'month': 1st of month 00:00 to last day of month 24:00
        """
        today = datetime.now().date()
        if date_str:
            try:
                d = datetime.strptime(date_str, "%Y-%m-%d").date()
            except ValueError:
                d = today
        else:
            d = today

        now = datetime.now()
        can_go_next = False

        if view == "day":
            start_dt = datetime(d.year, d.month, d.day, 0, 0, 0)
            end_dt = datetime(d.year, d.month, d.day, 23, 59, 59)
            label = d.strftime("%A, %d %b %Y")
            can_go_next = (d < today)
        elif view == "week":
            # Monday is weekday 0
            monday = d - timedelta(days=d.weekday())
            sunday = monday + timedelta(days=6)
            start_dt = datetime(monday.year, monday.month, monday.day, 0, 0, 0)
            end_dt = datetime(sunday.year, sunday.month, sunday.day, 23, 59, 59)
            iso_year, iso_week, _ = monday.isocalendar()
            label = f"Week {iso_week}, {iso_year} ({monday.strftime('%d %b')} - {sunday.strftime('%d %b')})"
            today_monday = today - timedelta(days=today.weekday())
            can_go_next = (monday < today_monday)
        elif view == "month":
            last_day = calendar.monthrange(d.year, d.month)[1]
            start_dt = datetime(d.year, d.month, 1, 0, 0, 0)
            end_dt = datetime(d.year, d.month, last_day, 23, 59, 59)
            label = d.strftime("%B %Y")
            can_go_next = (d.year < today.year or (d.year == today.year and d.month < today.month))
        else:  # "24h"
            view = "24h"
            end_dt = now
            start_dt = now - timedelta(hours=24)
            label = "Last 24 Hours"
            can_go_next = False

        path = self._log_file_path()
        target_temp = self.config.get("TARGET_ROOM_TEMP", TARGET_ROOM_TEMP)
        if not os.path.exists(path):
            return {
                "target_temp": target_temp,
                "view": view,
                "date": d.strftime("%Y-%m-%d"),
                "label": label,
                "start_iso": start_dt.strftime("%Y-%m-%dT%H:%M:%S"),
                "end_iso": end_dt.strftime("%Y-%m-%dT%H:%M:%S"),
                "can_go_next": can_go_next,
                "points": [],
            }

        with self._lock:
            with open(path, "r", newline="", encoding="utf-8") as f:
                rows = list(csv.DictReader(f))

        # Filter rows in [start_dt, end_dt] with valid numeric temperatures
        raw_points = []
        for r in rows:
            ts_str = r.get("timestamp", "")
            try:
                ts = datetime.fromisoformat(ts_str)
            except ValueError:
                continue
            if not (start_dt <= ts <= end_dt):
                continue
            try:
                rt = float(r["room_temp"])
                ac = float(r["ac_set_temp"])
            except (ValueError, KeyError):
                continue
            try:
                tgt = float(r["target_room_temp"])
            except (ValueError, KeyError):
                tgt = target_temp
            try:
                avg = float(r["average_temp"])
            except (ValueError, KeyError):
                avg = None
            try:
                odtemp = float(r.get("outdoor_temp", ""))
            except (ValueError, KeyError, TypeError):
                odtemp = None
            raw_points.append({
                "ts": ts,
                "room_temp": rt,
                "ac_set_temp": ac,
                "target_room_temp": tgt,
                "average_temp": avg,
                "outdoor_temp": odtemp,
            })

        # Deduplicate by timestamp (last logged entry wins) and sort chronologically
        deduped = {}
        for pt in raw_points:
            deduped[pt["ts"]] = pt
        sorted_points = [deduped[k] for k in sorted(deduped.keys())]

        # Downsampling for week and month if row count is large
        if view == "week" and len(sorted_points) > 400:
            bucket_seconds = 30 * 60  # 30-minute buckets (~336 points max per week)
        elif view == "month" and len(sorted_points) > 500:
            bucket_seconds = 2 * 3600  # 2-hour buckets (~372 points max per month)
        else:
            bucket_seconds = None

        if bucket_seconds and sorted_points:
            points = []

            def bucket_key(pt):
                diff = (pt["ts"] - start_dt).total_seconds()
                return int(diff // bucket_seconds)

            for b_idx, group in itertools.groupby(sorted_points, key=bucket_key):
                g_list = list(group)
                avg_rt = round(sum(p["room_temp"] for p in g_list) / len(g_list), 1)
                last_ac = g_list[-1]["ac_set_temp"]
                last_tgt = g_list[-1]["target_room_temp"]
                valid_avgs = [p["average_temp"] for p in g_list if p["average_temp"] is not None]
                avg_avg = round(sum(valid_avgs) / len(valid_avgs), 2) if valid_avgs else None
                valid_od = [p["outdoor_temp"] for p in g_list if p.get("outdoor_temp") is not None]
                avg_od = round(sum(valid_od) / len(valid_od), 1) if valid_od else None
                b_ts = start_dt + timedelta(seconds=(b_idx + 0.5) * bucket_seconds)
                points.append({
                    "timestamp": b_ts.strftime("%Y-%m-%dT%H:%M:%S"),
                    "room_temp": avg_rt,
                    "average_temp": avg_avg,
                    "ac_set_temp": last_ac,
                    "target_room_temp": last_tgt,
                    "outdoor_temp": avg_od,
                })
        else:
            points = [
                {
                    "timestamp": p["ts"].strftime("%Y-%m-%dT%H:%M:%S"),
                    "room_temp": p["room_temp"],
                    "average_temp": p["average_temp"],
                    "ac_set_temp": p["ac_set_temp"],
                    "target_room_temp": p["target_room_temp"],
                    "outdoor_temp": p.get("outdoor_temp"),
                }
                for p in sorted_points
            ]

        return {
            "target_temp": target_temp,
            "view": view,
            "date": d.strftime("%Y-%m-%d"),
            "label": label,
            "start_iso": start_dt.strftime("%Y-%m-%dT%H:%M:%S"),
            "end_iso": end_dt.strftime("%Y-%m-%dT%H:%M:%S"),
            "can_go_next": can_go_next,
            "points": points,
        }

    def read_chart_rows(self, span_hours: int = 24, offset_periods: int = 0) -> list[dict]:
        """
        Return log rows within a rolling time window, oldest first, for charting.

        *span_hours*     — width of the window in hours (default 24 = "last 24 h").
        *offset_periods* — shift the window backwards by this many full span_hours
                           periods (0 = current/live window, 1 = previous period, …).
                           Reserved for future Day/Week/Month selector support.

        Only rows with numeric room_temp and ac_set_temp are included (N/A rows
        from API errors are skipped so the chart stays clean).
        """
        path = self._log_file_path()
        if not os.path.exists(path):
            return []

        now = datetime.now()
        window_end = now - timedelta(hours=span_hours * offset_periods)
        window_start = window_end - timedelta(hours=span_hours)

        with self._lock:
            with open(path, "r", newline="", encoding="utf-8") as f:
                rows = list(csv.DictReader(f))

        result = []
        for r in rows:
            ts_str = r.get("timestamp", "")
            try:
                ts = datetime.fromisoformat(ts_str)
            except ValueError:
                continue
            if not (window_start <= ts <= window_end):
                continue
            # Skip rows where temperature values are not numeric
            try:
                float(r["room_temp"])
                float(r["ac_set_temp"])
            except (ValueError, KeyError):
                continue
            result.append(r)

        return result  # oldest first
