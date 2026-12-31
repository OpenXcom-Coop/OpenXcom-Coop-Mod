"""The start of a SHARED campaign with four players: the three clients watch the host place the first base, each from the
moment its own copy of the world is there, and the waiting window names the players who are still missing.

Player 4 has a slow line, so its copy arrives last. The rows are the steps of one start.
  watch      after START every client gets the watch strip with the host's name. Players 2 and 3 have it while player 4
             still loads: nobody waits for the slowest one.
  naming     the host picks a site and types a name: every client's name window shows what the host's field shows.
  come_back  player 3's game ends while the host names the base. The window of the others names player 3 and nobody else.
             Player 3 joins again and has the name window with the host's text. The others kept their strip.
  names      the host confirms the name. While player 4 still loads the finished world, the host's window names player 4,
             does not name anybody whose world is loaded, and has no BEGIN. BEGIN comes when the last one is in.
  begin      the host presses BEGIN: everybody is on the globe with one and the same world.

EVIDENCE line per row, then PASS / FAIL. The steps build on each other, so the first red row ends the test.
Exit 0 iff every row passes, else 1.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import session  # noqa: E402
from shared_players import Rows, box_text, boxes, pick_site, seats, stack, type_text, until  # noqa: E402

GAMES = 4

FAST_S, SLOW_S = 20, 90     # a world on this machine's own line, and one at SLOW_LINE
SLOW_LINE = {"delay_ms": 200, "bytes_per_s": 16000}
TYPED = "north"


def site(gc):
    return gc.ok({"cmd": "site_watch"})


def watches(gc, text):
    w = site(gc)["watch"]
    return w["open"] and w.get("text") == text


def field(gc):
    return site(gc)["popup"].get("field")


def comes_in(p, seat):
    """Closes the windows that a join opens. True when that player and the host have none left."""
    joining = [gc for gc in (p.host, p.seat(seat)) if session.has_state(gc, "Profile")]
    for gc in joining:
        gc.cmd({"cmd": "profile_ok"})
    return not joining


def main():
    with party.Party("spstart", players=GAMES, transport="tcp", relay=range(1, GAMES)) as p:
        p.lobby("shared")
        p.ready()
        r, slow = Rows(), seats(p)[-1]
        fast = [n for n in seats(p) if n not in (0, slow)]
        p.slow(slow, **SLOW_LINE)

        # watch
        strip = p.names[0] + " is selecting a site for the new base"
        p.press_start()
        p.host.wait_for("the host's site pick", lambda: session.has_state(p.host, "BuildNewBaseState"))
        early = until(lambda: all(watches(p.seat(n), strip) for n in fast), FAST_S)
        slow_still_loads = not watches(p.seat(slow), strip)
        late = until(lambda: watches(p.seat(slow), strip), SLOW_S)
        if not r.check("watch", early and late and (slow_still_loads or not fast),
                       {"fast ones": early, "the slow one still loads then": slow_still_loads, "the slow one": late,
                        "stacks": [stack(gc) for gc in p.all]}):
            return r.result()

        # naming
        pick_site(p.host)
        type_text(p.host, TYPED)
        until(lambda: TYPED in (field(p.host) or ""))
        ok = until(lambda: TYPED in (field(p.host) or "") and all(field(gc) == field(p.host) for gc in p.all), SLOW_S)
        if not r.check("naming", ok, {"fields": [field(gc) for gc in p.all]}):
            return r.result()

        # come_back
        if len(fast) > 1:
            gone, stay = fast[-1], [n for n in seats(p) if n != fast[-1]]
            others = [p.names[n] for n in stay]
            p.drop(gone)
            named = until(lambda: all(p.names[gone] in (box_text(p.seat(n)) or "") for n in stay), FAST_S)
            texts = {n: box_text(p.seat(n)) for n in stay}
            p.rejoin(gone, wait=False)
            back = until(lambda: comes_in(p, gone) and field(p.seat(gone)) == field(p.host), SLOW_S)
            kept = all(site(p.seat(n))["watch"]["open"] for n in stay if n)
            if not r.check("come_back", named and back and kept and not any(o in t for t in texts.values() for o in others),
                           {"windows": texts, "back with the host's text": back, "the others kept their strip": kept}):
                return r.result()

        # names
        seen = {}

        def last_one_named():
            w = p.host.ok({"cmd": "coop_dialog_info"})
            if w.get("present") and not w.get("backVisible"):
                seen["while waiting"] = w.get("title")
            title = seen.get("while waiting") or ""
            return p.names[slow] in title and not any(p.names[n] in title for n in fast)
        session.click_widget_ready(p.host, "OK")
        named = until(last_one_named, SLOW_S)
        begin = until(lambda: p.host.ok({"cmd": "coop_dialog_info"}).get("backVisible"), SLOW_S)
        r.check("names", named and begin, dict(seen, **{"BEGIN shows in the end": begin}))

        # begin
        p.begin()
        p.slow(slow)
        months = [gc.ok({"cmd": "geo_state"})["monthsPassed"] for gc in p.all]
        r.check("begin", all(stack(gc)[-1] == "GeoscapeState" and not boxes(gc) for gc in p.all)
                and set(months) == {0}, {"stacks": [stack(gc) for gc in p.all], "months": months})
        p.assert_worlds_equal("after BEGIN")
        p.finish()
    return r.result()


if __name__ == "__main__":
    sys.exit(main())
