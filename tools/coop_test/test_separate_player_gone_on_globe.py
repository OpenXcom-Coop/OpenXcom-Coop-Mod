"""Separate campaign with three players: the last player's game dies on the globe while the second player has a purchase
window open.

  paused    the clock stands. The host's waiting window names the player who is missing, and so does a window of the
            player who stays. The purchase window is still there under it, with the amount that was typed in.
  back      the player who was gone comes back under the same name to the same seat and base. The windows close by
            themselves at the players who stayed.
  goes on   the second player presses OK in the purchase window that was open all the time: the goods are on their way in
            every world, that player pays, nobody else does. All worlds are equal.

With two games the client's game dies and the host has the purchase window open.

Exit 0 = every check passed. Any other rc is a failure.

Run:  python tools/coop_test/test_separate_player_gone_on_globe.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import geo  # noqa: E402
import party  # noqa: E402
import separate_party as sep  # noqa: E402
import session  # noqa: E402

GAMES = 3
RIFLE, COUNT = "STR_RIFLE", 4
GONE_S, BACK_S = 60, 120
FAILS = []


def check(name, ok, detail=""):
    print(f"{'PASS' if ok else 'FAIL'} {name}{'' if ok else ': ' + str(detail)}", flush=True)
    if not ok:
        FAILS.append(name)


def dialog(gc):
    return gc.cmd({"cmd": "coop_dialog_info"})


def amount(gc):
    """The amount of rifles in the open purchase window."""
    row = next((r for r in gc.cmd({"cmd": "screen_rows"}).get("rows") or [] if r.get("item") == RIFLE), None)
    return row and row.get("amount", row["cells"][-1])


def open_purchase(p, seat):
    gc = p.seat(seat)
    session.click_widget_ready(gc, "BASES")
    session.click_widget_ready(gc, "PURCHASE/RECRUIT")
    gc.wait_for("the purchase window", lambda: sep.top(gc) == "PurchaseState" or None, timeout=20)
    gc.ok({"cmd": "screen_set_amount", "item": RIFLE, "amount": COUNT})
    return amount(gc)


def paused(p, stays, gone):
    host = p.host
    host.wait_for("the host's waiting window", lambda: dialog(host).get("code") == party.WAIT_RESUME or None, timeout=GONE_S)
    title = dialog(host).get("title") or ""
    check("paused: the host's window names the missing player only", [n for n in p.names if n in title] == [p.names[gone]], title)
    if stays:       # a client who stays; the host's own window is checked above
        gc = p.seat(stays)
        try:
            gc.wait_for("a window at the player who stays", lambda: sep.top(gc) == "CoopState" or None, timeout=10)
        except TimeoutError:
            pass
        said = dialog(gc).get("title") or ""
        check("paused: the player who stays reads who is missing", [n for n in p.names if n in said] == [p.names[gone]],
              f"{said!r} {sep.stack(gc)}")
    check("paused: the purchase window is still there", "PurchaseState" in sep.stack(p.seat(stays)), sep.stack(p.seat(stays)))
    clocks = [geo.game_minutes(gc) for gc in p.all]
    sep.quiet(3)
    check("paused: the clock stands", [geo.game_minutes(gc) for gc in p.all] == clocks, clocks)


def back(p, stays, gone, typed):
    p.rejoin(gone, wait=False)
    gc, host = p.seat(gone), p.host

    def there():
        for m in (host, gc):
            if session.has_state(m, "Profile"):
                m.cmd({"cmd": "profile_ok"})
            info = dialog(m) if sep.top(m) == "CoopState" else {}
            if info.get("code") in (party.WAIT_START, party.WAIT_RESUME) and info.get("backVisible"):
                m.cmd({"cmd": "coop_dialog_back"})
        return sep.top(gc) == "GeoscapeState" and all("CoopState" not in sep.stack(m) for m in p.all) or None
    try:
        host.wait_for("everybody is back in the game", there, timeout=BACK_S, interval=0.1)
    except TimeoutError:
        raise TimeoutError("the player did not come back: " + p.describe())
    check("back: the same seat and the same base", gc.ok({"cmd": "campaign_roster"})["localSeat"] == gone
          and sep.owners(gc)[p.bases[gone]] == p.names[gone], gc.ok({"cmd": "campaign_roster"}))
    mine = p.seat(stays)
    check("back: the purchase window has the amount that was typed in", sep.top(mine) == "PurchaseState"
          and amount(mine) == typed, f"{sep.stack(mine)} {amount(mine)!r}, typed {typed!r}")


def goes_on(p, stays):
    before = sep.wallets(p.host)
    gc = p.seat(stays)
    session.click_widget_ready(gc, "OK")
    p.wait_all("the rifles are on their way", lambda m: sep.under_way(m, p.bases[stays], RIFLE) == COUNT, timeout=sep.NET_S)
    paid = {n: {k: v - before[k] for k, v in sep.wallets(p.seat(n)).items() if v != before[k]} for n in range(p.players)}
    check("goes on: only the player who ordered pays", all(set(d) == {p.names[stays]} for d in paid.values()), paid)
    gc.ok({"cmd": "close_screens"})
    p.wait_globe()


def main():
    with party.Party("sep3gone", players=GAMES, transport="tcp") as p:
        p.start_campaign("separate")
        p.slow_clock()
        gone, stays = p.players - 1, p.players - 2
        typed = open_purchase(p, stays)
        p.drop(gone)
        paused(p, stays, gone)
        back(p, stays, gone, typed)
        goes_on(p, stays)
        p.finish()
    print("FAILED: %d check(s)" % len(FAILS) if FAILS else "PASS test_separate_player_gone_on_globe")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
