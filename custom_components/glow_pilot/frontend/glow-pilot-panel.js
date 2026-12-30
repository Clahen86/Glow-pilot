// "Free - Support": one quiet line with a small Ko-fi pill, the same in each of Clahen86's apps (keep the copies alike).
// <clahen86-kofi name="Update Guard" lang="da"> - never a pop-up or a notification.
const KOFI = { da: ["{n} er gratis", "Støt"], en: ["{n} is free", "Support"], de: ["{n} ist kostenlos", "Unterstützen"],
  fr: ["{n} est gratuit", "Soutenir"], nl: ["{n} is gratis", "Steun"], sv: ["{n} är gratis", "Stöd"], nb: ["{n} er gratis", "Støtt"],
  pl: ["{n} jest darmowy", "Wesprzyj"], it: ["{n} è gratuito", "Sostieni"] };
if (!customElements.get("clahen86-kofi")) {
  customElements.define("clahen86-kofi", class extends HTMLElement {
    static get observedAttributes() { return ["name", "lang"]; }
    connectedCallback() { this.render(); }
    attributeChangedCallback() { this.render(); }
    render() {
      const l = String(this.getAttribute("lang") || document.documentElement.lang || navigator.language || "en").slice(0, 2).toLowerCase();
      const [t, b] = KOFI[l] || KOFI.en, n = this.getAttribute("name") || "";
      const e = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
      if (!this.shadowRoot) this.attachShadow({ mode: "open" });
      this.shadowRoot.innerHTML = `<style>
        :host{display:flex;justify-content:center;align-items:center;gap:10px;margin:14px 0 4px;font-size:12.5px;color:var(--secondary-text-color,var(--muted,#888))}
        a{display:inline-flex;align-items:center;gap:6px;padding:6px 12px;border-radius:999px;border:1px solid var(--divider-color,var(--line2,rgba(127,127,127,.35)));
          color:var(--primary-text-color,var(--text,inherit));text-decoration:none;font-weight:600;transition:border-color .2s,transform .2s}
        a:hover{border-color:var(--primary-color,var(--accent,#03a9f4));transform:translateY(-1px)}svg{color:#ff6b8a}</style>
        <span>${e(n ? t.replace("{n}", n) : t.replace("{n} ", ""))}</span><a href="https://ko-fi.com/clahen86" target="_blank" rel="noopener"><svg width="14" height="14" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M12 21s-7.5-4.6-9.6-9.2C.9 8.4 3 5 6.4 5c2 0 3.3 1 4.1 2.3h3C14.3 6 15.6 5 17.6 5 21 5 23.1 8.4 21.6 11.8 19.5 16.4 12 21 12 21z"/></svg>${e(b)}</a>`;
    }
  });
}
/* Glow Pilot – sidebar panel (admins). Rooms, moods, routines, the move from your own automations and the shadow log.
   Plain web component, no build step. Same "ambient glow and glass" look as the cards. */

const TEXT = {
  en: {
    title: "Glow Pilot", tabs: { rooms: "Rooms", moods: "Moods", buttons: "Buttons", routines: "Routines", migration: "Switch-over", log: "Log" },
    loading: "Loading…", notLoaded: "Glow Pilot is not set up yet. Add it under Settings → Devices & services.",
    control: "Runs it", shadow: "Shadow", nOn: (a, b) => `${a} of ${b} on`, off: "Off", noMood: "No mood",
    roomsOn: (a, b) => `${a} of ${b} rooms lit`, inControl: (a, b) => `Runs ${a} of ${b} rooms`,
    nightColour: "Night light colour (lights that can show colours)", nightColours: { amber: "Amber (recommended)", red: "Red", warm: "Warm white" },
    houseNight: "Night for the whole house", houseNightHint: "Bedrooms get no automatic light at night, and other rooms a warm night light. A room's own night wins.",
    reset: "Reset", useHouse: "Use the house's", from: "From", to: "To",
    week: "Weekdays", weekend: "Weekend", weekendHint: "Friday and Saturday evening, Saturday and Sunday morning. Empty: as in the week.",
    evening: "Evening light", eveningHint: (e, c) => `From ${e.start}: ${c} ${e.pct} %${e.off ? `, dark at ${e.off}` : ""}`,
    eveningOffHint: "From a time of day motion gives a dim colour, and the room can go dark at a set time.",
    eveningDark: "Dark at", colour: "Colour", brightness: "Brightness", eveColours: { amber: "amber", red: "red", warm: "warm white" },
    lampTimes: "Off time per lamp", lampTimesHint: "Lamps that go off sooner or later than the room.", asRoom: "as the room",
    controlRow: "Glow Pilot runs the lights", controlHint: "Off: shadow mode – it only watches and logs what it would do.",
    buttonsRow: "Buttons and remotes", buttonsHint: "Work through Glow Pilot, also in shadow mode.",
    signalsRow: "Signal lamp", signalsHint: "Glow Pilot's own signals: the electricity price and finished machines on this lamp. Off: none here, also when Glow Pilot runs the room.",
    moodsRow: "Moods in this room", moodsHint: "Glow Pilot picks the ones that fit the room – Film where there's a TV, Christmas in December. Tap one to show or hide it.",
    moodNames: { auto: "Automatic", bright: "Bright", cosy: "Cosy", dinner: "Dinner", film: "Film", night: "Night", christmas: "Christmas" },
    roomType: "Room type", auto: (t) => (t ? `Automatic (${t})` : "Automatic"), night: "Night", nightHint: (s) => `Now: ${s}`,
    lamp: "Signal lamp", lampAuto: (n) => `Automatic${n ? ` (${n})` : ""}`, noColour: "No colour light in this room.",
    learned: "Learned from your automations", learnedHint: "Read-only. Change your automation and Glow Pilot learns it again.",
    timeout: "Off after", maxPct: "Max", luxBelow: "Only below", autoOn: "Motion switches on", lampLux: "Lamps add",
    humidity: "Stays on while humidity ≥", warnDim: "Dims before off to", dayNight: "Day / night", noneLearned: "–",
    minutes: (m) => `${m} min`, defaultV: "default", allLights: "every light", noLights: "none (living room by hand)",
    lights: "Lights", caps: { onoff: "on/off", brightness: "dim", color_temp: "white", color: "colour" },
    autoOnTag: "motion", lampTag: "signal",
    unassigned: "Lights without a room", unassignedHint: "Glow Pilot leaves these alone. Give them an area in Home Assistant and they join that room.",
    openAreas: "Open areas",
    types: { hallway: "Hallway", bathroom: "Bathroom", living: "Living room", kitchen: "Kitchen", bedroom: "Bedroom", kids: "Kids room", other: "Other" },
    typeSrc: { name: "from the name", "set by you": "set by you", "a person's name": "a person's name", "good-night routine": "good-night routine", "presence automation with a night setting": "night setting in your automation" },
    nightSrc: { "set for the room": "set for the room", "set for the house": "the house's", learned: "learned", default: "default" },
    builtIn: "Built-in moods", builtInHint: "Every room has these. Each light gets what it can show.",
    ownMoods: "Your own moods", noOwn: "Save how a room looks as your own mood from the room card – it shows up here.", noOwnTitle: "No own moods yet",
    rename: "Rename", del: "Delete", save: "Save", cancel: "Cancel", delQ: (n) => `Delete “${n}”?`, newName: "New name",
    house: "The whole house", away: "Away lights", awayHint: (r) => `Nobody home after sunset: a light in ${r || "the living room or kitchen"} comes on now and then until 23:30.`,
    awayNone: "Only rooms Glow Pilot runs take part.", awayNow: (l) => `On now: ${l}`,
    smoke: "Smoke alarm light", smokeHint: (n) => `Every light 100 % cold white when a smoke alarm goes off – in every mode – and back as it was when it stops. ${n === 1 ? "1 smoke sensor" : `${n} smoke sensors`}.`,
    wakeup: "Wake-up light", wakeupHint: "20-minute sunrise, fully up at", bedtime: "Good-night fade",
    bedtimeHint: (b) => `Dims to ${b.pct} % over ${b.fade_min} min, off at ${b.off}`, learnedFrom: (a) => `Learned from “${a}”`,
    backToLearned: (t) => `Back to ${t}`, tv: "TV evening", tvHint: "TV on in the evening: Film, back 2 min after it goes off.",
    days: ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"], noRoutine: "Nothing learned for this room.",
    migrIntro: "Your own light automations and what Glow Pilot learned from them. When a room is covered, switch it over: Glow Pilot takes the room and your covered automations are switched off – never deleted, you can switch them on again any time.",
    rp: {
      s: { status: "Status", lamps: "Lamps", motion: "Motion", levels: "Brightness and colour", times: "Times", buttons: "Buttons", signals: "Signals", moods: "Moods", suggest: "Suggestions" },
      change: "Change", done: "Done", learned: "from your automation", own: "chosen by you",
      ctl: "Glow Pilot runs the lights here.", shadow: "Glow Pilot only watches here – your automations run the lights.",
      nLamps: (n) => `${n} lamp${n === 1 ? "" : "s"}`, autoOn: (l) => `motion turns on ${l}`, noAuto: "motion turns nothing on",
      lampOff: (l, m) => `${l} off after ${m}`,
      offAfter: (m) => `Lights go off ${m} after the last motion`, offAny: (x) => `Lights go off ${x}`, offNow: "Lights go off as soon as motion stops", offOn: (m, s) => `${m} after ${s}`, or: " or ",
      modeOff: "Motion only switches off here", modeNothing: "Motion does nothing here", tvHold: "stays on while the TV is on",
      tvOff: (m) => `off ${m} after the TV`, noOn: (a, b) => `nothing switches on ${a}–${b}`,
      luxBelow: (l) => `only when darker than ${l} lx`, sunBelow: (d) => `only when the sun is below ${d}°`,
      warn: (p, s) => `dims to ${p} % for ${s} s before off`, humid: (h) => `stays on above ${h} % humidity`, hold: (m) => `a light set by hand is left alone for ${m}`,
      sensors: (l) => `Sensors: ${l}`,
      asAuto: (l) => `As your automation: ${l}`, tpl: "by your template", dayOwn: (p) => `day ${p} %`, nightAt: (p) => `night ${p} %`, ownColour: "own colour",
      followDay: (mx, mn, n) => `Follows the day: up to ${mx} %, at least ${mn}${mn === "–" ? "" : " %"}, night ${n} %`,
      daylightOn: "uses daylight", nightLightOn: "night light at night",
      nightWin: (a, b) => `Night ${a}–${b}`, notOn: (a, b, k) => `never on ${a}–${b}${k ? ` (${k})` : ""}`, kind: { week: "weekdays", weekend: "weekend" },
      tvOn: "TV evening dims the lights", bed: (a, b) => `good night from ${a}${b ? `, dark ${b}` : ""}`, eve: (a, c) => `evening light from ${a} (${c})`, wake: (a) => `wake-up ${a}`,
      noButtons: "No buttons in this room yet.",
      steadyMachines: (l) => `${l} shows the machines like your automation: red while running, a steady colour when done until the door opens`,
      steadyPrice: (l) => `price colours ${l}`, nButtons: (n) => `${n} buttons`, peopleHome: "only when someone is home",
      pulse: (l, n) => `${l} pulses when ${n} machine${n === 1 ? "" : "s"} finish`, priceTint: "tinted by the power price",
      entry: (sec) => `colour signal for ${sec} s when you come in`,
      sources: (p, m) => `Price: ${p} · Machines: ${m}`,
      moods: (l) => `Shown: ${l}`, nSug: (n) => (n ? `${n} idea${n === 1 ? "" : "s"} for this room` : "Nothing to suggest right now"),
    },
    tk: {
      title: "Taking over", ready: "Ready to take over", notReady: "Not ready yet", readyHint: (p, n) => `Glow Pilot did what your automations did ${p} % of ${n} times (lights already on don't count).`,
      notReadyHint: (n) => `${n} comparisons so far – 10 are needed, and 90 % agreement.`, takeOver: "Take over",
      paused: "Paused automations", pausedHint: "Turned off when Glow Pilot took the room over – not deleted.", takeBack: "Take back",
      takeBackQ: (r) => `Give ${r} back to your automations?`, takeBackBody: "The room goes back to shadow and the paused automations are turned on again.",
      deleteQ: "Delete the old automations?", deleteHint: (d) => `The room has run on Glow Pilot for ${d} days. These automations are paused:`,
      del: "Delete", wait: "Wait", inYaml: (f) => `In a YAML file – remove it yourself${f ? ` (${f})` : ""}`,
      deleted: "Deleted", restore: "Restore", deletedHint: "Kept in Glow Pilot – one tap puts it back.",
      kept: "Stays your own automation", keptHint: "Glow Pilot can't copy these – they keep running.",
      sug: "Suggestions", sugHint: "Glow Pilot's own ways – one tap each, one tap back.", on: "Switch on", no: "No thanks", undo: "Undo",
      s: { follow_day: ["Follow the day", "Brighter by day, warmer and lower in the evening."],
           daylight: ["Use daylight", "The lamps give only what the daylight lacks – less on bright days."],
           night_light: ["Night light", "Warm and low at night instead of your automation's level."] },
      level: (ph, v, n, dir) => `You turned the light ${dir === "up" ? "up" : "down"} by hand ${n} times ${ph === "day" ? "by day" : "at night"} – set it to ${v} %?`,
      undoOf: { follow_day: "Follow the day is on", daylight: "Use daylight is on", night_light: "Night light is on", level_day: "Own day level", level_night: "Own night level" },
      copy: "Your automation's way", copyHint: "Levels, colours and times as your own automations had them.",
      reasonKinds: "Not covered: ",
      partly: "Copied partly – Glow Pilot doesn't: ",
      gap: { switch: (x) => `switch ${x} (take it as a lamp under Rooms)`, service: (x) => `also does something else: ${x}`,
             template: "calls an action from a template", steady_until_door: "keep the colour until the door opens – it pulses 3 times",
             price_switches_on: "switch the lamp on for the price – it only tints a lamp that is on" },
    },
    switchOver: "Switch the room over", switchOverQ: (r) => `Switch ${r} over?`,
    switchOverBody: (r) => `Glow Pilot will run the lights in ${r}. These automations of yours are switched off (not deleted):`,
    switchOverNone: "None of your automations needs switching off.", yesSwitch: "Switch over",
    turnOff: "Turn off", turnOn: "Turn on", turnOffQ: (a) => `Turn off “${a}”?`, turnOnQ: (a) => `Turn on “${a}”?`,
    turnOffBody: "The automation stays in Home Assistant – you can turn it on again here or under Settings → Automations.",
    turnOnBody: "It runs again next to Glow Pilot. In a room Glow Pilot runs, both may switch the same lights.",
    stateOn: "On", stateOff: "Off", notFound: "not found", covered: "Covered", notCovered: "Not covered yet", readyToSwitch: "Covered once switched over",
    coveredHint: { motion: "motion", buttons: "buttons", signals: "signals", tv: "TV", bedtime: "good night", smoke: "smoke alarm" },
    kinds: { motion: "Motion", buttons: "Buttons", signals: "Signals", tv: "TV", bedtime: "Good night", smoke: "Smoke alarm" },
    reasons: { blueprint: "Blueprint that isn't a remote for lights – Glow Pilot can't copy it", no_motion: "No motion or remote as trigger (time, scene or something else)", no_area: "Its lights have no area", other: "Glow Pilot can't take this over" },
    alsoIn: (r) => `also ${r}`, noArea: "No room", houseWide: "Whole house", inControlNow: "Glow Pilot runs this room",
    logIntro: "After each motion in a shadow room, Glow Pilot compares what it would have done with what really happened. They agree when the brightness is within 10 % and the colour temperature within 400 K. In a room where motion only switches the lights off, the turn-off is compared: they agree when both switch off at most 2 minutes apart.",
    agreement: "Agreement", agreeOf: (a, n) => `${a} of ${n} agree`, noComparisons: "No comparisons yet – they come with motion in shadow rooms.",
    ready: "Ready to switch over", agree: "Agree", disagree: "Differ", gp: "Glow Pilot",
    by: { automation: "automation", manual: "by hand", "already on": "already on", none: "nothing" },
    offCmp: { title: "Off after no motion", at: (hm) => `off ${hm}`, still: "still on", keep: "keeps it on (motion)",
      apart: (m) => `${m} min apart` },
    offWord: "off", today: "Today", yesterday: "Yesterday", close: "Close", working: "Working…", refresh: "Refresh",
    settings: "Settings", settingsHint: "Learned from your automations, else Glow Pilot's default. Change one here and yours wins.",
    learnedX: (x) => `learned: ${x}`, defaultX: (x) => `default: ${x}`, resetOne: "Back to learned or default",
    resetAll: "Reset all", saved: "Saved", followsSun: "follows the sun", offV: "off", onV: "on", noneV: "none",
    v: { timeout_min: "Off after", lux_below: "Switches on below", max_pct: "Max brightness", day_pct: "Day brightness",
      night_pct: "Night light", min_pct: "Lowest brightness", warn: "Dims before off", humidity_hold_above: "Stays on while humid",
      auto_on_lights: "Motion switches on", motion_mode: "Motion", tv_off_min: "Off after the TV", tv_hold: "On while the TV is on",
      no_on: "No switching on" },
    mm: { on_off: "On and off", off_only: "Only off", nothing: "Nothing" },
    mmHint: { on_off: "Motion switches the lights on, and off when nobody has been here a while.",
      off_only: "You switch the lights on yourself – they go off when nobody has been here a while.",
      nothing: "Motion switches nothing on or off in this room." },
    tvHoldHint: "Sitting still in front of the TV doesn't switch the lights off.", tvOffHint: "After the TV is switched off, the lights go off this much later – unless somebody moves.",
    noOnHint: "Motion switches nothing on in these hours – it still switches off.", noOnNone: "Motion may switch on at any time.",
    warnHint: (p) => `${p} % for 10 s, then off`, humHint: (s) => `While ${s} is at or above`, lampLuxInfo: (x) => `The lamps add ≈ ${x} lx to the sensor`,
    ltName: "Light and sensor", ltHint: "Switches the lights off, then to 50 and 100 %, and reads the sensor each time, so Glow Pilot knows how much of the lamps your sensor sees. Run it when it's dark outside. Many sensors only report every 5 minutes, so it can take up to 20 minutes – the lights are put back afterwards.",
    ltRun: "Test light and sensor", ltAgain: "Test again", ltRunning: (i, n, p) => `Testing… step ${i} of ${n}${p ? ` (${p} %)` : " (off)"}`, ltWalk: "Walk past the sensor now – many only measure when they notice movement.",
    ltMeasured: (when) => `The lamps add on the sensor (measured ${when}):`, ltDaily: "Glow Pilot keeps measuring by itself after dark, whenever the sensor notices someone.",
    ltResult: (when) => `Tested ${when}:`, ltOff: "off", ltBlind: "The sensor can't see the lamps – the light follows the sun alone here.",
    ltSeen: "The light follows the sun, and the lamps only add what the daylight in the room doesn't give.",
    ltErr: { too_bright: "It's still light outside – run the test after dark.", changed: "Someone changed the lights during the test – try again.", no_reading: "The sensor didn't give a reading.", failed: "The test stopped – try again." },
    less: "Less", more: "More",
    plugs: "Lamps on a plug", plugsHint: "These look like a LED strip or lamp on a smart plug. Take them and Glow Pilot runs them like lights (on/off). Your automations that use the plug keep working.",
    plugTake: "Take it", plugNo: "Not a lamp",
    bIntro: "Press a button on the remote – it lights up here. Then pick what it should do.",
    bNone: "No remotes found yet. Press a button on one and it shows up here.",
    bButton: (n) => (n === null || n === "" ? "Button" : `Button ${n}`), bRoom: "Room", bRoomAuto: (r) => (r ? `Automatic (${r})` : "Automatic"),
    bKinds: { press: "Press", double: "Double press", hold: "Hold", rotate: "Turn" },
    bAuto: (x) => `Automatic (${x})`, bPressed: "Just pressed",
    bShadow: "Only logged for now – switch Buttons on in the room, or let Glow Pilot run it.",
    bOwner: (a) => `Your automation "${a}" still handles this button. Switch it off under Switch-over first.`,
    bA: { auto: "Automatic", toggle: "On/off", on: "On", off: "Off", moods: "Next mood", all_off: "Whole house off", colour: "Colour",
      nothing: "Nothing", up: "Brighter", down: "Dimmer", kelvin: "Warmer/colder", brightness: "Brightness", mood: "Mood" },
  },
  da: {
    title: "Glow Pilot", tabs: { rooms: "Rum", moods: "Stemninger", buttons: "Knapper", routines: "Rutiner", migration: "Overgang", log: "Log" },
    loading: "Henter…", notLoaded: "Glow Pilot er ikke sat op endnu. Tilføj den under Indstillinger → Enheder og tjenester.",
    control: "Styrer", shadow: "Skygge", nOn: (a, b) => `${a} af ${b} tændt`, off: "Slukket", noMood: "Ingen stemning",
    roomsOn: (a, b) => `${a} af ${b} rum tændt`, inControl: (a, b) => `Styrer ${a} af ${b} rum`,
    nightColour: "Natlysets farve (lamper der kan vise farver)", nightColours: { amber: "Rav (anbefalet)", red: "Rød", warm: "Varm hvid" },
    houseNight: "Nat for hele huset", houseNightHint: "Soveværelser får intet automatisk lys om natten, de andre rum et varmt natlys. Et rums egen nat går forud.",
    reset: "Nulstil",
    week: "Hverdage", weekend: "Weekend", weekendHint: "Fredag og lørdag aften, lørdag og søndag morgen. Tom: som i ugen.",
    evening: "Aftenlys", eveningHint: (e, c) => `Fra ${e.start}: ${c} ${e.pct} %${e.off ? `, slukker ${e.off}` : ""}`,
    eveningOffHint: "Fra et klokkeslæt giver bevægelse en dæmpet farve, og rummet kan slukke på et fast tidspunkt.",
    eveningDark: "Slukker alt kl.", colour: "Farve", brightness: "Lysstyrke", eveColours: { amber: "rav", red: "rød", warm: "varm hvid" },
    lampTimes: "Sluk-tid pr. lampe", lampTimesHint: "Lamper der slukker før eller senere end rummet.", asRoom: "som rummet", useHouse: "Brug husets", from: "Fra", to: "Til",
    controlRow: "Glow Pilot styrer lyset", controlHint: "Fra: skyggetilstand – den kigger kun med og logger, hvad den ville gøre.",
    buttonsRow: "Knapper og fjernbetjeninger", buttonsHint: "Virker gennem Glow Pilot, også i skyggetilstand.",
    signalsRow: "Signallampe", signalsHint: "Glow Pilots egne signaler: elprisen og færdige maskiner på denne lampe. Fra: ingen her, heller ikke når Glow Pilot styrer rummet.",
    moodsRow: "Stemninger i rummet", moodsHint: "Glow Pilot vælger dem, der passer til rummet – Film hvor der er et TV, Jul i december. Tryk for at vise eller skjule en.",
    moodNames: { auto: "Automatisk", bright: "Klar", cosy: "Hygge", dinner: "Middag", film: "Film", night: "Nat", christmas: "Jul" },
    roomType: "Rumtype", auto: (t) => (t ? `Automatisk (${t})` : "Automatisk"), night: "Nat", nightHint: (s) => `Nu: ${s}`,
    lamp: "Signallampe", lampAuto: (n) => `Automatisk${n ? ` (${n})` : ""}`, noColour: "Intet farvelys i rummet.",
    learned: "Lært af dine automationer", learnedHint: "Kan kun læses. Ret din automation, så lærer Glow Pilot det igen.",
    timeout: "Slukker efter", maxPct: "Maks", luxBelow: "Kun under", autoOn: "Bevægelse tænder", lampLux: "Lamperne giver",
    humidity: "Bliver tændt ved fugt ≥", warnDim: "Dæmper før sluk til", dayNight: "Dag / nat", noneLearned: "–",
    minutes: (m) => `${String(m).replace(".", ",")} min`, defaultV: "standard", allLights: "alle lys", noLights: "ingen (stue i hånden)",
    lights: "Lys", caps: { onoff: "tænd/sluk", brightness: "dæmp", color_temp: "hvid", color: "farve" },
    autoOnTag: "bevægelse", lampTag: "signal",
    unassigned: "Lys uden rum", unassignedHint: "Glow Pilot lader dem være. Giv dem et område i Home Assistant, så kommer de med i rummet.",
    openAreas: "Åbn områder",
    types: { hallway: "Gang", bathroom: "Badeværelse", living: "Stue", kitchen: "Køkken", bedroom: "Soveværelse", kids: "Børneværelse", other: "Andet" },
    typeSrc: { name: "fra navnet", "set by you": "sat af dig", "a person's name": "en persons navn", "good-night routine": "godnat-rutine", "presence automation with a night setting": "nat-indstilling i din automation" },
    nightSrc: { "set for the room": "sat for rummet", "set for the house": "husets", learned: "lært", default: "standard" },
    builtIn: "Indbyggede stemninger", builtInHint: "Alle rum har dem. Hvert lys får det, det kan vise.",
    ownMoods: "Dine egne stemninger", noOwn: "Gem hvordan et rum ser ud som din egen stemning fra rummets kort – så kommer den her.", noOwnTitle: "Ingen egne stemninger endnu",
    rename: "Omdøb", del: "Slet", save: "Gem", cancel: "Annuller", delQ: (n) => `Slet „${n}“?`, newName: "Nyt navn",
    house: "Hele huset", away: "Lys når ingen er hjemme", awayHint: (r) => `Ingen hjemme efter solnedgang: et lys i ${r || "stuen eller køkkenet"} tænder nu og da indtil 23:30.`,
    awayNone: "Kun rum, Glow Pilot styrer, er med.", awayNow: (l) => `Tændt nu: ${l}`,
    smoke: "Røgalarm-lys", smokeHint: (n) => `Alt lys 100 % koldt hvidt, når en røgalarm går – i alle tilstande – og tilbage som før, når den stopper. ${n === 1 ? "1 røgalarm" : `${n} røgalarmer`}.`,
    wakeup: "Vækkelys", wakeupHint: "20 minutters solopgang, helt oppe kl.", bedtime: "Godnat-dæmpning",
    bedtimeHint: (b) => `Dæmper til ${b.pct} % over ${b.fade_min} min, slukker ${b.off}`, learnedFrom: (a) => `Lært af „${a}“`,
    backToLearned: (t) => `Tilbage til ${t}`, tv: "TV-aften", tvHint: "TV tænder om aftenen: Film, tilbage 2 min efter det slukker.",
    days: ["Man", "Tir", "Ons", "Tor", "Fre", "Lør", "Søn"], noRoutine: "Intet lært for dette rum.",
    migrIntro: "Dine egne lys-automationer og hvad Glow Pilot har lært af dem. Når et rum er dækket, så skift det over: Glow Pilot overtager rummet, og dine dækkede automationer slås fra – aldrig slettet, du kan altid slå dem til igen.",
    rp: {
      s: { status: "Status", lamps: "Lamper", motion: "Bevægelse", levels: "Lysstyrke og farve", times: "Tider", buttons: "Knapper", signals: "Signaler", moods: "Stemninger", suggest: "Forslag" },
      change: "Ændr", done: "Færdig", learned: "fra din automation", own: "valgt af dig",
      ctl: "Glow Pilot styrer lyset her.", shadow: "Glow Pilot kigger kun med her – dine automationer styrer lyset.",
      nLamps: (n) => `${n} ${n === 1 ? "lampe" : "lamper"}`, autoOn: (l) => `bevægelse tænder ${l}`, noAuto: "bevægelse tænder intet",
      lampOff: (l, m) => `${l} slukker efter ${m}`,
      offAfter: (m) => `Lyset slukker ${m} efter sidste bevægelse`, offAny: (x) => `Lyset slukker ${x}`, offNow: "Lyset slukker, så snart bevægelsen stopper", offOn: (m, s) => `${m} på ${s}`, or: " eller ",
      modeOff: "Bevægelse slukker kun her", modeNothing: "Bevægelse gør ingenting her", tvHold: "bliver tændt mens TV'et er tændt",
      tvOff: (m) => `slukker ${m} efter TV'et`, noOn: (a, b) => `tænder intet ${a}–${b}`,
      luxBelow: (l) => `kun når der er mørkere end ${l} lx`, sunBelow: (d) => `kun når solen står under ${String(d).replace(".", ",")}°`,
      warn: (p, s) => `dæmper til ${p} % i ${String(s).replace(".", ",")} s før sluk`, humid: (h) => `bliver tændt over ${h} % fugt`, hold: (m) => `lys sat i hånden får lov at være i ${m}`,
      sensors: (l) => `Følere: ${l}`,
      asAuto: (l) => `Som din automation: ${l}`, tpl: "efter din skabelon", dayOwn: (p) => `dag ${p} %`, nightAt: (p) => `nat ${p} %`, ownColour: "egen farve",
      followDay: (mx, mn, n) => `Følger døgnet: op til ${mx} %, mindst ${mn}${mn === "–" ? "" : " %"}, nat ${n} %`,
      daylightOn: "bruger dagslyset", nightLightOn: "natlys om natten",
      nightWin: (a, b) => `Nat ${a}–${b}`, notOn: (a, b, k) => `tænder aldrig ${a}–${b}${k ? ` (${k})` : ""}`, kind: { week: "hverdage", weekend: "weekend" },
      tvOn: "TV-aften dæmper lyset", bed: (a, b) => `godnat fra ${a}${b ? `, mørkt ${b}` : ""}`, eve: (a, c) => `aftenlys fra ${a} (${c})`, wake: (a) => `vågn op ${a}`,
      noButtons: "Ingen knapper i rummet endnu.",
      steadyMachines: (l) => `${l} viser maskinerne som din automation: rød mens de kører, fast farve når de er færdige, til døren åbnes`,
      steadyPrice: (l) => `prisfarver ${l}`, nButtons: (n) => `${n} knapper`, peopleHome: "kun når nogen er hjemme",
      pulse: (l, n) => `${l} blinker når ${n} ${n === 1 ? "maskine" : "maskiner"} er færdige`, priceTint: "farvet efter strømprisen",
      entry: (sec) => `farvesignal i ${String(sec).replace(".", ",")} s når du kommer ind`,
      sources: (p, m) => `Pris: ${p} · Maskiner: ${m}`,
      moods: (l) => `Vises: ${l}`, nSug: (n) => (n ? `${n} ${n === 1 ? "idé" : "idéer"} til rummet` : "Intet at foreslå lige nu"),
    },
    tk: {
      title: "Overtagelse", ready: "Klar til at overtage", notReady: "Ikke klar endnu", readyHint: (p, n) => `Glow Pilot gjorde det samme som dine automationer ${p} % af ${n} gange (lys der allerede var tændt tæller ikke).`,
      notReadyHint: (n) => `${n} sammenligninger indtil nu – der skal 10 til, og 90 % enighed.`, takeOver: "Overtag",
      paused: "Pausede automationer", pausedHint: "Slået fra da Glow Pilot overtog rummet – ikke slettet.", takeBack: "Tag tilbage",
      takeBackQ: (r) => `Giv ${r} tilbage til dine automationer?`, takeBackBody: "Rummet går tilbage til skygge, og de pausede automationer slås til igen.",
      deleteQ: "Slet de gamle automationer?", deleteHint: (d) => `Rummet har kørt på Glow Pilot i ${d} dage. Disse automationer er pauset:`,
      del: "Slet", wait: "Vent", inYaml: (f) => `Ligger i en YAML-fil – fjern dem selv${f ? ` (${f})` : ""}`,
      deleted: "Slettet", restore: "Gendan", deletedHint: "Gemt i Glow Pilot – ét tryk sætter den tilbage.",
      kept: "Beholdes som din automation", keptHint: "Glow Pilot kan ikke kopiere disse – de kører videre.",
      sug: "Forslag", sugHint: "Glow Pilots egne måder – ét tryk for at slå til, ét tryk tilbage.", on: "Slå til", no: "Nej tak", undo: "Fortryd",
      s: { follow_day: ["Følg døgnet", "Lysere om dagen, varmere og lavere om aftenen."],
           daylight: ["Brug dagslyset", "Lamperne giver kun det, dagslyset mangler – mindre på lyse dage."],
           night_light: ["Natlys", "Varmt og svagt om natten i stedet for din automations niveau."] },
      level: (ph, v, n, dir) => `Du har skruet ${dir === "up" ? "op" : "ned"} med hånden ${n} gange ${ph === "day" ? "om dagen" : "om natten"} – skal lyset være ${v} %?`,
      undoOf: { follow_day: "Følg døgnet er slået til", daylight: "Brug dagslyset er slået til", night_light: "Natlys er slået til", level_day: "Eget dagniveau", level_night: "Eget natniveau" },
      copy: "Som din automation", copyHint: "Niveauer, farver og tider som dine egne automationer havde dem.",
      reasonKinds: "Ikke dækket: ",
      partly: "Kopieret delvist – Glow Pilot gør ikke: ",
      gap: { switch: (x) => `kontakten ${x} (tag den med som lampe under Rum)`, service: (x) => `noget andet end lys: ${x}`,
             template: "en handling fra en skabelon", steady_until_door: "farven står til lågen åbnes – den blinker 3 gange",
             price_switches_on: "tænder lampen for prisen – den farver kun en tændt lampe" },
    },
    switchOver: "Skift rummet over", switchOverQ: (r) => `Skift ${r} over?`,
    switchOverBody: (r) => `Glow Pilot styrer lyset i ${r}. Disse automationer slås fra (de slettes ikke):`,
    switchOverNone: "Ingen af dine automationer skal slås fra.", yesSwitch: "Skift over",
    turnOff: "Slå fra", turnOn: "Slå til", turnOffQ: (a) => `Slå „${a}“ fra?`, turnOnQ: (a) => `Slå „${a}“ til?`,
    turnOffBody: "Automationen bliver i Home Assistant – du kan slå den til igen her eller under Indstillinger → Automationer.",
    turnOnBody: "Den kører igen ved siden af Glow Pilot. I et rum, Glow Pilot styrer, kan begge tænde de samme lys.",
    stateOn: "Til", stateOff: "Fra", notFound: "ikke fundet", covered: "Dækket", notCovered: "Ikke dækket endnu", readyToSwitch: "Dækket når rummet skiftes",
    coveredHint: { motion: "bevægelse", buttons: "knapper", signals: "signaler", tv: "TV", bedtime: "godnat", smoke: "røgalarm" },
    kinds: { motion: "Bevægelse", buttons: "Knapper", signals: "Signaler", tv: "TV", bedtime: "Godnat", smoke: "Røgalarm" },
    reasons: { blueprint: "Blueprint der ikke er en fjernbetjening til lys – Glow Pilot kan ikke kopiere den", no_motion: "Hverken bevægelse eller fjernbetjening som trigger (tid, scene eller andet)", no_area: "Dens lys har intet område", other: "Glow Pilot kan ikke overtage den" },
    alsoIn: (r) => `også ${r}`, noArea: "Uden rum", houseWide: "Hele huset", inControlNow: "Glow Pilot styrer rummet",
    logIntro: "Efter hver bevægelse i et skyggerum sammenligner Glow Pilot det, den ville have gjort, med det der faktisk skete. De er enige, når lysstyrken er inden for 10 % og farvetemperaturen inden for 400 K. I et rum hvor bevægelse kun slukker lyset, sammenlignes slukningen: de er enige, når begge slukker højst 2 minutter fra hinanden.",
    agreement: "Enighed", agreeOf: (a, n) => `${a} af ${n} enige`, noComparisons: "Ingen sammenligninger endnu – de kommer med bevægelse i skyggerum.",
    ready: "Klar til at skifte over", agree: "Enig", disagree: "Uenig", gp: "Glow Pilot",
    by: { automation: "automation", manual: "i hånden", "already on": "allerede tændt", none: "intet" },
    offCmp: { title: "Sluk efter ingen bevægelse", at: (hm) => `slukket ${hm}`, still: "stadig tændt", keep: "holder det tændt (bevægelse)",
      apart: (m) => `${m} min imellem` },
    offWord: "slukket", today: "I dag", yesterday: "I går", close: "Luk", working: "Arbejder…", refresh: "Opdater",
    settings: "Indstillinger", settingsHint: "Lært af dine automationer, ellers Glow Pilots standard. Ret dem her – dine egne går forud.",
    learnedX: (x) => `lært: ${x}`, defaultX: (x) => `standard: ${x}`, resetOne: "Tilbage til lært eller standard",
    resetAll: "Nulstil alle", saved: "Gemt", followsSun: "følger solen", offV: "fra", onV: "til", noneV: "ingen",
    v: { timeout_min: "Slukker efter", lux_below: "Tænder kun under", max_pct: "Maks lysstyrke", day_pct: "Dag-lysstyrke",
      night_pct: "Natlys", min_pct: "Laveste lysstyrke", warn: "Dæmper før sluk", humidity_hold_above: "Bliver tændt ved fugt",
      auto_on_lights: "Bevægelse tænder", motion_mode: "Bevægelse", tv_off_min: "Slukker efter TV", tv_hold: "Tændt mens TV'et er tændt",
      no_on: "Ingen tænding" },
    mm: { on_off: "Tænd og sluk", off_only: "Kun sluk", nothing: "Ingenting" },
    mmHint: { on_off: "Bevægelse tænder lyset, og slukker det, når ingen har været her et stykke tid.",
      off_only: "Du tænder selv lyset – det slukker, når ingen har været her et stykke tid.",
      nothing: "Bevægelse tænder og slukker intet i dette rum." },
    tvHoldHint: "Sidder man stille foran TV'et, slukker lyset ikke.", tvOffHint: "Når TV'et slukkes, slukker lyset så meget senere – med mindre nogen bevæger sig.",
    noOnHint: "Bevægelse tænder intet i dette tidsrum – den slukker stadig.", noOnNone: "Bevægelse må tænde når som helst.",
    warnHint: (p) => `${p} % i 10 s, så slukket`, humHint: (s) => `Mens ${s} er på eller over`, lampLuxInfo: (x) => `Lamperne giver ≈ ${x} lx på føleren`,
    ltName: "Lys og sensor", ltHint: "Slukker lyset, tænder det på 50 og 100 % og aflæser sensoren hver gang, så Glow Pilot ved, hvor meget din sensor ser af lamperne. Kør den, når det er mørkt udenfor. Mange sensorer melder kun hvert 5. minut, så den kan tage op til 20 minutter – lyset sættes tilbage bagefter.",
    ltRun: "Test lys og sensor", ltAgain: "Test igen", ltRunning: (i, n, p) => `Tester… trin ${i} af ${n}${p ? ` (${p} %)` : " (slukket)"}`, ltWalk: "Gå forbi sensoren nu – mange måler kun, når de mærker bevægelse.",
    ltMeasured: (when) => `Lamperne giver på sensoren (målt ${when}):`, ltDaily: "Glow Pilot måler selv videre efter mørkets frembrud, hver gang sensoren mærker nogen.",
    ltResult: (when) => `Testet ${when}:`, ltOff: "slukket", ltBlind: "Sensoren kan ikke se lamperne – her følger lyset kun solen.",
    ltSeen: "Lyset følger solen, og lamperne giver kun det, dagslyset i rummet mangler.",
    ltErr: { too_bright: "Det er stadig lyst udenfor – kør testen, når det er mørkt.", changed: "Nogen ændrede lyset under testen – prøv igen.", no_reading: "Sensoren gav ingen måling.", failed: "Testen stoppede – prøv igen." },
    less: "Mindre", more: "Mere",
    plugs: "Lamper på et stik", plugsHint: "De her ligner en LED-strip eller lampe på et smart stik. Tag dem med, så styrer Glow Pilot dem som lys (tænd/sluk). Dine automationer, der bruger stikket, virker stadig.",
    plugTake: "Tag med", plugNo: "Ikke en lampe",
    bIntro: "Tryk på en knap på fjernbetjeningen – den lyser op her. Vælg så, hvad den skal gøre.",
    bNone: "Ingen fjernbetjeninger fundet endnu. Tryk på en knap, så dukker den op her.",
    bButton: (n) => (n === null || n === "" ? "Knap" : `Knap ${n}`), bRoom: "Rum", bRoomAuto: (r) => (r ? `Automatisk (${r})` : "Automatisk"),
    bKinds: { press: "Tryk", double: "Dobbelttryk", hold: "Hold", rotate: "Drej" },
    bAuto: (x) => `Automatisk (${x})`, bPressed: "Trykket lige nu",
    bShadow: "Logges kun indtil videre – slå Knapper til i rummet, eller lad Glow Pilot styre det.",
    bOwner: (a) => `Din automation "${a}" styrer stadig knappen. Slå den fra under Overgang først.`,
    bA: { auto: "Automatisk", toggle: "Tænd/sluk", on: "Tænd", off: "Sluk", moods: "Næste stemning", all_off: "Sluk hele huset", colour: "Farve",
      nothing: "Ingenting", up: "Lysere", down: "Mørkere", kelvin: "Varmere/koldere", brightness: "Lysstyrke", mood: "Stemning" },
  },
};

const ROOM_TYPES = ["hallway", "bathroom", "living", "kitchen", "bedroom", "kids", "other"];
const ROOM_ICON = {
  living: "mdi:sofa-outline", kitchen: "mdi:pot-steam-outline", hallway: "mdi:hanger", bathroom: "mdi:shower-head",
  bedroom: "mdi:bed-outline", kids: "mdi:teddy-bear", other: "mdi:lightbulb-outline",
};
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
const KIND_ICON = {
  motion: "mdi:motion-sensor", buttons: "mdi:gesture-tap-button", signals: "mdi:lightbulb-alert", tv: "mdi:television",
  bedtime: "mdi:weather-night", smoke: "mdi:smoke-detector-variant",
};
const DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"];
const AMBER = [255, 176, 64];
const OFF_GLOW = [150, 120, 110];

/** Hours (20.5) as "20:30". */
function hhmm(h) {
  const m = Math.round(Number(h) * 60) % (24 * 60);
  return `${String(Math.floor(m / 60)).padStart(2, "0")}:${String(m % 60).padStart(2, "0")}`;
}

const esc = (s) =>
  String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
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

function lightRgb(a) {
  if (Array.isArray(a.rgb_color) && a.rgb_color.length >= 3) return a.rgb_color.slice(0, 3).map(clamp);
  if (Array.isArray(a.hs_color) && a.hs_color.length >= 2) return hsRgb(Number(a.hs_color[0]), Number(a.hs_color[1]));
  if (typeof a.color_temp_kelvin === "number") return kelvinRgb(a.color_temp_kelvin);
  return null;
}

const vivid = (c) => {
  const m = Math.max(...c, 1);
  return c.map((x) => clamp((x * 255) / m));
};
const lift = (c, p) => c.map((x) => clamp(x + (255 - x) * p));

/** Glow of a room from the lights that are on: brightness-weighted mean colour and how strong. */
function glowOf(on) {
  if (!on.length) return { rgb: OFF_GLOW, level: 0 };
  const cols = on.map((s) => {
    const a = s.attributes || {};
    return { c: lightRgb(a), w: Math.max(0.1, (typeof a.brightness === "number" ? a.brightness : 255) / 255) };
  });
  const known = cols.filter((x) => x.c);
  const level = cols.reduce((a, x) => a + x.w, 0) / cols.length;
  if (!known.length) return { rgb: AMBER, level };
  const tw = known.reduce((a, x) => a + x.w, 0);
  return { rgb: vivid([0, 1, 2].map((i) => known.reduce((a, x) => a + x.c[i] * x.w, 0) / tw)), level };
}

function glowVars(g) {
  const gi = g.level ? (0.55 + 0.45 * Math.min(1, g.level * 1.6)).toFixed(2) : "0.25";
  return `--g:${g.rgb.join(",")};--gl:${lift(g.rgb, 0.35).join(",")};--gi:${gi}`;
}

/** A mood swatch as a CSS colour (dimmer swatches a little darker, off as a dark ring). */
function swatchCss(sw) {
  if (sw.off) return null;
  const rgb = sw.hs ? hsRgb(sw.hs[0], sw.hs[1]) : kelvinRgb(sw.k || 2700);
  const p = Math.max(0.55, Math.min(1, 0.55 + (sw.pct ?? 100) / 220));
  return `rgb(${rgb.map((x) => clamp(x * p)).join(",")})`;
}

const STYLE = `
  :host {
    display: block; height: 100%; min-height: 100vh; box-sizing: border-box; position: relative;
    --gp-text: #fbf1e8; --gp-muted: #c9b2a6; --gp-faint: #a58e84; --gp-amber: #ffb43c; --gp-gold: #ffc94d;
    --gp-line: rgba(255, 228, 210, .10); --gp-glass: rgba(255, 255, 255, .045); --gp-ok: #7fd6a4; --gp-bad: #ff9b85;
    color: var(--gp-text); font-family: var(--paper-font-body1_-_font-family, Roboto, "Segoe UI", system-ui, sans-serif);
    -webkit-font-smoothing: antialiased;
    background:
      radial-gradient(70% 40% at 8% 0%, rgba(255, 160, 60, .20), transparent 70%),
      radial-gradient(60% 40% at 100% 100%, rgba(140, 40, 100, .28), transparent 70%),
      linear-gradient(170deg, #2b1a1e 0%, #211419 50%, #180e14 100%);
    background-attachment: fixed;
  }
  * { box-sizing: border-box; }
  button, input, select { font: inherit; color: inherit; }
  ha-icon { color: inherit; flex: none; }
  .scroller { position: absolute; inset: 0; overflow-y: auto; -webkit-overflow-scrolling: touch; }
  .toolbar {
    position: sticky; top: 0; z-index: 5; display: flex; align-items: center; gap: 6px; height: 56px; padding: 0 12px 0 4px;
    background: linear-gradient(180deg, rgba(36, 22, 27, .92), rgba(36, 22, 27, .78)); backdrop-filter: blur(14px);
    -webkit-backdrop-filter: blur(14px); border-bottom: 1px solid var(--gp-line);
  }
  .toolbar ha-menu-button { color: var(--gp-text); --mdc-theme-text-primary-on-background: var(--gp-text); }
  .toolbar .brand { display: flex; align-items: center; gap: 10px; padding-left: 10px; min-width: 0; }
  .toolbar .logo { width: 30px; height: 30px; border-radius: 10px; display: grid; place-items: center; --mdc-icon-size: 20px;
    color: #2a1606; background: radial-gradient(circle at 40% 30%, #ffe2a6, #ffad3a 60%, #e8821e);
    box-shadow: 0 0 16px rgba(255, 170, 60, .55); }
  .toolbar .tt { font-size: 20px; font-weight: 600; letter-spacing: .01em; white-space: nowrap; }
  .toolbar .st { margin-left: auto; font-size: 13px; color: var(--gp-muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .tabs-in { display: flex; gap: 6px; max-width: 1192px; margin: 0 auto; }
  @media (min-width: 900px) { .tabs { padding-left: 24px !important; padding-right: 24px !important; } }
  .tabs {
    position: sticky; top: 56px; z-index: 4; display: block; padding: 10px 16px; overflow-x: auto; scrollbar-width: none;
    background: linear-gradient(180deg, rgba(33, 20, 25, .86), rgba(33, 20, 25, .55) 80%, transparent);
    backdrop-filter: blur(10px); -webkit-backdrop-filter: blur(10px);
  }
  .tabs::-webkit-scrollbar { display: none; }
  .tab {
    flex: none; display: flex; align-items: center; gap: 7px; height: 40px; padding: 0 16px; border-radius: 20px; cursor: pointer;
    border: 1px solid var(--gp-line); background: var(--gp-glass); color: var(--gp-muted); font-size: 14.5px; font-weight: 500;
    --mdc-icon-size: 19px; transition: background .2s, color .2s, box-shadow .2s; -webkit-tap-highlight-color: transparent;
  }
  .tab.on {
    color: #2a1606; border-color: transparent; font-weight: 600;
    background: linear-gradient(90deg, #ffa21f, var(--gp-amber) 60%, #ffc458);
    box-shadow: 0 0 18px rgba(255, 170, 50, .40), inset 0 1px 0 rgba(255, 255, 255, .3);
  }
  .tab .n { font-size: 12px; min-width: 20px; height: 20px; border-radius: 10px; display: grid; place-items: center; padding: 0 6px;
    background: rgba(255, 255, 255, .12); }
  .tab.on .n { background: rgba(60, 30, 0, .18); }
  @media (max-width: 599px) {
    .tabs { padding: 8px 10px !important; }
    .tabs-in { gap: 4px; }
    .tab { flex: 1 1 0; min-width: 0; flex-direction: column; justify-content: center; gap: 2px; height: 56px; padding: 0 2px;
      border-radius: 16px; font-size: 11.5px; --mdc-icon-size: 22px; position: relative; }
    .tab .tl { max-width: 100%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .tab .n { position: absolute; top: 4px; right: calc(50% - 26px); min-width: 17px; height: 17px; font-size: 10.5px; padding: 0 4px; }
    .tab.on .n { background: rgba(60, 30, 0, .22); }
  }
  .content { max-width: 1240px; margin: 0 auto; padding: 6px 16px 40px; display: flex; flex-direction: column; gap: 14px; }
  .cols { display: grid; grid-template-columns: minmax(0, 1fr); gap: 14px; align-items: start; }
  @media (min-width: 900px) { .cols { grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); } .content { padding: 10px 24px 48px; } }
  .glass {
    position: relative; border-radius: 22px; padding: 16px; border: 1px solid rgba(255, 214, 180, .12);
    background:
      radial-gradient(90% 60% at 0% 0%, rgba(255, 170, 70, .09), transparent 70%),
      linear-gradient(165deg, rgba(58, 36, 40, .72), rgba(36, 22, 28, .72));
    box-shadow: 0 10px 30px rgba(15, 4, 10, .35), inset 0 1px 0 rgba(255, 240, 225, .07);
  }
  .h { display: flex; align-items: center; gap: 10px; margin: 0 0 4px; font-size: 17px; font-weight: 600; }
  .h ha-icon { --mdc-icon-size: 22px; color: #f3d8b6; }
  .h .r { margin-left: auto; }
  .hint { font-size: 13.5px; line-height: 1.45; color: var(--gp-muted); margin: 2px 0 10px; }
  .sec { font-size: 12.5px; font-weight: 600; letter-spacing: .08em; text-transform: uppercase; color: var(--gp-faint); margin: 8px 4px 0; }
  .list { display: flex; flex-direction: column; gap: 8px; }
  .row {
    position: relative; display: flex; align-items: center; gap: 12px; min-height: 64px; padding: 8px 12px 8px 14px; border-radius: 18px;
    border: 1px solid rgba(255, 235, 220, .07); background: rgba(255, 255, 255, .035);
    box-shadow: inset 0 1px 0 rgba(255, 255, 255, .05); transition: background .4s, border-color .4s, transform .12s;
  }
  button.row { width: 100%; text-align: left; cursor: pointer; -webkit-tap-highlight-color: transparent; }
  button.row:active { transform: scale(.99); }
  button.row:hover { border-color: rgba(255, 235, 220, .16); }
  .row.lit {
    background: linear-gradient(90deg, rgba(var(--g), calc(.26 * var(--gi))), rgba(var(--g), .04) 78%), rgba(255, 255, 255, .03);
    border-color: rgba(var(--gl), .18);
  }
  .ri { flex: none; width: 42px; height: 42px; border-radius: 14px; display: grid; place-items: center; --mdc-icon-size: 26px;
    color: var(--gp-faint); background: rgba(255, 255, 255, .05); transition: color .4s; }
  .row.lit .ri { color: rgb(var(--gl)); background: rgba(var(--g), .14); filter: drop-shadow(0 0 6px rgba(var(--g), .4)); }
  .rt { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 3px; }
  .rn { font-size: 16.5px; font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .rs { font-size: 13.5px; color: var(--gp-muted); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .row.lit .rs { color: #ead8cb; }
  .chev { flex: none; color: var(--gp-faint); --mdc-icon-size: 22px; }
  .pill { flex: none; display: inline-flex; align-items: center; gap: 5px; height: 24px; padding: 0 10px; border-radius: 12px;
    font-size: 12.5px; font-weight: 600; white-space: nowrap; --mdc-icon-size: 14px; }
  .pill.control { color: #2a1606; background: linear-gradient(90deg, #ffa21f, var(--gp-amber)); box-shadow: 0 0 10px rgba(255, 170, 50, .35); }
  .pill.shadow { color: var(--gp-muted); background: rgba(255, 255, 255, .07); border: 1px solid rgba(255, 235, 220, .12); }
  .pill.ok { color: #0f2a1a; background: var(--gp-ok); }
  .pill.bad { color: #3a0f08; background: var(--gp-bad); }
  .pill.dim { color: var(--gp-muted); background: rgba(255, 255, 255, .07); }
  .pill.ready { color: #ffd99a; background: rgba(255, 180, 60, .14); border: 1px solid rgba(255, 190, 90, .35); }
  .pill.on { color: #2a1606; background: #ffd27a; }
  .switch {
    position: relative; flex: none; width: 54px; height: 32px; border-radius: 16px; border: 0; padding: 0; cursor: pointer;
    transition: background .25s, box-shadow .25s; -webkit-tap-highlight-color: transparent;
    background: rgba(255, 255, 255, .12); box-shadow: inset 0 1px 3px rgba(0, 0, 0, .35);
  }
  .switch::before { content: ""; position: absolute; inset: -6px -2px; }
  .switch::after {
    content: ""; position: absolute; top: 4px; left: 4px; width: 24px; height: 24px; border-radius: 50%;
    background: radial-gradient(circle at 40% 35%, #fffaf2, #f1dcc6); box-shadow: 0 1px 4px rgba(0, 0, 0, .45);
    transition: transform .25s cubic-bezier(.3, .7, .4, 1);
  }
  .switch.on { background: linear-gradient(90deg, #ffa21f, var(--gp-amber) 60%, #ffc458);
    box-shadow: 0 0 16px rgba(255, 170, 50, .45), inset 0 1px 0 rgba(255, 255, 255, .25); }
  .switch.on::after { transform: translateX(22px); }
  .switch[disabled] { opacity: .4; cursor: default; }
  .set { display: flex; align-items: center; gap: 12px; padding: 12px 2px; border-top: 1px solid var(--gp-line); }
  .set:first-child { border-top: 0; }
  .set .si { flex: none; width: 34px; height: 34px; border-radius: 11px; display: grid; place-items: center; --mdc-icon-size: 20px;
    color: #f3d8b6; background: rgba(255, 255, 255, .06); }
  .set .sl { flex: 1; min-width: 0; }
  .set .sn { font-size: 15px; font-weight: 500; }
  .set .sh { font-size: 12.5px; color: var(--gp-muted); line-height: 1.4; margin-top: 2px; }
  .set.col { flex-wrap: wrap; }
  .bt { border-top: 1px solid var(--gp-line); padding: 12px 2px; border-radius: 14px; transition: background .4s, box-shadow .4s; }
  .bt.hit { background: rgba(255, 196, 110, .12); box-shadow: 0 0 0 2px var(--gp-gold); padding: 12px 10px; }
  .bt .bh { display: flex; align-items: center; gap: 8px; font-size: 15px; font-weight: 600; margin-bottom: 8px; }
  .bt .bh .pressed { margin-left: auto; font-size: 12px; font-weight: 600; color: var(--gp-gold); }
  .bt .br { display: grid; grid-template-columns: 110px 1fr; align-items: center; gap: 8px; margin: 6px 0; }
  .bt .br.hit .bl { color: var(--gp-gold); font-weight: 600; }
  .bt .bl { font-size: 13.5px; color: var(--gp-muted); }
  .bt .br select { width: 100%; }
  .bt .warn { font-size: 12.5px; color: #ffcf8a; margin: 4px 0 6px; line-height: 1.4; }
  .ctrl { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
  .set.col .ctrl { width: 100%; padding-left: 46px; }
  select, input[type="time"], input[type="text"] {
    height: 42px; padding: 0 12px; border-radius: 13px; font-size: 15px; color: var(--gp-text); outline: none; min-width: 0;
    background: rgba(0, 0, 0, .28); border: 1.5px solid rgba(255, 230, 210, .16); color-scheme: dark;
  }
  select { padding-right: 32px; appearance: none; -webkit-appearance: none; max-width: 100%;
    background-image: linear-gradient(45deg, transparent 50%, #e9cdb6 50%), linear-gradient(135deg, #e9cdb6 50%, transparent 50%);
    background-position: calc(100% - 17px) 18px, calc(100% - 12px) 18px; background-size: 5px 5px; background-repeat: no-repeat; }
  select option { background: #2b1a1e; color: var(--gp-text); }
  input[type="time"] { width: 136px; font-variant-numeric: tabular-nums; }
  select:focus, input:focus { border-color: var(--gp-gold); }
  .lbl { font-size: 13px; color: var(--gp-muted); }
  .tp { display: inline-flex; align-items: center; gap: 8px; }
  .tp .lbl { min-width: 22px; }
  .lbl.wk { min-width: 70px; font-weight: 600; }
  .set.col .ctrl select { flex: 1; width: 100%; }
  .btn { height: 40px; padding: 0 16px; border-radius: 13px; border: 1px solid rgba(255, 235, 220, .14); cursor: pointer;
    font-weight: 600; font-size: 14px; background: rgba(255, 255, 255, .08); color: var(--gp-text); white-space: nowrap;
    display: inline-flex; align-items: center; gap: 7px; --mdc-icon-size: 18px; -webkit-tap-highlight-color: transparent; }
  .btn:hover { background: rgba(255, 255, 255, .12); }
  .btn.pri { background: linear-gradient(90deg, #ffa21f, var(--gp-amber)); color: #2a1606; border-color: transparent;
    box-shadow: 0 0 14px rgba(255, 170, 50, .30); }
  .btn.warn { background: #c8473a; color: #fff; border-color: transparent; }
  .btn.sm { height: 34px; padding: 0 12px; font-size: 13px; border-radius: 11px; }
  .btn.link { background: none; border: 0; color: var(--gp-gold); padding: 0 4px; height: 30px; }
  .btn[disabled] { opacity: .45; cursor: default; }
  .grid2 { display: grid; grid-template-columns: repeat(auto-fill, minmax(140px, 1fr)); gap: 8px; }
  .kv { padding: 10px 12px; border-radius: 14px; background: rgba(255, 255, 255, .04); border: 1px solid var(--gp-line); min-width: 0; }
  .kv .k { font-size: 12px; color: var(--gp-faint); }
  .kv .v { font-size: 15px; font-weight: 600; margin-top: 2px; overflow-wrap: anywhere; }
  .kv .v small { font-weight: 400; color: var(--gp-muted); font-size: 12px; }
  .light { display: flex; align-items: center; gap: 10px; padding: 9px 2px; border-top: 1px solid var(--gp-line); }
  .light:first-child { border-top: 0; }
  .dot { flex: none; width: 10px; height: 10px; border-radius: 50%; background: rgba(255, 255, 255, .14); }
  .dot.on { background: rgb(var(--c, 255, 190, 110)); box-shadow: 0 0 10px rgb(var(--c, 255, 190, 110)); }
  .light .ln { flex: 1; min-width: 0; font-size: 14.5px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .tags { display: flex; gap: 4px; flex-wrap: wrap; justify-content: flex-end; }
  .tag { font-size: 11.5px; padding: 2px 7px; border-radius: 8px; background: rgba(255, 255, 255, .07); color: var(--gp-muted); white-space: nowrap; }
  .tag.hl { background: rgba(255, 180, 60, .18); color: #ffd99a; }
  .mchips { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 4px; }
  .mchip { display: inline-flex; align-items: center; gap: 6px; min-height: 36px; padding: 0 12px; border-radius: 18px; font: inherit; font-size: 13.5px;
    border: 1px solid rgba(255, 235, 220, .14); background: transparent; color: var(--gp-muted); cursor: pointer; --mdc-icon-size: 18px; }
  .mchip.on { background: rgba(255, 180, 60, .18); border-color: rgba(255, 180, 60, .45); color: #ffd99a; }
  .mood-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 10px; }
  .mt {
    position: relative; display: flex; flex-direction: column; gap: 8px; padding: 12px; border-radius: 18px; min-height: 108px;
    background:
      radial-gradient(120% 95% at 25% 10%, color-mix(in srgb, var(--t1) 70%, transparent), transparent 72%),
      radial-gradient(100% 100% at 100% 100%, color-mix(in srgb, var(--t2) 80%, transparent), transparent 75%),
      rgba(255, 255, 255, .04);
    border: 1.5px solid rgba(255, 235, 220, .10); box-shadow: inset 0 1px 0 rgba(255, 255, 255, .10), 0 4px 12px rgba(0, 0, 0, .22);
  }
  .mt .mi { color: var(--ic); --mdc-icon-size: 30px; filter: drop-shadow(0 0 6px color-mix(in srgb, var(--ic) 55%, transparent)); }
  .mt .mn { font-size: 15px; font-weight: 600; text-shadow: 0 1px 3px rgba(0, 0, 0, .45); }
  .mt .md { font-size: 12px; color: #ead8cb; opacity: .85; }
  .sw { display: flex; gap: 4px; flex-wrap: wrap; }
  .sw i { width: 16px; height: 16px; border-radius: 50%; background: var(--s); box-shadow: 0 0 8px var(--s), inset 0 1px 1px rgba(255, 255, 255, .4); }
  .sw i.off { background: transparent; box-shadow: none; border: 1.5px dashed rgba(255, 235, 220, .35); }
  .own { display: flex; align-items: center; gap: 12px; padding: 10px 2px; border-top: 1px solid var(--gp-line); flex-wrap: wrap; }
  .own:first-of-type { border-top: 0; }
  .own .oi { flex: none; width: 40px; height: 40px; border-radius: 13px; display: grid; place-items: center; --mdc-icon-size: 22px;
    color: #ffb8d0; background: radial-gradient(120% 95% at 25% 10%, #93305fcc, transparent 72%), rgba(255, 255, 255, .05); }
  .own .on { flex: 1; min-width: 120px; }
  .own .on b { display: block; font-size: 15px; font-weight: 600; margin-bottom: 5px; overflow-wrap: anywhere; }
  .own .acts { display: flex; gap: 6px; margin-left: auto; }
  .own form { display: flex; gap: 8px; width: 100%; padding-left: 52px; flex-wrap: wrap; }
  .own form input { flex: 1; min-width: 140px; }
  .daychips { display: flex; gap: 6px; flex-wrap: wrap; }
  .day { width: 44px; height: 36px; border-radius: 12px; border: 1px solid var(--gp-line); background: rgba(255, 255, 255, .05);
    color: var(--gp-muted); cursor: pointer; font-size: 13px; font-weight: 600; -webkit-tap-highlight-color: transparent; }
  .day.on { color: #2a1606; background: #ffc458; border-color: transparent; box-shadow: 0 0 10px rgba(255, 180, 60, .35); }
  .day[disabled] { opacity: .45; cursor: default; }
  .day[disabled].on { color: var(--gp-muted); background: rgba(255, 255, 255, .10); box-shadow: none; }
  .set.col .daychips { flex: 1 1 100%; }
  .set.col .day { flex: 1 1 0; min-width: 0; width: auto; max-width: 52px; }
  .h .pill ha-icon { --mdc-icon-size: 14px; color: inherit; }
  .mig { display: flex; flex-direction: column; gap: 8px; padding: 12px 0; border-top: 1px solid var(--gp-line); }
  .mig:first-of-type { border-top: 0; }
  .mig .top { display: flex; align-items: flex-start; gap: 10px; }
  .mig .an { flex: 1; min-width: 0; font-size: 15px; font-weight: 600; line-height: 1.3; overflow-wrap: anywhere; }
  .mig .an small { display: block; font-weight: 400; font-size: 12.5px; color: var(--gp-faint); margin-top: 2px; }
  .mig .meta { display: flex; gap: 6px; flex-wrap: wrap; align-items: center; }
  .mig .lrn { font-size: 13px; color: var(--gp-muted); line-height: 1.45; }
  .mig .bot { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
  .state { display: inline-flex; align-items: center; gap: 6px; font-size: 13px; color: var(--gp-muted); }
  .state .dot.on { --c: 255, 200, 120; }
  .gh { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; margin-bottom: 4px; }
  .gh .ri { width: 38px; height: 38px; --mdc-icon-size: 22px; color: #f3d8b6; }
  .gh .gn { font-size: 17px; font-weight: 600; flex: 1; min-width: 0; }
  .gh .btn { margin-left: auto; }
  .bar { position: relative; height: 10px; border-radius: 5px; background: rgba(255, 255, 255, .08); overflow: hidden; }
  .bar i { position: absolute; inset: 0 auto 0 0; border-radius: 5px; background: linear-gradient(90deg, #ffa21f, #ffd27a);
    box-shadow: 0 0 12px rgba(255, 180, 60, .5); }
  .bar i.good { background: linear-gradient(90deg, #4fbf86, #9fe8bf); box-shadow: 0 0 12px rgba(120, 220, 160, .45); }
  .sum { display: grid; grid-template-columns: minmax(0, 1.1fr) minmax(0, 2fr) auto; gap: 8px 12px; align-items: center; }
  .sum .sn { font-size: 14.5px; font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .sum .sp { font-size: 13px; color: var(--gp-muted); text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
  .sum .sp b { color: var(--gp-text); font-size: 15px; }
  .cmp { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 4px 12px; align-items: center; padding: 10px 2px; border-top: 1px solid var(--gp-line); }
  .cmp:first-of-type { border-top: 0; }
  .cmp .ct { font-size: 13px; color: var(--gp-faint); font-variant-numeric: tabular-nums; white-space: nowrap; }
  .cmp .cw { min-width: 0; }
  .cmp .cg { font-size: 12.5px; color: var(--gp-faint); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .cmp .cc { font-size: 14px; line-height: 1.4; }
  .cmp .cc b { font-weight: 600; }
  .roomchips { display: flex; gap: 6px; overflow-x: auto; scrollbar-width: none; padding: 2px 0 4px; }
  .roomchips::-webkit-scrollbar { display: none; }
  .rc { flex: none; height: 36px; padding: 0 14px; border-radius: 18px; border: 1px solid var(--gp-line); background: var(--gp-glass);
    color: var(--gp-muted); cursor: pointer; font-size: 13.5px; font-weight: 500; display: inline-flex; gap: 6px; align-items: center; }
  .rc.on { color: var(--gp-text); border-color: rgba(255, 200, 120, .5); background: rgba(255, 180, 60, .16); }
  .rc small { color: var(--gp-faint); font-size: 12px; }
  .empty { font-size: 14px; color: var(--gp-muted); padding: 8px 2px; line-height: 1.45; }
  .unas { display: flex; align-items: center; gap: 10px; padding: 8px 2px; border-top: 1px solid var(--gp-line); font-size: 14.5px; }
  .unas:first-of-type { border-top: 0; }
  .unas code { font-size: 12px; color: var(--gp-faint); margin-left: auto; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; max-width: 45%; }
  a.btn { text-decoration: none; }
  .veil { position: fixed; inset: 0; z-index: 20; background: rgba(10, 3, 8, .62); backdrop-filter: blur(4px);
    -webkit-backdrop-filter: blur(4px); display: flex; align-items: flex-end; justify-content: center; }
  .veil.opening { animation: fade .18s ease; }
  .sheet {
    width: 100%; max-height: 92vh; overflow-y: auto; border-radius: 26px 26px 0 0; padding: 8px 16px 28px;
    border: 1px solid rgba(255, 214, 180, .14); border-bottom: 0;
    background:
      radial-gradient(90% 34% at 12% 0%, rgba(var(--g), calc(.34 * var(--gi))), transparent 70%),
      radial-gradient(120% 70% at 100% 108%, rgba(120, 38, 84, .30), transparent 62%),
      linear-gradient(165deg, #33201f 0%, #26171c 55%, #1d1117 100%);
    box-shadow: 0 -10px 40px rgba(0, 0, 0, .45);
  }
  .opening .sheet { animation: up .22s cubic-bezier(.3, .7, .4, 1); }
  .grab { width: 44px; height: 5px; border-radius: 3px; background: rgba(255, 235, 220, .25); margin: 4px auto 10px; }
  .sh-head { display: flex; align-items: center; gap: 12px; margin-bottom: 8px; }
  .sh-head .ri { width: 48px; height: 48px; --mdc-icon-size: 28px; }
  .sh-head .rn { font-size: 22px; }
  .x { flex: none; width: 40px; height: 40px; border-radius: 50%; border: 0; background: rgba(255, 255, 255, .08); cursor: pointer;
    display: grid; place-items: center; --mdc-icon-size: 22px; margin-left: auto; }
  .card2 { border-radius: 18px; padding: 4px 14px; background: rgba(255, 255, 255, .035); border: 1px solid var(--gp-line); margin-top: 12px; }
  .rsec { padding: 10px 14px 12px; }
  .rsh { display: flex; align-items: center; gap: 10px; min-height: 32px; }
  .rsh .si { flex: none; }
  .rst { flex: 1; min-width: 0; display: flex; flex-wrap: wrap; align-items: baseline; gap: 2px 8px; }
  .rtt { font-weight: 600; }
  .src { font-size: 11px; opacity: .55; white-space: nowrap; }
  .src.own { color: var(--gp-amber); opacity: .8; }
  .rss { font-size: 13px; line-height: 1.45; opacity: .78; margin: 4px 0 0 0; overflow-wrap: anywhere; }
  .rsb { margin-top: 8px; border-top: 1px solid var(--gp-line); }
  .rsb .light { flex-wrap: wrap; }
  .rsb .light .ln { flex-basis: 120px; }
  .rsb .card2 { margin-top: 0; border: 0; background: none; padding: 0; }
  .rsh .btn.sm { flex: none; }
  .card2 .warnbox { border-left: 3px solid #f59e0b; padding-left: 8px; }
  .card2 .sug { margin: 8px 0; padding: 8px 10px; border-radius: 12px; background: rgba(255, 255, 255, .04); }
  .card2 .sug .sugb { margin-top: 8px; display: flex; gap: 6px; flex-wrap: wrap; }
  .card2.tk .set { align-items: flex-start; }
  .card2.tk .set > .si { margin-top: 2px; }
  .card2 .sec { margin: 12px 0 2px; }
  .dialog { width: min(480px, calc(100% - 32px)); margin: auto; border-radius: 24px; padding: 20px; border: 1px solid rgba(255, 214, 180, .16);
    background: radial-gradient(90% 40% at 10% 0%, rgba(255, 170, 70, .16), transparent 70%), linear-gradient(165deg, #3a2426, #24161b);
    box-shadow: 0 20px 50px rgba(0, 0, 0, .5); }
  .opening .dialog { animation: pop .18s ease; }
  .veil.center { align-items: center; }
  .dialog h3 { margin: 0 0 8px; font-size: 18px; }
  .dialog p { margin: 0 0 10px; font-size: 14px; color: var(--gp-muted); line-height: 1.45; }
  .dialog ul { margin: 0 0 12px; padding-left: 18px; font-size: 14.5px; line-height: 1.6; }
  .dialog .acts { display: flex; gap: 8px; justify-content: flex-end; margin-top: 14px; flex-wrap: wrap; }
  .toast { position: fixed; left: 50%; bottom: 18px; transform: translateX(-50%); z-index: 30; max-width: calc(100% - 32px);
    padding: 12px 16px; border-radius: 14px; background: #4a1f1b; color: #ffd8cc; border: 1px solid rgba(255, 150, 130, .35);
    box-shadow: 0 10px 30px rgba(0, 0, 0, .4); font-size: 14px; }
  .saved { position: fixed; left: 50%; bottom: 22px; transform: translateX(-50%); z-index: 31; display: inline-flex; align-items: center;
    gap: 6px; height: 32px; padding: 0 14px; border-radius: 16px; font-size: 13.5px; font-weight: 600; color: #2a1606; --mdc-icon-size: 16px;
    background: linear-gradient(90deg, #ffb43c, #ffd27a); box-shadow: 0 6px 20px rgba(0, 0, 0, .35), 0 0 14px rgba(255, 180, 60, .4);
    animation: pop .18s ease; pointer-events: none; }
  .vf { padding: 12px 0; border-top: 1px solid var(--gp-line); }
  .hint + .vf { border-top: 0; padding-top: 4px; }
  .vf.line { display: flex; align-items: center; gap: 12px; }
  .vf .vt { flex: 1; min-width: 0; }
  .vh { display: flex; align-items: baseline; gap: 8px; }
  .vn { font-size: 15px; font-weight: 500; }
  .vv { margin-left: auto; font-size: 15px; font-weight: 600; font-variant-numeric: tabular-nums; white-space: nowrap; color: #ffe2b0; }
  .vv.auto { color: var(--gp-muted); font-weight: 500; }
  .vs { display: flex; align-items: center; gap: 6px; min-height: 20px; margin-top: 3px; font-size: 12.5px; color: var(--gp-faint); }
  .vs .mine { color: #ffd99a; }
  .vsub { font-size: 12.5px; color: var(--gp-muted); margin-top: 2px; line-height: 1.4; }
  .rs1 { flex: none; width: 24px; height: 24px; border-radius: 50%; border: 0; padding: 0; cursor: pointer; display: grid; place-items: center;
    background: rgba(255, 190, 90, .16); color: var(--gp-gold); --mdc-icon-size: 15px; -webkit-tap-highlight-color: transparent; position: relative; }
  .rs1::before { content: ""; position: absolute; inset: -8px; }
  .stepper { flex: none; display: inline-flex; align-items: center; gap: 2px; padding: 3px; border-radius: 16px;
    background: rgba(0, 0, 0, .28); border: 1.5px solid rgba(255, 230, 210, .16); }
  .stepper button { width: 36px; height: 34px; border-radius: 12px; border: 0; cursor: pointer; display: grid; place-items: center;
    background: rgba(255, 255, 255, .07); --mdc-icon-size: 18px; -webkit-tap-highlight-color: transparent; }
  .stepper button:active { background: rgba(255, 190, 90, .25); }
  .stepper button[disabled] { opacity: .35; cursor: default; }
  .stepper .sv { min-width: 70px; text-align: center; font-size: 15px; font-weight: 600; font-variant-numeric: tabular-nums; color: #ffe2b0; }
  input[type="range"].rng { -webkit-appearance: none; appearance: none; display: block; width: 100%; height: 30px; margin: 6px 0 0;
    background: transparent; cursor: pointer; --p: 50%; touch-action: pan-y; }
  .rng::-webkit-slider-runnable-track { height: 8px; border-radius: 4px;
    background: linear-gradient(90deg, #ffa21f, #ffd27a) 0 / var(--p) 100% no-repeat, rgba(255, 255, 255, .10); }
  .rng::-moz-range-track { height: 8px; border-radius: 4px; background: rgba(255, 255, 255, .10); }
  .rng::-moz-range-progress { height: 8px; border-radius: 4px; background: linear-gradient(90deg, #ffa21f, #ffd27a); }
  .rng::-webkit-slider-thumb { -webkit-appearance: none; width: 24px; height: 24px; margin-top: -8px; border-radius: 50%; border: 0;
    background: radial-gradient(circle at 40% 35%, #fffaf2, #f1dcc6); box-shadow: 0 1px 4px rgba(0, 0, 0, .5), 0 0 10px rgba(255, 180, 60, .45); }
  .rng::-moz-range-thumb { width: 24px; height: 24px; border-radius: 50%; border: 0;
    background: radial-gradient(circle at 40% 35%, #fffaf2, #f1dcc6); box-shadow: 0 1px 4px rgba(0, 0, 0, .5); }
  .rng.auto::-webkit-slider-runnable-track { background: rgba(255, 255, 255, .10); }
  .rng.auto::-webkit-slider-thumb { opacity: .55; }
  .rng:focus-visible { outline: 2px solid var(--gp-gold); outline-offset: 2px; border-radius: 6px; }
  .checks { display: flex; flex-direction: column; gap: 2px; margin-top: 6px; }
  .chk { display: flex; align-items: center; gap: 10px; min-height: 40px; padding: 0 4px; border-radius: 12px; cursor: pointer; font-size: 14.5px;
    -webkit-tap-highlight-color: transparent; }
  .chk input { position: absolute; opacity: 0; width: 1px; height: 1px; }
  .chk .box { flex: none; width: 22px; height: 22px; border-radius: 7px; display: grid; place-items: center; --mdc-icon-size: 16px; color: transparent;
    border: 1.5px solid rgba(255, 230, 210, .3); background: rgba(0, 0, 0, .25); transition: background .2s, border-color .2s; }
  .chk input:checked + .box { color: #2a1606; border-color: transparent; background: linear-gradient(135deg, #ffa21f, #ffd27a);
    box-shadow: 0 0 10px rgba(255, 180, 60, .4); }
  .chk input:focus-visible + .box { outline: 2px solid var(--gp-gold); outline-offset: 2px; }
  .chk .cn { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .vfoot { display: flex; align-items: center; gap: 8px; padding: 4px 0 12px; }
  .vfoot .lbl { flex: 1; min-width: 0; font-size: 12.5px; color: var(--gp-faint); }
  .msg { padding: 32px 16px; color: var(--gp-muted); text-align: center; }
  @media (min-width: 900px) {
    .veil { align-items: center; }
    .sheet { width: min(760px, calc(100% - 48px)); border-radius: 26px; border-bottom: 1px solid rgba(255, 214, 180, .14); max-height: 88vh; padding: 12px 22px 24px; }
    .grab { display: none; }
  }
  @keyframes fade { from { opacity: 0; } }
  @keyframes up { from { transform: translateY(40px); opacity: .4; } }
  @keyframes pop { from { transform: scale(.96); opacity: 0; } }
  .switch:focus-visible, .btn:focus-visible, .tab:focus-visible, button.row:focus-visible, .day:focus-visible, .rc:focus-visible {
    outline: 2px solid var(--gp-gold); outline-offset: 2px; }
  @media (prefers-reduced-motion: reduce) { *, *::before, *::after { transition: none !important; animation: none !important; } }
`;

const TABS = [
  ["rooms", "mdi:floor-plan"], ["moods", "mdi:palette-outline"], ["buttons", "mdi:gesture-tap-button"], ["routines", "mdi:clock-outline"],
  ["migration", "mdi:swap-horizontal"], ["log", "mdi:chart-timeline-variant"],
];

class GlowPilotPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._tab = "rooms";
    this._data = null;
    this._sheet = null; // area id of the open room sheet
    this._dialog = null; // { title, body, list, ok, okClass, run }
    this._rename = null; // { area, key }
    this._confirmDel = null; // { area, key }
    this._logRoom = null;
    this._error = "";
    this._sig = "";
    this.shadowRoot.addEventListener("click", (ev) => this._click(ev));
    this.shadowRoot.addEventListener("change", (ev) => this._change(ev));
    this.shadowRoot.addEventListener("input", (ev) => this._input(ev));
    // A slider being dragged: no redraw until it is let go.
    this.shadowRoot.addEventListener("pointerdown", (ev) => {
      if (ev.composedPath()[0]?.dataset?.vrange) this._dragging = true;
    });
    const letGo = () => {
      if (!this._dragging) return;
      this._dragging = false;
    };
    window.addEventListener("pointerup", letGo);
    window.addEventListener("pointercancel", letGo);
    this.shadowRoot.addEventListener("submit", (ev) => {
      ev.preventDefault();
      this._submit(ev.target);
    });
    this.shadowRoot.addEventListener("keydown", (ev) => {
      if (ev.key === "Escape") this._closeOverlay();
    });
  }

  connectedCallback() {
    try {
      const saved = localStorage.getItem("glow-pilot-panel-tab");
      if (saved && TABS.some(([k]) => k === saved)) this._tab = saved;
    } catch (err) { /* private mode */ }
    this._timer = setInterval(() => this._hass && !document.hidden && this._load(), 20000);
    if (this._hass) this._subscribeButtons();
  }

  disconnectedCallback() {
    clearInterval(this._timer);
    if (this._unsubBtn) {
      const u = this._unsubBtn;
      this._unsubBtn = null;
      Promise.resolve(u).then((f) => f && f()).catch(() => {});
    }
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    if (first) {
      this._render();
      this._load();
      this._subscribeButtons();
      return;
    }
    const menu = this.shadowRoot.querySelector("ha-menu-button");
    if (menu) menu.hass = hass;
    const sig = this._liveSig();
    if (sig !== this._sig) this._render();
  }

  get hass() {
    return this._hass;
  }

  set narrow(v) {
    this._narrow = v;
    const menu = this.shadowRoot.querySelector("ha-menu-button");
    if (menu) menu.narrow = v;
  }

  set panel(v) {
    this._panel = v;
  }

  set route(v) {
    this._route = v;
  }

  get t() {
    const lang = this._data?.language || this._hass?.locale?.language || this._hass?.language || "en";
    return String(lang).startsWith("da") ? TEXT.da : TEXT.en;
  }

  /** What on screen depends on live states: lights, Glow Pilot's switches and the owner's automations. */
  _liveSig() {
    if (!this._data || !this._hass) return "";
    const st = this._hass.states;
    const ids = [];
    for (const r of this._data.rooms) {
      for (const l of r.lights) ids.push(l.entity_id);
      ids.push(r.control_entity, r.mood_entity, r.buttons.entity, r.signals.entity);
    }
    for (const m of this._data.migration) ids.push(m.entity_id);
    ids.push(this._data.house.away.entity, this._data.house.smoke.entity);
    return ids.filter(Boolean).map((id) => {
      const s = st[id];
      return s ? `${s.state}|${s.attributes.brightness ?? ""}|${s.attributes.color_temp_kelvin ?? ""}|${s.attributes.hs_color ?? ""}` : "-";
    }).join(",");
  }

  async _load() {
    try {
      const res = await this._hass.callWS({ type: "glow_pilot/panel" });
      this._data = res && res.loaded !== false ? res : { loaded: false };
      if (this._pend) this._applyPending(this._room(this._pend.area));
    } catch (err) {
      this._data = this._data || { loaded: false };
      this._toast(err?.message || String(err));
    }
    this._render();
  }

  _toast(msg) {
    this._error = msg;
    clearTimeout(this._errTimer);
    this._errTimer = setTimeout(() => {
      this._error = "";
      this._render();
    }, 6000);
    this._render();
  }

  async _service(domain, service, data) {
    try {
      await this._hass.callService(domain, service, data);
    } catch (err) {
      this._toast(err?.message || String(err));
    }
    await this._load();
  }

  // ---------- live helpers ----------

  _state(id) {
    return id ? this._hass.states[id] : undefined;
  }

  _isOn(id, fallback) {
    const s = this._state(id);
    return s ? s.state === "on" : !!fallback;
  }

  _live(room) {
    const states = room.lights.map((l) => this._state(l.entity_id)).filter(Boolean);
    const on = states.filter((s) => s.state === "on");
    const mode = room.control_entity ? (this._isOn(room.control_entity) ? "control" : "shadow") : room.mode;
    const ms = this._state(room.mood_entity);
    const moodKey = ms ? (ms.state !== "none" ? ms.state : null) : room.mood;
    const mood = room.moods.find((m) => m.key === moodKey);
    return { on: on.length, total: room.lights.length, glow: glowOf(on), mode, mood: mood ? mood.name : moodKey };
  }

  _room(id) {
    return this._data?.rooms?.find((r) => r.area_id === id);
  }

  _name(id) {
    return this._state(id)?.attributes?.friendly_name || id;
  }

  // ---------- render ----------

  _render(mine = false) {
    if (!this._hass) return;
    const t = this.t;
    const keepScroll = this.shadowRoot.querySelector(".scroller")?.scrollTop || 0;
    const keepSheet = this.shadowRoot.querySelector(".sheet")?.scrollTop || 0;
    const active = this.shadowRoot.activeElement;
    const typing = active && this.shadowRoot.contains(active) && (active.tagName === "SELECT"
      || (active.tagName === "INPUT" && active.type !== "range" && active.type !== "checkbox"));
    // Don't redraw under a finger that is typing, picking or dragging a slider, nor over edits that aren't saved yet
    // (unless the redraw is for that very edit).
    if (this._data && (typing || this._dragging || (this._pend && !mine))) {
      clearTimeout(this._deferred);
      this._deferred = setTimeout(() => this._render(), 800);
      return;
    }
    this._sig = this._liveSig();
    if (this._shown) {
      const open = new Set([this._sheet ? "sheet:" + this._sheet : null, this._dialog ? "dialog:" + this._dialog.title : null]);
      for (const k of [...this._shown]) if (!open.has(k)) this._shown.delete(k);
    }
    const d = this._data;
    let body;
    let sub = "";
    if (!d) body = `<div class="msg">${esc(t.loading)}</div>`;
    else if (!d.loaded) body = `<div class="msg">${esc(t.notLoaded)}</div>`;
    else {
      const lives = d.rooms.map((r) => this._live(r));
      sub = t.inControl(lives.filter((l) => l.mode === "control").length, d.rooms.length);
      body = this[`_${this._tab}`]();
    }
    const counts = d?.loaded ? {
      rooms: d.rooms.length, moods: d.rooms.reduce((a, r) => a + r.own_moods.length, 0) || "",
      migration: d.migration.filter((m) => !m.covered && m.state === "on").length || "", routines: "", log: "", buttons: "",
    } : {};
    const menu = customElements.get("ha-menu-button") ? "<ha-menu-button></ha-menu-button>" : "";
    this.shadowRoot.innerHTML = `<style>${STYLE}</style>
      <div class="scroller">
        <div class="toolbar">${menu}<div class="brand"><span class="logo"><ha-icon icon="mdi:lightbulb-auto"></ha-icon></span><span class="tt">${esc(t.title)}</span></div>
          <span class="st">${esc(sub)}</span></div>
        ${d?.loaded ? `<nav class="tabs" role="tablist"><div class="tabs-in">${TABS.map(([k, icon]) => `<button class="tab ${this._tab === k ? "on" : ""}" role="tab" aria-selected="${this._tab === k}" data-tab="${k}"><ha-icon icon="${icon}"></ha-icon><span class="tl">${esc(t.tabs[k])}</span>${counts[k] ? `<span class="n">${counts[k]}</span>` : ""}</button>`).join("")}</div></nav>` : ""}
        <div class="content">${body}</div>
        ${d?.loaded && this._tab === "rooms" ? `<clahen86-kofi name="Glow Pilot" lang="${esc(String(d.language || this._hass?.language || "en").slice(0, 2))}"></clahen86-kofi>` : ""}
      </div>
      ${this._sheet && d?.loaded ? this._sheetHtml() : ""}
      ${this._dialog ? this._dialogHtml() : ""}
      ${this._error ? `<div class="toast" role="alert">${esc(this._error)}</div>` : ""}
      ${this._savedAt && Date.now() - this._savedAt < 1600 && !this._error ? `<div class="saved" role="status"><ha-icon icon="mdi:check"></ha-icon>${esc(t.saved)}</div>` : ""}`;
    const m = this.shadowRoot.querySelector("ha-menu-button");
    if (m) {
      m.hass = this._hass;
      m.narrow = this._narrow;
    }
    const sc = this.shadowRoot.querySelector(".scroller");
    if (sc) sc.scrollTop = keepScroll;
    const sh = this.shadowRoot.querySelector(".sheet");
    if (sh) sh.scrollTop = keepSheet;
  }

  _modePill(mode) {
    const t = this.t;
    return `<span class="pill ${mode}">${mode === "control" ? `<ha-icon icon="mdi:lightbulb-auto"></ha-icon>${esc(t.control)}` : `<ha-icon icon="mdi:eye-outline"></ha-icon>${esc(t.shadow)}`}</span>`;
  }

  // ----- 1. rooms -----

  _rooms() {
    const t = this.t;
    const d = this._data;
    const hn = d.house.night;
    const night = `<div class="glass">
      <div class="h"><ha-icon icon="mdi:weather-night"></ha-icon>${esc(t.houseNight)}</div>
      <div class="hint">${esc(t.houseNightHint)}</div>
      <div class="ctrl"><span class="tp"><span class="lbl">${esc(t.from)}</span><input type="time" data-house-night="start" value="${esc(hn.start)}" aria-label="${esc(t.houseNight)} ${esc(t.from)}"></span>
        <span class="tp"><span class="lbl">${esc(t.to)}</span><input type="time" data-house-night="end" value="${esc(hn.end)}" aria-label="${esc(t.houseNight)} ${esc(t.to)}"></span>
        ${hn.set ? `<button class="btn sm" data-act="house-night-reset">${esc(t.reset)}</button>` : ""}</div>
      <div class="ctrl"><span class="lbl wk">${esc(t.weekend)}</span>
        <span class="tp"><span class="lbl">${esc(t.from)}</span><input type="time" data-house-night-we="start" value="${esc(hn.weekend?.start || "")}" aria-label="${esc(t.weekend)} ${esc(t.from)}"></span>
        <span class="tp"><span class="lbl">${esc(t.to)}</span><input type="time" data-house-night-we="end" value="${esc(hn.weekend?.end || "")}" aria-label="${esc(t.weekend)} ${esc(t.to)}"></span></div>
      <div class="hint">${esc(t.weekendHint)}</div>
      <div class="hint" style="margin-top:12px">${esc(t.nightColour)}</div>
      <div class="ctrl" role="radiogroup" aria-label="${esc(t.nightColour)}">${[["amber", "#ffb020"], ["red", "#ff3b30"], ["warm", "#ffd9a0"]].map(([k, c]) =>
        `<button class="btn sm ${d.house.night_colour === k ? "on" : ""}" role="radio" aria-checked="${d.house.night_colour === k}" data-act="night-colour" data-colour="${k}" style="${d.house.night_colour === k ? `border-color:${c};box-shadow:0 0 12px -2px ${c}` : ""}"><span style="display:inline-block;width:12px;height:12px;border-radius:50%;background:${c};margin-right:6px;vertical-align:-1px;box-shadow:0 0 8px ${c}"></span>${esc(t.nightColours[k])}</button>`).join("")}</div>
    </div>`;
    const rows = d.rooms.map((r) => {
      const l = this._live(r);
      const icon = ROOM_ICON[r.room_type] || ROOM_ICON.other;
      const state = l.on ? (l.on === l.total ? t.nOn(l.on, l.total) : t.nOn(l.on, l.total)) : t.off;
      const sub = [l.mood && l.on ? l.mood : null, state].filter(Boolean).join(" · ");
      return `<button class="row ${l.on ? "lit" : ""}" style="${glowVars(l.glow)}" data-open="${esc(r.area_id)}">
        <span class="ri"><ha-icon icon="${icon}"></ha-icon></span>
        <span class="rt"><span class="rn">${esc(r.name)}</span><span class="rs">${esc(sub)}</span></span>
        ${this._modePill(l.mode)}<ha-icon class="chev" icon="mdi:chevron-right"></ha-icon></button>`;
    });
    const half = Math.ceil(rows.length / 2);
    const lit = d.rooms.filter((r) => this._live(r).on).length;
    const unas = d.unassigned.length ? `<div class="glass">
      <div class="h"><ha-icon icon="mdi:lightbulb-question-outline"></ha-icon>${esc(t.unassigned)}<span class="r pill dim">${d.unassigned.length}</span></div>
      <div class="hint">${esc(t.unassignedHint)}</div>
      <div class="list">${d.unassigned.map((u) => `<div class="unas"><span class="dot ${this._isOn(u.entity_id) ? "on" : ""}"></span>${esc(u.name)}<code>${esc(u.entity_id)}</code></div>`).join("")}</div>
      <div style="margin-top:10px"><a class="btn sm" href="/config/areas" target="_top"><ha-icon icon="mdi:sofa-outline"></ha-icon>${esc(t.openAreas)}</a></div>
    </div>` : "";
    const plugs = (d.plugs || []).length ? `<div class="glass">
      <div class="h"><ha-icon icon="mdi:power-socket-eu"></ha-icon>${esc(t.plugs)}<span class="r pill dim">${d.plugs.length}</span></div>
      <div class="hint">${esc(t.plugsHint)}</div>
      ${d.plugs.map((p) => `<div class="set"><span class="si"><ha-icon icon="mdi:led-strip-variant"></ha-icon></span><span class="sl"><div class="sn">${esc(p.name)}</div><div class="sh">${esc(p.area)}</div></span>
        <button class="btn sm" data-act="plug-no" data-entity="${esc(p.entity_id)}">${esc(t.plugNo)}</button>
        <button class="btn sm on" data-act="plug-take" data-entity="${esc(p.entity_id)}">${esc(t.plugTake)}</button></div>`).join("")}
    </div>` : "";
    return `${plugs}${night}
      <div class="sec">${esc(t.roomsOn(lit, d.rooms.length))}</div>
      <div class="cols"><div class="list">${rows.slice(0, half).join("")}</div><div class="list">${rows.slice(half).join("")}</div></div>
      ${unas}`;
  }

  _sheetHtml() {
    const t = this.t;
    const r = this._room(this._sheet);
    if (!r) return "";
    const l = this._live(r);
    const icon = ROOM_ICON[r.room_type] || ROOM_ICON.other;
    const ctl = l.mode === "control";
    const sw = (on, attrs, disabled) => `<button class="switch ${on ? "on" : ""}" role="switch" aria-checked="${on}" ${attrs} ${disabled ? "disabled" : ""}></button>`;
    const detected = t.types[r.room_type] || r.room_type;
    const typeSel = `<select data-room-type="${esc(r.area_id)}" aria-label="${esc(t.roomType)}">
      <option value="auto" ${r.room_type_set ? "" : "selected"}>${esc(r.room_type_set ? t.auto("") : t.auto(`${detected}, ${t.typeSrc[r.room_type_source] || r.room_type_source}`))}</option>
      ${ROOM_TYPES.map((k) => `<option value="${k}" ${r.room_type_set && r.room_type === k ? "selected" : ""}>${esc(t.types[k])}</option>`).join("")}</select>`;
    const colour = r.lights.filter((x) => x.caps.includes("color"));
    const lampName = r.signals.lamp ? (r.lights.find((x) => x.entity_id === r.signals.lamp)?.name || r.signals.lamp) : "";
    const lampSel = colour.length ? `<select data-lamp="${esc(r.area_id)}" aria-label="${esc(t.lamp)}">
      <option value="" ${r.signals.lamp_set ? "" : "selected"}>${esc(t.lampAuto(r.signals.lamp_set ? "" : lampName))}</option>
      ${colour.map((x) => `<option value="${esc(x.entity_id)}" ${r.signals.lamp_set && r.signals.lamp === x.entity_id ? "selected" : ""}>${esc(x.name)}</option>`).join("")}</select>`
      : `<span class="lbl">${esc(t.noColour)}</span>`;
    const lights = r.lights.map((x) => {
      const s = this._state(x.entity_id);
      const on = s?.state === "on";
      const rgb = on ? (lightRgb(s.attributes || {}) || AMBER) : null;
      return `<div class="light"><span class="dot ${on ? "on" : ""}" ${rgb ? `style="--c:${vivid(rgb).join(",")}"` : ""}></span>
        <span class="ln">${esc(x.name)}</span><span class="tags">
        ${x.auto_on ? `<span class="tag hl">${esc(t.autoOnTag)}</span>` : ""}${x.signal_lamp ? `<span class="tag hl">${esc(t.lampTag)}</span>` : ""}
        ${x.caps.filter((c) => c !== "onoff" || x.caps.length === 1).map((c) => `<span class="tag">${esc(t.caps[c] || c)}</span>`).join("")}</span></div>`;
    }).join("");
    return `<div class="veil${this._opening("sheet:" + this._sheet)}" data-veil="1"><div class="sheet" role="dialog" aria-modal="true" aria-label="${esc(r.name)}" style="${glowVars(l.glow)}">
      <div class="grab"></div>
      <div class="sh-head"><span class="ri" style="color:#f3d8b6"><ha-icon icon="${icon}"></ha-icon></span>
        <span class="rt"><span class="rn">${esc(r.name)}</span><span class="rs">${esc(l.on ? t.nOn(l.on, l.total) : t.off)}${l.mood && l.on ? ` · ${esc(l.mood)}` : ""}</span></span>
        <button class="x" data-act="close" aria-label="${esc(t.close)}"><ha-icon icon="mdi:close"></ha-icon></button></div>
      ${this._roomSections(r, { sw, ctl, typeSel, lampSel, lights })}
    </div></div>`;
  }

  // ----- the room page: fixed sections, each a plain sentence of what it does now and an "Ændr" right there -----

  _src(sources) {
    const t = this.t.rp;
    if (sources.includes("own")) return `<span class="src own">${esc(t.own)}</span>`;
    if (sources.includes("learned")) return `<span class="src">${esc(t.learned)}</span>`;
    return "";
  }

  _section(r, key, icon, title, sentence, src, body, opts = {}) {
    const t = this.t.rp;
    const open = opts.always || (this._secOpen && this._secOpen.has(`${r.area_id}:${key}`));
    return `<div class="card2 rsec" data-sec="${key}"><div class="rsh"><span class="si"><ha-icon icon="${icon}"></ha-icon></span>
        <span class="rst"><span class="rtt">${esc(title)}</span>${src || ""}</span>
        ${body && !opts.always ? `<button class="btn sm ${open ? "on" : ""}" data-secopen="${esc(r.area_id)}:${key}" aria-expanded="${open}">${esc(open ? t.done : t.change)}</button>` : ""}</div>
      <div class="rss">${sentence}</div>
      ${open && body ? `<div class="rsb">${body}</div>` : ""}</div>`;
  }

  _names(r, ids) {
    return ids.map((e) => r.lights.find((x) => x.entity_id === e)?.name || this._name(e) || e);
  }

  _roomSections(r, x) {
    const t = this.t, rp = t.rp;
    const V = r.values || {};
    const S = this._settingsCard(r) || {};
    const cp = r.copy || {};
    const smart = V.smart?.value || cp.smart || [];
    const tk = this._takeoverParts(r);
    const fmtMin = (m) => t.minutes(this.t === TEXT.da ? String(m).replace(".", ",") : String(m));
    const val = (k) => V[k]?.value;
    const srcOf = (...keys) => keys.map((k) => V[k]?.source).filter(Boolean);
    const out = [];
    // 1 Status
    const statusSentence = x.ctl ? rp.ctl : rp.shadow;
    out.push(this._section(r, "status", "mdi:lightbulb-auto", rp.s.status, esc(statusSentence), "",
      `<div class="set"><span class="si"><ha-icon icon="mdi:lightbulb-auto"></ha-icon></span><span class="sl"><div class="sn">${esc(t.controlRow)}</div><div class="sh">${esc(t.controlHint)}</div></span>
        ${x.sw(x.ctl, `data-toggle="${esc(r.control_entity || "")}"`, !r.control_entity)}</div>
       <div class="set col"><span class="si"><ha-icon icon="mdi:home-variant-outline"></ha-icon></span><span class="sl"><div class="sn">${esc(t.roomType)}</div></span>
        <div class="ctrl">${x.typeSel}</div></div>${tk.status}`, { always: true }));
    // 2 Lamper
    const auto = val("auto_on_lights") || [];
    const lt = val("light_timeouts") || {};
    const lampBits = [rp.nLamps(r.lights.length)];
    lampBits.push(auto.length && (val("motion_mode") || "on_off") === "on_off" ? rp.autoOn(this._names(r, auto).join(", ")) : rp.noAuto);
    for (const [e, m] of Object.entries(lt)) lampBits.push(rp.lampOff(this._names(r, [e])[0], fmtMin(m)));
    out.push(this._section(r, "lamps", "mdi:lightbulb-group-outline", rp.s.lamps, esc(lampBits.join(" · ")),
      this._src(srcOf("auto_on_lights", "light_timeouts")), `${S.autoOn || ""}${S.lampTimes || ""}<div class="sec">${esc(t.lights)}</div>${x.lights}`));
    // 3 Bevægelse
    const mv = [];
    const so = Object.entries(cp.sensor_off || {});
    const mode = val("motion_mode") || "on_off";
    if (mode === "off_only") mv.push(rp.modeOff);
    if (mode === "nothing") mv.push(rp.modeNothing);
    else mv.push(so.length ? rp.offAny(so.map(([e, m]) => rp.offOn(fmtMin(m), this._name(e) || e)).join(rp.or))
      : val("timeout_min") ? rp.offAfter(fmtMin(val("timeout_min"))) : rp.offNow);
    const nw = (val("no_on") || [])[0];
    if (mode === "on_off" && nw) mv.push(rp.noOn(hhmm(nw[0]), hhmm(nw[1])));
    if (mode !== "nothing" && (r.tv || []).length && val("tv_hold")) mv.push(rp.tvHold, rp.tvOff(fmtMin(val("tv_off_min"))));
    if ((r.learned.lux_sensors || []).length && val("lux_below") != null) mv.push(rp.luxBelow(Math.round(val("lux_below"))));
    if (cp.sun_below != null) mv.push(rp.sunBelow(cp.sun_below));
    if (val("warn")) mv.push(rp.warn(r.learned.warn_dim?.brightness_pct ?? 5, cp.warn_s ?? 10));
    if (r.learned.humidity_hold) mv.push(rp.humid(Object.values(r.learned.humidity_hold).join("/")));
    if (cp.manual_hold) mv.push(rp.hold(fmtMin(cp.manual_hold)));
    const sensors = (r.learned.motion_sensors || []).map((e) => this._name(e) || e);
    out.push(this._section(r, "motion", "mdi:motion-sensor", rp.s.motion, esc(mv.join(" · ")),
      this._src([...srcOf("motion_mode", "timeout_min", "no_on", "lux_below", "warn", "humidity_hold_above"), ...(cp.sensor_off && so.length || cp.sun_below != null || cp.manual_hold_learned ? ["learned"] : [])]),
      `<div class="hint">${esc(rp.sensors(sensors.join(", ") || "–"))}</div>${S.mode || ""}${S.timeout || ""}${S.noOn || ""}${S.tv || ""}${S.lux || ""}${S.warn || ""}${S.hum || ""}`));
    // 4 Lysstyrke og farve
    let lv;
    if (!smart.includes("follow_day") && cp.copied) {
      const per = Object.entries(cp.light_pct || {});
      const bits = per.length ? per.map(([e, p]) => `${this._names(r, [e])[0]} ${cp.template?.includes(e) ? rp.tpl : p + " %"}`) : [];
      if (val("day_pct") != null && V.day_pct?.source === "own") bits.unshift(rp.dayOwn(val("day_pct")));
      const night = Object.values(cp.light_night_pct || {})[0] ?? cp.night_pct;
      if (night != null) bits.push(rp.nightAt(night));
      const k = Object.values(cp.light_k || {})[0];
      if (k) bits.push(`${k} K`);
      if (Object.keys(cp.light_colour || {}).length) bits.push(rp.ownColour);
      lv = rp.asAuto(bits.join(", ") || "–");
    } else {
      lv = rp.followDay(val("max_pct") ?? 100, val("min_pct") ?? "–", val("night_pct") ?? 10);
    }
    if (smart.includes("daylight")) lv += ` · ${rp.daylightOn}`;
    if (smart.includes("night_light")) lv += ` · ${rp.nightLightOn}`;
    const smartRows = ["follow_day", "daylight", "night_light"].map((k) => `<div class="set"><span class="sl"><div class="sn">${esc(t.tk.s[k][0])}</div><div class="sh">${esc(t.tk.s[k][1])}</div></span>
      <button class="switch ${smart.includes(k) ? "on" : ""}" role="switch" aria-checked="${smart.includes(k)}" data-smart="${k}" data-area="${esc(r.area_id)}" aria-label="${esc(t.tk.s[k][0])}"></button></div>`).join("");
    out.push(this._section(r, "levels", "mdi:brightness-6", rp.s.levels, esc(lv),
      this._src([...srcOf("max_pct", "day_pct", "night_pct", "min_pct", "smart"), ...(cp.copied ? ["learned"] : [])]),
      `${smartRows}${S.levels || ""}${S.foot || ""}`));
    // 5 Tider
    const ti = [rp.nightWin(r.night.start, r.night.end)];
    for (const [a, b, kind] of cp.no_on || []) ti.push(rp.notOn(a, b, kind ? rp.kind[kind] || kind : ""));
    if (r.tv.length) ti.push(rp.tvOn);
    if (r.bedtime?.enabled) ti.push(rp.bed(r.bedtime.start, r.bedtime.off));
    if (r.evening?.enabled) ti.push(rp.eve(r.evening.start, t.eveColours[r.evening.colour] || r.evening.colour));
    if (r.wakeup) ti.push(rp.wake(r.wakeup.time));
    const rt = this._routineParts(r);
    const nightCtl = `<div class="set col"><span class="si"><ha-icon icon="mdi:weather-night"></ha-icon></span><span class="sl"><div class="sn">${esc(t.night)}</div>
          <div class="sh">${esc(t.nightHint(t.nightSrc[r.night.source] || r.night.source))}</div></span>
          <div class="ctrl"><span class="tp"><span class="lbl">${esc(t.from)}</span><input type="time" data-night="start" data-area="${esc(r.area_id)}" value="${esc(r.night.start)}" aria-label="${esc(t.night)} ${esc(t.from)}"></span>
            <span class="tp"><span class="lbl">${esc(t.to)}</span><input type="time" data-night="end" data-area="${esc(r.area_id)}" value="${esc(r.night.end)}" aria-label="${esc(t.night)} ${esc(t.to)}"></span>
            ${r.night.set ? `<button class="btn sm" data-act="night-reset" data-area="${esc(r.area_id)}">${esc(t.useHouse)}</button>` : ""}</div>
          <div class="ctrl"><span class="lbl wk">${esc(t.weekend)}</span>
            <span class="tp"><span class="lbl">${esc(t.from)}</span><input type="time" data-night-we="start" data-area="${esc(r.area_id)}" value="${esc(r.night.weekend?.start || "")}" aria-label="${esc(t.weekend)} ${esc(t.from)}"></span>
            <span class="tp"><span class="lbl">${esc(t.to)}</span><input type="time" data-night-we="end" data-area="${esc(r.area_id)}" value="${esc(r.night.weekend?.end || "")}" aria-label="${esc(t.weekend)} ${esc(t.to)}"></span></div>
          <div class="sh">${esc(t.weekendHint)}</div></div>`;
    out.push(this._section(r, "times", "mdi:clock-outline", rp.s.times, esc(ti.join(" · ")),
      this._src([r.night.source === "learned" || (cp.no_on || []).length || r.bedtime?.from || r.evening?.from ? "learned" : "",
                 r.night.set || r.evening_set || r.bedtime?.moved || r.wakeup ? "own" : ""]),
      `${nightCtl}${rt.bed}${rt.eve}${rt.tv}${rt.wake}`));
    // 6 Knapper
    const btns = (this._data.buttons?.remotes || []).flatMap((rm) => rm.buttons.filter((b) => b.map_area === r.area_id));
    if (btns.length || r.buttons.available) {
      const role = (v) => (v && v.startsWith("mood:") ? t.bA.mood : t.bA[v] || v);
      // per remote, buttons that do the same are told once ("3 knapper: tryk tænd/sluk, …")
      const byRemote = new Map();
      for (const b of btns) {
        const what = b.kinds.map((k) => `${t.bKinds[k].toLowerCase()} ${String(role(b.chosen[k] || b.auto[k]) || "–").toLowerCase()}`).join(", ");
        const m = byRemote.get(b.remote) || new Map();
        m.set(what, (m.get(what) || 0) + 1);
        byRemote.set(b.remote, m);
      }
      const lines = [...byRemote].flatMap(([rm, m]) => [...m].map(([what, n]) => `${rm}${n > 1 ? ` (${rp.nButtons(n)})` : ""}: ${what}`));
      out.push(this._section(r, "buttons", "mdi:gesture-tap-button", rp.s.buttons,
        lines.map((l) => `<div>${esc(l)}</div>`).join("") || esc(rp.noButtons),
        this._src(btns.some((b) => Object.keys(b.chosen).length) ? ["own"] : btns.length ? ["learned"] : []),
        `${r.buttons.available ? `<div class="set"><span class="si"><ha-icon icon="mdi:gesture-tap-button"></ha-icon></span><span class="sl"><div class="sn">${esc(t.buttonsRow)}</div><div class="sh">${esc(t.buttonsHint)}</div></span>
          ${x.sw(this._isOn(r.buttons.entity, r.buttons.on) || x.ctl, `data-toggle="${esc(r.buttons.entity || "")}"`, !r.buttons.entity || x.ctl)}</div>` : ""}
         ${btns.map((b, i) => `${i === 0 || btns[i - 1].remote !== b.remote ? `<div class="hint" style="margin:8px 0 0">${esc(b.remote)}</div>` : ""}${this._buttonRow(b)}`).join("")}`));
    }
    // 7 Signaler
    const si = r.signal_info || {};
    if (r.signals.available || si.steady || si.entry) {
      const bits = [];
      if (si.steady) {
        const ms = Object.entries(si.steady.machines || {});
        if (ms.length) bits.push(rp.steadyMachines(this._names(r, [si.steady.lamp])[0]));
        const pr = si.steady.price;
        if (pr) bits.push(rp.steadyPrice(Object.entries(pr.levels).map(([st, v]) => `${st} ${v.pct} %`).join(" / ")));
        if ((si.steady.people || []).length) bits.push(rp.peopleHome);
      } else if (r.signals.available) {
        const lampName = r.signals.lamp ? this._names(r, [r.signals.lamp])[0] : "–";
        const nm = si.appliances.length + si.power_machines.length;
        if (nm) bits.push(rp.pulse(lampName, nm));
        if (si.price) bits.push(rp.priceTint);
      }
      if (si.entry) bits.push(rp.entry(si.entry.seconds));
      out.push(this._section(r, "signals", "mdi:lightbulb-alert", rp.s.signals, esc(bits.join(" · ")),
        this._src(si.steady || si.entry ? ["learned"] : r.signals.lamp_set ? ["own"] : []),
        `${r.signals.available || si.steady ? `<div class="set"><span class="si"><ha-icon icon="mdi:lightbulb-alert"></ha-icon></span><span class="sl"><div class="sn">${esc(t.signalsRow)}</div><div class="sh">${esc(t.signalsHint)}</div></span>
          ${x.sw(this._isOn(r.signals.entity, r.signals.on), `data-toggle="${esc(r.signals.entity || "")}"`, !r.signals.entity)}</div>` : ""}
         ${r.signals.available ? `<div class="set col"><span class="si"><ha-icon icon="mdi:palette-outline"></ha-icon></span><span class="sl"><div class="sn">${esc(t.lamp)}</div></span>
          <div class="ctrl">${x.lampSel}</div></div>` : ""}
         <div class="hint">${esc(rp.sources(si.price ? (this._name(si.price) || si.price) : "–", [...si.appliances, ...si.power_machines, ...Object.values(si.steady?.machines || {}).map((m) => m.power).filter(Boolean)].map((e) => this._name(e) || e).join(", ") || "–"))}</div>`));
    }
    // 8 Stemninger
    const shown = (r.mood_list || []).filter((m) => m.shown).map((m) => t.moodNames[m.key] || m.key);
    out.push(this._section(r, "moods", "mdi:palette-outline", rp.s.moods, esc(rp.moods(shown.join(", ") || "–")),
      this._src((r.mood_list || []).some((m) => m.set) ? ["own"] : []), this._moodsCard(r)));
    // 9 Forslag
    if (tk.sug) {
      const n = (r.takeover?.suggestions || []).filter((s2) => s2.kind !== "undo").length;
      out.push(this._section(r, "suggest", "mdi:lightbulb-on-outline", rp.s.suggest, esc(rp.nSug(n)), "", tk.sug, { always: true }));
    }
    return out.join("");
  }

  // ----- taking over: ready?, paused automations, delete after 14 days, what stays theirs, suggestions -----

  _takeoverParts(r) {
    const t = this.t, k = t.tk;
    const tk = r.takeover;
    if (!tk) return { status: "", sug: "" };
    const ctl = this._live(r).mode === "control";
    const rd = tk.readiness;
    const parts = [];
    if (!ctl && (r.switch_over.length || tk.copied)) {
      parts.push(`<div class="set col"><span class="si"><ha-icon icon="${rd.ready ? "mdi:check-decagram" : "mdi:timer-sand"}"></ha-icon></span>
        <span class="sl"><div class="sn">${esc(rd.ready ? k.ready : k.notReady)}${rd.pct != null ? ` <span class="pill ${rd.ready ? "ok" : "dim"}">${rd.pct} %</span>` : ""}</div>
        <div class="sh">${esc(rd.n ? (rd.ready ? k.readyHint(rd.pct, rd.n) : k.notReadyHint(rd.n)) : k.notReadyHint(0))}</div></span>
        <div class="ctrl"><button class="btn ${rd.ready ? "pri" : ""}" data-switch-over="${esc(r.area_id)}"><ha-icon icon="mdi:swap-horizontal"></ha-icon>${esc(k.takeOver)}</button></div></div>`);
    }
    if (ctl && tk.paused.length) {
      parts.push(`<div class="set col"><span class="si"><ha-icon icon="mdi:pause-circle-outline"></ha-icon></span>
        <span class="sl"><div class="sn">${esc(k.paused)}</div><div class="sh">${esc(k.pausedHint)}</div>
        <div class="sh">${tk.paused.map((p) => esc(p.alias)).join(" · ")}</div></span>
        <div class="ctrl"><button class="btn sm" data-tk="take_back" data-area="${esc(r.area_id)}" data-name="${esc(r.name)}"><ha-icon icon="mdi:undo"></ha-icon>${esc(k.takeBack)}</button></div></div>`);
    }
    if (tk.delete_due && tk.delete.length) {
      const days = tk.since ? Math.floor((Date.now() - new Date(tk.since).getTime()) / 864e5) : 14;
      parts.push(`<div class="set col warnbox"><span class="si"><ha-icon icon="mdi:delete-clock-outline"></ha-icon></span>
        <span class="sl"><div class="sn">${esc(k.deleteQ)}</div><div class="sh">${esc(k.deleteHint(days))}</div>
        ${tk.delete.map((x) => `<div class="sh">• ${esc(x.alias)}${x.ui ? "" : ` – <i>${esc(k.inYaml(x.file))}</i>`}</div>`).join("")}</span>
        <div class="ctrl">${tk.delete.some((x) => x.ui) ? `<button class="btn warn sm" data-tk="delete" data-area="${esc(r.area_id)}"><ha-icon icon="mdi:delete"></ha-icon>${esc(k.del)}</button>` : ""}
          <button class="btn sm" data-tk="snooze" data-area="${esc(r.area_id)}"><ha-icon icon="mdi:clock-outline"></ha-icon>${esc(k.wait)}</button></div></div>`);
    }
    if (tk.deleted.length) {
      parts.push(`<div class="set col"><span class="si"><ha-icon icon="mdi:backup-restore"></ha-icon></span>
        <span class="sl"><div class="sn">${esc(k.deleted)}</div><div class="sh">${esc(k.deletedHint)}</div></span>
        <div class="ctrl">${tk.deleted.map((d) => `<button class="btn sm" data-tk="restore" data-area="${esc(r.area_id)}" data-aid="${esc(d.id)}"><ha-icon icon="mdi:restore"></ha-icon>${esc(k.restore)}: ${esc(d.alias)}</button>`).join("")}</div></div>`);
    }
    if (r.kept && r.kept.length) {
      parts.push(`<div class="set col"><span class="si"><ha-icon icon="mdi:account-cog-outline"></ha-icon></span>
        <span class="sl"><div class="sn">${esc(k.kept)}</div><div class="sh">${esc(k.keptHint)}</div>
        ${r.kept.map((x) => `<div class="sh">• ${esc(x.alias)} – ${esc(x.reason === "partly" ? k.partly + (x.gaps || []).map((g) => {
          const [code, arg] = [g.split(":")[0], g.split(":").slice(1).join(":")];
          return code === "switch" ? k.gap.switch(arg) : code === "service" ? (arg === "template" ? k.gap.template : k.gap.service(arg)) : (k.gap[code] || g);
        }).join("; ") : String(x.reason).startsWith("kinds:")
          ? k.reasonKinds + String(x.reason).slice(6).split(",").filter(Boolean).map((q) => t.kinds[q] || q).join(", ")
          : (t.reasons[x.reason] || t.reasons.other))}</div>`).join("")}</span></div>`);
    }
    const statusParts = parts.slice();
    const sug = tk.suggestions || [];
    if (sug.length) {
      const rows = sug.map((x) => {
        if (x.kind === "undo") {
          return `<div class="sh">${esc(k.undoOf[x.key] || x.key)} <button class="btn sm" data-tk="undo" data-key="${esc(x.key)}" data-area="${esc(r.area_id)}">${esc(k.undo)}</button></div>`;
        }
        const [name, hint] = x.kind === "level" ? [k.level(x.phase, x.value, x.count, x.direction), ""] : (k.s[x.key] || [x.key, ""]);
        return `<div class="sug"><div class="sn">${esc(name)}</div>${hint ? `<div class="sh">${esc(hint)}</div>` : ""}
          <div class="sugb"><button class="btn pri sm" data-tk="apply" data-key="${esc(x.key)}" data-area="${esc(r.area_id)}">${esc(k.on)}</button>
          <button class="btn sm" data-tk="dismiss" data-key="${esc(x.key)}" data-area="${esc(r.area_id)}">${esc(k.no)}</button></div></div>`;
      }).join("");
      parts.push(`<div class="set col"><span class="si"><ha-icon icon="mdi:lightbulb-on-outline"></ha-icon></span>
        <span class="sl"><div class="sn">${esc(k.sug)}</div><div class="sh">${esc(tk.copied && !tk.smart.length ? k.copyHint : k.sugHint)}</div>${rows}</span></div>`);
    }
    return { status: statusParts.join(""), sug: parts.slice(statusParts.length).join("") };
  }

  // ----- which built-in moods the room offers: what fits it by itself, or the owner's choice -----

  _moodsCard(r) {
    const t = this.t;
    if (!r.mood_list) return "";
    const chips = r.mood_list.map((m) => {
      const look = MOOD_LOOK[m.key] || OWN_LOOK;
      return `<button class="mchip ${m.shown ? "on" : ""}" data-act="mood-shown" data-area="${esc(r.area_id)}" data-mood="${esc(m.key)}"
        data-shown="${m.shown ? "0" : "1"}" aria-pressed="${m.shown}"><ha-icon icon="${look.icon}"></ha-icon>${esc(t.moodNames[m.key] || m.key)}</button>`;
    }).join("");
    return `<div class="card2"><div class="set col"><span class="si"><ha-icon icon="mdi:palette-swatch-outline"></ha-icon></span>
      <span class="sl"><div class="sn">${esc(t.moodsRow)}</div><div class="sh">${esc(t.moodsHint)}</div></span>
      <div class="mchips">${chips}</div></div></div>`;
  }

  // ----- room settings: own > learned > default -----

  _fmt(key, v, r) {
    const t = this.t;
    const num = (x) => (this.t === TEXT.da ? String(x).replace(".", ",") : String(x));
    if (key === "timeout_min" || key === "tv_off_min") return t.minutes(num(v));
    if (key === "motion_mode") return t.mm[v] || v;
    if (key === "tv_hold") return v ? t.onV : t.offV;
    if (key === "no_on") return v && v.length ? v.map(([a, b]) => `${hhmm(a)}–${hhmm(b)}`).join(", ") : t.noneV;
    if (key === "lux_below") return `${num(Math.round(v))} lx`;
    if (key === "day_pct" && v == null) return t.followsSun;
    if (key === "warn") return v ? t.onV : t.offV;
    if (key === "humidity_hold_above") return v === false || v == null ? t.offV : `${num(v)} %`;
    if (key === "light_timeouts") {
      const ks = Object.keys(v || {});
      if (!ks.length) return t.asRoom;
      return ks.map((e) => `${r.lights.find((x) => x.entity_id === e)?.name || e} ${t.minutes(num(v[e]))}`).join(", ");
    }
    if (key === "auto_on_lights") {
      if (!v.length) return t.noneV;
      if (v.length === r.lights.length && r.lights.length > 1) return t.allLights;
      return v.map((e) => r.lights.find((x) => x.entity_id === e)?.name || e).join(", ");
    }
    return `${num(v)} %`;
  }

  /** The faint line under a field: what it falls back to, and ↺ when it is your own value. */
  _vsub(r, key, extra) {
    const t = this.t;
    const v = r.values[key];
    const base = v.learned != null ? t.learnedX(this._fmt(key, v.learned, r)) : t.defaultX(this._fmt(key, v.default, r));
    const own = v.source === "own";
    return `<div class="vs">${extra ? `<span>${esc(extra)}</span><span>·</span>` : ""}<span>${esc(base)}</span>
      ${own ? `<button class="rs1" data-vreset="${key}" data-area="${esc(r.area_id)}" title="${esc(t.resetOne)}" aria-label="${esc(t.resetOne)}"><ha-icon icon="mdi:restore"></ha-icon></button>` : ""}</div>`;
  }

  _settingsCard(r) {
    const t = this.t;
    const V = r.values;
    if (!V) return "";
    const a = esc(r.area_id);
    const hasLux = (r.learned.lux_sensors || []).length > 0;
    const hum = r.learned.humidity_sensors || [];
    const pct = (v) => Math.max(0, Math.min(100, v));
    const stepper = (key, cur, lo, hi) => `<span class="stepper">
        <button data-vstep="${key}" data-d="-1" data-area="${a}" aria-label="${esc(t.less)}" ${cur <= lo ? "disabled" : ""}><ha-icon icon="mdi:minus"></ha-icon></button>
        <span class="sv" data-vv="${key}">${esc(this._fmt(key, cur, r))}</span>
        <button data-vstep="${key}" data-d="1" data-area="${a}" aria-label="${esc(t.more)}" ${cur >= hi ? "disabled" : ""}><ha-icon icon="mdi:plus"></ha-icon></button></span>`;
    const stepRow = (key, lo, hi) => `<div class="vf line"><div class="vt"><div class="vn">${esc(t.v[key])}</div>${this._vsub(r, key)}</div>
        ${stepper(key, V[key].value, lo, hi)}</div>`;
    const slider = (key) => {
      const v = V[key].value;
      const auto = v == null;
      const shown = auto ? 100 : v;
      return `<div class="vf"><div class="vh"><span class="vn">${esc(t.v[key])}</span><span class="vv ${auto ? "auto" : ""}" data-vv="${key}">${esc(this._fmt(key, v, r))}</span></div>
        <input type="range" class="rng ${auto ? "auto" : ""}" min="1" max="100" step="1" value="${shown}" style="--p:${pct(shown)}%" data-vrange="${key}" data-area="${a}" aria-label="${esc(t.v[key])}">
        ${this._vsub(r, key)}</div>`;
    };
    const toggle = (key, on, hint, extra = "") => `<div class="vf"><div class="vf line" style="padding:0;border:0"><div class="vt"><div class="vn">${esc(t.v[key])}</div>
        ${hint ? `<div class="vsub">${esc(hint)}</div>` : ""}</div>
        <button class="switch ${on ? "on" : ""}" role="switch" aria-checked="${on}" aria-label="${esc(t.v[key])}" data-vtoggle="${key}" data-area="${a}"></button></div>
        ${extra}${this._vsub(r, key)}</div>`;
    const warnPct = r.learned.warn_dim?.brightness_pct ?? 5;
    const humV = V.humidity_hold_above.value;
    const humOn = humV !== false && humV != null;
    const humName = hum.length === 1 ? (this._name(hum[0]) || hum[0]) : hum.map((x) => this._name(x)).join(", ");
    const humExtra = humOn ? `<div class="vf line" style="padding:8px 0 0;border:0"><div class="vt vsub">${esc(t.humHint(humName))}</div>${stepper("humidity_hold_above", humV, 30, 99)}</div>` : "";
    const auto = V.auto_on_lights.value;
    const checks = `<div class="checks">${r.lights.map((x) => `<label class="chk"><input type="checkbox" data-vlight="${esc(x.entity_id)}" data-area="${a}" ${auto.includes(x.entity_id) ? "checked" : ""}>
        <span class="box"><ha-icon icon="mdi:check-bold"></ha-icon></span><span class="cn">${esc(x.name)}</span></label>`).join("")}</div>`;
    const anyOwn = Object.values(V).some((x) => x.source === "own");
    const lamp = r.learned.lamp_lux != null ? t.lampLuxInfo(Math.round(r.learned.lamp_lux)) : "";
    const lt = V.light_timeouts?.value || {};
    const lampTimes = r.lights.length > 1 && V.light_timeouts ? `<div class="vf"><div class="vn">${esc(t.lampTimes)}</div><div class="vsub">${esc(t.lampTimesHint)}</div>
        ${r.lights.map((x) => {
          const m = lt[x.entity_id];
          const own = m != null;
          return `<div class="vf line" style="padding:6px 0;border:0"><div class="vt"><div class="vsub">${esc(x.name)}</div></div>
            <span class="stepper"><button data-lt="${esc(x.entity_id)}" data-d="-1" data-area="${a}" aria-label="${esc(t.less)}"><ha-icon icon="mdi:minus"></ha-icon></button>
            <span class="sv">${esc(own ? t.minutes(m) : t.asRoom)}</span>
            <button data-lt="${esc(x.entity_id)}" data-d="1" data-area="${a}" aria-label="${esc(t.more)}" ${own && m >= 120 ? "disabled" : ""}><ha-icon icon="mdi:plus"></ha-icon></button></span></div>`;
        }).join("")}${this._vsub(r, "light_timeouts")}</div>` : "";
    // What motion does here: on and off / only off / nothing, the room's off time right under it
    const mode = V.motion_mode?.value || "on_off";
    const modeRow = V.motion_mode ? `<div class="vf"><div class="vn">${esc(t.v.motion_mode)}</div>
        <div class="mchips">${["on_off", "off_only", "nothing"].map((k) => `<button class="mchip ${mode === k ? "on" : ""}" data-vmode="${k}" data-area="${a}" aria-pressed="${mode === k}">${esc(t.mm[k])}</button>`).join("")}</div>
        <div class="vsub">${esc(t.mmHint[mode])}</div>${this._vsub(r, "motion_mode")}</div>` : "";
    // Hours motion switches nothing on (the owner's automation's, or own)
    const noOn = V.no_on?.value || [];
    const w0 = noOn[0];
    const noOnRow = V.no_on ? `<div class="vf"><div class="vf line" style="padding:0;border:0"><div class="vt"><div class="vn">${esc(t.v.no_on)}</div>
        <div class="vsub">${esc(w0 ? t.noOnHint : t.noOnNone)}</div></div>
        <button class="switch ${w0 ? "on" : ""}" role="switch" aria-checked="${!!w0}" aria-label="${esc(t.v.no_on)}" data-noon-toggle="1" data-area="${a}"></button></div>
        ${w0 ? `<div class="ctrl"><span class="tp"><span class="lbl">${esc(t.from)}</span><input type="time" data-noon="start" data-area="${a}" value="${esc(hhmm(w0[0]))}" aria-label="${esc(t.v.no_on)} ${esc(t.from)}"></span>
          <span class="tp"><span class="lbl">${esc(t.to)}</span><input type="time" data-noon="end" data-area="${a}" value="${esc(hhmm(w0[1]))}" aria-label="${esc(t.v.no_on)} ${esc(t.to)}"></span></div>` : ""}
        ${this._vsub(r, "no_on")}</div>` : "";
    // A room with a TV: lights kept on while it is on, and how long after it is off they go off
    const tvRows = (r.tv || []).length && V.tv_hold ? `${toggle("tv_hold", !!V.tv_hold.value, t.tvHoldHint)}
        ${V.tv_hold.value ? `<div class="vf line"><div class="vt"><div class="vn">${esc(t.v.tv_off_min)}</div><div class="vsub">${esc(t.tvOffHint)}</div>${this._vsub(r, "tv_off_min")}</div>
        ${stepper("tv_off_min", V.tv_off_min.value, 0, 120)}</div>` : ""}` : "";
    // The room page puts each piece in its own section (Lamper, Bevægelse, Lysstyrke)
    return {
      mode: modeRow, noOn: mode === "on_off" ? noOnRow : "", tv: mode !== "nothing" ? tvRows : "",
      timeout: mode !== "nothing" ? stepRow("timeout_min", 1, 120) : "", lampTimes: mode !== "nothing" ? lampTimes : "",
      lux: hasLux ? stepRow("lux_below", 5, 1000) + this._lightTest(r) : "",
      levels: `${slider("max_pct")}${slider("day_pct")}${slider("min_pct")}${slider("night_pct")}`,
      warn: toggle("warn", !!V.warn.value, V.warn.value ? t.warnHint(warnPct) : ""),
      hum: hum.length || V.humidity_hold_above.learned != null ? toggle("humidity_hold_above", humOn, "", humExtra) : "",
      autoOn: mode === "on_off" ? `<div class="vf"><div class="vn">${esc(t.v.auto_on_lights)}</div>${checks}${this._vsub(r, "auto_on_lights")}</div>` : "",
      foot: anyOwn || lamp ? `<div class="vfoot"><span class="lbl">${esc(lamp)}</span>${anyOwn ? `<button class="btn sm" data-act="vreset-all" data-area="${a}"><ha-icon icon="mdi:restore"></ha-icon>${esc(t.resetAll)}</button>` : ""}</div>` : "",
    };
  }

  /** The room's light test: what its sensor sees of the lamps, and a button to measure it. */
  _lightTest(r) {
    const t = this.t, lt = r.light_test || {}, a = esc(r.area_id);
    let body = "";
    if (lt.running) {
      body = `<div class="hint">${esc(t.ltRunning(lt.running.step, lt.running.of, lt.running.pct))}</div>`;
      body += `<div class="hint" style="font-weight:600">${esc(t.ltWalk)}</div>`;
      clearTimeout(this._ltTimer);
      this._ltTimer = setTimeout(() => this._load(), 4000);
    } else {
      const m = lt.measured, res = lt.result;
      if (m?.points && Object.keys(m.points).length) {
        const pts = Object.entries(m.points).sort((x, y) => +x[0] - +y[0])
          .map(([p, v]) => `${p} % +${Math.round(v * 10) / 10} lx`).join(" · ");
        const when = (m.time || res?.time || "").replace("T", " ");
        body += `<div class="hint">${esc(t.ltMeasured(when))} ${esc(pts)}</div>`;
        if (lt.seen === false) body += `<div class="hint">${esc(t.ltBlind)}</div>`;
        else body += `<div class="hint">${esc(t.ltSeen)} ${esc(t.ltDaily)}</div>`;
      } else {
        body += `<div class="hint">${esc(t.ltHint)} ${esc(t.ltDaily)}</div>`;
      }
      if (lt.error) body += `<div class="hint" style="color:var(--error-color,#db4437)">${esc(t.ltErr[lt.error] || lt.error)}</div>`;
      body += `<button class="btn sm" data-act="light-test" data-area="${a}"><ha-icon icon="mdi:lightbulb-on-outline"></ha-icon>${esc(m?.points ? t.ltAgain : t.ltRun)}</button>`;
    }
    return `<div class="vf"><div class="vn">${esc(t.ltName)}</div>${body}</div>`;
  }

  /** Remember an edit, show it at once and save it a moment later (several quick edits go in one call). */
  _queueValue(area, key, value, redraw = true) {
    const r = this._room(area);
    if (!r?.values?.[key]) return;
    if (!this._pend || this._pend.area !== area) {
      if (this._pend) this._flush();
      this._pend = { area, vals: {} };
    }
    this._pend.vals[key] = value;
    this._applyPending(r);
    clearTimeout(this._pendTimer);
    this._pendTimer = setTimeout(() => this._flush(), 700);
    if (redraw) this._render(true);
  }

  /** Show edits that are not saved yet (also over a fresh payload from the server). */
  _applyPending(r) {
    if (!this._pend || !r || r.area_id !== this._pend.area || !r.values) return;
    for (const [k, val] of Object.entries(this._pend.vals)) {
      const v = r.values[k];
      if (!v) continue;
      if (val === null) {
        v.value = v.learned != null ? v.learned : v.default;
        v.source = v.learned != null ? "learned" : "default";
      } else {
        v.value = val;
        v.source = "own";
      }
    }
  }

  async _flush() {
    clearTimeout(this._pendTimer);
    const p = this._pend;
    this._pend = null;
    if (!p || !Object.keys(p.vals).length) return;
    try {
      await this._hass.callService("glow_pilot", "set_room_values", { area_id: p.area, ...p.vals });
      this._savedAt = Date.now();
      clearTimeout(this._savedTimer);
      this._savedTimer = setTimeout(() => this._render(true), 1700);
    } catch (err) {
      this._toast(err?.message || String(err));
    }
    await this._load();
  }

  _stepValue(key, cur, dir) {
    if (key === "tv_off_min") {
      const steps = [0, 1, 2, 3, 5, 10, 15, 20, 30, 45, 60, 90, 120];
      const next = dir > 0 ? steps.find((x) => x > cur) : [...steps].reverse().find((x) => x < cur);
      return next ?? cur;
    }
    if (key === "timeout_min") {
      const step = cur < 5 || (cur === 5 && dir < 0) ? 0.5 : cur < 30 || (cur === 30 && dir < 0) ? 1 : 5;
      return Math.max(1, Math.min(120, Math.round((cur + dir * step) / step) * step));
    }
    if (key === "lux_below") {
      const step = cur < 50 || (cur === 50 && dir < 0) ? 5 : cur < 200 || (cur === 200 && dir < 0) ? 10 : 50;
      return Math.max(5, Math.min(1000, Math.round((cur + dir * step) / step) * step));
    }
    return Math.max(30, Math.min(99, Math.round(cur) + dir * 5)); // humidity
  }

  // ----- 2. moods -----

  _swatches(list) {
    return `<span class="sw">${list.map((s) => {
      const c = swatchCss(s);
      return c ? `<i style="--s:${c}"></i>` : `<i class="off"></i>`;
    }).join("")}</span>`;
  }

  _moods() {
    const t = this.t;
    const d = this._data;
    const built = d.builtin_moods.map((m) => {
      const look = MOOD_LOOK[m.key] || { icon: m.icon, t1: m.accent, t2: "#2a1a22", ic: "#fff1e0" };
      const pct = m.pct[0] === m.pct[1] ? `${m.pct[0]} %` : `${m.pct[0]}–${m.pct[1]} %`;
      const k = m.kelvin[0] === m.kelvin[1] ? `${m.kelvin[0]} K` : `${m.kelvin[0]}–${m.kelvin[1]} K`;
      return `<div class="mt" style="--t1:${look.t1};--t2:${look.t2};--ic:${look.ic}">
        <span class="mi"><ha-icon icon="${esc(look.icon)}"></ha-icon></span><span class="mn">${esc(m.name)}</span>
        <span class="md">${esc(pct)} · ${esc(k)}</span>${this._swatches(m.swatches)}</div>`;
    }).join("");
    const rooms = d.rooms.filter((r) => r.own_moods.length).map((r) => {
      const own = r.own_moods.map((m) => {
        const editing = this._rename && this._rename.area === r.area_id && this._rename.key === m.key;
        const deleting = this._confirmDel && this._confirmDel.area === r.area_id && this._confirmDel.key === m.key;
        let acts = `<span class="acts"><button class="btn sm" data-rename="${esc(m.key)}" data-area="${esc(r.area_id)}"><ha-icon icon="mdi:pencil-outline"></ha-icon>${esc(t.rename)}</button>
          <button class="btn sm" data-delmood="${esc(m.key)}" data-area="${esc(r.area_id)}" aria-label="${esc(t.del)} ${esc(m.name)}"><ha-icon icon="mdi:trash-can-outline"></ha-icon></button></span>`;
        if (deleting) {
          acts = `<span class="acts"><span class="lbl" style="align-self:center">${esc(t.delQ(m.name))}</span>
            <button class="btn sm warn" data-act="del-yes">${esc(t.del)}</button><button class="btn sm" data-act="del-no">${esc(t.cancel)}</button></span>`;
        }
        return `<div class="own"><span class="oi"><ha-icon icon="${OWN_LOOK.icon}"></ha-icon></span>
          <span class="on"><b>${esc(m.name)}</b>${this._swatches(m.swatches)}</span>${editing ? "" : acts}
          ${editing ? `<form data-form="rename"><input type="text" name="name" maxlength="40" value="${esc(m.name)}" aria-label="${esc(t.newName)}" autocomplete="off">
            <button class="btn sm pri" type="submit">${esc(t.save)}</button><button class="btn sm" type="button" data-act="rename-cancel">${esc(t.cancel)}</button></form>` : ""}</div>`;
      }).join("");
      const icon = ROOM_ICON[r.room_type] || ROOM_ICON.other;
      return `<div class="glass"><div class="h"><ha-icon icon="${icon}"></ha-icon>${esc(r.name)}<span class="r pill dim">${r.own_moods.length}</span></div>
        ${own}</div>`;
    });
    const none = d.rooms.filter((r) => !r.own_moods.length);
    if (none.length) {
      rooms.push(`<div class="glass"><div class="h"><ha-icon icon="mdi:star-four-points-outline"></ha-icon>${esc(t.noOwnTitle)}</div>
        <div class="hint" style="margin-bottom:8px">${esc(t.noOwn)}</div>
        <div class="roomchips" style="flex-wrap:wrap">${none.map((r) => `<span class="rc"><ha-icon icon="${ROOM_ICON[r.room_type] || ROOM_ICON.other}" style="--mdc-icon-size:16px"></ha-icon>${esc(r.name)}</span>`).join("")}</div></div>`);
    }
    const half = Math.ceil(rooms.length / 2);
    return `<div class="glass"><div class="h"><ha-icon icon="mdi:palette-outline"></ha-icon>${esc(t.builtIn)}</div>
        <div class="hint">${esc(t.builtInHint)}</div><div class="mood-grid">${built}</div></div>
      <div class="sec">${esc(t.ownMoods)}</div>
      <div class="cols"><div class="list">${rooms.slice(0, half).join("")}</div><div class="list">${rooms.slice(half).join("")}</div></div>`;
  }

  // ----- 3. routines -----

  /** One room's routines: good-night fade, evening light, TV evening, wake-up (the Routines tab and the room page). */
  _routineParts(r) {
    const t = this.t;
    const sw = (on, attrs, disabled) => `<button class="switch ${on ? "on" : ""}" role="switch" aria-checked="${on}" ${attrs} ${disabled ? "disabled" : ""}></button>`;
      const w = r.wakeup;
      const days = w ? w.days : ["mon", "tue", "wed", "thu", "fri"];
      const wake = `<div class="set col"><span class="si"><ha-icon icon="mdi:weather-sunset-up"></ha-icon></span>
        <span class="sl"><div class="sn">${esc(t.wakeup)}</div><div class="sh">${esc(t.wakeupHint)} ${esc(w ? w.time : "06:30")}</div></span>
        ${sw(!!w, `data-wake="${esc(r.area_id)}"`)}
        <div class="ctrl"><input type="time" data-wake-time="${esc(r.area_id)}" value="${esc(w ? w.time : "06:30")}" ${w ? "" : "disabled"} aria-label="${esc(t.wakeup)}">
          <span class="daychips">${DAYS.map((k, i) => `<button class="day ${days.includes(k) ? "on" : ""}" data-day="${k}" data-area="${esc(r.area_id)}" ${w ? "" : "disabled"} aria-pressed="${days.includes(k)}">${esc(t.days[i])}</button>`).join("")}</span></div></div>`;
      const b = r.bedtime;
      const bed = b ? `<div class="set col"><span class="si"><ha-icon icon="mdi:weather-night"></ha-icon></span>
        <span class="sl"><div class="sn">${esc(t.bedtime)}</div><div class="sh">${esc(t.bedtimeHint(b))} · ${esc(t.learnedFrom(b.from))}</div></span>
        ${sw(b.enabled, `data-bed="${esc(r.area_id)}"`)}
        <div class="ctrl"><input type="time" data-bed-time="${esc(r.area_id)}" value="${esc(b.start)}" ${b.enabled ? "" : "disabled"} aria-label="${esc(t.bedtime)}">
          <span class="tp"><span class="lbl">${esc(t.weekend)}</span><input type="time" data-bed-we="${esc(r.area_id)}" value="${esc(b.weekend || "")}" ${b.enabled ? "" : "disabled"} aria-label="${esc(t.bedtime)} ${esc(t.weekend)}"></span>
          ${b.moved ? `<button class="btn sm" data-act="bed-reset" data-area="${esc(r.area_id)}">${esc(t.backToLearned(b.learned_start))}</button>` : ""}</div></div>` : "";
      const e = r.evening || { enabled: false, start: "19:00", weekend: null, off: null, weekend_off: null, colour: "amber", pct: 10 };
      const ea = esc(r.area_id);
      const dis = e.enabled ? "" : "disabled";
      const eveTime = (f, v, lbl) => `<span class="tp"><span class="lbl">${esc(lbl)}</span><input type="time" data-eve-f="${f}" data-area="${ea}" value="${esc(v || "")}" ${dis} aria-label="${esc(t.evening)} ${esc(lbl)}"></span>`;
      const eve = `<div class="set col"><span class="si"><ha-icon icon="mdi:weather-sunset-down"></ha-icon></span>
        <span class="sl"><div class="sn">${esc(t.evening)}</div><div class="sh">${esc(e.enabled ? t.eveningHint(e, t.eveColours[e.colour] || e.colour) : t.eveningOffHint)}${e.from ? ` · ${esc(t.learnedFrom(e.from))}` : ""}</div></span>
        ${sw(e.enabled, `data-eve="${ea}"`)}
        <div class="ctrl"><span class="lbl wk">${esc(t.from)}</span>${eveTime("start", e.start, t.week)}${eveTime("weekend_start", e.weekend, t.weekend)}</div>
        <div class="ctrl" role="radiogroup" aria-label="${esc(t.colour)}">${[["amber", "#ffb020"], ["red", "#ff3b30"], ["warm", "#ffd9a0"]].map(([k, c]) =>
          `<button class="btn sm ${e.colour === k ? "on" : ""}" role="radio" aria-checked="${e.colour === k}" data-act="eve-colour" data-area="${ea}" data-colour="${k}" ${dis}><span style="display:inline-block;width:12px;height:12px;border-radius:50%;background:${c};margin-right:6px;vertical-align:-1px;box-shadow:0 0 8px ${c}"></span>${esc(t.eveColours[k])}</button>`).join("")}
          <span class="stepper"><button data-act="eve-pct" data-d="-1" data-area="${ea}" aria-label="${esc(t.less)}" ${e.enabled && e.pct > 1 ? "" : "disabled"}><ha-icon icon="mdi:minus"></ha-icon></button>
            <span class="sv">${esc(e.pct)} %</span>
            <button data-act="eve-pct" data-d="1" data-area="${ea}" aria-label="${esc(t.more)}" ${e.enabled && e.pct < 100 ? "" : "disabled"}><ha-icon icon="mdi:plus"></ha-icon></button></span></div>
        <div class="ctrl"><span class="lbl wk">${esc(t.eveningDark)}</span>${eveTime("off", e.off, t.week)}${eveTime("weekend_off", e.weekend_off, t.weekend)}
          ${r.evening_set ? `<button class="btn sm" data-act="eve-reset" data-area="${ea}">${esc(t.reset)}</button>` : ""}</div></div>`;
      const tv = r.tv.length ? `<div class="set"><span class="si"><ha-icon icon="mdi:television"></ha-icon></span><span class="sl"><div class="sn">${esc(t.tv)}</div>
        <div class="sh">${esc(t.tvHint)}</div></span></div>` : "";
      return { bed, eve, tv, wake };
  }

  _routines() {
    const t = this.t;
    const d = this._data;
    const h = d.house;
    const sw = (on, attrs, disabled) => `<button class="switch ${on ? "on" : ""}" role="switch" aria-checked="${on}" ${attrs} ${disabled ? "disabled" : ""}></button>`;
    const awayOn = this._isOn(h.away.entity, h.away.on);
    const smokeOn = this._isOn(h.smoke.entity, h.smoke.on);
    const house = `<div class="glass"><div class="h"><ha-icon icon="mdi:home-outline"></ha-icon>${esc(t.house)}</div>
      <div class="set"><span class="si"><ha-icon icon="mdi:home-export-outline"></ha-icon></span><span class="sl"><div class="sn">${esc(t.away)}</div>
        <div class="sh">${esc(t.awayHint(h.away.rooms.join(", ")))}${h.away.rooms.length ? "" : ` ${esc(t.awayNone)}`}${h.away.running ? ` · ${esc(t.awayNow(this._name(h.away.running)))}` : ""}</div></span>
        ${sw(awayOn, `data-toggle="${esc(h.away.entity || "")}"`, !h.away.entity)}</div>
      <div class="set"><span class="si"><ha-icon icon="mdi:smoke-detector-variant-alert"></ha-icon></span><span class="sl"><div class="sn">${esc(t.smoke)}</div>
        <div class="sh">${esc(t.smokeHint(h.smoke.sensors))}</div></span>
        ${sw(smokeOn, `data-toggle="${esc(h.smoke.entity || "")}"`, !h.smoke.entity)}</div></div>`;
    const rooms = d.rooms.map((r) => {
      const { bed, eve, tv, wake } = this._routineParts(r);
      const icon = ROOM_ICON[r.room_type] || ROOM_ICON.other;
      return `<div class="glass"><div class="h"><ha-icon icon="${icon}"></ha-icon>${esc(r.name)}<span class="r">${this._modePill(this._live(r).mode)}</span></div>
        ${bed}${eve}${tv}${wake}</div>`;
    });
    const half = Math.ceil(rooms.length / 2);
    return `${house}<div class="cols"><div class="list">${rooms.slice(0, half).join("")}</div><div class="list">${rooms.slice(half).join("")}</div></div>`;
  }

  // ----- buttons -----

  /** One button of a remote: its room and what press / double / hold / turn does (Buttons tab and room page). */
  _buttonRow(x) {
    const t = this.t;
    const d = this._data;
    const b = d.buttons || { remotes: [], choices: {} };
    const hit = this._hit && Date.now() - this._hit.at < 8000 ? this._hit : null;
    const moods = [...d.builtin_moods.map((m) => [m.key, m.name])];
    const roomsSorted = [...d.rooms].sort((a, c) => a.name.localeCompare(c.name));
    const label = (v) => (v && v.startsWith("mood:") ? `${t.bA.mood}: ${moods.find(([k]) => k === v.slice(5))?.[1] || v.slice(5)}` : (t.bA[v] || v));
        const on = hit && hit.key === x.key;
        const areaSel = `<select data-bkey="${esc(x.key)}" data-bkind="area" aria-label="${esc(t.bRoom)}">
          <option value="" ${x.area_id ? "" : "selected"}>${esc(t.bRoomAuto(x.auto_area))}</option>
          ${roomsSorted.map((rm) => `<option value="${esc(rm.area_id)}" ${x.area_id === rm.area_id ? "selected" : ""}>${esc(rm.name)}</option>`).join("")}</select>`;
        const kinds = x.kinds.map((k) => {
          const chosen = x.chosen[k] || "auto";
          const opts = (b.choices[k] || ["auto"]).filter((v) => v !== "auto");
          const moodOpts = k === "rotate" ? [] : moods.map(([key]) => `mood:${key}`);
          const autoText = t.bAuto(label(x.auto[k]) || "–");
          const sel = `<select data-bkey="${esc(x.key)}" data-bkind="${k}" aria-label="${esc(t.bKinds[k])}">
            <option value="auto" ${chosen === "auto" ? "selected" : ""}>${esc(autoText)}</option>
            ${[...opts, ...moodOpts].map((v) => `<option value="${esc(v)}" ${chosen === v ? "selected" : ""}>${esc(label(v))}</option>`).join("")}</select>`;
          return `<div class="br ${on && hit.kind === k ? "hit" : ""}"><span class="bl">${esc(t.bKinds[k])}</span>${sel}</div>`;
        }).join("");
        return `<div class="bt ${on ? "hit" : ""}" data-bt="${esc(x.key)}"><div class="bh"><ha-icon icon="mdi:gesture-tap-button"></ha-icon>${esc(t.bButton(x.channel))}${on ? `<span class="pressed">${esc(t.bPressed)}</span>` : ""}</div>
          ${x.owner ? `<div class="warn">${esc(t.bOwner(x.owner))}</div>` : !x.acts ? `<div class="warn">${esc(t.bShadow)}</div>` : ""}
          <div class="br"><span class="bl">${esc(t.bRoom)}</span>${areaSel}</div>${kinds}</div>`;
  }

  _buttons() {
    const t = this.t;
    const d = this._data;
    const b = d.buttons || { remotes: [], choices: {} };
    if (!b.remotes.length) return `<div class="glass"><div class="hint" style="margin:0">${esc(t.bNone)}</div></div>`;
    const hit = this._hit && Date.now() - this._hit.at < 8000 ? this._hit : null;
    const moods = [...d.builtin_moods.map((m) => [m.key, m.name])];
    const roomsSorted = [...d.rooms].sort((a, c) => a.name.localeCompare(c.name));
    const label = (v) => (v && v.startsWith("mood:") ? `${t.bA.mood}: ${moods.find(([k]) => k === v.slice(5))?.[1] || v.slice(5)}` : (t.bA[v] || v));
    const remotes = b.remotes.map((r) => {
      const rows = r.buttons.map((x) => this._buttonRow(x)).join("");
      return `<div class="glass"><div class="h"><ha-icon icon="mdi:remote"></ha-icon>${esc(r.name)}${r.area ? `<span class="r lbl">${esc(r.area)}</span>` : ""}</div>${rows}</div>`;
    });
    const half = Math.ceil(remotes.length / 2);
    return `<div class="glass"><div class="hint" style="margin:0">${esc(t.bIntro)}</div></div>
      <div class="cols"><div class="list">${remotes.slice(0, half).join("")}</div><div class="list">${remotes.slice(half).join("")}</div></div>`;
  }

  async _subscribeButtons() {
    if (this._unsubBtn || !this._hass?.connection) return;
    try {
      this._unsubBtn = await this._hass.connection.subscribeEvents((ev) => {
        const known = (this._data?.buttons?.remotes || []).some((r) => r.buttons.some((x) => x.key === ev.data.key && x.kinds.includes(ev.data.kind)));
        this._hit = { key: ev.data.key, kind: ev.data.kind, at: Date.now() };
        clearTimeout(this._hitTimer);
        this._hitTimer = setTimeout(() => this._tab === "buttons" && this._render(), 8100);
        if (!known) this._load();
        if (this._tab !== "buttons") return;
        this._render();
        const el = this.shadowRoot.querySelector(`[data-bt="${CSS.escape(ev.data.key)}"]`);
        if (el) el.scrollIntoView({ behavior: "smooth", block: "center" });
      }, "glow_pilot_button_pressed");
    } catch (err) {
      this._unsubBtn = null;
    }
  }

  // ----- 4. migration -----

  _learnedText(l) {
    const t = this.t;
    if (!l) return "";
    const out = [];
    if (l.timeout_min != null) out.push(`${t.timeout.toLowerCase()} ${t.minutes(l.timeout_min)}`);
    if (l.max_pct != null) out.push(`${t.maxPct.toLowerCase()} ${l.max_pct} %`);
    if (l.lux_below != null) out.push(`${t.luxBelow.toLowerCase()} ${l.lux_below} lx`);
    if (l.night_pct != null) out.push(`${t.night.toLowerCase()} ${l.night_pct} %`);
    if (l.night) out.push(`${t.night.toLowerCase()} ${l.night}`);
    if (l.warn_dim) out.push(`${t.warnDim.toLowerCase()} ${l.warn_dim.brightness_pct} %`);
    if (l.humidity_hold) out.push(`${t.humidity.toLowerCase()} ${Object.values(l.humidity_hold).join("/")} %`);
    return out.join(" · ");
  }

  _migRow(m, here) {
    const t = this.t;
    const s = this._state(m.entity_id);
    const state = s ? s.state : m.state;
    const on = state === "on";
    const others = m.areas.filter((a) => a.area_id !== here).map((a) => a.name);
    const kinds = m.kinds.map((k) => {
      const ok = m.covered_by[k];
      return `<span class="pill ${ok ? "ok" : "dim"}"><ha-icon icon="${KIND_ICON[k]}"></ha-icon>${esc(t.kinds[k])}</span>`;
    }).join("");
    const learned = this._learnedText(m.learned[here] || Object.values(m.learned)[0]);
    const cov = m.kinds.length
      ? (m.covered ? `<span class="pill ok"><ha-icon icon="mdi:check"></ha-icon>${esc(t.covered)}</span>`
        : m.covered_after_switch ? `<span class="pill ready"><ha-icon icon="mdi:swap-horizontal"></ha-icon>${esc(t.readyToSwitch)}</span>`
        : `<span class="pill dim"><ha-icon icon="mdi:timer-sand"></ha-icon>${esc(t.notCovered)}</span>`)
      : `<span class="pill bad"><ha-icon icon="mdi:alert-outline"></ha-icon>${esc(t.reasons[m.reason] || t.reasons.other)}</span>`;
    const btn = m.entity_id
      ? `<button class="btn sm ${on && m.covered ? "pri" : ""}" data-auto="${esc(m.entity_id)}" data-alias="${esc(m.alias)}" data-to="${on ? "off" : "on"}">
          <ha-icon icon="${on ? "mdi:power" : "mdi:play"}"></ha-icon>${esc(on ? t.turnOff : t.turnOn)}</button>` : "";
    return `<div class="mig"><div class="top"><div class="an">${esc(m.alias)}${others.length ? `<small>${esc(t.alsoIn(others.join(", ")))}</small>` : ""}</div>
        <span class="state"><span class="dot ${on ? "on" : ""}"></span>${esc(m.entity_id ? (on ? t.stateOn : t.stateOff) : t.notFound)}</span></div>
      <div class="meta">${kinds}${cov}</div>
      ${learned ? `<div class="lrn">${esc(learned)}</div>` : ""}
      ${btn ? `<div class="bot">${btn}</div>` : ""}</div>`;
  }

  _migration() {
    const t = this.t;
    const d = this._data;
    const groups = new Map();
    for (const r of d.rooms) groups.set(r.area_id, []);
    const loose = [];
    for (const m of d.migration) {
      const first = m.areas.find((a) => groups.has(a.area_id));
      if (first) groups.get(first.area_id).push(m);
      else loose.push(m);
    }
    const cards = [];
    for (const r of d.rooms) {
      const rows = groups.get(r.area_id);
      if (!rows.length) continue;
      const l = this._live(r);
      const icon = ROOM_ICON[r.room_type] || ROOM_ICON.other;
      const shadow = l.mode !== "control";
      cards.push(`<div class="glass"><div class="gh"><span class="ri"><ha-icon icon="${icon}"></ha-icon></span><span class="gn">${esc(r.name)}</span>${this._modePill(l.mode)}</div>
        ${r.agreement.n ? `<div class="hint">${esc(t.agreement)}: ${r.agreement.pct} % · ${esc(t.agreeOf(r.agreement.agree, r.agreement.n))}</div>` : ""}
        ${shadow && r.takeover ? `<div class="hint"><span class="pill ${r.takeover.readiness.ready ? "ok" : "dim"}">${esc(r.takeover.readiness.ready ? t.tk.ready : t.tk.notReady)}</span></div>` : ""}
        ${rows.map((m) => this._migRow(m, r.area_id)).join("")}
        <div class="bot" style="margin-top:6px">${shadow
          ? `<button class="btn pri" data-switch-over="${esc(r.area_id)}"><ha-icon icon="mdi:swap-horizontal"></ha-icon>${esc(t.switchOver)}</button>`
          : `<span class="lbl"><ha-icon icon="mdi:check-circle-outline" style="--mdc-icon-size:16px;vertical-align:-3px"></ha-icon> ${esc(t.inControlNow)}</span>`}</div></div>`);
    }
    if (loose.length) {
      cards.push(`<div class="glass"><div class="gh"><span class="ri"><ha-icon icon="mdi:home-outline"></ha-icon></span><span class="gn">${esc(t.houseWide)}</span></div>
        ${loose.map((m) => this._migRow(m, null)).join("")}</div>`);
    }
    const half = Math.ceil(cards.length / 2);
    return `<div class="glass"><div class="h"><ha-icon icon="mdi:swap-horizontal"></ha-icon>${esc(t.tabs.migration)}</div><div class="hint" style="margin-bottom:0">${esc(t.migrIntro)}</div></div>
      <div class="cols"><div class="list">${cards.slice(0, half).join("")}</div><div class="list">${cards.slice(half).join("")}</div></div>`;
  }

  // ----- 5. log -----

  _cmpText(c) {
    const t = this.t;
    if (c.kind === "off") {
      const o = t.offCmp;
      const hm = (iso) => {
        const d = new Date(iso);
        return Number.isNaN(d.getTime()) ? "" : d.toLocaleTimeString(this._data.language || "en", { hour: "2-digit", minute: "2-digit" });
      };
      const yours = c.actual_at ? o.at(hm(c.actual_at)) : o.still;
      const gp = c.proposed === "turn_off" && c.gp_at ? o.at(hm(c.gp_at)) : o.keep;
      const apart = c.diff_s != null ? ` (${o.apart(Math.round(Math.abs(c.diff_s) / 6) / 10)})` : "";
      return `<b>${esc(t.by.automation)}</b>: ${esc(yours)} · <b>${esc(t.gp)}</b>: ${esc(gp)}${esc(apart)}`;
    }
    const v = (p, k) => (p == null ? t.offWord : `${p} %${k ? `, ${k} K` : ""}`);
    const gp = c.proposed === "turn_on" ? v(c.pct, c.k) : t.offWord;
    return `<b>${esc(t.by[c.actual_by] || c.actual_by)}</b>: ${esc(v(c.actual_pct, c.actual_k))} · <b>${esc(t.gp)}</b>: ${esc(gp)}`;
  }

  _when(iso) {
    const t = this.t;
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return "";
    const lang = this._data.language || "en";
    const hm = d.toLocaleTimeString(lang, { hour: "2-digit", minute: "2-digit" });
    const today = new Date();
    const y = new Date(today);
    y.setDate(today.getDate() - 1);
    const same = (a, b) => a.toDateString() === b.toDateString();
    const day = same(d, today) ? t.today : same(d, y) ? t.yesterday : d.toLocaleDateString(lang, { day: "numeric", month: "short" });
    return `${day} ${hm}`;
  }

  _log() {
    const t = this.t;
    const d = this._data;
    const withData = d.rooms.filter((r) => r.agreement.n);
    const sum = d.rooms.map((r) => {
      const a = r.agreement;
      const good = a.n >= 5 && a.pct >= 80;
      return `<span class="sn">${esc(r.name)}</span>
        <span class="bar">${a.n ? `<i class="${good ? "good" : ""}" style="width:${Math.max(3, a.pct)}%"></i>` : ""}</span>
        <span class="sp">${a.n ? `<b>${a.pct} %</b> · ${a.agree}/${a.n}` : "–"}</span>`;
    }).join("");
    const ready = withData.filter((r) => r.agreement.n >= 5 && r.agreement.pct >= 80 && this._live(r).mode !== "control");
    if (!this._logRoom || !this._room(this._logRoom)) this._logRoom = (withData[0] || d.rooms[0])?.area_id;
    const r = this._room(this._logRoom);
    const chips = d.rooms.map((x) => `<button class="rc ${x.area_id === this._logRoom ? "on" : ""}" data-logroom="${esc(x.area_id)}">${esc(x.name)}${x.agreement.n ? `<small>${x.agreement.pct} %</small>` : ""}</button>`).join("");
    const rows = r && r.comparisons.length ? r.comparisons.map((c) => `<div class="cmp">
        <span class="cw"><div class="cg"><span class="ct">${esc(this._when(c.time))}</span> · ${esc(c.kind === "off" ? t.offCmp.title : this._name(c.trigger || ""))}</div><div class="cc">${this._cmpText(c)}</div></span>
        <span class="pill ${c.agree ? "ok" : "bad"}">${esc(c.agree ? t.agree : t.disagree)}</span></div>`).join("")
      : `<div class="empty">${esc(t.noComparisons)}</div>`;
    return `<div class="cols">
      <div class="glass"><div class="h"><ha-icon icon="mdi:scale-balance"></ha-icon>${esc(t.agreement)}</div>
        <div class="hint">${esc(t.logIntro)}</div><div class="sum">${sum}</div>
        ${ready.length ? `<div class="hint" style="margin:14px 0 0"><span class="pill ok"><ha-icon icon="mdi:check"></ha-icon>${esc(t.ready)}</span> ${esc(ready.map((x) => x.name).join(", "))}</div>` : ""}</div>
      <div class="glass"><div class="roomchips">${chips}</div>
        ${r ? `<div class="h" style="margin-top:8px">${esc(r.name)}${r.agreement.n ? `<span class="r pill ${r.agreement.pct >= 80 ? "ok" : "dim"}">${r.agreement.pct} %</span>` : ""}</div>` : ""}
        ${rows}</div></div>`;
  }

  // ---------- dialogs ----------

  // The slide-in only the first time a sheet or dialog is drawn: the panel redraws when a light changes or every 20 s,
  // and replaying it each time made the open room blink.
  _opening(key) {
    const first = !(this._shown || new Set()).has(key);
    (this._shown ||= new Set()).add(key);
    return first ? " opening" : "";
  }

  _dialogHtml() {
    const g = this._dialog;
    const t = this.t;
    return `<div class="veil center${this._opening("dialog:" + g.title)}" data-veil="1"><div class="dialog" role="alertdialog" aria-modal="true" aria-label="${esc(g.title)}">
      <h3>${esc(g.title)}</h3>${g.body ? `<p>${esc(g.body)}</p>` : ""}
      ${g.list && g.list.length ? `<ul>${g.list.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}
      ${g.after ? `<p>${esc(g.after)}</p>` : ""}
      <div class="acts"><button class="btn" data-act="dlg-cancel">${esc(t.cancel)}</button>
        <button class="btn ${g.okClass || "pri"}" data-act="dlg-ok" ${g.busy ? "disabled" : ""}>${esc(g.busy ? t.working : g.ok)}</button></div></div></div>`;
  }

  _closeOverlay() {
    if (this._pend) this._flush();
    if (this._dialog) this._dialog = null;
    else if (this._sheet) this._sheet = null;
    else return;
    this._render();
  }

  // ---------- events ----------

  _click(ev) {
    const path = ev.composedPath();
    const el = (sel) => path.find((n) => n instanceof Element && n.matches?.(sel));
    const t = this.t;
    const veil = el("[data-veil]");
    if (veil && path[0] === veil) {
      this._closeOverlay();
      return;
    }
    const tab = el("[data-tab]");
    if (tab) {
      this._tab = tab.dataset.tab;
      try { localStorage.setItem("glow-pilot-panel-tab", this._tab); } catch (err) { /* private mode */ }
      this._render();
      const sc = this.shadowRoot.querySelector(".scroller");
      if (sc) sc.scrollTop = 0;
      return;
    }
    const open = el("[data-open]");
    if (open) {
      this._sheet = open.dataset.open;
      this._render();
      return;
    }
    const tog = el("[data-toggle]");
    if (tog) {
      if (tog.disabled || !tog.dataset.toggle) return;
      const id = tog.dataset.toggle;
      this._service("switch", this._isOn(id) ? "turn_off" : "turn_on", { entity_id: id });
      return;
    }
    const vstep = el("[data-vstep]");
    if (vstep) {
      if (vstep.disabled) return;
      const key = vstep.dataset.vstep;
      const r = this._room(vstep.dataset.area);
      const cur = r?.values?.[key]?.value;
      if (typeof cur !== "number") return;
      this._queueValue(r.area_id, key, this._stepValue(key, cur, Number(vstep.dataset.d)));
      return;
    }
    const vmode = el("[data-vmode]");
    if (vmode) {
      this._queueValue(vmode.dataset.area, "motion_mode", vmode.dataset.vmode);
      return;
    }
    const noonT = el("[data-noon-toggle]");
    if (noonT) {
      const r = this._room(noonT.dataset.area);
      const v = r?.values?.no_on;
      if (!v) return;
      const on = (v.value || []).length > 0;
      this._queueValue(r.area_id, "no_on", on ? [] : ((v.learned || [])[0] ? [v.learned[0]] : [[23, 6]]));
      return;
    }
    const vtog = el("[data-vtoggle]");
    if (vtog) {
      const key = vtog.dataset.vtoggle;
      const r = this._room(vtog.dataset.area);
      const v = r?.values?.[key];
      if (!v) return;
      if (key === "warn" || key === "tv_hold") this._queueValue(r.area_id, key, !v.value);
      else {
        const on = v.value !== false && v.value != null;
        this._queueValue(r.area_id, key, on ? false : (v.learned || 70));
      }
      return;
    }
    const vres = el("[data-vreset]");
    if (vres) {
      this._queueValue(vres.dataset.area, vres.dataset.vreset, null);
      return;
    }
    const ltb = el("[data-lt]");
    if (ltb) {
      if (ltb.disabled) return;
      const r = this._room(ltb.dataset.area);
      const cur = { ...(r.values.light_timeouts?.value || {}) };
      const steps = [0, 1, 2, 3, 5, 10, 15, 20, 30, 45, 60, 90, 120];
      const room = r.values.timeout_min.value;
      const m = cur[ltb.dataset.lt];
      const d = Number(ltb.dataset.d);
      let next;
      if (m == null) next = d > 0 ? steps.find((x) => x > room) ?? 120 : [...steps].reverse().find((x) => x < room) ?? 0;
      else {
        const i = steps.findIndex((x) => x >= m);
        next = steps[Math.max(0, Math.min(steps.length - 1, (i < 0 ? steps.length - 1 : i) + d))];
        if (next === m) next = d > 0 ? Math.min(120, m + 1) : Math.max(0, m - 1);
      }
      if (next === room) delete cur[ltb.dataset.lt];  // the same as the room: follows it again
      else cur[ltb.dataset.lt] = next;
      this._queueValue(r.area_id, "light_timeouts", cur);
      return;
    }
    const eve = el("[data-eve]");
    if (eve) {
      const r = this._room(eve.dataset.eve);
      this._service("glow_pilot", "set_evening", { area_id: r.area_id, enabled: !(r.evening && r.evening.enabled) });
      return;
    }
    const wake = el("[data-wake]");
    if (wake) {
      const r = this._room(wake.dataset.wake);
      if (r.wakeup) this._service("glow_pilot", "set_wakeup", { area_id: r.area_id });
      else this._service("glow_pilot", "set_wakeup", { area_id: r.area_id, time: "06:30", days: ["mon", "tue", "wed", "thu", "fri"] });
      return;
    }
    const day = el("[data-day]");
    if (day) {
      if (day.disabled) return;
      const r = this._room(day.dataset.area);
      if (!r?.wakeup) return;
      const set = new Set(r.wakeup.days);
      if (set.has(day.dataset.day)) set.delete(day.dataset.day);
      else set.add(day.dataset.day);
      if (!set.size) return;
      this._service("glow_pilot", "set_wakeup", { area_id: r.area_id, time: r.wakeup.time, days: DAYS.filter((k) => set.has(k)) });
      return;
    }
    const bed = el("[data-bed]");
    if (bed) {
      const r = this._room(bed.dataset.bed);
      this._service("glow_pilot", "set_bedtime", { area_id: r.area_id, enabled: !r.bedtime.enabled });
      return;
    }
    const ren = el("[data-rename]");
    if (ren) {
      this._rename = { area: ren.dataset.area, key: ren.dataset.rename };
      this._confirmDel = null;
      this._render();
      this.shadowRoot.querySelector('form[data-form="rename"] input')?.select();
      return;
    }
    const delm = el("[data-delmood]");
    if (delm) {
      this._confirmDel = { area: delm.dataset.area, key: delm.dataset.delmood };
      this._rename = null;
      this._render();
      return;
    }
    const lr = el("[data-logroom]");
    if (lr) {
      this._logRoom = lr.dataset.logroom;
      this._render();
      return;
    }
    const auto = el("[data-auto]");
    if (auto) {
      const off = auto.dataset.to === "off";
      const id = auto.dataset.auto;
      this._dialog = {
        title: off ? t.turnOffQ(auto.dataset.alias) : t.turnOnQ(auto.dataset.alias), body: off ? t.turnOffBody : t.turnOnBody,
        ok: off ? t.turnOff : t.turnOn, okClass: off ? "warn" : "pri",
        run: () => this._service("automation", off ? "turn_off" : "turn_on", { entity_id: id }),
      };
      this._render();
      return;
    }
    const sec = el("[data-secopen]");
    if (sec) {
      this._secOpen = this._secOpen || new Set();
      const k = sec.dataset.secopen;
      if (this._secOpen.has(k)) this._secOpen.delete(k); else this._secOpen.add(k);
      this._render();
      return;
    }
    const smb = el("[data-smart]");
    if (smb) {
      const r = this._room(smb.dataset.area);
      const cur = [...(r?.values?.smart?.value || [])];
      const k = smb.dataset.smart;
      this._queueValue(smb.dataset.area, "smart", cur.includes(k) ? cur.filter((x) => x !== k) : [...cur, k]);
      return;
    }
    const tkb = el("[data-tk]");
    if (tkb) {
      const action = tkb.dataset.tk, area = tkb.dataset.area;
      const go = async () => {
        try {
          const msg = { type: "glow_pilot/takeover", area_id: area, action };
          if (tkb.dataset.key) msg.key = tkb.dataset.key;
          if (tkb.dataset.aid) msg.automation_id = tkb.dataset.aid;
          const res = await this._hass.callWS(msg);
          if (res?.panel) this._data = res.panel;
        } catch (err) {
          this._toast(err?.message || String(err));
        }
        this._render();
      };
      if (action === "take_back" || action === "delete") {
        const r = this._room(area);
        const del = action === "delete";
        this._dialog = {
          title: del ? t.tk.deleteQ : t.tk.takeBackQ(tkb.dataset.name || r?.name || ""),
          body: del ? t.tk.deletedHint : t.tk.takeBackBody,
          list: del ? (r?.takeover?.delete || []).filter((x) => x.ui).map((x) => x.alias) : undefined,
          ok: del ? t.tk.del : t.tk.takeBack, okClass: del ? "warn" : "pri", run: go,
        };
        this._render();
      } else go();
      return;
    }
    const so = el("[data-switch-over]");
    if (so) {
      const r = this._room(so.dataset.switchOver);
      const list = r.switch_over.map((x) => x.alias);
      this._dialog = {
        title: t.switchOverQ(r.name), body: list.length ? t.switchOverBody(r.name) : t.switchOverNone, list,
        after: list.length ? t.turnOffBody : "", ok: t.yesSwitch, okClass: "pri",
        run: async () => {
          try {
            const res = await this._hass.callWS({ type: "glow_pilot/switch_over", area_id: r.area_id });
            if (res?.panel) this._data = res.panel;
          } catch (err) {
            this._toast(err?.message || String(err));
          }
          this._render();
        },
      };
      this._render();
      return;
    }
    const act = el("[data-act]");
    if (!act) return;
    const a = act.dataset.act;
    if (a === "close") this._closeOverlay();
    else if (a === "dlg-cancel") {
      this._dialog = null;
      this._render();
    } else if (a === "dlg-ok") {
      const g = this._dialog;
      if (!g || g.busy) return;
      g.busy = true;
      this._render();
      Promise.resolve(g.run()).finally(() => {
        this._dialog = null;
        this._render();
      });
    } else if (a === "house-night-reset") this._service("glow_pilot", "set_night", {});
    else if (a === "night-colour") this._service("glow_pilot", "set_night_colour", { colour: act.dataset.colour });
    else if (a === "night-reset") this._service("glow_pilot", "set_night", { area_id: act.dataset.area });
    else if (a === "eve-colour") this._service("glow_pilot", "set_evening", { area_id: act.dataset.area, colour: act.dataset.colour });
    else if (a === "eve-reset") this._service("glow_pilot", "set_evening", { area_id: act.dataset.area, reset: true });
    else if (a === "eve-pct") {
      const r = this._room(act.dataset.area);
      const steps = [1, 2, 3, 5, 10, 15, 20, 30, 40, 50, 70, 100];
      const cur = r.evening?.pct ?? 10;
      const d = Number(act.dataset.d);
      const next = d > 0 ? steps.find((x) => x > cur) ?? 100 : [...steps].reverse().find((x) => x < cur) ?? 1;
      this._service("glow_pilot", "set_evening", { area_id: r.area_id, pct: next });
    }
    else if (a === "mood-shown") this._service("glow_pilot", "set_mood_shown", { area_id: act.dataset.area, mood: act.dataset.mood, shown: act.dataset.shown === "1" });
    else if (a === "light-test") {
      this._hass.callService("glow_pilot", "light_test", { area_id: act.dataset.area })
        .catch((err) => this._toast(this.t.ltErr[err?.message] || err?.message || String(err)))
        .finally(() => this._load());
    } else if (a === "vreset-all") {
      if (this._pend?.area === act.dataset.area) {
        clearTimeout(this._pendTimer);
        this._pend = null;
      }
      this._service("glow_pilot", "reset_room_values", { area_id: act.dataset.area });
    } else if (a === "bed-reset") this._service("glow_pilot", "set_bedtime", { area_id: act.dataset.area, start: "" });
    else if (a === "rename-cancel") {
      this._rename = null;
      this._render();
    } else if (a === "del-no") {
      this._confirmDel = null;
      this._render();
    } else if (a === "del-yes") {
      const c = this._confirmDel;
      this._confirmDel = null;
      this._service("glow_pilot", "delete_mood", { area_id: c.area, mood: c.key });
    }
  }

  /** A slider moves: the number follows at once, the save comes when it rests. */
  _input(ev) {
    const x = ev.composedPath()[0];
    const key = x?.dataset?.vrange;
    if (!key) return;
    const v = Number(x.value);
    const r = this._room(x.dataset.area);
    x.style.setProperty("--p", `${v}%`);
    x.classList.remove("auto");
    const label = x.closest(".vf")?.querySelector(`[data-vv="${key}"]`);
    if (label) {
      label.textContent = this._fmt(key, v, r);
      label.classList.remove("auto");
    }
    this._queueValue(x.dataset.area, key, v, false);
  }

  _change(ev) {
    const x = ev.target;
    const ds = x.dataset || {};
    if (ds.vrange) {
      this._dragging = false;
      return;
    }
    if (ds.noon) {
      const ins = [...this.shadowRoot.querySelectorAll(`[data-noon][data-area="${CSS.escape(ds.area)}"]`)];
      const h = (k) => { const v = ins.find((i) => i.dataset.noon === k)?.value || ""; const [a, b] = v.split(":").map(Number); return a + (b || 0) / 60; };
      const s0 = h("start"), e0 = h("end");
      if (Number.isFinite(s0) && Number.isFinite(e0) && s0 !== e0) this._blurThen(x, () => this._queueValue(ds.area, "no_on", [[s0, e0]]));
      return;
    }
    if (ds.vlight) {
      const boxes = [...this.shadowRoot.querySelectorAll(`[data-vlight][data-area="${CSS.escape(ds.area)}"]`)];
      this._queueValue(ds.area, "auto_on_lights", boxes.filter((b) => b.checked).map((b) => b.dataset.vlight));
      return;
    }
    if (ds.bkey) {
      this._blurThen(x, () => this._service("glow_pilot", "set_button", { key: ds.bkey, kind: ds.bkind, value: x.value }));
      return;
    }
    if (ds.houseNight || ds.houseNightWe) {
      const [s, e] = [...this.shadowRoot.querySelectorAll("[data-house-night]")].map((i) => i.value);
      const [ws, we] = [...this.shadowRoot.querySelectorAll("[data-house-night-we]")].map((i) => i.value);
      if (s && e && s !== e) this._blurThen(x, () => this._service("glow_pilot", "set_night", { start: s, end: e, weekend_start: ws || "", weekend_end: we || "" }));
    } else if (ds.night || ds.nightWe) {
      const sel = (k) => [...this.shadowRoot.querySelectorAll(`[data-${k}][data-area="${CSS.escape(ds.area)}"]`)];
      const ins = sel("night"), wes = sel("night-we");
      const s = ins.find((i) => i.dataset.night === "start")?.value;
      const e = ins.find((i) => i.dataset.night === "end")?.value;
      const ws = wes.find((i) => i.dataset.nightWe === "start")?.value || "";
      const we = wes.find((i) => i.dataset.nightWe === "end")?.value || "";
      if (s && e && s !== e) this._blurThen(x, () => this._service("glow_pilot", "set_night", { area_id: ds.area, start: s, end: e, weekend_start: ws, weekend_end: we }));
    } else if (ds.eveF) {
      if (ds.eveF === "start" && !x.value) return;
      this._blurThen(x, () => this._service("glow_pilot", "set_evening", { area_id: ds.area, [ds.eveF]: x.value || "" }));
    } else if (ds.bedWe) {
      this._blurThen(x, () => this._service("glow_pilot", "set_bedtime", { area_id: ds.bedWe, weekend_start: x.value || "" }));
    } else if (ds.roomType) {
      this._blurThen(x, () => this._service("glow_pilot", "set_room_type", { area_id: ds.roomType, type: x.value }));
    } else if (ds.lamp !== undefined && x.tagName === "SELECT") {
      const data = { area_id: ds.lamp };
      if (x.value) data.entity_id = x.value;
      this._blurThen(x, () => this._service("glow_pilot", "set_signal_lamp", data));
    } else if (ds.wakeTime) {
      const r = this._room(ds.wakeTime);
      if (x.value) this._blurThen(x, () => this._service("glow_pilot", "set_wakeup", { area_id: r.area_id, time: x.value, days: r.wakeup?.days || DAYS.slice(0, 5) }));
    } else if (ds.bedTime) {
      if (x.value) this._blurThen(x, () => this._service("glow_pilot", "set_bedtime", { area_id: ds.bedTime, start: x.value }));
    }
  }

  /** Leave the field first, so the redraw after the change isn't held back by the focus. */
  _blurThen(input, fn) {
    input.blur();
    fn();
  }

  _submit(form) {
    if (form.dataset.form !== "rename" || !this._rename) return;
    const name = (form.querySelector("input")?.value || "").trim();
    const r = this._rename;
    this._rename = null;
    if (!name || name === r.key) {
      this._render();
      return;
    }
    this._service("glow_pilot", "rename_mood", { area_id: r.area, mood: r.key, name });
  }
}

if (!customElements.get("glow-pilot-panel")) customElements.define("glow-pilot-panel", GlowPilotPanel);
