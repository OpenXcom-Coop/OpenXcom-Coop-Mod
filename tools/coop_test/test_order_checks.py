"""test_order_checks.py: what the host accepts and refuses when a player's order arrives.

Two boots. Every order is sent from the client (some also from the host), the row waits for the answer, and the world
is read on both machines. Two kinds of rows:

A changed game must not get more than the screens offer (raw orders and messages):
  staff_below_zero            transfer with -1000 scientists: refused, funds unchanged (it paid the sender).
  item_sold_twice             one stock, two sell rows of it: refused, funds and stock unchanged. Control: one row sells.
  craft_sold_twice            one craft in two sell rows: refused.
  prisoner_sold_twice         one live alien in two containment rows: refused.
  soldier_sent_twice          one soldier in two transfer rows: refused.
  not_for_sale                an item without a purchase price: refused.
  monthly_limit               limit 2 (fixture mod): 2 rows of it that hold 3 refused, 2 accepted, 1 more refused.
  soldier_from_message        a hire order that carries a ready made soldier: the host rolls its own soldier.
  old_gift_message_ignored    the retired gift message that carries a ready made soldier: the host adds none.
  roster_message_ignored      battle_roster_contrib in a campaign: the host stores nothing.
  gift_checks                 the partner's soldier and an unknown player number: refused. Control: the own soldier.
  vote_seat                   a vote_cast that names the host's seat counts for the sender only.
  seat_of_the_connection      a Separate order that names seat 0 is judged as the sender's.
  craft_of_the_partner        a flight order that names the sender's base but the host's craft: refused.
  monthly_report_from_client  the host keeps its month, its countries' funding and its screens.
  kick_from_client            the host stays connected.
A player who does nothing wrong must not be refused:
  too_many_people_buys_goods  one person over the living space, both players buy ammunition: bought.
                              Control: a hire is still refused.
  too_many_craft_buys_goods   more craft than hangars: ammunition is bought. Control: a craft is still refused.
  full_stores_takes_people    a scientist moves to a base over its storage limit ("Enforce storage limits" on).
  flying_craft_transfer       a craft in the air: it keeps flying to its point, its home and its crew's home change, no
                              transfer, no distance price. Sent back while it returns: it turns to its new home. The
                              whole crew is the ordering player's (a craft with others aboard stays, see
                              test_craft_transfer_others_aboard.py).
                              Control: without the fuel to reach the base the order is refused.
  critical_stores_sale        400 rifles on the way put a base far over its limit: the sell screen lists them and the
                              goods aboard craft, and both players can sell all of them.
  refusal_is_a_sentence       a refused sale shows a sentence, not an id.
ONE run; prints PASS / FAIL per row; exit 0 only if all pass, else 2.
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import separate_campaign_fixture  # noqa: E402
import session  # noqa: E402
import shared_fixture  # noqa: E402
from harness import LAND_LAT, LAND_LON  # noqa: E402

MOD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mods", "Coop_OrderChecks_Test")
PORTS_SHARED = (0, 0, 47391)
PORTS_SEPARATE = (0, 0, 47392)
OPTS = {"storageLimitsEnforced": True, "canTransferCraftsWhileAirborne": True, "canSellLiveAliens": True}
FAR = "Far Base"
FAR_LON, FAR_LAT = LAND_LON + 0.6, LAND_LAT
POINT = {"lon": LAND_LON + 0.3, "lat": LAND_LAT + 0.5}  # off the line between the two bases, inside the transport's range
AMMO = "STR_RIFLE_CLIP"         # small and always for sale
LIMITED = "STR_SMOKE_GRENADE"   # monthlyBuyLimit 2 in the fixture mod
UNSOLD = "STR_ALIEN_ALLOYS"     # no purchase price
ALIEN = "STR_SECTOID_SOLDIER"   # a live alien
BULKY = "STR_TANK_CANNON"       # storage size 6
TRANSPORT = "STR_SKYRANGER"
FIGHTER = "STR_INTERCEPTOR"
FACILITIES = [{"type": "STR_ACCESS_LIFT", "x": 2, "y": 2}, {"type": "STR_LIVING_QUARTERS", "x": 3, "y": 2},
              {"type": "STR_GENERAL_STORES", "x": 2, "y": 3}, {"type": "STR_HANGAR", "x": 0, "y": 0},
              {"type": "STR_HANGAR", "x": 4, "y": 0}]
ITEM, CRAFT, SOLDIER, SCIENTIST = 0, 1, 2, 3  # Transfer.h's kinds

results = []


def check(name, ok, detail):
    results.append((name, bool(ok)))
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else ": " + str(detail)), flush=True)


def poll(pred, timeout=20.0, interval=0.05):
    deadline = time.time() + timeout
    while True:
        value = pred()
        if value or time.time() >= deadline:
            return value
        time.sleep(interval)


class World:
    """One running campaign and the reads the rows share."""

    def __init__(self, js, separate):
        self.js, self.host, self.client, self.separate = js, js.host, js.client, separate
        self.both = (js.host, js.client)

    def bases(self, gc):
        return gc.ok({"cmd": "geo_state"})["bases"]

    def index(self, gc, name):
        return [b["name"] for b in self.bases(gc)].index(name)

    def base(self, gc, name):
        return next(b for b in self.bases(gc) if b["name"] == name)

    def report(self, gc, name):
        return gc.ok({"cmd": "base_report", "base": name})

    def funds(self, gc):
        if not self.separate:
            return {"world": gc.ok({"cmd": "geo_state"})["funds"]}
        return {p["name"]: p["funds"] for p in gc.ok({"cmd": "separate_profile_state"})["players"]}

    def craft(self, gc, craft_id, kind):
        """(name of the base that owns it, its geo_state row) or (None, None)."""
        for b in self.bases(gc):
            for c in b["crafts"]:
                if c["id"] == craft_id and c["type"] == kind:
                    return b["name"], c
        return None, None

    def soldiers(self, gc, name):
        return next(b for b in gc.ok({"cmd": "get_soldiers"})["bases"] if b["name"] == name)["soldiers"]

    def answer(self, gc, send):
        """Runs send() and waits for this machine's answer to it: (accepted, reason)."""
        st0 = gc.ok({"cmd": "shared_stats"})
        send()

        def done():
            st = gc.ok({"cmd": "shared_stats"})
            if st["failCount"] > st0["failCount"]:
                return (False, st["lastFail"])
            # the host counts its own applied orders; the client gets an ok and the broadcast
            if st["applyCount"] > st0["applyCount"] and (gc is self.host or st["okCount"] > st0["okCount"]):
                return (True, "")
            return None

        out = poll(done) or (None, "no answer")
        for m in self.both:  # a refusal opens a box on the sender's screen
            if m.ok({"cmd": "coop_dialog_info"}).get("present"):
                m.cmd({"cmd": "coop_dialog_back"})
        return out

    def order(self, gc, cmd, base, payload):
        index = self.index(gc, base) if base else -1
        payload = dict(payload)
        if "to" in payload:
            payload["toBaseId"] = self.index(gc, payload.pop("to"))
        return self.answer(gc, lambda: gc.ok({"cmd": "shared_cmd", "jcmd": cmd, "baseId": index, "payload": payload}))

    def raw(self, message):
        """One message from the client straight to the host."""
        self.client.ok({"cmd": "send_peer_message", "message": message})

    def host_settled(self):
        """After raw(): an accepted order behind it on the same connection proves that the host has read it."""
        base = "ClientBase" if self.separate else "HostBase"
        return self.order(self.client, "base_rename", base, {"name": base})[0]

    def refused(self, name, gc, cmd, base, payload, extra=lambda: None):
        """The order is refused and neither the funds nor extra() change on either machine."""
        before = [self.funds(m) for m in self.both], extra()
        ok, why = self.order(gc, cmd, base, payload)
        after = [self.funds(m) for m in self.both], extra()
        print(f"EVIDENCE {name}: accepted={ok} reason={why!r} before={before} after={after}")
        check(name, ok is False and before == after, f"accepted={ok} before={before} after={after}")
        return why

    def accepted(self, name, gc, cmd, base, payload):
        ok, why = self.order(gc, cmd, base, payload)
        print(f"EVIDENCE {name}: accepted={ok} reason={why!r}")
        check(name, ok is True, f"accepted={ok} reason={why!r}")
        return ok


def slow(w):
    for gc in w.both:
        gc.ok({"cmd": "geo_set_speed", "idx": 0})


def add_far(w, owner):
    req = {"cmd": "add_base", "name": FAR, "lon": FAR_LON, "lat": FAR_LAT, "coopbaseid": 515151, "facilities": FACILITIES}
    if owner:
        req["ownerPlayerName"] = owner
    for gc in w.both:
        gc.ok(req)


def give(w, item, count, base):
    for gc in w.both:
        gc.ok({"cmd": "give_items", "item": item, "count": count, "base": base})


def buy(kind, rule, qty, **more):
    return {"items": [dict({"type": kind, "rule": rule, "qty": qty}, **more)]}


# ---- a changed game -------------------------------------------------------------------------------------------------

def changed_game_shared(w):
    host, client = w.both
    home = "HostBase"
    w.refused("staff_below_zero", client, "transfer", home,
              {"to": FAR, "items": [], "soldiers": [], "crafts": [], "scientists": -1000, "engineers": 0})

    stock = w.report(host, home)["storage"].get("STR_RIFLE", 0)
    row = {"rule": "STR_RIFLE", "qty": stock}
    left = lambda: [w.report(m, home)["storage"].get("STR_RIFLE", 0) for m in w.both]  # noqa: E731
    w.refused("item_sold_twice", client, "sell", home, {"items": [row, row]}, left)
    w.accepted("item_sold_twice control: one row", client, "sell", home, {"items": [dict(row, qty=1)]})

    fighter = next(c for c in w.base(host, home)["crafts"] if c["type"] == FIGHTER)
    twice = [{"id": fighter["id"], "type": FIGHTER}] * 2
    crafts = lambda: [len(w.base(m, home)["crafts"]) for m in w.both]  # noqa: E731
    w.refused("craft_sold_twice", client, "sell", home, {"items": [], "crafts": twice}, crafts)

    give(w, ALIEN, 1, home)
    w.refused("prisoner_sold_twice", client, "containment", home,
              {"prisoners": [{"rule": ALIEN, "qty": 1}] * 2, "sell": True},
              lambda: [w.report(m, home)["storage"].get(ALIEN, 0) for m in w.both])
    w.accepted("prisoner_sold_twice control: one row", client, "containment", home,
               {"prisoners": [{"rule": ALIEN, "qty": 1}], "sell": True})

    # a new shared campaign's soldiers all belong to the host, who gives one of them to the client
    free = [s for s in w.soldiers(host, home) if s["owner"] == 0][:2]
    for man in free:
        if man["craftId"] != -1:  # the start soldiers sit in the transport
            w.order(host, "craft_assign", home, {"craftId": man["craftId"], "craftType": TRANSPORT,
                                                 "soldierId": man["id"], "soldierOwner": 0, "onOff": False})
    mine, other = (man["id"] for man in free)
    w.accepted("gift_checks control: the host's own soldier", host, "soldier_gift", home, {"soldierId": mine, "newOwner": 1})
    w.refused("soldier_sent_twice", client, "transfer", home, {"to": FAR, "items": [], "soldiers": [other, other]},
              lambda: [len(w.soldiers(m, home)) for m in w.both])

    count = lambda: [len(w.base(m, home)["transfers"]) for m in w.both]  # noqa: E731
    w.refused("not_for_sale", client, "buy", home, buy(ITEM, UNSOLD, 5), count)

    w.refused("monthly_limit: 2 rows, 3 pieces", client, "buy", home,
              {"items": [{"type": ITEM, "rule": LIMITED, "qty": 2}, {"type": ITEM, "rule": LIMITED, "qty": 1}]}, count)
    w.accepted("monthly_limit control: 2 pieces", client, "buy", home, buy(ITEM, LIMITED, 2))
    w.refused("monthly_limit: 1 more this month", client, "buy", home, buy(ITEM, LIMITED, 1), count)

    forged = "soldier:\n  type: STR_SOLDIER\n  id: 900001\n  name: Forged Recruit\n  armor: STR_NONE_UC\n"
    ok, why = w.order(client, "buy", home, buy(SOLDIER, "STR_SOLDIER", 1, soldiers=[forged]))
    names = [[t.get("soldierName") for t in m.ok({"cmd": "geo_event_probe"})["hq"]["transfers"]
              if t["type"] == SOLDIER] for m in w.both]
    print(f"EVIDENCE soldier_from_message: accepted={ok} reason={why!r} soldiers on the way per machine={names}")
    check("soldier_from_message", ok is True and names[0] == names[1] and len(names[0]) == 1
          and "Forged Recruit" not in names[0], f"accepted={ok} names={names}")

    w.raw({"state": "battle_roster_contrib", "seat": 0, "baseId": 0, "craftId": 1, "craftType": TRANSPORT,
           "soldiers": [forged]})
    settled = w.host_settled()
    contrib = host.ok({"cmd": "event_state"})["guestContrib"]
    print(f"EVIDENCE roster_message_ignored: host answered={settled} store={contrib}")
    check("roster_message_ignored", settled and not contrib["recvSeats"], contrib)

    w.raw({"state": "giftSoldier", "soldier_id": 900001, "owner": 0, "unit_id": 0, "station_base_id": 0,
           "soldier_yaml": forged})
    settled = w.host_settled()
    added = [(b["name"], s["name"]) for b in host.ok({"cmd": "get_soldiers"})["bases"] for s in b["soldiers"]
             if s["id"] == 900001 or s["name"] == "Forged Recruit"]
    print(f"EVIDENCE old_gift_message_ignored: host answered={settled} added={added}")
    check("old_gift_message_ignored", settled and not added, added)

    owner = lambda sid: [next(s["owner"] for s in w.soldiers(m, home) if s["id"] == sid) for m in w.both]  # noqa: E731
    partners = next(s["id"] for s in w.soldiers(client, home) if s["owner"] == 0)
    w.refused("gift_checks: the partner's soldier", client, "soldier_gift", home,
              {"soldierId": partners, "newOwner": 1}, lambda: owner(partners))
    w.refused("gift_checks: no such player", client, "soldier_gift", home,
              {"soldierId": mine, "newOwner": 7}, lambda: owner(mine))
    w.accepted("gift_checks control: the client's own soldier", client, "soldier_gift", home,
               {"soldierId": mine, "newOwner": 0})
    w.order(host, "soldier_gift", home, {"soldierId": mine, "newOwner": 1})  # the later rows need a soldier of the client

    host.ok({"cmd": "vote_request"})
    vote = poll(lambda: (lambda v: v if v["active"] else None)(client.ok({"cmd": "vote_state"})))
    before = host.ok({"cmd": "vote_state"})["votes"]
    # NO in the host's name: with the host's own YES already counted a second choice of that seat is dropped, so the
    # client's seat must be the one that voted.
    w.raw({"state": "vote_cast", "vote_id": vote["id"], "from": 0, "yes": False})
    w.host_settled()
    after = host.ok({"cmd": "vote_state"})["votes"]
    print(f"EVIDENCE vote_seat: votes on the host {before} -> {after}")
    check("vote_seat", before[0] == after[0] and after[1] != before[1], f"{before} -> {after}")
    for m in w.both:
        poll(lambda m=m: m.ok({"cmd": "vote_state"})["finished"])
        m.cmd({"cmd": "vote_close"})


def changed_game_separate(w):
    host, client = w.both
    index = w.index(client, "HostBase")
    rifles = lambda: [w.report(m, "HostBase")["storage"].get("STR_RIFLE", 0) for m in w.both]  # noqa: E731
    before = [w.funds(m) for m in w.both], rifles()
    ok, why = w.answer(client, lambda: w.raw({
        "state": "separate_cmd", "cmd": "sell", "seq": 900001, "seat": 0, "baseId": index,
        "payload": {"items": [{"rule": "STR_RIFLE", "qty": 1}]}}))
    after = [w.funds(m) for m in w.both], rifles()
    print(f"EVIDENCE seat_of_the_connection: accepted={ok} reason={why!r} before={before} after={after}")
    check("seat_of_the_connection", ok is False and before == after, f"accepted={ok} before={before} after={after}")

    fighter = next(c for c in w.base(host, "HostBase")["crafts"] if c["type"] == FIGHTER)
    status = lambda: [w.craft(m, fighter["id"], FIGHTER)[1]["status"] for m in w.both]  # noqa: E731
    w.refused("craft_of_the_partner", client, "craft_launch", "ClientBase",
              dict(POINT, craftId=fighter["id"], craftType=FIGHTER, targetType="point"), status)


def monthly_report_from_client(w):
    host = w.host

    def view():
        t = host.ok({"cmd": "geo_state"})["time"]
        funding = [c["funding"] for c in host.ok({"cmd": "month_report"})["countries"]]
        return t["month"], t["year"], funding, session.top_state(host)
    before = view()
    w.raw({"state": "monthly_report", "monthsPassed": 7, "month": 9, "year": 2005,
           "countries": [{"type": "STR_USA"}], "regions": []})
    try:
        settled = w.host_settled()
        time.sleep(0.5)  # the window opens in the frame after the message
        after = view()
    except (OSError, RuntimeError, ConnectionError) as e:
        settled, after = False, f"the host no longer answers ({type(e).__name__})"
    print(f"EVIDENCE monthly_report_from_client: before={before} after={after}")
    check("monthly_report_from_client", settled and before == after, f"{before} -> {after}")


def kick_from_client(w):
    w.raw({"state": "kick_player"})
    settled = w.host_settled()
    top = session.top_state(w.host)
    print(f"EVIDENCE kick_from_client: the host still answers={settled} top={top}")
    check("kick_from_client", settled and top != "CoopState", f"settled={settled} top={top}")


# ---- a player who does nothing wrong --------------------------------------------------------------------------------

def too_many_people(w, gc, base):
    who = f"{gc.name} at {base}"
    r = w.report(gc, base)
    extra = r["availableQuarters"] - r["usedQuarters"] + 1
    seat = 0 if gc is w.host else 1
    if extra > 0:
        # The same soldiers on both machines: one seed and one id counter (a hire counts on the host only).
        next_id = w.host.ok({"cmd": "custom_counters", "names": ["STR_SOLDIER"]})["counters"]["STR_SOLDIER"]
        for m in w.both:
            m.ok({"cmd": "set_custom_counter", "name": "STR_SOLDIER", "value": next_id})
            m.ok({"cmd": "set_seed", "seed": 7})
            m.ok({"cmd": "spawn_soldier", "base": base, "type": "STR_SOLDIER", "owner": seat, "count": extra})
    r = w.report(gc, base)
    print(f"EVIDENCE {who}: people {r['usedQuarters']} of {r['availableQuarters']}, "
          f"stores {r['usedStores']} of {r['availableStores']}")
    assert r["usedQuarters"] == r["availableQuarters"] + 1 and r["usedStores"] < r["availableStores"], r
    w.accepted(f"too_many_people_buys_goods ({who})", gc, "buy", base, buy(ITEM, AMMO, 1))
    w.refused(f"too_many_people_buys_goods control: a hire ({who})", gc, "buy", base, buy(SCIENTIST, "", 1))


def too_many_craft(w, gc, base):
    r = w.report(gc, base)
    for _ in range(r["availableHangars"] - r["usedHangars"] + 1):
        for m in w.both:
            m.ok({"cmd": "spawn_craft", "base": base, "type": FIGHTER, "weapon": "NONE"})  # weapons would fill the stores
    r = w.report(gc, base)
    print(f"EVIDENCE {base}: craft {r['usedHangars']} for {r['availableHangars']} hangars")
    assert r["usedHangars"] > r["availableHangars"], r
    w.accepted("too_many_craft_buys_goods", gc, "buy", base, buy(ITEM, AMMO, 1))
    w.refused("too_many_craft_buys_goods control: a craft", gc, "buy", base, buy(CRAFT, FIGHTER, 1))


def full_stores_takes_people(w, gc, home):
    give(w, BULKY, 20, FAR)
    r = w.report(gc, FAR)
    assert r["usedStores"] > r["availableStores"], r
    w.accepted("full_stores_takes_people", gc, "transfer", home, {"to": FAR, "items": [], "scientists": 1})
    w.refused("full_stores_takes_people control: goods", gc, "transfer", home,
              {"to": FAR, "items": [{"rule": AMMO, "qty": 1}]})


def flying_craft(w, gc, home):
    seat = 0 if gc is w.host else 1
    craft_id = next(c for c in w.base(gc, home)["crafts"] if c["type"] == TRANSPORT)["id"]
    ref = {"craftId": craft_id, "craftType": TRANSPORT}
    man = next(s for s in w.soldiers(gc, home) if s["owner"] == seat)
    if man["craftId"] != craft_id:
        ok = w.order(gc, "craft_assign", home, dict(ref, soldierId=man["id"], onOff=True, soldierOwner=seat))
        assert ok[0], ok
    man = man["id"]
    others = {s["id"]: s["owner"] for s in w.soldiers(gc, home) if s["craftId"] == craft_id and s["owner"] != seat}
    own_crew(w, others, seat)
    try:
        flying_craft_with_own_crew(w, gc, home, seat, craft_id, ref, man)
    finally:
        for sid, owner in others.items():
            own_crew(w, [sid], owner)


def own_crew(w, soldiers, seat):
    for m in w.both:
        for sid in soldiers:
            m.ok({"cmd": "set_soldier_owner", "soldier_id": sid, "owner": seat})


def flying_craft_with_own_crew(w, gc, home, seat, craft_id, ref, man):
    ok = w.order(gc, "craft_launch", home, dict(POINT, targetType="point", **ref))
    assert ok[0], ok

    def view(m):
        base, c = w.craft(m, craft_id, TRANSPORT)
        crew_home = next((b["name"] for b in m.ok({"cmd": "get_soldiers"})["bases"]
                          if any(s["id"] == man and s["owner"] == seat for s in b["soldiers"])), None)
        return {"base": base, "status": c and c["status"], "dest": c and c["destKind"], "crew": crew_home,
                "transfers": [len(w.base(m, n)["transfers"]) for n in (home, FAR)]}
    start = view(w.host)
    payload = {"to": FAR, "items": [], "soldiers": [], "crafts": [{"id": craft_id, "type": TRANSPORT}]}

    funds = [sum(w.funds(m).values()) for m in w.both]
    ok, why = w.order(gc, "transfer", home, payload)
    want = dict(start, base=FAR, crew=FAR)
    seen = poll(lambda: (lambda v: v if v == [want, want] else None)([view(m) for m in w.both]), 5) \
        or [view(m) for m in w.both]
    paid = [a - sum(w.funds(m).values()) for a, m in zip(funds, w.both)]
    print(f"EVIDENCE flying_craft_transfer ({gc.name}): accepted={ok} {why!r} paid={paid}\n  before {start}\n  host   {seen[0]}"
          f"\n  client {seen[1]}")
    check(f"flying_craft_transfer ({gc.name})", ok is True and seen == [want, want] and paid == [1, 1],
          f"accepted={ok} paid={paid} want={want} seen={seen}")
    if ok is not True or seen[0]["base"] != FAR:
        return
    for m in w.both:  # away from both bases, or the craft lands at once
        m.ok({"cmd": "craft_force", "craft_id": craft_id, "craft_type": TRANSPORT, **POINT})
    ok = w.order(gc, "craft_return", FAR, ref)
    assert ok[0], ok
    back = {"to": home, "items": [], "soldiers": [], "crafts": payload["crafts"]}
    ok, why = w.order(gc, "transfer", FAR, back)
    want = dict(start, base=home, crew=home, dest="base")
    seen = poll(lambda: (lambda v: v if v == [want, want] else None)([view(m) for m in w.both]), 5) \
        or [view(m) for m in w.both]
    print(f"EVIDENCE flying_craft_transfer, returning ({gc.name}): accepted={ok} {why!r} seen={seen}")
    check(f"flying_craft_transfer: a returning craft turns to its new home ({gc.name})",
          ok is True and seen == [want, want], f"accepted={ok} {why!r} want={want} seen={seen}")
    for m in w.both:
        m.ok({"cmd": "craft_force", "craft_id": craft_id, "craft_type": TRANSPORT, "fuel": 1})
    w.refused(f"flying_craft_transfer control: no fuel ({gc.name})", gc, "transfer", home, payload,
              lambda: [w.craft(m, craft_id, TRANSPORT)[0] for m in w.both])


def critical_stores(w, gc, base):
    who = f"{gc.name} at {base}"
    for m in w.both:  # on the way: enough that these goods alone are over the limit
        m.ok({"cmd": "give_items", "item": "STR_RIFLE", "count": 400, "base": base, "transit_hours": 30})
    r = w.report(gc, base)
    in_store = r["storage"].get("STR_RIFLE", 0)
    aboard = sum(c["items"].get("STR_RIFLE", 0) for c in r["crafts"])
    coming = 400
    total = in_store + aboard + coming
    assert r["usedStores"] > r["availableStores"], (r["usedStores"], r["availableStores"])
    before = sum(w.funds(gc).values())
    gc.ok({"cmd": "open_screen", "screen": "sell", "base": base})
    # A base over its limit shows no button until enough is marked, so the rows tell that the screen is up.
    rows = poll(lambda: gc.ok({"cmd": "screen_rows"})["rows"], 5) or []
    listed = next((row["cells"] for row in rows if row["item"] == "STR_RIFLE"), None)
    if not listed:
        check(f"critical_stores_sale ({who})", False, f"no rifle row; store {in_store}, aboard {aboard}: "
              f"{len(rows)} rows, top {session.top_state(gc)}")
        gc.cmd({"cmd": "dismiss_popup"})
        return
    marked = gc.ok({"cmd": "screen_set_amount", "item": "STR_RIFLE", "amount": total})
    session.wait_widget_ready(gc, "Sell/Sack", timeout=2)
    time.sleep(0.5)  # a shared list answers each change
    shown = next((row["cells"] for row in gc.ok({"cmd": "screen_rows"})["rows"] if row["item"] == "STR_RIFLE"), None)
    ok, why = w.answer(gc, lambda: gc.ok({"cmd": "click_widget", "match": "Sell/Sack"}))
    r = [w.report(m, base) for m in w.both]
    left = [x["storage"].get("STR_RIFLE", 0) + sum(c["items"].get("STR_RIFLE", 0) for c in x["crafts"])
            + sum(t["qty"] for t in w.base(m, base)["transfers"] if t["rule"] == "STR_RIFLE") for x, m in zip(r, w.both)]
    print(f"EVIDENCE critical_stores_sale ({who}): store {in_store}, aboard {aboard}, coming {coming}, row {listed}, marked "
          f"{marked['after']}, shown {shown}, accepted={ok} {why!r}, left {left}, "
          f"earned {sum(w.funds(gc).values()) - before}")
    check(f"critical_stores_sale ({who})", ok is True and marked["after"] == total and left == [0, 0],
          f"accepted={ok} {why!r} marked={marked['after']} of {total} left={left}")
    if session.top_state(gc) == "SellState":
        gc.cmd({"cmd": "dismiss_popup"})


def refusal_is_a_sentence(w, gc, base):
    st0 = gc.ok({"cmd": "shared_stats"})["failCount"]
    gc.ok({"cmd": "shared_cmd", "jcmd": "sell", "baseId": w.index(gc, base),
           "payload": {"items": [{"rule": "STR_PISTOL", "qty": 9999}]}})
    poll(lambda: gc.ok({"cmd": "shared_stats"})["failCount"] > st0)
    box = poll(lambda: (lambda d: d if d.get("present") else None)(gc.ok({"cmd": "coop_dialog_info"}))) or {}
    title = box.get("title") or ""
    print(f"EVIDENCE refusal_is_a_sentence ({gc.name}): {title!r}")
    check(f"refusal_is_a_sentence ({gc.name})", " " in title and "STR_" not in title, title)
    gc.cmd({"cmd": "coop_dialog_back"})


def boot_shared():
    js = shared_fixture.bring_up("orders_shared", PORTS_SHARED, mods=(MOD,), host_options=OPTS, client_options=OPTS)
    try:
        w = World(js, False)
        slow(w)
        add_far(w, "")
        changed_game_shared(w)
        flying_craft(w, js.client, "HostBase")
        refusal_is_a_sentence(w, js.client, "HostBase")
        refusal_is_a_sentence(w, js.host, "HostBase")
        too_many_people(w, js.client, "HostBase")
        too_many_craft(w, js.client, "HostBase")
        full_stores_takes_people(w, js.client, "HostBase")
        critical_stores(w, js.client, "HostBase")
        critical_stores(w, js.host, "HostBase")
        shared_fixture.assert_world_equal(js.host, js.client, "orders_shared")
        kick_from_client(w)
    finally:
        js.shutdown()


def boot_separate():
    js = shared_fixture.bring_up("orders_separate", PORTS_SEPARATE, mods=(MOD,), host_options=OPTS, client_options=OPTS,
                                 campaign_mode="coop")
    try:
        w = World(js, True)
        slow(w)
        add_far(w, "ClientPlayer")
        changed_game_separate(w)
        flying_craft(w, js.client, "ClientBase")
        too_many_people(w, js.client, "ClientBase")
        too_many_people(w, js.host, "HostBase")
        critical_stores(w, js.client, "ClientBase")
        critical_stores(w, js.host, "HostBase")
        separate_campaign_fixture.assert_same_world(js.host, js.client, "orders_separate")
        monthly_report_from_client(w)
    finally:
        js.shutdown()


def main():
    only = sys.argv[1:]
    if not only or "shared" in only:
        boot_shared()
    if not only or "separate" in only:
        boot_separate()
    failed = [n for n, ok in results if not ok]
    print(f"RESULT {len(results) - len(failed)}/{len(results)} passed" + (f"; failed: {failed}" if failed else ""))
    sys.exit(2 if failed else 0)


if __name__ == "__main__":
    main()
