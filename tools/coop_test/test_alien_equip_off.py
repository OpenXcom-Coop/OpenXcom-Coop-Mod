"""PvP alien equipment with the option off (boot equipment_off, gm2 STR_SMALL_SCOUT: the client plays the aliens,
seat 1; the host the X-COM soldiers, seat 0; the HOST's "Enable XCOM Equipment for Aliens in PVP" OFF, which the join
gives the client): with the option off the PvP alien seat has nothing to equip and sees vanilla's Turn-1 screen at
once, and turn 1 follows the X-COM host's OK with the aliens' gear untouched. A guard: it passes with or without the
alien seat's own PREV / NEXT cycle (test_alien_equip_cycle).

A's items are read on both machines before the host's OK and compared after the barrier; no item id is pinned.

Boot equipment_off (key 49068): host options {EnableXcomEquipmentAliensPVP: false}; set_seed 1, the client joins and
takes the Alien team (gamemode 2), repro_pvp_side_relative's gm2 drive without its last line (STR_SMALL_SCOUT); the
initial reads on both before the briefings close (A = the client seat's first unit owning an item, A_START, A_SPAWN);
the host's briefing OK -> its screen on H1, the unit it opens on; dismiss_client_briefing -> the client's equip entry
(a bounded wait for entryDone and a top other than BattlescapeState).
  alien_nothing_to_equip  the alien seat has nothing to equip: only_host_counted, alien_turn_screen_at_once
  turn_one_on_host_ok     turn 1 on the host's OK: turn_one_gear_untouched
Each row ends with a common cell (<row>_common): every hash bucket EQUAL, desyncSeen false on both, no new crash
file.

Boot guest_then_host (keys 49069, 49077): a player's own OFF still counts after it was a guest in another player's
lobby (issue #412). `guest` has every Multiplayer option that a join takes from the host set to the opposite of
`first`'s. `first` hosts a New Battle lobby (49069), the guest joins, presses DISCONNECT and is back on the server
list, without a visit to the main menu; `first` closes its lobby too. Then the guest presses HOST on that list
(49077), `first` joins it and takes the Alien team (gamemode 2), and they start the same battle.
  own_settings_back       in the lobby the guest's options show the host's values (guest_shows_host_values), after
                          DISCONNECT its own six are back (guest_has_own_values)
  own_setting_counts      in the battle the guest hosts, its OFF counts: session_off_on_both, no_alien_equip_screen
On a build that gives the own values back at the main menu only, guest_has_own_values, session_off_on_both and
no_alien_equip_screen fail.

Every cell of the first boot passes with or without that cycle. One EVIDENCE line per row, one PASS/FAIL line per cell, then the row
verdict; every row runs after a failure. A boot step past its bound prints ONE CAPTURE line and fails every row "boot".
Run it in the foreground to completion: one run is the result, with no skip path; exit 0 only when every cell passes,
else 2.

Run:  python tools/coop_test/test_alien_equip_off.py
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir  # noqa: E402
import session  # noqa: E402
import test_pvp_gm3 as G3F  # noqa: E402
import test_prebattle_equip as PEQ  # noqa: E402
import test_alien_equip as AE  # noqa: E402
import test_alien_equip_cycle as CY  # noqa: E402

SILENT_SKIP = "tests what the host does when its only other player is gone: with more players the game goes on or waits"

BER = AE.BER

KEY = "49068"
MISSION = "STR_SMALL_SCOUT"
HOST_OPTIONS = {"EnableXcomEquipmentAliensPVP": False}   # the host's session value (the join gives it to the client)
N_NO_OWN = "[coop-equip] client: no own soldier with an inventory"   # coopEquipPumpClient logs it once
ENTRY_S, LOG_S = 15, 5            # the client's equip entry and its log line (measured: 0.1 s)
ROWS = (("alien_nothing_to_equip", ("only_host_counted", "alien_turn_screen_at_once",
                                    "alien_nothing_to_equip_common")),
        ("turn_one_on_host_ok", ("turn_one_gear_untouched", "turn_one_on_host_ok_common")))

GUEST_KEY, OWN_KEY = "49069", "49077"
# every option the join takes from the host, with a value that is not its default
GUEST_OPTIONS = {"EnableXcomEquipmentAliensPVP": False, "EnableReactionFirePvp": False,
                 "EnableOtherPlayerFootsteps": False, "EnableHostOnlyTimeSpeed": True, "EnableResearchSync": True,
                 "UnbalancedCraftSoldiersLimit": True}
FIRST_OPTIONS = {k: not v for k, v in GUEST_OPTIONS.items()}
FROM_HOST = ("xcomEquipmentAliensPvp", "reactionFirePvp", "otherPlayerFootsteps", "hostOnlyTimeSpeed", "researchSync",
             "unbalancedCraftLimit")   # the same six in multiplayer_options_state
COOP_DLG_PLAYER_LEFT = 20              # the lobby host's window after its guest left
OWN_ROWS = (("own_settings_back", ("guest_shows_host_values", "guest_has_own_values")),
            ("own_setting_counts", ("session_off_on_both", "no_alien_equip_screen", "own_setting_counts_common")))


def setup_equipment_off(host, client):
    m = (host, client)
    ctx = {"gm": CY.lobby_drive(host, client, KEY, MISSION, "equipment_off")}
    ctx["initial"] = {gc.name: G3F.guarded("equipment_off", lambda gc=gc: AE.initial_reads(gc, CY.CLIENT_SEAT), m)
                      for gc in m}
    A = ctx["initial"]["host"]["A"]
    if A is None or A != ctx["initial"]["client"]["A"]:
        G3F.capture("equipment_off", f"initial {ctx['initial']} (want one A on both)", m)
        raise G3F.Miss("equipment_off")
    ctx["A"], ctx["log0"] = A, G3F.log_count(client, N_NO_OWN)
    ctx["H1"], ctx["hostScreenS"] = CY.host_screen(host, client, "equipment_off")
    G3F.guarded("equipment_off", lambda: session.dismiss_client_briefing(client), m)
    entered, ctx["clientEntryS"] = AE.wait_until(lambda: (AE.es(client, "equip") or {}).get("entryDone")
                                                 and G3F.top(client) != "BattlescapeState", ENTRY_S)
    if not entered:
        G3F.capture("equipment_off", f"the client's equip entry never ran (stacks {CY.stacks(host, client)})", m)
        raise G3F.Miss("equipment_off")
    _, ctx["logS"] = AE.wait_until(lambda: G3F.log_count(client, N_NO_OWN) > ctx["log0"], LOG_S)
    ctx["log1"] = G3F.log_count(client, N_NO_OWN)
    return ctx


def a_items(host, client, A):
    return [AE.items_of(AE.IT(host), A), AE.items_of(AE.IT(client), A)]


def row_alien_nothing_to_equip(host, client, ctx, crash0):
    A = ctx["A"]
    cnt = ((AE.es(host, "equip") or {}).get("counted") or [])[:2]
    st = CY.stacks(host, client)
    pa = [AE.pos(host, A), AE.pos(client, A)]
    ev = {k: ctx[k] for k in ("gm", "initial", "A", "H1", "hostScreenS", "clientEntryS", "logS")}
    ev.update(stacks=st, equip=[AE.es(host, "equip"), AE.es(client, "equip")], Apos=pa,
              AtileItems=[AE.on_tile(AE.IT(host), pa[0]), AE.on_tile(AE.IT(client), pa[1])],
              pile=(AE.es(host, "equip") or {}).get("pile"), clientView=PEQ.view_brief(AE.iv(client)))
    screen = G3F.top(client) == "NextTurnState" and not any("InventoryState" in s for s in st[1])
    return {"only_host_counted": (cnt == [True, False], f"host equip.counted[:2] {cnt} (want [true, false])"),
            "alien_turn_screen_at_once": (screen and ctx["log1"] == ctx["log0"] + 1,
                           f"client top {G3F.top(client)}, stack {st[1]} (want NextTurnState on top, no InventoryState); "
                           f"client log '{N_NO_OWN}' {ctx['log0']} -> {ctx['log1']} (want +1)"),
            "alien_nothing_to_equip_common": G3F.common(host, client, crash0)}, ev


def row_turn_one_on_host_ok(host, client, ctx, crash0):
    A = ctx["A"]
    before = a_items(host, client, A)
    ev = {"before": before, "A_START": [ctx["initial"]["host"]["A_START"], ctx["initial"]["client"]["A_START"]]}
    ok, detail = AE.barrier(host, client, host, client, ev)
    hashed = G3F.hash_now(host, client)
    after = a_items(host, client, A)
    ev.update(after=after, Apos=[AE.pos(host, A), AE.pos(client, A)])
    return {"turn_one_gear_untouched": (ok and after == before and before[0] == before[1] and hashed == "all buckets EQUAL",
                         f"{detail}; A {A}'s items after host {after[0]} client {after[1]} (want == before the host's OK "
                         f"{before[0]} on both); hash {hashed}"),
            "turn_one_on_host_ok_common": G3F.common(host, client, crash0, hashed)}, ev


FN = {"alien_nothing_to_equip": row_alien_nothing_to_equip, "turn_one_on_host_ok": row_turn_one_on_host_ok}


# ===================== boot guest_then_host =====================


def shown_options(gc):
    """The Multiplayer option values this machine's options page shows."""
    r = gc.ok({"cmd": "multiplayer_options_state"})["configured"]
    return {k: r[k] for k in FROM_HOST}


def session_value(gc):
    return gc.ok({"cmd": "multiplayer_options_state"})["runtime"]["xcomEquipmentAliensPvp"]


def join_lobby(host, joiner, key):
    joiner.ok({"cmd": "join_tcp", "ip": "127.0.0.1", "port": key, "player": BER.raw.CLIENT_PLAYER})
    for gc in (host, joiner):
        gc.wait_for(f"{gc.name} join popup", lambda gc=gc: session.has_state(gc, "Profile"))
        gc.ok({"cmd": "profile_ok"})
    host.wait_for("start offered", lambda: BER.raw.lobby(host).get("buttonVisible") or None)


def leave_lobby(gc):
    """The lobby's own DISCONNECT button; back on the server list the player came from."""
    session.click_widget_ready(gc, "DISCONNECT")
    gc.wait_for(f"{gc.name} back on the server list", lambda: G3F.top(gc) == "ServerList", timeout=15)


def setup_guest_then_host(guest, first):
    m, ctx, tag = (guest, first), {}, "guest_then_host"

    def visit():
        for gc in m:
            gc.spawn()
            gc.connect()
        ctx["own"] = shown_options(guest)
        BER.raw.skirmish_host(first, GUEST_KEY)
        BER.raw.skirmish_client_at_browser(guest)
        join_lobby(first, guest, GUEST_KEY)
        ctx["inLobby"], ctx["firstShows"] = shown_options(guest), shown_options(first)
        leave_lobby(guest)
        ctx["afterLeave"], ctx["stackAfterLeave"] = shown_options(guest), G3F.stack(guest)
        session.press_back_when_shown(first, "the guest left", codes=(COOP_DLG_PLAYER_LEFT,), timeout=15)
        leave_lobby(first)

    def own_battle():
        guest.ok({"cmd": "server_list_host"})
        guest.wait_for("host window", lambda: session.has_state(guest, "HostMenu"))
        guest.ok({"cmd": "host_menu_host", "visibility": 0, "server": "OwnSrv", "port": OWN_KEY, "player": "HostPlayer"})
        guest.wait_for("own lobby", lambda: session.has_state(guest, "LobbyMenu"))
        join_lobby(guest, first, OWN_KEY)
        r = guest.ok({"cmd": "lobby_set_team", "row": BER.gm2_row_for(guest, BER.raw.CLIENT_PLAYER), "team": "Alien"})
        ctx["gm"] = r.get("gamemode")
        guest.wait_for("the Alien side on the partner's lobby",
                       lambda: "Alien" in (BER.raw.lobby(first).get("playerTeams") or []) or None, timeout=15)
        CY.drive(guest, first, MISSION)
        ctx["H1"], ctx["hostScreenS"] = CY.host_screen(guest, first, tag)
        session.dismiss_client_briefing(first)
        first.wait_for("the alien player's equip entry", lambda: ((AE.es(first, "equip") or {}).get("entryDone")
                       and G3F.top(first) != "BattlescapeState") or None, timeout=ENTRY_S)

    G3F.guarded(tag, visit, m)
    G3F.guarded(tag, own_battle, m)
    return ctx


def row_own_settings_back(guest, first, ctx, crash0):
    own, seen, back = ctx["own"], ctx["inLobby"], ctx["afterLeave"]
    wrong = sorted(k for k in FROM_HOST if back[k] != own[k])
    # reaction fire is a PvP rule: a lobby with both players on X-COM's side sends it as on, `first`'s own value
    return {"guest_shows_host_values": (seen == ctx["firstShows"] and all(seen[k] != own[k] for k in FROM_HOST),
                                        f"in the lobby the guest's options {seen} (want the host's {ctx['firstShows']})"),
            "guest_has_own_values": (not wrong, f"after DISCONNECT (stack {ctx['stackAfterLeave']}) the guest's options "
                                     f"{back} (want its own {own}); wrong: {wrong}")}, dict(ctx)


def row_own_setting_counts(guest, first, ctx, crash0):
    vals = [session_value(guest), session_value(first)]
    cnt = ((AE.es(guest, "equip") or {}).get("counted") or [])[:2]
    st = CY.stacks(guest, first)
    ev = {"gm": ctx["gm"], "session": vals, "counted": cnt, "stacks": st, "alienView": PEQ.view_brief(AE.iv(first))}
    return {"session_off_on_both": (vals == [False, False], f"the battle's setting on host/joiner {vals} (want off, the "
                                    f"host's own, on both)"),
            "no_alien_equip_screen": (cnt == [True, False] and st[1][-1] == "NextTurnState"
                                      and "InventoryState" not in st[1],
                                      f"host equip.counted[:2] {cnt} (want [true, false]); the alien player's stack {st[1]} "
                                      f"(want NextTurnState on top, no InventoryState)"),
            "own_setting_counts_common": G3F.common(guest, first, crash0)}, ev


OWN_FN = {"own_settings_back": row_own_settings_back, "own_setting_counts": row_own_setting_counts}


def run_boot(tag, rows, fns, setup, host_dir, client_dir, host_options, client_options=None):
    """test_alien_equip's run_boot with both machines' options parameters."""
    host = GameClient("host", None, make_user_dir(host_dir, options=host_options))
    client = GameClient("client", None, make_user_dir(client_dir, options=client_options))
    crash0 = session._crash_log_snapshot()
    try:
        try:
            ctx = setup(host, client)
        except G3F.Miss:
            return G3F.fail_all(rows, f"boot (see the CAPTURE {tag} line)")
        return sum(G3F.run_row(row, order, lambda r=row: fns[r](host, client, ctx, crash0)) for row, order in rows)
    finally:
        G3F.shut(host, client)


def main():
    t0 = time.time()
    fails = run_boot("equipment_off", ROWS, FN, setup_equipment_off, "alien_equip_off_host", "alien_equip_off_client",
                     HOST_OPTIONS)
    fails += run_boot("guest_then_host", OWN_ROWS, OWN_FN, setup_guest_then_host, "alien_equip_off_guest",
                      "alien_equip_off_first", GUEST_OPTIONS, FIRST_OPTIONS)
    print("ALL ROWS PASS" if not fails else f"FAILED: {fails} cell(s)", flush=True)
    print(f"test_alien_equip_off: {'PASS' if not fails else 'FAIL'} in {time.time() - t0:.1f}s", flush=True)
    sys.exit(0 if not fails else 2)


if __name__ == "__main__":
    main()
