"""test_base_live_gear_separate.py: in a SEPARATE campaign, while both players have the client's base's Soldiers inventory
screen open (the host visits it with a soldier it moved there), each screen shows only its own player's soldiers, and a
change either player makes to its own soldier's gear shows on the other player's ground pile at once, without leaving
the screen.
The boot (SEPARATE, labels 49735 / 49736, lobby 47735, dirs base_live_gear_sep_host / _client, no auto-equip, 4
STR_GRENADE and 2 STR_PERSONAL_ARMOR given at ClientBase on both).
  G = the first host-owned HostBase soldier with no craft, moved to ClientBase (shared_transfer + force_transfer_arrivals,
      as test_base_visit_pointer does; it stays the host's).
  C = the first client-owned ClientBase soldier.
Spine: the host opens ClientBase's base screen; both machines open ClientBase > Soldiers > Inventory; the client shows C,
the host shows G; both piles hold the same item counts.
  own_only      host_hides_partner_soldiers (the host's screen shows G and only host-owned soldiers),
                client_hides_partner_soldiers (the client's shows C and only client-owned soldiers).
  ctrl_equip    the client Ctrl+clicks the first ground item: client_ctrl_equipped (guard: it went onto C),
                piles_equal_after_ctrl_equip (both ground piles hold the same item counts before the click and again
                after it; every row's piles cell reads the same way).
  ctrl_unequip  the client Ctrl+clicks that item on C: client_ctrl_unequipped (guard), piles_equal_after_ctrl_unequip.
  drag_equip    the client picks the first ground item and drops it on C's left hand: client_drag_equipped (guard),
                piles_equal_after_drag.
  host_edit     the host Ctrl+clicks the first ground item onto G: host_ctrl_equipped (guard), piles_equal_after_host_edit.
  late_open     the host closes its screen (OK); the client Ctrl+clicks the first ground item onto C: client_early_equipped
                (guard); the host opens the screen again: piles_equal_after_late_open.
  saved_layout  the client closes its screen (OK): client_ok_saves_layout (guard: both machines save C's layout with every
                item C carried); the host closes its screen; both open it again (the host's screen now keeps C's saved
                items off its pile); the client Ctrl+clicks an item on C: client_saved_unequipped (guard),
                piles_equal_after_saved_unequip (the host puts C's saved items back on its pile, each weapon loaded with
                its layout ammo, and keeps the rest off).
On a build whose SEPARATE screens do not move a hidden soldier's items, every piles cell fails. EVIDENCE line per row, one
PASS / FAIL line per cell; every row runs after a failure. ONE foreground run; exit 0 iff every cell passes, else 2.
"""

import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import geo  # noqa: E402
import session  # noqa: E402
from harness import GameClient, NO_AUTO_EQUIP, make_user_dir, shutdown_clients  # noqa: E402
import test_shared_base_equip as sbe  # noqa: E402  (main-guarded: q / stack / wait_until / screens)
import test_base_partner_view as bpv  # noqa: E402  (main-guarded: view, carried, goto, click)
import test_base_partner_pointer as bpp  # noqa: E402  (main-guarded: top, poll)
import test_base_visit_pointer as bvp  # noqa: E402  (main-guarded: settle_geo)
import test_base_live_gear as blg  # noqa: E402  (main-guarded: pile, clicks, piles cells)
from test_shared_base_equip import q, stack, open_soldier_screen, close_soldier_screen  # noqa: E402

TAG, LABELS, LOBBY = "base_live_gear_sep", (49735, 49736), "47735"
HB, CB = "HostBase", "ClientBase"
CELLS = {
    "own_only": ["host_hides_partner_soldiers", "client_hides_partner_soldiers"],
    "ctrl_equip": ["client_ctrl_equipped", "piles_equal_after_ctrl_equip"],
    "ctrl_unequip": ["client_ctrl_unequipped", "piles_equal_after_ctrl_unequip"],
    "drag_equip": ["client_drag_equipped", "piles_equal_after_drag"],
    "host_edit": ["host_ctrl_equipped", "piles_equal_after_host_edit"],
    "late_open": ["client_early_equipped", "piles_equal_after_late_open"],
    "saved_layout": ["client_ok_saves_layout", "client_saved_unequipped", "piles_equal_after_saved_unequip"],
}
ORDER = list(CELLS)
bpv.CELLS.update(CELLS)  # bpv.Row.report reads its module's CELLS (this file's rows replace test_base_live_gear's)


def by_id(gc, base, sid):
    """The soldier `sid` at `base` on gc (by id: both rosters roll the same names)."""
    return next((s for s in q(gc, {"cmd": "base_report", "base": base}).get("soldiers") or [] if s.get("id") == sid), None)


def shown(gc):
    """The soldier ids gc's open screen shows (inventory_ground)."""
    return sorted(u.get("id") for u in q(gc, {"cmd": "inventory_ground"}).get("soldiers") or [])


def equip(gc, uid, r, guard, drag=False):
    """gc puts its first ground item on unit `uid` (Ctrl+click, or a pick and a drop on the left hand); the guard cell
    holds when `uid` then carries one more item. Returns (ok, before, after)."""
    before = bpv.carried(gc, uid)
    cell = blg.first_ground(gc)
    r.ev["ground cell"] = cell
    if cell and drag:
        r.ev["pick"] = bpv.click(gc, slot=blg.GROUND, x=cell[0], y=cell[1])
        r.ev["drop"] = bpv.click(gc, slot=blg.LEFT, x=0, y=0)
    elif cell:
        r.ev["click"] = blg.ctrl_click(gc, slot=blg.GROUND, x=cell[0], y=cell[1])
    after = blg.changed(lambda: bpv.carried(gc, uid), before, blg.CLICK_W)
    if not drag:
        blg.clear_mod(gc)
    r.ev[f"{gc.name} before / after"] = [before, after]
    ok = r.cell(guard, after is not None and len(after) == len(before) + 1, [before, after])
    return ok, before, after


def row_own_only(x, r, st):
    owners = {s.get("id"): s.get("owner") for s in q(x.client, {"cmd": "base_report", "base": CB}).get("soldiers") or []}
    for gc, cell, mine, other in ((x.host, "host_hides_partner_soldiers", "H", "C"),
                                  (x.client, "client_hides_partner_soldiers", "C", "H")):
        ids, seat = shown(gc), x.seats[gc.name]
        d = {"shown": ids, "owners": {i: owners.get(i) for i in ids}, "seat": seat}
        r.ev[gc.name] = d
        r.cell(cell, x.ids[mine] in ids and x.ids[other] not in ids and all(owners.get(i) == seat for i in ids), d)


def row_ctrl_equip(x, r, st):
    piles = blg.piles_now(x)
    ok, before, after = equip(x.client, x.ids["C"], r, "client_ctrl_equipped")
    if not ok:
        return
    st["equipped"] = [e for e in after if e not in before][0]
    blg.piles_equal(r, x, "piles_equal_after_ctrl_equip", piles)


def row_ctrl_unequip(x, r, st):
    c, cid, e = x.client, x.ids["C"], st.get("equipped")
    if not e:
        r.why = "ctrl_equip put nothing on C"
        return
    before, piles = bpv.carried(c, cid), blg.piles_now(x)
    r.ev["click"] = blg.ctrl_click(c, slot=e[0], x=e[2], y=e[3])
    after = blg.changed(lambda: bpv.carried(c, cid), before, blg.CLICK_W)
    blg.clear_mod(c)
    r.ev["client before / after"] = [before, after]
    if not r.cell("client_ctrl_unequipped", after is not None and len(after) == len(before) - 1, [before, after]):
        return
    blg.piles_equal(r, x, "piles_equal_after_ctrl_unequip", piles)


def row_drag_equip(x, r, st):
    piles = blg.piles_now(x)
    if equip(x.client, x.ids["C"], r, "client_drag_equipped", drag=True)[0]:
        blg.piles_equal(r, x, "piles_equal_after_drag", piles)


def row_host_edit(x, r, st):
    nav = []
    r.ev["goto"] = [bpv.goto(x.host, x.ids["H"], nav), nav]
    piles = blg.piles_now(x)
    if equip(x.host, x.ids["H"], r, "host_ctrl_equipped")[0]:
        blg.piles_equal(r, x, "piles_equal_after_host_edit", piles)


def row_late_open(x, r, st):
    """The host leaves its screen; the client puts an item on C; the host opens the screen again."""
    h, c = x.host, x.client
    sh = bpv.Shim()
    close_soldier_screen(sh, h)
    r.ev["host closed"] = [stack(h), sh.fails]
    nav = []
    r.ev["client goto"] = [bpv.goto(c, x.ids["C"], nav), nav]
    if not equip(c, x.ids["C"], r, "client_early_equipped")[0]:
        return
    r.ev["host reopen"] = [open_soldier_screen(sh, h, base=CB), sh.fails]
    r.ev["piles at reopen"] = blg.piles_now(x)
    blg.piles_equal(r, x, "piles_equal_after_late_open")


def row_saved_layout(x, r, st):
    """The client saves C's gear; both screens open again; the client takes an item off C."""
    h, c, cid = x.host, x.client, x.ids["C"]
    sh = bpv.Shim()
    held = bpv.carried(c, cid)
    close_soldier_screen(sh, c)
    ok = sbe.wait_until(lambda: all(len((blg.saved(gc, CB, cid) or {}).get("layout") or []) == len(held)
                                    for gc in (h, c)), blg.CLICK_W)
    rec = {gc.name: blg.saved(gc, CB, cid) for gc in (h, c)}
    if not r.cell("client_ok_saves_layout", bool(held) and ok and not sh.fails, [held, rec, sh.fails]):
        return
    close_soldier_screen(sh, h)
    r.ev["reopen"] = [open_soldier_screen(sh, h, base=CB), open_soldier_screen(sh, c, base=CB), sh.fails]
    nav = []
    r.ev["client goto"] = [bpv.goto(c, cid, nav), nav]
    before, piles = bpv.carried(c, cid), blg.piles_now(x)
    e = before[0] if before else None
    r.ev["click"] = blg.ctrl_click(c, slot=e[0], x=e[2], y=e[3]) if e else "C carries nothing"
    after = blg.changed(lambda: bpv.carried(c, cid), before, blg.CLICK_W)
    blg.clear_mod(c)
    r.ev["client before / after"] = [before, after]
    if not r.cell("client_saved_unequipped", after is not None and len(after) == len(before) - 1, [before, after]):
        return
    blg.piles_equal(r, x, "piles_equal_after_saved_unequip", piles)


ROWS = (("own_only", row_own_only), ("ctrl_equip", row_ctrl_equip), ("ctrl_unequip", row_ctrl_unequip),
        ("drag_equip", row_drag_equip), ("host_edit", row_host_edit), ("late_open", row_late_open),
        ("saved_layout", row_saved_layout))


def spine(x):
    h, c, sp = x.host, x.client, {}
    x.seats = {gc.name: q(gc, {"cmd": "get_coop"}).get("localSeat") for gc in (h, c)}
    session.wait_seq_barrier(h, c)
    sp["give"] = {gc.name: [q(gc, {"cmd": "give_items", "item": it, "count": n, "base": CB}).get("ok")
                            for it, n in ((blg.GREN, 4), (blg.ARMOR, 2))] for gc in (h, c)}
    sol = q(h, {"cmd": "base_report", "base": HB}).get("soldiers") or []
    g = next((s for s in sol if s.get("craft") == -1 and s.get("owner") == x.seats["host"]), {})
    sp["G"] = [g.get("id"), g.get("name"), g.get("craft"), g.get("owner")]
    sp["transfer"] = q(h, {"cmd": "shared_transfer", "soldier_id": g.get("id"), "fromBase": HB, "toBase": CB})
    sp["arrive"] = q(h, {"cmd": "force_transfer_arrivals", "base": CB})
    sp["G at CB"] = {gc.name: sbe.converge(lambda gc=gc: by_id(gc, CB, g.get("id")) is not None) for gc in (h, c)}
    sp["geoscape"] = {gc.name: bvp.settle_geo(gc) for gc in (h, c)}
    gids = {gc.name: (by_id(gc, CB, g.get("id")) or {}).get("id") for gc in (h, c)}
    cs = [s for s in q(c, {"cmd": "base_report", "base": CB}).get("soldiers") or [] if s.get("owner") == x.seats["client"]]
    x.ids = {"C": cs[0].get("id") if cs else None, "H": gids["host"]}
    sp["ids"] = {"C": x.ids["C"], "G by machine": gids}
    sp["visit"] = q(h, {"cmd": "open_screen", "screen": "basescape", "base": CB})
    sp["visit basescape"] = bpp.poll(lambda: bpp.top(h) == "BasescapeState", 30.0)
    sh = bpv.Shim()
    opened = [open_soldier_screen(sh, c, base=CB), open_soldier_screen(sh, h, base=CB)]
    sp["opened"], sp["shim"] = opened, sh.fails
    nav = {"host": [], "client": []}
    at = [bpv.goto(c, x.ids["C"], nav["client"]), bpv.goto(h, x.ids["H"], nav["host"])]
    sp["at C (client), G (host)"], sp["nav"] = at, nav
    sp["piles"] = [blg.pile(h), blg.pile(c)]
    sp["stacks"] = {gc.name: stack(gc) for gc in (h, c)}
    print(f"EVIDENCE spine: {json.dumps(sp, sort_keys=True, default=str)}", flush=True)
    if not (all(opened) and all(at) and x.ids["C"] is not None and gids["host"] is not None
            and gids["host"] == gids["client"] and sp["piles"][0] and sp["piles"][0] == sp["piles"][1]):
        raise RuntimeError(f"spine: {sp}")


def main():
    t0, results, walls = time.time(), {}, {}
    h = GameClient("host", LABELS[0], make_user_dir(TAG + "_host", options=NO_AUTO_EQUIP))
    c = GameClient("client", LABELS[1], make_user_dir(TAG + "_client", options=NO_AUTO_EQUIP))
    x = bpv.Fx(h, c, None, base=CB)
    try:
        try:
            h.spawn(), c.spawn(), h.connect(), c.connect()
            session.new_campaign(h, c, port=LOBBY, campaign_mode="coop")  # SEPARATE
            geo.wait_both_ready(h, c)
            walls["boot"] = round(time.time() - t0, 1)
            spine(x)
            walls["spine"] = round(time.time() - t0 - walls["boot"], 1)
        except Exception as e:
            print(f"CAPTURE spine: {sbe.short(e, 3000)}", flush=True)
            for rid in ORDER:
                for cname in CELLS[rid]:
                    results[cname] = False
                    print(f"FAIL {cname}: spine", flush=True)
            x = None
        if x is not None:
            st = {}
            for rid, fn in ROWS:
                r, t1 = blg.Row(rid), time.time()
                try:
                    fn(x, r, st)
                except Exception as e:
                    r.why = sbe.short(e)
                walls[rid] = round(time.time() - t1, 1)
                r.report(results)
    finally:
        shutdown_clients(h, c)
    cells = [cname for rid in ORDER for cname in CELLS[rid]]
    failed = [cname for cname in cells if not results.get(cname)]
    print(f"\ntest_base_live_gear_separate: {len(cells) - len(failed)}/{len(cells)} passed (fail={failed}) "
          f"walls {json.dumps(walls)} in {time.time() - t0:.1f}s", flush=True)
    return 2 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
