"""In-game Save Upgrader: detector + runner unit/e2e coverage.

Drives the real Phase A engine (SchemaDetector + UpgradeRunner) through the
TestServer hooks `upgrade_detect`, `upgrade_run`, `upgrade_selftest` - no UI, no
campaign bring-up. Fixtures are synthesized to the documented legacy shapes
(tools/coop_test/fixtures/synth.py); the framework works on raw YAML and never
builds a SavedGame, so these minimal-but-well-formed saves exercise the whole
detect -> preflight -> transform -> emit -> post-flight path.

The in-game LOAD of an upgraded save (which does need a real, loadable save) and
the load-gate dialog are covered by test_save_upgrade_flow.py.

Covers:
- detector classification: dual / dual+saveID / embed / sidecar / solo / current
  / unknown-future / malformed
- disk-less self-test (runSelfTest)
- runner e2e on the DUAL pair: original left untouched, upgraded written to a new file
  (header coop/coopPlayers/saveSchema:3; one host body containing owner-tagged
  host and client bases, with no coopClientSaves blobs)
- embed + sidecar recovery (ports test_legacy_migration.py's intent to the new flow)
- negatives: mid-battle refused, gamemode mismatch refused, skip-client warns + 0 saves
- saved equipment templates: the client world's template slots become the
  client's profile set, the host world's slots stay the host's own
- save version per game mode: real campaigns of every mode saved on this build.
  The cooperative Separate campaign (one host-owned world) is written at schema
  3. A PvP campaign where the host plays X-COM is one world, written at schema 4:
  its save embeds no player world and names the host on every base. Solo and
  SHARED saves stay at schema 2 so the previous release can still open them.
  Every one of those saves loads back on this build with no upgrade dialog.
- every soldier a player owns gets that player as its owner: the fallen ones and
  the ones on their way to a base too, in a Separate and in a PvP campaign. A
  fallen battle copy of the other player's soldier is never the host's
- a PvP save made by the oldest format upgrades without the other player's file
  (skip) when the host plays X-COM; the other player's name is still needed.
  When the host plays the aliens the other player's world is the campaign, so
  it stays required
- a PvP save that embeds the other player's world (two worlds) is upgraded to
  one world at schema 4: the alien player's world is dropped.

Run:  python tools/coop_test/test_save_upgrade.py
"""

import base64
import os
import base64
import copy
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures"))

import yaml

from harness import GameClient, make_user_dir, LAND_LON, LAND_LAT
import pvp_fixture
import session
import synth

PORT = 48710

# Template slots in the classic keys each schema-2 world keeps them in.
HOST_TEMPLATES = {
    "globalEquipmentLayout1": [{"itemType": "STR_PISTOL", "slot": "STR_LEFT_HAND"}],
    "globalEquipmentLayoutName1": "Host layout",
    "globalCraftLoadout0": {"STR_PISTOL": 1},
    "globalCraftLoadoutName0": "Host loadout",
}
CLIENT_TEMPLATES = {
    "globalEquipmentLayout1": [{"itemType": "STR_RIFLE", "slot": "STR_RIGHT_HAND",
                                "ammoItem": "STR_RIFLE_CLIP"}],
    "globalEquipmentLayoutName1": "Bob layout",
    "globalEquipmentLayoutArmor1": "STR_PERSONAL_ARMOR_UC",
    "globalCraftLoadout0": {"STR_RIFLE": 2},
    "globalCraftLoadoutName0": "Bob loadout",
}
TEMPLATE_KEYS = ("globalEquipmentLayout", "globalCraftLoadout")

# The schema each game mode's save is written at.
MODE_SCHEMA = {"separate": 3, "shared": 2, "solo": 2, "pvp": 4}


def read_docs(path):
    with open(path, "r", encoding="utf-8") as f:
        docs = list(yaml.safe_load_all(f.read()))
    assert len(docs) == 2, f"{path}: expected 2 YAML docs, got {len(docs)}"
    return docs[0], docs[1]


def embedded_world_schemas(body):
    """The header saveSchema of every player world embedded in a host save."""
    schemas = []
    for entry in body.get("coopClientSaves") or []:
        stream = base64.b64decode(entry["blob"]).decode("utf-8")
        header = next(iter(yaml.safe_load_all(stream)))
        schemas.append(header.get("saveSchema"))
    return schemas


def save_coop_mode(mode, port):
    """Start a fresh two-player campaign of `mode` and save it on the host."""
    name = f"mode_{mode}.sav"
    host_dir = make_user_dir(f"mode_{mode}_host")
    host = GameClient("host", 48720, host_dir)
    client = GameClient("client", 48721, make_user_dir(f"mode_{mode}_client"))
    try:
        host.spawn(); client.spawn(); host.connect(); client.connect()
        if mode == "pvp":
            # Host plays X-COM, the client the aliens: one world, the client holds
            # the host's world, so the host save embeds no player world.
            gamemode = pvp_fixture.start_pvp_campaign(host, client, port, alien_player="client")
            assert gamemode == 2, f"pvp: expected game mode 2, got {gamemode}"
        else:
            session.new_campaign(host, client, port=port,
                                 campaign_mode="shared" if mode == "shared" else "coop")
        coop = host.ok({"cmd": "get_coop"})
        print(f"[{mode}] host gamemode={coop.get('gamemode')} shared={coop.get('shared')} "
              f"separateWorld={coop.get('separateWorld')}")
        host.ok({"cmd": "save_game", "file": name})
    finally:
        for gc in (host, client):
            try: gc.shutdown()
            except Exception: pass
    return os.path.join(host_dir, "xcom1", name)


def save_solo():
    """Start a fresh single-player game and save it."""
    name = "mode_solo.sav"
    d = make_user_dir("mode_solo")
    gc = GameClient("solo", 48722, d)
    try:
        gc.spawn(); gc.connect()
        gc.ok({"cmd": "open_new_game", "mode": "solo"})
        gc.wait_for("difficulty", lambda: session.has_state(gc, "NewGameState"))
        gc.ok({"cmd": "newgame_ok"})
        gc.wait_for("base placement", lambda: session.has_state(gc, "BuildNewBaseState"))
        gc.ok({"cmd": "place_first_base", "lon": LAND_LON, "lat": LAND_LAT, "name": "SoloBase"})
        gc.wait_for("solo geoscape", lambda: (session.has_state(gc, "GeoscapeState")
                                              and not session.has_state(gc, "BuildNewBaseState")))
        markers = gc.ok({"cmd": "save_markers"})
        assert markers["coop"] is False, f"solo: the game is not a solo game: {markers}"
        gc.ok({"cmd": "save_game", "file": name})
    finally:
        gc.shutdown()
    return os.path.join(d, "xcom1", name)


def check_mode_stamp(mode, path, fails):
    header, body = read_docs(path)
    want = MODE_SCHEMA[mode]
    got = header.get("saveSchema")
    if got != want:
        fails.append(f"stamp {mode}: saveSchema {got}, expected {want}")
        print("FAIL " + fails[-1])
    else:
        print(f"PASS stamp {mode}: saveSchema {got}")
    if mode == "pvp":
        worlds = embedded_world_schemas(body)
        roster = header.get("coopPlayers") or []
        owners = [(b.get("name"), b.get("ownerplayername")) for b in body.get("bases") or []]
        if worlds:
            fails.append(f"stamp pvp: the PvP save embeds {len(worlds)} player world(s) (saveSchema {worlds})")
            print("FAIL " + fails[-1])
        elif not roster or not owners or any(o != roster[0] for _, o in owners):
            fails.append(f"stamp pvp: base owners {owners}, expected every base named for {roster[:1]}")
            print("FAIL " + fails[-1])
        else:
            print(f"PASS stamp pvp one world: no embedded player world, every base named for {roster[0]}")


def check_mode_loads(mode, path, fails):
    """The save loads on this build through the real load menu with no upgrade
    dialog: a co-op save reaches the host window, a solo save the Geoscape."""
    name = os.path.basename(path)
    gc = GameClient("loader", 48723, make_user_dir(f"mode_load_{mode}", saves=(path,)))
    try:
        gc.spawn(); gc.connect()
        det = gc.ok({"cmd": "upgrade_detect", "file": name})
        want_kind = "solo" if mode == "solo" else "current"
        if det["kind"] != want_kind or det["needsUpgrade"]:
            fails.append(f"load {mode}: detector says {det['kind']} needsUpgrade={det['needsUpgrade']}, "
                         f"expected {want_kind} with no upgrade")
            print("FAIL " + fails[-1])
            return
        gc.ok({"cmd": "load_save_menu", "file": name})
        target = "GeoscapeState" if mode == "solo" else "HostMenu"

        def outcome():
            st = session.states(gc)
            if any("SaveUpgrade" in s for s in st):
                return "upgrade dialog"
            if any("ErrorMessage" in s for s in st):
                return "error message"
            return target if any(target in s for s in st) else None

        reached = gc.wait_for(f"{mode} save loaded", outcome, timeout=60, interval=0.25)
        if reached != target:
            fails.append(f"load {mode}: reached {reached} ({session.states(gc)}), expected {target}")
            print("FAIL " + fails[-1])
        else:
            print(f"PASS load {mode}: detector {det['kind']}, loaded to {target} with no upgrade dialog")
    finally:
        gc.shutdown()


def mode_rows():
    """Save one game of every mode on this build, check each save's schema and
    load each one back. Returns the failed row lines."""
    fails = []
    saves = {
        "separate": save_coop_mode("separate", "47911"),
        "shared": save_coop_mode("shared", "47912"),
        "pvp": save_coop_mode("pvp", "47913"),
        "solo": save_solo(),
    }
    for mode, path in saves.items():
        check_mode_stamp(mode, path, fails)
    for mode, path in saves.items():
        check_mode_loads(mode, path, fails)
    return fails


def edit_docs(path, change):
    """Rewrite the save at `path` after change(header, body)."""
    header, body = two_docs(path)
    change(header, body)
    with open(path, "w", encoding="utf-8") as f:
        yaml.safe_dump_all([header, body], f, sort_keys=False)


def old_soldier(sid, name, **extra):
    """A soldier as the oldest format writes it: no owner."""
    s = {"type": "STR_SOLDIER", "id": sid, "name": name, "coopbase": -1, "coop": 0,
         "coopcraft": -1, "coopcrafttype": "", "coopname": name, "ownerplayerid": 999}
    s.update(extra)
    return s


def owners_of(body):
    """{(place, name): [owner, ...]} of the soldiers on their way and the fallen ones."""
    out = {}
    for base in body["bases"]:
        for t in base.get("transfers") or []:
            if t.get("soldier"):
                key = (base["name"], t["soldier"]["name"])
                out.setdefault(key, []).append(t["soldier"].get("ownerplayerid"))
    for s in body.get("deadSoldiers") or []:
        out.setdefault(("memorial", s["name"]), []).append(s.get("ownerplayerid"))
    return out


def soldier_owner_rows(gc, xcom1, reset_fixtures, outp):
    """Soldiers in transit and fallen soldiers of a schema-1 pair. Returns the failed row lines."""
    fails = []

    def check(row, got, want):
        if got == want:
            print(f"PASS soldier owners {row}: {got}")
        else:
            fails.append(f"soldier owners {row}: {got}, want {want}")
            print("FAIL " + fails[-1])

    def host_world(_header, body):
        body["bases"][0]["transfers"] = [{"hours": 10, "soldier": old_soldier(20, "Hire")}]
        # Zed and Yan are the other player's soldiers who fell in a battle the
        # host's craft fought. Only Zed is in that player's own memorial.
        body["deadSoldiers"] = [old_soldier(21, "Fallen"), old_soldier(22, "Zed", coop=1),
                                old_soldier(23, "Yan", coop=1)]

    def client_world(_header, body):
        body["bases"][0]["transfers"] = [{"hours": 10, "soldier": old_soldier(20, "ClientHire")}]
        body["deadSoldiers"] = [old_soldier(22, "Zed")]

    reset_fixtures()
    edit_docs(os.path.join(xcom1, "dual_host.sav"), host_world)
    edit_docs(os.path.join(xcom1, "dual_client.sav"), client_world)
    r = gc.ok({"cmd": "upgrade_run", "host": "dual_host.sav", "client": "dual_client.sav",
               "clientName": "Carol", "hostName": "HostGuy"})
    assert r["success"] is True, f"upgrade failed: {r}"
    check("separate", owners_of(two_docs(outp("dual_host.sav"))[1]),
          {("HostBase", "Hire"): [0], ("ClientBase", "ClientHire"): [1],
           ("memorial", "Fallen"): [0], ("memorial", "Yan"): [1], ("memorial", "Zed"): [1]})

    def pvp_world(_header, body):
        body["bases"][0]["transfers"] = [{"hours": 10, "soldier": old_soldier(20, "Hire")}]
        body["deadSoldiers"] = [old_soldier(21, "Fallen")]
    reset_fixtures()
    edit_docs(os.path.join(xcom1, "pvp_embed_host.sav"), pvp_world)
    r = gc.ok({"cmd": "upgrade_run", "host": "pvp_embed_host.sav"})
    assert r["success"] is True, f"PvP upgrade failed: {r}"
    check("pvp", owners_of(two_docs(outp("pvp_embed_host.sav"))[1]),
          {("HostBase", "Hire"): [0], ("memorial", "Fallen"): [0]})
    return fails


def pvp_skip_rows(gc, xcom1, reset_fixtures, outp):
    """A schema-1 PvP save upgraded without the other player's file. Returns the failed row lines."""
    fails = []

    def check(row, ok, detail):
        print(("PASS " if ok else "FAIL ") + f"pvp skip {row}: {detail}")
        if not ok:
            fails.append(f"pvp skip {row}")

    reset_fixtures()
    r = gc.ok({"cmd": "upgrade_run", "host": "pvp_dual_host.sav", "skip": True,
               "hostName": "HostGuy", "clientName": "Carol"})
    check("runs", r["success"] is True, f"success {r['success']}, errors {r.get('errors')}")
    if r["success"]:
        header, body = two_docs(outp("pvp_dual_host.sav"))
        check("roster", header.get("coopPlayers") == ["HostGuy", "Carol"], f"{header.get('coopPlayers')}")
        owners = [(b["name"], b.get("ownerplayername")) for b in body["bases"]]
        check("world", (header.get("saveSchema"), owners) == (MODE_SCHEMA["pvp"], [("HostBase", "HostGuy")]),
              f"schema {header.get('saveSchema')}, bases {owners}")

    reset_fixtures()
    r = gc.ok({"cmd": "upgrade_run", "host": "pvp_dual_host.sav", "skip": True, "hostName": "HostGuy"})
    check("needs the name", r["errors"] == ["A client player name is required."], f"errors {r['errors']}")

    # The host plays the aliens: the other player's world is the campaign.
    reset_fixtures()

    def alien_host(_header, body):
        body["coop_gamemode"] = 3
    edit_docs(os.path.join(xcom1, "pvp_dual_host.sav"), alien_host)
    r = gc.ok({"cmd": "upgrade_run", "host": "pvp_dual_host.sav", "skip": True,
               "hostName": "HostGuy", "clientName": "Carol"})
    check("alien host refused", r["success"] is False and any("X-COM player's world" in e for e in r["errors"]),
          f"success {r['success']}, errors {r['errors']}")
    return fails


def two_docs(path):
    with open(path, "r", encoding="utf-8") as f:
        docs = list(yaml.safe_load_all(f.read()))
    assert len(docs) == 2, f"{path}: expected 2 YAML docs, got {len(docs)}"
    return docs[0], docs[1]


def main():
    # ---- 0. save version per game mode (real campaigns, run first) ----------
    mode_fails = mode_rows()

    d = make_user_dir("save_upgrade")
    xcom1 = os.path.join(d, "xcom1")

    def reset_fixtures():
        # Clean slate: remove any prior run's output (the upgrade writes a NEW
        # "<stem>_upgraded.sav" and never clobbers, so stale outputs would otherwise
        # accumulate as _upgraded-2.sav and shadow this section's file).
        if os.path.isdir(xcom1):
            shutil.rmtree(xcom1)
        synth.write_all(xcom1)

    # New file model: the upgrade never touches the original; it writes the upgraded
    # content to "<stem>_upgraded.sav". These map a host fixture name -> that file.
    def upgname(host):
        return host[:-4] + "_upgraded.sav"

    def outp(host):
        return os.path.join(xcom1, upgname(host))

    reset_fixtures()
    gc = GameClient("host", PORT, d)
    try:
        gc.spawn()
        gc.connect()

        # ---- 1. disk-less self-test -----------------------------------------
        st = gc.ok({"cmd": "upgrade_selftest"})
        assert st["pass"] is True, f"self-test failed: {st.get('log')}"
        print("PASS self-test:", " | ".join(st["log"]))

        # ---- 2. detector classification -------------------------------------
        expect = {
            "dual_host.sav":        ("legacy", "dual", True),   # genuine soldier peer-link (STRONG)
            "solo_saveid.sav":      ("solo", "none", False),    # saveID but no sidecar/marker -> Solo
            "dual_host_strong.sav": ("legacy", "dual", True),   # detector v2.3: STRONG deep-scan markers
            "solo_coopbuild.sav":   ("solo", "none", False),    # fork solo save (coop keys, no genuine marker)
            "solo_with_ufo.sav":    ("solo", "none", False),    # random coopUfoId/coopMissionId noise -> Solo
            "vanilla_solo.sav":     ("solo", "none", False),    # pure OXCE shape, zero coop keys
            "embed_host.sav":       ("legacy", "embed", True),
            # Real intermediate saves are explicitly schema 2 and may also
            # contain strong legacy links. The embedded sequence must win over
            # the dual-save detector so no client-file picker is shown.
            "embed_sequence_host.sav": ("legacy", "embed", True),
            "embed_no_blob.sav":    ("solo", "none", False),    # F2: key but no blob -> not a recoverable embed -> Solo
            # A PvP save that embeds the other player's world is upgraded to
            # one world (never the Separate merge).
            "pvp_embed_host.sav":   ("legacy", "embed", True),
            "sidecar_host.sav":     ("legacy", "sidecar", True),
            "solo.sav":             ("solo", "none", False),
            "current.sav":          ("current", "none", False),
            "future.sav":           ("unknown_future", "none", False),
            "malformed.sav":        ("malformed", "none", False),
        }
        for fname, (kind, variant, needs) in expect.items():
            r = gc.ok({"cmd": "upgrade_detect", "file": fname})
            assert r["kind"] == kind, f"{fname}: kind {r['kind']} != {kind}"
            assert r["variant"] == variant, f"{fname}: variant {r['variant']} != {variant}"
            assert r["needsUpgrade"] == needs, f"{fname}: needsUpgrade {r['needsUpgrade']} != {needs}"
        assert gc.ok({"cmd": "upgrade_detect", "file": "future.sav"})["schema"] == 99
        print("PASS detector table:", ", ".join(expect))

        # ---- 3. runner e2e on the DUAL pair ---------------------------------
        reset_fixtures()
        r = gc.ok({"cmd": "upgrade_run", "host": "dual_host.sav", "client": "dual_client.sav",
                   "clientName": "Carol", "hostName": "HostGuy"})
        assert r["success"] is True, f"dual upgrade failed: {r}"
        assert r["errors"] == [], r["errors"]
        # new model: the upgraded content is a NEW file; the ORIGINAL is untouched.
        upgraded = outp("dual_host.sav")
        assert os.path.exists(upgraded), "dual_host_upgraded.sav not written"
        assert r["upgradedPath"].replace("\\", "/").endswith("dual_host_upgraded.sav")
        # the original is left byte-identical (never written) and still detects legacy
        assert open(os.path.join(xcom1, "dual_host.sav"), encoding="utf-8", newline="").read() == synth.dual_host(), \
            "the original save must be left byte-identical"
        assert gc.ok({"cmd": "upgrade_detect", "file": "dual_host.sav"})["kind"] == "legacy"

        # upgraded host file shape
        uh, ub = two_docs(upgraded)
        assert uh["coop"] is True, "upgraded header coop != true"
        assert uh["coopPlayers"] == ["HostGuy", "Carol"], uh.get("coopPlayers")
        assert uh["saveSchema"] == 3, uh.get("saveSchema")
        # header name gets a version-stamped suffix; assert the prefix, not the
        # literal build version, so a version bump does not break the test.
        assert uh["name"].startswith("Dual Coop (upgraded to "), f"upgraded name not suffixed: {uh['name']}"
        # upgraded saves are always SEPARATE - the shared-world feature postdates them
        assert uh["coopCampaignType"] == 0, uh.get("coopCampaignType")
        assert ub["coop_save_owner_player_id"] == 0, ub.get("coop_save_owner_player_id")
        assert ub["saveID"] != 0 and "saveID" in ub, "upgraded body missing saveID"
        assert "coopClientSaves" not in ub, "schema-3 SEPARATE must not retain client blobs"
        # host soldiers stamped owner 0; empty/missing coopname filled from name
        hs = ub["bases"][0]["soldiers"]
        assert all(s["ownerplayerid"] == 0 for s in hs), [s.get("ownerplayerid") for s in hs]
        assert {s["coopname"] for s in hs} == {"Alice", "Bravo"}, [s.get("coopname") for s in hs]
        assert len(ub["bases"]) == 2, ub["bases"]
        by_name = {b["name"]: b for b in ub["bases"]}
        assert by_name["HostBase"]["ownerplayername"] == "HostGuy"
        assert by_name["ClientBase"]["ownerplayername"] == "Carol"
        assert all(s["ownerplayerid"] == 1 for s in by_name["ClientBase"]["soldiers"])
        funds_by_player = {
            p["name"]: p["funds"] for p in ub["separateCampaign"]["players"]
        }
        assert funds_by_player == {"HostGuy": [1000000], "Carol": [500000]}, funds_by_player
        # re-detecting the upgraded file now reports current
        assert gc.ok({"cmd": "upgrade_detect", "file": upgname("dual_host.sav")})["kind"] == "current"
        print("PASS dual e2e: bases merged and independent player funds preserved")

        # Schema-3 compatibility rule: an old campaign may already exceed the new
        # global cap. Preserve every base, warn, and let runtime construction stay
        # locked while the count is >= 8.
        reset_fixtures()
        hp = os.path.join(xcom1, "dual_host.sav")
        cp = os.path.join(xcom1, "dual_client.sav")
        hh, hb = two_docs(hp)
        ch, cb = two_docs(cp)
        template = cb["bases"][0]
        for i in range(7):
            extra = copy.deepcopy(template)
            extra["name"] = f"ClientExtra{i + 1}"
            cb["bases"].append(extra)
        with open(cp, "w", encoding="utf-8") as f:
            yaml.safe_dump_all([ch, cb], f, sort_keys=False)
        r = gc.ok({"cmd": "upgrade_run", "host": "dual_host.sav", "client": "dual_client.sav",
                   "clientName": "Carol", "hostName": "HostGuy"})
        assert r["success"] is True, r
        assert any("preserved" in w and "below 8" in w for w in r["warnings"]), r["warnings"]
        _, over = two_docs(outp("dual_host.sav"))
        assert len(over["bases"]) == 9, "over-cap migration lost a base"
        assert "coopClientSaves" not in over
        print("PASS over-cap migration: all 9 bases preserved, warning emitted")

        # ---- 4. embed + sidecar recovery (test_legacy_migration.py intent) ---
        reset_fixtures()
        r = gc.ok({"cmd": "upgrade_run", "host": "embed_host.sav", "hostName": "HostGuy"})
        assert r["success"] is True, f"embed upgrade failed: {r}"
        eh, eb = two_docs(outp("embed_host.sav"))
        assert eb["coop_save_owner_player_id"] == 0 and "coopClientSaves" not in eb
        assert "coopClientSaveKey" not in eb and "coopClientSaveBlob" not in eb, "embed leftovers not removed"
        assert {b["ownerplayername"] for b in eb["bases"]} == {"HostGuy", "Bob"}
        assert any(b["name"] == "ClientBase" for b in eb["bases"])
        print("PASS embed recovery: client world merged and blob removed")

        reset_fixtures()
        r = gc.ok({"cmd": "upgrade_run", "host": "embed_sequence_host.sav",
                   "hostName": "HostGuy"})
        assert r["success"] is True, f"sequence embed upgrade failed: {r}"
        qh, qb = two_docs(outp("embed_sequence_host.sav"))
        assert qh["saveSchema"] == 3 and qh["coopCampaignType"] == 0
        assert "coopClientSaves" not in qb
        assert {b["ownerplayername"] for b in qb["bases"]} == {"HostGuy", "Bob"}
        assert any(b["name"] == "ClientBase" for b in qb["bases"])
        profiles = {p["name"]: p for p in qb["separateCampaign"]["players"]}
        assert profiles["HostGuy"]["funds"] == [1000000], profiles
        assert profiles["Bob"]["funds"] == [500000], profiles
        assert profiles["HostGuy"]["funds"] != profiles["Bob"]["funds"], \
            "migration must not initialize every player from the host funds"
        assert profiles["HostGuy"]["faction"] == "difficulty:0", profiles
        assert profiles["Bob"]["faction"] == "difficulty:3", profiles
        assert profiles["HostGuy"]["ufopediaRuleStatus"] == {"STR_LASER_WEAPONS": 1}, profiles
        assert profiles["Bob"]["ufopediaRuleStatus"] == {"STR_MEDI_KIT": 1}, profiles
        assert profiles["Bob"]["completedResearch"] == ["STR_MEDI_KIT"], profiles
        assert profiles["Bob"]["factionResearch"] == ["STR_MEDI_KIT"], profiles
        print("PASS sequence embed recovery: independent player funds and factions preserved")

        # Saved equipment templates are per player. Stage templates in a copy
        # of the sequence fixture: the host world's own slots and, inside the
        # client world blob, the client's.
        reset_fixtures()
        seq = os.path.join(xcom1, "embed_sequence_host.sav")
        th, tb = two_docs(seq)
        tb.update(HOST_TEMPLATES)
        entry = tb["coopClientSaves"][0]
        ch, cb = yaml.safe_load_all(base64.b64decode(entry["blob"]).decode("utf-8"))
        cb.update(CLIENT_TEMPLATES)
        entry["blob"] = base64.b64encode(
            yaml.safe_dump_all([ch, cb], sort_keys=False).encode("utf-8")).decode("ascii")
        with open(seq, "w", encoding="utf-8") as f:
            yaml.safe_dump_all([th, tb], f, sort_keys=False)
        r = gc.ok({"cmd": "upgrade_run", "host": "embed_sequence_host.sav",
                   "hostName": "HostGuy"})
        assert r["success"] is True, f"template upgrade failed: {r}"
        _, ub = two_docs(outp("embed_sequence_host.sav"))
        profiles = {p["name"]: p for p in ub["separateCampaign"]["players"]}
        assert profiles["Bob"].get("equipmentTemplates") == CLIENT_TEMPLATES, \
            f"the client's templates are not its profile set: {profiles['Bob']}"
        assert "equipmentTemplates" not in profiles["HostGuy"], \
            f"the host's templates went into its profile: {profiles['HostGuy']}"
        host_slots = {k: v for k, v in ub.items() if k.startswith(TEMPLATE_KEYS)}
        assert host_slots == HOST_TEMPLATES, \
            f"the host world's template slots changed: {host_slots}"
        print("PASS templates: the client's slots became its profile set, the host's stayed its own")

        reset_fixtures()
        r = gc.ok({"cmd": "upgrade_run", "host": "sidecar_host.sav", "hostName": "HostGuy"})
        assert r["success"] is True, f"sidecar upgrade failed: {r}"
        sh, sb = two_docs(outp("sidecar_host.sav"))
        assert "coopClientSaves" not in sb, "sidecar migration must emit no blob"
        assert any(b["name"] == "ClientBase" and b["ownerplayername"] == "Carol" for b in sb["bases"])
        # the read-only sidecar .data is never modified/deleted
        assert os.path.exists(os.path.join(xcom1, synth.sidecar_data_name())), "sidecar .data must be left intact"
        print("PASS sidecar recovery: host_<id>_<name>.data imported, source file left intact")

        # ---- 5a. mid-battle upgrade: keep host battle, drop client's ---------
        # The battle format is unchanged since 1.8.4 and the current build rehydrates
        # the client from the host's battleGame on resume (LoadGameState setBattleGame(0)),
        # so the upgrade keeps the host's battleGame and strips the client's redundant one.
        reset_fixtures()
        r = gc.ok({"cmd": "upgrade_run", "host": "dual_host_battle.sav",
                   "client": "dual_client_battle.sav", "clientName": "Carol", "hostName": "HostGuy"})
        assert r["success"] is True, f"mid-battle upgrade should succeed: {r}"
        assert os.path.exists(outp("dual_host_battle.sav")), "dual_host_battle_upgraded.sav must be written"
        uh, ub = two_docs(outp("dual_host_battle.sav"))
        assert "battleGame" in ub, "host battleGame (the single battle authority) must be kept"
        assert sum(1 for b in ub["bases"] if b["name"] == "ClientBase") == 1
        assert "coopClientSaves" not in ub
        assert any("host battle kept" in l for l in r["report"]), r["report"]
        assert any("client battle snapshot" in l for l in r["report"]), r["report"]
        assert gc.ok({"cmd": "upgrade_detect", "file": upgname("dual_host_battle.sav")})["kind"] == "current"
        print("PASS mid-battle: host battle kept, client battle dropped, loads as current")

        # ---- 5b. negatives --------------------------------------------------

        reset_fixtures()
        r = gc.cmd({"cmd": "upgrade_run", "host": "dual_host.sav",
                    "client": "dual_client_mode2.sav", "clientName": "Carol"})
        assert r["success"] is False and any("game mode" in e for e in r["errors"]), r
        print("PASS negative: gamemode mismatch refused")

        reset_fixtures()
        r = gc.cmd({"cmd": "upgrade_run", "host": "dual_host.sav", "skip": True,
                    "hostName": "HostGuy"})
        assert r["success"] is False, "unified migration must refuse a lossy missing-client merge"
        assert any("missing" in e.lower() for e in r.get("errors", [])), r
        # The refusal names the missing input and never offers a
        # client-less continue for a Separate campaign.
        assert any("save file" in e.lower() for e in r.get("errors", [])), r
        assert not any("restart fresh" in w for w in r.get("warnings", [])), r
        print("PASS skip-client: schema-3 unified migration refuses lossy merge")

        # ---- 5c. PvP saves never take the Separate merge --------------------
        reset_fixtures()
        r = gc.ok({"cmd": "upgrade_run", "host": "pvp_dual_host.sav",
                   "client": "pvp_dual_client.sav", "clientName": "Carol",
                   "hostName": "HostGuy"})
        assert r["success"] is True, f"PvP schema-1 upgrade failed: {r}"
        ph, pb = two_docs(outp("pvp_dual_host.sav"))
        # The host plays X-COM: the upgrade ends at one world, the host's, at the
        # PvP save version 4; the alien player's world is dropped.
        assert ph["saveSchema"] == MODE_SCHEMA["pvp"], \
            f"upgraded PvP save: saveSchema {ph.get('saveSchema')}, expected {MODE_SCHEMA['pvp']}"
        assert "coopClientSaves" not in pb, \
            f"one-world PvP save must embed no player world: {embedded_world_schemas(pb)}"
        assert pb["coop_gamemode"] == 2, pb.get("coop_gamemode")
        assert [(b["name"], b.get("ownerplayername")) for b in pb["bases"]] == [("HostBase", "HostGuy")], \
            f"PvP bases must be the host's, owned by HostGuy: {[(b['name'], b.get('ownerplayername')) for b in pb['bases']]}"
        assert "separateCampaign" not in pb, "PvP must not gain Separate player profiles"
        assert gc.ok({"cmd": "upgrade_detect", "file": upgname("pvp_dual_host.sav")})["kind"] == "current"
        print("PASS PvP upgrade: schema-1 PvP becomes one world at schema 4")

        # ---- 6. detector v2 STRONG-marker save + transform hardening ---------
        # The strong pair is shaped like the real-world 1.7.0 save: no saveID,
        # coop_gamemode 0, real cross-instance links buried in the body (dead
        # soldier, craft coopItems + coopDestUfoId, ufo coopUfoId). The transform
        # must reset every stale link on BOTH sides while preserving coopname.
        reset_fixtures()
        r = gc.ok({"cmd": "upgrade_run", "host": "dual_host_strong.sav",
                   "client": "dual_client_strong.sav", "clientName": "Carol", "hostName": "HostGuy"})
        assert r["success"] is True, f"strong upgrade failed: {r}"
        assert r["errors"] == [], r["errors"]
        uh, ub = two_docs(outp("dual_host_strong.sav"))
        # host living soldiers: stamped owner 0, coopname preserved (defaults untouched)
        hs = ub["bases"][0]["soldiers"]
        assert all(s["ownerplayerid"] == 0 for s in hs), [s.get("ownerplayerid") for s in hs]
        assert {s["coopname"] for s in hs} == {"Alice", "Bravo"}, [s.get("coopname") for s in hs]
        # dead soldier's strong cross-instance links reset; coopname kept
        dead = ub["deadSoldiers"][0]
        assert dead["coop"] == 0 and dead["coopbase"] == -1 and dead["coopcraft"] == -1, dead
        assert dead["coopcrafttype"] in ("", None), dead.get("coopcrafttype")
        assert dead["coopname"] == "Elliott Kay", "coopname must be preserved through the reset"
        # craft: peer-item cache removed, cross-instance destination zeroed
        craft = ub["bases"][0]["crafts"][0]
        assert "coopItems" not in craft, "host craft coopItems must be removed"
        assert craft.get("coopDestUfoId", 0) == 0, craft.get("coopDestUfoId")
        # ufo cross-instance id zeroed
        assert ub["ufos"][0].get("coopUfoId", 0) == 0, ub["ufos"][0].get("coopUfoId")
        # embedded client world: soldier links reset (owner 1), craft coopItems gone
        client_base = next(b for b in ub["bases"] if b["ownerplayername"] == "Carol")
        cs = client_base["soldiers"][0]
        assert cs["ownerplayerid"] == 1, cs.get("ownerplayerid")
        assert cs["coop"] == 0 and cs["coopbase"] == -1 and cs["coopcraft"] == -1, cs
        assert cs["coopcrafttype"] in ("", None), cs.get("coopcrafttype")
        assert cs["coopname"] == "Carol", "client coopname must be preserved"
        assert "coopItems" not in client_base["crafts"][0], "client craft coopItems must be removed"
        # the report calls out the resets with counts
        assert any("Reset stale co-op links" in l for l in r["report"]), r["report"]
        # and the upgraded strong save now reads as current
        assert gc.ok({"cmd": "upgrade_detect", "file": upgname("dual_host_strong.sav")})["kind"] == "current"
        print("PASS strong e2e: strong-marker detection + host/client link resets + coopname preserved")

        # ---- 6b. peer-mirror soldiers dropped, not duplicated ---------------
        # The host holds a coop:1 MIRROR of the client's soldier Carol; the client
        # holds the real Carol. The upgrade must DROP the mirror (real copy lives in
        # the client world) so there is no duplicate-coopname warning and no phantom
        # host Carol - the engine rebuilds the mirror from the client blob on resume.
        reset_fixtures()
        r = gc.ok({"cmd": "upgrade_run", "host": "dual_host_mirror.sav",
                   "client": "dual_client.sav", "clientName": "Carol", "hostName": "HostGuy"})
        assert r["success"] is True, f"mirror upgrade should succeed: {r}"
        assert not any("Duplicate soldier co-op name" in w for w in r["warnings"]), \
            f"mirror must not raise a duplicate-coopname warning: {r['warnings']}"
        assert any("peer-mirror soldier" in l for l in r["report"]), r["report"]
        uh, ub = two_docs(outp("dual_host_mirror.sav"))
        hnames = {s.get("coopname") or s.get("name") for s in ub["bases"][0]["soldiers"]}
        assert hnames == {"Alice", "Bravo"}, f"peer mirror must be dropped from host: {hnames}"
        # the client's real Carol is preserved in the embedded world
        cnames = {s.get("coopname") or s.get("name") for base in ub["bases"]
                  if base.get("ownerplayername") == "Carol" for s in base.get("soldiers", [])}
        assert "Carol" in cnames, f"client's real Carol must be preserved: {cnames}"
        print("PASS mirror-drop: peer mirror removed from host, real copy kept in client, no dup warning")

        # ---- 6c. mid-battle mirror KEPT (crash regression) ------------------
        # A mid-battle host's coop:1 mirror is a live battle unit (battleGame references
        # it by soldier id, SavedBattleGame.cpp:268). It must be KEPT (not dropped -> the
        # load would crash) and left pristine (coop=1, owner 999), NOT laundered.
        reset_fixtures()
        r = gc.ok({"cmd": "upgrade_run", "host": "dual_host_battle_mirror.sav",
                   "client": "dual_client.sav", "clientName": "Carol", "hostName": "HostGuy"})
        assert r["success"] is True, f"mid-battle mirror upgrade should succeed: {r}"
        assert not any("Duplicate soldier co-op name" in w for w in r["warnings"]), r["warnings"]
        assert not any("Dropped" in l and "peer-mirror" in l for l in r["report"]), \
            f"a mid-battle mirror must be KEPT, not dropped: {r['report']}"
        uh, ub = two_docs(outp("dual_host_battle_mirror.sav"))
        assert "battleGame" in ub, "host battleGame must be kept"
        carol = [s for s in ub["bases"][0]["soldiers"] if (s.get("coopname") or s.get("name")) == "Carol"]
        assert carol, "mid-battle mirror must remain in the host roster (its BattleUnit links to it)"
        assert carol[0].get("coop") == 1, "kept mirror must stay coop=1 (not laundered to 0)"
        assert carol[0].get("ownerplayerid", 999) == 999, "kept mirror must not be tagged owner 0"
        print("PASS mid-battle mirror: kept (coop=1, owner 999), not dropped, not laundered")

        # ---- 6d. owners of soldiers in transit and fallen soldiers, PvP skip --
        late_fails = soldier_owner_rows(gc, xcom1, reset_fixtures, outp)
        late_fails += pvp_skip_rows(gc, xcom1, reset_fixtures, outp)

        # ---- 7. F6: SavedGame::load defensive schema throw -------------------
        # A legacy save handed straight to SavedGame::load (bypassing the gate) must
        # throw the clear "older version" refusal - the safety net for a legacy save
        # that reaches load without the LoadGameState gate.
        reset_fixtures()
        r = gc.ok({"cmd": "load_raw", "file": "dual_host_strong.sav"})
        assert r["threw"] is True, "legacy save must throw in SavedGame::load"
        assert "older version" in r.get("message", ""), r.get("message")
        print("PASS defensive throw: legacy save refused by SavedGame::load")
    finally:
        gc.shutdown()

    if mode_fails:
        print("FAIL save version per game mode: " + "; ".join(mode_fails))
        sys.exit(1)
    if late_fails:
        print("FAIL test_save_upgrade: " + "; ".join(late_fails))
        sys.exit(1)
    print("ALL PASS test_save_upgrade")


if __name__ == "__main__":
    main()
