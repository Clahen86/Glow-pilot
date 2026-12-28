"""Taking a room over from the owner's automations, and Glow Pilot's own ways as one-tap suggestions.

Taking over: when the shadow log shows Glow Pilot does what the owner's automations do ("Klar til at overtage"),
one tap puts the room in control and pauses (turns off, never deletes) the automations it now covers. They are
remembered, so "Tag tilbage" turns them on again. After 14 days in control the panel asks whether to delete them:
"Slet" deletes the ones made in the UI (their full config kept here, so they can be restored), "Vent" asks again in
14 days. Automations in a YAML file or package are never edited: the owner is told which file to remove them from.
An automation the owner turned on again is never suggested for deletion.

Suggestions: in a room that copies the owner's way, Glow Pilot's own ways - follow the day, use daylight, the
night light - each one tap, and one tap back. And from the owner's own hand: lamps turned up or down by hand
often after they came on -> "set it to X %".
"""

from __future__ import annotations

from collections import deque
from datetime import datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any

from homeassistant.core import callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.util import dt as dt_util

from . import circadian
from .const import COPY_SINCE

if TYPE_CHECKING:
    from .discovery import Area
    from .engine import Engine

READY_MIN = 10  # comparisons needed (light already on before the motion doesn't count) …
READY_PCT = 90  # … and agreeing this often
DELETE_AFTER_D = 14  # days in control before deleting the paused automations is suggested (and again after "Vent")
CORR_KEEP = 10  # manual corrections kept per room and phase
CORR_MIN = 3  # corrections that agree on a direction before suggesting a level …
CORR_DIFF = 15  # … each this far from Glow Pilot's level
UI_FILE = "automations.yaml"  # what Home Assistant's automation editor writes (its config API)


def usable(c: dict[str, Any], fp: str | None = None) -> bool:
    """A comparison that tells whether Glow Pilot does what the owner's automation does now.

    Left out: a light already on before the motion; Glow Pilot leaving it off while somebody switched it on by
    hand (nobody's automation did); a signal on entry logged in place of the motion (before 0.12.0); one made
    before the room was set as it is now (fp), and from before Glow Pilot copied automations at all."""
    if c.get("actual_by") == "already on":
        return False
    if c.get("proposed") == "skip" and c.get("actual_by") == "manual":
        return False
    if c.get("proposed") == "signal":
        return False
    if "fp" in c:
        return fp is None or c["fp"] == fp
    return not c.get("time") or str(c["time"]) >= COPY_SINCE


def ready_agreement(comparisons: list[dict[str, Any]], fp: str | None = None) -> dict[str, Any]:
    """Agreement over the comparisons that tell something (see usable)."""
    from .panel import agrees

    counted = [c for c in comparisons if usable(c, fp)]
    n = len(counted)
    same = sum(1 for c in counted if agrees(c))
    pct = round(same * 100 / n) if n else None
    return {"n": n, "agree": same, "pct": pct, "ready": n >= READY_MIN and (pct or 0) >= READY_PCT}


class TakeOver:
    def __init__(self, engine: Engine) -> None:
        self.e = engine
        self.hass = engine.hass
        # area -> {"since", "paused": [{"alias", "entity_id", "id"}], "snooze", "kept": [entity_id],
        #          "deleted": [{"alias", "id", "config"}]}
        self.rooms: dict[str, dict[str, Any]] = {}
        # area -> {"dismissed": [key], "undo": {key: previous own value or None}}
        self.suggest: dict[str, dict[str, Any]] = {}
        self.corrections: dict[str, dict[str, deque[dict[str, Any]]]] = {}  # area -> phase -> corrections

    # ---------- store ----------

    def load(self, data: dict[str, Any]) -> None:
        self.rooms = {a: dict(v) for a, v in (data.get("takeover") or {}).items() if isinstance(v, dict)}
        self.suggest = {a: dict(v) for a, v in (data.get("suggest") or {}).items() if isinstance(v, dict)}
        self.corrections = {
            a: {ph: deque((c for c in lst if isinstance(c, dict)), maxlen=CORR_KEEP) for ph, lst in v.items()
                if isinstance(lst, list)}
            for a, v in (data.get("corrections") or {}).items() if isinstance(v, dict)}

    def store_data(self) -> dict[str, Any]:
        return {"takeover": self.rooms, "suggest": self.suggest,
                "corrections": {a: {ph: list(d) for ph, d in v.items() if d} for a, v in self.corrections.items()}}

    # ---------- taking over ----------

    def readiness(self, area_id: str) -> dict[str, Any]:
        area = self.e.disc.areas.get(area_id)
        return ready_agreement(list(self.e.comparisons.get(area_id, ())), self.e.behaviour_fp(area) if area else None)

    async def async_take_over(self, area_id: str, now: datetime | None = None) -> list[str]:
        """Control mode, and the owner's automations it covers paused (turned off), remembered for "Tag tilbage"."""
        from . import panel

        self.e.area_or_raise(area_id)
        items = panel.switch_over_list(self.e, area_id)
        configs = _configs_by_entity(self.hass)
        await self.e.async_set_control(area_id, True)
        ids = [x["entity_id"] for x in items]
        if ids:
            await self.hass.services.async_call("automation", "turn_off", {"entity_id": ids}, blocking=True)
        room = self.rooms.setdefault(area_id, {})
        room["since"] = (now or dt_util.utcnow()).isoformat()
        known = {p["entity_id"] for p in room.get("paused", [])}
        room.setdefault("paused", [])
        for x in items:
            if x["entity_id"] not in known:
                cfg = configs.get(x["entity_id"]) or {}
                room["paused"].append({"alias": x["alias"], "entity_id": x["entity_id"], "id": cfg.get("id")})
        room.pop("snooze", None)
        await self._save()
        return ids

    async def async_take_back(self, area_id: str) -> list[str]:
        """Shadow again, and the paused automations turned on again (the deleted ones stay deleted)."""
        self.e.area_or_raise(area_id)
        room = self.rooms.pop(area_id, {})
        ids = [p["entity_id"] for p in room.get("paused", []) if self.hass.states.get(p["entity_id"])]
        await self.e.async_set_control(area_id, False)
        if ids:
            await self.hass.services.async_call("automation", "turn_on", {"entity_id": ids}, blocking=True)
        if room.get("deleted"):
            self.rooms[area_id] = {"deleted": room["deleted"]}  # still restorable
        await self._save()
        return ids

    # ---------- deleting the old automations ----------

    def _still_off(self, room: dict[str, Any]) -> list[dict[str, Any]]:
        """Paused automations still there and still off; one the owner turned on again is kept for good."""
        out = []
        for p in room.get("paused", []):
            st = self.hass.states.get(p["entity_id"])
            if st is None:
                continue
            if st.state == "on":
                if p["entity_id"] not in room.setdefault("kept", []):
                    room["kept"].append(p["entity_id"])
                continue
            if p["entity_id"] in room.get("kept", []):
                continue
            out.append(p)
        return out

    def delete_list(self, area_id: str) -> list[dict[str, Any]]:
        """The paused automations, each made in the UI (deletable) or in a YAML file (the owner removes it)."""
        room = self.rooms.get(area_id) or {}
        ui_ids = _ui_ids(self.hass)
        out = []
        for p in self._still_off(room):
            ui = bool(p.get("id")) and str(p["id"]) in ui_ids
            out.append({"alias": p["alias"], "entity_id": p["entity_id"], "ui": ui,
                        "file": None if ui else _yaml_file(self.hass, p["alias"])})
        return out

    def delete_due(self, area_id: str, now: datetime | None = None) -> bool:
        room = self.rooms.get(area_id)
        if not room or not room.get("since") or not self.e.is_control(area_id) or not self._still_off(room):
            return False
        now = now or dt_util.utcnow()
        snooze = dt_util.parse_datetime(room["snooze"]) if room.get("snooze") else None
        if snooze and now < snooze:
            return False
        since = dt_util.parse_datetime(room["since"])
        return bool(since) and now - since >= timedelta(days=DELETE_AFTER_D)

    async def async_snooze(self, area_id: str, now: datetime | None = None) -> None:
        """"Vent": ask again in 14 days."""
        room = self.rooms.get(area_id)
        if not room:
            raise ServiceValidationError("Nothing to delete here")
        room["snooze"] = ((now or dt_util.utcnow()) + timedelta(days=DELETE_AFTER_D)).isoformat()
        await self._save()

    async def async_delete(self, area_id: str) -> dict[str, list[str]]:
        """"Slet": the UI automations deleted (their full config kept for "Gendan"); YAML ones only listed."""
        room = self.rooms.get(area_id)
        if not room:
            raise ServiceValidationError("Nothing to delete here")
        items = self.delete_list(area_id)
        ui = [x for x in items if x["ui"]]
        deleted: list[str] = []
        if ui:
            by_id = {str(p["entity_id"]): p for p in room.get("paused", [])}
            wanted = {str(by_id[x["entity_id"]]["id"]) for x in ui}
            removed = await self.hass.async_add_executor_job(_remove_ui, Path(self.hass.config.config_dir), wanted)
            for cfg in removed:
                room.setdefault("deleted", []).append({"alias": str(cfg.get("alias") or cfg.get("id")),
                                                       "id": str(cfg.get("id")), "config": cfg})
                deleted.append(str(cfg.get("alias") or cfg.get("id")))
            room["paused"] = [p for p in room.get("paused", []) if str(p.get("id")) not in
                              {str(c.get("id")) for c in removed}]
            if removed:
                await self.hass.services.async_call("automation", "reload", {}, blocking=True)
        room.pop("snooze", None)
        await self._save()
        return {"deleted": deleted, "yaml": [x["alias"] for x in items if not x["ui"]]}

    async def async_restore(self, area_id: str, automation_id: str | None = None) -> list[str]:
        """"Gendan": the deleted automations back in the automation editor, exactly as they were (off)."""
        room = self.rooms.get(area_id) or {}
        gone = [d for d in room.get("deleted", []) if automation_id in (None, d["id"])]
        if not gone:
            raise ServiceValidationError("Nothing to restore")
        await self.hass.async_add_executor_job(_add_ui, Path(self.hass.config.config_dir), [d["config"] for d in gone])
        await self.hass.services.async_call("automation", "reload", {}, blocking=True)
        room["deleted"] = [d for d in room.get("deleted", []) if d not in gone]
        configs = {str(c.get("id")): c for c in [d["config"] for d in gone]}
        await self.hass.async_block_till_done()
        ids = []
        for eid, cfg in _configs_by_entity(self.hass).items():
            if str(cfg.get("id")) in configs:
                ids.append(eid)
                room.setdefault("paused", []).append({"alias": str(cfg.get("alias") or cfg.get("id")),
                                                      "entity_id": eid, "id": str(cfg.get("id"))})
        if ids and self.e.is_control(area_id):
            await self.hass.services.async_call("automation", "turn_off", {"entity_id": ids}, blocking=True)
        await self._save()
        return [str(c.get("alias") or c.get("id")) for c in configs.values()]

    # ---------- suggestions: Glow Pilot's own ways, one tap each ----------

    @callback
    def correction(self, area: Area, light: str, pct: int, now: datetime | None = None) -> None:
        """A lamp turned up or down by hand while on: what the owner wanted there, at that time of day."""
        now = now or dt_util.now()
        phase = "night" if circadian.is_night(now, self.e.night_of(area)) else "day"
        target = self.e.room_target(area, now, light=light)
        d = self.corrections.setdefault(area.area_id, {}).setdefault(phase, deque(maxlen=CORR_KEEP))
        d.append({"light": light, "pct": int(pct), "was": int(target.brightness_pct),
                  "time": now.isoformat(timespec="minutes")})
        self.e.store.async_delay_save(self.e._store_data, 30)

    def _correction_suggestion(self, area: Area) -> list[dict[str, Any]]:
        out = []
        for phase, d in (self.corrections.get(area.area_id) or {}).items():
            last = list(d)[-5:]
            ups = [c for c in last if c["pct"] - c["was"] >= CORR_DIFF]
            downs = [c for c in last if c["was"] - c["pct"] >= CORR_DIFF]
            pick = ups if len(ups) >= CORR_MIN else downs if len(downs) >= CORR_MIN else None
            if not pick:
                continue
            levels = sorted(c["pct"] for c in pick)
            level = levels[len(levels) // 2]
            key = "day_pct" if phase == "day" else "night_pct"
            if self.e.value(area, key) == level:
                continue
            out.append({"key": f"level_{phase}", "kind": "level", "phase": phase, "value": level,
                        "from": self.e.value(area, key), "count": len(pick),
                        "direction": "up" if pick is ups else "down"})
        return out

    def suggestions(self, area: Area) -> list[dict[str, Any]]:
        """What Glow Pilot could do better here, each one tap (dismissed ones left out)."""
        a_id = area.area_id
        smart = self.e.smart(area)
        dismissed = set((self.suggest.get(a_id) or {}).get("dismissed", []))
        out: list[dict[str, Any]] = []
        s = self.e.settings(area)
        for key in ("follow_day", "daylight", "night_light"):
            if key in smart or key in dismissed:
                continue
            if key == "daylight" and not s["lux_sensors"]:
                continue  # no light sensor here: nothing to measure the daylight by
            out.append({"key": key, "kind": "smart"})
        out += [x for x in self._correction_suggestion(area) if x["key"] not in dismissed]
        undo = (self.suggest.get(a_id) or {}).get("undo") or {}
        return [{**x, "undoable": False} for x in out] + [{"key": k, "kind": "undo", "undoable": True} for k in undo]

    async def async_apply(self, area_id: str, key: str) -> None:
        """One tap: switch the suggestion on (and remember how it was, for one tap back)."""
        area = self.e.area_or_raise(area_id)
        own = self.e.room_values.get(area_id, {})
        rec = self.suggest.setdefault(area_id, {})
        undo = rec.setdefault("undo", {})
        if key in ("follow_day", "daylight", "night_light"):
            undo[key] = own.get("smart")
            smart = self.e.smart(area)
            await self.e.async_set_room_values(area_id, {"smart": [x for x in ("follow_day", "daylight", "night_light")
                                                                    if x in smart or x == key]})
        elif key in ("level_day", "level_night"):
            sug = next((x for x in self._correction_suggestion(area) if x["key"] == key), None)
            if not sug:
                raise ServiceValidationError("That suggestion isn't there any more")
            field = "day_pct" if key == "level_day" else "night_pct"
            undo[key] = own.get(field)
            await self.e.async_set_room_values(area_id, {field: sug["value"]})
            self.corrections.get(area_id, {}).pop(sug["phase"], None)
        else:
            raise ServiceValidationError(f"Unknown suggestion {key!r}")
        await self._save()

    async def async_undo(self, area_id: str, key: str) -> None:
        """One tap back: as it was before the suggestion."""
        area = self.e.area_or_raise(area_id)
        undo = (self.suggest.get(area_id) or {}).get("undo") or {}
        if key not in undo:
            raise ServiceValidationError("Nothing to undo")
        prev = undo.pop(key)
        if key in ("follow_day", "daylight", "night_light"):
            if prev is None:
                smart = [x for x in self.e.smart(area) if x != key]
                learned_default = self.e.learned_values(area)["smart"]
                await self.e.async_set_room_values(area_id, {"smart": None if smart == (
                    learned_default if learned_default is not None else self.e.default_values(area)["smart"]) else smart})
            else:
                await self.e.async_set_room_values(area_id, {"smart": prev})
        else:
            await self.e.async_set_room_values(area_id, {"day_pct" if key == "level_day" else "night_pct": prev})
        await self._save()

    async def async_dismiss(self, area_id: str, key: str) -> None:
        self.e.area_or_raise(area_id)
        lst = self.suggest.setdefault(area_id, {}).setdefault("dismissed", [])
        if key not in lst:
            lst.append(key)
        await self._save()

    # ---------- panel ----------

    def room_info(self, area: Area) -> dict[str, Any]:
        a_id = area.area_id
        room = self.rooms.get(a_id) or {}
        paused = []
        for p in room.get("paused", []):
            st = self.hass.states.get(p["entity_id"])
            paused.append({**p, "state": st.state if st else None})
        return {
            "readiness": self.readiness(a_id),
            "since": room.get("since"),
            "paused": paused,
            "delete_due": self.delete_due(a_id),
            "delete": self.delete_list(a_id) if self.delete_due(a_id) else [],
            "deleted": [{"alias": d["alias"], "id": d["id"]} for d in room.get("deleted", [])],
            "suggestions": self.suggestions(area),
            "smart": self.e.smart(area),
            "copied": self.e.copied(area),
        }

    async def _save(self) -> None:
        await self.e.store.async_save(self.e._store_data())
        self.e._notify()


# ---------- the automation editor's own file (what its config API reads and writes) ----------

def _configs_by_entity(hass: Any) -> dict[str, dict[str, Any]]:
    component = hass.data.get("automation")
    out = {}
    for ent in getattr(component, "entities", None) or []:
        cfg = getattr(ent, "raw_config", None)
        if isinstance(cfg, dict) and getattr(ent, "entity_id", None):
            out[ent.entity_id] = cfg
    return out


def _read_ui(config_dir: Path) -> list[dict[str, Any]]:
    from .importer import _load

    data = _load(config_dir / UI_FILE)
    return [a for a in data if isinstance(a, dict)] if isinstance(data, list) else []


def _ui_ids(hass: Any) -> set[str]:
    """Ids of the automations made in the UI (in automations.yaml): those the editor can delete."""
    cache = getattr(hass, "_glow_ui_ids", None)
    path = Path(hass.config.config_dir) / UI_FILE
    try:
        mtime = path.stat().st_mtime
    except OSError:
        return set()
    if cache and cache[0] == mtime:
        return cache[1]
    ids = {str(a.get("id")) for a in _read_ui(Path(hass.config.config_dir)) if a.get("id") is not None}
    try:
        hass._glow_ui_ids = (mtime, ids)
    except AttributeError:
        pass
    return ids


def _yaml_file(hass: Any, alias: str) -> str | None:
    """The YAML file (a package …) an automation lives in, for "remove it yourself" - read only, never edited."""
    base = Path(hass.config.config_dir)
    for path in sorted((base / "packages").glob("*.yaml")) + [base / "automations.yaml"]:
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            continue
        if alias and alias in text:
            return str(path.relative_to(base))
    return None


def _write_ui(config_dir: Path, autos: list[dict[str, Any]]) -> None:
    from homeassistant.util.yaml import dump

    path = config_dir / UI_FILE
    tmp = path.with_suffix(".yaml.glowtmp")
    tmp.write_text(dump(autos), encoding="utf-8")
    tmp.replace(path)


def _remove_ui(config_dir: Path, ids: set[str]) -> list[dict[str, Any]]:
    """Delete automations from the editor's file, as its config API does; returns their full configs."""
    import re

    try:
        text = (config_dir / UI_FILE).read_text(encoding="utf-8")
    except OSError:
        return []
    if re.search(r"(^|[\s:])!(secret|include\w*|env_var|input)\b", text):
        # tags the safe reader can't keep: never rewrite the file (the owner deletes in the editor instead)
        raise ServiceValidationError(f"{UI_FILE} uses !secret/!include: delete them in the automation editor")
    autos = _read_ui(config_dir)
    keep = [a for a in autos if str(a.get("id")) not in ids]
    removed = [a for a in autos if str(a.get("id")) in ids]
    if removed:
        _write_ui(config_dir, keep)
    return removed


def _add_ui(config_dir: Path, configs: list[dict[str, Any]]) -> None:
    autos = _read_ui(config_dir)
    have = {str(a.get("id")) for a in autos}
    autos += [c for c in configs if str(c.get("id")) not in have]
    _write_ui(config_dir, autos)
