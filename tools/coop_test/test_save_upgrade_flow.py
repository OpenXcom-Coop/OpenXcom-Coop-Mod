"""In-game Save Upgrader: load-gate + full upgrade->load->rejoin flow.

This is the e2e that needs a REAL, loadable save (unlike test_save_upgrade.py,
which unit-tests the raw-YAML engine on synthetic fixtures). Strategy mirrors the
retired test_legacy_migration.py: run a real co-op campaign to get a modern
host save with an embedded client world, then fabricate a pre-schema legacy DUAL
pair from it (strip the modern co-op fields; decode the embedded client blob into
a standalone client .sav). Then:

  Gate  : load the un-upgraded DUAL host through the real LoadGameState. The
          schema gate must intercept it - the SaveUpgradeDialogState is
          pushed and it must NOT load as a solo geoscape. Asserted via the
          TestServer state-stack dump (get_state); the real button-driven dialog
          interaction is not scripted from the harness (see report / un-verified).

  Flow  : run the upgrade headless (UpgradeRunner via upgrade_run), then LOAD the
          upgraded save through the real menu path -> host window -> resume lobby;
          a second client instance rejoins with the exact client name and gets its
          world streamed back (roster + base intact), zero-disk.

  Window: the upgrade asks for what it does not have, and for nothing else.
          A save that holds the other player's world (in the file, or in a
          host_<id>_<name>.data file beside it) asks for the host's own name
          only and says it is needed; the summary names the other player. An old
          PvP save whose host plays X-COM can go on without the other player's
          file: "Skip - fresh start" asks for that player's name, upgrades, and
          that player joins the campaign under the name. When the host plays
          the aliens the other player's world is the campaign: no Skip.

Run:  python tools/coop_test/test_save_upgrade_flow.py
"""

import base64
import copy
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import yaml

from harness import GameClient, make_user_dir, shutdown_clients
import session

SILENT_SKIP = "loads a file that was saved for two players, and nobody else may join that campaign"

HOST_NAME = "HostPlayer"
CLIENT_NAME = "ClientPlayer"
DUAL_HOST = "dual_host.sav"
DUAL_CLIENT = "dual_client.sav"

# top-level keys to drop so a modern save looks pre-schema legacy-dual:
#  header: the schema stamp + co-op markers   body: the embed + host-authority tags
# kept: saveID + coop_gamemode (the dual fingerprint), all real geoscape state.
STRIP_TOP_KEYS = ("coop:", "coopPlayers:", "saveSchema:",
                  "coopClientSaves:", "coop_save_owner_player_id:", "no_bases:")


def strip_modern_coop_fields(text):
    """Remove whole top-level blocks/lines named in STRIP_TOP_KEYS from a
    two-document stream, preserving every other byte (line-based, like the old
    v1.8.4 migration test) so the real geoscape body still loads."""
    out, in_block = [], False
    for line in text.splitlines(keepends=True):
        stripped = line.rstrip("\n").rstrip("\r")
        is_top = bool(stripped) and stripped != "---" and not stripped[0].isspace()
        if in_block:
            if is_top or stripped == "---":
                in_block = False  # block ended; fall through
            else:
                continue  # still inside a dropped block
        if is_top and any(stripped.startswith(k) for k in STRIP_TOP_KEYS):
            # a block key opens a nested block if nothing follows the colon
            rest = stripped.split(":", 1)[1].strip()
            if rest == "":
                in_block = True
            continue
        out.append(line)
    return "".join(out)


def derive_legacy_dual(modern_text):
    """From a modern host save produce (host_dual_text, client_dual_text).

    Strip every modern co-op marker so the host is NOT classified Current, then
    inject a single genuine cross-instance link (force the first soldier's coopbase
    to a peer id). Under detector v2.3 that non-default per-object value is the ONLY
    positive signal that gates a save - coop_gamemode/saveID and the random per-object
    ids are all treated as noise now. The 1->2 transform resets that link, so the
    upgraded save still loads clean."""
    hdr, body = list(yaml.safe_load_all(modern_text))
    ccs = body.get("coopClientSaves") or []
    if ccs:
        client_modern = base64.b64decode(ccs[0]["blob"]).decode("utf-8")
    else:
        # Schema 3 source: fabricate the historical two worlds by partitioning
        # the unified base list on its persistent owner.  Keep the common world
        # fields on both sides, exactly as an old separate pair did.
        client_header = copy.deepcopy(hdr)
        client_body = copy.deepcopy(body)
        host_body = copy.deepcopy(body)
        host_body["bases"] = [b for b in body.get("bases", []) if b.get("ownerplayername", HOST_NAME) == HOST_NAME]
        client_body["bases"] = [b for b in body.get("bases", []) if b.get("ownerplayername", HOST_NAME) == CLIENT_NAME]
        assert client_body["bases"], "schema-3 source has no client-owned base to derive from"
        modern_text = yaml.safe_dump_all([hdr, host_body], sort_keys=False)
        client_modern = yaml.safe_dump_all([client_header, client_body], sort_keys=False)
    host_dual = strip_modern_coop_fields(modern_text)
    client_dual = strip_modern_coop_fields(client_modern)
    # inject a STRONG marker: force the first soldier's coopbase to a peer link
    host_dual = re.sub(r"(?m)^(\s+)coopbase: .*$", r"\g<1>coopbase: 4501", host_dual, count=1)
    assert "coopbase: 4501" in host_dual, "failed to inject a strong co-op marker into the host"
    # sanity: the stripped host must no longer carry the modern markers
    h2, b2 = list(yaml.safe_load_all(host_dual))
    assert "coop" not in h2 and "saveSchema" not in h2, "strip left modern header markers"
    assert "coopClientSaves" not in b2, "strip left the embed block"
    return host_dual, client_dual


def _remove_indented_block(text, key):
    """Drop a block-style mapping key (e.g. 'coopItems:') and every line indented
    deeper than it, at any nesting depth. Preserves everything else byte-for-byte."""
    lines = text.splitlines(keepends=True)
    out, i = [], 0
    while i < len(lines):
        m = re.match(r"^(\s*)" + re.escape(key) + r":\s*$", lines[i].rstrip("\r\n"))
        if m:
            indent = len(m.group(1))
            i += 1
            while i < len(lines):
                nxt = lines[i]
                if nxt.strip() == "":
                    i += 1
                    continue
                if len(nxt) - len(nxt.lstrip()) > indent:
                    i += 1
                else:
                    break
            continue
        out.append(lines[i])
        i += 1
    return "".join(out)


def derive_solo(modern_text):
    """From the same modern host save produce a loadable SOLO save carrying the fork
    build's always-written coop keys but NO genuine cross-instance link: strip the
    modern markers, neutralize every strong soldier/craft link back to its default,
    and inject a random per-object coopUfoId onto the first ufo (if any). Detector
    v2.3 must classify this Solo and the real load path must load it straight to the
    geoscape without gating - the end-to-end proof of the false-positive fix."""
    t = strip_modern_coop_fields(modern_text)
    # neutralize any STRONG soldier/vehicle link values back to their defaults
    t = re.sub(r"(?m)^(\s+)coop: [1-9]\d*(\s*)$", r"\g<1>coop: 0\g<2>", t)
    t = re.sub(r"(?m)^(\s+)coopbase: (?!-1\b)-?\d+(\s*)$", r"\g<1>coopbase: -1\g<2>", t)
    t = re.sub(r"(?m)^(\s+)coopcraft: (?!-1\b)-?\d+(\s*)$", r"\g<1>coopcraft: -1\g<2>", t)
    t = re.sub(r"(?m)^(\s+)coopcrafttype: (?!''\s*$).*$", r"\g<1>coopcrafttype: ''", t)
    # drop strong craft dest-id lines + the coopItems peer-item block
    t = re.sub(r"(?m)^\s+coopDest(?:Ufo|Mission)Id: .*\r?\n", "", t)
    t = _remove_indented_block(t, "coopItems")
    return t


def generate_fixtures():
    """Bring up a real co-op campaign, save it modern, and return the derived legacy
    DUAL (host_text, client_text) plus a SOLO host text - all from the same real,
    loadable geoscape save."""
    host_dir = make_user_dir("upg_gen_host")
    client_dir = make_user_dir("upg_gen_client")
    host = GameClient("host", 48730, host_dir)
    client = GameClient("client", 48731, client_dir)
    try:
        host.spawn(); client.spawn(); host.connect(); client.connect()
        session.new_campaign(host, client, host_name=HOST_NAME, client_name=CLIENT_NAME)
        host.ok({"cmd": "save_game", "file": "modern_src.sav"})
        modern = open(os.path.join(host_dir, "xcom1", "modern_src.sav"), encoding="utf-8").read()
        host_dual, client_dual = derive_legacy_dual(modern)
        solo_text = derive_solo(modern)
        return host_dual, client_dual, solo_text
    finally:
        shutdown_clients(host, client)


def test_gate(host_text):
    """The un-upgraded DUAL save must be intercepted by the load gate, not
    loaded as a solo geoscape."""
    d = make_user_dir("upg_gate")
    with open(os.path.join(d, "xcom1", DUAL_HOST), "w", encoding="utf-8", newline="\n") as f:
        f.write(host_text)
    host = GameClient("host", 48732, d)
    try:
        host.spawn(); host.connect()
        # sanity: detector agrees this is a legacy dual before we drive the menu
        det = host.ok({"cmd": "upgrade_detect", "file": DUAL_HOST})
        assert det["kind"] == "legacy" and det["variant"] == "dual", det
        host.ok({"cmd": "load_save_menu", "file": DUAL_HOST})
        # the gate pushes SaveUpgradeDialogState; assert it appears
        host.wait_for("upgrade dialog", lambda: session.has_state(host, "SaveUpgradeDialogState"))
        st = host.cmd({"cmd": "get_state"})["states"]
        assert not any("GeoscapeState" in s for s in st), f"save loaded as solo geoscape despite gate: {st}"
        assert not any("HostMenu" in s for s in st), f"save reached the host window without upgrading: {st}"
        print("PASS gate: legacy dual intercepted -> SaveUpgradeDialogState (did not load as solo)")
    finally:
        host.shutdown()


def test_solo_never_gates(solo_text):
    """A real, loadable SOLO save that still carries the fork build's always-written
    coop keys (coop_gamemode, per-soldier coopname, default coop link fields) must
    NEVER gate: the detector classifies it Solo and the real load path loads it
    straight to the geoscape with NO upgrade dialog. This is the end-to-end proof of
    the false-positive fix (detector v2.3)."""
    d = make_user_dir("upg_solo_never")
    solo_name = "solo_src.sav"
    with open(os.path.join(d, "xcom1", solo_name), "w", encoding="utf-8", newline="\n") as f:
        f.write(solo_text)
    host = GameClient("host", 48735, d)
    try:
        host.spawn(); host.connect()
        det = host.ok({"cmd": "upgrade_detect", "file": solo_name})
        assert det["kind"] == "solo", det
        assert det["needsUpgrade"] is False, det
        # the real load path must reach a normal geoscape - no upgrade dialog at all
        host.ok({"cmd": "load_save_menu", "file": solo_name})
        host.wait_for("solo geoscape", lambda: session.has_state(host, "GeoscapeState"))
        st = host.cmd({"cmd": "get_state"})["states"]
        assert not any("SaveUpgrade" in s for s in st), f"solo save was gated by the upgrader: {st}"
        assert not any("HostMenu" in s for s in st), f"solo save loaded as co-op: {st}"
        markers = host.ok({"cmd": "save_markers"})
        assert markers["coop"] is False, f"solo save must load as solo (coop=false): {markers}"
        print("PASS solo-never-gates: fork-era solo save loaded straight to geoscape, no gate")
    finally:
        host.shutdown()


def test_upgrade_and_rejoin(host_text, client_text):
    """Upgrade the DUAL pair headless, then LOAD the upgraded save through the
    real menu flow and have a fresh client rejoin and receive its world."""
    host_dir = make_user_dir("upg_flow_host")
    client_dir = make_user_dir("upg_flow_client")
    with open(os.path.join(host_dir, "xcom1", DUAL_HOST), "w", encoding="utf-8", newline="\n") as f:
        f.write(host_text)
    with open(os.path.join(host_dir, "xcom1", DUAL_CLIENT), "w", encoding="utf-8", newline="\n") as f:
        f.write(client_text)

    host = GameClient("host", 48733, host_dir)
    client = GameClient("client", 48734, client_dir)
    try:
        host.spawn(); client.spawn(); host.connect(); client.connect()

        # 1. upgrade headless (chained migration -> a NEW upgraded file; original untouched)
        r = host.ok({"cmd": "upgrade_run", "host": DUAL_HOST, "client": DUAL_CLIENT,
                     "clientName": CLIENT_NAME, "hostName": HOST_NAME})
        assert r["success"] is True, f"upgrade failed: {r}"
        upgraded = DUAL_HOST[:-4] + "_upgraded.sav"
        assert os.path.exists(os.path.join(host_dir, "xcom1", upgraded)), "no upgraded file written"
        assert host.ok({"cmd": "upgrade_detect", "file": DUAL_HOST})["kind"] == "legacy", "original must stay legacy"
        assert host.ok({"cmd": "upgrade_detect", "file": upgraded})["kind"] == "current", "upgraded not current"
        print("PASS upgrade: original untouched, upgraded file is schema-current")

        # 2. LOAD the UPGRADED file through the real menu -> host window -> resume
        #    lobby, then a fresh client rejoins with the exact name and is served
        #    its world (this is the proven resume flow, driven on an UPGRADED save).
        session.resume_campaign(host, client, upgraded, port="47950",
                                host_name=HOST_NAME, client_name=CLIENT_NAME)

        # 3. spot-check the resumed world on both sides
        markers = host.ok({"cmd": "save_markers"})
        assert markers["coop"] is True, markers
        assert markers["coopPlayers"] == [HOST_NAME, CLIENT_NAME], markers["coopPlayers"]
        cc = client.cmd({"cmd": "get_coop"})
        assert cc.get("hasSave"), f"client did not receive a world after rejoin: {cc}"
        # client received its world from the host embed (zero-disk invariant holds)
        session.assert_client_zero_disk(client_dir)
        print("PASS rejoin: upgraded save loaded, client streamed its world, roster intact, zero-disk")
    finally:
        shutdown_clients(host, client)


def window(gc):
    """What the player sees of the top screen: {"buttons", "texts", "fields", "list"}."""
    out = {"buttons": [], "texts": [], "fields": 0, "list": False}
    for w in gc.ok({"cmd": "list_widgets"})["widgets"]:
        kind = str(w.get("type", "")).split("::")[-1]
        if not w.get("visible"):
            continue
        if kind == "TextButton":
            out["buttons"].append(w["text"])
        elif kind == "Text" and w.get("text"):
            out["texts"].append(w["text"])
        elif kind == "TextEdit":
            out["fields"] += 1
        elif kind == "TextList":
            out["list"] = True
    return out


def open_input_window(gc, name):
    """Load `name` from the menu and press "Create upgraded save"; returns the input window as window() reads it."""
    gc.ok({"cmd": "load_save_menu", "file": name})
    gc.wait_for("upgrade dialog", lambda: session.top_state(gc) == "SaveUpgradeDialogState", timeout=30, interval=0.1)
    click(gc, "Create upgraded save")
    gc.wait_for("upgrade input window", lambda: session.top_state(gc) == "SaveUpgradeClientState",
                timeout=30, interval=0.1)
    return window(gc)


def click(gc, caption):
    r = session.click_widget_ready(gc, caption)
    assert r.get("ok"), f"'{caption}' was not clicked: {r}, the window shows {window(gc)}"


def after_click(gc, caption, was="SaveUpgradeClientState"):
    """Click `caption` on screen `was` and return (the screen that comes next, what it shows)."""
    click(gc, caption)
    top = gc.wait_for(f"answer to '{caption}'",
                      lambda: session.top_state(gc) if session.top_state(gc) != was else None,
                      timeout=30, interval=0.1)
    return top, window(gc)


def leave(gc, caption, back):
    """Press `caption` until the screen `back` is on top again."""
    click(gc, caption)
    gc.wait_for(f"back on {back}", lambda: session.top_state(gc) == back, timeout=30, interval=0.1)


def pvp_first_format(gamemode):
    """fixtures/pvp_xcom_host_geoscape.sav (a loadable PvP save of the previous
    build, the host plays X-COM) as the oldest format wrote it: no co-op header,
    no embedded world, and one link to the other player's base."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "pvp_xcom_host_geoscape.sav")
    with open(path, "r", encoding="utf-8") as f:
        text = strip_modern_coop_fields(f.read())
    text = re.sub(r"(?m)^(\s+)coopbase: .*$", r"\g<1>coopbase: 4501", text, count=1)
    assert "coopbase: 4501" in text and "\ncoop_gamemode: 2" in text
    return text.replace("\ncoop_gamemode: 2", f"\ncoop_gamemode: {gamemode}")


def test_windows():
    """The input window per kind of save, driven as the player does. Every row is
    checked before the test fails."""
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures"))
    import synth
    fails = []

    def check(row, ok, detail):
        print(("PASS " if ok else "FAIL ") + f"window {row}: {detail}")
        if not ok:
            fails.append(row)

    d = make_user_dir("upg_windows")
    folder = os.path.join(d, "xcom1")
    for name in os.listdir(folder):
        if name.endswith((".sav", ".data")):
            os.remove(os.path.join(folder, name))

    def only(files):
        for name in os.listdir(folder):
            if name.endswith((".sav", ".data")):
                os.remove(os.path.join(folder, name))
        for name, text in files.items():
            with open(os.path.join(folder, name), "w", encoding="utf-8", newline="\n") as f:
                f.write(text)

    host = GameClient("host", 48736, d)
    client = GameClient("client", 48737, make_user_dir("upg_windows_client"))
    try:
        host.spawn(); client.spawn(); host.connect(); client.connect()

        # 1. The other player's world is in the file, or beside it.
        for kind, files, player in (
                ("embed", {"embed_host.sav": synth.embed_host()}, "Bob"),
                ("sidecar", {"sidecar_host.sav": synth.sidecar_host(),
                             synth.sidecar_data_name(): synth.sidecar_data()}, "Carol")):
            only(files)
            name = kind + "_host.sav"
            w = open_input_window(host, name)
            check(f"{kind} asks", not w["list"] and w["fields"] == 1 and w["buttons"] == ["Continue", "CANCEL"],
                  f"file list {w['list']}, text fields {w['fields']}, buttons {w['buttons']}")
            stale = [t for t in w["texts"] if "optional" in t.lower() or "leave blank" in t.lower()
                     or "copy the other" in t.lower()]
            check(f"{kind} texts", not stale, f"texts that do not apply: {stale}")
            top, shown = after_click(host, "Continue")
            check(f"{kind} empty name", top == "SaveUpgradeMessageState"
                  and any("Enter your own player name" in t for t in shown["texts"]),
                  f"{top} shows {shown['texts']}")
            leave(host, "OK", "SaveUpgradeClientState")
            host.ok({"cmd": "set_text_edit", "nth": w["fields"] - 1, "text": "HostGuy"})
            top, shown = after_click(host, "Continue")
            check(f"{kind} goes on", top == "SaveUpgradeSummaryState", f"{top} shows {shown['texts']}")
            if top == "SaveUpgradeSummaryState":
                check(f"{kind} summary", any(f"join with the name '{player}'" in t for t in shown["texts"]),
                      f"{shown['texts']}")

        # 2. An old PvP save, the host plays the aliens: no Skip.
        only({"pvp_old.sav": pvp_first_format(3)})
        w = open_input_window(host, "pvp_old.sav")
        check("alien host skip", w["list"] and "Skip - fresh start" not in w["buttons"],
              f"file list {w['list']}, buttons {w['buttons']}")

        # 3. The host plays X-COM: Skip asks for the other player's name, then goes on.
        only({"pvp_old.sav": pvp_first_format(2)})
        w = open_input_window(host, "pvp_old.sav")
        check("skip offered", w["list"] and w["fields"] == 2 and "Skip - fresh start" in w["buttons"],
              f"file list {w['list']}, text fields {w['fields']}, buttons {w['buttons']}")
        host.ok({"cmd": "set_text_edit", "nth": 1, "text": HOST_NAME})
        top, shown = after_click(host, "Skip")
        check("skip without a name", top == "SaveUpgradeMessageState"
              and any("Enter the other player's name" in t for t in shown["texts"]), f"{top} shows {shown['texts']}")
        leave(host, "Cancel" if "Cancel" in shown["buttons"] else "OK", "SaveUpgradeClientState")
        host.ok({"cmd": "set_text_edit", "nth": 0, "text": CLIENT_NAME})
        top, shown = after_click(host, "Skip")
        check("skip warns", top == "SaveUpgradeMessageState" and "Continue anyway" in shown["buttons"],
              f"{top} shows {shown['texts']}, buttons {shown['buttons']}")
        if "Continue anyway" in shown["buttons"]:
            top, shown = after_click(host, "Continue anyway", was="SaveUpgradeMessageState")
            check("skip goes on", top == "SaveUpgradeSummaryState", f"{top} shows {shown['texts']}")
            check("skip summary", any(f"join with the name '{CLIENT_NAME}'" in t for t in shown["texts"]),
                  f"{shown['texts']}")
        done = os.path.exists(os.path.join(folder, "pvp_old_upgraded.sav"))
        check("skip file", done, f"upgraded file written: {done}")
        if done:
            session.resume_campaign(host, client, "pvp_old_upgraded.sav", port="47951",
                                    host_name=HOST_NAME, client_name=CLIENT_NAME)
            bases = client.ok({"cmd": "get_soldiers"})["bases"]
            check("skip rejoin", [b["name"] for b in bases] == ["XcomBase"],
                  f"the other player is in the campaign and holds its world: {[b['name'] for b in bases]}")
    finally:
        shutdown_clients(host, client)
    assert not fails, f"upgrade window rows failed: {fails}"


def main():
    test_windows()
    host_text, client_text, solo_text = generate_fixtures()
    print("derived legacy DUAL pair + a solo save from a real campaign save")
    test_gate(host_text)
    test_solo_never_gates(solo_text)
    test_upgrade_and_rejoin(host_text, client_text)
    print("ALL PASS test_save_upgrade_flow")


if __name__ == "__main__":
    main()
