"""test_save_upgrade_messages.py: every warning, error and summary line of the save upgrade comes from the language files.

One game at the main menu, language German, no second player. Its one mod gives German texts to four of the messages.

  MESSAGE <case>  a save that brings up one message (or two), run through the real upgrade (upgrade_run). The game must name
                  each message by its language key, and the text it shows must be that key's text with the names and numbers in it.
  SUMMARY <case>  an old save that is upgraded. The summary must hold exactly these lines, in this order, each as a language key
                  with its names and numbers, and the text it shows must be that key's text.
  KEYS            every message the upgrade code names is in both English files, and the cases above bring up every one but those
                  in NOT_REACHED.
  WINDOW          what a German player reads in the four windows: the warning window, the window after a failed write, the window
                  for a save that cannot be upgraded, and the list of the summary window.

Run: python tools/coop_test/test_save_upgrade_messages.py      exit 0 iff every row passes, else 2
"""
import base64
import glob
import os
import re
import shutil
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures"))

import yaml

import session
import synth
import test_save_upgrade_flow as flow
from harness import GameClient, make_user_dir

P = "STR_SAVE_UPGRADE_"
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
# an error of the game itself, not of a save; a Shared save, which is current at the format it has
NOT_REACHED = {P + "ERR_UNEXPECTED", P + "ERR_CHECK", P + "SUMMARY_SHARED"}
GERMAN = {P + "WARN_BASES": "Achtung: {0} Basen", P + "ERR_WRITE": "Nicht geschrieben: {0}",
          P + "ERR_SAME_NAME": "Zweimal der Name {0}", P + "SUMMARY_MERGED": "Basen des Mitspielers: {0}"}
FAILS = []


def cell(label, ok, seen=None):
    print(("PASS " if ok else "FAIL ") + label + ("" if ok else f" (seen: {str(seen)[:600]})"), flush=True)
    if not ok:
        FAILS.append(label)


def language(name):
    with open(os.path.join(ROOT, "bin", "common", "Language", name + ".yml"), encoding="utf-8") as f:
        return yaml.safe_load(f)[name]


def save(folder, name, stream, change=None):
    """Write a two-document save, after change(header, body)."""
    if change:
        stream = changed(stream, change)
    with open(os.path.join(folder, name), "w", encoding="utf-8") as f:
        f.write(stream)


def in_world(change):
    """A change to the other player's world inside a host save."""
    def host(_header, body):
        entry = body["coopClientSaves"][0]
        stream = changed(base64.b64decode(entry["blob"]).decode("utf-8"), change)
        entry["blob"] = base64.b64encode(stream.encode("utf-8")).decode("ascii")
    return host


def drop(key):
    return lambda _header, body: body.pop(key)


def put(**values):
    return lambda _header, body: body.update(values)


def head(**values):
    return lambda header, _body: header.update(values)


def many_bases(_header, body):
    body["bases"] += [{"name": f"Base {i}", "lon": 0.1 * i, "lat": 0.3} for i in range(7)]


def no_host_base(_header, body):
    body["deadSoldiers"] = body["bases"][0]["soldiers"]  # holds the link that marks an old co-op save
    body["bases"] = []


def same_bases(_header, body):
    """The host file holds the other player's world: its bases, soldiers and all."""
    world = list(yaml.safe_load_all(base64.b64decode(body["coopClientSaves"][0]["blob"]).decode("utf-8")))[1]
    body["bases"] = world["bases"]


def alien_host(body_change=None):
    def change(header, body):
        body["coop_gamemode"] = 3
        if body_change:
            body_change(header, body)
    return change


SAVE_ID = object()
NAMES = {"hostName": "HostGuy", "clientName": "Carol"}
PAIR = dict(NAMES, client="client.sav")


def cases():
    """(case, host save, change to it, change to the other player's file or None, inputs, [(key, names and numbers)])"""
    dual, dual_mirrorless = synth.dual_host(), synth.dual_client()
    seq, pvp, old_pvp = synth.embed_sequence_host(), synth.pvp_embed_host(), synth.pvp_dual_host()

    def twin(_header, body):
        body["bases"][0]["soldiers"][0].update(name="Bravo", coopname="Bravo")

    def later(hour, day=1):
        return lambda header, _body: header["time"].update(hour=hour, day=day)
    return [
        ("no save", synth.malformed(), None, None, {}, [("ERR_UNREADABLE",)]),
        ("newer save", synth.future(), None, None, {}, [("FUTURE", "99")]),
        ("unknown format", synth.current(), head(saveSchema=0), None, {}, [("ERR_NO_PATH", "0")]),
        ("no upgrade needed", synth.current(), None, None, {}, [("ERR_NOT_NEEDED",)]),
        ("other file is no save", dual, None, synth.malformed(), PAIR, [("ERR_OTHER_UNREADABLE",)]),
        ("other file is gone", dual, None, None, dict(NAMES, client="gone.sav"), [("ERR_OTHER_UNREADABLE",)]),
        ("no base", dual, no_host_base, dual_mirrorless, PAIR, [("ERR_NO_BASES",)]),
        ("no own name", dual, None, dual_mirrorless, dict(PAIR, hostName=""), [("ERR_HOST_NAME",)]),
        ("no other name", dual, None, dual_mirrorless, dict(PAIR, clientName=""), [("NEED_OTHER_NAME",)]),
        ("bad other name", dual, None, dual_mirrorless, dict(PAIR, clientName="Ca/rol"), [("ERR_OTHER_NAME", "Ca/rol")]),
        ("same name typed", dual, None, dual_mirrorless, dict(PAIR, clientName="HostGuy"), [("ERR_SAME_NAME", "HostGuy")]),
        ("no other file", dual, None, None, dict(NAMES, skip=True), [("ERR_OTHER_SAVE_MISSING",)]),
        ("other game mode", dual, None, synth.dual_client_mode2(), PAIR, [("ERR_MODE",)]),
        ("PvP without the other file", old_pvp, None, None, dict(NAMES, skip=True), [("WARN_NO_OTHER_WORLD",)]),
        ("other mods", dual, lambda h, b: h.update(mods=["xcom1 ver: 1.0", "more ver: 2"]), dual_mirrorless, PAIR, [("WARN_MODS",)]),
        ("days apart", dual, later(12, 9), dual_mirrorless, PAIR, [("WARN_DAYS_APART",)]),
        ("hours apart", dual, later(18), dual_mirrorless, PAIR, [("WARN_HOURS_APART",)]),
        ("two of one name", dual, twin, dual_mirrorless, PAIR, [("WARN_SOLDIER_NAMES", "Bravo")]),
        ("other player's battle", seq, put(coop_save_owner_player_id=1, battleGame={"turn": 1}), None, {}, [("PARTNER_BATTLE",)]),
        ("other player's mission", seq, same_bases, None, {}, [("PARTNER_MISSION",)]),
        ("roster without a name", seq, head(coopPlayers=["HostGuy", ""]), None, {}, [("ERR_PLAYER_NAMES",)]),
        ("roster with one name twice", seq, head(coopPlayers=["Bob", "Bob"]), None, {}, [("ERR_SAME_NAME", "Bob")]),
        ("no base at all", seq, lambda h, b: (b.update(bases=[]), in_world(put(bases=[]))(h, b)), None, {}, [("ERR_NO_BASES",)]),
        ("nine bases", seq, many_bases, None, {}, [("WARN_BASES", "9")]),
        ("no own money", seq, drop("funds"), None, {}, [("ERR_HOST_FUNDS",)]),
        ("no money of the other", seq, in_world(drop("funds")), None, {}, [("ERR_OTHER_FUNDS", "Bob")]),
        ("a world is missing", seq, head(coopPlayers=["HostGuy", "Bob", "Carol"]), None, {}, [("ERR_OTHER_WORLD_MISSING",)]),
        ("PvP roster of one", pvp, head(coopPlayers=["HostGuy"]), None, {}, [("ERR_PLAYER_NAMES",)]),
        ("PvP one name twice", pvp, head(coopPlayers=["Bob", "Bob"]), None, {}, [("ERR_SAME_NAME", "Bob")]),
        ("PvP no base", pvp, put(bases=[]), None, {}, [("ERR_XCOM_NO_BASE",)]),
        ("PvP too many worlds", pvp, alien_host(lambda h, b: b["coopClientSaves"].append(dict(b["coopClientSaves"][0]))), None, {},
         [("ERR_TOO_MANY_WORLDS",)]),
        ("PvP X-COM world missing", pvp, alien_host(lambda h, b: b.update(monthsPassed=5, coopClientSaves=[])), None, {},
         [("ERR_XCOM_WORLD_MISSING",)]),
        ("PvP X-COM without a base", pvp, alien_host(in_world(put(bases=[]))), None, {}, [("ERR_XCOM_NO_BASE",)]),
        ("write fails", seq, None, None, {}, [("ERR_WRITE", "case_upgraded.sav")]),
    ]


def changed(stream, change):
    """a two-document save after change(header, body)"""
    header, body = yaml.safe_load_all(stream)
    change(header, body)
    return yaml.safe_dump(header, sort_keys=False) + "---\n" + yaml.safe_dump(body, sort_keys=False)


def summaries():
    """(case, host save, the other player's file or None, inputs, [(key, names and numbers)] before the two lines on the files).
    SAVE_ID stands for the number the upgrade gives the campaign."""
    def linked_host(_header, body):
        base = body["bases"][0]
        base["soldiers"].append({"type": "STR_SOLDIER", "id": 99, "name": "Carol", "coopname": "Carol", "coop": 1, "coopbase": 4501})
        base["crafts"] = [{"type": "STR_SKYRANGER", "id": 1, "coopItems": {"STR_RIFLE": 1}, "coopDestUfoId": 7}]
        body["ufos"] = [{"type": "STR_SMALL_SCOUT", "id": 5, "coopUfoId": 77}]

    def linked_client(_header, body):
        body["bases"][0]["crafts"] = [{"type": "STR_SKYRANGER", "id": 1, "dest": {"type": "STR_UFO", "id": 5}}]
        body["ufos"] = [{"type": "STR_SMALL_SCOUT", "id": 5}]
        body["deadSoldiers"] = [{"type": "STR_SOLDIER", "id": 22, "name": "Zed"}]

    def stationed_host(header, body):
        many_bases(header, body)
        in_world(lambda _h, world: world["bases"][0].update(coopbaseid=200))(header, body)
        body["bases"][0]["coopbaseid"] = 100
        body["bases"][0]["soldiers"][1]["coopbase"] = 200
        body["bases"][0]["soldiers"].append({"type": "STR_SOLDIER", "id": 99, "name": "Carol", "coop": 1})

    def aliens(_header, body):
        body.update(alienMissions=[{"id": 1}], ufos=[{"id": 1}, {"id": 2}], missionSites=[{"id": 1}, {"id": 2}, {"id": 3}],
                    alienBases=[{"id": 1}, {"id": 2}, {"id": 3}, {"id": 4}])

    def before_first_base(_header, body):
        body.update(monthsPassed=-1)
        body.pop("coopClientSaves")
    first = [("SUMMARY_SAVE_ID", SAVE_ID), ("SUMMARY_PLAYERS", "HostGuy", "Carol")]
    links = [("SUMMARY_LINKS",), ("SUMMARY_LINKS_SOLDIERS", "1")]
    no_more_links = [("SUMMARY_LINKS_ITEMS", "0"), ("SUMMARY_LINKS_CRAFT", "0"), ("SUMMARY_LINKS_UFOS", "0")]
    merged = [("SUMMARY_MERGED", "1"), ("SUMMARY_OWNERS",), ("SUMMARY_MONEY",)]
    pvp, pvp_aliens = synth.pvp_embed_host(), lambda change: changed(synth.pvp_embed_host(), alien_host(change))
    return [
        ("two files of the first format", changed(synth.dual_host(), linked_host), changed(synth.dual_client(), linked_client), PAIR,
         first + [("SUMMARY_GAME_MODE", "1"), ("SUMMARY_SEPARATE",), ("SUMMARY_PLAYER", "HostGuy", "1", "2"), ("SUMMARY_COPIES", "1"),
                  ("SUMMARY_PLAYER", "Carol", "1", "1")] + links +
         [("SUMMARY_LINKS_ITEMS", "1"), ("SUMMARY_LINKS_CRAFT", "1"), ("SUMMARY_LINKS_UFOS", "1"), ("SUMMARY_SAME_UFO", "5")] +
         merged + [("SUMMARY_CRAFT_HOME", "1"), ("SUMMARY_CRAFT_NUMBERS", "1"), ("SUMMARY_MEMORIAL", "1")]),
        ("in a battle", synth.dual_host_battle(), synth.dual_client_battle(), PAIR,
         first + [("SUMMARY_GAME_MODE", "1"), ("SUMMARY_SEPARATE",), ("SUMMARY_PLAYER", "HostGuy", "1", "2"),
                  ("SUMMARY_BATTLE_KEPT",), ("SUMMARY_BATTLE_COPY", "1"), ("SUMMARY_PLAYER", "Carol", "1", "1")] +
         links + no_more_links + merged),
        ("no links", synth.embed_host(), None, {"hostName": "HostGuy"},
         [first[0], ("SUMMARY_PLAYERS", "HostGuy", "Bob"), ("SUMMARY_GAME_MODE", "1"), ("SUMMARY_SEPARATE",),
          ("SUMMARY_PLAYER", "HostGuy", "1", "2"), ("SUMMARY_PLAYER", "Bob", "1", "1"), ("SUMMARY_NO_LINKS",)] + merged),
        ("second format", changed(synth.embed_sequence_host(), stationed_host), None, {},
         merged + [("SUMMARY_BATTLE_SOLDIERS", "1"), ("SUMMARY_STATIONED", "1"), ("WARN_BASES", "9")]),
        ("PvP fresh start", synth.pvp_dual_host(), None, dict(NAMES, skip=True),
         first + [("SUMMARY_GAME_MODE", "2"), ("SUMMARY_SEPARATE",), ("SUMMARY_PLAYER", "HostGuy", "1", "2"), ("REJOIN_FRESH",)] +
         links + no_more_links + [("SUMMARY_ONE_WORLD",), ("SUMMARY_XCOM_BASES", "HostGuy", "1")]),
        ("PvP, the host is X-COM", pvp, None, {},
         [("SUMMARY_ONE_WORLD",), ("SUMMARY_XCOM_BASES", "HostGuy", "1"), ("SUMMARY_ALIEN_WORLD", "1")]),
        ("PvP, the host is the aliens", pvp_aliens(aliens), None, {},
         [("SUMMARY_ONE_WORLD",), ("SUMMARY_XCOM_BASES", "Bob", "1"), ("SUMMARY_ALIEN_WORLD", "1"),
          ("SUMMARY_ALIENS_KEPT", "1", "2", "3", "4")]),
        ("PvP, X-COM's world has aliens", pvp_aliens(lambda h, b: (aliens(h, b), in_world(aliens)(h, b))), None, {},
         [("SUMMARY_ONE_WORLD",), ("SUMMARY_XCOM_BASES", "Bob", "1"), ("SUMMARY_ALIEN_WORLD", "1"), ("SUMMARY_HELD_MISSIONS",),
          ("SUMMARY_HELD_UFOS",), ("SUMMARY_HELD_SITES",), ("SUMMARY_HELD_BASES",), ("SUMMARY_ALIENS_KEPT", "0", "0", "0", "0")]),
        ("PvP before the first base", pvp_aliens(before_first_base), None, {},
         [("SUMMARY_ONE_WORLD",), ("SUMMARY_FIRST_BASE",), ("SUMMARY_ALIEN_BASES", "1")]),
    ]


def code_keys():
    """every key the upgrade code names"""
    keys = set()
    for path in glob.glob(os.path.join(ROOT, "src", "Savegame", "Upgrade", "*.cpp")):
        with open(path, encoding="utf-8") as f:
            keys |= set(re.findall(r'"(STR_SAVE_UPGRADE_\w+)"', f.read()))
    return keys


def shown_text(english, german, name, args):
    text = GERMAN.get(P + name) or german.get(P + name) or english.get(P + name) or "no text"
    for i, a in enumerate(args):
        text = text.replace("{%d}" % i, a)
    return text


def summary_lines(gc, folder, english, german):
    """the SUMMARY rows; returns the keys they brought up"""
    reached = set()
    for case, host, other, inputs, want in summaries():
        shutil.rmtree(folder)
        os.makedirs(folder)
        save(folder, "case.sav", host)
        if other:
            save(folder, "client.sav", other)
        r = gc.ok(dict(inputs, cmd="upgrade_run", host="case.sav"))
        up = os.path.join(folder, "case_upgraded.sav")
        save_id = None
        if os.path.exists(up):
            with open(up, encoding="utf-8") as f:
                save_id = str(list(yaml.safe_load_all(f))[1].get("saveID"))
        want = [(k, *(save_id if a is SAVE_ID else a for a in args))
                for k, *args in want + [("BACKUP_LABEL", "case_upgraded.sav"), ("ORIGINAL_UNTOUCHED",)]]
        keys, texts = r.get("report") or [], r.get("reportTexts") or []
        got = [(k, *args) for k, args in zip(keys, r.get("reportArgs") or [])]
        reached |= set(keys)
        cell(f"SUMMARY {case}", r.get("success") is True and got == [(P + k, *args) for k, *args in want] and
             texts == [shown_text(english, german, k, args) for k, *args in want], [r.get("errors"), got or keys, texts])
    return reached


def messages(gc, folder, english, german):
    reached = summary_lines(gc, folder, english, german)
    for case, host, change, other, inputs, want in cases():
        shutil.rmtree(folder)
        os.makedirs(folder)
        save(folder, "case.sav", host, change)
        if other:
            save(folder, "client.sav", other)
        if case == "write fails":
            os.makedirs(os.path.join(folder, "case_upgraded.sav.upgrade_tmp"))
        r = gc.ok(dict(inputs, cmd="upgrade_run", host="case.sav"))
        got = (r.get("errors") or []) + (r.get("warnings") or [])
        texts = (r.get("errorTexts") or []) + (r.get("warningTexts") or [])
        shown = [shown_text(english, german, name, args) for name, *args in want]
        reached |= set(got)
        cell(f"MESSAGE {case}", got == [P + w[0] for w in want] and texts == shown and "{" not in "".join(texts), [got, texts])
    keys = code_keys()
    messages_named = {k for k in keys if re.match(P + "(ERR|WARN|SUMMARY)_", k)}
    british = language("en-GB")
    cell("KEYS in the English files", messages_named and all(k in english and k in british for k in keys),
         sorted(k for k in keys if k not in english or k not in british) or "no key in the code")
    cell("KEYS all brought up", messages_named and messages_named - reached == NOT_REACHED, sorted(messages_named - reached))


def windows(gc, folder, caption):
    def start(name):
        gc.ok({"cmd": "load_save_menu", "file": name})
        gc.wait_for("upgrade dialog", lambda: session.top_state(gc) == "SaveUpgradeDialogState", timeout=30, interval=0.1)
        return flow.after_click(gc, caption("CONFIRM_BTN"), was="SaveUpgradeDialogState")

    shutil.rmtree(folder)
    os.makedirs(folder)
    save(folder, "nine.sav", synth.embed_sequence_host(), many_bases)
    save(folder, "twice.sav", synth.embed_sequence_host(), head(coopPlayers=["Bob", "Bob"]))
    os.makedirs(os.path.join(folder, "nine_upgraded.sav.upgrade_tmp"))
    top, shown = start("nine.sav")
    cell("WINDOW warning", top == "SaveUpgradeMessageState" and shown["texts"] == [caption("WARN_INTRO"), "Achtung: 9 Basen"],
         [top, shown])
    flow.click(gc, caption("CONTINUE_ANYWAY"))
    gc.wait_for("the window after the warning", lambda: caption("CONTINUE_ANYWAY") not in flow.window(gc)["buttons"], timeout=30,
                interval=0.1)
    top, shown = session.top_state(gc), flow.window(gc)
    cell("WINDOW failed write", top == "SaveUpgradeMessageState" and shown["texts"] == [
        caption("FAILED"), "Nicht geschrieben: nine_upgraded.sav\n" + caption("ORIGINAL_UNTOUCHED")], [top, shown])
    while session.top_state(gc) != "MainMenuState":
        gc.ok({"cmd": "pop_state"})
    top, shown = start("twice.sav")
    cell("WINDOW blocked", top == "SaveUpgradeMessageState" and shown["texts"] == [caption("BLOCKED"), "Zweimal der Name Bob"],
         [top, shown])
    while session.top_state(gc) != "MainMenuState":
        gc.ok({"cmd": "pop_state"})
    save(folder, "good.sav", synth.embed_sequence_host())
    top, shown = start("good.sav")
    rows = [w["rows"] for w in gc.ok({"cmd": "list_widgets"})["widgets"] if w.get("rows")]
    cell("WINDOW summary", top == "SaveUpgradeSummaryState" and rows == [[
        ["Basen des Mitspielers: 1"], [caption("SUMMARY_OWNERS")], [caption("SUMMARY_MONEY")],
        [caption("BACKUP_LABEL").replace("{0}", "good_upgraded.sav")], [caption("ORIGINAL_UNTOUCHED")]]], [top, rows])


def german_mod(folder):
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "metadata.yml"), "w", encoding="utf-8") as f:
        f.write('name: "Upgrade texts"\nversion: "1.0"\nid: upgrade-texts\nmaster: xcom1\n')
    with open(os.path.join(folder, "upgrade_texts.rul"), "w", encoding="utf-8") as f:
        yaml.safe_dump({"extraStrings": [{"type": "de", "strings": GERMAN}]}, f)
    return folder


def main():
    t0 = time.time()
    mod = german_mod(os.path.join(make_user_dir("upgrade_messages_mod"), "upgrade-texts"))
    d = make_user_dir("upgrade_messages", mods=[mod], options={"language": "de"})
    folder = os.path.join(d, "xcom1")
    english, german = language("en-US"), language("de")
    gc = GameClient("host", None, d)
    try:
        gc.spawn()
        gc.connect()
        gc.wait_for("main menu", lambda: session.top_state(gc) == "MainMenuState", timeout=60, interval=0.1)
        messages(gc, folder, english, german)
        windows(gc, folder, lambda name: shown_text(english, german, name, []))
    finally:
        gc.shutdown()
    print(f"{'FAIL' if FAILS else 'PASS'} test_save_upgrade_messages: {len(FAILS)} failed {FAILS}, {time.time() - t0:.1f} s", flush=True)
    return 2 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
