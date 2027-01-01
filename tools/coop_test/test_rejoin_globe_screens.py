"""test_rejoin_globe_screens.py: the second player drops while a screen or a question is open on the globe, and comes back.

One rule for every row: the host's waiting window (CoopState 62) lies over whatever is open, nothing under it closes, the
clock stands, and after the return and RESUME the host is where it was. One boot with a Separate campaign and one with a
Shared campaign (its rows are named "shared:..."). The rows run one after the other, each with a new process for the
returning player.

  base_screen     the host is in a base's soldier list.
  popup           a message of the game lies over the host's globe.
  landing_host    the host's craft is at a site, the landing question is open. It can still be answered afterwards.
                  In a Shared campaign the returning player is asked too.
  landing_client  the second player's craft is at a site and the question is open on the second player's screen. The
                  craft waits there, and the player is asked again after the return. Separate only: in a Shared campaign
                  the two players have one base and the host's craft.
  dogfight        the host's interceptor fights a UFO. The fight stands still under the window and goes on afterwards.
  final_mission   the question before the final mission is open on the host.
  month_end       the monthly report is open on both screens. The host keeps its report.
  sell_list       Shared only: both have the Sell list open and each has changed a row. The host keeps the list, both
                  amounts and its place in it, and the player who dropped is no longer named on it. The returning player
                  who opens the list again sees the same amounts.
  gift_sent       Shared only: the second player gives a soldier away and is gone at once. Done or not done, on both,
                  and the host has the window about it only when it is done.

One EVIDENCE line and one PASS / FAIL line per cell. Every row runs after a failure. Exit 0 only when every cell passes,
else 2.
Run:  python tools/coop_test/test_rejoin_globe_screens.py [row ...]
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import drop_fixture as D  # noqa: E402
import geo  # noqa: E402
import separate_campaign_fixture as SC  # noqa: E402
import session  # noqa: E402
import shared_fixture as SH  # noqa: E402
import test_shared_selection as SEL  # noqa: E402
from harness import GameClient, make_user_dir  # noqa: E402

KEYS = {"coop": "48646", "shared": "48650"}
GLOBE, WAIT = "GeoscapeState", "CoopState"
STANDS_S = 2.0      # how long the clock and the fight are watched under the waiting window
fails = []


def cell(name, ok, seen):
    print("EVIDENCE %s: %s" % (name, json.dumps(seen, sort_keys=True, default=str)[:1500]), flush=True)
    print("%s %s" % ("PASS" if ok else "FAIL", name), flush=True)
    if not ok:
        fails.append(name)


def wait(pred, timeout, interval=0.1):
    end = time.time() + timeout
    while time.time() < end:
        if pred():
            return True
        time.sleep(interval)
    return bool(pred())


def clock(gc):
    c = gc.ok({"cmd": "geo_clock"})
    return [c.get(k) for k in ("hour", "minute", "second")]


class Globe:
    """the running campaign and the process that plays the second player just now"""

    def __init__(self, key, shared=False):
        self.key, self.n, self.shared = key, 1, shared
        self.host = GameClient("host", 1, make_user_dir("rejoin_screens_host"))
        self.client = GameClient("client", 2, make_user_dir("rejoin_screens_client"))
        self.gone = []

    def boot(self):
        for gc in (self.host, self.client):
            gc.spawn()
        for gc in (self.host, self.client):
            gc.connect()

    def drop_and_return(self, row, watch=None, last_window=None):
        """drop the second player with the host's stack as it is; the cells every row has; then the return and RESUME.
        last_window: what the player's last order opens on the host, if it still arrives"""
        before = D.stk(self.host)
        self.client.kill()
        self.gone.append(self.client)
        up = wait(lambda: D.dlg(self.host).get("code") == 62, 30.0)
        first = (clock(self.host), watch() if watch else None)
        time.sleep(STANDS_S)
        second = (clock(self.host), watch() if watch else None)
        under = D.stk(self.host)
        if last_window in under:
            before = before + [last_window]
        cell(row + "-waits", up and under == before + [WAIT] and "ClientPlayer" in (D.dlg(self.host).get("title") or ""),
             {"before": before, "under": under, "dialog": D.dlg(self.host)})
        cell(row + "-stands_still", first == second, {"first": first, "second": second})
        self.n += 1
        self.client = GameClient("client%d" % self.n, self.n + 1, make_user_dir("rejoin_screens_client%d" % self.n))
        rec = D.rejoin(self.host, self.client, self.key, "ClientPlayer")
        resume = D.real_click(self.host, "RESUME")
        same = wait(lambda: D.stk(self.host) == before, 10.0)
        cell(row + "-host_is_where_it_was", rec["ack"] is not None and resume.get("ok") is True and same,
             {"before": before, "after": D.stk(self.host), "ack": rec["ack"], "resume": resume.get("ok"),
              "client": D.stk(self.client)})

    def end_row(self, row):
        """both on the globe, one world, the clock of both runs"""
        for gc in (self.host, self.client):
            geo.drain_popups(gc)
        ready = wait(lambda: D.stk(self.host) == [GLOBE] and D.stk(self.client) == [GLOBE], 20.0)
        t0 = (clock(self.host), clock(self.client))
        for gc in (self.host, self.client):
            gc.cmd({"cmd": "geo_set_speed", "idx": 1})
        runs = wait(lambda: clock(self.host) != t0[0] and clock(self.client) != t0[1], 15.0)
        for gc in (self.host, self.client):
            gc.cmd({"cmd": "geo_set_speed", "idx": 0})
        same = ""
        try:
            (SH.assert_world_equal if self.shared else SC.assert_same_world)(self.host, self.client, row)
        except AssertionError as e:
            same = str(e)[:400]
        cell(row + "-goes_on", ready and runs and not same,
             {"host": D.stk(self.host), "client": D.stk(self.client), "clock runs": runs, "world": same or "equal"})

    def shut(self):
        for gc in [self.host, self.client] + self.gone:
            if gc.proc is not None and gc.proc.poll() is None:
                gc.shutdown()


def row_base_screen(g):
    g.host.ok({"cmd": "open_soldiers", "base": "HostBase"})
    wait(lambda: D.top(g.host) == "SoldiersState", 5.0)
    g.drop_and_return(g.name)
    g.host.cmd({"cmd": "close_screens"})


def row_popup(g):
    g.host.ok({"cmd": "show_notice", "message": "A message of the game"})
    g.drop_and_return(g.name)
    g.host.cmd({"cmd": "dismiss_notice"})


def craft_of(g, base, craft):
    b = next(b for b in SC.geo(g.host)["bases"] if b["name"] == base)
    return next(c for c in b["crafts"] if c["id"] == craft["id"] and c["type"] == craft["type"])


def row_landing_host(g):
    craft = SC.fly_to_new_site(g.host, g.client, g.host)
    g.drop_and_return(g.name)
    asked = D.top(g.host) == "ConfirmLandingState"
    g.host.cmd({"cmd": "decline_landing"})
    home = wait(lambda: D.stk(g.host) == [GLOBE], 10.0)
    if g.shared:        # every player is asked, and the craft goes home only when all said no
        both = wait(lambda: D.top(g.client) == "ConfirmLandingState", 15.0)
        g.client.cmd({"cmd": "decline_landing"})
        asked = asked and both
        home = wait(lambda: D.stk(g.client) == [GLOBE], 10.0) and home
    cell(g.name + "-can_be_answered", asked and home, {"asked": asked, "host": D.stk(g.host), "client": D.stk(g.client),
                                                        "craft": craft_of(g, "HostBase", craft)})


def row_landing_client(g):
    craft = SC.fly_to_new_site(g.host, g.client, g.client)
    dest = craft_of(g, "ClientBase", craft)
    g.drop_and_return(g.name)
    for gc in (g.host, g.client):
        gc.cmd({"cmd": "geo_set_speed", "idx": 0})
    asked = wait(lambda: D.top(g.client) == "ConfirmLandingState", 20.0)
    cell(g.name + "-is_asked_again", asked, {"client": D.stk(g.client), "host": D.stk(g.host), "before": dest,
                                                  "after": craft_of(g, "ClientBase", craft)})
    g.client.cmd({"cmd": "decline_landing"})


def row_final_mission(g):
    b = next(b for b in SC.geo(g.host)["bases"] if b["name"] == "HostBase")
    craft = next(c for c in b["crafts"] if c["type"] == "STR_SKYRANGER")
    g.host.ok({"cmd": "open_cydonia", "craft_id": craft["id"], "craft_type": craft["type"]})
    wait(lambda: D.top(g.host) == "ConfirmCydoniaState", 5.0)
    g.drop_and_return(g.name)
    cell(g.name + "-still_asked", D.top(g.host) == "ConfirmCydoniaState", D.stk(g.host))
    g.host.cmd({"cmd": "pop_state"})


def row_month_end(g):
    g.host.ok({"cmd": "set_geo_day", "day": 31, "hour": 20})

    def reports():
        for gc in (g.host, g.client):
            if D.top(gc) != "MonthlyReportState":
                geo.drain_popups(gc, interest=geo.popup("MonthlyReportState"))
                gc.cmd({"cmd": "geo_set_speed", "idx": 3})
        return D.top(g.host) == D.top(g.client) == "MonthlyReportState"
    both = wait(reports, 90.0, 0.3)
    cell(g.name + "-both_read_it", both, {"host": D.stk(g.host), "client": D.stk(g.client)})
    for gc in (g.host, g.client):
        gc.cmd({"cmd": "geo_set_speed", "idx": 0})
    month = g.host.ok({"cmd": "month_report"})
    g.drop_and_return(g.name)
    mine = g.client.ok({"cmd": "month_report"})
    keys = ("monthsPassed", "score", "countryFunding")
    cell(g.name + "-one_month", [month.get(k) for k in keys] == [mine.get(k) for k in keys],
         {"host": [month.get(k) for k in keys], "client": [mine.get(k) for k in keys], "client stack": D.stk(g.client)})


def row_dogfight(g):
    b = next(b for b in SC.geo(g.host)["bases"] if b["name"] == "HostBase")
    craft = next(c for c in b["crafts"] if c["type"] == "STR_INTERCEPTOR")
    at = {"lon": b["lon"] + 0.03, "lat": b["lat"]}
    ufo = g.host.ok({"cmd": "spawn_ufo", "type": "STR_SMALL_SCOUT", "mission": "STR_ALIEN_RESEARCH",
                     "region": "STR_NORTH_AMERICA", "race": "STR_SECTOID", "trajectory": "P0", "state": "flying",
                     "speed": 1, **at})["ufo_id"]
    # the craft arrives next to the UFO, so the game itself opens the fight
    g.host.ok({"cmd": "craft_force", "base": "HostBase", "craft_id": craft["id"], "craft_type": craft["type"],
               "status": "STR_OUT", "fuel": 999999, "lowFuel": False, "dest": "ufo:%d" % ufo, **at})

    def fight():
        return next(({k: d[k] for k in ("updates", "dist", "minimized", "mode", "visible")}
                     for d in g.host.ok({"cmd": "dogfight_state"})["dogfights"] if d["ufoId"] == ufo and not d["ended"]), None)
    started = wait(lambda: (fight() or {}).get("updates", 0) > 0, 30.0, 0.02)
    cell(g.name + "-runs", started, {"fight": fight(), "host": D.stk(g.host), "craft": craft_of(g, "HostBase", craft)})
    g.drop_and_return(g.name, watch=fight)
    after = fight()
    runs = after is not None and wait(lambda: fight() is None or fight()["updates"] > after["updates"], 10.0)
    cell(g.name + "-steps_again", runs, {"after": after, "later": fight()})
    g.host.cmd({"cmd": "dogfight_action", "action": "disengage", "ufo_id": ufo})
    wait(lambda: fight() is None, 30.0)


def row_sell_list(g):
    rifle, pistol = "STR_RIFLE", "STR_PISTOL"
    for gc in (g.client, g.host):
        for item in (rifle, pistol):
            gc.ok({"cmd": "give_items", "base": "HostBase", "item": item, "count": 5})
    for gc in (g.host, g.client):
        gc.ok({"cmd": "open_screen", "screen": "sell", "base": "HostBase"})
        wait(lambda gc=gc: SEL.screen_ready(gc), 10.0)
    SEL.set_amount(g.client, 2, item=rifle)
    SEL.set_amount(g.host, 1, item=pistol)

    def seen(gc):
        e = SEL.sel(gc, SEL.SEL_KEY) or {}
        return {"rows": {k: v for k, v in (e.get("rows") or {}).items() if v}, "viewers": e.get("viewers")}
    want = {"i:" + rifle: 2, "i:" + pistol: 1}
    both = wait(lambda: seen(g.host)["rows"] == want and seen(g.client)["rows"] == want, 5.0)
    cell(g.name + "-both_changed_a_row", both and seen(g.host)["viewers"] == [0, 1], {"host": seen(g.host), "client": seen(g.client)})
    g.drop_and_return(g.name, watch=lambda: seen(g.host))
    host = seen(g.host)
    cell(g.name + "-the_amounts_stay", host == {"rows": want, "viewers": [0]}, host)
    wait(lambda: D.stk(g.client) == [GLOBE], 10.0)
    g.client.ok({"cmd": "open_screen", "screen": "sell", "base": "HostBase"})
    again = wait(lambda: SEL.screen_ready(g.client) and seen(g.client)["rows"] == want and seen(g.host)["viewers"] == [0, 1], 10.0)
    cell(g.name + "-seen_again", again, {"host": seen(g.host), "client": seen(g.client), "stack": D.stk(g.client)})
    for gc in (g.client, g.host):
        SEL.click(gc, SEL.CANCEL)


def row_gift_sent(g):
    def owners():
        return [{s["name"]: s["owner"] for s in SEL.roster(gc)} for gc in (g.host, g.client)]
    before = owners()[0]
    name = next(n for n, o in sorted(before.items()) if o == 1)
    g.client.ok({"cmd": "gift", "name": name, "owner": 0})
    g.drop_and_return(g.name, last_window="GiftNoticeState")
    after = owners()
    told = "GiftNoticeState" in D.stk(g.host)
    cell(g.name + "-the_receiver_is_told", told == (after[0][name] == 0), {"owner": after[0].get(name), "host": D.stk(g.host)})
    cell(g.name + "-not_half", after[0] == after[1] and after[0][name] in (0, 1)
         and {k: v for k, v in after[0].items() if k != name} == {k: v for k, v in before.items() if k != name},
         {"soldier": name, "host": after[0].get(name), "client": after[1].get(name)})


GLOBE_ROWS = {"base_screen": row_base_screen, "popup": row_popup, "landing_host": row_landing_host,
              "landing_client": row_landing_client, "dogfight": row_dogfight, "final_mission": row_final_mission,
              "month_end": row_month_end, "sell_list": row_sell_list, "gift_sent": row_gift_sent}
ONLY = {"landing_client": False, "sell_list": True, "gift_sent": True}     # row: is it for a Shared campaign


def run(shared, want):
    g = Globe(KEYS["shared" if shared else "coop"], shared)
    pre = "shared:" if shared else ""
    try:
        g.boot()
        session.new_campaign(g.host, g.client, port=g.key, campaign_mode="shared" if shared else "coop")
        for row in [r for r in GLOBE_ROWS if pre + r in want]:
            g.name = pre + row
            try:
                GLOBE_ROWS[row](g)
                g.end_row(g.name)
            except Exception as e:  # noqa: BLE001 - a row that breaks off is a failed row, the next one still runs
                cell(g.name + "-reached_its_end", False, {"error": "%s: %s" % (type(e).__name__, str(e)[:500]),
                                                          "host": D.stk(g.host), "client": D.stk(g.client)})
    finally:
        g.shut()


def main():
    every = [r for r in GLOBE_ROWS if not ONLY.get(r)] + ["shared:" + r for r in GLOBE_ROWS if ONLY.get(r, True)]
    want = sys.argv[1:] or every
    crash0 = session._crash_log_snapshot()
    for shared in (False, True):
        if any(r.startswith("shared:") == shared for r in want):
            run(shared, want)
    new = sorted(session._crash_log_snapshot() - crash0)
    cell("no_crash_log", not new, new)
    print("test_rejoin_globe_screens %s: %s" % ("FAIL" if fails else "PASS", " ".join(fails) or "every cell"), flush=True)
    sys.exit(2 if fails else 0)


if __name__ == "__main__":
    main()
