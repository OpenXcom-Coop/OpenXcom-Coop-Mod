"""Separate campaign over a slow link (500 ms ping, little bandwidth, real UDP transport): no false desync report.

While the host's campaign is on its way to the second player, that player's game still holds an older world. The host's
heartbeat already carries the checksum of the new one, and a mismatch that lasts 3 s writes a report on both machines and
makes the host send the whole campaign again. Two transfers take longer than that on a slow link: the first world after
both players placed their bases, and the world the host sends when a battle ends.

Rows (one boot; the link is slow only for the two transfers):
  join          the second player joins a new campaign. The host sends the campaign once, no machine writes a report and
                both are on the geoscape.
  after battle  the host closes its debriefing at once and is back on its geoscape while the post-battle world is still
                on its way. The host sends that world once and no machine writes a report.
  silence       the client's copy differs for one check value of the host, then nothing arrives for 4 s, and right after
                that the copies are equal again. This is what an order looks like whose result waits behind lost packets.
                No machine writes a report.
  real desync   the client's copy of the other player's wallet is changed. Each machine writes exactly one report and the
                wallets are equal again.
Both transfers must outlast the 3 s, or the row fails as a setup failure.

  * PASS (exit 0): every row holds.
  * FAIL (exit 1/2): a row failed or a game process crashed.

Run:  python tools/coop_test/test_slow_link_no_false_desync.py
"""
import glob
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import battle_end_helpers as BES  # noqa: E402
import session  # noqa: E402
import test_separate_world_checksum as checksum  # noqa: E402
from harness import GameClient, make_user_dir  # noqa: E402
from slow_link import SlowLink  # noqa: E402

SILENT_SKIP = "counts the worlds that the host sends, one for each player"

COOP_PORT = "47231"
SLOW_MS = 250           # each way
SLOW_BYTES_PER_S = 16000  # each way: about twice what the running geoscape needs
MIN_TRANSFER_S = checksum.DEBOUNCE_S + 1.0
ADOPT_S = 60
SILENCE_S = checksum.DEBOUNCE_S + 1.0
STAMP = re.compile(r"^\[(?:\d+-){2}\d+_(\d+)-(\d+)-([\d.]+)\]")


def log_times(gc, text):
    """The time of day (s) of every engine log line that holds `text`."""
    out = []
    with open(os.path.join(gc.user_dir, "openxcom.log"), "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            m = STAMP.match(line) if text in line else None
            if m:
                out.append(int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3]))
    return out


def reports(gc):
    return len(glob.glob(os.path.join(gc.user_dir, "desync-reports", "*.zip")))


def assert_no_report(host, client, label, streams):
    """`streams` = how many worlds the host has sent since it started."""
    seen = {"client requests": checksum.resync(client)["requests"], "host requests": checksum.resync(host)["requests"],
            "client reports": reports(client), "host reports": reports(host),
            "worlds sent": len(log_times(host, checksum.STREAM_LINE))}
    want = dict.fromkeys(seen, 0)
    want["worlds sent"] = streams
    assert seen == want, (label + ": a false desync", seen, "want", want)
    tops = [BES.top(gc) for gc in (host, client)]
    assert tops == ["GeoscapeState"] * 2, (label + ": not on the geoscape", tops)


def slow(link, on):
    link.delay_ms, link.bytes_per_s = (SLOW_MS, SLOW_BYTES_PER_S) if on else (0, 0)


def row_join(host, client, link):
    slow(link, True)
    session.new_campaign(host, client, port=COOP_PORT, transport="udp")
    assert link.packets, "join setup: the join did not go through the slow link"
    sent = log_times(host, checksum.STREAM_LINE)[0]
    client.wait_for("the campaign loads on the client", lambda: log_times(client, BES.LOADGAME_PUSH) or None, timeout=20)
    took = log_times(client, BES.LOADGAME_PUSH)[0] - sent
    assert took >= MIN_TRANSFER_S, f"join setup: the campaign arrived after {took:.1f} s (want >= {MIN_TRANSFER_S} s)"
    time.sleep(MIN_TRANSFER_S)      # a mismatch after the adoption needs this long to count
    assert_no_report(host, client, "join", 1)
    print(f"PASS join: one world sent ({took:.1f} s), no desync report", flush=True)


def row_after_battle(host, client, link):
    slow(link, False)
    for gc in (host, client):
        gc.ok({"cmd": "geo_set_speed", "idx": 0})
    ctx = {}
    session.bring_up_separate_guest_battle(
        host, client, port=COOP_PORT, start_campaign=False,
        pre_landing=lambda h, c: h.ok({"cmd": "set_seed", "seed": BES.SEED_P}))
    unit = next(u["id"] for u in session.battle_state(host)["units"] if "Guest" in (u.get("name") or ""))
    BES.guest_kill(host, client, unit, ctx)
    streams = len(log_times(host, checksum.STREAM_LINE))
    slow(link, True)
    BES.end_turn_both(host, client)
    BES.close_host_nextturn(host)
    shown, _ = BES.wait_until(lambda: BES.top(host) == "DebriefingState", BES.DEBRIEF_S, 0.05)
    assert shown, ("after battle setup: the host has no debriefing", BES.stack(host))
    BES.press_ok(host)
    on_geoscape, screens = BES.drain(host, interval=0.05)
    assert on_geoscape, ("after battle setup: the host did not reach its geoscape", BES.stack(host), screens)
    t0 = time.time()
    adopted, _ = BES.wait_until(lambda: BES.record(client).get("worldAdopted"), ADOPT_S, 0.05)
    took = time.time() - t0
    assert adopted, ("after battle: the client never got the post-battle world", BES.record(client))
    assert took >= MIN_TRANSFER_S, (f"after battle setup: the host was back on its geoscape only {took:.1f} s before the "
                                    f"client had the world (want >= {MIN_TRANSFER_S} s)")
    ok1, left, _ = BES.client_ok_through_followups(client, ctx, "clientReturn")
    assert left, ("after battle: the client did not leave its debriefing", ok1, BES.stack(client))
    time.sleep(MIN_TRANSFER_S)
    assert_no_report(host, client, "after battle", streams + 1)
    print(f"PASS after battle: the world arrived {took:.1f} s after the host was back on its geoscape, no desync report",
          flush=True)


def row_silence(host, client, link):
    slow(link, False)
    before = checksum.resync(client)["requests"], reports(host), reports(client)
    right = checksum.profiles(host)["HostPlayer"][0]

    def differs_once_more():
        seen = checksum.resync(client)["mismatches"]
        ok, _ = BES.wait_until(lambda: checksum.resync(client)["mismatches"] > seen, 5, 0.01)
        assert ok, ("silence setup: the host's check value did not arrive", checksum.resync(client))
    client.ok({"cmd": "set_funds", "player": "HostPlayer", "value": right - 1000})
    try:
        differs_once_more()
        link.cut = True
        time.sleep(SILENCE_S)
        link.cut = False
        differs_once_more()
    finally:
        link.cut = False
        client.ok({"cmd": "set_funds", "player": "HostPlayer", "value": right})
    time.sleep(1.0)
    after = checksum.resync(client)["requests"], reports(host), reports(client)
    assert after == before, ("silence: a false desync: requests, reports of host and client", after, "before", before)
    print("PASS silence: no desync report after %.0f s without a message" % SILENCE_S, flush=True)


def row_real_desync(host, client, link):
    slow(link, False)
    before = reports(host), reports(client)
    checksum.row_wallet(host, client)
    new = reports(host) - before[0], reports(client) - before[1]
    assert new == (1, 1), ("real desync: new reports (host, client)", new, "want one each")
    print("PASS real desync: one report on each machine, repaired", flush=True)


def main():
    # Never send: a report is still written, but its window does not stay open over the geoscape.
    host, client = (GameClient(who, 0, make_user_dir(f"slow_link_{who}", options=checksum.NO_REPORT_WINDOW))
                    for who in ("host", "client"))
    link = SlowLink()
    link.attach(client)
    failed = []
    try:
        for gc in (host, client):
            gc.spawn()
        for gc in (host, client):
            gc.connect()
        for name, row in (("join", row_join), ("after battle", row_after_battle),
                          ("silence", row_silence), ("real desync", row_real_desync)):
            t0 = time.time()
            try:
                row(host, client, link)
            except (AssertionError, TimeoutError, RuntimeError, BES.FixtureMiss) as e:
                failed.append(name)
                print(f"FAIL {name}: {e}", flush=True)
            print(f"  ({name}: {time.time() - t0:.1f} s)", flush=True)
    finally:
        alive = all(gc.proc.poll() is None for gc in (host, client))
        for gc in (host, client):
            gc.shutdown()
        link.close()
    if not alive:
        print("FAIL: a game process died")
        sys.exit(2)
    if failed:
        print("FAIL rows: " + ", ".join(failed))
        sys.exit(1)
    print("PASS: a slow link causes no false desync report, and a real desync is still reported")


if __name__ == "__main__":
    main()
