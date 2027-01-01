"""test_save_many_players.py: a campaign with more than two players is saved at a format number of its own (5), so that a
build for two players refuses it with a text instead of waiting for the third player forever.

ONE game, no partner. For each kind of campaign a save with two players is loaded and saved again, then the same save with
one and two more names in its list of players:
  shared, separate, pvp   two players: the format of the campaign's kind (2, 3, 4), as before. Three and four players: 5,
                          with every name in the file. That file is no newer and no older save for this build, it loads, and
                          saved once more it is the same file but for its random seed and the time
  older_build             the file with three players and the next format number: refused with the text that names the number.
                          A build for two players reads a file at format 5 with this same check

Exit 0 only when every row passes, 2 when a row fails."""

import json
import os
import re
import shutil
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir, shutdown_clients  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
TWO = {"shared": 2, "separate": 3, "pvp": 4}
MANY = 5
FIXTURES = {"shared": "auto_end_crash.sav", "separate": "separate_host_autosave.asav", "pvp": "pvp_xcom_host_geoscape.sav"}
NAMES = ["HostPlayer", "ClientPlayer", "Player3", "Player4"]


class Saves:
    def __init__(self, gc):
        self.gc, self.folder = gc, os.path.join(gc.user_dir, "xcom1")
        os.makedirs(self.folder, exist_ok=True)

    def path(self, file):
        return os.path.join(self.folder, file)

    def text(self, file):
        with open(self.path(file), encoding="utf-8", errors="replace", newline="") as f:
            return f.read()

    def write(self, file, text):
        with open(self.path(file), "w", encoding="utf-8", newline="") as f:
            f.write(text)

    def stamp(self, file):
        return int(re.search(r"(?m)^saveSchema: (\d+)", self.text(file)).group(1))

    def names(self, file):
        block = re.search(r"(?m)^coopPlayers:\r?\n((?:  - .*\r?\n)+)", self.text(file)).group(1)
        return [line.strip()[2:] for line in block.splitlines()]

    def resave(self, file, new):
        self.gc.ok({"cmd": "load_save", "file": file})
        self.gc.ok({"cmd": "save_game", "file": new})

    def kind(self, file):
        return self.gc.ok({"cmd": "upgrade_detect", "file": file})


def two_player_save(saves, kind):
    """A save of this kind with two players, at the format this build writes."""
    shutil.copyfile(os.path.join(HERE, "fixtures", FIXTURES[kind]), saves.path(kind + "_old.sav"))
    source = kind + "_old.sav"
    if saves.kind(source)["needsUpgrade"]:
        done = saves.gc.ok({"cmd": "upgrade_run", "host": source})
        assert done.get("success"), done
        source = kind + "_old_upgraded.sav"
    saves.resave(source, kind + "_2.sav")
    return kind + "_2.sav"


def same_but_random(a, b):
    """The lines that differ, without the random seed."""
    a, b = a.splitlines(), b.splitlines()
    if len(a) != len(b):
        return ["%d lines and %d lines" % (len(a), len(b))]
    return ["%s | %s" % (x, y) for x, y in zip(a, b) if x != y and not x.startswith("rng:")][:3]


def row_kind(saves, kind, record, fails):
    two = two_player_save(saves, kind)
    record["2"] = saves.stamp(two)
    if saves.names(two) != NAMES[:2] or saves.stamp(two) != TWO[kind]:
        fails.append("two players: format %s with %s, right is %s" % (saves.stamp(two), saves.names(two), TWO[kind]))
    for players in (3, 4):
        named, new = "%s_%d_named.sav" % (kind, players), "%s_%d.sav" % (kind, players)
        more = "".join("  - %s\n" % name for name in NAMES[2:players])
        saves.write(named, re.sub(r"(  - ClientPlayer\r?\n)", lambda m: m.group(1) + more, saves.text(two), count=1))
        saves.resave(named, new)
        record[str(players)] = saves.stamp(new)
        if saves.names(new) != NAMES[:players]:
            fails.append("%d players: the file names %s" % (players, saves.names(new)))
        if saves.stamp(new) != MANY:
            fails.append("%d players: saved at format %s, a build for two players would open it" % (players, saves.stamp(new)))
            continue
        seen = saves.kind(new)
        if seen["kind"] != "current" or seen["needsUpgrade"]:
            fails.append("%d players: this build takes its own save for %s" % (players, seen))
        saves.resave(new, "again.sav")
        differs = same_but_random(saves.text(new), saves.text("again.sav"))
        if differs:
            fails.append("%d players: loaded and saved again it differs: %s" % (players, differs))


def row_older_build(saves, record, fails):
    three = saves.text("shared_3.sav")
    saves.write("next.sav", re.sub(r"(?m)^saveSchema: \d+", "saveSchema: %d" % (MANY + 1), three))
    seen, loaded = saves.kind("next.sav"), saves.gc.ok({"cmd": "load_raw", "file": "next.sav"})
    record.update(kind=seen["kind"], text=loaded.get("message"))
    if seen["kind"] != "unknown_future" or "save schema %d" % (MANY + 1) not in str(loaded.get("message")):
        fails.append("a newer format is not refused with its text: %s, %s" % (seen, loaded))


def main():
    gc = GameClient("solo", None, make_user_dir("many_players"))
    wrong = []
    try:
        saves = Saves(gc)
        gc.spawn()
        gc.connect()
        for name in list(TWO) + ["older_build"]:
            record, fails, t0 = {}, [], time.time()
            try:
                if name in TWO:
                    row_kind(saves, name, record, fails)
                else:
                    row_older_build(saves, record, fails)
            except Exception as e:  # noqa: BLE001 - one row must not hide the others
                fails.append("%s: %s" % (type(e).__name__, e))
            print("EVIDENCE %s %s" % (name, json.dumps(record)), flush=True)
            print("%s %s (%.1f s)%s" % ("FAIL" if fails else "PASS", name, time.time() - t0,
                                        "".join("\n     " + f for f in fails)), flush=True)
            wrong += [name] * bool(fails)
    finally:
        shutdown_clients(gc)
    print("RESULT: %s" % ("FAIL " + " ".join(wrong) if wrong else "PASS"))
    return 2 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
