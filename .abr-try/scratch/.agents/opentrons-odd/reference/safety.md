# ODD safety guide

The ODD drives a **physical robot**. Taps can move a gantry, pick up/expel
liquid, reboot the device, or reconfigure the network you're connected through.
When the task is navigation or inspection, stay clear of the actions below.
`is_dangerous(name)` flags these, and `tap()` refuses them unless you pass
`allow_dangerous=True`.

## Never tap while only navigating

### Starts a run / moves hardware
- **Run again** (run summary / home cards) — replays a protocol.
- **Start setup** (protocol detail) — enters run setup and leads to **Play**.
- **Play / Resume** — starts/continues motion.
- **Home gantry** (nav overflow) — moves all axes.
- **Recalibrate / Calibrate** (instrument overflow / wizards) — motion wizard.
- **Drop tips** (instrument overflow) — actuates the pipette.
- **Detach / Attach** (instrument detail) — motion wizard, expects a human.
- **Quick transfer** — builds a transfer that leads to a run.

### Drops your connection
- **Restart robot** (nav overflow) — reboots; CDP endpoint goes away.
- **Wi-Fi**: connecting to / disconnecting / forgetting a network. You are
  driving over the robot's network — changing it can strand the robot at a new
  IP or take it offline. Leave Wi-Fi alone unless that IS the task and you have
  another way back in.

### Destructive / irreversible
- **Clear data and restart robot** and every **Device Reset** option — wipes
  calibration/offsets/history/settings and reboots. "Resets cannot be undone."

## Generally safe (reversible, no motion)
- Navigating between Protocols / Instruments / Settings and back.
- Reading protocol detail tabs, instrument info, settings values.
- **Lights on/off**, **Status LEDs** toggle.
- **Touchscreen Brightness / Sleep** steppers/selections.
- Opening the on-screen keyboard and typing — as long as you **do not press
  Confirm/Save** (and thus don't commit a rename, etc.).
- Opening (not confirming) a menu, wizard first-screen, or Device Reset list,
  then backing out.

## If the user explicitly wants a hardware action
1. Confirm intent and the exact target.
2. Make sure a person has cleared the deck / it's safe for the robot to move.
3. Proceed with `allow_dangerous=True`, and narrate each step.
4. Verify the resulting screen/state before and after.

## Leave-it-tidy
When done, return to a neutral screen with `go_home()` (`#/dashboard`) so the
next operator finds the ODD in a predictable state.
