"""Buttons and remotes: every source normalised to press, double, hold, release and rotate, then mapped to lights.

Sources, found by themselves:
- HA event entities (Matter, Hue, newer Zigbee2MQTT, …): the state changes, `event_type` says what happened.
- ZHA `zha_event` (command and args), Hue `hue_event` (type and subtype).
- Zigbee2MQTT: `sensor.*_action` entities and the `<base>/<name>/action` topic.

Each remote is mapped to lights: what the owner's own button automation for that button used, else the lights of
the remote's area. A remote the owner uses for something else than lights (a thermostat, a script) is left alone.
Buttons act in control mode, and in shadow mode only when the room's buttons switch is on; otherwise they are
only logged.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import Event, State, callback
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.event import async_call_later
from homeassistant.util import dt as dt_util

from . import circadian
from .const import MANUAL_HOLD_MIN
from .learn import ButtonBinding
from .rooms import normalise

if TYPE_CHECKING:
    from .discovery import Area
    from .engine import Engine

PRESS, DOUBLE, HOLD, RELEASE, ROTATE_UP, ROTATE_DOWN = (
    "press", "double", "hold", "release", "rotate_up", "rotate_down")
ROTATE_STEP_PCT = 12  # per wheel click (the owner's wheel automations: 32/255 ≈ 12.5 %)
HOLD_STEP_PCT = 10
HOLD_EVERY_S = 0.5
HOLD_MAX_STEPS = 12
MOOD_CYCLE = ("cosy", "film", "dinner", "bright")
_BAD = (STATE_UNAVAILABLE, STATE_UNKNOWN)
# Devices that have buttons but are not remotes: climate sensors with a few keys, thermostats.
_NOT_REMOTE = ("climate", "thermostat", "termostat", "temperature", "temp", "w100", "radiator", "trv")
_REMOTE_MODEL = ("remote", "switch", "dimmer", "button", "knap", "kontakt", "rodret", "somrig", "styrbar",
                 "tradfri on/off", "wheel", "bilresa", "symfonisk", "tap", "hue dimmer", "smart button")


@dataclass(frozen=True)
class Press:
    """One normalised button event."""

    kind: str  # press, double, hold, release, rotate_up, rotate_down
    channel: Any = None  # button number / channel (None: the remote's only one, or not said)
    step: int = 1  # rotate: how many clicks
    hint: str | None = None  # what the button itself says: on, off, up, down


_ON_OFF = {"on": "on", "off": "off", "toggle": None, "open": "on", "close": "off"}
_KIND_WORDS = [
    (r"(?:double|double_press|double_short_release|multi_press_2|2x|double_click)", DOUBLE),
    (r"(?:triple|multi_press_3|tripple|3x)", DOUBLE),
    (r"(?:long_release|hold_release|release|stop|brightness_stop|long_press_release)", RELEASE),
    (r"(?:long_press|long|hold|press_hold|held)", HOLD),
    (r"(?:single|short_release|press|short_press|short|click|multi_press_1|pressed|toggle)", PRESS),
]


def parse(text: str) -> Press | None:
    """Zigbee2MQTT / ZHA / Hue / event-entity words -> Press. None when it isn't a button word."""
    t = str(text or "").strip().casefold().replace("-", "_").replace(" ", "_")
    if not t or t in ("none", "unknown", "unavailable", "initial_press", "repeat", "start"):
        return None  # Hue sends initial_press before short_release / long_press: only the second one counts
    t = re.sub(r"^(?:remote_)?button_(?=\D)", "", t)  # ZHA "remote_button_double_press"
    # Wheels and dimmers that say where they turn.
    if m := re.fullmatch(r"(?:brightness_)?step_?(up|down)(?:_.*)?|rotate_(left|right)|(clock_wise|counter_clock_wise)"
                         r"|(?:dial_)?rotate_(left|right)(?:_.*)?|brightness_step_(up|down)", t):
        g = next(x for x in m.groups() if x)
        up = g in ("up", "right", "clock_wise")
        return Press(ROTATE_UP if up else ROTATE_DOWN, hint="up" if up else "down")
    if m := re.fullmatch(r"(?:brightness_)?move_(?:with_on_off_)?(up|down)|brightness_move_(up|down)|(up|down)_hold", t):
        g = next(x for x in m.groups() if x)
        return Press(HOLD, hint=g)
    if t in ("brightness_stop", "stop", "stop_with_on_off", "up_hold_release", "down_hold_release"):
        return Press(RELEASE)
    if t in _ON_OFF:
        return Press(PRESS, hint=_ON_OFF[t])
    # "on_press", "off_hold", "up_press_release" (Hue dimmer), "1_short_release", "button_2_double", "left_single"
    channel: Any = None
    rest = t
    if m := re.match(r"(?:button_?)?(\d+)_(.+)$", t):
        channel, rest = int(m.group(1)), m.group(2)
    elif m := re.match(r"(on|off|up|down|left|right|top|bottom)_(.+)$", t):
        word, rest = m.group(1), m.group(2)
        if word in ("on", "off"):
            hint = word
        elif word in ("up", "down"):
            hint = word
        else:
            hint = None
            channel = word
        for pattern, kind in _KIND_WORDS:
            if re.fullmatch(pattern + r"(?:_release)?", rest):
                if kind == HOLD and word in ("on", "up"):
                    return Press(HOLD, hint="up")
                if kind == HOLD and word in ("off", "down"):
                    return Press(HOLD, hint="down")
                return Press(kind, channel=channel, hint=hint)
        return None
    elif m := re.match(r"(.+?)_(\d+)$", t):
        rest, channel = m.group(1), int(m.group(2))
        if rest == "multi_press":
            return Press(PRESS if channel == 1 else DOUBLE)
    for pattern, kind in _KIND_WORDS:
        if re.fullmatch(pattern, rest):
            return Press(kind, channel=channel)
    return None


def from_event_entity(event_type: str, attrs: dict[str, Any], rotary: str | None) -> Press | None:
    """An event entity's new event. rotary: 'up'/'down' for one direction of a wheel (BILRESA), else None."""
    et = str(event_type or "")
    if rotary:
        m = re.fullmatch(r"multi_press_(\d+)", et)
        step = int(m.group(1)) if m else int(attrs.get("steps") or 1)
        return Press(ROTATE_UP if rotary == "up" else ROTATE_DOWN, step=max(1, step), hint=rotary)
    if direction := attrs.get("direction"):  # Hue relative rotary: start/repeat with direction and steps
        up = str(direction) in ("clock_wise", "right", "up")
        steps = attrs.get("steps") or attrs.get("step") or 1
        try:
            steps = max(1, round(int(steps) / 25)) if int(steps) > 10 else max(1, int(steps))
        except (TypeError, ValueError):
            steps = 1
        return Press(ROTATE_UP if up else ROTATE_DOWN, step=steps, hint="up" if up else "down")
    return parse(et)


def from_zha(data: dict[str, Any]) -> Press | None:
    """zha_event: command (+ args/params)."""
    command = str(data.get("command") or "")
    args = data.get("args")
    params = data.get("params") if isinstance(data.get("params"), dict) else {}
    if command in ("step", "step_with_on_off"):
        mode = params.get("step_mode", args[0] if isinstance(args, list) and args else 0)
        size = params.get("step_size", args[1] if isinstance(args, list) and len(args) > 1 else 32)
        up = str(mode).lower() in ("0", "up", "stepmode.up")
        clicks = max(1, round(float(size) / 32)) if isinstance(size, (int, float)) else 1
        return Press(ROTATE_UP if up else ROTATE_DOWN, step=clicks, hint="up" if up else "down")
    if command in ("move", "move_with_on_off"):
        mode = params.get("move_mode", args[0] if isinstance(args, list) and args else 0)
        up = str(mode).lower() in ("0", "up", "movemode.up")
        return Press(HOLD, hint="up" if up else "down")
    p = parse(command)
    if p and isinstance(button := params.get("button") or data.get("button"), (int, str)) and p.channel is None:
        p = Press(p.kind, channel=button, step=p.step, hint=p.hint)
    return p


def from_hue(data: dict[str, Any]) -> Press | None:
    """hue_event: type (initial_press, short_release, long_press, repeat, long_release) and subtype (button)."""
    kind = {"short_release": PRESS, "double_short_release": DOUBLE, "long_press": HOLD, "long_release": RELEASE,
            "repeat": None, "initial_press": None}.get(str(data.get("type") or ""), "?")
    if kind is None:
        return None  # the press itself comes with short_release; repeat is handled by our own hold steps
    if kind == "?":
        return parse(str(data.get("type") or ""))
    return Press(kind, channel=data.get("subtype"))


@dataclass
class Remote:
    remote_id: str  # device id, else the entity id
    name: str
    area_id: str | None
    model: str = ""
    entities: dict[str, tuple[Any, str | None]] = field(default_factory=dict)  # entity -> (channel, rotary dir)
    excluded: str | None = None  # why Glow Pilot leaves it alone
    buttons: int = 0  # non-rotary buttons


@dataclass
class Mapping:
    """What one channel of a remote does here."""

    area_id: str
    lights: list[str]
    binding: ButtonBinding | None  # learned from the owner, None: the area's lights by default


def _number(entity_id: str) -> int | None:
    m = re.search(r"(\d+)$", entity_id)
    return int(m.group(1)) if m else None


def _button_types(types: list[str]) -> bool:
    return any(parse(t) is not None or t in ("start", "repeat") for t in types)


def _is_rotary(types: list[str]) -> bool:
    """A wheel direction: only multi_press_N (many of them) and no long press, or Hue's start/repeat."""
    s = set(types)
    if s and s <= {"start", "repeat"}:
        return True
    multi = [t for t in s if re.fullmatch(r"multi_press_\d+", t)]
    return len(multi) >= 4 and not any("long" in t or "hold" in t for t in s)


class Buttons:
    def __init__(self, engine: Engine) -> None:
        self.e = engine
        self.hass = engine.hass
        self.remotes: dict[str, Remote] = {}  # remote id -> remote
        self.by_entity: dict[str, str] = {}  # event/action entity -> remote id
        self.enabled: set[str] = set()  # areas whose buttons act in shadow mode too (stored)
        self.mappings: dict[tuple[str, Any], Mapping] = {}  # (remote id, channel) -> mapping
        self.unmapped: dict[str, str] = {}  # remote name -> why
        self.z2m_names: dict[str, str] = {}  # Zigbee2MQTT friendly name -> remote id
        self._holds: dict[str, Callable[[], None]] = {}  # remote/channel key -> repeating hold
        self._mood_i: dict[str, int] = {}
        self._mqtt_unsubs: list[Callable[[], None]] = []
        self._mqtt_bases: set[str] = set()

    # ---------- store ----------

    def load(self, data: dict[str, Any]) -> None:
        self.enabled = set(data.get("buttons") or [])

    def store_data(self) -> dict[str, Any]:
        return {"buttons": sorted(self.enabled)}

    def acts(self, area_id: str) -> bool:
        return area_id in self.enabled or self.e.is_control(area_id)

    async def async_set_enabled(self, area_id: str, on: bool) -> None:
        (self.enabled.add if on else self.enabled.discard)(area_id)
        await self.e.store.async_save(self.e._store_data())
        self.e._notify()

    # ---------- discovery ----------

    def _device_remote(self, device_id: str) -> Remote | None:
        if device_id in self.remotes:
            return self.remotes[device_id]
        dev = dr.async_get(self.hass).async_get(device_id)
        if not dev:
            return None
        remote = Remote(device_id, dev.name_by_user or dev.name or device_id, dev.area_id, dev.model or "")
        self.remotes[device_id] = remote
        return remote

    def refresh(self) -> None:
        """Find remotes, then map each channel to lights (learned first, else the area's lights)."""
        ents, devs = er.async_get(self.hass), dr.async_get(self.hass)
        self.remotes, self.by_entity, self.z2m_names, self.mappings, self.unmapped = {}, {}, {}, {}, {}
        learned = self.e.extra
        grouped: dict[str, list[er.RegistryEntry]] = {}
        for entry in ents.entities.values():
            if entry.disabled_by:
                continue
            st = self.hass.states.get(entry.entity_id)
            if entry.domain == "event":
                types = list((st.attributes.get("event_types") if st else None)
                             or (entry.capabilities or {}).get("event_types") or [])
                if not _button_types(types):
                    continue
            elif not (entry.domain == "sensor" and entry.entity_id.endswith("_action")):
                continue
            grouped.setdefault(entry.device_id or entry.entity_id, []).append(entry)
        for key, entries in grouped.items():
            dev = devs.async_get(key) if entries[0].device_id else None
            area = dev.area_id if dev else None
            area = entries[0].area_id or area
            name = (dev.name_by_user or dev.name) if dev else entries[0].entity_id
            remote = Remote(key, name or key, area, (dev.model or "") if dev else "")
            types_of = {}
            for entry in entries:
                st = self.hass.states.get(entry.entity_id)
                types_of[entry.entity_id] = list((st.attributes.get("event_types") if st else None)
                                                 or (entry.capabilities or {}).get("event_types") or [])
            ordered = sorted(types_of, key=lambda e: (_number(e) or 0, e))
            rotary = [e for e in ordered if _is_rotary(types_of[e])]
            plain = [e for e in ordered if e not in rotary]
            for i, e in enumerate(rotary):  # pairs: first turns up, second down; pair index = channel
                remote.entities[e] = (i // 2 + 1, "up" if i % 2 == 0 else "down")
            for i, e in enumerate(plain):
                remote.entities[e] = ((i + 1) if (rotary or len(plain) > 1) else None, None)
            remote.buttons = len(plain)
            self.remotes[key] = remote
            for e in remote.entities:
                self.by_entity[e] = key
        # Remotes without entities (ZHA, Hue, Zigbee2MQTT device triggers): from devices that look like remotes
        # and from the owner's automations.
        for dev in devs.devices.values():
            if dev.id in self.remotes or dev.disabled_by:
                continue
            text = normalise(f"{dev.model or ''} {dev.name or ''}")
            integrations = {i[0] for i in dev.identifiers}
            if integrations & {"zha", "hue", "mqtt", "deconz"} and any(w in text for w in _REMOTE_MODEL):
                remote = Remote(dev.id, dev.name_by_user or dev.name or dev.id, dev.area_id, dev.model or "")
                self.remotes[dev.id] = remote
            if dev.id in self.remotes or "mqtt" in {i[0] for i in dev.identifiers}:
                for n in (dev.name, dev.name_by_user):
                    if n:
                        self.z2m_names.setdefault(n, dev.id)
        for (ref, _channel) in list(learned.buttons) + [(r, None) for r in learned.other_use]:
            if ref.startswith("z2m:") and ref[4:] not in self.z2m_names:
                remote = Remote(ref, ref[4:], None)
                self.remotes.setdefault(ref, remote)
                self.z2m_names[ref[4:]] = ref
            elif not ref.startswith(("event.", "sensor.", "z2m:")):
                self._device_remote(ref)
        # Leave alone what isn't a remote or is used for something else.
        for remote in self.remotes.values():
            text = normalise(f"{remote.model} {remote.name}")
            if any(w in text.split() or w in text.replace(" ", "") for w in _NOT_REMOTE):
                remote.excluded = "not a remote (climate sensor or thermostat)"
            for ref in (remote.remote_id, *remote.entities, *(f"z2m:{n}" for n, r in self.z2m_names.items()
                                                                if r == remote.remote_id)):
                if alias := learned.other_use.get(ref):
                    remote.excluded = f"used by {alias!r} for something else"
        self._map(learned)
        self._subscribe_mqtt(learned.mqtt_bases)

    def _ref_remote(self, ref: str) -> tuple[str | None, Any]:
        """A learned button ref -> (remote id, channel the ref itself implies)."""
        if ref in self.by_entity:
            rid = self.by_entity[ref]
            return rid, self.remotes[rid].entities[ref][0]
        if ref.startswith("z2m:"):
            return self.z2m_names.get(ref[4:], ref), None
        return (ref if ref in self.remotes else None), None

    def _lights_of(self, lights: set[str]) -> list[str]:
        """Learned targets (groups expanded) that Glow Pilot drives."""
        out: list[str] = []
        for light in sorted(lights):
            for x in self.e.disc.groups.get(light, [light]):
                if x in self.e._light_area and x not in out:
                    out.append(x)
        return out

    def _map(self, learned: Any) -> None:
        learned_map: dict[tuple[str, Any], ButtonBinding] = {}
        for (ref, channel), binding in learned.buttons.items():
            rid, implied = self._ref_remote(ref)
            if rid is None:
                continue
            key = (rid, channel if channel is not None else implied)
            learned_map.setdefault(key, ButtonBinding()).merge(binding)
        for remote in self.remotes.values():
            if remote.excluded:
                self.unmapped[remote.name] = remote.excluded
                continue
            channels = {c for c, _r in remote.entities.values()} or {None}
            channels |= {c for (rid, c) in learned_map if rid == remote.remote_id}
            for channel in channels:
                binding = learned_map.get((remote.remote_id, channel)) or learned_map.get((remote.remote_id, None))
                lights = self._lights_of(binding.lights) if binding else []
                if binding and not lights:
                    self.unmapped[remote.name] = f"its lights ({', '.join(sorted(binding.lights))}) have no area"
                    continue
                if not lights:
                    area = self.e.light_areas.get(remote.area_id or "")
                    if not area:
                        self.unmapped[remote.name] = "no area with lights"
                        continue
                    lights, binding = list(area.lights), None
                area_id = self.e._light_area[lights[0]]
                self.mappings[(remote.remote_id, channel)] = Mapping(area_id, lights, binding)

    def areas(self) -> set[str]:
        return {m.area_id for m in self.mappings.values()}

    def covered(self) -> dict[str, list[str]]:
        """Owner button automations whose buttons Glow Pilot handles in a room where buttons act."""
        out: dict[str, list[str]] = {}
        for m in self.mappings.values():
            if m.binding and self.acts(m.area_id):
                for alias in m.binding.aliases:
                    out.setdefault(alias, [])
                    name = self.e.disc.areas[m.area_id].name
                    if name not in out[alias]:
                        out[alias].append(name)
        return out

    def entities(self) -> list[str]:
        return list(self.by_entity)

    def summary(self) -> dict[str, Any]:
        areas = self.e.disc.areas
        mapped = {}
        for (rid, channel), m in sorted(self.mappings.items(), key=lambda kv: (kv[0][0], str(kv[0][1]))):
            name = self.remotes[rid].name if rid in self.remotes else rid
            label = name if channel is None else f"{name} #{channel}"
            mapped[label] = {"area": areas[m.area_id].name, "lights": m.lights,
                             "from": sorted(m.binding.aliases) if m.binding else "area"}
        return {"remotes": mapped, "not_mapped": dict(sorted(self.unmapped.items()))}

    # ---------- MQTT (Zigbee2MQTT action topics) ----------

    def _subscribe_mqtt(self, bases: set[str]) -> None:
        bases = set(bases) | {"zigbee2mqtt"}
        if bases == self._mqtt_bases or "mqtt" not in self.hass.config.components:
            return
        self.stop_mqtt()
        self._mqtt_bases = bases
        self.hass.async_create_task(self._async_subscribe(sorted(bases)))

    async def _async_subscribe(self, bases: list[str]) -> None:
        try:
            from homeassistant.components import mqtt  # noqa: PLC0415
        except ImportError:  # pragma: no cover
            return
        for base in bases:
            try:
                self._mqtt_unsubs.append(await mqtt.async_subscribe(self.hass, f"{base}/+/action", self._mqtt_msg))
            except Exception:  # noqa: BLE001 - MQTT not ready: buttons through entities still work
                return

    @callback
    def _mqtt_msg(self, msg: Any) -> None:
        parts = str(msg.topic).split("/")
        payload = msg.payload.decode() if isinstance(msg.payload, bytes) else str(msg.payload)
        if len(parts) >= 3:
            self.z2m_action(parts[-2], payload)

    def stop_mqtt(self) -> None:
        for unsub in self._mqtt_unsubs:
            unsub()
        self._mqtt_unsubs.clear()
        self._mqtt_bases = set()

    def stop(self) -> None:
        self.stop_mqtt()
        for unsub in self._holds.values():
            unsub()
        self._holds.clear()

    # ---------- inputs ----------

    @callback
    def z2m_action(self, name: str, payload: str) -> None:
        rid = self.z2m_names.get(name)
        if rid and (remote := self.remotes.get(rid)) and remote.entities:
            return  # the same press also arrives through its event/action entity: count it once
        if rid and (p := parse(payload)):
            self.handle(rid, p, f"z2m:{name}")

    @callback
    def state_changed(self, eid: str, old: State | None, new: State | None) -> None:
        rid = self.by_entity.get(eid)
        if not rid or not new or new.state in _BAD or not old or old.state == STATE_UNAVAILABLE:
            return
        if new.state == old.state:
            return
        remote = self.remotes[rid]
        channel, rotary = remote.entities[eid]
        if eid.startswith("event."):
            p = from_event_entity(str(new.attributes.get("event_type") or ""), dict(new.attributes), rotary)
        else:
            p = parse(new.state)
        if not p:
            return
        if channel is not None and p.channel is None:
            p = Press(p.kind, channel=channel, step=p.step, hint=p.hint)
        self.handle(rid, p, eid)

    @callback
    def zha_event(self, event: Event) -> None:
        dev = event.data.get("device_id")
        if isinstance(dev, str) and (p := from_zha(dict(event.data))) and self._device_remote(dev):
            self.handle(dev, p, "zha_event")

    @callback
    def hue_event(self, event: Event) -> None:
        dev = event.data.get("device_id")
        if isinstance(dev, str) and (p := from_hue(dict(event.data))) and self._device_remote(dev):
            self.handle(dev, p, "hue_event")

    # ---------- what a press does ----------

    def mapping(self, rid: str, channel: Any) -> Mapping | None:
        m = self.mappings.get((rid, channel))
        if m is None and channel is not None:
            m = self.mappings.get((rid, None))
        if m is None and (remote := self.remotes.get(rid)) and not remote.excluded and not remote.entities:
            # A remote found only now (ZHA/Hue event from a device we hadn't seen): its area's lights.
            if area := self.e.light_areas.get(remote.area_id or ""):
                m = Mapping(area.area_id, list(area.lights), None)
        return m

    def _role(self, remote: Remote, m: Mapping, p: Press) -> str:
        learned = m.binding.roles if m.binding else {}
        if p.kind == PRESS:
            if role := learned.get("press"):
                return role
            if p.hint in ("on", "off"):
                return p.hint
            if remote.buttons == 2 and not m.binding and p.channel in (1, 2) and not any(
                    r for r in remote.entities.values() if r[1]):
                return "on" if p.channel == 1 else "off"  # two-button on/off remote
            return "toggle"
        if p.kind == DOUBLE:
            return learned["double"] if learned.get("double") in ("on", "off", "toggle") else "moods"
        if p.kind == HOLD:
            if p.hint in ("up", "down"):
                return p.hint
            if role := learned.get("hold"):
                return role if role in ("up", "down") else "down"
            press = learned.get("press") or self._role(remote, m, Press(PRESS, p.channel))
            return "up" if press == "on" else "down"
        if p.kind in (ROTATE_UP, ROTATE_DOWN):
            return "up" if p.kind == ROTATE_UP else "down"
        return "stop"

    def _owner_still_runs(self, m: Mapping) -> str | None:
        """The owner's own automation for this button is still on: it handles the press, we don't twice."""
        if not m.binding:
            return None
        for st in self.hass.states.async_all("automation"):
            if st.state == STATE_ON and str(st.attributes.get("id")) in m.binding.automation_ids:
                return str(st.attributes.get("friendly_name") or st.entity_id)
        return None

    @callback
    def handle(self, rid: str, p: Press, trigger: str) -> None:
        remote = self.remotes.get(rid)
        m = self.mapping(rid, p.channel)
        if not remote or remote.excluded or not m:
            return
        area = self.e.disc.areas.get(m.area_id)
        if not area:
            return
        hold_key = f"{rid}#{p.channel}"
        if p.kind == RELEASE:
            if cancel := self._holds.pop(hold_key, None):
                cancel()
            return
        role = self._role(remote, m, p)
        acts = self.acts(m.area_id)
        owner = self._owner_still_runs(m) if acts else None
        what = {PRESS: "press", DOUBLE: "double press", HOLD: "hold", ROTATE_UP: f"turned up ×{p.step}",
                ROTATE_DOWN: f"turned down ×{p.step}"}[p.kind]
        label = remote.name if p.channel is None else f"{remote.name} #{p.channel}"
        if owner:
            self.e._decide(area, trigger, "button", m.lights,
                           f"{label}: {what} – your automation {owner!r} still handles it", button=label)
            return
        if not acts:
            self.e._decide(area, trigger, "button", m.lights, f"would {role}: {label} {what} (shadow)",
                           button=label, buttons_act=False)
            return
        if role == "moods":
            i = (self._mood_i.get(m.area_id, -1) + 1) % len(MOOD_CYCLE)
            current = self.e.active_mood.get(m.area_id)
            if current in MOOD_CYCLE and self._mood_i.get(m.area_id) is None:
                i = (MOOD_CYCLE.index(current) + 1) % len(MOOD_CYCLE)
            self._mood_i[m.area_id] = i
            self.e.apply_mood(m.area_id, MOOD_CYCLE[i], by="button")
            return
        if p.kind == HOLD:
            self._start_hold(hold_key, area, m, role, label, trigger)
            return
        step = (ROTATE_STEP_PCT * p.step) if p.kind in (ROTATE_UP, ROTATE_DOWN) else None
        self.act(area, m.lights, role, trigger, f"{label}: {what}", step_pct=step)

    def _start_hold(self, key: str, area: Area, m: Mapping, role: str, label: str, trigger: str) -> None:
        if cancel := self._holds.pop(key, None):
            cancel()
        count = {"n": 0}

        @callback
        def tick(_now: datetime | None = None) -> None:
            count["n"] += 1
            self.act(area, m.lights, role, trigger, f"{label}: hold", step_pct=HOLD_STEP_PCT, quiet=count["n"] > 1)
            if count["n"] < HOLD_MAX_STEPS:
                self._holds[key] = async_call_later(self.hass, HOLD_EVERY_S, tick)
            else:
                self._holds.pop(key, None)

        tick()

    def act(self, area: Area, lights: list[str], role: str, trigger: str, why: str,
            step_pct: int | None = None, quiet: bool = False) -> None:
        """Do it, as a person's own action: a manual hold on what we change, like the card."""
        e = self.e
        states = {x: st for x in lights if (st := self.hass.states.get(x)) and st.state not in _BAD}
        if not states:
            e._decide(area, trigger, "button", lights, f"{why}: no power")
            return
        any_on = any(st.state == STATE_ON for st in states.values())
        if role == "toggle":
            role = "off" if any_on else "on"
        e._end_mood(area.area_id)
        e.signals.forget(area.area_id)
        targets = sorted(states)
        if role == "off":
            e._send("turn_off", {"entity_id": targets}, targets, STATE_OFF)
            for x in targets:
                rt = e.lights[x]
                rt.ours = rt.shadow_ours = False
                rt.blocked = True
            e._decide(area, trigger, "button", targets, f"{why}: off", button_role="off")
            return
        if role == "on":
            s = e.settings(area)
            lux = e._room_lux(area, s) if s["lux_sensors"] else None
            t = circadian.target(dt_util.now(), e._elevation(), area.room, s["max_pct"], lux=lux,
                                 lux_below=s["lux_below"], day_pct=s["day_pct"], night_pct=s["night_pct"],
                                 night=e.night_of(area), min_pct=s["min_pct"])
            for x, st in states.items():
                e._send("turn_on", {"entity_id": [x], **circadian.payload(t, dict(st.attributes))}, [x], STATE_ON)
            reason = f"{why}: on ({t.brightness_pct} %, {t.kelvin} K)"
        else:  # up / down: a brightness step, only on lights that can dim
            sign = 1 if role == "up" else -1
            dimmable = [x for x, st in states.items() if "brightness" in circadian.capabilities(dict(st.attributes))]
            if not dimmable:
                if role == "up" and not any_on:
                    e._send("turn_on", {"entity_id": targets}, targets, STATE_ON)
                if not quiet:
                    e._decide(area, trigger, "button", targets, f"{why}: these lights can't dim")
                return
            if role == "down" and not any(states[x].state == STATE_ON for x in dimmable):
                return  # nothing to dim
            step = sign * (step_pct or HOLD_STEP_PCT)
            if role == "down":
                # never below 1 %: dimming doesn't switch off
                for x in dimmable:
                    b = states[x].attributes.get("brightness") or 0
                    pct = round(b * 100 / 255)
                    if states[x].state != STATE_ON:
                        continue
                    e._send("turn_on", {"entity_id": [x], "brightness_pct": max(1, pct + step)}, [x], STATE_ON)
            else:
                e._send("turn_on", {"entity_id": dimmable, "brightness_step_pct": step}, dimmable, STATE_ON)
            reason = f"{why}: {'+' if step > 0 else ''}{step} %"
            targets = dimmable
        until = dt_util.utcnow() + timedelta(minutes=MANUAL_HOLD_MIN)
        for x in targets:
            rt = e.lights[x]
            rt.ours = rt.shadow_ours = rt.blocked = False
            rt.hold_until = until
        if not quiet:
            e._decide(area, trigger, "button", targets, reason, button_role=role)
