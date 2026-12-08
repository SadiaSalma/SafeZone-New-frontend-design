"""
periods.py (crime mix) - SafeZone's six time periods for Dhaka, from THAT DAY's prayer times.

Isha is not at a fixed clock time (about 18:30 in winter, 20:15 in summer), so Fajr, sunrise, Maghrib and Isha are
calculated for the date from the sun's position (NOAA solar equations; Fajr/Isha = sun 18 degrees below the horizon,
the Karachi method used in Bangladesh). Checked against published Dhaka timetables: within about 1 minute.

The period list comes from the trained model's file (period_config), so the app always uses exactly the same
periods the model was trained with. A boundary is "HH:MM" or fajr / sunrise / maghrib / isha, optionally "isha+30".
"""
import math
from datetime import date, datetime, timedelta, timezone


def dhaka_tz(config: dict) -> timezone:
    # Bangladesh has no summer time: always UTC+6
    return timezone(timedelta(hours=config["location"]["utc_offset_hours"]))


def _sun_minutes(config: dict, d: date, zenith: float, morning: bool) -> float:
    """Local clock minutes after midnight when the sun reaches `zenith` degrees."""
    loc = config["location"]
    g = 2 * math.pi / 365 * (d.timetuple().tm_yday - 1)
    eqt = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g)
                    - 0.014615 * math.cos(2 * g) - 0.040849 * math.sin(2 * g))
    dec = (0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g) - 0.006758 * math.cos(2 * g)
           + 0.000907 * math.sin(2 * g) - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g))
    lat = math.radians(loc["lat"])
    cos_ha = math.cos(math.radians(zenith)) / (math.cos(lat) * math.cos(dec)) - math.tan(lat) * math.tan(dec)
    ha = math.degrees(math.acos(max(-1.0, min(1.0, cos_ha))))
    return 720 - 4 * (loc["lon"] + (ha if morning else -ha)) - eqt + loc["utc_offset_hours"] * 60


def prayer_minutes(config: dict, d: date) -> dict:
    twilight = 90 + config["twilight_angle_deg"]
    return {"fajr": _sun_minutes(config, d, twilight, True), "sunrise": _sun_minutes(config, d, 90.833, True),
            "maghrib": _sun_minutes(config, d, 90.833, False), "isha": _sun_minutes(config, d, twilight, False)}


def prayer_times(config: dict, d: date) -> dict:
    """{"fajr": "05:06", "sunrise": "06:26", "maghrib": "17:11", "isha": "18:31"}"""
    return {k: f"{int(v) // 60:02d}:{int(v) % 60:02d}" for k, v in prayer_minutes(config, d).items()}


def _boundary(spec: str, events: dict) -> float:
    for sign in "+-":
        if sign in spec and not spec[0].isdigit():
            name, mins = spec.split(sign)
            return events[name.strip()] + (1 if sign == "+" else -1) * float(mins)
    if spec[0].isdigit():
        h, m = spec.split(":")
        return int(h) * 60 + int(m)
    return events[spec]


def period_for(config: dict, when: datetime) -> str:
    """The period name for a Dhaka date and time."""
    minute = when.hour * 60 + when.minute
    events = prayer_minutes(config, when.date())
    for p in config["periods"]:
        if _boundary(p["start"], events) <= minute < _boundary(p["end"], events):
            return p["name"]
    raise ValueError(f"no period covers {when:%H:%M}")
