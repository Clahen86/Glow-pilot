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

    def merge(self, other: ButtonBinding) -> None:
        self.aliases |= other.aliases
        self.automation_ids |= other.automation_ids
        self.lights |= other.lights
        for kind, role in other.roles.items():
            self.roles.setdefault(kind, role)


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
    """A dim colour from a time of day (week and weekend), and the time the room goes dark (Holly&Lilly style)."""
    starts: dict[str | None, tuple[float, str, int, set[str]]] = {}
    offs: dict[str | None, tuple[float, set[str]]] = {}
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
            "we_off": we_off[0] if we_off and off and we_off[0] != off[0] else None}


def _effect(nodes: Iterable[dict]) -> tuple[set[str], str | None, bool]:
    """(lights, role, other) for a list of action nodes. other: does something else than lights."""
    lights: set[str] = set()
    role: str | None = None
    other = False
    for node in nodes:
        a = _action(node)
        if not a:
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
        for ref in refs:
            if other or not binding.lights:
                if other:
                    res.other_use[ref] = alias
                continue
            res.buttons.setdefault((ref, None), ButtonBinding()).merge(binding)
        res.button_autos.setdefault(alias, []).extend(refs)
        found = True
    # 2) a remote named for Zigbee2MQTT (or a ZHA device) that drives one light
    light = inp.get("light")
    lights = [x for x in _ids(light) if x.startswith("light.")]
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
