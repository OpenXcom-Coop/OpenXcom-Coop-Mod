"""PvP campaign resume:
  - gm2 mid-battle: the released game's gm2 battle save (fixtures/pvp_gm2_battle.sav)
    is upgraded first (upgrade_run, the runner the load's upgrade dialog starts:
    success), then the upgraded file converts at the host's menu load and resumes
    through the real host window (host_menu_host): verify BOTH in battle.
  - gm3 mid-battle: the released game's gm3 battle save holds no alien world, so the host's menu load
    refuses it with the repair line: test_old_pvp_gm3_refused's old_gm3 row check, host only.
  - geoscape [P4]: bring up a gm2 campaign, save it, resume with fresh processes.
    Game mode 2 plays on the host's one world: the save embeds no world of the
    alien player (no coopClientSaves), and the resumed alien client holds the
    host's world - a replica with exactly the host's bases and wallet (shown
    $1 000), equal world checksums - and no world of its own (no host copy of
    the alien player's world on either machine), while the host's own
    base+roster come back intact.

Run:  python tools/coop_test/test_pvp_campaign_resume.py
Exit 0 = pass; 2 = failure.
"""

import os, sys, time, shutil
import yaml
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir
import session
import pvp_fixture
import test_old_battle_resume as OB  # upgrade_save: the save upgrade the load's dialog starts
import test_old_pvp_gm3_refused as GM3_REFUSED  # the gm3 leg's refusal check (its old_gm3 row)

SHOWN_FUNDS = 1000  # the funds the alien player is shown
WORLD_S = 15.0      # the resumed alien client's world equals the host's within this bound

PORT = "49229"  # this file's own lobby key (48003 is used by other PvP files)
FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures")

def _states(gc):
    return [s.replace("class OpenXcom::", "") for s in gc.cmd({"cmd":"get_state"})["states"]]
def _has(gc, name): return any(name in s for s in _states(gc))
def _fail(fails, msg): print(f"  FAIL {msg}"); fails.append(msg)

def resume_campaign_battle(host, client, save_file, port, host_name="HostPlayer", client_name="ClientPlayer", timeout=120,
                           interval=2.0):
    """session.resume_campaign_battle copied with ONE change: the host's START HOST goes through the real host window
    (host_menu_host visibility 0 -> HostMenu::hostTCPGame), not the host_tcp test command, so the resume passes the host
    window's PvP-mode keep. The same copy as test_campaign_resume_gm2.py."""
    host.ok({"cmd": "load_save_menu", "file": save_file})
    host.wait_for("host window (battle resume)", lambda: session.has_state(host, "HostMenu"))
    host.ok({"cmd": "host_menu_host", "visibility": 0, "server": "TestSrv", "port": port, "player": host_name})
    host.wait_for("resume lobby", lambda: session.has_state(host, "LobbyMenu"))
    ls = host.ok({"cmd": "lobby_state"})
    assert ls["lobbyMode"] == 2, f"expected resume lobby, got {ls}"
    client.ok({"cmd": "join_tcp", "ip": "127.0.0.1", "port": port, "player": client_name})
    client.wait_for("client resume lobby", lambda: session.has_state(client, "LobbyMenu"))
    session.resume_campaign_via_button(host, client_name)
    deadline = time.time() + timeout
    while time.time() < deadline:
        if host.cmd({"cmd": "battle_state"}).get("inBattle") and client.cmd({"cmd": "battle_state"}).get("inBattle"):
            print("battle resume: BOTH machines report inBattle")
            return
        time.sleep(interval)
    raise TimeoutError(f"battle resume: both machines did not enter the battle within {timeout}s: host {session.states(host)[-3:]} / "
                       f"client {session.states(client)[-3:]}")

def test_resume(fails, save_file, tag):
    print(f"\n--- resume {tag} ---")
    host_dir = make_user_dir(f"pvp_res_v2_{tag}_host")
    client_dir = make_user_dir(f"pvp_res_v2_{tag}_client")
    src = os.path.join(FIXTURES, save_file)
    dst_dir = os.path.join(host_dir, "xcom1")
    os.makedirs(dst_dir, exist_ok=True)
    shutil.copy2(src, os.path.join(dst_dir, save_file))

    host = GameClient("host", 49580, host_dir)
    client = GameClient("client", 49581, client_dir)
    try:
        host.spawn(); host.connect(); client.spawn(); client.connect()
        ev = {}
        ok, upgraded, why = OB.upgrade_save(host, save_file, ev, tag)
        if not ok:
            _fail(fails, f"{tag}: {why}")
            return
        print(f"PASS {tag}: the release-made save upgraded to {upgraded}")
        resume_campaign_battle(host, client, upgraded, port=PORT,
                               host_name="HostPlayer", client_name="ClientPlayer",
                               timeout=240)
        for gc, label in ((host, "host"), (client, "client")):
            bs = gc.ok({"cmd": "battle_state"})
            st = _states(gc)
            if not bs.get("inBattle"):
                _fail(fails, f"{tag}: {label} not in battle (top={st[-3:]})")
                return
            print(f"PASS {tag}: {label} inBattle, top={st[-1].split('::')[-1]}")
    except Exception as e:
        print(f"[ERROR] {tag}: {e}")
        _fail(fails, str(e))
    finally:
        host.shutdown(); client.shutdown()

def test_gm3_refused(fails):
    """gm3 mid-battle leg: the released game's gm3 battle save carries no world of the alien player, so the host's menu
    load refuses it and ONLY that refusal names where to ask for a repair. One host, no client (the refusal comes before
    any session). The check is test_old_pvp_gm3_refused's old_gm3 row: GM3_REFUSED.load (ErrorMessageState the top, no
    HostMenu / LobbyMenu / BattlescapeState, 1 refusal line, 0 convert lines), GM3_REFUSED.text_bad (the box and the log
    field == GM3_REFUSED.TEXT_GM3), GM3_REFUSED.press_ok (the real OK -> MainMenuState)."""
    tag = "gm3"
    print(f"\n--- resume {tag}: the released game's gm3 battle save is refused at the menu load ---")
    host_dir = make_user_dir(f"pvp_res_v2_{tag}_host")
    dst_dir = os.path.join(host_dir, "xcom1")
    os.makedirs(dst_dir, exist_ok=True)
    shutil.copy2(os.path.join(FIXTURES, "pvp_gm3_battle.sav"), os.path.join(dst_dir, "pvp_gm3_battle.sav"))
    host = GameClient("host", None, host_dir)
    try:
        host.spawn(); host.connect()
        ev = {}
        b, bad = GM3_REFUSED.load(host, "old_gm3", ev)
        bad += GM3_REFUSED.text_bad(b, ev["log"], GM3_REFUSED.TEXT_GM3)
        if b is not None:
            bad += GM3_REFUSED.press_ok(host, ev)
        if bad:
            _fail(fails, f"{tag}: " + "; ".join(bad))
        else:
            print(f"PASS {tag}: refused at the menu load with the repair line (box after {ev['boxS']} s; 1 refusal line, "
                  f"0 convert lines); OK -> MainMenuState after {ev['ok']['s']} s")
    except Exception as e:
        print(f"[ERROR] {tag}: {e}")
        _fail(fails, f"{tag}: {e}")
    finally:
        host.shutdown()

REJOIN_PORT = "49230"  # this file's own lobby key

def _geo(gc):
    return gc.ok({"cmd": "geo_state"})

def _real_bases(geo):
    """The client's/host's OWN bases - excluding coop mirror icons, which are
    display-only globe markers (coopIcon) and legitimately carry the peer's
    name/placement. A world-level leak is a REAL base (not a mirror) that
    belongs to the other player."""
    return [b for b in geo.get("bases", [])
            if not b.get("coopBase") and not b.get("coopIcon")]

def _held_bases(geo):
    """Every base a machine holds but a display copy (coopIcon): on one world the
    alien client holds the X-COM host's bases as another player's (coopBase) and
    they are real."""
    return sorted((b.get("name"), b.get("coopBaseId"), round(b.get("lon", 0.0), 6), round(b.get("lat", 0.0), 6))
                  for b in geo.get("bases", []) if not b.get("coopIcon"))

def _checksum(gc):
    return {k: v for k, v in gc.cmd({"cmd": "shared_checksum"}).items() if k.startswith("chk")}

def _assert_save_one_world(path, fails, tag):
    """The host's save embeds no world of the alien player (no coopClientSaves)."""
    with open(path, "r", encoding="utf-8") as f:
        docs = [d for d in yaml.safe_load_all(f.read()) if isinstance(d, dict)]
    embedded = [i for i, d in enumerate(docs) if "coopClientSaves" in d]
    if embedded:
        _fail(fails, f"{tag}: the host's save embeds a player world (coopClientSaves in document(s) {embedded})")

def _assert_host_world(c2, h2, fails, tag):
    """The resumed alien client holds the host's world and none of its own: it plays
    the aliens on one world as a replica, holds exactly the host's bases and wallet
    (shown SHOWN_FUNDS), the world checksums are equal, and neither machine holds a
    host copy of the alien player's own world."""
    deadline = time.time() + WORLD_S
    while True:
        cb, hb = _held_bases(_geo(c2)), _held_bases(_geo(h2))
        hc, cc = _checksum(h2), _checksum(c2)
        if (cb == hb and hc and hc == cc) or time.time() > deadline:
            break
        time.sleep(0.25)
    if not hb or cb != hb:
        _fail(fails, f"{tag}: client bases {cb} != host bases {hb}")
    if not hc or hc != cc:
        _fail(fails, f"{tag}: world checksums differ after {WORLD_S} s (host, client): "
                     f"{ {k: (hc.get(k), cc.get(k)) for k in sorted(set(hc) | set(cc)) if hc.get(k) != cc.get(k)} }")
    sides = c2.cmd({"cmd": "coop_sides"})
    if sides.get("playsAliens") is not True or sides.get("oneWorld") is not True:
        _fail(fails, f"{tag}: client playsAliens {sides.get('playsAliens')!r} oneWorld {sides.get('oneWorld')!r} (want true, true)")
    rep = c2.cmd({"cmd": "get_coop"}).get("campaignReplica")
    if rep is not True:
        _fail(fails, f"{tag}: client campaignReplica {rep!r} (want true)")
    hf, cf = h2.cmd({"cmd": "pvp_funds_shown"}), c2.cmd({"cmd": "pvp_funds_shown"})
    if cf.get("fundsShown") != SHOWN_FUNDS:
        _fail(fails, f"{tag}: client fundsShown {cf.get('fundsShown')!r} (want {SHOWN_FUNDS})")
    if cf.get("funds") is None or cf.get("funds") != hf.get("funds"):
        _fail(fails, f"{tag}: client funds {cf.get('funds')!r} != host funds {hf.get('funds')!r}")
    for gc, label in ((h2, "host"), (c2, "client")):
        k = gc.cmd({"cmd": "coop_file_info", "role": "host_copy_of_client"})
        if not k.get("ok") or k.get("present") is not False:
            _fail(fails, f"{tag}: {label} holds a world of the alien player's own {k.get('key')!r}: {k}")

def _base_summary(geo):
    return [(b.get("name"), round(b.get("lon", 0.0), 4), round(b.get("lat", 0.0), 4),
             b.get("soldiers"), b.get("coopBase"), b.get("coopIcon"))
            for b in geo.get("bases", [])]

def test_rejoin_no_leak(fails):
    """gm2 GEOSCAPE resume leg: the resumed alien client holds the host's one
    world and no world of its own.

    Flow: bring up a gm2 campaign to the geoscape (host=XCOM with a placed,
    named base + roster; client=alien). The host saves: the save embeds no world
    of the alien player. Fresh processes resume that save; the host streams its
    world to the client. Assert the client is a replica of the host's world
    (bases, wallet shown as $1 000, equal checksums) with no world of its own on
    either machine, and the host's own base+roster came back intact."""
    tag = "gm2-geo"
    print(f"\n--- {tag}: geoscape resume: the alien client holds the host's world, none of its own ---")

    # ---- 1) bring up a gm2 geoscape campaign live, then save it ----
    h1 = GameClient("host1", 49590, make_user_dir("pvp_geo_h1"))
    c1 = GameClient("client1", 49591, make_user_dir("pvp_geo_c1"))
    save_name = "pvp_gm2_geo.sav"
    saved_path = None
    host_names = set(); host_soldiers = 0
    h1_dir = h1.user_dir
    try:
        h1.spawn(); h1.connect(); c1.spawn(); c1.connect()
        gm = pvp_fixture.start_pvp_campaign(h1, c1, REJOIN_PORT, alien_player="client")
        if gm != 2:
            _fail(fails, f"{tag}: expected gamemode 2 (host=XCOM/client=alien), got {gm}")
            return
        hgeo = _geo(h1)
        host_real = _real_bases(hgeo)
        host_names = {b.get("name") for b in host_real if b.get("name")}
        host_soldiers = sum(b.get("soldiers", 0) for b in host_real)
        print(f"  host real bases={sorted(host_names)} soldiers={host_soldiers}")
        if not host_names or host_soldiers < 1:
            _fail(fails, f"{tag}: premise broken - host has no named base/roster to protect "
                         f"(names={host_names} soldiers={host_soldiers})")
            return
        h1.ok({"cmd": "save_game", "file": save_name})
        time.sleep(1)
        rels = [f for f in session.save_files(h1_dir) if os.path.basename(f) == save_name]
        if not rels:
            _fail(fails, f"{tag}: save_game wrote no {save_name} (found {session.save_files(h1_dir)})")
            return
        saved_path = os.path.join(h1_dir, rels[0])
    except Exception as e:
        print(f"[ERROR] {tag} bringup: {e}")
        _fail(fails, f"{tag}: bringup {e}")
    finally:
        h1.shutdown(); c1.shutdown()
    if saved_path is None or any(f.startswith(tag) for f in fails):
        return

    # ---- 2) resume that geoscape save with fresh processes ----
    h2 = GameClient("host2", 49592, make_user_dir("pvp_geo_h2"))
    c2 = GameClient("client2", 49593, make_user_dir("pvp_geo_c2"))
    dst_dir = os.path.join(h2.user_dir, "xcom1")
    os.makedirs(dst_dir, exist_ok=True)
    shutil.copy2(saved_path, os.path.join(dst_dir, save_name))
    try:
        h2.spawn(); h2.connect(); c2.spawn(); c2.connect()
        session.resume_campaign(h2, c2, save_name, port=REJOIN_PORT,
                                host_name="HostPlayer", client_name="ClientPlayer")

        # the client resumed into the host's one world, with none of its own
        c2geo = _geo(c2)
        print(f"  client geoscape bases={_base_summary(c2geo)}")
        _assert_host_world(c2, h2, fails, tag)
        _assert_save_one_world(saved_path, fails, tag)

        # the host's own placed base + roster came back intact
        h2geo = _geo(h2)
        h2_real = _real_bases(h2geo)
        h2_names = {b.get("name") for b in h2_real if b.get("name")}
        h2_soldiers = sum(b.get("soldiers", 0) for b in h2_real)
        print(f"  host after resume bases={sorted(h2_names)} soldiers={h2_soldiers}")
        if h2_names != host_names:
            _fail(fails, f"{tag}: host base names changed across resume: "
                         f"{sorted(host_names)} -> {sorted(h2_names)}")
        if h2_soldiers != host_soldiers:
            _fail(fails, f"{tag}: host roster changed across resume: "
                         f"{host_soldiers} -> {h2_soldiers}")
        if not any(f.startswith(tag) for f in fails):
            print(f"PASS {tag}: the save embeds no player world; the alien client resumed into the host's "
                  f"world (bases {sorted(host_names)}, shown {SHOWN_FUNDS}, checksums equal), none of its own; "
                  f"host world intact ({host_soldiers} soldiers)")
    except Exception as e:
        print(f"[ERROR] {tag} resume: {e}")
        _fail(fails, f"{tag}: resume {e}")
    finally:
        h2.shutdown(); c2.shutdown()

def main():
    fails=[]
    test_resume(fails, "pvp_gm2_battle.sav", "gm2")
    test_gm3_refused(fails)
    test_rejoin_no_leak(fails)
    print("\n==== PvP campaign resume summary ====")
    if fails:
        for f in fails:print(f"  FAIL {f}")
        sys.exit(2)
    print("  gm2 mid-battle resume PASS; gm3 released-game save refused with the repair line PASS; "
          "gm2 geoscape resume (the alien client holds the host's world, none of its own) PASS")
    sys.exit(0)

if __name__=="__main__":
    main()
