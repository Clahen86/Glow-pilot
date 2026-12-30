"""Read-only learning beyond motion: buttons, the TV evening, a good-night fade and the smoke alarm.

Like the importer it only reads the owner's automations (and blueprint inputs) and never changes anything.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any

import colorsys

from .importer import _WEEKDAY_RE, _action, _brightness, _hour, _ids, _targets, _walk

# A button reference: an event/sensor entity id, a device id, or "z2m:<friendly name>".
ButtonKey = tuple[str, Any]  # (ref, channel or None)

_UP = ("up", "op", "plus", "hoej", "lys", "brighter", "increase", "raise")
_DOWN = ("down", "ned", "minus", "lav", "dim", "darker", "decrease", "lower")
_BP_KINDS = {"single": "press", "short": "press", "press": "press", "double": "double", "long_press": "hold",
             "while_holding": "hold", "hold": "hold", "long": "hold"}
_SMOKE_WORDS = ("smoke", "rog", "roeg", "rauch", "fire", "brand")
_TV_WORDS = ("tv", "television", "fjernsyn", "fernseher")
_BUTTON_EVENTS = ("zha_event", "hue_event", "deconz_event", "zwave_js_value_notification", "shelly.click")
_BUTTON_DOMAINS = ("mqtt", "zha", "hue", "deconz", "zwave_js", "shelly")


@dataclass
class ButtonBinding:
    """What the owner's automations do with one button (or one channel of a remote)."""

    aliases: set[str] = field(default_factory=set)
    automation_ids: set[str] = field(default_factory=set)
    lights: set[str] = field(default_factory=set)
    roles: dict[str, str] = field(default_factory=dict)  # kind (press, double, hold, rotate) -> on/off/toggle/up/down
    colours: dict[str, Any] = field(default_factory=dict)  # kind -> [h, s] or "random": the colour it sets
    hold_step: float | None = None  # brightness step per hold tick (%), as the owner's blueprint had it (3 %)
    hold_every: float | None = None  # seconds between hold ticks (0.15 s)

    def merge(self, other: ButtonBinding) -> None:
        self.aliases |= other.aliases
        self.automation_ids |= other.automation_ids
        self.lights |= other.lights
        for kind, role in other.roles.items():
            self.roles.setdefault(kind, role)
        for kind, colour in other.colours.items():
            self.colours.setdefault(kind, colour)
        self.hold_step = self.hold_step or other.hold_step
        self.hold_every = self.hold_every or other.hold_every


@dataclass
class Learned:
    buttons: dict[ButtonKey, ButtonBinding] = field(default_factory=dict)
    other_use: dict[str, str] = field(default_factory=dict)  # button ref -> alias that uses it for something else
    button_autos: dict[str, list[str]] = field(default_factory=dict)  # alias -> button refs
    mqtt_bases: set[str] = field(default_factory=set)  # Zigbee2MQTT base topics seen in automations
    film: dict[str, dict[str, Any]] = field(default_factory=dict)  # light -> turn_on data the TV evening uses
    tv_autos: list[str] = field(default_factory=list)
    bedtime: list[dict[str, Any]] = field(default_factory=list)  # {"alias", "lights", "start", "fade_s", "off", "pct"}
    smoke_autos: list[str] = field(default_factory=list)
    smoke_blink: bool = False
    # {"alias", "lights", "start", "we_start", "colour", "pct", "off", "we_off"}: a dim colour from a time, dark later
    evening: list[dict[str, Any]] = field(default_factory=list)
    # The TV evening's own times and its end: {"lights", "off_at", "on_at", "off"} - "off": TV off switches the
    # lights off (the owner's way) rather than back to how they were
    tv_times: dict[str, Any] = field(default_factory=dict)
    # Machines the owner's automations tell "done" by their power (no Appliance Watch needed):
    # power sensor -> {"below", "for_min", "above", "alias"}
    machines: dict[str, dict[str, Any]] = field(default_factory=dict)
    # The owner's own price status a signal automation reads: {"entity", "states": {"Billig": "cheap", "Dyr": "dear"}}
    price_map: dict[str, Any] = field(default_factory=dict)
    # The owner's own signal lamp, copied exactly (replaces Glow Pilot's 3 pulses): see _lamp_signal
    lamp_signal: dict[str, Any] = field(default_factory=dict)


def _triggers(auto: dict) -> list[dict]:
    t = auto.get("triggers", auto.get("trigger", []))
    return [x for x in (t if isinstance(t, list) else [t]) if isinstance(x, dict)]


def _platform(trig: dict) -> str | None:
    return trig.get("trigger") or trig.get("platform")


def _all_actions(auto: dict) -> Any:
    return auto.get("actions", auto.get("action", []))


def _trigger_ids(cond: Any) -> set[str]:
    out: set[str] = set()
    for node in _walk(cond):
        if node.get("condition") == "trigger":
            v = node.get("id")
            out |= set(v) if isinstance(v, list) else {str(v)}
    return out


def _actions_for(actions: Any, trig_id: str | None) -> list[dict]:
    """The action nodes that run for one trigger id (choose branches by trigger id), else every action."""
    found: list[dict] = []

    def visit(node: Any) -> None:
        if isinstance(node, list):
            for v in node:
                visit(v)
        elif isinstance(node, dict):
            if isinstance(node.get("choose"), list):
                matched = False
                for opt in node["choose"]:
                    if not isinstance(opt, dict):
                        continue
                    ids = _trigger_ids(opt.get("conditions"))
                    if not ids or trig_id is None or trig_id in ids:
                        matched = matched or bool(ids)
                        visit(opt.get("sequence"))
                if not matched:
                    visit(node.get("default"))
                return
            found.append(node)
            for v in node.values():
                if isinstance(v, (list, dict)):
                    visit(v)

    visit(actions)
    return found


def _branches_for(actions: Any, trig_id: str) -> list[tuple[Any, list[dict]]]:
    """(conditions, action nodes) of every choose branch that runs for this trigger id."""
    out: list[tuple[Any, list[dict]]] = []
    for node in _walk(actions):
        for opt in node.get("choose") or [] if isinstance(node.get("choose"), list) else []:
            if isinstance(opt, dict) and trig_id in _trigger_ids(opt.get("conditions")):
                out.append((opt.get("conditions"), list(_walk(opt.get("sequence")))))
    return out


def _week_kind(conds: Any) -> str | None:
    """"week" (weekday() < 5), "weekend" (weekday() >= 5) or None, from a branch's template conditions."""
    for node in _walk(conds):
        if node.get("condition") == "template" and isinstance(tpl := node.get("value_template"), str):
            if m := _WEEKDAY_RE.search(tpl):
                op, n = m.group(1), int(m.group(2))
                if (op == "<" and n == 5) or (op == "<=" and n == 4):
                    return "week"
                if (op == ">=" and n == 5) or (op == ">" and n == 4):
                    return "weekend"
    return None


def _colour_name(data: dict[str, Any]) -> str | None:
    """The night-light colour a turn_on asks for: red, amber or warm (None: something else)."""
    if isinstance(name := data.get("color_name"), str):
        return {"red": "red", "orange": "amber", "orangered": "red", "darkorange": "amber"}.get(name.casefold())
    rgb = data.get("rgb_color")
    if isinstance(data.get("hs_color"), (list, tuple)) and len(data["hs_color"]) == 2:
        hue = float(data["hs_color"][0])
    elif isinstance(rgb, (list, tuple)) and len(rgb) == 3:
        h, _l, sat = colorsys.rgb_to_hls(*(max(0, min(255, int(c))) / 255 for c in rgb))
        if sat < 0.3:
            return None  # white
        hue = h * 360
    elif "color_temp_kelvin" in data or "kelvin" in data or "color_temp" in data:
        return "warm"
    else:
        return None
    if hue < 15 or hue >= 345:
        return "red"
    if hue < 50:
        return "amber"
    return None


def _evening(auto: dict, triggers: list[dict], actions: Any, alias: str) -> dict[str, Any] | None:
    """A dim colour from a time of day (week and weekend), and the time the room goes dark (Ida&Freja style)."""
    starts: dict[str | None, tuple[float, str, int, set[str]]] = {}
    offs: dict[str | None, tuple[float, set[str]]] = {}
    off_switches: set[str] = set()  # switched off when the evening light starts (Ida's LED strip)
    for trig in triggers:
        if _platform(trig) != "time" or (at := _hour(trig.get("at"))) is None or trig.get("id") is None:
            continue
        for conds, nodes in _branches_for(actions, str(trig["id"])):
            kind = _week_kind(conds)
            ons = [n for n in nodes if _action(n) == "light.turn_on"]
            for n in ons:
                data = n.get("data") if isinstance(n.get("data"), dict) else {}
                colour, pct = _colour_name(data), _brightness(data)
                if colour and pct is not None and pct <= 30:
                    starts.setdefault(kind, (at, colour, pct, set(_targets(n)[0])))
                    off_switches |= {e for x in nodes if _action(x) in ("switch.turn_off", "homeassistant.turn_off")
                                     for e in _ids((x.get("target") or {}).get("entity_id")
                                                   if isinstance(x.get("target"), dict) else x.get("entity_id"))
                                     if e.startswith("switch.")}
            if not ons and (lights := {e for n in nodes if _action(n) == "light.turn_off" for e in _targets(n)[0]}):
                offs.setdefault(kind, (at, lights))
    if not starts:
        return None
    week = starts.get("week") or starts.get(None) or starts.get("weekend")
    we = starts.get("weekend") if starts.get("weekend") is not week else None
    off = offs.get("week") or offs.get(None) or offs.get("weekend")
    we_off = offs.get("weekend") if offs.get("weekend") is not off else None
    lights = set(week[3]) | (off[1] if off else set())
    return {"alias": alias, "lights": sorted(lights), "start": week[0], "colour": week[1], "pct": week[2],
            "we_start": we[0] if we and we[0] != week[0] else None, "off": off[0] if off else None,
            "we_off": we_off[0] if we_off and off and we_off[0] != off[0] else None,
            **({"off_switches": sorted(off_switches)} if off_switches else {})}


def _button_colour(nodes: Iterable[dict]) -> Any:
    """The colour a button's light.turn_on sets: [h, s], "random" for a random hue template, else None."""
    for node in nodes:
        if _action(node) != "light.turn_on" or not isinstance(node.get("data"), dict):
            continue
        data = node["data"]
        hs = data.get("hs_color")
        if isinstance(hs, list) and len(hs) == 2:
            if isinstance(hs[0], str) and "random" in hs[0]:
                return "random"
            if all(isinstance(x, (int, float)) for x in hs):
                return [float(hs[0]), float(hs[1])]
        rgb = data.get("rgb_color")
        if isinstance(rgb, list) and len(rgb) == 3 and all(isinstance(x, (int, float)) for x in rgb):
            h, sat, _v = colorsys.rgb_to_hsv(*(max(0, min(255, x)) / 255 for x in rgb))
            if sat >= 0.05:
                return [round(h * 360, 1), round(sat * 100, 1)]
    return None


def _effect(nodes: Iterable[dict]) -> tuple[set[str], str | None, bool]:
    """(lights, role, other) for a list of action nodes. other: does something else than lights.

    A switch switched with the lights (a LED strip on a plug) counts as a lamp: its id is in lights."""
    lights: set[str] = set()
    role: str | None = None
    other = False
    for node in nodes:
        a = _action(node)
        if not a:
            continue
        if a in ("switch.turn_on", "switch.turn_off", "switch.toggle", "homeassistant.turn_on",
                 "homeassistant.turn_off", "homeassistant.toggle"):
            target = node.get("target") if isinstance(node.get("target"), dict) else {}
            ents = _ids(target.get("entity_id")) + _ids(node.get("entity_id"))
            ok = [e for e in ents if e.startswith(("switch.", "light."))]
            if not ok or len(ok) != len(ents):
                other = True
                continue
            lights |= set(ok)
            role = role or {"turn_on": "on", "turn_off": "off", "toggle": "toggle"}[a.split(".", 1)[1]]
            continue
        if a.startswith("light."):
            ents, _areas = _targets(node)
            lights |= set(ents)
            data = node.get("data") if isinstance(node.get("data"), dict) else {}
            step = data.get("brightness_step_pct", data.get("brightness_step"))
            if a == "light.toggle":
                role = role or "toggle"
            elif a == "light.turn_off":
                role = role or "off"
            elif isinstance(step, (int, float)):
                role = role or ("up" if step > 0 else "down")
            elif a == "light.turn_on" and "brightness_pct" in data and isinstance(data["brightness_pct"], str):
                role = role or "dim"  # a template: a relative dim, direction from the trigger
            elif a == "light.turn_on" and _button_colour([node]) is not None:
                role = role or "colour"
            elif a == "light.turn_on":
                role = role or "on"
        elif a not in ("delay", "wait_template") and not a.startswith(("logbook.", "system_log.")):
            other = True
    return lights, role, other


def _direction(text: str | None) -> str | None:
    t = (text or "").casefold().replace("æ", "ae").replace("ø", "oe")
    words = re.findall(r"[a-z]+", t)
    if any(w in _UP for w in words) or any(t.endswith(w) for w in ("_up", "up")):
        return "up"
    if any(w in _DOWN for w in words) or any(t.endswith(w) for w in ("_down", "down")):
        return "down"
    return None


def _button_refs(trig: dict) -> list[tuple[str, Any, str | None]]:
    """(ref, channel, kind) for a trigger that is a button; kind None = any."""
    plat = _platform(trig)
    out: list[tuple[str, Any, str | None]] = []
    if plat == "state":
        for e in _ids(trig.get("entity_id")):
            if e.startswith("event.") or (e.startswith("sensor.") and e.endswith("_action")):
                out.append((e, None, None))
    elif plat == "device" and trig.get("domain") in _BUTTON_DOMAINS and trig.get("device_id"):
        from .buttons import parse  # noqa: PLC0415 - avoid a cycle at import time

        sub = str(trig.get("subtype") or trig.get("type") or "")
        p = parse(sub)
        out.append((str(trig["device_id"]), p.channel if p else None, p.kind if p else None))
    elif plat == "event" and trig.get("event_type") in _BUTTON_EVENTS:
        data = trig.get("event_data") if isinstance(trig.get("event_data"), dict) else {}
        if isinstance(dev := data.get("device_id"), str) and "{" not in dev and dev:
            out.append((dev, None, None))
    elif plat == "mqtt" and isinstance(topic := trig.get("topic"), str) and topic.endswith("/action") \
            and "{" not in topic:
        parts = topic.split("/")
        if len(parts) >= 3:
            out.append((f"z2m:{parts[-2]}", None, None))
    return out


# Inputs light-control blueprints name their target by (IKEA RODRET: light; others light_entity, lights …)
_BP_LIGHT_KEYS = ("light", "lights", "light_entity", "light_entities", "target_light", "target_lights",
                  "light_target", "entity", "entities", "target")


def blueprint_lights(inp: dict) -> list[str]:
    """The lights a blueprint's inputs name as its target: an entity id, a list of them, or a target selector
    ({"entity_id": …}). A switch only from an input called light (a lamp on a plug), never from "entity"."""
    out: list[str] = []
    for key in _BP_LIGHT_KEYS:
        value = inp.get(key)
        if isinstance(value, dict):
            value = value.get("entity_id")
        for x in _ids(value):
            if (x.startswith("light.") or (x.startswith("switch.") and "light" in key)) and x not in out:
                out.append(x)
    return out


def _blueprint_buttons(auto: dict, res: Learned, alias: str) -> bool:
    """Button blueprints: inputs like button1_event + button1_single, or remote_name + light (IKEA RODRET)."""
    bp = auto.get("use_blueprint")
    if not isinstance(bp, dict) or not isinstance(inp := bp.get("input"), dict):
        return False
    aid = str(auto.get("id") or "")
    found = False
    # 1) per-button inputs: "<prefix>_event" entities, "<prefix>_<kind>" actions
    for key, value in inp.items():
        m = re.fullmatch(r"(.+?)_events?", str(key))
        if not m:
            continue
        refs = _ids(value)
        if not refs:
            continue
        prefix = m.group(1)
        binding = ButtonBinding(aliases={alias}, automation_ids={aid} if aid else set())
        other = False
        for k2, v2 in inp.items():
            if not str(k2).startswith(prefix + "_") or k2 == key or not isinstance(v2, list) or not v2:
                continue
            suffix = str(k2)[len(prefix) + 1:]
            kind = next((kd for word, kd in _BP_KINDS.items() if suffix.startswith(word)), None)
            if kind is None:
                continue
            lights, role, oth = _effect(_walk(v2))
            other |= oth
            binding.lights |= lights
            if role and kind not in binding.roles:
                binding.roles[kind] = role
            if kind == "hold":
                steps = [abs(float(d["brightness_step_pct"])) for n in _walk(v2)
                         if isinstance(d := n.get("data"), dict) and isinstance(d.get("brightness_step_pct"), (int, float))]
                if steps:
                    binding.hold_step = min(steps)
        if isinstance(every := inp.get(f"{prefix}_holding_interval"), (int, float)):
            binding.hold_every = float(every)
        for ref in refs:
            if other or not binding.lights:
                if other:
                    res.other_use[ref] = alias
                continue
            res.buttons.setdefault((ref, None), ButtonBinding()).merge(binding)
        res.button_autos.setdefault(alias, []).extend(refs)
        found = True
    # 2) a remote named for Zigbee2MQTT (or a ZHA device) that drives its light(s): exactly those, not the room
    lights = blueprint_lights(inp)
    refs = []
    if isinstance(name := inp.get("remote_name"), str) and name.strip():
        refs.append(f"z2m:{name.strip()}")
        if isinstance(base := inp.get("base_topic"), str) and base.strip():
            res.mqtt_bases.add(base.strip())
        else:
            res.mqtt_bases.add("zigbee2mqtt")
    if isinstance(dev := inp.get("remote_device") or inp.get("remote"), str) and dev.strip():
        refs.append(dev.strip())
    if refs and lights:
        for ref in refs:
            res.buttons.setdefault((ref, None), ButtonBinding()).merge(
                ButtonBinding(aliases={alias}, automation_ids={aid} if aid else set(), lights=set(lights)))
        res.button_autos.setdefault(alias, []).extend(refs)
        found = True
    elif refs:
        for ref in refs:
            res.other_use.setdefault(ref, alias)
        res.button_autos.setdefault(alias, []).extend(refs)
        found = True
    return found


def is_smoke(entity_id: str) -> bool:
    obj = entity_id.split(".", 1)[-1].casefold().replace("ø", "o")
    return entity_id.startswith("binary_sensor.") and any(w in obj for w in _SMOKE_WORDS)


def is_tv(entity_id: str) -> bool:
    obj = entity_id.split(".", 1)[-1].casefold()
    return entity_id.startswith("media_player.") and (
        bool(set(re.split(r"[^a-z0-9]+", obj)) & set(_TV_WORDS)) or "television" in obj)


def _film(nodes: Iterable[dict]) -> dict[str, dict[str, Any]]:
    """light -> static turn_on data from the TV automation's turn_on calls."""
    film: dict[str, dict[str, Any]] = {}
    for node in nodes:
        if _action(node) != "light.turn_on" or not isinstance(node.get("data"), dict):
            continue
        data = node["data"]
        clean: dict[str, Any] = {}
        for k in ("brightness_pct", "color_temp_kelvin", "rgb_color", "hs_color", "xy_color", "color_name"):
            v = data.get(k)
            if isinstance(v, (int, float)) or (isinstance(v, list) and all(isinstance(x, (int, float)) for x in v)) \
                    or (k == "color_name" and isinstance(v, str) and "{" not in v):
                clean[k] = v
        if "brightness_pct" not in clean and (p := _brightness(data)) is not None:
            clean["brightness_pct"] = p
        if not clean:
            continue
        for e in _targets(node)[0]:
            film.setdefault(e, clean)
    return film


_POWER_WORDS = ("power", "effekt", "leistung", "watt")
_DONE_WORDS = ("finish", "done", "faerdig", "fardig", "complete", "slut", "end")
_START_WORDS = ("start", "running", "korer", "begin")


_PEOPLE_RE = re.compile(r"is_state\(\s*['\"]((?:person|device_tracker)\.[\w]+)['\"]\s*,\s*['\"]home['\"]\s*\)")
_POWER_BELOW_RE = re.compile(r"states\(\s*['\"](sensor\.[\w]+)['\"]\s*\)\s*\|\s*float(?:\([^)]*\))?\s*<\s*(\d+(?:\.\d+)?)")
_IS_ON_RE = re.compile(r"is_state\(\s*['\"](media_player\.[\w]+)['\"]\s*,\s*['\"](?:on|playing)['\"]\s*\)")
_COLOUR_IF_RE = re.compile(r"['\"](\w+)['\"]\s+if\s+['\"](\w+)['\"]\s+in\s+trigger\.id\s+else\s+['\"](\w+)['\"]")
_LAMP_ON = {"green": [120.0, 100.0], "purple": [277.0, 87.0], "red": [0.0, 100.0], "blue": [240.0, 100.0],
            "yellow": [60.0, 100.0], "orange": [39.0, 100.0], "white": [0.0, 0.0], "cyan": [180.0, 100.0]}


def _hs_of(data: dict[str, Any]) -> list[float] | None:
    name = data.get("color_name")
    if isinstance(name, str) and "{" not in name and name.casefold() in _LAMP_ON:
        return list(_LAMP_ON[name.casefold()])
    if isinstance(v := data.get("hs_color"), list) and len(v) == 2 and all(isinstance(x, (int, float)) for x in v):
        return [float(v[0]), float(v[1])]
    if isinstance(v := data.get("rgb_color"), list) and len(v) == 3 and all(isinstance(x, (int, float)) for x in v):
        h, sat, _v = colorsys.rgb_to_hsv(*(max(0, min(255, x)) / 255 for x in v))
        return [round(h * 360, 1), round(sat * 100, 1)]
    return None


def _lamp_signal(auto: dict, triggers: list[dict], alias: str) -> dict[str, Any] | None:
    """The owner's signal lamp, as their automation runs it (the washer/dryer one):

    - who must be home (a template of persons/trackers "home" in the conditions)
    - price: a state change of a status sensor -> per state a colour and brightness (blue 60 %, red 30 %), else
      the lamp off; only while its conditions hold (machines' flags off, their power low, TV on or sun down,
      someone in the room)
    - machines: started (power above) -> a colour, finished (power below for a while, it ran) -> green / purple,
      the door opened -> off. Machines told apart by the trigger id's word ("washer", "dryer")."""
    conds = auto.get("conditions", auto.get("condition", []))
    people = sorted({m.group(1) for c in _walk(conds) if isinstance(t := c.get("value_template"), str)
                     for m in _PEOPLE_RE.finditer(t)})
    acts = _all_actions(auto)
    status = next((e for t in triggers if _platform(t) == "state" and t.get("to") is None
                   for e in _ids(t.get("entity_id")) if e.startswith("sensor.")), None)
    out: dict[str, Any] = {"alias": alias, "people": people, "lamp": None, "price": None, "machines": {}}
    # ---- the price branch ----
    status_ids = {str(t.get("id")) for t in triggers if status in _ids(t.get("entity_id")) and t.get("id") is not None}
    for tid in status_ids:
        for opt_conds, _nodes in _branches_for(acts, tid):
            opt = next((o for n in _walk(acts) for o in (n.get("choose") or []) if isinstance(n.get("choose"), list)
                        and isinstance(o, dict) and o.get("conditions") is opt_conds), None)
            if opt is None:
                continue
            levels, default_off = {}, False
            for n in _walk(opt.get("sequence")):
                if not isinstance(n.get("choose"), list):
                    continue
                for o in n["choose"]:
                    st = next((c.get("state") for c in _walk(o.get("conditions")) if c.get("condition") == "state"
                               and status in _ids(c.get("entity_id"))), None)
                    on = next((x for x in _walk(o.get("sequence")) if _action(x) == "light.turn_on"), None)
                    if isinstance(st, str) and on is not None:
                        data = on.get("data") if isinstance(on.get("data"), dict) else {}
                        levels[st] = {"hs": _hs_of(data), "pct": _brightness(data)}
                        out["lamp"] = out["lamp"] or next(iter(_targets(on)[0]), None)
                default_off |= any(_action(x) == "light.turn_off" for x in _walk(n.get("default")))
            if not levels:
                continue
            flags = sorted({e for c in _walk(opt_conds) if c.get("condition") == "state" and c.get("state") == "off"
                            for e in _ids(c.get("entity_id")) if e.startswith("input_boolean.")})
            presence = sorted({e for c in _walk(opt_conds) if c.get("condition") == "state" and c.get("state") == "on"
                               for e in _ids(c.get("entity_id")) if e.startswith("binary_sensor.")})
            power, tv, dark = {}, [], False
            for c in _walk(opt_conds):
                if isinstance(t := c.get("value_template"), str):
                    power |= {m.group(1): float(m.group(2)) for m in _POWER_BELOW_RE.finditer(t)}
                    if (found := _IS_ON_RE.findall(t)) or "below_horizon" in t:
                        tv += found
                        dark = dark or "below_horizon" in t
            out["price"] = {"entity": status, "levels": levels, "default_off": default_off, "flags_off": flags,
                            "power_below": power, "tv_or_dark": {"tv": sorted(set(tv)), "dark": dark},
                            "presence": presence}
    # ---- the machines ----
    words = ("washer", "dryer", "vask", "torre", "tumbler", "opvask", "dish")

    def word(tid: str) -> str | None:
        t = tid.casefold()
        return next((w for w in words if w in t), None)

    for t in triggers:
        tid = str(t.get("id") or "")
        w = word(tid)
        if not w:
            continue
        for e in _ids(t.get("entity_id")):
            m = out["machines"].setdefault(w, {})
            if _platform(t) == "numeric_state" and isinstance(t.get("below"), (int, float)):
                m["power"], m["below"] = e, float(t["below"])
                f = t.get("for")
                m["for_min"] = (float(f.get("minutes", 0)) + float(f.get("seconds", 0)) / 60) if isinstance(f, dict) else 3.0
            elif _platform(t) == "numeric_state" and isinstance(t.get("above"), (int, float)):
                m["above"] = float(t["above"])
            elif _platform(t) == "state" and e.startswith("binary_sensor.") and t.get("to") == "off":
                m["door"] = e  # opened (the lid sensor goes off): the lamp off
    machine_ids = {str(t.get("id")) for t in triggers if word(str(t.get("id") or ""))}
    for tid in machine_ids:
        for _c, nodes in _branches_for(acts, tid):
            for n in nodes:
                if _action(n) != "light.turn_on" or not isinstance(n.get("data"), dict):
                    continue
                out["lamp"] = out["lamp"] or next(iter(_targets(n)[0]), None)
                cn, bp = str(n["data"].get("color_name", "")), str(n["data"].get("brightness_pct", ""))
                if mm := _COLOUR_IF_RE.search(cn):
                    first, key, other = mm.groups()
                    for w2, m in out["machines"].items():
                        m["done_hs"] = list(_LAMP_ON.get(first if key in w2 or w2 in key else other, _LAMP_ON["green"]))
                elif (hs := _hs_of(n["data"])) is not None:
                    for m in out["machines"].values():
                        m.setdefault("done_hs", hs)
                start = re.search(r"elif\s+is_start\s*%\}\s*(\w+)", cn)
                nums = [int(x) for x in re.findall(r"%\}\s*(\d{1,3})", bp)] or (
                    [int(n["data"]["brightness_pct"])] if isinstance(n["data"].get("brightness_pct"), (int, float)) else [])
                for m in out["machines"].values():
                    if start and start.group(1).casefold() in _LAMP_ON:
                        m["start_hs"] = list(_LAMP_ON[start.group(1).casefold()])
                    if nums:
                        m["done_pct"] = nums[0]
                        m["start_pct"] = nums[1] if len(nums) > 1 else nums[0]
    out["machines"] = {w: m for w, m in out["machines"].items() if m.get("power") and m.get("done_hs")}
    if not out["lamp"] or not (out["price"] or out["machines"]):
        return None
    return out


_CHEAP = ("billig", "cheap", "low", "lav", "gunstig", "billigt")
_DEAR = ("dyr", "dear", "expensive", "high", "hoj", "teuer", "dyrt")


def _price_map(auto: dict, res: Learned) -> None:
    """A state condition on a price status sensor ("Billig" / "Dyr") in an automation that colours a lamp."""
    if res.price_map:
        return
    found: dict[str, dict[str, str]] = {}
    for c in _walk(auto):
        if c.get("condition") != "state" or not isinstance(c.get("state"), str):
            continue
        word = c["state"].casefold().replace("ø", "o")
        level = "cheap" if word in _CHEAP else "dear" if word in _DEAR else None
        if not level:
            continue
        for e in _ids(c.get("entity_id")):
            if e.startswith("sensor."):
                found.setdefault(e, {})[c["state"]] = level
    for e, states in found.items():
        if set(states.values()) == {"cheap", "dear"}:
            res.price_map = {"entity": e, "states": states}
            return


def _machines(triggers: list[dict], alias: str, res: Learned) -> None:
    """numeric_state triggers on a power sensor: below X for Y (done, id like "washer_finished") and above Z
    (started)."""
    for t in triggers:
        if _platform(t) != "numeric_state":
            continue
        tid = str(t.get("id") or "").casefold().replace("æ", "ae").replace("ø", "o")
        for e in _ids(t.get("entity_id")):
            if not e.startswith("sensor.") or not any(w in e for w in _POWER_WORDS):
                continue
            m = res.machines.setdefault(e, {"alias": alias})
            if isinstance(t.get("below"), (int, float)) and (any(w in tid for w in _DONE_WORDS) or t.get("for")):
                m["below"] = float(t["below"])
                f = t.get("for")
                mins = None
                if isinstance(f, dict):
                    mins = float(f.get("minutes", 0)) + float(f.get("seconds", 0)) / 60 + float(f.get("hours", 0)) * 60
                elif isinstance(f, (int, float)):
                    mins = f / 60
                m["for_min"] = mins if mins is not None else 3.0
            elif isinstance(t.get("above"), (int, float)) and (any(w in tid for w in _START_WORDS) or not tid):
                m["above"] = float(t["above"])
            elif isinstance(t.get("above"), (int, float)):
                m["above"] = float(t["above"])
    for e in [e for e, m in res.machines.items() if "below" not in m]:
        res.machines.pop(e)


def _tv_times(triggers: list[dict], actions: Any, film_lights: set[str]) -> dict[str, Any] | None:
    """The TV evening's own clock: a time that switches its lights off (02:59), a time that starts it when the TV
    is already on (18:00), and whether TV off switches the lights off."""
    out: dict[str, Any] = {"lights": sorted(film_lights), "off_at": None, "on_at": None, "off": False}
    tv_off_ids = {str(t.get("id")) for t in triggers if _platform(t) == "state" and t.get("to") == "off"
                  and any(is_tv(e) for e in _ids(t.get("entity_id")))}
    for t in triggers:
        if _platform(t) != "time" or (at := _hour(t.get("at"))) is None or t.get("id") is None:
            continue
        nodes = [n for _c, ns in _branches_for(actions, str(t["id"])) for n in ns]
        if any(_action(n) == "light.turn_off" and set(_targets(n)[0]) & film_lights for n in nodes):
            out["off_at"] = at
        elif any(_action(n) == "light.turn_on" and set(_targets(n)[0]) & film_lights for n in nodes):
            out["on_at"] = at
    for tid in tv_off_ids:
        nodes = [n for _c, ns in _branches_for(actions, tid) for n in ns]
        if any(_action(n) == "light.turn_off" and set(_targets(n)[0]) & film_lights for n in nodes):
            out["off"] = True
    for node in _walk(actions):  # the hours the TV evening may start (time condition on the branch that lights up)
        for opt in node.get("choose") or [] if isinstance(node.get("choose"), list) else []:
            if isinstance(opt, dict) and any(_action(n) == "light.turn_on" and set(_targets(n)[0]) & film_lights
                                             for n in _walk(opt.get("sequence"))):
                for c in _walk(opt.get("conditions")):
                    if c.get("condition") == "time" and (a := _hour(c.get("after"))) is not None \
                            and (b := _hour(c.get("before"))) is not None:
                        out["window"] = [a, b]
    for node in _walk(actions):  # a branch on the TV's own state ("TV off" as a condition, not a trigger id)
        for opt in node.get("choose") or [] if isinstance(node.get("choose"), list) else []:
            if not isinstance(opt, dict):
                continue
            tv_off = any(c.get("condition") == "state" and c.get("state") == "off"
                         and any(is_tv(e) for e in _ids(c.get("entity_id"))) for c in _walk(opt.get("conditions")))
            if tv_off and any(_action(n) == "light.turn_off" and set(_targets(n)[0]) & film_lights
                              for n in _walk(opt.get("sequence"))):
                out["off"] = True
    return out if out["off_at"] is not None or out["on_at"] is not None or out["off"] or out.get("window") else None


def learn(configs: list[dict], is_smoke_sensor: Callable[[str], bool] | None = None) -> Learned:
    is_smoke_sensor = is_smoke_sensor or is_smoke
    res = Learned()
    for auto in configs:
        alias = str(auto.get("alias") or auto.get("id") or "?")
        aid = str(auto.get("id") or "")
        if "use_blueprint" in auto:
            _blueprint_buttons(auto, res, alias)
            continue
        triggers = _triggers(auto)
        actions = _all_actions(auto)
        # ---- Zigbee2MQTT base topics ----
        for trig in triggers:
            if _platform(trig) == "mqtt" and isinstance(topic := trig.get("topic"), str) and "{" not in topic \
                    and topic.endswith("/action") and topic.count("/") >= 2:
                res.mqtt_bases.add(topic.split("/")[0])
        # ---- machines done by their power ("below 4 W for 5 minutes"), and their price status ----
        _machines(triggers, alias, res)
        _price_map(auto, res)
        if not res.lamp_signal and (ls := _lamp_signal(auto, triggers, alias)):
            res.lamp_signal = ls
        # ---- buttons ----
        refs_here: list[str] = []
        for trig in triggers:
            for ref, channel, kind in _button_refs(trig):
                tid = str(trig["id"]) if trig.get("id") is not None else None
                lights, role, other = _effect(_actions_for(actions, tid))
                refs_here.append(ref)
                if other or not lights:
                    if other:
                        res.other_use[ref] = alias
                    continue
                direction = _direction(tid)
                b = ButtonBinding(aliases={alias}, automation_ids={aid} if aid else set(), lights=lights)
                if role == "dim" or (direction and role in (None, "on", "dim")):
                    if direction:
                        b.roles["rotate"] = direction
                        b.roles["hold"] = direction
                elif role:
                    b.roles[kind or "press"] = role
                    if role == "colour" and (c := _button_colour(_actions_for(actions, tid))) is not None:
                        b.colours[kind or "press"] = c
                if any(isinstance(c.get("value_template"), str) and "multi_press_1" in c["value_template"]
                       for c in _walk(auto.get("conditions", auto.get("condition", [])))):
                    b.roles.setdefault("double", "nothing")  # only a single press does something (BILRESA sofa)
                res.buttons.setdefault((ref, channel), ButtonBinding()).merge(b)
        if refs_here:
            res.button_autos[alias] = sorted(set(refs_here))
            continue
        # ---- smoke alarm ----
        smoke = [e for t in triggers if _platform(t) == "state" for e in _ids(t.get("entity_id"))
                 if is_smoke_sensor(e)]
        if smoke:
            res.smoke_autos.append(alias)
            nodes = list(_walk(actions))
            has_repeat = any("repeat" in n for n in nodes)
            ons = any(_action(n) == "light.turn_on" for n in nodes)
            offs = any(_action(n) == "light.turn_off" for n in nodes)
            res.smoke_blink |= has_repeat and ons and offs
            continue
        # ---- the TV evening ----
        tv_trigs = [t for t in triggers if _platform(t) == "state"
                    and any(is_tv(e) for e in _ids(t.get("entity_id")))]
        if tv_trigs:
            on_ids = {str(t.get("id")) for t in tv_trigs if t.get("to") in ("on", "playing")}
            nodes = [n for tid in (on_ids or {None}) for n in _actions_for(actions, tid)]  # type: ignore[arg-type]
            film = _film(nodes) or _film(list(_walk(actions)))  # branches by time, not trigger id: all turn_ons
            if film:
                res.film.update(film)
                res.tv_autos.append(alias)
                res.tv_times = _tv_times(triggers, actions, set(film)) or res.tv_times
            continue
        # ---- a good-night fade: a long dim at one time, off at a later time ----
        times = {str(t.get("id")): _hour(t.get("at")) for t in triggers if _platform(t) == "time"}
        if times and (ev := _evening(auto, triggers, actions, alias)):
            res.evening.append(ev)
        if times:
            fade = None
            off_at = None
            for tid, at in times.items():
                if at is None:
                    continue
                for node in _actions_for(actions, tid):
                    data = node.get("data") if isinstance(node.get("data"), dict) else {}
                    if _action(node) == "light.turn_on" and isinstance(tr := data.get("transition"), (int, float)) \
                            and tr >= 300 and (p := _brightness(data)) is not None and p <= 40:
                        fade = (at, float(tr), p, set(_targets(node)[0]))
                    elif _action(node) == "light.turn_off":
                        off_at = (at, set(_targets(node)[0]))
            if fade and off_at:
                start, fade_s, pct, lights = fade
                persons = sorted({e for n in _walk(auto.get("conditions", auto.get("condition", [])))
                                  for e in _ids(n.get("entity_id")) if e.startswith("person.")})
                res.bedtime.append({"alias": alias, "lights": sorted(lights | off_at[1]), "start": start,
                                    "fade_s": fade_s, "off": off_at[0], "pct": pct, "persons": persons})
    return res
