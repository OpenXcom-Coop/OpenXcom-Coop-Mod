"""test_host_sight.py: the host decides what the second player's units see. The second player's machine keeps each
unit's `visible` flag, its list of seen units and its list of units spotted this turn exactly as the host has them,
whatever its own lighting says, and a disagreement is caught by the `sight` hash bucket and repaired.

Rows, in order (every row runs after a failure; a cell's name is <row>-<cell>):
  client_light_off  the second player presses the personal-light key (SDLK_l, Options::keyBattlePersonalLighting)
      on its machine. Its own lighting goes dark around A; the host's does not.
      client_light_off-pre       A in list(V) on both; vis(A) true on both; personalLight true on both.
      client_light_off-toggle    personalLight host true, client false (the toggle stays on the machine that pressed
                                 it); host list(V) still holds A (precondition).
      client_light_off-list      list(client, V) equal to list(host, V).
      client_light_off-vis       vis(A) equal on both.
      client_light_off-restored  after a second press on the client: personalLight true on both, lists equal.
  host_light_off  the host presses the same key.
      host_light_off-pre       A in list(V) on both; personalLight true on both.
      host_light_off-toggle    personalLight host false, client true.
      host_light_off-host      host list(V) without A (precondition: the host's dark drops A).
      host_light_off-list      list(client, V) equal to list(host, V) within W_SIGHT.
      host_light_off-vis       vis(A) equal on both.
      host_light_off-restored  after a second press on the host: personalLight true on both, A in list(V) on both.
  bucket_repair  LAST (it freezes the second player and repairs). A client-only corrupt_bucket {sight}, then a host
      real-UI kneel toggle of KNEELER (a parked host soldier that sees no alien).
      bucket_repair-guard     corrupt_bucket ok on the client; hash_now full: `sight` is the only differing bucket.
      bucket_repair-caught    client and host desync records: +1 each, client last.bucket == "sight".
      bucket_repair-repaired  test_desync_resync's REPAIRED within its W_REPAIR.
      bucket_repair-equal     after the repair: every hash bucket equal; vis and list(V) equal on both.
Every row but bucket_repair also has <row>-common: hash_now full every bucket EQUAL, desyncSeen false on both, no
new crash file. bucket_repair-crash: no new crash file.

A build where the second player computes its own sight fails client_light_off-list (its toggle re-runs its own
sight in the dark and drops A), host_light_off-list (nothing tells it the host's soldiers lost A) and every
bucket_repair cell (no `sight` bucket). Its other cells pass.

ONE classic co-op NIGHT boot (lobby key 46645, user dirs host_sight_host / host_sight_client), the boot and staging
of test_client_sight_night (imported): write_night_cfg (darkness 15) in the host's user dir before it starts,
SEED_ROSTER 1, SEED_MAP 1, seat_count 2, pin_ai_neutral (A the only alien, base TU 0), reactions 0 for every X-COM
unit on both, the parking, A on A_N, V (9) on V_N, the client turn intent V -> 6. Then B (10) on B_START facing 2
(its personal light lights A) + light_recompute on both, and client turn intents V -> 5 -> 6. Fixture values carry
a replacement rule: the nearest value that meets the stated precondition; a row stops only when none does.

One EVIDENCE line per row, one PASS / FAIL line per cell, then the row verdict. A bring-up failure prints ONE
"CAPTURE boot:" line and fails every row "boot". No skip path; exit 0 only when every cell passes, else 2.

Run:  python tools/coop_test/test_host_sight.py
"""

import glob
import os
import sys
import time
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness
from harness import GameClient, make_user_dir
import session
from session import event_state, assert_hash_clean
import test_light_scope as ls
import test_client_alien_sight as cas
import test_client_sight_night as csn
import test_hash_coverage as hcv
import test_desync_resync as dr

KEY = "46645"
SDLK_L = 108                         # Options::keyBattlePersonalLighting default (SDLK_l, Options.cpp:341)
A_ID, V_ID, B_ID = csn.A_ID, csn.V_ID, csn.B_ID
KNEELER = 12                         # a parked host-seat soldier (csn.PARK); sees no alien there
W_SIGHT, W_LIGHT, POLL = 10.0, 10.0, 0.1

ROWS = (("client_light_off", ("client_light_off-pre", "client_light_off-toggle", "client_light_off-list",
                              "client_light_off-vis", "client_light_off-restored", "client_light_off-common")),
        ("host_light_off", ("host_light_off-pre", "host_light_off-toggle", "host_light_off-host",
                            "host_light_off-list", "host_light_off-vis", "host_light_off-restored",
                            "host_light_off-common")),
        ("bucket_repair", ("bucket_repair-guard", "bucket_repair-caught", "bucket_repair-repaired",
                           "bucket_repair-equal", "bucket_repair-crash")))
RESULTS = {}
CRASH0 = set()
STAGED = {"ok": None, "detail": ""}
_BUF = {"ev": [], "lines": []}
ua, short = cas.ua, cas.short


def ev(text):
    _BUF["ev"].append(text)


def cell(name, ok, detail):
    RESULTS[name] = bool(ok)
    _BUF["lines"].append(f"{'PASS' if ok else 'FAIL'} {name}: {detail}")


def flush_row(row, cells):
    print(f"EVIDENCE {row}: {' || '.join(_BUF['ev'])}", flush=True)
    for line in _BUF["lines"]:
        print(line, flush=True)
    print(f"ROW {row}: {'PASS' if all(RESULTS.get(c) for c in cells) else 'FAIL'}", flush=True)
    _BUF["ev"], _BUF["lines"] = [], []


def crash_files():
    return set(glob.glob(os.path.join(harness.CRASH_DIR, "crash_*")))


def common(host, client, row):
    try:
        assert_hash_clean(host, client, full=True, what=f"host_sight {row}")
        h = "EQUAL"
    except AssertionError as e:
        h = str(e)[:600]
    ds = (event_state(host).get("desyncSeen"), event_state(client).get("desyncSeen"))
    new = sorted(crash_files() - CRASH0)
    cell(f"{row}-common", h == "EQUAL" and ds == (False, False) and not new,
         f"hash_now full {h}; desyncSeen h/c {ds}; new crash files {new}")


def plight(gc, tag):
    return ls.census(gc, f"host_sight_{tag}_{gc.name}").get("personalLight")


def press_light(gc, want, tag):
    """ONE SDLK_l key on @gc, then a bounded wait for its light census to read personalLight == want."""
    gc.ok({"cmd": "inject_input", "kind": "key", "key": SDLK_L})
    t0 = time.time()
    while time.time() - t0 < W_LIGHT:
        if plight(gc, tag) == want:
            return round(time.time() - t0, 2)
        time.sleep(POLL)
    return None


def lists(s):
    return ua(s["h"], V_ID).get("sees"), ua(s["c"], V_ID).get("sees")


def avis(s):
    return ua(s["h"]).get("vis"), ua(s["c"]).get("vis")


def wait_lists_equal(host, client):
    """Polls the two machines' list(V) and vis(A) until equal (bounded by W_SIGHT) -> (seconds or None, snap)."""
    t0 = time.time()
    s = cas.snap(host, client)
    while time.time() - t0 < W_SIGHT:
        if lists(s)[0] == lists(s)[1] and avis(s)[0] == avis(s)[1]:
            return round(time.time() - t0, 2), s
        time.sleep(POLL)
        s = cas.snap(host, client)
    return None, s


def staging_miss(cells, detail):
    ev(f"staging miss: {detail}")
    for c in cells:
        if c not in RESULTS and not c.endswith("-common"):
            cell(c, False, f"staging: {detail}")


def stage(host, client):
    """test_client_sight_night's staging, then B on B_START (its light on A) and V's turn intents 5 -> 6."""
    ok, detail = csn.stage(host, client)
    if not ok:
        return False, f"night staging: {detail}"
    rc = csn.tele_rc(host, client, B_ID, csn.B_START, csn.B_START_DIR)
    r5, _s = cas.client_turn(host, client, V_ID, 5)
    r6, s = cas.client_turn(host, client, V_ID, csn.V_N_DIR)
    lv, vv = lists(s), avis(s)
    good = rc and all(A_ID in (x or []) for x in lv) and vv == (True, True)
    return good, (f"night staging ok; B tele {csn.B_START} + recompute {rc}; V turn intents {r5} {r6}; list(V) h/c "
                  f"{lv}; vis h/c {vv} (want A in both, True / True)")


# ===================== rows =====================


def row_client_light_off(host, client):
    cells = dict(ROWS)["client_light_off"]
    if not STAGED["ok"]:
        staging_miss(cells, STAGED["detail"])
        return common(host, client, "client_light_off")
    s0 = cas.snap(host, client)
    pl0 = (plight(host, "c0"), plight(client, "c0"))
    cell("client_light_off-pre", all(A_ID in (x or []) for x in lists(s0)) and avis(s0) == (True, True)
         and pl0 == (True, True),
         f"list(V) h/c {lists(s0)}; vis h/c {avis(s0)}; personalLight h/c {pl0} (want A in both, True / True, "
         f"True / True)")
    t_off = press_light(client, False, "c1")
    session.wait_seq_barrier(host, client, timeout=30)
    time.sleep(0.5)  # a late client-side recompute would land inside this window
    s1 = cas.snap(host, client)
    pl1 = (plight(host, "c1"), plight(client, "c1"))
    cell("client_light_off-toggle", pl1 == (True, False) and A_ID in (lists(s1)[0] or []),
         f"client key -> personalLight after {t_off} s; personalLight h/c {pl1}; host list(V) {lists(s1)[0]} "
         f"(want True / False, A in the host's list)")
    cell("client_light_off-list", lists(s1)[0] == lists(s1)[1],
         f"list(V) host {lists(s1)[0]} client {lists(s1)[1]} (want equal)")
    cell("client_light_off-vis", avis(s1)[0] == avis(s1)[1], f"vis(A) h/c {avis(s1)} (want equal)")
    t_on = press_light(client, True, "c2")
    session.wait_seq_barrier(host, client, timeout=30)
    t_eq, s2 = wait_lists_equal(host, client)
    pl2 = (plight(host, "c2"), plight(client, "c2"))
    cell("client_light_off-restored", pl2 == (True, True) and t_eq is not None,
         f"second client key -> personalLight after {t_on} s; personalLight h/c {pl2}; lists equal after {t_eq} s: "
         f"h/c {lists(s2)}")
    ev(f"client_light_off: before {cas.fmt(s0)} | after the client key {cas.fmt(s1)} | restored {cas.fmt(s2)}")
    common(host, client, "client_light_off")


def row_host_light_off(host, client):
    cells = dict(ROWS)["host_light_off"]
    if not STAGED["ok"]:
        staging_miss(cells, STAGED["detail"])
        return common(host, client, "host_light_off")
    s0 = cas.snap(host, client)
    pl0 = (plight(host, "h0"), plight(client, "h0"))
    cell("host_light_off-pre", all(A_ID in (x or []) for x in lists(s0)) and pl0 == (True, True),
         f"list(V) h/c {lists(s0)}; personalLight h/c {pl0} (want A in both, True / True)")
    seq0 = event_state(host).get("lastSeqEmitted") or 0
    t_off = press_light(host, False, "h1")
    session.wait_seq_barrier(host, client, timeout=30)
    t_eq, s1 = wait_lists_equal(host, client)
    pl1 = (plight(host, "h1"), plight(client, "h1"))
    cell("host_light_off-toggle", pl1 == (False, True),
         f"host key -> personalLight after {t_off} s; personalLight h/c {pl1} (want False / True)")
    cell("host_light_off-host", A_ID not in (lists(s1)[0] or []),
         f"host list(V) {lists(s1)[0]} (precondition: without {A_ID})")
    cell("host_light_off-list", t_eq is not None,
         f"list(V) host {lists(s1)[0]} client {lists(s1)[1]}; equal after {t_eq} s (want equal within {W_SIGHT} s)")
    cell("host_light_off-vis", avis(s1)[0] == avis(s1)[1], f"vis(A) h/c {avis(s1)} (want equal)")
    evs = [(e.get("seq"), e.get("kind")) for e in (host.cmd({"cmd": "event_log", "tail": 100}).get("events") or [])
           if (e.get("seq") or 0) > seq0]
    t_on = press_light(host, True, "h2")
    session.wait_seq_barrier(host, client, timeout=30)
    t_eq2, s2 = wait_lists_equal(host, client)
    pl2 = (plight(host, "h2"), plight(client, "h2"))
    cell("host_light_off-restored", pl2 == (True, True) and t_eq2 is not None
         and all(A_ID in (x or []) for x in lists(s2)),
         f"second host key -> personalLight after {t_on} s; personalLight h/c {pl2}; lists equal after {t_eq2} s: "
         f"h/c {lists(s2)} (want A in both)")
    ev(f"host_light_off: before {cas.fmt(s0)} | host evs after the key {evs} | after {cas.fmt(s1)} | restored "
       f"{cas.fmt(s2)}")
    common(host, client, "host_light_off")


def row_bucket_repair(host, client):
    cells = dict(ROWS)["bucket_repair"]
    x = SimpleNamespace(host=host, client=client, b0=dr.auth(host).get("battleId"))
    rh0, rc0 = dr.rs(host), dr.rs(client)
    rcor = client.cmd({"cmd": "corrupt_bucket", "name": "sight"})
    hh = (host.cmd({"cmd": "hash_now", "full": True}).get("h") or {})
    ch = (client.cmd({"cmd": "hash_now", "full": True}).get("h") or {})
    diff = sorted(b for b in set(hh) | set(ch) if hh.get(b) != ch.get(b))
    cell("bucket_repair-guard", rcor.get("ok") is True and diff == ["sight"],
         f"client corrupt_bucket sight {rcor}; hash_now full differing buckets {diff} of {len(hh)} "
         f"(want ok, ['sight'])")
    if not RESULTS["bucket_repair-guard"]:
        for c in cells[1:-1]:
            cell(c, False, "not reached (guard)")
    else:
        notes = []
        t_press = time.time()
        k = hcv.host_kneel(host, client, KNEELER, notes, wait_client=False)
        good, rev = dr.repaired(x, rh0, rc0, 1, t_press)
        rh, rc = dr.rs(host), dr.rs(client)
        clast = rc.get("last") or {}
        cell("bucket_repair-caught", dr.delta(rc0, rc, "desyncs") == 1 and dr.delta(rh0, rh, "desyncs") == 1
             and clast.get("bucket") == "sight",
             f"desyncs h/c +{dr.delta(rh0, rh, 'desyncs')}/+{dr.delta(rc0, rc, 'desyncs')}; client last {clast} "
             f"(want +1 / +1, bucket sight)")
        cell("bucket_repair-repaired", good, f"REPAIRED {good}: {short(str(rev), 700)}")
        ok, hev = dr.hash_ok(host, client, "host_sight after the repair")
        s = cas.snap(host, client)
        cell("bucket_repair-equal", ok and lists(s)[0] == lists(s)[1] and avis(s)[0] == avis(s)[1],
             f"HASH {hev}; list(V) h/c {lists(s)}; vis(A) h/c {avis(s)} (want every bucket equal, lists and vis "
             f"equal)")
        ev(f"bucket_repair: kneel {k} notes {notes} | after {cas.fmt(s)}")
    new = sorted(crash_files() - CRASH0)
    cell("bucket_repair-crash", not new, f"new crash files {new}")


ROW_FNS = {"client_light_off": row_client_light_off, "host_light_off": row_host_light_off,
           "bucket_repair": row_bucket_repair}


def main():
    global CRASH0
    t0 = time.time()
    csn.KEY = KEY  # csn.boot joins this file's own lobby key
    host = GameClient("host", 49896, make_user_dir("host_sight_host"))
    client = GameClient("client", 49897, make_user_dir("host_sight_client"))
    blocked = None
    try:
        try:
            csn.boot(host, client)
            CRASH0 = crash_files()
        except Exception as e:  # a bring-up failure fails every row
            csn.capture_boot(host, client, e)
            blocked = "boot"
        if not blocked:
            try:
                STAGED["ok"], STAGED["detail"] = stage(host, client)
            except Exception as e:  # a staging failure fails every row "staging"
                STAGED["ok"], STAGED["detail"] = False, f"staging raised {short(e)}"
            print(f"[host_sight] staging ok {STAGED['ok']}: {STAGED['detail']}", flush=True)
        for row, cells in ROWS:
            if blocked:
                ev(f"not run ({blocked})")
                for c in cells:
                    cell(c, False, blocked)
            else:
                try:
                    ROW_FNS[row](host, client)
                except Exception as e:  # every row runs after a failure
                    ev(f"row raised {short(e)}")
                    for c in cells:
                        if c not in RESULTS:
                            cell(c, False, f"row {row} raised {short(e)}")
            flush_row(row, cells)
    finally:
        for gc in (host, client):
            try:
                gc.shutdown()
            except Exception as e:
                print(f"[host_sight] shutdown {gc.name}: {short(e, 200)}", flush=True)
    names = [c for _, cells in ROWS for c in cells]
    failed = [c for c in names if not RESULTS.get(c)]
    print(f"\ntest_host_sight: {len(names) - len(failed)}/{len(names)} cells passed (fail={failed}) in "
          f"{time.time() - t0:.1f}s", flush=True)
    return 0 if not failed else 2


if __name__ == "__main__":
    sys.exit(main())
