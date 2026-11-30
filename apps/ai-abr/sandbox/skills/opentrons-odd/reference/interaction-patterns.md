# ODD interaction patterns (robot-agnostic widgets)

Everything is a coordinate tap located via the accessibility tree. General
recipe for any control:

```python
e = find("Some Label")          # fuzzy match on accessible name
if not e: e = scroll_to("Some Label")
tap_xy(*e["xy"]); # or tap("Some Label")
# then VERIFY: route(), field_value(), or re-show()
```

## 1. Row-card with `>` chevron
List rows (Settings, Network) are one big button: icon + title + current value +
a right chevron. Tap anywhere on the row to open its sub-page. The current value
is in the accessible name (e.g. `"Language English (US)"`), so you can read
state without opening it.

## 2. Inline On/Off toggle
Some Settings rows toggle in place; the row's accessible name ends in the
current state (`"Status LEDs … On"`). Tap the row to flip it, then re-`show()`
and confirm the text changed. Harmless to toggle Lights/LEDs; think before
toggling behavioral flags.

## 3. Tab bar
Horizontal tabs (Protocol detail: Summary/Parameters/Hardware/Labware/Liquids/
Deck). Tap the tab; the selected one is visually highlighted. Content swaps in
place (route stays the same). All read-only.

## 4. Overflow (3-dot) popover
`open_overflow()` → a floating list of actions. Tap an item, or
`dismiss_popover()` to close (taps backdrop + Escape). Instrument detail and the
main nav each have their own overflow.

## 5. Back / Confirm header
Detail & wizard screens: **back chevron top-left (~60,60)** cancels/goes back;
an optional **action button top-right** (e.g. "Confirm", "Start setup") commits.
When a top-nav tap seems to do nothing, you're on a detail screen — back out
first, then navigate.

## 6. On-screen keyboard  ⚠ the only way to type
Full-screen text page: title, a textbox, helper text, and a soft QWERTY at the
bottom. Layout: `q–p` / `a–l` / `z–m` rows; **`123`** toggles the numeric/symbol
layer; **`ABC`** toggles back; **`del`** = backspace; some keyboards add
`space`, `.`, `@`. Header: back = discard, top-right = Confirm/save.

**Synthetic typing does not work** (`type_text`, `Input.insertText`, key events
all leave the field empty — inputs are custom controlled components). Use
`keyboard_type("newname")`, which taps the keys and switches layers as needed,
then verify with `field_value()`. Do NOT press Confirm unless you intend to save.

```python
tap("Robot Name")                 # opens the keyboard page
backspace(20)                     # clear existing value
keyboard_type("flexbot01")
print(field_value())              # -> 'flexbot01'
# tap("Confirm") only if you actually want to save
```

## 7. Stepper / level adjuster
`−` (left) … segmented level bars … `+` (right), with a back chevron. Tap `+`/`−`
to change; the setting applies live. Used for Touchscreen Brightness and similar.

## 8. Selectable option cards / checkbox list
A list of tappable option cards that select/deselect (Device Reset). A primary
action button stays **disabled until a valid selection is made** and often sits
behind a warning chip ("… cannot be undone"). Read the chip before acting.

## 9. Horizontal carousel
Home "Run again" cards scroll horizontally. To reach off-screen cards, wheel /
drag horizontally over the carousel, or use the AX tree to find the target card
after scrolling.

## 10. Scrolling (see SKILL.md §5)
Vertical content scrolls inside `div[class*=OnDeviceDisplayApp]`, not the window.
Use `scroll_to(name)` / `scroll_by(dy)` / `scroll_top(px)`. Re-derive coordinates
after any scroll — box-model coords are visual-viewport-relative; a y<0 or y>600
means the element is off-screen.

## Verification habits
- After a nav tap: check `route()` (or `wait_route(substr)`).
- After a content tab/toggle: re-`show()` and read the changed state.
- After typing: `field_value()`.
- After anything: a screenshot (`show(shot="step.png")`) when layout/imagery
  matters or the AX tree is ambiguous (canvas, deck map).
