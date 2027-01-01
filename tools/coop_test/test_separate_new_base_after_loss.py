"""Separate campaign: a player who lost the last own base builds a new one.

The partner still has a base, so the campaign goes on. BASES then opens the partner's base, and BUILD NEW BASE is there
for a player without a base, at the player's own cost. The players start with one base each, in different places.

  1. Each player looks at the partner's base while having an own one: no BUILD NEW BASE, the owner's name in its place.
  2. A UFO with a nuclear payload destroys the host's base. The host:
       opens     BASES shows the partner's base with BUILD NEW BASE where it is on an own base, and nothing overlaps
       no money  with too little money the build ends with the normal message, and no base and no money moves
       resume    the same screen after the host saves, both leave, and both come back
       builds    real clicks: BUILD NEW BASE, a spot on the globe, OK, a name, the access lift. Both machines list the
                 base with the right owner, the host paid the shown price, the partner's money and base did not change
       after     BASES opens the new base with every button, the partner's base looks as in 1, and the new base takes a
                 hangar, a craft (INTERCEPT lists it), a hired soldier and a transfer
  3. The second player's base falls in a defence battle. The second player: opens, a month passes, the second player's
     game is started again and rejoins, the host takes every base it can get (seven: the eighth place is kept for the
     player without a base, who still has BUILD NEW BASE), then no money, builds and after as above.

The test's rules lock new bases behind a research topic, as a mod can. The host knows the topic, so its own base has
BUILD NEW BASE as in the stock game. The second player does not: no button on an own base, before the loss and after it,
but without a base this player may build all the same.

Without the button a step fails, and the test command that opens the build screen makes the base, so that the second
player's half runs too.

Run:  py -3 tools/coop_test/test_separate_new_base_after_loss.py [--shots <folder>]
"""

import os
import re
import shutil
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import battle_end_helpers as battle_end
import geo
import separate_campaign_fixture as fixture
import session
import silent
import test_separate_campaign_base_loss as loss
from harness import GameClient, LAND_LAT, LAND_LON, make_user_dir
from test_separate_campaign_base_loss import base_names, drain, ending, states, top, wait_until

PORTS = (49740, 49741, 49742)
RESUME_KEY, WAIT_PLAYERS = 49743, 62
SAVE = "no_base_left.sav"
TOPIC = "STR_MOTION_SCANNER"  # nobody knows it at the start, and nothing else in this test needs it
BUILD = "BUILD NEW BASE"
SEATS = {"host": "HostPlayer", "client": "ClientPlayer"}
FIRST = {"host": "HostBase", "client": "ClientBase"}
NEW = {"host": "hostnew", "client": "clientnew"}
# land in the same region as the first bases, each a clear distance from every other base
SITES = {"host": (LAND_LON - 0.12, LAND_LAT + 0.02), "client": (LAND_LON + 0.06, LAND_LAT - 0.16)}
LOCKED_MENU = {"baseInfo", "soldiers", "crafts", "facilities", "research", "manufacture", "transfer", "purchase", "sell",
               "geoscape"}
OWN_MENU = {"host": LOCKED_MENU | {"newBase"}, "client": LOCKED_MENU}
PARTNER_MENU = {"baseInfo", "soldiers", "crafts", "transfer", "purchase", "geoscape"}
MAX_BASES = 8


def kind(w):
    return str(w.get("type", "")).split("::")[-1]


def rect(w):
    return (w["x"], w["y"], w["w"], w["h"])


def widgets(gc):
    return gc.ok({"cmd": "list_widgets"})["widgets"]


def window_pixel(gc, x, y):
    """The window pixel of picture point (x, y)."""
    s = gc.ok({"cmd": "geo_cursors"})["scale"]
    return int(s["left"] + (x + 0.5) * s["x"]), int(s["top"] + (y + 0.5) * s["y"])


def click_at(gc, x, y):
    px, py = window_pixel(gc, x, y)
    gc.ok({"cmd": "inject_input", "kind": "click", "x": px, "y": py})


def wait_top(gc, name, timeout=15):
    if not wait_until(lambda: top(gc) == name, timeout):
        raise AssertionError(f"{gc.name}: {name} did not open, the screens are {session.states_stripped(gc)}, dialog "
                             f"{gc.cmd({'cmd': 'coop_dialog_info'}).get('title')!r}, last refusal "
                             f"{gc.cmd({'cmd': 'shared_stats'}).get('lastFail')!r}")


def press(gc, caption, then, timeout=15):
    r = session.click_widget_ready(gc, caption)
    assert r.get("ok"), f"{gc.name}: no button {caption!r} on {top(gc)}"
    wait_top(gc, then, timeout)


def overlaps(gc):
    """Pairs of shown texts and buttons of the top screen that share more than one line of pixels."""
    shown = [w for w in widgets(gc) if w.get("visible") and (w.get("text") or w.get("editText") or kind(w) == "MiniBaseView")]
    out = []
    for i, a in enumerate(shown):
        for b in shown[i + 1:]:
            wide = min(a["x"] + a["w"], b["x"] + b["w"]) - max(a["x"], b["x"])
            high = min(a["y"] + a["h"], b["y"] + b["h"]) - max(a["y"], b["y"])
            if wide > 0 and high > 1:
                out.append(f"{a.get('text') or kind(a)} / {b.get('text') or kind(b)}")
    return out


def base_screen(gc):
    """What the open base screen shows: the base, the buttons, the owner's name and where two of them are."""
    menu = gc.ok({"cmd": "basescape_menu_state"})
    ws = widgets(gc)
    build = [rect(w) for w in ws if w.get("text") == BUILD]
    owner = [rect(w) for w in ws if kind(w) == "Text" and str(w.get("text", "")).startswith("Owner: ")]
    return {"base": menu["base"], "foreign": menu["foreign"],
            "buttons": {name for name, shown in menu["visible"].items() if shown},
            "owner": menu["baseOwnerText"] if menu["baseOwnerVisible"] else "",
            "funds": menu["fundsText"], "money": int(re.sub(r"\D", "", menu["fundsText"])),
            "buildAt": build[0] if build else None, "ownerAt": owner[0] if owner else None, "overlaps": overlaps(gc)}


def wallets(gc):
    return dict(gc.ok({"cmd": "month_report"})["playerFunds"])


def bases(gc):
    return {b["name"]: b for b in fixture.geo(gc)["bases"]}


def report(gc, base):
    """The base as the machine holds it. Left out: what depends on the player who looks at it."""
    r = gc.ok({"cmd": "base_report", "base": base})
    return {k: v for k, v in r.items() if k != "localPlayerMaintenance"}


class Test:
    def __init__(self, host, client, shots=None):
        self.host, self.client, self.shots = host, client, shots
        self.failed = []
        self.partner_look = {}  # what the partner's base looked like to a player who has an own base

    def both(self):
        return (self.host, self.client)

    def other(self, gc):
        return self.client if gc is self.host else self.host

    def cell(self, name, bad, good):
        bad = [b for b in bad if b]
        if bad:
            self.failed.append(name)
            print(f"FAIL {name}: " + "; ".join(bad), flush=True)
        else:
            print(f"PASS {name}: {good}", flush=True)
        return not bad

    def globe(self, gc):
        """Back to this machine's globe from a base or a window."""
        deadline = time.time() + 20
        while time.time() < deadline and top(gc) != "GeoscapeState":
            if top(gc) == "BasescapeState":
                gc.cmd({"cmd": "leave_base"})
            else:
                drain(gc)
            time.sleep(0.1)
        wait_top(gc, "GeoscapeState", 1)

    def slow(self):
        geo.slow_clock(self.host, self.client)
        for gc in self.both():
            self.globe(gc)

    def shot(self, gc, name):
        if self.shots:
            time.sleep(0.5)  # the picture is of the last drawn frame
            gc.ok({"cmd": "screenshot", "path": os.path.join(self.shots, name + ".png")})

    # ----- screens -----

    def open_bases(self, gc):
        self.globe(gc)
        press(gc, "BASES", "BasescapeState")
        return base_screen(gc)

    def visit(self, gc, base):
        self.globe(gc)
        gc.ok({"cmd": "globe_click_base", "base": base})
        wait_top(gc, "BasescapeState")
        return base_screen(gc)

    def look_at_partner(self, gc, base, step):
        """The partner's base, seen by a player who has an own base."""
        look = self.visit(gc, base)
        self.shot(gc, f"{gc.name}_{step}_partner")
        self.globe(gc)
        want = self.partner_look.setdefault(gc.name, look)
        partner = SEATS[self.other(gc).name]
        money = wallets(gc)
        assert money[partner] != money[SEATS[gc.name]], f"setup: both players have the same money {money}"
        self.cell(f"{gc.name} {step}: the partner's base", [
            f"the screen shows {look['base']}" if look["base"] != base else "",
            f"buttons {sorted(look['buttons'])}" if look["buttons"] != PARTNER_MENU else "",
            f"owner line {look['owner']!r}" if look["owner"] != f"Owner: {partner}" else "",
            f"the owner line is at {look['ownerAt']}, not at the place of {BUILD} {look['buildAt']}"
            if look["ownerAt"] != look["buildAt"] else "",
            f"the owner line moved from {want['ownerAt']} to {look['ownerAt']}" if look["ownerAt"] != want["ownerAt"] else "",
            f"the money line is {look['funds']!r}, {partner} has {money[partner]}" if look["money"] != money[partner] else "",
            f"overlap: {look['overlaps']}" if look["overlaps"] else ""],
            f"no {BUILD}, the owner's name in its place, {partner}'s money")

    def opens(self, gc, partner_bases, step):
        """BASES of a player without a base. Returns whether BUILD NEW BASE is there."""
        look = self.open_bases(gc)
        self.shot(gc, f"{gc.name}_{step}_no_base")
        there = "newBase" in look["buttons"]
        seat, partner = SEATS[gc.name], SEATS[self.other(gc).name]
        if look["base"] in silent.BASES:    # a silent player's base is a partner's too
            partner_bases, partner = {look["base"]}, silent.NAMES[silent.BASES.index(look["base"])]
        place = self.partner_look[gc.name]["buildAt"]
        money = wallets(gc)
        assert money.get(partner) != money[seat], f"setup: both players have the same money {money}"
        self.cell(f"{gc.name} {step}: BASES without a base", [
            f"BASES opened {look['base']} (partner's: {look['foreign']})"
            if look["base"] not in partner_bases or not look["foreign"] else "",
            "" if there else f"no {BUILD} button, the buttons are {sorted(look['buttons'])}",
            f"{BUILD} is at {look['buildAt']}, on an own base at {place}" if look["buildAt"] != place else "",
            f"other buttons {sorted(look['buttons'] - {'newBase'})}" if look["buttons"] - {"newBase"} != PARTNER_MENU else "",
            f"owner line {look['owner']!r}" if look["owner"] != f"Owner: {partner}" else "",
            f"the money line is {look['funds']!r}, {seat} has {money[seat]} and {partner} {money.get(partner)}"
            if look["money"] != money[seat] else "",
            f"overlap: {look['overlaps']}" if look["overlaps"] else ""],
            f"{look['base']} of {partner}, with {BUILD} at {look['buildAt']}, the owner's name at {look['ownerAt']} "
            f"and {seat}'s own money")
        return there

    # ----- building -----

    def pick_site(self, gc, base_seat):
        """BUILD NEW BASE, one click on the globe and the price that the next window shows."""
        lon, lat = SITES[base_seat]
        press(gc, BUILD, "BuildNewBaseState")
        spot = gc.ok({"cmd": "globe_point", "centerLon": lon, "centerLat": lat, "lon": lon, "lat": lat})
        assert spot["land"], f"setup: no land at {lon}, {lat}"
        click_at(gc, spot["x"], spot["y"])
        wait_top(gc, "ConfirmNewBaseState")
        price = next(str(w["text"]) for w in widgets(gc) if "$" in str(w.get("text")))
        return int(re.sub(r"\D", "", price))

    def no_money(self, gc):
        before = wallets(gc)
        for machine in self.both():
            machine.ok({"cmd": "set_funds", "player": SEATS[gc.name], "value": 1000})
        poor, had = wallets(self.host), set(base_names(self.host))
        price = self.pick_site(gc, gc.name)
        press(gc, "OK", "ErrorMessageState")
        said = [w["text"] for w in widgets(gc) if kind(w) == "Text" and w.get("text")]
        press(gc, "OK", "ConfirmNewBaseState")
        press(gc, "CANCEL", "BuildNewBaseState")
        press(gc, "CANCEL", "GeoscapeState")
        self.cell(f"{gc.name}: too little money", [
            f"the message is {said}" if said != ["NOT ENOUGH MONEY!"] else "",
            f"money {poor} -> {wallets(self.host)}" if wallets(self.host) != poor else "",
            f"bases {had} -> {base_names(self.host)}" if base_names(self.host) != had else ""],
            f"{said} for ${price:,}, no base and no payment")
        for machine in self.both():
            machine.ok({"cmd": "set_funds", "player": SEATS[gc.name], "value": before[SEATS[gc.name]]})

    def builds(self, gc, there):
        """The player without a base builds one from the partner's base screen, all with real clicks."""
        name, seat, partner = NEW[gc.name], SEATS[gc.name], SEATS[self.other(gc).name]
        partner_base = next(n for n, b in bases(self.host).items() if b["ownerPlayerName"] == partner)
        self.globe(gc)
        before = {m.name: (wallets(m), report(m, partner_base)) for m in self.both()}
        if there:
            press(gc, "BASES", "BasescapeState")
            price = self.pick_site(gc, gc.name)
            press(gc, "OK", "BaseNameState")
            assert wait_until(lambda: any(w.get("focused") and w.get("hidden") is False for w in widgets(gc)), 10), (
                "setup: the name field takes no keys", widgets(gc))
            for letter in name:
                gc.ok({"cmd": "inject_input", "kind": "key", "key": ord(letter)})
            assert wait_until(lambda: any(w.get("editText") == name for w in widgets(gc)), 10), widgets(gc)
            press(gc, "OK", "PlaceLiftState")
            grid = next(w for w in widgets(gc) if kind(w) == "BaseView")
            click_at(gc, grid["x"] + 2 * 32 + 16, grid["y"] + 2 * 32 + 16)
        else:
            lon, lat = SITES[gc.name]
            price = gc.ok({"cmd": "build_new_base", "lon": lon, "lat": lat, "name": name})["cost"]
        wait_until(lambda: all(name in base_names(m) for m in self.both()), 15)
        self.globe(gc)
        bad = [] if there else [f"no {BUILD} button to click, the base was made with a test command"]
        for m in self.both():
            money, held = before[m.name]
            now, made = wallets(m), bases(m).get(name)
            bad += [
                f"{m.name} does not list {name}: {base_names(m)}" if not made else
                f"{m.name} lists {name} for {made['ownerPlayerName']}" if made["ownerPlayerName"] != seat else "",
                f"{m.name}: {seat} paid {money[seat] - now[seat]}, the price is {price}" if money[seat] - now[seat] != price else "",
                f"{m.name}: the partner's money {money[partner]} -> {now[partner]}" if now[partner] != money[partner] else "",
                f"{m.name}: {partner_base} changed" if report(m, partner_base) != held else ""]
        self.cell(f"{gc.name}: builds a new base", bad,
                  f"{name} is {seat}'s on both machines for ${price:,}, {partner_base} and {partner}'s money are as before")
        fixture.assert_same_world(self.host, self.client, f"{name} built")

    def after(self, gc):
        """With an own base again everything is as before the loss."""
        name, partner = NEW[gc.name], SEATS[self.other(gc).name]
        partner_base = next(n for n, b in bases(self.host).items() if b["ownerPlayerName"] == partner)
        look = self.open_bases(gc)
        self.shot(gc, f"{gc.name}_after_own")
        self.globe(gc)
        want = OWN_MENU[gc.name]
        self.cell(f"{gc.name} after: BASES", [
            f"BASES opened {look['base']}" if look["base"] != name or look["foreign"] else "",
            f"buttons {sorted(look['buttons'])}" if look["buttons"] != want else "",
            f"owner line {look['owner']!r}" if look["owner"] else ""],
            f"{name} with the same {len(want)} buttons as the first base")
        self.look_at_partner(gc, partner_base, "after")

        index = fixture.base_index(self.host, name)
        for facility, x, y in (("STR_LIVING_QUARTERS", 1, 2), ("STR_HANGAR", 3, 2)):
            gc.ok({"cmd": "fac_build", "base": name, "facility": facility, "x": x, "y": y})
        for m in self.both():
            assert wait_until(lambda m=m: len(bases(m)[name]["facilities"]) == 3, 10), (
                f"{m.name}: {name} has {bases(m)[name]['facilities']}")
            for i in (1, 2):
                m.ok({"cmd": "set_facility_build_time", "baseId": index, "index": i, "time": 0})
            m.ok({"cmd": "spawn_craft", "type": "STR_SKYRANGER", "base": name})
        gc.ok({"cmd": "buy", "item": "STR_SOLDIER", "count": 2, "kind": "soldier", "base": name})
        arrive = lambda b: self.host.cmd({"cmd": "force_transfer_arrivals", "base": b})
        in_base = lambda m, b: fixture.soldiers_at(m, b)
        here = lambda: all(len(in_base(m, name)) == 2 for m in self.both())
        wait_until(lambda: arrive(name) and here(), 15, 0.3)
        self.globe(gc)
        fly = gc.ok({"cmd": "intercept_list"})["rows"]
        hired = [s["id"] for s in in_base(gc, name)]
        moved = None
        if hired:
            gc.ok({"cmd": "shared_transfer", "soldier_id": hired[0], "fromBase": name, "toBase": partner_base})
            moved = wait_until(lambda: arrive(partner_base) and all(
                hired[0] in [s["id"] for s in in_base(m, partner_base)] for m in self.both()), 15, 0.3)
        self.cell(f"{gc.name} after: INTERCEPT, hiring and transfers", [
            f"INTERCEPT lists {[(c['type'], c['base']) for c in fly]}"
            if [(c["type"], c["base"]) for c in fly] != [("STR_SKYRANGER", name)] else "",
            f"hired soldiers in {name}: {hired}" if len(hired) != 2 else "",
            "" if moved else f"the soldier did not get to {partner_base}"],
            f"{name} has a craft to send, hired two soldiers and sent one to {partner_base}")
        for m in self.both():
            self.globe(m)

    # ----- losing and going on -----

    def lose_to_missiles(self, gc, base):
        loss.destroy(self.host, self.client, base, gc)
        self.slow()

    def lose_in_battle(self, gc, base):
        """An assault lands, every defender dies and the players close what follows."""
        host, client = self.both()
        host.ok({"cmd": "spawn_base_assault", "base": base, "type": "STR_TERROR_SHIP", "mission": "STR_ALIEN_RESEARCH"})
        for m in self.both():
            m.ok({"cmd": "geo_set_speed", "idx": 1})
        session.briefings_to_battlescape(host, client)
        battle = session.battle_state(host)
        assert battle["missionType"] == "STR_BASE_DEFENSE", battle["missionType"]
        host.ok({"cmd": "battle_action", "action": "kill_units_real",
                 "units": [u["id"] for u in battle["units"] if u["faction"] == 0 and not u["isOut"]]})
        battle_end.close_host_nextturn(host)
        for m in self.both():
            assert wait_until(lambda m=m: top(m) == "DebriefingState", 60), f"no debriefing on {m.name}: {states(m)}"
        for m in self.both():
            assert (battle_end.press_ok(m).get("resp") or {}).get("ok"), f"{m.name}'s debriefing stays: {states(m)}"
        assert wait_until(lambda: all(base not in base_names(m) for m in self.both()), 20), (
            f"{base} was not lost", base_names(host), base_names(client))
        self.slow()

    def goes_on(self, step, want):
        """The campaign runs on both machines, with these bases."""
        loss.run_clock(self.host, self.client, 3)
        self.slow()
        self.cell(f"{step}: the campaign goes on", [
            f"{m.name}: ending {ending(m)}, bases {sorted(base_names(m))}"
            if ending(m) or base_names(m) != want else "" for m in self.both()],
            f"both list {sorted(want)}")

    def month(self, gc):
        before = fixture.geo(self.host)["monthsPassed"]
        self.host.ok({"cmd": "set_geo_day", "day": 28, "hour": 12})
        deadline = time.time() + 60
        while fixture.geo(self.host)["monthsPassed"] == before and time.time() < deadline:
            geo.skip_ingame_time(self.host, self.client, minutes=60 * 24, speed_idx=5, real_timeout=30)
        self.slow()
        self.cell(f"{gc.name}: a month without a base", [
            "the month did not end" if fixture.geo(self.host)["monthsPassed"] != before + 1 else "",
            *(f"{m.name}: ending {ending(m)}" if ending(m) else "" for m in self.both()),
            f"money {wallets(self.host)} / {wallets(self.client)}" if wallets(self.host) != wallets(self.client) else ""],
            f"the month ended, the campaign goes on, money {wallets(self.host)}")
        fixture.assert_same_world(self.host, self.client, "after the month")

    def rejoin(self, port, mod):
        """The second player's game ends and a new one joins the running campaign."""
        host = self.host
        self.client.kill()
        assert wait_until(lambda: host.ok({"cmd": "coop_dialog_info"}).get("code") == WAIT_PLAYERS, 60), states(host)
        client = self.client = GameClient("client", None, make_user_dir("new_base_after_loss_rejoin", mods=[mod]))
        client.spawn()
        client.connect()
        assert wait_until(lambda: session.has_state(client, "MainMenuState"), 60), states(client)
        client.ok({"cmd": "join_tcp", "ip": "127.0.0.1", "port": str(port), "player": SEATS["client"]})

        def held():
            for m in self.both():
                if session.has_state(m, "Profile"):
                    m.cmd({"cmd": "profile_ok", "top": True})
            return (session.has_state(client, "CoopState") and not session.has_state(host, "Profile")
                    and host.ok({"cmd": "get_coop"}).get("resumeAck"))
        assert wait_until(held, 60, 0.2), (states(host), states(client))
        session.press_back_when_shown(host, "host RESUME", codes=(60, 62))
        assert wait_until(lambda: top(client) == "GeoscapeState", 30), states(client)
        self.slow()

    def others_take_the_rest(self, gc):
        """The host builds every base it can get, while this player has the partner's base open. The last place is kept
        for this player, and the host has no BUILD NEW BASE any more."""
        host = self.host
        self.open_bases(gc)
        host.ok({"cmd": "set_funds", "player": SEATS["host"], "value": 50000000})
        self.client.ok({"cmd": "set_funds", "player": SEATS["host"], "value": 50000000})
        more = [f"more{i}" for i in range(MAX_BASES - 1 - len(base_names(host)) - len(fixture.silent_players()))]
        spots = [(LAND_LON + 0.05 * x, LAND_LAT - 0.05 * y) for y in range(6, 12) for x in range(-4, 5)]  # north of SITES
        spots = [s for s in spots if host.ok({"cmd": "globe_point", "lon": s[0], "lat": s[1]})["land"]]
        for (lon, lat), name in zip(spots, more):
            host.ok({"cmd": "build_new_base", "lon": lon, "lat": lat, "name": name})
            assert wait_until(lambda: all(name in base_names(m) for m in self.both()), 15), (name, base_names(host))
        look = base_screen(gc)
        self.shot(gc, f"{gc.name}_others_took_the_rest")
        self.globe(gc)
        hosts = self.open_bases(host)
        self.globe(host)
        self.cell(f"{gc.name}: the host has {len(more) + 1} bases", [
            f"{len(base_names(host))} bases" if len(base_names(host)) != len(more) + 1 else "",
            f"buttons {sorted(look['buttons'])}" if look["buttons"] != PARTNER_MENU | {"newBase"} else "",
            f"the host still has {BUILD}" if "newBase" in hosts["buttons"] else ""],
            f"{BUILD} stays on the open screen, the host has none")

    def run(self, port, mod):
        host, client = self.both()
        self.slow()
        host.ok({"cmd": "discover_research", "topic": TOPIC})
        # Both start with the same money, and the base screens are asked whose money they show. The client gets the new
        # money and the topic with the host's world: set here too, a copy that is already on its way would undo it.
        host.ok({"cmd": "set_funds", "player": SEATS["host"], "value": 3000000})
        assert wait_until(lambda: wallets(client) == wallets(host), 30), ("setup", wallets(host), wallets(client))
        for gc in self.both():
            look = self.open_bases(gc)
            self.cell(f"{gc.name} start: BASES", [
                f"{look}" if look["base"] != FIRST[gc.name] or look["buttons"] != OWN_MENU[gc.name] else ""],
                "own base " + (f"with {BUILD}" if "newBase" in look["buttons"] else f"without {BUILD}, its research is missing"))
            self.look_at_partner(gc, FIRST[self.other(gc).name], "start")

        self.lose_to_missiles(host, FIRST["host"])
        self.goes_on("host lost its base", {FIRST["client"]})
        there = self.opens(host, {FIRST["client"]}, "lost")
        if there:
            self.no_money(host)
            session.save_and_resume(host, client, SAVE, port)
            self.slow()
            there = self.opens(host, {FIRST["client"]}, "resumed")
        self.builds(host, there)
        self.after(host)

        self.lose_in_battle(client, FIRST["client"])
        self.goes_on("client lost its base", {NEW["host"]})
        there = self.opens(client, {NEW["host"]}, "lost")
        if there:
            self.month(client)
            self.rejoin(port, mod)
            client = self.client
            there = self.opens(client, {NEW["host"]}, "rejoined")
            self.others_take_the_rest(client)
            there = self.opens(client, base_names(host), "one place free")
            self.no_money(client)
        self.builds(client, there)
        self.after(client)


def make_mod(root):
    mod = loss.make_mod(root)
    with open(os.path.join(mod, "Ruleset", "new_base.rul"), "w", encoding="utf-8") as f:
        f.write(f"newBaseUnlockResearch: {TOPIC}\n")
    return mod


def main():
    shots = sys.argv[sys.argv.index("--shots") + 1] if "--shots" in sys.argv else None
    root = tempfile.mkdtemp(prefix="coop_new_base_mod_")
    session.HOST_LON, session.HOST_LAT = LAND_LON + 0.06, LAND_LAT + 0.03  # away from the second player's base
    failed = ["stopped"]
    t0 = time.time()
    try:
        mod = make_mod(root)
        js = fixture.bring_up("new_base_after_loss", PORTS, mods=[mod])
        test = Test(js.host, js.client, shots)
        try:
            fixture.assert_fresh_named_world(js.host, js.client)
            test.run(RESUME_KEY, mod)
            failed = test.failed
        except (AssertionError, TimeoutError, RuntimeError) as exc:
            failed = test.failed + ["stopped"]
            print(f"FAIL stopped: {type(exc).__name__}: {exc}", flush=True)
        finally:
            js.client = test.client
            js.shutdown()
    finally:
        shutil.rmtree(root, ignore_errors=True)
    print(f"{time.time() - t0:.1f} s")
    if failed:
        print(f"FAILED: {failed}")
        sys.exit(1)
    print("PASS a player who lost the last own base builds a new one from the partner's base screen")


if __name__ == "__main__":
    main()
