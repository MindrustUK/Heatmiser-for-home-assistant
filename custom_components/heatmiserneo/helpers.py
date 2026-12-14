# SPDX-License-Identifier: Apache-2.0 OR GPL-2.0-only
"""Helpers used by multiple Heatmiser Neo modules."""

from dataclasses import dataclass
from functools import partial

from neohubapi.enums import ScheduleFormat, Weekday
from neohubapi.neohub import NeoStat

from homeassistant.util.json import JsonObjectType

from .const import HEATMISER_TYPE_IDS_AWAY, HEATMISER_TYPE_IDS_TIMER
from .coordinator import HeatmiserNeoCoordinator
from .utils import to_dict


@dataclass
class ProfileLevel:
    """Base class for a profile level with a time."""

    time: str


@dataclass
class TemperatureProfileLevel(ProfileLevel):
    """Profile level for temperature settings."""

    temperature: float


@dataclass
class HeatCoolTemperatureProfileLevel(TemperatureProfileLevel):
    """Profile level for temperature settings."""

    cool_temperature: float
    enabled: bool


@dataclass
class TimerProfileLevel(ProfileLevel):
    """Profile level for on/off states."""

    state: bool


@dataclass
class RawTimerProfileLevel(ProfileLevel):
    """Profile level for on/off states."""

    end_time: str


def set_away(state: bool, dev: NeoStat) -> None:
    """Set away flag on device."""
    dev.away = state
    if state:
        dev.target_temperature = dev._data_.FROST_TEMP


def set_holiday(state: bool, dev: NeoStat) -> None:
    """Cancel holiday on device."""
    dev.holiday = state


def _profile_current_day_key(
    current_weekday: Weekday, format: ScheduleFormat
) -> Weekday:
    match format:
        case ScheduleFormat.ONE:
            return Weekday.SUNDAY
        case ScheduleFormat.TWO:
            match current_weekday:
                case Weekday.SATURDAY | Weekday.SUNDAY:
                    return Weekday.SUNDAY
                case _:
                    return Weekday.MONDAY
    return current_weekday


def _profile_next_day_key(current_weekday: str, format: ScheduleFormat) -> Weekday:
    match format:
        case ScheduleFormat.ONE:
            return Weekday.SUNDAY
        case ScheduleFormat.TWO:
            match current_weekday:
                case Weekday.FRIDAY | Weekday.SATURDAY:
                    return Weekday.SUNDAY
                case _:
                    return Weekday.MONDAY
        case _:
            match current_weekday:
                case Weekday.MONDAY:
                    return Weekday.TUESDAY
                case Weekday.TUESDAY:
                    return Weekday.WEDNESDAY
                case Weekday.WEDNESDAY:
                    return Weekday.THURSDAY
                case Weekday.THURSDAY:
                    return Weekday.FRIDAY
                case Weekday.FRIDAY:
                    return Weekday.SATURDAY
                case Weekday.SATURDAY:
                    return Weekday.SUNDAY
                case _:
                    return Weekday.MONDAY


def _profile_previous_day_key(current_weekday: str, format: ScheduleFormat) -> Weekday:
    match format:
        case ScheduleFormat.ONE:
            return Weekday.SUNDAY
        case ScheduleFormat.TWO:
            match current_weekday:
                case Weekday.SUNDAY | Weekday.MONDAY:
                    return Weekday.SUNDAY
                case _:
                    return Weekday.MONDAY
        case _:
            match current_weekday:
                case Weekday.MONDAY:
                    return Weekday.SUNDAY
                case Weekday.TUESDAY:
                    return Weekday.MONDAY
                case Weekday.WEDNESDAY:
                    return Weekday.TUESDAY
                case Weekday.THURSDAY:
                    return Weekday.WEDNESDAY
                case Weekday.FRIDAY:
                    return Weekday.THURSDAY
                case Weekday.SATURDAY:
                    return Weekday.FRIDAY
                case _:
                    return Weekday.SATURDAY


def _profile_levels(
    profile, key: Weekday, timeclock: bool, filter
) -> list[ProfileLevel]:
    info = None
    if hasattr(profile, "info"):
        info = profile.info
    else:
        # Profile 0
        info = profile.profiles[0]
    key_val = key.value
    tmp_levels = getattr(info, key_val)
    levels: list[ProfileLevel] = []
    if timeclock:
        for tl in tmp_levels.__dict__.values():
            time = _normalize_time(tl[0])
            end_time = _normalize_time(tl[1])
            if time and end_time:
                lv = RawTimerProfileLevel(time=time, end_time=end_time)
                if filter(lv):
                    levels.append(lv)
    else:
        for tl in tmp_levels.__dict__.values():
            time = _normalize_time(tl[0])
            if not time:
                continue
            temperature = float(tl[1])
            if len(tl) == 4:
                cool_temperature = float(tl[2])
                enabled = bool(tl[3])
                lv = HeatCoolTemperatureProfileLevel(
                    time=time,
                    temperature=temperature,
                    cool_temperature=cool_temperature,
                    enabled=enabled,
                )
            else:
                lv = TemperatureProfileLevel(time=time, temperature=temperature)
            if filter(lv):
                levels.append(lv)
    return sorted(levels, key=lambda lv: lv.time)


def _timer_level_filter(level: RawTimerProfileLevel):
    if not level.time:
        return False
    if level.time == level.end_time:
        return False
    return True


def _heating_level_filter(level: TemperatureProfileLevel):
    if not level.time:
        return False
    if level.temperature < 5:
        return False
    if isinstance(level, HeatCoolTemperatureProfileLevel):
        if level.cool_temperature < 5 and level.enabled:
            return False
    return True


def _normalize_time(time: str | None) -> str | None:
    """Normalize a time string to 'hh:mm' format (24-hour) or return None if invalid."""
    if time is None:
        return None

    time = time.strip()
    if not time:
        return None

    parts = time.split(":")
    if len(parts) != 2:
        return None

    try:
        hours = int(parts[0])
        minutes = int(parts[1])
    except ValueError:
        return None

    if not (0 <= hours <= 23 and 0 <= minutes <= 59):
        return None

    return f"{hours:02d}:{minutes:02d}"


def _flatten_timer_levels(
    levels: list[ProfileLevel],
) -> list[ProfileLevel]:
    tmp_levels = [
        [
            TimerProfileLevel(time=lv.time, state=True),
            TimerProfileLevel(time=lv.end_time, state=False),
        ]
        for lv in levels
        if isinstance(lv, RawTimerProfileLevel)
    ]
    return [x for lvs in tmp_levels for x in lvs]


def _current_level(time: str, levels: list[ProfileLevel]) -> ProfileLevel | None:
    current = None
    for lv in levels:
        if time < lv.time:
            return current
        current = lv
    return current


def _next_level(time: str, levels: list[ProfileLevel]) -> ProfileLevel | None:
    previous_time = None
    for lv in levels:
        if previous_time and lv.time < previous_time:
            return lv
        if time < lv.time:
            return lv
        previous_time = lv.time
    return None


def profile_level(
    profile_id, data: NeoStat, coordinator: HeatmiserNeoCoordinator, next: bool = False
) -> ProfileLevel | None:
    """Convert a profile id to a name."""
    profile_format = coordinator.system_data.FORMAT
    device_time = data._data_.TIME
    device_weekday = data.weekday
    if len(device_time) == 4:
        device_time = f"0{device_time}"
    profile = None
    flatten_fn = None
    levels_filter = _heating_level_filter
    if is_in_timer_mode(data):
        if profile_format == ScheduleFormat.ZERO:
            profile_format = coordinator.system_data.ALT_TIMER_FORMAT

        if profile_id == 0:
            profile = coordinator.timer_profiles_0.get(data.device_id)
        else:
            profile = coordinator.timer_profiles.get(int(profile_id))

        flatten_fn = _flatten_timer_levels
        levels_filter = _timer_level_filter
    else:
        if profile_format == ScheduleFormat.ZERO:
            return None
        if profile_id == 0:
            profile = coordinator.profiles_0.get(data.device_id)
        else:
            profile = coordinator.profiles.get(int(profile_id))

    if hasattr(profile, "error") or not profile:
        return None

    current_day_key = _profile_current_day_key(device_weekday, profile_format)
    levels = _profile_levels(
        profile, current_day_key, is_in_timer_mode(data), levels_filter
    )
    if flatten_fn:
        levels = flatten_fn(levels)
    current_level = (
        _next_level(device_time, levels)
        if next
        else _current_level(device_time, levels)
    )
    if not current_level:
        alt_key = (
            _profile_next_day_key(device_weekday, profile_format)
            if next
            else _profile_previous_day_key(device_weekday, profile_format)
        )
        levels = _profile_levels(
            profile, alt_key, is_in_timer_mode(data), levels_filter
        )
        if flatten_fn:
            levels = flatten_fn(levels)
        if len(levels) == 0:
            if is_in_timer_mode(data) and not next:
                return TimerProfileLevel(time="00:00", state=False)
            return None
        current_level = levels[0 if next else -1]
        if is_in_timer_mode(data) and not next:
            previous_level = levels[-2]
            if (
                current_level.time < previous_level.time
                and current_level.time > device_time
            ):
                ## Its just after midnight and we haven't reached the last profile time
                ## so look at the one before
                current_level = previous_level
    elif is_in_timer_mode(data) and next and current_level.time == levels[0].time:
        ## need to check previous day as well if its the first level
        alt_key = _profile_previous_day_key(device_weekday, profile_format)
        levels = _profile_levels(
            profile, alt_key, is_in_timer_mode(data), levels_filter
        )
        if flatten_fn:
            levels = flatten_fn(levels)
        if len(levels) == 0:
            return current_level
        previous_level = levels[-1]
        if (
            previous_level.time < current_level.time
            and previous_level.time > device_time
        ):
            ## Its just after midnight and we haven't reached the last profile time
            ## so that is the next level
            current_level = previous_level
    return current_level


def get_profile_definition(
    profile_id: int,
    coordinator: HeatmiserNeoCoordinator,
    friendly_mode: bool = False,
    device_id: int = 0,
) -> JsonObjectType | None:
    """Set override with custom duration."""
    profile_format = coordinator.system_data.FORMAT
    profile = None
    p0 = False
    timer = False
    if profile_id == 0:
        profile = coordinator.profiles_0.get(device_id)
        p0 = True
    else:
        profile = coordinator.profiles.get(profile_id)
    if not profile:
        if profile_format == ScheduleFormat.ZERO:
            profile_format = coordinator.system_data.ALT_TIMER_FORMAT

        if profile_id == 0:
            profile = coordinator.timer_profiles_0.get(device_id)
        else:
            profile = coordinator.timer_profiles.get(profile_id)
        if profile:
            timer = True
    if not profile:
        return None
    profile_dict = to_dict(profile)

    levels = None
    info = None
    if p0:
        info = profile_dict.get("profiles")[0]
        del info["device"]
    else:
        info = profile_dict.get("info")

    result = {"id": profile_id, "name": "PROFILE_0" if p0 else profile_dict["name"]}

    if friendly_mode:
        result["format"] = profile_format
        result["type"] = "timer" if timer else "heating"

    if timer:
        if friendly_mode:
            levels = {}
            for wd, lv in info.items():
                levels[wd] = []
                for e in sorted(lv.values(), key=lambda x: x[0]):
                    start_time = _normalize_time(e[0])
                    end_time = _normalize_time(e[1])
                    if start_time and end_time:
                        levels[wd].append(
                            {"start_time": start_time, "end_time": end_time}
                        )

            result["info"] = levels
        else:
            on_times = {}
            off_times = {}
            for wd, lv in info.items():
                on_list = []
                off_list = []
                for e in sorted(lv.values(), key=lambda x: x[0]):
                    start_time = _normalize_time(e[0])
                    end_time = _normalize_time(e[1])
                    if start_time and end_time:
                        on_list.append(start_time)
                        off_list.append(end_time)
                on_times[wd + "_on_times"] = on_list
                off_times[wd + "_off_times"] = off_list
            times = on_times | off_times
            times = dict(sorted(times.items(), reverse=True))

            result = result | times
    elif friendly_mode:
        levels = {}
        for wd, lv in info.items():
            levels[wd] = []
            for e in sorted(lv.values(), key=lambda x: x[0]):
                time = _normalize_time(e[0])
                if time:
                    levels[wd].append({"time": time, "temperature": e[1]})
        result["info"] = levels
    else:
        times = {}
        temperatures = {}
        for wd, lv in info.items():
            times_list = []
            temperatures_list = []
            for e in sorted(lv.values(), key=lambda x: x[0]):
                time = _normalize_time(e[0])
                if time:
                    times_list.append(time)
                    temperatures_list.append(e[1])
            times[wd + "_times"] = times_list
            temperatures[wd + "_temperatures"] = temperatures_list

        levels = times | temperatures
        levels = dict(sorted(levels.items(), reverse=True))
        result = result | levels

    return result


def device_supports_away(dev: NeoStat) -> bool:
    """Check if a particular device supports away mode."""
    return dev.device_type in HEATMISER_TYPE_IDS_AWAY


def check_profile_name(profile_name: str, coordinator: HeatmiserNeoCoordinator):
    """Check if a profile name is in use."""
    ids = [
        k
        for k, p in coordinator.timer_profiles.items()
        if p.name.casefold() == profile_name.casefold()
    ]
    if len(ids) == 1:
        return ids[0], True

    ids = [
        k
        for k, p in coordinator.profiles.items()
        if p.name.casefold() == profile_name.casefold()
    ]

    return ids[0] if len(ids) == 1 else None, False


async def async_cancel_away_or_holiday(
    coordinator: HeatmiserNeoCoordinator, dev: NeoStat
) -> None:
    """Cancel away/holiday mode."""
    if device_supports_away(dev):
        if dev.away:
            await coordinator.hub.set_away(False)
            coordinator.update_in_memory_state(
                partial(set_away, False),
                device_supports_away,
            )
        if dev.holiday:
            await coordinator.hub.cancel_holiday()
            coordinator.update_in_memory_state(
                partial(set_holiday, False),
                device_supports_away,
            )


async def async_set_away_mode(
    coordinator: HeatmiserNeoCoordinator, dev: NeoStat
) -> None:
    """Set away mode."""
    if device_supports_away(dev):
        if not (dev.away or dev.holiday):
            await coordinator.hub.set_away(True)
            coordinator.update_in_memory_state(
                partial(set_away, True), device_supports_away
            )


def is_hold_on(device: NeoStat) -> bool:
    """Check if hold is currently active on the device."""
    return device.hold_on and device.hold_time.total_seconds() > 0


def is_in_timer_mode(device: NeoStat) -> bool:
    """Check if the device is in timer mode."""
    return device.time_clock_mode and device.device_type in HEATMISER_TYPE_IDS_TIMER
