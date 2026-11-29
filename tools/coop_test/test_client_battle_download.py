"""test_client_battle_download.py: while the host's battle streams to the second player's machine (the client), the
client shows a loading dialog, and the dialog is gone once the battle has started.

The host-authoritative battle starts with a handshake: the host offers the battle (battle_offer), the client accepts
(battle_accept) and the host streams the whole battle to it (the battle blob) before the client loads it. Without the
dialog the client sat on its previous screen with no sign of what was happening until the battle appeared. Now the
client's accept opens CoopState COOP_DLG_BATTLE_DOWNLOAD (73): "<host> is starting a mission" over "Loading battle N%..."
with the share of the battle received so far, and a Disconnect button; it closes once the battle no longer arrives (the client's unwind at the load
removes it with every other pre-battle state).

The download is too fast to watch on one machine, so the test holds it: the TEST-ONLY hold_battle_accept command makes
the client keep its battle_accept, and the host streams nothing until it is released.

ONE boot: test_ai_origins's default NEW BATTLE (roster and map seed 1), lobby key 47762. Rows, in this order:
  held    the client's accept is held: the client's top state is the download dialog.
  loaded  the accept is released: both machines reach turn 1 on the battlescape and the dialog is gone.
Cells:
  held-dialog    coop_dialog_info on the client: present, code 73, title "<host> is starting a mission" over
                 "Loading battle 0%" + moving dots, back button
                 "Disconnect" visible; the client's top state is CoopState.
  held-hold      (precondition) hold_battle_accept armed on the client and an accept held.
  held-dots      the title's dots move: >= 2 of ".  ", ".. ", "..." seen over ~1.6 s.
  loaded-entry   (precondition) the release sent the accept and both machines reached turn 1 (briefings, equip).
  loaded-gone    no CoopState anywhere on the client's stack; its top state is BattlescapeState.
  loaded-common  hash_now full: every bucket EQUAL; desyncSeen false on both; no new crash file.

One EVIDENCE line per row, one PASS / FAIL line per cell. One run is the result, no skip path. Exit 0 only when every
cell passes, else 2. Without the dialog held-dialog FAILS (no CoopState is up), every other cell passes.

Run:  python tools/coop_test/test_client_battle_download.py
"""

import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir  # noqa: E402
import session  # noqa: E402
from session import battle_state, event_state, assert_hash_clean  # noqa: E402
import test_host_combat as HC  # noqa: E402

KEY = "47762"                     # this file's lobby key
SEED_MAP = 1                      # test_ai_origins': set_seed in pre_ok right before newbattle_ok
DLG_BATTLE_DOWNLOAD = 73          # CoopState COOP_DLG_BATTLE_DOWNLOAD
HOST_NAME = "HostPlayer"              # the host's player name (repro_atom_walk's raw.bring_up_lobby)
TITLE_RE = re.compile(r"^HostPlayer is starting a mission\nLoading battle 0%(\.  |\.\. |\.\.\.)$")
STEP_S = 60
ROWS = (("held", ("held-hold", "held-dialog", "held-dots")), ("loaded", ("loaded-entry", "loaded-gone", "loaded-common")))


def dialog(gc):
    return gc.cmd({"cmd": "coop_dialog_info"})


def common(host, client, crash0):
    try:
        assert_hash_clean(host, client, full=True, what="client_battle_download common")
        hashed = "all buckets EQUAL"
    except AssertionError as e:
        hashed = str(e)[:400]
    ds = [event_state(host).get("desyncSeen"), event_state(client).get("desyncSeen")]
    crash = sorted(session._crash_log_snapshot() - crash0)
    return (hashed == "all buckets EQUAL" and ds == [False, False] and not crash,
            f"hash {hashed}; desyncSeen host/client {ds} (want False/False); new crash files {crash} (want none)")


def row_held(host, client, ev):
    arm = {}
    HC.bring_up_lobby_roster_pinned(host, client, KEY)
    seated = {}
    session.bring_up_to_briefings(host, client, seated, seat_count=2,
                                  pre_ok=lambda h: h.ok({"cmd": "set_seed", "seed": SEED_MAP}),
                                  pre_newbattle=lambda h, c: arm.update(c.cmd({"cmd": "hold_battle_accept", "on": True})))
    held = client.wait_for("the client holds its battle_accept",
                           lambda: client.cmd({"cmd": "hold_battle_accept"}).get("held") or None, timeout=STEP_S)
    # the dialog's title runs on its own clock; read it once it is up
    d = client.wait_for("the client's battle-download dialog",
                        lambda: (lambda r: r if r.get("present") and r.get("code") == DLG_BATTLE_DOWNLOAD else None)(
                            dialog(client)), timeout=10)
    top = session.top_state(client)
    # the dots move: sample the title over ~1.6 s (one dot form every 500 ms)
    forms = set()
    for _ in range(9):
        m = TITLE_RE.match(dialog(client).get("title") or "")
        if m:
            forms.add(m.group(1))
        time.sleep(0.2)
    ev.update(arm=arm, held=held, dialog=d, top=top, seated=seated.get("soldierIds"), dotForms=sorted(forms))
    title = d.get("title") or ""
    return {"held-hold": (arm.get("armed") is True and bool(held),
                          f"hold_battle_accept armed {arm.get('armed')} held {held} (want True / True)"),
            "held-dots": (len(forms) >= 2, f"dot forms seen over ~1.6 s {sorted(forms)} (want >= 2 of '.  ', '.. ', "
                                           f"'...': the dots move)"),
            "held-dialog": (d.get("code") == DLG_BATTLE_DOWNLOAD and bool(TITLE_RE.match(title))
                            and d.get("backText") == "Disconnect" and d.get("backVisible") is True
                            and "CoopState" in (top or ""),
                            f"client dialog code {d.get('code')} (want {DLG_BATTLE_DOWNLOAD}) title {title!r} (want "
                            f"'<host> is starting a mission' over 'Loading battle 0%' + dots) back {d.get('backText')!r} visible {d.get('backVisible')} "
                            f"(want 'Disconnect' True); client top state {top!r} (want CoopState)")}


def row_loaded(host, client, crash0, ev):
    rel = client.cmd({"cmd": "hold_battle_accept", "on": False})
    ev["release"] = rel
    entry_err = None
    try:
        session.briefings_to_battlescape(host, client)
    except Exception as e:
        entry_err = f"{type(e).__name__}: {str(e)[:400]}"
    turns = [battle_state(gc).get("turn") for gc in (host, client)]
    d = dialog(client)
    top = session.top_state(client)
    ev.update(entryError=entry_err, turns=turns, dialog=d, top=top)
    return {"loaded-entry": (rel.get("sent") is True and entry_err is None and turns == [1, 1],
                             f"release sent {rel.get('sent')} (want True); battle entry error {entry_err} (want none); "
                             f"turn host/client {turns} (want [1, 1])"),
            "loaded-gone": (d.get("present") is False and "BattlescapeState" in (top or ""),
                            f"client CoopState on its stack {d.get('present')} (code {d.get('code')}, title "
                            f"{d.get('title')!r}) (want none); client top state {top!r} (want BattlescapeState)"),
            "loaded-common": common(host, client, crash0)}


def report(row, cells_names, cells, ev):
    print(f"EVIDENCE {row}: {json.dumps(ev, sort_keys=True, default=str)}", flush=True)
    failed = []
    for c in cells_names:
        ok, detail = cells.get(c, (False, "not reached"))
        print(f"{'PASS' if ok else 'FAIL'} {c}: {detail}", flush=True)
        if not ok:
            failed.append(c)
    print(f"ROW {row}: {'PASS' if not failed else 'FAIL'}", flush=True)
    return failed


def main():
    t0 = time.time()
    crash0 = session._crash_log_snapshot()
    host = GameClient("host", 49976, make_user_dir("client_battle_download_host"))
    client = GameClient("client", 49977, make_user_dir("client_battle_download_client"))
    failed = []
    try:
        ev = {}
        try:
            cells = row_held(host, client, ev)
        except Exception as e:
            cells, ev["error"] = {}, f"{type(e).__name__}: {str(e)[:800]}"
        failed += report("held", ROWS[0][1], cells, ev)
        ev = {}
        try:
            cells = row_loaded(host, client, crash0, ev)
        except Exception as e:
            cells, ev["error"] = {}, f"{type(e).__name__}: {str(e)[:800]}"
        failed += report("loaded", ROWS[1][1], cells, ev)
    finally:
        for gc in (host, client):
            try:
                gc.shutdown()
            except Exception as e:
                print(f"[client_battle_download] shutdown {gc.name}: {type(e).__name__}: {str(e)[:200]}", flush=True)
    total = sum(len(r[1]) for r in ROWS)
    print(f"\ntest_client_battle_download: {total - len(failed)}/{total} cells passed (fail={failed}) in "
          f"{time.time() - t0:.1f}s", flush=True)
    return 0 if not failed else 2


if __name__ == "__main__":
    sys.exit(main())
