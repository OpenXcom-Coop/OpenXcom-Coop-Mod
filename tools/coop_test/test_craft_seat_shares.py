"""test_craft_seat_shares.py: the places of a craft are dealt to the players in turn.

A craft whose places cannot be divided evenly gives one place more to the players who are dealt to first. The craft's
owner is dealt to first, then the others in the order of the player list.

  table      no session: the share of every player for crafts with 1, 2, 7, 14, 15, 20 and 26 places and 2, 3 and 4
             players, and how many tanks of four places fit into each share. The shares of a craft always add up to
             its places.
  separate   Separate campaign, a Skyranger with 15 places and an Interceptor with one: the owner of a base has 8 of
             the 15 places and the other player 7, at both bases and on both machines. The host refuses the ninth and
             the eighth soldier. The owner of a one-seat craft can put its pilot back, the other player cannot take
             that seat. One tank and four soldiers fill the owner's eight places, a second tank fits only while no
             soldier is aboard.
  practice   custom battle, an Avenger with 15 places (a Skyranger's deck has room for 14): the host's EQUIP CRAFT
             offers 8 places, the second player's 7, and all 15 soldiers are in the battle on both machines.
  early      the same, but 12 soldiers of the host are aboard when it presses OK, as after a crew that it chose before
             everybody had joined: its last four stay behind, and the battle has 8 and 7 again.

Run:  python tools/coop_test/test_craft_seat_shares.py [table|separate|practice|early ...]
Exit 0 = every row passed. Any other rc is a failure.
"""

import os
import shutil
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir  # noqa: E402
import screen_clicks as ui  # noqa: E402
import separate_campaign_fixture as fixture  # noqa: E402
import session  # noqa: E402
import test_host_combat as HC  # noqa: E402

SKYRANGER, INTERCEPTOR, AVENGER = "STR_SKYRANGER", "STR_INTERCEPTOR", "STR_AVENGER"
TANK = "STR_TANK_CANNON"
AMMO = "STR_HWP_CANNON_SHELLS"
SILENT_SKIP = "the 15 places of its battle are 8 and 7 for exactly two players, the table row has three and four"
KEY = "49961"                     # this file's lobby key
CONFIRM_EQUIP_CRAFT = 557         # CoopState COOP_DLG_CONFIRM_EQUIP_CRAFT
MOD_NAME = "coop_seat_shares"
METADATA = """\
name: "Coop craft seat shares test"
version: 1.0
description: "Test-only: a Skyranger and an Avenger with 15 places and an Interceptor with one."
author: coop harness

master: xcom1
"""
RULESET = f"""\
crafts:
  - type: {SKYRANGER}
    soldiers: 15
  - type: {AVENGER}
    soldiers: 15
  - type: {INTERCEPTOR}
    soldiers: 1
    allowLanding: false
"""
SHARES = {                        # places: the shares of 2, 3 and 4 players, first dealt to first
    1: ((1, 0), (1, 0, 0), (1, 0, 0, 0)),
    2: ((1, 1), (1, 1, 0), (1, 1, 0, 0)),
    7: ((4, 3), (3, 2, 2), (2, 2, 2, 1)),
    14: ((7, 7), (5, 5, 4), (4, 4, 3, 3)),
    15: ((8, 7), (5, 5, 5), (4, 4, 4, 3)),
    20: ((10, 10), (7, 7, 6), (5, 5, 5, 5)),
    26: ((13, 13), (9, 9, 8), (7, 7, 6, 6)),
}

failures = []


def check(row, ok, detail=""):
    print(("PASS " if ok else "[FAIL] ") + row + ("" if ok else f": {detail}"), flush=True)
    if not ok:
        failures.append(row)


def make_mod(root):
    mod = os.path.join(root, MOD_NAME)
    os.makedirs(os.path.join(mod, "Ruleset"))
    with open(os.path.join(mod, "metadata.yml"), "w", encoding="utf-8") as f:
        f.write(METADATA)
    with open(os.path.join(mod, "Ruleset", "seat_shares.rul"), "w", encoding="utf-8") as f:
        f.write(RULESET)
    return mod


# ---------------------------------------------------------------- table

def row_table(gc):
    for capacity, lines in SHARES.items():
        for want in lines:
            players = len(want)
            r = gc.cmd({"cmd": "craft_seat_shares", "capacity": capacity, "players": players, "size": 4})
            check(f"table: {capacity} places, {players} players",
                  r.get("shares") == list(want) and sum(want) == capacity
                  and r.get("fits") == [n // 4 for n in want], f"want {want}, got {r}")
            # the owner of the craft is dealt to first, whatever seat that player has
            for owner in range(players):
                r = gc.cmd({"cmd": "craft_seat_shares", "capacity": capacity, "players": players, "first": owner,
                            "size": 4})
                others = [s for s in range(players) if s != owner]
                by_seat = {seat: want[i] for i, seat in enumerate([owner] + others)}
                check(f"table: {capacity} places, {players} players, the craft of player {owner + 1}",
                      r.get("shares") == [by_seat[s] for s in range(players)], f"want {by_seat}, got {r}")


# ---------------------------------------------------------------- Separate campaign

def crew(gc, base, craft, owner=None):
    return [s["id"] for s in fixture.soldiers_at(gc, base)
            if s["craft"] == craft["type"] and s["craftId"] == craft["id"] and owner in (None, s["owner"])]


def craft_at(gc, base, craft_type):
    at = next(b for b in fixture.geo(gc)["bases"] if b["name"] == base)["crafts"]
    return next(c for c in at if c["type"] == craft_type)


def assign(gc, base, craft, sid, on):
    return gc.cmd({"cmd": "craft_assign", "base": base, "craft_id": craft["id"], "craft_type": craft["type"],
                   "soldier_id": sid, "on": on})


def empty(owner, both, base):
    """No soldier of the base on any craft, on both machines."""
    for t in (SKYRANGER, INTERCEPTOR):
        c = craft_at(owner, base, t)
        for sid in crew(owner, base, c):
            assign(owner, base, c, sid, False)
    for gc in both:
        assert ui.poll(lambda gc=gc: not [s for s in fixture.soldiers_at(gc, base) if s["craftId"] not in (None, -1)],
                       15), ("premise: nobody aboard", gc.name)


def hire(player, both, base, count):
    before = {s["id"] for s in fixture.soldiers_at(both[0], base)}
    player.ok({"cmd": "buy", "item": "STR_SOLDIER", "count": count, "kind": "soldier", "base": base})
    for gc in both:
        gc.wait_for("recruits on their way",
                    lambda gc=gc: gc.ok({"cmd": "incoming_transfers", "base": base})["soldiers"] == count or None,
                    timeout=30, interval=0.2)
    both[0].ok({"cmd": "force_transfer_arrivals", "base": base})

    def arrived(gc):
        return sorted(s["id"] for s in fixture.soldiers_at(gc, base) if s["id"] not in before)
    both[1].wait_for("recruits on both machines", lambda: (
        len(arrived(both[1])) == count and arrived(both[0]) == arrived(both[1])) or None, timeout=30, interval=0.2)
    return arrived(both[0])


def fill(player, both, base, craft, ids, owner):
    """Order every soldier aboard past the screens, one by one, and count who is aboard at the end."""
    index = [b["name"] for b in fixture.geo(player)["bases"]].index(base)
    for sid in ids:
        fails = player.ok({"cmd": "shared_stats"})["failCount"]
        player.ok({"cmd": "shared_cmd", "jcmd": "craft_assign", "baseId": index, "payload": {
            "craftId": craft["id"], "craftType": craft["type"], "soldierId": sid, "soldierOwner": owner,
            "onOff": True}})
        ui.poll(lambda: sid in crew(player, base, craft)
                or player.ok({"cmd": "shared_stats"})["failCount"] > fails, 10)
        ui.close_notice(player)
    ui.poll(lambda: crew(both[0], base, craft) == crew(both[1], base, craft), 10)
    return [len(crew(gc, base, craft, owner)) for gc in both]


def row_separate(root):
    mod = make_mod(root)
    js = fixture.bring_up("craft_seat_shares", (49962, 49963, 47961), mods=[mod])
    host, client = both = (js.host, js.client)
    try:
        guests = {}
        for base, owner, guest in (("HostBase", host, client), ("ClientBase", client, host)):
            own, other = (0, 1) if owner is host else (1, 0)
            empty(owner, both, base)
            owns = [s["id"] for s in fixture.soldiers_at(host, base) if s["owner"] == own]
            owns += hire(owner, both, base, max(0, 9 - len(owns)))
            guests[base] = hire(guest, both, base, 8)
            sky, inter = craft_at(host, base, SKYRANGER), craft_at(host, base, INTERCEPTOR)
            # the free places each machine shows its own player
            seen = {gc.name: gc.cmd({"cmd": "craft_seat_shares", "base": base, "craft_id": sky["id"],
                                     "craft_type": SKYRANGER}).get("free") for gc in both}
            check(f"separate, {base}: the owner has 8 free places and the other player 7",
                  seen == {owner.name: 8, guest.name: 7}, seen)
            n = fill(guest, both, base, sky, guests[base], other)
            check(f"separate, {base}: the other player's eighth soldier is refused", n == [7, 7], n)
            n = fill(owner, both, base, sky, owns[:9], own)
            check(f"separate, {base}: the owner's ninth soldier is refused", n == [8, 8], n)
            # the one-seat craft
            n = fill(guest, both, base, inter, guests[base][7:], other)
            check(f"separate, {base}: the other player cannot take the only seat", n == [0, 0], n)
            n = fill(owner, both, base, inter, owns[8:9], own)
            check(f"separate, {base}: the owner's pilot takes the only seat", n == [1, 1], n)
            fixture.assert_same_world(host, client, f"separate, {base}, crews aboard")
        # tanks in the owner's share of 8 places
        base = "HostBase"
        sky = craft_at(host, base, SKYRANGER)
        for gc in both:
            for item, count in ((TANK, 5), (AMMO, 100)):
                gc.ok({"cmd": "give_items", "base": base, "item": item, "count": count})
        index = [b["name"] for b in fixture.geo(host)["bases"]].index(base)

        def tanks(gc):
            r = gc.ok({"cmd": "craft_seat_shares", "base": base, "craft_id": sky["id"], "craft_type": SKYRANGER})
            return sum(v["type"] == TANK and v["seat"] == 0 for v in r["vehicles"])

        def load(count):
            host.ok({"cmd": "shared_cmd", "jcmd": "craft_equip", "baseId": index, "payload": {
                "craftId": sky["id"], "craftType": SKYRANGER, "item": TANK, "count": count, "vehicle": True}})
            time.sleep(1.0)
            ui.close_notice(host)
            return [tanks(gc) for gc in both]
        empty_all(both, base, sky)
        n = load(3)
        check("separate, tanks: two tanks fill the owner's eight places, not three", n == [2, 2], n)
        load(1)
        own_ids = [s["id"] for s in fixture.soldiers_at(host, base) if s["owner"] == 0]
        n = fill(host, both, base, sky, own_ids[:6], 0)
        check("separate, tanks: beside one tank the owner has room for four soldiers", n == [4, 4], n)
        n = load(2)
        check("separate, tanks: no second tank beside four soldiers", n == [1, 1], n)
        fixture.assert_same_world(host, client, "separate, tanks")
    finally:
        js.shutdown()


def empty_all(both, base, craft):
    for gc, seat in zip(both, (0, 1)):
        for sid in crew(gc, base, craft, seat):
            assign(gc, base, craft, sid, False)
    for gc in both:
        assert ui.poll(lambda gc=gc: not crew(gc, base, craft), 15), ("premise: nobody aboard", gc.name)


# ---------------------------------------------------------------- custom battle

def top(gc):
    st = [s.replace("class OpenXcom::", "").replace("N8OpenXcom", "") for s in session.states(gc)]
    return st[-1] if st else ""


def practice_crew(gc):
    b = (gc.cmd({"cmd": "get_soldiers"}).get("bases") or [{}])[0]
    return b.get("name"), [s["id"] for s in b.get("soldiers") or [] if s.get("craftId") not in (None, -1)]


def practice_free(gc):
    base = practice_crew(gc)[0]
    return gc.cmd({"cmd": "craft_seat_shares", "base": base, "craft_id": 1, "craft_type": AVENGER}).get("free")


def row_practice(root, row="practice"):
    mod = make_mod(root)
    dirs = [make_user_dir(f"craft_seat_shares_{row}_{n}", mods=[mod]) for n in ("host", "client")]
    port = 49964 if row == "practice" else 49966
    host, client = GameClient("host", port, dirs[0]), GameClient("client", port + 1, dirs[1])
    try:
        HC.bring_up_lobby_roster_pinned(host, client, KEY)
        host.ok({"cmd": "lobby_action"})
        host.wait_for("host at battle settings", lambda: "NewBattleState" in top(host) or None, timeout=60)
        host.ok({"cmd": "newbattle_craft", "type": AVENGER})
        host.ok({"cmd": "newbattle_equip"})
        host.wait_for("confirm-craft gate", lambda: (
            host.cmd({"cmd": "coop_dialog_info"}).get("code") == CONFIRM_EQUIP_CRAFT) or None, timeout=20)
        host.ok({"cmd": "coop_dialog_yes"})
        host.wait_for("host craft screen", lambda: session.has_state(host, "CraftInfoState"), timeout=20)
        client.wait_for("client EQUIP CRAFT offered",
                        lambda: client.cmd({"cmd": "lobby_state"}).get("buttonVisible") or None, timeout=30)
        client.ok({"cmd": "lobby_action"})
        client.wait_for("client craft screen", lambda: session.has_state(client, "CraftInfoState"), timeout=20)
        for gc, share in ((host, 8), (client, 7)):
            base, aboard = practice_crew(gc)
            free = practice_free(gc)
            check(f"{row}, {gc.name}: EQUIP CRAFT has {share} places", len(aboard) + (free or 0) == share,
                  f"aboard {len(aboard)}, free {free}")
            for sid in [s["id"] for s in gc.cmd({"cmd": "get_soldiers"})["bases"][0]["soldiers"]]:
                gc.cmd({"cmd": "craft_assign", "soldier_id": sid, "craft_id": 1, "craft_type": AVENGER,
                        "base": base, "on": True})
            check(f"{row}, {gc.name}: {share} soldiers go aboard, not one more",
                  len(practice_crew(gc)[1]) == share, len(practice_crew(gc)[1]))
            gc.ok({"cmd": "dismiss_popup"})
        host.wait_for("host back at battle settings", lambda: "NewBattleState" in top(host) or None, timeout=20)
        client.wait_for("client back in the lobby", lambda: "LobbyMenu" in top(client) or None, timeout=20)
        time.sleep(1.5)  # the second player's squad goes out every 500 ms
        if row == "early":
            host.ok({"cmd": "craft_crew_raw", "base": practice_crew(host)[0], "craft_id": 1, "craft_type": AVENGER,
                     "count": 12})
            assert len(practice_crew(host)[1]) == 12, ("premise: 12 aboard", practice_crew(host))
        host.ok({"cmd": "newbattle_ok"})
        session.briefings_to_battlescape(host, client)
        for gc in (host, client):
            units = [u for u in session.battle_state(gc).get("units") or [] if u.get("faction") == 0]
            seats = [sum(u.get("coop") == s for u in units) for s in (0, 1)]
            check(f"{row}, {gc.name}: the battle has 8 soldiers of the host and 7 of the second player",
                  seats == [8, 7] and len(units) == 15, f"by seat {seats}, all {len(units)}")
        session.assert_hash_clean(host, client, full=True, what=f"craft_seat_shares {row}")
    finally:
        for gc in (host, client):
            gc.shutdown()


def main():
    t0 = time.time()
    want = sys.argv[1:] or ["table", "separate", "practice", "early"]
    root = tempfile.mkdtemp(prefix="coop_seat_shares_")
    try:
        if "table" in want:
            gc = GameClient("solo", 49960, make_user_dir("craft_seat_shares_table"))
            try:
                gc.spawn()
                gc.connect()
                row_table(gc)
            finally:
                gc.shutdown()
        for name, row in (("separate", row_separate), ("practice", row_practice),
                          ("early", lambda d: row_practice(d, "early"))):
            if name in want:
                d = os.path.join(root, name)
                os.makedirs(d)
                row(d)
    finally:
        shutil.rmtree(root, ignore_errors=True)
    print(f"test_craft_seat_shares: {'PASS' if not failures else 'FAIL ' + str(failures)} in {time.time() - t0:.1f}s",
          flush=True)
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
