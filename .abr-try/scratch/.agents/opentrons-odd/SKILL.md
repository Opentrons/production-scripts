---
name: opentrons-odd
description: >-
  Navigate and operate the Opentrons On-Device Display (ODD) — the touchscreen
  UI running on Opentrons Flex / OT robots — over a Chrome DevTools (CDP)
  connection. Use whenever asked to drive a robot's on-device touchscreen: tap
  buttons, read the current screen, move between Protocols / Instruments /
  Settings, inspect a protocol or instrument, change a setting, or type into a
  field. Robot-agnostic — covers the navigation model, screen map, the
  tap-by-accessibility-coordinate interaction loop, scrolling inside the ODD
  container, the on-screen keyboard (synthetic typing does NOT work), and which
  actions move hardware or drop the connection. Pairs with the `browser-use`
  skill, which provides the CDP session.
---

# Operating the Opentrons ODD (On-Device Display)

The ODD is the touchscreen app on an Opentrons robot: an Electron/Chromium app
(1024×600), a hash-routed React SPA served from
`file:///opt/opentrons-app/.../index.html#/<route>`. You drive it exactly like a
physical finger — **every interaction is a coordinate tap.** There is no mouse
hover and no physical keyboard.

This skill is robot-agnostic: routes, widgets, and the interaction model are the
same on any Flex/OT robot regardless of which pipettes, modules, or protocols
are installed.

## 1. Connect (via the browser-use skill)

The ODD exposes a CDP endpoint (default port **9223**). Point the browser-use
daemon at it with the `BU_CDP_URL` env var — no local Chrome involved:

```bash
# Confirm it's reachable and grab the page target
curl -s http://<ROBOT_IP>:9223/json/list

# Attach and inspect
BU_CDP_URL=http://<ROBOT_IP>:9223 browser-use <<'PY'
print(page_info())          # {'url': '...#/dashboard', 'w':1024,'h':600,...}
PY
```

Every command below runs inside `BU_CDP_URL=http://<ROBOT_IP>:9223 browser-use <<'PY' ... PY`.
The browser-use globals `cdp`, `js`, `click_at_xy`, `press_key`,
`capture_screenshot`, `page_info` are pre-imported.

## 2. The core interaction loop

Prefer the **accessibility tree**, not screenshots, to locate elements:

1. Read interactive nodes: role + name + `backendDOMNodeId` from
   `cdp("Accessibility.getFullAXTree")["nodes"]`.
2. Convert a node to its center via `DOM.getBoxModel`.
3. `click_at_xy(x, y)`.
4. **Verify** with a targeted `js(...)` / `location.hash` / re-dump — never assume
   a tap worked.

`scripts/odd_helpers.py` packages this loop. Prepend it to your command with a
heredoc `cat` so the helpers are defined before your steps:

```bash
BU_CDP_URL=http://<ROBOT_IP>:9223 browser-use < <(cat \
  ~/.claude/skills/opentrons-odd/scripts/odd_helpers.py - <<'PY'
show()                       # dump interactive elements + current route
tap("Instruments")           # tap by (fuzzy) accessible name
print(route())               # '#/instruments'
PY
)
```

Key helpers (see the file for the full list):
`show()`, `elements()`, `find(name)`, `tap(name)`, `tap_xy(x,y)`, `route()`,
`wait_route(substr)`, `scroll_to(name)`, `scroll_by(dy)`, `keyboard_type(text)`,
`open_overflow()`, `dismiss_popover()`, `is_dangerous(name)`.

## 3. Navigation model

- **Top nav bar** (persistent on main screens, y≈55): `[robot-name]`(→home) ·
  Wi-Fi icon · **Protocols** · **Instruments** · **Settings** · 3-dot overflow.
- **Detail / wizard screens have NO top nav** — they use a **back chevron at the
  top-left (~60,60)** and sometimes a confirm/action button top-right. If a nav
  tap "does nothing," you're probably on a detail screen: back out first.
- Routes: `#/dashboard` (home), `#/protocols`, `#/protocols/<id>`,
  `#/instruments`, `#/instruments/<mount>`, `#/robot-settings`,
  `#/robot-settings/<subpage>`, `#/runs/<id>/summary`.

Full screen-by-screen map: `reference/screen-map.md`.

## 4. Interaction patterns (widgets)

Recurring, robot-agnostic widgets — full catalog with coordinates in
`reference/interaction-patterns.md`:

- **Row-cards with a `>` chevron** → open a sub-page (tap anywhere on the row).
- **Inline On/Off toggles** — the row's current state is shown as text ("On"/"Off").
- **3-dot overflow popover** → action list; dismiss by tapping the backdrop.
- **Back chevron top-left** = cancel/close; **action button top-right** = confirm.
- **On-screen keyboard** for ALL text entry — see the critical note below.
- **Stepper**: `−` … segmented bars … `+` for numeric levels (e.g. brightness).
- **Selectable option cards / checkbox lists** (e.g. Device Reset).
- **Horizontal carousels** (home "Run again" cards).

### CRITICAL: text entry
Synthetic typing — CDP `type_text`, `Input.insertText`, dispatched key events —
**does NOT populate ODD fields.** Inputs are custom controlled React components
that only respond to taps on the app's own on-screen keyboard. To enter text you
must **tap the on-screen keys** at their coordinates (`keyboard_type()` does
this: q–p / a–l / z–m rows, `123` toggles the numeric layer, `ABC` toggles back,
`del` = backspace). Always verify with
`js("document.querySelector('input').value")`.

## 5. Scrolling
Content scrolls inside an inner container `div[class*=OnDeviceDisplayApp]`, **not
the window** (`window.scrollY` stays 0). Set that element's `.scrollTop` (or use
`scroll_by` / `scroll_to`). AX box-model coordinates are visual-viewport-relative
and update after scrolling, so **re-dump after scrolling** to get fresh tap
coordinates; a row with a negative or >600 y is off-screen.

## 6. Safety — read before you tap
When the goal is *navigation / inspection*, do not trigger actions that move
hardware, start a run, or drop your connection. Full list + rationale in
`reference/safety.md`. Never-tap-unless-explicitly-asked highlights:

- **Start a run / motion**: "Run again", "Start setup" (→Play), "Home gantry",
  "Recalibrate", "Drop tips", "Detach", "Attach".
- **Kill the connection**: "Restart robot", any **Wi-Fi** change/disconnect
  (you're driving over that network).
- **Destructive**: "Clear data and restart robot" / any Device Reset confirm.

If the user *does* ask for one of these, confirm intent first, make sure a human
is clear of the robot, then proceed.
