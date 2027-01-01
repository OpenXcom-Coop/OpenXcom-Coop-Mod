"""test_rejoin_battle_screens.py: the second player drops while the host is on a screen of the battle, and comes back.

One custom battle, one boot. The rows run one after the other, each with a new process for the returning player. In every
row the host's waiting window (CoopState 62) lies over what is open and closes nothing, and after the return and RESUME
both machines hold the same battle.

  briefing    the host still reads the briefing. The returning player lands on the equip screen, not in the briefing, and
              the battle starts for both.
  inventory   the host has a soldier's inventory open.
  gift_menu   the host has the window open that gives a soldier to the other player. The gift still works afterwards.
  gift_sent   the second player gives a soldier away and is gone at once. The gift is done or it is not, never half.
  repair      the battle is being repaired after a difference when the second player drops. The repair ends, the waiting
              window names the player, and the return brings the right battle.

One EVIDENCE line and one PASS / FAIL line per cell. Every row runs after a failure, but the first one is needed to get
into the battle. Exit 0 only when every cell passes, else 2.
Run:  python tools/coop_test/test_rejoin_battle_screens.py [row ...]
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import drop_fixture as D  # noqa: E402
import repro_atom_walk as RAW  # noqa: E402
import session  # noqa: E402
import test_delta_core as DC  # noqa: E402
import test_hash_coverage as HC  # noqa: E402
import test_rejoin_globe_screens as RG  # noqa: E402
import test_skirmish_rejoin_battle as RJ  # noqa: E402
from harness import GameClient, make_user_dir  # noqa: E402

KEY = "48649"
SEED = 1                # test_delta_core's map: seat 1 has the soldiers 8 and 9, the host 10 to 14
H, C = 10, 8            # a soldier of the host, a soldier of the second player
BATTLE = "BattlescapeState"
cell, wait = RG.cell, RG.wait


class Battle:
    def __init__(self):
        self.n = 1
        self.host = GameClient("host", 1, make_user_dir("rejoin_battle_screens_host"))
        self.client = GameClient("client", 2, make_user_dir("rejoin_battle_screens_client"))
        self.gone = []

    def drop(self, row, before):
        self.client.kill()
        self.gone.append(self.client)
        wait(lambda: D.dlg(self.host).get("code") == 62 and "reconnect" in (D.dlg(self.host).get("title") or ""), 30.0)
        time.sleep(RG.STANDS_S)
        d, under = D.dlg(self.host), D.stk(self.host)
        cell(row + "-waits", d.get("code") == 62 and under == before + [RG.WAIT] and "ClientPlayer" in (d.get("title") or "")
             and d.get("backVisible") is False, {"before": before, "under": under, "dialog": d})

    def comes_back(self, row, before):
        self.n += 1
        self.client = GameClient("client%d" % self.n, self.n + 1, make_user_dir("rejoin_battle_screens_client%d" % self.n))
        self.client.spawn()
        self.client.connect()
        session.keep_waiting(self.host)
        RJ.rejoin_skirmish(self.client, KEY)

        def ready():
            for gc in (self.host, self.client):
                if D.top(gc) == "Profile":
                    gc.cmd({"cmd": "profile_ok"})
            return session.everybody_is_back(self.host)
        back = wait(ready, 60.0)
        held = D.stk(self.client)
        resume = D.goes_on(self.host)
        same = wait(lambda: D.stk(self.host) == before, 10.0)
        cell(row + "-host_is_where_it_was", back and resume.get("ok") is True and same,
             {"before": before, "after": D.stk(self.host), "resume": resume.get("ok"), "client held on": held})

    def one_battle(self, row):
        """both on the battlescape, nothing runs, every part of the battle is equal"""
        both = wait(lambda: D.stk(self.host)[-1:] == [BATTLE] and D.stk(self.client)[-1:] == [BATTLE], 30.0)
        differs = ""
        try:
            session.wait_host_idle(self.host, self.client, timeout=30)
            session.assert_hash_clean(self.host, self.client, full=True, what=row)
        except (AssertionError, TimeoutError) as e:
            differs = str(e)[:400]
        cell(row + "-one_battle", both and not differs, {"host": D.stk(self.host), "client": D.stk(self.client), "differs": differs})

    def seat_of(self, uid):
        return [session.unit_of(gc, uid).get("coop") for gc in (self.host, self.client)]

    def shut(self):
        for gc in [self.host, self.client] + self.gone:
            if gc.proc is not None and gc.proc.poll() is None:
                gc.shutdown()


def row_briefing(b):
    host = b.host
    b.client.wait_for("the second player's briefing", lambda: session.has_state(b.client, "BriefingState") or None, timeout=60)
    before = D.stk(host)
    b.drop("briefing", before)
    b.comes_back("briefing", before)
    equip = wait(lambda: D.top(b.client) == "InventoryState", 20.0)
    cell("briefing-returns_to_the_equip_screen", equip, {"client": D.stk(b.client), "host": D.stk(host)})
    RJ.settle_on_tactical(((host, "host"), (b.client, "client")), timeout=60)
    session.dismiss_battle_start_overlays(host)
    session.dismiss_battle_start_overlays(b.client)
    b.one_battle("briefing")


def row_inventory(b):
    b.host.ok({"cmd": "battle_open_inventory", "unit": H})
    wait(lambda: D.top(b.host) == "InventoryState", 5.0)
    before = D.stk(b.host)
    b.drop("inventory", before)
    b.comes_back("inventory", before)
    b.host.cmd({"cmd": "battle_close_inventory"})
    b.one_battle("inventory")


def row_gift_menu(b):
    HC.tab_select(b.host, H)
    b.host.ok({"cmd": "battle_gift_select", "unit_id": H})
    b.host.ok({"cmd": "open_battle_gift_dialog"})
    wait(lambda: D.top(b.host) == "GiftSoldierMenu", 5.0)
    before = D.stk(b.host)
    b.drop("gift_menu", before)
    b.comes_back("gift_menu", before)
    give = D.real_click(b.host, "ClientPlayer")
    given = wait(lambda: b.seat_of(H) == [1, 1], 10.0)
    cell("gift_menu-the_gift_works", give.get("ok") is True and given, {"click": give, "seat of the soldier": b.seat_of(H)})
    if wait(lambda: D.top(b.client) == "GiftNoticeState", 5.0):
        b.client.cmd({"cmd": "dismiss_notice"})
    if D.top(b.host) == "GiftSoldierMenu":
        b.host.cmd({"cmd": "pop_state"})
    b.one_battle("gift_menu")


def row_gift_sent(b):
    before = D.stk(b.host)
    sent = b.client.cmd({"cmd": "battle_gift", "unit_id": C, "owner": 0})
    b.client.kill()
    b.gone.append(b.client)
    wait(lambda: D.dlg(b.host).get("code") == 62, 30.0)
    time.sleep(RG.STANDS_S)
    on_host = session.unit_of(b.host, C).get("coop")
    cell("gift_sent-waits", D.dlg(b.host).get("code") == 62, {"sent": sent, "seat on the host": on_host, "host": D.stk(b.host)})
    b.comes_back("gift_sent", before if D.stk(b.host)[-2:-1] == before[-1:] else D.stk(b.host)[:-1])
    if D.top(b.host) == "GiftNoticeState":
        b.host.cmd({"cmd": "dismiss_notice"})
    cell("gift_sent-not_half", b.seat_of(C) == [on_host] * 2 and on_host in (0, 1), {"seats": b.seat_of(C), "before the return": on_host})
    b.one_battle("gift_sent")


def row_repair(b):
    host, client = b.host, b.client
    DC.tu_both(host, client, H + 1)
    before = D.stk(host)
    client.ok({"cmd": "hold_blob_ack", "on": True})
    client.ok({"cmd": "corrupt_bucket", "name": "unitsStats"})
    HC.tab_select(host, H + 1)
    host.ok({"cmd": "inject_input", "kind": "key", "key": HC.SDLK_K})

    def repairing():
        return "Repairing the battle" in (D.dlg(host).get("title") or "")
    runs = wait(repairing, 30.0, 0.05)
    cell("repair-runs", runs, {"dialog": D.dlg(host), "host": D.stk(host), "resync": host.cmd({"cmd": "resync_state"}).get("resync")})
    b.drop("repair", before)
    b.comes_back("repair", before)
    for gc in (host, b.client):
        if D.top(gc) == "CoopReportState":
            D.real_click(gc, "DON'T SEND")
    b.one_battle("repair")


ROWS = {"briefing": row_briefing, "inventory": row_inventory, "gift_menu": row_gift_menu, "gift_sent": row_gift_sent,
        "repair": row_repair}


def main():
    want = sys.argv[1:] or list(ROWS)
    crash0 = session._crash_log_snapshot()
    b = Battle()
    try:
        RAW.bring_up_lobby(b.host, b.client, KEY)
        session.bring_up_to_briefings(b.host, b.client, {}, pre_ok=lambda gc: gc.ok({"cmd": "set_seed", "seed": SEED}))
        if "briefing" not in want:
            session.briefings_to_battlescape(b.host, b.client)
        for name in [r for r in ROWS if r in want]:
            try:
                ROWS[name](b)
            except Exception as e:  # noqa: BLE001 - a row that breaks off is a failed row, the next one still runs
                cell(name + "-reached_its_end", False, {"error": "%s: %s" % (type(e).__name__, str(e)[:500]),
                                                        "host": D.stk(b.host), "client": D.stk(b.client)})
    finally:
        b.shut()
    new = sorted(session._crash_log_snapshot() - crash0)
    cell("no_crash_log", not new, new)
    print("test_rejoin_battle_screens %s: %s" % ("FAIL" if RG.fails else "PASS", " ".join(RG.fails) or "every cell"), flush=True)
    sys.exit(2 if RG.fails else 0)


if __name__ == "__main__":
    main()
