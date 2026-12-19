"""Signal lights: one colour lamp per room shows the electricity price and when a machine is done.

Sources are found by themselves: the Energy Pilot price level (cheap/mid/dear) and appliance status sensors
(Appliance Watch and alike) that go to "finished". Signals only show while someone is in the room, never
between 23 and 06 and never during Film (price: not during Night either). A room in shadow mode only logs what
a signal would do, unless its signals switch is on.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import State, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_call_later
from homeassistant.util import dt as dt_util

from . import circadian, moods
from .const import LIVING
from .rooms import normalise

if TYPE_CHECKING:
    from .discovery import Area
    from .engine import Engine

PRICE_PLATFORMS = {"energy_pilot"}
PRICE_SUFFIXES = ("_prisniveau", "_price_level")
APPLIANCE_PLATFORMS = {"appliance_watch", "ha_washdata", "washdata"}
DONE = {"finished", "done", "complete", "completed"}
CHEAP, MID, DEAR = "cheap", "mid", "dear"

PRESENCE_MIN = 15  # a motion sensor that was on this recently still means someone is in the room
WAIT_H = 2  # a finished machine waits this long for someone to come into a room
PULSES = 3
PULSE_STEP_S = 1  # bright, dim, bright, dim, bright, dim, restore: ~6 s
PULSE_HI, PULSE_LO = 100, 15

TINT = {CHEAP: (240.0, 100.0), DEAR: (0.0, 100.0)}  # clear blue, clear red (as the owner had)
GREEN, PURPLE = moods.GREEN, moods.PURPLE
_DRYER_WORDS = ("toerretumbler", "tumbler", "dryer", "trockner", "torktumlare", "droger", "droogkast")
_PREFERRED = ("bordlampe", "gulvlampe", "table", "floor", "standerlampe", "tischlampe", "stehlampe")
_LAMP = ("lamp",)  # lampe, lamp, lampa …
_CEILING = ("loft", "ceiling", "spot", "pendel", "pendant", "decke", "tak", "plafond")
_BAD = (STATE_UNAVAILABLE, STATE_UNKNOWN)


def machine_colour(name: str, kind: str | None = None) -> tuple[float, float]:
    """Purple for a dryer, green for everything else (washer, dishwasher …)."""
    if kind == "dryer" or any(w in normalise(name).replace(" ", "") for w in _DRYER_WORDS):
        return PURPLE
    return GREEN


def pick_lamp(area: Area, names: dict[str, str], grouped: set[str]) -> str | None:
    """The room's signal lamp: a colour light, preferably not in a (ceiling) group and called table/floor lamp."""
    colour = [light for light in area.lights if "color" in area.caps.get(light, [])]
    if not colour:
        return None

    def rank(light: str) -> tuple:
        text = normalise(f"{light.split('.', 1)[1]} {names.get(light, '')}").replace(" ", "")
        preferred = any(w in text for w in _PREFERRED)
        living = area.room == LIVING
        return (light in grouped, any(w in text for w in _CEILING) and not preferred,
                not (preferred and living), not preferred, not any(w in text for w in _LAMP), light)

    return min(colour, key=rank)


class Signals:
    def __init__(self, engine: Engine) -> None:
        self.e = engine
        self.hass = engine.hass
        self.lamps: dict[str, str] = {}  # area -> signal lamp
        self.manual: dict[str, str] = {}  # area -> lamp chosen with glow_pilot.set_signal_lamp (stored)
        self.enabled: set[str] = set()  # areas whose signals act even in shadow mode (stored)
        self.price: str | None = None
        self.appliances: dict[str, dict[str, Any]] = {}  # status sensor -> {"name", "colour"}
        self.tint: dict[str, dict[str, Any]] = {}  # area -> {"level", "lamp", "before", "acted"}
        self.dismissed: dict[str, str] = {}  # area -> price level the owner changed the lamp away from
        self.pulsing: dict[str, list[Callable[[], None]]] = {}
        self.pending: list[dict[str, Any]] = []  # finished machines waiting for someone in a room
        self.seen: dict[str, datetime] = {}  # motion sensor -> last time it was seen on

    # ---------- discovery ----------

    def load(self, data: dict[str, Any]) -> None:
        self.manual = {a: e for a, e in (data.get("signal_lamps") or {}).items() if isinstance(e, str)}
        self.enabled = set(data.get("signals") or [])

    def store_data(self) -> dict[str, Any]:
        return {"signal_lamps": dict(sorted(self.manual.items())), "signals": sorted(self.enabled)}

    def refresh(self) -> None:
        reg = er.async_get(self.hass)
        self.price, self.appliances = None, {}
        for entry in reg.entities.values():
            if entry.disabled_by or entry.domain != "sensor":
                continue
            eid = entry.entity_id
            if entry.platform in PRICE_PLATFORMS and (
                    eid.endswith(PRICE_SUFFIXES) or str(entry.unique_id).endswith("price_level")):
                self.price = self.price or eid
                continue
            state = self.hass.states.get(eid)
            options = (state.attributes.get("options") if state else None) or (entry.capabilities or {}).get("options")
            done_option = isinstance(options, list) and bool(DONE & set(options))
            if (entry.platform in APPLIANCE_PLATFORMS and eid.endswith("_status")) or (
                    eid.endswith("_status") and done_option and entry.platform in APPLIANCE_PLATFORMS | {"template"}):
                attrs = state.attributes if state else {}
                name = attrs.get("name") or entry.name or str(attrs.get("friendly_name") or "").removesuffix(
                    " Status") or eid.split(".", 1)[1].removesuffix("_status")
                self.appliances[eid] = {"name": name, "colour": machine_colour(name, attrs.get("kind"))}
        names = {light: str(st.attributes.get("friendly_name", "")) for a in self.e.light_areas.values()
                 for light in a.lights if (st := self.hass.states.get(light))}
        grouped = {m for members in self.e.disc.groups.values() for m in members}
        self.lamps = {}
        for area in self.e.light_areas.values():
            manual = self.manual.get(area.area_id)
            if manual in area.lights:
                self.lamps[area.area_id] = manual
            elif lamp := pick_lamp(area, names, grouped):
                self.lamps[area.area_id] = lamp

    def entities(self) -> list[str]:
        return [*([self.price] if self.price else []), *self.appliances]

    def sources(self) -> dict[str, Any]:
        return {"price_level": self.price, "appliances": sorted(self.appliances),
                "pending": [ev["name"] for ev in self.pending]}

    # ---------- the owner's choices ----------

    def acts(self, area_id: str) -> bool:
        """Signals change the lamp in control mode, and in shadow mode when the room's signals switch is on."""
        return area_id in self.enabled or self.e.is_control(area_id)

    async def async_set_enabled(self, area_id: str, on: bool) -> None:
        (self.enabled.add if on else self.enabled.discard)(area_id)
        if (t := self.tint.get(area_id)) and t["acted"] != self.acts(area_id):
            if t["acted"]:
                self._restore_tint(area_id, "signals switched off")
            self.tint.pop(area_id, None)
        await self.e.store.async_save(self.e._store_data())
        self.evaluate_price(area_id)
        self.e._notify()

    async def async_set_lamp(self, area_id: str, entity_id: str | None) -> None:
        area = self.e.area_or_raise(area_id)
        if entity_id:
            if entity_id not in area.lights:
                raise ServiceValidationError(f"{entity_id} is not a light in {area.name}")
            self.manual[area_id] = entity_id
        else:
            self.manual.pop(area_id, None)
        self.forget(area_id)
        self.refresh()
        await self.e.store.async_save(self.e._store_data())
        self.evaluate_price(area_id)
        self.e._notify()

    # ---------- rules ----------

    def present(self, area: Area) -> bool:
        """Any motion sensor of the room on, or on within the last 15 minutes."""
        since = dt_util.utcnow() - timedelta(minutes=PRESENCE_MIN)
        for m in self.e.motion_of(area):
            st = self.hass.states.get(m)
            if (st and st.state == STATE_ON) or ((seen := self.seen.get(m)) and seen >= since):
                return True
        return False

    @callback
    def motion(self, sensor: str, old: State | None, new: State | None) -> None:
        if (new and new.state == STATE_ON) or (old and old.state == STATE_ON):
            self.seen[sensor] = dt_util.utcnow()

    def _lamp_state(self, area_id: str) -> State | None:
        lamp = self.lamps.get(area_id)
        return self.hass.states.get(lamp) if lamp else None

    def _price_level(self) -> str | None:
        st = self.hass.states.get(self.price) if self.price else None
        return st.state if st and st.state in (CHEAP, MID, DEAR) else None

    def _price_block(self, area: Area) -> str | None:
        """Why the price may not show in this room right now (None: it may)."""
        if circadian.is_night(dt_util.now(), self.e.night_of(area)):
            return "night"
        if (mood := self.e.active_mood.get(area.area_id)) in ("film", "night"):
            return f"mood {mood}"
        if not self.present(area):
            return "nobody in the room"
        return None

    def _pulse_block(self, area: Area) -> str | None:
        if circadian.is_night(dt_util.now(), self.e.night_of(area)):
            return "night"
        if self.e.active_mood.get(area.area_id) == "film":
            return "mood film"
        if area.area_id in self.pulsing:
            return "already signalling"
        if not self.present(area):
            return "nobody in the room"
        return None

    # ---------- price tint ----------

    @callback
    def evaluate_price(self, area_id: str) -> None:
        area = self.e.light_areas.get(area_id)
        lamp = self.lamps.get(area_id)
        if not area or not lamp or area_id in self.pulsing:
            return
        level = self._price_level()
        tint = self.tint.get(area_id)
        if self.dismissed.get(area_id) not in (None, level):
            self.dismissed.pop(area_id)
        block = self._price_block(area)
        st = self.hass.states.get(lamp)
        lamp_on = bool(st and st.state == STATE_ON)
        # Never switch a lamp on just for the price.
        want = level in TINT and block is None and lamp_on and self.dismissed.get(area_id) != level
        if want and (not tint or tint["level"] != level):
            acted = self.acts(area_id)
            before = tint["before"] if tint else moods.snapshot({lamp: (st.state, dict(st.attributes))})[lamp]
            hs = TINT[level]
            colour = "blue" if level == CHEAP else "red"
            if acted:
                self.e._send("turn_on", {"entity_id": [lamp], "hs_color": hs}, [lamp], STATE_ON)
            self.tint[area_id] = {"level": level, "lamp": lamp, "before": before, "acted": acted}
            self._log(area, self.price or "price", [lamp], f"price {level}: {colour}", acted, signal="price",
                      level=level)
        elif not want and tint:
            if level == MID:
                why = "price mid"
            elif level not in TINT:
                why = "no price"
            else:
                why = block or "lamp off"
            if tint["acted"]:
                self._restore_tint(area_id, why)
            self.tint.pop(area_id, None)
            self._log(area, self.price or "price", [lamp], f"{why}: back to normal", tint["acted"],
                      signal="price", level=level)

    def _restore_tint(self, area_id: str, _why: str) -> None:
        """Back to the mood's colour for this lamp, else to how it looked before the tint."""
        tint = self.tint.get(area_id)
        area = self.e.light_areas.get(area_id)
        if not tint or not area:
            return
        lamp = tint["lamp"]
        st = self.hass.states.get(lamp)
        if not st or st.state != STATE_ON:
            return
        attrs = self.e._light_attrs(area)
        data: dict[str, Any] | None = None
        mood = self.e.active_mood.get(area_id)
        if mood in moods.BUILTIN:
            data = moods.builtin_payloads(moods.BUILTIN[mood], attrs).get(lamp)
        elif mood and (own := self.e.own_moods.get(area_id, {}).get(mood)):
            data = own.get(lamp) and moods.own_payloads({lamp: own[lamp]}, attrs).get(lamp)
        if data is None:
            self._restore(lamp, tint["before"])
        else:
            self.e._send("turn_on", {"entity_id": [lamp], **data}, [lamp], STATE_ON)

    def _restore(self, lamp: str, snap: dict[str, Any]) -> None:
        """Exactly back: off, or on with the saved brightness and colour (kelvin, hs or xy)."""
        if not snap.get("on"):
            self.e._send("turn_off", {"entity_id": [lamp]}, [lamp], STATE_OFF)
            return
        st = self.hass.states.get(lamp)
        attrs = dict(st.attributes) if st else {}
        data = moods.own_payloads({lamp: snap}, {lamp: attrs}).get(lamp) or {}
        data.pop("transition", None)
        self.e._send("turn_on", {"entity_id": [lamp], **data}, [lamp], STATE_ON)

    # ---------- finished machines ----------

    @callback
    def appliance_changed(self, eid: str, old: State | None, new: State | None) -> None:
        if not new or new.state not in DONE or not old or old.state in DONE or old.state in _BAD:
            return
        info = self.appliances.get(eid)
        if not info:
            return
        event = {"entity": eid, "name": info["name"], "colour": info["colour"],
                 "until": dt_util.utcnow() + timedelta(hours=WAIT_H)}
        if not self._deliver(event):
            self.pending.append(event)
            self.e._notify()

    def _deliver(self, event: dict[str, Any], only: str | None = None) -> bool:
        """Show a finished machine in every room with someone in it. False: nobody anywhere (yet)."""
        rooms = [a for a_id in sorted(self.lamps) if (a := self.e.light_areas.get(a_id))
                 and (only is None or a_id == only) and self._pulse_block(a) is None]
        for area in rooms:
            lamp = self.lamps[area.area_id]
            colour = "purple" if event["colour"] == PURPLE else "green"
            acted = self.acts(area.area_id)
            if acted:
                self._pulse(area.area_id, lamp, event["colour"])
            self._log(area, event["entity"], [lamp], f"{event['name']} finished: {colour} pulses {PULSES}×", acted,
                      signal="finished", machine=event["name"])
        return bool(rooms)

    def _pulse(self, area_id: str, lamp: str, hs: tuple[float, float]) -> None:
        st = self.hass.states.get(lamp)
        if not st or st.state in _BAD:
            return
        snap = moods.snapshot({lamp: (st.state, dict(st.attributes))})[lamp]
        unsubs: list[Callable[[], None]] = []

        def step(i: int) -> None:
            pct = PULSE_HI if i % 2 == 0 else PULSE_LO
            self.e._send("turn_on", {"entity_id": [lamp], "hs_color": hs, "brightness_pct": pct}, [lamp], STATE_ON)

        @callback
        def done(_now: datetime) -> None:
            self.pulsing.pop(area_id, None)
            self._restore(lamp, snap)
            self.evaluate_price(area_id)

        step(0)
        for i in range(1, PULSES * 2):
            unsubs.append(async_call_later(self.hass, i * PULSE_STEP_S, callback(lambda _now, i=i: step(i))))
        unsubs.append(async_call_later(self.hass, PULSES * 2 * PULSE_STEP_S, done))
        self.pulsing[area_id] = unsubs

    # ---------- hooks from the engine ----------

    @callback
    def presence(self, area_id: str) -> None:
        """Motion in a room: show a waiting machine there, and maybe the price."""
        self._deliver_pending(area_id)
        self.evaluate_price(area_id)

    def _deliver_pending(self, only: str | None = None) -> None:
        now = dt_util.utcnow()
        before = len(self.pending)
        self.pending = [ev for ev in self.pending if ev["until"] > now and not self._deliver(ev, only)]
        if len(self.pending) != before:
            self.e._notify()

    @callback
    def tick(self) -> None:
        self._deliver_pending()
        for area_id in list(self.lamps):
            self.evaluate_price(area_id)

    @callback
    def price_changed(self) -> None:
        for area_id in list(self.lamps):
            self.evaluate_price(area_id)

    @callback
    def lamp_changed(self, light: str, old: State | None, new: State | None, own: bool) -> None:
        """Someone else changed a signal lamp: their change wins; a lamp switched on may show the price."""
        area_id = next((a for a, lamp in self.lamps.items() if lamp == light), None)
        if area_id is None or not new or area_id in self.pulsing:
            return
        if new.state != STATE_ON:  # off, also by Glow Pilot itself: nothing left to restore
            self.tint.pop(area_id, None)
            self.dismissed.pop(area_id, None)
            return
        if own:
            return
        if (tint := self.tint.get(area_id)) and tint["acted"] and old and old.state == STATE_ON:
            self.tint.pop(area_id)
            self.dismissed[area_id] = tint["level"]
            return
        if not old or old.state != STATE_ON:
            self.evaluate_price(area_id)

    def forget(self, area_id: str) -> None:
        """A person set the room (mood, card): drop the tint and stop a pulse without restoring."""
        self.tint.pop(area_id, None)
        for unsub in self.pulsing.pop(area_id, []):
            unsub()

    def stop(self) -> None:
        for area_id in list(self.pulsing):
            self.forget(area_id)

    def _log(self, area: Area, trigger: str, targets: list[str], reason: str, acted: bool, **extra: Any) -> None:
        if not acted:
            reason = f"would signal: {reason}"
        self.e._decide(area, trigger, "signal", targets, reason, signals_act=acted, **extra)
