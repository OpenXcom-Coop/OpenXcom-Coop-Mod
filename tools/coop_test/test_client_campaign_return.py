"""test_client_campaign_return.py: when the second player (the client) presses OK on its campaign debriefing before
the host's post-battle world has arrived, the client sees a loading dialog with the share of the world received, and
the dialog is gone once the client is back on its geoscape.

After a SHARED campaign battle the host streams its post-battle world to the client, and the client adopts it in place
under its display-only debriefing. An OK pressed before that adoption is remembered and run after it
(connectionTCP::coopDebriefOk). Without the dialog the press did nothing visible until the world arrived. Now it
opens CoopState COOP_DLG_CAMPAIGN_RETURN (74): "Loading campaign N%" with moving dots and a Disconnect button.
The share comes from the world stream itself: every map_result_data chunk carries the stream's whole size (`total`).

The adoption is too fast to watch on one machine, so the test holds it with the TEST-ONLY hooks
test_battle_end_campaign uses: hold_world_stream (the host keeps the stream's end marker) and hold_world_adopt (the
client keeps the adoption).

ONE boot: test_battle_end_campaign's SHARED mixed battle (seed pinned), lobby key 47763, both holds armed before the
kill. Cells, in order (the first failure stops the row):
  1 debriefs   both debriefings up, the client's display-only (test_battle_end_campaign cell 1).
  2 deferred   the client's OK while the world is held: its battleEnd.okDeferred 1; its top CoopState code 74, title
               "Loading campaign N%" + ".  " / ".. " / "...", back "Disconnect" visible; the dots move (>= 2 forms
               over ~1.6 s).
  3 arrived    the host's stream released (the client's adoption still held): the title reads "Loading campaign
               100%" within ADOPT_S.
  4 back       the client's adoption released: the client's top GeoscapeState with no CoopState / LoadGameState on
               its stack within ADOPT_S; battleEnd.debriefOkBranch campaign-client-shared.
  5 host       the host's OK + drain; test_battle_end_campaign's end checks (phase Idle, chk* equal, worldPushed 1,
               the OK branches, zero-disk).

One EVIDENCE line, then PASS / FAIL. One run is the result, no skip path. Exit 0 only on PASS, else 2. Without the
dialog cell 2 FAILS (no CoopState over the debriefing).

Run:  python tools/coop_test/test_client_campaign_return.py
"""

import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import session  # noqa: E402
import shared_fixture  # noqa: E402
import test_battle_end_campaign as BEC  # noqa: E402

KEY = "47763"                     # this file's lobby key
DLG_CAMPAIGN_RETURN = 74          # CoopState COOP_DLG_CAMPAIGN_RETURN
TITLE_RE = re.compile(r"^Loading campaign (\d+)%(\.  |\.\. |\.\.\.)$")
ADOPT_S = 20


def dialog(gc):
    return gc.cmd({"cmd": "coop_dialog_info"})


def cell_deferred(host, client, ctx):
    ok1 = BEC.press_ok(client)
    ok, secs = BEC.wait_until(lambda: dialog(client).get("code") == DLG_CAMPAIGN_RETURN, 10)
    d = dialog(client)
    forms = set()
    for _ in range(9):
        m = TITLE_RE.match(dialog(client).get("title") or "")
        if m:
            forms.add(m.group(2))
        time.sleep(0.2)
    rec = BEC.record(client)
    ctx["deferred"] = {"ok": ok1, "waited": secs, "dialog": d, "top": BEC.top(client), "dotForms": sorted(forms),
                       "okDeferred": rec.get("okDeferred")}
    f = []
    if not ok1.get("pressed"):
        return [ok1.get("note")]
    if rec.get("okDeferred") != 1:
        f.append(f"client battleEnd.okDeferred={rec.get('okDeferred')!r} (want 1: the OK waits for the world)")
    if not ok or BEC.top(client) != "CoopState":
        f.append(f"client top {BEC.top(client)} dialog {d.get('code')} after its OK (want CoopState {DLG_CAMPAIGN_RETURN})")
    if not TITLE_RE.match(d.get("title") or ""):
        f.append(f"client dialog title {d.get('title')!r} (want 'Loading campaign N%' + dots)")
    if d.get("backText") != "Disconnect" or d.get("backVisible") is not True:
        f.append(f"client dialog back {d.get('backText')!r} visible {d.get('backVisible')} (want 'Disconnect' True)")
    if len(forms) < 2:
        f.append(f"dot forms seen over ~1.6 s {sorted(forms)} (want >= 2: the dots move)")
    return f


def cell_arrived(host, client, ctx):
    rel = host.cmd({"cmd": "hold_world_stream", "on": False})
    pct = lambda: (lambda m: int(m.group(1)) if m else None)(TITLE_RE.match(dialog(client).get("title") or ""))  # noqa: E731
    ok, secs = BEC.wait_until(lambda: pct() == 100, ADOPT_S)
    ctx["arrived"] = {"release": rel, "waited": secs, "dialog": dialog(client), "percent": pct()}
    return [] if ok else [f"client dialog title {dialog(client).get('title')!r} {ADOPT_S}s after the host's stream was "
                          f"released (want 'Loading campaign 100%')"]


def cell_back(host, client, ctx):
    rel = client.cmd({"cmd": "hold_world_adopt", "on": False})
    ok, secs = BEC.wait_until(lambda: BEC.geo_clean(client), ADOPT_S)
    rec = BEC.record(client)
    ctx["back"] = {"release": rel, "waited": secs, "stack": BEC.stack(client), "dialog": dialog(client),
                   "debriefOkBranch": rec.get("debriefOkBranch")}
    f = [] if ok else [f"client stack {BEC.stack(client)} {ADOPT_S}s after its adoption was released (want top "
                       f"GeoscapeState, no CoopState / LoadGameState)"]
    if rec.get("debriefOkBranch") != "campaign-client-shared":
        f.append(f"client battleEnd.debriefOkBranch={rec.get('debriefOkBranch')!r} (want 'campaign-client-shared')")
    return f


def cell_host(host, client, ctx):
    return BEC.host_ok_drain(host, ctx, "hostOk") + BEC.end_checks(host, client, ctx)


def main():
    t0, ctx, js, verdict = time.time(), {"row": "campaign_return"}, None, None
    crash0 = session._crash_log_snapshot()
    try:
        try:
            js = shared_fixture.bring_up("client_campaign_return", (0, 0, KEY))
            BEC.stage("campaign_return", js, ctx, holds=True)
        except Exception as e:
            verdict = f"pre-cell (setup failure) {type(e).__name__}: {str(e)[:800]}"
        if verdict is None:
            host, client = js.host, js.client
            cells = [("1 debriefs", lambda: BEC.cell_debriefs(host, client, ctx)),
                     ("2 deferred", lambda: cell_deferred(host, client, ctx)),
                     ("3 arrived", lambda: cell_arrived(host, client, ctx)),
                     ("4 back", lambda: cell_back(host, client, ctx)),
                     ("5 host", lambda: cell_host(host, client, ctx))]
            ctx["cells"] = []
            for i, (name, fn) in enumerate(cells):
                try:
                    f = fn()
                except Exception as e:
                    f = [f"{type(e).__name__}: {str(e)[:600]}"]
                ctx["cells"].append({"cell": name, "pass": not f, "fails": f})
                if f:
                    rest = [c[0] for c in cells[i + 1:]]
                    verdict = f"cell {name}: " + "; ".join(f) + (f" | cells {rest} not reached" if rest else "")
                    break
        new_crash = sorted(session._crash_log_snapshot() - crash0)
        if new_crash:
            verdict = (verdict + " | " if verdict else "") + f"new crash log(s): {new_crash}"
        print(f"EVIDENCE campaign_return: {json.dumps(ctx, sort_keys=True, default=str)}", flush=True)
        print("PASS campaign_return" if verdict is None else f"FAIL campaign_return: {verdict}", flush=True)
    finally:
        if js is not None:
            for gc, hold_cmd in ((js.host, "hold_world_stream"), (js.client, "hold_world_adopt")):
                try:
                    gc.cmd({"cmd": hold_cmd, "on": False})
                except Exception as e:
                    print(f"[client_campaign_return] release {hold_cmd}: {str(e)[:200]}", flush=True)
            try:
                js.shutdown()
            except Exception as e:
                print(f"[client_campaign_return] shutdown: {str(e)[:200]}", flush=True)
    print(f"\ntest_client_campaign_return: {'PASS' if verdict is None else 'FAIL'} in {time.time() - t0:.1f}s",
          flush=True)
    return 0 if verdict is None else 2


if __name__ == "__main__":
    sys.exit(main())
