"""Default configuration values for Sensibo Temperature Regulator."""

# ── Sensibo API ───────────────────────────────────────────────────────────────
SENSIBO_API_KEY   = "YOUR_API_KEY_HERE"
SENSIBO_DEVICE_ID = ""          # leave blank → interactive device picker on startup

# ── Target room temperature ───────────────────────────────────────────────────
ROOM_TEMP_OFFSET = -0.4          # °C  — room sensor offset (reads ~0.4°C too high)
TARGET_ROOM_TEMP = 22.4          # °C  — adjust seasonally (e.g. 23 in deep winter)

# ── Regulation thresholds ─────────────────────────────────────────────────────
FAST_THRESHOLD = 0.4            # °C deviation from target (±) for fast regulator
SLOW_THRESHOLD = 0.2            # °C deviation of EMA average from target (±) for slow regulator
SLOW_TAU       = 120            # minutes — EMA filter time constant

# ── AC set-point limits ───────────────────────────────────────────────────────
AC_TEMP_MIN     = 8             # 8-30 °C — absolute hardware minimum set-point
AC_TEMP_MAX     = 30            # 8-30 °C — absolute hardware maximum set-point
AC_TEMP_MIN_REL = -2            # relative offset from floor(target_room_temp)
AC_TEMP_MAX_REL = 5             # relative offset from floor(target_room_temp)

# ── Fan-speed table  (offset from floor(target_room_temp) → fan speed int 1–6) ─
# Keys are signed integer offsets relative to floor(target_room_temp).
# Example: target_room_temp=22.4 → base=22; offset -2 applies when AC set-point=20.
# Only offsets listed here will trigger a fan-speed change; all others leave fan
# speed unchanged (retaining whatever was set last).
#
# Fan speed integer mapping:
#   1 = Quiet      2 = Low     3 = Average Low
#   4 = Average    5 = Avg High  6 = High
#   (7 = Auto and 8 = Strong are intentionally excluded)
FAN_SPEED_TABLE_REL = {
    -2: 4,
    -1: 4,
     0: 5,
     1: 5,
     2: 6,
     3: 6,
}

# ── Polling ───────────────────────────────────────────────────────────────────
READ_INTERVAL_MINUTES  = 5      # minutes between sensor read + regulation checks
CHECK_INTERVAL_MINUTES = 30     # minimum minutes between AC set-point changes

# ── Outdoor temperature (Open-Meteo) ──────────────────────────────────────────
OUTDOOR_LATITUDE  = 0.0         # °N  — 0.0/0.0 disables outdoor temp feature
OUTDOOR_LONGITUDE = 0.0         # °E  — set both to your location to enable

# ── Web server ────────────────────────────────────────────────────────────────
WEB_HOST     = "0.0.0.0"
WEB_PORT     = 8585
WEB_USERNAME = "admin"
WEB_PASSWORD = "changeme"
SESSION_SECRET_KEY = "change-this-to-a-random-string"  # used to sign session cookies

# ── Log file ──────────────────────────────────────────────────────────────────
LOG_FILE = "sensibo_reg.log"   # relative to script directory; created automatically

CONFIG_FILENAME = "sensibo_temp_reg_setting.json"

DEFAULT_CONFIG = {
    "SENSIBO_API_KEY": SENSIBO_API_KEY,
    "SENSIBO_DEVICE_ID": SENSIBO_DEVICE_ID,
    "ROOM_TEMP_OFFSET": ROOM_TEMP_OFFSET,
    "TARGET_ROOM_TEMP": TARGET_ROOM_TEMP,
    "FAST_THRESHOLD": FAST_THRESHOLD,
    "SLOW_THRESHOLD": SLOW_THRESHOLD,
    "SLOW_TAU": SLOW_TAU,
    "AC_TEMP_MIN": AC_TEMP_MIN,
    "AC_TEMP_MAX": AC_TEMP_MAX,
    "AC_TEMP_MIN_REL": AC_TEMP_MIN_REL,
    "AC_TEMP_MAX_REL": AC_TEMP_MAX_REL,
    "FAN_SPEED_TABLE_REL": FAN_SPEED_TABLE_REL,
    "READ_INTERVAL_MINUTES": READ_INTERVAL_MINUTES,
    "CHECK_INTERVAL_MINUTES": CHECK_INTERVAL_MINUTES,
    "OUTDOOR_LATITUDE": OUTDOOR_LATITUDE,
    "OUTDOOR_LONGITUDE": OUTDOOR_LONGITUDE,
    "WEB_HOST": WEB_HOST,
    "WEB_PORT": WEB_PORT,
    "WEB_USERNAME": WEB_USERNAME,
    "WEB_PASSWORD": WEB_PASSWORD,
    "SESSION_SECRET_KEY": SESSION_SECRET_KEY,
    "LOG_FILE": LOG_FILE,
}
