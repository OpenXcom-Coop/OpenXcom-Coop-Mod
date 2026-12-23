"""The six Multiplayer settings that a session takes from the host hold on the second player's machine for the whole
session: after CANCEL, OK and Restore Defaults on the options screens, and after a return to the running New Battle in a
new process. The player's own values stay in the player's options.cfg and count again after the session.

One host, one New Battle (test_footsteps' bring-up, key 49212). Every setting of the client's options.cfg is the opposite
of the host's. Reaction fire in PvP is on for the host: a co-op battle always has reaction fire. `page` = what the
Multiplayer page shows, `session` = what the game uses (multiplayer_options_state).
  joined            in the battle: page and session are the host's, the file has the client's own values
  after_cancel      the client opens the Multiplayer page and presses CANCEL: the same three
  after_ok          the client opens it and presses OK: the same three
  after_defaults    the client opens it, RESTORE DEFAULTS, YES: page and session are the host's, the file has the defaults
  left              the client leaves for the main menu: the page shows the defaults it chose
  returned          the client's game starts again with the client's own options.cfg and joins the running battle; the host
                    presses RESUME: page and session are the host's, the file has the client's own values
  host_walk_muted   test_footsteps' row: the host has the partner's footsteps off, so its walk is silent on the client
  left_again        the client leaves for the main menu: the page shows the client's own values
Without the session's protection of the settings after_cancel, after_ok, after_defaults and left fail; when the return to a running
battle does not bring the host's settings, returned and host_walk_muted fail.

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
import session  # noqa: E402
import test_footsteps as F  # noqa: E402
import test_pvp_gm3 as G3F  # noqa: E402
import test_skirmish_rejoin_battle as RB  # noqa: E402
from test_synced_options_ui import click_exact, read_key, top_is  # noqa: E402

KEY = "49212"
# option in options.cfg -> [name in multiplayer_options_state, the host's value, the game's default]
SIX = {"EnableOtherPlayerFootsteps": ["otherPlayerFootsteps", False, True],
       "EnableReactionFirePvp": ["reactionFirePvp", True, True],
       "EnableXcomEquipmentAliensPVP": ["xcomEquipmentAliensPvp", True, False],
       "EnableHostOnlyTimeSpeed": ["hostOnlyTimeSpeed", False, False],
       "EnableResearchSync": ["researchSync", False, False],
       "UnbalancedCraftSoldiersLimit": ["unbalancedCraftLimit", False, False]}
HOST = {k: v[1] for k, v in SIX.items()}
OWN = {k: not v[1] for k, v in SIX.items()}
DEFAULTS = {k: v[2] for k, v in SIX.items()}
STEP_S = 30


def seen(gc):
    """{page, session, file}: the six values as this machine's options page, its session and its options.cfg hold them."""
    r = gc.ok({"cmd": "multiplayer_options_state"})
    with open(os.path.join(gc.user_dir, "options.cfg"), encoding="utf-8") as f:
        text = f.read()
    return {"page": {k: r["configured"][v[0]] for k, v in SIX.items()},
            "session": {k: r["runtime"][v[0]] for k, v in SIX.items()},
            "file": {k: re.findall(r"^\s*%s:\s*(\w+)" % k, text, re.M) == ["true"] for k in SIX}}


def verdict(name, gc, **want):
    got = seen(gc)
    off = {part: {k: got[part][k] for k in SIX if got[part][k] != values[k]} for part, values in want.items()}
    off = {part: d for part, d in off.items() if d}
    return {name: (not off, f"settings that differ from what they should be: {off or 'none'}")}, {"got": got}


def click(gc, caption):
    ev = {}
    if not click_exact(gc, caption, ev, timeout=STEP_S):
        raise AssertionError(f"{gc.name}: no {caption} button: {ev}")


def wait_top(gc, name):
    gc.wait_for(name, lambda: top_is(gc, name) or None, timeout=STEP_S)


def open_page(gc):
    wait_top(gc, "BattlescapeState")
    gc.ok({"cmd": "inject_input", "kind": "key", "key": read_key(gc.user_dir, "keyBattleOptions")})
    wait_top(gc, "PauseState")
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


def leave(name, host, gc, own):
    RB.drop_client_mid_battle(host, gc)
    return verdict(name, gc, page=own)


def returned(host, gc):
    gc.spawn()
    gc.connect()
    RB.rejoin_skirmish(gc, KEY)
    gc.wait_for("the client back in the battle", lambda: RB.in_battle_save(gc) or None, timeout=60)

    def resume():
        if session.has_state(host, "Profile"):
            host.cmd({"cmd": "profile_ok"})
            return None
        return RB.dialog(host).get("backVisible") or None
    host.wait_for("RESUME on the host", resume, timeout=60)
    host.ok({"cmd": "coop_dialog_back"})
    for m in (host, gc):
        wait_top(m, "BattlescapeState")
    session.wait_host_idle(host, gc, timeout=STEP_S)
    return verdict("returned", gc, page=HOST, session=HOST, file=OWN)


def main():
    t0, fails = time.time(), 0
    host = GameClient("host", None, make_user_dir("host_options_kept_host", options=HOST))
    client = GameClient("client", None, make_user_dir("host_options_kept_client", options=OWN))
    back = GameClient("client", None, make_user_dir("host_options_kept_back", options=OWN))
    walk_cells = dict(F.ROWS)["host_walk_muted"]
    try:
        F.bring_up(host, client, KEY)
        crash0 = session._crash_log_snapshot()
        rows = [("joined", lambda: verdict("joined", client, page=HOST, session=HOST, file=OWN)),
                ("after_cancel", lambda: after_cancel(client)), ("after_ok", lambda: after_ok(client)),
                ("after_defaults", lambda: after_defaults(client)),
                ("left", lambda: leave("left", host, client, DEFAULTS)),
                ("returned", lambda: returned(host, back)),
                ("host_walk_muted", lambda: F.row_host_walk_muted(host, back, crash0)),
                ("left_again", lambda: leave("left_again", host, back, OWN))]
        for name, fn in rows:
            fails += G3F.run_row(name, walk_cells if name == "host_walk_muted" else (name,), fn)
    finally:
        G3F.shut(host, client, back)
    print(f"test_host_options_kept: {'PASS' if not fails else 'FAIL'} in {time.time() - t0:.1f}s", flush=True)
    return 0 if not fails else 2


if __name__ == "__main__":
    sys.exit(main())
