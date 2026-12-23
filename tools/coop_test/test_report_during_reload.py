"""A report's corner notice and the screenshot mode while the game loads its data again (OK in the Mods menu).

A second thread deletes the fonts, the rules and the language and loads them again while the loading screen is up. A
notice that was made or clicked meanwhile, or the report form that the Screenshot key opens, asked for them, and the game
ended. Now nothing of the reports is made or drawn until the main menu is back, and it is shown there.

One instance and a local stand-in for the report relay. A generated mod with many texts makes the load last longer, as
big mods do. Every row picks the selected base game again in the Mods menu and clicks OK.

  bug_report_answer    The answer to a sent bug report arrives while the data loads: the notice "Bug report sent" is up
                       on the main menu.
  crash_report_answer  The same for a crash report that the game sends by itself.
  notice_clicked       A notice is up when OK is clicked, and its place is clicked while the data loads: no report window
                       opens, and the notice is up again on the main menu.
  screenshot_key       Screenshot mode is on and the Screenshot key is pressed while the data loads: nothing happens, and
                       the mode is still on afterwards, with its reminder. The key on the main menu then takes the
                       screenshot and opens the form with it.

Every row also proves from the game's log that its event came during the load. Before the fix every row ends the game.

EVIDENCE then PASS / FAIL per row; the row after a crash starts a new game. ONE run; exit 0 only if all pass, else 2.
Run:  py -3 tools/coop_test/test_report_during_reload.py
"""

import datetime
import os
import re
import shutil
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness  # noqa: E402
import session  # noqa: E402
import test_player_report_screenshot as tps  # noqa: E402
from report_relay_mock import MockRelay  # noqa: E402
from test_mods_menu_newer_oxce_master import STOCK, menu, top, wait_top  # noqa: E402

TEXTS = 600000
MOD = "Coop_ManyTexts_Test"
BUG_SENT = "Bug report sent"  # STR_COOP_FEEDBACK_NOTICE_SENT_BUG
CRASH_SENT = "Crash automatically reported to developers"  # STR_COOP_REPORT_NOTICE_CRASH_SENT
SCREEN = "push class OpenXcom::StartState"     # the loading screen is up
BEGUN = "Loading begins..."                    # the old fonts and rules are gone
STARTED = "OpenXcom started successfully!"     # everything is loaded, the main menu comes next


class RowFailed(Exception):
    pass


def need(cond, why):
    if not cond:
        raise RowFailed(why)


def many_texts_mod():
    d = os.path.join(harness.TEST_ROOT, "s%d_%s" % (harness.HARNESS_SLOT, MOD))
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(os.path.join(d, "Ruleset"))
    with open(os.path.join(d, "metadata.yml"), "w") as f:
        f.write(f"id: {MOD}\nname: Many texts\nversion: '1.0'\nauthor: coop harness\nmaster: xcom1\n")
    with open(os.path.join(d, "Ruleset", "texts.rul"), "w") as f:
        f.write("extraStrings:\n  - type: en-US\n    strings:\n")
        f.writelines(f"      STR_MANY_TEXTS_{i}: \"text {i}\"\n" for i in range(TEXTS))
    return d


class Log:
    """the lines the game logged since this was made: [(time in s, text)]"""

    def __init__(self, user, alive):
        self.path = os.path.join(user, "openxcom.log")
        self.alive = alive
        self.start = os.path.getsize(self.path)

    def lines(self):
        with open(self.path, "rb") as f:
            f.seek(self.start)
            text = f.read().decode("utf-8", "replace")
        out = []
        for m in re.finditer(r"^\[(\d\d-\d\d-\d{4}_\d\d-\d\d-\d\d\.\d{3})\]\t\[\w+\]\t(.*?)\r?$", text, re.M):
            out.append((datetime.datetime.strptime(m.group(1), "%d-%m-%Y_%H-%M-%S.%f").timestamp(), m.group(2)))
        return out

    def when(self, part):
        """the time of the first line that holds @a part, or None"""
        return next((t for t, text in self.lines() if part in text), None)

    def wait(self, part, timeout=60):
        t0 = time.time()
        while time.time() - t0 < timeout:
            t = self.when(part)
            if t is not None:
                return t
            need(self.alive(), f"the game ended before the log line {part!r}")
            time.sleep(0.01)
        raise RowFailed(f"the log has no line {part!r}")


class Game:
    def __init__(self, relay, mod):
        self.relay, self.mod, self.gc, self.user, self.boots = relay, mod, None, None, 0

    def alive(self):
        return self.gc is not None and self.gc.proc.poll() is None

    def boot(self):
        self.boots += 1
        self.user = harness.make_user_dir("report_during_reload", mods=[self.mod])
        self.gc = harness.GameClient("report_reload", 47996, self.user)
        self.gc.spawn()
        self.gc.connect()
        wait_top(self.gc, "MainMenuState", timeout=120)

    def open_mods(self):
        session.click_widget_ready(self.gc, "mods")
        wait_top(self.gc, "ModListState")
        menu(self.gc, pick=STOCK)

    def reload(self):
        """OK in the Mods menu -> the log from then on"""
        log = Log(self.user, self.alive)
        session.click_widget_ready(self.gc, "ok")
        return log

    def back(self, log, name="MainMenuState"):
        log.wait(STARTED)
        wait_top(self.gc, name, timeout=60)

    def notice(self):
        return self.gc.ok({"cmd": "report_state"})["notice"]


def answer_row(game, row, send, first_line, logged):
    game.relay.hold()
    before = game.relay.count()
    try:
        send()
        need(len(game.relay.wait(before + 1)) == before + 1, "the report was not sent")
        game.open_mods()
        log = game.reload()
        log.wait(BEGUN)
        answered = time.time()
    finally:
        game.relay.release()
    game.back(log)
    n = game.notice()
    shown = log.when(logged)
    print(f"EVIDENCE {row}: answered {log.when(STARTED) - answered:.3f} s before the end of the load, notice made "
          f"{(shown or 0) - log.when(STARTED):.3f} s after it, visible={n['visible']} lines={n['lines']}", flush=True)
    need(answered + 0.05 < log.when(STARTED), "the answer did not come during the load")
    need(shown is not None and shown >= log.when(STARTED), "the notice was made while the data loaded")
    need(n["visible"] and n["lines"][0] == first_line, f"the notice on the main menu is {n}")


def bug_report_answer(game, row):
    gc = game.gc

    def send():
        gc.ok({"cmd": "feedback_set", "kind": "bug", "description": "The radar shows two bases."})
        gc.ok({"cmd": "feedback_send", "kind": "bug"})
    answer_row(game, row, send, BUG_SENT, "[coop-report] notice bug")


def crash_report_answer(game, row):
    gc = game.gc
    zip_path = os.path.join(game.user, "crash-test.zip")
    with open(zip_path, "wb") as f:
        f.write(b"PK\x05\x06" + b"\0" * 18)

    def send():
        gc.ok({"cmd": "report_set_mode", "mode": 1})
        gc.ok({"cmd": "report_raise", "kind": "crash", "zipPath": zip_path})
    answer_row(game, row, send, CRASH_SENT, "[coop-report] notice crash")


def notice_clicked(game, row):
    gc = game.gc
    game.open_mods()
    gc.ok({"cmd": "report_notice", "kind": "crash", "outcome": "sent"})
    want = game.notice()["lines"]
    # the loading screen is as large as the window, so its pixels are window pixels
    gc.ok({"cmd": "inject_at_load", "events": [{"kind": "click", "x": 12, "y": 7}]})
    log = game.reload()
    game.back(log)
    n = game.notice()
    clicked = log.when("[test] input while the data loads")
    print(f"EVIDENCE {row}: clicked {log.when(STARTED) - clicked:.3f} s before the end of the load, window opened="
          f"{log.when('notice clicked') is not None}, visible={n['visible']} lines={n['lines']}", flush=True)
    need(log.when(SCREEN) < clicked < log.when(STARTED), "the click did not come during the load")
    need(log.when("notice clicked") is None, "the click opened the report window")
    need(n["visible"] and n["lines"] == want, f"the notice on the main menu is {n}")


def screenshot_key(game, row):
    gc = game.gc
    gc.ok({"cmd": "feedback_open", "kind": "bug"})
    tps.click_add(gc)
    wait_top(gc, "MainMenuState")
    need(tps.mode(gc).get("active"), "screenshot mode did not start")
    key = {"kind": "key", "key": tps.shot_key(gc, game.user)}
    gc.ok({"cmd": "inject_at_load", "events": [key]})
    game.open_mods()
    log = game.reload()
    game.back(log)
    pressed = log.when("[test] input while the data loads")
    gc.wait_for("the reminder", lambda: tps.mode(gc)["reminder"]["shown"] or None, timeout=10)
    early = log.when("[coop-feedback] screenshot of") is not None or log.when("push class OpenXcom::FeedbackState") is not None
    gc.ok(dict(key, cmd="inject_input"))
    tps.wait_form(gc)
    states = [s.split("::")[-1] for s in session.states(gc)]
    shots = [s["screen"] for s in tps.fs(gc)["shots"]]
    print(f"EVIDENCE {row}: pressed {log.when(STARTED) - pressed:.3f} s before the end of the load, acted on it={early}, "
          f"then on the main menu: screens={states} screenshots={shots}", flush=True)
    need(log.when(SCREEN) < pressed < log.when(STARTED), "the key did not come during the load")
    need(not early, "the key acted during the load")
    need(states == ["MainMenuState", "FeedbackState"] and shots == ["MainMenuState"], "the form came up without its screenshot")
    tps.escape_to(gc, "MainMenuState")


ROWS = (bug_report_answer, crash_report_answer, notice_clicked, screenshot_key)


def main():
    failed = 0
    mod = many_texts_mod()
    with MockRelay() as relay:
        os.environ["OXC_REPORT_URL"] = relay.url
        game = Game(relay, mod)
        for fn in ROWS:
            row = fn.__name__
            try:
                if not game.alive():
                    game.boot()
                fn(game, row)
                print(f"PASS {row}", flush=True)
            except Exception as e:  # noqa: BLE001 - every row gets its line, also after a crash
                failed += 1
                time.sleep(1)  # a game that ends takes a moment to write its crash files
                rc = game.gc.proc.poll() if game.gc else None
                print(f"FAIL {row}: {type(e).__name__}: {e}" + (f" (the game ended, exit code {rc:#x})" if rc is not None else ""),
                      flush=True)
                if game.alive():
                    game.gc.shutdown()
                game.gc = None
        if game.alive():
            harness.shutdown_clients(game.gc)
    shutil.rmtree(mod, ignore_errors=True)
    sys.exit(2 if failed else 0)


if __name__ == "__main__":
    main()
