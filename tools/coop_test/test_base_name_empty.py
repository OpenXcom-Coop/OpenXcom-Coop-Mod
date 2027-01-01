"""A base always keeps a name, and a copy of the world that cannot be made is never replaced by an older copy (one Shared
campaign, two games).

  SCREEN  on each machine, on the BASES screen and on BASE INFORMATION: Escape (on the client's BASES screen: Backspace,
          letter by letter) empties the name field, a click outside the field ends the typing. Both machines still hold
          the old name and the field shows it again. Typing a new name afterwards, as fast as the keys can come, still
          renames the base, for both players on both screens.
  ORDER   an order for an empty name, for a name that is not text and for no name at all (shared_cmd from the client)
          is refused by the host: one failed order each, the old name on both machines.
  COPY    the host's base has an empty name (as an older save can hold one) and the host's money changed: the client's
          repair gets the world of now, not the copy made when the campaign began.
  NOCOPY  the host's base has no place on the globe, so the world is not copied (the host's log says so): the client
          gets no world at all, above all not an older one. With the place restored the next repair brings the world of
          now.

Run:  python tools/coop_test/test_base_name_empty.py
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import geo as geoscape
import session
import shared_fixture

SILENT_NO_COMPARE = "changes the money of one game on purpose"

PORTS = (47790, 47791, 47792)
K_ESCAPE, K_RETURN, K_BACKSPACE = 27, 13, 8
STEP_S, GONE_S = 10.0, 3.0
OLD_FUNDS = 1111111  # the client's own money before each repair: neither the host's nor any copy's
OUTSIDE = (250, 30)  # a point of both base screens that is not the name field and does nothing when clicked
REFUSED_LINE = "[coop-shared] streamSharedWorldToClient: no world blob"
FAILS = []


def cell(label, ok, want=None, got=None):
    print(f"{'PASS' if ok else 'FAIL'} {label}" + ("" if ok else f": want {want!r}, got {got!r}"), flush=True)
    if not ok:
        FAILS.append(label)
    return ok


def wait(pred, timeout=STEP_S):
    t0 = time.time()
    while time.time() - t0 < timeout:
        got = pred()
        if got:
            return got
        time.sleep(0.05)
    return None


def geo(gc):
    return gc.ok({"cmd": "geo_state"})


def base_name(gc):
    return geo(gc)["bases"][0]["name"]


def funds(gc):
    return geo(gc)["funds"]


def top(gc):
    return geoscape.top_state(gc).split("::")[-1]


def field(gc):
    for w in gc.ok({"cmd": "list_widgets"})["widgets"]:
        if str(w["type"]).endswith("::TextEdit") and w["visible"] and not w["hidden"]:
            return w
    return {}


def click(gc, x, y):
    gc.ok({"cmd": "inject_input", "kind": "click", "x": round(x * 2), "y": round(y * 2)})


def key(gc, sym, char=0):
    gc.ok({"cmd": "inject_input", "kind": "key", "key": sym, "unicode": char})


def focus_field(gc):
    w = wait(lambda: field(gc))
    click(gc, w["x"] + 8, w["y"] + 8)
    return wait(lambda: field(gc).get("focused"))


def both(js, name, timeout=STEP_S):
    wait(lambda: base_name(js.host) == name and base_name(js.client) == name, timeout)
    return [base_name(js.host), base_name(js.client)]


def empty_name(js, gc, screen, name, backspace=False):
    """the field emptied, then a click outside it: both machines keep `name` and the field shows it again"""
    tag = f"SCREEN {gc.name} {screen}"
    shown = wait(lambda: field(gc).get("editText") == name)
    if not cell(f"{tag} precondition: the field shows the name and takes the keyboard", bool(shown and focus_field(gc)),
                name, field(gc)):
        return
    for _ in range(len(name) if backspace else 1):
        key(gc, *((K_BACKSPACE,) * 2 if backspace else (K_ESCAPE,) * 2))
    emptied = wait(lambda: field(gc).get("editText") == "")
    cell(f"{tag} {'Backspace' if backspace else 'Escape'} empties the field, the typing goes on", bool(emptied) and field(gc).get("focused") is True,
         "empty, focused", field(gc))
    time.sleep(0.5)  # an order would be on both machines by now
    click(gc, *OUTSIDE)
    wait(lambda: field(gc).get("focused") is False)
    wait(lambda: field(gc).get("editText") == name, GONE_S)
    cell(f"{tag} the field shows the old name again", field(gc).get("editText") == name, name, field(gc))
    names = both(js, name, GONE_S)
    cell(f"{tag} both machines keep the name", names == [name, name], [name, name], names)


def rename(js, gc, screen, name):
    focus_field(gc)
    key(gc, K_ESCAPE, K_ESCAPE)
    for ch in name:
        key(gc, ord(ch.lower()), ord(ch))
    key(gc, K_RETURN, K_RETURN)
    names = both(js, name)
    cell(f"SCREEN {gc.name} {screen} a new name still renames the base", names == [name, name], [name, name], names)


def to_screen(gc, label, want):
    session.click_widget_ready(gc, label)
    return wait(lambda: top(gc) == want)


def leave(gc):
    for _ in range(4):
        if top(gc) == "GeoscapeState":
            return
        before = top(gc)
        session.click_widget_ready(gc, "OK" if before == "BaseInfoState" else "GEOSCAPE")
        wait(lambda: top(gc) != before)


def restore(js, name):
    """the name back on both machines, whatever the row before left"""
    for gc in (js.host, js.client):
        gc.ok({"cmd": "base_set_raw", "base": 0, "name": name})


def screens(js):
    name = base_name(js.host)
    for gc, new, newer in ((js.host, "Echo", "Foxtrot"), (js.client, "Delta", "Golf")):
        if not cell(f"SCREEN {gc.name} precondition: the BASES screen opens", bool(to_screen(gc, "BASES", "BasescapeState")),
                    "BasescapeState", top(gc)):
            continue
        empty_name(js, gc, "BASES", name, backspace=gc is js.client)
        restore(js, name)
        rename(js, gc, "BASES", new)
        name = new
        restore(js, name)
        if cell(f"SCREEN {gc.name} precondition: BASE INFORMATION opens",
                bool(to_screen(gc, "BASE INFORMATION", "BaseInfoState")), "BaseInfoState", top(gc)):
            empty_name(js, gc, "BASE INFORMATION", name)
            restore(js, name)
            rename(js, gc, "BASE INFORMATION", newer)
            name = newer
            restore(js, name)
        leave(gc)
    return name


def orders(js, name):
    for what, payload in (("an empty name", {"name": ""}), ("a name that is a list", {"name": ["x"]}), ("no name", {})):
        failed = js.client.ok({"cmd": "shared_stats"})["failCount"]
        js.client.ok({"cmd": "shared_cmd", "jcmd": "base_rename", "baseId": 0, "payload": payload})
        wait(lambda: js.client.ok({"cmd": "shared_stats"})["failCount"] > failed, GONE_S)
        now = js.client.ok({"cmd": "shared_stats"})
        names = both(js, name, 1.0)
        cell(f"ORDER {what} is refused by the host", now["failCount"] == failed + 1 and names == [name, name],
             [failed + 1, name, name], [now["failCount"], *names, now["lastFail"]])
        restore(js, name)


def log_count(gc, text):
    with open(os.path.join(gc.user_dir, "openxcom.log"), encoding="utf-8", errors="replace") as f:
        return f.read().count(text)


def repair(js, host_funds, want_world):
    """the client asks for the world; its own money first set to a value no copy has -> the client's money after"""
    js.host.ok({"cmd": "set_funds", "value": host_funds})
    js.client.ok({"cmd": "set_funds", "value": OLD_FUNDS})
    js.client.ok({"cmd": "force_resync"})
    if want_world:
        wait(lambda: funds(js.client) == host_funds, 20.0)
    else:
        wait(lambda: funds(js.client) != OLD_FUNDS, 5.0)
    return funds(js.client)


def copies(js, name):
    start = funds(js.host)
    js.host.ok({"cmd": "base_set_raw", "base": 0, "name": ""})
    now = start + 5000
    got = repair(js, now, True)
    cell("COPY a base with an empty name: the client gets the world of now", got == now, now,
         f"{got} (the campaign began with {start})")
    restore(js, name)
    place = js.host.ok({"cmd": "base_set_raw", "base": 0})
    js.host.ok({"cmd": "base_set_raw", "base": 0, "lon": 0.0, "lat": 0.0})
    refused = log_count(js.host, REFUSED_LINE)
    now += 5000
    got = repair(js, now, False)
    cell("NOCOPY precondition: the host's log says that the world was not copied",
         log_count(js.host, REFUSED_LINE) > refused, f"more than {refused}", log_count(js.host, REFUSED_LINE))
    cell("NOCOPY the client gets no older world", got == OLD_FUNDS, OLD_FUNDS, got)
    js.host.ok({"cmd": "base_set_raw", "base": 0, "lon": place["lon"], "lat": place["lat"]})
    got = repair(js, now, True)
    cell("NOCOPY with the place restored the client gets the world of now", got == now, now, got)
    names = both(js, name)
    cell("NOCOPY both machines hold the base's name", names == [name, name], [name, name], names)


def main():
    t0 = time.time()
    js = shared_fixture.bring_up("bname", PORTS)
    try:
        for gc in (js.host, js.client):
            gc.ok({"cmd": "geo_set_speed", "idx": 0})
        name = screens(js)
        orders(js, name)
        copies(js, name)
    finally:
        js.shutdown()
    print(f"{'PASS' if not FAILS else 'FAIL'} test_base_name_empty: {len(FAILS)} failed {FAILS}, "
          f"{time.time() - t0:.1f} s", flush=True)
    return 0 if not FAILS else 2


if __name__ == "__main__":
    sys.exit(main())
