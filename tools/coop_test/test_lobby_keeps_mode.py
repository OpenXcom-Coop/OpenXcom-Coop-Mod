"""The only guest leaves the lobby of a campaign and comes back: the mode of the game and the sides stay as they were.

Each row is one campaign: Shared, Separate, and Separate with the guest or with the host as the aliens. The guest leaves
the lobby of the NEW campaign and comes back, the campaign starts and is saved, and the guest leaves the lobby of the SAVE
and comes back. At each step the host keeps the mode, the sides and the teams in its list, and after START and
after RESUME both machines are on the globe with the same mode and sides. Over TCP and over UDP.

usage: test_lobby_keeps_mode.py [tcp|udp] [row ...]  rows: shared separate separate-guest separate-host
exit 0 only when every row passes"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party
import session

SILENT_SKIP = "tests what the lobby keeps when its only guest leaves"
SAVE = "keepsmode.sav"
ROWS = {"shared": ("shared", {}), "separate": ("separate", {}),
        "separate-guest": ("separate", {1: "Alien"}), "separate-host": ("separate", {0: "Alien"})}


class Bad(Exception):
    """The game did something else than the row wants."""


def mode(gc):
    s = gc.ok({"cmd": "coop_sides"})
    return {"mode": s["sessionGamemode"], "sides": s["sessionSides"][:2]}


def teams(p):
    ls = p.host.ok({"cmd": "lobby_state"})
    return {name: (ls.get("playerTeams") or [""] * 4)[row] for row, name in enumerate(ls.get("players") or [])}


def guest_returns(p, where):
    """Returns the mode that both machines have with the guest back in the lobby."""
    host, guest = p.host, p.seat(1)
    before, listed = mode(host), teams(p)
    if mode(guest) != before:
        raise Bad("%s: the host has %s, the guest %s" % (where, before, mode(guest)))
    guest.ok({"cmd": "disconnect_to_menu"})
    host.wait_for("the lobby without the guest", lambda: len(host.cmd({"cmd": "lobby_state"}).get("players") or "xx") == 1 or None,
                  timeout=20)
    end = time.time() + 1.5
    while time.time() < end:
        if mode(host)["mode"] != before["mode"]:
            raise Bad("%s: the host has the mode %s after the guest has left, before %s" % (where, mode(host), before))
        time.sleep(0.05)
    guest.wait_for("the main menu", lambda: (session.top_state(guest) == "MainMenuState" and not guest.cmd(
        {"cmd": "get_state"}).get("mainMenuInitPending")) or None)
    p.join(1)
    try:
        host.wait_for("the same mode and teams as before", lambda: (
            mode(host) == before and mode(guest) == before and teams(p) == listed) or None, timeout=5)
    except TimeoutError:
        raise Bad("%s: before %s %s, with the guest back the host has %s %s, the guest %s" % (
            where, before, listed, mode(host), teams(p), mode(guest)))
    return before


def on_the_globe(p, want, where):
    for gc in p.all:
        s = gc.ok({"cmd": "coop_sides"})
        got = {"mode": s["gamemode"], "sides": s["sides"][:2]}
        if got != want or session.top_state(gc) != "GeoscapeState":
            raise Bad("%s: %s has %s on %s, the lobby had %s" % (where, gc.name, got, session.states_stripped(gc), want))


def row(p, kind, aliens):
    p.teams = {}
    p.lobby(kind, teams=aliens)
    new = guest_returns(p, "the new campaign")
    p.ready()
    p.press_start()
    p.place_bases(kind)
    p.begin()
    p.slow_clock()
    on_the_globe(p, new, "after START")
    p.host.ok({"cmd": "save_game", "file": SAVE})
    to_menu(p)
    p.open_save(SAVE)
    p.join(1)
    saved = guest_returns(p, "the save")
    if saved != new:
        raise Bad("the lobby of the save has %s, the new campaign had %s" % (saved, new))
    p.ready()
    p.press_resume()
    on_the_globe(p, saved, "after RESUME")


def to_menu(p):
    for gc in p.clients + [p.host]:
        gc.cmd({"cmd": "disconnect_to_menu"})
    for gc in p.all:
        gc.wait_for("the main menu", lambda gc=gc: (session.top_state(gc) == "MainMenuState" and not gc.cmd(
            {"cmd": "get_state"}).get("mainMenuInitPending")) or None)


def main(names):
    transports = [name for name in names if name in ("tcp", "udp")] or ["tcp", "udp"]
    names = [name for name in names if name in ROWS] or list(ROWS)
    wrong = []
    for transport in transports:
        with party.Party("keepsmode", players=2, transport=transport) as p:
            for name in names:
                t0, why = time.time(), ""
                try:
                    row(p, *ROWS[name])
                except Exception as e:  # noqa: BLE001 - one broken row does not hide the others
                    why = "%s%s" % ("" if isinstance(e, Bad) else type(e).__name__ + ": ", str(e)[:900])
                    wrong.append(transport + "." + name)
                print("%s %s %s (%.1f s)%s" % ("FAIL" if why else "PASS", transport, name, time.time() - t0, why and ": " + why),
                      flush=True)
                to_menu(p)
    print("RESULT: %s" % ("FAIL " + " ".join(wrong) if wrong else "PASS"), flush=True)
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
