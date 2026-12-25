"""Brightness and colour temperature for the time of day, and the light.turn_on payload per light."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.light import ColorMode
from homeassistant.util import color as color_util

from .const import BATHROOM, BEDROOM, EVENING_HOUR, HALLWAY, KIDS, KITCHEN, LIVING, NIGHT_END_HOUR, NIGHT_START_HOUR

DAY_K, EVENING_K, NIGHT_K = 4000, 2500, 2200
DAY_ELEVATION, DUSK_ELEVATION = 15.0, -6.0
NIGHT_PCT = 10
# The night light's colour on lights that can show one: amber is the gentlest that still lets you see your way;
# red disturbs sleep the least; warm is plain warm white. Lights without colour get the warmest white they have.
NIGHT_COLOURS: dict[str, tuple[float, float] | None] = {"amber": (32.0, 100.0), "red": (4.0, 100.0), "warm": None}
DEFAULT_NIGHT_COLOUR = "amber"

_COLOR_MODES = {ColorMode.HS, ColorMode.XY, ColorMode.RGB, ColorMode.RGBW, ColorMode.RGBWW}


@dataclass(frozen=True)
class Target:
    """What a room should look like right now."""

    brightness_pct: int
    kelvin: int | None  # None: the lamp keeps its own colour (the owner's automation set none)
    phase: str  # day, evening, night (or morning: before noon while the sun is still down)
    basis: str = "sun"  # where the brightness came from: sun, lux, learned or night
    hs: tuple[float, float] | None = None  # a colour for lights that can show one (the night light)


# (start, end) in hours, e.g. (23.0, 6.0) or (22.5, 6.5); with a weekend (start, end, weekend start, weekend end):
# the weekend start counts on Friday and Saturday evening, the weekend end on Saturday and Sunday morning.
Night = tuple[float, ...]
DEFAULT_NIGHT: Night = (float(NIGHT_START_HOUR), float(NIGHT_END_HOUR))


def day_off(now: datetime) -> bool:
    """Saturday or Sunday."""
    return now.weekday() >= 5


def day_off_tomorrow(now: datetime) -> bool:
    """Friday or Saturday: the evening before a day off."""
    return now.weekday() in (4, 5)


def night_start(night: Night | None, now: datetime) -> float:
    """When tonight's night starts (the weekend start on Friday and Saturday)."""
    n = night or DEFAULT_NIGHT
    return n[2] if len(n) >= 4 and day_off_tomorrow(now) else n[0]


def night_end(night: Night | None, now: datetime) -> float:
    """When this morning's night ends (the weekend end on Saturday and Sunday)."""
    n = night or DEFAULT_NIGHT
    return n[3] if len(n) >= 4 and day_off(now) else n[1]


def is_night(now: datetime, night: Night | None = None) -> bool:
    """Inside the night window (default 23–06). The window may cross midnight; the weekend may have its own."""
    start, end = night_start(night, now), night_end(night, now)
    h = now.hour + now.minute / 60
    if start > end:
        return h >= start or h < end
    return start <= h < end


def hhmm(hours: float) -> str:
    total = round(hours * 60) % (24 * 60)
    return f"{total // 60:02d}:{total % 60:02d}"


def parse_hhmm(value: str) -> float:
    """'22:30' or '22:30:00' -> 22.5; raises ValueError for anything else."""
    parts = str(value).strip().split(":")
    if len(parts) < 2:
        raise ValueError(value)
    h, m = int(parts[0]), int(parts[1])
    if not (0 <= h < 24 and 0 <= m < 60):
        raise ValueError(value)
    return h + m / 60


def phase(now: datetime, elevation: float | None, night: Night | None = None) -> str:
    """Label for people: night (default 23–06), day while the sun is up before 17:00, evening after that."""
    if is_night(now, night):
        return "night"
    if now.hour >= EVENING_HOUR:
        return "evening"
    if elevation is None:
        return "day" if now.hour >= 8 else "morning"
    if elevation > 0:
        return "day"
    return "morning" if now.hour < 12 else "evening"


# The evening level per room type: where the light ends up once the sun is down in a dark room. It follows the sun
# down to this (never full light in the evening), then a little lower in the last two hours before the night.
EVENING_PCT = {LIVING: 70, KITCHEN: 70, BEDROOM: 60, KIDS: 60, BATHROOM: 60, HALLWAY: 40}
LATE_HOURS, LATE_FACTOR = 2.0, 0.7
MIN_SEEN_LUX = 2.0  # a sensor that sees the lamps add less than this at full light can't judge them


def low_pct(room: str) -> int:
    """The room's evening level: the dimmest a lit room gets outside the night (dark room, sun down)."""
    return EVENING_PCT.get(room, 60)


def late_factor(now: datetime, night: Night | None = None) -> float:
    """1 until two hours before the night starts, then down to 0.7 when it starts."""
    start = night_start(night, now)
    left = (start - (now.hour + now.minute / 60)) % 24
    if left >= LATE_HOURS:
        return 1.0
    return LATE_FACTOR + (1 - LATE_FACTOR) * left / LATE_HOURS


Curve = list[tuple[float, float]]  # (brightness %, lux the room's lamps add on its sensor), sorted, from (0, 0)


def lamp_pct_for(added: float, curve: Curve) -> float:
    """The brightness at which the lamps add this much on the sensor (linear between the measured points)."""
    if added <= 0:
        return 0.0
    for (p0, l0), (p1, l1) in zip(curve, curve[1:]):
        if added <= l1:
            return p0 + (p1 - p0) * ((added - l0) / (l1 - l0) if l1 > l0 else 1.0)
    p, top = curve[-1]
    return min(100.0, added * p / top) if top > 0 else 100.0  # past the last measurement: in proportion


def lamp_lux_at(pct: float, curve: Curve) -> float:
    for (p0, l0), (p1, l1) in zip(curve, curve[1:]):
        if pct <= p1:
            return l0 + (l1 - l0) * ((pct - p0) / (p1 - p0) if p1 > p0 else 1.0)
    p, top = curve[-1]
    return top * pct / p if p > 0 else top  # past the last measurement: in proportion


def top_up(pct: int, daylight: float, curve: Curve | None, lux_below: float | None) -> int:
    """Only what the daylight in the room doesn't give: the lamps add the rest up to the level for the time.

    With a curve (measured by the room's light test, or learned from the lamps going on) on the sensor's own
    scale, so a sensor that sits badly counts the same as a good one. Without one: down to half at the threshold.
    """
    floor = max(1, round(pct * 0.3))
    if curve and len(curve) > 1 and curve[-1][1] > 0:
        need = lamp_lux_at(pct, curve) - max(0.0, daylight)
        return max(floor, min(pct, round(lamp_pct_for(need, curve))))
    if not lux_below:
        return pct
    frac = min(1.0, max(0.0, daylight / lux_below))
    return max(floor, round(pct * (1 - 0.5 * frac)))


def target(
    now: datetime,
    elevation: float | None,
    room: str,
    max_pct: int | None = None,
    *,
    lux: float | None = None,
    lux_below: float | None = None,
    day_pct: int | None = None,
    night_pct: int | None = None,
    night: Night | None = None,
    min_pct: int | None = None,
    night_colour: str = DEFAULT_NIGHT_COLOUR,
    cloud: float | None = None,
    curve: Curve | None = None,
) -> Target:
    """Brightness follows the sun down to the room's evening level, topped up only as far as the room's own
    daylight (lux: the reading without our lamps, on the sensor's own scale) falls short; colour by the clock.

    At night a warm night light (~10 %). day_pct: a fixed level the owner chose. min_pct: the evening level.
    """
    if elevation is None:  # no sun entity: a rough guess from the clock
        sun = DAY_ELEVATION if 8 <= now.hour < 16 else DUSK_ELEVATION
    else:
        sun = elevation
    # 0 at dusk and below, 1 when the sun is well up.
    f = min(1.0, max(0.0, (sun - DUSK_ELEVATION) / (DAY_ELEVATION - DUSK_ELEVATION)))
    hs = None
    if is_night(now, night):
        pct, kelvin, basis = night_pct or NIGHT_PCT, NIGHT_K, "night"
        hs = NIGHT_COLOURS.get(night_colour, NIGHT_COLOURS[DEFAULT_NIGHT_COLOUR])
    else:
        kelvin = round(EVENING_K + (DAY_K - EVENING_K) * f)
        if day_pct is not None:
            pct, basis = day_pct, "learned"
        else:
            # Follows the sun: full in daylight, down to the room's evening level at dusk, lower before the night
            evening_pct = min_pct if min_pct is not None else low_pct(room)
            pct, basis = round((evening_pct + (100 - evening_pct) * f) * late_factor(now, night)), "sun"
            if lux is not None:
                pct, basis = top_up(pct, lux, curve, lux_below), "lux"
            elif cloud is not None and f > 0:
                # A grey day: a little brighter and a little cooler inside while the sun is up (no light sensor here)
                c = min(1.0, max(0.0, cloud / 100))
                pct, basis = min(100, round(pct + 20 * c * f)), "weather"
                kelvin = min(DAY_K + 500, round(kelvin + 400 * c * f))
    if max_pct is not None:
        pct = min(pct, max_pct)
    return Target(max(1, pct), kelvin, phase(now, elevation, night), basis, hs)


def capabilities(attrs: dict[str, Any]) -> set[str]:
    """onoff, brightness, color_temp and/or color, from supported_color_modes."""
    modes = set(attrs.get("supported_color_modes") or [])
    caps = {"onoff"}
    if modes - {ColorMode.ONOFF, ColorMode.UNKNOWN}:
        caps.add("brightness")
    if ColorMode.COLOR_TEMP in modes:
        caps.add("color_temp")
    if modes & _COLOR_MODES:
        caps.add("color")
    return caps


def payload(t: Target, attrs: dict[str, Any]) -> dict[str, Any]:
    """light.turn_on data for one light: only what it supports, colour temperature clamped to its range."""
    caps = capabilities(attrs)
    data: dict[str, Any] = {}
    if "brightness" in caps:
        data["brightness_pct"] = t.brightness_pct
    lo = attrs.get("min_color_temp_kelvin") or 2000
    hi = attrs.get("max_color_temp_kelvin") or 6500
    if t.hs is not None and "color" in caps:
        data["hs_color"] = t.hs
        return data
    if t.kelvin is None:
        return data
    kelvin = min(max(t.kelvin, lo), hi)
    if "color_temp" in caps:
        data["color_temp_kelvin"] = kelvin
    elif "color" in caps:
        h, s = color_util.color_temperature_to_hs(t.kelvin)
        data["hs_color"] = (round(h, 1), round(s, 1))
    return data
