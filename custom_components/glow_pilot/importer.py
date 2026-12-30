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
# switches and lights switched together (a LED strip on a plug next to the lamp): the switch goes as a lamp
_TOGETHER_ACTIONS = {"switch.turn_on", "switch.turn_off", "switch.toggle", "homeassistant.turn_on",
                     "homeassistant.turn_off", "homeassistant.toggle"}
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


def loaded_automations(hass: HomeAssistant, blueprints: bool = False) -> list[dict] | None:
    """The configs the automation integration has loaded, or None when it isn't available.

    An automation made from a blueprint is loaded with the blueprint filled in. blueprints=True gives it as the
    owner wrote it instead (use_blueprint with its inputs: "button1_single: light.turn_on") - what the button
    learning reads; the motion analysis reads the filled-in one."""
    component = hass.data.get("automation")
    entities = getattr(component, "entities", None)
    if entities is None:
        return None
    configs = []
    for e in entities:
        bp = blueprint_inputs(e) if blueprints else None
        cfg = bp if _button_blueprint(bp) else getattr(e, "raw_config", None)
        if isinstance(cfg, dict):
            configs.append(cfg)
    return configs or None


def blueprint_inputs(entity: Any) -> dict | None:
    """The automation as the owner wrote it (use_blueprint with its inputs), when it is made from a blueprint.

    Home Assistant keeps it as raw_blueprint_inputs (2026.11 and later), before that as _blueprint_inputs."""
    for name in ("raw_blueprint_inputs", "_blueprint_inputs"):
        if isinstance(bp := getattr(entity, name, None), dict) and isinstance(bp.get("use_blueprint"), dict):
            return bp
    return None


def blueprint_paths(hass: HomeAssistant) -> dict[str, str]:
    """Alias (or id) -> blueprint path of every automation made from a blueprint."""
    out: dict[str, str] = {}
    for e in getattr(hass.data.get("automation"), "entities", None) or []:
        if (bp := blueprint_inputs(e)) and isinstance(path := bp["use_blueprint"].get("path"), str):
            cfg = getattr(e, "raw_config", None) or bp
            out[str(cfg.get("alias") or bp.get("alias") or cfg.get("id") or "?")] = path
    return out


def _button_blueprint(config: Any) -> bool:
    """A blueprint for a button or a remote (inputs like button1_event, or remote_name / remote_device)."""
    bp = config.get("use_blueprint") if isinstance(config, dict) else None
    inp = bp.get("input") if isinstance(bp, dict) else None
    if not isinstance(inp, dict):
        return False
    return any(re.fullmatch(r".+?_events?", str(k)) for k in inp) or any(
        k in inp for k in ("remote_name", "remote_device", "remote"))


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
    # What the automation switches each lamp on to, to copy it exactly (the owner's way is the start):
    light_pct: dict[str, int] = field(default_factory=dict)  # light -> brightness % (day, or always)
    light_night_pct: dict[str, int] = field(default_factory=dict)  # light -> brightness % in a night branch
    light_k: dict[str, int] = field(default_factory=dict)  # light -> colour temperature (day, or always)
    light_night_k: dict[str, int] = field(default_factory=dict)
    light_colour: dict[str, list[float]] = field(default_factory=dict)  # light -> hs colour it is switched on in
    pct_template: dict[str, str] = field(default_factory=dict)  # light -> a brightness template, rendered when on
    max_from_alias: bool = False  # max_pct came from the automation's name ("Max 65%"): a cap the owner meant
    # (start, end, kind) windows where the motion branch is negated ("not between 23 and 6"): no auto-on then
    no_on: list[tuple[float, float, str | None]] = field(default_factory=list)
    sun_below: float | None = None  # only switched on while the sun is below this elevation (°)
    warn_s: float | None = None  # how long the warning dim lasts before off (s)
    manual_hold: float | None = None  # a light set by hand: motion leaves it alone this long (min)
    # sensor -> minutes off: the light goes off when ANY of them has been off that long ("radar 2 min or PIR 10")
    sensor_off: dict[str, float] = field(default_factory=dict)
    # switches the automation turns on/off together with its lights (a LED strip on a plug): lamps, on/off only
    switch_lamps: set[str] = field(default_factory=set)
    # on entry a colour for a few seconds when a machine is ready, then the normal light (the laundry)
    entry_signal: dict[str, Any] | None = None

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
        for name in ("light_pct", "light_night_pct", "light_k", "light_night_k", "light_colour", "pct_template"):
            mine = getattr(self, name)
            for light, v in getattr(other, name).items():
                mine.setdefault(light, v)
        self.max_from_alias |= other.max_from_alias
        if other.sun_below is not None:
            self.sun_below = other.sun_below if self.sun_below is None else max(self.sun_below, other.sun_below)
        if other.warn_s is not None:
            self.warn_s = other.warn_s if self.warn_s is None else min(self.warn_s, other.warn_s)
        if other.manual_hold is not None:
            self.manual_hold = max(self.manual_hold or 0, other.manual_hold)
        for sensor, minutes in other.sensor_off.items():
            self.sensor_off.setdefault(sensor, minutes)
        self.entry_signal = self.entry_signal or other.entry_signal
        self.switch_lamps |= other.switch_lamps
        for w in other.no_on:
            if w not in self.no_on:
                self.no_on.append(w)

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
    not_covered_areas: dict[str, list[str]] = field(default_factory=dict)  # alias -> area ids of its lights
    gaps: dict[str, list[str]] = field(default_factory=dict)  # alias -> what of it Glow Pilot doesn't copy (codes)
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


def _calls(node: Any, night: bool = False, off: tuple = ()) -> Iterable[tuple[dict, bool]]:
    """Every dict in an action tree, with whether it sits in a branch that only runs at night."""
    for n, nt, _off, _t in _calls_off(node, night, off):
        yield n, nt


def _trigger_conds(conds: Any) -> tuple:
    """Trigger ids a branch's conditions ask for (`condition: trigger`), not under a "not"."""
    out: list[str] = []
    for node in _not_negated(conds):
        if node.get("condition") == "trigger":
            ids = node.get("id")
            out += [str(x) for x in (ids if isinstance(ids, list) else [ids]) if x is not None]
    return tuple(out)


def _calls_off(node: Any, night: bool = False, off: tuple = (), trig: tuple = ()
               ) -> Iterable[tuple[dict, bool, tuple, tuple]]:
    """As _calls, plus the night windows the branch is kept out of (negated time conditions) and the trigger ids
    it runs for."""
    if isinstance(node, list):
        for v in node:
            yield from _calls_off(v, night, off, trig)
    elif isinstance(node, dict):
        if isinstance(node.get("choose"), list):
            for opt in node["choose"]:
                if isinstance(opt, dict):
                    c = opt.get("conditions")
                    yield from _calls_off(opt.get("sequence"), night or _night_condition(c),
                                          off + tuple(_negated_windows(c)), trig + _trigger_conds(c))
            yield from _calls_off(node.get("default"), night, off, trig)
            return
        if "if" in node and ("then" in node or "else" in node):
            c = node.get("if")
            yield from _calls_off(node.get("then"), night or _night_condition(c),
                                  off + tuple(_negated_windows(c)), trig + _trigger_conds(c))
            yield from _calls_off(node.get("else"), night, off, trig)
            return
        yield node, night, off, trig
        for v in node.values():
            yield from _calls_off(v, night, off, trig)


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


def _negated(conds: Any) -> Iterable[Any]:
    """What sits directly under a "not" condition."""
    if isinstance(conds, list):
        for c in conds:
            yield from _negated(c)
    elif isinstance(conds, dict):
        if conds.get("condition") == "not":
            yield conds.get("conditions")
            return
        for k in ("conditions", "if"):
            yield from _negated(conds.get(k))


def _negated_windows(conds: Any) -> list[tuple[float, float, str | None]]:
    """Night windows under a "not": the branch only runs outside them (\"not between 23 and 6\")."""
    out: list[tuple[float, float, str | None]] = []
    for inner in _negated(conds):
        for node in _walk(inner):
            if node.get("condition") == "time":
                after, before = _hour(node.get("after")), _hour(node.get("before"))
                if after is not None and before is not None and after > before:
                    out.append((after, before, None))
            elif node.get("condition") == "template" and isinstance(node.get("value_template"), str):
                out += _template_windows([node])
    return out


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
    detectors = manual_detectors(configs)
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
        top_off = tuple(_negated_windows(auto.get("conditions", auto.get("condition", []))))
        trigs = auto.get("triggers", auto.get("trigger", []))
        trigs = trigs if isinstance(trigs, list) else [trigs]
        # trigger ids that aren't motion turning on (a time, a door, a price): their branches aren't copied as the
        # lamp's motion level (the evening red of Ida&Freja is the evening light, learned elsewhere)
        other_ids = {str(t.get("id")) for t in trigs if isinstance(t, dict) and t.get("id") is not None and not (
            (t.get("trigger") or t.get("platform")) == "state" and t.get("to") in (None, "on", ["on"])
            and any(e.startswith("binary_sensor.") and is_motion(e) for e in _ids(t.get("entity_id"))))}
        sw_lamps = set() if _signal_like(auto, is_motion) else switch_lamps(auto.get("actions", auto.get("action", [])))
        learned.switch_lamps = set(sw_lamps)
        for node, night, off, trig in _calls_off(auto.get("actions", auto.get("action", [])), off=top_off):
            a = _action(node)
            sw = [e for e in _all_ids(node) if e in sw_lamps] if a in _TOGETHER_ACTIONS else []
            if a in LIGHT_ACTIONS or sw:
                ents, a_ids = _targets(node)
                if a not in LIGHT_ACTIONS:  # a switch call (homeassistant.turn_on may name lights too)
                    ents, a_ids = (ents if a.startswith("homeassistant.") else []) + sw, []
                lights |= set(ents)
                target_areas |= set(a_ids)
                if not a.endswith(".turn_on") or id(node) in warn_ids:
                    continue
                turns_on = True
                on_lights |= set(ents)
                on_areas |= set(a_ids)
                data = node["data"] if isinstance(node.get("data"), dict) else {}
                if (p := _brightness(data)) is not None:
                    pcts.append(p)
                    (night_pcts if night else day_pcts).append(p)
                if trig and all(x in other_ids for x in trig):
                    continue  # a branch for a time or another trigger, not the motion
                for w in off:
                    if w not in learned.no_on:
                        learned.no_on.append(w)
                _copy_data(learned, ents, data, night)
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
            learned.warn_s = _warn_seconds(auto, warnings)
        acts = auto.get("actions", auto.get("action", []))
        learned.sun_below = _sun_below(acts) if _sun_below(acts) is not None else _sun_below(
            [{"if": auto.get("conditions", auto.get("condition", [])), "then": []}])
        for node in _walk(auto):  # "motion leaves it alone while the manual flag is on" (Ida's detector)
            if node.get("condition") == "not":
                for inner in _walk(node.get("conditions")):
                    for b in _ids(inner.get("entity_id")):
                        if inner.get("condition") == "state" and inner.get("state") == "on" and b in detectors:
                            learned.manual_hold = detectors[b]
        learned.sensor_off = _sensor_off(auto, is_motion)
        learned.motion |= set(learned.sensor_off)
        learned.entry_signal = entry_signal(acts)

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
            learned.max_from_alias = True
        elif pcts:
            learned.max_pct = max(pcts)

        per_area: dict[str, set[str]] = {}
        for light in lights:
            if a_id := area_of(light):
                per_area.setdefault(a_id, set()).add(light)
        for a_id in target_areas:
            per_area.setdefault(a_id, set())
        if per_area and _signal_like(auto, is_motion):
            res.signals[alias] = sorted(per_area)
        if per_area and (g := gaps_of(auto, is_motion, detectors, sw_lamps)):
            res.gaps[alias] = g
        if not learned.motion:
            res.not_covered[alias] = "no motion trigger (button, time, TV or alarm)"
            res.not_covered_areas[alias] = sorted(per_area)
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


_SUN_RE = re.compile(r"state_attr\(\s*['\"]sun\.sun['\"]\s*,\s*['\"]elevation['\"]\s*\)[^<>{}]*<\s*(-?\d+(?:\.\d+)?)")


def _sun_below(actions: Any) -> float | None:
    """"Only while the sun is below 2°" on the branch that switches lights on (a template on sun.sun's elevation,
    or a numeric_state on its elevation attribute)."""
    for node in _walk(actions):
        conds = node.get("conditions") if isinstance(node.get("conditions"), list) else node.get("if")
        if not isinstance(conds, list):
            continue
        seq = node.get("sequence", node.get("then"))
        if seq is not None and not any(_action(n) == "light.turn_on" for n in _walk(seq)) and seq != []:
            continue
        for c in _not_negated(conds):
            if c.get("condition") == "template" and isinstance(t := c.get("value_template"), str) and (m := _SUN_RE.search(t)):
                return float(m.group(1))
            if c.get("condition") == "numeric_state" and c.get("entity_id") == "sun.sun" \
                    and c.get("attribute") == "elevation" and isinstance(c.get("below"), (int, float)):
                return float(c["below"])
    return None


def _warn_seconds(auto: dict, warnings: list[dict]) -> float | None:
    """The shortest wait after the warning dim before the turn_off (30 s, 5 s …)."""
    waits: list[float] = []

    def lists(node: Any) -> Iterable[list]:
        if isinstance(node, list):
            yield node
            for v in node:
                yield from lists(v)
        elif isinstance(node, dict):
            for v in node.values():
                yield from lists(v)

    ids = {id(w) for w in warnings}
    for seq in lists(auto.get("actions", auto.get("action", []))):
        for i, item in enumerate(seq):
            if isinstance(item, dict) and id(item) in ids:
                ds = [m for n in _walk(seq[i + 1:]) if "delay" in n and (m := _minutes(n["delay"])) is not None]
                if ds:
                    waits.append(min(ds) * 60)
    return round(min(waits), 1) if waits else None


def manual_detectors(configs: list[dict]) -> dict[str, float]:
    """input_boolean -> minutes: an automation that turns a flag on when a light is changed (by hand) and off
    again after a delay - the owner's own "manual hold" (Ida&Freja's detector)."""
    out: dict[str, float] = {}
    for auto in configs:
        trigs = auto.get("triggers", auto.get("trigger", []))
        trigs = trigs if isinstance(trigs, list) else [trigs]
        if not any(isinstance(t, dict) and any(e.startswith("light.") for e in _ids(t.get("entity_id"))) for t in trigs):
            continue
        acts = auto.get("actions", auto.get("action", []))
        seq = acts if isinstance(acts, list) else [acts]
        on = [b for n in seq if isinstance(n, dict) and _action(n) == "input_boolean.turn_on"
              for b in _ids((n.get("target") or {}).get("entity_id") if isinstance(n.get("target"), dict) else n.get("entity_id"))]
        delays = [m for n in seq if isinstance(n, dict) and "delay" in n and (m := _minutes(n["delay"])) is not None]
        if on and delays:
            for b in on:
                out[b] = round(max(delays), 1)
    return out


def _sensor_off(auto: dict, is_motion: Callable[[str], bool]) -> dict[str, float]:
    """Several motion sensors with their own "off for" in one OR (a repeat until, or a condition): sensor ->
    minutes. Off when any of them has been off its time (radar 2 min, else the PIR 10 min)."""
    for node in _walk(auto):
        if node.get("condition") != "or" or not isinstance(node.get("conditions"), list):
            continue
        found: dict[str, float] = {}
        for c in node["conditions"]:
            if not isinstance(c, dict) or c.get("condition") != "state" or not _is_off(c.get("state")):
                continue
            mins = _minutes(c.get("for")) if c.get("for") is not None else None
            for e in _ids(c.get("entity_id")):
                if e.startswith("binary_sensor.") and mins is not None and (is_motion(e) or name_is_motion(e)
                                                                            or "presence" in e or "radar" in e):
                    found[e] = mins
        if len(found) >= 2 and len(set(found.values())) >= 2:
            return found
    return {}


_RGB_BRANCH_RE = re.compile(r"is_state\(\s*['\"]([\w.]+)['\"]\s*,\s*['\"]([^'\"]+)['\"]\s*\)\s*%\}\s*\[\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\]")
_RGB_ELSE_RE = re.compile(r"\{%-?\s*else\s*-?%\}\s*\[\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\]")
_READY_RE = re.compile(r"states\(\s*['\"](sensor\.[\w]+)['\"]\s*\)\s*\|\s*float(?:\([^)]*\))?\s*<\s*(\d+(?:\.\d+)?)"
                       r"(?:.*?is_state\(\s*['\"](input_boolean\.[\w]+)['\"]\s*,\s*['\"]off['\"]\s*\))?", re.S)


def _rgb_hs(rgb: list[int]) -> list[float]:
    import colorsys

    h, sat, _v = colorsys.rgb_to_hsv(*(max(0, min(255, x)) / 255 for x in rgb))
    return [round(h * 360, 1), round(sat * 100, 1)]


def entry_signal(actions: Any) -> dict[str, Any] | None:
    """On entry: if a machine is ready (its power below a level, its "running" flag off), a colour for a few seconds
    from a status sensor ("Billig" green, "Dyr" red, else yellow), then the normal light again."""
    for node in _walk(actions):
        if "if" not in node or not isinstance(node.get("then"), list):
            continue
        ready = []
        for c in _walk(node["if"]):
            if c.get("condition") == "template" and isinstance(t := c.get("value_template"), str):
                for m in _READY_RE.finditer(t):
                    ready.append({"power": m.group(1), "below": float(m.group(2)), "flag": m.group(3)})
        if not ready:
            continue
        then = node["then"]
        colour = next((n for n in then if isinstance(n, dict) and _action(n) == "light.turn_on"
                       and isinstance(n.get("data"), dict) and isinstance(n["data"].get("rgb_color"), str)), None)
        delay = next((m for n in then if isinstance(n, dict) and "delay" in n and (m := _minutes(n["delay"])) is not None), None)
        if colour is None or delay is None:
            continue
        tpl = colour["data"]["rgb_color"]
        states = {m.group(2): _rgb_hs([int(m.group(3)), int(m.group(4)), int(m.group(5))]) for m in _RGB_BRANCH_RE.finditer(tpl)}
        status = next((m.group(1) for m in _RGB_BRANCH_RE.finditer(tpl)), None)
        other = _RGB_ELSE_RE.search(tpl)
        return {"lights": _targets(colour)[0], "ready": ready, "status": status, "states": states,
                "default": _rgb_hs([int(x) for x in other.groups()]) if other else [60.0, 100.0],
                "pct": _brightness(colour["data"]) or 100, "seconds": round(delay * 60, 1)}
    return None


def _copy_data(learned: Learned, ents: list[str], data: dict, night: bool) -> None:
    """Per lamp: the brightness (a number or a template), colour temperature and colour it is switched on in."""
    pct = data.get("brightness_pct")
    tpl = pct if isinstance(pct, str) and "{" in pct else None
    p = _brightness(data)
    k = data.get("color_temp_kelvin", data.get("kelvin"))
    k = int(k) if isinstance(k, (int, float)) else None
    if k is None and isinstance(m := data.get("color_temp"), (int, float)) and m > 0:
        k = round(1_000_000 / m)  # mireds
    hs = _hs(data)
    for e in ents:
        if night:
            if p is not None:
                learned.light_night_pct.setdefault(e, p)
            if k is not None:
                learned.light_night_k.setdefault(e, k)
            continue
        if tpl:
            learned.pct_template.setdefault(e, tpl)
        if p is not None:
            learned.light_pct.setdefault(e, p)
        if k is not None:
            learned.light_k.setdefault(e, k)
        if hs is not None:
            learned.light_colour.setdefault(e, hs)


def _hs(data: dict) -> list[float] | None:
    """A fixed colour as hs (rgb and hs; a template or white is no colour)."""
    if isinstance(v := data.get("hs_color"), list) and len(v) == 2 and all(isinstance(x, (int, float)) for x in v):
        return [float(v[0]), float(v[1])]
    if isinstance(v := data.get("rgb_color"), list) and len(v) == 3 and all(isinstance(x, (int, float)) for x in v):
        import colorsys

        h, s, _v = colorsys.rgb_to_hsv(*(max(0, min(255, x)) / 255 for x in v))
        if s < 0.05:
            return None  # white: the lamp's own white
        return [round(h * 360, 1), round(s * 100, 1)]
    return None


def in_window(hour: float, w: tuple[float, float, str | None], weekday: int) -> bool:
    """Is this hour inside the window (crossing midnight; "week"/"weekend" by today's weekday, as the owner's
    template `now().weekday() < 5` reads it)."""
    start, end, kind = w
    inside = (hour >= start or hour < end) if start > end else (start <= hour < end)
    if not inside or kind is None:
        return inside
    return (weekday < 5) if kind == "week" else (weekday >= 5)


_LAMP_WORDS = ("led", "lys", "lamp", "light", "strip", "lampe", "pare", "paere")
_PLUMBING = ("delay", "variables", "condition", "stop", "wait_template", "wait_for_trigger")
_DOORS = ("door", "dor", "lage", "laage", "contact", "kontakt", "tur")


def _all_ids(node: dict) -> list[str]:
    target = node.get("target") if isinstance(node.get("target"), dict) else {}
    data = node.get("data") if isinstance(node.get("data"), dict) else {}
    return _ids(target.get("entity_id")) + _ids(node.get("entity_id")) + _ids(data.get("entity_id"))


def _direction(action: str | None) -> str | None:
    if not action:
        return None
    for d in ("turn_on", "turn_off", "toggle"):
        if action.endswith("." + d):
            return d
    return None


def _is_machine(entity_id: str) -> bool:
    """A machine's power plug (washer, dryer …), never a lamp."""
    e = entity_id.casefold().replace("ø", "o").replace("æ", "ae").replace("å", "aa")
    return any(w in e for w in _SIGNAL_WORDS)


def switch_lamps(actions: Any) -> set[str]:
    """Switches turned on/off in the same action as lights - in one call with them (homeassistant.turn_on) or in
    the same sequence next to a light call that does the same (the LED strip that comes on and goes off with the
    lamp). Glow Pilot takes them as lamps (on/off only). A machine's plug is never one."""
    found: set[str] = set()

    def lists(node: Any) -> Iterable[list]:
        if isinstance(node, list):
            yield node
            for v in node:
                yield from lists(v)
        elif isinstance(node, dict):
            for v in node.values():
                yield from lists(v)

    for seq in lists(actions):
        items = [x for x in seq if isinstance(x, dict)]
        light_dirs = {_direction(_action(x)) for x in items if _action(x) in LIGHT_ACTIONS}
        for x in items:
            a = _action(x)
            if a not in _TOGETHER_ACTIONS or "{" in a:
                continue
            ents = _all_ids(x)
            sws = [e for e in ents if e.startswith("switch.") and not _is_machine(e)]
            if sws and (_direction(a) in light_dirs or any(e.startswith("light.") for e in ents)):
                found |= set(sws)
    return found


def gaps_of(auto: dict, is_motion: Callable[[str], bool], detectors: dict[str, float],
            lamp_switches: set[str] | frozenset[str] = frozenset()) -> list[str]:
    """What of a light automation Glow Pilot doesn't do (codes for the panel's "stays yours" list). Switches
    switched together with the lights (lamp_switches) are lamps Glow Pilot drives: no gap."""
    out: list[str] = []
    lamps: list[str] = []  # switches that are lamps (a LED strip): copied once taken as a lamp
    others: list[str] = []  # switches that aren't (a machine's power)
    acts = auto.get("actions", auto.get("action", []))
    for node in _walk(acts):
        a = _action(node)
        if not a or a.startswith(("light.", "logbook.", "system_log.")) or a in _PLUMBING:
            continue
        domain = a.split(".", 1)[0]
        target = node.get("target") if isinstance(node.get("target"), dict) else {}
        ents = _ids(target.get("entity_id")) + _ids(node.get("entity_id"))
        if domain == "input_datetime" or (domain == "input_boolean" and set(ents) & set(detectors)):
            continue  # the owner's detector's own plumbing - copied as its manual hold
        if domain in ("switch", "homeassistant") and ents and all(e.startswith(("switch.", "light.")) for e in ents):
            for e in ents:
                if e.startswith("switch.") and e not in lamp_switches:
                    (lamps if any(w in e for w in _LAMP_WORDS) else others).append(e)
            continue
        code = "service:template" if "{" in a else f"service:{a}"
        if domain == "switch" and "{" in a:
            others += [e for e in ents if e.startswith("switch.")]
            continue
        if domain == "input_boolean" and "{" in a:
            continue  # the machines' "running" flags: the signal lamp tracks running itself
        if code not in out:
            out.append(code)
    trig_list = auto.get("triggers", auto.get("trigger", []))
    trig_list = trig_list if isinstance(trig_list, list) else [trig_list]
    button = any(isinstance(t, dict) and ((t.get("trigger") or t.get("platform")) in ("device", "event", "mqtt")
                                          or any(e.startswith("event.") for e in _ids(t.get("entity_id"))))
                 for t in trig_list)
    if lamps and not button:  # (a button switches a switch itself - Glow Pilot's buttons do that too)
        out.insert(0, "switch:" + ",".join(dict.fromkeys(lamps)))
    if others:
        out.insert(0, "service:switch (" + ", ".join(dict.fromkeys(others)) + ")")
    trigs = auto.get("triggers", auto.get("trigger", []))
    trigs = trigs if isinstance(trigs, list) else [trigs]
    return out  # (a signal lamp's steady colours, door and price are copied exactly: learn._lamp_signal)


def _signal_like(auto: dict, is_motion: Callable[[str], bool] | None = None) -> bool:
    """Colours a lamp and is triggered by a price or a machine: what Glow Pilot's signal lights do.

    A motion light whose sensor happens to sit in the laundry ("vaskerum_bevaegelse…") isn't one: only triggers
    that aren't motion count - a machine's power or status, a price."""
    is_motion = is_motion or name_is_motion
    colours = any(_action(n) == "light.turn_on" and isinstance(n.get("data"), dict)
                  and any(k in n["data"] for k in _COLOUR_KEYS)
                  for n in _walk(auto.get("actions", auto.get("action", []))))
    if not colours:
        return False
    triggers = auto.get("triggers", auto.get("trigger", []))
    ids = [e.casefold().replace("ø", "o") for t in (triggers if isinstance(triggers, list) else [triggers])
           if isinstance(t, dict) for e in _ids(t.get("entity_id")) if not is_motion(e)]
    return any(w in e for e in ids for w in _SIGNAL_WORDS)


def name_is_motion(entity_id: str) -> bool:
    return entity_id.startswith("binary_sensor.") and any(w in entity_id for w in _MOTION_WORDS)


def name_is_lux(entity_id: str) -> bool:
    return entity_id.startswith("sensor.") and any(w in entity_id for w in _LUX_WORDS)


def name_is_humidity(entity_id: str) -> bool:
    return entity_id.startswith("sensor.") and any(w in entity_id for w in _HUMIDITY_WORDS)
