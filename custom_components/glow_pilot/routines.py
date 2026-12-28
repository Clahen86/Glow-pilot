"""Routines per room: the TV evening, a good-night fade, a wake-up light, lights while away and the smoke alarm.

All but the smoke alarm follow the room's mode: in control mode they act, in shadow mode they are only logged.
The smoke alarm light acts in every mode (safety), as long as the house-wide switch for it is on (default on).
"""

from __future__ import annotations

import random
from collections.abc import Callable
from datetime import datetime, time as dtime, timedelta
from typing import TYPE_CHECKING, Any

from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import State, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_call_later
from homeassistant.util import dt as dt_util

from . import circadian, learn, moods
from .const import KITCHEN, LIVING

if TYPE_CHECKING:
    from .discovery import Area
    from .engine import Engine

TV_ON = ("on", "playing")
TV_MOOD_QUIET_MIN = 30  # a mood set by a person this recently: the TV leaves it alone
TV_OFF_AFTER_S = 120  # the TV must be off this long before the room goes back
TV_EVENING_HOUR = 17
WAKE_MIN = 20
WAKE_START_PCT = 1
WAKE_START_K = 2200
AWAY_ON_MIN = (20, 60)
AWAY_GAP_MIN = (5, 30)
AWAY_UNTIL = 23.5  # 23:30
SMOKE_BLINKS = 3
SMOKE_BLINK_S = 1
DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
_BAD = (STATE_UNAVAILABLE, STATE_UNKNOWN)


def wake_level(minute: float, goal_pct: int, goal_k: int) -> tuple[int, int]:
    """Sunrise: from 1 % warm to the goal over WAKE_MIN minutes (brightness eases in, slow at first)."""
    f = min(1.0, max(0.0, minute / WAKE_MIN))
    pct = round(WAKE_START_PCT + (goal_pct - WAKE_START_PCT) * f * f)
    kelvin = round(WAKE_START_K + (goal_k - WAKE_START_K) * f)
    return max(1, pct), kelvin


def fade_level(elapsed_s: float, fade_s: float, start_pct: int, goal_pct: int) -> int:
    f = min(1.0, max(0.0, elapsed_s / fade_s)) if fade_s > 0 else 1.0
    return max(1, round(start_pct + (goal_pct - start_pct) * f))


_RESTORE_COLOUR = {"color_temp": "color_temp_kelvin", "hs": "hs_color", "xy": "xy_color", "rgb": "rgb_color",
                   "rgbw": "rgbw_color", "rgbww": "rgbww_color"}


def restore_data(attrs: dict[str, Any]) -> dict[str, Any]:
    """light.turn_on data that puts a light back as it was: brightness, its colour (in its own mode), its effect."""
    data: dict[str, Any] = {}
    if isinstance(b := attrs.get("brightness"), (int, float)):
        data["brightness"] = int(b)
    key = _RESTORE_COLOUR.get(str(attrs.get("color_mode")))
    if key and attrs.get(key) is not None:
        v = attrs[key]
        data[key] = list(v) if isinstance(v, (list, tuple)) else v
    if (fx := attrs.get("effect")) and str(fx).casefold() not in ("none", "off", "solid") \
            and fx in (attrs.get("effect_list") or []):
        data["effect"] = fx
    return data


class Routines:
    def __init__(self, engine: Engine) -> None:
        self.e = engine
        self.hass = engine.hass
        self.rng = random.Random()
        self.tvs: dict[str, str] = {}  # media player -> area
        self.smoke: list[str] = []
        self.smoke_light = True  # house-wide switch (stored)
        self.alarm = False  # smoke alarm light is on: nothing else touches the lights
        self.film: dict[str, dict[str, Any]] = {}  # area -> {"before_mood", "snapshot"} while TV film
        self._tv_off: dict[str, Callable[[], None]] = {}
        self.mood_by_person_at: dict[str, datetime] = {}  # area -> when a person last set a mood
        self.bedtime: dict[str, dict[str, Any]] = {}  # area -> learned fade (with the owner's changes)
        self.bedtime_learned: dict[str, dict[str, Any]] = {}  # area -> the fade as learned
        self.bedtime_set: dict[str, dict[str, Any]] = {}  # area -> {"on": bool, "start": "HH:MM"} (stored)
        self.away_lights = True  # house-wide switch for the away lights (stored)
        self._fading: dict[str, dict[str, Any]] = {}  # area -> running fade {"started", "from": {light: pct}}
        self.wakeup: dict[str, dict[str, Any]] = {}  # area -> {"time": "HH:MM", "days": [...]} (stored)
        self._waking: dict[str, datetime] = {}  # area -> when the sunrise started
        self.away: dict[str, Any] = {}  # {"light", "area", "until"} while a light is on for the empty house
        self._away_next: datetime | None = None
        self._blink: list[Callable[[], None]] = []
        self._before_alarm: dict[str, tuple[str, dict[str, Any], tuple[bool, bool, bool]]] = {}  # light -> how it was
        # Evening light: from a time on (the weekend may have its own) motion gives a dim colour, and the room may
        # go dark at a set time. Learned from the owner's automations, changed or switched on in the panel.
        self.evening_learned: dict[str, dict[str, Any]] = {}  # area -> as learned
        self.evening_set: dict[str, dict[str, Any]] = {}  # area -> the owner's changes (stored)
        self.evening: dict[str, dict[str, Any]] = {}  # area -> in use (learned + changes)

    # ---------- store ----------

    def load(self, data: dict[str, Any]) -> None:
        self.smoke_light = data.get("smoke_light", True) is not False
        self.wakeup = {a: v for a, v in (data.get("wakeup") or {}).items() if isinstance(v, dict)}
        self.bedtime_set = {a: v for a, v in (data.get("bedtime") or {}).items() if isinstance(v, dict)}
        self.evening_set = {a: v for a, v in (data.get("evening") or {}).items() if isinstance(v, dict)}
        self.away_lights = data.get("away_lights", True) is not False

    def store_data(self) -> dict[str, Any]:
        return {"smoke_light": self.smoke_light, "wakeup": self.wakeup, "bedtime": self.bedtime_set,
                "away_lights": self.away_lights, "evening": self.evening_set}

    # ---------- discovery ----------

    def refresh(self) -> None:
        self.tvs = {}
        for area in self.e.light_areas.values():
            for m in area.media:
                st = self.hass.states.get(m)
                ent = er.async_get(self.hass).async_get(m)
                dc = (ent.device_class or ent.original_device_class) if ent else None
                dc = dc or (st.attributes.get("device_class") if st else None)
                name = str(st.attributes.get("friendly_name", "")) if st else ""
                if dc == "tv" or learn.is_tv(m) or learn.is_tv("media_player." + name.casefold().replace(" ", "_")):
                    self.tvs[m] = area.area_id
        reg = er.async_get(self.hass)
        self.smoke = sorted(
            e.entity_id for e in reg.entities.values()
            if e.domain == "binary_sensor" and not e.disabled_by
            and ((e.device_class or e.original_device_class) == "smoke"
                 or ((st := self.hass.states.get(e.entity_id)) and st.attributes.get("device_class") == "smoke")))
        self.bedtime_learned = {}
        for fade in self.e.extra.bedtime:
            lights = [x for x in fade["lights"] if x in self.e._light_area]
            if not lights:
                continue
            area_id = self.e._light_area[lights[0]]
            self.bedtime_learned[area_id] = {**fade, "lights": lights}
        self.evening_learned = {}
        for ev in self.e.extra.evening:
            lights = [x for x in ev["lights"] if x in self.e._light_area]
            if lights:
                self.evening_learned.setdefault(self.e._light_area[lights[0]], {**ev, "lights": lights})
        self._apply_bedtime_set()
        self._apply_evening_set()

    def _apply_bedtime_set(self) -> None:
        """The learned fades with the owner's changes: switched off, or moved to another time (same length)."""
        self.bedtime = {}
        for area_id, fade in self.bedtime_learned.items():
            own = self.bedtime_set.get(area_id) or {}
            fade = dict(fade)
            length = (fade["off"] - fade["start"]) % 24
            if start := own.get("start"):
                try:
                    new = circadian.parse_hhmm(start)
                except ValueError:
                    new = fade["start"]
                fade["off"] = (new + length) % 24
                fade["start"] = new
            we = own.get("we_start")
            if we is None and fade.get("we_start") is not None:  # learned for the weekend, moved like the week
                we = circadian.hhmm(fade["we_start"])
            fade.pop("we_start", None)
            fade.pop("we_off", None)
            if we:
                try:
                    fade["we_start"] = circadian.parse_hhmm(we)
                    fade["we_off"] = (fade["we_start"] + length) % 24
                except ValueError:
                    pass
            fade["enabled"] = own.get("on", True) is not False
            self.bedtime[area_id] = fade

    def entities(self) -> list[str]:
        return [*self.tvs, *self.smoke, "zone.home", *self._persons()]

    def _persons(self) -> list[str]:
        return [st.entity_id for st in self.hass.states.async_all("person")]

    # ---------- shared ----------

    def anyone_home(self) -> bool:
        zone = self.hass.states.get("zone.home")
        if zone is not None:
            try:
                return int(float(zone.state)) > 0
            except ValueError:
                pass
        persons = [st for st in self.hass.states.async_all("person")]
        if not persons:
            return True  # nobody known: assume home (never act as if the house were empty)
        return any(st.state == "home" for st in persons)

    def _log(self, area: Area, trigger: str, action: str, targets: list[str], reason: str, acted: bool,
             **extra: Any) -> None:
        self.e._decide(area, trigger, action, targets, reason if acted else f"would: {reason}", routine_acts=acted,
                       **extra)

    def area_info(self, area_id: str) -> dict[str, Any]:
        out: dict[str, Any] = {}
        if w := self.wakeup.get(area_id):
            out["wakeup"] = w
        if b := self.bedtime.get(area_id):
            out["bedtime"] = {"start": circadian.hhmm(b["start"]), "fade_min": round(b["fade_s"] / 60),
                              "off": circadian.hhmm(b["off"]), "pct": b["pct"], "from": b["alias"]}
            if not b["enabled"]:
                out["bedtime"]["enabled"] = False
            if b.get("we_start") is not None:
                out["bedtime"]["weekend"] = circadian.hhmm(b["we_start"])
        if (ev := self.evening.get(area_id)) and ev["enabled"]:
            out["evening"] = self.evening_info(ev)
        if tvs := [m for m, a in self.tvs.items() if a == area_id]:
            out["tv"] = tvs
        return out

    # ---------- state changes ----------

    @callback
    def state_changed(self, eid: str, old: State | None, new: State | None) -> None:
        if eid in self.tvs:
            self._tv_changed(eid, old, new)
        if eid in self.smoke and new and new.state == STATE_ON and (not old or old.state != STATE_ON):
            self.smoke_on(eid)
        elif eid in self.smoke and new and new.state == STATE_OFF:
            self.smoke_clear()
        if (eid == "zone.home" or eid.startswith("person.")) and self.away and self.anyone_home():
            self._away_stop("someone came home")

    # ---------- TV ----------

    def _evening(self, now: datetime) -> bool:
        sun = self.hass.states.get("sun.sun")
        down = bool(sun and sun.state == "below_horizon")
        return now.hour >= TV_EVENING_HOUR or now.hour < 3 or (now.hour >= 12 and down)

    def _tv_changed(self, eid: str, old: State | None, new: State | None) -> None:
        area_id = self.tvs[eid]
        area = self.e.light_areas.get(area_id)
        if not area or not new or new.state in _BAD:
            return
        was = bool(old and old.state in TV_ON)
        now_on = new.state in TV_ON
        if now_on and not was:
            if cancel := self._tv_off.pop(area_id, None):
                cancel()
                return  # back on within the wait: still the same film
            self._tv_start(area, eid)
        elif was and not now_on and area_id in self.film:
            # the owner's own wait (set per room in the panel), else 2 minutes
            wait = self.e.value(area, "tv_off_min")
            wait_s = float(wait) * 60 if isinstance(wait, (int, float)) else TV_OFF_AFTER_S
            self._tv_off[area_id] = async_call_later(
                self.hass, wait_s, callback(lambda _now, a=area_id, m=eid: self._tv_end(a, m)))
        elif was and not now_on:
            self.e.tv_went_off(area)

    def _tv_start(self, area: Area, tv: str) -> None:
        now = dt_util.now()
        if self.alarm or not self._evening(now):
            return
        if win := (self.e.extra.tv_times or {}).get("window"):
            # the owner's TV automation only lights up within its hours (17:59–23:59)
            h, (a, b) = now.hour + now.minute / 60, win
            if not ((h >= a or h < b) if a > b else (a <= h < b)):
                return
        set_at = self.mood_by_person_at.get(area.area_id)
        if set_at and dt_util.utcnow() - set_at < timedelta(minutes=TV_MOOD_QUIET_MIN):
            self._log(area, tv, "skip", [], "TV on, but you set a mood less than 30 min ago", True)
            return
        if self.e.active_mood.get(area.area_id) == "film":
            return
        acted = self.e.is_control(area.area_id)
        if not acted:
            self._log(area, tv, "turn_on", list(area.lights), "TV on in the evening: Film", False, mood="film")
            return
        states = {x: (st.state, dict(st.attributes)) for x in area.lights if (st := self.hass.states.get(x))}
        self.film[area.area_id] = {"before_mood": self.e.active_mood.get(area.area_id),
                                   "snapshot": moods.snapshot(states)}
        self.e.apply_mood(area.area_id, "film", by="tv")

    def _tv_off_lights(self, area: Area) -> list[str]:
        """The owner's TV automation switches these off when the TV goes off (or at its time): their way."""
        tt = self.e.extra.tv_times or {}
        if not tt.get("off") and tt.get("off_at") is None:
            return []
        return [x for x in area.lights if x in tt.get("lights", [])]

    @callback
    def _tv_end(self, area_id: str, tv: str, at_time: bool = False) -> None:
        self._tv_off.pop(area_id, None)
        info = self.film.pop(area_id, None)
        area = self.e.light_areas.get(area_id)
        if not info or not area or self.e.active_mood.get(area_id) != "film" or self.alarm:
            return  # someone changed the room meanwhile: theirs wins
        tt = self.e.extra.tv_times or {}
        if (offs := self._tv_off_lights(area)) and (at_time or tt.get("off")):
            targets = [x for x in offs if (st := self.hass.states.get(x)) and st.state == STATE_ON]
            if targets:
                self.e._switch_off(targets)
            self.e._end_mood(area_id)
            self.e._decide(area, tv, "turn_off", targets,
                           "TV evening over at its time: off" if at_time else "TV off: the lights off, as your automation")
            return
        if before := info["before_mood"]:
            self.e.apply_mood(area_id, before, by="tv")
            return
        attrs = self.e._light_attrs(area)
        plan = moods.own_payloads(info["snapshot"], attrs)
        for light, data in plan.items():
            if data is None:
                self.e._send("turn_off", {"entity_id": [light]}, [light], STATE_OFF)
                self.e.lights[light].ours = False
            else:
                self.e._send("turn_on", {"entity_id": [light], **data}, [light], STATE_ON)
        self.e._end_mood(area_id)
        self.e._decide(area, tv, "turn_off" if all(d is None for d in plan.values()) else "turn_on",
                       sorted(plan), "TV off for 2 min: back to how it was")

    # ---------- the minute tick: bedtime, wake-up, away ----------

    @callback
    def tick(self, now: datetime | None = None) -> None:
        now = dt_util.now()
        if self.alarm:
            return
        hour = now.hour + now.minute / 60
        for area_id, fade in self.bedtime.items():
            if fade["enabled"] or area_id in self._fading:
                self._bedtime_tick(area_id, fade, now, hour)
        for area_id, wake in list(self.wakeup.items()):
            self._wake_tick(area_id, wake, now)
        for area_id, ev in self.evening.items():
            if ev["enabled"]:
                self._evening_tick(area_id, ev, now, hour)
        self._tv_clock(now, hour)
        self._away_tick(now, hour)

    def _tv_clock(self, now: datetime, hour: float) -> None:
        """The TV automation's own times: at its "off" time (02:59) the evening ends, at its "on" time (18:00) a
        TV that is already on starts it."""
        tt = self.e.extra.tv_times or {}
        for tv, area_id in self.tvs.items():
            area = self.e.light_areas.get(area_id)
            if not area:
                continue
            if (off := tt.get("off_at")) is not None and abs(hour - off) < 1 / 120 and area_id in self.film:
                self._tv_end(area_id, tv, at_time=True)
            elif (on := tt.get("on_at")) is not None and abs(hour - on) < 1 / 120 and area_id not in self.film:
                st = self.hass.states.get(tv)
                if st and st.state in TV_ON:
                    self._tv_start(area, tv)

    # bedtime

    def _bedtime_tick(self, area_id: str, fade: dict[str, Any], now: datetime, hour: float) -> None:
        area = self.e.light_areas.get(area_id)
        if not area:
            return
        running = self._fading.get(area_id)
        weekend = fade.get("we_start") is not None and circadian.day_off_tomorrow(now)
        start = fade["we_start"] if weekend else fade["start"]
        if running is None and abs(hour - start) < 1 / 120:  # this minute
            persons = [p for x in fade.get("persons", []) if (p := self.hass.states.get(x))]
            if not self.anyone_home() or (persons and not any(p.state == "home" for p in persons)):
                self._log(area, "bedtime", "skip", [], "good-night fade: nobody home", True)
                return
            lit = {x: round((st.attributes.get("brightness") or 255) * 100 / 255) for x in fade["lights"]
                   if (st := self.hass.states.get(x)) and st.state == STATE_ON}
            if not lit:
                return
            acted = self.e.is_control(area_id)
            self._log(area, "bedtime", "turn_on", sorted(lit),
                      f"good-night: dims to {fade['pct']} % over {round(fade['fade_s'] / 60)} min, off at "
                      f"{circadian.hhmm(fade['we_off'] if weekend else fade['off'])}", acted)
            if acted:
                self._fading[area_id] = {"started": dt_util.utcnow(), "from": lit,
                                         "off": fade["we_off"] if weekend else fade["off"]}
            return
        if running is None:
            return
        if abs(hour - running.get("off", fade["off"])) < 1 / 120:
            self._fading.pop(area_id, None)
            targets = [x for x in running["from"] if (st := self.hass.states.get(x)) and st.state == STATE_ON
                       and not self.e._held(self.e.lights[x])]
            if targets:
                self.e._switch_off(targets)
                self.e._decide(area, "bedtime", "turn_off", targets, "good-night: off")
            return
        elapsed = (dt_util.utcnow() - running["started"]).total_seconds()
        for x, start_pct in running["from"].items():
            st = self.hass.states.get(x)
            if not st or st.state != STATE_ON or self.e._held(self.e.lights[x]):
                continue
            if "brightness" not in circadian.capabilities(dict(st.attributes)):
                continue
            pct = fade_level(elapsed, fade["fade_s"], start_pct, fade["pct"])
            self.e._send("turn_on", {"entity_id": [x], "brightness_pct": pct}, [x], STATE_ON)

    async def async_set_bedtime(self, area_id: str, on: bool | None, start: str | None,
                                we_start: str | None = None) -> None:
        """Switch the learned good-night fade off or on, or move it to another time (it keeps its length).

        we_start: its own time on Friday and Saturday evening ("" = same as the week)."""
        area = self.e.area_or_raise(area_id)
        if area_id not in self.bedtime_learned:
            raise ServiceValidationError(f"No good-night routine was learned for {area.name}")
        own = dict(self.bedtime_set.get(area_id) or {})
        if on is not None:
            own["on"] = bool(on)
            if not on:
                self._fading.pop(area_id, None)
        if start is not None:
            if start == "":
                own.pop("start", None)  # back to the learned time
            else:
                try:
                    own["start"] = circadian.hhmm(circadian.parse_hhmm(start))
                except ValueError as err:
                    raise ServiceValidationError(f"{start!r} is not a time like 22:30") from err
        if we_start is not None:
            if we_start == "":
                own["we_start"] = ""  # same as the week (also over a learned weekend time)
                if self.bedtime_learned[area_id].get("we_start") is None:
                    own.pop("we_start")
            else:
                try:
                    own["we_start"] = circadian.hhmm(circadian.parse_hhmm(we_start))
                except ValueError as err:
                    raise ServiceValidationError(f"{we_start!r} is not a time like 23:00") from err
        own = {k: v for k, v in own.items() if not (k == "on" and v is True)}
        if own:
            self.bedtime_set[area_id] = own
        else:
            self.bedtime_set.pop(area_id, None)
        self._apply_bedtime_set()
        await self.e.store.async_save(self.e._store_data())
        self.e._notify()

    # wake-up

    async def async_set_wakeup(self, area_id: str, at: str | None, days: list[str] | None) -> None:
        self.e.area_or_raise(area_id)
        if not at:
            self.wakeup.pop(area_id, None)
            self._waking.pop(area_id, None)
        else:
            try:
                circadian.parse_hhmm(at)
            except ValueError as err:
                raise ServiceValidationError(f"{at!r} is not a time like 06:30") from err
            wanted = [d[:3].casefold() for d in (days or DAYS)]
            bad = [d for d in wanted if d not in DAYS]
            if bad:
                raise ServiceValidationError(f"Unknown days: {', '.join(bad)} (use mon … sun)")
            self.wakeup[area_id] = {"time": circadian.hhmm(circadian.parse_hhmm(at)),
                                    "days": [d for d in DAYS if d in wanted]}
        await self.e.store.async_save(self.e._store_data())
        self.e._notify()

    def _wake_tick(self, area_id: str, wake: dict[str, Any], now: datetime) -> None:
        area = self.e.light_areas.get(area_id)
        if not area:
            return
        at = circadian.parse_hhmm(wake["time"])
        start = datetime.combine(now.date(), dtime(int(at), round((at % 1) * 60)), tzinfo=now.tzinfo) \
            - timedelta(minutes=WAKE_MIN)
        minute = (now - start).total_seconds() / 60
        if area_id not in self._waking:
            if not (0 <= minute < 1) or DAYS[start.weekday()] not in wake["days"]:
                return
            if not self.anyone_home():
                self._log(area, "wakeup", "skip", [], "wake-up light: nobody home", True)
                return
            acted = self.e.is_control(area_id)
            self._log(area, "wakeup", "turn_on", list(area.lights),
                      f"wake-up light: {WAKE_MIN} min sunrise to {wake['time']}", acted)
            if not acted:
                return
            self._waking[area_id] = start
            for x in area.lights:
                self.e.lights[x].hold_until = None
        start = self._waking[area_id]
        minute = (now - start).total_seconds() / 60
        s = self.e.settings(area)
        goal = circadian.target(now.replace(hour=12, minute=0), 20.0, area.room, s["max_pct"],
                                day_pct=s["day_pct"])
        pct, kelvin = wake_level(minute, goal.brightness_pct, goal.kelvin)
        for x in area.lights:
            st = self.hass.states.get(x)
            if not st or st.state in _BAD or self.e._held(self.e.lights[x]) or self.e.lights[x].blocked:
                continue
            attrs = dict(st.attributes)
            data = circadian.payload(circadian.Target(pct, kelvin, "morning"), attrs)
            self.e._send("turn_on", {"entity_id": [x], **data}, [x], STATE_ON)
            self.e.lights[x].ours = True
        if minute >= WAKE_MIN:
            self._waking.pop(area_id, None)

    # away

    def _away_rooms(self) -> list[Area]:
        return [a for a_id, a in self.e.light_areas.items()
                if a.room in (LIVING, KITCHEN) and self.e.is_control(a_id)]

    def _away_tick(self, now: datetime, hour: float) -> None:
        if not self.away_lights:
            if self.away:
                self._away_off("away lights switched off")
            self._away_next = None
            return
        if self.away:
            if self.anyone_home():
                self._away_stop("someone came home")
            elif dt_util.utcnow() >= self.away["until"] or hour >= AWAY_UNTIL or hour < 12:
                self._away_off("time is up")
            return
        sun = self.hass.states.get("sun.sun")
        dark = bool(sun and sun.state == "below_horizon")
        if self.anyone_home() or not dark or hour >= AWAY_UNTIL or hour < 12:
            self._away_next = None
            return
        if self._away_next is None:
            self._away_next = dt_util.utcnow() + timedelta(minutes=self.rng.randint(0, AWAY_GAP_MIN[0]))
        if dt_util.utcnow() < self._away_next:
            return
        options = [(a, x) for a in self._away_rooms() for x in a.lights
                   if (st := self.hass.states.get(x)) and st.state == STATE_OFF]
        if not options:
            return
        area, light = self.rng.choice(options)
        minutes = self.rng.randint(*AWAY_ON_MIN)
        st = self.hass.states.get(light)
        t = circadian.target(now, self.e._elevation(), area.room, night=self.e.night_of(area))
        self.e._send("turn_on", {"entity_id": [light], **circadian.payload(t, dict(st.attributes))}, [light],
                     STATE_ON)  # type: ignore[union-attr]
        self.e.lights[light].ours = True
        self.away = {"light": light, "area": area.area_id, "until": dt_util.utcnow() + timedelta(minutes=minutes)}
        self.e._decide(area, "away", "turn_on", [light], f"nobody home: on for {minutes} min so the house looks lived in")

    def _away_off(self, why: str) -> None:
        info, self.away = self.away, {}
        self._away_next = dt_util.utcnow() + timedelta(minutes=self.rng.randint(*AWAY_GAP_MIN))
        light = info.get("light")
        area = self.e.light_areas.get(info.get("area", ""))
        if light and area and (st := self.hass.states.get(light)) and st.state == STATE_ON \
                and self.e.lights[light].ours and not self.e._held(self.e.lights[light]):
            self.e._switch_off([light])
            self.e._decide(area, "away", "turn_off", [light], f"nobody home: off again ({why})")

    def _away_stop(self, why: str) -> None:
        """Someone is home: stop at once. The light stays on and goes off with the room's normal timeout."""
        info, self.away, self._away_next = self.away, {}, None
        if (area := self.e.light_areas.get(info.get("area", ""))) is not None:
            self.e._decide(area, "away", "hold", [info["light"]], f"away lights stopped: {why}")
            self.e._maybe_start_timer(area)

    async def async_set_away_lights(self, on: bool) -> None:
        self.away_lights = on
        if not on and self.away:
            self._away_off("away lights switched off")
            self._away_next = None
        await self.e.store.async_save(self.e._store_data())
        self.e._notify()

    # ---------- smoke ----------

    async def async_set_smoke_light(self, on: bool) -> None:
        self.smoke_light = on
        await self.e.store.async_save(self.e._store_data())
        self.e._notify()

    def _all_lights(self) -> dict[str, dict[str, Any]]:
        out = {}
        for area in self.e.light_areas.values():
            out.update(self.e._light_attrs(area))
        return out

    @callback
    def smoke_on(self, sensor: str) -> None:
        if not self.smoke_light:
            return
        lights = self._all_lights()
        if not self.alarm:  # how every light was, to put it back when the smoke is gone
            self._before_alarm = {
                x: (st.state, dict(st.attributes), (rt.ours, rt.shadow_ours, rt.by_hand))
                for x in lights if (st := self.hass.states.get(x)) and (rt := self.e.lights.get(x))}
        self.alarm = True
        if not lights:
            return
        self.e.signals.stop()
        for area in self.e.light_areas.values():
            self.e._cancel_timer(area.area_id)
            self.e._cancel_warning_quietly(area.area_id)
            self.e._end_mood(area.area_id)
        self._fading.clear()
        self._waking.clear()
        for x in lights:
            rt = self.e.lights[x]
            rt.hold_until, rt.blocked, rt.ours = None, False, True
        blink = self.e.extra.smoke_blink
        for area in self.e.light_areas.values():
            self.e._decide(area, sensor, "alarm", sorted(x for x in area.lights if x in lights),
                           "smoke alarm: every light 100 % cold white" + (", blinks first" if blink else ""))
        if not blink:
            self._full(lights)
            return
        steps = SMOKE_BLINKS * 2
        for i in range(steps):
            on = i % 2 == 0

            @callback
            def step(_now: Any, on: bool = on) -> None:
                if on:
                    self._full(lights)
                else:
                    self.e._send("turn_off", {"entity_id": sorted(lights)}, sorted(lights), STATE_OFF)

            if i == 0:
                step(None)
            else:
                self._blink.append(async_call_later(self.hass, i * SMOKE_BLINK_S, step))
        self._blink.append(async_call_later(self.hass, steps * SMOKE_BLINK_S, callback(lambda _n: self._full(lights))))

    def _full(self, lights: dict[str, dict[str, Any]]) -> None:
        for x, attrs in sorted(lights.items()):
            caps = circadian.capabilities(attrs)
            data: dict[str, Any] = {}
            if "brightness" in caps:
                data["brightness_pct"] = 100
            if "color_temp" in caps:
                data["color_temp_kelvin"] = attrs.get("max_color_temp_kelvin") or 6500
            elif "color" in caps:
                data.update(moods.white(6500, caps, attrs))
            self.e._send("turn_on", {"entity_id": [x], **data}, [x], STATE_ON)

    @callback
    def smoke_clear(self) -> None:
        """All smoke sensors are off again: every light goes back to how it was before the alarm."""
        if not self.alarm or any((st := self.hass.states.get(s)) and st.state == STATE_ON for s in self.smoke):
            return
        self.alarm = False
        for unsub in self._blink:
            unsub()
        self._blink.clear()
        before, self._before_alarm = self._before_alarm, {}
        off = sorted(x for x, (state, _a, _r) in before.items() if state == STATE_OFF)
        if off:
            self.e._send("turn_off", {"entity_id": off}, off, STATE_OFF)
        for x, (state, attrs, _r) in sorted(before.items()):
            if state == STATE_ON:
                self.e._send("turn_on", {"entity_id": [x], **restore_data(attrs)}, [x], STATE_ON)
        for x, (_s, _a, (ours, shadow_ours, by_hand)) in before.items():
            if rt := self.e.lights.get(x):
                rt.ours, rt.shadow_ours, rt.by_hand = ours, shadow_ours, by_hand
        for area in self.e.light_areas.values():
            back = sorted(x for x in area.lights if x in before)
            self.e._decide(area, "smoke", "hold", back, "smoke gone: every light back to how it was")
            self.e._maybe_start_timer(area)

    # ---------- evening light ----------

    def _apply_evening_set(self) -> None:
        """The learned evening lights with the owner's changes; an owner's own where nothing was learned."""
        self.evening = {}
        for area_id in set(self.evening_learned) | set(self.evening_set):
            base = dict(self.evening_learned.get(area_id) or {"alias": None, "start": 19.0, "colour": "amber",
                                                              "pct": 10, "enabled": False})
            base.setdefault("enabled", True)
            own = self.evening_set.get(area_id) or {}
            for key in ("start", "we_start", "off", "we_off"):
                if key in own:
                    try:
                        base[key] = circadian.parse_hhmm(own[key]) if own[key] else None
                    except ValueError:
                        pass
            if own.get("colour") in circadian.NIGHT_COLOURS:
                base["colour"] = own["colour"]
            if isinstance(own.get("pct"), int):
                base["pct"] = max(1, min(100, own["pct"]))
            if "on" in own:
                base["enabled"] = bool(own["on"])
            self.evening[area_id] = base

    def evening_info(self, ev: dict[str, Any]) -> dict[str, Any]:
        h = lambda v: circadian.hhmm(v) if v is not None else None  # noqa: E731
        return {"enabled": ev["enabled"], "start": h(ev.get("start")), "weekend": h(ev.get("we_start")),
                "off": h(ev.get("off")), "weekend_off": h(ev.get("we_off")), "colour": ev.get("colour", "amber"),
                "pct": ev.get("pct", 10), "from": ev.get("alias")}

    def evening_now(self, area: Area, now: datetime) -> dict[str, Any] | None:
        """The room's evening light when it applies now (from its start to its off time, or the night)."""
        ev = self.evening.get(area.area_id)
        if not ev or not ev["enabled"] or ev.get("start") is None:
            return None
        weekend = circadian.day_off_tomorrow(now)
        start = ev["we_start"] if weekend and ev.get("we_start") is not None else ev["start"]
        off = ev["we_off"] if weekend and ev.get("we_off") is not None else ev.get("off")
        end = off if off is not None else circadian.night_start(self.e.night_of(area), now)
        h = now.hour + now.minute / 60
        if end <= start:
            end = 24.0  # an end after midnight: the evening light lasts to midnight, then the night takes over
        return ev if start <= h < end else None

    def _evening_tick(self, area_id: str, ev: dict[str, Any], now: datetime, hour: float) -> None:
        area = self.e.light_areas.get(area_id)
        if not area:
            return
        weekend = circadian.day_off_tomorrow(now)
        start = ev["we_start"] if weekend and ev.get("we_start") is not None else ev.get("start")
        off = ev["we_off"] if weekend and ev.get("we_off") is not None else ev.get("off")
        acted = self.e.is_control(area_id)
        lit = {x: dict(st.attributes) for x in area.lights if (st := self.hass.states.get(x)) and st.state == STATE_ON}
        if off is not None and abs(hour - off) < 1 / 120:
            if lit:
                targets = sorted(lit)
                self._log(area, "evening", "turn_off", targets, f"evening light: the room goes dark at "
                          f"{circadian.hhmm(off)}", acted)
                if acted:
                    self.e._end_mood(area_id)
                    for x in targets:
                        self.e.lights[x].hold_until = None
                    self.e._switch_off(targets)
            return
        if start is None or abs(hour - start) >= 1 / 120 or area_id in self.e.active_mood:
            return
        sw = [x for x in ev.get("off_switches", []) if (st := self.hass.states.get(x)) and st.state == STATE_ON]
        if sw:  # the owner's automation switched these off as the evening began (a LED strip)
            self._log(area, "evening", "turn_off", sw, "evening light: off as your automation did", acted)
            if acted:
                self.e._send("turn_off", {"entity_id": sw}, sw, STATE_OFF)
        targets = sorted(x for x in lit if not self.e._held(self.e.lights[x]))
        if not targets:
            return
        t = self.e.room_target(area, now)
        self._log(area, "evening", "turn_on", targets,
                  f"evening light: {ev.get('colour', 'amber')} {t.brightness_pct} % from {circadian.hhmm(start)}", acted)
        if acted:
            for x in targets:
                self.e._send("turn_on", {"entity_id": [x], **circadian.payload(t, lit[x])}, [x], STATE_ON)

    async def async_set_evening(self, area_id: str, values: dict[str, Any]) -> None:
        """The evening light for a room: on/off, start (and the weekend's), colour, brightness, the time it goes dark.

        A time of "" takes it away (the weekend then follows the week); reset: back to what was learned."""
        self.e.area_or_raise(area_id)
        own = {} if values.get("reset") else dict(self.evening_set.get(area_id) or {})
        if "enabled" in values and values["enabled"] is not None:
            own["on"] = bool(values["enabled"])
        for key, name in (("start", "start"), ("we_start", "weekend_start"), ("off", "off"), ("we_off", "weekend_off")):
            if name not in values or values[name] is None:
                continue
            v = values[name]
            if v == "":
                own[key] = ""
                continue
            try:
                own[key] = circadian.hhmm(circadian.parse_hhmm(v))
            except ValueError as err:
                raise ServiceValidationError(f"{v!r} is not a time like 19:00") from err
        if values.get("colour") is not None:
            if values["colour"] not in circadian.NIGHT_COLOURS:
                raise ServiceValidationError("colour: amber, red or warm")
            own["colour"] = values["colour"]
        if values.get("pct") is not None:
            own["pct"] = max(1, min(100, int(values["pct"])))
        if area_id not in self.evening_learned and own.get("start") == "":
            own.pop("start")
        if own:
            self.evening_set[area_id] = own
        else:
            self.evening_set.pop(area_id, None)
        self._apply_evening_set()
        await self.e.store.async_save(self.e._store_data())
        self.e._notify()

    def stop(self) -> None:
        for unsub in [*self._tv_off.values(), *self._blink]:
            unsub()
        self._tv_off.clear()
        self._blink.clear()
