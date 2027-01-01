"""Every player has a side of its own, X-COM or the aliens, and old saves keep the sides they had.

The side of a player used to follow from the game mode alone: 2 = the host plays X-COM and the other player the aliens,
3 = the other way round, 4 = both play the aliens. The game now keeps one side per seat. The list is only written and
sent when it differs from what the mode says, so two-player saves and messages stay as they are.

  old_saves   saves of an older version with game mode 1, 2, 3 and 4 (campaigns and custom battles): every answer of
              coop_sides equals the one the game gave before it kept a list (table TODAY, recorded with that build),
              once as the machine that has just loaded the save and once after START HOST. The side of each seat is
              the one that the mode stands for.
  no_new_key  the campaigns of old_saves, saved again: no list of sides in the file.
  four_seats  a campaign save with four players and a list of sides, 2 against 2, once with the host on X-COM and once on
              the aliens: each seat has its own side after the load and after START HOST, and the file saved from it
              holds the same list.
  wrong_list  a list that does not fit the game mode is not used: the sides follow the mode.
  messages    the message that carries the mode: a list in it reaches the session and goes out again unchanged; a
              message without one, or with the list that the mode stands for, goes out without one; the next message
              without a list clears the one before.

Run:  python tools/coop_test/test_side_per_seat.py            (add --record to print the table of the build in use)
Exit 0 = pass; 2 = failure.
"""

import os
import pprint
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir

HERE = os.path.dirname(os.path.abspath(__file__))
FIX = os.path.join(HERE, "fixtures")
MODES = ("gamemode", "sessionGamemode", "worldGamemode")
FLAGS = ("pvp", "hostPlaysAliens", "playsAliens", "peerPlaysAliens", "oneWorld", "separateCampaign", "separateEconomy",
         "separateSingleWorld")
X, A = "xcom", "alien"
# save -> (upgrade it first, the side of each of the four seats)
OLD = {
    "embed_host.sav": (True, [X, X, X, X]),
    "pvp_xcom_host_geoscape.sav": (True, [X, A, A, A]),
    "pvp_alien_host_geoscape.sav": (True, [A, X, X, X]),
    "custom_battle.sav": (False, [X, X, X, X]),
    "gm2_custom_battle.sav": (False, [X, A, A, A]),
    "gm3_custom_battle.sav": (False, [A, X, X, X]),
    "gm4_custom_battle.sav": (False, [A, A, A, A]),
}
# save -> when -> (game mode of the world in hand, of the session, of the save), the answers that are true, seats
TODAY = {
    "embed_host.sav": {
        "loaded": ((1, 1, 1), "separateCampaign separateEconomy separateSingleWorld",
                   [("HostPlayer", False), ("Bob", False)]),
        "hosted": ((1, 1, 1), "separateCampaign separateEconomy separateSingleWorld",
                   [("HostPlayer", False), ("Bob", False)]),
    },
    "pvp_xcom_host_geoscape.sav": {
        "loaded": ((2, 2, 2), "pvp playsAliens oneWorld separateCampaign separateSingleWorld",
                   [("HostPlayer", False), ("ClientPlayer", True)]),
        "hosted": ((2, 2, 2), "pvp peerPlaysAliens oneWorld separateCampaign separateSingleWorld",
                   [("HostPlayer", False), ("ClientPlayer", True)]),
    },
    "pvp_alien_host_geoscape.sav": {
        "loaded": ((3, 3, 3), "pvp hostPlaysAliens peerPlaysAliens oneWorld separateCampaign separateSingleWorld",
                   [("HostPlayer", True), ("ClientPlayer", False)]),
        "hosted": ((3, 3, 3), "pvp hostPlaysAliens playsAliens oneWorld separateCampaign separateSingleWorld",
                   [("HostPlayer", True), ("ClientPlayer", False)]),
    },
    "custom_battle.sav": {
        "loaded": ((1, 1, 1), "",
                   []),
    },
    "gm2_custom_battle.sav": {
        "loaded": ((2, 2, 2), "pvp playsAliens oneWorld",
                   []),
    },
    "gm3_custom_battle.sav": {
        "loaded": ((3, 3, 3), "pvp hostPlaysAliens peerPlaysAliens oneWorld",
                   []),
    },
    "gm4_custom_battle.sav": {
        "loaded": ((4, 4, 4), "",
                   []),
    },
}

fails = []


def check(name, bad):
    print(f"{'PASS' if not bad else 'FAIL'} {name}{': ' + '; '.join(bad) if bad else ''}", flush=True)
    fails.extend(f"{name}: {b}" for b in bad)


def stack(gc):
    return [s.replace("class OpenXcom::", "") for s in gc.cmd({"cmd": "get_state"}).get("states") or []]


def load(gc, name):
    """The load menu's own path. Returns the screens once the host window or the loaded battle is there."""
    gc.ok({"cmd": "load_save_menu", "file": name})

    def there():
        s = stack(gc)
        for bad in ("ErrorMessageState", "SaveUpgradeDialogState"):
            assert bad not in s, f"{name}: {s}"
        return s if s and s[-1] in ("HostMenu", "BattlescapeState") else None
    return gc.wait_for(f"{name} loaded", there, timeout=60, interval=0.1)


def to_menu(gc):
    gc.ok({"cmd": "disconnect_to_menu"})
    gc.wait_for("the main menu", lambda: "MainMenuState" in stack(gc) or None, timeout=30, interval=0.1)


def start_host(gc):
    gc.ok({"cmd": "host_menu_host", "visibility": 0, "server": "Sides", "port": "0", "player": "HostPlayer"})
    gc.wait_for("the server", lambda: gc.cmd({"cmd": "get_coop"}).get("localSeat") == 0 or None, timeout=20, interval=0.1)


def sides(gc):
    return gc.ok({"cmd": "coop_sides"})


def answers(s):
    return (tuple(s.get(k) for k in MODES), " ".join(k for k in FLAGS if s.get(k)),
            [(r["name"], r["playsAliens"]) for r in s.get("seats") or []])


def body(text):
    return text.replace("\r\n", "\n")


def save_now(gc, name):
    """Saves the world in hand and returns the file's text."""
    gc.ok({"cmd": "save_game", "file": name})
    path = os.path.join(gc.user_dir, "xcom1", name)
    with open(path, encoding="utf-8", errors="replace") as f:
        return body(f.read())


def four_players(text, names, mode, want):
    """The save `text` with four players, game mode `mode` and the list `want`."""
    text = body(text)
    text, n = re.subn(r"^coopPlayers:.*(?:\n  - .*)*", "coopPlayers: [" + ", ".join(names) + "]", text, count=1, flags=re.M)
    assert n == 1, "no coopPlayers in the save's header"
    text, n = re.subn(r"^coop_gamemode: \d+", f"coop_gamemode: {mode}\ncoopSides: [" + ", ".join(want) + "]", text,
                      count=1, flags=re.M)
    assert n == 1, "no coop_gamemode in the save's body"
    return text


def list_in(text):
    """The list of sides in a save, None without one."""
    m = re.search(r"^coopSides:(.*(?:\n  - .*)*)", body(text), flags=re.M)
    return None if not m else re.findall(r"\w+", m.group(1))


def main():
    record = "--record" in sys.argv
    folder = make_user_dir("side_per_seat", saves=[os.path.join(FIX, n) for n in OLD])
    gc = GameClient("host", 1, folder)
    table = {}
    campaigns = {}
    try:
        gc.spawn()
        gc.connect()
        for name, (upgrade, want) in OLD.items():
            file = name
            if upgrade:
                r = gc.ok({"cmd": "upgrade_run", "host": name, "hostName": "HostPlayer"})
                assert r.get("success"), f"{name}: {r}"
                file = name[:-4] + "_upgraded.sav"
            top = load(gc, file)[-1]
            loaded = sides(gc)
            row = {"loaded": answers(loaded)}
            bad = []
            if top == "HostMenu":
                start_host(gc)
                hosted = sides(gc)
                row["hosted"] = answers(hosted)
                if not record and hosted.get("sides") != want:
                    bad.append(f"sides after START HOST {hosted.get('sides')}, want {want}")
            table[name] = row
            if not record:
                for when, today in TODAY[name].items():
                    if row.get(when) != today:
                        bad.append(f"{when}: {row.get(when)}, was {today}")
                if loaded.get("sides") != want:
                    bad.append(f"sides {loaded.get('sides')}, want {want}")
                check(f"old_saves {name}", bad)
                if upgrade:
                    text = save_now(gc, "again.sav")
                    check(f"no_new_key {name}", [] if list_in(text) is None else [f"coopSides {list_in(text)}"])
                    campaigns[name] = file
            to_menu(gc)
        if record:
            print("TODAY = " + pprint.pformat(table, width=118, sort_dicts=False))
            return

        source = campaigns["pvp_xcom_host_geoscape.sav"]
        with open(os.path.join(folder, "xcom1", source), encoding="utf-8", errors="replace") as f:
            two = f.read()
        names = ["HostPlayer", "ClientPlayer", "ThirdPlayer", "FourthPlayer"]
        for mode, want in ((2, [X, A, X, A]), (3, [A, X, A, X])):
            file = f"four_{mode}.sav"
            with open(os.path.join(folder, "xcom1", file), "w", encoding="utf-8", newline="\n") as f:
                f.write(four_players(two, names, mode, want))
            load(gc, file)
            bad = []
            for when in ("loaded", "hosted"):
                if when == "hosted":
                    start_host(gc)
                s = sides(gc)
                got = (s.get("gamemode"), s.get("sides"), s.get("sessionSides"),
                       [(r["name"], r["playsAliens"]) for r in s.get("seats") or []])
                need = (mode, want, want, [(n, side == A) for n, side in zip(names, want)])
                if got != need:
                    bad.append(f"{when}: {got}, want {need}")
            text = save_now(gc, "again.sav")
            if list_in(text) != want:
                bad.append(f"the new file's list is {list_in(text)}, want {want}")
            check(f"four_seats mode {mode}", bad)
            to_menu(gc)

        with open(os.path.join(folder, "xcom1", "wrong.sav"), "w", encoding="utf-8", newline="\n") as f:
            f.write(four_players(two, names, 2, [A, X, X, X]))
        load(gc, "wrong.sav")
        s = sides(gc)
        check("wrong_list", [] if s.get("sides") == [X, A, A, A] else [f"sides {s.get('sides')}"])
        to_menu(gc)

        def message(sent):
            r = gc.ok({"cmd": "coop_sides_message", "message": sent})
            return r["message"], r["sessionSides"]
        bad = []
        for sent, want_out, want_sides in (
                ({"gamemode": 2}, {"gamemode": 2}, [X, A, A, A]),
                ({"gamemode": 2, "sides": [X, A, X, A]}, {"gamemode": 2, "sides": [X, A, X, A]}, [X, A, X, A]),
                ({"gamemode": 2}, {"gamemode": 2}, [X, A, A, A]),
                ({"gamemode": 2, "sides": [X, A, X]}, {"gamemode": 2, "sides": [X, A, X]}, [X, A, X, ""]),
                ({"gamemode": 2, "sides": [X, A]}, {"gamemode": 2}, [X, A, A, A]),
                ({"gamemode": 3, "sides": [A, X, A]}, {"gamemode": 3, "sides": [A, X, A]}, [A, X, A, ""]),
                ({"gamemode": 3}, {"gamemode": 3}, [A, X, X, X]),
                ({"gamemode": 4, "sides": [A, A, A]}, {"gamemode": 4}, [A, A, A, A]),
                ({"gamemode": 3, "sides": [X, A, X]}, {"gamemode": 3}, [A, X, X, X]),
                ({"gamemode": 1}, {"gamemode": 1}, [X, X, X, X])):
            got = message(sent)
            if got != (want_out, want_sides):
                bad.append(f"{sent} gave {got}, want {(want_out, want_sides)}")
        check("messages", bad)
    finally:
        gc.shutdown()
    print(f"\ntest_side_per_seat: {'PASS' if not fails else 'FAIL'}")
    for f in fails:
        print("  " + f)
    sys.exit(2 if fails else 0)


if __name__ == "__main__":
    main()
