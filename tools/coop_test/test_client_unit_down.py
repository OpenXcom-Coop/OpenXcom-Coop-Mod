"""test_client_unit_down.py: a player's own windows and aiming end when the soldier they belong to goes down.

Both players act in the same turn, so the host can knock out the second player's selected soldier while the second
player has a window open for it or is aiming with it. The window keeps a pointer to the current action, whose soldier
the client clears when it goes down: a click in a window that stayed open read a null soldier and ended the game. The
host's machine closes these windows (test_host_screens.py, knockout_closes_menu); this is the client's side, and the
waypoints of a guided missile on both.

ONE boot: the terror skirmish (STR_TERROR_MISSION, map seed 1, parallel turns, AI pinned neutral) with the
Coop_Spray_Test mod (it gives every soldier skills, for the skill menu), lobby key 48906. Seven soldiers are aboard:
the host keeps one (H), the client has one victim per row and one soldier (N) to go on with after each row. In every row
the victim stands on (24,23,0) with 5 health, next to the host's soldier H with a stun rod; the client's real UI opens
the window or places the waypoints; then H hits it (battle_fire melee, seed 1) and it is out on both machines. Rows:
  action_menu   a rifle, its action menu open.
  prime         a grenade, the timer window open over the action menu: both windows close.
  medikit       the medi-kit window open.
  skill         the skill menu open.
  launch        a blaster launcher with two waypoints placed: no waypoint, no Launch button, not aiming, the normal
                pointer.
  host_launch   the same on the host: H aims, N (the client's order, the stun rod) puts H out. Runs last.
Every row then asserts that the game still runs, that the stack holds none of the row's windows and that nothing is
selected; every client row that TAB selects N, whose turn order runs. hash_now full, desyncSeen false on both.

When a window did not close, the row clicks in it as the player would, so a run without the fix shows what happens then.
`--row NAME` runs one row (a crash ends the boot for the rows after it).

One EVIDENCE line and one PASS / FAIL line per row; every row runs after a failure. Exit 0 only when every row passes,
else 2. Run:  python tools/coop_test/test_client_unit_down.py [--row NAME]
"""

import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir  # noqa: E402
import session  # noqa: E402
from session import battle_state, event_state, assert_hash_clean, pin_ai_neutral  # noqa: E402
import test_host_combat as HC  # noqa: E402
import test_client_shoot as CSH  # noqa: E402
import test_client_grenade as CG  # noqa: E402
import test_client_rules as CR  # noqa: E402
from test_inventory import stack  # noqa: E402
from test_client_items import dismiss_host_box  # noqa: E402
from test_seat_pacing import tab_select, SDLK_HOME  # noqa: E402
from test_turn_baton import RHAND_NTH, click_nth  # noqa: E402

KEY = "48906"
V_TILE, V_DIR = (24, 23, 0), 4    # test_host_screens' knockout tiles: the attacker south of its target
H_TILE, H_DIR = (24, 24, 0), 0
V_HEALTH, SEED_KO = 5, 1          # one stun rod hit puts it out
TU_MAX = 255
KEY_ROW1 = 49                     # the first row of a menu, and MedikitState's / SkillMenuState's first key
KEY_HEAL, KEY_FUSE_0 = 51, 48
CT_NORMAL = 1
WAYPOINT = (24, 20, 0)            # floor north of the victim, on screen with the camera on it
BAD = ("ActionMenuState", "PrimeGrenadeState", "MedikitState", "SkillMenuState")


def units(gc):
    return session.units_by_id(battle_state(gc))


def alive(gc):
    return gc.proc is not None and gc.proc.poll() is None


def wait_top(gc, name, timeout=5):
    gc.wait_for(f"{gc.name}: {name} on top", lambda: (stack(gc) or [None])[-1] == name or None, timeout=timeout)


def open_menu(client, uid):
    assert tab_select(client, uid), f"TAB never selected {uid} on {client.name}"
    CG.cancel_client_targeting(client)
    click_nth(client, RHAND_NTH)
    wait_top(client, "ActionMenuState")


def open_action_menu(client, uid):
    open_menu(client, uid)


def open_prime(client, uid):
    open_menu(client, uid)
    CSH.press(client, KEY_ROW1)
    wait_top(client, "PrimeGrenadeState")


def open_medikit(client, uid):
    open_menu(client, uid)
    CSH.press(client, KEY_ROW1)
    wait_top(client, "MedikitState")


def open_skill(client, uid):
    assert tab_select(client, uid), f"TAB never selected {uid} on {client.name}"
    CG.cancel_client_targeting(client)
    nth = CR.skills_nth(client)
    assert nth is not None, "the SKILLS button is not visible on the client"
    click_nth(client, nth)
    wait_top(client, "SkillMenuState")


def way_click(client, t):
    r = client.cmd({"cmd": "map_tile_click", "x": t[0], "y": t[1], "z": t[2]})
    assert r.get("verified") and r.get("clicked"), f"precondition: click on {t}: {r}"
    time.sleep(0.3)


def aim_launch(client, uid):
    open_menu(client, uid)
    CSH.press(client, KEY_ROW1)
    wait_top(client, "BattlescapeState")
    client.ok({"cmd": "battle_camera_center", "x": WAYPOINT[0], "y": WAYPOINT[1], "z": WAYPOINT[2]})
    time.sleep(0.4)
    for _ in range(2):
        way_click(client, WAYPOINT)
    assert aim_view(client)["waypoints"] == 2 and CG.launch_button_nth(client) is not None, (
        f"precondition: two waypoints and the Launch button: {aim_view(client)}")


def aim_view(client):
    bs = battle_state(client)
    return {"waypoints": bs.get("currentActionWaypoints"), "targeting": bs.get("currentActionTargeting"),
            "cursorType": bs.get("cursorType"), "cursorVisible": bs.get("cursorVisible"),
            "launchButton": CG.launch_button_nth(client) is not None if alive(client) else None}


def key_presser(key):
    return lambda client: CSH.press(client, key)


def press_launch(client):
    nth = CG.launch_button_nth(client)
    if nth is not None:
        click_nth(client, nth)


ROWS = {
    # name: (item, ammo, open, what the player presses when it did not close)
    "action_menu": ("STR_RIFLE", "STR_RIFLE_CLIP", open_action_menu, key_presser(KEY_ROW1)),
    "prime": ("STR_GRENADE", None, open_prime, key_presser(KEY_FUSE_0)),
    "medikit": ("STR_MEDI_KIT", None, open_medikit, key_presser(KEY_HEAL)),
    "skill": ("STR_RIFLE", "STR_RIFLE_CLIP", open_skill, key_presser(KEY_ROW1)),
    "launch": ("STR_BLASTER_LAUNCHER", "STR_BLASTER_BOMB", aim_launch, press_launch),
}
HOST_ROW = "host_launch"
NAMES = list(ROWS) + [HOST_ROW]
AIM_OVER = {"waypoints": 0, "targeting": False, "cursorType": CT_NORMAL, "cursorVisible": True, "launchButton": False}


def give(host, client, uid, item, ammo):
    req = {"cmd": "battle_give", "unit": uid, "item": item, "clear_hands": True}
    if ammo:
        req["ammo"] = ammo
    return CSH.both(host, client, req, ("weaponId", "ammoId"))["weaponId"]


def place(host, client, uid, t, d):
    CSH.both(host, client, {"cmd": "battle_teleport_unit", "unit": uid, "x": t[0], "y": t[1], "z": t[2], "dir": d},
             ("to", "dir"))


def ended_by_press(gc, act):
    """The press, then whether it ended the game: a crash writes its report first, so the process gets time to go."""
    act(gc)
    time.sleep(1.5)
    try:
        stack(gc)
        return False
    except (OSError, RuntimeError, ValueError):
        deadline = time.time() + 15
        while alive(gc) and time.time() < deadline:
            time.sleep(0.25)
        return True


def dismiss_client_box(client):
    out = []
    for _ in range(3):
        st = stack(client)
        if not st or "Infobox" not in st[-1]:
            break
        out.append(st[-1])
        if st[-1] == "InfoboxOKState":
            client.cmd({"cmd": "click_widget", "match": "ok"})
        else:
            client.cmd({"cmd": "dismiss_popup"})
        time.sleep(0.3)
    return out


def stage_victim(host, client, v, item, ammo, attacker):
    place(host, client, v, V_TILE, V_DIR)  # first: the last row's victim comes from the attacker's tile
    place(host, client, attacker, H_TILE, H_DIR)
    give(host, client, v, item, ammo)
    CSH.both(host, client, {"cmd": "battle_set_unit_state", "unit": v, "health": V_HEALTH, "stun": 0, "tu": TU_MAX},
             ("health", "stun", "tu"))
    CSH.both(host, client, {"cmd": "battle_set_unit_state", "unit": attacker, "tu": TU_MAX}, ("tu",))
    session.wait_host_idle(host, client, timeout=20)


def wait_down(host, client, v):
    client.wait_for("the victim out on both", lambda: all((units(gc).get(v) or {}).get("isOut")
                                                          for gc in (host, client)) or None, timeout=20)
    time.sleep(0.5)


def clean_fails(host, client, name):
    out = []
    session.wait_host_idle(host, client, timeout=20)
    try:
        assert_hash_clean(host, client, full=True, what=f"client_unit_down {name}")
    except AssertionError as e:
        out.append(f"hash_now full not clean: {CSH.short(e, 300)}")
    ds = [event_state(gc).get("desyncSeen") for gc in (host, client)]
    if ds != [False, False]:
        out.append(f"desyncSeen host/client {ds} (want False/False)")
    return out


def row(host, client, ctx, name):
    item, ammo, opener, act = ROWS[name]
    v, h = ctx["victim"][name], ctx["h"]
    ev, fails = {"victim": v}, []
    stage_victim(host, client, v, item, ammo, h)
    opener(client, v)
    ev["open"] = {"stack": stack(client), "aim": aim_view(client)}
    host.ok({"cmd": "set_seed", "seed": SEED_KO})
    fire = host.cmd({"cmd": "battle_fire", "unit": h, "mode": "melee", "target": v})
    assert fire.get("ok"), f"precondition: the host's stun rod: {fire}"
    wait_down(host, client, v)
    ev["down"] = {"stack": stack(client), "selectedId": battle_state(client).get("selectedId")}
    left = [s for s in ev["down"]["stack"] if s in BAD]
    if left:
        fails.append(f"the client's stack after its soldier went down: {ev['down']['stack']} (want none of {left})")
        if ended_by_press(client, act):
            fails.append(f"the client's game ended on the press in the open window (exit code {client.proc.poll()})")
            return fails, ev
        ev["afterPress"] = {"stack": stack(client), "aim": aim_view(client)}
    box = []
    dismiss_host_box(host, box)
    ev["boxes"] = {"host": box, "client": dismiss_client_box(client)}
    fails += aim_over_fails(client, act if name == "launch" else None, ev)
    session.wait_host_idle(host, client, timeout=20)
    if ev["down"]["selectedId"] != -1:
        fails.append(f"client selectedId {ev['down']['selectedId']} after the soldier went down (want -1)")
    go_on(host, client, ctx, ev, fails)
    return fails + clean_fails(host, client, name), ev


def aim_over_fails(gc, act, ev):
    """Nothing is being aimed on the battle screen; when the Launch button is still there, its click as well."""
    ev["aim"] = aim_view(gc)
    if ev["aim"] == AIM_OVER:
        return []
    fails = [f"{gc.name} aiming after the soldier went down: {ev['aim']} (want {AIM_OVER})"]
    if act and ev["aim"]["launchButton"]:
        if ended_by_press(gc, act):
            return fails + [f"{gc.name}: the game ended on the Launch click (exit code {gc.proc.poll()})"]
        ev["afterPress"] = aim_view(gc)
        fails.append(f"{gc.name} after the Launch click: {ev['afterPress']}")
    return fails


def host_row(host, client, ctx, name):
    v, n = ctx["h"], ctx["next"]
    ev, fails = {"victim": v}, []
    rod = give(host, client, n, "STR_STUN_ROD", None)
    stage_victim(host, client, v, "STR_BLASTER_LAUNCHER", "STR_BLASTER_BOMB", n)
    aim_launch(host, v)
    ev["open"] = {"stack": stack(host), "aim": aim_view(host)}
    host.ok({"cmd": "set_seed", "seed": SEED_KO})
    at = {"x": V_TILE[0], "y": V_TILE[1], "z": V_TILE[2]}
    client.ok({"cmd": "battle_intent", "kind": "melee", "actor": n,
               "plan": {"weapon": rod, "target": at, "terrainPart": 0, "targetUnit": v, "targetPos": at}})
    wait_down(host, client, v)
    ev["down"] = {"stack": stack(host), "selectedId": battle_state(host).get("selectedId")}
    box = []
    dismiss_host_box(host, box)
    ev["boxes"] = {"host": box, "client": dismiss_client_box(client)}
    fails += aim_over_fails(host, press_launch, ev)
    if not alive(host):
        return fails, ev
    if ev["down"]["selectedId"] != -1:
        fails.append(f"host selectedId {ev['down']['selectedId']} after the soldier went down (want -1)")
    return fails + clean_fails(host, client, name), ev


def go_on(host, client, ctx, ev, fails):
    """The player goes on with another soldier: TAB, then a turn order."""
    ok = tab_select(client, ctx["next"])
    d0 = units(client)[ctx["next"]]["direction"]
    want_d = (d0 + 1) % 8
    CSH.set_tu_both(host, client, ctx["next"], TU_MAX)
    session.send_turn(client, ctx["next"], want_d)
    try:
        client.wait_for("the next soldier's turn order ran on both",
                        lambda: all(units(gc)[ctx["next"]]["direction"] == want_d for gc in (host, client)) or None,
                        timeout=10)
    except Exception as e:
        fails.append(f"the next soldier's turn order did not run: {CSH.short(e, 200)}")
    ev["next"] = {"tab": ok, "stack": stack(client), "aim": aim_view(client)}
    if not ok or stack(client)[-1] != "BattlescapeState":
        fails.append(f"the next soldier: {ev['next']} (want it selected with the battle screen on top)")


def boot(host, client):
    HC.bring_up_lobby_roster_pinned(host, client, KEY)
    seated = {}
    session.drive_to_battlescape(host, client, seated, mission=HC.MISSION, seat_count=len(ROWS) + 1,
                                 pre_ok=lambda h: h.ok({"cmd": "set_seed", "seed": HC.SEED_MAP}))
    assert pin_ai_neutral(host, client, tag="client_unit_down"), "pin_ai_neutral pinned nothing"
    us = [u for u in battle_state(host)["units"] if u.get("faction") == session.FACTION_PLAYER and not u.get("isOut")]
    mine = sorted(u["id"] for u in us if u.get("coop") == session.COOP_SEAT_1)
    hosts = sorted(u["id"] for u in us if u.get("coop") == 0)
    print(f"[client_unit_down] client soldiers {mine}, host soldiers {hosts}", flush=True)
    assert len(mine) == len(ROWS) + 1 and hosts, f"client soldiers {mine}, host soldiers {hosts}"
    give(host, client, hosts[0], "STR_STUN_ROD", None)
    session.wait_host_idle(host, client, timeout=30)
    assert_hash_clean(host, client, full=True, what="client_unit_down bring-up")
    return {"victim": dict(zip(ROWS, mine)), "next": mine[-1], "h": hosts[0]}


def main():
    names = NAMES
    if "--row" in sys.argv:
        names = [sys.argv[sys.argv.index("--row") + 1]]
    t0 = time.time()
    host = GameClient("host", 49994, make_user_dir("client_unit_down_host", mods=[CR.MOD_DIR]))
    client = GameClient("client", 49995, make_user_dir("client_unit_down_client", mods=[CR.MOD_DIR]))
    failed = []
    try:
        ctx, why = None, "boot failed"
        try:
            ctx = boot(host, client)
        except Exception as e:
            print(f"CAPTURE boot: {type(e).__name__}: {str(e)[:800]}", flush=True)
        for name in names:
            ev = {}
            if ctx is None or not alive(client) or not alive(host):
                fails = [why if ctx is None else "a game is not running any more"]
            else:
                try:
                    fails, ev = (host_row if name == HOST_ROW else row)(host, client, ctx, name)
                except Exception as e:  # every row runs after a failure
                    fails = [f"{type(e).__name__}: {CSH.short(e, 600)}"]
            print(f"EVIDENCE {name}: {json.dumps(ev, sort_keys=True, default=str)}", flush=True)
            print(f"{'PASS' if not fails else 'FAIL'} {name}{': ' + '; '.join(fails) if fails else ''}", flush=True)
            if fails:
                failed.append(name)
    finally:
        for gc in (host, client):
            try:
                gc.shutdown()
            except Exception as e:
                print(f"[client_unit_down] shutdown {gc.name}: {CSH.short(e, 200)}", flush=True)
    print(f"\ntest_client_unit_down: {len(names) - len(failed)}/{len(names)} rows passed (fail={failed}) in "
          f"{time.time() - t0:.1f}s", flush=True)
    return 0 if not failed else 2


if __name__ == "__main__":
    sys.exit(main())
