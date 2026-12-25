"""The game's own files work when the user folder has a letter outside plain English in its name (one game, the user
folder "letters_caf\\u00e9", no second player, nothing live: the room servers of the config are closed local ports and
reports go to report_relay_mock.MockRelay).

  UPLOAD  a desync report with Always send: the relay gets one POST /report whose body is the zip's bytes.
  READ    files written before the start are used: player_name.json fills the server list's name field, the server of
          servers.json is in the list, rendezvous_selection.json picks the second room server (from the config file, which
          is in the same folder and is named by OXC_RENDEZVOUS_CONFIG), client_address.json fills Direct Connect and
          host_address.json fills the host screen.
  WRITE   a letter typed in the name field is in player_name.json, Filter + OK writes filters.json, Add Server + ADD
          adds a second server to servers.json, and Direct Connect + JOIN writes client_address.json.

Run:  python tools/coop_test/test_user_folder_letters.py
"""

import json
import os
import sys
import time
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import geo
import session
import test_crash_reporter as tcr
from harness import GameClient, make_user_dir
from report_relay_mock import MockRelay

STEP_S = 10.0
KEY = "AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8="  # a key's length, no secret
RID = "0123456789abcdef"
FAILS = []


def cell(label, ok, want=None, got=None):
    print(f"{'PASS' if ok else 'FAIL'} {label}" + ("" if ok else f": want {want!r}, got {got!r}"), flush=True)
    if not ok:
        FAILS.append(label)
    return ok


def wait(pred, timeout=STEP_S):
    t0 = time.time()
    while time.time() - t0 < timeout:
        got = pred()
        if got:
            return got
        time.sleep(0.05)
    return None


def write_json(path, value):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(value, f)


def read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def top(g):
    return geo.top_state(g).split("::")[-1]


def fields(g):
    return [w["editText"] for w in g.ok({"cmd": "list_widgets"})["widgets"] if "editText" in w]


def open_menu(g, label, state):
    session.click_widget_ready(g, label)
    return wait(lambda: top(g) == state)


def back(g, state="ServerList"):
    session.click_widget_ready(g, "CANCEL")
    return wait(lambda: top(g) == state)


def upload(g, relay):
    folder = os.path.join(g.user_dir, "desync-reports")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, "desync-test.zip")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("desync-info.json", '{"report": "desync"}')
    g.ok({"cmd": "report_set_mode", "mode": 1})
    g.ok({"cmd": "report_raise", "kind": "battle", "reportId": RID, "zipPath": path, "repaired": True,
          "githubUrl": "https://github.com/OpenXcom-Coop/OpenXcom-Coop-Mod/issues/new?title=test"})
    wait(lambda: relay.requests or (g.ok({"cmd": "report_state"}).get("notice") or {}).get("visible"))
    with open(path, "rb") as f:
        want = f.read()
    got = [r.get("body") == want for r in relay.requests]
    cell("UPLOAD the relay gets the report's zip", got == [True], "one request, its body the zip's bytes",
         [got, (g.ok({"cmd": "report_state"}).get("notice") or {}).get("lines")])


def menus(g, folder):
    g.ok({"cmd": "open_server_browser"})
    cell("READ player_name.json: the name field", bool(wait(lambda: "Rosa" in fields(g), 3.0)), "Rosa", fields(g))
    wait(lambda: g.ok({"cmd": "server_list_rows"})["rows"], 3.0)
    rows = [r["name"] for r in g.ok({"cmd": "server_list_rows"})["rows"] if r["added"]]
    cell("READ servers.json: the added server is in the list", rows == ["Mesa"], ["Mesa"], rows)
    combo = g.ok({"cmd": "server_combo"})
    cell("READ the room servers and rendezvous_selection.json: the second one is picked",
         len(combo["options"]) == 2 and combo["selected"] == 1, "2 servers, 1 picked",
         [combo["selected"], [o["label"] for o in combo["options"]]])

    for label, state, want in (("DIRECT CONNECT", "DirectConnect", ["127.0.0.1", "5994"]),
                               ("HOST", "HostMenu", ["Rosa's game", "5995"])):
        opened = open_menu(g, label, state)
        got = fields(g)
        cell(f"READ {'client' if state == 'DirectConnect' else 'host'}_address.json: {state} shows it",
             bool(opened) and all(w in got for w in want), want, [top(g), got])
        back(g)

    at = next((w for w in g.ok({"cmd": "list_widgets"})["widgets"] if w.get("editText") in ("Rosa", "Jane Kelly")), None)
    g.ok({"cmd": "inject_input", "kind": "click", "x": round((at["x"] + 4) * 2), "y": round((at["y"] + 4) * 2)})
    wait(lambda: any(w.get("focused") for w in g.ok({"cmd": "list_widgets"})["widgets"]))
    g.ok({"cmd": "inject_input", "kind": "key", "key": ord("x"), "unicode": ord("x")})
    path = os.path.join(folder, "player_name.json")
    wait(lambda: (read_json(path) or {}).get("name") == "Rosax", 3.0)
    cell("WRITE player_name.json: the typed letter", (read_json(path) or {}).get("name") == "Rosax", "Rosax", read_json(path))
    g.ok({"cmd": "inject_input", "kind": "key", "key": 13, "unicode": 13})

    path = os.path.join(folder, "filters.json")
    open_menu(g, "FILTER", "FilterMenu")
    session.click_widget_ready(g, "OK")
    wait(lambda: top(g) == "ServerList")
    cell("WRITE filters.json: the filters", "NetworkProtocol" in (read_json(path) or {}), "NetworkProtocol", read_json(path))

    path = os.path.join(folder, "servers.json")
    open_menu(g, "ADD SERVER", "AddServerMenu")
    # ADD takes an address and a port from 1 to 65535 only
    for shown, typed in (("IP-ADDRESS", "127.0.0.1"), ("PORT", "5997")):
        field = next(w for w in g.ok({"cmd": "list_widgets"})["widgets"] if w.get("editText") == shown)
        g.ok({"cmd": "set_edit_text", "idx": field["idx"], "text": typed})
    session.click_widget_ready(g, "ADD")
    wait(lambda: top(g) == "ServerList")
    got = len((read_json(path) or {}).get("servers", []))
    cell("WRITE servers.json: a second server", got == 2, 2, got)

    path = os.path.join(folder, "client_address.json")
    os.remove(path)
    if cell("WRITE precondition: Direct Connect opens", bool(open_menu(g, "DIRECT CONNECT", "DirectConnect")),
            "DirectConnect", top(g)):
        shown = fields(g)
        session.click_widget_ready(g, "JOIN")
        wait(lambda: read_json(path), 3.0)
        cell("WRITE client_address.json: the address", sorted((read_json(path) or {}).values()) == sorted(shown), shown,
             read_json(path))


def main():
    t0 = time.time()
    d = make_user_dir("letters_caf\u00e9")
    folder = os.path.join(d, "xcom1")
    write_json(os.path.join(folder, "player_name.json"), {"name": "Rosa"})
    write_json(os.path.join(folder, "servers.json"), {"servers": [
        {"server": "Mesa", "ipAddress": "127.0.0.1", "port": "5996", "region": "EUROPE", "campaign": True, "isUDP": False}]})
    write_json(os.path.join(folder, "rendezvous_selection.json"), {"name": "Test Server B"})
    write_json(os.path.join(folder, "client_address.json"), {"ip": "127.0.0.1", "port": "5994"})
    write_json(os.path.join(folder, "host_address.json"), {"server": "Rosa's game", "port": "5995", "password": ""})
    config = os.path.join(d, "rendezvous_test.json")
    write_json(config, {"servers": [
        {"name": f"Test Server {n}", "host": "127.0.0.1", "tcpPort": p, "udpPort": p + 1, "gameVersion": "test",
         "serverBoxPublicKey": KEY, "serverSignPublicKey": KEY} for n, p in (("A", 5990), ("B", 5992))]})
    g = GameClient("letters", None, d)
    crashes = tcr.crash_names()
    with MockRelay() as relay:
        kept = {k: os.environ.get(k) for k in ("OXC_REPORT_URL", "OXC_RENDEZVOUS_CONFIG")}
        os.environ["OXC_REPORT_URL"] = relay.url
        os.environ["OXC_RENDEZVOUS_CONFIG"] = config
        try:
            g.spawn()
        finally:
            for k, v in kept.items():
                os.environ.pop(k, None) if v is None else os.environ.update({k: v})
        try:
            g.connect(timeout=60)
            tcr.settle(g, 60)
            upload(g, relay)
            g.ok({"cmd": "report_hide_notice"})
            g.ok({"cmd": "open_new_game"})
            g.ok({"cmd": "newgame_ok"})
            g.ok({"cmd": "place_first_base", "lon": 0.7063353365604198, "lat": -0.5070346730015731, "name": "Base 1"})
            menus(g, folder)
        finally:
            g.shutdown()
    new = sorted(tcr.crash_names() - crashes)
    cell("no crash file", not new, [], new)
    print(f"{'PASS' if not FAILS else 'FAIL'} test_user_folder_letters: {len(FAILS)} failed {FAILS}, "
          f"{time.time() - t0:.1f} s", flush=True)
    return 0 if not FAILS else 2


if __name__ == "__main__":
    sys.exit(main())
