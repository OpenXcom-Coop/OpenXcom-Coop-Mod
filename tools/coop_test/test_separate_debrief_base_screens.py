"""Separate campaign: after a battle, the player who owns the mission's base gets that base's screens, the other player
gets none of them.

The base's screens are the Sell and Transfer buttons of the debriefing's recovered-items page, and the screens that open
at the debriefing's OK: "not enough equipment" for the craft, and alien containment and storage when the base is over a
limit. The host refuses a sale or a removal at a base the player does not own, so the wrong player cannot solve it.

Rows (one boot each). In both, the base's own Skyranger flies a terror mission, its crew loses its equipment, one Sectoid
is taken alive into a full prison and the base is over its storage limit at the debriefing:
  client_base   the second player's base. The host's debriefing offers no Sell / Transfer and its OK leads to the
                geoscape without a base screen. The second player sells a recovered item from its debriefing, then its OK
                opens the three screens. It solves the storage and the containment one.
  host_base     the host's own base: the same, with the players swapped.
While the owner's storage screen is open, the other player is on the globe, opens its own base from there, buys an item
and builds a facility: both orders are in both worlds before the owner has sold anything.
Checks: which machine shows each screen; the owner's sales and removal are in both worlds, the money goes to the owner,
nothing is refused and both worlds are equal at the end. "setup:" marks a row whose staging did not take.

Without the fix client_base fails: the host is offered Sell / Transfer and gets the three screens for the second player's
base, its sale is refused (dialog 556) and the second player gets nothing. host_base passes.

  * PASS (exit 0): both rows hold.
  * FAIL (exit 1/2): a row failed or a game process crashed.

Run:  python tools/coop_test/test_separate_debrief_base_screens.py [client_base] [host_base]
"""
import json
import math
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import battle_end_helpers as ending  # noqa: E402
import geo  # noqa: E402
import separate_campaign_fixture as sep  # noqa: E402
import session  # noqa: E402
import test_shared_page3 as p3  # noqa: E402

BUILD, ORDERED = "STR_GENERAL_STORES", 3      # what the other player builds and buys meanwhile, on the prison's grid cell
PRISON, PRISON_X, PRISON_Y, PRISON_ROOM = "STR_ALIEN_CONTAINMENT", 0, 3, 10     # a free cell of the starting base
ALIEN = "STR_SECTOID_SOLDIER"
RIFLE, RIFLES, RIFLE_SIZE = "STR_RIFLE", 300, 0.2       # 60 of stores, about the starting base's whole limit
CORPSE_ROOM = 2     # stores the sale frees below the limit: the removed prisoner leaves a corpse there
STORAGE, CONTAINMENT = "SellState", "ManageAlienContainmentState"
BOX = "ErrorMessageState"
STORAGE_BOX, CONTAINMENT_BOX = "STORAGE SPACE EXCEEDED", "ALIEN CONTAINMENT LIMITS EXCEEDED"
REEQUIP = "CannotReequipState"
BASE_SCREENS = (STORAGE, CONTAINMENT, BOX, REEQUIP)
# "coopAutoReport" 2 (Never send): a report is still written, but its window does not stay open over the geoscape.
OPTIONS = {"storageLimitsEnforced": True, "coopAutoReport": 2}
BATTLE_S = 180      # both machines in the battle after the landing's YES
SCREEN_S = 10       # a screen opens / closes / a command's result is on both machines
ROWS = {"client_base": ("sep_base_scr_client", (49596, 49597, 48596), "ClientBase"),
        "host_base": ("sep_base_scr_host", (49598, 49599, 48595), "HostBase")}


def base_index(gc, base):
    return next(i for i, b in enumerate(sep.geo(gc)["bases"]) if b["name"] == base)


def stock(gc, base, item):
    return gc.ok({"cmd": "base_report", "base": base})["storage"].get(item, 0)


def wallets(gc):
    return gc.ok({"cmd": "month_report"})["playerFunds"]


def refusals(gc):
    r = gc.ok({"cmd": "shared_stats"})
    return {"failCount": r["failCount"], "lastFail": r["lastFail"]}


def box_text(gc):
    return " ".join(w.get("text") or "" for w in gc.cmd({"cmd": "list_widgets"}).get("widgets") or []
                    if (w.get("type") or "").endswith("::Text") and w.get("text"))


def build_prison(host, client, owner, base):
    """A finished, full alien prison at the base on both machines."""
    owner.ok({"cmd": "fac_build", "base": base, "facility": PRISON, "x": PRISON_X, "y": PRISON_Y})

    def index(gc):
        facs = sep.geo(gc)["bases"][base_index(gc, base)]["facilities"]
        return next((i for i, f in enumerate(facs) if (f["type"], f["x"], f["y"]) == (PRISON, PRISON_X, PRISON_Y)), None)

    for gc in (client, host):
        gc.wait_for("the prison is placed", lambda gc=gc: index(gc) is not None or None, timeout=30, interval=0.1)
        r = gc.ok({"cmd": "set_facility_build_time", "baseId": base_index(gc, base), "index": index(gc), "time": 0})
        assert r["type"] == PRISON, f"setup: another facility was finished on {gc.name}: {r}"
        gc.ok({"cmd": "give_items", "base": base, "item": ALIEN, "count": PRISON_ROOM})


def fight(host, client, owner, base):
    """The mission: every alien is killed but one Sectoid, which is stunned last. Ends with both debriefings open and the
    post-battle world on the second player's machine. No OK is pressed."""
    sep.fly_to_new_site(host, client, owner)
    owner.ok({"cmd": "confirm_landing"})
    for gc in (host, client):
        gc.wait_for("in the battle", lambda gc=gc: session.battle_state(gc).get("inBattle") or None,
                    timeout=BATTLE_S, interval=0.25)
    assert session.drive_both_to_tactical(host, client), (
        f"setup: tactical not reached: {session.states(host)} {session.states(client)}")
    # Here and not on the geoscape: there the hourly storage check would open the owner's sell screen during the flight.
    for gc in (client, host):
        gc.ok({"cmd": "give_items", "base": base, "item": RIFLE, "count": RIFLES})
    host.ok({"cmd": "set_option", "name": "battleAutoEnd", "value": True})
    units = session.battle_state(host)["units"]
    # The crew's equipment is gone for good, and the base does not hold enough rifle clips to replace it.
    for u in (u for u in units if u.get("faction") == 0):
        ending.both(host, client, {"cmd": "battle_strip_unit", "unit": u["id"]})
    hostiles = [u for u in units if u.get("faction") == 1 and not u.get("isOut")]
    others = [u for u in hostiles if u.get("type") != ALIEN]
    # The Sectoid farthest from the other alien types: a killed Cyberdisc explodes.
    captive = max((u for u in hostiles if u.get("type") == ALIEN),
                  key=lambda u: min([abs(u["x"] - o["x"]) + abs(u["y"] - o["y"]) for o in others] or [0]))["id"]
    host.ok({"cmd": "battle_action", "action": "kill_units_real",
             "units": [u["id"] for u in hostiles if u["id"] != captive]})
    settled = ending.chain_settled(host, client, stable=0.5, want_live=1)
    assert settled[0], f"setup: the aliens' deaths did not settle: {settled[2][-3:]}"
    host.ok({"cmd": "battle_action", "action": "kill_units_real", "units": [captive], "stun": True})

    def debriefing():
        if ending.top(host) == "NextTurnState":
            host.cmd({"cmd": "dismiss_popup"})
        return ending.top(host) == "DebriefingState" or None

    host.wait_for("debriefing", debriefing, timeout=ending.DEBRIEF_S, interval=0.1)
    client.wait_for("post-battle world", lambda: (ending.top(client) == "DebriefingState"
                                                  and ending.record(client).get("worldAdopted")) or None,
                    timeout=30, interval=0.1)
    r = host.ok({"cmd": "base_report", "base": base})
    assert r["storage"].get(ALIEN) == PRISON_ROOM + 1, f"setup: no live alien came in: {r['storage'].get(ALIEN)}"
    assert r["usedStores"] > r["availableStores"], f"setup: the stores are not over the limit: {r['usedStores']}"


def confirm(gc, screen, item, amount, button):
    """Set `amount` of `item` on the open screen and press its button. Returns what went wrong."""
    up, _ = ending.wait_until(lambda: ending.top(gc) == screen and bool(p3.rows(gc).get("rows")), SCREEN_S, 0.1)
    if not up:
        return [f"{gc.name}: {screen} is not open: {ending.stack(gc)}"]
    depth = len(ending.stack(gc))
    s = p3.set_amount(gc, amount, item=item)
    c = p3.click(gc, button)
    gone, _ = ending.wait_until(lambda: len(ending.stack(gc)) < depth, SCREEN_S, 0.1)
    return [] if gone else [f"{gc.name}: {screen} stays open after {button!r}: {s} {c} {ending.stack(gc)}"]


def arrives(host, client, base, item, want, what):
    """The base holds `want` of `item` on both machines."""
    ok, _ = ending.wait_until(lambda: [stock(gc, base, item) for gc in (host, client)] == [want] * 2, SCREEN_S, 0.1)
    return [] if ok else [f"{what}: {item} is {[stock(gc, base, item) for gc in (host, client)]} on host and client, "
                          f"want {want}"]


def recovered_page(host, client, owner, other, base, ev):
    """The debriefings' recovered-items page: Sell / Transfer for the owner only, and the owner's sale counts."""
    for gc in (host, client):
        assert p3.to_page2(gc), f"setup: {gc.name}: no recovered-items page: {ending.stack(gc)}"
    ev["page"] = {gc.name: {k: p3.deb(gc).get(k) for k in ("sellVisible", "transferVisible")} for gc in (host, client)}
    fails = []
    if any(ev["page"][other.name].values()):
        fails.append(f"recovered items: {other.name} is offered Sell / Transfer for {base}: {ev['page'][other.name]}")
    if not all(ev["page"][owner.name].values()):
        return fails + [f"recovered items: {owner.name} is not offered Sell / Transfer for its {base}: "
                        f"{ev['page'][owner.name]}"]
    item = next(t for t in p3.RECOVERED_TYPES if p3.counts(owner, [t]).get(t))
    had = stock(host, base, item)
    p3.click(owner, "SELL")
    fails += confirm(owner, STORAGE, item, 1, "Sell/Sack")
    ev["page sale"] = item
    return fails + arrives(host, client, base, item, had - 1, f"{owner.name}'s sale of a recovered item")


def play_on(host, client, other, owner, ev):
    """The owner's storage message is open. The other player goes on: globe, BASES, its own base, two orders."""
    own = "HostBase" if other is host else "ClientBase"
    reached, left = ending.drain(other, timeout=SCREEN_S, interval=0.1)     # promotions and medals are for both players
    if not reached:
        return [f"meanwhile: {other.name} is not on the globe: {left} {ending.stack(other)}"]
    session.click_widget_ready(other, "BASES")
    ending.wait_until(lambda: ending.top(other) == "BasescapeState", SCREEN_S, 0.1)
    shown = other.cmd({"cmd": "screen_base"}).get("base")
    if ending.top(other) != "BasescapeState" or shown != own:
        return [f"meanwhile: BASES shows {other.name} {shown!r}, want its {own}: {ending.stack(other)}"]
    bought = other.cmd({"cmd": "buy", "base": own, "item": RIFLE, "count": ORDERED})
    built = other.cmd({"cmd": "fac_build", "base": own, "facility": BUILD, "x": PRISON_X, "y": PRISON_Y})

    def result(gc):
        facs = sep.geo(gc)["bases"][base_index(gc, own)]["facilities"]
        return (gc.ok({"cmd": "incoming_transfers", "base": own})["items"].get(RIFLE, 0),
                any((f["type"], f["x"], f["y"]) == (BUILD, PRISON_X, PRISON_Y) for f in facs))

    ending.wait_until(lambda: all(result(gc) == (ORDERED, True) for gc in (host, client)), SCREEN_S, 0.1)
    ev["meanwhile"] = {"base": shown, "bought and built": {gc.name: result(gc) for gc in (host, client)},
                       owner.name: ending.stack(owner)}
    fails = [f"meanwhile: {other.name}'s orders for its {own} are not in {gc.name}'s world: {result(gc)}, "
             f"{bought} {built}" for gc in (host, client) if result(gc) != (ORDERED, True)]
    if ending.stack(owner)[-2:] != [STORAGE, BOX]:
        fails.append(f"meanwhile: {owner.name}'s storage screen did not stay open: {ending.stack(owner)}")
    session.click_widget_ready(other, "GEOSCAPE")
    back, _ = ending.wait_until(lambda: ending.top(other) == "GeoscapeState", SCREEN_S, 0.1)
    return fails if back else fails + [f"meanwhile: {other.name} is not back on the globe: {ending.stack(other)}"]


def solve(owner, base, over, ev):
    """From the top of the owner's screens after its OK: the storage box and screen, then the containment ones."""
    fails, texts = [], []
    for screen, head, item, amount, button in (
            (STORAGE, STORAGE_BOX, RIFLE, math.ceil((over + CORPSE_ROOM) / RIFLE_SIZE), "Sell/Sack"),
            (CONTAINMENT, CONTAINMENT_BOX, ALIEN, 1, "Remove Selected")):
        up, _ = ending.wait_until(lambda: ending.top(owner) == BOX, SCREEN_S, 0.1)
        texts.append(box_text(owner) if up else None)
        if not up or head not in texts[-1] or base not in texts[-1]:
            return fails + [f"{owner.name}: no {head!r} box for {base}: {texts[-1]!r} {ending.stack(owner)}"]
        owner.cmd({"cmd": "dismiss_popup"})
        fails += confirm(owner, screen, item, amount, button)
    ev["boxes"] = texts
    return fails


def run_row(name):
    tag, ports, base = ROWS[name]
    js = sep.bring_up(tag, ports, host_options=OPTIONS, client_options=OPTIONS)
    host, client = js.host, js.client
    owner, other = (client, host) if base == "ClientBase" else (host, client)
    owner_name, other_name = ("ClientPlayer", "HostPlayer") if owner is client else ("HostPlayer", "ClientPlayer")
    ev, fails = {"base": base}, []
    try:
        geo.slow_clock(host, client)
        build_prison(host, client, owner, base)
        fight(host, client, owner, base)
        money, failed = wallets(host), {gc.name: refusals(gc)["failCount"] for gc in (host, client)}
        fails += recovered_page(host, client, owner, other, base, ev)

        r = host.ok({"cmd": "base_report", "base": base})
        over = r["usedStores"] - r["availableStores"]
        screens = {}
        for gc in (other, owner):       # each OK opens all of its screens at once
            pressed = ending.press_ok(gc)
            assert pressed["pressed"], f"setup: {pressed}"
            ending.wait_until(lambda: "DebriefingState" not in ending.stack(gc), SCREEN_S, 0.05)
            screens[gc.name] = [s for s in ending.stack(gc) if s in BASE_SCREENS]
        ev["screens after the OK"] = screens
        if screens[other.name]:
            fails.append(f"{other.name}'s OK opened {base}'s screens: {screens[other.name]}")
        if screens[owner.name] != [REEQUIP, CONTAINMENT, BOX, STORAGE, BOX]:
            fails.append(f"{owner.name}'s OK did not open its {base}'s screens: {screens[owner.name]}")
            if STORAGE in screens[other.name]:      # what the other player can do there
                other.cmd({"cmd": "dismiss_popup"})
                confirm(other, STORAGE, RIFLE, math.ceil((over + CORPSE_ROOM) / RIFLE_SIZE), "Sell/Sack")
                time.sleep(0.5)
                ev[f"{other.name}'s sale"] = {**refusals(other), "rifles": stock(host, base, RIFLE),
                                              "dialog": other.cmd({"cmd": "coop_dialog_info"}).get("code")}
        else:
            had = wallets(host)
            fails += play_on(host, client, other, owner, ev)
            now = wallets(host)
            money = {p: money[p] + now[p] - had[p] for p in money}      # without the price of these orders
            fails += solve(owner, base, over, ev)
            fails += arrives(host, client, base, ALIEN, PRISON_ROOM, f"{owner.name}'s removal of a prisoner")
            ending.wait_until(lambda: ending.top(owner) == REEQUIP, SCREEN_S, 0.1)
            ev["not enough equipment"] = owner.cmd({"cmd": "followup_state"}).get("rows")
            if not ev["not enough equipment"]:
                fails.append(f"{owner.name}: the equipment screen lists nothing: {ending.stack(owner)}")
            for gc in (host, client):
                r = gc.ok({"cmd": "base_report", "base": base})
                if r["usedStores"] > r["availableStores"]:
                    fails.append(f"{gc.name}: {base} is still over its storage limit: {r['usedStores']}")
                reached, left = ending.drain(gc, timeout=SCREEN_S, interval=0.1)
                if not reached or any(s["top"] in BASE_SCREENS[:3] for s in left):
                    fails.append(f"{gc.name}: not back on the geoscape: {left} {ending.stack(gc)}")
            now = wallets(host)
            ev["money"] = {p: now[p] - money[p] for p in now}
            if not (ev["money"][owner_name] > 0 and ev["money"][other_name] == 0):
                fails.append(f"money: the sales changed the wallets by {ev['money']}, want only {owner_name} paid")
            sep.assert_same_world(host, client, name)
        ev["refused"] = {gc.name: refusals(gc) for gc in (host, client)}
        if any(ev["refused"][gc.name]["failCount"] != failed[gc.name] for gc in (host, client)):
            fails.append(f"refused: {ev['refused']}")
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
    print("PASS: the base's owner gets its screens after a battle")


if __name__ == "__main__":
    main()
