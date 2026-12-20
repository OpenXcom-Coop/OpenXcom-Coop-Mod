"""test_base_live_gear.py: in a SHARED campaign, while both players have the same base's Soldiers inventory screen open,
a change one player makes to a soldier's gear or armor shows on the other player's open screen without leaving it.
The boot (SHARED, ports 49731 / 49732 / 49733, dirs base_live_gear_host / _client, no auto-equip, 4 STR_GRENADE and 2
STR_PERSONAL_ARMOR given on both). H / C = test_shared_base_equip's setup rule (the first host-owned and client-owned HostBase soldier).
Spine: both machines open HostBase > Soldiers > Inventory; the client shows C, the host shows C (read-only partner view).
  ctrl_equip       client Ctrl+clicks the first ground item: client_ctrl_equipped (guard: the item went onto C),
                   host_sees_ctrl_equip (the host's C carries what the client's C carries, and the host's paperdoll
                   draws that many items), piles_equal_after_ctrl_equip (both ground piles hold the same item
                   counts before the click and again after it; every row's piles cell reads the same way).
  ctrl_unequip     client Ctrl+clicks that item on C: client_ctrl_unequipped (guard), host_sees_ctrl_unequip (the host
                   showed C's item before the click and shows what the client's C carries after it),
                   piles_equal_after_ctrl_unequip.
  drag_equip       client picks the first ground item and drops it on C's left hand: client_drag_equipped (guard),
                   host_sees_drag_equip, piles_equal_after_drag.
  read_only        both screens show C; the host clicks C's item, then Ctrl+clicks it: host_shows_partner_item (guard: the
                   host's C carries an item), partner_item_stays (the click leaves the host's cursor empty, and C carries the
                   same items on both screens a CLICK_W after the Ctrl+click).
  host_edit        both screens show H; the host Ctrl+clicks the first ground item: host_ctrl_equipped (guard),
                   client_sees_host_edit, piles_equal_after_host_edit.
  late_open        the host closes its screen (OK); the client Ctrl+clicks the first ground item onto C:
                   client_early_equipped (guard), host_ok_keeps_partner_layout (the host's OK returns to the soldier list
                   with no dialog and leaves C's saved layout as it was, on both machines, for a CLICK_W: only C's owner
                   saves C); the host opens the screen again and
                   goes to C: host_sees_early_edit, piles_equal_after_late_open (the piles agree once the host shows C).
  armor            both screens show C again; the client gives C STR_PERSONAL_ARMOR_UC (the armor screen's store path):
                   client_screen_armor (the client's open screen's C wears it), host_screen_armor (the host's open
                   screen's C wears it).
On a build without this feature, every cell but the guards fails. EVIDENCE line per row, one PASS / FAIL line per cell;
every row runs after a failure. ONE foreground run; exit 0 iff every cell passes, else 2.
"""

import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import shared_fixture  # noqa: E402
from harness import NO_AUTO_EQUIP  # noqa: E402
import test_shared_base_equip as sbe  # noqa: E402  (main-guarded: setup, screens, q / stack / wait_until)
import test_base_partner_view as bpv  # noqa: E402  (main-guarded: view, carried, goto, click)
from test_shared_base_equip import q, wait_until, open_soldier_screen, close_soldier_screen  # noqa: E402

TAG, PORTS = "base_live_gear", (49731, 49732, 49733)  # (host test port, client test port, coop session port)
HB, GREN, ARMOR = "HostBase", "STR_GRENADE", "STR_PERSONAL_ARMOR"
NEW_ARMOR = "STR_PERSONAL_ARMOR_UC"
GROUND, LEFT = "STR_GROUND", "STR_LEFT_HAND"
SYNC_W, CLICK_W = 5.0, 3.0
CELLS = {
    "ctrl_equip": ["client_ctrl_equipped", "host_sees_ctrl_equip", "piles_equal_after_ctrl_equip"],
    "ctrl_unequip": ["client_ctrl_unequipped", "host_sees_ctrl_unequip", "piles_equal_after_ctrl_unequip"],
    "drag_equip": ["client_drag_equipped", "host_sees_drag_equip", "piles_equal_after_drag"],
    "read_only": ["host_shows_partner_item", "partner_item_stays"],
    "host_edit": ["host_ctrl_equipped", "client_sees_host_edit", "piles_equal_after_host_edit"],
    "late_open": ["client_early_equipped", "host_ok_keeps_partner_layout", "host_sees_early_edit",
                  "piles_equal_after_late_open"],
    "armor": ["client_screen_armor", "host_screen_armor"],
}
ORDER = ["ctrl_equip", "ctrl_unequip", "drag_equip", "read_only", "host_edit", "late_open", "armor"]


class Row(bpv.Row):
    pass


bpv.CELLS.update(CELLS)  # bpv.Row.report reads its module's CELLS


def pile(gc):
    """gc's ground pile on its open screen: {item type: count}."""
    return q(gc, {"cmd": "inventory_ground"}).get("items")


def drawn(gc):
    return len(bpv.view(gc).get("drawnSlots") or [])


def first_ground(gc):
    """The lowest ground cell (x, y) on gc's screen (a cell parked off the pile, x >= 1000, is skipped)."""
    g = sorted((e.get("x"), e.get("y")) for e in bpv.view(gc).get("ground") or []
               if e.get("x") is not None and e.get("x") < 1000)
    return g[0] if g else None


def ctrl_click(gc, **kw):
    r = bpv.click(gc, mod="ctrl", **kw)
    return r


def clear_mod(gc):
    q(gc, {"cmd": "inject_input", "kind": "modstate", "mod": "none"})


def changed(read, before, window):
    """The first read that differs from `before` within `window` (None = none came)."""
    hit = wait_until(lambda: read() != before, window)
    return read() if hit else None


def same_view(r, who, other, uid, cell):
    """`other` (the partner) shows the unit `uid` as `who` does: same carried items, paperdoll draws them all. Then the
    piles cell is checked by the caller."""
    want = {}

    def agree():
        want["who"], want["other"] = bpv.carried(who, uid), bpv.carried(other, uid)
        want["other drawn"] = drawn(other)
        return want["who"] == want["other"] and want["other drawn"] == len(want["other"])

    t0 = time.time()
    ok = wait_until(agree, SYNC_W)
    want["seconds"] = round(time.time() - t0, 2)
    r.ev[cell] = want
    return r.cell(cell, ok, want)


def saved(gc, base, sid):
    """gc's saved layout record of soldier `sid` (soldier_layouts; compact)."""
    L = q(gc, {"cmd": "soldier_layouts", "base": base}).get("soldiers") or []
    return sbe.compact(next((s for s in L if s.get("id") == sid), None))


def piles_now(x):
    return [pile(x.host), pile(x.client)]


def piles_equal(r, x, cell, before=None):
    """Both piles held the same counts before the action (`before`, read by the row; None = no before) and again after it."""
    got = {"before": before}

    def agree():
        got["host"], got["client"] = pile(x.host), pile(x.client)
        return bool(got["host"]) and got["host"] == got["client"]

    ok = wait_until(agree, SYNC_W)
    r.ev[cell] = got
    return r.cell(cell, ok and (before is None or (bool(before[0]) and before[0] == before[1])), got)


def row_ctrl_equip(x, r, st):
    c, cid = x.client, x.ids["C"]
    before, piles = bpv.carried(c, cid), piles_now(x)
    cell = first_ground(c)
    r.ev["ground cell"] = cell
    r.ev["click"] = ctrl_click(c, slot=GROUND, x=cell[0], y=cell[1]) if cell else "no ground item"
    after = changed(lambda: bpv.carried(c, cid), before, CLICK_W)
    clear_mod(c)
    r.ev["client before / after"] = [before, after]
    if not r.cell("client_ctrl_equipped", after is not None and len(after) == len(before) + 1, [before, after]):
        return
    st["equipped"] = [e for e in after if e not in before][0]
    same_view(r, c, x.host, cid, "host_sees_ctrl_equip")
    piles_equal(r, x, "piles_equal_after_ctrl_equip", piles)


def row_ctrl_unequip(x, r, st):
    c, cid = x.client, x.ids["C"]
    e = st.get("equipped")
    if not e:
        r.why = "ctrl_equip put nothing on C"
        return
    before, piles = bpv.carried(c, cid), piles_now(x)
    r.ev["host before"] = host_before = bpv.carried(x.host, cid)
    r.ev["click"] = ctrl_click(c, slot=e[0], x=e[2], y=e[3])
    after = changed(lambda: bpv.carried(c, cid), before, CLICK_W)
    clear_mod(c)
    r.ev["client before / after"] = [before, after]
    if not r.cell("client_ctrl_unequipped", after is not None and len(after) == len(before) - 1, [before, after]):
        return
    if same_view(r, c, x.host, cid, "host_sees_ctrl_unequip") and host_before != before:
        r.cell("host_sees_ctrl_unequip", False, {"host showed before the unequip": host_before, "client": before})
    piles_equal(r, x, "piles_equal_after_ctrl_unequip", piles)


def row_drag_equip(x, r, st):
    c, cid = x.client, x.ids["C"]
    before, piles = bpv.carried(c, cid), piles_now(x)
    cell = first_ground(c)
    r.ev["ground cell"] = cell
    r.ev["pick"] = bpv.click(c, slot=GROUND, x=cell[0], y=cell[1]) if cell else "no ground item"
    r.ev["cursor"] = bpv.cursor(c)
    r.ev["drop"] = bpv.click(c, slot=LEFT, x=0, y=0)
    after = changed(lambda: bpv.carried(c, cid), before, CLICK_W)
    r.ev["client before / after"] = [before, after]
    if not r.cell("client_drag_equipped", after is not None and len(after) == len(before) + 1, [before, after]):
        return
    same_view(r, c, x.host, cid, "host_sees_drag_equip")
    piles_equal(r, x, "piles_equal_after_drag", piles)


def row_read_only(x, r, st):
    """The host's clicks on the client's soldier C change nothing."""
    h, c, cid = x.host, x.client, x.ids["C"]
    nav = {"host": [], "client": []}
    r.ev["goto"] = [bpv.goto(h, cid, nav["host"]), bpv.goto(c, cid, nav["client"]), nav]
    before = {"host": bpv.carried(h, cid), "client": bpv.carried(c, cid)}
    r.ev["before"] = before
    if not r.cell("host_shows_partner_item", bool(before["host"]) and before["host"] == before["client"], before):
        return
    e = before["host"][0]
    r.ev["click"] = bpv.click(h, slot=e[0], x=e[2], y=e[3])
    lifted = bpv.view(h).get("selectedItem")
    r.ev["cursor after click"] = lifted
    if lifted not in (None, -1):
        r.ev["put back"] = bpv.click(h, slot=e[0], x=e[2], y=e[3])  # a build that let the click lift it: return it
    r.ev["ctrl click"] = ctrl_click(h, slot=e[0], x=e[2], y=e[3])
    clear_mod(h)
    moved = wait_until(lambda: bpv.carried(h, cid) != before["host"] or bpv.carried(c, cid) != before["client"], CLICK_W)
    after = {"host": bpv.carried(h, cid), "client": bpv.carried(c, cid), "host cursor": bpv.view(h).get("selectedItem")}
    r.ev["after"] = after
    r.cell("partner_item_stays", lifted in (None, -1) and not moved and after["host"] == before["host"]
           and after["client"] == before["client"] and after["host cursor"] in (None, -1), dict(after, lifted=lifted))


def row_host_edit(x, r, st):
    h, c, hid = x.host, x.client, x.ids["H"]
    nav = {"host": [], "client": []}
    r.ev["goto"] = [bpv.goto(h, hid, nav["host"]), bpv.goto(c, hid, nav["client"]), nav]
    before, piles = bpv.carried(h, hid), piles_now(x)
    cell = first_ground(h)
    r.ev["ground cell"] = cell
    r.ev["click"] = ctrl_click(h, slot=GROUND, x=cell[0], y=cell[1]) if cell else "no ground item"
    after = changed(lambda: bpv.carried(h, hid), before, CLICK_W)
    clear_mod(h)
    r.ev["host before / after"] = [before, after]
    if not r.cell("host_ctrl_equipped", after is not None and len(after) == len(before) + 1, [before, after]):
        return
    same_view(r, h, c, hid, "client_sees_host_edit")
    piles_equal(r, x, "piles_equal_after_host_edit", piles)


def row_late_open(x, r, st):
    """The host leaves its screen; the client puts an item on C; the host opens the screen again and goes to C."""
    h, c, cid = x.host, x.client, x.ids["C"]
    rec0 = {"host": saved(h, x.base, cid), "client": saved(c, x.base, cid)}
    r.ev["C saved before the host's OK"] = rec0
    sh = bpv.Shim()
    close_soldier_screen(sh, h)
    wrote = wait_until(lambda: {"host": saved(h, x.base, cid), "client": saved(c, x.base, cid)} != rec0, CLICK_W)
    rec1 = {"host": saved(h, x.base, cid), "client": saved(c, x.base, cid)}
    r.cell("host_ok_keeps_partner_layout", rec0["host"] is not None and not wrote and rec1 == rec0 and not sh.fails,
           [rec0, rec1, sh.fails])
    nav = []
    r.ev["client goto"] = [bpv.goto(c, cid, nav), nav]
    before = bpv.carried(c, cid)
    cell = first_ground(c)
    r.ev["ground cell"] = cell
    r.ev["click"] = ctrl_click(c, slot=GROUND, x=cell[0], y=cell[1]) if cell else "no ground item"
    after = changed(lambda: bpv.carried(c, cid), before, CLICK_W)
    clear_mod(c)
    r.ev["client before / after"] = [before, after]
    if not r.cell("client_early_equipped", after is not None and len(after) == len(before) + 1, [before, after, sh.fails]):
        return
    opened = open_soldier_screen(sh, h, base=x.base)
    nav = []
    r.ev["host reopen"] = [opened, bpv.goto(h, cid, nav), nav, sh.fails]
    r.ev["piles at reopen"] = [pile(h), pile(c)]
    same_view(r, c, h, cid, "host_sees_early_edit")
    piles_equal(r, x, "piles_equal_after_late_open")


def unit_armor(gc, sid):
    us = q(gc, {"cmd": "battle_state"}).get("units") or []
    return next((u.get("armor") for u in us if u.get("soldierId") == sid), None)


def row_armor(x, r, st):
    h, c, cid = x.host, x.client, x.ids["C"]
    nav = {"host": [], "client": []}
    r.ev["goto"] = [bpv.goto(h, cid, nav["host"]), bpv.goto(c, cid, nav["client"]), nav]
    r.ev["before"] = {"host": unit_armor(h, cid), "client": unit_armor(c, cid)}
    r.ev["soldier_armor"] = q(c, {"cmd": "soldier_armor", "soldier_id": cid, "armor": NEW_ARMOR, "base": x.base})
    t0 = time.time()
    ok_c = wait_until(lambda: unit_armor(c, cid) == NEW_ARMOR, SYNC_W)
    r.ev["client"] = [unit_armor(c, cid), round(time.time() - t0, 2)]
    r.cell("client_screen_armor", ok_c, r.ev["client"])
    t0 = time.time()
    ok_h = wait_until(lambda: unit_armor(h, cid) == NEW_ARMOR, SYNC_W)
    r.ev["host"] = [unit_armor(h, cid), round(time.time() - t0, 2)]
    r.cell("host_screen_armor", ok_h, r.ev["host"])


ROWS = (("ctrl_equip", row_ctrl_equip), ("ctrl_unequip", row_ctrl_unequip), ("drag_equip", row_drag_equip),
        ("read_only", row_read_only), ("host_edit", row_host_edit), ("late_open", row_late_open), ("armor", row_armor))


def spine(x):
    sbe.setup(x)
    h, c = x.host, x.client
    give = {gc.name: [q(gc, {"cmd": "give_items", "item": it, "count": n, "base": HB}).get("ok")
                      for it, n in ((GREN, 4), (ARMOR, 2))] for gc in (h, c)}
    sh = bpv.Shim()
    opened = [open_soldier_screen(sh, h), open_soldier_screen(sh, c)]
    nav = {"host": [], "client": []}
    at = [bpv.goto(c, x.ids["C"], nav["client"]), bpv.goto(h, x.ids["C"], nav["host"])]
    ev = {"give": give, "opened": opened, "shim": sh.fails, "at C": at, "nav": nav, "piles": [pile(h), pile(c)]}
    print(f"EVIDENCE spine: {json.dumps(ev, sort_keys=True, default=str)}", flush=True)
    if not (all(opened) and all(at) and ev["piles"][0] and ev["piles"][0] == ev["piles"][1]):
        raise RuntimeError(f"spine: {ev}")


def main():
    t0, results, walls, js = time.time(), {}, {}, None
    try:
        try:
            opts = dict(NO_AUTO_EQUIP)
            js = shared_fixture.bring_up(TAG, PORTS, host_options=opts, client_options=opts)
            walls["boot"] = round(time.time() - t0, 1)
            x = bpv.Fx(js.host, js.client, js)
            spine(x)
            walls["spine"] = round(time.time() - t0 - walls["boot"], 1)
        except Exception as e:
            print(f"CAPTURE spine: {sbe.short(e, 1500)}", flush=True)
            for rid in ORDER:
                for cname in CELLS[rid]:
                    results[cname] = False
                    print(f"FAIL {cname}: spine", flush=True)
            x = None
        if x is not None:
            st = {}
            for rid, fn in ROWS:
                r, t1 = Row(rid), time.time()
                try:
                    fn(x, r, st)
                except Exception as e:
                    r.why = sbe.short(e)
                walls[rid] = round(time.time() - t1, 1)
                r.report(results)
    finally:
        if js is not None:
            js.shutdown()
    cells = [cname for rid in ORDER for cname in CELLS[rid]]
    failed = [cname for cname in cells if not results.get(cname)]
    print(f"\ntest_base_live_gear: {len(cells) - len(failed)}/{len(cells)} passed (fail={failed}) "
          f"walls {json.dumps(walls)} in {time.time() - t0:.1f}s", flush=True)
    return 2 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
