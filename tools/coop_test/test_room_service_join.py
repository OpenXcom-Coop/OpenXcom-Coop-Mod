"""test_room_service_join.py: hosting, listing and joining public rooms through the room service.

The service is room_service_stub.py on 127.0.0.1. Two games, all rows in one boot, plus one short boot for the last row.

  listed            the joiner's browser shows the room with the host's name, server name, region, kind and password mark,
                    and a joiner on another build does not see it
  password          a wrong password is refused with a message, then the right one joins; no call holds a password
  other_build       a joiner on another build is refused with the incompatible-mods screen
  other_mods        a joiner with other mods is refused the same way; after neither refusal did a game send an address
  joiner_leaves     a joiner gives up after the host answered it: the room is listed again and the next one gets in
  joiner_vanishes   a joiner's game disappears instead: the host frees its place, and the next one gets in
  host_closes       a host that closes its room is not told of a lost connection, the room is gone at once, and the same
                    host opens the next one on the same port
  service_address   a game under test does not contact a service on another machine

ONE run; exit 0 only all PASS, else 2."""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import TEST_ROOT, HARNESS_SLOT, GameClient, make_user_dir
from repro_atom_kneel import skirmish_client_at_browser
from room_service_stub import RoomServiceStub
from test_join_checks_udp import public_room, listed, rows
import join_checks as jc
import session

TAG = "rooms"
MODS_ROW = {"xcom1 (UFO Defense)": jc.ENABLED}
KEY = "49341"         # one lobby key (in-process only)
VANISHED_S = 40.0     # the host gives a joiner 30 s
FAR_URL = "https://rooms.example.invalid"


def log_lines(gc, needle):
    with open(os.path.join(gc.user_dir, "openxcom.log"), encoding="utf-8", errors="replace") as f:
        return [line.rstrip() for line in f if needle in line]


def verdict(name, fails, record):
    jc.evidence(name, record)
    print("%s %s%s" % ("PASS" if not fails else "FAIL", name, "" if not fails else ": " + "; ".join(fails)), flush=True)
    return ["%s: %s" % (name, f) for f in fails]


def hosted(host, client, stub, password=""):
    """Both games on a fresh main menu, a new public room by the host, the joiner in the server browser."""
    jc.to_menu(host, client)
    room = public_room(host, stub, password)
    skirmish_client_at_browser(client)
    return room


def join_row(client, room, wait_s=20.0):
    """Clicks the room's row once it is listed. Returns the row."""
    row = listed(client, room, wait_s)
    if not row:
        raise AssertionError("room %s is not listed: %s" % (room, rows(client)))
    client.ok({"cmd": "server_list_join", "room": room, "player": "ClientPlayer"})
    return row


def row_listed(host, client, stub):
    room = hosted(host, client, stub, "secret-1")
    sent = [e["fields"] for e in stub.events("rooms/create")][-1]
    row = listed(client, room, 20.0)
    want = {"id": room, "name": sent["name"], "player": sent["hostName"], "region": sent["region"], "isCampaign": False,
            "passwordRequired": "YES", "isUDP": True}
    got = {k: (row or {}).get(k) for k in want}
    fails = [] if got == want else ["the row is %s (want %s)" % (got, want)]
    if (sent["name"], sent["listed"]) != ("TestSrv", True) or not sent["hostName"].startswith("HostPlayer"):
        fails.append("the room was created as %s" % sent)
    jc.identity(client, version=jc.OTHER_BUILD)
    client.ok({"cmd": "server_list_refresh"})
    client.wait_for("the list without the room", lambda: not any(r["id"] == room for r in rows(client)) or None, timeout=10)
    return verdict("listed", fails, {"row": row, "create": {k: v for k, v in sent.items() if k != "modHash"}})


def row_password(host, client, stub):
    right, wrong = "right-pw-7391", "wrong-pw-2864"
    room = hosted(host, client, stub, right)
    fails, seen = [], []

    def answer(password):
        join_row(client, room)
        n = len(stub.events("joins/create"))
        client.wait_for("the password prompt", lambda: jc.stack(client)[-1:] == ["PasswordCheckMenu"] or None, timeout=20)
        client.ok({"cmd": "password_join", "password": password})
        client.wait_for("the join call", lambda: len([e for e in stub.events("joins/create") if e["status"]]) > n or None,
                        timeout=20)
        seen.append([(e["status"], sorted(e["answer"])) for e in stub.events("joins/create")][n:])
    answer(wrong)
    if any(status == 200 for status, _ in seen[0]):
        fails.append("the wrong password was accepted")
    message = client.wait_for("the refusal's message", lambda: (lambda d: d.get("code") == 441 and d or None)(
        client.cmd({"cmd": "coop_dialog_info"})), timeout=20).get("title")
    client.ok({"cmd": "coop_dialog_back"})
    client.wait_for("the browser again", lambda: jc.stack(client)[-1:] == ["ServerList"] or None, timeout=10)
    answer(right)
    outcome, states, last = jc.watch(client, timeout=45)
    if outcome != "joined":
        fails.append("the right password did not join: %s, stack %s" % (outcome, last))
    leaks = [e["ev"] for e in stub.events() if any(pw in str((e["fields"], e["answer"])) for pw in (right, wrong))]
    if leaks:
        fails.append("a password is in %s" % leaks)
    return verdict("password", fails, {"joinCalls": seen, "message": message, "outcome": outcome, "last": last})


def refusal_row(name, host, client, stub, screen, **client_id):
    """The join goes by room id: the browser itself refuses a row with other mods, and does not list another build."""
    room = hosted(host, client, stub)
    jc.identity(client, **client_id)
    n = len(stub.events())
    client.ok({"cmd": "join_rendezvous", "room": room, "player": "ClientPlayer"})
    outcome, seen, last = jc.watch(client, timeout=45)
    after = stub.events()[n:]
    fails = jc.judge(name + "_screen", "refused", outcome, seen, last, client, screen=screen)
    joins = [(e["status"], e["answer"]) for e in after if e["ev"] == "joins/create"]
    if any(status == 200 for status, _ in joins):
        fails.append("the join was accepted")
    sent = [e["ev"] for e in after if e["ev"] in ("joins/offer", "rooms/answer") or "candidate" in str(e)]
    if sent:
        fails.append("an address went out in %s" % sent)
    return verdict(name, fails, {"room": room, "joinCalls": joins, "calls": [e["ev"] for e in after]})


def next_gets_in(name, host, client, stub, leave, wait_s):
    room = hosted(host, client, stub)
    t0, drops = time.time(), len(stub.events("rooms/drop"))
    fails = [] if stub.vanish(room, leave=leave) else ["the first joiner was refused"]
    client.wait_for("the place free again", lambda: stub.open_rooms()[room]["joins"] == 0 or None, timeout=wait_s)
    again = round(time.time() - t0, 1)
    join_row(client, room)
    outcome, _, last = jc.watch(client, timeout=45)
    if outcome != "joined":
        fails.append("the next joiner did not get in: %s, stack %s" % (outcome, last))
    host.wait_for("the host's join popup", lambda: session.has_state(host, "Profile") or None, timeout=20)
    return verdict(name, fails, {"room": room, "freeAgainAfterS": again, "outcome": outcome,
                                 "drops": len(stub.events("rooms/drop")) - drops})


def row_host_closes(host, client, stub):
    jc.to_menu(host, client)
    fails, record = [], {}

    def open_room(player, port=None):
        """Returns the room and the host's port: any free one, or the given one (sent past the harness, which would
        ask for a free one again)."""
        host.ok({"cmd": "open_new_battle"})
        host.wait_for("host new battle", lambda: session.has_state(host, "NewBattleState"))
        host.ok({"cmd": "newbattle_coop"})
        host.wait_for("host browser", lambda: session.has_state(host, "ServerList"))
        host.ok({"cmd": "server_list_host"})
        host.wait_for("host window", lambda: session.has_state(host, "HostMenu"))
        ask = {"cmd": "host_menu_host", "visibility": 2, "server": "TestSrv", "player": player, "password": ""}
        got = host._send(dict(ask, port=port)) if port else host.ok(dict(ask, port=KEY))
        host.wait_for("host lobby", lambda: session.has_state(host, "LobbyMenu"), timeout=60)
        return stub.wait_room(player, timeout=30), got.get("port")
    first, port = open_room("Closer1")
    t0 = time.time()
    jc.to_menu(host)
    host.wait_for("the room gone", lambda: first not in stub.open_rooms() or None, timeout=5)
    record["goneAfterS"] = round(time.time() - t0, 2)
    end = time.time() + 1.0
    while time.time() < end:
        stack, dialog = jc.stack(host), host.cmd({"cmd": "get_coop"}).get("coopDialog")
        if stack != ["MainMenuState"] or dialog != -1:
            fails.append("after the close the host has stack %s and dialog %s" % (stack, dialog))
            break
        time.sleep(0.02)
    second, second_port = open_room("Closer2", port)
    record.update(first=first, second=second, port=port)
    if not first or not second or second_port != port:
        fails.append("rooms %s and %s, the second on port %s (want %s)" % (first, second, second_port, port))
    return verdict("host_closes", fails, record)


def row_service_address(stub, hdir):
    os.environ["OXC_RENDEZVOUS_CONFIG"] = stub.write_config(os.path.join(hdir, "far.json"), url=FAR_URL,
                                                            stun="stun.example.invalid:3478")
    n, game = len(stub.events()), GameClient("far", None, make_user_dir(TAG + "_far"))
    try:
        game.spawn()
        game.connect()
        skirmish_client_at_browser(game)
        game.ok({"cmd": "server_list_refresh"})
        want = "[coop-rooms] not contacted: a game under test may only use a room service on this machine"
        lines = game.wait_for("the log line", lambda: log_lines(game, want) or None, timeout=10)
        time.sleep(1.0)
        other = [line for line in log_lines(game, "[coop-rooms]") if want not in line]
        fails = ["the game logged %s" % other] if other else []
        fails += ["the game called %s" % stub.events()[n:]] if stub.events()[n:] else []
    finally:
        game.shutdown()
    return verdict("service_address", fails, {"lines": len(lines), "other": other})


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

    def row(fn, *args, **kw):
        started = time.time()
        try:
            fails.extend(fn(*args, **kw))
        except Exception as e:  # a row that cannot run fails, and the others still run
            fails.extend(verdict(kw.get("name") or fn.__name__, ["%s: %s" % (type(e).__name__, str(e)[:600])],
                                 {"calls": [(c["ev"], c["status"]) for c in stub.events()][-20:], "rooms": stub.open_rooms(),
                                  "host": jc.stack(host), "client": jc.stack(client)}))
        print("  %.1f s" % (time.time() - started), flush=True)
    try:
        for gc in (host, client):
            gc.spawn()
            gc.connect()
        build = jc.identity(host)["version"]
        row(row_listed, host, client, stub)
        row(row_password, host, client, stub)
        row(refusal_row, name="other_build", host=host, client=client, stub=stub,
            screen=(MODS_ROW, "Host build %s, your build %s." % (build, jc.OTHER_BUILD)), version=jc.OTHER_BUILD)
        row(refusal_row, name="other_mods", host=host, client=client, stub=stub, screen=({"xcom1 (UFO Defense)": "Different version (host 8.7.0)."}, ""),
            mods=[["xcom1", "0.1"]])
        row(next_gets_in, name="joiner_leaves", host=host, client=client, stub=stub, leave=True, wait_s=10.0)
        row(next_gets_in, name="joiner_vanishes", host=host, client=client, stub=stub, leave=False, wait_s=VANISHED_S)
        row(row_host_closes, host, client, stub)
    except Exception as e:  # a staging step that could not run is a failure of the whole run
        fails.append("setup: %s" % e)
        print("FAIL setup: %s" % e, flush=True)
    finally:
        fails += jc.shutdown(host, (client,), rendezvous_host=True)
    try:
        row(row_service_address, stub, hdir)
    finally:
        stub.stop()
        os.environ.pop("OXC_RENDEZVOUS_CONFIG", None)
    print("wall %.1f s" % (time.time() - t0), flush=True)
    print("RESULT %s (%d failure(s))" % ("PASS" if not fails else "FAIL", len(fails)), flush=True)
    return 0 if not fails else 2


if __name__ == "__main__":
    sys.exit(main())
