"""Runs room_check against the stand-in for the room service, over 127.0.0.1. Nothing leaves this machine.

    py -3 tools/room_check/run_with_stub.py <the built room_check> [--network]

With --network it runs once more over the machine's own network addresses. Exit status 0 when all runs pass."""
import os
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "coop_test"))
from room_service_stub import RoomServiceStub


def main():
    stub = RoomServiceStub().start()
    failed = 0
    runs = [("127.0.0.1", "1")]  # a game under test stays on 127.0.0.1
    if "--network" in sys.argv[2:]:
        runs.append(("own addresses", ""))
    for label, port in runs:
        print("== %s" % label, flush=True)
        failed += subprocess.run([os.path.abspath(sys.argv[1]), stub.url], env=dict(os.environ, OXC_TEST_PORT=port),
                                 timeout=120).returncode != 0
    stub.stop()
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
