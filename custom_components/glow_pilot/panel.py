"""The sidebar panel's data: every room with its settings, the moods, the routines, the move from the owner's
automations and the shadow log – in one payload. Plus the one combined action: switch a room over."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util import color as color_util

from . import circadian, moods
from .const import OFF_AGREE_MIN, TIMEOUT_MIN

if TYPE_CHECKING:
    from .discovery import Area
    from .engine import Engine

AGREE_PCT = 10  # shadow comparison agrees when the brightness is within this …
AGREE_K = 400  # … and the colour temperature within this
KINDS = ("motion", "buttons", "signals", "tv", "bedtime", "smoke")
_REASONS = {"blueprint": "blueprint", "no motion trigger": "no_motion", "lights without an area": "no_area"}


# ---------- shadow log ----------

def agrees(c: dict[str, Any]) -> bool:
    """Glow Pilot and what really happened agree: both off, or brightness ±10 % and colour temperature ±400 K.
    A turn-off (an only-off room): both switched off, at most OFF_AGREE_MIN minutes apart."""
    if c.get("kind") == "off":
        d = c.get("diff_s")
        return c.get("proposed") == "turn_off" and c.get("actual_by") == "automation" and isinstance(d, (int, float)) \
            and abs(d) <= OFF_AGREE_MIN * 60
    proposed = c.get("pct") if c.get("proposed") == "turn_on" else None
    actual = c.get("actual_pct")
    if proposed is None or actual is None:
        return proposed is None and actual is None
    if abs(proposed - actual) > AGREE_PCT:
        return False
    k, actual_k = c.get("k"), c.get("actual_k")
    return k is None or actual_k is None or abs(k - actual_k) <= AGREE_K


def agreement(comparisons: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(comparisons)
    same = sum(1 for c in comparisons if agrees(c))
    return {"n": n, "agree": same, "pct": round(same * 100 / n) if n else None}


# ---------- the owner's automations and what covers them ----------

def automation_entities(hass: HomeAssistant) -> dict[str, str]:
    """Alias (or id) -> automation entity id."""
    out: dict[str, str] = {}
    component = hass.data.get("automation")
    for ent in getattr(component, "entities", None) or []:
        cfg = getattr(ent, "raw_config", None)
        if isinstance(cfg, dict) and getattr(ent, "entity_id", None):
            out.setdefault(str(cfg.get("alias") or cfg.get("id") or "?"), ent.entity_id)
    for st in hass.states.async_all("automation"):
        for key in (st.attributes.get("friendly_name"), st.attributes.get("id")):
            if key:
                out.setdefault(str(key), st.entity_id)
    return out


def owner_automations(engine: Engine) -> dict[str, dict[str, Any]]:
    """Every owner automation that touches lights: alias -> kinds, areas, what was learned and why not covered."""
    imp, extra, rt = engine.imported, engine.extra, engine.routines
    by_name = {a.name: a.area_id for a in engine.disc.areas.values()}
    rows: dict[str, dict[str, Any]] = {}

    def row(alias: str) -> dict[str, Any]:
        return rows.setdefault(alias, {"kinds": set(), "areas": set(), "learned": {}, "reason": None,
                                       "no_area": False})

    for alias, per_area in imp.automations.items():
        r = row(alias)
        r["kinds"].add("motion")
        for name, learned in per_area.items():
            if name == "(no area)":
                r["no_area"] = True
                continue
            if a_id := by_name.get(name):
                r["areas"].add(a_id)
                r["learned"][a_id] = learned
    for alias, a_ids in imp.signals.items():
        r = row(alias)
        r["kinds"].add("signals")
        r["areas"] |= set(a_ids)
    button_aliases = {a for b in extra.buttons.values() for a in b.aliases}
    for alias in button_aliases:
        row(alias)["kinds"].add("buttons")
    for m in engine.buttons.mappings.values():
        for alias in (m.binding.aliases if m.binding else ()):
            row(alias)["areas"].add(m.area_id)
    tv_areas = set(rt.tvs.values())
    for alias in extra.tv_autos:
        r = row(alias)
        r["kinds"].add("tv")
        r["areas"] |= tv_areas
    for a_id, fade in rt.bedtime_learned.items():
        r = row(fade["alias"])
        r["kinds"].add("bedtime")
        r["areas"].add(a_id)
    for alias in extra.smoke_autos:
        row(alias)["kinds"].add("smoke")
    for alias, reason in imp.not_covered.items():
        if alias in rows and rows[alias]["kinds"]:
            continue
        r = row(alias)
        r["areas"] |= set(imp.not_covered_areas.get(alias, []))  # its lights' rooms: listed as "stays yours" there
        r["reason"] = next((key for text, key in _REASONS.items() if reason.startswith(text)), "other")
        if r["reason"] == "no_motion" and alias in getattr(engine, "bp_paths", {}):
            # made from a blueprint that isn't a remote Glow Pilot can read (its filled-in triggers aren't motion)
            r["reason"] = "blueprint"
    return rows


def covered(engine: Engine, info: dict[str, Any], control: set[str]) -> dict[str, bool]:
    """Per kind: would Glow Pilot do this automation's job with these rooms in control mode?"""
    rt, sig, btn = engine.routines, engine.signals, engine.buttons
    areas = info["areas"]
    out: dict[str, bool] = {}
    for kind in info["kinds"]:
        if kind == "motion":
            out[kind] = bool(areas) and not info["no_area"] and areas <= control
        elif kind == "signals":
            out[kind] = any((a in sig.lamps or a == sig.steady_area) and (a in sig.enabled or a in control)
                            for a in areas)  # (the owner's own signal lamp, copied exactly, counts)
        elif kind == "buttons":
            out[kind] = any(a in btn.enabled or a in control for a in areas)
        elif kind == "tv":
            out[kind] = bool(areas & control)
        elif kind == "bedtime":
            out[kind] = any(a in control and rt.bedtime.get(a, {}).get("enabled", True) for a in areas
                            if a in rt.bedtime_learned)
        elif kind == "smoke":
            out[kind] = bool(rt.smoke_light and rt.smoke)
    return out


def _is_covered(by: dict[str, bool]) -> bool:
    return bool(by) and all(by.values())


def switch_over_list(engine: Engine, area_id: str) -> list[dict[str, str]]:
    """Automations that are on and that Glow Pilot covers once this room is in control mode (alias, entity)."""
    entities = automation_entities(engine.hass)
    after = engine.control | {area_id}
    out = []
    for alias, info in sorted(owner_automations(engine).items()):
        if area_id not in info["areas"] or not _is_covered(covered(engine, info, after)):
            continue
        eid = entities.get(alias)
        if eid and (st := engine.hass.states.get(eid)) and st.state == "on":
            out.append({"alias": alias, "entity_id": eid})
    return out


async def async_switch_over(engine: Engine, area_id: str) -> list[str]:
    """Control mode for the room, then switch off the owner's automations it now covers. Never deletes any;
    remembered, so they can be turned on again ("Tag tilbage") or deleted after 14 days on a tap."""
    return await engine.takeover.async_take_over(area_id)


def migration(engine: Engine) -> list[dict[str, Any]]:
    hass = engine.hass
    entities = automation_entities(hass)
    areas = engine.disc.areas
    out = []
    for alias, info in owner_automations(engine).items():
        by = covered(engine, info, engine.control)
        after = covered(engine, info, engine.control | info["areas"])  # once all its rooms are switched over
        eid = entities.get(alias)
        st = hass.states.get(eid) if eid else None
        a_ids = sorted(info["areas"], key=lambda a: areas[a].name.casefold() if a in areas else a)
        out.append({
            "alias": alias, "entity_id": eid, "state": st.state if st else None,
            "areas": [{"area_id": a, "name": areas[a].name if a in areas else a} for a in a_ids],
            "kinds": [k for k in KINDS if k in info["kinds"]], "covered_by": by, "covered": _is_covered(by),
            "covered_after_switch": _is_covered(after),
            "learned": {a: info["learned"][a] for a in a_ids if a in info["learned"]},
            "reason": info["reason"], "gaps": engine.imported.gaps.get(alias, []),
        })
    out.sort(key=lambda r: ((r["areas"][0]["name"].casefold() if r["areas"] else "~"), r["alias"].casefold()))
    return out


# ---------- moods: colour swatches for the chips ----------

def _swatch_builtin(m: moods.Mood) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for c in m.colours:
        out.append({"hs": list(c), "pct": m.colour_pct or m.pct[0]} if isinstance(c, tuple)
                   else {"k": c, "pct": m.colour_pct or m.pct[0]})
    for k, p in {(m.kelvin[0], m.pct[0]), (m.kelvin[1], m.pct[1])}:
        if {"k": k, "pct": p} not in out:
            out.append({"k": k, "pct": p})
    return out


def _swatch_own(snap: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for rec in snap.values():
        if not rec.get("on"):
            out.append({"off": True})
            continue
        pct = round(rec["brightness"] * 100 / 255) if isinstance(rec.get("brightness"), (int, float)) else 100
        if "kelvin" in rec:
            out.append({"k": rec["kelvin"], "pct": pct})
        elif "hs" in rec:
            out.append({"hs": list(rec["hs"]), "pct": pct})
        elif "xy" in rec:
            h, s = color_util.color_xy_to_hs(*rec["xy"])
            out.append({"hs": [round(h, 1), round(s, 1)], "pct": pct})
        else:
            out.append({"k": 2700, "pct": pct})
    return out


def builtin_moods(language: str) -> list[dict[str, Any]]:
    return [{"key": k, "name": moods.name_of(k, language), "icon": m.icon, "accent": m.accent,
             "pct": list(m.pct), "kelvin": list(m.kelvin), "swatches": _swatch_builtin(m)}
            for k, m in moods.BUILTIN.items()]


# ---------- rooms ----------

def _seen(engine: Engine, area: Area) -> bool | None:
    """Whether the light test showed the sensor sees the lamps (None: no test yet)."""
    blind = engine.sensor_blind(area)
    return None if blind is None else not blind


def _room(engine: Engine, area: Area, language: str, ids: dict[str, str], migr: list[dict[str, Any]]) -> dict[str, Any]:
    hass = engine.hass
    a_id = area.area_id
    base = engine.room_payload(area, language, ids)
    s = engine.settings(area)
    learned = engine.learned(area)
    auto_on = set(s["auto_on_lights"])
    lamp = engine.signals.lamps.get(a_id)
    for light in base["lights"]:
        st = hass.states.get(light["entity_id"])
        light["state"] = st.state if st else None
        light["auto_on"] = light["entity_id"] in auto_on
        light["signal_lamp"] = light["entity_id"] == lamp
    own = engine.own_moods.get(a_id, {})
    history = list(engine.comparisons.get(a_id, ()))[-20:]
    rt = engine.routines
    bed = rt.bedtime.get(a_id)
    learned_bed = rt.bedtime_learned.get(a_id)
    return {
        **base,
        "room_type_source": engine.room_source.get(a_id, "name"),
        "room_type_set": a_id in engine.room_types,
        # every built-in mood: offered here or not, and whether the owner chose that or it follows the room
        "mood_list": [{"key": k, "shown": engine.mood_visible(a_id, k), "fits": engine.mood_fits(a_id, k),
                       "set": k in engine.mood_shown.get(a_id, {})} for k in moods.BUILTIN],
        "control": engine.is_control(a_id),
        "buttons": {"available": a_id in engine.buttons.areas(), "on": a_id in engine.buttons.enabled,
                    "entity": ids.get(f"{a_id}_buttons")},
        "signals": {"available": engine.signals.has_switch(a_id), "on": a_id in engine.signals.enabled,
                    "entity": ids.get(f"{a_id}_signals"), "lamp": lamp,
                    "lamp_set": a_id in engine.signals.manual},
        "light_test": {"result": engine.light_tests.get(a_id), "running": engine.testing.get(a_id),
                       "error": engine.test_errors.get(a_id), "seen": _seen(engine, area),
                       "measured": engine.lamp_points.get(a_id)},
        "night": {"start": s["night_start"], "end": s["night_end"], "source": s["night_source"],
                  "set": a_id in engine.nights,
                  "weekend": {"start": s["night_weekend"][0], "end": s["night_weekend"][1]}
                  if s["night_weekend"] else None},
        "evening": rt.evening_info(rt.evening[a_id]) if a_id in rt.evening else None,
        "evening_learned": a_id in rt.evening_learned,
        "evening_set": a_id in rt.evening_set,
        "learned": {
            "timeout_min": s["timeout_min"], "timeout_learned": learned.timeout_min is not None,
            "timeout_default": TIMEOUT_MIN[area.room],
            "max_pct": s["max_pct"], "day_pct": s["day_pct"], "night_pct": s["night_pct"],
            "lux_below": s["lux_below"] if s["lux_sensors"] else None, "lux_learned": learned.lux_below is not None,
            "lux_sensors": s["lux_sensors"], "motion_sensors": s["motion_sensors"],
            "auto_on_lights": s["auto_on_lights"], "lamp_lux": s.get("lamp_lux"),
            "humidity_hold": s.get("humidity_hold"), "warn_dim": s.get("warn_dim"),
            "humidity_sensors": engine.humidity_sensors(area),
        },
        # Editable in the panel: {value, learned, default, source: own | learned | default} per value.
        "values": engine.values_payload(area),
        "own_moods": [{"key": n, "name": n, "swatches": _swatch_own(own[n])}
                      for n in sorted(own, key=str.casefold)],
        "wakeup": rt.wakeup.get(a_id),
        "bedtime": None if not bed else {
            "start": circadian.hhmm(bed["start"]), "off": circadian.hhmm(bed["off"]),
            "fade_min": round(bed["fade_s"] / 60), "pct": bed["pct"], "enabled": bed["enabled"],
            "learned_start": circadian.hhmm(learned_bed["start"]) if learned_bed else None,
            "moved": bool((rt.bedtime_set.get(a_id) or {}).get("start")), "from": bed["alias"],
            "weekend": circadian.hhmm(bed["we_start"]) if bed.get("we_start") is not None else None,
            "from_entity": next((r["entity_id"] for r in migr if r["alias"] == bed["alias"]), None),
        },
        "tv": sorted(m for m, a in rt.tvs.items() if a == a_id),
        "comparisons": [{**c, "agree": agrees(c)} for c in reversed(history)],
        "agreement": agreement(history),
        "switch_over": switch_over_list(engine, a_id),
        "migration_count": sum(1 for r in migr if any(x["area_id"] == a_id for x in r["areas"])),
        # Taking over, deleting the old automations later, and Glow Pilot's own ways as suggestions
        "takeover": engine.takeover.room_info(area),
        # What was copied from the owner's automations, for the room page's plain sentences
        "copy": _copy_info(engine, area),
        "signal_info": _signal_info(engine, area),
        # What can't be copied: stays the owner's own automation (with why)
        "kept": [{"alias": r["alias"], "entity_id": r["entity_id"], "reason": r["reason"] or (
            "kinds:" + ",".join(k for k, ok in r["covered_by"].items() if not ok) if r["kinds"] else "other")}
                 for r in migr if any(x["area_id"] == a_id for x in r["areas"]) and not r["covered_after_switch"]]
        # copied, but partly: what Glow Pilot doesn't do of it
        + [{"alias": r["alias"], "entity_id": r["entity_id"], "reason": "partly", "gaps": r["gaps"]}
           for r in migr if any(x["area_id"] == a_id for x in r["areas"]) and r["covered_after_switch"] and r.get("gaps")],
    }


def _copy_info(engine: Engine, area: Area) -> dict[str, Any]:
    """The owner's way as copied here: levels per lamp, quiet hours, off per sensor, sun, warning, manual hold."""
    lr = engine.learned(area)
    mine = lambda d: {k: v for k, v in d.items() if k in area.lights or k in engine.disc.groups}  # noqa: E731
    return {
        "smart": engine.smart(area), "copied": engine.copied(area),
        "light_pct": mine(lr.light_pct), "light_night_pct": mine(lr.light_night_pct), "light_k": mine(lr.light_k),
        "light_night_k": mine(lr.light_night_k), "light_colour": mine(lr.light_colour),
        "template": sorted(mine(lr.pct_template)), "day_pct": lr.day_pct, "night_pct": lr.night_pct,
        "no_on": [[circadian.hhmm(a), circadian.hhmm(b), k] for a, b, k in lr.no_on],
        "sensor_off": dict(lr.sensor_off), "sun_below": lr.sun_below, "warn_s": engine.warn_seconds(area),
        "manual_hold": engine.manual_hold_min(area), "manual_hold_learned": lr.manual_hold is not None,
        "warn_learned": lr.warn_s is not None,
    }


def _signal_info(engine: Engine, area: Area) -> dict[str, Any]:
    """What signals this room shows and from where (the owner's own lamp, machines by power, the price)."""
    sig = engine.signals
    a_id = area.area_id
    out: dict[str, Any] = {"price": sig.price, "price_kind": sig.price_kind, "appliances": sorted(sig.appliances),
                           "power_machines": sorted(sig.power_machines), "steady": None,
                           "entry": engine.learned(area).entry_signal}
    if sig.steady and sig.steady_area == a_id:
        st = sig.steady
        out["steady"] = {"lamp": st["lamp"], "people": st.get("people") or [], "price": st.get("price"),
                         "machines": st.get("machines") or {}, "alias": st.get("alias")}
    return out


def payload(hass: HomeAssistant, engine: Engine, ids: dict[str, str]) -> dict[str, Any]:
    language = hass.config.language or "en"
    migr = migration(engine)
    rooms = [_room(engine, a, language, ids, migr) for a in sorted(engine.light_areas.values(),
                                                                    key=lambda a: a.name.casefold())]
    house_night = engine.nights.get("*")
    reg = er.async_get(hass)
    unassigned = []
    for eid in engine.disc.unassigned_lights:
        st = hass.states.get(eid)
        ent = reg.async_get(eid)
        name = (st.attributes.get("friendly_name") if st else None) or (ent.name or ent.original_name if ent else None)
        unassigned.append({"entity_id": eid, "name": name or eid})
    rt = engine.routines
    return {
        "loaded": True,
        "language": language,
        "house": {
            "night": {"start": circadian.hhmm(house_night[0]), "end": circadian.hhmm(house_night[1]), "set": True,
                      "weekend": {"start": circadian.hhmm(house_night[2]), "end": circadian.hhmm(house_night[3])}
                      if len(house_night) >= 4 else None}
            if house_night else {"start": circadian.hhmm(circadian.DEFAULT_NIGHT[0]),
                                 "end": circadian.hhmm(circadian.DEFAULT_NIGHT[1]), "set": False},
            "night_colour": engine.night_colour,
            "away": {"on": rt.away_lights, "entity": ids.get("away_lights"), "running": rt.away.get("light"),
                     "rooms": sorted(a.name for a in rt._away_rooms())},
            "smoke": {"on": rt.smoke_light, "entity": ids.get("smoke_light"), "sensors": len(rt.smoke),
                      "blinks": engine.extra.smoke_blink},
        },
        "rooms": rooms,
        "builtin_moods": builtin_moods(language),
        "buttons": engine.buttons.panel(),
        "plugs": engine.plug_offers(),
        "unassigned": unassigned,
        "migration": migr,
    }
