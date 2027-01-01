"""Separate campaign: what is sold on the page after a battle is paid to every player who had a unit in that battle.

Every player who had a unit in the battle edits one list there, as in a Shared campaign: each row shows a plus sign in
the colour of every player who changed it, one OK sells all of it and the money goes in equal shares to these players.
The recovered items lie in the stores of the base whose craft flew, so what is not sold there pays that base's owner
alone when it is sold later.

Rows (one boot each, a terror mission, every alien is killed):
  mixed_crew  the host's craft with one soldier of the second player aboard. Both are offered Sell, only the base's
              owner Transfer. Both change one row, the second player changes another: both screens show the same plus
              signs, the same value, the same "each player gets" and name the other player. The second player confirms:
              both wallets rise by half on both machines and the odd dollar goes to the host. A recovered item sold
              later at the base pays the host alone. The second player's OK opens no screen of the host's base.
  guest_crew  the host's craft with the second player's soldier alone: that player sells and gets all of it. The host
              is not offered Sell, but Transfer for its base. It leaves its page before the second player sells.
  own_crew    the second player's own craft and crew: that player sells and gets all of it, the host is offered neither.

The mod Coop_Odd_Price_Test gives the Sectoid corpse an odd price. "setup:" marks a row whose staging did not take.

  * PASS (exit 0): every row holds.
  * FAIL (exit 1): a row failed or a game process crashed.

Run:  python tools/coop_test/test_separate_debrief_sale_split.py [mixed_crew] [guest_crew] [own_crew]
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import battle_end_helpers as ending  # noqa: E402
import geo  # noqa: E402
import separate_campaign_fixture as sep  # noqa: E402
import session  # noqa: E402
import test_shared_list_marks as marks  # noqa: E402
import test_shared_page3 as p3  # noqa: E402

MOD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mods", "Coop_Odd_Price_Test")
CORPSE, CORPSE_PRICE = "STR_SECTOID_CORPSE", 20003      # the mod's price: 2, 3 or 4 players cannot share it evenly
OTHERS = [t for t in p3.RECOVERED_TYPES if t != CORPSE]
HOST, CLIENT = 0, 1
SELL = "SellState"
BASE_SCREENS = ("SellState", "ManageAlienContainmentState", "ErrorMessageState", "CannotReequipState")
OPTIONS = {"coopAutoReport": 2}     # a report is still written, but its window does not stay open over the geoscape
BATTLE_S, SCREEN_S = 180, 10
ROWS = {"mixed_crew": ("sep_sale_mixed", (49640, 49641, 48640)),
        "guest_crew": ("sep_sale_guest", (49642, 49643, 48641)),
        "own_crew": ("sep_sale_own", (49644, 49645, 48642))}


def wallets(gc):
    return gc.ok({"cmd": "month_report"})["playerFunds"]


def stock(gc, base, item):
    return gc.ok({"cmd": "base_report", "base": base})["storage"].get(item, 0)


def dollars(n):
    return "$" + f"{n:,}".replace(",", " ")


def texts(gc):
    """The screen's texts without the colour codes and with plain blanks."""
    return [t.replace("\xa0", " ").replace("\x01", "") for t in p3.rows(gc).get("texts") or []]


def crew_of(gc, base, craft_id):
    return [s for s in sep.soldiers_at(gc, base) if s.get("craftId") == craft_id]


def board_guests(host, client, keep_host):
    """One soldier aboard HostBase's Skyranger becomes the second player's; keep_host False: the host's own leave it."""
    base = next(b for b in sep.geo(host)["bases"] if b["name"] == "HostBase")
    craft = next(c for c in base["crafts"] if c["type"] == "STR_SKYRANGER")
    aboard = crew_of(host, "HostBase", craft["id"])
    assert len(aboard) > 1, f"setup: the Skyranger's crew: {aboard}"
    guest = aboard[0]["id"]
    for gc in (host, client):
        gc.ok({"cmd": "set_soldier_owner", "soldier_id": guest, "owner": CLIENT})
    for s in aboard[1:] if not keep_host else []:
        host.ok({"cmd": "craft_assign", "base": "HostBase", "craft_id": craft["id"], "craft_type": craft["type"],
                 "soldier_id": s["id"], "on": False})

    def owners(gc):
        return sorted({s["owner"] for s in crew_of(gc, "HostBase", craft["id"])})
    want = [HOST, CLIENT] if keep_host else [CLIENT]
    for gc in (host, client):
        gc.wait_for("the crew is aboard", lambda gc=gc: [0 if o == 999 else o for o in owners(gc)] == want or None,
                    timeout=20, interval=0.1)


def fight(host, client, owner):
    """The mission: every alien is killed. Ends with both debriefings open on the recovered items, no OK pressed."""
    sep.fly_to_new_site(host, client, owner)
    owner.ok({"cmd": "confirm_landing"})
    for gc in (host, client):
        gc.wait_for("in the battle", lambda gc=gc: session.battle_state(gc).get("inBattle") or None,
                    timeout=BATTLE_S, interval=0.25)
    assert session.drive_both_to_tactical(host, client), (
        f"setup: tactical not reached: {session.states(host)} {session.states(client)}")
    host.ok({"cmd": "set_option", "name": "battleAutoEnd", "value": True})
    units = session.battle_state(host)["units"]
    crew = sorted({u["coop"] for u in units if u.get("isPlayerSoldier")})
    host.ok({"cmd": "battle_action", "action": "kill_units_real",
             "units": [u["id"] for u in units if u.get("faction") == 1 and not u.get("isOut")]})

    def debriefing():
        if ending.top(host) == "NextTurnState":
            host.cmd({"cmd": "dismiss_popup"})
        return ending.top(host) == "DebriefingState" or None

    host.wait_for("debriefing", debriefing, timeout=ending.DEBRIEF_S, interval=0.1)
    client.wait_for("post-battle world", lambda: (ending.top(client) == "DebriefingState"
                                                  and ending.record(client).get("worldAdopted")) or None,
                    timeout=30, interval=0.1)
    for gc in (host, client):
        assert p3.to_page2(gc), f"setup: {gc.name}: no recovered-items page: {ending.stack(gc)}"
    return crew


def offered(gc):
    d = p3.deb(gc)
    return [d.get("sellVisible"), d.get("transferVisible")]


def open_sell(gc):
    p3.click(gc, "SELL")
    up, _ = ending.wait_until(lambda: ending.top(gc) == SELL and bool(p3.rows(gc).get("rows")), SCREEN_S, 0.1)
    return [] if up else [f"{gc.name}: SELL opens no list: {ending.stack(gc)}"]


def list_amount(gcs, item, want):
    """Every screen in gcs shows `want` in the item's row."""
    got = {}

    def same():
        for gc in gcs:
            row = marks.item_row(p3.rows(gc), item)
            got[gc.name] = p3.as_int((row.get("cells") or [None] * 4)[2])
        return all(v == want for v in got.values())
    ok, _ = ending.wait_until(same, SCREEN_S, 0.1)
    return [] if ok else [f"{item}: the screens show {got}, want {want} on each"]


def header(gc, total, each, other, seat):
    """The value of the sales, the share of each player and the other player's name in that player's colour."""
    want = [f"VALUE OF SALES> {dollars(total)}", f"EACH PLAYER GETS: {dollars(each)}"]
    ok, _ = ending.wait_until(lambda: all(w in texts(gc) for w in want), SCREEN_S, 0.1)
    fails = [] if ok else [f"{gc.name}: the header is {texts(gc)[:6]}, want {want}"]
    named, seen = marks.names_in_colour(gc, other, seat)
    if not named or not any(t.startswith("Split with") for t in texts(gc)):
        fails.append(f"{gc.name}: no 'Split with: {other}' in that player's colour: {seen} {texts(gc)}")
    return fails


def paid(host, client, before, want, what):
    """Both machines hold wallets that changed by `want` {player: dollars} since `before`."""
    def change():
        return [{p: w[p] - before[p] for p in before} for w in (wallets(host), wallets(client))]
    ok, _ = ending.wait_until(lambda: change() == [want] * 2, SCREEN_S, 0.1)
    return [] if ok else [f"{what}: the wallets changed by {change()} on host and client, want {want}"]


def confirm(gc):
    p3.click(gc, "Sell/Sack")
    gone, _ = ending.wait_until(lambda: ending.top(gc) == "DebriefingState", SCREEN_S, 0.1)
    return [] if gone else [f"{gc.name}: the list stays open after the OK: {ending.stack(gc)}"]


def two_players_sell(host, client, ev):
    fails = open_sell(host) + open_sell(client)
    if fails:
        return fails
    both = (host, client)
    other = next(t for t in OTHERS if p3.counts(host, [t]).get(t))
    price = next(r["cost"] if "cost" in r else p3.as_int(r["cells"][3].replace("$", "").replace("\xa0", "").replace(" ", ""))
                 for r in p3.rows(host)["rows"] if r.get("item") == other)
    had = {t: stock(host, "HostBase", t) for t in (CORPSE, other)}
    p3.set_amount(host, 1, item=CORPSE)
    fails += list_amount(both, CORPSE, 1)
    p3.set_amount(client, 3, item=CORPSE)
    fails += list_amount(both, CORPSE, 3)
    p3.set_amount(client, 1, item=other)
    fails += list_amount(both, other, 1)
    if fails:
        return fails
    marks.show(both, CORPSE)
    fails += marks.want_marks(both, {CORPSE: [HOST, CLIENT], other: [CLIENT]}, ev, "signs")
    total = 3 * CORPSE_PRICE + price
    share, odd = divmod(total, 2)
    ev["sale"] = {"other": other, "price": price, "total": total}
    if not odd:
        fails.append(f"setup: the sum {total} is even")
    fails += header(host, total, share, "ClientPlayer", CLIENT) + header(client, total, share, "HostPlayer", HOST)
    before = wallets(host)
    fails += confirm(client)
    fails += paid(host, client, before, {"HostPlayer": share + 1, "ClientPlayer": share}, "the shared sale")
    for t, n in ((CORPSE, 3), (other, 1)):
        ok, _ = ending.wait_until(lambda: [stock(gc, "HostBase", t) for gc in both] == [had[t] - n] * 2, SCREEN_S, 0.1)
        if not ok:
            fails.append(f"{t}: {[stock(gc, 'HostBase', t) for gc in both]} in the stores, want {had[t] - n}")
    fails += list_amount([host], CORPSE, 0)     # the host's list goes on with what is left
    p3.click(host, "Cancel")
    ending.wait_until(lambda: ending.top(host) == "DebriefingState", SCREEN_S, 0.1)
    return fails


def one_player_sells(host, client, base, ev):
    fails = open_sell(client)
    if fails:
        return fails
    shown = texts(client)
    if any(t.startswith(("EACH PLAYER GETS", "Split with")) for t in shown):
        fails.append(f"the only seller's list speaks of shares: {shown}")
    had, before = stock(host, base, CORPSE), wallets(host)
    p3.set_amount(client, 2, item=CORPSE)
    fails += list_amount([client], CORPSE, 2) + confirm(client)
    fails += paid(host, client, before, {"HostPlayer": 0, "ClientPlayer": 2 * CORPSE_PRICE}, "the only crew's sale")
    ok, _ = ending.wait_until(lambda: [stock(gc, base, CORPSE) for gc in (host, client)] == [had - 2] * 2, SCREEN_S, 0.1)
    return fails if ok else fails + [f"{CORPSE}: {[stock(gc, base, CORPSE) for gc in (host, client)]}, want {had - 2}"]


def leave(gcs, client, base):
    """The OK of each machine in gcs: the base's screens open for its owner only."""
    fails = []
    for gc in gcs:
        assert ending.press_ok(gc)["pressed"], f"setup: {gc.name}: no OK"
        ending.wait_until(lambda: "DebriefingState" not in ending.stack(gc), SCREEN_S, 0.05)
        opened = [s for s in ending.stack(gc) if s in BASE_SCREENS]
        if opened and (base == "ClientBase") != (gc is client):
            fails.append(f"{gc.name}'s OK opened {base}'s screens: {opened}")
        reached, left = ending.drain(gc, timeout=SCREEN_S, interval=0.1)
        if not reached:
            fails.append(f"{gc.name}: not back on the geoscape: {left} {ending.stack(gc)}")
    return fails


def run_row(name):
    tag, ports = ROWS[name]
    js = sep.bring_up(tag, ports, host_options=OPTIONS, client_options=OPTIONS, mods=[MOD])
    host, client = js.host, js.client
    base = "ClientBase" if name == "own_crew" else "HostBase"
    ev, fails = {}, []
    try:
        geo.slow_clock(host, client)
        if name != "own_crew":
            board_guests(host, client, keep_host=name == "mixed_crew")
        ev["crew"] = fight(host, client, client if name == "own_crew" else host)
        want_crew = [HOST, CLIENT] if name == "mixed_crew" else [CLIENT]
        assert ev["crew"] == want_crew, f"setup: the soldiers' seats are {ev['crew']}, want {want_crew}"
        assert p3.counts(host, [CORPSE]).get(CORPSE, 0) >= 3, f"setup: recovered {p3.counts(host, p3.RECOVERED_TYPES)}"
        failed = {gc.name: gc.ok({"cmd": "shared_stats"})["failCount"] for gc in (host, client)}
        ev["offered"] = {gc.name: offered(gc) for gc in (host, client)}
        want = {"mixed_crew": {host.name: [True, True], client.name: [True, False]},
                "guest_crew": {host.name: [False, True], client.name: [True, False]},
                "own_crew": {host.name: [False, False], client.name: [True, True]}}[name]
        if ev["offered"] != want:
            fails.append(f"[Sell, Transfer] offered: {ev['offered']}, want {want}")
        if name == "guest_crew":
            fails += leave([host], client, base)
        if ev["offered"][client.name][0]:
            fails += two_players_sell(host, client, ev) if name == "mixed_crew" else one_player_sells(host, client, base, ev)
        elif name == "mixed_crew":      # the sale that the host can make alone
            before = wallets(host)
            open_sell(host)
            p3.set_amount(host, 3, item=CORPSE)
            confirm(host)
            fails += paid(host, client, before, {"HostPlayer": (3 * CORPSE_PRICE + 1) // 2,
                                                 "ClientPlayer": 3 * CORPSE_PRICE // 2}, "the host's sale")
        fails += leave([gc for gc in (client, host) if "DebriefingState" in ending.stack(gc)], client, base)
        if name == "mixed_crew":
            before = wallets(host)
            host.ok({"cmd": "sell", "item": CORPSE, "count": 1, "base": base})
            fails += paid(host, client, before, {"HostPlayer": CORPSE_PRICE, "ClientPlayer": 0}, "a later sale at the base")
        now = {gc.name: gc.ok({"cmd": "shared_stats"}) for gc in (host, client)}
        refused = {n: r["lastFail"] for n, r in now.items() if r["failCount"] != failed[n]}
        if refused:
            fails.append(f"refused: {refused}")
        sep.assert_same_world(host, client, name)
    except (AssertionError, TimeoutError, RuntimeError, StopIteration) as e:
        fails.append(f"{type(e).__name__}: {e}")
        ev["stacks"] = {gc.name: ending.stack(gc) for gc in (host, client) if gc.proc.poll() is None}
    finally:
        if any(gc.proc.poll() is not None for gc in (host, client)):
            fails.append("a game process died")
        js.shutdown()
    print(f"EVIDENCE {name}: {json.dumps(ev, sort_keys=True, default=str)}", flush=True)
    print(f"FAIL {name}: " + " | ".join(fails) if fails else f"PASS {name}", flush=True)
    return not fails


def main():
    names = sys.argv[1:] or list(ROWS)
    failed = []
    for name in names:
        t0 = time.time()
        if not run_row(name):
            failed.append(name)
        print(f"  ({name}: {time.time() - t0:.1f} s)", flush=True)
    if failed:
        print("FAIL rows: " + ", ".join(failed))
        sys.exit(1)
    print("PASS: the players who had a unit in the battle share what is sold after it")


if __name__ == "__main__":
    main()
