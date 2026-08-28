# Opentrons ODD helper library (robot-agnostic).
#
# Designed to be *prepended* to a browser-use heredoc so the browser globals
# (cdp, js, click_at_xy, press_key, capture_screenshot, page_info) are in scope:
#
#   BU_CDP_URL=http://<ROBOT_IP>:9223 browser-use < <(cat \
#     ~/.claude/skills/opentrons-odd/scripts/odd_helpers.py - <<'PY'
#   show(); tap("Settings"); print(route())
#   PY
#   )
#
# Everything is a coordinate tap. Locate elements via the accessibility tree,
# convert to a box center, click, then verify.

import os, time

SHOTS = os.environ.get("ODD_SHOTS", "/tmp/odd-shots")
os.makedirs(SHOTS, exist_ok=True)

INTERACTIVE_ROLES = {
    "button", "link", "tab", "checkbox", "switch", "menuitem", "radio",
    "textbox", "combobox", "slider", "searchbox", "menuitemcheckbox",
    "menuitemradio",
}

# Names that trigger hardware motion, a run, a reboot, or a network change.
# is_dangerous() flags these so a navigation task doesn't tap them by accident.
DANGEROUS = [
    "run again", "start setup", "play", "resume", "home gantry", "recalibrate",
    "calibrate", "drop tips", "detach", "attach", "restart robot",
    "clear data and restart", "disconnect", "forget", "join other network",
    "connect",  # Wi-Fi connect — drops the link you're driving over
]


def _val(node, key):
    try:
        return node.get(key, {}).get("value", "") or ""
    except Exception:
        return ""


def ax_nodes():
    return cdp("Accessibility.getFullAXTree")["nodes"]


def center(backend_id):
    """Visual-viewport center (px) of a node, or None if not laid out."""
    try:
        q = cdp("DOM.getBoxModel", backendNodeId=backend_id)["model"]["content"]
        return (sum(q[0::2]) / 4.0, sum(q[1::2]) / 4.0)
    except Exception:
        return None


def elements(interactive_only=True, include_offscreen=False):
    """List of {role, name, bid, xy} for elements on the current screen."""
    out = []
    for n in ax_nodes():
        role = _val(n, "role")
        name = _val(n, "name")
        bid = n.get("backendDOMNodeId")
        if bid is None:
            continue
        if interactive_only and role not in INTERACTIVE_ROLES:
            continue
        xy = center(bid)
        on = xy is not None and 0 <= xy[1] <= 600 and 0 <= xy[0] <= 1024
        if not include_offscreen and xy is not None and not on:
            # keep off-screen items only when explicitly asked; they need a scroll
            pass
        out.append({"role": role, "name": name, "bid": bid, "xy": xy, "onscreen": on})
    return out


def route():
    return js("location.hash")


def show(shot=None, interactive_only=True):
    """Print current route + interactive elements. Optionally screenshot."""
    if shot:
        path = shot if os.path.isabs(shot) else os.path.join(SHOTS, shot)
        capture_screenshot(path)
        print("SHOT:", path)
    print("ROUTE:", route())
    for e in elements(interactive_only=interactive_only, include_offscreen=True):
        xy = e["xy"]
        cc = f"({xy[0]:.0f},{xy[1]:.0f})" if xy else "(offscreen?)"
        flag = "" if e["onscreen"] else " [needs-scroll]"
        print(f"  {e['role']:9s} {cc:>13s}{flag} | {e['name'][:60]!r}")


def find(name, role=None, exact=False, onscreen_only=True):
    """Best interactive element whose accessible name matches `name` (fuzzy)."""
    want = name.lower()
    best = None
    for e in elements(interactive_only=True, include_offscreen=True):
        if role and e["role"] != role:
            continue
        if onscreen_only and not e["onscreen"]:
            continue
        nm = e["name"].lower()
        if exact:
            ok = nm == want
        else:
            ok = want in nm or nm.startswith(want)
        if ok:
            # prefer the shortest name (most specific control)
            if best is None or len(e["name"]) < len(best["name"]):
                best = e
    return best


def is_dangerous(name):
    n = (name or "").lower()
    return any(d in n for d in DANGEROUS)


def tap_xy(x, y, settle=0.8):
    click_at_xy(x, y)
    time.sleep(settle)


def tap(name, role=None, exact=False, allow_dangerous=False, settle=0.8):
    """Find an element by name and tap its center. Refuses DANGEROUS names
    unless allow_dangerous=True. Returns the element dict (or None)."""
    e = find(name, role=role, exact=exact)
    if e is None:
        print(f"tap: NOT FOUND {name!r} (try scroll_to first, or show())")
        return None
    if is_dangerous(e["name"]) and not allow_dangerous:
        print(f"tap: REFUSED dangerous action {e['name']!r} "
              f"(pass allow_dangerous=True to override)")
        return None
    x, y = e["xy"]
    tap_xy(x, y, settle=settle)
    return e


def wait_route(substr, timeout=6.0):
    """Wait until location.hash contains substr. Returns True/False."""
    end = time.time() + timeout
    while time.time() < end:
        if substr in route():
            return True
        time.sleep(0.25)
    return False


# --- scrolling (inner container, not the window) -------------------------------

_CONTAINER = "document.querySelector('[class*=OnDeviceDisplayApp]')"


def _container():
    return f"({_CONTAINER}||document.scrollingElement)"


def scroll_top(px):
    js(f"{_container()}.scrollTop={int(px)}")
    time.sleep(0.4)


def scroll_by(dy):
    js(f"{_container()}.scrollTop += {int(dy)}")
    time.sleep(0.4)


def scroll_to(name, max_steps=15, step=280):
    """Scroll the ODD container until an element named `name` is on-screen.
    Returns the element dict once visible, else None."""
    scroll_top(0)
    for _ in range(max_steps):
        e = find(name, onscreen_only=True)
        if e:
            return e
        # is it below the fold?
        off = find(name, onscreen_only=False)
        if off is None:
            return None
        scroll_by(step)
    return find(name, onscreen_only=True)


# --- on-screen keyboard --------------------------------------------------------

def field_value():
    return js("(document.querySelector('input,textarea')||{}).value")


def _key(label):
    """Tap a single on-screen key by its exact label if visible."""
    e = find(label, role="button", exact=True)
    if e is None:
        return False
    x, y = e["xy"]
    click_at_xy(x, y)
    time.sleep(0.12)
    return True


def keyboard_type(text, verify=True):
    """Type `text` by tapping the ODD on-screen keyboard. Handles the numeric
    layer via the '123'/'ABC' toggles. Returns the resulting field value.
    NOTE: synthetic typing does NOT work on the ODD — this is the only way."""
    layer = "abc"
    for ch in text:
        if ch == " ":
            if not (_key("space") or _key(" ")):
                print("keyboard_type: no space key on this keyboard")
            continue
        need_num = not ch.isalpha()
        if need_num and layer == "abc":
            _key("123"); layer = "123"
        elif (not need_num) and layer == "123":
            _key("ABC"); layer = "abc"
        low = ch.lower()
        if not _key(low) and not _key(ch):
            print(f"keyboard_type: key {ch!r} not found on current layer")
    return field_value() if verify else None


def backspace(n=1):
    for _ in range(n):
        _key("del")


# --- menus / popovers ----------------------------------------------------------

def open_overflow():
    """Tap the 3-dot overflow menu (top-right on main screens)."""
    e = find("overflow menu")
    if e is None:
        # fall back to the top-right corner where it lives
        tap_xy(975, 56)
        return
    tap_xy(*e["xy"])


def dismiss_popover():
    """Close an open popover/menu by tapping an empty backdrop area."""
    tap_xy(30, 300, settle=0.4)
    press_key("Escape")
    time.sleep(0.2)


# --- convenience navigation ----------------------------------------------------

def go_home():
    """Return to the home dashboard from anywhere (back out of details first)."""
    for _ in range(4):
        if find("Protocols", role="link"):  # on a main screen with the nav bar
            break
        b = find("", role="button")  # top-left back chevron
        tap_xy(60, 62, settle=0.6)
    tap_xy(89, 62)  # robot-name link -> #/dashboard
    return wait_route("dashboard")
