"""The event-driven engine: motion in, lights out, one decision at a time per area."""

from __future__ import annotations

import asyncio
import logging
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED, STATE_OFF, STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import Context, Event, EventStateChangedData, HomeAssistant, State, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import area_registry as ar, device_registry as dr, entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import (
    async_call_later,
    async_track_state_change_event,
    async_track_time_change,
    async_track_time_interval,
)
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import assist, circadian, importer, learn, moods
from .buttons import Buttons
from .routines import Routines
from .rooms import normalise, room_type
from .signals import Signals
from .const import (
    BATHROOM,
    BEDROOM,
    HALLWAY,
    KITCHEN,
    OTHER,
    COMPARE_HISTORY,
    COMPARE_SECONDS,
    DAYLIGHT_OFF_MIN,
    DRIFT_MIN,
    DRIFT_STEP_K,
    HUMIDITY_HOLD_PCT,
    HUMIDITY_RECHECK_MIN,
    KIDS,
    LAMP_LUX_DELAY_S,
    LAMP_LUX_MIN_SAMPLES,
    LIVING,
    LUX_ON_BELOW,
    LUX_SAMPLE_MAX_AGE_MIN,
    MANUAL_HOLD_MIN,
    MOTION_MODES,
    OFF_AGREE_MIN,
    OWN_ECHO_SECONDS,
    SIGNAL_NEW_AREAS,
    SIGNAL_UPDATE,
    STORE_KEY,
    STORE_VERSION,
    TIMEOUT_MIN,
    TV_OFF_MIN,
    WARN_PCT,
    WARN_SECONDS,
)
from .discovery import Area, Discovery, discover

_LOGGER = logging.getLogger(__name__)
AUTO_STEP_PCT = 8  # the Automatic mood moves brightness at most this much per drift round (gently)
AUTO_LUX_SHARE = 0.35  # how much a new reading counts for Automatic each round (the rest: what it went by)
LATE_ECHO_SECONDS = 20  # a bulb still on its way to our level may report this long (and the transition) after the command
AWAY_SHOWN_DAYS = 7  # a lamp that doesn't answer is shown as not connected this long, then hidden until it is back
ROOM_TYPES = (HALLWAY, BATHROOM, LIVING, KITCHEN, BEDROOM, KIDS, OTHER)
# Per-room values the owner can set in the panel (glow_pilot.set_room_values): own > learned > default.
VALUE_KEYS = ("timeout_min", "max_pct", "day_pct", "night_pct", "lux_below", "min_pct", "warn",
              "humidity_hold_above", "auto_on_lights", "light_timeouts", "smart",
              # what motion does here (on_off, off_only, nothing); the TV room: off this long after the TV and
              # kept on while it is on; hours motion switches nothing on ([[start, end]], [] = none)
              "motion_mode", "tv_off_min", "tv_hold", "no_on")
TV_IS_ON = ("on", "playing", "buffering")  # a TV in these states is being watched (paused: somebody may have left)
# Glow Pilot's own ways, each switched on per room (a one-tap suggestion where the owner's automation ran it):
# follow the day (brightness and colour with the sun), use daylight (lamps give only what daylight lacks) and the
# night light (warm and low at night). A room with an automation of the owner's starts without them: as before.
SMART = ("follow_day", "daylight", "night_light")
_BAD = (STATE_UNAVAILABLE, STATE_UNKNOWN)


# A lamp running an effect (Twinkly's "Molten Rainbow", a WLED preset): moods and the light of the day leave its
# colour alone - a colour would stop the effect - and only set how bright it is.
# Zigbee bulbs list their identify blinks as effects (Zigbee2MQTT, ZHA): no light show - never offered or kept
NO_EFFECT = {"", "none", "off", "solid", "static", "no effect", "stop",
             "blink", "breathe", "okay", "channel_change", "finish_effect", "stop_effect"}
COLOUR_KEYS = {"rgb_color", "rgbw_color", "rgbww_color", "hs_color", "xy_color", "color_name", "color_temp_kelvin",
               "kelvin", "color_temp", "white", "effect"}


def effect_on(attrs: Any) -> bool:
    e = (attrs or {}).get("effect")
    return e is not None and str(e).strip().lower() not in NO_EFFECT and bool((attrs or {}).get("effect_list"))


def _hours_pair(w: Any) -> list[float]:
    """[start, end] in hours from [20, 6.5] or ["20:00", "06:30"] (a window crossing midnight is fine)."""
    if not isinstance(w, (list, tuple)) or len(w) != 2:
        raise ServiceValidationError("A time window is [start, end]")
    out = []
    for x in w:
        if isinstance(x, str) and ":" in x:
            h, _, m = x.partition(":")
            try:
                x = int(h) + int(m[:2]) / 60
            except ValueError as err:
                raise ServiceValidationError(f"Not a time: {x!r}") from err
        try:
            x = float(x)
        except (TypeError, ValueError) as err:
            raise ServiceValidationError(f"Not a time: {x!r}") from err
        if not 0 <= x <= 24:
            raise ServiceValidationError(f"Not a time: {x!r}")
        out.append(round(x % 24, 4))
    if out[0] == out[1]:
        raise ServiceValidationError("The window starts and ends at the same time")
    return out


@dataclass
class LightRT:
    """Runtime facts about one light."""

    ours: bool = False  # we turned it on (control mode)
    shadow_ours: bool = False  # we would have turned it on (shadow mode)
    hold_until: datetime | None = None  # manual change: hands off until then
    blocked: bool = False  # manually switched off: no auto-on until the room has been empty
    by_hand: bool = False  # switched on or changed by hand: still goes off once the room is empty
    sent_at: float = 0.0
    sent_state: str = ""
    sent_data: dict[str, Any] = field(default_factory=dict)  # what the last command asked for (late reports)


class Engine:
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.store: Store[dict[str, Any]] = Store(hass, STORE_VERSION, STORE_KEY)
        self.disc = Discovery({}, [], {})
        self.imported = importer.ImportResult()
        self.bp_paths: dict[str, str] = {}  # alias -> blueprint path of the automations made from a blueprint
        self.control: set[str] = set()  # area ids in control mode; everything else is shadow
        self.lights: dict[str, LightRT] = {}
        self.decisions: dict[str, dict[str, Any]] = {}
        # area -> the last decision on motion (a signal shown on entry doesn't replace it): what is compared
        self._motion_decision: dict[str, dict[str, Any]] = {}
        self.counts: dict[str, int] = {}
        self._dark: dict[str, bool] = {}
        self._timers: dict[str, Callable[[], None]] = {}
        self._empty_since: dict[str, datetime] = {}  # area -> when the off countdown started
        self._ctx: deque[str] = deque(maxlen=200)
        self._motion_areas: dict[str, set[str]] = {}
        self._light_area: dict[str, str] = {}
        self._lux_areas: dict[str, set[str]] = {}  # lux sensor -> areas
        self.lux_sample: dict[str, tuple[float, datetime]] = {}  # area -> last lux with all its lights off
        self.lamp_lux: dict[str, dict[str, float]] = {}  # area -> {"lux": lux the lit lights add at 100 %, "samples"}
        self.light_tests: dict[str, dict[str, Any]] = {}  # area -> the light test: {"time", "points": {pct: lux}}
        # area -> {"dark": the sensor's reading with lights off after dark, "points": {pct: lux the lamps add}}:
        # filled by the light test and by every reading the sensor gives while the lamps burn after dark
        self.lamp_points: dict[str, dict[str, Any]] = {}
        self.testing: dict[str, dict[str, Any]] = {}  # area -> the light test running now: {"pct", "step", "of"}
        self.test_errors: dict[str, str] = {}  # area -> why the last light test stopped (too_bright, changed, …)
        self._lamp_pending: dict[str, float] = {}  # area -> lux just before its lights came on
        self._lamp_timers: dict[str, Callable[[], None]] = {}
        self._day_timers: dict[str, Callable[[], None]] = {}  # area -> daylight-off check
        self._warn: dict[str, dict[str, int | None]] = {}  # area -> light -> brightness before the warning dim
        self._warn_timers: dict[str, Callable[[], None]] = {}
        self._cmp_timers: dict[str, Callable[[], None]] = {}  # area -> shadow comparison read
        # Only-off rooms in shadow: the turn-off being compared (Glow Pilot's and/or the owner's, waiting for the
        # other), its timer, and the rooms whose turn-off was compared since the last motion
        self._off_cmp: dict[str, dict[str, Any]] = {}
        self._off_timers: dict[str, Callable[[], None]] = {}
        self._off_done: set[str] = set()
        self.comparisons: dict[str, deque[dict[str, Any]]] = {}  # area -> last shadow comparisons
        self._unsub_states: Callable[[], None] | None = None
        self._stopped = False
        self._unsubs: list[Callable[[], None]] = []
        self._refresh_later: Callable[[], None] | None = None
        self.known_areas: set[str] = set()
        self.own_moods: dict[str, dict[str, dict[str, dict[str, Any]]]] = {}  # area -> name -> light -> snapshot
        self.active_mood: dict[str, str] = {}  # area -> mood key (built-in) or own name: the room is in a mood hold
        self.lamp_mood: dict[str, str] = {}  # light -> the mood set on that lamp alone (the card: a lamp picked first)
        self.mood_looks: dict[str, dict[str, dict[str, dict[str, Any]]]] = {}  # area -> built-in mood -> light -> snapshot
        self.away_since: dict[str, str] = {}  # light -> since when it hasn't answered
        # area -> the lamps lit -> {brightness: lux they add}: a lamp beside the sensor counts more than one far away
        self.lamp_sets: dict[str, dict[str, dict[str, float]]] = {}
        self._auto_lux: dict[str, float] = {}  # area -> the daylight Automatic goes by, evened out
        self.signals = Signals(self)
        self.extra = learn.Learned()  # buttons, TV, good-night and smoke learned from the owner's automations
        self.buttons = Buttons(self)
        self.routines = Routines(self)
        from .takeover import TakeOver

        self.takeover = TakeOver(self)
        self.room_types: dict[str, str] = {}  # area -> room type set with glow_pilot.set_room_type (stored)
        self.room_source: dict[str, str] = {}  # area -> where its room type came from
        # area (or "*": whole house) -> [start, end] or [start, end, weekend start, weekend end] hours (stored)
        self.nights: dict[str, list[float]] = {}
        self.night_colour: str = circadian.DEFAULT_NIGHT_COLOUR  # the night light's colour (amber, red, warm)
        self.room_values: dict[str, dict[str, Any]] = {}  # area -> own values set by the owner (stored)
        self.plug_ignored: set[str] = set()  # lamp-like switches the owner said no to (stored)

    # ---------- lifecycle ----------

    async def async_start(self) -> None:
        data = await self.store.async_load() or {}
        self.control = set(data.get("control", []))
        for eid in data.get("ours", []):
            self.lights.setdefault(eid, LightRT()).ours = True
        self.lamp_lux = {a: dict(v) for a, v in (data.get("lamp_lux") or {}).items() if isinstance(v, dict)}
        self.light_tests = {a: dict(v) for a, v in (data.get("light_tests") or {}).items() if isinstance(v, dict)}
        self.lamp_points = {a: dict(v) for a, v in (data.get("lamp_points") or {}).items() if isinstance(v, dict)}
        self.lamp_sets = {a: {k: dict(x) for k, x in v.items() if isinstance(x, dict)}
                          for a, v in (data.get("lamp_sets") or {}).items() if isinstance(v, dict)}
        self.own_moods = {a: dict(v) for a, v in (data.get("own_moods") or {}).items() if isinstance(v, dict)}
        # the owner's own choice per room and built-in mood (shown or not); the rest follows the room (moods.fits)
        self.mood_shown = {a: {k: bool(x) for k, x in v.items() if k in moods.BUILTIN}
                           for a, v in (data.get("mood_shown") or {}).items() if isinstance(v, dict)}
        self.signals.load(data)
        self.buttons.load(data)
        self.routines.load(data)
        self.takeover.load(data)
        self.plug_ignored = set(data.get("plug_ignored") or [])
        # the owner's own version of a built-in mood per room ("save as it is now" on Cosy): mood -> light -> snapshot
        self.mood_looks = {a: {k: x for k, x in v.items() if k in moods.BUILTIN and isinstance(x, dict)}
                           for a, v in (data.get("mood_looks") or {}).items() if isinstance(v, dict)}
        self.lamp_mood = {str(x): str(m) for x, m in (data.get("lamp_mood") or {}).items()}
        self.away_since = {str(x): str(t) for x, t in (data.get("away_since") or {}).items()}
        self.room_types = {a: t for a, t in (data.get("room_types") or {}).items() if t in ROOM_TYPES}
        if data.get("night_colour") in circadian.NIGHT_COLOURS:
            self.night_colour = data["night_colour"]
        self.nights = {a: [float(x) for x in v] for a, v in (data.get("nights") or {}).items()
                       if isinstance(v, list) and len(v) in (2, 4)}
        self.room_values = {a: {k: x for k, x in v.items() if k in VALUE_KEYS}
                            for a, v in (data.get("room_values") or {}).items() if isinstance(v, dict)}
        if not data.get("smart_v1") and data:
            # Rooms already run by Glow Pilot before it copied the owner's automations keep exactly what they had:
            # its own ways, and no cap from the old automation (Oscar' room was too dark at their 30 %).
            for area_id in self.control:
                own = self.room_values.setdefault(area_id, {})
                own.setdefault("smart", list(SMART))
                own.setdefault("max_pct", 100)
        # The mood a room was in survives a restart.
        self.active_mood = {a: m for a, m in (data.get("active_mood") or {}).items() if isinstance(m, str)}
        # Shadow comparisons survive a restart, so the panel's agreement builds up over days.
        self.comparisons = {a: deque((c for c in v if isinstance(c, dict)), maxlen=COMPARE_HISTORY)
                            for a, v in (data.get("comparisons") or {}).items() if isinstance(v, list)}
        await self.async_refresh()
        self.active_mood = {a: m for a, m in self.active_mood.items() if a in self.light_areas
                            and (m in moods.BUILTIN or m in self.own_moods.get(a, {}))}
        self._unsubs.append(async_track_time_interval(self.hass, self._drift, timedelta(minutes=DRIFT_MIN)))
        self._unsubs.append(async_track_time_interval(
            self.hass, callback(lambda _now: self.signals.tick()), timedelta(minutes=1)))
        self._unsubs.append(async_track_time_change(self.hass, self.routines.tick, second=0))
        bus = self.hass.bus
        self._unsubs.append(bus.async_listen("zha_event", self.buttons.zha_event))
        self._unsubs.append(bus.async_listen("hue_event", self.buttons.hue_event))
        self._unsubs.append(bus.async_listen("deconz_event", self.buttons.deconz_event))
        self._unsubs.append(bus.async_listen("zwave_js_value_notification", self.buttons.zwave_event))
        self._unsubs.append(bus.async_listen("shelly.click", self.buttons.shelly_click))
        for event in (ar.EVENT_AREA_REGISTRY_UPDATED, er.EVENT_ENTITY_REGISTRY_UPDATED,
                      dr.EVENT_DEVICE_REGISTRY_UPDATED, "automation_reloaded"):
            self._unsubs.append(bus.async_listen(event, self._schedule_refresh))
        if not self.hass.is_running:
            self._unsubs.append(bus.async_listen_once(EVENT_HOMEASSISTANT_STARTED, self._schedule_refresh))
        if unregister := assist.async_register(self.hass, self):
            self._unsubs.append(unregister)

    @callback
    def async_stop(self) -> None:
        self.hass.async_create_task(self.store.async_save(self._store_data()))
        timers = (self._timers, self._lamp_timers, self._day_timers, self._warn_timers, self._cmp_timers,
                  self._off_timers)
        for unsub in [*self._unsubs, *(u for t in timers for u in t.values())]:
            unsub()
        self._unsubs.clear()
        self.signals.stop()
        self.buttons.stop()
        self.routines.stop()
        for t in timers:
            t.clear()
        if self._unsub_states:
            self._unsub_states()
            self._unsub_states = None
        if self._refresh_later:
            self._refresh_later()
            self._refresh_later = None
        self._stopped = True

    @callback
    def _schedule_refresh(self, _event: Event | None = None) -> None:
        if self._refresh_later:
            self._refresh_later()
        self._refresh_later = async_call_later(self.hass, 2, self._refresh_now)

    @callback
    def _refresh_now(self, _now: datetime) -> None:
        self._refresh_later = None
        self.hass.async_create_task(self.async_refresh())

    async def async_refresh(self) -> None:
        """Rediscover areas, re-read automations and re-subscribe."""
        self.disc = discover(self.hass)
        configs = importer.loaded_automations(self.hass)
        source = "automation integration"
        if configs is None:
            configs = await self.hass.async_add_executor_job(importer.load_yaml_automations, self.hass.config.config_dir)
            source = "yaml"
        if self._stopped:
            return  # unloaded while the files were read: don't listen again
        motion_ids = {m for a in self.disc.areas.values() for m in a.motion}
        lux_ids = {x for a in self.disc.areas.values() for x in a.lux}
        humidity_ids = {x for a in self.disc.areas.values() for x in a.humidity}
        self.imported = importer.analyse(
            configs,
            self.disc.area_of.get,
            lambda a: self.disc.areas[a].name if a in self.disc.areas else a,
            lambda e: e in motion_ids or importer.name_is_motion(e),
            lambda e: e in lux_ids or importer.name_is_lux(e),
            lambda e: e in humidity_ids or importer.name_is_humidity(e),
        )
        self.imported.source = source
        self._switch_lamps()
        self.bp_paths = importer.blueprint_paths(self.hass) if source != "yaml" else {
            str(c.get("alias") or c.get("id") or "?"): str(c["use_blueprint"].get("path"))
            for c in configs if isinstance(c.get("use_blueprint"), dict)}
        # Buttons from a blueprint are read from its inputs (button1_single …), not from the filled-in automation
        bp_configs = importer.loaded_automations(self.hass, blueprints=True) if source != "yaml" else configs
        self.extra = learn.learn(bp_configs or configs)
        self._room_types()
        self.signals.refresh()
        self._index()
        new = set(self.light_areas) - self.known_areas
        self.known_areas |= new
        if new:
            async_dispatcher_send(self.hass, SIGNAL_NEW_AREAS, sorted(new))
        self._notify()

    def _switch_lamps(self) -> None:
        """Switches the owner's light automations turn on and off together with the lights (a LED strip on a
        plug) join their room's lights: Glow Pilot switches them on and off with the rest (no brightness)."""
        for a_id, learned in self.imported.areas.items():
            area = self.disc.areas.get(a_id)
            if not area or not area.lights:
                continue
            for sw in sorted(learned.switch_lamps):
                if self.disc.area_of.get(sw) != a_id or sw in area.lights or self.switch_light(sw):
                    continue  # another room's, already there, or made a light by "change device type"
                area.lights.append(sw)
                area.caps[sw] = ["onoff"]

    def _index(self) -> None:
        self._motion_areas, self._light_area, self._lux_areas = {}, {}, {}
        for area in self.light_areas.values():
            for m in self.motion_of(area):
                self._motion_areas.setdefault(m, set()).add(area.area_id)
            for x in self.settings(area)["lux_sensors"]:
                self._lux_areas.setdefault(x, set()).add(area.area_id)
            for light in area.lights:
                self._light_area[light] = area.area_id
                self.lights.setdefault(light, LightRT())
        self.buttons.refresh()
        self.routines.refresh()
        if self._unsub_states:
            self._unsub_states()
        self._unsub_states = async_track_state_change_event(
            self.hass, sorted({*self._motion_areas, *self._light_area, *self._lux_areas, *self.signals.entities(),
                               *self.buttons.entities(), *self.routines.entities()}),
            self._on_state
        )

    # ---------- room type and night window: detected, learned, or set by the owner ----------

    def _room_types(self) -> None:
        """Override, else the area name, else what the owner's automations and people's names say."""
        persons = set()
        for st in self.hass.states.async_all("person"):
            persons.add(normalise(st.entity_id.split(".", 1)[1].replace("_", " ")).split(" ")[0])
            if name := st.attributes.get("friendly_name"):
                persons.add(normalise(str(name)).split(" ")[0])
        persons.discard("")
        bedtime_areas = {self.disc.area_of.get(x) for b in self.extra.bedtime for x in b["lights"]}
        for area in self.disc.areas.values():
            detected = room_type(area.name)
            area.room, source = detected, "name"
            if forced := self.room_types.get(area.area_id):
                area.room, source = forced, "set by you"
            elif detected == OTHER:
                learned = self.imported.areas.get(area.area_id)
                words = set(normalise(area.name).split())
                if words & persons:
                    area.room, source = BEDROOM, "a person's name"
                elif area.area_id in bedtime_areas:
                    area.room, source = BEDROOM, "good-night routine"
                elif learned and learned.motion and (learned.night_pct is not None or learned.night_start is not None):
                    area.room, source = BEDROOM, "presence automation with a night setting"
            self.room_source[area.area_id] = source

    async def async_set_room_type(self, area_id: str, room: str) -> None:
        self.area_or_raise(area_id)
        room = room.strip().casefold()
        if room in ("auto", "", "none"):
            self.room_types.pop(area_id, None)
        elif room not in ROOM_TYPES:
            raise ServiceValidationError(f"Room type must be one of {', '.join(ROOM_TYPES)} or auto")
        else:
            self.room_types[area_id] = room
        self._room_types()
        await self.store.async_save(self._store_data())
        self._notify()

    def night_of(self, area: Area | None) -> circadian.Night:
        """Set for the room > set for the house > learned from the room's automations > 23–06.

        (start, end), or with a weekend of its own (start, end, weekend start, weekend end)."""
        if area is not None and (n := self.nights.get(area.area_id)):
            return tuple(n)
        if n := self.nights.get("*"):
            return tuple(n)
        learned = self.learned(area) if area is not None else None
        if learned and learned.night_start is not None and learned.night_end is not None:
            if learned.night_we_start is not None or learned.night_we_end is not None:
                return (learned.night_start, learned.night_end,
                        learned.night_we_start if learned.night_we_start is not None else learned.night_start,
                        learned.night_we_end if learned.night_we_end is not None else learned.night_end)
            return learned.night_start, learned.night_end
        return circadian.DEFAULT_NIGHT

    def night_source(self, area: Area) -> str:
        if area.area_id in self.nights:
            return "set for the room"
        if "*" in self.nights:
            return "set for the house"
        learned = self.learned(area)
        return "learned" if learned.night_start is not None and learned.night_end is not None else "default"

    async def async_set_night(self, area_id: str | None, start: str | None, end: str | None,
                              we_start: str | None = None, we_end: str | None = None) -> None:
        """The night for a room (or the house); the weekend may have its own (empty: same as the week)."""
        key = "*"
        if area_id:
            self.area_or_raise(area_id)
            key = area_id
        if not start and not end:
            self.nights.pop(key, None)
        else:
            try:
                s_h, e_h = circadian.parse_hhmm(start or "23:00"), circadian.parse_hhmm(end or "06:00")
            except ValueError as err:
                raise ServiceValidationError("start and end must be times like 22:30") from err
            if s_h == e_h:
                raise ServiceValidationError("start and end can't be the same")
            night = [s_h, e_h]
            if we_start or we_end:
                try:
                    ws = circadian.parse_hhmm(we_start) if we_start else s_h
                    we = circadian.parse_hhmm(we_end) if we_end else e_h
                except ValueError as err:
                    raise ServiceValidationError("the weekend's start and end must be times like 23:30") from err
                if ws == we:
                    raise ServiceValidationError("the weekend's start and end can't be the same")
                if (ws, we) != (s_h, e_h):
                    night += [ws, we]
            self.nights[key] = night
        await self.store.async_save(self._store_data())
        self._notify()

    # ---------- per-area settings: defaults, overridden by what the importer learned ----------

    @property
    def light_areas(self) -> dict[str, Area]:
        return {a_id: a for a_id, a in self.disc.areas.items() if a.lights}

    def learned(self, area: Area) -> importer.Learned:
        return self.imported.areas.get(area.area_id) or importer.Learned()

    def motion_of(self, area: Area) -> list[str]:
        return sorted(set(area.motion) | self.learned(area).motion)

    def sensors_for(self, area: Area, light: str) -> set[str]:
        """Motion sensors that switch this light.

        Sensors in the area (or without an area) act on every light in it. A sensor from another area only
        acts on the lights an old automation linked it to, e.g. a stair light that also follows the hall below.
        """
        learned = self.learned(area)
        theirs = {m for m in learned.motion if self.disc.area_of.get(m) in (None, area.area_id)}
        # Copying the owner's automations: their sensors only (a room's raw radar beside their presence template
        # would switch on where their automation doesn't). Glow Pilot's own way: every sensor in the room.
        copying = theirs and self.copied(area) and "follow_day" not in self.smart(area)
        own = theirs if copying else set(area.motion) | theirs
        linked: set[str] = set()
        for target, sensors in learned.links.items():
            if light == target or light in self.disc.groups.get(target, ()):
                linked |= sensors
        return own | linked

    def _auto_on_learned(self, area: Area) -> list[str] | None:
        """The lights the owner's motion automations switch on here, or None when they say nothing."""
        learned = self.learned(area)
        if learned.auto_on_all:
            return list(area.lights)
        picked = [light for light in area.lights if any(
            light == t or light in self.disc.groups.get(t, ()) for t in learned.auto_on_lights)]
        return picked or None

    def auto_on_lights(self, area: Area) -> list[str]:
        """The lights motion switches on.

        Set by the owner, else what their motion automations switch on, else: living rooms none (by hand),
        other rooms every light.
        """
        if self.motion_mode(area) != "on_off":
            return []
        return self.value(area, "auto_on_lights")

    def motion_mode(self, area: Area) -> str:
        """on_off: motion switches on and off; off_only: only off (on by hand); nothing: motion does nothing."""
        own = self._own_value(area, "motion_mode")
        if own is None and self._own_value(area, "auto_on_lights"):
            return "on_off"  # the owner picked lamps for motion to switch on: that wins over a learned "only off"
        mode = own if own is not None else self.value(area, "motion_mode")
        return mode if mode in MOTION_MODES else "on_off"

    def tv_on(self, area: Area) -> str | None:
        """A TV in the room that is on (being watched): the TV, else None."""
        return next((m for m, a in self.routines.tvs.items() if a == area.area_id
                     and (st := self.hass.states.get(m)) and st.state in TV_IS_ON), None)

    def behaviour_fp(self, area: Area) -> str:
        """A short fingerprint of what Glow Pilot does on motion here: a shadow comparison only counts towards
        "ready to take over" while the room is still set the way it was when it was made."""
        import hashlib
        import json

        lr = self.learned(area)
        data = {k: self.value(area, k) for k in VALUE_KEYS}
        data.update({"copied": self.copied(area), "night": list(self.night_of(area)), "sun": lr.sun_below,
                     "lp": lr.light_pct, "lnp": lr.light_night_pct, "lk": lr.light_k, "lnk": lr.light_night_k,
                     "lc": lr.light_colour, "tpl": lr.pct_template, "no": lr.no_on,
                     "sensors": sorted({m for light in area.lights for m in self.sensors_for(area, light)})})
        return hashlib.sha1(json.dumps(data, sort_keys=True, default=str).encode()).hexdigest()[:10]

    def auto_on(self, area: Area) -> bool:
        """Motion switches at least one light on."""
        return bool(self.auto_on_lights(area))

    # ---------- per-room values: own (set in the panel) > learned from the owner's automations > default ----------

    def copied(self, area: Area) -> bool:
        """An automation of the owner's switches lights on here: Glow Pilot copies it as the start."""
        learned = self.learned(area)
        return bool(learned.auto_on or learned.light_pct or learned.pct_template or learned.light_night_pct)

    def smart(self, area: Area) -> list[str]:
        """Glow Pilot's own ways switched on in this room (own > none where an automation ran it > all)."""
        own = self._own_value(area, "smart")
        if own is not None:
            return [x for x in SMART if x in own]
        return [] if self.copied(area) else list(SMART)

    def learned_values(self, area: Area) -> dict[str, Any]:
        """What the owner's automations say per value (None: nothing learned).

        The brightness is copied too (the owner's way is the start): their levels by day and by night, and their
        highest level as the cap - so switching on "follow the day" never makes a room brighter than before."""
        learned = self.learned(area)
        copy = "follow_day" not in self.smart(area)
        return {
            "timeout_min": learned.timeout_min, "max_pct": learned.max_pct,
            "day_pct": learned.day_pct if copy else None,
            "night_pct": learned.night_pct, "lux_below": learned.lux_below, "min_pct": None,
            "warn": True if learned.warn_pct is not None else None,
            "humidity_hold_above": max(learned.humidity.values()) if learned.humidity else None,
            "auto_on_lights": self._auto_on_learned(area),
            "light_timeouts": self._light_timeouts_learned(area),
            "smart": [] if self.copied(area) else None,
            # an automation of the owner's switches the lights off by motion here, none switches them on
            "motion_mode": "off_only" if (learned.timeout_min is not None or learned.sensor_off)
            and not learned.auto_on else None,
            "tv_off_min": None, "tv_hold": None,
            "no_on": [[a, b] for a, b, _k in learned.no_on] or None,
        }

    def _light_timeouts_learned(self, area: Area) -> dict[str, float] | None:
        """Lamps the owner's automations switch off sooner (or later) than the room: light -> minutes."""
        learned = self.learned(area)
        room = learned.timeout_min
        if room is None or not learned.light_timeout:
            return None
        out = {}
        for light in area.lights:
            mins = [m for t, m in learned.light_timeout.items() if light == t or light in self.disc.groups.get(t, ())]
            if mins and max(mins) != room:
                out[light] = max(mins)
        return out or None

    def default_values(self, area: Area) -> dict[str, Any]:
        """Glow Pilot's own choice per value. day_pct None: follows the sun."""
        return {
            "timeout_min": TIMEOUT_MIN[area.room], "max_pct": 100, "day_pct": None,
            "night_pct": circadian.NIGHT_PCT, "lux_below": LUX_ON_BELOW, "min_pct": circadian.low_pct(area.room),
            "warn": False, "humidity_hold_above": False,
            "auto_on_lights": [] if area.room == LIVING else list(area.lights),
            "light_timeouts": {},
            "smart": list(SMART),
            "motion_mode": "on_off", "tv_off_min": TV_OFF_MIN, "tv_hold": True, "no_on": [],
        }

    def _own_value(self, area: Area, key: str) -> Any:
        own = self.room_values.get(area.area_id, {})
        if key not in own:
            return None
        if key == "auto_on_lights":
            return [light for light in area.lights if light in own[key]]  # lights that left the room drop out
        if key == "light_timeouts":
            return {light: float(m) for light, m in own[key].items() if light in area.lights}
        if key == "smart":
            return [x for x in SMART if x in (own[key] or [])]
        if key == "no_on":
            return [[float(a), float(b)] for a, b in own[key]]
        return own[key]

    def value(self, area: Area, key: str) -> Any:
        """The value in use: own ?? learned ?? default."""
        own = self._own_value(area, key)
        if own is not None:
            return own
        learned = self.learned_values(area)[key]
        return learned if learned is not None else self.default_values(area)[key]

    def values_payload(self, area: Area) -> dict[str, dict[str, Any]]:
        """For the panel: per value what is used, what was learned, the default and where the value comes from."""
        learned, default = self.learned_values(area), self.default_values(area)
        out = {}
        for key in VALUE_KEYS:
            own = self._own_value(area, key)
            source = "own" if own is not None else "learned" if learned[key] is not None else "default"
            out[key] = {"value": self.value(area, key), "learned": learned[key], "default": default[key],
                        "source": source}
        return out

    def warn_dim(self, area: Area) -> tuple[int, float | None] | None:
        """The dim before off (brightness %, transition), or None: switch off at once."""
        if not self.value(area, "warn"):
            return None
        learned = self.learned(area)
        return (learned.warn_pct if learned.warn_pct is not None else WARN_PCT), learned.warn_transition

    def warn_seconds(self, area: Area) -> float:
        """How long the warning dim lasts: the owner's own wait (30 s, 5 s), else Glow Pilot's."""
        learned = self.learned(area).warn_s
        return float(learned) if learned else float(WARN_SECONDS)

    def manual_hold_min(self, area: Area) -> float:
        """A light set by hand: motion leaves it alone this long (the owner's own detector: 45 min)."""
        return float(self.learned(area).manual_hold or MANUAL_HOLD_MIN)

    def _sensor_off_due(self, area: Area) -> bool:
        """The owner's "off when any sensor has been off its time" (radar 2 min, or the PIR 10 min)."""
        offs = self.learned(area).sensor_off
        if not offs:
            return False
        now = dt_util.utcnow()
        for sensor, minutes in offs.items():
            st = self.hass.states.get(sensor)
            if st is not None and st.state == STATE_OFF and now - st.last_changed >= timedelta(minutes=minutes) - timedelta(seconds=1):
                return True
        return False

    def humidity_sensors(self, area: Area) -> list[str]:
        return sorted(set(area.humidity) | set(self.learned(area).humidity))

    def humidity_gates(self, area: Area) -> dict[str, float]:
        """Humidity sensor -> stays on while at or above this. The owner's own threshold counts for every sensor."""
        own = self._own_value(area, "humidity_hold_above")
        if own is False:
            return {}
        if own is not None:
            return {sensor: float(own) for sensor in self.humidity_sensors(area)}
        return dict(sorted(self.learned(area).humidity.items()))

    async def async_set_room_values(self, area_id: str, values: dict[str, Any]) -> None:
        """Own values for a room; None for a key goes back to what was learned (or the default)."""
        area = self.area_or_raise(area_id)
        own = dict(self.room_values.get(area_id, {}))
        for key, val in values.items():
            if key not in VALUE_KEYS:
                raise ServiceValidationError(f"Unknown value {key!r}")
            if val is None:
                own.pop(key, None)
                continue
            if key == "auto_on_lights":
                wrong = [x for x in val if x not in area.lights]
                if wrong:
                    raise ServiceValidationError(f"Not a light in {area.name}: {', '.join(wrong)}")
                val = [light for light in area.lights if light in val]
            elif key == "light_timeouts":
                wrong = [x for x in val if x not in area.lights]
                if wrong:
                    raise ServiceValidationError(f"Not a light in {area.name}: {', '.join(wrong)}")
                val = {light: float(m) for light, m in val.items()}
                if not val:
                    own.pop(key, None)
                    continue
            elif key == "humidity_hold_above" and val is not False:
                val = float(val)
            elif key == "smart":
                if wrong := [x for x in val if x not in SMART]:
                    raise ServiceValidationError(f"Unknown: {', '.join(wrong)}")
                val = [x for x in SMART if x in val]
            elif key == "motion_mode":
                if val not in MOTION_MODES:
                    raise ServiceValidationError(f"Unknown motion mode {val!r}")
            elif key == "tv_off_min":
                val = float(val)
                if not 0 <= val <= 240:
                    raise ServiceValidationError("The TV wait is 0–240 minutes")
            elif key == "tv_hold":
                val = bool(val)
            elif key == "no_on":
                val = [_hours_pair(w) for w in val]
            own[key] = val
        if own:
            self.room_values[area_id] = own
        else:
            self.room_values.pop(area_id, None)
        self._index()  # auto-on lights decide which sensors and lights matter
        await self.store.async_save(self._store_data())
        self._notify()

    async def async_reset_room_values(self, area_id: str) -> None:
        self.area_or_raise(area_id)
        self.room_values.pop(area_id, None)
        self._index()
        await self.store.async_save(self._store_data())
        self._notify()

    def settings(self, area: Area) -> dict[str, Any]:
        out = {
            "room_type": area.room,
            "auto_on": self.auto_on(area),
            "auto_on_lights": self.auto_on_lights(area),
            "timeout_min": self.value(area, "timeout_min"),
            "max_pct": self.value(area, "max_pct"),
            "day_pct": self.value(area, "day_pct"),
            "night_pct": self.value(area, "night_pct"),
            "min_pct": self.value(area, "min_pct"),
            "lux_below": self.value(area, "lux_below"),
            "lux_sensors": sorted(set(area.lux) | self.learned(area).lux),
            "motion_sensors": self.motion_of(area),
            "room_type_source": self.room_source.get(area.area_id, "name"),
            "night_start": circadian.hhmm(self.night_of(area)[0]),
            "night_end": circadian.hhmm(self.night_of(area)[1]),
            "night_weekend": [circadian.hhmm(x) for x in self.night_of(area)[2:4]] or None,
            "night_source": self.night_source(area),
            "smart": self.smart(area),
            "copied": self.copied(area),
        }
        if own := self.room_values.get(area.area_id):
            out["own_values"] = sorted(own)
        if warn := self.warn_dim(area):
            out["warn_dim"] = {"brightness_pct": warn[0], "transition": warn[1]}
        if gates := self.humidity_gates(area):
            out["humidity_hold"] = gates
        if lamp := self.lamp_lux.get(area.area_id):
            out["lamp_lux"] = lamp["lux"]
        return out

    def is_control(self, area_id: str) -> bool:
        return area_id in self.control

    async def async_set_control(self, area_id: str, on: bool) -> None:
        (self.control.add if on else self.control.discard)(area_id)
        await self.store.async_save(self._store_data())
        self._notify()

    def plug_offers(self) -> list[dict[str, Any]]:
        """Switches that look like a lamp on a plug (a LED strip, a lamp): Glow Pilot can take them as lights."""
        out = []
        for area_id, switches in self.disc.plugs.items():
            for eid in switches:
                if eid in self.plug_ignored:
                    continue
                st = self.hass.states.get(eid)
                area = ar.async_get(self.hass).async_get_area(area_id)
                out.append({"entity_id": eid, "name": (st.attributes.get("friendly_name") if st else None) or eid,
                            "area": area.name if area else area_id})
        return sorted(out, key=lambda x: (x["area"].casefold(), x["name"].casefold()))

    async def async_take_plug(self, entity_id: str) -> str:
        """Make the switch a light with Home Assistant's own "Change device type of a switch" helper.

        The switch stays (hidden), so the owner's automations that use it keep working; removing the helper undoes it.
        """
        if not any(entity_id in x for x in self.disc.plugs.values()):
            raise ServiceValidationError(f"{entity_id} isn't a switch Glow Pilot offered to take")
        reg = er.async_get(self.hass)
        switch = reg.async_get(entity_id)
        area_id = switch.area_id if switch else None
        flow = await self.hass.config_entries.flow.async_init("switch_as_x", context={"source": "user"})
        result = await self.hass.config_entries.flow.async_configure(
            flow["flow_id"], {"entity_id": entity_id, "target_domain": "light"})
        if result.get("type") != "create_entry":
            raise ServiceValidationError(f"Home Assistant didn't make {entity_id} a light")
        await self.hass.async_block_till_done()
        light = next((e for e in er.async_entries_for_config_entry(reg, result["result"].entry_id)
                      if e.domain == "light"), None)
        if light and area_id and not light.area_id:
            reg.async_update_entity(light.entity_id, area_id=area_id)  # the switch's own room, not only its device's
        self._notify()
        return light.entity_id if light else ""

    async def async_ignore_plug(self, entity_id: str) -> None:
        self.plug_ignored.add(entity_id)
        await self.store.async_save(self._store_data())
        self._notify()

    def _store_data(self) -> dict[str, Any]:
        return {"control": sorted(self.control), "ours": sorted(e for e, rt in self.lights.items() if rt.ours),
                "lamp_lux": self.lamp_lux, "light_tests": self.light_tests, "lamp_points": self.lamp_points, "lamp_sets": self.lamp_sets, "own_moods": self.own_moods,
                "mood_shown": {a: dict(v) for a, v in self.mood_shown.items() if v}, **self.signals.store_data(),
                **self.buttons.store_data(), **self.routines.store_data(), **self.takeover.store_data(),
                "active_mood": dict(self.active_mood),
                "room_types": dict(self.room_types), "nights": dict(self.nights), "night_colour": self.night_colour,
                "room_values": {a: dict(v) for a, v in self.room_values.items() if v},
                "plug_ignored": sorted(self.plug_ignored),
                "mood_looks": {a: dict(v) for a, v in self.mood_looks.items() if v}, "lamp_mood": dict(self.lamp_mood),
                "away_since": dict(self.away_since),
                "comparisons": {a: list(v) for a, v in self.comparisons.items() if v}, "smart_v1": True}

    # ---------- events ----------

    @callback
    def _on_state(self, event: Event[EventStateChangedData]) -> None:
        eid, new, old = event.data["entity_id"], event.data["new_state"], event.data["old_state"]
        if eid == self.signals.price and old and new and old.state not in (STATE_UNAVAILABLE, STATE_UNKNOWN) \
                and old.state != new.state:
            self.signals.price_changed()  # not a state restored at start-up
        if eid in self.signals.appliances:
            self.signals.appliance_changed(eid, old, new)
        if eid in self.signals.power_machines:
            self.signals.power_changed(eid, new)
        if self.signals.steady and eid in self.signals.steady_entities():
            self.signals.steady_changed(eid, old, new)
        if eid in self._light_area:
            if old and new and old.state == STATE_OFF and new.state == STATE_ON:
                self._lamp_start(self.disc.areas[self._light_area[eid]], eid)
            self._light_changed(eid, old, new)
            if old and new and old.state == STATE_ON and new.state == STATE_OFF and new.context.parent_id \
                    and not self._own(eid, new, old):
                self._off_seen(self.disc.areas[self._light_area[eid]], eid)
            if old and new and old.state not in _BAD and new.state not in _BAD and self._meaningful(old, new):
                self.signals.lamp_changed(eid, old, new, self._own(eid, new, old))
        for area_id in self._lux_areas.get(eid, ()):
            self._lux_changed(self.disc.areas[area_id])
        self.buttons.state_changed(eid, old, new)
        self.routines.state_changed(eid, old, new)
        if eid in self._motion_areas:
            self.signals.motion(eid, old, new)
        for area_id in self._motion_areas.get(eid, ()):
            if new and new.state == STATE_ON:
                self._motion_on(self.disc.areas[area_id], eid)
                self.signals.presence(area_id)
            else:
                self._maybe_start_timer(self.disc.areas[area_id])

    def _clear(self, sensors: set[str]) -> bool:
        """Every sensor reports off. Unavailable or unknown never counts as clear."""
        states = [self.hass.states.get(m) for m in sensors]
        return bool(states) and all(s is not None and s.state == STATE_OFF for s in states)

    def _light_clear(self, area: Area, light: str) -> bool:
        return self._clear(self.sensors_for(area, light))

    def light_timeout(self, area: Area, light: str, room: float | None = None) -> float:
        """Minutes without motion before this lamp goes off: its own, else the room's."""
        own = self.value(area, "light_timeouts") or {}
        if light in own:
            return float(own[light])
        return float(room if room is not None else self.value(area, "timeout_min"))

    @callback
    def _maybe_start_timer(self, area: Area) -> None:
        self._cancel_timer(area.area_id)
        if self.motion_mode(area) == "nothing":
            return  # motion does nothing here: no off either
        if offs := self.learned(area).sensor_off:
            # off when any of the owner's sensors has been off its own time (radar 2 min, PIR 10 min)
            now, due = dt_util.utcnow(), []
            for sensor, minutes in offs.items():
                st = self.hass.states.get(sensor)
                if st is not None and st.state == STATE_OFF:
                    due.append(max(0.0, (st.last_changed + timedelta(minutes=minutes) - now).total_seconds()))
            if due:
                self._empty_since[area.area_id] = now
                self._timers[area.area_id] = async_call_later(
                    self.hass, min(due) + 1, callback(lambda _now, a=area.area_id: self._timeout(a)))
            return
        clear = [light for light in area.lights if self._light_clear(area, light)]
        if not clear:
            return
        room = self.value(area, "timeout_min")
        minutes = min(self.light_timeout(area, light, room) for light in clear)
        self._empty_since[area.area_id] = dt_util.utcnow()
        self._timers[area.area_id] = async_call_later(
            self.hass, timedelta(minutes=minutes), callback(lambda _now, a=area.area_id: self._timeout(a))
        )

    @callback
    def tv_went_off(self, area: Area) -> None:
        """The TV went off: the lights it kept on go off the room's TV wait later, if nobody moves meanwhile."""
        if self.motion_mode(area) == "nothing" or not self.value(area, "tv_hold") or self.tv_on(area):
            return
        if area.area_id not in self._empty_since:
            return  # somebody is moving in the room: the normal countdown runs when they leave
        self._cancel_timer(area.area_id)
        wait = float(self.value(area, "tv_off_min") or 0)
        self._timers[area.area_id] = async_call_later(
            self.hass, timedelta(minutes=wait), callback(lambda _now, a=area.area_id: self._timeout(a)))

    def _cancel_timer(self, area_id: str) -> None:
        if cancel := self._timers.pop(area_id, None):
            cancel()

    def _off_candidate(self, area: Area, light: str, control: bool) -> bool:
        """A light the timeout may switch off: ours, one set by hand, or any lit light motion never switches on."""
        rt = self.lights[light]
        return (rt.ours if control else rt.shadow_ours) or rt.by_hand or light not in self.auto_on_lights(area)

    def _humid(self, area: Area) -> tuple[str, float, float] | None:
        """A humidity gate (own or learned) that says: keep the lights on (sensor, value, limit)."""
        for sensor, limit in sorted(self.humidity_gates(area).items()):
            try:
                value = float(self.hass.states.get(sensor).state)  # type: ignore[union-attr]
            except (AttributeError, TypeError, ValueError):
                continue  # no reading: the gate doesn't hold the light on forever
            if value >= limit:
                return sensor, value, limit
        return None

    @callback
    def _timeout(self, area_id: str) -> None:
        self._timers.pop(area_id, None)
        if not (area := self.disc.areas.get(area_id)) or self.routines.alarm:
            return
        if self.motion_mode(area) == "nothing":
            return
        control = self.is_control(area_id)
        targets: list[str] = []
        room = self.value(area, "timeout_min")
        since = self._empty_since.get(area_id) or dt_util.utcnow()
        empty_min = (dt_util.utcnow() - since).total_seconds() / 60
        later: list[float] = []  # lamps with a longer time of their own: minutes still to go
        due = self._sensor_off_due(area)
        if self.learned(area).sensor_off and not due:
            self._maybe_start_timer(area)  # not yet: the next sensor's time
            return
        pend = (self._off_cmp.get(area_id) or {}).get("lights") or []
        went_off: list[str] = []  # switched off by the owner's automation first: Glow Pilot's turn-off now, compared
        for light in area.lights:
            if not due and not self._light_clear(area, light):
                continue
            rt = self.lights[light]
            rt.blocked = False  # the room has been empty: a fresh motion cycle may switch it on again
            state = self.hass.states.get(light)
            if not (state and state.state == STATE_ON and self._off_candidate(area, light, control)):
                if light in pend and (due or self.light_timeout(area, light, room) - empty_min <= 0.05):
                    went_off.append(light)
                continue
            if not due and (left := self.light_timeout(area, light, room) - empty_min) > 0.05:
                later.append(left)
                continue
            # Set by hand counts too: the hold keeps motion from changing it, not the light on in an empty room.
            targets.append(light)
        if not targets:
            if went_off and not self._humid(area) and not self._mood_keeps_on(area) \
                    and not (self.value(area, "tv_hold") and self.tv_on(area)):
                self._off_proposed(area, went_off)
            if later:
                self._timers[area_id] = async_call_later(
                    self.hass, timedelta(minutes=min(later)), callback(lambda _now, a=area_id: self._timeout(a)))
            return
        if hum := self._humid(area):
            sensor, value, limit = hum
            reason = f"humidity {value:g} % (≥ {limit:g} %): stays on"
            if (self.decisions.get(area_id) or {}).get("reason") != reason:
                self._decide(area, sensor, "hold", targets, reason)
            self._timers[area_id] = async_call_later(
                self.hass, timedelta(minutes=HUMIDITY_RECHECK_MIN), callback(lambda _now, a=area_id: self._timeout(a)))
            return
        minutes = max(self.light_timeout(area, light, room) for light in targets)
        if playing := self._mood_keeps_on(area):
            reason = f"mood {self.active_mood[area_id]} while {playing} plays: stays on"
            if (self.decisions.get(area_id) or {}).get("reason") != reason:
                self._decide(area, playing, "hold", targets, reason)
            self._timers[area_id] = async_call_later(
                self.hass, timedelta(minutes=minutes), callback(lambda _now, a=area_id: self._timeout(a)))
            return
        if self.value(area, "tv_hold") and (tv := self.tv_on(area)):
            # sitting still in front of the TV: the sensor sees nobody, but somebody is there
            reason = "the TV is on: stays on"
            if (self.decisions.get(area_id) or {}).get("reason") != reason:
                self._decide(area, tv, "hold", targets, reason)
            self._timers[area_id] = async_call_later(
                self.hass, timedelta(minutes=max(1.0, minutes)), callback(lambda _now, a=area_id: self._timeout(a)))
            return
        warn = self.warn_dim(area)
        reason = f"no motion for {minutes:g} min"
        if warn is not None:
            reason += f" (dims to {warn[0]} % for {self.warn_seconds(area):g} s first)"
        if later:  # lamps with a longer time of their own: the countdown goes on for them
            self._timers[area_id] = async_call_later(
                self.hass, timedelta(minutes=min(later)), callback(lambda _now, a=area_id: self._timeout(a)))
        self._decide(area, "timeout", "turn_off", targets, reason)
        for light in targets:
            self.lights[light].shadow_ours = False
        if not control:
            self._off_proposed(area, targets + went_off)
            return
        for light in targets:
            self.lights[light].hold_until = None  # the room is empty: a hand-set light goes off like the rest
        self._end_mood(area_id)  # an automatic action ends the mood
        if warn is None:
            self._switch_off(targets)
            return
        self._warn[area_id] = {
            light: (self.hass.states.get(light).attributes.get("brightness")  # type: ignore[union-attr]
                    if "brightness" in circadian.capabilities(dict(self.hass.states.get(light).attributes))  # type: ignore[union-attr]
                    else None)
            for light in targets
        }
        dim = [light for light, b in self._warn[area_id].items() if b is not None]
        if dim:
            data: dict[str, Any] = {"entity_id": dim, "brightness_pct": warn[0]}
            if warn[1]:
                data["transition"] = warn[1]
            self._send("turn_on", data, dim, STATE_ON)
        self._warn_timers[area_id] = async_call_later(
            self.hass, self.warn_seconds(area), callback(lambda _now, a=area_id: self._warn_done(a)))

    @callback
    def _warn_done(self, area_id: str) -> None:
        """The warning dim is over and nobody came back: switch off."""
        self._warn_timers.pop(area_id, None)
        lights = self._warn.pop(area_id, {})
        area = self.disc.areas.get(area_id)
        if not area:
            return
        targets = [light for light in lights if (self._light_clear(area, light) or self._sensor_off_due(area))
                   and (st := self.hass.states.get(light)) and st.state == STATE_ON
                   and not self._held(self.lights[light])]
        if targets:
            self._switch_off(targets)

    def _switch_off(self, targets: list[str]) -> None:
        self._send("turn_off", {"entity_id": targets}, targets, STATE_OFF)
        for light in targets:
            self.lights[light].ours = self.lights[light].by_hand = False

    def _cancel_warning(self, area: Area, trigger: str) -> bool:
        """Motion during the warning dim: back to how it was."""
        if cancel := self._warn_timers.pop(area.area_id, None):
            cancel()
        lights = self._warn.pop(area.area_id, None)
        if lights is None:
            return False
        back = {light: b for light, b in lights.items() if b is not None}
        for light, brightness in back.items():
            self._send("turn_on", {"entity_id": [light], "brightness": brightness}, [light], STATE_ON)
        self._decide(area, trigger, "turn_on", list(lights), "motion again: back from the warning dim")
        return True

    @callback
    def _motion_on(self, area: Area, trigger: str) -> None:
        self._cancel_timer(area.area_id)
        self._empty_since.pop(area.area_id, None)
        self._off_done.discard(area.area_id)  # a new spell: its turn-off is compared again
        if self._cancel_warning(area, trigger):
            return
        if area.area_id in self.testing:
            return  # the light test runs the lights now
        if self.motion_mode(area) == "nothing":
            return  # the owner chose: motion does nothing in this room
        shadow = not self.is_control(area.area_id)
        since = dt_util.utcnow()
        watch = self._propose(area, trigger, shadow)
        if watch and shadow:
            self._compare_later(area, watch, since)

    def _propose(self, area: Area, trigger: str, shadow: bool) -> list[str] | None:
        """Decide (and in control mode act) on motion. Returns the lights to compare with in shadow mode.

        In shadow mode lights that are already on count as off: the owner's automation may have been first,
        and we still want to know what Glow Pilot would have done.
        """
        if self.routines.alarm:
            self._decide(area, trigger, "hold", [], "smoke alarm: the lights stay as they are")
            return None
        if mood := self.active_mood.get(area.area_id):
            self._decide(area, trigger, "hold", [], f"mood {mood}: motion keeps it as it is")
            return None
        now = dt_util.now()
        s = self.settings(area)
        night = circadian.is_night(now, self.night_of(area))
        if night and area.room in (BEDROOM, KIDS) and ("night_light" in s["smart"] or not s["copied"]):
            # (copying the owner's automation: it decides - their own night branch, or none)
            self._decide(area, trigger, "skip", [], "night in a bedroom: no automatic light")
            return [light for light in area.lights if trigger in self.sensors_for(area, light)]
        states = {light: self.hass.states.get(light) for light in area.lights
                  if trigger in self.sensors_for(area, light)}
        if not states:
            return None  # a sensor from another area that drives none of these lights
        watch = list(states)
        if all(st is None or st.state in _BAD for st in states.values()):
            self._decide(area, trigger, "skip", [], "no power")
            return watch
        auto = set(s["auto_on_lights"])
        if not auto & set(states):
            self._decide(area, trigger, "skip", [],
                         "motion keeps the light on here, but doesn't switch it on (no automation of yours does)")
            return watch
        any_on = any(st and st.state == STATE_ON for st in states.values())
        if s["copied"] and (below := self.learned(area).sun_below) is not None and not any_on \
                and (elev := self._elevation()) is not None and elev >= below and "follow_day" not in s["smart"]:
            self._decide(area, trigger, "skip", [], f"the sun is up ({elev:g}°, your automation: below {below:g}°)")
            return watch
        if s["lux_sensors"] and not any_on and not self._is_dark(area, s):
            self._decide(area, trigger, "skip", [], f"bright enough ({self._lux(s)} lx)")
            return watch
        targets, why = [], set()
        for light, st in states.items():
            rt = self.lights[light]
            if light not in auto:
                continue  # kept on by motion, but never switched on by it
            if st is None or st.state in _BAD:
                why.add("unavailable")
            elif self._held(rt):
                why.add("manual hold")
            elif rt.blocked:
                why.add("switched off by hand")
            elif st.state == STATE_ON and not shadow:
                why.add("already on")
            elif self.copy_blocked(area, light, now):
                why.add("your automation doesn't switch it on at this time")
            else:
                targets.append(light)
        if not targets:
            self._decide(area, trigger, "skip", [], ", ".join(sorted(why)) or "no lights")
            return watch
        lux = self._room_lux(area, s) if s["lux_sensors"] else None
        t = self.room_target(area, now, s, lux)
        extra: dict[str, Any] = {"brightness_pct": t.brightness_pct, "kelvin": t.kelvin, "basis": t.basis}
        reason = f"motion, {t.phase}"
        if t.basis == "lux":
            extra["lux"] = lux
            reason += f", {lux:g} lx"
        self._decide(area, trigger, "turn_on", targets, reason, **extra)
        control = self.is_control(area.area_id)
        groups: dict[tuple, list[str]] = {}
        copy = "follow_day" not in s.get("smart", SMART)
        for light in targets:
            lt = self.room_target(area, now, s, lux, light=light) if copy else t
            data = circadian.payload(lt, dict(states[light].attributes))
            groups.setdefault(tuple(sorted(data.items())), []).append(light)
            if control:
                self.lights[light].ours, self.lights[light].by_hand = True, False
            else:
                self.lights[light].shadow_ours = True
        if control:
            for data, lights in groups.items():
                self._send("turn_on", {"entity_id": lights, **dict(data)}, lights, STATE_ON)
        if sig := self.learned(area).entry_signal:
            normal = {light: dict(data) for data, lights in groups.items() for light in lights}
            self.signals.entry(area, sig, normal, control)
        return targets

    # ---------- shadow: what Glow Pilot proposed next to what really happened ----------

    def _off_compares(self, area: Area) -> bool:
        """A shadow room where motion only switches the lights off: its turn-offs are what can be compared (the
        lights are switched on by hand, so every motion comparison says "already on")."""
        return not self.is_control(area.area_id) and self.motion_mode(area) == "off_only"

    def _off_wait(self, area_id: str) -> None:
        if cancel := self._off_timers.pop(area_id, None):
            cancel()
        self._off_timers[area_id] = async_call_later(
            self.hass, OFF_AGREE_MIN * 60, callback(lambda _now, a=area_id: self._off_record(a)))

    def _off_proposed(self, area: Area, lights: list[str]) -> None:
        """Glow Pilot's timeout would switch these off now (shadow): compared with the owner's automation's off."""
        a_id = area.area_id
        if not lights or not self._off_compares(area) or a_id in self._off_done:
            return
        p = self._off_cmp.get(a_id)
        if p and p.get("gp"):
            return
        if p:  # the owner's automation was first
            p["gp"] = dt_util.utcnow()
            self._off_record(a_id)
            return
        self._off_cmp[a_id] = {"gp": dt_util.utcnow(), "actual": None, "lights": list(lights)}
        self._off_wait(a_id)

    def _off_seen(self, area: Area, light: str) -> None:
        """The owner's automation switched a light off (shadow, only-off room)."""
        a_id = area.area_id
        if not self._off_compares(area) or a_id in self._off_done:
            return
        now = dt_util.utcnow()
        p = self._off_cmp.get(a_id)
        if p and p.get("gp"):
            p["actual"] = now
            self._off_record(a_id)
            return
        if p:
            if light not in p["lights"]:
                p["lights"].append(light)
            return
        # When Glow Pilot's timeout would come (the room empty since …), for a record if it never comes. While
        # somebody is in the room it isn't an off after no motion (a time, a scene): nothing to compare.
        if not (since := self._empty_since.get(a_id)):
            return
        est = since + timedelta(minutes=self.light_timeout(area, light))
        self._off_cmp[a_id] = {"gp": None, "actual": now, "est": est, "lights": [light]}
        self._off_wait(a_id)

    @callback
    def _off_record(self, area_id: str) -> None:
        """One turn-off comparison: when Glow Pilot would have switched off next to when the owner's automation
        did. They agree within OFF_AGREE_MIN minutes."""
        if cancel := self._off_timers.pop(area_id, None):
            cancel()
        p = self._off_cmp.pop(area_id, None)
        area = self.disc.areas.get(area_id)
        if not p or not area:
            return
        self._off_done.add(area_id)
        gp, actual = p.get("gp") or p.get("est"), p.get("actual")
        diff = round((actual - gp).total_seconds()) if gp and actual else None
        first = min(x for x in (p.get("gp"), p.get("est"), actual) if x)
        self.comparisons.setdefault(area_id, deque(maxlen=COMPARE_HISTORY)).append({
            "time": dt_util.as_local(first).isoformat(timespec="seconds"), "trigger": "timeout", "kind": "off",
            "proposed": "turn_off", "pct": None, "k": None,
            "actual_by": "automation" if actual else "still on", "actual_pct": None, "actual_k": None,
            "gp_at": dt_util.as_local(gp).isoformat(timespec="seconds") if gp else None,
            "actual_at": dt_util.as_local(actual).isoformat(timespec="seconds") if actual else None,
            "diff_s": diff, "lights": sorted(p.get("lights") or []), "fp": self.behaviour_fp(area)})
        self.store.async_delay_save(self._store_data, 30)
        self._notify()

    def _compare_later(self, area: Area, lights: list[str], since: datetime) -> None:
        if cancel := self._cmp_timers.pop(area.area_id, None):
            cancel()
        rec = self._motion_decision.get(area.area_id) or self.decisions.get(area.area_id)
        self._cmp_timers[area.area_id] = async_call_later(
            self.hass, COMPARE_SECONDS,
            callback(lambda _now, a=area.area_id: self._compare(a, rec, lights, since)))

    @callback
    def _compare(self, area_id: str, rec: dict[str, Any] | None, lights: list[str], since: datetime) -> None:
        self._cmp_timers.pop(area_id, None)
        if rec is None:
            return
        lit = [st for light in lights if (st := self.hass.states.get(light)) and st.state == STATE_ON]
        pcts = [round(b * 100 / 255) for st in lit if isinstance(b := st.attributes.get("brightness"), (int, float))]
        kelvins = [k for st in lit if isinstance(k := st.attributes.get("color_temp_kelvin"), (int, float))]
        actual_pct = max(pcts) if pcts else (100 if lit else None)
        actual_k = round(sum(kelvins) / len(kelvins)) if kelvins else None
        changed = [st for st in lit if st.last_updated >= since]
        if not lit:
            by = "none"
        elif not changed:
            by = "already on"
        elif any(st.context.parent_id for st in changed):
            by = "automation"
        else:
            by = "manual"
        proposed = rec.get("action")
        pct, kelvin = (rec.get("brightness_pct"), rec.get("kelvin")) if proposed == "turn_on" else (None, None)

        def text(p: int | None, k: int | None) -> str:
            return "off" if p is None else f"{p} %" + (f", {k} K" if k else "")

        compare = f"{by}: {text(actual_pct, actual_k)} · Glow Pilot: {text(pct, kelvin)}"
        extra = {"proposed_brightness_pct": pct, "proposed_kelvin": kelvin, "actual_brightness_pct": actual_pct,
                 "actual_kelvin": actual_k, "actual_by": by, "compare": compare}
        rec.update(extra)
        area = self.disc.areas.get(area_id)
        self.comparisons.setdefault(area_id, deque(maxlen=COMPARE_HISTORY)).append({
            "time": rec.get("time"), "trigger": rec.get("trigger"), "proposed": proposed, "pct": pct, "k": kelvin,
            "actual_by": by, "actual_pct": actual_pct, "actual_k": actual_k,
            # how the room was set when this was proposed: a comparison counts only while it still is
            **({"fp": self.behaviour_fp(area)} if area else {})})
        self.store.async_delay_save(self._store_data, 30)
        self._notify()

    def _cloud(self) -> float | None:
        """Cloud cover in % from the first weather entity that tells it (met.no, Open-Meteo …), else None."""
        for st in self.hass.states.async_all("weather"):
            v = st.attributes.get("cloud_coverage")
            if isinstance(v, (int, float)):
                return float(v)
        return None

    def room_target(self, area: Area, now: datetime | None = None, s: dict[str, Any] | None = None,
                    lux: float | None | bool = True, light: str | None = None,
                    curve: circadian.Curve | None = None) -> circadian.Target:
        """What the room should look like now: the sun, topped up as far as the room's own daylight falls short
        (else the clouds); the night light at night. lux: True = read the room's sensor, a number = that reading.

        Without "follow the day" in a room the owner's automation ran: their own level for the lamp (light), by
        day and by night, in their colour - the way it was."""
        s = s or self.settings(area)
        if lux is True:
            lux = self._room_lux(area, s) if s["lux_sensors"] else None
        daylight, room_curve = self.daylight_scale(area, lux)
        curve = curve or room_curve  # (curve: the lamps that are there, when not all of the room's are)
        now = now or dt_util.now()
        if "follow_day" not in s.get("smart", SMART) and not (
                not circadian.is_night(now, self.night_of(area)) and self.routines.evening_now(area, now)) and (
                copy := self.copy_target(area, now, s, light, daylight, curve)) is not None:
            return copy  # (the owner's evening light, learned too, comes first: below)
        t = circadian.target(now, self._elevation(), area.room, s["max_pct"], lux=daylight,
                             lux_below=s["lux_below"], day_pct=s["day_pct"], night_pct=s["night_pct"],
                             night=self.night_of(area), min_pct=s["min_pct"], night_colour=self.night_colour,
                             cloud=None if daylight is not None else self._cloud(), curve=curve)
        if t.phase != "night" and (ev := self.routines.evening_now(area, now)):
            # The evening light: the owner's dim colour from its time on (red 1 % for the children …)
            colour = ev.get("colour", "amber")
            pct = min(int(ev.get("pct") or 10), s["max_pct"] or 100)
            return circadian.Target(max(1, pct), circadian.NIGHT_K, "evening", "evening light",
                                    circadian.NIGHT_COLOURS.get(colour))
        return t

    def _per_light(self, values: dict[str, Any], area: Area, light: str | None) -> Any:
        """The learned value for this lamp (or a group it is in); None without a lamp: the room's first."""
        if not values:
            return None
        if light is None:
            return next((values[x] for x in sorted(values) if x in area.lights or x in self.disc.groups), None)
        for target, v in values.items():
            if light == target or light in self.disc.groups.get(target, ()):
                return v
        return None

    def copy_target(self, area: Area, now: datetime, s: dict[str, Any], light: str | None = None,
                    daylight: float | None = None, curve: circadian.Curve | None = None) -> circadian.Target | None:
        """The owner's own way for this lamp now (None: nothing to copy - Glow Pilot's own then)."""
        learned = self.learned(area)
        smart = s.get("smart", [])
        night = circadian.is_night(now, self.night_of(area))
        if night and "night_light" in smart:
            return None
        pct: int | None = None
        if night:
            pct = self._own_value(area, "night_pct")
            if pct is None:
                pct = self._per_light(learned.light_night_pct, area, light)
            if pct is None:
                pct = learned.night_pct
        if pct is None:
            pct = self._own_value(area, "day_pct")
        if pct is None and (tpl := self._per_light(learned.pct_template, area, light)):
            pct = self._render_pct(tpl)
        if pct is None:
            pct = self._per_light(learned.light_pct, area, light)
        if pct is None and not night:
            pct = learned.day_pct
        if pct is None:
            return None
        cap = self._own_value(area, "max_pct")
        if cap is None and learned.max_from_alias:
            cap = learned.max_pct
        if cap is not None:
            pct = min(pct, int(cap))
        if "daylight" in smart and daylight is not None:
            pct = circadian.top_up(pct, daylight, curve, s.get("lux_below"))
        kelvin = (self._per_light(learned.light_night_k, area, light) if night else None) \
            or self._per_light(learned.light_k, area, light)
        hs = None if night else self._per_light(learned.light_colour, area, light)
        return circadian.Target(max(1, min(100, int(pct))), kelvin, circadian.phase(now, self._elevation(),
                                self.night_of(area)), "copy", tuple(hs) if hs else None)

    def _render_pct(self, tpl: str) -> int | None:
        """The owner's brightness template, rendered now ("{{ states('sensor.lysniveau') | int(65) }}")."""
        from homeassistant.helpers.template import Template

        try:
            v = Template(tpl, self.hass).async_render(parse_result=False)
            return max(1, min(100, round(float(v))))
        except Exception:  # noqa: BLE001 - a broken template: its default, if it has one
            m = importer._DEFAULT_RE.search(tpl)
            return int(m.group(1)) if m else None

    def copy_blocked(self, area: Area, light: str, now: datetime) -> bool:
        """Motion doesn't switch this lamp on now: the owner's own hours set in the panel, else their automation's
        ("not between 23 and 6", only while copying it)."""
        hour = now.hour + now.minute / 60
        own = self._own_value(area, "no_on")
        if own is not None:
            return any(importer.in_window(hour, (a, b, None), now.weekday()) for a, b in own)
        if "follow_day" in self.smart(area) or "night_light" in self.smart(area):
            return False
        return any(importer.in_window(hour, w, now.weekday()) for w in self.learned(area).no_on)

    def lamp_curve(self, area: Area) -> tuple[circadian.Curve | None, float]:
        """What the room's lamps add on its sensor per brightness, and the sensor's dark reading.

        Measured on the sensor's own scale (the light test, and readings after dark while the lamps burn),
        else from the lamps going on.
        """
        lp = self.lamp_points.get(area.area_id)
        if lp and (pts := lp.get("points")):
            return self._curve_of(pts), float(lp.get("dark") or 0.0)
        lamp = self.lamp_lux.get(area.area_id)
        if lamp and lamp.get("samples", 0) >= LAMP_LUX_MIN_SAMPLES:
            return [(0.0, 0.0), (100.0, float(lamp["lux"]))], 0.0
        return None, 0.0

    @staticmethod
    def _curve_of(points: dict[str, float]) -> circadian.Curve:
        curve = sorted({0.0: 0.0, **{float(p): max(0.0, float(v)) for p, v in points.items()}}.items())
        # Never down again with more light (a sensor's noise)
        out, top = [], 0.0
        for p, v in curve:
            top = max(top, v)
            out.append((p, top))
        return out

    def lit_curve(self, area: Area, lamps: list[str]) -> circadian.Curve | None:
        """What just these lamps add on the room's sensor per brightness (of them): as measured with exactly them lit,
        else their share of the whole room's. None: nothing learned yet."""
        if pts := self.lamp_sets.get(area.area_id, {}).get("|".join(sorted(lamps))):
            return self._curve_of(pts)
        curve, _dark = self.lamp_curve(area)
        if not curve or not lamps:
            return None
        if not self.lamp_points.get(area.area_id, {}).get("points"):
            return curve  # only learned from lamps going on: already for the lamps that usually burn
        share = len(lamps) / max(1, len(area.lights))
        return [(float(p), circadian.lamp_lux_at(p * share, curve)) for p in range(0, 101, 10)]

    def _set_point(self, area_id: str, lamps: list[str], pct: int, added: float, weight: float = 0.3) -> None:
        sets = self.lamp_sets.setdefault(area_id, {})
        pts = sets.setdefault("|".join(sorted(lamps)), {})
        key = str(int(round(pct / 10) * 10))
        old = pts.get(key)
        pts[key] = round(added if old is None else old * (1 - weight) + added * weight, 1)
        while len(sets) > 12:  # the lamps lit together that were measured longest ago
            del sets[next(iter(sets))]
        sets["|".join(sorted(lamps))] = sets.pop("|".join(sorted(lamps)))
        self.store.async_delay_save(self._store_data, 5)

    def _lamps_add(self, area: Area) -> float | None:
        """What the lamps lit now add on the sensor, by what was learned in this room."""
        lit = {x: st for x in area.lights if (st := self.hass.states.get(x)) and st.state == STATE_ON}
        if (curve := self.lit_curve(area, list(lit))) is None:
            return None
        fr = [b / 255 if isinstance(b := st.attributes.get("brightness"), (int, float)) else 1.0 for st in lit.values()]
        return circadian.lamp_lux_at(100 * sum(fr) / len(fr), curve)

    def _lux_is_old(self, area: Area, s: dict[str, Any]) -> bool:
        """The sensor hasn't reported since a lamp last changed: the reading is from another light than now."""
        seen = [st.last_reported for e in s["lux_sensors"] if (st := self.hass.states.get(e))]
        moved = [st.last_updated for x in area.lights if (st := self.hass.states.get(x)) and st.state not in _BAD]
        return bool(seen and moved) and max(moved) > min(seen) \
            and dt_util.utcnow() - min(seen) < timedelta(minutes=LUX_SAMPLE_MAX_AGE_MIN)

    def _lamp_point(self, area_id: str, pct: int, added: float, dark: float | None, weight: float = 0.3) -> None:
        """Remember what the lamps add at this brightness (10 % steps; a new reading moves it 30 %)."""
        lp = self.lamp_points.setdefault(area_id, {"points": {}})
        key = str(int(round(pct / 10) * 10))
        old = lp["points"].get(key)
        lp["points"][key] = round(added if old is None else old * (1 - weight) + added * weight, 1)
        if dark is not None:
            lp["dark"] = round(dark if lp.get("dark") is None else min(float(lp["dark"]), dark), 1)
        lp["time"] = dt_util.now().isoformat(timespec="minutes")
        self.store.async_delay_save(self._store_data, 5)

    @callback
    def _measure_lamps(self, area: Area, s: dict[str, Any]) -> None:
        """After dark, a reading while the lamps have burnt steadily: what they add at their brightness.

        The sensor only measures when it notices movement, so each evening gives a few readings at the levels
        the lamps really burn at; together with the light test they fill in the sensor's own scale.
        """
        a_id = area.area_id
        if a_id in self.testing or (elevation := self._elevation()) is None or elevation > -6:
            return
        sample, lux = self.lux_sample.get(a_id), self._lux(s)
        if not sample or lux is None or dt_util.utcnow() - sample[1] > timedelta(minutes=LUX_SAMPLE_MAX_AGE_MIN):
            return
        steady = dt_util.utcnow() - timedelta(seconds=20)
        total, lit, missing = 0.0, [], False
        for light in area.lights:
            st = self.hass.states.get(light)
            if st is None or st.state in _BAD:
                missing = True  # no power (or a tree packed up): the lamps that are there are still learned
                continue
            if st.last_updated > steady:
                return
            if st.state == STATE_ON:
                b = st.attributes.get("brightness")
                total += b / 255 if isinstance(b, (int, float)) else 1.0
                lit.append(light)
        if lit and (own := round(100 * total / len(lit))) >= 5:
            self._set_point(a_id, lit, own, lux - sample[0])
        if missing:
            return  # not the whole room's scale
        pct = round(100 * total / len(area.lights)) if area.lights else 0
        if pct < 5:
            return
        self._lamp_point(a_id, pct, lux - sample[0], sample[0])

    def sensor_blind(self, area: Area) -> bool | None:
        """Measured at 80 % or more and the lamps add next to nothing on the sensor (None: not measured yet)."""
        curve, _dark = self.lamp_curve(area) if area.area_id in self.lamp_points else (None, 0.0)
        high = [lux for p, lux in (curve or []) if p >= 80]
        if not high:
            return None
        return max(high) < circadian.MIN_SEEN_LUX

    def daylight_scale(self, area: Area, lux: float | None) -> tuple[float | None, circadian.Curve | None]:
        """The room's daylight on its sensor's own scale (None: don't go by the sensor) and the lamps' curve."""
        if lux is None:
            return None, None
        curve, dark = self.lamp_curve(area)
        if self.sensor_blind(area):
            return None, None  # the sensor can't see the lamps: the sun alone
        return max(0.0, lux - dark), curve

    async def async_set_night_colour(self, colour: str) -> None:
        if colour not in circadian.NIGHT_COLOURS:
            raise ServiceValidationError(f"Night colour must be one of {', '.join(circadian.NIGHT_COLOURS)}")
        self.night_colour = colour
        await self.store.async_save(self._store_data())
        self._notify()

    def _elevation(self) -> float | None:
        sun = self.hass.states.get("sun.sun")
        return sun.attributes.get("elevation") if sun else None

    def _any_on(self, area: Area) -> bool:
        return any((st := self.hass.states.get(light)) and st.state == STATE_ON for light in area.lights)

    def _room_lux(self, area: Area, s: dict[str, Any]) -> float | None:
        """Lux without our own light: now when every light is off, else the last such reading (max 30 min old)."""
        if not self._any_on(area):
            if (lux := self._lux(s)) is not None:
                self.lux_sample[area.area_id] = (lux, dt_util.utcnow())
            return lux
        sample = self.lux_sample.get(area.area_id)
        if sample and dt_util.utcnow() - sample[1] <= timedelta(minutes=LUX_SAMPLE_MAX_AGE_MIN):
            return sample[0]
        return None  # lights on and no fresh dark reading: fall back to the sun

    @callback
    def _lux_changed(self, area: Area) -> None:
        s = self.settings(area)
        if not self._any_on(area):
            if (lux := self._lux(s)) is not None:
                self.lux_sample[area.area_id] = (lux, dt_util.utcnow())
            self._cancel_daylight(area.area_id)
            return
        self._measure_lamps(area, s)
        self._check_daylight(area, s)

    # ---------- learning what the lights add to the lux reading ----------

    def _lit_fraction(self, area: Area) -> float:
        """Mean brightness (0–1) of the lights that are on."""
        fracs = []
        for light in area.lights:
            st = self.hass.states.get(light)
            if st and st.state == STATE_ON:
                b = st.attributes.get("brightness")
                fracs.append(b / 255 if isinstance(b, (int, float)) else 1.0)
        return sum(fracs) / len(fracs) if fracs else 0.0

    @callback
    def _lamp_start(self, area: Area, light: str) -> None:
        """A light came on in a dark room: remember the lux from just before."""
        s = self.settings(area)
        if not s["lux_sensors"] or area.area_id in self._lamp_pending:
            return
        others_on = any((st := self.hass.states.get(x)) and st.state == STATE_ON for x in area.lights if x != light)
        if others_on or (before := self._lux(s)) is None:
            return
        self._lamp_pending[area.area_id] = before
        self._lamp_timers[area.area_id] = async_call_later(
            self.hass, LAMP_LUX_DELAY_S, callback(lambda _now, a=area.area_id: self._lamp_done(a)))

    @callback
    def _lamp_done(self, area_id: str) -> None:
        self._lamp_timers.pop(area_id, None)
        before = self._lamp_pending.pop(area_id, None)
        if before is None or not (area := self.disc.areas.get(area_id)):
            return
        frac = self._lit_fraction(area)
        after = self._lux(self.settings(area))
        if after is None or frac < 0.05 or after <= before:
            return  # lights went off again, or the sensor didn't see them: learn nothing
        sample = (after - before) / frac
        old = self.lamp_lux.get(area_id)
        lux = sample if not old else old["lux"] * 0.7 + sample * 0.3
        self.lamp_lux[area_id] = {"lux": round(lux, 1), "samples": int(old["samples"]) + 1 if old else 1}
        self.store.async_delay_save(self._store_data, 5)
        self._notify()

    def _daylight(self, area: Area, s: dict[str, Any]) -> float | None:
        """Lux from outside alone: the reading minus what the lit lights add (a little overestimated)."""
        lamp, lux = self.lamp_lux.get(area.area_id), self._lux(s)
        if not lamp or lamp.get("samples", 0) < LAMP_LUX_MIN_SAMPLES or lux is None:
            return None
        return lux - lamp["lux"] * 1.2 * self._lit_fraction(area)

    def _daylight_targets(self, area: Area) -> list[str]:
        control = self.is_control(area.area_id)
        if area.area_id in self.active_mood:
            return []
        return [light for light in area.lights
                if (rt := self.lights[light]) and (rt.ours if control else rt.shadow_ours) and not self._held(rt)
                and (st := self.hass.states.get(light)) and st.state == STATE_ON]

    def _bright_enough(self, area: Area, s: dict[str, Any]) -> float | None:
        daylight = self._daylight(area, s)
        if daylight is not None and daylight >= s["lux_below"] * 1.2 + 5 and self._daylight_targets(area):
            return daylight
        return None

    def _check_daylight(self, area: Area, s: dict[str, Any]) -> None:
        if self._bright_enough(area, s) is None:
            self._cancel_daylight(area.area_id)
        elif area.area_id not in self._day_timers:
            self._day_timers[area.area_id] = async_call_later(
                self.hass, timedelta(minutes=DAYLIGHT_OFF_MIN),
                callback(lambda _now, a=area.area_id: self._daylight_off(a)))

    def _cancel_daylight(self, area_id: str) -> None:
        if cancel := self._day_timers.pop(area_id, None):
            cancel()

    @callback
    def _daylight_off(self, area_id: str) -> None:
        """Daylight alone has been enough for a while: switch off the lights we switched on."""
        self._day_timers.pop(area_id, None)
        if not (area := self.disc.areas.get(area_id)) or self.routines.alarm:
            return
        if (daylight := self._bright_enough(area, self.settings(area))) is None:
            return
        targets = self._daylight_targets(area)
        self._decide(area, "daylight", "turn_off", targets,
                     f"daylight ≈ {daylight:.0f} lx is enough for {DAYLIGHT_OFF_MIN} min", daylight_lux=round(daylight))
        for light in targets:
            self.lights[light].shadow_ours = False
        if self.is_control(area_id):
            self._switch_off(targets)

    # ---------- colour temperature follows the clock while lit ----------

    @callback
    def _drift(self, _now: datetime) -> None:
        """Slowly move the colour temperature of lights we switched on; brightness stays where it is."""
        now = dt_util.now()
        elevation = self._elevation()
        self._note_away()
        if self.routines.alarm:
            return
        # Automatic is a person's choice: it follows the day in every room, also where Glow Pilot only watches
        for area in self.light_areas.values():
            if lamps := self._auto_lamps(area):
                self._follow_auto(area, now, lamps)
        for area_id in self.control:
            if not (area := self.disc.areas.get(area_id)) or self.active_mood.get(area_id) == moods.AUTO:
                continue
            if area_id in self.active_mood or self.routines.evening_now(area, now):
                continue
            if "follow_day" not in self.smart(area):
                continue  # the owner's own colour: it stays as their automation set it
            goal = circadian.target(now, elevation, area.room, night=self.night_of(area)).kelvin
            for light in area.lights:
                rt, st = self.lights.get(light), self.hass.states.get(light)
                if not rt or not rt.ours or self._held(rt) or not st or st.state != STATE_ON or light in self.lamp_mood:
                    continue
                attrs = dict(st.attributes)
                cur = attrs.get("color_temp_kelvin")
                if "color_temp" not in circadian.capabilities(attrs) or not isinstance(cur, (int, float)):
                    continue
                lo, hi = attrs.get("min_color_temp_kelvin") or 2000, attrs.get("max_color_temp_kelvin") or 6500
                want = min(max(goal, lo), hi)
                if abs(want - cur) <= 100:
                    continue
                step = max(-DRIFT_STEP_K, min(DRIFT_STEP_K, want - cur))
                self._send("turn_on", {"entity_id": [light], "color_temp_kelvin": round(cur + step),
                                       "transition": 30}, [light], STATE_ON)
                self.counts["drift"] = self.counts.get("drift", 0) + 1

    def _note_away(self) -> None:
        """Since when a lamp hasn't answered: the card shows it as not connected at first, a tree packed up not for ever."""
        for area in self.light_areas.values():
            for light in area.lights:
                st = self.hass.states.get(light)
                if st and st.state not in _BAD:
                    self.away_since.pop(light, None)
                else:
                    self.away_since.setdefault(light, dt_util.utcnow().isoformat(timespec="seconds"))

    def _long_away(self, light: str) -> bool:
        since = dt_util.parse_datetime(self.away_since.get(light) or "")
        return bool(since) and dt_util.utcnow() - since > timedelta(days=AWAY_SHOWN_DAYS)

    def _auto_lamps(self, area: Area) -> list[str]:
        """The lamps on Automatic: the whole room's (but one given another mood), or only the ones set to it."""
        room = self.active_mood.get(area.area_id)
        return [x for x in area.lights if self.lamp_mood.get(x, room) == moods.AUTO]

    def auto_target(self, area: Area, now: datetime | None = None) -> circadian.Target:
        """What Automatic gives the room now: the light of the day, never the fixed level copied from the owner's
        automation (30 % all day isn't automatic) - only a highest level they set themselves in the panel counts."""
        s = self.settings(area)
        cap = self._own_value(area, "max_pct")
        s = {**s, "smart": list(SMART), "day_pct": None, "max_pct": 100 if cap is None else cap}
        lux: float | None = None
        if s["lux_sensors"]:
            # While the lamps burn: the reading less what they add themselves, so it keeps following the daylight
            # - by what was learned about exactly these lamps on exactly this sensor
            if not self._any_on(area):
                lux = self._lux(s)
            elif self._lux_is_old(area, s):
                lux = self._auto_lux.get(area.area_id)
            elif (now_lux := self._lux(s)) is not None and (adds := self._lamps_add(area)) is not None:
                lux = max(0.0, now_lux - adds)
            if lux is None:
                lux = self._room_lux(area, s)
        seen = self._auto_lux.get(area.area_id)
        if lux is not None and seen is not None and self._any_on(area):
            lux = seen + (lux - seen) * AUTO_LUX_SHARE  # a passing cloud doesn't move the lamps up and down
        if lux is None:
            self._auto_lux.pop(area.area_id, None)
        else:
            self._auto_lux[area.area_id] = lux
        there = [x for x in self._auto_lamps(area) or area.lights if x in self._light_attrs(area)]
        return self.room_target(area, now, s, lux=lux, curve=self.lit_curve(area, there))

    @callback
    def _follow_auto(self, area: Area, now: datetime, lamps: list[str] | None = None) -> None:
        """The Automatic mood: lit lights move gently towards what the light outside asks for - brightness too."""
        lamps = area.lights if lamps is None else lamps
        if not any((st := self.hass.states.get(x)) and st.state == STATE_ON for x in lamps):
            return
        t = self.auto_target(area, now)
        for light in lamps:
            rt, st = self.lights.get(light), self.hass.states.get(light)
            if not rt or not st or st.state != STATE_ON or self._held(rt):
                continue
            attrs = dict(st.attributes)
            want = circadian.payload(t, attrs)
            data: dict[str, Any] = {}
            cur_pct = round((attrs.get("brightness") or 0) / 2.55)
            if "brightness_pct" in want and abs(want["brightness_pct"] - cur_pct) >= 3:
                step = max(-AUTO_STEP_PCT, min(AUTO_STEP_PCT, want["brightness_pct"] - cur_pct))
                data["brightness_pct"] = max(1, min(100, cur_pct + step))
            if "hs_color" in want:
                if attrs.get("hs_color") is None or abs((attrs.get("hs_color") or (0, 0))[0] - want["hs_color"][0]) > 3:
                    data["hs_color"] = want["hs_color"]
            elif "color_temp_kelvin" in want:
                cur = attrs.get("color_temp_kelvin")
                if not isinstance(cur, (int, float)) or abs(want["color_temp_kelvin"] - cur) > 100:
                    goal = want["color_temp_kelvin"]
                    data["color_temp_kelvin"] = round(cur + max(-DRIFT_STEP_K, min(DRIFT_STEP_K, goal - cur))) if isinstance(cur, (int, float)) else goal
            if data:
                self._send("turn_on", {"entity_id": [light], **data, "transition": 30}, [light], STATE_ON)
                self.counts["auto"] = self.counts.get("auto", 0) + 1

    def _lux(self, s: dict[str, Any]) -> float | None:
        values = []
        for eid in s["lux_sensors"]:
            st = self.hass.states.get(eid)
            try:
                values.append(float(st.state))  # type: ignore[union-attr]
            except (AttributeError, TypeError, ValueError):
                continue
        return min(values) if values else None

    def _is_dark(self, area: Area, s: dict[str, Any]) -> bool:
        """Dark below the threshold; only bright again some way above it (hysteresis)."""
        lux, below = self._lux(s), s["lux_below"]
        if lux is None:
            return True  # no reading: rather light than leave someone in the dark
        if lux < below:
            self._dark[area.area_id] = True
        elif lux >= below * 1.2 + 5:
            self._dark[area.area_id] = False
        return self._dark.get(area.area_id, lux < below)

    def _held(self, rt: LightRT) -> bool:
        return rt.hold_until is not None and dt_util.utcnow() < rt.hold_until

    @callback
    def _light_changed(self, light: str, old: State | None, new: State | None) -> None:
        if new and new.attributes.get("entity_id") and light not in self.disc.groups:
            self._schedule_refresh()  # its bulbs answer again: a light group, not a lamp of its own
        if not old or not new or old.state in _BAD or new.state in _BAD or not self._meaningful(old, new):
            return
        rt = self.lights[light]
        if self._own(light, new, old):
            return
        ctx = new.context
        area = self.disc.areas[self._light_area[light]]
        self.lamp_mood.pop(light, None)
        # A change by hand or by another automation ends the mood. Automatic goes on for the room when a person only
        # changes a lamp: that lamp is left alone for a while (the hold below), the others keep following the day.
        if ctx.parent_id or self.active_mood.get(area.area_id) != moods.AUTO or not any(
                (st := self.hass.states.get(x)) and st.state == STATE_ON for x in area.lights):
            self._end_mood(area.area_id)
        if not self.is_control(area.area_id) and ctx.parent_id:
            # Shadow: the old automations still run the room; their changes are not people.
            if new.state == STATE_OFF:
                rt.shadow_ours = False
            return
        rt.ours = rt.shadow_ours = False
        rt.by_hand = new.state == STATE_ON
        if new.state == STATE_OFF:
            rt.blocked = True
            reason = "switched off by hand: stays off until the room has been empty"
        else:
            hold = self.manual_hold_min(area)
            rt.hold_until = dt_util.utcnow() + timedelta(minutes=hold)
            reason = f"changed by hand: hands off for {hold:g} min"
            b_new, b_old = new.attributes.get("brightness"), old.attributes.get("brightness")
            if old.state == STATE_ON and isinstance(b_new, (int, float)) and isinstance(b_old, (int, float)) \
                    and light in self.auto_on_lights(area):
                # turned up or down by hand while on: a hint for "set it to X %" (suggestions)
                self.takeover.correction(area, light, round(b_new * 100 / 255))
        self._decide(area, light, "hold", [light], reason)

    def _own(self, light: str, new: State, old: State | None = None) -> bool:
        """Our own command (or a late report of it, e.g. a Zigbee group or transition).

        A bulb on its way to a mood's level reports for many seconds (Matter: 6 s and more); Home Assistant ties a
        report to the command only for the first 5. Those after it belong to the command too while nobody is behind
        them and the brightness is no further from what we asked for - else the bulb itself ended the mood."""
        ctx, rt = new.context, self.lights[light]
        if ctx.id in self._ctx or (ctx.parent_id and ctx.parent_id in self._ctx):
            return True
        since = time.monotonic() - rt.sent_at
        if new.state != rt.sent_state:
            return False
        if since < OWN_ECHO_SECONDS:
            return True
        if old is None or old.state != new.state or ctx.user_id or ctx.parent_id \
                or since > LATE_ECHO_SECONDS + float(rt.sent_data.get("transition") or 0):
            return False
        goal = rt.sent_data.get("brightness")
        if goal is None and "brightness_pct" in rt.sent_data:
            goal = rt.sent_data["brightness_pct"] * 2.55
        now, was = new.attributes.get("brightness"), old.attributes.get("brightness")
        if goal is None or not isinstance(now, (int, float)) or not isinstance(was, (int, float)):
            return goal is None and now == was
        return abs(now - goal) <= max(abs(was - goal), 5)

    @staticmethod
    def _meaningful(old: State, new: State) -> bool:
        if old.state != new.state:
            return True
        a, b = old.attributes, new.attributes
        if abs((a.get("brightness") or 0) - (b.get("brightness") or 0)) > 5:
            return True
        if abs((a.get("color_temp_kelvin") or 0) - (b.get("color_temp_kelvin") or 0)) > 100:
            return True
        return a.get("hs_color") != b.get("hs_color") and b.get("color_mode") == "hs"

    # ---------- moods and the card: explicit actions by a person ----------
    #
    # Everything here is something a person asked for (a mood button, the select, an action, the card's sliders).
    # That is allowed in shadow mode too: shadow only means Glow Pilot doesn't act on its own.

    def area_or_raise(self, area_id: str) -> Area:
        if not (area := self.light_areas.get(area_id)):
            raise ServiceValidationError(f"No area with lights called {area_id!r}")
        return area

    def _light_attrs(self, area: Area) -> dict[str, dict[str, Any]]:
        return {light: dict(st.attributes) for light in area.lights
                if (st := self.hass.states.get(light)) and st.state not in _BAD}

    def _mood_keeps_on(self, area: Area) -> str | None:
        """A Film or Cosy mood while a media player in the room plays: the media player, else None."""
        mood = moods.BUILTIN.get(self.active_mood.get(area.area_id, ""))
        if not mood or not mood.keeps_on_with_media:
            return None
        return next((m for m in area.media if (st := self.hass.states.get(m)) and st.state == "playing"), None)

    def _end_mood(self, area_id: str) -> None:
        if self.active_mood.pop(area_id, None) is not None:
            self.store.async_delay_save(self._store_data, 5)
            self._notify()

    def mood_fits(self, area_id: str, key: str) -> bool:
        """The built-in mood fits this room by itself: its kind, a TV in it, the month."""
        area = self.disc.areas.get(area_id) if self.disc else None
        has_tv = area_id in self.routines.tvs.values()
        return moods.fits(key, area.room if area else "", has_tv, dt_util.now().month)

    def mood_visible(self, area_id: str, key: str) -> bool:
        """Offered in the room: the owner's choice, else what fits the room."""
        chosen = self.mood_shown.get(area_id, {}).get(key)
        return chosen if chosen is not None else self.mood_fits(area_id, key)

    def builtin_moods(self, area_id: str) -> list[str]:
        """The built-in moods offered in the room - and the one it is in now, so the select can always show it."""
        active = self.active_mood.get(area_id)
        return [k for k in moods.BUILTIN if self.mood_visible(area_id, k) or k == active]

    def mood_options(self, area_id: str) -> list[str]:
        return [moods.NONE, *self.builtin_moods(area_id), *sorted(self.own_moods.get(area_id, {}), key=str.casefold)]

    async def async_set_mood_shown(self, area_id: str, mood: str, shown: bool | None) -> None:
        """Show or hide a built-in mood in a room; None: back to what fits the room by itself."""
        self.area_or_raise(area_id)
        if mood not in moods.BUILTIN:
            raise ServiceValidationError(f"{mood!r} is not a built-in mood")
        chosen = self.mood_shown.setdefault(area_id, {})
        if shown is None or shown == self.mood_fits(area_id, mood):
            chosen.pop(mood, None)  # the same as by itself: it follows the room again (a TV, December)
        else:
            chosen[mood] = shown
        if not chosen:
            self.mood_shown.pop(area_id, None)
        await self.store.async_save(self._store_data())
        self._notify()

    def film_plan(self, area: Area, attrs: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]] | None:
        """Film the way the owner's TV evening does it in this room (their lights and levels), else None."""
        learned = {x: d for light, d in self.extra.film.items()
                   for x in self.disc.groups.get(light, [light]) if x in area.lights}
        if not learned:
            return None
        plan: dict[str, dict[str, Any]] = {}
        for light, data in learned.items():
            if light not in attrs:
                continue
            caps = circadian.capabilities(attrs[light])
            out: dict[str, Any] = {}
            if "brightness" in caps and "brightness_pct" in data:
                out["brightness_pct"] = data["brightness_pct"]
            if "color" in caps:
                for k in ("rgb_color", "hs_color", "xy_color", "color_name"):
                    if k in data:
                        out[k] = data[k]
                        break
            if not any(k in out for k in ("rgb_color", "hs_color", "xy_color", "color_name")) \
                    and "color_temp_kelvin" in data:
                out.update(moods.white(int(data["color_temp_kelvin"]), caps, attrs[light]))
            if moods.transition_ok(attrs[light]):
                out["transition"] = moods.TRANSITION_S
            plan[light] = out
        return plan or None

    @callback
    def apply_mood(self, area_id: str, wanted: str, by: str = "you", lights: list[str] | None = None) -> str:
        """Apply a built-in or own mood (explicit user action, also in shadow mode). Returns the mood's key.

        by: you (a person: the select, an action, a scene, Assist), button, or tv (the TV routine).
        lights: only these lamps now - the room's own mood stays, and nothing is remembered about the mood.
        """
        area = self.area_or_raise(area_id)
        if wanted.strip().casefold() == moods.NONE:
            self._end_mood(area_id)
            for light in area.lights:
                self.lamp_mood.pop(light, None)
            return moods.NONE
        own = self.own_moods.get(area_id, {})
        found = moods.find(wanted, own)
        if not found:
            raise ServiceValidationError(f"No mood called {wanted!r} in {area.name}")
        key, built_in = found
        attrs = self._light_attrs(area)
        if built_in and key == "film" and (learned_film := self.film_plan(area, attrs)):
            # The owner's TV evening for the lights that can't show a colour; colour lights get the film colours
            # (the learned evening was made before those bulbs could do colour)
            # Only the lights the owner's evening uses; the rest of the room is left as it is
            built = moods.builtin_payloads(moods.BUILTIN[key], {x: attrs[x] for x in learned_film if x in attrs})
            plan: dict[str, dict[str, Any] | None] = {
                x: (built[x] if "color" in circadian.capabilities(attrs.get(x, {})) else d) for x, d in learned_film.items()}
        elif built_in and key == moods.AUTO:
            # Every light of the room as the light outside says now; _drift keeps it following
            self._auto_lux.pop(area_id, None)
            t = self.auto_target(area)
            plan = {x: circadian.payload(t, a) for x, a in attrs.items()}
        elif built_in:
            plan = dict(moods.builtin_payloads(moods.BUILTIN[key], attrs))
        else:
            plan = moods.own_payloads(own[key], attrs)
        if built_in and (look := self.mood_looks.get(area_id, {}).get(key)):
            # The owner's own version of it; a lamp that wasn't there when they saved it keeps the built-in look
            plan = {**plan, **moods.own_payloads(look, attrs)}
        part = lights is not None
        if part:
            plan = {x: d for x, d in plan.items() if x in lights}
            if not plan:
                raise ServiceValidationError(f"None of these lamps in {area.name} can be reached")
        control = self.is_control(area_id)
        self._cancel_warning_quietly(area_id)
        self.signals.forget(area_id)  # the mood's own colour replaces a price tint or a pulse
        for light, data in plan.items():
            rt = self.lights.setdefault(light, LightRT())
            rt.hold_until, rt.blocked = None, False  # the mood replaces any manual hold
            if data is None:
                self._send("turn_off", {"entity_id": [light]}, [light], STATE_OFF)
                rt.ours = rt.shadow_ours = False
                continue
            # One call per light: each gets exactly what it can show.
            self._send("turn_on", {"entity_id": [light], **data}, [light], STATE_ON)
            # Lights in a mood still go off when the room is empty (timeout), so they count as switched on by us.
            if control:
                rt.ours = True
            else:
                rt.shadow_ours = True
        for light in (plan if part else area.lights):
            self.lamp_mood.pop(light, None)
            if part:
                self.lamp_mood[light] = key
        if part and set(self._light_attrs(area)) <= set(lights or []):
            part = False  # every lamp there is: the whole room
            for light in area.lights:
                self.lamp_mood.pop(light, None)
        if not part:
            self.active_mood[area_id] = key
        if by in ("you", "button"):
            self.routines.mood_by_person_at[area_id] = dt_util.utcnow()
            self.routines.film.pop(area_id, None)  # a person's mood: the TV no longer brings the room back
        self.hass.async_create_task(self.store.async_save(self._store_data()))  # survives a restart
        self._decide(area, "mood", "turn_on", sorted(light for light, d in plan.items() if d is not None),
                     f"mood {key} (by {by})", mood=key)
        self._maybe_start_timer(area)
        return key

    def _cancel_warning_quietly(self, area_id: str) -> None:
        if cancel := self._warn_timers.pop(area_id, None):
            cancel()
        self._warn.pop(area_id, None)

    # ---------- the light test: what the room's sensor sees of its own lamps ----------
    #
    # Off, then 50 and 100 %, reading the room's lux sensor after each step, then everything back as it was.
    # The readings are the sensor's own scale: a sensor in a corner that sees little counts as much as a good one.

    TEST_STEPS = (0, 50, 100)
    TEST_SETTLE_S = 6  # a transition and the first report
    TEST_WAIT_S = 360  # many sensors report only every 5 minutes: wait for a fresh reading, at most 6 minutes

    def start_light_test(self, area_id: str) -> None:
        area = self.area_or_raise(area_id)
        s = self.settings(area)
        if not s["lux_sensors"]:
            raise ServiceValidationError(f"{area.name} has no light sensor")
        if area_id in self.testing:
            raise ServiceValidationError(f"The light test in {area.name} is already running")
        if (elevation := self._elevation()) is not None and elevation > -3:
            raise ServiceValidationError("too_bright")
        self.test_errors.pop(area_id, None)
        self.testing[area_id] = {"pct": None, "step": 0, "of": len(self.TEST_STEPS)}
        self._notify()
        self.hass.async_create_background_task(self._light_test(area, s), f"glow_pilot light test {area_id}")

    async def _light_test(self, area: Area, s: dict[str, Any]) -> None:
        a_id = area.area_id
        before = {x: self.hass.states.get(x) for x in area.lights}
        lights = [x for x, st in before.items() if st is not None and st.state not in _BAD]
        points: dict[str, float] = {}
        try:
            for i, pct in enumerate(self.TEST_STEPS):
                self.testing[a_id] = {"pct": pct, "step": i + 1, "of": len(self.TEST_STEPS), "waiting": True}
                self._notify()
                sent = dt_util.utcnow()
                if pct == 0:
                    self._send("turn_off", {"entity_id": lights, "transition": 0}, lights, STATE_OFF)
                else:
                    self._send("turn_on", {"entity_id": lights, "brightness_pct": pct, "transition": 0}, lights, STATE_ON)
                lux, fresh = await self._fresh_lux(s, sent)
                if not self._test_kept(lights, pct):
                    self.test_errors[a_id] = "changed"
                    return
                if lux is None:
                    self.test_errors[a_id] = "no_reading"
                    return
                # A sensor that didn't report kept its old reading: that says nothing about this step. Off is
                # still good when the lights were off already when it last reported.
                if fresh or (pct == 0 and self._off_since_report(before, s)):
                    points[str(pct)] = round(lux, 1)
            if "0" not in points or len(points) < 2:
                self.test_errors[a_id] = "no_reading"
                return
            self.light_tests[a_id] = {"time": dt_util.now().isoformat(timespec="minutes"), "points": points}
            dark = points["0"]
            self.lamp_points[a_id] = {"points": {}}  # a new test starts the scale afresh
            for p, v in points.items():
                if p != "0":
                    self._lamp_point(a_id, int(p), v - dark, dark, weight=1.0)
                    self._set_point(a_id, lights, int(p), v - dark, weight=1.0)
            await self.store.async_save(self._store_data())
            seen = not self.sensor_blind(area)
            self._decide(area, "light_test", "skip", lights,
                         f"light test: {points}" + ("" if seen else " – the sensor can't see the lamps, the sun alone"))
        except Exception:  # noqa: BLE001 - the lights are put back whatever happened
            _LOGGER.exception("Light test in %s failed", area.name)
            self.test_errors[a_id] = "failed"
        finally:
            self._restore_lights(before)
            self.testing.pop(a_id, None)
            self._notify()

    def _off_since_report(self, before: dict[str, State | None], s: dict[str, Any]) -> bool:
        """Every light was off already before the sensor's last report."""
        reported = [st.last_updated for e in s["lux_sensors"] if (st := self.hass.states.get(e))]
        if not reported:
            return False
        return all(st is None or st.state != STATE_ON and st.last_changed <= max(reported) for st in before.values())

    async def _fresh_lux(self, s: dict[str, Any], sent: datetime) -> tuple[float | None, bool]:
        """The sensor's reading, and whether it reported after the step (else the old reading after the wait)."""
        await asyncio.sleep(self.TEST_SETTLE_S)
        waited = self.TEST_SETTLE_S
        while waited < self.TEST_WAIT_S:
            states = [self.hass.states.get(e) for e in s["lux_sensors"]]
            if any(st is not None and getattr(st, "last_reported", st.last_updated) > sent + timedelta(seconds=2)
                   for st in states):
                await asyncio.sleep(2)  # a second report often follows the first
                return self._lux(s), True
            await asyncio.sleep(5)
            waited += 5
        return self._lux(s), False

    def _test_kept(self, lights: list[str], pct: int) -> bool:
        """Nobody changed the lights during the step (a switch, an automation)."""
        for x in lights:
            st = self.hass.states.get(x)
            if st is None or st.state in _BAD:
                continue
            if pct == 0 and st.state != STATE_OFF:
                return False
            if pct and st.state != STATE_ON:
                return False
            b = st.attributes.get("brightness")
            if pct and isinstance(b, (int, float)) and abs(b / 255 * 100 - pct) > 12:
                return False
        return True

    def _restore_lights(self, before: dict[str, State | None]) -> None:
        for x, st in before.items():
            if st is None or st.state in _BAD:
                continue
            if st.state != STATE_ON:
                self._send("turn_off", {"entity_id": [x]}, [x], STATE_OFF)
                continue
            a = st.attributes
            data: dict[str, Any] = {"entity_id": [x]}
            if isinstance(a.get("brightness"), (int, float)):
                data["brightness"] = a["brightness"]
            if a.get("color_mode") == "color_temp" and a.get("color_temp_kelvin"):
                data["color_temp_kelvin"] = a["color_temp_kelvin"]
            elif a.get("hs_color") and a.get("color_mode") in ("hs", "xy", "rgb", "rgbw", "rgbww"):
                data["hs_color"] = a["hs_color"]
            self._send("turn_on", data, [x], STATE_ON)

    async def async_save_mood(self, area_id: str, name: str) -> str:
        area = self.area_or_raise(area_id)
        name = " ".join(name.split())
        if not name or len(name) > moods.MAX_NAME:
            raise ServiceValidationError(f"A mood name needs 1–{moods.MAX_NAME} characters")
        built = moods.find(name, {})
        if name.casefold() == moods.NONE or (built and built[0] == moods.AUTO):
            raise ServiceValidationError(f"{name!r} can't be saved: pick another name")
        states = {light: (st.state, dict(st.attributes)) for light in area.lights if (st := self.hass.states.get(light))}
        snap = moods.snapshot(states)
        if not snap:
            raise ServiceValidationError(f"No lights in {area.name} to save")
        for light in area.lights:
            self.lamp_mood.pop(light, None)
        if built:
            # "Cosy" the way the room looks now: the owner's own version, until they ask for the original again
            self.mood_looks.setdefault(area_id, {})[built[0]] = snap
            self.active_mood[area_id] = built[0]
            await self.store.async_save(self._store_data())
            self._notify()
            return built[0]
        own = self.own_moods.setdefault(area_id, {})
        for old in [n for n in own if n.casefold() == name.casefold()]:
            del own[old]  # same name, other case: replace
        own[name] = snap
        self.active_mood[area_id] = name  # the room looks like this mood right now
        await self.store.async_save(self._store_data())
        self._notify()
        return name

    async def async_delete_mood(self, area_id: str, name: str) -> None:
        area = self.area_or_raise(area_id)
        own = self.own_moods.get(area_id, {})
        found = moods.find(name, own)
        if found and found[1] and found[0] in self.mood_looks.get(area_id, {}):
            del self.mood_looks[area_id][found[0]]  # back to the original
            if self.active_mood.get(area_id) == found[0]:
                self.active_mood.pop(area_id)
            await self.store.async_save(self._store_data())
            self._notify()
            return
        if not found or found[1]:
            raise ServiceValidationError(f"No own mood called {name!r} in {area.name}")
        del own[found[0]]
        if not own:
            self.own_moods.pop(area_id, None)
        if self.active_mood.get(area_id) == found[0]:
            self.active_mood.pop(area_id)
        await self.store.async_save(self._store_data())
        self._notify()

    async def async_rename_mood(self, area_id: str, name: str, new_name: str) -> str:
        """Give one of the room's own moods another name. Returns the new name."""
        area = self.area_or_raise(area_id)
        own = self.own_moods.get(area_id, {})
        found = moods.find(name, own)
        if not found or found[1]:
            raise ServiceValidationError(f"No own mood called {name!r} in {area.name}")
        old = found[0]
        new = " ".join(new_name.split())
        if not new or len(new) > moods.MAX_NAME:
            raise ServiceValidationError(f"A mood name needs 1–{moods.MAX_NAME} characters")
        if moods.clash(new):
            raise ServiceValidationError(f"{new!r} is a built-in mood: pick another name")
        if any(n.casefold() == new.casefold() and n != old for n in own):
            raise ServiceValidationError(f"{area.name} already has a mood called {new!r}")
        # Same place in the dict is not needed: the moods are listed sorted by name.
        own[new] = own.pop(old)
        if self.active_mood.get(area_id) == old:
            self.active_mood[area_id] = new
        await self.store.async_save(self._store_data())
        self._notify()
        return new

    @callback
    def set_room(self, area_id: str, *, on: bool | None = None, brightness_pct: int | None = None,
                 kelvin: int | None = None, lights: list[str] | None = None) -> None:
        """The card's room toggle and sliders: an explicit action, also in shadow mode, with a manual hold.

        lights: only these lamps; Automatic then goes on for the others."""
        area = self.area_or_raise(area_id)
        attrs = {x: a for x, a in self._light_attrs(area).items() if lights is None or x in lights}
        if lights is not None and not attrs:
            raise ServiceValidationError(f"None of these lamps in {area.name} can be reached")
        lit = [light for light in attrs if self.hass.states.get(light).state == STATE_ON]  # type: ignore[union-attr]
        self._cancel_warning_quietly(area_id)
        for light in attrs:
            self.lamp_mood.pop(light, None)
        if lights is None or self.active_mood.get(area_id) != moods.AUTO:
            self._end_mood(area_id)
        self.signals.forget(area_id)
        if on is False or brightness_pct == 0:
            targets = sorted(attrs)
            self._send("turn_off", {"entity_id": targets}, targets, STATE_OFF)
            for light in targets:
                rt = self.lights[light]
                rt.ours = rt.shadow_ours = False
                rt.blocked = True  # like switching off by hand: stays off until the room has been empty
            self._decide(area, "card", "turn_off", targets, "switched off by you")
            return
        targets = lit if lit and lights is None else sorted(attrs)
        base: circadian.Target | None = None
        if on and not lit and brightness_pct is None and kelvin is None:
            s = self.settings(area)
            base = self.room_target(area, s=s)
        for light in targets:
            a = attrs[light]
            caps = circadian.capabilities(a)
            data: dict[str, Any] = {}
            if base is not None:
                data = circadian.payload(base, a)
            if brightness_pct is not None and "brightness" in caps:
                data["brightness_pct"] = max(1, min(100, int(brightness_pct)))
            if kelvin is not None and ("color_temp" in caps or "color" in caps):
                data.update(moods.white(int(kelvin), caps, a))
            if moods.transition_ok(a):
                data["transition"] = 1
            self._send("turn_on", {"entity_id": [light], **data}, [light], STATE_ON)
        until = dt_util.utcnow() + timedelta(minutes=MANUAL_HOLD_MIN)
        for light in targets:
            rt = self.lights[light]
            rt.ours = rt.shadow_ours = rt.blocked = False
            rt.by_hand, rt.hold_until = True, until
        what = ", ".join(x for x in (
            "on" if on else "", f"{brightness_pct} %" if brightness_pct is not None else "",
            f"{kelvin} K" if kelvin is not None else "") if x)
        self._decide(area, "card", "hold", targets, f"set by you ({what}): hands off for {MANUAL_HOLD_MIN} min")

    def room_payload(self, area: Area, language: str, entity_ids: dict[str, str]) -> dict[str, Any]:
        lights = []
        for light in area.lights:
            st = self.hass.states.get(light)
            a = dict(st.attributes) if st else {}
            lights.append({
                "entity_id": light, "name": a.get("friendly_name", light),
                "caps": sorted(circadian.capabilities(a)) if st else area.caps.get(light, ["onoff"]),
                "min_kelvin": a.get("min_color_temp_kelvin"), "max_kelvin": a.get("max_color_temp_kelvin"),
                "effects": [x for x in (a.get("effect_list") or []) if str(x).strip().lower() not in NO_EFFECT][:40],
                "away": not st or st.state in _BAD,
            })
        # The lamps as the owner thinks of them: a light group (the ceiling's four bulbs) as one, bulbs in no group
        # on their own - picking a group for a mood picks its bulbs
        gid = {g: [m for m in mem if m in area.lights] for g, mem in (self.disc.groups if self.disc else {}).items()}
        gid = {g: m for g, m in gid.items() if m and (self.disc.area_of.get(g) == area.area_id or len(m) == len(self.disc.groups[g]))}
        shown = set()
        lamps = []
        for g in sorted(gid, key=lambda x: -len(gid[x])):
            if set(gid[g]) & shown:
                continue  # a bulb in two groups: the bigger group stands for it
            st = self.hass.states.get(g)
            a = dict(st.attributes) if st else {}
            shown |= set(gid[g])
            lamps.append({"entity_id": g, "name": a.get("friendly_name", g), "members": gid[g],
                          "caps": sorted(circadian.capabilities(a)) if st else ["onoff"],
                          "min_kelvin": a.get("min_color_temp_kelvin"), "max_kelvin": a.get("max_color_temp_kelvin"),
                          "effects": [x for x in (a.get("effect_list") or []) if str(x).strip().lower() not in NO_EFFECT][:40],
                          "away": not st or st.state in _BAD})
        lamps += [{**x, "members": [x["entity_id"]]} for x in lights if x["entity_id"] not in shown]
        for x in lamps:
            x["gone"] = x["away"] and all(self._long_away(m) for m in x["members"])
        lamps.sort(key=lambda x: str(x["name"]).casefold())
        kel = [x for x in lights if "color_temp" in x["caps"]]
        built = [{"key": k, "name": moods.name_of(k, language), "icon": moods.BUILTIN[k].icon,
                  "accent": moods.BUILTIN[k].accent, "own": False} for k in self.builtin_moods(area.area_id)]
        own = [{"key": n, "name": n, "icon": moods.OWN_ICON, "accent": moods.OWN_ACCENT, "own": True}
               for n in sorted(self.own_moods.get(area.area_id, {}), key=str.casefold)]
        return {
            "area_id": area.area_id, "name": area.name, "room_type": area.room,
            "mode": "control" if self.is_control(area.area_id) else "shadow",
            "lights": lights,
            "lamps": lamps,
            "has_brightness": any("brightness" in x["caps"] for x in lights),
            "has_kelvin": bool(kel),
            "min_kelvin": min((x["min_kelvin"] or 2000 for x in kel), default=2000),
            "max_kelvin": max((x["max_kelvin"] or 6500 for x in kel), default=6500),
            "mood": self.active_mood.get(area.area_id),
            "moods": built + own,
            "changed_moods": sorted(self.mood_looks.get(area.area_id, {})),
            "lamp_moods": {x: self.lamp_mood[x] for x in area.lights if x in self.lamp_mood},
            "mood_entity": entity_ids.get(f"{area.area_id}_mood"),
            "control_entity": entity_ids.get(f"{area.area_id}_control"),
        }

    # ---------- output ----------

    def switch_light(self, switch: str) -> str | None:
        """The light Home Assistant's "change device type" helper (switch_as_x) made of this switch, if any."""
        reg = er.async_get(self.hass)
        for entry in self.hass.config_entries.async_entries("switch_as_x"):
            if entry.options.get("entity_id") in (switch, (reg.async_get(switch).id if reg.async_get(switch) else None)):
                return next((e.entity_id for e in er.async_entries_for_config_entry(reg, entry.entry_id)
                             if e.domain == "light"), None)
        return None

    def _send(self, service: str, data: dict[str, Any], lights: list[str], expect: str) -> None:
        if switches := [x for x in lights if x.startswith("switch.")]:
            # A lamp on a plug kept as a switch: on or off only
            rest = [x for x in lights if x not in switches]
            ctx = Context()
            self._ctx.append(ctx.id)
            for x in switches:
                self.lights.setdefault(x, LightRT())
                self.lights[x].sent_at, self.lights[x].sent_state = time.monotonic(), expect
            self.hass.async_create_task(self.hass.services.async_call(
                "switch", service if service in ("turn_on", "turn_off") else "toggle",
                {"entity_id": switches}, blocking=False, context=ctx))
            if not rest:
                return
            lights = rest
            data = {**data, "entity_id": rest}
        if service == "turn_on" and COLOUR_KEYS & set(data):
            # A lamp running an effect (Twinkly, WLED): a colour would stop it - only its brightness is set
            fx = [x for x in lights if (st := self.hass.states.get(x)) and effect_on(st.attributes)]
            if fx:
                rest = [x for x in lights if x not in fx]
                ids = data.get("entity_id")
                if rest:
                    self._send(service, {**data, "entity_id": rest if isinstance(ids, list) else rest[0]}, rest, expect)
                lights = fx
                data = {**{k: v for k, v in data.items() if k not in COLOUR_KEYS}, "entity_id": fx}
                if not any(k.startswith("brightness") for k in data) and all(
                        (st := self.hass.states.get(x)) and st.state == STATE_ON for x in fx):
                    return  # only a colour for a lamp already on with its effect: nothing to send
        ctx = Context()
        self._ctx.append(ctx.id)
        now = time.monotonic()
        for light in lights:
            self.lights[light].sent_at, self.lights[light].sent_state = now, expect
            self.lights[light].sent_data = {k: v for k, v in data.items() if k != "entity_id"}
        self.hass.async_create_task(
            self.hass.services.async_call("light", service, data, blocking=False, context=ctx)
        )
        self.store.async_delay_save(self._store_data, 5)

    def _decide(self, area: Area, trigger: str, action: str, targets: list[str], reason: str, **extra: Any) -> None:
        mode = "control" if self.is_control(area.area_id) else "shadow"
        rec = {"time": dt_util.now().isoformat(timespec="seconds"), "trigger": trigger, "action": action,
               "targets": targets, "reason": reason, "mode": mode, **extra}
        self.decisions[area.area_id] = rec
        if action not in ("signal", "button"):
            self._motion_decision[area.area_id] = rec
        self.counts[action] = self.counts.get(action, 0) + 1
        _LOGGER.debug("%s (%s): %s", area.name, mode, rec)
        self._notify()

    def _notify(self) -> None:
        async_dispatcher_send(self.hass, SIGNAL_UPDATE)

    def summary(self) -> dict[str, Any]:
        areas = self.light_areas
        now = dt_util.utcnow()
        return {
            "areas": len(areas),
            "control": sorted(areas[a].name for a in areas if a in self.control),
            "shadow": sorted(areas[a].name for a in areas if a not in self.control),
            "lights": sum(len(a.lights) for a in areas.values()),
            "motion_sensors": len({m for a in areas.values() for m in self.motion_of(a)}),
            "areas_without_motion": sorted(a.name for a in areas.values() if not self.motion_of(a)),
            "unassigned_lights": self.disc.unassigned_lights,
            "held_lights": sorted(e for e, rt in self.lights.items() if rt.hold_until and rt.hold_until > now),
            "decisions": dict(self.counts),
            "signals": self.signals.sources(),
            "buttons": self.buttons.summary(),
            "smoke_sensors": self.routines.smoke,
            "smoke_alarm_light": self.routines.smoke_light,
            "tvs": sorted(self.routines.tvs),
        }
