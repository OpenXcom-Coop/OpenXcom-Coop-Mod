"""A craft with another player's soldier aboard is not transferred: nobody moves the soldiers of another player.

The Skyranger of the first base has a crew of both players, and a second base with a free hangar stands ready.

  shared    (1) on the Transfer screen a click on the craft opens a message that names the other player, for either
                player, and the amount stays 0.
            (2) an order for the craft that did not come from the screen is refused by the host with the same text.
            (3) an order that marks the craft on the shared list changes nothing. A screen that still offered the craft
                (its machine believes that the whole crew is the player's own) shows 0 again after the host's answer.
            (4) the guest leaves the craft and the host marks it: both lists show it. The guest boards again: the mark is
                gone on both.
            (5) the guest leaves again, the host marks the craft and the second player presses the OK: the craft and the
                host's crew are on their way to the second base on both machines, the guest stays.
  separate  (1) and (2) for the host, who owns both bases, with a guest of the second player aboard.
            (3) the host sells the craft with the guest aboard. That moves nobody: the crew and the guest stay at the base.

  * PASS (exit 0): both rows hold.
  * FAIL (exit 1): a row failed or a game process crashed.

Run:  python tools/coop_test/test_craft_transfer_others_aboard.py [shared] [separate]
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import battle_end_helpers as ending  # noqa: E402
import geo  # noqa: E402
import separate_campaign_fixture as sep  # noqa: E402
import session  # noqa: E402
import shared_fixture  # noqa: E402
import test_shared_page3 as p3  # noqa: E402
import test_shared_selection as selection  # noqa: E402
from harness import LAND_LAT, LAND_LON  # noqa: E402

HOST, CLIENT = 0, 1
NAMES = {HOST: "HostPlayer", CLIENT: "ClientPlayer"}
SECOND, TYPE = "Second Base", "STR_SKYRANGER"
XFER_KEY = "xfer|n|0|1"
FAIL_DIALOG = 556
S = 10
ROWS = {"shared": ("craft_others_shared", (49650, 49651, 48645)), "separate": ("craft_others_sep", (49652, 49653, 48646))}


def text_for(name):
    return f"Soldiers of {name} are aboard this craft. It can only be transferred without them."


def base_index(gc, name):
    return next(i for i, b in enumerate(gc.ok({"cmd": "geo_state"})["bases"]) if b["name"] == name)


def crafts(gc, base):
    return [c["id"] for c in next(b for b in gc.ok({"cmd": "geo_state"})["bases"] if b["name"] == base)["crafts"]
            if c["type"] == TYPE]


def soldiers(gc, base):
    return {s["id"]: s for s in sep.soldiers_at(gc, base)}


def shown_text(gc):
    return " ".join(" ".join(str(w["text"]) for w in gc.cmd({"cmd": "list_widgets"}).get("widgets") or []
                             if w.get("text") and w.get("visible")).split())


class Row:
    def __init__(self, js, name):
        self.host, self.client, self.name = js.host, js.client, name
        self.fails, self.ev = [], {}

    def both(self):
        return (self.host, self.client)

    def until(self, pred, what):
        ok, _ = ending.wait_until(pred, S, 0.1)
        if not ok:
            self.fails.append(what() if callable(what) else what)
        return ok

    def stage(self):
        """The second base with a hangar and quarters, and one guest among the Skyranger's crew."""
        host, client = self.both()
        geo.slow_clock(host, client)
        for gc in self.both():
            gc.ok({"cmd": "set_funds", "player": "HostPlayer", "value": 50000000} if self.name == "separate"
                  else {"cmd": "set_funds", "value": 50000000})
        host.ok({"cmd": "build_new_base", "lon": LAND_LON + 0.1, "lat": LAND_LAT, "name": SECOND, "liftX": 2, "liftY": 2})
        seen = lambda gc: [b for b in gc.ok({"cmd": "geo_state"})["bases"] if b["name"] == SECOND]
        assert ending.wait_until(lambda: all(seen(gc) for gc in self.both()), S, 0.1)[0], "setup: no second base"
        for facility, x, y in (("STR_LIVING_QUARTERS", 1, 2), ("STR_HANGAR", 3, 2)):
            host.ok({"cmd": "fac_build", "base": SECOND, "facility": facility, "x": x, "y": y})
        for gc in (client, host):
            assert ending.wait_until(lambda gc=gc: len(seen(gc)[0]["facilities"]) == 3, S, 0.1)[0], "setup: no hangar"
            for i in (1, 2):
                gc.ok({"cmd": "set_facility_build_time", "baseId": base_index(gc, SECOND), "index": i, "time": 0})
        self.craft = crafts(host, "HostBase")[0]
        crew = [s for s in soldiers(host, "HostBase").values() if s.get("craftId") == self.craft]
        assert len(crew) > 2, f"setup: the crew is {crew}"
        self.guest, self.crew = crew[0]["id"], [s["id"] for s in crew[1:]]
        for gc in self.both():
            for sid in [self.guest] + self.crew:
                gc.ok({"cmd": "set_soldier_owner", "soldier_id": sid, "owner": CLIENT if sid == self.guest else HOST})
        self.src, self.dst = base_index(host, "HostBase"), base_index(host, SECOND)

    # ----- the screen -----

    def open_list(self, gc):
        gc.ok({"cmd": "screen_push", "screen": "transfer_base", "base": self.src})
        ending.wait_until(lambda: ending.top(gc) == "TransferBaseState", S, 0.05)
        time.sleep(0.2)
        gc.ok({"cmd": "screen_pick_base", "from": self.src, "to": self.dst})
        assert ending.wait_until(lambda: ending.top(gc) == "TransferItemsState" and p3.rows(gc).get("rows"), S, 0.1)[0], (
            f"setup: {gc.name}: no Transfer list: {ending.stack(gc)}")

    def close_lists(self):
        for gc in self.both():
            for _ in range(6):
                if ending.top(gc) == "GeoscapeState":
                    break
                if gc.cmd({"cmd": "coop_dialog_info"}).get("code") == FAIL_DIALOG:
                    session.press_back_when_shown(gc, "a refusal", codes=(FAIL_DIALOG,))
                elif ending.top(gc) == "ErrorMessageState":
                    gc.cmd({"cmd": "dismiss_popup"})
                else:
                    session.click_widget_ready(gc, "Cancel")
                time.sleep(0.2)

    def craft_row(self, gc):
        for i, r in enumerate(p3.rows(gc).get("rows") or []):
            if r["cells"][0].upper().startswith("SKYRANGER"):
                return i, p3.as_int(r["cells"][2])
        return None, None

    def mark(self, gc, amount=1):
        return gc.cmd({"cmd": "screen_set_amount", "row": self.craft_row(gc)[0], "amount": amount})

    def screen_refuses(self, gc, other):
        self.open_list(gc)
        assert self.craft_row(gc)[0] is not None, f"setup: {gc.name}: no craft on the list {p3.rows(gc)}"
        self.mark(gc)
        said = shown_text(gc) if ending.top(gc) == "ErrorMessageState" else None
        if said is None or text_for(other) not in said:
            self.fails.append(f"{gc.name}'s screen says {said!r}, want {text_for(other)!r}")
        if ending.top(gc) == "ErrorMessageState":
            gc.cmd({"cmd": "dismiss_popup"})
            ending.wait_until(lambda: ending.top(gc) == "TransferItemsState", S, 0.05)
        time.sleep(0.3)
        if self.craft_row(gc)[1] != 0:
            self.fails.append(f"{gc.name}: the craft is marked: {self.craft_row(gc)}")
        self.close_lists()

    # ----- orders that no screen sends -----

    def order_refused(self, gc, other):
        gc.ok({"cmd": "shared_cmd", "jcmd": "transfer", "baseId": self.src,
               "payload": {"toBaseId": self.dst, "items": [], "soldiers": [], "scientists": 0, "engineers": 0,
                           "crafts": [{"id": self.craft, "type": TYPE}]}})
        gone = lambda: self.craft not in crafts(self.host, "HostBase")
        ending.wait_until(lambda: gone() or gc.cmd({"cmd": "coop_dialog_info"}).get("code") == FAIL_DIALOG, S, 0.1)
        said = shown_text(gc) if gc.cmd({"cmd": "coop_dialog_info"}).get("code") == FAIL_DIALOG else None
        if gone() or said is None or text_for(other) not in said:
            self.fails.append(f"{gc.name}'s order: the craft {'left' if gone() else 'stays'}, the answer is {said!r}, want "
                              f"{text_for(other)!r}")
        self.close_lists()
        return not gone()

    def aboard(self, gc, soldier, on):
        gc.ok({"cmd": "craft_assign", "base": "HostBase", "craft_id": self.craft, "craft_type": TYPE,
               "soldier_id": soldier, "on": on})
        want = self.craft if on else -1
        assert ending.wait_until(lambda: all(soldiers(m, "HostBase")[soldier].get("craftId", -1) == want
                                             for m in self.both()), S, 0.1)[0], f"setup: soldier {soldier} on={on}"

    def lists(self):
        return {gc.name: selection.sel_rows(gc, XFER_KEY) for gc in self.both()}

    def lists_show(self, want, what):
        return self.until(lambda: all(v == want for v in self.lists().values()),
                          lambda: f"{what}: the lists are {self.lists()}, want {want} on both")

    def on_its_way(self, gc):
        r = gc.ok({"cmd": "incoming_transfers", "base": SECOND})
        return {"craft": self.craft in [c.get("id", c) if isinstance(c, dict) else c for c in r.get("crafts") or []],
                "at the base": sorted(soldiers(gc, "HostBase"))}

    # ----- the rows -----

    def shared(self):
        host, client = self.both()
        self.screen_refuses(host, NAMES[CLIENT])
        self.screen_refuses(client, NAMES[HOST])
        here = self.order_refused(client, NAMES[HOST]) and self.order_refused(host, NAMES[CLIENT])
        if not here:
            return      # the craft has left with the guest: nothing more to see
        row = f"c:{self.craft}:{TYPE}"
        for gc in self.both():
            self.open_list(gc)
        client.ok({"cmd": "shared_cmd", "jcmd": "sel_set", "baseId": self.src,
                   "payload": {"key": XFER_KEY, "row": row, "amount": 1, "eseq": 900001}})
        time.sleep(0.5)
        self.lists_show({}, "a mark from the client on the mixed crew's craft")
        for sid in self.crew:
            client.ok({"cmd": "set_soldier_owner", "soldier_id": sid, "owner": CLIENT})
        r = self.mark(client)
        if r.get("after") != 1:
            self.fails.append(f"setup: the client's screen did not take the mark: {r}")
        self.until(lambda: self.craft_row(client)[1] == 0,
                   lambda: f"the client's screen after the host refused its mark: {self.craft_row(client)}, want 0")
        self.lists_show({}, "the refused mark")
        for sid in self.crew:
            client.ok({"cmd": "set_soldier_owner", "soldier_id": sid, "owner": HOST})
        self.aboard(client, self.guest, False)
        self.mark(host)
        self.lists_show({row: 1}, "the host's mark without the guest")
        self.aboard(client, self.guest, True)
        self.lists_show({}, "the guest is back aboard")
        self.aboard(client, self.guest, False)
        self.mark(host)
        self.lists_show({row: 1}, "the host's second mark")
        before = sorted(soldiers(host, "HostBase"))
        self.until(lambda: self.craft_row(client)[1] == 1, lambda: f"the client's screen: {self.craft_row(client)}")
        p3.click(client, "TRANSFER")
        ending.wait_until(lambda: ending.top(client) == "TransferConfirmState", S, 0.1)
        p3.click(client, "OK")
        want = [s for s in before if s not in self.crew]
        self.until(lambda: all(self.craft not in crafts(gc, "HostBase") and sorted(soldiers(gc, "HostBase")) == want
                               for gc in self.both()),
                   lambda: f"after the client's OK: the craft {[crafts(gc, 'HostBase') for gc in self.both()]} and "
                           f"{[sorted(soldiers(gc, 'HostBase')) for gc in self.both()]} at the first base, want no craft and "
                           f"{want}; stacks {[ending.stack(gc) for gc in self.both()]}")
        self.close_lists()

    def separate(self):
        host = self.host
        self.screen_refuses(host, NAMES[CLIENT])
        if not self.order_refused(host, NAMES[CLIENT]):
            return
        before = sorted(soldiers(host, "HostBase"))
        host.ok({"cmd": "shared_cmd", "jcmd": "sell", "baseId": self.src,
                 "payload": {"items": [], "soldiers": [], "scientists": 0, "engineers": 0,
                             "crafts": [{"id": self.craft, "type": TYPE}]}})
        self.until(lambda: all(self.craft not in crafts(gc, "HostBase") for gc in self.both()), "the craft is not sold")
        for gc in self.both():
            now = soldiers(gc, "HostBase")
            if sorted(now) != before or any(s.get("craftId", -1) == self.craft for s in now.values()):
                self.fails.append(f"{gc.name}: after the sale the soldiers are {sorted(now)}, want {before}")


def run_row(name):
    tag, ports = ROWS[name]
    js = sep.bring_up(tag, ports) if name == "separate" else shared_fixture.bring_up(tag, ports)
    row = Row(js, name)
    try:
        row.stage()
        getattr(row, name)()
        if name == "separate":
            sep.assert_same_world(js.host, js.client, name)
    except (AssertionError, TimeoutError, RuntimeError, StopIteration) as e:
        row.fails.append(f"{type(e).__name__}: {e}")
        row.ev["stacks"] = {gc.name: ending.stack(gc) for gc in row.both() if gc.proc.poll() is None}
    finally:
        if any(gc.proc.poll() is not None for gc in row.both()):
            row.fails.append("a game process died")
        js.shutdown()
    print(f"EVIDENCE {name}: {json.dumps(row.ev, sort_keys=True, default=str)}", flush=True)
    print(f"FAIL {name}: " + " | ".join(row.fails) if row.fails else f"PASS {name}", flush=True)
    return not row.fails


def main():
    failed = []
    for name in sys.argv[1:] or list(ROWS):
        t0 = time.time()
        if not run_row(name):
            failed.append(name)
        print(f"  ({name}: {time.time() - t0:.1f} s)", flush=True)
    if failed:
        print("FAIL rows: " + ", ".join(failed))
        sys.exit(1)
    print("PASS: no craft leaves with another player's soldiers aboard")


if __name__ == "__main__":
    main()
