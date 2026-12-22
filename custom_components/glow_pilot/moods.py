"""Moods: a room look defined once and adapted to what each light can do.

A built-in mood is abstract (brightness, colour temperature, optional colours). Each light gets what it can show:
on/off lights only switch on, dimmable lights get the brightness, white-tunable lights also the colour temperature
(clamped to their range) and colour lights the mood's colours, spread over them in turn.
An own mood is a snapshot of the room's lights and is played back as it was.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from homeassistant.components.light import ColorMode, LightEntityFeature
from homeassistant.util import color as color_util

from .circadian import capabilities
from .const import BATHROOM, BEDROOM, HALLWAY, KIDS, KITCHEN, LIVING

NONE = "none"  # the select option when no mood is active
MAX_NAME = 40
TRANSITION_S = 2

# A colour slot: (hue, saturation) or a colour temperature in kelvin (int).
Colour = tuple[float, float] | int


@dataclass(frozen=True)
class Mood:
    key: str
    names: dict[str, str]
    icon: str
    pct: tuple[int, int]  # brightness from the first to the last light (spread when they differ)
    kelvin: tuple[int, int]
    colours: tuple[Colour, ...] = ()  # used in turn on colour lights; empty: colour lights show the white
    colour_pct: int | None = None  # brightness of colour lights showing a colour (else pct)
    accent: str = "#ffb74d"  # the card's tint for this mood
    keeps_on_with_media: bool = False  # timeout doesn't switch off while a media player in the room plays
    lamp: tuple[int, int] | None = None  # (brightness %, kelvin) for table and floor lamps instead of a colour


RED, GREEN, BLUE, PURPLE = (0.0, 95.0), (125.0, 90.0), (228.0, 88.0), (275.0, 80.0)

BUILTIN: dict[str, Mood] = {m.key: m for m in (
    Mood("cosy", {"en": "Cosy", "da": "Hygge"}, "mdi:sofa", (25, 40), (2200, 2500),
         accent="#ffa04d", keeps_on_with_media=True),
    # Film: the ceiling spots deep blue and purple, low (no glare on the screen); a table or floor lamp a low warm glow
    Mood("film", {"en": "Film", "da": "Film"}, "mdi:movie-open", (8, 8), (2200, 2200),
         colours=(BLUE, PURPLE), colour_pct=8, accent="#7c6cf0", keeps_on_with_media=True, lamp=(15, 2200)),
    Mood("dinner", {"en": "Dinner", "da": "Middag"}, "mdi:silverware-fork-knife", (55, 55), (2700, 2700),
         accent="#f4a259"),
    Mood("christmas", {"en": "Christmas", "da": "Jul"}, "mdi:pine-tree", (45, 45), (2400, 2400),
         colours=(RED, GREEN, 2400), colour_pct=60, accent="#d94040"),
    Mood("bright", {"en": "Bright", "da": "Klar"}, "mdi:white-balance-sunny", (100, 100), (4000, 4000),
         accent="#ffd54f"),
    Mood("night", {"en": "Night", "da": "Nat"}, "mdi:weather-night", (5, 5), (2200, 2200),
         accent="#5c7cfa"),
    # Automatic: brightness and colour follow the light outside (light sensor, else the sun and the clouds) and
    # keep following while it's chosen; at night the night light. The values here are only a fallback.
    Mood("auto", {"en": "Automatic", "da": "Automatisk"}, "mdi:brightness-auto", (60, 60), (3000, 3000),
         accent="#64d2ff"),
)}
AUTO = "auto"
OWN_ICON = "mdi:star-four-points"
OWN_ACCENT = "#4db6ac"


# The built-in moods that fit each kind of room: a hallway or a bathroom needs no film or dinner light. A room of
# another kind gets them all. Film only where there is a TV, Christmas only in December - both follow by themselves
# (a TV moved into a room brings Film along). The owner can still switch any of them on or off per room.
FITS: dict[str, frozenset[str]] = {
    LIVING: frozenset({"auto", "bright", "cosy", "dinner", "night", "film", "christmas"}),
    KITCHEN: frozenset({"auto", "bright", "cosy", "dinner", "night", "christmas"}),
    BEDROOM: frozenset({"auto", "bright", "cosy", "night", "film"}),
    KIDS: frozenset({"auto", "bright", "cosy", "night", "film"}),
    BATHROOM: frozenset({"auto", "bright", "night"}),
    HALLWAY: frozenset({"auto", "bright", "night"}),
}


def fits(key: str, room: str, has_tv: bool, month: int) -> bool:
    """Does this built-in mood make sense in this room now?"""
    if key == "film" and not has_tv:
        return False
    if key == "christmas" and month != 12:
        return False
    allowed = FITS.get(room)
    return allowed is None or key in allowed


def name_of(key: str, language: str) -> str:
    mood = BUILTIN.get(key)
    if not mood:
        return key
    return mood.names.get(language[:2], mood.names["en"])


def find(key_or_name: str, own: dict[str, Any]) -> tuple[str, bool] | None:
    """(key, built_in) for a built-in key or name in any language, or an own mood name (case-insensitive)."""
    wanted = key_or_name.strip().casefold()
    for key, mood in BUILTIN.items():
        if wanted == key or wanted in (n.casefold() for n in mood.names.values()):
            return key, True
    for name in own:
        if wanted == name.casefold():
            return name, False
    return None


def clash(name: str) -> bool:
    """An own mood can't be called like a built-in one (or like 'none')."""
    return name.strip().casefold() == NONE or find(name, {}) is not None


def _spread(lo: int, hi: int, i: int, n: int) -> int:
    if n <= 1 or lo == hi:
        return round((lo + hi) / 2)
    return round(lo + (hi - lo) * i / (n - 1))


def _clamp_k(kelvin: int, attrs: dict[str, Any]) -> int:
    lo = attrs.get("min_color_temp_kelvin") or 2000
    hi = attrs.get("max_color_temp_kelvin") or 6500
    return int(min(max(kelvin, lo), hi))


def white(kelvin: int, caps: set[str], attrs: dict[str, Any]) -> dict[str, Any]:
    if "color_temp" in caps:
        return {"color_temp_kelvin": _clamp_k(kelvin, attrs)}
    if "color" in caps:
        h, s = color_util.color_temperature_to_hs(kelvin)
        return {"hs_color": (round(h, 1), round(s, 1))}
    return {}


def transition_ok(attrs: dict[str, Any]) -> bool:
    return bool((attrs.get("supported_features") or 0) & LightEntityFeature.TRANSITION)


_LAMP_WORDS = ("bordlampe", "gulvlampe", "standerlampe", "lampe", "lamp", "tischlampe", "stehlampe")


def is_lamp(eid: str, attrs: dict[str, Any]) -> bool:
    """A table or floor lamp (by its name), not a ceiling spot."""
    text = f"{eid} {attrs.get('friendly_name') or ''}".lower()
    return any(w in text for w in _LAMP_WORDS)


def builtin_payloads(mood: Mood, lights: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """light.turn_on data per light (entity id -> data, without entity_id)."""
    order = sorted(lights)
    lamps = {e for e in order if mood.lamp and is_lamp(e, lights[e])}
    colour_lights = [e for e in order if "color" in capabilities(lights[e]) and e not in lamps]
    out: dict[str, dict[str, Any]] = {}
    for i, eid in enumerate(order):
        attrs = lights[eid]
        caps = capabilities(attrs)
        pct = _spread(*mood.pct, i, len(order))
        kelvin = _spread(*mood.kelvin, i, len(order))
        data: dict[str, Any] = {}
        slot: Colour | None = None
        if mood.colours and eid in colour_lights:
            slot = mood.colours[colour_lights.index(eid) % len(mood.colours)]
        if eid in lamps and mood.lamp:
            pct = mood.lamp[0]
            if "color_temp" in caps or "color" in caps:
                data.update(white(mood.lamp[1], caps, attrs))
        elif isinstance(slot, tuple):
            data["hs_color"] = slot
            pct = mood.colour_pct or pct
        elif "color_temp" in caps or "color" in caps:
            data.update(white(slot if isinstance(slot, int) else kelvin, caps, attrs))
            if isinstance(slot, int) and mood.colour_pct:
                pct = mood.colour_pct
        if "brightness" in caps:
            data["brightness_pct"] = pct
        if transition_ok(attrs):
            data["transition"] = TRANSITION_S
        out[eid] = data
    return out


def snapshot(state_attrs: dict[str, tuple[str, dict[str, Any]]]) -> dict[str, dict[str, Any]]:
    """What each light looks like now: {"on", "brightness", "kelvin" | "hs" | "xy"}."""
    out: dict[str, dict[str, Any]] = {}
    for eid, (state, attrs) in sorted(state_attrs.items()):
        if state not in ("on", "off"):
            continue
        rec: dict[str, Any] = {"on": state == "on"}
        if state == "on":
            if isinstance(b := attrs.get("brightness"), (int, float)):
                rec["brightness"] = int(b)
            mode = attrs.get("color_mode")
            if mode == ColorMode.COLOR_TEMP and isinstance(k := attrs.get("color_temp_kelvin"), (int, float)):
                rec["kelvin"] = int(k)
            elif mode == ColorMode.XY and attrs.get("xy_color"):
                rec["xy"] = [round(float(v), 4) for v in attrs["xy_color"]]
            elif mode in (ColorMode.HS, ColorMode.RGB, ColorMode.RGBW, ColorMode.RGBWW) and attrs.get("hs_color"):
                rec["hs"] = [round(float(v), 1) for v in attrs["hs_color"]]
        out[eid] = rec
    return out


def own_payloads(saved: dict[str, dict[str, Any]], lights: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any] | None]:
    """Playback of a snapshot: data per light, None = switch off. Lights not in the snapshot are left alone."""
    out: dict[str, dict[str, Any] | None] = {}
    for eid, rec in saved.items():
        if eid not in lights:
            continue
        attrs = lights[eid]
        if not rec.get("on"):
            out[eid] = None
            continue
        caps = capabilities(attrs)
        data: dict[str, Any] = {}
        if "brightness" in caps and "brightness" in rec:
            data["brightness"] = rec["brightness"]
        if "kelvin" in rec:
            data.update(white(rec["kelvin"], caps, attrs))
        elif "hs" in rec and "color" in caps:
            data["hs_color"] = tuple(rec["hs"])
        elif "xy" in rec and "color" in caps:
            data["xy_color"] = tuple(rec["xy"])
        if transition_ok(attrs):
            data["transition"] = TRANSITION_S
        out[eid] = data
    return out
