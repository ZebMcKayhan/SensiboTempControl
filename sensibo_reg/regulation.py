"""Core temperature regulation logic and background loop."""

import logging
import math
import time
from datetime import datetime

from sensibo_reg.config import ConfigManager
from sensibo_reg.defaults import (
    AC_TEMP_MAX,
    AC_TEMP_MAX_REL,
    AC_TEMP_MIN,
    AC_TEMP_MIN_REL,
    CHECK_INTERVAL_MINUTES,
    FAN_SPEED_TABLE_REL,
    FAST_THRESHOLD,
    READ_INTERVAL_MINUTES,
    ROOM_TEMP_OFFSET,
    SLOW_TAU,
    SLOW_THRESHOLD,
    TARGET_ROOM_TEMP,
)
from sensibo_reg.log_manager import LogManager
from sensibo_reg.outdoor_temp import OutdoorTempFetcher
from sensibo_reg.sensibo_client import INT_TO_FAN, SensiboClient, SensiboError
from sensibo_reg.state import SharedState
from sensibo_reg.temperature_filter import TemperatureFilter

log = logging.getLogger("sensibo_reg")


def apply_ac_change(
    client: SensiboClient,
    device_id: str,
    ac_state: dict,
    current_ac_temp: int,
    direction: int,
    current_fan: str,
    target_room_temp: float,
    config_manager: ConfigManager,
    shared_state: SharedState,
) -> tuple[int, str, str, bool]:
    """
    Applies an AC set-point adjustment (+1 or -1), enforces dynamic AC_TEMP limits
    derived from floor(target_room_temp) bounded by [AC_TEMP_MIN, AC_TEMP_MAX],
    looks up fan speed from FAN_SPEED_TABLE_REL (offset = new_set_point - floor(target_room_temp)),
    and sends a single combined API call if needed.

    Returns:
        (new_ac_temp, ac_action, fan_action, changed)
    """
    ac_abs_min = config_manager.get("AC_TEMP_MIN", AC_TEMP_MIN)
    ac_abs_max = config_manager.get("AC_TEMP_MAX", AC_TEMP_MAX)
    rel_min = config_manager.get("AC_TEMP_MIN_REL", AC_TEMP_MIN_REL)
    rel_max = config_manager.get("AC_TEMP_MAX_REL", AC_TEMP_MAX_REL)
    fan_speed_table_rel = config_manager.get("FAN_SPEED_TABLE_REL", FAN_SPEED_TABLE_REL)

    base = math.floor(target_room_temp)
    reg_min = max(ac_abs_min, base + rel_min)
    reg_max = min(ac_abs_max, base + rel_max)

    if direction > 0:
        new_temp = min(current_ac_temp + 1, reg_max)
        if new_temp != current_ac_temp:
            desired_temp = new_temp
            ac_action = f"Increased set-point to {new_temp}°C"
        else:
            log.warning("Already at regulator max limit (%d°C), cannot increase further", reg_max)
            ac_action = f"At max limit ({reg_max}°C), no increase"
            desired_temp = current_ac_temp
    else:
        new_temp = max(current_ac_temp - 1, reg_min)
        if new_temp != current_ac_temp:
            desired_temp = new_temp
            ac_action = f"Decreased set-point to {new_temp}°C"
        else:
            log.warning("Already at regulator min limit (%d°C), cannot decrease further", reg_min)
            ac_action = f"At min limit ({reg_min}°C), no decrease"
            desired_temp = current_ac_temp

    desired_fan = None
    target_set_for_fan = desired_temp
    offset = target_set_for_fan - base   # signed offset from floor(target_room_temp)
    if offset in fan_speed_table_rel:
        target_fan_int = fan_speed_table_rel[offset]
        target_fan_str = INT_TO_FAN.get(target_fan_int)
        if target_fan_str is None:
            log.warning("Fan speed integer %d has no API mapping, skipping", target_fan_int)
            fan_action = f"Invalid fan speed int {target_fan_int}"
        elif current_fan != target_fan_str:
            desired_fan = target_fan_str
            fan_action = f"Fan → {target_fan_int} ({target_fan_str})"
        else:
            fan_action = f"Fan unchanged ({target_fan_int})"
    else:
        fan_action = f"Fan unchanged (no table entry for offset {offset:+d})"
        log.info("No fan table entry for set-point offset %+d (set-point %d°C, base %d°C), fan left as-is",
                 offset, target_set_for_fan, base)

    temp_changed = desired_temp != current_ac_temp
    fan_changed = desired_fan is not None
    changed = False

    if temp_changed or fan_changed:
        updates: dict = {}
        if temp_changed:
            updates["targetTemperature"] = desired_temp
            log.info(
                "Set-point %s: %d → %d°C",
                "increased" if desired_temp > current_ac_temp else "decreased",
                current_ac_temp, desired_temp,
            )
        if fan_changed:
            updates["fanLevel"] = desired_fan
            log.info("Fan speed → %s", desired_fan)

        if temp_changed and fan_changed:
            client.set_ac_state_fields(device_id, ac_state, updates)
        elif temp_changed:
            client.set_ac_state_field(device_id, "targetTemperature", desired_temp)
        else:
            client.set_ac_state_field(device_id, "fanLevel", desired_fan)

        if temp_changed:
            current_ac_temp = desired_temp
        if fan_changed:
            shared_state.update(ac_fan=desired_fan, ac_set_temp=current_ac_temp)
        else:
            shared_state.update(ac_set_temp=current_ac_temp)

        changed = True

    return current_ac_temp, ac_action, fan_action, changed


def regulate(
    client: SensiboClient,
    device_id: str,
    fast_rate_limited: bool,
    slow_rate_limited: bool,
    config_manager: ConfigManager,
    shared_state: SharedState,
    temp_filter: TemperatureFilter,
    log_manager: LogManager,
    outdoor_fetcher: OutdoorTempFetcher | None = None,
) -> tuple[bool, str | None]:
    """
    Regulation cycle. Reads current state from the Sensibo API, updates
    the EMA temperature filter, evaluates the fast regulator and (if fast is happy
    and not rate-limited) evaluates the slow regulator. Applies any changes
    in a single API call and appends a log row.

    Returns:
        (changed, regulator_source) where regulator_source is 'fast', 'slow', or None.
    """
    target_room_temp = config_manager.get("TARGET_ROOM_TEMP", TARGET_ROOM_TEMP)
    now_dt    = datetime.now()
    now       = now_dt.strftime("%Y-%m-%dT%H:%M:%S")
    now_epoch = time.time()
    ac_action = "Error"
    fan_action = "Error"
    room_temp = None
    avg_temp = None
    ac_set_temp = None
    changed = False
    regulator_source: str | None = None

    # Fetch outdoor temp (always runs regardless of Sensibo success)
    outdoor_temp_loggable: float | None = None
    if outdoor_fetcher is not None:
        outdoor_fetcher.fetch(now_dt)
        outdoor_temp_loggable = outdoor_fetcher.get_loggable_temp(now_dt)
        od_temp, od_time = outdoor_fetcher.get_status()
        shared_state.update(
            outdoor_temp=od_temp,
            outdoor_temp_time=od_time.strftime("%Y-%m-%dT%H:%M") if od_time is not None else None,
        )

    try:
        # 1. Read current AC state and room measurement (single API call)
        pod = client.get_pod_data(device_id)
        ac_state = pod.get("acState", {})
        measurement = pod.get("measurements", {})

        sensibo_room_temp = measurement.get("temperature")
        ac_set_temp = ac_state.get("targetTemperature")
        ac_mode = ac_state.get("mode", "").lower()
        ac_on = ac_state.get("on", False)
        ac_fan = ac_state.get("fanLevel", "")

        if sensibo_room_temp is None:
            raise SensiboError("No temperature reading in measurements")
        if ac_set_temp is None:
            raise SensiboError("No targetTemperature in AC state")

        # Apply calibration offset immediately after reading:
        # adjusted_room_temp = sensibo_room_temp + ROOM_TEMP_OFFSET
        offset = config_manager.get("ROOM_TEMP_OFFSET", ROOM_TEMP_OFFSET)
        room_temp = round(float(sensibo_room_temp) + offset, 2)

        # All samples integrated in EMA filter, even during rate-limits or when AC is off
        avg_temp = temp_filter.update(room_temp, now_epoch)

        shared_state.update(
            room_temp=round(room_temp, 1),
            avg_temp=round(avg_temp, 2),
            ac_set_temp=ac_set_temp,
            ac_mode=ac_mode,
            ac_on=ac_on,
            ac_fan=ac_fan,
            last_checked=now,
        )

        # 2. Only operate in heat mode
        if not ac_on or ac_mode != "heat":
            reason = "off" if not ac_on else f"mode={ac_mode}"
            log.info("Skipped — AC is %s (not in heat mode)", reason)
            ac_action = f"Skipped ({reason})"
            fan_action = "Skipped"
        else:
            # 3. Dual temperature regulation
            fast_threshold = config_manager.get("FAST_THRESHOLD", FAST_THRESHOLD)
            slow_threshold = config_manager.get("SLOW_THRESHOLD", SLOW_THRESHOLD)

            delta = round(room_temp - target_room_temp, 2)
            log.info(
                "Room: %.1f°C  Avg: %.2f°C  Target: %.1f°C  AC set: %d°C  Delta: %+.2f°C",
                room_temp, avg_temp, target_room_temp, ac_set_temp, delta,
            )

            # Determine fast regulator trigger
            fast_direction = 0
            if delta < -fast_threshold:
                fast_direction = 1
            elif delta > fast_threshold:
                fast_direction = -1

            if fast_direction != 0:
                if fast_rate_limited:
                    ac_action = "No change (rate limited)"
                    fan_action = "Fan unchanged"
                    log.info(
                        "Fast regulator wants %s but is rate-limited",
                        "increase" if fast_direction > 0 else "decrease",
                    )
                else:
                    regulator_source = "fast"
                    ac_set_temp, ac_action, fan_action, changed = apply_ac_change(
                        client, device_id, ac_state, ac_set_temp, fast_direction,
                        ac_fan, target_room_temp, config_manager, shared_state,
                    )
            else:
                # Fast regulator is happy with no change
                if fast_rate_limited:
                    ac_action = "No change (rate limited)"
                    fan_action = "Fan unchanged"
                    log.info("Fast regulator is happy, but fast rate-limit is active — slow regulator skipped")
                else:
                    # Fast is happy and not rate-limited -> evaluate slow regulator
                    slow_direction = 0
                    if avg_temp < target_room_temp - slow_threshold:
                        slow_direction = 1
                    elif avg_temp > target_room_temp + slow_threshold:
                        slow_direction = -1

                    if slow_direction != 0:
                        if slow_rate_limited:
                            ac_action = "No change (rate limited)"
                            fan_action = "Fan unchanged"
                            log.info(
                                "Slow regulator wants %s but is rate-limited",
                                "increase" if slow_direction > 0 else "decrease",
                            )
                        else:
                            regulator_source = "slow"
                            ac_set_temp, ac_action, fan_action, changed = apply_ac_change(
                                client, device_id, ac_state, ac_set_temp, slow_direction,
                                ac_fan, target_room_temp, config_manager, shared_state,
                            )
                    else:
                        ac_action = "No change"
                        fan_action = "Fan unchanged"

    except SensiboError as exc:
        log.error("Regulation cycle failed: %s", exc)
        return False, None

    # 4. Append log row (only on successful cycle)
    log_manager.append_log_row({
        "timestamp": now,
        "target_room_temp": f"{target_room_temp:.1f}",
        "room_temp": f"{room_temp:.1f}" if room_temp is not None else "N/A",
        "average_temp": f"{avg_temp:.2f}" if avg_temp is not None else "N/A",
        "ac_set_temp": ac_set_temp if ac_set_temp is not None else "N/A",
        "ac_action": ac_action,
        "fan_action": fan_action,
        "changed": "yes" if changed else "no",
        "outdoor_temp": f"{outdoor_temp_loggable:.1f}" if outdoor_temp_loggable is not None else "",
    })

    return changed, regulator_source


def regulation_loop(
    client: SensiboClient,
    device_id: str,
    config_manager: ConfigManager,
    shared_state: SharedState,
    temp_filter: TemperatureFilter,
    log_manager: LogManager,
    outdoor_fetcher: OutdoorTempFetcher | None = None,
) -> None:
    """
    Background thread: poll sensor every READ_INTERVAL_MINUTES.
    Fast regulator enforces CHECK_INTERVAL_MINUTES cooldown.
    Slow regulator enforces SLOW_TAU cooldown.
    """
    read_interval = config_manager.get("READ_INTERVAL_MINUTES", READ_INTERVAL_MINUTES)
    check_interval = config_manager.get("CHECK_INTERVAL_MINUTES", CHECK_INTERVAL_MINUTES)
    slow_tau = config_manager.get("SLOW_TAU", SLOW_TAU)
    log.info(
        "Regulation loop started. Read every %d min, Fast min %d min, Slow min %d min.",
        read_interval, check_interval, slow_tau,
    )
    now_startup = time.time()
    last_fast_change_time: float = now_startup   # active from startup to block changes for first CHECK_INTERVAL_MINUTES
    last_slow_change_time: float = now_startup   # active from startup to block changes for first SLOW_TAU minutes

    while True:
        now_epoch = time.time()
        check_interval = config_manager.get("CHECK_INTERVAL_MINUTES", CHECK_INTERVAL_MINUTES)
        read_interval = config_manager.get("READ_INTERVAL_MINUTES", READ_INTERVAL_MINUTES)
        slow_tau = config_manager.get("SLOW_TAU", SLOW_TAU)
        fast_elapsed = (now_epoch - last_fast_change_time) / 60.0
        slow_elapsed = (now_epoch - last_slow_change_time) / 60.0

        fast_rate_limited = fast_elapsed < check_interval
        slow_rate_limited = slow_elapsed < slow_tau

        fast_status = "allowed" if not fast_rate_limited else f"locked {check_interval - fast_elapsed:.0f}m"
        slow_status = "allowed" if not slow_rate_limited else f"locked {slow_tau - slow_elapsed:.0f}m"

        log.info(
            "--- Regulation cycle start [Fast: %s, Slow: %s] ---",
            fast_status, slow_status,
        )

        # Remember set-point before the cycle to detect if it was changed
        state_before = shared_state.get()
        set_temp_before = state_before.get("ac_set_temp")

        changed, regulator_source = regulate(
            client,
            device_id,
            fast_rate_limited=fast_rate_limited,
            slow_rate_limited=slow_rate_limited,
            config_manager=config_manager,
            shared_state=shared_state,
            temp_filter=temp_filter,
            log_manager=log_manager,
            outdoor_fetcher=outdoor_fetcher,
        )

        state_after = shared_state.get()
        set_temp_after = state_after.get("ac_set_temp")

        now_done = time.time()
        if changed and set_temp_after != set_temp_before:
            if regulator_source == "slow":
                last_slow_change_time = now_done
                last_fast_change_time = now_done
            elif regulator_source == "fast":
                last_fast_change_time = now_done
                # Fast regulator does not reset slow regulator rate limit

        log.info("--- Next read in %d min ---", read_interval)
        time.sleep(read_interval * 60)
