# Changelog – Glow Pilot

[![Buy me a coffee at ko-fi.com](https://storage.ko-fi.com/cdn/kofi3.png?v=6)](https://ko-fi.com/clahen86)

Like it? A coffee helps me keep making it – thank you! ☕

Newest first. Each version lists what changed since the one before.

## 0.14.0 – 2027-01-01
- Moods are simpler: one tap sets every lamp in the room. Tap a lamp first to change only that one; the card goes back to all lamps after a minute. The lamps you had picked per mood are no longer used
- Save how the room looks into a built-in mood (like Cosy), and get the original back whenever you want
- Automatic now really follows the daylight, in rooms Glow Pilot only watches too. It takes off the light your lamps add themselves, as learned for each room's own sensor and for the lamps that are lit
- Change one lamp by hand and only that one rests for 30 minutes; Automatic carries on with the others
- A mood no longer ends by itself because a bulb answers late
- The card answers a tap at once and no longer stutters while the lights fade
- Lamps without power are shown grey and last as "no connection" instead of vanishing, and no longer stop Glow Pilot from learning from the others
- Light groups made in Home Assistant are kept as one lamp while their bulbs are offline

## 0.13.0 – 2026-12-30
- Buttons set up with a blueprint (like IKEA RODRET and BILRESA) are read again on Home Assistant 2026.12 – each button controls exactly the lamp it does today
- A switch your motion automation turns on with the lights (like an LED strip plug) is taken over as a lamp, on and off
- Rooms where motion only switches the light off can now be ready to take over: Glow Pilot compares when it would switch off with when your automation did

## 0.12.0 – 2026-12-28
- Each room says what motion does: "On and off", "Only off" (you switch on yourself) or "Nothing" - learned from your automations (a room with only an off automation is "Only off"), changed in the room's Motion section with the off time right under it
- TV rooms: the lights stay on while the TV is on, even if you sit still, and go off a set number of minutes after the TV is switched off (2 min unless you change it)
- The hours when motion switches nothing on (say 23-06) can be changed or switched off in the panel
- While copying your automations, Glow Pilot listens only to the sensors they use - a room's raw radar beside your presence sensor no longer switches lights on where your automation wouldn't
- TV and time automations no longer count as motion lights or give lamps their own off time
- Buttons from blueprints (like the IKEA BILRESA dual button) are read as you set them up: button 1 and button 2 each get their own actions
- "Ready to take over" counts only comparisons that tell something: made since the room was set as it is now, not lights switched on by hand while Glow Pilot would leave them, and no longer the entry colour in place of the motion
- A room whose lamp shows your own price or machine colours now has a working Signals switch instead of an unavailable one

## 0.11.0 – 2026-12-25
- Takes over your own light automations as they are: the same lamps, sensors, brightness by day and night, colours, times (TV evening, good night), buttons and wheels, lamps on plugs and the machine and price colours - nothing changes when you switch
- "Ready to take over" per room once Glow Pilot does what your automations do: one tap pauses them. After 14 days it offers to delete them (Delete or Wait) - a deleted one can be restored. Automations in YAML files are listed, never edited
- Suggestions with one tap, reversible: follow the day, use the daylight, night light, and "you often turn it up here - set it to X %?"
- Signals work without Appliance Watch or Energy Pilot: from your automation's own power sensor and any price sensor. Signals learned from an automation light only its own lamp
- Each room's page gathered in clear sections - status, lamps, motion, brightness, times, buttons, signals, moods, suggestions - each saying what it does and with "Change" right there

## 0.10.0 – 2026-12-24
- Weekdays and the weekend can have their own night: learned from automations that tell them apart, or set in the panel (the weekend's start on Friday and Saturday evening, its end on Saturday and Sunday morning)
- Evening light: from a time of day motion gives a dim colour (red 1 % for the children), and the room can go dark at a set time – weekdays and weekend each their own. Learned from your automation or switched on in the panel
- The good-night fade can start later on Friday and Saturday
- A lamp can have its own off time (the table lamp at once, the sofa after 30 min) – learned from your automations, set in the room's settings
- A light switched on or changed by hand now goes off too once the room has been empty for its time
- When the smoke alarm stops, every light goes back to how it was (on, off, brightness and colour)

## 0.9.5 – 2026-12-23
- The light card shows at once when a dashboard opens: the last rooms are kept on the device and brought up to date a moment after
- All Glow Pilot cards on a page share one call for the rooms, instead of one each

## 0.9.4 – 2026-12-23
- Zigbee bulbs' identify blinks (blink, breathe, okay …) are no longer shown as effects - only real light shows like Twinkly's
- A star gets a star icon, a light chain the chain icon, so two Christmas lights are easy to tell apart

## 0.9.3 – 2026-12-23
- The lamps look like the mood tiles, the same size and glass
- Tap lamps to mark them, then tap a mood: from now on that mood sets only those lamps (mark every lamp for the whole room again)
- One lamp marked: its own controls - on/off, brightness, warmth, colour and effects

## 0.9.2 – 2026-12-23
- The room's lamps as tiles, like the moods: the icon glows in the lamp's own colour (a rainbow for effects), with its brightness or effect underneath
- Tap the round icon to turn a lamp on or off, tap the tile for its controls: the card's own sliders, colours, effects - and "In the moods", where you pick which moods set the lamp

## 0.9.1 – 2026-12-23
- Lamps are shown as their light group (the ceiling's four bulbs as one), and picking a group for a mood picks its bulbs
- No more holding: holding a card is for moving it on the dashboard. The small ⋯ next to a lamp opens its controls, and "Pick the lamps for a mood" picks a mood's lamps

## 0.9.0 – 2026-12-23
- Each lamp on its own: the room card shows the room's lamps under the moods - tap one to turn it on or off, hold it for its brightness, warmth, colour and effects
- Pick the lamps a mood sets: hold a mood and tap its lamps (only the ceiling in Film); the others are left as they are, and the tile shows how many are in
- Lamps running an effect (Twinkly, WLED) keep it: moods and the light of the day only set how bright they are
- A lamp that is away (a Christmas tree packed up) is hidden and skipped, and comes back with its choices when it is plugged in again

## 0.8.1 – 2026-12-22
- The room card fits the dashboard it sits in: on Dash Pilot it takes the design's colours, glass, corners and switches, shows no warm glow while the lights are off, and its mode note can be hidden

## 0.8.0 – 2026-12-22
- Each room offers the moods that fit it: a hallway or bathroom gets Automatic, Bright and Night, Film only shows up in a room with a TV (and comes and goes by itself when a TV is added or removed), Christmas only in December. Show or hide any mood per room in the panel, or with `glow_pilot.set_mood_shown`. "Next mood" on a button only steps through the room's own moods
- New Buttons tab in the panel: press a button and it lights up, then choose what press, double press, hold and turn do, and which room it works in. Also deCONZ, Z-Wave and older Shelly buttons
- Lamps on smart plugs: the room offers switches that look like a lamp, and "Include" turns them into lights Glow Pilot can use (your automations keep working)
- Brightness is never learned from your automations any more - only your own values in the panel count. In the evening the light follows the sun down to a calm level for the kind of room
- With a light sensor, the lamps only add what daylight is missing. A light test per room measures what the lamps give, and Glow Pilot keeps learning it in daily use

## 0.7.1 – 2026-12-19
- The room card: long mood names ("Christmas", "Automatic") no longer break in the middle of the word
- README with pictures of the cards

## 0.7.0 – 2026-12-19
- New mood "Automatic": brightness and colour follow the light outside (the room's light sensor, else the sun and the clouds) and keep following while it's chosen; at night it becomes the night light
- The night light's colour can be chosen: amber (default - gentlest while you can still see your way), red or warm white. Lights without colours get their warmest white
- On a grey day, rooms without a light sensor get a little brighter and cooler light while the sun is up

## 0.6.2 – 2026-12-13

- Film: colour spots go deep blue and purple at 8 % (no glare on the screen), a table or floor lamp a low warm glow at 15 %. A TV evening learned from your automations still sets the lights that can't show colour

## 0.6.1 – 2026-12-13

- The room sheet in the panel has a new **Settings** card instead of the read-only "learned" list: off-after time, the lux threshold, max, day, lowest and night brightness, the dim before off, the humidity hold (with its threshold) and which lights motion switches on – all editable, with steppers, sliders, switches and a tick per light
- Under each value: what Glow Pilot learned from your automations or its default, and ↺ to go back to it. Your own values win over both. Changes save by themselves a moment after you stop (a small "Saved" shows), and the panel no longer redraws under a slider you are moving
- New actions: `glow_pilot.set_room_values` (any of `timeout_min`, `max_pct`, `day_pct`, `night_pct`, `min_pct`, `lux_below`, `warn`, `humidity_hold_above`, `auto_on_lights`; `null` goes back to learned or default) and `glow_pilot.reset_room_values`
- Your own values are used everywhere: motion, the timeout, the dim before off, the humidity hold, daylight-off, buttons and the card's on

## 0.6.0 – 2026-12-13

- New sidebar panel **Glow Pilot** (admins only), in the same glow-and-glass look as the cards, phone first and two columns on a wide screen, in Danish or English:
  - **Rooms**: every room with its mode, mood and lights on. Tap one for its settings: control or shadow, buttons, signals, room type, night window, signal lamp, what was learned from your automations and every light with what it can do. The house-wide night sits on top, lights without a room at the bottom
  - **Moods**: the built-in moods with their colours, and your own moods per room – rename or delete them
  - **Routines**: wake-up light per room (time and weekdays), the learned good-night fade (off/on and another time), away lights and the smoke alarm light
  - **Switch-over**: each of your light automations, its room, what Glow Pilot learned from it, whether it is covered (motion, buttons, signals, TV, good night, smoke alarm) and whether it is on. Turn one off or on, or switch a whole room over: control mode plus your covered automations off – after you confirm. Nothing is ever deleted
  - **Log**: the last 20 shadow comparisons per room and how often Glow Pilot agreed with what really happened (brightness within 10 %, colour temperature within 400 K) – to help you pick the next room
- New actions: `glow_pilot.rename_mood` and `glow_pilot.set_bedtime` (switch the learned good-night fade off or on, or move it – it keeps its length)
- New `switch.glow_pilot_away_lights` (on by default) to switch the away lights off
- Shadow comparisons survive a restart and now include what triggered them

## 0.5.0 – 2026-12-13

- Buttons and remotes, found by themselves: HA event entities (Matter, Hue, Zigbee2MQTT), ZHA, Hue events and Zigbee2MQTT action sensors and topics all become press, double, hold, release and turn
- Each remote drives the lights your own button automation for it uses (also per wheel zone, like the BILRESA scroll wheel), else the lights in its room. Press: on/off (on at the time-of-day brightness), double press: Cosy → Film → Dinner → Bright, hold: dims step by step until you let go, turn: brightness up or down per click. Only lights that can dim are dimmed
- Remotes you use for something else (thermostat keys, scripts) and climate sensors with buttons are left alone
- Buttons act in control mode. In shadow mode they are only logged, unless you turn on the new `switch.glow_pilot_<area>_buttons`. While your own automation for a button is still on, Glow Pilot leaves that button to it
- TV evening: when the TV in a room comes on in the evening, the room goes to Film (with the lights and levels your own TV automation uses), and back to how it was 2 minutes after the TV goes off. Not if you set a mood less than 30 minutes ago
- Good-night fade learned from your own routine: same time, same slow dim, then off – skipped when nobody is home
- Wake-up light (off until you set it): `glow_pilot.set_wakeup` gives a 20-minute sunrise from 1 % warm to normal light
- Away lights: when nobody is home after sunset, a light in the living room or kitchen comes on for 20–60 minutes now and then until 23:30. Stops at once when someone comes home
- Smoke alarm light: every light 100 % cold white (blinking first if your own alarm automation blinks) and they stay on. Works in every mode, also shadow mode, as long as the new `switch.glow_pilot_smoke_alarm_light` is on (it is by default)
- Scenes for every mood in every room ("Hygge" in Stue), and Assist sentences without AI: "hygge i stuen", "aktivér film i stuen", "sæt stuen på middag"
- The mood a room is in survives a restart
- Someone's room ("Anders værelse") and rooms named after the people in the house or with a good-night routine count as bedrooms: no automatic light at night. Set it yourself with `glow_pilot.set_room_type`
- The night (23:00–06:00) is now learned per room from your automations and can be set with `glow_pilot.set_night`, per room or for the whole house
- The import sensor lists automations covered by buttons, TV, good-night and the smoke alarm light

## 0.4.0 – 2026-12-13

- Signal lights: one colour lamp per room (a table or floor lamp when there is one, not a ceiling group) shows the electricity price and when a machine is done. Found by itself, nothing to set up
- Price from Energy Pilot: cheap gives the lamp a soft blue tint, dear a soft red one, mid brings back its normal or mood colour. Only while someone is in the room, only when the lamp is already on, never during Film or Night and never 23–06
- A finished washer, dishwasher (green) or dryer (purple) from Appliance Watch makes the lamp pulse 3 times, then it looks exactly as before. Nobody in the room? It waits up to 2 hours and shows it once someone comes in
- In shadow mode signals are only logged on the last-decision sensor; turn on the new `switch.glow_pilot_<area>_signals` to try them while the rest of the room stays in shadow
- Pick another lamp with `glow_pilot.set_signal_lamp`; the room switch shows the lamp in use (`signal_lamp`)
- The import sensor lists price/machine colour automations as `covered_by_signals` once signals run in that room

## 0.3.0 – 2026-12-13

- Moods for every room: Cosy, Film, Dinner, Christmas, Bright and Night. Each light gets what it can show – on/off, brightness, colour temperature (within its range) or colour (Film: blue and purple accents, Christmas: red, green and warm in turn)
- Save the room as it looks now as your own mood, and delete it again (`glow_pilot.save_mood`, `glow_pilot.set_mood`, `glow_pilot.delete_mood`)
- A mood select per room (`select.glow_pilot_<area>_mood`): pick a mood to apply it; it shows "–" again when you or an automation change the lights
- A room in a mood is left as it is: motion keeps the lights on but doesn't change them, and the colour temperature no longer follows the clock. The lights still go off when the room is empty – except Film and Cosy while the TV in the room is playing
- Moods, the card's sliders and the on/off switch also work in shadow mode, because you ask for them yourself
- New dashboard cards, added by themselves: `custom:glow-pilot-card` (one room: on/off, brightness, warmth, moods and "save mood"; `compact: true` for a wall tablet) and `custom:glow-pilot-overview-card` (every room with on/off and its mood)

## 0.2.1 – 2026-12-13

- Auto-on is now per light: only the lights your motion automation switches on are switched on by motion (living rooms, and other rooms where your automation picks a few lights)
- Other lights in the room are still kept on by motion and go off when the room is empty
- The room switch shows which lights motion switches on (`auto_on_lights`)
- Shadow mode always shows its own proposal, also when your automation was first, and 5 s later what really happened: brightness, colour temperature and who did it
- The last-decision sensor keeps the last 20 comparisons per room

## 0.2.0 – 2026-12-13

- Rooms with a light sensor get their brightness from it: the darker the room, the brighter the light, up to your cap. Lux is only read while the lights are off
- Brightness no longer changes while the lights are on; only the colour temperature slowly follows the clock, and only on lights Glow Pilot switched on
- Learns how much light the lamps add to the sensor, and switches its own lights off when daylight alone has been enough for 10 minutes (after at least 3 readings)
- Learns more from your automations: day and night brightness, a short dim before switching off, "stay on while humidity is high" and "occupancy off for N minutes"
- Lights that are unavailable (switched off at the wall) are skipped; a room with none left says "no power"
- Living rooms are no longer switched on by motion unless one of your automations already did that; lights that are on still go off when the room is empty
- "Day", "evening" and "night" in the reasons now follow the clock and the sun (day until 17:00 while the sun is up)

## 0.1.0 – 2026-12-13

- First version: one click to add, no questions
- Finds lights, motion and light sensors and TVs in every area and guesses the room type from the area name
- Motion turns the lights on with the right brightness and colour for the time of day (a warm night light at night) and off again when the room has been empty for a while
- Hands off a light you change yourself for 30 minutes; a light you switch off stays off until the room has been empty
- Every room starts in shadow mode: it only shows what it would do. Turn on the room's switch to let Glow Pilot take over
- Reads your existing light automations (without changing them) and keeps their sensors, timeouts, brightness caps and lux limits
