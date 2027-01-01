"""test_final_mission_vote.py: the final mission starts only when every player has said YES.

A player confirms "send this craft to Cydonia". That is this player's YES, and the others get the vote window. No battle
starts before all of them have said YES, one NO is enough to stay, and there is no time limit and no waiting time before
the next question.

  shared      host_asks_no: the host confirms, the client is asked, its NO: no battle, the craft is still there, both are
                on the globe again after CLOSE.
              host_asks_yes: the host asks again at once while the client is in its purchase screen, YES: the battle, one for
                both.
  separate    client_asks_no: the client confirms for its own craft, the host is asked and says NO.
              both_ask: both confirm the same mission before either has seen the other one's question: that is two YES.
  separate2   client_asks_yes: the client confirms, the host's YES starts the battle, and the host's globe is still there
                under it.

Every row prints "PASS <row>" or "FAIL <row>: <why>". One run, no skip. Exit 0 iff every row passes, else 2.
Run: python tools/coop_test/test_final_mission_vote.py [shared|separate|separate2 ...]
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import geo  # noqa: E402
import separate_campaign_fixture  # noqa: E402
import session  # noqa: E402
import shared_fixture  # noqa: E402

SILENT_SKIP = "the vote about the final mission needs the YES of every player"

MISSION = "STR_MARS_CYDONIA_LANDING"
QUIET_S = 2.0       # how long "no battle" is watched
results = {}


def states(gc):
    return [s.split("::")[-1] for s in session.states(gc)]


def vote(gc):
    return gc.cmd({"cmd": "vote_state"})


def asked(gc):
    """This machine shows an open question about the final mission."""
    v = vote(gc)
    return bool(v.get("active") and v.get("action") == "final_mission" and v.get("menuOpen"))


def battle(gc):
    b = gc.cmd({"cmd": "battle_state"})
    return b.get("missionType") if b.get("inBattle") else None


def show(*machines):
    return json.dumps({gc.name: {"states": states(gc), "battle": battle(gc), "vote": {
        k: vote(gc).get(k) for k in ("active", "finished", "passed", "action", "votes")}} for gc in machines})


def wait(what, pred, timeout, *machines):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if pred():
            return
        time.sleep(0.05)
    raise AssertionError("%s: not within %.0f s: %s" % (what, timeout, show(*machines)))


def expect(ok, text):
    if not ok:
        raise AssertionError(text)


def no_battle(host, client, when):
    end = time.monotonic() + QUIET_S
    while time.monotonic() < end:
        expect(not battle(host) and not battle(client), "a battle started %s: %s" % (when, show(host, client)))
        time.sleep(0.1)


def transport(gc, base_name=None):
    for base in gc.ok({"cmd": "geo_state"})["bases"]:
        if base_name in (None, base["name"]):
            return next(c for c in base["crafts"] if c["type"] == "STR_SKYRANGER")


def open_question(gc, craft):
    """The way of a player: the destination window of the craft, then the final mission in it."""
    ref = {"craft_id": craft["id"], "craft_type": craft["type"]}
    gc.ok(dict(ref, cmd="open_select_destination"))
    gc.ok(dict(ref, cmd="open_cydonia"))


def confirm(gc):
    gc.ok({"cmd": "confirm_cydonia"})


def answer(gc, text):
    """A real click, once the window has opened and the button can be pressed."""
    def ready():
        return any(w.get("text") == text and w.get("visible") and not w.get("hidden")
                   for w in gc.cmd({"cmd": "list_widgets"}).get("widgets") or [])
    wait("%s can press %s" % (gc.name, text), ready, 10, gc)
    gc.ok({"cmd": "click_widget", "match": text})


def says_no(asker, other, host, client):
    """The other player has the window, no battle runs, its NO ends the question."""
    wait("%s is asked" % other.name, lambda: asked(other), 15, host, client)
    v = vote(other)
    expect(v.get("noDeadline") is True and v.get("requiredYes") == 2, "the rule of the question: %s" % json.dumps(v))
    want = [-1, -1]
    want[0 if asker is host else 1] = 1
    expect(v.get("votes") == want, "votes %s, want %s" % (v.get("votes"), want))
    no_battle(host, client, "before the other player's answer")
    answer(other, "NO")
    for gc in (host, client):
        wait("%s reads that the vote has failed" % gc.name,
             lambda gc=gc: vote(gc).get("finished") and vote(gc).get("passed") is False, 10, host, client)
        answer(gc, "CLOSE")
    no_battle(host, client, "after a NO")
    for gc in (host, client):
        expect("VoteMenu" not in states(gc), "%s still has the vote window: %s" % (gc.name, states(gc)))
        while states(gc)[-1] in ("SelectDestinationState", "GeoscapeCraftState"):
            gc.ok({"cmd": "dismiss_popup"})
            time.sleep(0.2)
        expect(states(gc)[-1] == "GeoscapeState", "%s is not on its globe: %s" % (gc.name, states(gc)))


def battle_runs(host, client):
    for gc in (host, client):
        wait("%s is in the final mission" % gc.name, lambda gc=gc: battle(gc) == MISSION, 60, host, client)
    session.briefings_to_battlescape(host, client)
    maps = [gc.cmd({"cmd": "battle_state"}).get("mapFingerprint") for gc in (host, client)]
    expect(maps[0] and maps[0] == maps[1], "two different maps: %s" % maps)
    for gc in (host, client):
        s = states(gc)
        expect("VoteMenu" not in s, "%s still has the vote window under the battle: %s" % (gc.name, s))
        expect(s[0] == "GeoscapeState", "%s has lost its globe: %s" % (gc.name, s))


def host_asks_no(host, client):
    craft = transport(host)
    open_question(host, craft)
    confirm(host)
    says_no(host, client, host, client)
    expect(transport(host)["id"] == craft["id"], "the craft is gone")


def host_asks_yes(host, client):
    craft = transport(host)
    client.ok({"cmd": "open_screen", "screen": "purchase"})
    open_question(host, craft)
    confirm(host)
    wait("the client is asked in its purchase screen", lambda: asked(client) and states(client)[-1] == "VoteMenu", 15, host, client)
    answer(client, "YES")
    battle_runs(host, client)


def client_asks_no(host, client):
    open_question(client, transport(client, "ClientBase"))
    confirm(client)
    says_no(client, host, host, client)


def both_ask(host, client):
    craft = transport(host, "ClientBase")
    open_question(client, craft)
    open_question(host, craft)
    confirm(client)
    confirm(host)
    battle_runs(host, client)


def client_asks_yes(host, client):
    open_question(client, transport(client, "ClientBase"))
    confirm(client)
    wait("the host is asked", lambda: asked(host), 15, host, client)
    no_battle(host, client, "before the host's answer")
    answer(host, "YES")
    battle_runs(host, client)


def boot(name, bring_up, ports, rows):
    stopped, js = "", None
    try:
        try:
            js = bring_up("final_vote_" + name, ports)
            geo.slow_clock(js.host, js.client)
        except Exception as e:      # noqa: BLE001 - the other boots still run
            stopped = "boot: %s" % str(e)[:600]
        for fn in rows:
            why = stopped
            if not why:
                try:
                    fn(js.host, js.client)
                except Exception as e:      # noqa: BLE001 - the later rows need this one's end state
                    why = "%s: %s" % (type(e).__name__, str(e)[:1200])
                    stopped = "not reached, %s failed" % fn.__name__
            results[fn.__name__] = not why
            print("PASS %s" % fn.__name__ if not why else "FAIL %s: %s" % (fn.__name__, why), flush=True)
    finally:
        if js:
            js.shutdown()


BOOTS = (("shared", shared_fixture.bring_up, (49890, 49891, 47890), (host_asks_no, host_asks_yes)),
         ("separate", separate_campaign_fixture.bring_up, (49892, 49893, 47892), (client_asks_no, both_ask)),
         ("separate2", separate_campaign_fixture.bring_up, (49894, 49895, 47894), (client_asks_yes,)))


def main():
    t0 = time.time()
    for spec in BOOTS:
        if not sys.argv[1:] or spec[0] in sys.argv[1:]:
            boot(*spec)
    failed = [k for k, ok in results.items() if not ok]
    print("\ntest_final_mission_vote: %d/%d rows passed (fail=%s) in %.1f s" % (
        len(results) - len(failed), len(results), failed, time.time() - t0), flush=True)
    return 2 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
