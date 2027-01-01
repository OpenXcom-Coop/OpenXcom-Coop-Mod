"""test_leave_waiting_window.py: the second player can leave while it waits for the host to resume the game.

After a rejoin the second player sits behind "Waiting for host to resume the game." (dialog 68), which has no button.
Escape there asks "Disconnect from the host?" (dialog 565). Yes leaves for the main menu as every other Disconnect does.
No, or Escape again, goes back to waiting. The question goes away by itself once the window under it no longer waits.

Boot battle (SHARED campaign, both players in one battle, key 48851):
  normal_leave     the client leaves through the pause menu (ABANDON GAME, YES). The host's screen after it is the
                   reference for "leave".
  battle_arrives   the client rejoins and presses Escape in the short wait before the host's battle arrives (the host's
                   game thread is held meanwhile): the battle replaces the question, the wait over the battle is on top.
  ask              over the battle: Escape opens ONE question, 1.2 s of a held Escape leaves it open; Escape goes back to
                   waiting, and so does a click on No; two quick presses never leave two questions. The client stays
                   connected.
  host_resumes     the host presses RESUME while the question is open: it is gone within 5 s, the client is in the battle,
                   the battle is equal on both machines, a walk of the client's soldier is applied, Escape opens the
                   pause menu.
  leave            the client rejoins, Escape, a click on Yes: main menu, no world left on the client. The host's screen
                   equals the one after normal_leave.
  host_gone        the client rejoins, Escape, the host's process is killed: "Server connection lost" over the question,
                   its OK leads to the main menu, nothing else is left on the stack.
Boot world (SEPARATE campaign on the geoscape, key 48852):
  reload_chat      the host's world is loaded again in a running session and the host's release is held back: an open chat
                   keeps its own Escape, over the wait and over the question.
  world_normal     the reference leave through the pause menu on the geoscape.
  world_leave      rejoin, Escape, the OK key (Yes): main menu, no world, the host's screen equals the reference.
  world_resumes    rejoin, Escape, the host's RESUME: both on the geoscape, no co-op window left, equal worlds.
  reload_released  the same reload: Escape opens the question, the release closes it, equal worlds.
  reload_leave     the same, answered Yes: main menu, no world left on the client; the host waits, the client rejoins
                   into an equal world.
  host_leaves      the client rejoins, Escape, the host leaves for its main menu: "Server connection lost", OK, main menu.
Boot pvp (PvP campaign, the client plays the aliens, key 48853):
  pvp_resumes      rejoin, Escape, back with Escape, Escape again, the host's RESUME: both on the geoscape.
  pvp_leave        rejoin, Escape, Yes: main menu, no world, the host waits for the player.
Boot repair (NEW BATTLE co-op, key 48854):
  repair_fails     a desync repair whose copy does not match, the client's answer held back: Escape opens the question,
                   the failed repair closes it and the window offers its own Disconnect button. Escape does nothing
                   there, the button leads to the main menu.
No new crash log in any boot. Each cell prints PASS or FAIL with the values read. A row that cannot go on fails and the
next row starts from the main menu again. ONE run is the result, no skip path; exit 0 only when every cell passes.

Run:  python tools/coop_test/test_leave_waiting_window.py
"""

import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir, shutdown_clients  # noqa: E402
import geo  # noqa: E402
import pvp_fixture  # noqa: E402
import separate_campaign_fixture as scf  # noqa: E402
import session  # noqa: E402
import shared_fixture  # noqa: E402
import test_desync_resync_fail as failed_repair  # noqa: E402
from test_campaign_rejoin import (Stop, auth, coop, dlg, hash_ok, pos, q, short, stack, top, wait,  # noqa: E402
                                  walk_far)

KEY_BATTLE, KEY_WORLD, KEY_PVP, KEY_REPAIR = 48851, 48852, 48853, 48854
BS, CS, GEO, MENU, PROFILE = "BattlescapeState", "CoopState", "GeoscapeState", "MainMenuState", "Profile"
HOLD, ASK, WAIT_PLAYERS, LOST = 68, 565, 62, 21
ESC, ENTER = 27, 13
HELD_S = 1.2
QUESTION_S = 10.0   # bound for the question to open: its window grows step by step, one step a frame
QUESTION = "Disconnect from the host?"

fails = []


def cell(name, ok, ev):
    print("%s %s: %s" % ("PASS" if ok else "FAIL", name, json.dumps(ev, sort_keys=True, default=str)[:900]), flush=True)
    if not ok:
        fails.append(name)


def key(gc, sym, kind="key"):
    return q(gc, {"cmd": "inject_input", "kind": kind, "key": sym})


def count(gc, code):
    return q(gc, {"cmd": "coop_dialog_count", "code": code}).get("count")


def view(gc):
    d = dlg(gc)
    return {"stack": stack(gc), "code": d.get("code"), "title": d.get("title"), "waits": count(gc, HOLD), "questions": count(gc, ASK)}


def seen(pred, timeout=5.0, interval=0.05):
    """True once pred() holds; False after `timeout` s (the caller's cell shows the values)"""
    t0 = time.time()
    while time.time() - t0 < timeout:
        if pred():
            return True
        time.sleep(interval)
    return False


def usable(gc):
    """the top window has finished opening: a window that still opens hides its texts and buttons and takes no key"""
    texts = [w for w in q(gc, {"cmd": "list_widgets"}).get("widgets", []) if str(w.get("type", "")).endswith("::Text")]
    return bool(texts) and not any(w.get("hidden") for w in texts)


def asked(gc):
    """the question alone over the waiting window"""
    v = view(gc)
    return v["stack"][-2:] == [CS, CS] and v["code"] == ASK and v["questions"] == 1 and v["waits"] == 1 and usable(gc)


def waits(gc):
    v = view(gc)
    return v["stack"][-1:] == [CS] and v["code"] == HOLD and v["questions"] == 0 and v["waits"] == 1 and usable(gc)


def ask(gc, name):
    """Escape on the waiting window -> the question; the row ends when it does not come"""
    wait("the waiting window", lambda: waits(gc), 10.0)
    key(gc, ESC)
    ok = seen(lambda: asked(gc), QUESTION_S)
    cell(name + " Escape opens the question", ok and dlg(gc).get("title") == QUESTION, view(gc))
    if not ok:
        raise Stop("no question on Escape")


def connected(host, client):
    return [coop(gc).get("onConnect") for gc in (host, client)]


def host_view(host):
    """what the host sees of a player who left: its screens, the wait's words and buttons, the state of its battle"""
    d = q(host, {"cmd": "coop_dialog_info"})
    a = auth(host) if BS in stack(host) else {}
    return {"stack": stack(host), "dialog": {k: d.get(k) for k in ("code", "title", "backVisible", "saveQuitVisible",
                                                                    "abandonVisible")},
            "battle": {k: a.get(k) for k in ("phase", "battleId", "peerAbsent", "peerLeftByChoice", "turn")},
            "world": {k: q(host, {"cmd": "world_state"}).get(k) for k in ("has_save", "has_battle")}}


def host_waits(host):
    """the host's wait for the lost player is up -> its view"""
    wait("the host waits for the lost player",
         lambda: dlg(host).get("code") == WAIT_PLAYERS and dlg(host).get("backVisible") is False, 30.0)
    return host_view(host)


def out(client, name):
    """the client is out: the main menu alone, no world"""
    ok = seen(lambda: stack(client) == [MENU], 15.0)
    w = q(client, {"cmd": "world_state"})
    cell(name + " the client is on the main menu without a world", ok and w.get("has_save") is False
         and coop(client).get("coopSession") is False, dict(view(client), has_save=w.get("has_save"), coop=coop(client)))
    if not ok:
        raise Stop("the client did not reach the main menu")


def to_menu(client):
    """bring the client to its main menu whatever the row before left (no verdict)"""
    if stack(client) != [MENU]:
        q(client, {"cmd": "disconnect_to_menu"})
        wait("the client's main menu", lambda: stack(client) == [MENU], 30.0)


def pause_menu_leave(client):
    """a player's normal way out: the pause menu, ABANDON GAME, YES"""
    if BS in stack(client):
        key(client, ESC)
    else:
        q(client, {"cmd": "click_widget", "match": "OPTIONS"})
    wait("the client's pause menu", lambda: top(client) == "PauseState", 10.0)
    session.click_widget_ready(client, "ABANDON GAME")
    wait("the abandon question", lambda: top(client) == "AbandonGameState", 10.0)
    session.click_widget_ready(client, "YES")
    wait("the client's main menu", lambda: stack(client) == [MENU], 20.0)


def popups(*machines):
    """a player's OK on the join popups"""
    for gc in machines:
        if top(gc) == PROFILE:
            q(gc, {"cmd": "profile_ok", "top": True})


def join(host, client, port):
    r = q(client, {"cmd": "join_tcp", "ip": "127.0.0.1", "port": str(port), "player": "ClientPlayer"})
    if not r.get("ok"):
        raise Stop("join_tcp: %s" % r)


def rejoin(host, client, port, under):
    """rejoin up to the waiting window over `under`, the host offering RESUME"""
    host_waits(host)
    session.keep_waiting(host)
    join(host, client, port)

    def held():
        popups(host, client)
        st = stack(client)
        return st[-2:] == [under, CS] and waits(client) and session.everybody_is_back(host) and dlg(host).get("code") == WAIT_PLAYERS
    wait("the client's wait over %s and the host's RESUME" % under, held, 90.0)


def read_line(gc):
    while b"\n" not in gc.buf:
        chunk = gc.sock.recv(65536)
        if not chunk:
            raise ConnectionError("%s: socket closed" % gc.name)
        gc.buf += chunk
    line, gc.buf = gc.buf.split(b"\n", 1)
    return line


def pump_hold(gc):
    """the machine's game thread runs no frame until its next command"""
    gc.sock.sendall((json.dumps({"cmd": "pump_hold", "timeoutMs": 20000}) + "\n").encode())
    return json.loads(read_line(gc))


def pump_go(gc):
    """the next command ends the hold: its reply follows the hold's own"""
    gc.sock.sendall((json.dumps({"cmd": "get_state"}) + "\n").encode())
    return json.loads(read_line(gc)), json.loads(read_line(gc))


def held_world(host, client, start):
    """start() makes the host's world load on the client; the host stands still from the load on, so the client stays on its
    waiting window until pump_go(host)"""
    q(client, {"cmd": "slow_top", "type": "LoadGameState", "ms": 60, "timeoutMs": 60000})
    try:
        start()

        def loading():
            popups(host, client)
            return "LoadGameState" in stack(client)
        wait("the host's world loads on the client", loading, 60.0, 0.01)
        pump_hold(host)
    finally:
        q(client, {"cmd": "slow_top", "off": True})
    wait("the client's waiting window", lambda: waits(client), 15.0, 0.02)


def chat_keeps_escape(client, what, under):
    """the chat opens over the window, Escape closes the chat alone"""
    chat = q(client, {"cmd": "get_coop"}).get("keyChat")

    def active(on):
        return seen(lambda: q(client, {"cmd": "get_coop"}).get("chatActive") is on)
    key(client, chat)
    opened = active(True)
    key(client, ESC)
    closed = active(False)
    time.sleep(0.3)
    cell("reload_chat the chat over %s keeps its Escape" % what, opened and closed and under(client),
         {"key": chat, "opened": opened, "closed": closed, "now": view(client)})


def resume(host):
    return session.press_back_when_shown(host, "host RESUME", codes=(WAIT_PLAYERS,))


def playing(name, host, client, screen):
    """both machines on `screen`, no co-op window left on the client"""
    ok = seen(lambda: top(host) == screen and top(client) == screen and count(client, -1) == 0, 10.0)
    cell(name + " the client is on %s, no co-op window left" % screen, ok, {"client": view(client), "host": stack(host)})
    if not ok:
        raise Stop("not back in the game")


def same_world(name, host, client):
    try:
        scf.assert_same_world(host, client, name, timeout=20)
        cell(name + " equal worlds", True, {})
    except AssertionError as e:
        cell(name + " equal worlds", False, {"error": short(e, 800)})


def lost(name, client):
    """the host is gone: the notice over the question, its OK, the main menu"""
    ok = seen(lambda: dlg(client).get("code") == LOST, 60.0)
    v = view(client)
    cell(name + " the client is told that the connection is lost", ok and v["stack"][-1:] == [CS], v)
    if ok:
        q(client, {"cmd": "coop_dialog_back"})
    out(client, name)


def run_rows(host, client, rows):
    for name, row in rows:
        t0 = time.time()
        try:
            row()
        except Exception as e:  # noqa: BLE001 - Stop, or a probe that raised: the row ends here
            fails.append(name)
            print("FAIL %s stopped: %s | client %s | host %s" % (name, short(e, 400), view(client), stack(host)), flush=True)
        print("row %s %.1f s" % (name, time.time() - t0), flush=True)


# ---- the battle ------------------------------------------------------------------------------------------------------

def boot_battle():
    js = shared_fixture.bring_up("leave_wait_battle", (1, 2, KEY_BATTLE))
    host, client = js.host, js.client
    ref = {}
    try:
        _h, _c, squad = session.bring_up_shared_mixed_battle(js, {0: 0, 1: 1})
        session.wait_host_idle(host, client)

        def normal_leave():
            pause_menu_leave(client)
            ref.update(host_waits(host))
            cell("normal_leave the host waits for the player over its battle", ref["stack"][-2:] == [BS, CS]
                 and ref["battle"]["peerAbsent"] is True, ref)

        def battle_arrives():
            session.keep_waiting(host)
            held_world(host, client, lambda: join(host, client, KEY_BATTLE))
            try:
                ask(client, "battle_arrives")
            finally:
                pump_go(host)
            ok = seen(lambda: (popups(host, client), stack(client)[-2:] == [BS, CS] and waits(client))[1], 60.0)
            cell("battle_arrives the battle replaces the question", ok, view(client))

        def over_battle():
            """the waiting window over the battle, whatever the row before left; a battle on its way arrives first"""
            if not seen(lambda: stack(client)[-2:] == [BS, CS] and waits(client), 20.0 if CS in stack(client) else 0.5):
                to_menu(client)
                rejoin(host, client, KEY_BATTLE, BS)

        def ask_row():
            over_battle()
            wait("the waiting window", lambda: waits(client), 10.0)
            key(client, ESC, "keydown")
            ok = seen(lambda: asked(client), QUESTION_S)
            cell("ask Escape opens the question", ok and dlg(client).get("title") == QUESTION, view(client))
            if not ok:
                key(client, ESC, "keyup")
                raise Stop("no question on Escape")
            shot = os.environ.get("OXC_TEST_SHOTS")
            if shot:
                q(client, {"cmd": "screenshot", "path": os.path.join(shot, "leave_question.png")})
            t0, polls = time.time(), []
            while time.time() - t0 < HELD_S:
                polls.append(asked(client))
                time.sleep(0.1)
            key(client, ESC, "keyup")
            time.sleep(0.2)
            cell("ask a held Escape keeps one question", all(polls) and asked(client), {"polls": len(polls), "now": view(client)})
            key(client, ESC)
            cell("ask Escape goes back to waiting", seen(lambda: waits(client)), view(client))
            ask(client, "ask again")
            session.click_widget_ready(client, "NO")
            cell("ask a click on No goes back to waiting", seen(lambda: waits(client)), view(client))
            key(client, ESC)
            key(client, ESC)
            time.sleep(0.5)
            v = view(client)
            cell("ask two quick presses leave no second question", v["questions"] in (0, 1) and v["waits"] == 1
                 and v["stack"].count(CS) == 1 + v["questions"], v)
            if v["questions"]:
                seen(lambda: asked(client), QUESTION_S)   # a question that still opens takes no key
                key(client, ESC)
            cell("ask the client is still connected", seen(lambda: waits(client)) and auth(host).get("peerAbsent") is False
                 and session.everybody_is_back(host), {"onConnect": connected(host, client), "host": host_view(host)})

        def host_resumes():
            over_battle()
            ask(client, "host_resumes")
            resume(host)
            playing("host_resumes", host, client, BS)
            ok, ev = hash_ok(host, client, "after RESUME")
            cell("host_resumes the battle is equal on both machines", ok, ev)
            start, wev = pos(host, squad[1]), {}
            walk = walk_far(host, client, squad[1], wev)
            wev.update(start=start, host=pos(host, squad[1]), client=pos(client, squad[1]))
            ok, wev["hash"] = hash_ok(host, client, "after the walk")
            cell("host_resumes the client's soldier walks", bool(walk.get("steps")) and wev["host"] == wev["client"] != start
                 and ok, wev)
            key(client, ESC)
            opened = seen(lambda: top(client) == "PauseState")
            seen(lambda: usable(client))
            key(client, ESC)
            cell("host_resumes Escape opens and closes the pause menu", opened and seen(lambda: top(client) == BS), view(client))

        def leave():
            to_menu(client)
            rejoin(host, client, KEY_BATTLE, BS)
            ask(client, "leave")
            session.click_widget_ready(client, "YES")
            out(client, "leave")
            now = host_waits(host)
            cell("leave the host sees what it sees after a normal leave", now == ref, {"now": now, "normal": ref})

        def host_gone():
            to_menu(client)
            rejoin(host, client, KEY_BATTLE, BS)
            ask(client, "host_gone")
            host.kill()
            lost("host_gone", client)

        run_rows(host, client, (("normal_leave", normal_leave), ("battle_arrives", battle_arrives), ("ask", ask_row),
                                ("host_resumes", host_resumes), ("leave", leave), ("host_gone", host_gone)))
    finally:
        shutdown_clients(host, client)


# ---- the geoscape ----------------------------------------------------------------------------------------------------

def boot_world():
    js = scf.bring_up("leave_wait_world", (3, 4, KEY_WORLD))
    host, client = js.host, js.client
    ref = {}
    try:
        geo.slow_clock(host, client)
        geo.drain_popups(host)
        geo.drain_popups(client)

        def in_game():
            """a running session on both machines, whatever the row before left"""
            if top(host) == GEO and top(client) == GEO:
                return
            to_menu(client)
            rejoin(host, client, KEY_WORLD, GEO)
            resume(host)
            wait("both on the geoscape", lambda: top(host) == GEO and top(client) == GEO, 30.0)
            geo.slow_clock(host, client)

        def reload_chat():
            held_world(host, client, lambda: client.ok({"cmd": "client_reload_progress"}))
            try:
                chat_keeps_escape(client, "the wait", waits)
                ask(client, "reload_chat")
                chat_keeps_escape(client, "the question", asked)
            finally:
                pump_go(host)
            playing("reload_chat", host, client, GEO)

        def world_normal():
            pause_menu_leave(client)
            ref.update(host_waits(host))
            cell("world_normal the host waits for the player", ref["stack"][-2:] == [GEO, CS], ref)

        def world_leave():
            rejoin(host, client, KEY_WORLD, GEO)
            ask(client, "world_leave")
            key(client, ENTER)
            out(client, "world_leave")
            now = host_waits(host)
            cell("world_leave the host sees what it sees after a normal leave", now == ref, {"now": now, "normal": ref})

        def world_resumes():
            to_menu(client)
            rejoin(host, client, KEY_WORLD, GEO)
            ask(client, "world_resumes")
            resume(host)
            playing("world_resumes", host, client, GEO)
            same_world("world_resumes", host, client)

        def reload_released():
            in_game()
            held_world(host, client, lambda: client.ok({"cmd": "client_reload_progress"}))
            try:
                ask(client, "reload_released")
            finally:
                pump_go(host)
            playing("reload_released", host, client, GEO)
            same_world("reload_released", host, client)

        def reload_leave():
            in_game()
            held_world(host, client, lambda: client.ok({"cmd": "client_reload_progress"}))
            try:
                ask(client, "reload_leave")
                session.click_widget_ready(client, "YES")
                out(client, "reload_leave")
            finally:
                pump_go(host)
            now = host_waits(host)
            cell("reload_leave the host waits for the player", now["stack"] == ref.get("stack"), now)
            in_game()
            same_world("reload_leave after the rejoin", host, client)

        def host_leaves():
            to_menu(client)
            rejoin(host, client, KEY_WORLD, GEO)
            ask(client, "host_leaves")
            q(host, {"cmd": "disconnect_to_menu"})
            lost("host_leaves", client)

        run_rows(host, client, (("reload_chat", reload_chat), ("world_normal", world_normal), ("world_leave", world_leave),
                                ("world_resumes", world_resumes),
                                ("reload_released", reload_released), ("reload_leave", reload_leave),
                                ("host_leaves", host_leaves)))
    finally:
        shutdown_clients(host, client)


# ---- PvP -------------------------------------------------------------------------------------------------------------

def boot_pvp():
    host = GameClient("host", 5, make_user_dir("leave_wait_pvp_host"))
    client = GameClient("client", 6, make_user_dir("leave_wait_pvp_client"))
    try:
        for gc in (host, client):
            gc.spawn()
        for gc in (host, client):
            gc.connect()
        pvp_fixture.start_pvp_campaign(host, client, str(KEY_PVP), "client")

        def pvp_resumes():
            to_menu(client)
            rejoin(host, client, KEY_PVP, GEO)
            ask(client, "pvp_resumes")
            key(client, ESC)
            cell("pvp_resumes Escape goes back to waiting", seen(lambda: waits(client)), view(client))
            ask(client, "pvp_resumes again")
            resume(host)
            playing("pvp_resumes", host, client, GEO)

        def pvp_leave():
            to_menu(client)
            rejoin(host, client, KEY_PVP, GEO)
            ask(client, "pvp_leave")
            session.click_widget_ready(client, "YES")
            out(client, "pvp_leave")
            now = host_waits(host)
            cell("pvp_leave the host waits for the player", now["stack"][-2:] == [GEO, CS], now)

        run_rows(host, client, (("pvp_resumes", pvp_resumes), ("pvp_leave", pvp_leave)))
    finally:
        shutdown_clients(host, client)


# ---- a repair that fails ---------------------------------------------------------------------------------------------

def boot_repair():
    x = failed_repair.boot(str(KEY_REPAIR), "leave_wait_repair")
    host, client = x.host, x.client
    try:
        if x.err:
            raise Stop(x.err)

        def repair_fails():
            q(client, {"cmd": "hold_battle_ready", "on": True})
            session.keep_waiting(host)      # the host hears of the other copy only after the hold
            failed_repair.provoke(x, "resync_ready_mismatch")
            # the client's report window waits under the waiting window
            wait("the client waits over the repaired battle", lambda: BS in stack(client) and waits(client), 40.0)
            ask(client, "repair_fails")
            q(client, {"cmd": "hold_battle_ready", "on": False})

            def told():
                d, v = q(client, {"cmd": "coop_dialog_info"}), view(client)
                return (v["stack"][-1:] == [CS] and v["code"] == HOLD and v["title"] == failed_repair.HOLD_FAILED
                        and v["questions"] == 0 and d.get("backText") == failed_repair.DISCONNECT and d.get("backVisible") is True)
            cell("repair_fails the question closes, the window says so and offers Disconnect", seen(told, 15.0), view(client))
            seen(lambda: usable(client))
            key(client, ESC)
            time.sleep(0.5)
            cell("repair_fails Escape leaves that window as it is", told(), view(client))
            session.click_widget_ready(client, "DISCONNECT")
            out(client, "repair_fails")

        run_rows(host, client, (("repair_fails", repair_fails),))
    finally:
        shutdown_clients(host, client)


def main():
    t0, crash0 = time.time(), session._crash_log_snapshot()
    only = sys.argv[1:]
    for name, boot in (("battle", boot_battle), ("world", boot_world), ("pvp", boot_pvp),
                       ("repair", boot_repair)):
        if only and name not in only:
            continue
        tb = time.time()
        try:
            boot()
        except Exception as e:  # noqa: BLE001 - a boot that failed is a failure, the next boot still runs
            fails.append(name + " boot")
            print("FAIL %s boot: %s" % (name, short(e, 800)), flush=True)
        print("boot %s %.1f s" % (name, time.time() - tb), flush=True)
    new = sorted(session._crash_log_snapshot() - crash0)
    cell("no crash", not new, new)
    print("test_leave_waiting_window: %s in %.1f s %s" % ("PASS" if not fails else "FAIL", time.time() - t0, fails or ""), flush=True)
    return 0 if not fails else 2


if __name__ == "__main__":
    sys.exit(main())
