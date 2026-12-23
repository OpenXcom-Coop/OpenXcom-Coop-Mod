"""Runs room_check against the stand-in for the room service, over 127.0.0.1. Nothing leaves this machine.

    py -3 tools/room_check/run_with_stub.py <the built room_check> [--network]

  direct    the two sides connect directly
  relay     no packet gets through between them, so they use the relay
  slow      every call takes 0.3 s longer and some get lost, packets take 0.15 s and every fifth gets lost
  sealed    every call is encrypted, as on Windows XP

With --network the first one runs once more over the machine's own network addresses. The runs go on at the same
time. Exit status 0 when all pass."""
import os
import subprocess
import sys
import threading

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "coop_test"))
from room_service_stub import RoomServiceStub

LOST = {("joins/offer", 0): "request", ("rooms/answer", 0): "answer", ("joins/create", 1): "answer"}


def run(name, path, results, network=False, direct=None, slow=False, sealed=False):
    stub = RoomServiceStub().start()
    stub.direct = direct
    if slow:
        stub.delay_s, stub.lose = 0.3, lambda call, n: LOST.get((call, n))
    try:
        done = subprocess.run([os.path.abspath(sys.argv[1]), stub.url] + (["--key", stub.key] if sealed else []),
                              stdout=subprocess.PIPE, timeout=60,
                              env=dict(os.environ, OXC_TEST_PORT="" if network else "1"))  # "1": stay on 127.0.0.1
        out, ok = done.stdout.decode(errors="replace"), done.returncode == 0
        if path not in out.strip().splitlines()[-1]:
            out, ok = out + "FAIL: not connected by: %s\n" % path, False
        if any(call["sealed"] != sealed for call in stub.events()):
            out, ok = out + "FAIL: a call was %ssealed\n" % ("not " if sealed else ""), False
    except subprocess.TimeoutExpired:
        out, ok = "FAIL: no result after 60 s\n", False
    stub.stop()
    results[name] = (ok, out)


def main():
    cases = {"direct": dict(path="(direct, "), "relay": dict(path="(relay)", direct="blocked"),
             "slow": dict(path="(", direct={"loss": 0.2, "delay_s": 0.15}, slow=True),
             "sealed": dict(path="(direct, ", sealed=True)}
    if "--network" in sys.argv[2:]:
        cases["direct, own addresses"] = dict(path="(direct, ", network=True)
    results = {}
    threads = [threading.Thread(target=run, args=(name,), kwargs=dict(case, results=results)) for name, case in cases.items()]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    for name in cases:
        print("== %s\n%s" % (name, results[name][1]), end="", flush=True)
    return 0 if all(ok for ok, _ in results.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
