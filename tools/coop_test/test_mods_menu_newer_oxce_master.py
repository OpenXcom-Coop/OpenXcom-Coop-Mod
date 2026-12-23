"""Mods menu: a base game that asks for a newer OXCE than this engine can be enabled, with the warning.

X-Piratez asks for OXCE 8.7 and this engine is older. Startup already loads such a base game (it skips the
version check for base games), but picking it in the Mods menu's Base game dropdown opened the warning
"This mod requires OXCE v... to run correctly. Enable this mod?" with only a Cancel button.

One instance, no coop. Two test base games sit in the user mods folder, not active:
  Coop_OtherEngineMaster_Test  asks for an engine other than OXCE.
  Coop_NewerOxceMaster_Test    asks for OXCE 99.0.

  loading_letters        On the main menu the game loads the letters of its loading screen 20000 times. OK in the Mods menu loads
                         them for the reload, and the game ended there now and then (exit code 3): the test server's thread
                         had left an error text that SDL shares between the threads, and the load failed for it.
  other_engine_refused   Main menu > Mods, pick Coop_OtherEngineMaster_Test. The warning shows Cancel and no Yes
                         (unchanged). Cancel puts the dropdown back on xcom1, still the only active base game.
  newer_oxce_offers_yes  Pick Coop_NewerOxceMaster_Test. The warning names v99.0, asks "Enable this mod anyway?"
                         and shows Yes and Cancel.
  yes_enables            Click Yes. The dropdown shows the test base game and it is the only active base game.
  ok_reloads             Click OK. The game reloads to the main menu with the test base game loaded.

Before the fixes loading_letters ends the game, newer_oxce_offers_yes fails (no Yes button), and the rows after them do not run.

EVIDENCE then PASS / FAIL per row; ONE run; exit 0 only if all pass, else 2.
Run:  py -3 tools/coop_test/test_mods_menu_newer_oxce_master.py
"""

import os
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness  # noqa: E402
import session  # noqa: E402

MODS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mods")
OTHER_ENGINE = "Coop_OtherEngineMaster_Test"
NEWER_OXCE = "Coop_NewerOxceMaster_Test"
STOCK = "xcom1"
LETTER_LOADS = 20000   # about 1 load in 1000 failed: many more than that, in under 2 s


class RowFailed(Exception):
    pass


def top(gc):
    st = session.states(gc)
    return st[-1].split("::")[-1] if st else ""


def wait_top(gc, name, timeout=30):
    gc.wait_for(f"{name} on top", lambda: top(gc) == name or None, timeout=timeout, interval=0.05)


def buttons(gc):
    """{caption: visible} for every TextButton of the top state, plus every Text caption joined."""
    widgets = gc.ok({"cmd": "list_widgets"})["widgets"]
    tbs = {str(w.get("text")): bool(w.get("visible"))
           for w in widgets if str(w.get("type", "")).endswith("::TextButton")}
    texts = " | ".join(str(w.get("text")) for w in widgets
                       if str(w.get("type", "")).endswith("::Text") and w.get("text"))
    return tbs, texts


def visible_caption(tbs, word):
    return any(word in caption.lower() and vis for caption, vis in tbs.items())


def menu(gc, **extra):
    return gc.ok(dict({"cmd": "mods_menu"}, **extra))


def check(row, cond, why):
    if not cond:
        raise RowFailed(f"{row}: {why}")


def pick_and_read(gc, mod_id):
    """Pick `mod_id` in the dropdown, wait for the warning to finish opening, return its buttons and text."""
    menu(gc, pick=mod_id)
    wait_top(gc, "ModConfirmExtendedState")
    # the warning is a popup window: its buttons stay hidden while it opens, and Cancel is there in every case
    ready = session.wait_widget_ready(gc, "cancel")
    tbs, texts = buttons(gc)
    return tbs, texts, ready


def run(gc, results):
    wait_top(gc, "MainMenuState", timeout=120)
    row = "loading_letters"
    r = gc.ok({"cmd": "load_pictures", "times": LETTER_LOADS})
    print(f"EVIDENCE {row}: loaded={r['loaded']} failed={r['failed']} error={r['error']!r}", flush=True)
    check(row, r["loaded"] == LETTER_LOADS and r["failed"] == 0, f"{r['failed']} of {LETTER_LOADS} loads failed: {r['error']}")
    results.append((row, None))

    session.click_widget_ready(gc, "mods")
    wait_top(gc, "ModListState")
    m = menu(gc)
    listed = {e["id"]: e for e in m["masters"]}
    print(f"EVIDENCE mods_menu: masters={[(e['id'], e['engineOk'], e['requiredEngine'], e['requiredVersion']) for e in m['masters']]} "
          f"selected={m['selected']} activeMasters={m['activeMasters']} loadedMaster={m['loadedMaster']}", flush=True)
    check("setup", OTHER_ENGINE in listed and NEWER_OXCE in listed,
          f"the test base games are not in the dropdown: {sorted(listed)}")
    check("setup", m["selected"] == STOCK and m["activeMasters"] == [STOCK],
          f"the menu did not open on {STOCK}: selected={m['selected']} active={m['activeMasters']}")

    row = "other_engine_refused"
    tbs, texts, ready = pick_and_read(gc, OTHER_ENGINE)
    print(f"EVIDENCE {row}: buttons={tbs} text={texts!r} cancelReadyS={ready}", flush=True)
    check(row, visible_caption(tbs, "cancel"), "no visible Cancel button")
    check(row, not visible_caption(tbs, "yes"), "a Yes button is visible for a base game that asks for another engine")
    session.click_widget_ready(gc, "cancel")
    wait_top(gc, "ModListState")
    m = menu(gc)
    print(f"EVIDENCE {row}: after Cancel selected={m['selected']} activeMasters={m['activeMasters']}", flush=True)
    check(row, m["selected"] == STOCK and m["activeMasters"] == [STOCK],
          f"Cancel did not keep {STOCK}: selected={m['selected']} active={m['activeMasters']}")
    results.append((row, None))

    row = "newer_oxce_offers_yes"
    tbs, texts, ready = pick_and_read(gc, NEWER_OXCE)
    print(f"EVIDENCE {row}: buttons={tbs} text={texts!r} cancelReadyS={ready}", flush=True)
    check(row, "v99.0" in texts, "the warning does not name the required version v99.0")
    check(row, "Enable this mod anyway?" in texts, "the warning does not ask \"Enable this mod anyway?\"")
    check(row, visible_caption(tbs, "cancel"), "no visible Cancel button")
    check(row, visible_caption(tbs, "yes"), "no visible Yes button")
    results.append((row, None))

    row = "yes_enables"
    session.click_widget_ready(gc, "yes")
    wait_top(gc, "ModListState")
    m = menu(gc)
    print(f"EVIDENCE {row}: selected={m['selected']} activeMasters={m['activeMasters']}", flush=True)
    check(row, m["selected"] == NEWER_OXCE and m["activeMasters"] == [NEWER_OXCE],
          f"the test base game is not the active one: selected={m['selected']} active={m['activeMasters']}")
    results.append((row, None))

    row = "ok_reloads"
    session.click_widget_ready(gc, "ok")
    wait_top(gc, "MainMenuState", timeout=120)
    m = menu(gc)
    print(f"EVIDENCE {row}: loadedMaster={m['loadedMaster']} activeMasters={m['activeMasters']}", flush=True)
    check(row, m["loadedMaster"] == NEWER_OXCE,
          f"the game did not reload with the test base game: loadedMaster={m['loadedMaster']}")
    results.append((row, None))


def main():
    user = harness.make_user_dir("mods_menu_newer_oxce")
    # installed but not active, the way a player drops a mod folder into mods/
    for mod in (OTHER_ENGINE, NEWER_OXCE):
        shutil.copytree(os.path.join(MODS, mod), os.path.join(user, "mods", mod))
    port = int(os.environ.get("OXC_TEST_PORT", "0")) or 47995
    gc = harness.GameClient("mods_menu_host", port, user)
    try:
        gc.spawn()
        gc.connect()
    except BaseException:
        harness.shutdown_clients(gc)
        raise
    results = []
    try:
        run(gc, results)
    except RowFailed as e:
        results.append((str(e).split(":", 1)[0], str(e).split(": ", 1)[1]))
    except Exception as e:  # noqa: BLE001
        try:
            where = top(gc)
        except Exception as probe:  # noqa: BLE001
            where = f"unknown ({type(probe).__name__})"
            try:
                gc.proc.wait(10)  # a game that ends takes a moment to write its crash files
            except subprocess.TimeoutExpired:
                pass
        results.append(("error", f"{type(e).__name__}: {e} (top={where}, exit code {gc.proc.poll()})"))
    failed = 0
    for name, problem in results:
        if problem:
            failed += 1
            print(f"FAIL {name}: {problem}", flush=True)
        else:
            print(f"PASS {name}", flush=True)
    if len(results) < 5 and not failed:
        failed += 1
        print("FAIL incomplete: not every row ran", flush=True)
    harness.shutdown_clients(gc)  # after the rows: it raises when the game has ended by itself
    sys.exit(0 if failed == 0 else 2)


if __name__ == "__main__":
    main()
