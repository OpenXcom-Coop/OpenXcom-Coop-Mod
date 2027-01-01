"""test_pvp_landing_hold.py: in a gm3 PvP campaign (host = the aliens, client = X-COM) on the host's one world, the
X-COM player's "Waiting for <host>" box (CoopState(3)) stays from its YES on the landing prompt until the host's battle
starts. The host's routine save-progress reply does not close it, the landing prompt is not pushed a second time, and the
X-COM player's globe never becomes its top screen in between.

The hold's title ("Waiting for HostPlayer" / "Disconnect") is EVIDENCE, never asserted.

Boot: gm3 (the HOST plays the aliens), lobby key 48046, dirs pvp_landing_hold_host / pvp_landing_hold_client.
Bring-up: PF.start_pvp_campaign (alien_player="host"); HOST0 / CLIENT0 (G3B's bring_up, copied with the key as a
parameter); preconditions gamemode 3 on both, coop_sides.playsAliens host true / client false, coop_sides.oneWorld true
on both, the client's real base X, its non-coop Skyranger SKY, >= 2 soldiers; geo.slow_clock; crash baseline. Staging:
G3B.stage_landing (the host's mission site, the client's copy, the host's craft_force, the landing prompt on the
client). A bring-up or staging miss is a setup failure: ONE "CAPTURE setup:" line (or G3B's "CAPTURE boot:" line) and
every cell FAILs "boot".
Row landing (one PASS / FAIL line per cell, one EVIDENCE line, one ROW line; a cell whose precondition was never
reached FAILs "blocked"):
  log marks on both and the client's log cursor; both set_seed 1, client confirm_landing; every 0.02 s until both
  battle_state.inBattle (<= 60 s) one sample (client coop_dialog_info, its stack, the host's top). The client keeps back
  its confirmation of the battle download's first piece until two samples are taken, so the wait lasts long enough
  to be seen;
  session.briefings_to_battlescape; landing-common; the client log's "CLIENT phase Active" line (<= 5 s); the screen
  record ([coop-ui] lines after the cursor; HAND = the client's YES, its first CoopState push after the cursor; WIN =
  the events strictly between HAND and the first BattlescapeState push after it, ENTRY).
  landing-entry   both inBattle, the battle-entry spine, 0 new [coop-pvp] log lines on both since the row start,
                  HAND / ENTRY / ACTIVE, >= 2 pre-entry samples.
  landing-hold    every pre-entry sample's top is CoopState with code 3 (the hold) until the battle offer arrives, then
                  code 73 (the battle download over the hold); WIN is the download's push at depth 3, then the
                  entry's unwind of both (pop at depth 2, pop at depth 1).
  landing-prompt  WIN pushes no ConfirmLandingState and no sample's client stack holds one.
  landing-top     no event in WIN but its last has depth 1 (the client's GeoscapeState never on top between HAND and
                  ENTRY).
  landing-common  desyncSeen false on both, 0 new crash files since the confirm, hash_now full EQUAL. No battle end,
                  no debriefing OK.
A failure looks like this: without the hold the client's globe is on top from its YES until the battle download
opens, so the pre-entry samples read GeoscapeState and landing-hold FAILs.

ONE foreground run, no skip path; exit 0 only when every cell passes, else 2.
Run:  python tools/coop_test/test_pvp_landing_hold.py
"""

import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir  # noqa: E402
import session  # noqa: E402
from session import battle_state, event_state  # noqa: E402
import geo  # noqa: E402
import pvp_fixture as PF  # noqa: E402
import battle_end_helpers as BES  # noqa: E402
import test_campaign_battle_gm3 as G3B  # noqa: E402

SILENT_SKIP = "gives research to the only X-COM player, with two each has its own"

KEY = "48046"
SEED_ENTRY = 1                # set on the X-COM CLIENT right before its confirm_landing (as in G3B)
SQUAD = 2
POLL_S = 0.02                 # a sample every ~0.03 s
BOTH_IN_S = 60
LOG_S = 5
OFFER = "[coop-handshake] battle_offer accepted"
ACTIVE = "[coop-handshake] CLIENT phase Active"
# the battle download (CoopState 73) opens over the hold (CoopState 3); the battle's entry takes both off
WIN_ENTRY = [("push", "CoopState", 3), ("pop", "CoopState", 2), ("pop", "CoopState", 1)]
ALL_CELLS = ["landing-entry", "landing-hold", "landing-prompt", "landing-top", "landing-common"]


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


def capture_boot(err, host, client):
    cap = {}
    for gc in (host, client):
        try:
            bs = battle_state(gc)
            with open(os.path.join(gc.user_dir, "openxcom.log"), "rb") as fh:
                tail = fh.read().decode("utf-8", errors="replace").splitlines()[-40:]
            cap[gc.name] = {"stack": G3B.stack(gc), "battle": {k: bs.get(k) for k in ("inBattle", "phase", "side", "turn")},
                            "event_state": {k: v for k, v in event_state(gc).items() if k in ("phase", "desyncSeen", "battleEnd")},
                            "coop_dialog_info": gc.cmd({"cmd": "coop_dialog_info"}), "get_coop": gc.cmd({"cmd": "get_coop"}),
                            "log_tail": tail}
        except Exception as e:  # noqa: BLE001
            cap[gc.name] = f"probe failed: {e!r}"[:300]
    print(f"CAPTURE setup: (missed: {err}): {json.dumps(cap, sort_keys=True, default=str)}", flush=True)
    raise FixtureMiss(err)


def common(host, client, crash0):
    """(ok, detail): desyncSeen false on both, 0 new crash files since crash0, every hash bucket EQUAL."""
    eh, ec = event_state(host), event_state(client)
    new = sorted(G3B.crash_set() - crash0)
    bad = []
    if eh.get("desyncSeen") is not False or ec.get("desyncSeen") is not False:
        bad.append(f"desyncSeen host {eh.get('desyncSeen')!r} client {ec.get('desyncSeen')!r} (want false on both)")
    if new:
        bad.append(f"{len(new)} new crash file(s) since the confirm (first {os.path.basename(new[0])})")
    try:
        session.assert_hash_clean(host, client, full=True)
    except Exception as e:  # noqa: BLE001
        bad.append(f"hash_now full: {str(e)[:400]}")
    return not bad, "; ".join(bad) or "desyncSeen false on both, 0 new crash files, hash_now full EQUAL"


def bring_up(host, client, key, ev):
    """G3B's bring_up (copied, the key as a parameter): spawn, the gm3 campaign (the HOST on the Alien team), HOST0 / CLIENT0,
    geo.slow_clock. The values its gamemode cell checks are preconditions here (a miss = setup failure)."""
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
    return client0, xb


def sample(host, client, t_c):
    """The landing row's monitor sample: the client's coop_dialog_info, then its stack (top; entered = a
    BattlescapeState in it), then the host's top. The dialog is read first so a sample never pairs a pre-entry stack
    with a post-entry dialog."""
    dlg = client.cmd({"cmd": "coop_dialog_info"})
    stk = G3B.stack(client)
    hs = G3B.stack(host)
    s = {"t": round(time.time() - t_c, 2), "top": stk[-1] if stk else None, "entered": "BattlescapeState" in stk,
         "prompt": "ConfirmLandingState" in stk, "hostTop": hs[-1] if hs else None}
    if not s["entered"]:
        s.update(code=dlg.get("code"), title=dlg.get("title"), backText=dlg.get("backText"))
    return s


def screen_record(client, cursor):
    """The client's [coop-ui] / HAND / OFFER / ACTIVE lines after the cursor, in order: (stamp, kind, (op, type, depth) or None).
    HAND follows the first CoopState push after the cursor (the client's YES pushes its wait box)."""
    try:
        with open(os.path.join(client.user_dir, "openxcom.log"), "r", encoding="utf-8", errors="replace", newline="") as f:
            f.seek(cursor)
            lines = f.read().splitlines()
    except OSError:
        lines = []
    out = []
    for ln in lines:
        stamp = ln[1:ln.index("]")] if ln.startswith("[") and "]" in ln else None
        i = ln.find("[coop-ui] ")
        if i >= 0:
            rest = ln[i + len("[coop-ui] "):]
            op = "push" if rest.startswith("push ") else "pop" if rest.startswith("pop ") else None
            j = rest.rfind(" depth=")
            if op and j > 0:
                body = rest[len(op) + 1:j].strip()
                ev = (op, body.split("::")[-1], int(rest[j + len(" depth="):].strip()))
                out.append((stamp, "ui", ev))
                if ev[:2] == ("push", "CoopState") and not any(r[1] == "HAND" for r in out):
                    out.append((stamp, "HAND", None))
            continue
        for kind, lit in (("OFFER", OFFER), ("ACTIVE", ACTIVE)):
            if lit in ln:
                out.append((stamp, kind, None))
    return out


def row_landing(host, client, client0, ev, phases, t0):
    sky = client0["sky"]
    crash0 = G3B.crash_set()
    cur_h, cur_c = G3B.log_mark(host), G3B.log_mark(client)
    cursor = geo._log_cursor(client)
    client.ok({"cmd": "hold_blob_ack", "on": True})
    host.ok({"cmd": "set_seed", "seed": SEED_ENTRY})   # the host makes the battle
    sd, cl = client.cmd({"cmd": "set_seed", "seed": SEED_ENTRY}), client.cmd({"cmd": "confirm_landing"})
    t_c = time.time()
    if not sd.get("ok") or not cl.get("ok"):
        capture_boot(f"client set_seed {sd} / confirm_landing {cl}", host, client)
    ev["stacksAfterConfirm"] = [G3B.stack(host), G3B.stack(client)]
    mon, both, keeping = [], False, True
    while time.time() - t_c < BOTH_IN_S:
        mon.append(sample(host, client, t_c))
        if keeping and len(mon) >= 2 and client.ok({"cmd": "hold_blob_ack"})["held"]:
            client.ok({"cmd": "hold_blob_ack", "on": False})
            keeping = False
        if G3B.in_battle(host) and G3B.in_battle(client):
            both = True
            break
        time.sleep(POLL_S)
    secs = round(time.time() - t_c, 2)
    ev.update(bothInS=secs, inBattle=[G3B.in_battle(host), G3B.in_battle(client)],
              stacksAtBothIn=[G3B.stack(host), G3B.stack(client)])
    phases["bothIn"] = round(time.time() - t0, 1)
    sp_ok, sp_detail = False, "not run (not both inBattle)"
    if both:
        try:
            session.briefings_to_battlescape(host, client)
            sp_ok, sp_detail = True, "spine passed"
        except Exception as e:  # noqa: BLE001
            sp_detail = f"session.briefings_to_battlescape raised: {str(e)[:300]} (stacks {[G3B.stack(host), G3B.stack(client)]})"
    phases["spine"] = round(time.time() - t0, 1)
    c_ok, c_detail = common(host, client, crash0)
    phases["common"] = round(time.time() - t0, 1)

    def has_active():
        return any(k == "ACTIVE" for _s, k, _e in screen_record(client, cursor))
    BES.wait_until(has_active, LOG_S)
    rec = screen_record(client, cursor)
    phases["record"] = round(time.time() - t0, 1)
    pvp = [G3B.log_count_since(host, G3B.PVP_LOG, cur_h), G3B.log_count_since(client, G3B.PVP_LOG, cur_c)]
    hand = next((i for i, r in enumerate(rec) if r[1] == "HAND"), None)
    entry = None if hand is None else next((i for i in range(hand + 1, len(rec)) if rec[i][1] == "ui"
                                            and rec[i][2][:2] == ("push", "BattlescapeState")), None)
    win = [] if entry is None else [r[2] for r in rec[hand + 1:entry] if r[1] == "ui"]
    stamp = lambda kind: next((r[0] for r in rec if r[1] == kind), None)  # noqa: E731
    pre = [s for s in mon if not s["entered"]]
    ebad = [] if both else [f"inBattle host/client {ev['inBattle']} {secs} s after the confirm (want both <= {BOTH_IN_S} s)"]
    ebad += [] if sp_ok or not both else [sp_detail]
    ebad += [f"{G3B.PVP_LOG} lines host/client {pvp} since the row start (want 0 on both)"] if pvp != [0, 0] else []
    ebad += [f"the screen record lacks {n}" for n, ok in (("HAND", hand is not None), ("an ENTRY after HAND", entry is not None),
                                                         ("ACTIVE", stamp("ACTIVE") is not None)) if not ok]
    ebad += [f"{len(pre)} pre-entry sample(s) (want >= 2)"] if len(pre) < 2 else []
    cell("landing-entry", not ebad, "; ".join(ebad)
         or f"both inBattle {secs} s, spine passed; 0 new {G3B.PVP_LOG} lines on both; HAND / ENTRY / ACTIVE in the record; "
         f"{len(pre)} pre-entry samples ({sky['type']}-{sky['id']})")
    if entry is None or not pre:
        block(["landing-hold", "landing-prompt", "landing-top"], "no HAND -> ENTRY window in the client's screen "
              "record or no pre-entry sample")
    else:
        # the hold (3) until the battle offer arrives, then the battle download (73) over it, never the hold again
        codes = [s.get("code") if s["top"] == "CoopState" else None for s in pre]
        first73 = next((i for i, c in enumerate(codes) if c == 73), len(codes))
        hbad = [f"t {s['t']}: top {s['top']} code {s.get('code')!r}" for i, s in enumerate(pre)
                if s["top"] != "CoopState" or s.get("code") != (3 if i < first73 else 73)]
        last_ok = win == WIN_ENTRY
        cell("landing-hold", not hbad and last_ok,
             f"{len(hbad)}/{len(pre)} pre-entry samples without the hold, then the battle download, on top"
             + (f" (first {hbad[0]})" if hbad else "") + f"; WIN {win} (want the hold on top until the battle download "
             f"opens over it, and WIN {WIN_ENTRY}: the download's push over the hold, then the entry's unwind of both)")
        pushes = sum(1 for e in win if e[:2] == ("push", "ConfirmLandingState"))
        seen = [s["t"] for s in mon if s["prompt"]]
        cell("landing-prompt", pushes == 0 and not seen,
             f"{pushes} ConfirmLandingState push(es) in WIN, {len(seen)} sample(s) with "
             f"ConfirmLandingState in the client's stack {seen[:6]} (want 0 / 0)")
        early = [e for e in win[:-1] if e[2] == 1]
        cell("landing-top", not early,
             f"{len(early)} event(s) in WIN before its last at depth 1 {early[:3]} (want none: the client's "
             f"GeoscapeState never on top between the hand-off and the battle entry)")
    cell("landing-common", c_ok, c_detail)
    rle = []
    for s in mon:
        key = [s["top"], s.get("code"), s.get("hostTop")]
        if rle and rle[-1][2:] == key:
            rle[-1][1] = s["t"]
        else:
            rle.append([s["t"], s["t"]] + key)
    bh, bc = battle_state(host), battle_state(client)
    ev.update(samples=rle, preEntry=len(pre),
              hold=sorted({f"{s.get('title')!r} / {s.get('backText')!r}" for s in pre if s.get("code") == 3}),
              win=win, stamps={k: stamp(k) for k in ("HAND", "OFFER", "ACTIVE")}, entryStamp=rec[entry][0] if entry is not None else None,
              pvpLines=pvp, mapFingerprint=[bh.get("mapFingerprint"), bc.get("mapFingerprint")],
              turn=[bh.get("turn"), bc.get("turn")])


def run(host, client, phases, t0):
    ev = {}
    client0, xb = bring_up(host, client, KEY, ev)
    phases["bringUp"] = round(time.time() - t0, 1)
    try:
        G3B.stage_landing(host, client, xb, client0, ev)
    except G3B.FixtureMiss as e:
        raise FixtureMiss(f"G3B.stage_landing: {e}")
    phases["staging"] = round(time.time() - t0, 1)
    row_landing(host, client, client0, ev, phases, t0)
    ev["phases"] = phases
    evidence("landing", ev)
    row_verdict("landing", ALL_CELLS)


def main():
    host = GameClient("host", None, make_user_dir("pvp_landing_hold_host"))
    client = GameClient("client", None, make_user_dir("pvp_landing_hold_client"))
    t0, phases = time.time(), {}
    try:
        run(host, client, phases, t0)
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
    print(f"\n==== gm3 landing hold: {len(RESULTS) - len(fails)}/{len(ALL_CELLS)} cells PASS, "
          f"wall {time.time() - t0:.1f} s ====", flush=True)
    for n in fails:
        print(f"  FAIL {n}", flush=True)
    sys.exit(0 if not fails and len(RESULTS) == len(ALL_CELLS) else 2)


if __name__ == "__main__":
    main()
