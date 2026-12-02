# ODD screen map (robot-agnostic)

Hash-routed. `route()` returns the current `#/...`. Coordinates below are
typical for the 1024×600 display and are stable across robots, but always
re-derive from the AX tree (`show()`) rather than hard-coding — content shifts
with data.

## Global top nav bar
Persistent on the main screens (home, Protocols, Instruments, Settings).
Left→right at y≈55–62:

| Element            | ~xy        | Goes to |
|--------------------|-----------|---------|
| Robot-name link    | (89,62)   | `#/dashboard` (home) |
| Wi-Fi status icon  | (190,54)  | network status (indicator) |
| Protocols          | (314,62)  | `#/protocols` |
| Instruments        | (509,62)  | `#/instruments` |
| Settings           | (696,62)  | `#/robot-settings` |
| Overflow (3-dot)   | (975,56)  | popover menu (below) |

Detail/wizard screens **omit** this bar; they show a **back chevron top-left
(~60,60)** and often a confirm/action button top-right.

## Home dashboard — `#/dashboard`
- "Run again" horizontally-scrollable carousel of recent-protocol cards
  ("Ready to run" / "Completed X ago"). Tapping a card opens that protocol/run.

## Overflow popover (from any main screen)
- **Home gantry** — homes robot axes (MOVES hardware)
- **Restart robot** — reboots (DROPS the CDP connection)
- **Deck configuration** — opens the deck-config editor
- **Lights on/off** — toggles deck illumination (harmless, reversible)
- Dismiss by tapping the backdrop / `dismiss_popover()`.

## Protocols — `#/protocols`
- Sortable column headers: Protocol Name / Last Run / Date Added (tap to sort).
- One row per protocol → opens Protocol detail.
- Floating **Quick transfer** button (creates a quick liquid-transfer; leads
  toward a run — treat as run-adjacent).
- Overflow menu top-right.

### Protocol detail — `#/protocols/<id>`
- Back chevron (60,82); status pill; protocol name; **Start setup** top-right
  (→ run setup / Play — avoid when only navigating).
- Tab bar (y≈200): **Summary / Parameters / Hardware / Labware / Liquids / Deck**
  — all read-only info views (selected tab highlighted).
  - Parameters: runtime-parameter widgets (dropdowns / steppers / toggles) or
    "No parameters specified".
  - Hardware: table of Location → Hardware.
  - Deck: visual deck map (slot grid rows A–D × columns 1–3 with labware).
- Footer: **Pin protocol** (pins to top of list) / **Delete protocol**.

## Instruments — `#/instruments`
- One card per mount: pipette mounts and the gripper "Extension Mount"
  ("Empty" when nothing attached). Tap a card → instrument detail.

### Instrument detail — `#/instruments/<mount>`
- Header: instrument-name button (~255,56) = back; overflow (~960,56).
- Read-only info: Last Calibrated / Firmware Version / Serial Number.
- **Detach** button (launches detach wizard — MOVES hardware).
- Overflow: **Recalibrate**, **Drop tips** (both MOVE hardware).
- An empty mount offers an **Attach** flow instead.

## Settings — `#/robot-settings`
Vertically-scrollable list of row-cards (icon + title + current value + `>`).
Typical rows (data-dependent; Developer-Tools flags appear only when that
toggle is On):
Network Settings · Robot Name · Robot System Version · Language · Status LEDs
(toggle) · Touchscreen Sleep · Touchscreen Brightness · Camera Preferences ·
Privacy · Recovery Mode (toggle) · Device Reset · Home Gantry on Restart
(toggle) · Disable Stacker Sensors (toggle) · Update Channel · Developer Tools
(toggle) → [Poll network/MQTT, Protocol Stats, Display Notes During Run,
Protocol Timeline, App Labware Creator, React Query Devtools, React Scan, QT
Protocol Contents Logging].

Notable sub-pages:
- **Robot Name** → `#/robot-settings/rename-robot`: on-screen keyboard + Confirm.
- **Touchscreen Brightness**: `−` / segmented bars / `+` stepper.
- **Network Settings**: Wi-Fi + Ethernet rows → SSID list → password keyboard →
  Connect. **Do not change Wi-Fi while driving over the network.**
- **Device Reset**: selectable option cards + disabled "Clear data and restart
  robot" (destructive; needs a selection to enable).

## Run screens
- **Run summary** — `#/runs/<id>/summary`: status header, Run/Duration/Start/End
  chips, and **Return to dashboard** / **Run again** (Play) / **View error
  details**.
- An in-progress run has its own control screen (Play/Pause/Cancel, current
  step) — out of scope for pure navigation; do not start one.
