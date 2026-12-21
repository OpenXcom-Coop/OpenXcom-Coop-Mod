"""test_craft_alienbase_target.py: an X-COM craft sent to the alien player's alien base keeps that destination across a
geoscape save and reload. In a PvP campaign where the host plays the aliens (game mode 3) the host runs the one world:
the alien base is the host's real base, the X-COM client's world is a replica of the host's, and the client's orders
go to the host. Without the destination kept, Craft::load makes it a waypoint at the base's spot and the craft
arrives with "has reached WAY POINT-1 / Now patrolling".

Lobby keys "49134" / "49135" (bring-up / resume). Boot pvp (dirs alienbase_target_pvp_*), the host on the Alien team:
pvp-mode, client_to_host_base_pvp (the client's Skyranger CSKY -> the host's alien base, target hab), ufo_control_pvp
(the control: the client's Interceptor 2 CINT -> the host's crashed UFO, target ufo), pvp-common.
The boot: both targets in the host's world (spawn_alien_base + host_alien_base_found; spawn_ufo crashed, detected) and
their copies in the client's world (the host's ids); soldiers seated on CSKY through the client's craft screen; CSKY sent
with the craft order the client's destination screen sends for an alien base (shared_cmd craft_launch, target "abase"),
CINT through the real destination screen (craft_order); the host's quick save (SaveGameState); both end; the host
respawns on its dir, client2 on an EMPTY dir; resume_rr (through host_menu_host) from that save; the after-resume
phase (idx 0), the arrival phase (idx 2); every popup recorded then closed with dismiss_popup (a landing is never
confirmed). AB(n) = "DESTINATION: ALIEN BASE-" + n, n = the alien base's Target id in the client's world (destKind is
"other" for a base and a waypoint alike).
client_to_host_base_pvp-arrive = ConfirmLandingState at the base. A staging miss prints ONE "CAPTURE pvp:" line and FAILs
the boot's remaining cells "boot".
ONE foreground run, no skip path; exit 0 only when every cell passes, else 2.
Run:  python tools/coop_test/test_craft_alienbase_target.py
"""

import glob
import json
import math
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness  # noqa: E402
from harness import GameClient, make_user_dir  # noqa: E402
import session  # noqa: E402
import geo  # noqa: E402
import pvp_fixture as PF  # noqa: E402
import yaml  # noqa: E402

# ----- setup values -----
KEY_BRINGUP, KEY_RESUME = "49134", "49135"                              # lobby keys: bring-up / resume
TAGS, SAVE = {"pvp": "alienbase_target_pvp"}, "_quick_.asav"            # user-dir prefix, the host's save
TARGETS = {"hab": ("base", (0.10, 0.35)), "ufo": ("ufo", (-0.35, 0.10))}   # kind, offset from the X-COM base (rad)
CRAFTS = {"CSKY": ("SKYRANGER", None, "hab"), "CINT": ("INTERCEPTOR", 2, "ufo")}   # type, id (None = the first), target
UFO = {"type": "STR_SMALL_SCOUT", "mission": "STR_ALIEN_RESEARCH", "region": "STR_NORTH_AMERICA", "race": "STR_SECTOID",
       "trajectory": "P0", "state": "crashed", "speed": 0, "hours": 240, "detected": True}
ABASE_MARKER = "STR_ALIEN_BASE"                                         # an alien base's marker name (its id counter)
MODE = (3, 3, True, False)                                              # gamemode host, client; playsAliens host, client
SEATS = 2                                                               # soldiers tried on the Skyranger
COPY_S, ORDER_S, SAVE_S, RELINK_S, ARRIVE_S = 30, 10, 90, 10, 90        # s, each at least twice its measured value
RELINK_POLL, ARRIVE_POLL, NEAR, FAR = 0.25, 0.4, 0.01, 0.05             # s, s, rad: arrival point, start distance
AB = "DESTINATION: ALIEN BASE-"                                         # AB(n) = AB + n, n = the alien base's Target id
HOME = ("STR_REFUELLING", "STR_REARMING", "STR_REPAIRS", "STR_READY")
CK = ("type", "id", "name", "status", "destKind", "destId", "displayStatus", "lon", "lat")
ROWS = {"pvp": {"pvp-mode": ["pvp-mode"],
                "client_to_host_base_pvp": ["client_to_host_base_pvp-before", "client_to_host_base_pvp-resumed",
                                            "client_to_host_base_pvp-arrive"],
                "ufo_control_pvp": ["ufo_control_pvp"], "pvp-common": ["pvp-common"]}}
# No cell reads the co-op ids a save kept for a mirrored alien base: the host's world holds the real base, and its id
# is the one the craft's destination names on both machines.
RESULTS, EV, BOOT = [], {}, {"tag": "pvp"}   # (cell, ok, detail); per boot: every value read; the boot in flight

class FixtureMiss(Exception): pass

def cell(name, ok, detail):
    RESULTS.append((name, bool(ok), detail))
    print(f"{'PASS' if ok else 'FAIL'} {name}: {detail}", flush=True)

def block(names, why):
    done = {x[0] for x in RESULTS}
    for n in names:
        if n not in done:
            cell(n, False, f"blocked: {why}")

def row_verdict(row, names):
    bad = [n for n, ok, _ in RESULTS if n in names and not ok]
    print(f"ROW {row}: {'PASS' if not bad else 'FAIL'}" + (f" ({len(bad)} failing: {bad})" if bad else ""), flush=True)

def load():
    """CPU % and the count of running Wardogs* game processes (a foreign load that slows two-instance runs), recorded
    beside every wall."""
    c = harness.cpu_load()
    return {"cpu": harness.cpu_text(c["cpu"]), "wardogs": str(len(c["wardogs"]))}

# ----- probes and one-line helpers -----
def sub(d, ks): return {k: d.get(k) for k in ks}
def gs(gc): return gc.ok({"cmd": "geo_state"})
def abases(gc): return [sub(a, ("id", "coopId", "coop", "discovered")) for a in gc.ok({"cmd": "alien_base_state"}).get("alienBases") or []]
def copy_of(abs_, real):   # the host's alien base in the client's world: discovered, the host's id and co-op id
    return next((a for a in abs_ if a["discovered"] and a["id"] == real["id"] and a["coopId"] == real["coopId"]), None)
def ufo(u): return sub(u, ("id", "coopId", "coop", "status", "detected"))
def stack(gc): return [s.split("::")[-1] for s in gc.cmd({"cmd": "get_state"}).get("states", [])]
def evs(gc): return sub(gc.cmd({"cmd": "event_state"}), ("desyncSeen", "coopClientBattleRefused", "coopClientBattleRefusedLast"))
def coopv(gc): return {"gamemode": gc.cmd({"cmd": "get_coop"}).get("gamemode"),
                       **sub(gc.cmd({"cmd": "coop_sides"}), ("playsAliens", "oneWorld"))}
def mtuple(h, c): return (h["gamemode"], c["gamemode"], h["playsAliens"], c["playsAliens"])
def dist(c, pt): return math.hypot(c["lon"] - pt[0], c["lat"] - pt[1]) if c else 9.0
def add(p, d): return (p[0] + d[0], p[1] + d[1])
def ds(c): return f"{(c or {}).get('displayStatus')!r} {(c or {}).get('status')}"
def crash_set(): return set(glob.glob(os.path.join(harness.CRASH_DIR, "crash_*")))
def cmp(c): return c and [c.get(k) for k in ("displayStatus", "status", "destKind")] + [round(c[k] or 0, 4) for k in ("lon", "lat")]

def own(g):    # the X-COM client's own real base in a geo_state
    return next((b for b in g.get("bases", []) if not b.get("coopIcon") and not b.get("coopBase")), None)

def pick(b, kind, cid=None):
    c = next((c for c in (b or {}).get("crafts", []) if kind in c.get("type", "") and not c.get("coop") and cid in (None, c.get("id"))),
             None)
    return (c["type"], c["id"]) if c else None

def craft(g, key, base=None):
    """The craft in the X-COM client's own base, or (base = a name) in that base of any machine's world."""
    b = next((x for x in g.get("bases", []) if x.get("name") == base), None) if base else own(g)
    c = next((c for c in (b or {}).get("crafts", []) if (c.get("type"), c.get("id")) == tuple(key)), None)
    return sub(c, CK) if c else None

def ok_ds(c, a):          # AB(the alien base's Target id) on a STR_OUT craft (the -before and -resumed cells)
    return bool(c and a and c.get("displayStatus") == AB + str(a["id"]) and c.get("status") == "STR_OUT")

def wait(pred, timeout, interval=0.1):
    t0 = time.time()
    while True:
        v = pred()
        if v or time.time() - t0 >= timeout:
            return v or None, round(time.time() - t0, 2)
        time.sleep(interval)

def capture(err, *machines):
    """ONE CAPTURE line (stack, get_coop, event_state, alien_base_state, every geo_state craft, the log tail per machine); boot FAIL."""
    cap = {}
    for gc in (g for g in machines if g is not None and g.proc is not None and g.proc.poll() is None):
        try:
            with open(os.path.join(gc.user_dir, "openxcom.log"), "rb") as fh:
                tail = fh.read().decode("utf-8", errors="replace").splitlines()[-40:]
            cap[gc.name] = {"stack": stack(gc), "get_coop": gc.cmd({"cmd": "get_coop"}), "event_state": evs(gc), "alienBases": abases(gc),
                            "crafts": [dict(sub(c, CK), base=b.get("name")) for b in gs(gc).get("bases", []) for c in b.get("crafts", [])],
                            "log_tail": tail}
        except Exception as e:  # noqa: BLE001
            cap[gc.name] = f"probe failed: {e!r}"[:300]
    print(f"CAPTURE {BOOT['tag']}: {json.dumps({'missed': err, 'machines': cap}, sort_keys=True, default=str)}", flush=True)
    raise FixtureMiss(err)

def save_nodes(path):
    """The craft nodes (without their cargo) and alienBases of the host's save, for the evidence."""
    loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
    with open(path, encoding="utf-8", errors="replace") as fh:
        docs = [d for d in yaml.load_all(fh, Loader=loader) if isinstance(d, dict)]
    d = next((x for x in docs if "bases" in x), {})
    return {"file": os.path.basename(path), "bytes": os.path.getsize(path),
            "crafts": [dict({k: v for k, v in c.items() if k in ("type", "id", "status", "dest", "lon", "lat")}, base=b.get("name"))
                       for b in d.get("bases") or [] for c in b.get("crafts") or []],
            "alienBases": [{k: a.get(k) for k in ("id", "lon", "lat", "discovered")} for a in d.get("alienBases") or []]}

def target(host, client, kind, pt, ev, tag):
    """A REAL alien base discovered in the host's world, or the host's crashed UFO; its copy in the client's world (the
    host's ids) <= COPY_S."""
    if kind == "base":
        sp = host.ok({"cmd": "spawn_alien_base", "lon": pt[0], "lat": pt[1], "race": "STR_SECTOID"})
        host.ok({"cmd": "host_alien_base_found", "alien_base_id": sp["alien_base_id"]})
        real = next((a for a in abases(host) if not a["coop"] and a["id"] == sp["alien_base_id"]), None)
        pool = lambda: abases(client)  # noqa: E731
    else:
        sp = host.ok(dict(UFO, cmd="spawn_ufo", lon=pt[0], lat=pt[1]))
        real = next((ufo(u) for u in gs(host).get("ufos", []) if not u.get("coop") and u.get("id") == sp.get("ufo_id")), None)
        pool = lambda: [ufo(u) for u in gs(client).get("ufos", []) if not u.get("coop")]  # noqa: E731
    copy, s = wait(lambda: real and copy_of(pool(), real) if kind == "base" else
                   real and next((u for u in pool() if u["id"] == real["id"]), None), COPY_S)
    ev[tag] = {"point": pt, "spawn": sp, "real": real, "copy0": copy, "copyS": s}
    if not real or not copy:
        capture(f"target {tag}: real {real}, the client's copy {copy} within {COPY_S} s", host, client)
    return dict(real, point=pt)

def seat(client, host, key, base):
    """The two lowest-id soldiers of the client's base on the Skyranger (the next by id while none is aboard), then
    at least one aboard in the host's world."""
    sb = next(x for x in client.ok({"cmd": "get_soldiers"})["bases"] if x.get("name") == base)
    res = []
    for sid in sorted(s["id"] for s in sb["soldiers"]):
        if len(res) >= SEATS and any(r["seated"] for r in res):
            break
        r = client.cmd({"cmd": "craft_assign", "craft_id": key[1], "craft_type": key[0], "base": base, "soldier_id": sid,
                        "on": True})
        res.append({"soldier": sid, "seated": bool(r.get("seated")), "error": r.get("error")})

    def aboard():
        hb = next((x for x in host.ok({"cmd": "get_soldiers"})["bases"] if x.get("name") == base), None)
        return [s["id"] for s in (hb or {}).get("soldiers", []) if s.get("craft") == key[0] and s.get("craftId") == key[1]]
    on, s = wait(aboard, ORDER_S, 0.2)
    if not on:
        capture(f"seat: no soldier aboard {key} in the host's world within {ORDER_S} s: {res}", client, host)
    return {"tries": res, "hostAboard": on, "s": s}

def launch(client, key, real, base_index):
    """The craft order the client's destination screen sends for an alien base (SharedEcon::submitCraftTarget)."""
    return client.cmd({"cmd": "shared_cmd", "jcmd": "craft_launch", "baseId": base_index,
                       "payload": {"craftId": key[1], "craftType": key[0], "targetType": "abase", "targetId": real["id"],
                                   "targetMarker": ABASE_MARKER, "lon": real["point"][0], "lat": real["point"][1]}})

def save(host, client, ev):
    """The host's quick save through SaveGameState, 2 s, drain; its craft nodes read for the evidence."""
    qpath = os.path.join(host.user_dir, "xcom1", SAVE)
    t0 = time.time()
    q = host.cmd({"cmd": "save_game_ui", "type": "quick"})
    okq, sq = wait(lambda: os.path.exists(qpath) and os.path.getmtime(qpath) >= t0 - 1, SAVE_S, 0.2)
    time.sleep(2.0)
    geo.drain_popups(host)
    if not okq:
        capture(f"save: quick {q} on disk {okq}", host, client)
    ev["save"] = {"quickS": sq, "file": save_nodes(qpath)}

def resume_rr(host, client, save_file, port):
    """A copy of test_campaign_resume_roles.resume_campaign: START HOST through the real host window."""
    host.ok({"cmd": "load_save_menu", "file": save_file})
    host.wait_for("host window (resume)", lambda: session.has_state(host, "HostMenu"))
    host.ok({"cmd": "host_menu_host", "visibility": 0, "server": "TestSrv", "port": port, "player": "HostPlayer"})
    host.wait_for("resume lobby", lambda: session.has_state(host, "LobbyMenu"))
    ls = host.ok({"cmd": "lobby_state"})
    assert ls["lobbyMode"] == 2, f"expected resume lobby, got {ls}"
    client.ok({"cmd": "join_tcp", "ip": "127.0.0.1", "port": port, "player": "ClientPlayer"})
    client.wait_for("client resume lobby", lambda: session.has_state(client, "LobbyMenu"))
    session.resume_campaign_via_button(host, "ClientPlayer")
    host.wait_for("client world ack", lambda: host.cmd({"cmd": "get_coop"}).get("resumeAck") or None, timeout=120)
    session.press_back_when_shown(host, "host RESUME", codes=(60, 62))
    client.wait_for("resume session up", lambda: "GeoscapeState" in session.states(client)[-1] if session.states(client) else None,
                    timeout=120)

def relaunch(x, ev):
    """Both end; the host respawns on its dir, client2 on an EMPTY dir; resume_rr."""
    t0 = time.time()
    x["client"].shutdown(); x["host"].shutdown()
    host = x["host"] = GameClient("host", None, x["host"].user_dir)
    c2 = x["client2"] = GameClient("client2", None, make_user_dir(x["tag"] + "_client2"))
    host.spawn(); host.connect(timeout=240); c2.spawn(); c2.connect(timeout=240)
    try:
        resume_rr(host, c2, SAVE, KEY_RESUME)
    except Exception as e:  # noqa: BLE001
        capture(f"resume: {type(e).__name__}: {str(e)[:300]}", host, c2)
    ev["resumeS"] = round(time.time() - t0, 2)
    return host, c2

def popups(gc, t0, snap):
    """Every popup on gc: recorded (stack, list_widgets texts, the crafts; event_state on a CraftErrorState), then dismiss_popup."""
    out = []
    for _ in range(8):
        st = stack(gc)
        if not st or st[-1] == "GeoscapeState":
            break
        rec = {"t": round(time.time() - t0, 2), "machine": gc.name, "top": st[-1], "stack": st, "crafts": snap(),
               "texts": [w.get("text") for w in gc.cmd({"cmd": "list_widgets"}).get("widgets", []) if w.get("text")]}
        if rec["top"] == "CraftErrorState":
            rec["ev"] = evs(gc)
        r = gc.cmd({"cmd": "dismiss_popup"})
        rec["dismiss"] = r.get("handled") or r.get("error")
        out.append(rec)
        if r.get("wait") or not r.get("ok") or rec["top"] == "ConfirmLandingState":   # a landing prompt re-pops each tick: next poll
            break
    return out

def after_resume(host, c2, snap, checks, ev):
    """geo_set_speed idx 0 on both every poll, RELINK_POLL polls, <= RELINK_S; the first poll time at which each check
    holds."""
    t1, polls, first, pops = time.time(), [], {}, []
    while True:
        for gc in (host, c2):
            gc.cmd({"cmd": "geo_set_speed", "idx": 0})
        v = dict(snap(), t=round(time.time() - t1, 2))
        polls.append(v)
        first.update({n: v["t"] for n, fn in checks.items() if n not in first and fn(v)})
        for gc in (host, c2):
            pops += popups(gc, t1, snap)
        if len(first) == len(checks) or time.time() - t1 >= RELINK_S:
            break
        time.sleep(RELINK_POLL)
    ev["afterResume"] = {"polls": polls, "first": first, "popups": pops, "s": round(time.time() - t1, 2)}
    return polls, first

def arrival(host, c2, snap, owners, ev, home):
    """idx 2, ARRIVE_POLL polls, <= ARRIVE_S, until each craft in owners {name: machine} arrived: its first popup naming
    it on its machine, or CINT's turn home ("base", or at
    `home` in a base status right after "ufo")."""
    t2, events, arr, prev = time.time(), [], {}, snap()
    while time.time() - t2 < ARRIVE_S and not set(owners) <= set(arr):
        for gc in (host, c2):
            for rec in popups(gc, t2, snap):
                events.append(rec)
                blob = " ".join(rec["texts"]).upper()
                for n, m in owners.items():
                    if n not in arr and m == gc.name and str((rec["crafts"].get(n) or {}).get("name") or "?").upper() in blob:
                        arr[n] = rec
        cur = snap()
        for n in owners:
            a, b = prev.get(n) or {}, cur.get(n) or {}
            if [a.get(k) for k in ("destKind", "displayStatus", "status")] != [b.get(k) for k in ("destKind", "displayStatus", "status")]:
                events.append({"t": round(time.time() - t2, 2), "craft": n, "from": a, "to": b})
                if n == "CINT" and n not in arr and (b.get("destKind") == "base" or (
                        a.get("destKind") == "ufo" and b.get("destKind") == "none" and b.get("status") in HOME and dist(b, home) <= NEAR)):
                    arr[n] = {"t": events[-1]["t"], "kind": b.get("destKind"), "craft": b, "from": a}
        prev = cur
        for gc in (host, c2):
            gc.cmd({"cmd": "geo_set_speed", "idx": 2})
        time.sleep(ARRIVE_POLL)
    ev["arrival"] = {"events": events, "arrived": {n: a.get("t") for n, a in arr.items()}, "s": round(time.time() - t2, 2), "final": snap()}
    return events, arr

def patrols(events, machine, name):
    return [e["t"] for e in events if e.get("machine") == machine and e.get("top") == "CraftPatrolState"
            and str(name).upper() in " ".join(e.get("texts") or []).upper()]

def boot(b, x, ev):
    """Boot b: bring-up, staging, the save, the resume, the after-resume and arrival phases, and every cell."""
    h, c = x["host"], x["client"]
    for gc in (h, c):
        gc.spawn(); gc.connect(timeout=240)
    try:
        ev["lobbyGamemode"] = PF.start_pvp_campaign(h, c, KEY_BRINGUP, alien_player="host")
    except Exception as e:  # noqa: BLE001
        capture(f"bring-up: {type(e).__name__}: {str(e)[:300]}", h, c)
    geo.slow_clock(h, c)
    mode0 = ev["mode"] = {"host": coopv(h), "client": coopv(c)}
    gc0 = gs(c)
    xb = own(gc0)
    xi = next((i for i, bb in enumerate(gc0.get("bases", [])) if bb is xb), -1)
    keys = {n: pick(xb, CRAFTS[n][0], CRAFTS[n][1]) for n in CRAFTS}
    ev["base"] = dict(xb and {q: xb.get(q) for q in ("name", "lon", "lat")} or {}, index=xi, crafts=keys)
    if mtuple(mode0["host"], mode0["client"]) != MODE or not all(keys.values()) or xi < 0:
        capture(f"preconditions: modes {mode0} (want {MODE}), base / crafts {ev['base']}", h, c)
    pos = (xb["lon"], xb["lat"])
    tg = {t: target(h, c, TARGETS[t][0], add(pos, TARGETS[t][1]), ev, t) for t in TARGETS}
    ev["drain"] = [str(geo.drain_popups(gc))[:200] for gc in (h, c)]
    ev["seats"] = seat(c, h, keys["CSKY"], xb["name"])
    geo.slow_clock(h, c)
    ev["order"] = {"CSKY": launch(c, keys["CSKY"], tg["hab"], xi),
                   "CINT": c.cmd({"cmd": "craft_order", "order": "target", "craft_id": keys["CINT"][1],
                                  "craft_type": keys["CINT"][0], "ufo_id": tg["ufo"]["id"]})}
    live = {"host": h, "client": c}

    def snap():
        g = gs(live["client"])
        out = {n: craft(g, keys[n]) for n in CRAFTS}
        out["hab"] = copy_of(abases(live["client"]), tg["hab"])           # the alien base in the client's world
        out["hostCopy"] = {n: craft(gs(live["host"]), keys[n], xb["name"]) for n in CRAFTS}
        return out
    sent, ev["orderS"] = wait(lambda: (lambda v: v if ok_ds(v["CSKY"], v["hab"]) and (v["CINT"] or {}).get("destKind") == "ufo"
                                       else None)(snap()), ORDER_S, 0.2)
    reads = [("host@before", evs(h)), ("client@before", evs(c))]
    geo.slow_clock(h, c)
    b0 = ev["before"] = snap()
    cell("client_to_host_base_pvp-before", ok_ds(b0["CSKY"], b0["hab"]),
         f"client CSKY {ds(b0['CSKY'])} {ev['orderS']} s after the order, want {AB}{b0['hab'] and b0['hab']['id']} (the "
         f"host's alien base {tg['hab']['id']} in the client's world) STR_OUT")
    save(h, c, ev)
    host, c2 = relaunch(x, ev)
    live.update(host=host, client=c2)
    m1 = ev["modeAfter"] = {"host": coopv(host), "client2": coopv(c2)}
    got = [mtuple(mode0["host"], mode0["client"]), mtuple(m1["host"], m1["client2"])]
    cell("pvp-mode", got == [MODE] * 2, f"(gamemode host, client, playsAliens host, client) before {got[0]}, after the "
         f"resume (client2) {got[1]}, want {MODE} both")
    checks = {"client_to_host_base_pvp-resumed": lambda v: ok_ds(v["CSKY"], v["hab"]),
              "ufo_control_pvp": lambda v: (v["CINT"] or {}).get("destKind") == "ufo"}
    polls, first = after_resume(host, c2, snap, checks, ev)
    for n in CRAFTS:
        tp = tg[CRAFTS[n][2]]["point"]
        if (polls[0][n] or {}).get("status") != "STR_OUT" or dist(polls[0][n], tp) < FAR:
            capture(f"start: {n} at the first probe after the resume: {polls[0][n]} "
                    f"(want STR_OUT >= {FAR} rad from {tp})", host, c2)
    reads += [("host@resumed", evs(host)), ("client2@resumed", evs(c2))]
    cn = "client_to_host_base_pvp-resumed"
    v = next((p for p in polls if p["t"] == first.get(cn)), polls[-1])
    cell(cn, cn in first, f"CSKY {ds(v['CSKY'])} at {v['t']} s, want {AB}{v['hab'] and v['hab']['id']} (the alien base in "
         f"client2's world) STR_OUT within {RELINK_S} s")
    ci = polls[-1]["CINT"] or {}
    cell("ufo_control_pvp", "ufo_control_pvp" in first, f"client2 CINT destKind 'ufo' at {first['ufo_control_pvp']} s"
         if "ufo_control_pvp" in first else f"client2 CINT destKind {ci.get('destKind')!r} {ci.get('displayStatus')!r}, "
         f"want 'ufo' within {RELINK_S} s")
    base = evs(c2)
    events, arr = arrival(host, c2, snap, {"CSKY": "client2"}, ev, pos)
    after = evs(c2)
    ev["refused"] = {"before": base, "after": after}
    a, tp = arr.get("CSKY") or {}, tg["hab"]["point"]
    cc, pt = (a.get("crafts") or {}).get("CSKY"), patrols(events, "client2", (b0["CSKY"] or {}).get("name"))
    head = f"client2 CSKY arrival top {a.get('top')!r} at {a.get('t')} s texts {a.get('texts')}; CraftPatrolState naming CSKY at {pt}"
    # vanilla's landing prompt (the X-COM client)
    ok = a.get("top") == "ConfirmLandingState" and dist(cc, tp) <= NEAR and not pt and \
        after.get("coopClientBattleRefused") == base.get("coopClientBattleRefused")
    cell("client_to_host_base_pvp-arrive", ok, f"{head}; CSKY {dist(cc, tp):.4f} rad from the base; client2 refused "
         f"{base.get('coopClientBattleRefused')} -> {after.get('coopClientBattleRefused')} (want ConfirmLandingState within "
         f"{NEAR} rad, no patrol)")
    reads += [("host@arrival", evs(host)), ("client2@arrival", after)]
    new = sorted(crash_set() - x["crash0"])
    bad = [f"{k} desyncSeen {v.get('desyncSeen')!r}" for k, v in reads if v.get("desyncSeen") is not False]
    bad += [f"{len(new)} new crash file(s) (first {os.path.basename(new[0])})"] if new else []
    ev["common"] = {"reads": reads, "newCrash": new}
    cell(f"{b}-common", not bad, "; ".join(bad) or f"desyncSeen false at {len(reads)} reads ({', '.join(k for k, _ in reads)}); "
         f"0 new crash files")

def row_ev(b, row, ev):
    """A row's EVIDENCE: ids, the craft at each read (cmp), the host's copy, the save's nodes, arrival popups / transitions, walls."""
    rl, ar = ev.get("afterResume") or {}, ev.get("arrival") or {}
    crafts = {"client_to_host_base_pvp": "CSKY", "ufo_control_pvp": "CINT"}
    polls, before = rl.get("polls") or [], ev.get("before") or {}
    if row in crafts:
        n = crafts[row]
        t = CRAFTS[n][2]
        sel = [p for i, p in enumerate(polls) if i in (0, len(polls) - 1) or p["t"] in (rl.get("first") or {}).values()]
        return {"target": ev.get(t), "order": (ev.get("order") or {}).get(n), "orderS": ev.get("orderS"), "before": cmp(before.get(n)),
                "hab0": before.get("hab"), "hostCopyBefore": (before.get("hostCopy") or {}).get(n), "save": ev.get("save"),
                "refused": ev.get("refused"),
                "afterResume": {"first": rl.get("first"), "polls": len(polls), "s": rl.get("s"),
                                "at": [{"t": p["t"], n: cmp(p.get(n)), "hab": p.get("hab"), "hostCopy": (p.get("hostCopy") or {}).get(n)}
                                       for p in sel]},
                "arrival": [sub(e, ("t", "machine", "top", "texts", "dismiss", "ev")) | {n: cmp((e.get("crafts") or {}).get(n))}
                            for e in ar.get("events", []) if e.get("machine") == "client2"]
                + [{"t": e["t"], "from": cmp(e["from"]), "to": cmp(e["to"])} for e in ar.get("events", []) if e.get("craft") == n],
                "arrivedS": (ar.get("arrived") or {}).get(n), "final": cmp((ar.get("final") or {}).get(n))}
    if row == "pvp-mode":
        return sub(ev, ("lobbyGamemode", "mode", "modeAfter"))
    return dict(sub(ev, ("common", "mode", "base", "seats", "drain", "resumeS", "wall", "load0", "load1", "error")), arrivalS=ar.get("s"),
                afterResumePopups=[sub(e, ("t", "machine", "top", "texts", "dismiss")) for e in rl.get("popups", [])])

def run_boot(b, tag=None):
    """One boot: host and client, the rows, then every machine shut down; EVIDENCE and ROW lines per row."""
    BOOT["tag"], tag = b, tag or TAGS[b]
    x = {"boot": b, "tag": tag, "host": GameClient("host", None, make_user_dir(tag + "_host")),
         "client": GameClient("client", None, make_user_dir(tag + "_client")), "client2": None, "crash0": crash_set()}
    ev = EV[b] = {"load0": load()}
    t0, cells = time.time(), [c for r in ROWS[b].values() for c in r]
    try:
        boot(b, x, ev)
    except FixtureMiss as e:
        block(cells, f"boot ({str(e)[:200]})")
    except Exception as e:  # noqa: BLE001
        ev["error"] = f"{type(e).__name__}: {str(e)[:300]}"
        print(f"[ERROR] boot {b}: {ev['error']}", flush=True)
        block(cells, f"error {ev['error']}")
    finally:
        ev["wall"] = round(time.time() - t0, 1)
        for gc in (x["client2"], x["client"], x["host"]):
            try:
                if gc is not None and gc.proc is not None:
                    gc.shutdown()
            except Exception as e:  # noqa: BLE001
                print(f"[ERROR] shutdown {gc.name}: {e}", flush=True)
        ev["load1"] = load()
        for row, names in ROWS[b].items():
            print(f"EVIDENCE {row}: {json.dumps(row_ev(b, row, ev), sort_keys=True, default=str)}", flush=True)
            row_verdict(row, names)
    return ev

def main():
    t0 = time.time()
    run_boot("pvp")
    allc = [c for b in ROWS for r in ROWS[b].values() for c in r]
    fails = [n for n, ok, _ in RESULTS if not ok]
    print(f"\n==== craft -> the host's alien base across a save and reload: {len(RESULTS) - len(fails)}/{len(allc)} "
          f"cells PASS, wall {time.time() - t0:.1f} s, cpu {EV.get('pvp', {}).get('load0')} -> "
          f"{EV.get('pvp', {}).get('load1')} ====", flush=True)
    for n in fails:
        print(f"  FAIL {n}", flush=True)
    sys.exit(0 if not fails and len(RESULTS) == len(allc) else 2)

if __name__ == "__main__":
    main()
