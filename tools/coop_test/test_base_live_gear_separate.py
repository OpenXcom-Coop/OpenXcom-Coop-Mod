"""test_base_live_gear_separate.py: test_base_live_gear's rows in a SEPARATE campaign. While both players have the
client's base's Soldiers inventory screen open (the host visits it with a soldier it moved there), a change one player
makes shows on the other player's open screen without leaving it: the ground pile, and the gear and armor of a soldier
both screens show.
The boot (SEPARATE, labels 49735 / 49736, lobby 47735, dirs base_live_gear_sep_host / _client, no auto-equip, 4
STR_GRENADE and 2 STR_PERSONAL_ARMOR given at ClientBase on both).
  G = the first host-owned HostBase soldier with no craft, moved to ClientBase (shared_transfer + force_transfer_arrivals,
      as test_base_visit_pointer does; it stays the host's). test_base_live_gear's H reads as G.
  C = the first client-owned ClientBase soldier.
Spine: the host opens ClientBase's base screen; both machines open ClientBase > Soldiers > Inventory; the client shows
C, the host tries to show C (recorded, not required: a build that hides the partner's soldiers cannot).
Rows and cells: test_base_live_gear's (ctrl_equip, ctrl_unequip, drag_equip, read_only, host_edit, late_open, armor), with H read
as G and HostBase as ClientBase. EVIDENCE line per row, one PASS / FAIL line per cell; every row runs after a failure.
ONE foreground run; exit 0 iff every cell passes, else 2.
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
import test_base_live_gear as blg  # noqa: E402  (main-guarded: the rows)
from test_shared_base_equip import q, stack, open_soldier_screen  # noqa: E402

TAG, LABELS, LOBBY = "base_live_gear_sep", (49735, 49736), "47735"
HB, CB = "HostBase", "ClientBase"
ROWS = blg.ROWS


def by_id(gc, base, sid):
    """The soldier `sid` at `base` on gc (by id: both rosters roll the same names)."""
    return next((s for s in q(gc, {"cmd": "base_report", "base": base}).get("soldiers") or [] if s.get("id") == sid), None)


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
    at_c = [bpv.goto(c, x.ids["C"], nav["client"]), bpv.goto(h, x.ids["C"], nav["host"])]
    sp["at C (client, host)"], sp["nav"] = at_c, nav
    sp["piles"] = [blg.pile(h), blg.pile(c)]
    sp["stacks"] = {gc.name: stack(gc) for gc in (h, c)}
    print(f"EVIDENCE spine: {json.dumps(sp, sort_keys=True, default=str)}", flush=True)
    if not (all(opened) and at_c[0] and x.ids["C"] is not None and gids["host"] is not None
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
            for rid in blg.ORDER:
                for cname in blg.CELLS[rid]:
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
    cells = [cname for rid in blg.ORDER for cname in blg.CELLS[rid]]
    failed = [cname for cname in cells if not results.get(cname)]
    print(f"\ntest_base_live_gear_separate: {len(cells) - len(failed)}/{len(cells)} passed (fail={failed}) "
          f"walls {json.dumps(walls)} in {time.time() - t0:.1f}s", flush=True)
    return 2 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
