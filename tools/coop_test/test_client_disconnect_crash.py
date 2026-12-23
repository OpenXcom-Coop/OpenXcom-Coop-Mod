"""test_client_disconnect_crash.py: the second player's Disconnect on a co-op wait window must not crash it.

CoopState::previous runs disconnectTCP() and then pops the dialog. On a client that holds a campaign world,
disconnectTCP has already replaced the whole stack with GoToMainMenuState (issue #82), so a second pop would empty the
stack and Game::run would read it (Game.cpp :563, exit 3, a crash log); the pop runs only while the dialog is still on
top.
One row on one fresh PvP campaign boot pair (pvp_fixture.start_pvp_campaign, the host plays the aliens and the client
places its X-COM base on the host's one world; key "49178", user dirs disconnect_crash_battle_download_host / _client).
Every campaign save is written on the host at once, so the client's wait window here is the battle download (73,
"<host> is starting a mission" over "Loading battle N%", button Disconnect), which every campaign client opens over its
campaign world when it accepts the host's battle:
  battle_download: the client holds its battle_accept (the test-only hold_battle_accept command, so the host streams
      no battle and the 73 stays up), the host's spawn_base_assault on XcomBase -> the client's 73 over its geoscape.
      Cells battle_download_setup, battle_download_alive, battle_download_no_crash, battle_download_main_menu,
      battle_download_host_dialog (the host's 62 on top once the client has left).
The press is a REAL click (click_widget {match: "disconnect"}) once list_widgets reads the button visible true, hidden
false on a top CoopState of code 73; never coop_dialog_back (it presses during the popup).
Without the fix the _alive, _no_crash and _main_menu cells fail and the other 2 cells pass; with it all 5 pass.
One EVIDENCE line per row, one PASS / FAIL line per cell, then the row verdict; a precondition miss ends its row (cells
"not reached"); a boot miss fails the row "boot" with ONE CAPTURE line. ONE foreground run, no skip path, every row
runs after a failure; exit 0 only when every cell passes, else 2. Run: python tools/coop_test/<this file>"""

import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir, cpu_load, cpu_text  # noqa: E402
import session  # noqa: E402
import pvp_fixture  # noqa: E402

KEY = "49178"
BASE = "XcomBase"  # the X-COM player's first base (pvp_fixture names it)
POLL_S, SEEN_S, SHOWN_S, OUTCOME_S, PEER_S, STABLE_S, BOOT_S = 0.005, 10.0, 20.0, 15.0, 20.0, 2.0, 30.0
CELLS = {"battle_download": ("battle_download_setup", "battle_download_alive", "battle_download_no_crash",
                             "battle_download_main_menu", "battle_download_host_dialog")}
TITLE = {73: " is starting a mission\n"}  # the first line names the host; the second animates its share and dots


def unreachable(e): return "unreachable: %s: %s" % (type(e).__name__, str(e)[:120])
def now(t0): return round(time.time() - t0, 3)


def short(x, n=700):
    s = x if isinstance(x, str) else json.dumps(x, default=str, sort_keys=True)
    return s if len(s) <= n else s[:n] + "..."


def probe(f, fallback):
    try:
        return f()
    except Exception as e:  # noqa: BLE001
        return fallback(unreachable(e))


def stk(gc):
    if gc.proc is not None and gc.proc.poll() is not None:
        return "<exited %s>" % gc.proc.poll()
    return probe(lambda: session.states_stripped(gc), lambda u: [u])


def info(gc):
    return probe(lambda: {k: v for k, v in gc.cmd({"cmd": "coop_dialog_info"}).items()
                          if k in ("present", "code", "title", "backVisible")}, lambda u: {"error": u})


def has_save(gc): return probe(lambda: gc.cmd({"cmd": "world_state"}).get("has_save"), lambda u: u)


def cpu():
    c = cpu_load()
    return {"cpu": cpu_text(c["cpu"], 0), "foreign": ",".join(c["wardogs"])}


def disc(gc):
    """(top state, the Disconnect TextButton {visible, hidden} or None) from one list_widgets"""
    r = gc.cmd({"cmd": "list_widgets"})
    st = (r.get("state") or "").replace("class OpenXcom::", "")
    w = next((w for w in r.get("widgets", []) if "TextButton" in (w.get("type") or "")
              and (w.get("text") or "").strip().lower() == "disconnect"), None)
    return st, (None if w is None else {"visible": w.get("visible"), "hidden": w.get("hidden")})


def sight(gc, code, t0, ev):
    """poll coop_dialog_info every POLL_S (one RPC per poll) until present and code == code, within SEEN_S"""
    end = time.time() + SEEN_S
    while time.time() < end:
        d = gc.cmd({"cmd": "coop_dialog_info"})
        if d.get("present") and d.get("code") == code:
            ev["sight"] = now(t0)
            ev["dlg"] = {gc.name: {k: d.get(k) for k in ("code", "title", "backVisible")}}
            return True
        time.sleep(POLL_S)
    ev["sight"] = "code %s not seen in %.0f s: %s" % (code, SEEN_S, short(info(gc), 200))
    return False


def shown(gc, code, t0, ev):
    """poll until a top CoopState of `code` shows its Disconnect TextButton visible true, hidden false, within SHOWN_S"""
    trail, end = [], time.time() + SHOWN_S
    ev["trail"] = trail
    while time.time() < end:
        st, w = disc(gc)
        d = gc.cmd({"cmd": "coop_dialog_info"})
        k = [st, d.get("code"), None if w is None else w["visible"], None if w is None else w["hidden"]]
        if not trail or trail[-1][1:] != k:
            trail.append([now(t0)] + k)
        if st != "CoopState" or d.get("code") != code:
            ev["shown"] = "closed before shown at %s" % now(t0)
            return None
        if w is not None and w["visible"] is True and w["hidden"] is False:
            ev["shown"] = now(t0)
            return d.get("title") or ""
        time.sleep(POLL_S)
    ev["shown"] = "Disconnect not shown in %.0f s" % SHOWN_S
    return None


def outcome(gc, t0, ev, want):
    """poll every 0.1 s within OUTCOME_S until the process exits or its stack == want and has_save is false;
    a probe exception reads "unreachable". Returns True when `want` was reached."""
    end, last = time.time() + OUTCOME_S, None
    while time.time() < end:
        if gc.proc.poll() is not None:
            ev["outcome"] = {"t": now(t0), "exit": gc.proc.poll()}
            return False
        s = stk(gc)
        hs = has_save(gc) if s == want else None
        last = [s, hs]
        if s == want and hs is False:
            ev["outcome"] = {"t": now(t0), "stack": s, "has_save": hs}
            return True
        time.sleep(0.1)
    ev["outcome"] = {"miss": "neither an exit nor %s in %.0f s" % (want, OUTCOME_S), "last": last}
    return False


def peer(gc, code, t0, ev):
    """within PEER_S of the outcome: the process alive and its top state a CoopState with coop_dialog_info.code == code"""
    end, last = time.time() + PEER_S, None
    while time.time() < end:
        if gc.proc.poll() is not None:
            ev["peer"] = {"t": now(t0), "exit": gc.proc.poll()}
            return False
        s, d = stk(gc), info(gc)
        last = {"stack": s, "dlg": d}
        if s[-1:] == ["CoopState"] and d.get("code") == code:
            ev["peer"] = dict(last, t=now(t0))
            return True
        time.sleep(0.1)
    ev["peer"] = dict(last or {}, miss="no top CoopState %s in %.0f s" % (code, PEER_S))
    return False


def settle(host, client, ev):
    """both tops GeoscapeState, both stacks unchanged STABLE_S, within BOOT_S"""
    t0, last, since = time.time(), None, time.time()
    while time.time() - t0 < BOOT_S:
        cur = (tuple(stk(host)), tuple(stk(client)))
        if cur != last:
            last, since = cur, time.time()
        if cur[0][-1:] == ("GeoscapeState",) and cur[1][-1:] == ("GeoscapeState",) and time.time() - since >= STABLE_S:
            ev["settle"] = now(t0)
            return True
        time.sleep(0.1)
    return False


def capture(host, client):  # a boot miss: both stacks, coop_dialog_info, get_coop
    return {gc.name: {"stack": stk(gc), "dlg": info(gc), "get_coop": probe(lambda gc=gc: gc.cmd({"cmd": "get_coop"}), lambda u: u)}
            for gc in (host, client)}


def first_frame(p):
    with open(p, encoding="utf-8", errors="replace") as fh:
        return next((ln.strip() for ln in fh if ln.strip().startswith("#0 ")), None)


def crash_lines(paths):  # each new crash_*.log and its #0 line
    return {os.path.basename(p): probe(lambda p=p: first_frame(p), lambda u: u) for p in sorted(paths)}


def press(clicker, other, code, rid, t0, ev, cells, ok):
    """shown -> one REAL click -> the row's setup cell (a miss ends the row)"""
    title = shown(clicker, code, t0, ev) if ok else None
    ev["stackBeforeClick"] = {clicker.name: stk(clicker), other.name: stk(other)}
    click = clicker.cmd({"cmd": "click_widget", "match": "disconnect"}) if title is not None else {}
    ev["click"] = {"t": now(t0), "ok": click.get("ok"), "text": click.get("text")} if click else "not sent"
    pre = (title is not None and TITLE[code] in title and (ev.get("hold") or {}).get("held") is True
           and click.get("ok") is True and click.get("text") == "Disconnect")
    cells[rid + "_setup"] = (pre, dict({k: ev.get(k) for k in ("hold", "trigger", "sight", "shown", "click")},
                                       title=title))
    return pre


def finish(clicker, other, rid, t0, ev, cells, crash0):
    """outcome -> peer -> the crash diff -> the row's cells"""
    reached = outcome(clicker, t0, ev, ["MainMenuState"])
    alive = clicker.proc.poll() is None
    ev["afterOutcome"] = {clicker.name: stk(clicker)}
    peer_ok = peer(other, 62, t0, ev)
    time.sleep(1.0)  # the crash handler's files
    new = session._crash_log_snapshot() - crash0
    ev["newCrash"] = crash_lines(new)
    ev["exit"] = {clicker.name: clicker.proc.poll(), other.name: other.proc.poll()}
    cells[rid + "_alive"] = (alive, {"outcome": ev["outcome"], "exit": clicker.proc.poll()})
    cells[rid + "_no_crash"] = (not new, ev["newCrash"])
    cells[rid + "_main_menu"] = (reached, ev["outcome"])
    cells[rid + "_host_dialog"] = (peer_ok, ev["peer"])


def row_battle_download(host, client, ev, cells, crash0):
    """the client holds its battle_accept -> the host's base assault on BASE -> the client's 73 "... is starting a
    mission" over its campaign world"""
    t0 = time.time()
    arm = client.cmd({"cmd": "hold_battle_accept", "on": True})
    ev["hold"] = {"armed": arm.get("armed")}
    ev["trigger"] = host.cmd({"cmd": "spawn_base_assault", "base": BASE}) if arm.get("armed") is True else "not sent"
    ok = isinstance(ev["trigger"], dict) and ev["trigger"].get("ok") is True and sight(client, 73, t0, ev)
    if ok:
        ev["hold"]["held"] = client.cmd({"cmd": "hold_battle_accept"}).get("held")
    if press(client, host, 73, "battle_download", t0, ev, cells, ok):
        finish(client, host, "battle_download", t0, ev, cells, crash0)


def run_row(rid, body):
    """one fresh PvP campaign boot pair; settle; the row body; then both shut down"""
    cells, ev, w0, boot_capture = {}, {"cpu": cpu()}, time.time(), None
    host = GameClient("host", None, make_user_dir("disconnect_crash_%s_host" % rid.lower()))
    client = GameClient("client", None, make_user_dir("disconnect_crash_%s_client" % rid.lower()))
    try:
        host.spawn(); host.connect()
        client.spawn(); client.connect()
        try:
            pvp_fixture.start_pvp_campaign(host, client, KEY, alien_player="host")
            booted = settle(host, client, ev)
        except Exception as e:  # noqa: BLE001
            booted, ev["bootError"] = False, unreachable(e)
        if not booted:
            boot_capture = capture(host, client)
            return cells, ev, boot_capture
        ev["before"] = {"host": stk(host), "client": stk(client)}
        body(host, client, ev, cells, session._crash_log_snapshot())
    except Exception as e:  # noqa: BLE001
        ev["error"] = unreachable(e)
    finally:
        for gc, exp in ((client, (0, 3, 3221226505)), (host, (0, 3221226505))):  # a crashed client already exited 3
            try:
                if gc.proc is not None:
                    gc.shutdown(expected_returncodes=exp)
            except Exception as e:  # noqa: BLE001
                ev.setdefault("shutdown", {})[gc.name] = str(e)[:200]
        ev["rc"] = {gc.name: gc.proc.poll() if gc.proc is not None else None for gc in (host, client)}
        ev["wall"] = round(time.time() - w0, 1)
    return cells, ev, boot_capture


def report(rid, cells, ev, boot_capture):
    print("EVIDENCE %s: %s" % (rid, short(ev, 4000)), flush=True)
    if boot_capture is not None:
        print("FAIL %s boot: both tops not GeoscapeState for %.0f s within %.0f s" % (rid, STABLE_S, BOOT_S),
              flush=True)
        print("CAPTURE %s: %s" % (rid, short(boot_capture, 3000)), flush=True)
    passed = []
    for name in CELLS[rid]:
        ok, detail = cells.get(name, (False, "not reached"))
        print(("PASS %s" % name) if ok else ("FAIL %s: %s" % (name, short(detail))), flush=True)
        passed += [name] if ok else []
    print("ROW %s: %s (%d/%d cells, wall %s s)" % (rid, "PASS" if len(passed) == len(CELLS[rid]) else "FAIL",
                                                  len(passed), len(CELLS[rid]), ev.get("wall")), flush=True)
    return passed


def main():
    t0, passed, walls = time.time(), [], {}
    for rid, body in (("battle_download", row_battle_download),):
        cells, ev, boot_capture = run_row(rid, body)
        passed += report(rid, cells, ev, boot_capture)
        walls["row_" + rid] = ev.get("wall")
    failed = [c for rid in CELLS for c in CELLS[rid] if c not in passed]
    total = sum(len(v) for v in CELLS.values())
    print("\ntest_client_disconnect_crash: %d/%d cells passed (fail=%s) walls %s in %.1fs"
          % (total - len(failed), total, failed, json.dumps(walls), time.time() - t0), flush=True)
    return 2 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
