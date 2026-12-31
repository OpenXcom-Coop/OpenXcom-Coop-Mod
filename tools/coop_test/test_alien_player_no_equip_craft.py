"""Custom battle: a player on the aliens gets no EQUIP CRAFT, and soldiers it chose before never fight for X-COM (issue 485).

The host locks the craft (EQUIP CRAFT, confirm) and keeps one soldier on it. The joined player starts on X-COM, opens its
own EQUIP CRAFT and keeps one soldier, which the host then holds for the battle. Now the teams change in the lobby.

  xcom_button    on X-COM the joined player's lobby offers EQUIP CRAFT.
  alien_button   on the aliens it does not: with the host on X-COM (game mode 2), and with both on the aliens (4).
  other_way      with the host on the aliens and the joined player on X-COM (3) it is offered.
  own_crew       the battle starts in game mode 2: X-COM has the host's one soldier and no other, on both machines, and
                 every alien belongs to the joined player. The host held the joined player's one soldier until then.
  common         equal hashes, no difference seen, no new crash file.

Run:  python tools/coop_test/test_alien_player_no_equip_craft.py
Exit 0 = every cell passes; 2 = failure.
"""

import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir
import session
from session import battle_state
import pvp_fixture as PF
import test_host_combat as HC
import test_skirmish_client_squad as SQ

KEY = "48973"
CELLS = ("xcom_button", "alien_button", "other_way", "own_crew", "common")
CHOSE = "[coop-skirmish] host: seat 1 chose 1 soldier(s) for the craft"


def set_teams(host, client, host_team, client_team):
    """The host puts one row after the other on its team, each time until both lobbies show it."""
    want = PF.lobby_teams(host)
    for i, (player, team) in enumerate((("HostPlayer", host_team), ("ClientPlayer", client_team))):
        want[i] = team
        host.ok({"cmd": "lobby_set_team", "row": PF.row_for(host, player), "team": team})
        for gc in (host, client):
            gc.wait_for(f"teams {want}", lambda: PF.lobby_teams(gc) == want or None, timeout=15, interval=0.1)
    return host.ok({"cmd": "coop_sides"})["sessionGamemode"]


def button(client, shown):
    """(is EQUIP CRAFT offered, how long it took): waits up to 5 s for `shown`, then keeps what is there."""
    t0 = time.time()
    while time.time() - t0 < 5:
        now = bool(SQ.lobby(client).get("buttonVisible"))
        if now == shown:
            break
        time.sleep(0.1)
    return now, round(time.time() - t0, 1)


def host_said(host, line):
    with open(os.path.join(host.user_dir, "openxcom.log"), encoding="utf-8", errors="replace") as f:
        return line in f.read()


def run(host, client, crash0, ev):
    cells = {}
    HC.bring_up_lobby_roster_pinned(host, client, KEY)
    host.ok({"cmd": "lobby_action"})
    host.wait_for("the battle settings", lambda: SQ.top(host) == "NewBattleState" or None, timeout=60)
    host.ok({"cmd": "newbattle_equip"})
    host.wait_for("the question before the craft", lambda: host.cmd({"cmd": "coop_dialog_info"}).get("code")
                  == SQ.CONFIRM_EQUIP_CRAFT or None, timeout=20)
    host.ok({"cmd": "coop_dialog_yes"})
    host.wait_for("the host's craft", lambda: session.has_state(host, "CraftInfoState"), timeout=20)
    ev["host"] = SQ.keep_one(host, "host")
    host.ok({"cmd": "dismiss_popup"})
    host.wait_for("the battle settings again", lambda: SQ.top(host) == "NewBattleState" or None, timeout=20)

    offered = client.wait_for("EQUIP CRAFT on X-COM", lambda: SQ.lobby(client).get("buttonVisible") or None, timeout=30)
    cells["xcom_button"] = (bool(offered), f"offered {offered}")
    client.ok({"cmd": "lobby_action"})
    client.wait_for("the joined player's craft", lambda: session.has_state(client, "CraftInfoState"), timeout=20)
    ev["client"] = SQ.keep_one(client, "client")
    client.ok({"cmd": "dismiss_popup"})
    client.wait_for("its lobby again", lambda: SQ.top(client) == "LobbyMenu" or None, timeout=20)
    host.wait_for("the joined player's soldier at the host", lambda: host_said(host, CHOSE) or None, timeout=20)

    # the host opens the lobby again from the battle settings, changes the teams there and goes back
    host.ok({"cmd": "newbattle_coop"})
    host.wait_for("the host's lobby", lambda: SQ.top(host) == "LobbyMenu" or None, timeout=20)
    host.wait_for("both players in it", lambda: len(PF.lobby_teams(host)) == 2 or None, timeout=20)
    seen = {}
    for teams, shown in ((("Alien", "Alien"), False), (("Alien", "XCOM"), True), (("XCOM", "Alien"), False)):
        mode = set_teams(host, client, *teams)
        seen[mode] = button(client, shown)
    ev["buttons"] = seen
    cells["alien_button"] = (seen[4][0] is False and seen[2][0] is False, f"offered in mode 4 {seen[4]}, in mode 2 {seen[2]} "
                                                                          f"(want no, no)")
    cells["other_way"] = (seen[3][0] is True, f"offered in mode 3 {seen[3]} (want yes)")

    host.ok({"cmd": "lobby_action"})
    host.wait_for("the battle settings with the teams", lambda: SQ.top(host) == "NewBattleState" or None, timeout=20)
    host.ok({"cmd": "newbattle_ok"})
    session.briefings_to_battlescape(host, client)
    xcom, aliens = {}, {}
    for gc in (host, client):
        units = battle_state(gc).get("units") or []
        xcom[gc.name] = sorted((u.get("id"), u.get("coop")) for u in units if u.get("originalFaction") == 0)
        aliens[gc.name] = sorted({u.get("coop") for u in units if u.get("originalFaction") == 1})
    want = [(ev["host"]["kept"], 0)]
    cells["own_crew"] = (xcom == {"host": want, "client": want} and aliens == {"host": [1], "client": [1]},
                         f"X-COM (id, seat) {xcom} (want {want} on both); seats of the aliens {aliens} (want [1])")
    cells["common"] = SQ.common(host, client, crash0)
    return cells


def main():
    crash0 = session._crash_log_snapshot()
    host = GameClient("host", 1, make_user_dir("alien_no_equip_craft_host"))
    client = GameClient("client", 2, make_user_dir("alien_no_equip_craft_client"))
    ev, failed = {}, []
    try:
        for gc in (host, client):
            gc.spawn()
        for gc in (host, client):
            gc.connect()
        cells = run(host, client, crash0, ev)
        print(f"EVIDENCE: {json.dumps(ev, sort_keys=True, default=str)}", flush=True)
        for c in CELLS:
            ok, detail = cells[c]
            print(f"{'PASS' if ok else 'FAIL'} {c}: {detail}", flush=True)
            if not ok:
                failed.append(c)
    finally:
        for gc in (host, client):
            gc.shutdown()
    print(f"\ntest_alien_player_no_equip_craft: {len(CELLS) - len(failed)}/{len(CELLS)} cells passed (fail={failed})")
    return 0 if not failed else 2


if __name__ == "__main__":
    sys.exit(main())
