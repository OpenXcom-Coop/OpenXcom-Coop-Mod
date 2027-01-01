"""The start of a SHARED campaign with four players: the three clients watch the host place the first base, each from the
moment its own copy of the world is there, and the waiting window names the players who are still missing.

One start in which player 4 has a slow line, so that its copy arrives last. The rows are its steps, the first red one ends it.
  watch      after START every client gets the watch strip with the host's name. Players 2 and 3 have it while player 4
             still loads: nobody waits for the slowest one.
  naming     the host picks a site and types a name: every client's name window shows what the host's field shows.
  names      the host confirms the name. While player 4 still loads the finished world, the host's window names player 4,
             does not name anybody whose world is loaded, and has no BEGIN. It closes by itself when the last one is in.
  begin      then everybody is on the globe with one and the same world, and nobody has pressed anything.
Then a second start:
  come_back  player 3's game ends while the host names the base. The window of the others names player 3 and nobody else.
             Meanwhile the placement stands still, the host cannot type on. Player 3 joins again and has the name window
             with the host's text, the window of the others closes by itself. The others kept their strip, and the pin is
             where it was.

EVIDENCE line per row, then PASS / FAIL.
Exit 0 iff every row passes, else 1.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import session  # noqa: E402
from shared_players import Rows, back_again, box_text, boxes, pick_site, seats, stack, type_text, until  # noqa: E402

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


def pin(gc):
    """Where the circles of the new base are on the globe of a player who watches."""
    hover = site(gc)["hover"]
    return [hover["on"], round(hover["lon"], 4), round(hover["lat"], 4)]


def come_back(r):
    """The other session, over TCP: a host on a direct UDP port takes nobody in again."""
    with party.Party("spstart2", players=GAMES, transport="tcp") as p:
        p.lobby("shared")
        p.ready()
        p.press_start()
        p.host.wait_for("the host's site pick", lambda: session.has_state(p.host, "BuildNewBaseState"))
        gone = 2 if p.has_seat(2) else 1
        stay = [n for n in seats(p) if n != gone]
        everybody = until(lambda: all(site(gc)["watch"]["open"] for gc in p.clients), FAST_S)
        pick_site(p.host)
        type_text(p.host, TYPED)
        until(lambda: TYPED in (field(p.host) or "") and all(field(gc) == field(p.host) for gc in p.all))
        name, pins = field(p.host), [pin(gc) for gc in p.clients]
        p.drop(gone)
        named = until(lambda: all(p.names[gone] in (box_text(p.seat(n)) or "") for n in stay), FAST_S)
        texts = {n: box_text(p.seat(n)) for n in stay}
        for key in "XYZ":  # the placement stands still: the host's keys go to nobody
            p.host.ok({"cmd": "inject_input", "kind": "key", "key": ord(key), "unicode": ord(key)})
        p.rejoin(gone, wait=False)
        back = until(lambda: back_again(p, gone) and all(field(gc) == name for gc in p.all), SLOW_S)
        kept = all(site(p.seat(n))["watch"]["open"] for n in stay if n)
        after = [pin(gc) for gc in p.clients]
        r.check("come_back", everybody and named and back and kept and after == pins and pins == len(pins) * [pins[0]]
                and pins[0][0] and pins[0][1:] != [0, 0]
                and not any(p.names[o] in (t or "") for t in texts.values() for o in stay),
                {"windows": texts, "back with the host's text": back, "the others kept their strip": kept,
                 "name before": name, "fields": [field(gc) for gc in p.all], "pins before": pins, "pins": after,
                 "stacks": [stack(gc) for gc in p.all]})


def start(r):
    with party.Party("spstart", players=GAMES, relay=range(1, GAMES)) as p:
        p.lobby("shared")
        p.ready()
        slow = seats(p)[-1]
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
            return

        # naming
        pick_site(p.host)
        type_text(p.host, TYPED)
        until(lambda: TYPED in (field(p.host) or ""))
        ok = until(lambda: TYPED in (field(p.host) or "") and all(field(gc) == field(p.host) for gc in p.all), SLOW_S)
        if not r.check("naming", ok, {"fields": [field(gc) for gc in p.all]}):
            return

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
        offered = []

        def closed():
            w = p.host.ok({"cmd": "coop_dialog_info"})
            if w.get("present") and w.get("backVisible"):
                offered.append(w.get("backText"))
            return not w.get("present")
        gone = until(closed, SLOW_S)
        r.check("names", named and gone and not offered, dict(seen, **{"closed by itself": gone, "buttons": offered[:1]}))

        # begin
        p.wait_globe()
        p.slow(slow)
        months = [gc.ok({"cmd": "geo_state"})["monthsPassed"] for gc in p.all]
        r.check("begin", all(stack(gc)[-1] == "GeoscapeState" and not boxes(gc) for gc in p.all)
                and set(months) == {0}, {"stacks": [stack(gc) for gc in p.all], "months": months})
        p.assert_worlds_equal("the campaign has begun")
        p.finish()


def main():
    r = Rows()
    r.run("start", start)
    r.run("come_back", come_back)
    return r.result()


if __name__ == "__main__":
    sys.exit(main())
