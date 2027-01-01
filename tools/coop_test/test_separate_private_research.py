"""Separate campaign, private research (the default): every research check uses
the right player's research, and research is credited to the right player.

The Separate campaign is one host-owned world. With Shared Research off, each
player's discoveries live in that player's profile, not in the global list.

Rows (vanilla rules plus the test mods Coop_SeparateResearch_Test and
Coop_ResearchSync_Test):
  UI gates        each machine's research checks (isResearched, as used by the
                  purchase, facility, armor and other screens) and its Ufopaedia
                  article availability follow the LOCAL player's private research.
  disables        the host completes a topic that disables another. The topic
                  stays available to the client's base.
  site expiry     a client-owned terror site expires on the host. The research it
                  unlocks (topic plus one getOneFree bonus) goes to the client's
                  profile only, on both machines.
  events list     the host world completes STR_COOP_RS_EVENT_LIST for ClientBase.
                  The event its weighted events list picks belongs to the client
                  player, on both machines.
  option         re-applying the unchanged private option (as every load and
                  every option sync does) does not copy the global list into the
                  player profiles again.
  options page    the host's Shared Research switch on the Multiplayer page counts
                  at once for both players. CANCEL takes it back for both, on
                  that page and on another one: a topic the host completes then
                  is the host's own. The page, the session, the campaign and the
                  partner agree after every button: also after CANCEL when the
                  value in use was never written to options.cfg (as after "Use
                  Separate Research"), after OK and after RESTORE DEFAULTS.

  * PASS (exit 0): every row holds.
  * FAIL (exit 1/2): a row failed or a game process crashed.
"""
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import geo  # noqa: E402
import separate_campaign_fixture as sep  # noqa: E402
import shared_fixture  # noqa: E402
import session  # noqa: E402
from test_alien_equip_default import click_option  # noqa: E402
from test_synced_options_ui import click_exact  # noqa: E402

SILENT_NO_COMPARE = "changes the host's research alone by hand, twice in one game hour, and the game repairs a world once in that time"

MOD = os.path.join(HERE, "mods", "Coop_SeparateResearch_Test")
# Loaded before MOD: both mods set STR_TERROR_MISSION's despawn research, and MOD's must win.
LIST_MOD = os.path.join(HERE, "mods", "Coop_ResearchSync_Test")
LIST_TOPIC, LIST_EVENT = "STR_COOP_RS_EVENT_LIST", "STR_COOP_RS_LIST_EVENT"
DESPAWN = "STR_COOP_SR_DESPAWN_TOPIC"
FREE = {"STR_COOP_SR_FREE_1", "STR_COOP_SR_FREE_2"}
SWITCH_HELP = "Share completed research in separate campaigns."   # the start of the switch's help text
UI_S, REPLICA_S = 30, 10


def profiles(gc):
    state = gc.ok({"cmd": "separate_profile_state"})
    return state, {p["name"]: set(p.get("completedResearch", [])) for p in state["players"]}


def gates(gc, topic):
    return gc.ok({"cmd": "research_gates", "topic": topic})


def base_of(gc, name):
    return next(b for b in gc.ok({"cmd": "geo_state"})["bases"] if b["name"] == name)


def row_ui_gates(host, client):
    for gc in (host, client):
        gc.ok({"cmd": "separate_profile_set", "player": "HostPlayer",
               "research": "STR_LASER_PISTOL"})
        gc.ok({"cmd": "separate_profile_set", "player": "ClientPlayer",
               "research": "STR_MEDI_KIT"})
    seen = {gc.name: {t: gates(gc, t) for t in ("STR_LASER_PISTOL", "STR_MEDI_KIT")}
            for gc in (host, client)}
    want = {"host": {"STR_LASER_PISTOL": True, "STR_MEDI_KIT": False},
            "client": {"STR_LASER_PISTOL": False, "STR_MEDI_KIT": True}}
    for name, topics in want.items():
        for topic, expected in topics.items():
            got = seen[name][topic]
            assert got["researched"] is expected, ("UI gates: researched", name, topic, got)
            assert got["articleExists"] is True, ("UI gates: article missing", name, topic, got)
            assert got["articleAvailable"] is expected, ("UI gates: article", name, topic, got)
    print("PASS UI gates: each machine reads its own player's private research")


def row_disables(host, client):
    before = host.ok({"cmd": "available_research", "base": "ClientBase"})["topics"]
    assert "STR_COOP_SR_BRANCH" in before, ("disables: precondition", before)
    done = host.ok({"cmd": "discover_research", "topic": "STR_COOP_SR_DISABLER"})
    assert done["ok"], done
    _, prof = profiles(host)
    assert "STR_COOP_SR_DISABLER" in prof["HostPlayer"], ("disables: precondition", prof)
    host_list = host.ok({"cmd": "available_research", "base": "HostBase"})["topics"]
    client_list = host.ok({"cmd": "available_research", "base": "ClientBase"})["topics"]
    assert "STR_COOP_SR_BRANCH" not in host_list, ("disables: host still offered", host_list)
    assert "STR_COOP_SR_BRANCH" in client_list, ("disables: client lost the topic", client_list)
    print("PASS disables: the host's branch choice leaves the client's tree alone")


def row_site_expiry(host, client):
    geo.slow_clock(host, client)
    cb = base_of(host, "ClientBase")
    site = host.ok({"cmd": "spawn_mission_site", "mission": "STR_ALIEN_TERROR",
                    "deployment": "STR_TERROR_MISSION", "lon": cb["lon"] + 0.35,
                    "lat": cb["lat"] + 0.10, "race": "STR_SECTOID", "hours": 1,
                    "owner": "ClientPlayer"})
    assert site.get("site_id") is not None, site
    geo.skip_ingame_time(host, client, minutes=4 * 60, speed_idx=4,
                         real_timeout=90, stuck_timeout=40)
    geo.slow_clock(host, client)
    for gc in (host, client):
        geo.drain_popups(gc)

    def learned(gc):
        _, prof = profiles(gc)
        return {p: (DESPAWN in prof[p], sorted(prof[p] & FREE)) for p in prof}

    host_view = learned(host)
    assert host_view["ClientPlayer"][0] and len(host_view["ClientPlayer"][1]) == 1, \
        ("site expiry: the site owner did not get the topic and one bonus", host_view)
    assert host_view["HostPlayer"] == (False, []), ("site expiry: host credited", host_view)
    client.wait_for("client replica learns the site research",
                    lambda: learned(client) == host_view or None,
                    timeout=20, interval=0.5)
    print(f"PASS site expiry: research went to the site owner only: {host_view}")


def row_event_list(host, client):
    def owners(gc):
        return sorted(e["owner"] for e in gc.ok({"cmd": "geo_events"})["events"]
                      if e["name"] == LIST_EVENT and not e["over"])

    done = host.ok({"cmd": "separate_research_side_effects", "base": "ClientBase",
                    "topic": LIST_TOPIC})
    assert done["baseOwnerPlayerName"] == "ClientPlayer", ("events list: precondition", done)
    host_view = owners(host)
    deadline = time.time() + 15
    client_view = owners(client)
    while client_view != host_view and time.time() < deadline:
        time.sleep(0.5)
        client_view = owners(client)
    assert host_view == ["ClientPlayer"], ("events list: host event owners", host_view)
    assert client_view == ["ClientPlayer"], ("events list: client event owners", client_view)
    print(f"PASS events list: the picked event belongs to the researcher: {host_view}")


def row_option_resync(host):
    topic = "STR_COOP_SR_SHARED_TOPIC"
    host.ok({"cmd": "set_option", "name": "EnableResearchSync", "value": True})
    host.ok({"cmd": "discover_research", "topic": topic})
    host.ok({"cmd": "set_option", "name": "EnableResearchSync", "value": False})
    _, prof = profiles(host)
    assert all(topic in prof[p] for p in prof), ("option: switch did not seed profiles", prof)
    # A later private-only change: the client's profile no longer holds the topic.
    host.ok({"cmd": "separate_profile_set", "player": "ClientPlayer",
             "removeResearch": topic})
    host.ok({"cmd": "set_option", "name": "EnableResearchSync", "value": False})
    _, prof = profiles(host)
    assert topic not in prof["ClientPlayer"], \
        ("option: unchanged option re-copied the global list into a profile", prof)
    print("PASS option: only a real switch copies research between stores")


def sharing(host, client):
    """Is Shared Research on: {the host's options page, its options.cfg, each machine's [session, campaign]}."""
    both = {gc.name: [gc.ok({"cmd": "multiplayer_options_state"})["runtime"]["researchSync"],
                      profiles(gc)[0]["researchSharingEnabled"]] for gc in (host, client)}
    with open(os.path.join(host.user_dir, "options.cfg"), encoding="utf-8") as f:
        both["file"] = re.findall(r"^\s*EnableResearchSync:\s*(\w+)", f.read(), re.M) == ["true"]
    both["page"] = host.ok({"cmd": "multiplayer_options_state"})["configured"]["researchSync"]
    return both


def host_completes(host, client, topic):
    """The host's own base completes the topic. The command works on one machine, so the client's copy gets the same
    result, as the host's message about a finished topic does. Returns [the host has it, the client has it, the client can
    research it] in the host's world."""
    host.ok({"cmd": "discover_research", "topic": topic})
    if profiles(client)[0]["researchSharingEnabled"]:
        client.ok({"cmd": "discover_research", "topic": topic})
    else:
        for gc in [client] + sep.silent_games():
            gc.ok({"cmd": "separate_profile_set", "player": "HostPlayer", "research": topic})
    offered = host.ok({"cmd": "available_research", "base": "ClientBase"})["topics"]
    _, prof = profiles(host)
    return [topic in prof["HostPlayer"], topic in prof["ClientPlayer"], topic in offered]


def row_options_page(host, client):
    wrong = []

    def click(caption, top):
        ev = {}
        assert click_exact(host, caption, ev, timeout=UI_S), ("options page: no button", caption, ev)
        host.wait_for(top, lambda: session.top_state(host) == top or None, timeout=UI_S)

    def switch(on):
        click("OPTIONS", "PauseState")
        click("GAME OPTIONS", "OptionsGeoscapeState")
        click("MULTIPLAYER", "OptionsMultiplayerState")
        if on is not None:
            click_option(host, {}, SWITCH_HELP, scrolls=(0, 2, 2, 2, 2))
            check(f"a click to {on}", on, page=on)

    def check(when, on, page, file=None):
        """Both machines: session and campaign share research or not, the host's page and options.cfg say so."""
        want = {"host": [on, on], "client": [on, on], "page": page}
        if file is not None:
            want["file"] = file
        deadline = time.time() + REPLICA_S
        while True:
            seen = sharing(host, client)
            off = {k: seen[k] for k in want if seen[k] != want[k]}
            if not off or time.time() > deadline:
                break
            time.sleep(0.25)
        print(f"  {'ok ' if not off else 'BAD'} after {when}: {seen}{f' - want {want}' if off else ''}", flush=True)
        if off:
            wrong.append((when, off))
            for gc in (host, client):   # the next step starts from the right value
                gc.ok({"cmd": "set_option", "name": "EnableResearchSync", "value": on})

    def back():
        click("CANCEL", "GeoscapeState")   # the pause menu

    geo.slow_clock(host, client)
    check("the start", False, page=False, file=False)

    switch(True)
    click("CANCEL", "PauseState")
    back()
    learned = host_completes(host, client, "STR_MOTION_SCANNER")   # a start topic that no other row completes
    print(f"  the host completes a topic after CANCEL: [host has it, client has it, client can research it] {learned}")
    if learned != [True, False, True]:
        wrong.append(("a topic of the host after CANCEL", learned))
    check("CANCEL", False, page=False, file=False)

    switch(True)
    click("GEOSCAPE", "OptionsGeoscapeState")
    click("CANCEL", "PauseState")
    back()
    check("CANCEL on another page", False, page=False, file=False)

    switch(True)
    click("OK", "GeoscapeState")
    check("OK", True, page=True, file=True)
    for gc in (host, client):
        gc.ok({"cmd": "set_option", "name": "EnableResearchSync", "value": False})   # as "Use Separate Research" does
    switch(None)
    click("CANCEL", "PauseState")
    back()
    check("CANCEL with a value that was never written", False, page=False, file=True)

    switch(True)
    click("OK", "GeoscapeState")
    check("OK again", True, page=True, file=True)
    switch(None)
    click("RESTORE DEFAULTS", "OptionsDefaultsState")
    click("YES", "GeoscapeState")
    check("RESTORE DEFAULTS", False, page=False, file=False)
    assert not wrong, ("options page", wrong)
    print("PASS options page: the page, the session, the campaign and the partner agree after every button")


def main():
    js = shared_fixture.bring_up(
        "sep_private_research", (49061, 49062, 48361), mods=[LIST_MOD, MOD],
        campaign_mode="coop", host_base="HostBase", client_base="ClientBase")
    host, client = js.host, js.client
    failed = []
    try:
        state, _ = profiles(host)
        assert state["researchSharingEnabled"] is False, state
        rows = (("UI gates", lambda: row_ui_gates(host, client)),
                ("options page", lambda: row_options_page(host, client)),
                ("disables", lambda: row_disables(host, client)),
                ("site expiry", lambda: row_site_expiry(host, client)),
                ("events list", lambda: row_event_list(host, client)),
                ("option", lambda: row_option_resync(host)))
        for name, row in rows:
            try:
                row()
            except AssertionError as e:
                failed.append(name)
                print(f"FAIL {name}: {e}")
    finally:
        alive = all(gc.proc.poll() is None for gc in (host, client))
        js.shutdown()
    if not alive:
        print("FAIL: a game process died")
        sys.exit(2)
    if failed:
        print("FAIL rows: " + ", ".join(failed))
        sys.exit(1)
    print("PASS: Separate private research is checked and credited per player")


if __name__ == "__main__":
    main()
