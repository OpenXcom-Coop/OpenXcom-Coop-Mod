"""test_host_refuses.py: what the host refuses from the second player's game, because no screen and no unchanged game
would send it.

Four boots. Every order and message is sent from the client, and the world is read on both machines.
Shared campaign:
  result_commands          the results that only the host's own clock makes (an item was built, a base is lost, a message
                           to show, ...): refused, one row for all of them. Control: the list commands and the
                           dogfight command of the second player's own screens are still taken.
  base_at_sea              base_new on water: refused, funds and bases unchanged.
  base_lift                base_new whose access lift is a hangar, or lies outside the base's grid: refused.
  base_not_underwater      base_new on dry land that says it is under water (other facilities can be built there): refused.
                           Control for all three: the same order with a proper lift on land is accepted.
  facility_needs           a facility without the base function it needs: refused. Control: accepted once it is there.
  facility_once            a facility over its maximum per base: refused. Control: the first one is accepted.
  facility_second_lift     a second access lift: refused.
  facility_screen_closes   the placing screen, held open with Shift, closes when the last allowed one is placed.
  craft_over_store_limit   "Enforce storage limits" on, a craft whose cargo does not fit the target base: refused.
                           Controls: a craft without cargo goes there, and the same craft once there is room.
Separate campaign ("Enforce storage limits" off):
  base_for_the_partner     base_new that names the host as the owner: the base is the sender's. A base key in the order
                           is ignored.
  goods_over_store_limit   goods that do not fit the target base: refused, as on the screen. Control: a craft whose
                           cargo does not fit still goes, because the screen asks that only with the option on.
  dogfight_of_the_partner  a dogfight command for the host's craft: the host's window does not change. Control: the
                           client's own craft obeys.
  landing_of_the_partner   an answer to the host's landing question: the question stays open.
Battle:
  order_seat               a battle order that names the host's player number moves no soldier of the host. Control: the
                           sender's own soldier obeys, whatever number the message names.
  end_turn_seat            an END TURN press that names the host's player number counts for the sender.
  fatal_vote_seat          an answer to the fatal wounds question that names the host's player number: the host's own
                           answer stays open.
ONE run; prints PASS / FAIL per row; exit 0 only if all pass, else 2.
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import separate_campaign_fixture  # noqa: E402
import session  # noqa: E402
import shared_fixture  # noqa: E402
import test_battle_end as tbe  # noqa: E402
import test_fatal_vote as fvt  # noqa: E402
import test_order_checks as orders  # noqa: E402
from harness import LAND_LAT, LAND_LON, GameClient, make_user_dir  # noqa: E402
from test_end_turn_tally import bring_up_lobby  # noqa: E402
from test_order_checks import BULKY, FAR, FIGHTER, TRANSPORT, World, check, give, poll, results  # noqa: E402

MOD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mods", "Coop_HostRefuses_Test")
PORTS_SHARED = (0, 0, 47393)
PORTS_SEPARATE = (0, 0, 47394)
SEA = {"lon": LAND_LON + 0.7, "lat": 0.0}   # checked below: water inside a region
LAND = {"lon": LAND_LON + 0.2, "lat": LAND_LAT + 0.1}
LIFT = {"liftType": "STR_ACCESS_LIFT", "liftX": 2, "liftY": 2}
# Everything the host's simulation sends the second player (SharedEcon::init, the commands without a check of their own).
RESULTS = ("df_open", "land_prompt", "land_close", "patrol_prompt", "alert", "geo_event",
           "alien_base_found", "base_damaged", "research_done", "research_fx", "research_grant", "research_effects",
           "world_extras", "fac_done", "prod_done", "transfer_arrived", "base_upkeep", "prod_fx", "day_tick",
           "soldier_fx", "unassign_wounded", "craft_lost", "alien_bases",
           "arc_research", "sel_sync", "base_destroyed", "month_scores")


def land_at(gc, point):
    return gc.ok(dict(point, cmd="globe_point"))["land"]


def result_commands(w):
    host, client = w.both
    index = w.index(client, FAR)
    names = lambda: [[b["name"] for b in w.bases(m)] for m in w.both]  # noqa: E731
    bases = names()
    taken = []
    for name in RESULTS:
        payload = {"name": FAR, "key": "buy|n|0|"}
        ok, why = w.answer(client, lambda n=name: client.ok({"cmd": "shared_cmd", "jcmd": n, "baseId": index,
                                                             "payload": payload}))
        if ok is not False:
            taken.append(name)
    print(f"EVIDENCE result_commands: {len(taken)} taken {taken}, last refusal {why!r}, bases {bases} -> {names()}")
    check("result_commands", not taken and names() == bases, f"taken={taken} bases={names()}")
    if names() != bases:
        raise SystemExit("the two worlds are different now: the later rows would prove nothing")
    key = {"key": f"buy|n|{w.index(client, 'HostBase')}|"}
    for name, payload in (("sel_open", key), ("sel_set", dict(key, row="i:STR_RIFLE", amount=1, eseq=1)),
                          ("sel_close", key), ("df_cmd", {"craftId": -1, "craftType": "", "baseId": index, "ufoId": -1,
                                                          "action": "standoff", "arg": -1})):
        w.accepted(f"result_commands control: {name}", client, name, "HostBase", payload)


def add_far(w, owner):
    """A second base on both machines. It has the facility that gives the base function of the fixture mod."""
    req = {"cmd": "add_base", "name": FAR, "lon": orders.FAR_LON, "lat": orders.FAR_LAT, "coopbaseid": 515151,
           "facilities": orders.FACILITIES + [{"type": "COOP_TEST_GIVES", "x": 2, "y": 1}]}
    if owner:
        req["ownerPlayerName"] = owner
    for gc in w.both:
        gc.ok(req)


def new_base(name, point, **more):
    return {**LIFT, "name": name, "fakeUnderwater": False, **point, **more}


def new_bases(w):
    host, client = w.both
    assert not land_at(host, SEA) and land_at(host, LAND), (SEA, LAND)
    count = lambda: [len(w.bases(m)) for m in w.both]  # noqa: E731
    w.refused("base_at_sea", client, "base_new", None, new_base("Atlantis", SEA), count)
    w.refused("base_lift: a hangar", client, "base_new", None, new_base("No Lift", LAND, liftType="STR_HANGAR"), count)
    w.refused("base_lift: outside the grid", client, "base_new", None, new_base("Far Lift", LAND, liftX=6), count)
    w.refused("base_not_underwater", client, "base_new", None, new_base("Wet Base", LAND, fakeUnderwater=True), count)
    w.accepted("base_* control: a base on land", client, "base_new", None, new_base("Dry Base", LAND))


def facilities(w):
    client = w.client
    count = lambda: [len(w.base(m, FAR)["facilities"]) for m in w.both]  # noqa: E731

    def build(kind, x, y):
        return {"facilityType": kind, "x": x, "y": y}
    w.refused("facility_needs", client, "fac_build", "HostBase", build("COOP_TEST_NEEDS", 1, 2),
              lambda: [len(w.base(m, "HostBase")["facilities"]) for m in w.both])
    w.accepted("facility_needs control: that base has it", client, "fac_build", FAR, build("COOP_TEST_NEEDS", 1, 2))
    w.accepted("facility_once control: the first", client, "fac_build", FAR, build("COOP_TEST_ONCE", 3, 1))
    w.refused("facility_once", client, "fac_build", FAR, build("COOP_TEST_ONCE", 3, 3), count)
    w.refused("facility_second_lift", client, "fac_build", FAR, build("STR_ACCESS_LIFT", 1, 3), count)


def craft_over_store_limit(w):
    client, home = w.client, "HostBase"
    room = w.report(w.host, FAR)
    fill = int((room["availableStores"] - room["usedStores"]) // 6)
    give(w, BULKY, fill, FAR)
    transport = next(c for c in w.base(client, home)["crafts"] if c["type"] == TRANSPORT)["id"]
    # The whole crew is the sender's: a craft with another player's soldiers aboard stays for that reason alone.
    orders.own_crew(w, [s["id"] for s in w.soldiers(client, home) if s["craftId"] == transport], 1)
    give(w, "STR_ROCKET_LAUNCHER", 12, home)  # 0.8 each
    w.order(client, "craft_equip", home, {"craftId": transport, "craftType": TRANSPORT, "item": "STR_ROCKET_LAUNCHER",
                                          "count": 12})
    room = [w.report(m, FAR) for m in w.both]
    cargo = [next(c for c in w.report(m, home)["crafts"] if c["id"] == transport)["items"] for m in w.both]
    print(f"EVIDENCE {FAR}: stores {[r['usedStores'] for r in room]} of {room[0]['availableStores']}; aboard {cargo}")
    assert room[0]["usedStores"] <= room[0]["availableStores"] and cargo[0].get("STR_ROCKET_LAUNCHER") == 12, (room, cargo)
    sent = {"to": FAR, "items": [], "soldiers": [], "crafts": [{"id": transport, "type": TRANSPORT}]}
    where = lambda: [w.craft(m, transport, TRANSPORT)[0] for m in w.both]  # noqa: E731
    w.refused("craft_over_store_limit", client, "transfer", home, sent, where)
    fighter = next(c for c in w.base(client, home)["crafts"] if c["type"] == FIGHTER)["id"]
    for m in w.both:  # no weapons, no cargo
        m.ok({"cmd": "spawn_craft", "base": home, "type": FIGHTER, "weapon": "NONE"})
    bare = max(c["id"] for c in w.base(client, home)["crafts"] if c["type"] == FIGHTER)
    assert bare != fighter
    w.accepted("craft_over_store_limit control: no cargo", client, "transfer", home,
               dict(sent, crafts=[{"id": bare, "type": FIGHTER}]))
    if where()[0] == home:
        w.accepted("craft_over_store_limit: make room", client, "sell", FAR, {"items": [{"rule": BULKY, "qty": 4}]})
        w.accepted("craft_over_store_limit control: there is room", client, "transfer", home, sent)


def placing_screen(w):
    """Shift keeps the placing screen open for the next one. After the last allowed one it closes."""
    client = w.client
    home = "HostBase"
    before = session.top_state(client)
    for kind, x, y, stays in (("COOP_TEST_GIVES", 4, 2, True), ("COOP_TEST_ONCE", 1, 2, False)):
        count = lambda k=kind: sum(f["type"] == k for f in w.base(client, home)["facilities"])  # noqa: E731
        out = client.ok({"cmd": "fac_build", "base": home, "facility": kind, "x": x, "y": y, "shift": True})
        built = poll(lambda: count() == 1)
        top = session.top_state(client)
        want = "PlaceFacilityState" if stays else before
        print(f"EVIDENCE facility_screen_closes: {kind} built={built} screen {before} -> {top} (want {want}) {out}")
        check("facility_screen_closes" + (" control: no maximum" if stays else ""), built and top == want,
              f"built={built} top={top}")
        if top != before:
            client.ok({"cmd": "dismiss_popup"})


def boot_shared():
    js = shared_fixture.bring_up("refuse_shared", PORTS_SHARED, mods=(MOD,), host_options=orders.OPTS,
                                 client_options=orders.OPTS)
    try:
        w = World(js, False)
        orders.slow(w)
        add_far(w, "")
        new_bases(w)
        facilities(w)
        placing_screen(w)
        craft_over_store_limit(w)
        shared_fixture.assert_world_equal(js.host, js.client, "refuse_shared")
        result_commands(w)
    finally:
        js.shutdown()


# ---- a Separate campaign --------------------------------------------------------------------------------------------

def base_for_the_partner(w):
    host, client = w.both
    key = w.base(host, "HostBase")["coopBaseId"]
    ok, why = w.order(client, "base_new", None, new_base("Gift Base", LAND, ownerPlayerName="HostPlayer", coopbaseid=key))
    poll(lambda: len(w.bases(client)) == len(w.bases(host)))
    made = [next(({k: b[k] for k in ("ownerPlayerName", "coopBaseId")} for b in w.bases(m) if b["name"] == "Gift Base"),
                 None) for m in w.both]
    print(f"EVIDENCE base_for_the_partner: accepted={ok} {why!r} made={made} key of HostBase={key}")
    check("base_for_the_partner", ok is True and made[0] == made[1] and made[0]["ownerPlayerName"] == "ClientPlayer"
          and made[0]["coopBaseId"] != key, made)


def goods_over_store_limit(w):
    client, home = w.client, "ClientBase"
    room = w.report(w.host, FAR)
    give(w, BULKY, int((room["availableStores"] - room["usedStores"]) // 6), FAR)
    give(w, BULKY, 1, home)
    room = w.report(w.host, FAR)
    print(f"EVIDENCE {FAR}: stores {room['usedStores']} of {room['availableStores']}")
    assert room["usedStores"] <= room["availableStores"] < room["usedStores"] + 6, room
    w.refused("goods_over_store_limit", client, "transfer", home, {"to": FAR, "items": [{"rule": BULKY, "qty": 1}]},
              lambda: [w.report(m, home)["storage"].get(BULKY, 0) for m in w.both])
    craft = next(c for c in w.report(client, home)["crafts"] if c["type"] == TRANSPORT)
    print(f"EVIDENCE aboard the transport: {craft['items']}")
    assert craft["items"], craft
    w.accepted("goods_over_store_limit control: a craft without the option", client, "transfer", home,
               {"to": FAR, "items": [], "soldiers": [], "crafts": [{"id": craft["id"], "type": TRANSPORT}]})


def dogfight_of_the_partner(w):
    host, client = w.both
    crafts = {n: next(c for c in w.base(host, n)["crafts"] if c["type"] == FIGHTER) for n in ("HostBase", "ClientBase")}
    ufos = {}
    for name, craft in crafts.items():
        b = w.base(host, name)
        ufos[name] = host.ok({"cmd": "spawn_ufo", "type": "STR_SMALL_SCOUT", "mission": "STR_ALIEN_RESEARCH",
                              "region": "STR_NORTH_AMERICA", "race": "STR_SECTOID", "trajectory": "P0", "state": "flying",
                              "speed": 1, "lon": b["lon"] + 0.03, "lat": b["lat"]})["ufo_id"]
    ids = set(ufos.values())
    client.wait_for("both UFOs on the client", lambda: ids <= {u["id"] for u in client.ok({"cmd": "geo_state"})["ufos"]})
    for name, craft in crafts.items():
        host.ok({"cmd": "start_test_dogfight", "base": name, "craft_id": craft["id"], "craft_type": FIGHTER,
                 "ufo_id": ufos[name]})

    def fight(gc, name):
        return next((d for d in gc.ok({"cmd": "dogfight_state"})["dogfights"] if d["base"] == name), None)
    client.wait_for("both dogfights", lambda: fight(host, "HostBase") and fight(client, "ClientBase"), timeout=60)

    def send(name, base_id, action):
        return w.order(client, "df_cmd", None, {"craftId": crafts[name]["id"], "craftType": FIGHTER, "baseId": base_id,
                                                "ufoId": ufos[name], "action": action, "arg": -1})
    keys = ("mode", "disengaging")

    def state():
        return {k: (fight(host, "HostBase") or {}).get(k) for k in keys}
    before = state()
    ok, why = send("HostBase", w.index(client, "HostBase"), "cautious")
    time.sleep(0.3)
    after = state()
    print(f"EVIDENCE dogfight_of_the_partner, its base named: accepted={ok} reason={why!r} {before} -> {after}")
    check("dogfight_of_the_partner (its base named)", ok is False and before == after, f"{before} -> {after}")
    # The base of a dogfight can be gone when its command arrives: the host drops that one without an answer.
    before = state()
    client.ok({"cmd": "shared_cmd", "jcmd": "df_cmd", "baseId": -1, "payload": {
        "craftId": crafts["HostBase"]["id"], "craftType": FIGHTER, "baseId": -1, "ufoId": ufos["HostBase"],
        "action": "aggressive", "arg": -1}})
    settled = w.host_settled()
    time.sleep(0.3)
    after = state()
    print(f"EVIDENCE dogfight_of_the_partner, no base named: host has read it={settled} {before} -> {after}")
    check("dogfight_of_the_partner (no base named)", settled and before == after, f"{before} -> {after}")
    send("ClientBase", w.index(client, "ClientBase"), "disengage")
    own = poll(lambda: (fight(host, "ClientBase") or {"disengaging": True})["disengaging"], 5)
    check("dogfight_of_the_partner control: the own craft", own, fight(host, "ClientBase"))
    for m in w.both:
        for _ in range(3):
            if m.ok({"cmd": "coop_dialog_info"}).get("present"):
                m.cmd({"cmd": "coop_dialog_back"})


def landing_of_the_partner(w):
    host, client = w.both
    craft = separate_campaign_fixture.fly_to_new_site(host, client, host)
    open_ = lambda: session.has_state(host, "ConfirmLandingState")  # noqa: E731
    dest = lambda: w.craft(host, craft["id"], TRANSPORT)[1]["destKind"]  # noqa: E731
    before = open_(), dest()
    twin = w.craft(client, craft["id"], TRANSPORT)[0]
    ok, why = w.order(client, "land_reply", "ClientBase", {"craftId": craft["id"], "craftType": TRANSPORT, "yes": False,
                                                           "patrol": True})
    time.sleep(0.3)
    after = open_(), dest()
    print(f"EVIDENCE landing_of_the_partner: craft of {twin}, accepted={ok} reason={why!r} (question open, goes to) "
          f"{before} -> {after}")
    check("landing_of_the_partner", ok is False and before == after == (True, "site"), f"{before} -> {after}")
    if after[0]:
        session.click_widget_ready(host, "NO")
        host.wait_for("the landing question closed", lambda: not open_())


def boot_separate():
    js = shared_fixture.bring_up("refuse_separate", PORTS_SEPARATE, mods=(MOD,), campaign_mode="coop")
    try:
        w = World(js, True)
        orders.slow(w)
        add_far(w, "ClientPlayer")
        base_for_the_partner(w)
        goods_over_store_limit(w)
        separate_campaign_fixture.assert_same_world(js.host, js.client, "refuse_separate")
        landing_of_the_partner(w)
        dogfight_of_the_partner(w)
    finally:
        js.shutdown()


# ---- a battle -------------------------------------------------------------------------------------------------------

def boot_battle():
    host = GameClient("host", 0, make_user_dir("refuse_battle_host"))
    client = GameClient("client", 0, make_user_dir("refuse_battle_client"))
    try:
        bring_up_lobby(host, client, "47395")
        session.drive_to_battlescape(host, client, {}, mission="STR_SMALL_SCOUT", seat_count=2,
                                     pre_ok=lambda h: h.ok({"cmd": "set_seed", "seed": 1}))
        session.pin_ai_neutral(host, client, tag="refuse_battle")
        battle = host.ok({"cmd": "event_state"})["battleId"]
        units = {u["id"]: u for u in session.battle_state(host)["units"]}
        mine = {seat: next(u["id"] for u in units.values() if u["coop"] == seat and u["faction"] == 0) for seat in (0, 1)}

        def kneeled(uid):
            return next(u["kneeled"] for u in session.battle_state(host)["units"] if u["id"] == uid)

        def kneel(uid, iseq):
            client.ok({"cmd": "send_peer_message", "message": {
                "state": "bt_intent", "iseq": iseq, "seat": 0, "actorId": uid, "kind": "kneel", "kneel": True,
                "tuBasis": 4}})
        before = {seat: kneeled(uid) for seat, uid in mine.items()}
        kneel(mine[0], 900001)
        kneel(mine[1], 900002)  # behind it on the same connection: its effect shows that both were read
        own = poll(lambda: kneeled(mine[1]), 5)
        after = {seat: kneeled(uid) for seat, uid in mine.items()}
        print(f"EVIDENCE order_seat: units {mine}, kneeling by player number {before} -> {after}")
        check("order_seat", before[0] is False and after[0] is False, f"{before} -> {after}")
        check("order_seat control: the sender's own soldier", own, after)

        def tally(gc):
            t = gc.ok({"cmd": "event_state"})["coopEndTurnTally"]
            return {k: t[k] for k in ("turn", "needed", "ready")}
        start = tally(host)

        def press(ready):
            client.ok({"cmd": "send_peer_message", "message": {
                "state": "bt_end_turn_ready", "battleId": battle, "seat": 0, "turn": start["turn"], "ready": ready}})
        press(True)
        seen = poll(lambda: (lambda t: t if t["ready"] else None)(tally(host)), 5)
        print(f"EVIDENCE end_turn_seat: {start} -> {seen}")
        check("end_turn_seat", seen and seen["ready"] == [1], f"{start} -> {seen}")
        press(False)
    finally:
        for gc in (host, client):
            gc.shutdown()


def boot_vote():
    seen = {}

    def answer_for_the_host(row):
        fvt.vote_open(row, [fvt.HOST_SOLDIER, fvt.CLIENT_SOLDIER], [0, 1])
        read = lambda: {k: fvt.fv(row.host).get(k) for k in ("voteId", "voters", "answers", "answersDropped")}  # noqa: E731
        before = read()
        row.client.ok({"cmd": "send_peer_message", "message": {
            "state": "bt_fatal_vote_answer", "battleId": row.host.ok({"cmd": "event_state"})["battleId"],
            "voteId": before["voteId"], "seat": 0, "yes": True}})
        poll(lambda: read() != before, 5)  # counted for the sender, or dropped
        after = read()
        print(f"EVIDENCE fatal_vote_seat: {before} -> {after}")
        seen["ok"] = not before["answers"] and before != after and "0" not in after["answers"]
        seen["why"] = f"{before} -> {after}"
    out = {}
    fvt.run_row("fatal_vote_seat", tbe.boot, answer_for_the_host, out, "47396", "refuse_vote")
    check("fatal_vote_seat", out.get("fatal_vote_seat") and seen.get("ok"), seen.get("why"))


def main():
    only = sys.argv[1:]
    for name, boot in (("shared", boot_shared), ("separate", boot_separate), ("battle", boot_battle),
                       ("vote", boot_vote)):
        if not only or name in only:
            boot()
    failed = [n for n, ok in results if not ok]
    print(f"RESULT {len(results) - len(failed)}/{len(results)} passed" + (f"; failed: {failed}" if failed else ""))
    sys.exit(2 if failed else 0)


if __name__ == "__main__":
    main()
