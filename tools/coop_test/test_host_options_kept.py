"""The Multiplayer settings that a session takes from the host hold on both machines for the whole session: after CANCEL, OK
and Restore Defaults on the options screens, and after the second player leaves and comes back. Each player's own values
stay in that player's options.cfg and count again after the session.

`page` = what the Multiplayer page shows, `session` = what the game uses (multiplayer_options_state), `file` =
options.cfg. Every setting of the client's options.cfg is the opposite of the host's, and four of the host's five settings
that a session fixes differ from the game's defaults. The host plays in traditional turns, the default is parallel.

Boot battle: one New Battle (test_footsteps' bring-up, key 49212). Reaction fire in PvP is on for the host: a co-op battle
always has reaction fire.
  joined            in the battle: page and session are the host's, the file has the client's own values
  after_cancel      the client opens the Multiplayer page and presses CANCEL: the same three
  after_ok          the client opens it and presses OK: the same three
  after_defaults    the client opens it, RESTORE DEFAULTS, YES: page and session are the host's, the file has the defaults
  host_defaults     the host does the same: its page and its session keep the host's values, its file has the defaults.
                    Nothing changes for the client
  host_cancel       the host opens the page and presses CANCEL: the same
  host_ok           the host opens it and presses OK: the same
  left              the client leaves for the main menu: the page shows the defaults it chose
  returned          the client's game starts again with the client's own options.cfg and joins the running battle; the host
                    presses RESUME: page and session are the host's on both, the client's file has the client's own values
  host_walk_muted   test_footsteps' row: the host has the partner's footsteps off, so its walk is silent on the client
  left_again        the client leaves for the main menu: the page shows the client's own values
  host_left         the host leaves for the main menu: its page, its file and its turn mode are the defaults
Boot campaign: a Shared campaign (key 49213). The host has reaction fire in PvP off: no PvP battle comes, so the session has
it on, and the host's page keeps the host's own NO.
  geo_defaults      RESTORE DEFAULTS, YES on the host's geoscape: as host_defaults
  geo_returned      the client leaves and comes back: page and session are the host's on both
  next_battle       the next mission is played in traditional turns on both machines
  geo_disconnected  the host presses DISCONNECT in the lobby over that battle: the HOST window opens, and what it hosts next
                    starts with the defaults
Without the session's protection of the settings after_cancel, after_ok, after_defaults and left fail; when the return to a running
battle does not bring the host's settings, returned and host_walk_muted fail. When Restore Defaults on the host resets what
the session uses, host_defaults, host_cancel, host_ok, geo_defaults, geo_returned and next_battle fail. When the lobby's
DISCONNECT does not end the session's hold on the host's settings, geo_disconnected fails.

One EVIDENCE line and one PASS/FAIL line per row; every row runs after a failure. Exit 0 only when every row passes,
else 2.

Run:  python tools/coop_test/test_host_options_kept.py
"""

import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir  # noqa: E402
import geo  # noqa: E402
import session  # noqa: E402
import shared_fixture  # noqa: E402
import test_footsteps as F  # noqa: E402
import test_leave_waiting_window as LW  # noqa: E402
import test_pvp_gm3 as G3F  # noqa: E402
import test_skirmish_rejoin_battle as RB  # noqa: E402
from test_synced_options_ui import click_exact, read_key, top_is  # noqa: E402

KEY, KEY_CAMPAIGN = "49212", 49213
# option in options.cfg -> [name in multiplayer_options_state, the host's value, the game's default]
SIX = {"EnableOtherPlayerFootsteps": ["otherPlayerFootsteps", False, True],
       "EnableReactionFirePvp": ["reactionFirePvp", True, True],
       "EnableXcomEquipmentAliensPVP": ["xcomEquipmentAliensPvp", True, False],
       "EnableHostOnlyTimeSpeed": ["hostOnlyTimeSpeed", True, False],
       "EnableResearchSync": ["researchSync", False, False],
       "UnbalancedCraftSoldiersLimit": ["unbalancedCraftLimit", True, False]}
HOST = {k: v[1] for k, v in SIX.items()}
OWN = {k: not v[1] for k, v in SIX.items()}
DEFAULTS = {k: v[2] for k, v in SIX.items()}
CAMPAIGN_HOST = dict(HOST, EnableReactionFirePvp=False)
TURNS = {"CoopTurnMode": "traditional"}
STEP_S = 30


def seen(gc):
    """{page, session, file}: the six values as this machine's options page, its session and its options.cfg hold them."""
    r = gc.ok({"cmd": "multiplayer_options_state"})
    with open(os.path.join(gc.user_dir, "options.cfg"), encoding="utf-8") as f:
        text = f.read()
    return {"page": {k: r["configured"][v[0]] for k, v in SIX.items()},
            "session": {k: r["runtime"][v[0]] for k, v in SIX.items()},
            "file": {k: re.findall(r"^\s*%s:\s*(\w+)" % k, text, re.M) == ["true"] for k in SIX}}


def turn_modes(gc):
    """[the turn mode this machine's next battle as host is played in, the one in its options.cfg]"""
    with open(os.path.join(gc.user_dir, "options.cfg"), encoding="utf-8") as f:
        in_file = re.findall(r"^\s*CoopTurnMode:\s*(\w+)", f.read(), re.M)
    return [gc.ok({"cmd": "set_option", "name": "CoopTurnMode"})["value"], (in_file or ["none"])[0]]


def differ(gc, **want):
    """(what differs from the wanted page / session / file / turns, what this machine has)"""
    got = seen(gc)
    off = {part: {k: got[part][k] for k in SIX if got[part][k] != want[part][k]} for part in got if part in want}
    if "turns" in want:
        got["turns"] = turn_modes(gc)
        off["turns"] = [] if got["turns"] == want["turns"] else got["turns"]
    return {part: d for part, d in off.items() if d}, got


def verdict(name, gc, **want):
    off, got = differ(gc, **want)
    return {name: (not off, f"settings that differ from what they should be: {off or 'none'}")}, {"got": got}


def verdict_both(name, host, client, on_host, on_client):
    h_off, h = differ(host, **on_host)
    c_off, c = differ(client, **on_client)
    return {name: (not h_off and not c_off, f"settings that differ from what they should be: host {h_off or 'none'}, "
                                            f"client {c_off or 'none'}")}, {"host": h, "client": c}


def click(gc, caption):
    ev = {}
    if not click_exact(gc, caption, ev, timeout=STEP_S):
        raise AssertionError(f"{gc.name}: no {caption} button: {ev}")


def wait_top(gc, name):
    gc.wait_for(name, lambda: top_is(gc, name) or None, timeout=STEP_S)


def open_pause(gc):
    wait_top(gc, "BattlescapeState")
    gc.ok({"cmd": "inject_input", "kind": "key", "key": read_key(gc.user_dir, "keyBattleOptions")})
    wait_top(gc, "PauseState")


def open_page(gc):
    open_pause(gc)
    click(gc, "GAME OPTIONS")
    wait_top(gc, "OptionsBattlescapeState")
    click(gc, "MULTIPLAYER")
    wait_top(gc, "OptionsMultiplayerState")


def after_cancel(gc):
    open_page(gc)
    click(gc, "CANCEL")
    wait_top(gc, "PauseState")
    click(gc, "CANCEL")
    wait_top(gc, "BattlescapeState")
    return verdict("after_cancel", gc, page=HOST, session=HOST, file=OWN)


def after_ok(gc):
    open_page(gc)
    click(gc, "OK")
    wait_top(gc, "BattlescapeState")
    return verdict("after_ok", gc, page=HOST, session=HOST, file=OWN)


def after_defaults(gc):
    open_page(gc)
    click(gc, "RESTORE DEFAULTS")
    wait_top(gc, "OptionsDefaultsState")
    click(gc, "YES")
    wait_top(gc, "BattlescapeState")
    return verdict("after_defaults", gc, page=HOST, session=HOST, file=DEFAULTS)


def host_kept(name, host, client):
    """The host's page and session still have the host's values, its file has the defaults, the client has what it had."""
    return verdict_both(name, host, client, {"page": HOST, "session": HOST, "file": DEFAULTS, "turns": ["traditional", "parallel"]},
                        {"page": HOST, "session": HOST})


def host_defaults(host, client):
    open_page(host)
    click(host, "RESTORE DEFAULTS")
    wait_top(host, "OptionsDefaultsState")
    click(host, "YES")
    wait_top(host, "BattlescapeState")
    return host_kept("host_defaults", host, client)


def host_cancel(host, client):
    open_page(host)
    click(host, "CANCEL")
    wait_top(host, "PauseState")
    click(host, "CANCEL")
    wait_top(host, "BattlescapeState")
    return host_kept("host_cancel", host, client)


def host_ok(host, client):
    open_page(host)
    click(host, "OK")
    wait_top(host, "BattlescapeState")
    return host_kept("host_ok", host, client)


def host_left(host):
    host.ok({"cmd": "disconnect_to_menu"})
    wait_top(host, "MainMenuState")
    return verdict("host_left", host, page=DEFAULTS, file=DEFAULTS, turns=["parallel", "parallel"])


def leave(name, host, gc, own):
    RB.drop_client_mid_battle(host, gc)
    return verdict(name, gc, page=own)


def returned(host, gc):
    gc.spawn()
    gc.connect()
    session.keep_waiting(host)
    RB.rejoin_skirmish(gc, KEY)
    gc.wait_for("the client back in the battle", lambda: RB.in_battle_save(gc) or None, timeout=60)

    def resume():
        if session.has_state(host, "Profile"):
            host.cmd({"cmd": "profile_ok"})
            return None
        return session.everybody_is_back(host) or None
    host.wait_for("RESUME on the host", resume, timeout=60)
    session.press_back_when_shown(host, "everybody is back", codes=(62,))
    for m in (host, gc):
        wait_top(m, "BattlescapeState")
    session.wait_host_idle(host, gc, timeout=STEP_S)
    return verdict_both("returned", host, gc, {"page": HOST, "session": HOST}, {"page": HOST, "session": HOST, "file": OWN})


# ===================== the campaign =====================


def geo_defaults(host, client):
    for caption, state in (("OPTIONS", "PauseState"), ("GAME OPTIONS", "OptionsGeoscapeState"),
                           ("MULTIPLAYER", "OptionsMultiplayerState"), ("RESTORE DEFAULTS", "OptionsDefaultsState"),
                           ("YES", "GeoscapeState")):
        click(host, caption)
        wait_top(host, state)
    return verdict_both("geo_defaults", host, client,
                        {"page": CAMPAIGN_HOST, "session": HOST, "file": DEFAULTS, "turns": ["traditional", "parallel"]},
                        {"page": HOST, "session": HOST, "file": OWN})


def geo_returned(host, client):
    client.ok({"cmd": "disconnect_to_menu"})
    LW.rejoin(host, client, KEY_CAMPAIGN, "GeoscapeState")
    session.press_back_when_shown(host, "everybody is back", codes=(62,))
    for m in (host, client):
        wait_top(m, "GeoscapeState")
        session.wait_coop_session(m)   # the client takes the host's settings with it, up to 0.5 s after RESUME
    return verdict_both("geo_returned", host, client, {"page": CAMPAIGN_HOST, "session": HOST}, {"page": HOST, "session": HOST})


def next_battle(js):
    session.bring_up_shared_mixed_battle(js, {0: 0, 1: 1})
    parallel = [gc.ok({"cmd": "multiplayer_options_state"})["runtime"]["parallelTurns"] for gc in (js.host, js.client)]
    return {"next_battle": (parallel == [False, False],
                            f"the battle is played in parallel turns on [host, client]: {parallel} (want traditional)")}, {}


def geo_disconnected(host):
    open_pause(host)
    for caption, state in (("CO-OP", "LobbyMenu"), ("DISCONNECT", "HostMenu")):
        click(host, caption)
        wait_top(host, state)
    return verdict("geo_disconnected", host, page=DEFAULTS, file=DEFAULTS, turns=["parallel", "parallel"])


def boot_campaign():
    names = ("geo_defaults", "geo_returned", "next_battle", "geo_disconnected")
    try:
        js = shared_fixture.bring_up("host_options_kept_campaign", (None, None, KEY_CAMPAIGN),
                                     host_options=dict(CAMPAIGN_HOST, **TURNS), client_options=OWN)
    except Exception as e:
        print(f"EVIDENCE campaign boot: {type(e).__name__}: {e}")
        return G3F.fail_all([(n, (n,)) for n in names], "boot (setup failure)")
    try:
        geo.slow_clock(js.host, js.client)
        rows = (lambda: geo_defaults(js.host, js.client), lambda: geo_returned(js.host, js.client), lambda: next_battle(js),
                lambda: geo_disconnected(js.host))
        return sum(G3F.run_row(name, (name,), fn) for name, fn in zip(names, rows))
    finally:
        js.shutdown()


def boot_battle():
    fails = 0
    host = GameClient("host", None, make_user_dir("host_options_kept_host", options=dict(HOST, **TURNS)))
    client = GameClient("client", None, make_user_dir("host_options_kept_client", options=OWN))
    back = GameClient("client", None, make_user_dir("host_options_kept_back", options=OWN))
    walk_cells = dict(F.ROWS)["host_walk_muted"]
    try:
        F.bring_up(host, client, KEY)
        crash0 = session._crash_log_snapshot()
        rows = [("joined", lambda: verdict("joined", client, page=HOST, session=HOST, file=OWN)),
                ("after_cancel", lambda: after_cancel(client)), ("after_ok", lambda: after_ok(client)),
                ("after_defaults", lambda: after_defaults(client)),
                ("host_defaults", lambda: host_defaults(host, client)), ("host_cancel", lambda: host_cancel(host, client)),
                ("host_ok", lambda: host_ok(host, client)),
                ("left", lambda: leave("left", host, client, DEFAULTS)),
                ("returned", lambda: returned(host, back)),
                ("host_walk_muted", lambda: F.row_host_walk_muted(host, back, crash0)),
                ("left_again", lambda: leave("left_again", host, back, OWN)),
                ("host_left", lambda: host_left(host))]
        for name, fn in rows:
            fails += G3F.run_row(name, walk_cells if name == "host_walk_muted" else (name,), fn)
    finally:
        G3F.shut(host, client, back)
    return fails


def main():
    t0 = time.time()
    fails = boot_battle() + boot_campaign()
    print(f"test_host_options_kept: {'PASS' if not fails else 'FAIL'} in {time.time() - t0:.1f}s", flush=True)
    return 0 if not fails else 2


if __name__ == "__main__":
    sys.exit(main())
