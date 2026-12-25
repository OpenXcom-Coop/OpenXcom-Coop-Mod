"""Clicks and keys on the screens of one machine, as a player makes them.

Every function takes the machine (`gc`) and acts on its top screen. A popup window hides its controls while it opens, so
each click waits until the control it aims at is shown."""

import time

SCALE = 2   # the harness window is 640x400, a screen is 320x200
KEY_GIVE_UNIT = 258   # SDLK_KP2, the default "Give Unit to Teammate" key
REFUSAL = "Only the owner of this base can change this craft."


def poll(fn, timeout=15.0, interval=0.1):
    """fn()'s first truthy value, or its last value after `timeout` (the row gives the verdict)."""
    deadline = time.time() + timeout
    while True:
        value = fn()
        if value or time.time() >= deadline:
            return value
        time.sleep(interval)


def stack(gc):
    return [s.replace("class OpenXcom::", "") for s in gc.ok({"cmd": "get_state"})["states"]]


def top(gc):
    return (stack(gc) or [""])[-1]


def widgets(gc):
    out = gc.ok({"cmd": "list_widgets"})["widgets"]
    for w in out:
        w["type"] = w["type"].replace("class OpenXcom::", "")
    return out


def texts(gc):
    """The captions the top screen shows."""
    return [w["text"] for w in widgets(gc) if w.get("text") and w["visible"]]


def wait_top(gc, name, timeout=15.0):
    assert poll(lambda: top(gc) == name, timeout), f"{gc.name}: {name} did not open, the stack is {stack(gc)}"


def shown(gc, pick, nth=0, timeout=10.0):
    """The nth control `pick` accepts that is visible and not hidden, or None after `timeout`."""
    def found():
        fits = [w for w in widgets(gc) if w["visible"] and w["hidden"] is False and pick(w)]
        return fits[nth] if len(fits) > nth else None
    return poll(found, timeout)


def click_at(gc, x, y, button="left"):
    """A click at a point of the 320x200 screen."""
    gc.ok({"cmd": "inject_input", "kind": "click", "x": int(x * SCALE), "y": int(y * SCALE), "button": button})
    time.sleep(0.25)   # the press and the release are read on the next frames


def click(gc, pick, nth=0, button="left", dx=None, dy=None):
    """Click the nth shown control `pick` accepts, at its middle or at (dx, dy) from its corner."""
    w = shown(gc, pick, nth)
    assert w, f"{gc.name}: no such control on {top(gc)}: {[(e['type'], e.get('text')) for e in widgets(gc)]}"
    click_at(gc, w["x"] + (w["w"] / 2 if dx is None else dx), w["y"] + (w["h"] / 2 if dy is None else dy), button)
    return w


def button(caption):
    """Accepts the button with that caption, in any letter case."""
    return lambda w: w["type"] == "TextButton" and (w.get("text") or "").lower() == caption.lower()


def kind(name):
    """Accepts the controls of that class."""
    return lambda w: w["type"] == name


def press(gc, key, unicode=0):
    gc.ok({"cmd": "inject_input", "kind": "key", "key": key, "unicode": unicode})
    time.sleep(0.05)


def type_text(gc, text, clear=30):
    """Empty the text field that has the focus and type `text` into it."""
    for _ in range(clear):
        press(gc, 8)   # SDLK_BACKSPACE
    for ch in text:
        press(gc, ord(ch.lower()), ord(ch))


def close_notice(gc):
    """Close the notice on top and return what it said (None when no notice is on top)."""
    if top(gc) != "CoopState":
        return None
    said = " ".join(texts(gc))
    gc.ok({"cmd": "coop_dialog_back"})
    poll(lambda: top(gc) != "CoopState", 5)
    return said


def close_to_geoscape(gc):
    for _ in range(8):
        if top(gc) == "GeoscapeState":
            return
        if close_notice(gc) is None:
            gc.cmd({"cmd": "dismiss_popup"})
            time.sleep(0.15)
    raise AssertionError(f"{gc.name}: not back on the globe: {stack(gc)}")
