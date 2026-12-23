"""Separate Campaign: the partner's craft and a soldier stationed at the partner's base.

Both players are visitors in turn: the host at ClientBase, the second player at HostBase.

  craft screen    a visitor's click on a weapon's picture, on a weapon's button and on the craft (its skin), and a typed
                  craft name change nothing on either machine; each click says that only the base owner can do this
  pilots          the same for "Add Pilot" and the button that removes all pilots of the partner's craft
  item arrows     the visitor's click on an item's arrow on the equipment screen, and a loaded craft template, change
                  nothing and say why. The owner's click at the same spot of its own craft does load the item
  gift            a visitor gives its own soldier at the partner's base to the partner with the give-unit key; the base
                  owner cannot take the visitor's soldier, the visitor cannot take the partner's soldier, and a number
                  that is no player's is refused
  soldier look    the visitor picks another look for its own soldier at the partner's base: both machines have it
  base name       a name the visitor types on BASES or on BASE INFORMATION changes the base on neither machine, and the
                  field shows the base's name again. The owner's name reaches both machines, and on BASES the field keeps
                  it while the answer to the order is still on its way

Exit 0 = every row passed. Any other rc is a failure.
"""

import os
import shutil
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import screen_clicks as ui
import separate_campaign_fixture as fixture

NAMES = ("HostPlayer", "ClientPlayer")
INTERCEPTOR, SKYRANGER = "STR_INTERCEPTOR", "STR_SKYRANGER"
MOD_NAME = "coop_partner_craft"
METADATA = """\
name: "Coop partner craft test"
version: 1.0
description: "Test-only: two pilot seats in the Skyranger and a second skin for the Interceptor."
author: coop harness

master: xcom1
"""
RULESET = f"""\
crafts:
  - type: {SKYRANGER}
    pilots: 2
  - type: {INTERCEPTOR}
    maxSkinIndex: 1
"""
LOOK = ("gender", "look", "lookVariant")

failures = []


def check(row, ok, detail=""):
    print(("PASS " if ok else "[FAIL] ") + row + ("" if ok else f": {detail}"))
    if not ok:
        failures.append(row)


def make_mod(root):
    mod = os.path.join(root, MOD_NAME)
    os.makedirs(os.path.join(mod, "Ruleset"))
    with open(os.path.join(mod, "metadata.yml"), "w", encoding="utf-8") as f:
        f.write(METADATA)
    with open(os.path.join(mod, "Ruleset", "partner_craft.rul"), "w", encoding="utf-8") as f:
        f.write(RULESET)
    return mod


def seat(gc):
    return 0 if gc.name == "host" else 1


def crafts(gc, base):
    return next(b for b in fixture.geo(gc)["bases"] if b["name"] == base)["crafts"]


def base_index(gc, base):
    return [b["name"] for b in fixture.geo(gc)["bases"]].index(base)


def pick_craft(gc, base, craft_type):
    """A craft of that type whose id no other type at the base uses, so that the id alone names it."""
    at_base = crafts(gc, base)
    return next(c for c in at_base if c["type"] == craft_type and sum(o["id"] == c["id"] for o in at_base) == 1)


def craft_record(gc, base, craft):
    r = gc.ok({"cmd": "craft_record", "base": base, "craftId": craft["id"], "craftType": craft["type"]})
    return {k: r[k] for k in ("name", "skin", "pilots", "weapons", "items")}


def roster(gc, base):
    return gc.ok({"cmd": "roster_record", "base": base})["soldiers"]


def hire(visitor, both, base, count):
    """Recruits of the visitor at the partner's base; their ids."""
    before = {s["id"] for s in roster(both[0], base)}
    visitor.ok({"cmd": "buy", "item": "STR_SOLDIER", "count": count, "kind": "soldier", "base": base})
    for gc in both:
        gc.wait_for("recruits on their way",
                    lambda gc=gc: gc.ok({"cmd": "incoming_transfers", "base": base})["soldiers"] == count or None,
                    timeout=30, interval=0.2)
    both[0].ok({"cmd": "force_transfer_arrivals", "base": base})

    def arrived(gc):
        return [s["id"] for s in roster(gc, base) if s["id"] not in before]
    both[1].wait_for("recruits on both machines",
                     lambda: (len(arrived(both[1])) == count and arrived(both[0]) == arrived(both[1])) or None,
                     timeout=30, interval=0.2)
    return arrived(both[0])


def records(both, base, craft):
    return [craft_record(gc, base, craft) for gc in both]


def unchanged(both, base, craft, before, row, visitor):
    """After the visitor's click: the notice, then the craft on each machine against `before` (records())."""
    ui.poll(lambda: ui.top(visitor) == "CoopState", 3)
    time.sleep(0.5)   # a sent order would have reached the other machine by now
    said = ui.close_notice(visitor)
    now = records(both, base, craft)
    changed = [{k: [b[k], n[k]] for k in n if b[k] != n[k]} for b, n in zip(before, now)]
    check(f"{row}: the craft stays as it was on both machines", now == before,
          f"changed on the host {changed[0]}, on the client {changed[1]}")
    check(f"{row}: the visitor reads why", ui.REFUSAL in (said or ""), f"notice={said!r} top={ui.top(visitor)}")


def row_craft_screen(both, visitor, base):
    who = f"craft screen, {visitor.name} at {base}"
    craft = pick_craft(both[0], base, INTERCEPTOR)

    def cell(name):
        unchanged(both, base, craft, before, f"{who}, {name}", visitor)
        return records(both, base, craft)
    before = records(both, base, craft)
    assert before[0] == before[1] and before[0]["weapons"][0]["type"], ("premise: the same armed craft", before)
    visitor.ok({"cmd": "open_craft_info", "base": base, "craft_id": craft["id"]})
    ui.wait_top(visitor, "CraftInfoState")
    ui.click(visitor, ui.kind("InteractiveSurface"))
    before = cell("weapon picture")
    ui.click(visitor, ui.button("1"))
    opened = ui.poll(lambda: ui.top(visitor) == "CraftWeaponsState", 2)
    check(f"{who}, weapon button: no list of weapons that the visitor cannot use", not opened, ui.stack(visitor))
    if opened:
        visitor.ok({"cmd": "dismiss_popup"})
        ui.wait_top(visitor, "CraftInfoState")
    before = cell("weapon button")
    ui.click(visitor, lambda w: w["type"] == "InteractiveSurface" and (w["w"], w["h"]) == (32, 40))
    before = cell("skin")
    ui.click(visitor, ui.kind("TextEdit"))
    ui.press(visitor, ord("x"), ord("X"))
    cell("name")
    ui.close_to_geoscape(visitor)


def row_pilots(both, owner, visitor, base, guests):
    """Crew: two of the owner's soldiers, one of them a pilot, and the visitor's soldier. The rule asks for two
    pilots, so both buttons are shown."""
    who = f"pilots, {visitor.name} at {base}"
    craft = next(c for c in crafts(both[0], base) if c["type"] == SKYRANGER)
    own = [s["id"] for s in roster(both[0], base) if s["id"] not in guests][:2]
    for gc, sid in ((owner, own[0]), (owner, own[1]), (visitor, guests[0])):
        gc.ok({"cmd": "craft_assign", "base": base, "craft_id": craft["id"], "craft_type": SKYRANGER,
               "soldier_id": sid, "on": True})
    ref = {"craftId": craft["id"], "craftType": SKYRANGER}

    def crewed(gc):
        return {own[0], own[1], guests[0]} <= {s["id"] for s in fixture.soldiers_at(gc, base)
                                               if s["craft"] == SKYRANGER}
    for gc in both:
        assert ui.poll(lambda gc=gc: crewed(gc), 15), ("premise: the crew is aboard", gc.name)
    owner.ok({"cmd": "shared_cmd", "jcmd": "craft_pilots", "baseId": base_index(owner, base),
              "payload": dict(ref, op="add", soldierId=own[0])})
    for gc in both:
        assert ui.poll(lambda gc=gc: craft_record(gc, base, craft)["pilots"] == [own[0]], 15), (
            "premise: one pilot is chosen", gc.name, craft_record(gc, base, craft))
    before = records(both, base, craft)
    visitor.ok(dict(ref, cmd="open_craft_pilots", base=base))
    ui.wait_top(visitor, "CraftPilotsState")
    ui.click(visitor, ui.button("Add Pilot"))
    if ui.poll(lambda: ui.top(visitor) == "CraftPilotSelectState", 2):
        ui.click(visitor, ui.kind("TextList"), dx=60, dy=4)   # the visitor's soldier, the only one listed
    unchanged(both, base, craft, before, who + ", add", visitor)
    before = records(both, base, craft)
    ui.click(visitor, lambda w: w["type"] == "TextButton" and w["x"] > 160 and w["y"] < 120)
    unchanged(both, base, craft, before, who + ", remove all", visitor)
    ui.close_to_geoscape(visitor)


def click_first_arrow(gc):
    """The arrow of the first row that moves one item to the craft (the list's second arrow)."""
    ui.click(gc, ui.kind("TextList"), dx=203 + 12 + 5, dy=4)


def row_item_arrows(both, owner, visitor, base):
    who = f"item arrows, {visitor.name} at {base}"
    craft = next(c for c in crafts(both[0], base) if c["type"] == SKYRANGER)
    before = records(both, base, craft)
    owner.ok({"cmd": "open_craft_equipment", "base": base, "craft_id": craft["id"]})
    ui.wait_top(owner, "CraftEquipmentState")
    click_first_arrow(owner)

    def loaded():
        now = records(both, base, craft)
        return now[0]["items"] != before[0]["items"] and now[0]["items"] == now[1]["items"]
    check(f"{who}: guard, the owner's click at the same spot loads an item", ui.poll(loaded, 10),
          craft_record(both[0], base, craft))
    owner.ok({"cmd": "craft_equipment_ok"})
    before = records(both, base, craft)
    visitor.ok({"cmd": "open_craft_equipment", "base": base, "craft_id": craft["id"]})
    ui.wait_top(visitor, "CraftEquipmentState")
    click_first_arrow(visitor)
    unchanged(both, base, craft, before, who + ", arrow", visitor)
    time.sleep(0.6)   # longer than a held arrow waits before it repeats
    check(f"{who}, arrow: the notice comes once", ui.top(visitor) == "CraftEquipmentState", ui.stack(visitor))
    visitor.ok({"cmd": "base_screen_op", "op": "loadout_load", "index": 0})
    unchanged(both, base, craft, before, who + ", template", visitor)
    ui.close_to_geoscape(visitor)
    ui.close_to_geoscape(owner)


def owners(both, base, sid):
    return [next((s["owner"] for s in roster(gc, base) if s["id"] == sid), None) for gc in both]


def try_gift(gc, base, sid, new_owner):
    """The order as another build of the game could send it, without the screens' own checks."""
    before = gc.ok({"cmd": "shared_stats"})["failCount"]
    gc.ok({"cmd": "shared_cmd", "jcmd": "soldier_gift", "baseId": base_index(gc, base),
           "payload": {"soldierId": sid, "newOwner": new_owner}})
    ui.poll(lambda: gc.ok({"cmd": "shared_stats"})["failCount"] > before, 3)
    time.sleep(0.5)
    ui.close_notice(gc)


def row_gift(both, owner, visitor, base, guests):
    who = f"gift, {visitor.name} at {base}"
    mine, theirs = seat(visitor), seat(owner)
    given, kept = guests
    visitor.ok({"cmd": "open_soldier_info", "base": base, "soldierId": given, "foreign": True})
    ui.wait_top(visitor, "SoldierInfoState")
    ui.press(visitor, ui.KEY_GIVE_UNIT)
    ui.wait_top(visitor, "GiftSoldierMenu")
    ui.click(visitor, ui.button(NAMES[theirs]))
    done = ui.poll(lambda: owners(both, base, given) == [theirs, theirs], 5)
    check(f"{who}: the visitor's own soldier goes to the partner on both machines", done,
          f"owners={owners(both, base, given)} notice={ui.close_notice(visitor)!r}")
    ui.close_to_geoscape(visitor)
    ui.close_to_geoscape(owner)
    partners = next(s["id"] for s in roster(both[0], base) if s["owner"] == theirs and s["id"] != given)
    for text, gc, sid, new_owner, stays in (
            ("the base owner cannot take the visitor's soldier", owner, kept, theirs, mine),
            ("the visitor cannot take the partner's soldier", visitor, partners, mine, theirs),
            ("a number that is no player's is refused", owner, partners, 7, theirs)):
        try_gift(gc, base, sid, new_owner)
        now = owners(both, base, sid)
        check(f"{who}: {text}", now == [stays, stays], now)
    for gc in both:
        ui.close_to_geoscape(gc)


def looks(gc, base):
    return {str(s["id"]): [s[k] for k in LOOK] for s in roster(gc, base)}


def pick_look(gc, base):
    """The inventory of the base's own soldiers, a right click on the first one's picture, another look and OK.
    Returns the looks of the base's soldiers on this machine afterwards."""
    before = looks(gc, base)
    gc.ok({"cmd": "open_soldiers", "base": base})
    gc.ok({"cmd": "soldiers_inventory"})
    ui.wait_top(gc, "InventoryState")
    time.sleep(0.3)
    ui.click_at(gc, 80, 110, "right")   # the soldier's picture
    ui.wait_top(gc, "SoldierAvatarState")
    for row in (1, 5):   # at most one of them is the look the soldier has
        ui.click(gc, ui.kind("TextList"), dx=40, dy=row * 8 + 4)
        if looks(gc, base) != before:
            break
    ui.click(gc, ui.button("OK"))
    ui.wait_top(gc, "InventoryState")
    after = looks(gc, base)
    assert after != before, ("premise: another look was picked", before)
    ui.close_to_geoscape(gc)
    return after


def row_look(both, visitor, base):
    after = pick_look(visitor, base)
    done = ui.poll(lambda: [looks(gc, base) for gc in both] == [after, after], 5)
    check(f"soldier look, {visitor.name} at {base}: both machines have the look the visitor picked", done,
          f"picked={after} host={looks(both[0], base)} client={looks(both[1], base)}")


def base_names(both, index):
    return [fixture.geo(gc)["bases"][i]["name"] for gc, i in zip(both, index)]


def type_base_name(gc, base, screen, name):
    """Type a name on that screen, leave the field with a click, and what the field shows in the second after it."""
    gc.ok({"cmd": "open_screen", "base": base, "screen": "basescape"})
    if screen == "BASE INFORMATION":
        ui.click(gc, ui.button(screen))
        ui.wait_top(gc, "BaseInfoState")
    ui.click(gc, ui.kind("TextEdit"), dx=8, dy=8)
    ui.press(gc, 27, 27)   # Escape empties the field
    ui.type_text(gc, name, clear=0)
    ui.click_at(gc, 250, 30)   # no control there on either screen
    seen, end = [], time.time() + 1.0   # an order would be on both machines by then
    while time.time() < end:
        text = ui.shown(gc, ui.kind("TextEdit"))["editText"]
        if text not in seen[-1:]:
            seen.append(text)
    return seen


def row_base_name(both, owner, visitor, base):
    index = [base_index(gc, base) for gc in both]

    def back(gc):
        ui.close_to_geoscape(gc)
        for machine, i in zip(both, index):
            machine.ok({"cmd": "base_set_raw", "base": i, "name": base})

    for screen in ("BASES", "BASE INFORMATION"):
        seen = type_base_name(visitor, base, screen, "VIS")
        check(f"base name, {visitor.name} at {base}, {screen}: the visitor renames nothing and the field says so",
              base_names(both, index) == [base, base] and seen[-1] == base,
              f"names {base_names(both, index)}, the field shows {seen}")
        back(visitor)
    new = "NEW HQ"
    type_base_name(owner, base, "BASE INFORMATION", new)
    check(f"base name, {base}: the owner's name on BASE INFORMATION reaches both machines",
          base_names(both, index) == [new, new], f"names {base_names(both, index)}, typed {new!r}")
    back(owner)
    owner.ok({"cmd": "shared_update_defer", "on": True})   # no answer reaches the owner's machine, no order leaves the host's
    seen = type_base_name(owner, base, "BASES", new)
    held = owner.ok({"cmd": "shared_stats"})["applyQueued"] if owner is both[1] else len(new)
    owner.ok({"cmd": "shared_update_defer", "on": False})
    ui.poll(lambda: base_names(both, index) == [new, new], 5)
    now = ui.shown(owner, ui.kind("TextEdit"))["editText"]
    check(f"base name, {base}: on BASES the field keeps the owner's name while the answer is on its way",
          held >= len(new) and seen == [new] and now == new and base_names(both, index) == [new, new],
          f"the field shows {seen}, then {now!r}, typed {new!r}; {held} answers held; names {base_names(both, index)}")
    back(owner)


def main():
    tmp = tempfile.mkdtemp(prefix="coop_partner_craft_")
    try:
        js = fixture.bring_up("sep_partner_craft", (49774, 49775, 49074), mods=[make_mod(tmp)])
        host, client = both = (js.host, js.client)
        try:
            fixture.assert_fresh_named_world(host, client)
            for owner, visitor, base in ((client, host, "ClientBase"), (host, client, "HostBase")):
                guests = hire(visitor, both, base, 2)
                row_craft_screen(both, visitor, base)
                row_pilots(both, owner, visitor, base, guests)
                row_item_arrows(both, owner, visitor, base)
                row_look(both, visitor, base)
                row_gift(both, owner, visitor, base, guests)
                row_base_name(both, owner, visitor, base)
        finally:
            js.shutdown()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if failures:
        print(f"FAIL {len(failures)} row(s): {failures}")
        sys.exit(2)
    print("PASS the partner's craft and a visitor's soldiers")


if __name__ == "__main__":
    main()
