# Glow Pilot for Home Assistant

<a href="https://ko-fi.com/clahen86"><img src="https://storage.ko-fi.com/cdn/kofi3.png?v=6" height="64" alt="Buy me a coffee at ko-fi.com"></a>

Lighting that just works – with no setup. Glow Pilot looks at your Home Assistant areas, finds the lights and motion sensors in each room and lights the room the way it should be for the time of day. No cloud, no AI, no settings to fill in.

![A room: on/off, brightness, warmth and its moods](images/card-room.png)

## What it does

- **Finds everything by itself**: lights (and what they can do), motion and presence sensors, light sensors and TVs in every area. Lights without an area are listed but left alone.
- **Knows the room type** from the area name (English, Danish, German, Swedish, Norwegian and Dutch): hallway, bathroom, living room, kitchen, bedroom, kids room or other.
- **Motion on, empty off**: lights come on with brightness and colour temperature for the time of day – bright and neutral by day, warm in the evening and a soft 10 % night light between 23:00 and 06:00 – amber on colour bulbs by default (red or warm white if you like, set in the panel), the warmest white on the rest. On a grey day, rooms without a light sensor get a little brighter and cooler light while the sun is up. They go off when every sensor in the room has been clear for a while (hallway 2 min, bathroom 10, kitchen 10, living room 20, bedroom 5, other 10) – also a light you switched on or changed by hand. A lamp can have its own time (the table lamp at once, the sofa after 30 min). A sensor that is unavailable never counts as clear.
- **Only when it's dark**: if the room has a light sensor, lights only come on below the threshold, and the darker the room, the brighter the light. Brightness stays put while the lights are on; only the colour temperature slowly follows the clock. Glow Pilot learns how much its lamps add to the sensor and switches its own lights off when daylight alone has been enough for 10 minutes.
- **Living rooms by hand**: motion doesn't switch the lights on in a living room unless one of your automations already did, and then only the lights that automation switches on; lights that are on still go off when the room is empty.
- **No power, no fuss**: lights that are unavailable (switched off at the wall) are skipped.
- **Respects your hands**: change a light yourself and Glow Pilot leaves it alone for 30 minutes. Switch it off and it stays off until the room has been empty. Glow Pilot only switches off lights it switched on itself.
- **Bedrooms stay dark at night**: no automatic light in bedrooms and kids rooms at night (23:00–06:00, or the night your own automations use for the room).
- **Learns from your automations**: it reads your existing light automations (it never changes or disables them) and keeps what you chose – which sensors, how long, a "max 65 %" cap, the lux limit, day and night brightness, a short dim before switching off, and "stay on while the humidity is high".

## Shadow mode first

Every room starts in shadow mode: Glow Pilot decides and shows what it would do, but doesn't touch the lights. After each motion it reads what your own automations actually did 5 seconds later and shows both side by side on the room's last-decision sensor (the last 20 are kept). Then turn on the room's switch to let Glow Pilot take over – one room at a time.

## Moods

![Moods in one row on a compact card](images/card-compact.png)

There are seven moods: **Cosy**, **Film**, **Dinner**, **Christmas**, **Bright**, **Night** and **Automatic**. Each room offers the ones that fit it: a hallway or a bathroom gets Automatic, Bright and Night, Film shows up only in a room with a TV (and follows by itself when a TV is added or taken away), and Christmas only in December. Show or hide any mood per room in the panel. Automatic lets the light outside decide: the room's light sensor, else the sun and the clouds set the brightness and colour, it keeps following gently while it's chosen, and at night it turns into the night light. Each light gets what it can show: a plug just switches on, a dimmable bulb gets the brightness, a white-tunable bulb also the colour temperature (within its own range) and a colour bulb the mood's colours – Film puts dim blue and purple accents on colour lights and a warm low light everywhere else, Christmas alternates red, green and warm across the colour lights.

A mood is for all the lamps in the room with one tap. Tap a lamp first to give just that one a mood, brightness or colour; after a minute the card is back to all of them.

**Automatic** follows the time of day and, with a light sensor, the daylight: Glow Pilot learns what the lamps themselves add on each room's sensor and takes it off. A lamp you change by hand rests for 30 minutes while the others carry on.

Like how a room looks? Save it as your own mood or into one of the built-in ones (on the card, or with `glow_pilot.save_mood`) and bring it back any time.

While a room is in a mood, Glow Pilot leaves it as it is: motion keeps the lights on but doesn't change them, and the colour temperature doesn't follow the clock. The lights still go off when the room has been empty for a while – except Film and Cosy while the TV in the room is playing. Change a light yourself and the mood ends.

Moods work in shadow mode too: you asked for them, so Glow Pilot does it.

## Signal lights

Each room with a colour light gets a signal lamp – a table or floor lamp if there is one, never a ceiling group if it can help it. It shows two things, found by themselves:

- **The electricity price** from Energy Pilot: a clear blue colour when power is cheap, a red one when it's dear, and back to the normal (or mood) colour when the price is in between. Only while someone is in the room (motion in the last 15 minutes), only when the lamp is already on, never during Film or Night and never between 23:00 and 06:00.
- **A machine that's done**, from Appliance Watch: the lamp pulses 3 times – green for a washer or dishwasher, purple for a dryer – and then looks exactly as before. If nobody is in the room, it waits up to 2 hours and shows it once someone comes in. Not between 23:00 and 06:00 and not during Film.

In shadow mode the signals are only written to the room's last-decision sensor. Turn on `switch.glow_pilot_<area>_signals` to let them run while the rest of the room stays in shadow. Want another lamp? Use `glow_pilot.set_signal_lamp`.

## Buttons and remotes

Glow Pilot finds your buttons and remotes by itself: Matter, Hue and Zigbee2MQTT event entities, ZHA and Hue button events, and Zigbee2MQTT action sensors and topics. Every remote drives the lights your own button automation for it uses – per button or per wheel zone – and otherwise the lights in its room.

- **Press**: on or off (on with the brightness for the time of day). Two-button remotes: one for on, one for off, as you had it.
- **Double press**: Cosy → Film → Dinner → Bright.
- **Hold**: dims up or down step by step until you let go.
- **Turn** (a wheel or dial): brightness up or down per click.

Only lights that can dim are dimmed. Remotes you use for something else (thermostat keys, scripts) are left alone. Buttons work in control mode; in shadow mode they are only logged until you turn on `switch.glow_pilot_<area>_buttons`. While your own automation for a button is still on, Glow Pilot leaves that button to it – switch yours off when you're happy.

## Routines

All of them follow the room's mode: they act in control mode and are only logged in shadow mode.

- **TV evening**: the TV in a room comes on in the evening (after sunset or 17:00) and the room goes to Film – with the lights and levels your own TV automation uses. 2 minutes after the TV goes off the room goes back to how it was. A mood you set less than 30 minutes ago is left alone.
- **Good night**: learned from your own good-night routine – the same time, the same slow dim, then off. Skipped when nobody is home. Switch it off or move it in the panel or with `glow_pilot.set_bedtime` – Friday and Saturday can have a later time of their own.
- **Evening light**: from a time of day motion gives a dim colour – red 1 % for the children from 19:00 – and the room can go dark at a set time (21:00 on weekdays, 22:00 at the weekend). Learned from your own automation, or switched on per room in the panel or with `glow_pilot.set_evening`.
- **Wake-up light**: off until you set it with `glow_pilot.set_wakeup`. A 20-minute sunrise from 1 % warm to normal light.
- **Away**: when nobody is home after sunset, a light in the living room or kitchen comes on for 20–60 minutes now and then, until 23:30. It stops the moment someone comes home. Turn off `switch.glow_pilot_away_lights` if you don't want it.

## Smoke alarm light

When a smoke alarm goes off every light in the house goes 100 % cold white – blinking a few times first if your own alarm automation blinks – and when the alarm stops every light goes back to how it was (on, off, brightness and colour). This works in **every** mode, shadow mode too, because it is about safety. Turn off `switch.glow_pilot_smoke_alarm_light` if you don't want it.

## Rooms and night

The room type comes from the area name. Someone's room ("Anders værelse"), a room named after the people living in the house, or a room with a good-night routine counts as a bedroom: no automatic light at night. The night is 23:00–06:00 unless your own automations use another time for the room – weekdays and the weekend each their own when your automations tell them apart (`now().weekday() < 5 …`). The weekend's start counts on Friday and Saturday evening, its end on Saturday and Sunday morning. Change either with `glow_pilot.set_room_type` and `glow_pilot.set_night`.

## Assist

Every room gets a scene per mood, named after the mood ("Hygge", "Film" …) and placed in the room, so "aktivér hygge i stuen" works. Glow Pilot also teaches Assist a few sentences of its own, no AI needed: "hygge i stuen", "aktivér film i stuen", "sæt stuen på middag", "cosy in the living room".

## Sidebar panel

Admins get a **Glow Pilot** panel in the sidebar – phone first, two columns on a wide screen, in Danish or English:

- **Rooms**: every room with its mode, mood and lights on. Tap a room to switch control or shadow mode, its buttons and signals, set the room type, the night, the signal lamp and which moods the room offers, and what each light can do. Its **Settings** card shows the values Glow Pilot uses – learned from your automations, else its defaults – and lets you change them: off after, the lux threshold, max, day, lowest and night brightness, the dim before off, the humidity hold and which lights motion switches on. Your own values win; ↺ takes one back to learned or default. Changes save by themselves. The night for the whole house is on top; lights without a room are listed at the bottom, with a link to the areas.
- **Buttons**: press a button or remote and it lights up; choose per button what press, double press, hold and turn do (on/off, next mood, a mood, all off, brighter/darker, warmer/cooler) and which room it works in.
- **Moods**: the built-in moods with their colours, and your own moods per room – rename or delete them.
- **Routines**: the wake-up light per room, the good-night fade it learned (switch it off or move it, a weekend time), the evening light, the away lights and the smoke alarm light.
- **Switch-over**: your own light automations, what Glow Pilot learned from each and whether it covers them. Turn one off or on, or switch a whole room over – control mode, and the automations it now covers are turned off after you confirm. Glow Pilot never deletes an automation.
- **Log**: the last 20 shadow comparisons per room, each marked agree or differ (brightness within 10 %, colour temperature within 400 K), and the agreement per room – to help you pick the next room to switch over.

## Dashboard cards

![Every room at a glance: its mood and a switch](images/card-overview.png)

The cards are added by themselves – no resource to set up. Find them in the card picker as *Glow Pilot room* and *Glow Pilot rooms*.

```yaml
type: custom:glow-pilot-card
area: living_room   # area id or name
compact: false      # true: just the mood buttons in a row, for a wall tablet
```

```yaml
type: custom:glow-pilot-overview-card
```

The room card shows on/off, brightness and warmth sliders, the mood buttons and "save mood", plus whether Glow Pilot runs the room or only watches. The sliders and the switch count as your own change: Glow Pilot leaves those lights alone for 30 minutes.

## Actions

- `glow_pilot.set_mood` – `area_id` and `mood` (e.g. `cosy`, `Hygge` or a mood you saved)
- `glow_pilot.save_mood` – `area_id` and `name`: saves how the room's lights look now
- `glow_pilot.delete_mood` – `area_id` and `mood`: deletes one of your own moods
- `glow_pilot.rename_mood` – `area_id`, `mood` and `name`: gives one of your own moods another name
- `glow_pilot.set_signal_lamp` – `area_id` and `entity_id`: the room's signal lamp (leave `entity_id` out to let Glow Pilot pick again)
- `glow_pilot.set_wakeup` – `area_id`, `time` (e.g. `06:30`) and `days` (`mon` … `sun`): the wake-up light; leave out `time` to switch it off
- `glow_pilot.set_bedtime` – `area_id`, `enabled` and/or `start` (e.g. `22:00`): switches the learned good-night fade off or on or moves it (it keeps its length); an empty `start` goes back to the learned time
- `glow_pilot.set_mood_shown` – `area_id`, `mood` and `shown` (`true`/`false`): shows or hides a built-in mood in a room; leave out `shown` to let Glow Pilot decide from the room again
- `glow_pilot.set_room_type` – `area_id` and `type` (`hallway`, `bathroom`, `living`, `kitchen`, `bedroom`, `kids`, `other` or `auto`)
- `glow_pilot.set_night` – `start` and `end` (and `weekend_start`, `weekend_end` for the weekend), with `area_id` for one room or without for the whole house; leave out both to go back to what was learned
- `glow_pilot.set_evening` – `area_id` plus any of `enabled`, `start`, `weekend_start`, `colour` (`amber`, `red`, `warm`), `pct`, `off`, `weekend_off`; `reset: true` goes back to what was learned
- `glow_pilot.set_night_colour` – `colour`: `amber` (default), `red` or `warm` – the night light on bulbs that can show colours
- `glow_pilot.set_room_values` – `area_id` plus any of `timeout_min`, `max_pct`, `day_pct`, `night_pct`, `min_pct` (lowest brightness outside the night), `lux_below`, `warn` (dim before off), `humidity_hold_above` (`0` or `off`: no hold), `auto_on_lights` and `light_timeouts` (`{light: minutes}`, a lamp's own off time): your own values for the room, ahead of what was learned and the defaults. A value of `null` goes back to learned or default
- `glow_pilot.reset_room_values` – `area_id`: forgets all your own values for the room

## Entities

- `switch.glow_pilot_<area>` – on: Glow Pilot controls the room; off: shadow mode. Attributes show the room type (and where it came from), the night window, sensors, timeout and caps it uses, the signal lamp, the TV, the good-night fade and the wake-up light.
- `switch.glow_pilot_<area>_signals` – on: the signal lamp shows price and finished machines even in shadow mode (rooms with a colour light only).
- `switch.glow_pilot_<area>_buttons` – on: the room's buttons and remotes work through Glow Pilot even in shadow mode (rooms with a remote only).
- `switch.glow_pilot_smoke_alarm_light` – on (default): a smoke alarm turns every light on, in every mode.
- `switch.glow_pilot_away_lights` – on (default): the away lights while nobody is home.
- `scene.glow_pilot_<area>_<mood>` – one per room and mood, for Assist, dashboards and automations.
- `select.glow_pilot_<area>_mood` – the room's mood. Pick one to apply it; "–" when no mood is active. Use it in automations, scripts and dashboards like any select.
- `sensor.glow_pilot_<area>_last_decision` – what it did (or would do) last, with time, trigger, lights and reason.
- `sensor.glow_pilot_status` – rooms, lights, sensors, held lights and lights without an area.
- `sensor.glow_pilot_import` – which automations it can take over, what it learned from each, which it can't cover, and which the signal lights, buttons, TV, good-night fade and smoke alarm light cover.

## Install

1. HACS → Custom repositories → add this repository as an *Integration*.
2. Install **Glow Pilot** and restart Home Assistant.
3. Settings → Devices & services → Add integration → **Glow Pilot**. That's it.
