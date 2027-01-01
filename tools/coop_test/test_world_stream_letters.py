#!/usr/bin/env python
"""test_world_stream_letters.py: the second player receives exactly the text the host sends, also when a letter of
several bytes lies on the border between two pieces.

The host sends a campaign, and the battle at a mission start, as text in pieces of 48 KB. A name may hold letters of two
to four bytes. A piece that ended inside one lost that letter and the character after it: the second player joined with a
damaged name (or not at all, when that character was the line break), and a battle did not match its checksum, so the
mission started for nobody.

Fixture: fixtures/auto_end_crash.sav, a SHARED save whose Skyranger flies to a crashed UFO, here moved next to it. One
soldier's name gets the letter twice, once where the border falls in the campaign's text and once where it falls in the
battle's. Text in the save's user notes moves the name there.

Boots:
  measure                   the plain name; where it starts in the campaign's text and in the battle's.
  two_bytes, three_bytes, four_bytes   the border falls inside a letter of that length in both texts.
Cells per boot (`measure` runs them too, without the border check):
  join    the host's text has a letter across byte 49,152 (else the boot is a setup failure); the text the client stored
          is the same; every soldier has the same name on both machines.
  battle  the same two checks for the battle's text; both machines are in the battle; no "sha MISMATCH" in the client's
          log.
Prints one PASS or FAIL line per cell. ONE run, no skip path; exit 0 only when every cell passes.

Run:  python tools/coop_test/test_world_stream_letters.py
"""

import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir, shutdown_clients
import session
from session import battle_state

SILENT_SKIP = "tests how one player joins the host's lobby"

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURE = os.path.join(HERE, "fixtures", "auto_end_crash.sav")
PORT = "47945"                      # this file's lobby key (unique in tools/coop_test)
HOST_LABEL, CLIENT_LABEL = 49695, 49696
BORDER = 48 * 1024                  # connectionTCP::loopData's piece size
NAME = "Shay Weiss"                 # the soldier whose name starts about 600 bytes before the border in both texts
HEAD, TAIL = "Ren", " Weiss"         # with the tail a lost character is never the line break, so a failing join still ends
LETTERS = (("two_bytes", "\u00e9"), ("three_bytes", "\u674e"), ("four_bytes", "\U0001f600"))
CAMPAIGN_KEY, SENT_BATTLE_KEY, GOT_BATTLE_KEY = "authoritative_campaign_world", "battlehost", "coop_battle_handshake"
# the craft and its target in the fixture; the craft starts ten game steps from it
CRAFT = b"- lon: 0.6996639454965251\n        lat: -0.35406398079513796\n        id: 1\n        dest:"
NEAR = b"- lon: 0.7936998433161930\n        lat: -0.43829359678789213\n        id: 1\n        dest:"
LAND_S, BATTLE_S = 30, 30
results = []


def make_save(tag, name, notes):
    with open(FIXTURE, "rb") as f:
        text = f.read().replace(b"\r\n", b"\n")
    for old, new in ((b"name: " + NAME.encode(), b"name: " + name.encode("utf-8")),
                     (b"userNotes: []", b"userNotes:\n  - " + b"x" * notes), (CRAFT, NEAR)):
        if text.count(old) != 1:
            raise RuntimeError(f"fixture: {old!r} found {text.count(old)} times (want 1)")
        text = text.replace(old, new)
    folder = make_user_dir(f"letters_{tag}_save")
    path = os.path.join(folder, f"letters_{tag}.sav")
    with open(path, "wb") as f:
        f.write(text)
    return path


def stored(gc, key):
    """The text this machine holds under `key`, without its last line break (the pieces leave it out), or None."""
    if not gc.cmd({"cmd": "dump_coop_file", "key": key}).get("ok"):
        return None
    for folder, _, files in os.walk(gc.user_dir):
        if key in files:
            with open(os.path.join(folder, key), "rb") as f:
                return f.read().rstrip(b"\n")
    return None


def log_has(gc, literal):
    with open(os.path.join(gc.user_dir, "openxcom.log"), encoding="utf-8", errors="replace") as f:
        return any(literal in line for line in f)


def names(gc):
    return {s["id"]: s["name"] for b in gc.ok({"cmd": "get_soldiers"})["bases"] for s in b["soldiers"]}


def text_fails(sent, got, letter):
    if sent is None:
        return ["the host holds no text"]
    fails = []
    if letter:
        raw = letter.encode("utf-8")
        around = sent[BORDER - len(raw) + 1:BORDER + len(raw) - 1]
        if raw not in around:
            fails.append(f"setup: no {letter!a} across byte {BORDER}, the text there is {sent[BORDER - 12:BORDER + 12]!r}")
    if got is None:
        fails.append("the client kept no text")
    elif got != sent:
        at = next((i for i, (a, b) in enumerate(zip(sent, got)) if a != b), min(len(sent), len(got)))
        fails.append(f"sent {len(sent)} bytes, received {len(got)}, first difference at byte {at}: "
                     f"{sent[at - 8:at + 12]!r} became {got[at - 8:at + 12]!r}")
    return fails


def report(tag, cell, fails):
    results.append(not fails)
    print(f"PASS {tag} {cell}" if not fails else f"FAIL {tag} {cell}: " + "; ".join(fails), flush=True)


def boot(tag, name, notes, letter=None):
    """One join and one battle start. Returns the host's two texts."""
    save = make_save(tag, name, notes)
    host = GameClient("host", HOST_LABEL, make_user_dir(f"letters_{tag}_host", saves=[save]))
    client = GameClient("client", CLIENT_LABEL, make_user_dir(f"letters_{tag}_client"))
    try:
        for gc in (host, client):
            gc.spawn()
        for gc in (host, client):
            gc.connect()
        try:
            session.resume_campaign(host, client, os.path.basename(save), port=PORT)
        except TimeoutError as e:
            report(tag, "join", [f"the second player did not get into the campaign: {e}"])
            raise
        campaign = stored(host, CAMPAIGN_KEY)
        fails = text_fails(campaign, stored(client, CAMPAIGN_KEY), letter)
        hn, cn = names(host), names(client)
        if name not in hn.values():
            fails.append(f"setup: the host has no soldier named {name!a}")
        if hn != cn:
            fails.append("names differ: " + ascii({i: (hn[i], cn.get(i)) for i in hn if hn[i] != cn.get(i)}))
        report(tag, "join", fails)

        host.cmd({"cmd": "geo_set_speed", "idx": 2})
        host.wait_for("the craft at the crash site", lambda: session.has_state(host, "ConfirmLandingState")
                      or (host.cmd({"cmd": "geo_set_speed", "idx": 2}) and None), timeout=LAND_S, interval=0.25)
        host.ok({"cmd": "confirm_landing"})
        deadline = time.time() + BATTLE_S
        while (time.time() < deadline and not log_has(client, "battle blob sha MISMATCH")
               and not (battle_state(host).get("inBattle") and battle_state(client).get("inBattle"))):
            time.sleep(0.1)
        battle = stored(host, SENT_BATTLE_KEY)
        fails = text_fails(battle, stored(client, GOT_BATTLE_KEY), letter)
        if log_has(client, "battle blob sha MISMATCH"):
            fails.append("the client refused the battle: sha MISMATCH")
        in_battle = {gc.name: battle_state(gc).get("inBattle") for gc in (host, client)}
        if in_battle != {"host": True, "client": True}:
            fails.append(f"inBattle {in_battle} (want both)")
        report(tag, "battle", fails)
        return campaign, battle
    finally:
        shutdown_clients(host, client)


def name_start(text):
    at = [m.start(1) for m in re.finditer(rb"\n *name: (" + NAME.encode() + rb")\n", text or b"")]
    if len(at) != 1:
        raise RuntimeError(f"{NAME!r} is the name of {len(at)} soldiers in the host's text (want 1)")
    return at[0]


def main():
    t0, notes = time.time(), 50
    starts = [name_start(text) for text in boot("measure", NAME, notes)]
    first, second = max(starts), min(starts)     # the text whose name starts later meets the border earlier in the name
    apart = first - second
    print(f"the name starts at byte {starts[0]} of the campaign and {starts[1]} of the battle", flush=True)
    for tag, letter in LETTERS:
        size = len(letter.encode("utf-8"))
        inside = size // 2                       # the byte of the letter that is the first one after the border
        name = HEAD + letter + ("a" * (apart - size) + letter if apart else "") + TAIL
        more = BORDER - (first + len(HEAD) + inside)
        if more < 0 or 0 < apart < size:
            raise RuntimeError(f"name starts {starts}: no room to move them onto byte {BORDER}")
        boot(tag, name, notes + more, letter)
    print(f"\ntest_world_stream_letters: {sum(results)}/{len(results)} passed in {time.time() - t0:.1f}s", flush=True)
    return 0 if len(results) == 2 + 2 * len(LETTERS) and all(results) else 2


if __name__ == "__main__":
    sys.exit(main())
