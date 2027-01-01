"""A player's "+" mark on the partner's geoscape sits on BASES while that player is in a base, however it got there.

The geoscape shows where the other player is: a "+" in that player's colour on a speed button (on the globe) or on
INTERCEPT, BASES, GRAPHS, UFOPAEDIA, OPTIONS or FUNDING (on that screen), and a yellow "+" on the speed button for a player
who is away on something else, for example a window that belongs to none of the six.

One Shared campaign over the UDP connection, the one that games in a room use. It sends queued messages and the geoscape
heartbeat in batches, so a message about a new screen and an older heartbeat can leave together. Every row watches the
partner's globe:
  arrival    a hired soldier arrives and both players get the notice. The partner closes its own. The mark sits on BASES
             while the notice is open, and still does after GO TO BASE. ARRIVALS times for each player: the order of the two
             messages is a matter of milliseconds.
  intercept  a click on the own base on the globe opens the Intercept window: the mark sits on INTERCEPT. GO TO BASE there
             moves it to BASES. For each player.
  craft      the same window, a right click on a craft: its equipment screen in the base. The mark moves to BASES.
  event      the rewards of an event overfill the stores (option "storage limits enforced"): the Sell screen opens after
             the event's window. The mark moves to BASES.
Each row also checks that no other mark is left. test_separate_owner_notices has the psi training page after the monthly
report.

  * PASS (exit 0): every check holds.
  * FAIL (exit 1): a check failed. "setup:" marks a row whose staging did not take.

Run:  py -3 tools/coop_test/test_partner_mark_in_base.py
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import geo  # noqa: E402
import session  # noqa: E402
import shared_fixture  # noqa: E402

SILENT_SKIP = "looks for the mark of one player and finds the mark of a silent player too"

PORTS = (49920, 49921, 48135)
BASE = "HostBase"         # the campaign's one base
ARRIVALS = 3              # per player
SCALE = 2                 # window pixels per screen pixel (640x400 window)
SCREEN_S = 20.0           # a window or screen opens
MARK_S = 3.0              # the partner's mark gets where it belongs within this ...
STEADY_S = 0.4            # ... and stays there: four heartbeats of a player on the globe
# peer_marks order: six speed buttons, then the six toolbar buttons
MARKS = ["5 Secs", "1 Min", "5 Mins", "30 Mins", "1 Hour", "1 Day",
         "INTERCEPT", "BASES", "GRAPHS", "UFOPAEDIA", "OPTIONS", "FUNDING"]

FAILS = []


def check(name, ok, detail=""):
    print(f"{'PASS' if ok else 'FAIL'} {name}{'' if ok else f': {detail}'}", flush=True)
    if not ok:
        FAILS.append(name)
    return ok


def top(gc):
    return geo.top_state(gc).split("::")[-1]


def wait_top(gc, name):
    gc.wait_for(f"setup: {name}", lambda: top(gc) == name or None, timeout=SCREEN_S, interval=0.03)


def click(gc, caption):
    r = session.click_widget_ready(gc, caption)
    assert r.get("ok") and r.get("readyS") is not None, f"setup: no {caption} button on {gc.name}'s {top(gc)}: {r}"


def marks(gc):
    """The buttons that carry the partner's "+" on gc's globe."""
    return [MARKS[m["index"]] for m in gc.ok({"cmd": "peer_marks"})["marks"] if m["text"] and m["shownSeats"]]


def mark_stays_on(gc, button):
    """Whether the partner's only mark on gc's globe gets to `button` within MARK_S and stays there for STEADY_S, and every
    different set of marks seen on the way."""
    seen, since, end = [], None, time.time() + MARK_S
    while True:
        now = marks(gc)
        if not seen or seen[-1] != now:
            seen.append(now)
        if now != [button]:
            since = None
            if time.time() > end:
                return False, seen
        elif since is None:
            since = time.time()
        elif time.time() - since >= STEADY_S:
            return True, seen
        time.sleep(0.03)


def check_mark(row, player, partner, where, button):
    ok, seen = mark_stays_on(partner, button)
    check(f"{row}: {player.name} {where}, {partner.name} sees the mark on {button} only", ok, f"marks seen: {seen}")


def back_to_globe(gc):
    gc.cmd({"cmd": "close_screens"})
    wait_top(gc, "GeoscapeState")


def row_arrival(host, client, player, partner):
    host.ok({"cmd": "buy", "item": "STR_SOLDIER", "count": 1, "kind": "soldier"})
    for gc in (host, client):
        gc.wait_for("setup: a soldier on its way", lambda gc=gc: gc.ok({"cmd": "incoming_transfers"}).get("soldiers") or None,
                    timeout=SCREEN_S, interval=0.05)
    host.ok({"cmd": "force_transfer_arrivals", "base": BASE})
    for gc in (host, client):
        wait_top(gc, "ItemsArrivingState")
    click(partner, "OK")
    wait_top(partner, "GeoscapeState")
    check_mark("arrival", player, partner, "has the notice open", "BASES")
    click(player, "GO TO BASE")
    wait_top(player, "BasescapeState")
    check_mark("arrival", player, partner, "is in the base", "BASES")
    back_to_globe(player)


def open_intercept(player, partner, row):
    player.ok({"cmd": "globe_click_base", "base": BASE})
    wait_top(player, "InterceptState")
    check_mark(row, player, partner, "has the Intercept window open", "INTERCEPT")


def row_intercept(player, partner):
    open_intercept(player, partner, "intercept")
    click(player, "GO TO BASE")
    wait_top(player, "BasescapeState")
    check_mark("intercept", player, partner, "is in the base", "BASES")
    back_to_globe(player)


def row_craft(player, partner):
    open_intercept(player, partner, "craft")
    rows = next(w for w in player.ok({"cmd": "list_widgets"})["widgets"]
                if w["type"].endswith("::TextList") and w["visible"] and not w["hidden"])
    x, y = (rows["x"] + 20) * SCALE, (rows["y"] + 4) * SCALE  # the first craft
    for step in ({"kind": "motion"}, {"kind": "click", "button": "right"}):
        player.ok(dict({"cmd": "inject_input", "x": x, "y": y}, **step))
    wait_top(player, "CraftInfoState")
    check_mark("craft", player, partner, "is on a craft of the base", "BASES")
    back_to_globe(player)


def row_event(host, client, player, partner):
    for gc in (client, host):  # both, so the worlds stay the same
        gc.ok({"cmd": "give_items", "base": BASE, "item": "STR_RIFLE", "count": 600})
    player.ok({"cmd": "probe_replicated_event_article"})
    wait_top(player, "GeoscapeEventState")
    click(player, "OK")
    # the event's article is on top, then the line about the stores, then the Sell screen
    player.wait_for("setup: the event's window has closed", lambda: top(player) != "GeoscapeEventState" or None,
                    timeout=SCREEN_S, interval=0.03)
    stack = [s.split("::")[-1] for s in session.states(player)]
    assert "SellState" in stack, f"setup: the stores are not overfull, {player.name} has {stack}"
    while top(player) != "SellState":
        covering = len(session.states(player))
        player.ok({"cmd": "dismiss_popup", "keep": ["SellState"]})
        player.wait_for("setup: the window over the Sell screen closes",
                        lambda n=covering: len(session.states(player)) < n or None, timeout=SCREEN_S, interval=0.03)
    check_mark("event", player, partner, "has to sell from the base's stores", "BASES")


def main():
    js = shared_fixture.bring_up("mark_in_base", PORTS, transport="udp",
                                 host_options={"storageLimitsEnforced": True}, client_options={"storageLimitsEnforced": True})
    try:
        host, client = js.host, js.client
        geo.settle(host, client)
        both = ((client, host), (host, client))
        for player, partner in both:
            ok, seen = mark_stays_on(partner, MARKS[0])
            assert ok, f"setup: {player.name} is on the globe at 5 Secs, {partner.name}'s marks: {seen}"
        for _ in range(ARRIVALS):
            for player, partner in both:
                row_arrival(host, client, player, partner)
        for player, partner in both:
            row_intercept(player, partner)
        row_craft(client, host)
        row_event(host, client, client, host)
    finally:
        js.shutdown()
    if FAILS:
        print(f"FAILED: {len(FAILS)} checks: {FAILS}")
        return 1
    print("PARTNER MARK IN BASE TEST PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
