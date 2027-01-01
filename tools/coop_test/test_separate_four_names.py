"""Separate campaign: a player list of four in two games.

Two games run. The host's campaign lists two more players (campaign_roster), who have no game. Their first bases are put
into the host's world by hand (add_base).

  waits     the host's window names every player without a base and has no BEGIN, until the last of the four has a base.
            With two players it names the other one. The client, whose base is there, reads the same names. After the last
            base it reads that the host has to press BEGIN.
  money     after BEGIN every one of the four has a fourth of the starting money, less the costs of the own base.
  transfer  the list of bases that a transfer can go to has the name of the player for each base of another player. The
            own base has none, and with two players the list has the two columns of the original game.

Exit 0 = every check passed. Any other rc is a failure.

Run:  python tools/coop_test/test_separate_four_names.py
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import geo  # noqa: E402
import session  # noqa: E402
from harness import GameClient, make_user_dir  # noqa: E402

SILENT_SKIP = "gives the campaign its own list of four players and checks the windows and wallets of exactly these four"

PLAYERS = ["HostPlayer", "ClientPlayer", "Cara", "Dave"]
HOST_AT, CLIENT_AT = (4.45, -0.70), (1.70, -0.60)
ADDED = {"Cara": ("CaraBase", 4.90, -0.55, 31003), "Dave": ("DaveBase", 2.40, -0.55, 31004)}
OWN_SECOND = ("HostSecond", 1.75, -0.50, 31005)
FAILS = []


def check(name, ok, detail=""):
    print(f"{'PASS' if ok else 'FAIL'} {name}{'' if ok else ': ' + str(detail)}", flush=True)
    if not ok:
        FAILS.append(name)


def window(gc):
    return gc.cmd({"cmd": "coop_dialog_info"})


def add_base(games, base, lon, lat, key, owner):
    for gc in games:
        gc.ok({"cmd": "add_base", "name": base, "lon": lon, "lat": lat, "coopbaseid": key, "ownerPlayerName": owner,
               "facilities": [{"type": "STR_ACCESS_LIFT", "x": 2, "y": 2}]})


def flat(title):
    return " ".join((title or "").split())


def waits(host, client):
    host.ok({"cmd": "open_new_game", "mode": "coop"})
    host.wait_for("difficulty", lambda: session.has_state(host, "NewGameState"))
    host.ok({"cmd": "newgame_ok"})
    host.wait_for("the host window", lambda: session.has_state(host, "HostMenu"))
    host.ok({"cmd": "host_tcp", "server": "TestSrv", "port": "47960", "player": "HostPlayer", "campaign": True})
    host.wait_for("the host listens", lambda: host.cmd({"cmd": "get_coop"}).get("onConnect") == 1 or None, timeout=30)
    client.ok({"cmd": "join_tcp", "ip": "127.0.0.1", "port": "47960", "player": "ClientPlayer", "campaign": True})
    for gc in (host, client):
        gc.wait_for("the join popup", lambda gc=gc: session.has_state(gc, "Profile"), timeout=60)
        gc.ok({"cmd": "profile_ok"})
    host.wait_for("START", lambda: host.cmd({"cmd": "lobby_state"}).get("startEligible") or None)
    session.start_campaign_via_button(host)
    host.wait_for("the host's first base", lambda: session.has_state(host, "BuildNewBaseState"))
    host.ok({"cmd": "place_first_base", "lon": HOST_AT[0], "lat": HOST_AT[1], "name": "HostBase"})
    host.wait_for("the waiting window", lambda: window(host).get("code") == 60 or None, timeout=60)
    two = window(host)
    check("waits: with two players it names the other one", two["title"] == "Waiting for ClientPlayer\nto place a base..." and
          not two["backVisible"], two)

    host.ok({"cmd": "campaign_roster", "names": PLAYERS})

    def says(names, what, gc=host, code=60):
        def right():
            w = window(gc)
            return w if w.get("code") == code and names in flat(w.get("title")) and not w["backVisible"] else None
        try:
            w = gc.wait_for(what, right, timeout=5, interval=0.2)
        except TimeoutError:
            w = None
        check("waits: " + what, w is not None, window(gc))
    says("Waiting for ClientPlayer, Cara and Dave to place", "it names the three players without a base")
    client.wait_for("the client's first base", lambda: session.has_state(client, "BuildNewBaseState"), timeout=60)
    client.ok({"cmd": "place_first_base", "lon": CLIENT_AT[0], "lat": CLIENT_AT[1], "name": "ClientBase"})
    host.wait_for("the client's base in the host's world", lambda: any(
        b["ownerPlayerName"] == "ClientPlayer" for b in host.cmd({"cmd": "geo_state"}).get("bases", [])) or None, timeout=120)
    says("Waiting for Cara and Dave to place", "it names the two without a base, and there is no BEGIN")
    says("Waiting for Cara and Dave to place", "the client reads the same two names", client, 65)
    add_base([host], *ADDED["Cara"], "Cara")
    says("Waiting for Dave to place", "it names the last one, and there is no BEGIN")
    says("Waiting for Dave to place", "the client reads the same name", client, 65)
    add_base([host], *ADDED["Dave"], "Dave")
    host.wait_for("BEGIN", lambda: window(host).get("backVisible") or None, timeout=20)
    done = window(host)
    check("waits: BEGIN comes with the last base", done["title"] == "All bases placed." and done["backText"] == "BEGIN", done)
    says("Waiting for HostPlayer to press BEGIN", "then the client waits for the host's BEGIN", client, 65)
    session.press_back_when_shown(host, "BEGIN", codes=(60,))
    for gc in (host, client):
        gc.wait_for("the globe", lambda gc=gc: "GeoscapeState" in geo.top_state(gc) or None, timeout=90)
    geo.slow_clock(host, client)


def money(host, client):
    start = host.ok({"cmd": "month_report"})["countryFunding"]        # a new game starts with one month of it
    owned = dict(zip(PLAYERS, ("HostBase", "ClientBase", "CaraBase", "DaveBase")))
    want = {}
    for name, base in owned.items():
        r = host.ok({"cmd": "base_report", "base": base})
        want[name] = (start - (r["monthlyMaintenance"] - r["personnelMaintenance"])) // len(PLAYERS)
    for gc in (host, client):
        got = gc.ok({"cmd": "month_report"})["playerFunds"]
        check(f"money: a fourth of the starting money each, in the world of {gc.name}", got == want, f"want {want}, got {got}")


def bases_to_go_to(gc, base):
    session.click_widget_ready(gc, "BASES")
    gc.wait_for("the base", lambda: "BasescapeState" in geo.top_state(gc) or None, timeout=20)
    session.click_widget_ready(gc, "TRANSFER")
    gc.wait_for("the list of bases", lambda: "TransferBaseState" in geo.top_state(gc) or None, timeout=20)
    rows = {r[0]: [c.lstrip("\x01") for c in r[1:]] for one in gc.ok({"cmd": "top_lists"})["lists"] for r in one["rows"]}
    gc.ok({"cmd": "close_screens"})
    return rows


def transfer(host, client):
    add_base([host, client], *OWN_SECOND, "HostPlayer")
    for gc, own in ((host, "HostBase"), (client, "ClientBase")):
        rows = bases_to_go_to(gc, own)
        want = {"HostBase": "HostPlayer", "HostSecond": "HostPlayer", "ClientBase": "ClientPlayer", "CaraBase": "Cara",
                "DaveBase": "Dave"}
        me = PLAYERS[0] if gc is host else PLAYERS[1]
        want = {b: "" if o == me else o for b, o in want.items() if b != own}
        got = {b: next((p for p in PLAYERS if p in cells), "") for b, cells in rows.items()}
        check(f"transfer: the list of {gc.name} names the owners", got == want, rows)
        check(f"transfer: the list of {gc.name} has the areas too", all(cells[-1] for cells in rows.values()), rows)
    host.ok({"cmd": "campaign_roster", "names": PLAYERS[:2]})
    rows = bases_to_go_to(host, "HostBase")
    check("transfer: with two players the list has names and areas only", rows and all(
        len(cells) == 1 for cells in rows.values()), rows)


def main():
    host = GameClient("host", None, make_user_dir("sep4names_host"))
    client = GameClient("client", None, make_user_dir("sep4names_client"))
    try:
        for gc in (host, client):
            gc.spawn()
        for gc in (host, client):
            gc.connect()
        waits(host, client)
        money(host, client)
        transfer(host, client)
    finally:
        host.shutdown()
        client.shutdown()
    print("FAILED: %d check(s)" % len(FAILS) if FAILS else "PASS test_separate_four_names")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
