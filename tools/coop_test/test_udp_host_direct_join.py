"""test_udp_host_direct_join.py: a UDP host's lobby names the port typed in the host window, and Direct Connect over
UDP joins a PUBLIC room as it joins a PRIVATE one.

The online server list is served by rendezvous_stub.py. For each visibility the host opens a skirmish lobby from the
host window (HOST > PRIVATE (UDP) or HOST > PUBLIC (UDP)) on a port of its own and with no password. The joiner opens
the server browser, presses Direct Connect, types 127.0.0.1 and that port, picks NETWORK: UDP and presses JOIN.

  <visibility>_port  the host lobby's details line ends with "on port <the port typed in the host window>"
  <visibility>_join  the joiner reaches the lobby, and the stub refuses no request on the way. A search as earlier
                     versions send it gets the host's room and mod list
  silent_partner     a PUBLIC room that a partner joins on the server (the stub pairs the two) but whose game never
                     reaches the host: within RELIST_WAIT_S the host opens a new room, and the joiner's Direct Connect
                     then reaches the lobby. Before the fix the host waited on the used room forever, and every later
                     join was refused with "room locked".
  long_mod_list      both games report the same long list of mods: the PRIVATE room is in the joiner's server browser, and
                     Direct Connect reaches the lobby
  long_list_differs  the lists are as long as a room service takes and differ in the version of one mod: the joiner gets
                     the incompatible-mods screen, which names that mod
                     In both, a search by a game of a version that takes short answers only gets none, as before.

Direct Connect over UDP finds the host's room by asking the host's address on the LAN discovery port (39002), which
only one game on the machine can hold: never run this test beside another test that hosts a UDP room.

Two games. ONE run; exit 0 only all PASS, else 2."""

import json
import os
import socket
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import EXE, TEST_ROOT, HARNESS_SLOT, GameClient, make_user_dir
from repro_atom_kneel import skirmish_client_at_browser
from rendezvous_stub import RendezvousStub
from test_join_checks_udp import listed
import join_checks as jc
import session

TAG = "udp_direct"
PORTS = iter(range(49631, 49640))   # one host port per hosted lobby, never the window's default
HOSTS = iter(range(1, 100))         # one host player name per room, so the stub tells the rooms apart
JOIN_WAIT_S = 30.0
RELIST_WAIT_S = 30.0                # the host drops a partner that sent nothing for 15 s, and opens a new room 1 s later


def host_lobby(host, stub, visibility, port):
    """NEW BATTLE > COOP > HOST, then START HOST with `visibility` (1 private, 2 public) on `port`, no password.
    The harness types a free port of the OS's choosing in place of `port` (harness.py, ephemeral coop ports).
    Returns (the stub's room id, the port typed in the host window, the host's player name) once the lobby is up."""
    player = "HostPlayer%d" % next(HOSTS)
    host.ok({"cmd": "open_new_battle"})
    host.wait_for("host new battle", lambda: session.has_state(host, "NewBattleState"))
    host.ok({"cmd": "newbattle_coop"})
    host.wait_for("host browser", lambda: session.has_state(host, "ServerList"))
    host.ok({"cmd": "server_list_host"})
    host.wait_for("host window", lambda: session.has_state(host, "HostMenu"))
    typed = host.ok({"cmd": "host_menu_host", "visibility": visibility, "server": "TestSrv", "port": port,
                     "player": player, "password": ""}).get("port")
    host.wait_for("host lobby", lambda: session.has_state(host, "LobbyMenu"), timeout=60)
    room = stub.wait_room(player, timeout=30)
    if not room:
        raise AssertionError("no stub room by %s within 30 s" % player)
    return room, typed, player


def port_row(name, host, typed):
    lobby = host.ok({"cmd": "lobby_state"})
    details = lobby.get("detailsText") or ""
    want = "on port %s" % typed
    f = [] if typed and details.endswith(want) else ["the host lobby reads %r, not one ending %r" % (details, want)]
    jc.evidence(name, {"typedPort": typed, "detailsText": details, "lobbyMode": lobby.get("lobbyMode")})
    print("%s %s%s" % ("PASS" if not f else "FAIL", name, "" if not f else ": " + "; ".join(f)), flush=True)
    return f


def direct_join(client, port):
    """Server browser > Direct Connect > 127.0.0.1 / the host's port / UDP > JOIN (the harness types the port the host
    window was given for `port`). Polls until the joiner reaches the lobby or a co-op dialog other than
    "Connecting..." (15) opens. Returns (outcome, states seen, last stack, dialog)."""
    skirmish_client_at_browser(client)
    client.ok({"cmd": "server_list_direct_connect"})
    client.wait_for("client direct connect", lambda: session.has_state(client, "DirectConnect"))
    client.ok({"cmd": "direct_connect_join", "ip": "127.0.0.1", "port": port, "network": "udp"})
    seen, last, end = set(), [], time.time() + JOIN_WAIT_S
    while time.time() < end:
        last = jc.stack(client)
        seen.update(last)
        if "LobbyMenu" in last or "Profile" in last:
            return "joined", seen, last, None
        dialog = client.cmd({"cmd": "coop_dialog_info"})
        if dialog.get("present") and dialog.get("code") != 15:
            return "dialog", seen, last, {k: dialog.get(k) for k in ("code", "title")}
        if last[-1:] in (["PasswordCheckMenu"], ["ModCheckMenu"]):
            return last[-1], seen, last, None
        time.sleep(0.05)
    return "timeout", seen, last, None


def join_row(name, client, stub, port, room, e0, extra=None, fails=()):
    outcome, seen, last, dialog = direct_join(client, port)
    errors = [e.get("message") for e in stub.events("ERROR")][e0:]
    joins = [e for e in stub.events("JOIN_ROOM") if e.get("room") == room]
    rec = {"port": port, "room": room, "outcome": outcome, "seen": sorted(seen), "last": last, "dialog": dialog,
           "stubErrors": errors, "stubJoins": joins, "rooms": stub.rooms()}
    rec.update(extra or {})
    jc.evidence(name, rec)
    f = list(fails)
    if outcome != "joined":
        f.append("Direct Connect did not reach the lobby: outcome %s, dialog %s, stack %s" % (outcome, dialog, last))
    if errors:
        f.append("the stub refused %s" % errors)
    print("%s %s%s" % ("PASS" if not f else "FAIL", name, "" if not f else ": " + "; ".join(f)), flush=True)
    return f


def visibility_rows(label, visibility, host, client, stub):
    jc.to_menu(host, client)
    port = str(next(PORTS))
    e0 = len(stub.events("ERROR"))
    room, typed, _ = host_lobby(host, stub, visibility, port)
    fails = port_row("%s_port" % label, host, typed)
    old = old_search() or {}
    row_fails = [] if old.get("room_id") == room and old.get("mod_hash", "").startswith("xcom1:") else [
        "an earlier version's search gets %s" % old]
    fails += join_row("%s_join" % label, client, stub, port, room, e0, extra={"oldSearch": old}, fails=row_fails)
    return fails


def mods_of(length):
    """A mod list of about `length` characters, as the games send it ("id:version;" for every mod)."""
    return [["xcom1", ""]] + [["Test_Mod_With_A_Long_Name_%03d" % i, "1.0"] for i in range(length // 34)]


def old_search():
    """The answer to a search as earlier versions send it, or None."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as asker:
        asker.settimeout(1.0)
        asker.sendto(json.dumps({"type": "OPENXCOM_LAN_DISCOVER", "version": 2, "game_version": "", "mod_hash": ""}).encode(),
                     ("127.0.0.1", 39002))
        try:
            return json.loads(asker.recv(1200))
        except OSError:
            return None


def long_mod_list_row(host, client, stub):
    jc.to_menu(host, client)
    mods = mods_of(1200)
    for gc in (host, client):
        jc.identity(gc, mods=mods)
    port = str(next(PORTS))
    room, _, _ = host_lobby(host, stub, 1, port)
    skirmish_client_at_browser(client)
    row = listed(client, room, 6.0)
    extra = {"modListLength": sum(len(m[0]) + len(m[1]) + 2 for m in mods), "inBrowser": bool(row), "oldSearch": old_search()}
    fails = [] if row else ["the room is not in the joiner's server browser"]
    if extra["oldSearch"]:
        fails.append("an earlier version gets an answer that it does not take: %s" % extra["oldSearch"])
    jc.to_menu(client)
    jc.identity(client, mods=mods)
    return join_row("long_mod_list", client, stub, port, room, len(stub.events("ERROR")), extra=extra, fails=fails)


def long_list_differs_row(host, client, stub):
    jc.to_menu(host, client)
    mods = mods_of(8000)
    jc.identity(host, mods=mods)
    other = [list(m) for m in mods]
    other[-1][1] = "2.0"
    jc.identity(client, mods=other)
    port = str(next(PORTS))
    host_lobby(host, stub, 1, port)
    outcome, seen, last, dialog = direct_join(client, port)
    info = client.cmd({"cmd": "mod_check_info"})
    shown = {r.get("name"): r.get("status") for r in info.get("rows") or []}
    different = {k: v for k, v in shown.items() if v != jc.ENABLED}
    rec = {"modListLength": sum(len(m[0]) + len(m[1]) + 2 for m in mods), "outcome": outcome, "last": last, "dialog": dialog,
           "modsShown": len(shown), "different": different, "buildLine": info.get("buildLine")}
    jc.evidence("long_list_differs", rec)
    f = []
    if outcome != "ModCheckMenu":
        f.append("no incompatible-mods screen: outcome %s, dialog %s, stack %s" % (outcome, dialog, last))
    elif len(shown) != len(mods) or different != {mods[-1][0]: "Different version (host 1.0)."}:
        f.append("the screen shows %d of %d mods, and as different %s" % (len(shown), len(mods), different))
    print("%s long_list_differs%s" % ("PASS" if not f else "FAIL", "" if not f else ": " + "; ".join(f)), flush=True)
    return f


def silent_partner_row(host, client, stub):
    jc.to_menu(host, client)
    port = str(next(PORTS))
    room, _, player = host_lobby(host, stub, 2, port)
    ready = stub.join_silently(room)
    t0 = time.time()
    new_room = stub.wait_room(player, after=room, timeout=RELIST_WAIT_S)
    extra = {"usedRoom": room, "silentJoin": ready and ready.get("kind"), "newRoom": new_room,
             "newRoomAfterS": round(time.time() - t0, 1) if new_room else None}
    f = [] if new_room else ["the host opened no new room within %d s of a partner that never arrived" % RELIST_WAIT_S]
    if not ready or ready.get("kind") != "PEER_READY":
        f.append("the stub did not pair the silent partner with the host: %s" % ready)
    e0 = len(stub.events("ERROR"))
    return join_row("silent_partner", client, stub, port, new_room or room, e0, extra=extra, fails=f)


def main():
    t0 = time.time()
    hdir = os.path.join(TEST_ROOT, "s%d_%s_stub" % (HARNESS_SLOT, TAG))
    os.makedirs(hdir, exist_ok=True)
    log = os.path.join(hdir, "stub_events.jsonl")
    if os.path.exists(log):
        os.remove(log)
    stub = RendezvousStub(dll_dir=os.path.dirname(EXE), log_path=log).start()
    os.environ["OXC_RENDEZVOUS_CONFIG"] = stub.write_config(os.path.join(hdir, "stub.json"))  # before any spawn
    host = GameClient("host", None, make_user_dir("%s_host" % TAG))
    client = GameClient("client", None, make_user_dir("%s_client" % TAG))
    fails = []
    try:
        for gc in (host, client):
            gc.spawn()
            gc.connect()
        fails += visibility_rows("private", 1, host, client, stub)
        fails += visibility_rows("public", 2, host, client, stub)
        fails += silent_partner_row(host, client, stub)
        fails += long_mod_list_row(host, client, stub)
        fails += long_list_differs_row(host, client, stub)
    except Exception as e:  # a staging step that could not run is a failure of the whole run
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
