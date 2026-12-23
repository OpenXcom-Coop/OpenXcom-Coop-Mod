"""test_room_service_trouble.py: what the players see when the way to the room service or to each other is bad.

The service and its relay are room_service_stub.py on 127.0.0.1. Two games, all rows in one boot.

  relay_full          no direct path, and the relay is used up for the day: the joiner is told so, the host's room stays
                      listed, and the next one with a direct path gets in
  slow_connection     every call takes 0.3 s longer and some get lost, packets take 0.15 s and every fifth gets lost: the
                      join still works, by either path
  busy_host           no direct path, and the host's game stands still for a moment just when its connection is made, while
                      the joiner's greeting arrives: the joiner gets in
  garbled_answers     the list of rooms and the relay's refusal are garbled: the joiner gets a message, no game ends, and
                      with good answers the join works
  service_down        the service does not answer: the browser says that it is offline, hosting a public room fails with
                      the message about the matchmaking server, and PRIVATE (TCP) works

ONE run; exit 0 only all PASS, else 2."""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import TEST_ROOT, HARNESS_SLOT, GameClient, make_user_dir
from repro_atom_kneel import skirmish_client_at_browser, skirmish_host
from room_service_stub import RoomServiceStub
from test_room_service_battle import joined_ms
from test_room_service_join import hosted, join_row, verdict
from test_tcp_host_safety import ended, ensure
from test_join_checks_udp import rows
import join_checks as jc
import session

TAG = "rooms_trouble"
KEY, TCP_KEY = "49381", "49382"    # lobby keys (in-process only)
JOIN_LIMIT_S = 30.0
FULL = "No direct connection was possible, and the relay has reached today's free limit."
NO_PATH = "The host could not be reached (no direct connection to the host)."
OFFLINE = "Selected rendezvous server is offline."
UNREACHABLE = "The matchmaking server could not be reached"
LOST = {("joins/create", 0): "answer", ("joins/offer", 0): "request", ("rooms/answer", 0): "answer"}


def told(gc, text, timeout=30):
    """Waits for a dialog with `text`. Returns (its text, or None; the last text seen)."""
    end, last = time.time() + timeout, None
    while time.time() < end:
        last = gc.cmd({"cmd": "coop_dialog_info"}).get("title") or last
        if last and text in last:
            return last, last
        time.sleep(0.05)
    return None, last


def row_relay_full(host, client, stub):
    stub.direct, stub.relay_full = "blocked", True
    room = hosted(host, client, stub)
    join_row(client, room)
    t0 = time.time()
    text, last = told(client, FULL, JOIN_LIMIT_S + 10)
    after = round(time.time() - t0, 1)
    fails = [] if text else ["the joiner is told %r" % last]
    client.ok({"cmd": "coop_dialog_back"})
    client.wait_for("the new battle screen", lambda: jc.stack(client)[-1:] == ["NewBattleState"] or None, timeout=10)
    client.ok({"cmd": "newbattle_coop"})
    client.wait_for("the browser again", lambda: jc.stack(client)[-1:] == ["ServerList"] or None, timeout=10)
    stub.direct = None
    join_row(client, room)  # fails when the room is not listed any more
    outcome, _, stack = jc.watch(client, timeout=45)
    if outcome != "joined" or stub.relay_messages():
        fails.append("the next join: %s, stack %s, %d relay messages" % (outcome, stack, len(stub.relay_messages())))
    return verdict("relay_full", fails, {"text": text, "afterS": after, "next": outcome, "path": joined_ms(client)})


def row_slow_connection(host, client, stub):
    stub.direct, stub.relay_full = {"loss": 0.2, "delay_s": 0.15}, False
    first = {name: len(stub.events(name)) for name in ("joins/create", "joins/offer", "rooms/answer")}
    room = hosted(host, client, stub)
    stub.delay_s = 0.3
    stub.lose = lambda name, n: LOST.get((name, n - first.get(name, 0)))
    try:
        join_row(client, room)
        t0 = time.time()
        outcome, _, stack = jc.watch(client, timeout=JOIN_LIMIT_S + 15)
        took = round(time.time() - t0, 1)
    finally:
        stub.delay_s, stub.lose = 0.0, lambda name, n: None
    path = joined_ms(client)
    fails = [] if outcome == "joined" and path and path[0] <= JOIN_LIMIT_S * 1000 else [
        "the join: %s after %.1f s, %s, stack %s" % (outcome, took, path, stack)]
    lost = [e["ev"] for e in stub.events() if e.get("lost")]
    packets = [sum(f.passed for f in stub.forwarders), sum(f.lost for f in stub.forwarders)]
    if len(lost) < len(LOST) or not packets[1]:
        fails.append("only %s and %d packets were lost" % (lost, packets[1]))
    return verdict("slow_connection", fails, {"outcome": outcome, "clickToLobbyS": took, "joined": path, "lostCalls": lost,
                                              "packetsPassedAndLost": packets})


def row_busy_host(host, client, stub):
    stub.direct, stub.relay_full = "blocked", False
    room = hosted(host, client, stub)
    host.ok({"cmd": "hold_udp_start", "ms": 500})
    join_row(client, room)
    outcome, _, stack = jc.watch(client, timeout=JOIN_LIMIT_S)
    states = {gc.name: {k: gc.cmd({"cmd": "get_coop"}).get(k) for k in ("onConnect", "coopSession", "coopStatic")} for gc in (host, client)}
    return verdict("busy_host", [] if outcome == "joined" else ["the join: %s, stack %s" % (outcome, stack)],
                   {"outcome": outcome, "path": joined_ms(client), "session": states, "hostStack": jc.stack(host)})


def row_garbled_answers(host, client, stub):
    stub.direct, stub.relay_full = "blocked", False
    room = hosted(host, client, stub)
    fails, record = [], {}
    # the list
    stub.garbled, asked = {"rooms/list"}, len(stub.events("rooms/list"))
    end = time.time() + 20
    while not ended(client, 0.5) and len(stub.events("rooms/list")) == asked and time.time() < end:
        client.ok({"cmd": "server_list_refresh"})
    record["listAnswers"] = len(stub.events("rooms/list")) - asked
    record["list"] = ended(client, 1.5) or "alive"
    if record["list"] != "alive" or not record["listAnswers"]:
        fails.append("the joiner's game after %d garbled lists: %s" % (record["listAnswers"], record["list"]))
        ensure(client)
        skirmish_client_at_browser(client)
    # the relay
    stub.garbled = {"relay"}
    join_row(client, room)
    try:
        record["text"], last = told(client, NO_PATH, JOIN_LIMIT_S + 10)
    except OSError:
        record["text"], last = None, "nothing"
    record["relay"] = [ended(gc, 0.5) or "alive" for gc in (host, client)]
    if record["relay"] != ["alive", "alive"] or not record["text"] or not [e for e in stub.relay_log if e["ev"] == "refused"]:
        fails.append("the relay's garbled refusal: the joiner reads %r, the games: %s" % (last, record["relay"]))
        return verdict("garbled_answers", fails, record)
    # with good answers
    stub.garbled, stub.direct = set(), None
    client.ok({"cmd": "coop_dialog_back"})
    client.wait_for("the new battle screen", lambda: jc.stack(client)[-1:] == ["NewBattleState"] or None, timeout=10)
    client.ok({"cmd": "newbattle_coop"})
    client.wait_for("the browser again", lambda: jc.stack(client)[-1:] == ["ServerList"] or None, timeout=10)
    join_row(client, room)
    record["next"], _, stack = jc.watch(client, timeout=45)
    if record["next"] != "joined":
        fails.append("the join with good answers: %s, stack %s" % (record["next"], stack))
    return verdict("garbled_answers", fails, record)


def row_service_down(host, client, stub):
    jc.to_menu(host, client)
    stub.stop()
    fails = []
    skirmish_client_at_browser(client)

    def notice():
        return client.ok({"cmd": "server_list_rows"}).get("notice") or ""
    try:
        client.wait_for("the offline notice", lambda: OFFLINE in notice() or None, timeout=30)
    except Exception:
        fails.append("the browser says %r and lists %s" % (notice(), rows(client)))
    shown = notice()
    host.ok({"cmd": "open_new_battle"})
    host.wait_for("host new battle", lambda: session.has_state(host, "NewBattleState"))
    host.ok({"cmd": "newbattle_coop"})
    host.wait_for("host browser", lambda: session.has_state(host, "ServerList"))
    host.ok({"cmd": "server_list_host"})
    host.wait_for("host window", lambda: session.has_state(host, "HostMenu"))
    host.ok({"cmd": "host_menu_host", "visibility": 2, "server": "TestSrv", "port": KEY, "player": "HostPlayer", "password": ""})
    t0 = time.time()
    text, last = told(host, UNREACHABLE)
    after = round(time.time() - t0, 1)
    if not text:
        fails.append("the host is told %r" % last)
    host.ok({"cmd": "coop_dialog_back"})
    jc.to_menu(host, client)
    skirmish_host(host, TCP_KEY)
    skirmish_client_at_browser(client)
    client.ok({"cmd": "join_tcp", "ip": "127.0.0.1", "port": TCP_KEY, "player": "ClientPlayer"})
    outcome, _, last = jc.watch(client, timeout=45)
    if outcome != "joined":
        fails.append("the join over PRIVATE (TCP): %s, stack %s" % (outcome, last))
    return verdict("service_down", fails, {"browser": shown, "host": text, "hostAfterS": after,
                                           "lobby": [jc.stack(gc)[-1:] for gc in (host, client)]})


def main():
    t0 = time.time()
    hdir = os.path.join(TEST_ROOT, "s%d_%s_stub" % (HARNESS_SLOT, TAG))
    os.makedirs(hdir, exist_ok=True)
    log = os.path.join(hdir, "stub_events.jsonl")
    if os.path.exists(log):
        os.remove(log)
    stub = RoomServiceStub(log_path=log).start()
    os.environ["OXC_RENDEZVOUS_CONFIG"] = stub.write_config(os.path.join(hdir, "stub.json"))  # before any spawn
    host = GameClient("host", None, make_user_dir(TAG + "_host"))
    client = GameClient("client", None, make_user_dir(TAG + "_client"))
    fails = []
    try:
        for gc in (host, client):
            gc.spawn()
            gc.connect()
        for fn in (row_relay_full, row_slow_connection, row_busy_host, row_garbled_answers, row_service_down):
            started = time.time()
            stub.garbled = set()
            ensure(host)
            ensure(client)
            try:
                fails.extend(fn(host, client, stub))
            except Exception as e:  # a row that cannot run fails, and the others still run
                fails.extend(verdict(fn.__name__[4:], ["%s: %s" % (type(e).__name__, str(e)[:600])], {
                    "calls": [(c["ev"], c["status"]) for c in stub.events()][-20:], "rooms": stub.open_rooms(),
                    "host": jc.stack(host), "client": jc.stack(client),
                    "dialogs": [gc.cmd({"cmd": "coop_dialog_info"}).get("title") for gc in (host, client)]}))
            print("  %.1f s" % (time.time() - started), flush=True)
    except Exception as e:
        fails.append("setup: %s" % e)
        print("FAIL setup: %s" % e, flush=True)
    finally:
        fails += jc.shutdown(host, (client,))
        stub.stop()
        os.environ.pop("OXC_RENDEZVOUS_CONFIG", None)
    print("wall %.1f s" % (time.time() - t0), flush=True)
    print("RESULT %s (%d failure(s))" % ("PASS" if not fails else "FAIL", len(fails)), flush=True)
    return 0 if not fails else 2


if __name__ == "__main__":
    sys.exit(main())
