"""Signal lights: one colour lamp per room shows the electricity price and when a machine is done.

Sources are found by themselves: the Energy Pilot price level (cheap/mid/dear) and appliance status sensors
(Appliance Watch and alike) that go to "finished". Without them: the machines the owner's automations tell done by
their power ("below 4 W for 5 minutes"), and any price sensor with the day's prices (Nord Pool, Strømligning,
Energi Data Service, Tibber, ENTSO-e …), its level now read against today's prices in thirds. Signals only show while someone is in the room, never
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

PRICE_INTEGRATIONS = {"nordpool", "energidataservice", "stromligning", "tibber", "entsoe", "octopus_energy",
                      "easee", "elprisen", "elering"}
_PRICE_WORDS = ("pris", "price", "nordpool", "spot", "tibber", "energi_data", "stromligning", "entsoe", "tariff")
_PRICE_LISTS = ("raw_today", "today", "prices", "prices_today", "today_prices", "data")


def today_prices(attrs: dict[str, Any]) -> list[float]:
    """The day's prices from a price sensor's attributes, whatever the integration calls them."""
    for key in _PRICE_LISTS:
        v = attrs.get(key)
        if not isinstance(v, list) or len(v) < 12:
            continue
        out = []
        for x in v:
            if isinstance(x, (int, float)):
                out.append(float(x))
            elif isinstance(x, dict):
                y = next((x[k] for k in ("value", "price", "total", "price_per_kwh") if isinstance(x.get(k), (int, float))), None)
                if y is not None:
                    out.append(float(y))
        if len(out) >= 12:
            return out
    return []


def level_of(now: float, day: list[float]) -> str | None:
    """cheap / mid / dear: where the price now lies among today's (thirds)."""
    if not day:
        return None
    ranked = sorted(day)
    lo, hi = ranked[len(ranked) // 3], ranked[(2 * len(ranked)) // 3]
    return CHEAP if now <= lo else DEAR if now >= hi else MID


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
        self.price_kind = "level"  # "level": a sensor that says cheap/mid/dear; "prices": its level worked out here
        self.appliances: dict[str, dict[str, Any]] = {}  # status sensor -> {"name", "colour"}
        # power sensor -> {"name", "colour", "below", "for_min", "above"}: machines told done by their power
        self.power_machines: dict[str, dict[str, Any]] = {}
        self._power: dict[str, dict[str, Any]] = {}  # power sensor -> {"running": bool, "timer"}
        # The owner's own signal lamp, learned from their automation (learn._lamp_signal): it replaces the pulses
        self.steady: dict[str, Any] = {}
        self.steady_area: str | None = None
        self._steady_run: dict[str, dict[str, Any]] = {}  # machine word -> {"running", "timer"}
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
        self.price, self.appliances, self.price_kind = None, {}, "level"
        price_any: list[tuple[int, str]] = []
        for entry in reg.entities.values():
            if entry.disabled_by or entry.domain != "sensor":
                continue
            eid = entry.entity_id
            if entry.platform in PRICE_PLATFORMS and (
                    eid.endswith(PRICE_SUFFIXES) or str(entry.unique_id).endswith("price_level")):
                self.price = self.price or eid
                continue
            state = self.hass.states.get(eid)
            if state and (entry.platform in PRICE_INTEGRATIONS or any(w in eid for w in _PRICE_WORDS)) \
                    and (n := len(today_prices(dict(state.attributes)))):
                price_any.append((-(n + (100 if entry.platform in PRICE_INTEGRATIONS else 0)), eid))
            options = (state.attributes.get("options") if state else None) or (entry.capabilities or {}).get("options")
            done_option = isinstance(options, list) and bool(DONE & set(options))
            if (entry.platform in APPLIANCE_PLATFORMS and eid.endswith("_status")) or (
                    eid.endswith("_status") and done_option and entry.platform in APPLIANCE_PLATFORMS | {"template"}):
                attrs = state.attributes if state else {}
                name = attrs.get("name") or entry.name or str(attrs.get("friendly_name") or "").removesuffix(
                    " Status") or eid.split(".", 1)[1].removesuffix("_status")
                self.appliances[eid] = {"name": name, "colour": machine_colour(name, attrs.get("kind"))}
        # The owner's own price status (sensor.vaskestatus: Billig / Dyr) is never Glow Pilot's price:
        # what their automation did with it is copied on their own lamp only (steady, below), nowhere else.
        if price_any:
            price_any = [x for x in price_any if x[1] != (getattr(self.e.extra, "price_map", None) or {}).get("entity")]
        if not self.price and price_any:
            self.price, self.price_kind = min(price_any)[1], "prices"  # no Energy Pilot: any price sensor
        # No Appliance Watch: the machines the owner's automations tell done by their power
        self.power_machines = {}
        if not self.appliances:
            for eid, m in (self.e.extra.machines or {}).items():
                st = self.hass.states.get(eid)
                name = str((st.attributes.get("friendly_name") if st else None) or eid.split(".", 1)[1])
                for suffix in (" Power", " power", " effekt", " Effekt"):
                    name = name.removesuffix(suffix)
                self.power_machines[eid] = {**m, "name": name, "colour": machine_colour(eid + " " + name)}
        ls = getattr(self.e.extra, "lamp_signal", None) or {}
        self.steady_area = next((a.area_id for a in self.e.light_areas.values() if ls.get("lamp") in a.lights), None)
        self.steady = ls if self.steady_area else {}
        if self.steady:
            self.power_machines = {}  # the owner's lamp tells the machines: no pulses beside it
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
        if self.steady_area:
            self.lamps.pop(self.steady_area, None)  # its price colours too are the owner's own (below)

    def steady_entities(self) -> set[str]:
        st = self.steady
        if not st:
            return set()
        out = {m["power"] for m in st["machines"].values()} | {m["door"] for m in st["machines"].values() if m.get("door")}
        if st.get("price"):
            out.add(st["price"]["entity"])
        return out

    def entities(self) -> list[str]:
        return [*([self.price] if self.price else []), *self.appliances, *self.power_machines, *self.steady_entities()]

    def sources(self) -> dict[str, Any]:
        return {"price_level": self.price, "price_kind": self.price_kind, "appliances": sorted(self.appliances),
                "power_machines": sorted(self.power_machines), "pending": [ev["name"] for ev in self.pending]}

    # ---------- the owner's own signal lamp (copied exactly: steady colours, the door, the price) ----------

    def _people_home(self) -> bool:
        people = self.steady.get("people") or []
        return not people or any((st := self.hass.states.get(p)) and st.state == "home" for p in people)

    def _steady_set(self, why: str, hs: list[float] | None, pct: int | None, trigger: str) -> None:
        area = self.e.light_areas.get(self.steady_area or "")
        lamp = self.steady["lamp"]
        if not area:
            return
        acted = self.acts_owner(area.area_id)
        if hs is None:
            self._log(area, trigger, [lamp], f"{why}: off", acted, signal="steady")
            if acted:
                self.e._send("turn_off", {"entity_id": [lamp]}, [lamp], STATE_OFF)
            return
        self._log(area, trigger, [lamp], f"{why}: colour {round(hs[0])}°, {pct} %", acted, signal="steady")
        if acted:
            data: dict[str, Any] = {"entity_id": [lamp], "hs_color": hs}
            if pct:
                data["brightness_pct"] = int(pct)
            self.e._send("turn_on", data, [lamp], STATE_ON)

    def _price_ok(self, p: dict[str, Any]) -> bool:
        """The price branch's own conditions: the machines idle, someone in the room, TV on or the sun down."""
        # (the automation's own "running" flags are its plumbing - paused with it: Glow Pilot tracks running itself)
        if any(r.get("running") for r in self._steady_run.values()):
            return False
        for sensor, below in (p.get("power_below") or {}).items():
            try:
                if float(self.hass.states.get(sensor).state) >= below:  # type: ignore[union-attr]
                    return False
            except (AttributeError, ValueError):
                pass
        td = p.get("tv_or_dark") or {}
        if td.get("tv") or td.get("dark"):
            tv = any((st := self.hass.states.get(x)) and st.state in ("on", "playing") for x in td.get("tv", []))
            sun = self.hass.states.get("sun.sun")
            if not (tv or (td.get("dark") and sun is not None and sun.state == "below_horizon")):
                return False
        return all((st := self.hass.states.get(x)) and st.state == STATE_ON for x in p.get("presence", []))

    @callback
    def steady_changed(self, eid: str, old: State | None, new: State | None) -> None:
        st = self.steady
        if not st or not new or new.state in _BAD or not self._people_home():
            return
        p = st.get("price")
        if p and eid == p["entity"]:
            # only a real change: a state restored at start-up (none / unavailable before) shows nothing by itself
            if not old or old.state in _BAD or old.state == new.state:
                return
            if not self._price_ok(p):
                return
            lv = (p.get("levels") or {}).get(new.state)
            if lv:
                self._steady_set(f"price {new.state}", lv.get("hs"), lv.get("pct"), eid)
            elif p.get("default_off"):
                self._steady_set(f"price {new.state}", None, None, eid)
            return
        for word, m in st["machines"].items():
            run = self._steady_run.setdefault(word, {"running": False, "timer": None})
            if eid == m.get("door") and old and old.state == STATE_ON and new.state == STATE_OFF:
                if run["timer"]:
                    run["timer"]()
                run.update(running=False, timer=None)
                self._steady_set(f"{word} opened", None, None, eid)  # emptied: the lamp off
            elif eid == m["power"]:
                try:
                    w = float(new.state)
                except ValueError:
                    return
                if w > m.get("above", m["below"] * 2 + 5):
                    if run["timer"]:
                        run["timer"]()
                        run["timer"] = None
                    if not run["running"]:
                        run["running"] = True
                        if m.get("start_hs"):
                            self._steady_set(f"{word} started", m["start_hs"], m.get("start_pct"), eid)
                elif w < m["below"] and run["running"] and not run["timer"]:
                    run["timer"] = async_call_later(self.hass, float(m.get("for_min") or 3) * 60,
                                                    callback(lambda _now, wd=word, mm=m: self._steady_done(wd, mm)))
                elif w >= m["below"] and run["timer"]:
                    run["timer"]()
                    run["timer"] = None

    @callback
    def _steady_done(self, word: str, m: dict[str, Any]) -> None:
        run = self._steady_run.get(word) or {}
        run["timer"] = None
        if not run.get("running") or not self._people_home():
            return
        # it ran: the colour stays until the door opens (steady_changed)
        self._steady_set(f"{word} finished", m["done_hs"], m.get("done_pct"), m["power"])

    # ---------- the entry signal (the laundry: a colour for a few seconds when a machine is ready) ----------

    def _machine_ready(self, sig: dict[str, Any]) -> bool | None:
        """A machine ready as the owner's automation tells it (power below its level, its flag off); None: none
        of its sensors here - then a machine Appliance Watch says is finished."""
        seen = False
        for r in sig.get("ready", []):
            st = self.hass.states.get(r["power"])
            if st is None or st.state in _BAD:
                continue
            seen = True
            try:
                low = float(st.state) < float(r["below"])
            except ValueError:
                continue
            word = next((w for w, m in (self.steady.get("machines") or {}).items() if m.get("power") == r["power"]), None)
            if word is not None:
                # the flag is the signal automation's own plumbing: Glow Pilot's own "running" stands for it
                idle = not (self._steady_run.get(word) or {}).get("running")
            else:
                flag = self.hass.states.get(r["flag"]) if r.get("flag") else None
                idle = flag is None or flag.state == STATE_OFF
            if low and idle:
                return True
        if seen:
            return False
        if self.appliances:
            return any((st := self.hass.states.get(e)) and st.state in DONE for e in self.appliances)
        return None

    def _entry_colour(self, sig: dict[str, Any]) -> list[float]:
        st = self.hass.states.get(sig["status"]) if sig.get("status") else None
        if st is not None and st.state in (sig.get("states") or {}):
            return list(sig["states"][st.state])
        if st is None:  # the status sensor isn't here: any price level (Energy Pilot or a price sensor)
            level = self._price_level()
            if level == CHEAP:
                return [120.0, 100.0]
            if level == DEAR:
                return [0.0, 100.0]
        return list(sig.get("default") or [60.0, 100.0])

    @callback
    def entry(self, area: Area, sig: dict[str, Any], normal: dict[str, dict[str, Any]], control: bool) -> None:
        """Someone came in and a machine is ready: the price colour for a few seconds, then the normal light."""
        if not self._machine_ready(sig):
            return
        lights = [x for x in sig.get("lights", []) if x in area.lights]
        if not lights:
            return
        hs = self._entry_colour(sig)
        secs = float(sig.get("seconds") or 5)
        self._log(area, "entry", lights, f"machine ready: colour {round(hs[0])}° for {secs:g} s, then the normal light",
                  control, signal="entry")
        if not control:
            return
        self.e._send("turn_on", {"entity_id": lights, "hs_color": hs, "brightness_pct": int(sig.get("pct") or 100)},
                     lights, STATE_ON)

        @callback
        def back(_now: datetime) -> None:
            for x in lights:
                st = self.hass.states.get(x)
                if st and st.state == STATE_ON and not self.e._held(self.e.lights[x]):
                    self.e._send("turn_on", {"entity_id": [x], **(normal.get(x) or {})}, [x], STATE_ON)

        async_call_later(self.hass, secs, back)

    @callback
    def power_changed(self, eid: str, new: State | None) -> None:
        """A machine told done by its power: running above its start level, done after `for_min` below its
        done level - as the owner's automation saw it."""
        m = self.power_machines.get(eid)
        if not m or not new or new.state in _BAD:
            return
        try:
            w = float(new.state)
        except ValueError:
            return
        st = self._power.setdefault(eid, {"running": False, "timer": None})
        start = m.get("above", m["below"] * 2 + 5)
        if w >= start:
            st["running"] = True
            if st["timer"]:
                st["timer"]()
                st["timer"] = None
            return
        if w < m["below"] and st["running"] and not st["timer"]:
            st["timer"] = async_call_later(self.hass, float(m.get("for_min") or 3) * 60,
                                           callback(lambda _now, e=eid: self._power_done(e)))
        elif w >= m["below"] and st["timer"]:
            st["timer"]()
            st["timer"] = None

    @callback
    def _power_done(self, eid: str) -> None:
        st = self._power.get(eid)
        m = self.power_machines.get(eid)
        if not st or not m:
            return
        st["running"], st["timer"] = False, None
        event = {"entity": eid, "name": m["name"], "colour": m["colour"],
                 "until": dt_util.utcnow() + timedelta(hours=WAIT_H)}
        if not self._deliver(event):
            self.pending.append(event)
            self.e._notify()

    # ---------- the owner's choices ----------

    def has_switch(self, area_id: str) -> bool:
        """The room has a signals switch: a signal lamp of Glow Pilot's, or the owner's own signal lamp (copied
        exactly; the switch lets it act in shadow mode too)."""
        return area_id in self.lamps or (bool(self.steady) and area_id == self.steady_area)

    def acts(self, area_id: str) -> bool:
        """Glow Pilot's own signals (price colour, machine pulses) only where the room's signals switch is on:
        control mode alone does not bring them, since the owner's house never had them there."""
        return area_id in self.enabled

    def acts_owner(self, area_id: str) -> bool:
        """The owner's own signal lamp, copied from their automation: in control mode, or with the switch on."""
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
        if not st:
            return None
        if self.price_kind == "map":
            return ((getattr(self.e.extra, "price_map", None) or {}).get("states") or {}).get(st.state, MID)
        if self.price_kind == "prices":
            try:
                return level_of(float(st.state), today_prices(dict(st.attributes)))
            except ValueError:
                return None
        return st.state if st.state in (CHEAP, MID, DEAR) else None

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
            look = self.e.mood_looks.get(area_id, {}).get(mood, {})
            if mood == moods.AUTO:
                data = circadian.payload(self.e.auto_target(area), attrs.get(lamp, {}))
            elif look.get(lamp):
                data = moods.own_payloads({lamp: look[lamp]}, attrs).get(lamp)
            else:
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
        if self.steady:
            return  # the owner's own signal lamp tells the machines (steady_changed)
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
        for st in [*self._power.values(), *self._steady_run.values()]:
            if st.get("timer"):
                st["timer"]()
        self._power.clear()
        self._steady_run.clear()

    def _log(self, area: Area, trigger: str, targets: list[str], reason: str, acted: bool, **extra: Any) -> None:
        if not acted:
            reason = f"would signal: {reason}"
        self.e._decide(area, trigger, "signal", targets, reason, signals_act=acted, **extra)
