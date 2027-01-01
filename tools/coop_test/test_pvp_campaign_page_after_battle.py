"""PvP campaign where the host plays X-COM (game mode 2): the page after a won battle.

The recovered items lie in the stores of X-COM's one base. The X-COM player sells them on the third page of the
debriefing and the whole sum goes to X-COM's one wallet. The alien player sees the same pages without SELL and TRANSFER,
and its OK brings it straight to its globe: X-COM's medal window opens on the X-COM machine alone.
test_pvp_host_aliens_battle_end.py and test_pvp_host_aliens_after_battle.py cover the campaign where the host plays the
aliens.

One campaign (lobby key 53465, user dirs pvp_after_host / pvp_after_client) with the test mod Coop_Medals_Test (a medal
for a soldier's first mission). Two soldiers land at a site beside the base, the host kills every alien and ends its
turn. Then the X-COM player sells, the alien player presses OK, the X-COM player presses OK.

Cells:
  xcom_page     (host) its own debriefing, third page, SELL shown
  alien_page    (client) a display-only debriefing with the title, score rows and recovered items of the host's, third
                page, no SELL and no TRANSFER
  sale          (host) SELL opens a list with exactly the recovered items; all of them sold: both machines' funds rise by
                the sum that the list named, the items leave the base's stores on both, no wallet per player appears
  alien_quiet   (client) after its OK: its globe, and no medal, promotion, re-equip, containment, sell or message window
  xcom_medals   (host) after its OK: the medal window
  one_world     both on the globe: equal checksums, each soldier's missions + 1 on both, no crash file, no save file on
                the client
One PASS / FAIL line per cell, one EVIDENCE line per step; a cell whose step was not reached FAILs "blocked: <why>". No
skip path. Exit 0 only when every cell passes, else 2.

Run:  py -3 tools/coop_test/test_pvp_campaign_page_after_battle.py
"""

import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir, cpu_load  # noqa: E402
import harness  # noqa: E402
import battle_end_helpers as BES  # noqa: E402
import geo  # noqa: E402
import pvp_fixture as PF  # noqa: E402
import session  # noqa: E402
import test_campaign_battle_gm2 as GM2  # noqa: E402
import test_ironman_host_aliens_battle as IB  # noqa: E402
import test_shared_page3 as P3  # noqa: E402
from test_pvp_host_aliens_battle_saves import kill_aliens  # noqa: E402
from test_pvp_host_aliens_landing import checksum, crash_set, log_mark, screens  # noqa: E402

SILENT_SKIP = "expects one X-COM player against the aliens, a silent player is a second one with a base, money and research of its own"

KEY, BASE = "53465", "XcomBase"
MEDALS_MOD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mods", "Coop_Medals_Test")
SITE_LON, SEED = 0.35, 1            # the landing site beside the base; the seed of the battle's map
XCOM_WINDOWS = BES.FOLLOWUPS + ("ManageAlienContainmentState", "ErrorMessageState", "SellState")
PAGE_S, ADOPT_S, GLOBE_S, EQUAL_S, QUIET_S = 20, 30, 30, 20, 2
CELLS = ("xcom_page", "alien_page", "sale", "alien_quiet", "xcom_medals", "one_world")
RESULTS = {}


def cell(name, bad, good):
    print(f"{'FAIL' if bad else 'PASS'} {name}: {'; '.join(bad) if bad else good}", flush=True)
    RESULTS[name] = not bad


def evidence(name, **what):
    print(f"EVIDENCE {name}: {json.dumps(what, sort_keys=True, default=str)[:3000]}", flush=True)


def wait(pred, seconds):
    return BES.wait_until(pred, seconds, 0.2)[0]


def funds(gc):
    return gc.ok({"cmd": "geo_state"})["worldFunds"]


def stores(gc):
    return next(b for b in gc.ok({"cmd": "geo_state"})["bases"] if b["name"] == BASE)["items"]


def pushed(gc, cursor):
    return [typ for _t, op, typ, _d in screens(gc, cursor) if op == "push"]


def missions(gc, squad):
    return {sid: BES.soldier_rec(gc, sid=sid).get("missions") or 0 for sid in squad}


def play(host, client):
    """The campaign, the landing and the won battle, up to both debriefings. Returns the squad and what it held before."""
    PF.start_pvp_campaign(host, client, KEY, alien_player="client")
    geo.slow_clock(host, client)
    ctx = {"files": sorted(IB.files(client))}
    squad = GM2.host_soldiers(host)[:GM2.SQUAD]
    ctx.update(squad=squad, missions={gc.name: missions(gc, squad) for gc in (host, client)})
    GM2.to_battle(host, client, SITE_LON, SEED, {}, boot=False)
    session.briefings_to_battlescape(host, client)
    killed = kill_aliens(host, client)
    host.ok({"cmd": "battle_action", "action": "end_turn_button"})
    BES.close_host_nextturn(host)
    for gc in (host, client):
        if not wait(lambda gc=gc: P3.deb(gc).get("shown"), BES.DEBRIEF_S):
            raise RuntimeError(f"no debriefing on the {gc.name} ({BES.stack(gc)}, {killed})")
    if not wait(lambda: (BES.record(client).get("worldAdopted") or 0) >= 1, ADOPT_S):
        raise RuntimeError(f"the client never got the world after the battle ({BES.record(client)})")
    return ctx


def check_pages(host, client):
    pages = {gc.name: P3.to_page2(gc) and P3.deb(gc) for gc in (host, client)}
    h, c = pages["host"] or {}, pages["client"] or {}
    evidence("pages", **{n: {k: (d or {}).get(k) for k in ("displayOnly", "page", "title", "sellVisible",
                                                           "transferVisible", "recovered")} for n, d in pages.items()})
    bad = [f"{k} {h.get(k)!r} (want {v!r})" for k, v in (("displayOnly", False), ("page", 2), ("sellVisible", True))
           if h.get(k) != v]
    bad += [] if h.get("recovered") else ["control: nothing was recovered"]
    cell("xcom_page", bad, f"own debriefing, page 3, SELL shown, {len(h.get('recovered') or [])} kinds of items")
    bad = [f"{k} {c.get(k)!r} (want {v!r})" for k, v in (("displayOnly", True), ("page", 2), ("sellVisible", False),
                                                         ("transferVisible", False)) if c.get(k) != v]
    bad += [f"{k} differs: {c.get(k)!r} / host {h.get(k)!r}" for k in ("title", "rows", "total", "recovered")
            if c.get(k) != h.get(k)]
    cell("alien_page", bad, "display-only, the host's title, rows and items, no SELL, no TRANSFER")
    return h.get("recovered") or []


def check_sale(host, client, recovered):
    before = {gc.name: funds(gc) for gc in (host, client)}
    P3.click(host, "SELL")
    if not wait(lambda: P3.screen_up(host, "SellState"), PAGE_S):
        return cell("sale", [f"SELL opened {BES.top(host)}"], "")
    rows = P3.rows(host)["rows"]
    offered = {r["cells"][0]: int(r["cells"][1]) for r in rows}
    kept = {gc.name: stores(gc) for gc in (host, client)}
    for r, row in enumerate(rows):
        P3.set_amount(host, int(row["cells"][1]), row=r)
    total = next((t for t in P3.rows(host).get("texts") or [] if t.upper().startswith("VALUE OF SALES")), "")
    value = int(re.sub(r"\D", "", total) or 0)
    P3.click(host, "Sell/Sack")
    wait(lambda: BES.top(host) == "DebriefingState" and funds(host) != before["host"], PAGE_S)
    wait(lambda: funds(client) == funds(host), EQUAL_S)
    after = {gc.name: funds(gc) for gc in (host, client)}
    left = {gc.name: {r["item"]: kept[gc.name].get(r["item"], 0) - stores(gc).get(r["item"], 0) for r in rows}
            for gc in (host, client)}
    sold = {r["item"]: int(r["cells"][1]) for r in rows}
    wallets = {gc.name: gc.ok({"cmd": "month_report"})["playerFunds"] for gc in (host, client)}
    evidence("sale", offered=offered, value=value, before=before, after=after, left=left, wallets=wallets)
    want = {r["item"].strip(): r["qty"] for r in recovered}     # the page indents ammunition
    bad = [] if offered == want else [f"the list offers {offered}, recovered {want}"]
    bad += [] if value > 0 else [f"control: the list names no sum ({total!r})"]
    bad += [f"{n}: funds {before[n]} -> {after[n]} (want + {value})" for n in after if after[n] != before[n] + value]
    bad += [f"{n}: items gone {left[n]} (want {sold})" for n in left if left[n] != sold]
    bad += [f"{n}: wallets per player {w}" for n, w in wallets.items() if w]
    cell("sale", bad, f"all {len(sold)} kinds sold, both machines' funds + {value}")


def check_ok(host, client, ctx):
    cursor = log_mark(client)
    ok = BES.press_ok(client)
    globe = wait(lambda: BES.top(client) == "GeoscapeState" and BES.geo_clean(client), GLOBE_S)
    time.sleep(QUIET_S)
    seen = [t for t in pushed(client, cursor) if t in XCOM_WINDOWS]
    bad = [] if ok.get("pressed") else [str(ok)]
    bad += [] if globe else [f"top {BES.top(client)} {GLOBE_S} s after its OK"]
    bad += [f"pushed {seen}"] if seen else []
    cell("alien_quiet", bad, "its globe after its OK, no X-COM window")
    cursor = log_mark(host)
    ok = BES.press_ok(host)
    medal = wait(lambda: "CommendationState" in pushed(host, cursor), GLOBE_S)
    cell("xcom_medals", [] if medal else [f"no medal window ({ok}, pushed {pushed(host, cursor)})"],
         "the medal window opened on the X-COM machine")
    seen = [t for t in pushed(client, cursor) if t in XCOM_WINDOWS]
    BES.drain(host)
    BES.drain(client)
    same = wait(lambda: checksum(host) and checksum(host) == checksum(client), EQUAL_S)
    now = {gc.name: missions(gc, ctx["squad"]) for gc in (host, client)}
    want = {n: {sid: m + 1 for sid, m in was.items()} for n, was in ctx["missions"].items()}
    files = sorted(set(IB.files(client)) - set(ctx["files"]))
    crashed = sorted(crash_set() - ctx["crashes"])
    evidence("one_world", missions=now, clientFiles=files, crashes=crashed)
    bad = [] if same else [f"checksums differ: host {checksum(host)}, client {checksum(client)}"]
    bad += [] if now == want else [f"missions {now} (want {want})"]
    bad += [f"{gc.name} on {BES.top(gc)}" for gc in (host, client) if BES.top(gc) != "GeoscapeState"]
    bad += [f"the client wrote {files}"] if files else []
    bad += [f"crash files {crashed}"] if crashed else []
    bad += [f"X-COM windows on the alien machine after the host's OK: {seen}"] if seen else []
    cell("one_world", bad, "equal checksums, missions + 1 on both, nothing written by the client")


def main():
    t0 = time.time()
    host = GameClient("host", None, make_user_dir("pvp_after_host", mods=[MEDALS_MOD]))
    client = GameClient("client", None, make_user_dir("pvp_after_client", mods=[MEDALS_MOD]))
    crashes, error = crash_set(), None
    try:
        for gc in (host, client):
            gc.spawn()
            gc.connect()
        ctx = dict(play(host, client), crashes=crashes)
        check_sale(host, client, check_pages(host, client))
        check_ok(host, client, ctx)
    except Exception as e:  # noqa: BLE001 - every cell that was not reached is reported below
        error = f"{type(e).__name__}: {str(e)[:400]}"
        print(f"CAPTURE {error}; host {BES.stack(host)}; client {BES.stack(client)}", flush=True)
    finally:
        harness.shutdown_clients(host, client)
    for name in CELLS:
        if name not in RESULTS:
            cell(name, [f"blocked: {error or 'not reached'}"], "")
    passed = sum(RESULTS.values())
    print(f"\n==== the page after a battle, the host plays X-COM: {passed}/{len(CELLS)} cells PASS, "
          f"wall {time.time() - t0:.1f} s, cpu {cpu_load()} ====")
    sys.exit(0 if passed == len(CELLS) else 2)


if __name__ == "__main__":
    main()
