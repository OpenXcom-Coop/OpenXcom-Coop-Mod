"""Runs room_check against the stand-in for the room service, over 127.0.0.1. Nothing leaves this machine.

    py -3 tools/room_check/run_with_stub.py <the built room_check> [--network]

  direct    the two sides connect directly
  relay     no packet gets through between them, so they use the relay
  slow      every call takes 0.3 s longer and some get lost, packets take 0.15 s and every fifth gets lost
  sealed    every call is encrypted, as on Windows XP
  party     three players join one room at the same moment. For one of them no direct packet gets through, and one
            vanishes. A server tells each of the host's connections, which share one port, another public address.
            This run takes about 40 s

With --network the first one runs once more over the machine's own network addresses. The runs go on at the same
time. Exit status 0 when all pass."""
import os
import re
import socket
import struct
import subprocess
import sys
import threading

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "coop_test"))
from room_service_stub import RoomServiceStub

class PublicAddresses(threading.Thread):
    """A STUN server on 127.0.0.1 that answers each connection, known by its transaction id, with 203.0.113.7 and a port
    of its own."""

    def __init__(self):
        super().__init__(daemon=True)
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("127.0.0.1", 0))
        self.address = "127.0.0.1:%d" % self.sock.getsockname()[1]
        self.ports = {}
        self.start()

    def run(self):
        while True:
            packet, sender = self.sock.recvfrom(2048)
            if packet[:2] != b"\x00\x01":  # no binding request
                continue
            port = self.ports.setdefault(packet[8:20], 20000 + len(self.ports))
            address = struct.unpack("!I", socket.inet_aton("203.0.113.7"))[0] ^ 0x2112A442
            mapped = struct.pack("!HHBBHI", 0x0020, 8, 0, 1, port ^ 0x2112, address)
            self.sock.sendto(struct.pack("!HHI", 0x0101, len(mapped), 0x2112A442) + packet[8:20] + mapped, sender)


def public_ports(answers):
    """The public address in each of the host's answers, or None."""
    return [m and m.group(1) for m in (re.search(r" 203\.0\.113\.7 (\d+) typ srflx", a) for a in answers)]


LOST = {("joins/offer", 0): "request", ("rooms/answer", 0): "answer", ("joins/create", 1): "answer"}


def run(name, path, results, network=False, direct=None, slow=False, sealed=False, party=False):
    stub = RoomServiceStub().start()
    stub.direct, stub.direct_of = direct, {"Relayed": "blocked"}
    if slow:
        stub.delay_s, stub.lose = 0.3, lambda call, n: LOST.get((call, n))
    try:
        done = subprocess.run([os.path.abspath(sys.argv[1]), stub.url] + ([PublicAddresses().address, "--party"] if party else [])
                              + (["--key", stub.key] if sealed else []), stdout=subprocess.PIPE, timeout=120,
                              env=dict(os.environ, OXC_TEST_PORT="" if network else "1"))  # "1": stay on 127.0.0.1
        out, ok = done.stdout.decode(errors="replace"), done.returncode == 0
        if path not in out.strip().splitlines()[-1]:
            out, ok = out + "FAIL: not connected by: %s\n" % path, False
        if any(call["sealed"] != sealed for call in stub.events()):
            out, ok = out + "FAIL: a call was %ssealed\n" % ("not " if sealed else ""), False
        ports = public_ports([call["fields"]["answer"] for call in stub.events("rooms/answer")])
        if party and (len(ports) < 5 or None in ports or len(set(ports)) != len(ports)):
            out, ok = out + "FAIL: the public ports in the host's answers are %s\n" % ports, False
    except subprocess.TimeoutExpired:
        out, ok = "FAIL: no result after 120 s\n", False
    stub.stop()
    results[name] = (ok, out)


def main():
    cases = {"direct": dict(path="(direct, "), "relay": dict(path="(relay)", direct="blocked"),
             "slow": dict(path="(", direct={"loss": 0.2, "delay_s": 0.15}, slow=True),
             "sealed": dict(path="(direct, ", sealed=True), "party": dict(path="(relay)", party=True, sealed=True)}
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
