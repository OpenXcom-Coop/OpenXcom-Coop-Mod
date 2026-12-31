"""test_silent_connection.py: a machine that stops answering, and a connection over which nothing happens.

Two pairs of games in a custom battle lobby over TCP. "Stopped" = the whole program stands still, as a computer that sleeps: its connection
stays open and nothing comes over it.
  idle             two games that wait in a lobby leave the processor alone (issue 491).
  burst            the client is stopped and the host sends 1800 messages in a few seconds. The host's game goes on meanwhile, none is thrown away,
                   and the client has the last one once it runs again.
  client_stopped   the host is told that the player is gone after 15 seconds (issue 484), and not much earlier.
  host_stopped     the client is told that the connection is lost, the same way.
ONE run; prints PASS / FAIL per row; exit 0 only if all pass, else 2.
"""

import ctypes
import os
import signal
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import session  # noqa: E402
from harness import GameClient, make_user_dir  # noqa: E402
from test_end_turn_tally import bring_up_lobby  # noqa: E402
from test_order_checks import check, poll, results  # noqa: E402

SILENCE_S = 15.0
MESSAGES = 1800
DLG_PLAYER_LEFT, DLG_CONNECTION_LOST = 20, 21
WINDOWS = os.name == "nt"


def stop(gc, on=True):
    """The whole program stands still, or goes on."""
    if WINDOWS:
        ntdll = ctypes.WinDLL("ntdll")
        (ntdll.NtSuspendProcess if on else ntdll.NtResumeProcess)(ctypes.c_void_p(int(gc.proc._handle)))
    else:
        os.kill(gc.proc.pid, signal.SIGSTOP if on else signal.SIGCONT)


def cpu_seconds(gc):
    """The processor time that a game has used."""
    if WINDOWS:
        times = [ctypes.c_ulonglong() for _ in range(4)]
        ctypes.WinDLL("kernel32").GetProcessTimes(ctypes.c_void_p(int(gc.proc._handle)), *[ctypes.byref(t) for t in times])
        return (times[2].value + times[3].value) / 1e7
    with open(f"/proc/{gc.proc.pid}/stat", encoding="ascii") as f:
        fields = f.read().rsplit(")", 1)[1].split()
    return (int(fields[11]) + int(fields[12])) / os.sysconf("SC_CLK_TCK")


def dialog(gc):
    return gc.cmd({"cmd": "get_coop"}).get("coopDialog")


def say(gc, text, padding=0):
    gc.ok({"cmd": "send_peer_message", "message": {
        "state": "chat_message", "msg_time": "12:00", "msg_player": "HostPlayer", "msg_text": text, "padding": "x" * padding}})


def last_line(gc):
    return ([m["text"] for m in gc.ok({"cmd": "synced_options_state"})["chat"]] or [""])[-1]


def main():
    pairs = [(GameClient(f"host{i}", 0, make_user_dir(f"silent_host{i}")),
              GameClient(f"client{i}", 0, make_user_dir(f"silent_client{i}"))) for i in (1, 2)]
    (host1, client1), (host2, client2) = pairs
    stopped = []
    try:
        for i, (host, client) in enumerate(pairs):
            bring_up_lobby(host, client, str(47392 + i))

        before, t0 = [cpu_seconds(gc) for gc in (host1, client1)], time.time()
        time.sleep(3)
        load = [round((cpu_seconds(gc) - was) / (time.time() - t0), 2) for gc, was in zip((host1, client1), before)]
        print("processor cores used in the lobby (host, client):", load)
        check("idle", max(load) < 0.6, load)

        stop(client1)
        stopped.append(client1)
        t0 = time.time()
        for _ in range(MESSAGES):
            say(host1, "one of many", 8000)  # together more than the system keeps for a connection
        sending = round(time.time() - t0, 1)
        say(host1, "the last one")
        slowest = 0.0
        for _ in range(50):
            t0 = time.time()
            host1.ok({"cmd": "ping"})
            slowest = max(slowest, time.time() - t0)
            time.sleep(0.02)
        stop(client1, False)
        stopped.remove(client1)
        arrived = poll(lambda: last_line(client1) == "the last one", 12, 0.3)
        lost = host1.ok({"cmd": "coop_stats"})["txDropCount"]
        print(f"burst: the last message {'arrived' if arrived else 'is missing'}, {MESSAGES} sent in {sending} s, {lost} thrown away, the host's slowest answer took {slowest:.2f} s")
        check("burst", arrived and lost == 0 and slowest < 1.0, [last_line(client1), lost, round(slowest, 2)])

        for gc in (client1, host2):
            stop(gc)
            stopped.append(gc)
        t0, seen = time.time(), {}
        watched = {"client_stopped": (host1, DLG_PLAYER_LEFT), "host_stopped": (client2, DLG_CONNECTION_LOST)}
        while len(seen) < 2 and time.time() - t0 < SILENCE_S + 7:
            for row, (gc, code) in watched.items():
                if row not in seen and dialog(gc) == code:
                    seen[row] = round(time.time() - t0, 1)
            time.sleep(0.1)
        for row, (gc, _) in watched.items():
            check(row, SILENCE_S - 3 < seen.get(row, 0) < SILENCE_S + 5,
                  f"told after {seen.get(row)} s, on top: {session.states(gc)[-1:]}, dialog {dialog(gc)}")
        print("seconds until the other side was told:", seen)
    finally:
        for gc in stopped:
            stop(gc, False)
        for pair in pairs:
            for gc in pair:
                gc.shutdown()
    failed = [name for name, ok in results if not ok]
    print(f"test_silent_connection: {len(results) - len(failed)}/{len(results)} rows passed {failed or ''}")
    return 2 if failed or not results else 0


if __name__ == "__main__":
    sys.exit(main())
