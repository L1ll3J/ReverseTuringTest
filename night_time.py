"""Monotonic minutes within one evening and its following early morning."""

EVENING_START = 19 * 60
NIGHT_DEADLINE = 25 * 60


def validate_night_minute(minute):
    if type(minute) is not int or not 0 <= minute < 48 * 60:
        raise ValueError("A night timestamp requires a minute within two consecutive days")
    return minute


def format_night_time(minute):
    validate_night_minute(minute)
    return f"{minute // 60 % 24:02d}:{minute % 60:02d}"


def clock_time_in_night(time):
    """Resolve an evening/early-morning HH:MM label without losing midnight order."""
    if not isinstance(time, str) or len(time) != 5 or time[2] != ':':
        raise ValueError("A night clock label requires HH:MM")
    try:
        hour, minute = int(time[:2]), int(time[3:])
    except ValueError as error:
        raise ValueError("A night clock label requires HH:MM") from error
    if not 0 <= hour < 24 or not 0 <= minute < 60:
        raise ValueError("A night clock label requires HH:MM")
    return (hour + (24 if hour < 12 else 0)) * 60 + minute
