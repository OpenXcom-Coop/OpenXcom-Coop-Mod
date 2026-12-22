"""test_coop_voice_sets.py: a voice set a player picks for a soldier outside a battle reaches the host and the partner.
Fixture mod Coop_Voice_Test (both machines): unit response sounds on, STR_SOLDIER gets three voice sets
STR_VOICETEST_A / _B / _C. Test commands: voice_probe (read-only: every soldier's voice, the voice screen's rows with their
click points, the battle units when a battle exists), open_soldier_info, open_soldiers / soldiers_inventory /
soldiers_ok, inventory_click, shared_cmd. Real input: Ctrl (inject_input modstate) + the soldier screen's armor button
(click_widget) opens the voice screen; a left click on a row (inject_input at the row's wx / wy) picks it.
The SHARED boot: shared_client_pick (the client picks a voice for its own soldier; host and client read the pick, the
replica asks for no re-copy), shared_partner_refused (a soldier_voice the client sends for a host soldier is refused
"not your soldier"; nothing changes), shared_rejoin (the client leaves to the main menu and rejoins: it still reads its
pick). The SEPARATE boot: separate_client_pick, separate_partner_refused ("STR_COOP_NOT_YOUR_SOLDIER"),
separate_base_equipment_pick (the client opens the base equipment screen of its own base, Ctrl + the paper doll opens
the voice screen for the shown soldier, and the pick reaches the host).
The picked set is the first of the three that differs from both machines' values for that soldier.
"guard:" cells are guards (CAPTURE on a miss). EVIDENCE then PASS / FAIL per row; ONE run; exit 0 only if all pass, else 2.
"""

import json
import os
import sys
import time
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import geo  # noqa: E402
import session  # noqa: E402
import shared_fixture  # noqa: E402
from harness import GameClient, make_user_dir, shutdown_clients  # noqa: E402

MOD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mods", "Coop_Voice_Test")
PORTS = (49658, 49659, 49006)                     # host test port, client test port, lobby (both boots, one at a time)
BOOT_SHARED, BOOT_SEPARATE = "voice_sets_shared", "voice_sets_separate"
VOICES = ("STR_VOICETEST_A", "STR_VOICETEST_B", "STR_VOICETEST_C")
NOT_YOURS_SHARED, NOT_YOURS_SEPARATE = "not your soldier", "STR_COOP_NOT_YOUR_SOLDIER"
RECONNECT = 62                                    # the host's "Waiting for <name> to reconnect..." CoopState code
POLL_S, UI_S, BETWEEN_S, CLEAN_S, SETTLE_S = 4.0, 5.0, 30, 2.0, 0.25
INFO, VOICE, GEO, INV = "SoldierInfoState", "SoldierVoiceState", "GeoscapeState", "InventoryState"


class GuardMiss(Exception):
    """A guard failed: the row ends after its CAPTURE line."""


def short(e, n=500):
    s = f"{type(e).__name__}: {e}"
    return s if len(s) <= n else s[:n] + "..."


def wait_until(pred, timeout, interval=0.1):
    t0 = time.time()
    while not (last := pred()) and time.time() - t0 < timeout:
        time.sleep(interval)
    return bool(last), last


def pick(d, *keys): return {k: d.get(k) for k in keys}  # noqa: E704
def stack(gc): return session.states_stripped(gc)  # noqa: E704
def top(gc): return (stack(gc) or [""])[-1]  # noqa: E704
def vp(gc): return gc.cmd({"cmd": "voice_probe"})  # noqa: E704
def requests(gc): return gc.cmd({"cmd": "shared_resync_stats"}).get("requests")  # noqa: E704
def fs(gc): return pick(gc.cmd({"cmd": "shared_stats"}), "failCount", "lastFail", "applyCount")  # noqa: E704
def on_geo(*gcs): return all(top(gc) == GEO for gc in gcs)  # noqa: E704


def voice(gc, sid):
    """THIS machine's voice of soldier `sid` (None = not listed)."""
    return next((s.get("voice") for s in vp(gc).get("soldiers") or [] if s.get("id") == sid), None)


def host_dialog(h):
    d = h.cmd({"cmd": "coop_dialog_info"})
    return {k: d.get(k) for k in ("code", "backVisible", "title")}


class Row:
    def __init__(self, rid):
        self.rid, self.t0, self.ev, self.fails, self.passed, self.ids = rid, time.time(), {}, [], [], ()

    def cell(self, name, ok, detail=""):
        (self.passed.append(name) if ok else self.fails.append(f"{name}: {detail}"))
        return ok


def guard(r, x, name, ok, detail):
    """A miss: CAPTURE both machines' stack, shared_stats, replica requests and the row soldiers' voices."""
    if r.cell("guard:" + name, ok, detail):
        return
    cap = {}
    for gc in (x.host, x.client):
        try:
            cap[gc.name] = {"stack": stack(gc), "shared_stats": gc.cmd({"cmd": "shared_stats"}), "requests": requests(gc),
                            "voices": {i: voice(gc, i) for i in r.ids}}
        except Exception as e:
            cap[gc.name] = f"probe failed: {short(e)}"
    print(f"CAPTURE {r.rid} (guard {name}): {json.dumps(cap, sort_keys=True, default=str)}", flush=True)
    raise GuardMiss(f"guard {name}")


def start(r, x):
    """Both machines on the geoscape with no replica re-copy pending; returns the client's re-copy request count."""
    ok = wait_until(lambda: on_geo(x.host, x.client)
                    and not x.client.cmd({"cmd": "shared_resync_stats"}).get("pending"), BETWEEN_S, 0.2)[0]
    guard(r, x, "start", ok, f"stacks {stack(x.host)} / {stack(x.client)}")
    return requests(x.client)


def choose(values):
    """The first of the three sets that differs from both machines' values."""
    return next(v for v in VOICES if v not in values)


def click_row(r, x, gc, want, tag, back):
    """The voice screen is on top: a real left click on the row named `want`; guard: `back` is on top again."""
    r.ev[f"{tag} ready s"] = session.wait_widget_ready(gc, "CANCEL")      # the POPUP window hides the list while it opens
    time.sleep(SETTLE_S)
    ok, p = wait_until(lambda: (lambda q: q if q.get("voiceScreen", {}).get("open") else None)(vp(gc)), UI_S)
    guard(r, x, f"{tag} voice screen", ok, f"stack {stack(gc)}")
    rows = p["voiceScreen"]["rows"]
    row = next((w for w in rows if w.get("name") == want), {})
    r.ev[f"{tag} rows"] = rows
    guard(r, x, f"{tag} row {want}", "wx" in row, f"rows {rows}")
    r.ev[f"{tag} click"] = gc.cmd({"cmd": "inject_input", "kind": "click", "x": row["wx"], "y": row["wy"]})
    guard(r, x, f"{tag} back", wait_until(lambda: top(gc) == back, UI_S)[0], f"stack {stack(gc)}")


def pick_on_info(r, x, gc, sid, want, tag):
    """open_soldier_info -> Ctrl + the armor button (the 110x14 TextButton) -> the voice screen -> left click on the
    row `want` -> back on the soldier screen -> OK."""
    o = gc.cmd({"cmd": "open_soldier_info", "soldierId": sid})
    guard(r, x, f"{tag} open", o.get("ok") is True and wait_until(lambda: top(gc) == INFO, UI_S)[0], f"{o}; {stack(gc)}")
    session.wait_widget_ready(gc, "OK")
    time.sleep(SETTLE_S)
    ws = [w for w in gc.cmd({"cmd": "list_widgets"}).get("widgets", []) if w.get("interactive") and w.get("visible")]
    nth = next((i for i, w in enumerate(ws) if "TextButton" in w.get("type", "") and w.get("w") == 110
                and w.get("h") == 14), None)
    guard(r, x, f"{tag} armor button", nth is not None, f"widgets {ws}")
    try:
        r.ev[f"{tag} ctrl"] = gc.cmd({"cmd": "inject_input", "kind": "modstate", "mod": "ctrl"})
        r.ev[f"{tag} armor"] = gc.cmd({"cmd": "click_widget", "nth": nth})
        opened = wait_until(lambda: top(gc) == VOICE, UI_S)[0]
    finally:
        gc.cmd({"cmd": "inject_input", "kind": "modstate", "mod": "none"})
    guard(r, x, f"{tag} voice screen opened", opened, f"stack {stack(gc)}")
    click_row(r, x, gc, want, tag, INFO)
    session.wait_widget_ready(gc, "OK")
    time.sleep(SETTLE_S)
    cw = gc.cmd({"cmd": "click_widget", "match": "OK"})
    guard(r, x, f"{tag} closed", wait_until(lambda: top(gc) == GEO, UI_S)[0] and cw.get("ok") is True,
          f"click {cw}; stack {stack(gc)}")


def reach(r, x, sid, want, q0):
    """Both machines' voice of `sid` until both read `want` (POLL_S); then the replica's re-copy count after CLEAN_S."""
    t0 = time.time()
    both = wait_until(lambda: voice(x.host, sid) == want and voice(x.client, sid) == want, POLL_S)[0]
    r.ev["reach s"] = round(time.time() - t0, 2) if both else None
    time.sleep(CLEAN_S)
    now = {gc.name: voice(gc, sid) for gc in (x.host, x.client)}
    r.ev["after host / client"] = [now["host"], now["client"]]
    r.cell("hostHolds", now["host"] == want, f"host reads {now['host']!r} (want {want!r}): the pick stayed on the client")
    r.cell("clientHolds", now["client"] == want, f"client reads {now['client']!r} (want {want!r})")
    q1 = requests(x.client)
    r.ev["replica re-copy requests before / after"] = [q0, q1]
    r.cell("noRecopy", q1 == q0, f"the client's re-copy requests {q0} -> {q1}: the pick caused a world repair")
    return now


def row_client_pick(r, x):
    """The client picks a voice for its own soldier on the soldier screen; host and client then read the pick."""
    sid = x.own[0]
    r.ids = (sid,)
    q0 = start(r, x)
    b = r.ev["before host / client"] = [voice(x.host, sid), voice(x.client, sid)]
    want = r.ev["pick"] = choose(b)
    pick_on_info(r, x, x.client, sid, want, "client own")
    r.ev["client right after the click"] = voice(x.client, sid)
    reach(r, x, sid, want, q0)
    x.picked[sid] = want


def refused_box(r, x, gc, tag):
    """A refused command may raise CoopState on its sender: close it; guard: back on the geoscape."""
    wait_until(lambda: "CoopState" in top(gc), 1.0, 0.05)
    r.ev["box " + tag] = gc.cmd({"cmd": "coop_dialog_back"}) if "CoopState" in top(gc) else {"none": stack(gc)}
    guard(r, x, tag + " box closed", wait_until(lambda: top(gc) == GEO, UI_S, 0.05)[0], f"stack {stack(gc)}")


def row_partner_refused(r, x):
    """The client sends a soldier_voice for one of the host's soldiers, as a stale or changed client could: the host
    refuses it and neither machine changes."""
    h, c = x.host, x.client
    sid = x.partner[0]
    r.ids = (sid,)
    q0 = start(r, x)
    b = r.ev["before host / client"] = [voice(h, sid), voice(c, sid)]
    want = r.ev["sent"] = choose(b)
    f0 = fs(c)
    r.ev["send"] = c.cmd({"cmd": "shared_cmd", "jcmd": "soldier_voice", "baseId": x.partnerBase,
                          "payload": {"soldierId": sid, "voice": want}})
    ok = wait_until(lambda: fs(c)["failCount"] > f0["failCount"], UI_S)[0]
    f = r.ev["client shared_stats before / after"] = [f0, fs(c)]
    refused_box(r, x, c, "soldier_voice")
    r.cell("refused", ok and f[1].get("lastFail") == x.notYours,
           f"client failCount {f0['failCount']} -> {f[1].get('failCount')}, lastFail {f[1].get('lastFail')!r} "
           f"(want {x.notYours!r})")
    time.sleep(CLEAN_S)
    now = r.ev["after host / client"] = [voice(h, sid), voice(c, sid)]
    r.cell("unchanged", now == b, f"host / client {now} (want {b})")
    r.cell("noRecopy", requests(c) == q0, f"the client's re-copy requests {q0} -> {requests(c)}")


def row_rejoin(r, x):
    """The client leaves to the main menu and rejoins: the world it loads holds its earlier pick."""
    h, c = x.host, x.client
    r.ids = tuple(x.picked)
    start(r, x)
    guard(r, x, "a pick to check", bool(x.picked), f"{x.picked}")
    r.ev["picked"] = {str(i): v for i, v in x.picked.items()}
    r.ev["before host / client"] = {str(i): [voice(h, i), voice(c, i)] for i in r.ids}
    r.ev["disconnect_to_menu"] = c.cmd({"cmd": "disconnect_to_menu"}).get("ok")
    t0 = time.time()
    left = wait_until(lambda: stack(h)[-1:] == ["CoopState"] and host_dialog(h)["code"] == RECONNECT
                      and stack(c)[-1:] == ["MainMenuState"], 30, 0.1)[0]
    guard(r, x, "left", left, f"host {host_dialog(h)} {stack(h)}, client {stack(c)}")
    r.ev["left s"] = round(time.time() - t0, 2)
    join, t1 = c.cmd({"cmd": "join_tcp", "ip": "127.0.0.1", "port": str(PORTS[2]), "player": "ClientPlayer"}), time.time()

    def resume_shown():
        for gc in (h, c):
            if session.has_state(gc, "Profile"):      # the Profile popups a join pushes
                # top: a press while the world loads would close the LoadGameState over the client's Profile
                gc.cmd({"cmd": "profile_ok", "top": True})
        d = host_dialog(h)
        return d["code"] == RECONNECT and d["backVisible"] is True
    shown = wait_until(resume_shown, 120, 0.2)[0]
    r.ev["join_tcp, RESUME shown s"] = [join.get("ok"), round(time.time() - t1, 2)]
    guard(r, x, "resume shown", shown, f"host {host_dialog(h)} {stack(h)}, client {stack(c)}")
    r.ev["RESUME"] = session.press_back_when_shown(h, "host RESUME", codes=(RECONNECT,)).get("ok")
    guard(r, x, "both on the geoscape", wait_until(lambda: on_geo(h, c), 30, 0.2)[0], f"{stack(h)} / {stack(c)}")
    now = {i: [voice(h, i), voice(c, i)] for i in r.ids}
    r.ev["after host / client"] = {str(i): v for i, v in now.items()}
    bad = {i: v for i, v in now.items() if v[1] != x.picked[i]}
    r.cell("clientKeepsPick", not bad, f"after the rejoin host / client {bad} (want the picks {r.ev['picked']}): the "
           "world the client loaded carries the host's old value")


def row_base_equipment_pick(r, x):
    """The client opens its own base's equipment screen (Soldiers > Inventory); Ctrl + the paper doll opens the voice
    screen for the shown soldier; the pick reaches the host."""
    h, c = x.host, x.client
    q0 = start(r, x)
    o = r.ev["open_soldiers"] = c.cmd({"cmd": "open_soldiers", "base": x.ownBase})
    guard(r, x, "soldiers screen", o.get("ok") is True and wait_until(lambda: "SoldiersState" in stack(c), UI_S)[0],
          f"{o}; {stack(c)}")
    r.ev["soldiers_inventory"] = c.cmd({"cmd": "soldiers_inventory"})
    guard(r, x, "inventory", wait_until(lambda: top(c) == INV, UI_S)[0], f"stack {stack(c)}")
    time.sleep(SETTLE_S)
    bt = vp(c).get("battle") or {}
    sid = bt.get("selectedSoldier")
    r.ids = (sid,)
    r.ev["battle"] = bt
    guard(r, x, "own soldier shown", bt.get("baseInventory") is True and sid in x.own, f"battle {bt}, own {x.own}")
    b = r.ev["before host / client"] = [voice(h, sid), voice(c, sid)]
    want = r.ev["pick"] = choose(b)
    try:
        r.ev["paperdoll"] = c.cmd({"cmd": "inventory_click", "widget": "paperdoll", "mod": "ctrl"})
        opened = wait_until(lambda: top(c) == VOICE, UI_S)[0]
    finally:
        c.cmd({"cmd": "inject_input", "kind": "modstate", "mod": "none"})
    guard(r, x, "voice screen opened", opened, f"stack {stack(c)}")
    click_row(r, x, c, want, "client base equipment", INV)
    r.ev["client right after the click"] = voice(c, sid)
    time.sleep(SETTLE_S)
    r.ev["ok"] = c.cmd({"cmd": "inventory_click", "widget": "ok"})
    wait_until(lambda: INV not in stack(c), UI_S)
    r.ev["soldiers_ok"] = c.cmd({"cmd": "soldiers_ok"})
    guard(r, x, "closed", wait_until(lambda: top(c) == GEO, UI_S)[0], f"stack {stack(c)}")
    reach(r, x, sid, want, q0)


def run_one(rid, fn, x, results):
    r = Row(rid)
    try:
        fn(r, x)
    except GuardMiss as e:
        r.ev["guardMiss"] = str(e)
    except Exception as e:
        r.cell("exception", False, short(e, 800))
    if any(f.startswith(("guard:", "exception")) for f in r.fails):
        try:
            for gc in (x.host, x.client):
                gc.cmd({"cmd": "inject_input", "kind": "modstate", "mod": "none"})
            geo.settle(x.host, x.client)
        except Exception as e:
            r.ev["settleAfterMiss"] = short(e)
    r.ev["cellsPassed"], r.ev["wallS"] = r.passed, round(time.time() - r.t0, 1)
    print(f"EVIDENCE {rid}: {json.dumps(r.ev, sort_keys=True, default=str)}", flush=True)
    results[rid] = not r.fails
    print(f"PASS {rid}" if not r.fails else f"FAIL {rid}: {len(r.fails)} cell(s): " + " | ".join(r.fails), flush=True)


def setup(x, tag):
    """Each machine's seat; the client's own soldiers and the host's soldiers (by owner) with the base each stands at."""
    seat = {gc.name: gc.cmd({"cmd": "synced_options_state"}).get("localSeat") for gc in (x.host, x.client)}
    bases = [b["name"] for b in x.client.ok({"cmd": "geo_state"})["bases"]]
    sols = vp(x.host).get("soldiers") or []
    own = [s for s in sols if s.get("owner") == seat["client"]]
    par = [s for s in sols if s.get("owner") == seat["host"]]
    if tag == BOOT_SEPARATE:
        own = [s for s in own if s.get("base") == "ClientBase"]
        par = [s for s in par if s.get("base") == "HostBase"]
    x.own, x.partner, x.picked = [s["id"] for s in own], [s["id"] for s in par], {}
    x.ownBase = own[0]["base"] if own else None
    x.partnerBase = bases.index(par[0]["base"]) if par and par[0]["base"] in bases else -1
    x.notYours = NOT_YOURS_SEPARATE if tag == BOOT_SEPARATE else NOT_YOURS_SHARED
    info = {"seats": seat, "bases": bases, "own": x.own, "partner": x.partner, "ownBase": x.ownBase,
            "partnerBase": x.partnerBase, "voices host": {s["id"]: s.get("voice") for s in sols},
            "voices client": {s["id"]: s.get("voice") for s in vp(x.client).get("soldiers") or []}}
    if not x.own or not x.partner or x.partnerBase < 0:
        raise RuntimeError(f"no own soldier / host soldier: {info}")
    return info


def boot_separate():
    hp, cp, lp = PORTS
    host = GameClient("host", hp, make_user_dir(f"{BOOT_SEPARATE}_host", mods=(MOD,)))
    client = GameClient("client", cp, make_user_dir(f"{BOOT_SEPARATE}_client", mods=(MOD,)))
    try:
        for f in (host.spawn, client.spawn, host.connect, client.connect):
            f()
        session.new_campaign(host, client, port=str(lp), campaign_mode="coop")
        geo.wait_both_ready(host, client)
    except BaseException:
        shutdown_clients(host, client)
        raise
    return SimpleNamespace(host=host, client=client, shutdown=lambda: shutdown_clients(host, client))


def boot(tag, up, rows, results, walls):
    t0, js, info, x = time.time(), None, None, None
    try:
        js = up()
        x = SimpleNamespace(host=js.host, client=js.client)
        walls[tag + " bring-up"] = round(time.time() - t0, 1)
        info = setup(x, tag)
        print(f"EVIDENCE boot {tag}: {json.dumps(info, sort_keys=True, default=str)}", flush=True)
    except Exception as e:
        print(f"CAPTURE {tag} (boot miss): {short(e, 1500)}", flush=True)
        for rid, _fn in rows:
            results[rid] = False
            print(f"EVIDENCE {rid}: {json.dumps({'boot': tag})}\nFAIL {rid}: boot", flush=True)
    try:
        for rid, fn in (rows if info is not None else ()):
            run_one(rid, fn, x, results)
    finally:
        try:
            js is not None and js.shutdown()
        except Exception as e:
            print(f"[voice_sets] {tag} shutdown: {short(e)}", flush=True)
        walls[tag] = round(time.time() - t0, 1)


ROWS_SHARED = (("shared_client_pick", row_client_pick), ("shared_partner_refused", row_partner_refused),
               ("shared_rejoin", row_rejoin))
ROWS_SEPARATE = (("separate_client_pick", row_client_pick), ("separate_partner_refused", row_partner_refused),
                 ("separate_base_equipment_pick", row_base_equipment_pick))


def main():
    t0, results, walls = time.time(), {}, {}
    boot(BOOT_SHARED, lambda: shared_fixture.bring_up(BOOT_SHARED, PORTS, mods=(MOD,)), ROWS_SHARED, results, walls)
    boot(BOOT_SEPARATE, boot_separate, ROWS_SEPARATE, results, walls)
    rows = ROWS_SHARED + ROWS_SEPARATE
    failed = [rid for rid, _ in rows if not results.get(rid)]
    print(f"\ntest_coop_voice_sets: {len(rows) - len(failed)}/{len(rows)} passed (fail={failed}) walls {walls} "
          f"in {time.time() - t0:.1f}s", flush=True)
    return 0 if not failed else 2


if __name__ == "__main__":
    sys.exit(main())
