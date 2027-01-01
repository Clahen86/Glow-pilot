/* Glow Pilot cards: one room (moods, brightness, warmth) and an overview of every room. No dependencies.
   Look: "ambient glow and glass" – a dark smoked-glass card whose glow follows the colour of the room's lights. */

const TEXT = {
  en: {
    moods: "Moods", save: "Save the light", name: "New name", ok: "Save", cancel: "Cancel",
    del: "Delete", keep: "Keep", delQ: (n) => `Delete “${n}”?`, off: "Off", allOn: "All on",
    nOn: (a, b) => `${a} of ${b} on`, bright: "Brightness", warm: "Warmth",
    shadow: "Shadow mode – Glow Pilot only watches here. Moods and sliders still work.",
    control: "Glow Pilot runs the lights here", noRoom: (a) => `Glow Pilot has no room called “${a}” with lights.`,
    noArea: "Pick a room: area: living_room", loading: "Loading…", notLoaded: "Glow Pilot is not set up yet.",
    rooms: "Lights", roomsOn: (a, b) => `${a} of ${b} rooms on`, lights: (n) => (n === 1 ? "1 light" : `${n} lights`),
    lamps: "Lamps", all: "All", done: "Done", effect: "Effect", colour: "Colour", on: "On", moodFor: (n) => `Mood for ${n}`,
    away: "Not connected", saveIn: "Save the light as it is now in", resetQ: "Bring back the original", resetB: (n) => `Original ${n}`,
  },
  da: {
    moods: "Stemninger", save: "Gem lyset", name: "Nyt navn", ok: "Gem", cancel: "Annuller",
    del: "Slet", keep: "Behold", delQ: (n) => `Slet „${n}“?`, off: "Slukket", allOn: "Alle tændt",
    nOn: (a, b) => `${a} af ${b} tændt`, bright: "Lysstyrke", warm: "Varme",
    shadow: "Skyggetilstand – Glow Pilot kigger kun med her. Stemninger og skydere virker stadig.",
    control: "Glow Pilot styrer lyset her", noRoom: (a) => `Glow Pilot har intet rum med lys, der hedder „${a}“.`,
    noArea: "Vælg et rum: area: stue", loading: "Henter…", notLoaded: "Glow Pilot er ikke sat op endnu.",
    rooms: "Lys", roomsOn: (a, b) => `${a} af ${b} rum tændt`, lights: (n) => (n === 1 ? "1 lys" : `${n} lys`),
    lamps: "Lamper", all: "Alle", done: "Færdig", effect: "Effekt", colour: "Farve", on: "Tændt", moodFor: (n) => `Stemning for ${n}`,
    away: "Uden forbindelse", saveIn: "Gem lyset, som det er nu, i", resetQ: "Få den oprindelige tilbage", resetB: (n) => `Oprindelig ${n}`,
  },
};
// Zigbee bulbs list their identify blinks as effects ("blink", "okay" …): not a light show, never offered
const NO_FX = ["", "none", "off", "solid", "static", "no effect", "stop", "blink", "breathe", "okay", "channel_change", "finish_effect", "stop_effect"];
const realFx = (list) => (list || []).filter((e) => !NO_FX.includes(String(e).trim().toLowerCase()));
const AMBER = [255, 176, 64]; // default glow when the light colour is unknown
const OFF_GLOW = [150, 120, 110]; // dim neutral when everything is off

/** Look of each mood tile: icon, two tints and the icon colour. Own moods share one look. */
const MOOD_LOOK = {
  cosy: { icon: "mdi:candle", t1: "#e3822a", t2: "#8a3c10", ic: "#ffd98a" },
  film: { icon: "mdi:movie-open", t1: "#5b3fc4", t2: "#26267a", ic: "#d6bcff" },
  dinner: { icon: "mdi:silverware-fork-knife", t1: "#a3302a", t2: "#4e1216", ic: "#ffc4aa" },
  christmas: { icon: "mdi:pine-tree", t1: "#1f5a2e", t2: "#8c1d2a", ic: "#ffe07a" },
  bright: { icon: "mdi:white-balance-sunny", t1: "#4a5a86", t2: "#262c4a", ic: "#ffe08a" },
  night: { icon: "mdi:weather-night", t1: "#3b2b80", t2: "#1f1646", ic: "#ffbc90" },
  auto: { icon: "mdi:brightness-auto", t1: "#1d6f8f", t2: "#14304a", ic: "#9be7ff" },
};
const OWN_LOOK = { icon: "mdi:calendar-star", t1: "#93305f", t2: "#46163a", ic: "#ffb8d0" };
const ROOM_ICON = {
  living: "mdi:sofa-outline", kitchen: "mdi:pot-steam-outline", hallway: "mdi:hanger", bathroom: "mdi:shower-head",
  bedroom: "mdi:bed-outline", kids: "mdi:teddy-bear", other: "mdi:lightbulb-outline",
};

const esc = (s) =>
  String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

function tr(hass) {
  return (hass?.locale?.language || hass?.language || "en").startsWith("da") ? TEXT.da : TEXT.en;
}

function moodLook(m) {
  if (MOOD_LOOK[m.key] && !m.own) return MOOD_LOOK[m.key];
  if (m.own) return OWN_LOOK;
  return { icon: m.icon, t1: m.accent, t2: "#2a1a22", ic: "#fff1e0" };
}

// ---------- light colour ----------

const clamp = (v) => Math.max(0, Math.min(255, Math.round(v)));

function kelvinRgb(k) {
  const t = Math.max(1000, Math.min(12000, k)) / 100;
  const r = t <= 66 ? 255 : 329.698727446 * (t - 60) ** -0.1332047592;
  const g = t <= 66 ? 99.4708025861 * Math.log(t) - 161.1195681661 : 288.1221695283 * (t - 60) ** -0.0755148492;
  const b = t >= 66 ? 255 : t <= 19 ? 0 : 138.5177312231 * Math.log(t - 10) - 305.0447927307;
  return [clamp(r), clamp(g), clamp(b)];
}

function hsRgb(h, s) {
  const sat = Math.max(0, Math.min(100, s)) / 100;
  const f = (n) => {
    const k = (n + h / 60) % 6;
    return 255 * (1 - sat * Math.max(0, Math.min(k, 4 - k, 1)));
  };
  return [clamp(f(5)), clamp(f(3)), clamp(f(1))];
}

/** Colour a light shows: rgb_color, hs_color or colour temperature; null when it doesn't say. */
function lightRgb(a) {
  if (Array.isArray(a.rgb_color) && a.rgb_color.length >= 3) return a.rgb_color.slice(0, 3).map(clamp);
  if (Array.isArray(a.hs_color) && a.hs_color.length >= 2) return hsRgb(Number(a.hs_color[0]), Number(a.hs_color[1]));
  if (typeof a.color_temp_kelvin === "number") return kelvinRgb(a.color_temp_kelvin);
  return null;
}

/** Bring a colour up to full value so the glow stays vivid at low brightness. */
const vivid = (c) => {
  const m = Math.max(...c, 1);
  return c.map((x) => clamp((x * 255) / m));
};
const dist = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);
const lift = (c, p) => c.map((x) => clamp(x + (255 - x) * p));

/** Glow of a room: brightness-weighted mean colour of the lights that are on, the two most different colours
    (for the two spots) and how strong it should be. Amber when the colour is unknown, dim neutral when off. */
function glowOf(on) {
  const cols = on.map((s) => {
    const a = s.attributes || {};
    return { c: lightRgb(a), w: Math.max(0.1, (typeof a.brightness === "number" ? a.brightness : 255) / 255) };
  });
  if (!cols.length) return { rgb: OFF_GLOW, c1: OFF_GLOW, c2: OFF_GLOW, level: 0 };
  const known = cols.filter((x) => x.c);
  if (!known.length) {
    const lvl = cols.reduce((a, x) => a + x.w, 0) / cols.length;
    return { rgb: AMBER, c1: AMBER, c2: AMBER, level: lvl };
  }
  const tw = known.reduce((a, x) => a + x.w, 0);
  const rgb = vivid([0, 1, 2].map((i) => known.reduce((a, x) => a + x.c[i] * x.w, 0) / tw));
  const c1 = vivid(known.reduce((best, x) => (x.w > best.w ? x : best)).c);
  const c2 = vivid(known.reduce((best, x) => (dist(vivid(x.c), c1) > dist(best, c1) ? vivid(x.c) : best), c1));
  return { rgb, c1, c2, level: cols.reduce((a, x) => a + x.w, 0) / cols.length };
}

/** Live look of a room from the light states: how many on, mean brightness, colour temperature and glow. */
function live(hass, room) {
  const states = room.lights.map((l) => hass.states[l.entity_id]).filter(Boolean);
  const on = states.filter((s) => s.state === "on");
  const bri = on.map((s) => s.attributes.brightness).filter((b) => typeof b === "number");
  const kel = on.map((s) => s.attributes.color_temp_kelvin).filter((k) => typeof k === "number");
  const moodState = room.mood_entity ? hass.states[room.mood_entity] : null;
  const mood = moodState ? (moodState.state !== "none" ? moodState.state : null) : room.mood;
  const ctl = room.control_entity ? hass.states[room.control_entity] : null;
  return {
    total: states.length,
    on: on.length,
    pct: bri.length ? Math.max(1, Math.round((bri.reduce((a, b) => a + b, 0) / bri.length) * 100 / 255)) : on.length ? 100 : 0,
    kelvin: kel.length ? Math.round(kel.reduce((a, b) => a + b, 0) / kel.length / 50) * 50 : null,
    glow: glowOf(on),
    mood,
    mode: ctl ? (ctl.state === "on" ? "control" : "shadow") : room.mode,
    options: moodState?.attributes?.options || null,
    sig: JSON.stringify([
      states.map((s) => [s.state, s.attributes.brightness, s.attributes.color_temp_kelvin, s.attributes.rgb_color,
        s.attributes.hs_color, s.attributes.effect]),
      moodState?.state, moodState?.attributes?.options, ctl?.state,
    ]),
  };
}

/** CSS variables for a glow: --g (mean), --g1/--g2 (spots), --gl (light tint) and --gi (strength 0..1). */
function glowVars(g) {
  // lights off: a faint warm glow in Glow Pilot's own look - a dashboard's design (Dash Pilot) can turn it off
  const gi = g.level ? (0.55 + 0.45 * Math.min(1, g.level * 1.6)).toFixed(2) : "var(--dp-off-glow, 0.25)";
  return `--g:${g.rgb.join(",")};--g1:${g.c1.join(",")};--g2:${g.c2.join(",")};--gl:${lift(g.rgb, 0.35).join(",")};--gi:${gi}`;
}

function findRoom(rooms, area) {
  const want = String(area || "").trim().toLowerCase();
  return rooms.find((r) => r.area_id === want) || rooms.find((r) => r.name.toLowerCase() === want) || null;
}

// ---------- styles ----------

const BASE_CSS = `
  :host {
    display: block;
    /* a dashboard's design (Dash Pilot) can hand its own colours in; otherwise the warm look */
    --gp-text: var(--dp-fg, #fbf1e8); --gp-muted: var(--dp-muted, #c4ada1); --gp-faint: var(--dp-faint, #a08a80); --gp-amber: #ffb43c; --gp-gold: #ffc94d;
    --g: ${AMBER.join(",")}; --g1: var(--g); --g2: var(--g); --gl: 255,214,150; --gi: .6;
  }
  ha-card {
    overflow: hidden; height: 100%; box-sizing: border-box; position: relative; isolation: isolate;
    color: var(--gp-text); --primary-text-color: var(--gp-text); --secondary-text-color: var(--gp-muted);
    border-radius: var(--dp-radius, 24px); border: 1px solid var(--dp-line, rgba(255, 214, 180, .14));
    box-shadow: var(--dp-shadow, 0 10px 30px rgba(20, 6, 12, .35), inset 0 1px 0 rgba(255, 240, 225, .07));
    background:
      radial-gradient(60% 34% at 12% 4%, rgba(var(--g1), calc(.40 * var(--gi))), transparent 70%),
      radial-gradient(120% 70% at 14% -6%, rgba(var(--g1), calc(.36 * var(--gi))), transparent 64%),
      radial-gradient(70% 45% at 30% -2%, rgba(var(--g2), calc(.26 * var(--gi))), transparent 70%),
      var(--dp-corner, radial-gradient(120% 70% at 100% 108%, rgba(120, 38, 84, .32), transparent 62%)),
      var(--dp-base, linear-gradient(165deg, #2f1d20 0%, #24161b 55%, #1b1016 100%));
  }
  .msg { padding: 18px; color: var(--gp-muted); }
  button { font: inherit; color: inherit; }
  ha-icon { color: inherit; }
  .switch {
    position: relative; flex: none; width: 58px; height: 34px; border-radius: 17px; border: 0; padding: 0;
    cursor: pointer; transition: background .25s, box-shadow .25s; -webkit-tap-highlight-color: transparent;
    background: var(--dp-off, rgba(255, 255, 255, .12)); box-shadow: inset 0 1px 3px rgba(0, 0, 0, .35);
  }
  .switch::before { content: ""; position: absolute; inset: -6px -2px; } /* 44px touch target */
  .switch::after {
    content: ""; position: absolute; top: 4px; left: 4px; width: 26px; height: 26px; border-radius: 50%;
    background: radial-gradient(circle at 40% 35%, #fffaf2, #f1dcc6); box-shadow: 0 1px 4px rgba(0,0,0,.45);
    transition: transform .25s cubic-bezier(.3,.7,.4,1);
  }
  .switch.on {
    background: var(--dp-accent-fill, linear-gradient(90deg, #ffa21f, var(--gp-amber) 60%, #ffc458));
    box-shadow: var(--dp-accent-glow, 0 0 16px rgba(255, 170, 50, .45)), inset 0 1px 0 rgba(255, 255, 255, .25);
  }
  .switch.on::after { transform: translateX(24px); }
  .switch:focus-visible, .mood:focus-visible, .track input:focus-visible + .knob { outline: 2px solid var(--dp-accent, var(--gp-gold)); outline-offset: 2px; }
  .err { font-size: 13px; color: #ffab9a; }
  @media (prefers-reduced-motion: reduce) {
    *, *::before, *::after, ha-card { transition: none !important; animation: none !important; }
  }
`;

const CARD_CSS = `${BASE_CSS}
  .wrap { padding: 18px 18px 14px; display: flex; flex-direction: column; gap: 16px; }
  .head { display: flex; align-items: flex-start; gap: 14px; min-height: 64px; }
  .spots { position: relative; flex: none; width: 96px; height: 70px; margin: -10px 0 0 0; }
  .spot { position: absolute; top: 0; }
  .spot.s1 { left: 6px; width: 46px; --h: 44px; --c: var(--g1); }
  .spot.s2 { left: 60px; width: 30px; --h: 30px; top: 18px; --c: var(--g2); }
  .spot.s2 .can { border-radius: 6px 6px 8px 8px; }
  .spot .can {
    position: relative; z-index: 1; display: block; height: var(--h); border-radius: 7px 7px 9px 9px;
    background: linear-gradient(90deg, #160e0d, #45332e 40%, #2a1c19 70%, #140c0b);
    box-shadow: inset 0 -3px 0 rgba(0,0,0,.55), 0 3px 8px rgba(0,0,0,.45);
  }
  .spot .lens {
    position: absolute; z-index: 2; left: 10%; right: 10%; bottom: -4px; height: 9px; border-radius: 50%;
    background: rgba(120, 104, 98, .55); transition: background .5s, box-shadow .5s;
  }
  .spot .beam {
    position: absolute; left: 50%; top: calc(var(--h) - 14px); width: 170px; height: 150px; transform: translateX(-50%);
    background: radial-gradient(45% 42% at 50% 10%, rgba(var(--c), calc(.7 * var(--gi))), transparent 72%);
    -webkit-mask: linear-gradient(transparent, #000 14%); mask: linear-gradient(transparent, #000 14%);
    pointer-events: none; opacity: 0; transition: opacity .5s;
  }
  .lit .spot .lens {
    background: radial-gradient(circle at 50% 45%, #fffdf6 20%, rgb(var(--gl)) 55%, rgb(var(--c)) 90%);
    box-shadow: 0 0 8px 2px rgba(var(--c), .9), 0 6px 26px 10px rgba(var(--c), calc(.6 * var(--gi)));
  }
  .lit .spot .beam { opacity: 1; }
  .titles { flex: 1; min-width: 0; padding-top: 4px; }
  /* a dashboard that already shows the room's name above can hide it here */
  .name { display: var(--dp-gp-name, block); font-size: 28px; font-weight: 600; line-height: 1.15; letter-spacing: .005em; overflow: hidden;
    text-overflow: ellipsis; white-space: nowrap; text-shadow: 0 1px 12px rgba(0,0,0,.35); }
  .sub { font-size: 13px; color: var(--gp-muted); margin-top: 3px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .head .switch { margin-top: 8px; }
  .ctl { display: flex; flex-direction: column; gap: 2px; }
  .ctl .row { display: flex; align-items: center; gap: 10px; font-size: 16px; font-weight: 500; }
  .ctl .row ha-icon { --mdc-icon-size: 24px; color: #f3d8b6; }
  .ctl .row .v { margin-left: auto; font-variant-numeric: tabular-nums; color: var(--gp-text); }
  .track { position: relative; height: 44px; margin-left: 34px; }
  .rail {
    position: absolute; left: 0; right: 0; top: 13px; height: 18px; border-radius: 9px; overflow: hidden;
    background: rgba(255, 255, 255, .08); box-shadow: inset 0 1px 3px rgba(0,0,0,.45), 0 1px 0 rgba(255,255,255,.05);
  }
  .fill {
    position: absolute; inset: 0 auto 0 0; border-radius: 9px; pointer-events: none;
    background: linear-gradient(90deg, rgba(var(--g), .85), rgb(var(--gl)));
    box-shadow: 0 0 14px rgba(var(--g), .55);
  }
  .k .rail { background: linear-gradient(90deg, #ff7414, #ffad48 22%, #ffe0b4 52%, #ece6f2 74%, #8f9fc9); opacity: .92; }
  .knob {
    position: absolute; top: 7px; width: 30px; height: 30px; border-radius: 50%; pointer-events: none;
    left: calc(15px + (100% - 30px) * var(--p) / 100); transform: translateX(-50%);
    background: radial-gradient(circle at 40% 35%, #fffcf6, #f4dfc8);
    box-shadow: 0 0 0 1px rgba(0,0,0,.18), 0 2px 6px rgba(0,0,0,.45), 0 0 18px rgba(var(--g), .65);
  }
  .k .knob { box-shadow: 0 0 0 1px rgba(0,0,0,.18), 0 2px 6px rgba(0,0,0,.45), 0 0 14px rgba(255, 220, 170, .45); }
  .track input {
    position: absolute; inset: 0; width: 100%; height: 100%; margin: 0; opacity: 0; cursor: pointer; touch-action: pan-y;
  }
  .moods { display: grid; grid-template-columns: repeat(auto-fill, minmax(76px, 1fr)); gap: 10px; margin-top: 2px; }
  .mood {
    position: relative; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 6px;
    min-height: 88px; padding: 10px 4px; box-sizing: border-box; border-radius: 16px; cursor: pointer; user-select: none;
    -webkit-tap-highlight-color: transparent;
    background:
      radial-gradient(120% 95% at 25% 10%, color-mix(in srgb, var(--t1) 78%, transparent), transparent 72%),
      radial-gradient(100% 100% at 100% 100%, color-mix(in srgb, var(--t2) 85%, transparent), transparent 75%),
      rgba(255, 255, 255, .04);
    border: 1.5px solid rgba(255, 235, 220, .10);
    box-shadow: inset 0 1px 0 rgba(255, 255, 255, .10), 0 4px 12px rgba(0, 0, 0, .22);
    transition: border-color .25s, box-shadow .25s, transform .12s;
  }
  .mood:hover { border-color: rgba(255, 235, 220, .22); }
  .mood:active { transform: scale(.96); }
  .mood .mi { display: grid; place-items: center; color: var(--ic); background: radial-gradient(closest-side, color-mix(in srgb, var(--ic) 22%, transparent), transparent); }
  .mood .mi ha-icon { --mdc-icon-size: 34px; }
  .mood .ml {
    font-size: 14px; font-weight: 500; line-height: 1.2; max-width: 100%; padding: 0 4px; box-sizing: border-box; color: var(--gp-text);
    text-align: center; overflow-wrap: normal; word-break: normal; hyphens: auto; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden;
    text-shadow: 0 1px 3px rgba(0,0,0,.45);
  }
  .mood .ml.long { font-size: 12px; letter-spacing: -.2px; padding: 0 2px; }
  .mood.active {
    border: 2px solid var(--gp-gold);
    box-shadow: 0 0 18px rgba(255, 190, 60, .55), inset 0 0 18px rgba(255, 200, 90, .28), inset 0 1px 0 rgba(255,255,255,.2);
  }
  .mood.add { background: rgba(255, 255, 255, .055); --ic: #f3e6da; }
  .mood.add .mi { background: none; }
  .mood.add .mi ha-icon { --mdc-icon-size: 32px; }
  .mood .del {
    position: absolute; top: 4px; right: 4px; width: 22px; height: 22px; border-radius: 50%; border: 0; padding: 0;
    display: grid; place-items: center; cursor: pointer; --mdc-icon-size: 14px; color: var(--gp-text); background: rgba(0, 0, 0, .35);
  }
  .mood .del::before { content: ""; position: absolute; inset: -10px; }
  .bar { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
  .bar .q { flex: 1; font-size: 15px; }
  .bar input {
    flex: 1; min-width: 0; height: 44px; box-sizing: border-box; padding: 0 14px; border-radius: 14px; font: inherit; font-size: 15px;
    color: var(--gp-text); background: rgba(0, 0, 0, .25); border: 1.5px solid rgba(255, 230, 210, .18); outline: none;
  }
  .bar input::placeholder { color: var(--gp-faint); }
  .bar input:focus { border-color: var(--gp-gold); }
  .btn { height: 44px; padding: 0 16px; border-radius: 14px; border: 0; cursor: pointer; font-weight: 600; font-size: 14px;
    background: rgba(255, 255, 255, .10); color: var(--gp-text); }
  .btn.pri { background: linear-gradient(90deg, #ffa21f, var(--gp-amber)); color: #2a1606; }
  .btn.warn { background: #c8473a; color: #fff; }
  .lampt { min-height: 74px; }
  .lampt.off { opacity: .72; }
  .lampt.away { opacity: .45; cursor: default; border-style: dashed; }
  .lampt.away:active { transform: none; }
  .lampt small { font-size: 11px; line-height: 1.15; text-align: center; color: var(--gp-muted); }
  .lab { font-size: 13px; color: var(--gp-muted); }
  .savebox { display: flex; flex-direction: column; gap: 10px; }
  .savebox .pill { min-height: 44px; font-size: 14px; }
  .lampt .mi ha-icon { --mdc-icon-size: 30px; }
  .lampt .rb { display: grid; place-items: center; width: 40px; height: 40px; border-radius: 50%; color: #2a1606;
    background: conic-gradient(#ff5e7e, #ffd34d, #3ddc84, #4dc3ff, #b57bff, #ff5e7e); }
  .lampt .rb ha-icon { --mdc-icon-size: 24px; }
  .lgrid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
  .lt { position: relative; display: flex; align-items: center; gap: 12px; min-height: 66px; padding: 10px 12px 12px; box-sizing: border-box;
    border-radius: 18px; cursor: pointer; text-align: left; color: var(--gp-text); font: inherit; -webkit-tap-highlight-color: transparent;
    background: rgba(255, 255, 255, .05); border: 1px solid rgba(255, 235, 220, .10); transition: background .25s, border-color .25s, transform .12s; }
  .lt:active { transform: scale(.98); }
  .lt.on { background: linear-gradient(135deg, rgba(var(--lc), .24), rgba(var(--lc), .07) 70%); border-color: rgba(var(--lc), .38); }
  .lt.open { border-color: rgba(var(--lc, 255,201,77), .75); box-shadow: 0 0 0 1px rgba(var(--lc, 255,201,77), .45) inset; }
  .lt .ic { width: 42px; height: 42px; border-radius: 50%; flex: none; display: grid; place-items: center; border: 0; padding: 0; cursor: pointer;
    background: rgba(255, 255, 255, .09); color: var(--gp-muted); transition: background .25s, box-shadow .25s, color .25s; }
  .lt .ic ha-icon { --mdc-icon-size: 22px; }
  .lt.on .ic { background: rgb(var(--lc)); color: rgba(40, 20, 10, .85); box-shadow: 0 0 18px rgba(var(--lc), .65); }
  .lt.fx.on .ic { background: conic-gradient(#ff5e7e, #ffd34d, #3ddc84, #4dc3ff, #b57bff, #ff5e7e); box-shadow: 0 0 18px rgba(255, 140, 200, .55); }
  .lt .tx { display: flex; flex-direction: column; min-width: 0; gap: 1px; }
  .lt .nm { font-weight: 600; font-size: 14px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .lt .st { font-size: 12px; color: var(--gp-muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .lt .bar { position: absolute; left: 66px; right: 14px; bottom: 8px; height: 3px; border-radius: 2px; background: rgba(255, 255, 255, .07); overflow: hidden; }
  .lt .bar i { display: block; height: 100%; width: var(--p); background: rgba(var(--lc), .9); border-radius: 2px; }
  .lsheet { border-radius: 20px; padding: 14px 14px 16px; display: flex; flex-direction: column; gap: 12px;
    background: linear-gradient(160deg, rgba(var(--lc, 255,201,77), .12), rgba(0, 0, 0, .25) 60%); border: 1px solid rgba(255, 235, 220, .12); }
  .lsheet .sh { display: flex; align-items: center; gap: 12px; }
  .lsheet .sh .big { width: 46px; height: 46px; border-radius: 50%; display: grid; place-items: center; background: rgb(var(--lc, 255,201,77)); color: rgba(40,20,10,.85);
    box-shadow: 0 0 22px rgba(var(--lc, 255,201,77), .55); flex: none; }
  .lsheet .sh .big.off { background: rgba(255,255,255,.09); color: var(--gp-muted); box-shadow: none; }
  .lsheet .sh .big.fx { background: conic-gradient(#ff5e7e, #ffd34d, #3ddc84, #4dc3ff, #b57bff, #ff5e7e); }
  .lsheet .sh .t { flex: 1; min-width: 0; } .lsheet .sh .t b { display: block; font-size: 17px; } .lsheet .sh .t small { color: var(--gp-muted); font-size: 13px; }
  .lsheet .sh .x { background: rgba(255,255,255,.07); border: 0; color: var(--gp-muted); width: 36px; height: 36px; border-radius: 50%; cursor: pointer; display: grid; place-items: center; }
  .lsheet .ctl .track { margin-left: 0; }
  .lsheet .lab { font-size: 13px; color: var(--gp-muted); margin-bottom: 6px; }
  .sws { display: flex; flex-wrap: wrap; gap: 8px; }
  .sw { width: 32px; height: 32px; border-radius: 50%; border: 2px solid rgba(255, 255, 255, .18); cursor: pointer; box-shadow: 0 2px 8px rgba(0,0,0,.3); padding: 0; }
  .sw.on { border-color: #fff; box-shadow: 0 0 0 2px rgba(255,255,255,.35), 0 0 14px currentColor; }
  .pills { display: flex; flex-wrap: wrap; gap: 8px; }
  .pill { min-height: 38px; padding: 0 14px; border-radius: 999px; border: 1px solid rgba(255, 235, 220, .14); background: rgba(255, 255, 255, .05);
    color: var(--gp-text); font: inherit; font-size: 13px; cursor: pointer; display: inline-flex; align-items: center; gap: 6px; }
  .pill.on { border-color: rgba(255, 201, 77, .8); background: rgba(255, 201, 77, .16); }
  .pill.on::before { content: "✓"; color: var(--gp-gold); font-weight: 700; }
  .pill.fxp.on::before { content: none; }
  .pill .g { width: 14px; height: 14px; border-radius: 50%; background: conic-gradient(#ff5e7e, #ffd34d, #3ddc84, #4dc3ff, #b57bff, #ff5e7e); }
  .foot { display: var(--dp-gp-foot, block); text-align: center; font-size: 13px; color: var(--gp-faint); padding: 2px 8px 0; line-height: 1.35; }
  .compact { padding: 10px; display: flex; gap: 8px; overflow-x: auto; scrollbar-width: none; }
  .compact::-webkit-scrollbar { display: none; }
  .compact .mood { flex: 1 0 74px; min-height: 76px; padding: 8px 4px; gap: 4px; border-radius: 14px; }
  .compact .mood .mi ha-icon { --mdc-icon-size: 28px; }
  .compact .mood .ml { font-size: 13px; }
`;

/** Make what is shown look like `html`, changing only what differs: a bulb reporting its way through a fade moves a
 *  number and a colour, it doesn't build the whole card (styles, icons, sliders) again. */
function patch(root, html) {
  const next = document.createElement("template");
  next.innerHTML = html;
  morph(root, next.content);
}

function morph(from, to) {
  const a = [...from.childNodes], b = [...to.childNodes];
  b.forEach((n, i) => {
    const o = a[i];
    if (!o) { from.appendChild(n); return; }
    if (o.nodeType !== n.nodeType || o.nodeName !== n.nodeName || (o.nodeName === "INPUT" && o.name !== n.name)) { o.replaceWith(n); return; }
    if (o.nodeType !== 1) { if (o.nodeValue !== n.nodeValue) o.nodeValue = n.nodeValue; return; }
    if (o.nodeName === "STYLE") { if (o.textContent !== n.textContent) o.textContent = n.textContent; return; }
    for (const x of [...o.attributes]) if (!n.hasAttribute(x.name)) o.removeAttribute(x.name);
    for (const x of n.attributes) if (o.getAttribute(x.name) !== x.value) o.setAttribute(x.name, x.value);
    if (o.nodeName === "INPUT") { if (o.value !== n.value) o.value = n.value; return; }
    if (o.nodeName !== "HA-ICON") morph(o, n); // (an icon draws itself from its name)
  });
  a.slice(b.length).forEach((o) => o.remove());
}

const DRAW_MS = 350; // while lights fade they report many times a second: draw at most this often
const GHOST_MS = 5000; // what was tapped is shown at once, and this long at most while the lights catch up

class GlowBase extends HTMLElement {
  set hass(hass) {
    this._hass = hass;
    if (!this._rooms && !this._loading) this._load();
    else this._soon();
  }

  /** Draw now, or as soon as the last drawing is long enough ago. A tap is always drawn at once (_render(true)). */
  _soon() {
    if (this._drawTimer) return;
    const wait = DRAW_MS - (Date.now() - (this._drawn || 0));
    if (wait <= 0) { this._drawn = Date.now(); this._render(); return; }
    this._drawTimer = setTimeout(() => { this._drawTimer = null; this._drawn = Date.now(); this._render(); }, wait);
  }

  /** Show what was tapped before Home Assistant and the lights have answered: entity -> {state, attributes}. */
  _ghost(list) {
    const until = Date.now() + GHOST_MS;
    this._ghosts = { ...(this._ghosts || {}) };
    for (const [id, g] of list) this._ghosts[id] = { attributes: {}, ...g, until };
    clearTimeout(this._ghostTimer);
    this._ghostTimer = setTimeout(() => { this._ghosts = null; this._render(true); }, GHOST_MS + 50);
    this._render(true);
  }

  /** Home Assistant's states with what was tapped on top, until the real ones say the same. */
  get _view() {
    if (!this._ghosts) return this._hass;
    const states = { ...this._hass.states };
    for (const [id, g] of Object.entries(this._ghosts)) {
      const s = states[id], a = s?.attributes || {}, w = g.attributes;
      const there = s && s.state === g.state && Object.keys(w).every((k) => Math.abs((a[k] ?? -1e6) - w[k]) <= (k === "brightness" ? 6 : 60));
      if (!s || there || Date.now() > g.until) delete this._ghosts[id];
      else states[id] = { ...s, state: g.state, attributes: { ...a, ...w } };
    }
    if (!Object.keys(this._ghosts).length) this._ghosts = null;
    return { ...this._hass, states };
  }

  /** The lamps of a room (or the picked ones, and the groups they make up) as they will be. */
  _ghostLights(room, { on, pct, kelvin }, picked) {
    const now = (id) => this._hass.states[id];
    let ids = (picked || room.lights.map((l) => l.entity_id)).filter((id) => now(id) && now(id).state !== "unavailable");
    const lit = ids.filter((id) => now(id).state === "on");
    if (!picked && on === undefined && lit.length) ids = lit;
    const off = on === false || pct === 0, set = new Set(ids);
    const groups = (room.lamps || []).filter((l) => l.members.length > 1 && l.members.some((m) => set.has(m))).map((l) => l.entity_id);
    this._ghost([...ids, ...groups].filter(now).map((id) => {
      const a = now(id).attributes, attributes = {};
      if (!off && pct !== undefined && typeof a.brightness === "number") attributes.brightness = Math.round(pct * 2.55);
      if (!off && kelvin !== undefined && typeof a.color_temp_kelvin === "number") attributes.color_temp_kelvin = kelvin;
      return [id, { state: off ? "off" : "on", attributes }];
    }));
  }

  get hass() {
    return this._hass;
  }

  // The rooms come from Glow Pilot once for every card on the page (not once per room), and the last answer is kept
  // on this device: the card shows at once when the dashboard opens and is brought up to date a moment after
  async _load() {
    this._loading = true;
    const kept = GlowBase._kept();
    if (kept) {
      this._rooms = structuredClone(kept.rooms); this._loaded = kept.loaded;
      this._render(true);
    }
    const res = await GlowBase._fetch(this._hass);
    if (res) { this._rooms = structuredClone(res.rooms); this._loaded = res.loaded; }
    else if (!this._rooms) { this._rooms = []; this._loaded = false; }
    this._loading = false;
    this._render(true);
  }

  static _kept() {
    if (GlowBase._mem) return GlowBase._mem;
    try { const k = JSON.parse(localStorage.getItem("glow_pilot_rooms") || "null"); if (k && Array.isArray(k.rooms)) GlowBase._mem = k; } catch (err) { /* nothing kept */ }
    return GlowBase._mem || null;
  }

  static _fetch(hass) {
    if (GlowBase._inflight) return GlowBase._inflight;
    GlowBase._inflight = hass.callWS({ type: "glow_pilot/rooms" })
      .then((res) => {
        const v = { rooms: res.rooms || [], loaded: res.loaded !== false };
        GlowBase._mem = v;
        try { localStorage.setItem("glow_pilot_rooms", JSON.stringify(v)); } catch (err) { /* full */ }
        return v;
      })
      .catch(() => null)
      .finally(() => { setTimeout(() => { GlowBase._inflight = null; }, 1500); });
    return GlowBase._inflight;
  }

  _replaceRoom(room) {
    if (!room || !this._rooms) return;
    const i = this._rooms.findIndex((r) => r.area_id === room.area_id);
    if (i >= 0) this._rooms[i] = room;
    else this._rooms.push(room);
  }

  async _call(msg) {
    this._error = "";
    try {
      const res = await this._hass.callWS(msg);
      this._replaceRoom(res && res.room);
      return true;
    } catch (err) {
      this._error = err?.message || String(err);
      this._ghosts = null; // it didn't happen: back to how it is
      clearTimeout(this._errTimer);
      this._errTimer = setTimeout(() => {
        this._error = "";
        this._render(true);
      }, 5000);
      return false;
    } finally {
      this._render(true);
    }
  }
}

class GlowPilotCard extends GlowBase {
  static getConfigForm() {
    return {
      schema: [
        { name: "area", required: true, selector: { area: {} } },
        { name: "compact", selector: { boolean: {} } },
      ],
    };
  }

  static async getStubConfig(hass) {
    try {
      const res = await hass.callWS({ type: "glow_pilot/rooms" });
      return { area: res.rooms?.[0]?.area_id || "" };
    } catch (err) {
      return { area: "" };
    }
  }

  setConfig(config) {
    if (!config || !config.area) throw new Error("area is required (area: living_room)");
    this._cfg = { compact: false, ...config };
    this._ui = this._ui || { adding: false, confirm: null, draft: "", sel: null };
    if (!this.shadowRoot) {
      this.attachShadow({ mode: "open" });
      this.shadowRoot.addEventListener("click", (ev) => this._click(ev));
      this.shadowRoot.addEventListener("keydown", (ev) => {
        if ((ev.key === "Enter" || ev.key === " ") && ev.target.classList?.contains("mood")) {
          ev.preventDefault();
          this._click(ev);
        }
        if (ev.key === "Escape" && this._ui.adding) {
          this._ui.adding = false;
          this._render(true);
        }
      });
      this.shadowRoot.addEventListener("input", (ev) => this._input(ev));
      this.shadowRoot.addEventListener("change", (ev) => this._change(ev));
      this.shadowRoot.addEventListener("submit", (ev) => {
        ev.preventDefault();
        this._save();
      });
    }
    this._sig = null;
    if (this._hass) this._render(true);
  }

  disconnectedCallback() {
    clearTimeout(this._selTimer);
    if (this._ui) this._ui = { ...this._ui, sel: null };
  }

  getCardSize() {
    return this._cfg?.compact ? 2 : 7;
  }

  getGridOptions() {
    return this._cfg?.compact ? { columns: 12, rows: 2, min_rows: 2 } : { columns: 12, min_columns: 6 };
  }

  get _room() {
    return this._rooms ? findRoom(this._rooms, this._cfg.area) : null;
  }

  _render(force = false) {
    if (!this.shadowRoot || !this._hass || !this._cfg) return;
    const t = tr(this._hass);
    const room = this._room;
    if (!this._rooms || !room) {
      const msg = !this._rooms ? t.loading : !this._loaded ? t.notLoaded : t.noRoom(this._cfg.area);
      patch(this.shadowRoot, `<style>${CARD_CSS}</style><ha-card><div class="msg">${esc(msg)}</div></ha-card>`);
      return;
    }
    const view = (this._v = this._view);
    const st = live(view, room);
    // New own moods (or deleted ones) seen on the select: fetch the room again for names and icons.
    const known = ["none", ...room.moods.map((m) => m.key)];
    if (st.options && JSON.stringify(st.options) !== JSON.stringify(known) && !this._refetching) {
      this._refetching = true;
      this._hass.callWS({ type: "glow_pilot/rooms", area_id: room.area_id })
        .then((res) => this._replaceRoom(res.rooms?.[0]))
        .catch(() => {})
        .finally(() => {
          this._refetching = false;
          this._render(true);
        });
    }
    const sig = JSON.stringify([st.sig, this._ui, this._error, room.moods.length, this._cfg]);
    if (!force && sig === this._sig) return;
    if (!force && this._busy()) { this._soon(); return; }
    this._sig = sig;
    const active = room.moods.find((m) => m.key === st.mood);
    const vars = glowVars(st.glow);
    const lamps = this._cfg.compact ? [] : this._here(room);
    const sel = lamps.find((l) => l.entity_id === this._ui.sel && !l.away) || null;
    const lampMoods = room.lamp_moods || {};
    const shown = sel && sel.members.some((m) => lampMoods[m]) ? lampMoods[sel.members.find((m) => lampMoods[m])] : st.mood;
    const moodTiles = room.moods.map((m) => this._tile(m, shown === m.key)).join("");

    if (this._cfg.compact) {
      patch(this.shadowRoot, `<style>${CARD_CSS}</style>
        <ha-card style="${vars}"><div class="compact">${moodTiles}</div></ha-card>`);
      return;
    }

    const sub = !st.on
      ? t.off
      : [active ? active.name : null, st.on === st.total ? t.allOn : t.nOn(st.on, st.total)].filter(Boolean).join(" · ");
    const pct = st.on ? st.pct : 0;
    const kMin = room.min_kelvin, kMax = room.max_kelvin;
    const kel = st.kelvin ?? Math.round((kMin + kMax) / 2 / 50) * 50;
    const kPos = Math.max(0, Math.min(100, ((kel - kMin) / Math.max(1, kMax - kMin)) * 100));
    const ui = this._ui;
    let bar = "";
    if (ui.adding) {
      const into = room.moods.filter((m) => m.key !== "auto"), changed = into.filter((m) => (room.changed_moods || []).includes(m.key));
      bar = `<div class="savebox"><div class="lab">${esc(t.saveIn)}</div>
        <div class="pills">${into.map((m) => `<button class="pill" data-into="${esc(m.key)}"><ha-icon icon="${esc(moodLook(m).icon)}"></ha-icon>${esc(m.name)}</button>`).join("")}</div>
        <form class="bar"><input name="mood" maxlength="40" autocomplete="off" placeholder="${esc(t.name)}" value="${esc(ui.draft)}">
        <button class="btn pri" type="submit">${esc(t.ok)}</button>
        <button class="btn" type="button" data-act="cancel">${esc(t.cancel)}</button></form>
        ${changed.length ? `<div class="lab">${esc(t.resetQ)}</div><div class="pills">${changed.map((m) => `<button class="pill" data-orig="${esc(m.key)}"><ha-icon icon="mdi:restore"></ha-icon>${esc(t.resetB(m.name))}</button>`).join("")}</div>` : ""}</div>`;
    } else if (ui.confirm) {
      bar = `<div class="bar"><span class="q">${esc(t.delQ(ui.confirm))}</span>
        <button class="btn warn" data-act="del-yes">${esc(t.del)}</button>
        <button class="btn" data-act="del-no">${esc(t.keep)}</button></div>`;
    }
    const spot = (cls) => `<div class="spot ${cls}"><i class="can"></i><i class="lens"></i><i class="beam"></i></div>`;
    patch(this.shadowRoot, `<style>${CARD_CSS}</style>
      <ha-card style="${vars}"><div class="wrap">
        <div class="head ${st.on ? "lit" : ""}">
          <div class="spots" aria-hidden="true">${spot("s1")}${st.total > 1 ? spot("s2") : ""}</div>
          <div class="titles"><div class="name">${esc(room.name)}</div><div class="sub">${esc(sub)}</div></div>
          <button class="switch ${st.on ? "on" : ""}" data-act="toggle" role="switch" aria-checked="${st.on ? "true" : "false"}" aria-label="${esc(room.name)}"></button>
        </div>
        ${this._lampsHtml(room, lamps, sel, t)}
        ${sel ? this._lampSheet(room, sel, t) : ""}
        ${!sel && room.has_brightness ? `<div class="ctl b">
          <div class="row"><ha-icon icon="mdi:brightness-5"></ha-icon>${esc(t.bright)}<span class="v" data-v="b">${pct} %</span></div>
          <div class="track"><div class="rail"><div class="fill" style="width:calc(15px + (100% - 30px) * ${pct} / 100)"></div></div>
            <input type="range" name="b" min="0" max="100" step="1" value="${pct}" aria-label="${esc(t.bright)}">
            <div class="knob" style="--p:${pct}"></div></div>
        </div>` : ""}
        ${!sel && room.has_kelvin ? `<div class="ctl k">
          <div class="row"><ha-icon icon="mdi:thermometer"></ha-icon>${esc(t.warm)}<span class="v" data-v="k">${st.kelvin ? `${kel} K` : "–"}</span></div>
          <div class="track"><div class="rail"></div>
            <input type="range" name="k" min="${kMin}" max="${kMax}" step="50" value="${kel}" aria-label="${esc(t.warm)}">
            <div class="knob" style="--p:${kPos}"></div></div>
        </div>` : ""}
        ${sel ? `<div class="lab">${esc(t.moodFor(this._lampName(room, sel)))}</div>` : ""}
        <div class="moods" role="group" aria-label="${esc(t.moods)}">${moodTiles}
          <div class="mood add" role="button" tabindex="0" data-act="add"><span class="mi"><ha-icon icon="mdi:plus-circle-outline"></ha-icon></span><span class="ml">${esc(t.save)}</span></div>
        </div>
        ${bar}
        ${this._error ? `<div class="err">${esc(this._error)}</div>` : ""}
        <div class="foot">${esc(st.mode === "control" ? t.control : t.shadow)}</div>
      </div></ha-card>`);
  }

  _lampName(room, l) {
    const n = String(this._hass.states[l.entity_id]?.attributes?.friendly_name || l.name || l.entity_id);
    const cut = n.replace(new RegExp(`^${room.name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}\\s*`, "i"), "").trim();
    return cut ? cut.charAt(0).toUpperCase() + cut.slice(1) : n;
  }

  /** The lamps as the owner knows them: a light group as one (the ceiling's bulbs), the rest on their own. */
  _lamps(room) {
    return room.lamps || room.lights.map((l) => ({ ...l, members: [l.entity_id] }));
  }

  _lampIcon(l, a) {
    const n = `${l.entity_id} ${a.friendly_name || ""}`.toLowerCase();
    if (/stjerne|star|stern|étoile/.test(n)) return "mdi:star-four-points-outline";
    if (realFx(a.effect_list).length) return "mdi:string-lights";
    if (/loft|ceiling|decke|plafond|spot/.test(n)) return "mdi:ceiling-light";
    if (/strip|led|bånd|kæde|chain|lyskæde/.test(n)) return "mdi:led-strip-variant";
    if (/stjerne|star/.test(n)) return "mdi:star-four-points-outline";
    if (/bord|table|lampe|lamp|stand|gulv|floor/.test(n)) return "mdi:lamp";
    return "mdi:lightbulb";
  }

  _lampLook(l) {
    const s = (this._v || this._hass).states[l.entity_id], a = s?.attributes || {}, on = s?.state === "on";
    const fx = on && a.effect && realFx([a.effect]).length > 0 && realFx(a.effect_list).length > 0;
    const rgb = lightRgb(a) || AMBER, lc = vivid(lift(rgb, 0.15)).join(",");
    const pct = on ? Math.max(1, Math.round((a.brightness ?? 255) / 2.55)) : 0;
    return { s, a, on, fx, lc, pct };
  }

  /** The lamps to show: one that doesn't answer is shown as not connected for a week, then hidden until it is back. */
  _here(room) {
    return this._lamps(room).map((l) => { const s = this._hass.states[l.entity_id]; return { ...l, away: !s || s.state === "unavailable" }; })
      .filter((l) => !l.away || !l.gone).sort((a, b) => a.away - b.away);
  }

  /** What you steer: "All" (the whole room, from the start) or one lamp - a light group counts as one. */
  _lampsHtml(room, here, sel, t) {
    if (here.length < 2) return "";
    const tile = (l) => {
      const k = this._lampLook(l), name = esc(this._lampName(room, l)), on = sel?.entity_id === l.entity_id;
      const ic = k.on ? `rgb(${k.lc})` : "#8a7d78", t1 = k.on ? `rgba(${k.lc},.55)` : "rgba(255,255,255,.04)";
      const icon = `<ha-icon icon="${l.away ? "mdi:lightbulb-off-outline" : this._lampIcon(l, k.a)}"></ha-icon>`;
      return `<div class="mood lampt ${on ? "active" : ""} ${l.away ? "away" : k.on ? "" : "off"}" role="button" tabindex="${l.away ? -1 : 0}" aria-pressed="${on}" ${l.away ? 'aria-disabled="true"' : `data-open="${esc(l.entity_id)}"`} style="--t1:${t1};--t2:#2a1a22;--ic:${ic}">
        <span class="mi">${k.fx ? `<span class="rb">${icon}</span>` : icon}</span><span class="ml ${Math.max(...String(name).split(/\s+/).map((w) => w.length)) > 8 ? "long" : ""}">${name}</span>${l.away ? `<small>${esc(t.away)}</small>` : ""}</div>`;
    };
    return `<div class="moods lamps" role="group" aria-label="${esc(t.lamps)}">
      <div class="mood lampt ${sel ? "" : "active"}" role="button" tabindex="0" aria-pressed="${!sel}" data-open="" style="--t1:rgba(var(--g),.45);--t2:#2a1a22;--ic:rgb(var(--gl))"><span class="mi"><ha-icon icon="mdi:lightbulb-group"></ha-icon></span><span class="ml">${esc(t.all)}</span></div>
      ${here.map(tile).join("")}</div>`;
  }

  /** One lamp picked: back to "All" by itself a minute after the last touch, so the next tap is for the whole room. */
  _select(id) {
    clearTimeout(this._selTimer);
    this._ui = { ...this._ui, sel: id || null, confirm: null };
    if (id) this._selTimer = setTimeout(() => { this._ui = { ...this._ui, sel: null }; this._render(true); }, 60000);
  }

  /** The bulbs a tap is for: undefined = the whole room. */
  get _picked() {
    const room = this._room, l = room && this._ui.sel && this._here(room).find((x) => x.entity_id === this._ui.sel && !x.away);
    return l ? l.members : undefined;
  }

  _lampSheet(room, l, t) {
    const k = this._lampLook(l), a = k.a, caps = l.caps || [];
    const effects = realFx(l.effects), cur = String(a.effect || "");
    const kMin = a.min_color_temp_kelvin || l.min_kelvin || 2200, kMax = a.max_color_temp_kelvin || l.max_kelvin || 6500;
    const kel = a.color_temp_kelvin || Math.round((kMin + kMax) / 2 / 50) * 50, kPos = Math.max(0, Math.min(100, ((kel - kMin) / Math.max(1, kMax - kMin)) * 100));
    const bri = k.pct || 50;
    const SW = [[255, 147, 41], [255, 197, 143], [255, 255, 255], [255, 60, 40], [255, 0, 120], [140, 60, 255], [40, 120, 255], [40, 220, 120]];
    const curRgb = Array.isArray(a.rgb_color) ? a.rgb_color.join(",") : "";
    return `<div class="lsheet" style="--lc:${k.lc}">
      <div class="sh"><button class="big ${k.on ? "" : "off"} ${k.fx ? "fx" : ""}" data-lamp="${esc(l.entity_id)}" aria-label="${esc(this._lampName(room, l))}"><ha-icon icon="${this._lampIcon(l, a)}"></ha-icon></button>
        <span class="t"><b>${esc(this._lampName(room, l))}</b><small>${esc(!k.on ? t.off : k.fx ? String(a.effect).replace(/^\d+\s+/, "") : `${t.on} · ${k.pct} %`)}</small></span>
        <button class="x" data-open="" aria-label="${esc(t.done)}"><ha-icon icon="mdi:close"></ha-icon></button></div>
      ${caps.includes("brightness") ? `<div class="ctl b"><div class="row"><ha-icon icon="mdi:brightness-5"></ha-icon>${esc(t.bright)}<span class="v" data-v="b">${k.on ? k.pct : 0} %</span></div>
        <div class="track"><div class="rail"><div class="fill" style="width:calc(15px + (100% - 30px) * ${bri} / 100)"></div></div>
        <input type="range" name="lb" min="1" max="100" step="1" value="${bri}" aria-label="${esc(t.bright)}"><div class="knob" style="--p:${bri}"></div></div></div>` : ""}
      ${caps.includes("color_temp") && !k.fx ? `<div class="ctl k"><div class="row"><ha-icon icon="mdi:thermometer"></ha-icon>${esc(t.warm)}<span class="v" data-v="k">${kel} K</span></div>
        <div class="track"><div class="rail"></div><input type="range" name="lk" min="${kMin}" max="${kMax}" step="50" value="${kel}" aria-label="${esc(t.warm)}"><div class="knob" style="--p:${kPos}"></div></div></div>` : ""}
      ${caps.includes("color") ? `<div><div class="lab">${esc(t.colour)}</div><div class="sws">${SW.map((c) => `<button class="sw ${!k.fx && curRgb === c.join(",") ? "on" : ""}" data-col="${c.join(",")}" style="background:rgb(${c.join(",")});color:rgb(${c.join(",")})" aria-label="rgb(${c.join(",")})"></button>`).join("")}</div></div>` : ""}
      ${effects.length ? `<div><div class="lab">${esc(t.effect)}</div><div class="pills">${effects.map((e) => `<button class="pill fxp ${cur === e ? "on" : ""}" data-eff="${esc(e)}"><span class="g"></span>${esc(String(e).replace(/^\d+\s+/, ""))}</button>`).join("")}</div></div>` : ""}
    </div>`;
  }

  _lampCall(data) {
    const id = this._ui.sel;
    if (!id) return;
    this._select(id);
    this._hass.callService("light", "turn_on", { entity_id: id, ...data }).catch((err) => { this._error = err?.message || String(err); this._render(true); });
  }

  _tile(m, active) {
    const look = moodLook(m);
    const del = m.own && !this._cfg.compact
      ? `<button class="del" data-del="${esc(m.key)}" aria-label="${esc(tr(this._hass).del)}"><ha-icon icon="mdi:close"></ha-icon></button>` : "";
    return `<div class="mood ${active ? "active" : ""}" role="button" tabindex="0" aria-pressed="${active ? "true" : "false"}" data-mood="${esc(m.key)}"
      style="--t1:${esc(look.t1)};--t2:${esc(look.t2)};--ic:${esc(look.ic)}">
      <span class="mi"><ha-icon icon="${esc(look.icon)}"></ha-icon></span><span class="ml ${Math.max(...String(m.name).split(/\s+/).map((w) => w.length)) > 8 ? "long" : ""}">${esc(m.name)}</span>${del}</div>`;
  }

  /** Don't redraw under a finger or while typing. */
  _busy() {
    return Date.now() < (this._dragUntil || 0) || (this._ui.adding && this.shadowRoot.activeElement?.tagName === "INPUT");
  }

  _click(ev) {
    const path = ev.composedPath();
    const el = (sel) => path.find((n) => n instanceof Element && n.matches?.(sel));
    const room = this._room;
    if (!room) return;
    const del = el("[data-del]");
    if (del) {
      ev.stopPropagation();
      this._ui = { ...this._ui, confirm: del.dataset.del, adding: false };
      this._render(true);
      return;
    }
    const lamp = el("[data-lamp]");
    if (lamp) {
      this._select(lamp.dataset.lamp);
      const on = this._view.states[lamp.dataset.lamp]?.state !== "on", lights = this._picked;
      this._ghostLights(room, { on }, lights);
      this._call({ type: "glow_pilot/room", area_id: room.area_id, on, lights });
      return;
    }
    const open = el("[data-open]");
    if (open) {
      this._select(open.dataset.open === this._ui.sel ? null : open.dataset.open);
      this._render(true);
      return;
    }
    const col = el("[data-col]");
    if (col) { this._lampCall({ rgb_color: col.dataset.col.split(",").map(Number) }); return; }
    const eff = el("[data-eff]");
    if (eff) { this._lampCall({ effect: eff.dataset.eff }); return; }
    const mood = el("[data-mood]");
    if (mood) {
      this._ui.confirm = null;
      const lights = this._picked;
      if (lights) {
        this._select(this._ui.sel);
        room.lamp_moods = { ...(room.lamp_moods || {}), ...Object.fromEntries(lights.map((x) => [x, mood.dataset.mood])) };
        this._render(true);
      } else if (room.mood_entity) this._ghost([[room.mood_entity, { state: mood.dataset.mood }]]);
      this._call({ type: "glow_pilot/set_mood", area_id: room.area_id, mood: mood.dataset.mood, ...(lights ? { lights } : {}) })
        .then((ok) => { if (!ok && lights) this._load(); });
      return;
    }
    const into = el("[data-into]"), orig = el("[data-orig]");
    if (into || orig) {
      this._ui = { ...this._ui, adding: false, draft: "" };
      this._call(into ? { type: "glow_pilot/save_mood", area_id: room.area_id, name: into.dataset.into }
        : { type: "glow_pilot/delete_mood", area_id: room.area_id, mood: orig.dataset.orig });
      return;
    }
    const act = el("[data-act]")?.dataset.act;
    if (!act) return;
    if (act === "toggle") {
      const on = live(this._view, room).on > 0;
      this._ghostLights(room, { on: !on });
      this._call({ type: "glow_pilot/room", area_id: room.area_id, on: !on });
    } else if (act === "add") {
      this._ui = { ...this._ui, adding: true, confirm: null, draft: "" };
      this._render(true);
    } else if (act === "cancel") {
      this._ui = { ...this._ui, adding: false, draft: "" };
      this._render(true);
    } else if (act === "del-no") {
      this._ui = { ...this._ui, confirm: null };
      this._render(true);
    } else if (act === "del-yes") {
      const name = this._ui.confirm;
      this._ui = { ...this._ui, confirm: null };
      this._call({ type: "glow_pilot/delete_mood", area_id: room.area_id, mood: name });
    }
  }

  _input(ev) {
    const t = ev.target;
    if (t.name === "mood") {
      this._ui.draft = t.value;
      return;
    }
    if (!["b", "k", "lb", "lk"].includes(t.name)) return;
    this._dragUntil = Date.now() + 1500;
    const ctl = t.closest(".ctl");
    const v = ctl.querySelector(".v");
    const lo = Number(t.min), hi = Number(t.max);
    const p = ((Number(t.value) - lo) / Math.max(1, hi - lo)) * 100;
    ctl.querySelector(".knob").style.setProperty("--p", p);
    if (t.name === "b" || t.name === "lb") {
      ctl.querySelector(".fill").style.width = `calc(15px + (100% - 30px) * ${p} / 100)`;
      v.textContent = `${t.value} %`;
    } else {
      v.textContent = `${t.value} K`;
    }
  }

  _change(ev) {
    const t = ev.target;
    const room = this._room;
    if (t.name === "lb" || t.name === "lk") {
      this._dragUntil = Date.now() + 1200;
      this._select(this._ui.sel);
      this._ghostLights(room, t.name === "lb" ? { pct: Number(t.value) } : { kelvin: Number(t.value) }, this._picked);
      this._call({ type: "glow_pilot/room", area_id: room.area_id, lights: this._picked,
        ...(t.name === "lb" ? { brightness_pct: Number(t.value) } : { kelvin: Number(t.value) }) });
      return;
    }
    if (!room || (t.name !== "b" && t.name !== "k")) return;
    this._dragUntil = Date.now() + 1200;
    const msg = { type: "glow_pilot/room", area_id: room.area_id };
    if (t.name === "b") msg.brightness_pct = Number(t.value);
    else msg.kelvin = Number(t.value);
    this._ghostLights(room, { pct: msg.brightness_pct, kelvin: msg.kelvin });
    this._call(msg);
  }

  async _save() {
    const room = this._room;
    const name = (this._ui.draft || "").trim();
    if (!room || !name) return;
    if (await this._call({ type: "glow_pilot/save_mood", area_id: room.area_id, name })) {
      this._ui = { ...this._ui, adding: false, draft: "" };
      this._render(true);
    }
  }
}

const OVERVIEW_CSS = `${BASE_CSS}
  ha-card {
    background:
      radial-gradient(90% 40% at 10% 0%, rgba(255, 170, 70, .12), transparent 70%),
      var(--dp-corner, radial-gradient(120% 70% at 100% 108%, rgba(120, 38, 84, .30), transparent 62%)),
      var(--dp-base, linear-gradient(165deg, #2f1d20 0%, #24161b 55%, #1b1016 100%));
  }
  .wrap { display: flex; flex-direction: column; gap: 8px; padding: 14px; }
  .top { display: flex; align-items: baseline; justify-content: space-between; padding: 2px 6px 4px; }
  .top .t { font-size: 18px; font-weight: 600; }
  .top .c { font-size: 13px; color: var(--gp-muted); }
  .row {
    display: flex; align-items: center; gap: 11px; min-height: 60px; padding: 6px 12px 6px 14px; box-sizing: border-box;
    border-radius: 16px; border: 1px solid rgba(255, 235, 220, .07);
    background: rgba(255, 255, 255, .035); box-shadow: inset 0 1px 0 rgba(255, 255, 255, .05);
    transition: background .4s, border-color .4s;
  }
  .row.lit {
    background: linear-gradient(90deg, rgba(var(--g), calc(.24 * var(--gi))), rgba(var(--g), .04) 75%), rgba(255, 255, 255, .03);
    border-color: rgba(var(--gl), .16);
  }
  .row .ri { flex: none; display: grid; place-items: center; width: 30px; color: var(--gp-faint); --mdc-icon-size: 30px; transition: color .4s; }
  .row.lit .ri { color: rgb(var(--gl)); }
  .row .nm { flex: 1.35 1 0; min-width: 0; font-size: 17px; font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .row .sep { flex: none; width: 1px; height: 24px; background: rgba(255, 235, 220, .22); }
  .row .md { flex: 1 1 0; min-width: 0; font-size: 15px; color: var(--gp-muted); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .row.lit .md { color: #ead8cb; }
  .row .md .dot { display: inline-block; width: 7px; height: 7px; border-radius: 50%; margin-right: 6px; vertical-align: middle;
    border: 1.5px solid var(--gp-faint); box-sizing: border-box; }
  .row .md .dot.control { display: none; }
`;

class GlowPilotOverviewCard extends GlowBase {
  static getConfigForm() {
    return { schema: [{ name: "title", selector: { text: {} } }] };
  }

  static getStubConfig() {
    return {};
  }

  setConfig(config) {
    this._cfg = { ...(config || {}) };
    if (!this.shadowRoot) {
      this.attachShadow({ mode: "open" });
      this.shadowRoot.addEventListener("click", (ev) => {
        const btn = ev.composedPath().find((n) => n instanceof Element && n.dataset?.area);
        if (!btn || !this._rooms) return;
        const room = this._rooms.find((r) => r.area_id === btn.dataset.area);
        if (!room) return;
        const on = !(live(this._view, room).on > 0);
        this._ghostLights(room, { on });
        this._call({ type: "glow_pilot/room", area_id: room.area_id, on });
      });
    }
    this._sig = null;
    if (this._hass) this._render(true);
  }

  getCardSize() {
    return 1 + (this._rooms?.length || 3);
  }

  _render(force = false) {
    if (!this.shadowRoot || !this._hass || !this._cfg) return;
    const t = tr(this._hass);
    if (!this._rooms || !this._rooms.length) {
      const msg = !this._rooms ? t.loading : t.notLoaded;
      patch(this.shadowRoot, `<style>${OVERVIEW_CSS}</style><ha-card><div class="msg">${esc(msg)}</div></ha-card>`);
      return;
    }
    const view = this._view;
    const rows = this._rooms.map((r) => [r, live(view, r)]);
    const sig = JSON.stringify([rows.map(([, s]) => s.sig), this._error, this._cfg]);
    if (!force && sig === this._sig) return;
    this._sig = sig;
    const lit = rows.filter(([, s]) => s.on).length;
    const body = rows.map(([r, s]) => {
      const m = r.moods.find((x) => x.key === s.mood);
      const state = s.on ? (s.on === s.total ? t.allOn : t.nOn(s.on, s.total)) : t.off;
      const text = m && s.on ? m.name : state;
      const icon = ROOM_ICON[r.room_type] || ROOM_ICON.other;
      return `<div class="row ${s.on ? "lit" : ""}" style="${glowVars(s.glow)}">
        <span class="ri"><ha-icon icon="${esc(icon)}"></ha-icon></span>
        <span class="nm">${esc(r.name)}</span><span class="sep"></span>
        <span class="md"><span class="dot ${s.mode}" title="${esc(s.mode === "control" ? t.control : t.shadow)}"></span>${esc(text)}</span>
        <button class="switch ${s.on ? "on" : ""}" data-area="${esc(r.area_id)}" role="switch" aria-checked="${s.on ? "true" : "false"}" aria-label="${esc(r.name)}"></button>
      </div>`;
    }).join("");
    patch(this.shadowRoot, `<style>${OVERVIEW_CSS}</style><ha-card><div class="wrap">
      ${this._cfg.title ? `<div class="top"><span class="t">${esc(this._cfg.title)}</span><span class="c">${esc(t.roomsOn(lit, rows.length))}</span></div>` : ""}
      ${body}
      ${this._error ? `<div class="err" style="padding:8px">${esc(this._error)}</div>` : ""}
    </div></ha-card>`);
  }
}

if (!customElements.get("glow-pilot-card")) {
  customElements.define("glow-pilot-card", GlowPilotCard);
  customElements.define("glow-pilot-overview-card", GlowPilotOverviewCard);
  window.customCards = window.customCards || [];
  window.customCards.push(
    {
      type: "glow-pilot-card",
      name: "Glow Pilot room",
      description: "One room: on/off, brightness, warmth and moods (Cosy, Film, Dinner, Christmas, Bright, Night and your own). compact: true shows just the moods, for a wall tablet.",
      preview: true,
    },
    {
      type: "glow-pilot-overview-card",
      name: "Glow Pilot rooms",
      description: "Every room with lights: on/off and the current mood.",
      preview: true,
    },
  );
}
