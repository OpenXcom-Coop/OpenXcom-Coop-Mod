"""test_shared_apply_hold_reset.py: a SHARED second player that leaves the session while it holds
shared applies (its post-battle world not yet adopted) drops them and the apply hold at the session reset, so they can
never drain into the next session's world.

Without the fix CoopSession::resetSession clears no SharedEcon state: the held shared_apply queue (g_applyQ) and the
apply hold (g_applyHold) survive a return to the main menu and drain into the next session's world at its
LoadGameState notifyWorldAdopted().

Fixture: test_battle_end_campaign.stage(..., holds=True): the SHARED battle on SEED_S, the host's hold_world_stream
and the client's hold_world_adopt armed before the ending, the 15 hostiles killed, the host's debriefing ==
HOST_DEBRIEF. Pre-cell (setup failure: one CAPTURE line, the row FAILs "pre-cell"): stage() and the client's
display-only DebriefingState on top within CLIENT_DEBRIEF_S.

Row reset_drops_held_applies (cells in order; a failed cell ends the row and the rest are reported "not reached"):
  (1) the host's world stream parked (its "[coop-test] hold_world_stream: holding" line within ADOPT_S); the host's
      `sell {T, 1}` from a base screen is fenced (host battleEnd.fenceDeferredPasses >= 1 within FENCE_S); the host's
      stream hold released: the client's shared_stats.applyQueued >= 1 and applyHold true within ADOPT_S (its
      hold_world_adopt keeps the adoption, and so the hold, pending).
  (2) the client's disconnect_to_menu: within RESET_S its applyQueued 0 and applyHold false
      (SharedEcon::resetSessionQueues from CoopSession::resetSession).
  (3) the host's reconnect freeze (CoopState 62, "Waiting for ClientPlayer to reconnect...") on top of its
      DebriefingState with RESUME hidden within PAGE_S (the negative control: the host waits until the client
      rejoins; onClientDrop clears resumeAck); the client rejoins (join_tcp on PORT, Profile popups cleared); the host
      presses RESUME only once it is shown (session.press_back_when_shown codes (62,); never a hidden press, which no
      player can make and the test server refuses); the host's OK + drain reaches its GeoscapeState; no crash.
  (4) after the rejoin the client is on its GeoscapeState with applyQueued 0 and applyHold false. For SAME_S both
      machines have applied the same number of commands since the rejoin, and every read finds the same number of T on
      both (the dropped applies never drain into the next session's world: a sale that came back would count once more
      on the client alone and take one T there). The host may send something of its own after its OK, such as the
      month's score points.
Guard: host event_state.fatalVote.armed 0; no new crash log; the client zero-disk at the end.

Without the fix the row fails on cell 2 (the client's applyQueued stays >= 1); with the fix it passes.
ONE "EVIDENCE reset_drops_held_applies:" line, then "PASS reset_drops_held_applies" or "FAIL
reset_drops_held_applies: <message>". ONE run, no skip path; exit 0 only when the row passes, 2 otherwise.

Run:  python tools/coop_test/test_shared_apply_hold_reset.py
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import session
import test_battle_end_campaign as camp
import test_shared_forced_storage as fst
from test_shared_forced_storage import (FixtureMiss, stack, top, wait_until, record, sstats, capture,
                                           run_boot)

T = "STR_SECTOID_CORPSE"           # the item the host sells
BASE = "HostBase"                  # shared_fixture.bring_up's host_base (base 0)
PORT = "47258"
TAG = "shared_apply_hold_reset"
HOLD_LINE = "[coop-test] hold_world_stream: holding"   # the host stream hold line, as in test_battle_end_campaign_fence
ADOPT_S = camp.ADOPT_S             # 15 s
FENCE_S = 3                        # host fenceDeferredPasses >= 1 after the sell (one pump pass is ~16 ms)
RESET_S = 10                       # cell 2: the session reset within 10 s
COOP_DLG_WAIT_PLAYERS = 62         # the host's reconnect freeze (test_reconnect_dialog.py COOP_DLG_WAIT_PLAYERS)
JOIN_S = 120                       # the rejoin's bound (RESUME measured at 2.2 s)
CLIENT_GEO_S = camp.OK_S           # 10 s: the client's GeoscapeState after the host's OK + drain (cell 4)
SAME_S = 1.0                       # cell 4: so long both machines agree without a break


def pre_apply_hold(js, ctx):
    """test_battle_end_campaign.stage() with both holds armed (holds=True), then the client's display-only
    debriefing on top."""
    try:
        camp.stage("reset_drops_held_applies", js, ctx, wound=False, holds=True)
    except camp.FixtureMiss as e:
        raise FixtureMiss(f"camp.stage: {e}")
    ok, secs = wait_until(lambda: (lambda d: d.get("shown") is True and d.get("onTop") is True
                                   and d.get("displayOnly") is True)(js.client.cmd({"cmd": "debrief_state"})),
                          camp.CLIENT_DEBRIEF_S)
    ctx["clientDebrief"] = {"ok": ok, "secs": secs}
    if not ok:
        capture("client debriefing", f"no client display-only DebriefingState on top within {camp.CLIENT_DEBRIEF_S}s",
                (js.host, js.client))


def stock(gc):
    return (session._campaign_base0(gc).get("items") or {}).get(T, 0)


def queue(gc):
    s = sstats(gc)
    return s.get("applyQueued"), s.get("applyHold")


def reset_cells(host, client, ctx):
    def cell_sale_held():
        ok, secs = wait_until(lambda: camp.log_count(host, HOLD_LINE) >= 1, ADOPT_S)
        ctx["parked"] = {"reached": ok, "secs": secs}
        if not ok:
            return [f"the host's world stream never parked within {ADOPT_S}s (no '{HOLD_LINE}' line)"]
        r = host.cmd({"cmd": "sell", "item": T, "count": 1, "base": BASE})
        ok, secs = wait_until(lambda: (record(host).get("fenceDeferredPasses") or 0) >= 1, FENCE_S, 0.1)
        ctx["sell"] = {"resp": {k: r.get(k) for k in ("ok", "sent", "error")},
                       "fenceDeferredPasses": record(host).get("fenceDeferredPasses"), "secs": secs}
        f = [] if r.get("ok") and r.get("sent") else [f"host sell answered {ctx['sell']['resp']}"]
        if not ok:
            f.append(f"host battleEnd.fenceDeferredPasses={ctx['sell']['fenceDeferredPasses']!r} {FENCE_S}s after the "
                     f"sell (want >= 1)")
        if f:
            return f
        ctx["releaseHost"] = host.cmd({"cmd": "hold_world_stream", "on": False})
        last = {}

        def held():
            last["q"], last["h"] = queue(client)
            return isinstance(last["q"], int) and last["q"] >= 1 and last["h"] is True
        ok, secs = wait_until(held, ADOPT_S)
        crec = record(client)
        ctx["held"] = {"applyQueued": last.get("q"), "applyHold": last.get("h"), "secs": secs,
                       "worldHeld": crec.get("worldHeld"), "worldAdopted": crec.get("worldAdopted")}
        return [] if ok else [f"client shared_stats applyQueued={last.get('q')!r} applyHold={last.get('h')!r} "
                              f"{ADOPT_S}s after the host's release (want >= 1 and true)"]

    def cell_reset_drops():
        r = client.cmd({"cmd": "disconnect_to_menu"})
        last = {}

        def reset():
            last["q"], last["h"] = queue(client)
            return last["q"] == 0 and last["h"] is False
        ok, secs = wait_until(reset, RESET_S)
        ctx["reset"] = {"resp": {k: r.get(k) for k in ("ok", "error")}, "applyQueued": last.get("q"),
                        "applyHold": last.get("h"), "secs": secs, "clientStack": stack(client)}
        return [] if ok else [f"the client's applyQueued={last.get('q')!r} applyHold={last.get('h')!r} {RESET_S}s "
                              f"after its disconnect_to_menu (want 0 and false: the session reset drops the held "
                              f"applies)"]

    def cell_rejoin_resume():
        last = {}

        def info():
            d = host.cmd({"cmd": "coop_dialog_info"})
            last["dialog"] = {k: d.get(k) for k in ("present", "code", "backVisible", "title")}
            return last["dialog"]

        def frozen():
            last["stack"] = stack(host)
            d = info()
            return (last["stack"][-1:] == ["CoopState"] and d["code"] == COOP_DLG_WAIT_PLAYERS
                    and d["backVisible"] is False)
        ok, secs = wait_until(frozen, fst.PAGE_S, 0.1)
        ctx["freeze"] = {"reached": ok, "secs": secs, "stack": last.get("stack"), "dialog": last.get("dialog")}
        if not ok:
            return [f"the host's reconnect freeze (code {COOP_DLG_WAIT_PLAYERS}, RESUME hidden) not on top within "
                    f"{fst.PAGE_S}s of the client's leave (stack {last.get('stack')}, dialog {last.get('dialog')})"]
        ctx["beforeJoin"], ctx["hostBeforeJoin"] = sstats(client), sstats(host)
        r = client.cmd({"cmd": "join_tcp", "ip": "127.0.0.1", "port": PORT, "player": "ClientPlayer"})
        ctx["join"] = {k: r.get(k) for k in ("ok", "error")}

        def resume_shown():
            for gc in (host, client):
                if session.has_state(gc, "Profile"):     # the Profile popups a join pushes
                    # top: a press while the world loads would close the LoadGameState over the client's Profile
                    gc.cmd({"cmd": "profile_ok", "top": True})
            d = info()
            return d["code"] == COOP_DLG_WAIT_PLAYERS and d["backVisible"] is True
        ok, secs = wait_until(resume_shown, JOIN_S, 0.2)
        ctx["rejoin"] = {"resumeShown": ok, "secs": secs, "dialog": last.get("dialog"), "hostStack": stack(host),
                         "clientStack": stack(client)}
        if not ok:
            return [f"the host's RESUME not shown within {JOIN_S}s of the client's join_tcp {ctx['join']} (host dialog "
                    f"{last.get('dialog')}, stacks {ctx['rejoin']['hostStack']} / {ctx['rejoin']['clientStack']})"]
        resp = session.press_back_when_shown(host, "host RESUME", codes=(COOP_DLG_WAIT_PLAYERS,), timeout=fst.PAGE_S)
        ctx["resume"] = {k: resp.get(k) for k in ("ok", "code", "backVisible", "error")}
        ok, secs = wait_until(lambda: top(host) == "DebriefingState", fst.PAGE_S, 0.1)
        ctx["debriefBeforeOk"] = {"debriefOnTop": ok, "secs": secs, "stack": stack(host)}
        return camp.host_ok_drain(host, ctx, "hostOk")

    def cell_queue_empty():
        before = [(ctx.get(k) or {}).get("applyCount") for k in ("beforeJoin", "hostBeforeJoin")]
        last = {"since": None, "stock": []}

        def settled():
            last["stack"], last["s"] = stack(client), sstats(client)
            return last["stack"] == ["GeoscapeState"]

        def same():
            now = [sstats(gc).get("applyCount") for gc in (client, host)]
            known = all(isinstance(n, int) for n in now + before)
            last["applied"] = [n - b for n, b in zip(now, before)] if known else [now, before]
            pair = [stock(client), stock(host)]
            if pair not in last["stock"]:
                last["stock"].append(pair)
            if not known or last["applied"][0] != last["applied"][1]:
                last["since"] = None
            elif last["since"] is None:
                last["since"] = time.time()
            return last["since"] is not None and time.time() - last["since"] >= SAME_S
        ok, secs = wait_until(settled, CLIENT_GEO_S)
        agree, _ = wait_until(same, CLIENT_GEO_S, 0.1)
        s = sstats(client)
        ctx["afterRejoin"] = {"reached": ok, "secs": secs, "clientStack": last.get("stack"),
                              "applyQueued": s.get("applyQueued"), "applyHold": s.get("applyHold"),
                              "applied client/host": last["applied"], "stock client/host": last["stock"]}
        f = [] if ok else [f"the client's stack {last.get('stack')} {CLIENT_GEO_S}s after the host's drain (want "
                           f"['GeoscapeState'])"]
        if (s.get("applyQueued"), s.get("applyHold")) != (0, False):
            f.append(f"the client's applyQueued={s.get('applyQueued')!r} applyHold={s.get('applyHold')!r} after the "
                     f"rejoin (want 0 and false)")
        if not agree:
            f.append(f"commands applied since the rejoin, client/host: {last['applied']} (want the same on both for "
                     f"{SAME_S} s: a dropped apply never drains into the next session)")
        # every pair that was read: the world check finds a wrong stock and puts it right within seconds
        if any(c != h or not h for c, h in last["stock"]):
            f.append(f"{T} in stock, client/host: {last['stock']} (want the same number on both all the time, above 0)")
        return f
    return [
        ("1 the fenced host sale reaches the client's held apply queue", cell_sale_held),
        ("2 the client's session reset drops the held applies and the hold", cell_reset_drops),
        ("3 the client rejoins, the host RESUMEs once shown, its OK + drain reaches its geoscape", cell_rejoin_resume),
        ("4 after the rejoin the client's apply queue stays empty and no dropped apply comes back", cell_queue_empty),
    ]


def main():
    t0, results, walls = time.time(), {}, {}
    run_boot("apply_hold", TAG, PORT, None, pre_apply_hold, (("reset_drops_held_applies", reset_cells),), results,
             walls)
    ok = bool(results.get("reset_drops_held_applies"))
    print(f"\ntest_shared_apply_hold_reset: {int(ok)}/1 passed (pass={['reset_drops_held_applies'] if ok else []} "
          f"fail={[] if ok else ['reset_drops_held_applies']}) in {time.time() - t0:.1f}s (boot walls {walls})",
          flush=True)
    return 0 if ok else 2


if __name__ == "__main__":
    sys.exit(main())
