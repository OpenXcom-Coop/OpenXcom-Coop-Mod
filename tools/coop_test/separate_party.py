"""Steps for tests of a Separate campaign with two, three or four games, on top of party.py: wallets, an order with its
answer, soldiers who fly as guests on another player's craft, and a craft of any player that lands at a mission site.

A seat is a number (0 = host). Every wait here names the seats that did not get there (Party.wait_all).
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import geo  # noqa: E402
import session  # noqa: E402

SKYRANGER = "STR_SKYRANGER"
REFUSED = "STR_COOP_ACTION_REFUSED"
NET_S = 30          # an order is in every world
QUIET_S = 1.0       # long enough for a wrongly addressed message to arrive


def top(gc):
    return session.top_state(gc)


def stack(gc):
    return session.states_stripped(gc)


def world(gc):
    return gc.ok({"cmd": "geo_state"})


def base(gc, name):
    return next(b for b in world(gc)["bases"] if b["name"] == name)


def base_index(gc, name):
    return [b["name"] for b in world(gc)["bases"]].index(name)


def owners(gc):
    """{base: owner's name} of one machine's world."""
    return {b["name"]: b["ownerPlayerName"] for b in world(gc)["bases"]}


def wallets(gc):
    """{player's name: money}, as this machine knows it."""
    return gc.ok({"cmd": "month_report"})["playerFunds"]


def under_way(gc, name, item):
    """How many pieces of the item are on their way to this base."""
    return sum(t["qty"] for t in base(gc, name)["transfers"] if t["rule"] == item)


def soldiers(gc, name):
    return next(b["soldiers"] for b in gc.ok({"cmd": "get_soldiers"})["bases"] if b["name"] == name)


def order(gc, command, base_name, payload):
    """An order as this player's game sends it, without the checks of a screen before it."""
    gc.ok({"cmd": "shared_cmd", "jcmd": command, "baseId": base_index(gc, base_name), "payload": payload})


def refusals(gc):
    r = gc.ok({"cmd": "shared_stats"})
    return r["failCount"], r["lastFail"]


def answers(gc):
    """(orders answered with yes, orders refused) that this machine heard of."""
    r = gc.ok({"cmd": "shared_stats"})
    return r["okCount"], r["failCount"]


def texts(gc):
    return " | ".join(w["text"].replace("\n", " ") for w in gc.ok({"cmd": "list_widgets"})["widgets"]
                      if w.get("visible") and w.get("text"))


def fund_all(p, amount):
    """The same money for every player, in every world."""
    for gc in p.all:
        for name in p.names:
            gc.ok({"cmd": "set_funds", "player": name, "value": amount})


def seat_guests(p, owner, guests):
    """guests {seat: number}: that many soldiers of each of these players move to the owner's first base and sit down in
    its Skyranger. Two of the owner's soldiers stay aboard. Returns {seat: [soldier ids]}, the owner's too."""
    where = p.bases[owner]
    craft = next(c for c in base(p.host, where)["crafts"] if c["type"] == SKYRANGER)
    crew = {}

    def aboard(gc):
        return {s["id"]: s["owner"] for s in soldiers(gc, where) if (s["craft"], s["craftId"]) == (SKYRANGER, craft["id"])}

    def sit(seat, sid, on):
        p.seat(seat).ok({"cmd": "craft_assign", "base": where, "craft_id": craft["id"], "craft_type": SKYRANGER,
                         "soldier_id": sid, "on": on})
    own = sorted(s["id"] for s in soldiers(p.host, where) if s["owner"] == owner)
    crew[owner] = own[:2]
    for sid in list(aboard(p.host)):
        if sid not in crew[owner]:
            sit(owner, sid, False)
    p.wait_all("two of the owner's soldiers are aboard", lambda gc: sorted(aboard(gc)) == crew[owner], timeout=NET_S)
    for seat, count in guests.items():
        crew[seat] = sorted(s["id"] for s in soldiers(p.host, p.bases[seat]) if s["owner"] == seat)[-count:]
        for s in soldiers(p.host, p.bases[seat]):       # a soldier leaves its own craft before it moves
            if s["id"] in crew[seat] and s["craft"]:
                p.seat(seat).ok({"cmd": "craft_assign", "base": p.bases[seat], "craft_id": s["craftId"],
                                 "craft_type": s["craft"], "soldier_id": s["id"], "on": False})
        p.host.wait_for("the guests of seat %d are free" % seat, lambda n=seat: not any(
            s["craft"] for s in soldiers(p.host, p.bases[n]) if s["id"] in crew[n]) or None, timeout=NET_S)
        order(p.seat(seat), "transfer", p.bases[seat], {
            "toBaseId": base_index(p.seat(seat), where), "soldiers": crew[seat], "items": [], "crafts": [],
            "scientists": 0, "engineers": 0})
    p.wait_all("the guests are on their way", lambda gc: gc.ok({"cmd": "incoming_transfers", "base": where})["soldiers"]
               == sum(guests.values()), timeout=NET_S)
    p.host.ok({"cmd": "force_transfer_arrivals", "base": where})
    everybody = {sid: seat for seat, ids in crew.items() for sid in ids}
    p.wait_all("the guests are in the base", lambda gc: set(everybody) <= {s["id"] for s in soldiers(gc, where)},
               timeout=NET_S)
    close_windows(p)        # each player gets a note about the own soldiers' arrival
    for seat in guests:
        for sid in crew[seat]:
            sit(seat, sid, True)
    p.wait_all("everybody is aboard", lambda gc: aboard(gc) == everybody, timeout=NET_S)
    return crew


def fly_to_site(p, owner):
    """A terror site next to the owner's base, and the owner's Skyranger at it: it lands with the host's next step.
    Returns the craft."""
    where = base(p.host, p.bases[owner])
    craft = next(c for c in where["crafts"] if c["type"] == SKYRANGER)
    site = p.host.ok({"cmd": "spawn_mission_site", "mission": "STR_ALIEN_TERROR", "deployment": "STR_TERROR_MISSION",
                      "race": "STR_SECTOID", "hours": 240, "lon": where["lon"] + 0.35, "lat": where["lat"] + 0.10})["site_id"]
    p.wait_all("the site is on every globe", lambda gc: any(s["id"] == site for s in world(gc)["missionSites"]),
               timeout=NET_S)
    # an empty transport may land without a question: one real item, by the owner's own order
    p.seat(owner).ok({"cmd": "craft_equip", "base": p.bases[owner], "craft_id": craft["id"], "item": "STR_RIFLE", "count": 1})
    p.host.wait_for("a rifle is aboard", lambda: next(
        c for c in p.host.ok({"cmd": "base_report", "base": p.bases[owner]})["crafts"] if c["id"] == craft["id"])["items"]
        .get("STR_RIFLE") or None, timeout=NET_S, interval=0.1)
    for gc in p.clients + [p.host]:
        gc.ok({"cmd": "craft_force", "base": p.bases[owner], "craft_id": craft["id"], "craft_type": SKYRANGER,
               "status": "STR_OUT", "fuel": 999999, "lowFuel": False, "lon": where["lon"] + 0.34,
               "lat": where["lat"] + 0.10, "dest": "site:%d" % site})
    return craft


def wait_landing_question(p, owner):
    """The clock runs until the owner reads "ready to land"."""

    def asked():
        if session.has_state(p.seat(owner), "ConfirmLandingState"):
            return True
        for gc in p.all:
            geo.drain_popups(gc, interest=geo.popup("ConfirmLandingState"))
            if geo.on_geoscape(gc):
                gc.cmd({"cmd": "geo_set_speed", "idx": 2})
        return None
    p.seat(owner).wait_for("the landing question at seat %d" % owner, asked, timeout=120, interval=0.2)
    p.slow_clock()


def land(p, owner):
    """The owner says YES. Every game ends on the battlescape, turn 1."""
    p.seat(owner).ok({"cmd": "confirm_landing"})
    p.wait_all("everybody is in the battle", lambda gc: gc.cmd({"cmd": "battle_state"}).get("inBattle"), timeout=180,
               interval=0.3)
    p.enter_battle()


def battle_seats(gc):
    """{soldier id: seat that commands it} of the soldiers in the battle. A soldier's unit has the soldier's id."""
    return {u["id"]: u["coop"] for u in session.battle_state(gc)["units"] if u["isPlayerSoldier"]}


def close_windows(p):
    """Every game closes the windows over its globe, as its player would. Ends with everybody on the globe."""
    def on_globe(gc):
        shown = top(gc)
        if shown == "CoopState":
            gc.cmd({"cmd": "coop_dialog_back"})
        elif shown != "GeoscapeState":
            gc.cmd({"cmd": "dismiss_popup"})
        return shown == "GeoscapeState"
    p.wait_all("the globe with no window over it", on_globe, timeout=NET_S)
    p.wait_globe()


def quiet(seconds=QUIET_S):
    """Time for a message that must not come."""
    time.sleep(seconds)
