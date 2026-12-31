"""Separate campaign with three players: the windows that hand something to another player say to whom.

  gift list      the window that gives a soldier away has one button for each other player, with the name on it.
  gift           the second player presses the button of player 3. In every world the soldier is player 3's, player 3 gets
                 the one notice, with the name of the player who gave.
  transfer list  the list of bases that a transfer can go to names the owner of each base of another player. Own bases have
                 no name of a player. With two players there is no such column.
  arrival        a soldier that player 3 sends to the host's base is under way in every world and stays player 3's.

Exit 0 = every check passed. Any other rc is a failure.

Run:  python tools/coop_test/test_separate_to_whom.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import separate_party as sep  # noqa: E402
import session  # noqa: E402

GAMES = 3
SECOND_BASE = ("SecondBase", 2.40, -0.55, 424242)       # name, place, number: one more base of the last player
FAILS = []


def check(name, ok, detail=""):
    print(f"{'PASS' if ok else 'FAIL'} {name}{'' if ok else ': ' + str(detail)}", flush=True)
    if not ok:
        FAILS.append(name)


def buttons(gc):
    return [w["text"] for w in gc.ok({"cmd": "list_widgets"})["widgets"]
            if w["type"].endswith("TextButton") and w.get("visible") and w.get("text")]


def gift(p, giver, receiver):
    gc, where, name = p.seat(giver), p.bases[giver], "Gift Zzz"
    sid = min(s["id"] for s in sep.soldiers(p.host, where) if s["owner"] == giver)
    gc.ok({"cmd": "soldier_rename", "soldierId": sid, "name": name})
    p.wait_all("the soldier has its new name", lambda m: any(s["name"] == name for s in sep.soldiers(m, where)), timeout=sep.NET_S)
    gc.ok({"cmd": "open_gift_dialog", "name": name})
    session.wait_widget_ready(gc, p.names[receiver])
    shown = buttons(gc)
    others = [n for i, n in enumerate(p.names) if i != giver]
    check("gift list: one button for each other player", [b for b in shown if b in p.names] == others, shown)
    session.click_widget_ready(gc, p.names[receiver])

    def owner(m):
        return next(s["owner"] for s in sep.soldiers(m, where) if s["id"] == sid)
    p.wait_all("the soldier has its new owner", lambda m: owner(m) == receiver, timeout=sep.NET_S)
    p.seat(receiver).wait_for("the notice", lambda: sep.top(p.seat(receiver)) == "GiftNoticeState" or None, timeout=sep.NET_S)
    said = sep.texts(p.seat(receiver))
    check("gift: the notice names the player who gave", f"{p.names[giver]} gifted" in said, said)
    sep.quiet()
    told = [n for n in range(p.players) if "GiftNoticeState" in sep.stack(p.seat(n))]
    check("gift: only the player who got the soldier reads a notice", told == [receiver], told)
    sep.close_windows(p)


def transfer_list(p, me):
    name, lon, lat, number = SECOND_BASE
    for gc in p.clients + [p.host]:
        gc.ok({"cmd": "add_base", "name": name, "ownerPlayerName": p.names[me], "lon": lon, "lat": lat,
               "coopbaseid": number, "facilities": [{"type": "STR_ACCESS_LIFT", "x": 2, "y": 2}]})
    gc = p.seat(me)
    session.click_widget_ready(gc, "BASES")
    session.click_widget_ready(gc, "TRANSFER")
    gc.wait_for("the list of bases", lambda: sep.top(gc) == "TransferBaseState" or None, timeout=20)
    rows = {r[0]: " ".join(r[1:]) for one in gc.ok({"cmd": "top_lists"})["lists"] for r in one["rows"]}
    want = {b: owner for b, owner in sep.owners(gc).items() if b != p.bases[me]}
    check("transfer list: every base but the open one is listed", set(rows) == set(want), rows)
    named = {b: next((n for n in p.names if n in text or n in b), None) for b, text in rows.items()}
    check("transfer list: the bases of other players have their owner's name", named == {
        b: None if owner == p.names[me] or p.players == 2 else owner for b, owner in want.items()}, rows)
    gc.ok({"cmd": "close_screens"})
    p.wait_globe()


def arrival(p, me):
    where = p.bases[me]
    sid = max(s["id"] for s in sep.soldiers(p.host, where) if s["owner"] == me and not s["craft"])
    r = p.seat(me).cmd({"cmd": "shared_transfer", "soldier_id": sid, "fromBase": where, "toBase": p.bases[0]})
    assert r.get("ok"), r
    p.wait_all("the soldier is under way", lambda gc: gc.ok({"cmd": "incoming_transfers", "base": p.bases[0]})["soldiers"] == 1,
               timeout=sep.NET_S)
    p.host.ok({"cmd": "force_transfer_arrivals", "base": p.bases[0]})
    p.wait_all("the soldier is there", lambda gc: any(s["id"] == sid for s in sep.soldiers(gc, p.bases[0])), timeout=sep.NET_S)
    got = {n: next(s["owner"] for s in sep.soldiers(p.seat(n), p.bases[0]) if s["id"] == sid) for n in range(p.players)}
    check("arrival: the soldier is still the sender's", set(got.values()) == {me}, got)
    sep.close_windows(p)


def main():
    with party.Party("sep3whom", players=GAMES) as p:
        p.start_campaign("separate")
        p.slow_clock()
        me, giver = p.players - 1, p.players - 2
        sep.fund_all(p, 2000000)
        gift(p, giver, me)
        transfer_list(p, me)
        arrival(p, me)
        p.finish()
    print("FAILED: %d check(s)" % len(FAILS) if FAILS else "PASS test_separate_to_whom")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
