"""test_pvp_battle_target.py: a gm3 PvP campaign battle keeps its target (host = the aliens, client = X-COM). While the
alien host starts the battle in its one world, the Skyranger keeps heading for the battle's mission site and that site
stays in the world on both machines from the X-COM player's YES through the battle start; a won battle's debriefing is
the mission site's on both machines, not a base defence.

The boot: gm3 (the HOST plays the aliens), lobby key 48043, dirs pvp_battle_target_host / pvp_battle_target_client.
Bring-up: PF.start_pvp_campaign (alien_player="host"); HOST0 / CLIENT0 (G3B's bring_up, copied with the key as a
parameter); preconditions gamemode 3 on both, coop_sides.playsAliens host true / client false, coop_sides.oneWorld true
on both, the client's real base X, its non-coop Skyranger SKY, >= 2 soldiers; geo.slow_clock; crash baseline.
Staging: G3B.stage_landing (TOPIC, the squad of two, the host's mission site SITE at X + (0.35, 0.10), the client's copy
of it, the host's craft_force, the landing prompt on the client). A bring-up or staging miss is a setup failure: ONE
"CAPTURE boot:" line (this file's or G3B's) and every remaining cell FAILs "boot".
Rows and cells (one PASS / FAIL line per cell, one EVIDENCE line and one ROW line per row; a row whose precondition was
never reached FAILs each of its cells "blocked: <why>"):
  keeps_target: the battle keeps its target. Log marks on both; client set_seed 1 + confirm_landing; the host's and
     the client's geo_state sampled every 0.1 s until both inBattle (<= 60 s); session.briefings_to_battlescape; a
     sample of each; assert_hash_clean(full=True); a sample of each. The sample's craft = SKY's type / id in the base
     named X (coopIcon false).
     keeps_target-entry (both inBattle, the spine, 0 new [coop-pvp] log lines on both since the row start, >= 2 samples
     of each machine before the hash), keeps_target-dest (every sample of the host AND the client: SKY's destKind
     "site", destId == SITE), keeps_target-site (every sample of each machine: exactly one site with id SITE),
     keeps_target-common (desyncSeen false on both, 0 new crash files since the confirm, hash_now full EQUAL).
     The site's id is its identity on both machines; each site's coopId is EVIDENCE (the client's copy carries its
     own until it adopts the host's world at the battle start).
  mission_ending: the battle ends as the mission's. Host G2F.kill_all faction 1; while the host has no DebriefingState:
     client END TURN + BES.close_host_nextturn(host). mission_ending-end (the host's DebriefingState <= 60 s,
     displayOnly false; the client's display-only one <= 20 s), mission_ending-title (host title == TITLE_WIN, client ==
     host), mission_ending-common (desyncSeen false on both, 0 new crash files since keeps_target).
     No debriefing OK is pressed: the boot shuts down after mission_ending's EVIDENCE line (test_campaign_battle_gm3_end
     covers the return).
A failure looks like this: the Skyranger turns for home or the site leaves a machine's world before the battle starts,
so keeps_target-dest or keeps_target-site FAILs, and the battle ends as a base defence (mission_ending-title reads "Base
is saved").

ONE foreground run, no skip path; exit 0 only when every cell passes, else 2.
Run:  python tools/coop_test/test_pvp_battle_target.py
"""

import glob
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness  # noqa: E402
from harness import GameClient, make_user_dir  # noqa: E402
import session  # noqa: E402
from session import battle_state, event_state  # noqa: E402
import geo  # noqa: E402
import pvp_fixture as PF  # noqa: E402
import battle_end_helpers as BES  # noqa: E402
import test_campaign_battle_gm3 as G3B  # noqa: E402
import test_campaign_battle_gm2 as G2F  # noqa: E402

# ----- measured values -----
KEY = "48043"
SEED = 1                                  # set on the X-COM CLIENT right before its confirm_landing
TITLE_WIN = "Aliens defeated"             # host and client, two boots; a base defence reads "Base is saved"
SQUAD = 2
# ----- bounds -----
BOTH_IN_S = 60
DEBRIEF_S = 60
CLIENT_DEBRIEF_S = 20
POLL_S = 0.1
ALL_CELLS = ["keeps_target-entry", "keeps_target-dest", "keeps_target-site", "keeps_target-common",
             "mission_ending-end", "mission_ending-title", "mission_ending-common"]


class FixtureMiss(Exception):
    pass


RESULTS = []          # (cell, ok, detail)


def cell(name, ok, detail):
    RESULTS.append((name, bool(ok), detail))
    print(f"{'PASS' if ok else 'FAIL'} {name}: {detail}", flush=True)


def block(names, why):
    for n in names:
        if n not in {x[0] for x in RESULTS}:
            cell(n, False, f"blocked: {why}")


def evidence(row, obj):
    print(f"EVIDENCE {row}: {json.dumps(obj, sort_keys=True, default=str)}", flush=True)


def row_verdict(row, names):
    bad = [n for n, ok, _ in RESULTS if n in names and not ok]
    print(f"ROW {row}: {'PASS' if not bad else 'FAIL'}" + (f" ({len(bad)} failing: {bad})" if bad else ""), flush=True)


def stack(gc):
    return session.states_stripped(gc)


def crash_set():
    return set(glob.glob(os.path.join(harness.CRASH_DIR, "crash_*")))


def capture_boot(err, host, client):
    cap = {}
    for gc in (host, client):
        try:
            bs = battle_state(gc)
            with open(os.path.join(gc.user_dir, "openxcom.log"), "rb") as fh:
                tail = fh.read().decode("utf-8", errors="replace").splitlines()[-40:]
            cap[gc.name] = {"stack": stack(gc), "battle": {k: bs.get(k) for k in ("inBattle", "phase", "side", "turn")},
                            "event_state": {k: v for k, v in event_state(gc).items() if k in ("phase", "desyncSeen", "battleEnd")},
                            "coop_dialog_info": gc.cmd({"cmd": "coop_dialog_info"}), "get_coop": gc.cmd({"cmd": "get_coop"}),
                            "log_tail": tail}
        except Exception as e:  # noqa: BLE001
            cap[gc.name] = f"probe failed: {e!r}"[:300]
    print(f"CAPTURE boot: (missed: {err}): {json.dumps(cap, sort_keys=True, default=str)}", flush=True)
    raise FixtureMiss(err)


def common(host, client, crash0, hash_full):
    """(ok, detail): desyncSeen false on both, 0 new crash files since crash0, and, with hash_full, every hash bucket
    EQUAL."""
    eh, ec = event_state(host), event_state(client)
    new = sorted(crash_set() - crash0)
    bad = []
    if eh.get("desyncSeen") is not False or ec.get("desyncSeen") is not False:
        bad.append(f"desyncSeen host {eh.get('desyncSeen')!r} client {ec.get('desyncSeen')!r} (want false on both)")
    if new:
        bad.append(f"{len(new)} new crash file(s) (first {os.path.basename(new[0])})")
    if hash_full:
        try:
            session.assert_hash_clean(host, client, full=True)
        except Exception as e:  # noqa: BLE001
            bad.append(f"hash_now full: {str(e)[:400]}")
    return not bad, "; ".join(bad) or ("desyncSeen false on both, 0 new crash files" + (", hash_now full EQUAL" if hash_full else ""))


def bring_up(host, client, key, ev):
    """G3B's bring_up (copied, the key as a parameter): spawn, the gm3 campaign (the HOST on the Alien team), HOST0 / CLIENT0,
    geo.slow_clock. Its gamemode cell's values are preconditions here (a miss = setup failure)."""
    host.spawn(); host.connect(); client.spawn(); client.connect()
    try:
        gm = PF.start_pvp_campaign(host, client, key, alien_player="host")
    except Exception as e:  # noqa: BLE001
        capture_boot(f"PF.start_pvp_campaign: {e}", host, client)
    ch, cc = G3B.coop(host), G3B.coop(client)
    sh, sc = G3B.side_flags(host), G3B.side_flags(client)
    hg, cg = host.ok({"cmd": "geo_state"}), client.ok({"cmd": "geo_state"})
    xb = next((b for b in cg.get("bases", []) if not b.get("coopBase") and not b.get("coopIcon")), None)
    sky = next((c for c in (xb or {}).get("crafts", []) if "SKYRANGER" in c.get("type", "") and not c.get("coop")), None)
    sb = next((b for b in client.ok({"cmd": "get_soldiers"}).get("bases", []) if not b.get("coopBaseFlag")), None)
    sids = sorted(s["id"] for s in (sb or {}).get("soldiers", []))
    host0 = {"sides": sh, "funds": hg.get("funds"), "realBases": G3B.real_bases(hg)}
    client0 = {"sides": sc, "funds": cg.get("funds"), "realBases": G3B.real_bases(cg),
               "sky": sky and {"type": sky.get("type"), "id": sky.get("id")}, "soldiers": sids}
    ev.update(lobbyGamemode=gm, HOST0=host0, CLIENT0=client0)
    geo.slow_clock(host, client)
    if not (ch.get("gamemode") == 3 and cc.get("gamemode") == 3 and sh.get("playsAliens") is True
            and sc.get("playsAliens") is False and sh.get("oneWorld") is True and sc.get("oneWorld") is True):
        capture_boot(f"gamemode host {ch.get('gamemode')} client {cc.get('gamemode')} (want 3 / 3); coop_sides host {sh} client "
                     f"{sc} (want playsAliens true / false, oneWorld true on both)", host, client)
    if not xb or not sky or len(sids) < SQUAD:
        capture_boot(f"the client has no real base / Skyranger / {SQUAD} soldiers (base {xb and xb.get('name')}, sky {sky}, "
                     f"soldiers {sids})", host, client)
    return host0, client0, xb


def sample(gc, xb_name, sky, t_c):
    """One monitor sample of `gc`'s geo_state: the Skyranger's destination and status (in the base named xb_name, not
    the other player's icon), and the world's mission sites (coop false)."""
    g = gc.ok({"cmd": "geo_state"})
    craft = None
    for b in g.get("bases", []):
        if b.get("name") == xb_name and not b.get("coopIcon"):
            craft = next((c for c in b.get("crafts", []) if c.get("type") == sky["type"] and c.get("id") == sky["id"]), craft)
    return {"t": round(time.time() - t_c, 2), "present": craft is not None, "destKind": craft and craft.get("destKind"),
            "destId": craft and craft.get("destId"), "status": craft and craft.get("status"),
            "sites": [{"id": m.get("id"), "coopId": m.get("coopId")} for m in g.get("missionSites", []) if not m.get("coop")]}


def site_coop_id(gc, site_id):
    """The coopId of the world's mission site `site_id` (coop false) on this machine, or None."""
    return next((m.get("coopId") for m in gc.ok({"cmd": "geo_state"}).get("missionSites", [])
                 if not m.get("coop") and m.get("id") == site_id), None)


def row_keeps_target(host, client, xb, client0, ev, ctx):
    names = ["keeps_target-entry", "keeps_target-dest", "keeps_target-site", "keeps_target-common"]
    sky = client0["sky"]
    site = ev.get("siteHost")
    ev.update(site=site, coopIdAtStart={"host": site_coop_id(host, site), "client": site_coop_id(client, site)})
    crash0 = crash_set()
    cur_h, cur_c = G3B.log_mark(host), G3B.log_mark(client)
    sd, cl = client.cmd({"cmd": "set_seed", "seed": SEED}), client.cmd({"cmd": "confirm_landing"})
    t_c = time.time()
    if not sd.get("ok") or not cl.get("ok"):
        capture_boot(f"client set_seed {sd} / confirm_landing {cl}", host, client)
    ev["stacksAfterConfirm"] = [stack(host), stack(client)]
    mon, both = {"host": [], "client": []}, False

    def take():
        for gc in (host, client):
            mon[gc.name].append(sample(gc, xb["name"], sky, t_c))
    while time.time() - t_c < BOTH_IN_S:
        take()
        if G3B.in_battle(host) and G3B.in_battle(client):
            both = True
            break
        time.sleep(POLL_S)
    secs = round(time.time() - t_c, 2)
    ev.update(bothInS=secs, inBattle=[G3B.in_battle(host), G3B.in_battle(client)], stacksAtBothIn=[stack(host), stack(client)])
    sp_ok, sp_detail = False, "not run (not both inBattle)"
    if both:
        try:
            session.briefings_to_battlescape(host, client)
            sp_ok, sp_detail = True, "spine passed"
        except Exception as e:  # noqa: BLE001
            sp_detail = f"session.briefings_to_battlescape raised: {str(e)[:300]} (stacks {[stack(host), stack(client)]})"
    take()
    n_pre_hash = {k: len(v) for k, v in mon.items()}
    c_ok, c_detail = common(host, client, crash0, hash_full=True)
    take()
    pvp = [G3B.log_count_since(host, G3B.PVP_LOG, cur_h), G3B.log_count_since(client, G3B.PVP_LOG, cur_c)]
    ebad = [] if both else [f"inBattle host/client {ev['inBattle']} {secs} s after the confirm (want both <= {BOTH_IN_S} s)"]
    ebad += [] if sp_ok or not both else [sp_detail]
    ebad += [f"{G3B.PVP_LOG} lines host/client {pvp} since the row start (want 0 on both)"] if pvp != [0, 0] else []
    ebad += [f"{n} {k} sample(s) before the hash (want >= 2)" for k, n in n_pre_hash.items() if n < 2]
    cell("keeps_target-entry", not ebad,
         "; ".join(ebad) or f"both inBattle {secs} s, spine passed; 0 new {G3B.PVP_LOG} lines on both; site {site}, "
         f"{sky['type']}-{sky['id']}; samples before the hash {n_pre_hash}")
    dbad, tbad = [], []
    for nm, ms in mon.items():
        for m in ms:
            if m["destKind"] != "site" or m["destId"] is None or m["destId"] != site:
                dbad.append(f"{nm} t {m['t']}: craft present {m['present']} destKind {m['destKind']!r} destId {m['destId']} "
                            f"(want 'site' / {site})")
            hits = [x for x in m["sites"] if x["id"] == site]
            if site is None or len(hits) != 1:
                tbad.append(f"{nm} t {m['t']}: sites {m['sites']} (want exactly one with id {site})")
    total = sum(len(v) for v in mon.values())
    cell("keeps_target-dest", not dbad,
         (f"{len(dbad)}/{total} samples off target, first {dbad[0]}" if dbad else
          f"{total}/{total} samples (host {len(mon['host'])}, client {len(mon['client'])}): destKind 'site', destId == {site}"))
    cell("keeps_target-site", not tbad,
         (f"{len(tbad)}/{total} samples without the target, first {tbad[0]}" if tbad else
          f"{total}/{total} samples (host {len(mon['host'])}, client {len(mon['client'])}): exactly one site with id {site}"))
    cell("keeps_target-common", c_ok, c_detail)
    bh, bc = battle_state(host), battle_state(client)
    seq = {}
    for nm, ms in mon.items():
        seq[nm] = []
        for m in ms:
            if not seq[nm] or seq[nm][-1][0] != m["destKind"]:
                seq[nm].append([m["destKind"], 0])
            seq[nm][-1][1] += 1
    ev.update(samples={k: len(v) for k, v in mon.items()}, destKindSeq=seq, pvpLines=pvp,
              coopIdSeq={k: [[x["coopId"] for x in m["sites"] if x["id"] == site] for m in v] for k, v in mon.items()},
              siteCounts={k: sorted({len(m["sites"]) for m in v}) for k, v in mon.items()},
              first={k: v[0] if v else None for k, v in mon.items()}, last={k: v[-1] if v else None for k, v in mon.items()},
              turn=[bh.get("turn"), bc.get("turn")], mapFingerprint=[bh.get("mapFingerprint"), bc.get("mapFingerprint")])
    if not (both and sp_ok):
        ctx["blocked"] = "the battle never started on both machines (keeps_target-entry)"
    return names


def row_mission_ending(host, client, ctx, ev):
    names = ["mission_ending-end", "mission_ending-title", "mission_ending-common"]
    if ctx["blocked"]:
        block(names, ctx["blocked"])
        return names
    crash0 = crash_set()
    ev["kills"] = G2F.kill_all(host, client, 1, ev, "kills")
    ev["stacksAfterKills"] = [stack(host), stack(client)]
    if not any("DebriefingState" in s for s in stack(host)):
        ev["endTurn"] = client.cmd({"cmd": "battle_action", "action": "end_turn_button"})
        ev["closeNext"] = BES.close_host_nextturn(host)
    hok, hsecs = BES.wait_until(lambda: "DebriefingState" in stack(host), DEBRIEF_S)
    cok, csecs = BES.wait_until(lambda: (lambda d: d.get("shown") is True and d.get("displayOnly") is True)(
        client.cmd({"cmd": "debrief_state"})), CLIENT_DEBRIEF_S) if hok else (False, 0)
    hd, cd = host.cmd({"cmd": "debrief_state"}), client.cmd({"cmd": "debrief_state"})
    bad = [] if hok else [f"no host DebriefingState within {DEBRIEF_S} s (stack {stack(host)})"]
    if hok and (hd.get("shown") is not True or hd.get("displayOnly") is not False):
        bad.append(f"host debrief_state shown {hd.get('shown')!r} displayOnly {hd.get('displayOnly')!r} (want true / false)")
    if hok and not cok:
        bad.append(f"no client display-only DebriefingState within {CLIENT_DEBRIEF_S} s (shown {cd.get('shown')!r} displayOnly "
                   f"{cd.get('displayOnly')!r}, stack {stack(client)})")
    cell("mission_ending-end", not bad,
         "; ".join(bad) or f"host DebriefingState {hsecs} s (displayOnly false), client display-only {csecs} s")
    if not hok:
        block(["mission_ending-title"], "no host DebriefingState (mission_ending-end)")
    else:
        ht, ct = hd.get("title"), cd.get("title")
        tbad = [] if ht == TITLE_WIN else [f"host title {ht!r} (want {TITLE_WIN!r})"]
        tbad += [] if ct == ht else [f"client title {ct!r} != host {ht!r}"]
        cell("mission_ending-title", not tbad, "; ".join(tbad) or f"title {ht!r} on both")
    cell("mission_ending-common", *common(host, client, crash0, hash_full=False))
    ev.update(hostDebrief=BES.debrief_view(hd), clientDebrief=BES.debrief_view(cd), stacks=[stack(host), stack(client)],
              debriefS=[hsecs, csecs])
    return names


def run(host, client):
    ctx = {"blocked": None}
    keeps_ev = {}
    host0, client0, xb = bring_up(host, client, KEY, keeps_ev)
    try:
        G3B.stage_landing(host, client, xb, client0, keeps_ev)
    except G3B.FixtureMiss as e:
        raise FixtureMiss(f"G3B.stage_landing: {e}")
    names = row_keeps_target(host, client, xb, client0, keeps_ev, ctx)
    evidence("keeps_target", keeps_ev)
    row_verdict("keeps_target", names)
    ending_ev = {}
    names = row_mission_ending(host, client, ctx, ending_ev)
    evidence("mission_ending", ending_ev)
    row_verdict("mission_ending", names)


def main():
    host = GameClient("host", None, make_user_dir("pvp_battle_target_host"))
    client = GameClient("client", None, make_user_dir("pvp_battle_target_client"))
    t0 = time.time()
    try:
        run(host, client)
    except FixtureMiss as e:
        block(ALL_CELLS, f"boot ({str(e)[:200]})")
    except Exception as e:  # noqa: BLE001
        print(f"[ERROR] {type(e).__name__}: {e}", flush=True)
        block(ALL_CELLS, f"error {type(e).__name__}: {str(e)[:200]}")
    finally:
        try:
            host.shutdown()
        finally:
            client.shutdown()
    fails = [n for n, ok, _ in RESULTS if not ok]
    print(f"\n==== gm3 battle target: {len(RESULTS) - len(fails)}/{len(ALL_CELLS)} cells PASS, "
          f"wall {time.time() - t0:.1f} s ====", flush=True)
    for n in fails:
        print(f"  FAIL {n}", flush=True)
    sys.exit(0 if not fails and len(RESULTS) == len(ALL_CELLS) else 2)


if __name__ == "__main__":
    main()
