"""Separate Campaign: losing bases in the one host-authoritative world.

The campaign is lost only when NO player has a base left. A player whose
last base falls stays in the campaign. A destroyed base belongs to its
owner; another player's base is never held until the HOST clicks OK.

A throwaway mod gives the Battleship a nuclear payload (missilePower < 0), the
vanilla full-destruction path, so a base is lost without a battle.

  1. HostBase falls (the host dismisses its own dialog): the client still has
     ClientBase, so the campaign continues on both machines.
  2. ClientBase falls: no base-destroyed dialog on the host, the base is gone on
     both without any host click, and the campaign ends in defeat on both
     machines (no base left). The host closes its own notice at once. The
     client's message stays up until the client's OK, and only then does the
     client's ending start (lose_last_base; test_shared_last_base_lost.py runs
     the same steps in a Shared campaign).

ClientBase cannot fall first here: the harness places both bases on the same
spot, and an arriving UFO then resolves to the first base there (HostBase).

Run:  py -3 tools/coop_test/test_separate_campaign_base_loss.py
"""

import os
import shutil
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import geo
import separate_campaign_fixture as fixture
import session

METADATA = """\
name: "Coop nuclear UFO test"
version: 1.0
description: "Test-only: the Battleship destroys a base with a nuclear payload."
author: coop harness

master: xcom1
"""

RULESET = """\
ufos:
  - type: STR_BATTLESHIP
    missilePower: -1
"""


def make_mod(root):
    mod = os.path.join(root, "Coop_Nuclear_UFO_Test")
    os.makedirs(os.path.join(mod, "Ruleset"))
    with open(os.path.join(mod, "metadata.yml"), "w", encoding="utf-8") as f:
        f.write(METADATA)
    with open(os.path.join(mod, "Ruleset", "nuclear_ufo.rul"), "w", encoding="utf-8") as f:
        f.write(RULESET)
    return mod


def states(gc):
    return gc.cmd({"cmd": "get_state"}).get("states", [])


# The campaign's end screens are never popped raw (a raw pop of the lose
# cutscene crashed the host at Game.cpp:209); drains stop at them.
END_SCREENS = ("CutsceneState", "StatisticsState")


def drain(gc, *keep):
    geo.drain_popups(gc, interest=geo.popup(*(END_SCREENS + keep)))


def base_names(gc):
    return {b["name"] for b in fixture.geo(gc)["bases"]}


def ending(gc):
    return gc.ok({"cmd": "ending_state"})["ending"]


class ClosedPopups:
    """Hands a machine to the drain and keeps the type of every popup the drain
    closes, so a notice that opens after a screen read is still counted."""

    def __init__(self, gc):
        self._gc = gc
        self.name = gc.name
        self.types = []

    def cmd(self, req, *args, **kwargs):
        r = self._gc.cmd(req, *args, **kwargs)
        if req.get("cmd") == "dismiss_popup" and r.get("ok") and not r.get("kept"):
            self.types.append(str(r.get("type", "")))
        return r

    def __getattr__(self, attr):
        return getattr(self._gc, attr)


def destroy(host, client, base_name, owner):
    """Nuke `base_name` and run both clocks until it is gone everywhere.

    Only the owner's popups are clicked; the other machine's popups are
    clicked too, EXCEPT a BaseDestroyedState, which a non-owner must never get.
    Returns what each machine was shown."""
    # A retaliation mission would send its next UFO at the region's FIRST base
    # (HostBase), whichever base this UFO targets; a research mission adds no
    # base attacks of its own, so only `base_name` is hit.
    host.ok({"cmd": "spawn_base_assault", "base": base_name, "type": "STR_BATTLESHIP",
             "mission": "STR_ALIEN_RESEARCH"})
    seen = {"host": set(), "client": set()}

    def note(machine, state):
        for name in ("BaseDestroyedState", "ErrorMessageState"):
            if name in state:
                seen[machine].add(name)

    non_owner = client if owner is host else host
    deadline = time.time() + 120
    while time.time() < deadline:
        # The base lists are read before the screens: a machine drops a lost base
        # and opens its notice in one step, so a notice that comes with the drop
        # is on the screens read next.
        gone = base_name not in base_names(host) and base_name not in base_names(client)
        over = bool(ending(host) or ending(client))
        for gc in (host, client):
            for s in states(gc):
                note(gc.name, s)
        if "BaseDestroyedState" in seen[non_owner.name]:
            raise AssertionError(
                f"{non_owner.name} was shown the {owner.name}'s base loss dialog "
                f"(base still present: {base_name in base_names(host)}); "
                f"host states={states(host)}")
        if gone or over:
            return seen
        for gc in (host, client):
            closed = ClosedPopups(gc)
            # Leave a non-owner's loss dialog open so the next poll reports it.
            if gc is non_owner:
                drain(closed, "BaseDestroyedState")
            else:
                drain(closed)
            for s in closed.types:
                note(gc.name, s)
            if geo.on_geoscape(gc):
                gc.ok({"cmd": "geo_set_speed", "idx": 2})
        time.sleep(0.3)
    raise AssertionError(f"{base_name} was never destroyed: host bases={base_names(host)}")


def run_clock(host, client, seconds):
    deadline = time.time() + seconds
    while time.time() < deadline:
        for gc in (host, client):
            drain(gc)
            if geo.on_geoscape(gc):
                gc.ok({"cmd": "geo_set_speed", "idx": 2})
        time.sleep(0.3)
    for gc in (host, client):
        if geo.on_geoscape(gc):
            gc.ok({"cmd": "geo_set_speed", "idx": 0})


def expect_campaign_continues(host, client, label):
    run_clock(host, client, 8)
    endings = {gc.name: ending(gc) for gc in (host, client)}
    assert endings == {"host": 0, "client": 0}, (
        f"{label}: a player losing its last base ended the campaign "
        f"while the other player still has a base", endings)


def expect_defeat(host, client, label):
    deadline = time.time() + 60
    endings = {}
    while time.time() < deadline:
        endings = {gc.name: ending(gc) for gc in (host, client)}
        if endings == {"host": 2, "client": 2}:
            return
        for gc in (host, client):
            drain(gc)
        time.sleep(0.5)
    raise AssertionError(f"{label}: no base left must end the campaign on both: {endings}")


def pushed(gc, cursor):
    """The screens this machine opened since the log cursor, in order."""
    return [name for op, name, _ in geo._read_coop_ui(gc, cursor)[0] if op == "push"]


def top(gc):
    return (session.states_stripped(gc) or [""])[-1]


def wait_until(pred, timeout, interval=0.05):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if pred():
            return True
        time.sleep(interval)
    return bool(pred())


LOSS_MESSAGE = "Alien missiles have destroyed our base "
HOLD_S = 1.0  # how long the client's message must stay up with no end screen


def loss_message_open(gc, base_name):
    """The base-loss message is this machine's top window."""
    if top(gc) != "ErrorMessageState":
        return False
    texts = [str(w.get("text")) for w in gc.cmd({"cmd": "list_widgets"}).get("widgets", []) if w.get("visible")]
    return LOSS_MESSAGE + base_name in texts


def lose_last_base(host, client, base_name, shared=False):
    """Alien missiles destroy the last base while both players are on the globe, and the host closes its window first.

    As in single player, the client reads the message, presses OK, and then its ending starts. One message and one
    ending on the client. Shared: the client gets the attack alert first and closes it, and the base falls at the
    host's OK. Separate: the base is the client's, so it falls without a click and the host gets a plain notice."""
    for gc in (host, client):
        drain(gc)
    marks = {gc.name: geo._log_cursor(gc) for gc in (host, client)}
    host.ok({"cmd": "spawn_base_assault", "base": base_name, "type": "STR_BATTLESHIP", "mission": "STR_ALIEN_RESEARCH"})
    for gc in (host, client):
        gc.ok({"cmd": "geo_set_speed", "idx": 2})
    host_window = "BaseDestroyedState" if shared else "ErrorMessageState"
    assert wait_until(lambda: top(host) == host_window, 30), (
        f"{base_name}: no {host_window} on the host", states(host), states(client))
    if shared:
        assert wait_until(lambda: top(client) == "CraftErrorState", 10), (
            f"{base_name}: no attack alert on the client", states(client))
        session.click_widget_ready(client, "OK")
        assert wait_until(lambda: top(client) == "GeoscapeState", 10), (
            f"{base_name}: the client did not return to its globe", states(client))
    else:
        assert wait_until(lambda: base_name not in base_names(host) and base_name not in base_names(client), 10), (
            f"{base_name} did not fall before a click on the host", base_names(host), base_names(client))
    session.click_widget_ready(host, "OK")

    bad = []
    if not wait_until(lambda: loss_message_open(client, base_name), 10):
        bad.append(f"no '{LOSS_MESSAGE}{base_name}' on top of the client")
    else:
        time.sleep(HOLD_S)
        if not loss_message_open(client, base_name):
            bad.append(f"the client's message closed without its OK within {HOLD_S} s")
    early = [name for name in pushed(client, marks["client"]) if name in END_SCREENS]
    if early:
        bad.append(f"the client opened {early} before its message was closed")
    # The host never waits for the client. In Shared its ending always starts first: the client was on its globe at the
    # host's OK. In Separate it does when the host answers within a second of the client's message.
    host_first = "CutsceneState" in pushed(host, marks["host"])
    if shared and not host_first:
        bad.append(f"the host's ending did not start at its own OK; host screens {states(host)}")
    if top(client) == "ErrorMessageState":
        session.click_widget_ready(client, "OK")
    expect_defeat(host, client, f"{base_name} lost")
    if not wait_until(lambda: "StatisticsState" in pushed(client, marks["client"]), 10):
        bad.append("the client's ending never started")
    time.sleep(HOLD_S)  # a second message or ending would open now
    opened = pushed(client, marks["client"])
    counts = {name: opened.count(name) for name in ("ErrorMessageState", "CutsceneState", "StatisticsState")}
    if set(counts.values()) != {1}:
        bad.append(f"the client opened {counts} (want one of each)")
    if not shared and "BaseDestroyedState" in pushed(host, marks["host"]):
        bad.append("the host was shown the client's base loss dialog")
    assert not bad, f"{base_name}: " + "; ".join(bad) + f"; client screens in order {opened}"
    return "the host's ending started first" if host_first else "the host's ending started after the client's OK"


def scenario(tag, ports, mod, order):
    js = fixture.bring_up(tag, ports, mods=[mod])
    host, client = js.host, js.client
    try:
        fixture.assert_fresh_named_world(host, client)
        geo.slow_clock(host, client)
        owners = {"HostBase": host, "ClientBase": client}
        first, second = order
        seen = destroy(host, client, first, owners[first])
        if first == "ClientBase":
            assert "ErrorMessageState" in seen["client"] or "BaseDestroyedState" in seen["client"], (
                "the client was not told its base was destroyed", seen)
        expect_campaign_continues(host, client, f"{first} lost")
        assert base_names(host) == base_names(client) == {second}, (
            base_names(host), base_names(client))
        print(f"PASS {tag}: {first} lost; the campaign continues for both players")

        assert second == "ClientBase", second
        how = lose_last_base(host, client, second)
        print(f"PASS {tag}: {second} lost; no base left ends the campaign on both, the client's ending after its OK "
              f"on the message ({how})")
    finally:
        js.shutdown()


def main():
    tmp = tempfile.mkdtemp(prefix="coop_nuclear_mod_")
    failures = []
    try:
        mod = make_mod(tmp)
        for tag, ports, order in (
                ("sep_base_loss_host_first", (49710, 49711, 49010), ("HostBase", "ClientBase")),):
            try:
                scenario(tag, ports, mod, order)
            except AssertionError as exc:
                failures.append(tag)
                print(f"FAIL {tag}: {exc}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if failures:
        print(f"FAILED scenarios: {failures}")
        sys.exit(1)
    print("PASS Separate base loss: owner-only notices, defeat only with no base left, the message before the ending")


if __name__ == "__main__":
    main()
