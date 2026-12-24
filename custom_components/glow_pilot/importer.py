"""Read-only analysis of existing light automations.

Learns per area which motion sensors, timeouts, brightness caps and lux thresholds the owner already uses,
day and night brightness, a warning dim before off, a humidity gate on the off and which lights motion turns
on, so Glow Pilot can keep them. It never changes or disables anything.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path
from typing import Any

import yaml

from homeassistant.core import HomeAssistant

LIGHT_ACTIONS = {"light.turn_on", "light.turn_off", "light.toggle"}
_MOTION_WORDS = ("motion", "occupancy", "presence", "bevaegelse", "til_stede", "tilstedevaerelse", "pir")
_LUX_WORDS = ("illuminance", "illuminans", "lux", "belysningsstyrke", "lysstyrke")
_HUMIDITY_WORDS = ("humidity", "luftfugtighed", "fugtighed", "feuchte", "fuktighet", "fuktighed", "vochtigheid")
WARN_MAX_PCT = 5  # a turn_on this dim, followed by a turn_off, is a "about to switch off" warning
_MAX_RE = re.compile(r"max\.?\s*(\d{1,3})\s*%", re.I)
_SIGNAL_WORDS = ("pris", "price", "vaske", "wash", "torre", "dryer", "tumbler", "opvask", "dishwasher",
                 "appliance", "maskine")
_COLOUR_KEYS = ("color_name", "hs_color", "rgb_color", "xy_color", "rgbw_color", "rgbww_color")
_DEFAULT_RE = re.compile(r"\|\s*(?:int|float)\(\s*(\d{1,3})")


# ---------- YAML fallback ----------

class _Loader(yaml.SafeLoader):
    """Safe loader that turns every !tag (!include, !secret, …) into None."""


_Loader.add_multi_constructor("!", lambda loader, suffix, node: None)


def _load(path: Path) -> Any:
    try:
        return yaml.load(path.read_text(encoding="utf-8"), Loader=_Loader)  # noqa: S506 - SafeLoader subclass
    except (OSError, yaml.YAMLError):
        return None


def load_yaml_automations(config_dir: str) -> list[dict]:
    """automations.yaml plus every `automation…:` block in packages/*.yaml."""
    base = Path(config_dir)
    found: list[dict] = []
    if isinstance(data := _load(base / "automations.yaml"), list):
        found += data
    for pkg in sorted((base / "packages").glob("*.yaml")):
        data = _load(pkg)
        if not isinstance(data, dict):
            continue
        for key, value in data.items():
            if str(key).split(" ")[0] == "automation":
                found += value if isinstance(value, list) else [value]
    return [a for a in found if isinstance(a, dict)]


def loaded_automations(hass: HomeAssistant) -> list[dict] | None:
    """The configs the automation integration has loaded, or None when it isn't available."""
    component = hass.data.get("automation")
    entities = getattr(component, "entities", None)
    if entities is None:
        return None
    configs = [e.raw_config for e in entities if isinstance(getattr(e, "raw_config", None), dict)]
    return configs or None


# ---------- analysis ----------

@dataclass
class Learned:
    """What one automation (or all automations, merged) says about one area."""

    motion: set[str] = field(default_factory=set)
    lux: set[str] = field(default_factory=set)
    timeout_min: float | None = None
    max_pct: int | None = None
    lux_below: float | None = None
    links: dict[str, set[str]] = field(default_factory=dict)  # light -> motion sensors that switch it
    day_pct: int | None = None  # brightness outside a night time branch (only when there is a night branch)
    night_pct: int | None = None  # brightness inside a time condition around midnight
    warn_pct: int | None = None  # dim to this before switching off …
    warn_transition: float | None = None  # … with this transition (s)
    humidity: dict[str, float] = field(default_factory=dict)  # sensor -> stays on while at or above this
    auto_on: bool = False  # an owner automation turns lights here on by motion …
    auto_on_lights: set[str] = field(default_factory=set)  # … these lights (or light groups) …
    auto_on_all: bool = False  # … or every light in the area (an area target)
    night_start: float | None = None  # the night window the owner's automations use for this area (hours)
    night_end: float | None = None
    night_we_start: float | None = None  # … and on the weekend, when they tell it apart
    night_we_end: float | None = None
    light_timeout: dict[str, float] = field(default_factory=dict)  # light -> minutes without motion before off

    def merge(self, other: Learned) -> None:
        self.motion |= other.motion
        for light, sensors in other.links.items():
            self.links.setdefault(light, set()).update(sensors)
        self.lux |= other.lux
        for name in ("timeout_min", "max_pct", "lux_below", "day_pct", "night_pct", "warn_transition"):
            mine, theirs = getattr(self, name), getattr(other, name)
            if theirs is not None:
                setattr(self, name, theirs if mine is None else max(mine, theirs))
        if other.warn_pct is not None:
            self.warn_pct = other.warn_pct if self.warn_pct is None else min(self.warn_pct, other.warn_pct)
        for sensor, limit in other.humidity.items():
            self.humidity[sensor] = max(limit, self.humidity.get(sensor, limit))
        self.auto_on |= other.auto_on
        self.auto_on_lights |= other.auto_on_lights
        self.auto_on_all |= other.auto_on_all
        if other.night_start is not None:  # the widest window wins (counted from noon: 22:00 is before 00:30)
            self.night_start = other.night_start if self.night_start is None else min(
                self.night_start, other.night_start, key=_from_noon)
        if other.night_end is not None:
            self.night_end = other.night_end if self.night_end is None else max(
                self.night_end, other.night_end, key=_from_noon)
        if other.night_we_start is not None:
            self.night_we_start = other.night_we_start if self.night_we_start is None else min(
                self.night_we_start, other.night_we_start, key=_from_noon)
        if other.night_we_end is not None:
            self.night_we_end = other.night_we_end if self.night_we_end is None else max(
                self.night_we_end, other.night_we_end, key=_from_noon)
        for light, minutes in other.light_timeout.items():
            self.light_timeout[light] = max(minutes, self.light_timeout.get(light, minutes))

    def as_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        if self.motion:
            out["motion_sensors"] = sorted(self.motion)
        if self.lux:
            out["lux_sensors"] = sorted(self.lux)
        for name in ("timeout_min", "max_pct", "lux_below", "day_pct", "night_pct"):
            if (v := getattr(self, name)) is not None:
                out[name] = v
        if self.warn_pct is not None:
            out["warn_dim"] = {"brightness_pct": self.warn_pct, "transition": self.warn_transition}
        if self.humidity:
            out["humidity_hold"] = dict(sorted(self.humidity.items()))
        if self.night_start is not None and self.night_end is not None:
            out["night"] = f"{_hhmm(self.night_start)}–{_hhmm(self.night_end)}"
        if self.night_we_start is not None and self.night_we_end is not None:
            out["night_weekend"] = f"{_hhmm(self.night_we_start)}–{_hhmm(self.night_we_end)}"
        if self.auto_on:
            out["auto_on"] = True
            if self.auto_on_lights and not self.auto_on_all:
                out["auto_on_lights"] = sorted(self.auto_on_lights)
        return out


@dataclass
class ImportResult:
    automations: dict[str, dict[str, dict]] = field(default_factory=dict)  # alias -> area name -> learned
    not_covered: dict[str, str] = field(default_factory=dict)  # alias -> reason
    areas: dict[str, Learned] = field(default_factory=dict)  # area_id -> merged learning
    signals: dict[str, list[str]] = field(default_factory=dict)  # alias -> area ids: colours a lamp on price/machine
    source: str = ""


def _walk(node: Any) -> Iterable[dict]:
    """Every dict nested anywhere in an automation."""
    if isinstance(node, dict):
        yield node
        for v in node.values():
            yield from _walk(v)
    elif isinstance(node, list):
        for v in node:
            yield from _walk(v)


def _calls(node: Any, night: bool = False) -> Iterable[tuple[dict, bool]]:
    """Every dict in an action tree, with whether it sits in a branch that only runs at night."""
    if isinstance(node, list):
        for v in node:
            yield from _calls(v, night)
    elif isinstance(node, dict):
        if isinstance(node.get("choose"), list):
            for opt in node["choose"]:
                if isinstance(opt, dict):
                    yield from _calls(opt.get("sequence"), night or _night_condition(opt.get("conditions")))
            yield from _calls(node.get("default"), night)
            return
        if "if" in node and ("then" in node or "else" in node):
            yield from _calls(node.get("then"), night or _night_condition(node.get("if")))
            yield from _calls(node.get("else"), night)
            return
        yield node, night
        for v in node.values():
            yield from _calls(v, night)


def _from_noon(hours: float) -> float:
    return (hours - 12) % 24


def _hhmm(hours: float) -> str:
    total = round(hours * 60) % (24 * 60)
    return f"{total // 60:02d}:{total % 60:02d}"


def _hour(value: Any) -> float | None:
    if isinstance(value, str) and re.fullmatch(r"\d{1,2}:\d{2}(:\d{2})?", value.strip()):
        h, m = value.strip().split(":")[:2]
        return int(h) + int(m) / 60
    return None


def _not_negated(conds: Any) -> Iterable[dict]:
    """Every condition dict, leaving out what sits under a "not" (\"not between 23 and 6\" is a day branch)."""
    if isinstance(conds, list):
        for c in conds:
            yield from _not_negated(c)
    elif isinstance(conds, dict):
        if conds.get("condition") == "not":
            return
        yield conds
        for k in ("conditions", "if"):
            yield from _not_negated(conds.get(k))


def _night_window(conds: Any) -> tuple[float, float] | None:
    """A time condition around midnight, e.g. after 23:00 before 06:00: (start, end) in hours."""
    for node in _not_negated(conds):
        if node.get("condition") != "time":
            continue
        after, before = _hour(node.get("after")), _hour(node.get("before"))
        if after is not None and before is not None and after > before:
            return after, before  # crosses midnight
        if (after is not None and after >= 21) or (before is not None and before <= 6):
            return (after if after is not None else 23.0), (before if before is not None else 6.0)
    return None


def _night_condition(conds: Any) -> bool:
    return _night_window(conds) is not None


_WEEKDAY_RE = re.compile(r"weekday\(\)\s*(<=|>=|<|>|==)\s*(\d)")
# now().hour >= 22, or now() >= today_at("22:00") …
_HOUR_FROM_RE = re.compile(r"(?:\.hour\s*>=?\s*(\d{1,2}))|(?:>=?\s*today_at\(\s*[\"'](\d{1,2}):(\d{2}))")
_HOUR_TO_RE = re.compile(r"(?:\.hour\s*<\s*(\d{1,2}))|(?:<\s*today_at\(\s*[\"'](\d{1,2}):(\d{2}))")


def _tpl_hour(m: re.Match) -> float:
    if m.group(1) is not None:
        return float(m.group(1))
    return int(m.group(2)) + int(m.group(3)) / 60


def _template_windows(conds: Any) -> list[tuple[float, float, str | None]]:
    """Night windows in template conditions, e.g. {{ now().weekday() < 5 and (now().hour >= 22 or now().hour < 6) }}:
    (start, end, "week" | "weekend" | None)."""
    found = []
    for node in _not_negated(conds):
        if node.get("condition") != "template" or not isinstance(tpl := node.get("value_template"), str):
            continue
        cuts = [m.start() for m in _WEEKDAY_RE.finditer(tpl)] or [0]
        for i, at in enumerate(cuts):
            part = tpl[at:cuts[i + 1] if i + 1 < len(cuts) else len(tpl)]
            kind = None
            if m := _WEEKDAY_RE.search(part):
                op, n = m.group(1), int(m.group(2))
                if (op == "<" and n == 5) or (op == "<=" and n == 4):
                    kind = "week"
                elif (op == ">=" and n == 5) or (op == ">" and n == 4):
                    kind = "weekend"
            frm, to = _HOUR_FROM_RE.search(part), _HOUR_TO_RE.search(part)
            if frm and to and _tpl_hour(frm) >= 18 and _tpl_hour(to) <= 12:
                found.append((_tpl_hour(frm), _tpl_hour(to), kind))
    return found


def _all_windows(auto: dict) -> set[tuple[float, float, str | None]]:
    found: set[tuple[float, float, str | None]] = set()
    for node in _walk(auto):
        for key in ("conditions", "condition", "if"):
            if isinstance(node.get(key), (list, dict)):
                if w := _night_window(node[key]):
                    found.add((w[0], w[1], None))
                found |= set(_template_windows(node[key]))
    return found


def night_windows(auto: dict) -> list[tuple[float, float]]:
    """Every night window an automation's conditions (top level, choose, if) define, on weekdays."""
    return sorted((s, e) for s, e, kind in _all_windows(auto) if kind != "weekend")


def weekend_night_windows(auto: dict) -> list[tuple[float, float]]:
    """The night windows an automation keeps for the weekend only (weekday() >= 5)."""
    return sorted((s, e) for s, e, kind in _all_windows(auto) if kind == "weekend")


def _warnings(auto: dict) -> list[dict]:
    """Dim light.turn_on calls followed, in the same sequence, by a light.turn_off: a warning before off."""
    found: list[dict] = []

    def lists(node: Any) -> Iterable[list]:
        if isinstance(node, list):
            yield node
            for v in node:
                yield from lists(v)
        elif isinstance(node, dict):
            for v in node.values():
                yield from lists(v)

    for seq in lists(auto.get("actions", auto.get("action", []))):
        for i, item in enumerate(seq):
            if not isinstance(item, dict) or _action(item) != "light.turn_on":
                continue
            pct = _brightness(item["data"]) if isinstance(item.get("data"), dict) else None
            if pct is None or pct > WARN_MAX_PCT:
                continue
            if any(_action(n) == "light.turn_off" for n in _walk(seq[i + 1:])):
                found.append(item)
    return found


def _is_off(value: Any) -> bool:
    return value == "off" or (isinstance(value, list) and "off" in value)


def _ids(value: Any) -> list[str]:
    if isinstance(value, str):
        return [v.strip() for v in value.split(",") if v.strip() and "{" not in v]
    if isinstance(value, list):
        return [v for v in value if isinstance(v, str) and "{" not in v]
    return []


def _minutes(value: Any) -> float | None:
    """A for:/delay: duration in minutes; None for templates."""
    if isinstance(value, (int, float)):
        return value / 60
    if isinstance(value, dict):
        if any(isinstance(v, str) and "{" in v for v in value.values()):
            return None
        try:
            return timedelta(**{k: float(v) for k, v in value.items() if k in
                                ("days", "hours", "minutes", "seconds", "milliseconds")}).total_seconds() / 60
        except (TypeError, ValueError):
            return None
    if isinstance(value, str) and re.fullmatch(r"\d{1,2}:\d{2}(:\d{2})?", value.strip()):
        parts = [int(p) for p in value.strip().split(":")] + [0]
        return parts[0] * 60 + parts[1] + parts[2] / 60
    return None


def _brightness(data: dict) -> int | None:
    if (v := data.get("brightness_pct")) is not None:
        if isinstance(v, (int, float)):
            return int(v)
        if isinstance(v, str) and (m := _DEFAULT_RE.search(v)):
            return int(m.group(1))  # a template like "{{ states('sensor.x') | int(65) }}"
    if isinstance(v := data.get("brightness"), (int, float)):
        return round(v * 100 / 255)
    return None


def _action(node: dict) -> str | None:
    a = node.get("action") or node.get("service")
    return a if isinstance(a, str) else None


def _targets(node: dict) -> tuple[list[str], list[str]]:
    """Light entity ids and area ids a light action targets."""
    target = node.get("target") if isinstance(node.get("target"), dict) else {}
    data = node.get("data") if isinstance(node.get("data"), dict) else {}
    ents = _ids(target.get("entity_id")) + _ids(node.get("entity_id")) + _ids(data.get("entity_id"))
    return [e for e in ents if e.startswith("light.")], _ids(target.get("area_id"))


def _off_minutes(trigger: dict, motion: set[str]) -> float | None:
    """`for:` of a trigger that fires when a motion sensor clears."""
    to = trigger.get("to")
    to = to if isinstance(to, list) else [to]
    if "off" in to and set(_ids(trigger.get("entity_id"))) & motion:
        return _minutes(trigger.get("for")) if trigger.get("for") is not None else 0.0
    return None


def analyse(
    configs: list[dict],
    area_of: Callable[[str], str | None],
    area_name: Callable[[str], str],
    is_motion: Callable[[str], bool],
    is_lux: Callable[[str], bool],
    is_humidity: Callable[[str], bool] | None = None,
) -> ImportResult:
    is_humidity = is_humidity or name_is_humidity
    res = ImportResult()
    for auto in configs:
        alias = str(auto.get("alias") or auto.get("id") or "?")
        if "use_blueprint" in auto:
            if "light." in str(auto.get("use_blueprint")):
                res.not_covered[alias] = "blueprint"
            continue
        lights: set[str] = set()
        target_areas: set[str] = set()
        learned = Learned()
        pcts: list[int] = []
        day_pcts: list[int] = []
        night_pcts: list[int] = []
        turns_on = False
        on_lights: set[str] = set()  # lights (or groups) a light.turn_on targets
        on_areas: set[str] = set()
        warnings = _warnings(auto)
        warn_ids = {id(w) for w in warnings}
        for node, night in _calls(auto.get("actions", auto.get("action", []))):
            if (a := _action(node)) in LIGHT_ACTIONS:
                ents, a_ids = _targets(node)
                lights |= set(ents)
                target_areas |= set(a_ids)
                if a != "light.turn_on" or id(node) in warn_ids:
                    continue
                turns_on = True
                on_lights |= set(ents)
                on_areas |= set(a_ids)
                if isinstance(node.get("data"), dict) and (p := _brightness(node["data"])) is not None:
                    pcts.append(p)
                    (night_pcts if night else day_pcts).append(p)
        if not lights and not target_areas:
            continue  # not a light automation
        if night_pcts:
            learned.night_pct = max(night_pcts)
            if day_pcts:
                learned.day_pct = max(day_pcts)
        if windows := night_windows(auto):
            learned.night_start = min((w[0] for w in windows), key=_from_noon)
            learned.night_end = max((w[1] for w in windows), key=_from_noon)
        if windows := weekend_night_windows(auto):
            learned.night_we_start = min((w[0] for w in windows), key=_from_noon)
            learned.night_we_end = max((w[1] for w in windows), key=_from_noon)
            if learned.night_start is None:  # only a weekend window: the week has none of its own
                learned.night_start, learned.night_end = learned.night_we_start, learned.night_we_end
        if warnings:
            learned.warn_pct = min(_brightness(w["data"]) or 1 for w in warnings)
            trans = [w["data"].get("transition") for w in warnings]
            learned.warn_transition = max((t for t in trans if isinstance(t, (int, float))), default=None)

        triggers = auto.get("triggers", auto.get("trigger", []))
        triggers = triggers if isinstance(triggers, list) else [triggers]
        for trig in triggers:
            if isinstance(trig, dict) and (trig.get("trigger") or trig.get("platform")) == "state":
                learned.motion |= {e for e in _ids(trig.get("entity_id")) if e.startswith("binary_sensor.")
                                   and is_motion(e)}
            if isinstance(trig, dict) and (trig.get("trigger") or trig.get("platform")) == "state":
                to = trig.get("to")
                if (to is None or to == "on" or (isinstance(to, list) and "on" in to)) and any(
                        e in learned.motion for e in _ids(trig.get("entity_id"))):
                    learned.auto_on = turns_on
        offs = [m for t in triggers if isinstance(t, dict) and (m := _off_minutes(t, learned.motion)) is not None]
        if offs:
            delays = [m for n in _walk(auto.get("actions", auto.get("action", [])))
                      if "delay" in n and (m := _minutes(n["delay"])) is not None]
            learned.timeout_min = round(max(offs) + (max(delays) if delays else 0), 1)

        off_for: list[float] = []
        for node in _walk(auto):
            if node.get("condition") == "state" and _is_off(node.get("state")) and node.get("for") is not None \
                    and set(_ids(node.get("entity_id"))) & learned.motion:
                if (m := _minutes(node["for"])) is not None:
                    off_for.append(m)  # "occupancy off for 5 minutes" before switching off
            if node.get("condition") == "numeric_state" or node.get("trigger") == "numeric_state":
                lux_ents = [e for e in _ids(node.get("entity_id")) if is_lux(e)]
                if lux_ents and isinstance(node.get("below"), (int, float)):
                    learned.lux |= set(lux_ents)
                    below = float(node["below"])
                    learned.lux_below = below if learned.lux_below is None else max(learned.lux_below, below)
            if node.get("condition") == "numeric_state" and isinstance(node.get("below"), (int, float)):
                for e in _ids(node.get("entity_id")):
                    if is_humidity(e):  # the lights may only go off below this humidity
                        learned.humidity[e] = max(float(node["below"]), learned.humidity.get(e, 0.0))
        if off_for:
            learned.timeout_min = round(max(off_for), 1)
        if learned.timeout_min is not None:
            learned.light_timeout = {light: learned.timeout_min for light in lights}
        if m := _MAX_RE.search(alias):
            learned.max_pct = int(m.group(1))
        elif pcts:
            learned.max_pct = max(pcts)

        per_area: dict[str, set[str]] = {}
        for light in lights:
            if a_id := area_of(light):
                per_area.setdefault(a_id, set()).add(light)
        for a_id in target_areas:
            per_area.setdefault(a_id, set())
        if per_area and _signal_like(auto):
            res.signals[alias] = sorted(per_area)
        if not learned.motion:
            res.not_covered[alias] = "no motion trigger (button, time, TV or alarm)"
            continue
        if not per_area:
            res.not_covered[alias] = "lights without an area"
            continue
        res.automations[alias] = {}
        motion_on = learned.auto_on
        for a_id in sorted(per_area):
            # Per area: only the lights this automation switches on by motion count as auto-on.
            learned.auto_on_all = motion_on and a_id in on_areas
            learned.auto_on_lights = (per_area[a_id] & on_lights) if motion_on else set()
            learned.auto_on = bool(learned.auto_on_all or learned.auto_on_lights)
            res.automations[alias][area_name(a_id)] = learned.as_dict()
            learned.links = {light: set(learned.motion) for light in per_area[a_id]}
            res.areas.setdefault(a_id, Learned()).merge(learned)
        if unmapped := sorted(e for e in lights if not area_of(e)):
            res.automations[alias]["(no area)"] = {"lights": unmapped}
    return res


def _signal_like(auto: dict) -> bool:
    """Colours a lamp and is triggered by a price or a machine: what Glow Pilot's signal lights do."""
    colours = any(_action(n) == "light.turn_on" and isinstance(n.get("data"), dict)
                  and any(k in n["data"] for k in _COLOUR_KEYS)
                  for n in _walk(auto.get("actions", auto.get("action", []))))
    if not colours:
        return False
    triggers = auto.get("triggers", auto.get("trigger", []))
    ids = [e.casefold().replace("ø", "o") for t in (triggers if isinstance(triggers, list) else [triggers])
           if isinstance(t, dict) for e in _ids(t.get("entity_id"))]
    return any(w in e for e in ids for w in _SIGNAL_WORDS)


def name_is_motion(entity_id: str) -> bool:
    return entity_id.startswith("binary_sensor.") and any(w in entity_id for w in _MOTION_WORDS)


def name_is_lux(entity_id: str) -> bool:
    return entity_id.startswith("sensor.") and any(w in entity_id for w in _LUX_WORDS)


def name_is_humidity(entity_id: str) -> bool:
    return entity_id.startswith("sensor.") and any(w in entity_id for w in _HUMIDITY_WORDS)
