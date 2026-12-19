"""Brightness and colour temperature for the time of day, and the light.turn_on payload per light."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.light import ColorMode
from homeassistant.util import color as color_util

from .const import BEDROOM, EVENING_HOUR, KIDS, NIGHT_END_HOUR, NIGHT_START_HOUR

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
    kelvin: int
    phase: str  # day, evening, night (or morning: before noon while the sun is still down)
    basis: str = "sun"  # where the brightness came from: sun, lux, learned or night
    hs: tuple[float, float] | None = None  # a colour for lights that can show one (the night light)


Night = tuple[float, float]  # (start, end) in hours, e.g. (23.0, 6.0) or (22.5, 6.5)
DEFAULT_NIGHT: Night = (float(NIGHT_START_HOUR), float(NIGHT_END_HOUR))


def is_night(now: datetime, night: Night | None = None) -> bool:
    """Inside the night window (default 23–06). The window may cross midnight."""
    start, end = night or DEFAULT_NIGHT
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


def low_pct(room: str) -> int:
    """The dimmest a lit room gets outside the night: a little light when it's nearly bright enough."""
    return 35 if room in (BEDROOM, KIDS) else 60


def lux_pct(lux: float, lux_below: float, room: str, max_pct: int | None, min_pct: int | None = None) -> int:
    """Darker room, brighter light: the cap at 0 lx, the room's low level at the on-threshold and above."""
    hi = max_pct or 100
    lo = min(hi, min_pct if min_pct is not None else low_pct(room))
    dark = 1.0 - min(1.0, max(0.0, lux / lux_below)) if lux_below > 0 else 1.0
    return round(lo + (hi - lo) * dark)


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
) -> Target:
    """Brightness from the room's light sensor (else what the owner chose, else the sun), colour by the clock.

    At night a warm night light (the owner's night level when learned, else ~10 %). min_pct: the dimmest a lit
    room gets outside the night (else the room type's low level).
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
        if lux is not None and lux_below:
            pct, basis = lux_pct(lux, lux_below, room, max_pct, min_pct), "lux"
        elif day_pct is not None:
            pct, basis = day_pct, "learned"
        else:
            evening_pct = min_pct if min_pct is not None else low_pct(room)
            pct, basis = round(evening_pct + (100 - evening_pct) * f), "sun"
            if cloud is not None and f > 0:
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
    kelvin = min(max(t.kelvin, lo), hi)
    if t.hs is not None and "color" in caps:
        data["hs_color"] = t.hs
    elif "color_temp" in caps:
        data["color_temp_kelvin"] = kelvin
    elif "color" in caps:
        h, s = color_util.color_temperature_to_hs(t.kelvin)
        data["hs_color"] = (round(h, 1), round(s, 1))
    return data
