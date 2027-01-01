"""test_coop_voice_battle.py: a voice set a player picks for a soldier in a co-op battle goes through the host and
reaches both machines' copy of the battle unit and of its geoscape soldier.
Fixture mod Coop_Voice_Test (both machines): unit response sounds on, STR_SOLDIER gets three voice sets
STR_VOICETEST_A / _B / _C, and so does the unit type MALE_CIVILIAN (a unit made in mid-battle picks one). ONE SHARED boot: the eight-soldier roster (the client owns soldiers 1, 3, 5, 7, the host
2, 4, 6, 8) boards the Skyranger, flies to a terror site and lands; both briefings close and both pre-battle equip
screens open. Test commands: voice_probe (read-only: every soldier's voice and every battle unit's voice, the voice
screen's rows with their click points), battle_state (unit seat, soldier id, time units), resync_state (the battle
repair counters), inventory_click (paper doll, next, ok), battle_open_inventory, battle_intent (an `inv_move` order
with op `voice` sent straight from the client). Real input: a click on the paper doll of a battle inventory screen
opens the voice screen for the shown unit; a left click on a row (inject_input at the row's wx / wy) picks it.
Rows, in this order:
  battle_start_voices: every battle unit's voice is equal on both machines and every soldier unit has one.
  equip_client_pick: on the pre-battle equip screen the client picks a voice for its own shown unit.
  battle_client_pick: in the battle the client opens the inventory of another own unit and picks a voice.
  battle_host_pick: in the battle the host opens the inventory of its own unit and picks a voice.
  partner_refused: the client's order for one of the host's units is refused; nothing changes. When the client's
      inventory screen opens for that unit, a pick there changes nothing either.
  unknown_voice_refused: the client's order for its own unit with a voice set no mod defines is refused; nothing
      changes.
  created_unit_voices: CREATED live civilians (else aliens) are staged on both machines to turn into MALE_CIVILIAN
      units (battle_set_unit_state spawnUnit / spawnUnitFaction / respawn) and every live alien's reactions are set
      to 0 on both machines (no reaction fire at the thrower); one host soldier throws a rifle onto its
      own tile, and the throw's end runs the battle's conversion pass on the host (ProjectileFlyBState ->
      convertInfected), which makes CREATED new units. Each new unit has a voice, the same on both machines. Then the
      same soldier throws three more rifles (three more host actions). Two machines picking on their own would agree
      on all CREATED units with chance (1/3)^CREATED = 0.4 %.
  after_battle_voices: the host aborts the battle (the unanimous abort vote); back on the geoscape every soldier that
      fought has, on both machines, the voice its battle unit had just before the abort, and the client needed no
      world restream (shared_resync_stats requests).
The created_unit_voices row also checks that the battle repair counters on both machines have not moved since the
battle started.
A pick row passes when host == client == pick on the unit and on its geoscape soldier, the battle repair counters
(resync_state.resync: desyncs, offered, loaded) did not move and the unit's time units are unchanged on both machines.
The picked set is the first of the three that differs from both machines' values for that unit.
"guard:" cells are guards (CAPTURE on a miss). EVIDENCE then PASS / FAIL per row; ONE run; exit 0 only if all pass, else 2.
"""

import json
import os
import sys
import time
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import session  # noqa: E402
import shared_fixture  # noqa: E402

SILENT_SKIP = {2: "needs three soldiers of the client on the craft", "4 players": "needs three soldiers of the client on the craft"}

MOD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mods", "Coop_Voice_Test")
PORTS = (49698, 49699, 49018)                     # host test port, client test port, lobby
BOOT = "voice_battle"
VOICES = ("STR_VOICETEST_A", "STR_VOICETEST_B", "STR_VOICETEST_C")
NO_SUCH_VOICE = "STR_VOICETEST_NONE"
SQUAD = 8
CIVILIAN, CREATED, FACTION_NEUTRAL, MORE_ACTIONS = "MALE_CIVILIAN", 5, 2, 3
POLL_S, UI_S, CLEAN_S, SETTLE_S, ENTRY_S = 4.0, 5.0, 2.0, 0.25, 240
REPAIR_KEYS = ("desyncs", "offered", "loaded")
VOICE, INV, BATTLE = "SoldierVoiceState", "InventoryState", "BattlescapeState"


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


def stack(gc): return session.states_stripped(gc)  # noqa: E704
def top(gc): return (stack(gc) or [""])[-1]  # noqa: E704
def vp(gc): return gc.cmd({"cmd": "voice_probe"})  # noqa: E704


def unit_voice(gc, uid):
    """THIS machine's voice of battle unit `uid` (None = not listed)."""
    return next((u.get("voice") for u in vp(gc).get("units") or [] if u.get("id") == uid), None)


def soldier_voice(gc, sid):
    """THIS machine's voice of geoscape soldier `sid` (None = not listed)."""
    return next((s.get("voice") for s in vp(gc).get("soldiers") or [] if s.get("id") == sid), None)


def unit_tu(gc, uid):
    return next((u.get("tu") for u in gc.cmd({"cmd": "battle_state"}).get("units") or [] if u.get("id") == uid), None)


def repairs(gc):
    rs = (gc.cmd({"cmd": "resync_state"}).get("resync") or {})
    return {k: rs.get(k) for k in REPAIR_KEYS}


class Row:
    def __init__(self, rid):
        self.rid, self.t0, self.ev, self.fails, self.passed, self.uid = rid, time.time(), {}, [], [], None

    def cell(self, name, ok, detail=""):
        (self.passed.append(name) if ok else self.fails.append(f"{name}: {detail}"))
        return ok


def guard(r, x, name, ok, detail):
    """A miss: CAPTURE both machines' stack, the row unit's voices and the battle repair counters."""
    if r.cell("guard:" + name, ok, detail):
        return
    cap = {}
    for gc in (x.host, x.client):
        try:
            cap[gc.name] = {"stack": stack(gc), "repairs": repairs(gc), "unit voice": unit_voice(gc, r.uid),
                            "voice_probe battle": vp(gc).get("battle")}
        except Exception as e:
            cap[gc.name] = f"probe failed: {short(e)}"
    print(f"CAPTURE {r.rid} (guard {name}): {json.dumps(cap, sort_keys=True, default=str)}", flush=True)
    raise GuardMiss(f"guard {name}")


def choose(values):
    """The first of the three sets that differs from both machines' values."""
    return next(v for v in VOICES if v not in values)


def quiet(x):
    """No order in flight and the client caught up with the host."""
    session.wait_seq_barrier(x.host, x.client, timeout=30)


def before(r, x, uid):
    """Both machines' unit and soldier voice, time units and repair counters before a pick."""
    r.uid = uid
    sid = x.soldier[uid]
    b = {"unit host / client": [unit_voice(x.host, uid), unit_voice(x.client, uid)],
         "soldier host / client": [soldier_voice(x.host, sid), soldier_voice(x.client, sid)],
         "tu host / client": [unit_tu(x.host, uid), unit_tu(x.client, uid)],
         "repairs host / client": [repairs(x.host), repairs(x.client)]}
    r.ev["unit, soldier"] = [uid, sid]
    r.ev["before"] = b
    return b


def click_row(r, x, gc, want, tag):
    """The voice screen is on top: a real left click on the row named `want`; guard: the inventory is on top again."""
    r.ev[f"{tag} ready s"] = session.wait_widget_ready(gc, "CANCEL")      # the POPUP window hides the list while it opens
    time.sleep(SETTLE_S)
    ok, p = wait_until(lambda: (lambda q: q if q.get("voiceScreen", {}).get("open") else None)(vp(gc)), UI_S)
    guard(r, x, f"{tag} voice screen", ok, f"stack {stack(gc)}")
    rows = p["voiceScreen"]["rows"]
    row = next((w for w in rows if w.get("name") == want), {})
    guard(r, x, f"{tag} row {want}", "wx" in row, f"rows {rows}")
    r.ev[f"{tag} click"] = gc.cmd({"cmd": "inject_input", "kind": "click", "x": row["wx"], "y": row["wy"]})
    guard(r, x, f"{tag} back", wait_until(lambda: top(gc) == INV, UI_S)[0], f"stack {stack(gc)}")


def open_voice(r, x, gc, tag):
    """The inventory screen is on top: a click on the paper doll opens the voice screen for the shown unit."""
    time.sleep(SETTLE_S)
    r.ev[f"{tag} paperdoll"] = gc.cmd({"cmd": "inventory_click", "widget": "paperdoll"})
    opened = wait_until(lambda: top(gc) == VOICE, UI_S)[0]
    return opened


def reach(r, x, uid, want, b, tag=""):
    """Both machines' unit voice until both read `want` (POLL_S); then the unit and soldier voices, time units and the
    repair counters after CLEAN_S."""
    sid = x.soldier[uid]
    t0 = time.time()
    both = wait_until(lambda: unit_voice(x.host, uid) == want and unit_voice(x.client, uid) == want, POLL_S)[0]
    r.ev[tag + "reach s"] = round(time.time() - t0, 2) if both else None
    time.sleep(CLEAN_S)
    quiet(x)
    u = [unit_voice(x.host, uid), unit_voice(x.client, uid)]
    s = [soldier_voice(x.host, sid), soldier_voice(x.client, sid)]
    tu = [unit_tu(x.host, uid), unit_tu(x.client, uid)]
    rp = [repairs(x.host), repairs(x.client)]
    r.ev[tag + "after"] = {"unit host / client": u, "soldier host / client": s, "tu host / client": tu,
                           "repairs host / client": rp}
    r.cell(tag + "unitHost", u[0] == want, f"host unit reads {u[0]!r} (want {want!r})")
    r.cell(tag + "unitClient", u[1] == want, f"client unit reads {u[1]!r} (want {want!r})")
    r.cell(tag + "soldierHost", s[0] == want, f"host soldier reads {s[0]!r} (want {want!r})")
    r.cell(tag + "soldierClient", s[1] == want, f"client soldier reads {s[1]!r} (want {want!r})")
    r.cell(tag + "noRepair", rp == b["repairs host / client"], f"repairs {b['repairs host / client']} -> {rp}")
    r.cell(tag + "tuUnchanged", tu == b["tu host / client"], f"time units {b['tu host / client']} -> {tu}")


def unchanged(r, x, uid, b, tag=""):
    """After CLEAN_S: nothing moved on either machine."""
    sid = x.soldier[uid]
    time.sleep(CLEAN_S)
    quiet(x)
    u = [unit_voice(x.host, uid), unit_voice(x.client, uid)]
    s = [soldier_voice(x.host, sid), soldier_voice(x.client, sid)]
    rp = [repairs(x.host), repairs(x.client)]
    r.ev[tag + "after"] = {"unit host / client": u, "soldier host / client": s, "repairs host / client": rp}
    r.cell(tag + "unitUnchanged", u == b["unit host / client"], f"unit host / client {b['unit host / client']} -> {u}")
    r.cell(tag + "soldierUnchanged", s == b["soldier host / client"],
           f"soldier host / client {b['soldier host / client']} -> {s}")
    r.cell(tag + "noRepair", rp == b["repairs host / client"], f"repairs {b['repairs host / client']} -> {rp}")


def row_battle_start(r, x):
    """Every battle unit's voice is equal on both machines; every soldier unit has one."""
    hu = {u["id"]: u.get("voice") for u in vp(x.host).get("units") or []}
    cu = {u["id"]: u.get("voice") for u in vp(x.client).get("units") or []}
    r.ev["soldier units host"] = {str(i): hu.get(i) for i in x.soldier}
    r.ev["soldier units client"] = {str(i): cu.get(i) for i in x.soldier}
    diff = {i: [hu.get(i), cu.get(i)] for i in set(hu) | set(cu) if hu.get(i) != cu.get(i)}
    r.cell("equal", not diff, f"units differing host / client {diff}")
    empty = [i for i in x.soldier if not hu.get(i)]
    r.cell("soldiersVoiced", not empty and len(x.soldier) == SQUAD, f"soldier units with no voice {empty}, "
           f"{len(x.soldier)} soldier units (want {SQUAD})")


def row_equip_client_pick(r, x):
    """The client's pre-battle equip screen shows an own unit (next until it does); the paper doll opens the voice
    screen; the pick reaches both machines."""
    c = x.client
    guard(r, x, "equip screen", top(c) == INV and (vp(c).get("battle") or {}).get("baseInventory") is False,
          f"stack {stack(c)} battle {vp(c).get('battle')}")
    shown = []
    for _ in range(SQUAD + 1):
        sel = (vp(c).get("battle") or {}).get("selectedUnit")
        shown.append(sel)
        if sel in x.own:
            break
        c.cmd({"cmd": "inventory_click", "widget": "next"})
        time.sleep(SETTLE_S)
    r.ev["shown units"] = shown
    uid = shown[-1]
    guard(r, x, "own unit shown", uid in x.own, f"shown {shown}, own {x.own}")
    b = before(r, x, uid)
    want = r.ev["pick"] = choose(b["unit host / client"] + b["soldier host / client"])
    guard(r, x, "voice screen opened", open_voice(r, x, c, "client equip"), f"stack {stack(c)}")
    click_row(r, x, c, want, "client equip")
    r.ev["client right after the click"] = unit_voice(c, uid)
    reach(r, x, uid, want, b)
    x.picked[uid] = want


def to_battle(x):
    """Both machines ready on the pre-battle screens and on the battlescape."""
    for gc in (x.host, x.client):
        gc.cmd({"cmd": "inject_input", "kind": "modstate", "mod": "none"})
    if not session.drive_both_to_tactical(x.host, x.client):
        raise TimeoutError(f"drive_both_to_tactical: host {stack(x.host)} client {stack(x.client)}")
    quiet(x)


def battle_pick(r, x, gc, owned, tag):
    """`gc` opens the battle inventory of an own unit not picked before; the paper doll opens the voice screen; the
    pick reaches both machines; the inventory is closed."""
    if top(x.host) != BATTLE or top(x.client) != BATTLE:
        to_battle(x)
    uid = next((u for u in owned if u not in x.picked), None)
    guard(r, x, "own unit", uid is not None, f"own {owned}, picked {x.picked}")
    b = before(r, x, uid)
    want = r.ev["pick"] = choose(b["unit host / client"] + b["soldier host / client"])
    o = r.ev["open inventory"] = gc.cmd({"cmd": "battle_open_inventory", "unit": uid})
    guard(r, x, "inventory", o.get("ok") is True and wait_until(lambda: top(gc) == INV, UI_S)[0], f"{o}; {stack(gc)}")
    guard(r, x, "voice screen opened", open_voice(r, x, gc, tag), f"stack {stack(gc)}")
    click_row(r, x, gc, want, tag)
    r.ev[f"{tag} right after the click"] = unit_voice(gc, uid)
    time.sleep(SETTLE_S)
    r.ev["inventory ok"] = gc.cmd({"cmd": "inventory_click", "widget": "ok"})
    guard(r, x, "closed", wait_until(lambda: top(gc) == BATTLE, UI_S)[0], f"stack {stack(gc)}")
    reach(r, x, uid, want, b)
    x.picked[uid] = want


def row_battle_client_pick(r, x):
    battle_pick(r, x, x.client, x.own, "client battle")


def row_battle_host_pick(r, x):
    battle_pick(r, x, x.host, x.partner, "host battle")


def send_voice(r, x, uid, voice):
    """The client's `inv_move {op voice}` order for unit `uid`, straight from the test command."""
    r.ev["order"] = x.client.cmd({"cmd": "battle_intent", "kind": "inv_move", "actor": uid,
                                  "plan": {"op": "voice", "voice": voice}})


def row_partner_refused(r, x):
    """The client's order for one of the host's units is refused and changes nothing. When the client's inventory screen
    opens for that unit, a pick there changes nothing either."""
    c = x.client
    if top(x.host) != BATTLE or top(c) != BATTLE:
        to_battle(x)
    uid = x.partner[-1]
    b = before(r, x, uid)
    want = r.ev["sent"] = choose(b["unit host / client"] + b["soldier host / client"])
    send_voice(r, x, uid, want)
    unchanged(r, x, uid, b)
    o = r.ev["client opens the partner's inventory"] = c.cmd({"cmd": "battle_open_inventory", "unit": uid})
    if o.get("ok") is True and wait_until(lambda: top(c) == INV, UI_S)[0]:
        opened = open_voice(r, x, c, "client partner")
        r.ev["voice screen opens for the partner's unit"] = opened
        if opened:
            click_row(r, x, c, want, "client partner")
            r.ev["client right after the click"] = unit_voice(c, uid)
        time.sleep(SETTLE_S)
        c.cmd({"cmd": "inventory_click", "widget": "ok"})
        wait_until(lambda: top(c) == BATTLE, UI_S)
        r.ev["screen route"] = True
        unchanged(r, x, uid, b, "screen ")
    else:
        r.ev["screen route"] = False


def row_unknown_voice_refused(r, x):
    """The client's order for its own unit with a voice set no mod defines is refused and changes nothing."""
    if top(x.host) != BATTLE or top(x.client) != BATTLE:
        to_battle(x)
    uid = x.own[-1]
    b = before(r, x, uid)
    send_voice(r, x, uid, NO_SUCH_VOICE)
    unchanged(r, x, uid, b)


def stage_both(x, req, keys=()):
    """A staging test command on both machines (client first), equal on `keys`; then the client caught up."""
    rc = x.client.cmd(dict(req))
    rh = x.host.cmd(dict(req))
    if not (rh.get("ok") and rc.get("ok")):
        raise RuntimeError(f"staging {req} failed: host {rh} client {rc}")
    vh, vc = [rh.get(k) for k in keys], [rc.get(k) for k in keys]
    if vh != vc:
        raise RuntimeError(f"staging {req} differs: host {vh} client {vc}")
    quiet(x)
    return rh


def units_by_id(gc):
    return {u["id"]: u for u in gc.cmd({"cmd": "battle_state"}).get("units") or []}


def host_settle(x, timeout=30):
    """The host's action ended (any infobox on the host dismissed) and the client applied every host ev."""
    t0 = time.time()
    while time.time() - t0 < timeout:
        if top(x.host) == "InfoboxState":
            x.host.cmd({"cmd": "dismiss_popup"})
        e = session.event_state(x.host)
        if e.get("busyOwnerSeat") == -1 and not x.host.cmd({"cmd": "battle_state"}).get("isBusy"):
            break
        time.sleep(0.1)
    quiet(x)


def host_throw(r, x, uid, tag):
    """Host soldier `uid` gets a loaded rifle (both machines) and full time units (both), then throws the rifle onto
    its own tile: one host action, whose projectile end runs the battle's conversion pass."""
    g = stage_both(x, {"cmd": "battle_give", "unit": uid, "item": "STR_RIFLE", "ammo": "STR_RIFLE_CLIP",
                       "slot": "right", "clear_hands": True}, ("weaponId", "ammoId"))
    stage_both(x, {"cmd": "battle_set_unit_state", "unit": uid, "tu": 999}, ("tu",))
    u = units_by_id(x.host)[uid]
    f = x.host.cmd({"cmd": "battle_fire", "unit": uid, "mode": "throw", "x": u["x"], "y": u["y"], "z": u["z"]})
    r.ev[f"{tag} throw"] = {"rifle": [g.get("weaponId"), g.get("ammoId")],
                            **{k: f.get(k) for k in ("ok", "error", "tuCost", "weaponId")}}
    guard(r, x, f"{tag} throw", f.get("ok") is True, f"battle_fire {f}")
    host_settle(x)


def row_created_unit_voices(r, x):
    """Units the host makes in mid-battle (a conversion) have the host's voice on both machines; three more host
    actions follow; no repair since the battle started."""
    if top(x.host) != BATTLE or top(x.client) != BATTLE:
        to_battle(x)
    hu = units_by_id(x.host)
    live = lambda f: sorted(i for i, u in hu.items() if u.get("faction") == f and not u.get("isOut"))  # noqa: E731
    staged = (live(FACTION_NEUTRAL) + live(1))[:CREATED]
    r.ev["staged (civilians, then aliens)"] = staged
    guard(r, x, "enough live units to convert", len(staged) == CREATED, f"live neutral {live(FACTION_NEUTRAL)} "
          f"hostile {live(1)}")
    for uid in staged:
        stage_both(x, {"cmd": "battle_set_unit_state", "unit": uid, "spawnUnit": CIVILIAN,
                       "spawnUnitFaction": FACTION_NEUTRAL, "respawn": True}, ("spawnUnit", "spawnUnitFaction", "respawn"))
    aliens = live(1)
    for uid in aliens:
        stage_both(x, {"cmd": "battle_action", "action": "set_stat", "unit": uid, "stat": "reactions", "value": 0},
                   ("tu",))
    r.ev["aliens with reactions 0"] = aliens
    shooter = r.uid = x.partner[0]
    b = [repairs(x.host), repairs(x.client)]
    ids0 = set(hu)
    host_throw(r, x, shooter, "conversion")
    hv = {u["id"]: u.get("voice") for u in vp(x.host).get("units") or [] if u["id"] not in ids0}
    cv = {u["id"]: u.get("voice") for u in vp(x.client).get("units") or [] if u["id"] not in ids0}
    r.ev["created units host"], r.ev["created units client"] = hv, cv
    r.ev["staged after (host status)"] = {str(i): units_by_id(x.host).get(i, {}).get("status") for i in staged}
    r.cell("created", len(hv) == CREATED and sorted(hv) == sorted(cv),
           f"new units host {sorted(hv)} client {sorted(cv)} (want {CREATED} on both, same ids)")
    r.cell("voicesEqual", hv == cv, f"created unit voices host {hv} client {cv}")
    r.cell("voiced", bool(hv) and all(hv.values()), f"created unit voices host {hv}")
    for n in range(MORE_ACTIONS):
        host_throw(r, x, shooter, f"action {n + 1}")
    rp = [repairs(x.host), repairs(x.client)]
    r.ev["repairs before / after"] = [b, rp]
    r.ev["repairs at battle start"] = x.repairs0
    r.cell("noRepair", rp == b, f"repairs {b} -> {rp}")
    r.cell("noRepairSinceBattleStart", rp == x.repairs0, f"repairs at battle start {x.repairs0} -> {rp}")


def row_after_battle_voices(r, x):
    """After the battle each soldier that fought has, on both machines, its battle unit's voice; no world restream."""
    if top(x.host) != BATTLE or top(x.client) != BATTLE:
        to_battle(x)
    hu = {u["id"]: u.get("voice") for u in vp(x.host).get("units") or []}
    cu = {u["id"]: u.get("voice") for u in vp(x.client).get("units") or []}
    want = {str(sid): hu.get(uid) for uid, sid in x.soldier.items()}
    r.ev["unit voices before the abort host / client"] = {str(uid): [hu.get(uid), cu.get(uid)] for uid in x.soldier}
    guard(r, x, "battle units agree", all(hu.get(u) == cu.get(u) for u in x.soldier), "unit voices differ")
    rq0 = [x.host.ok({"cmd": "shared_resync_stats"})["requests"], x.client.ok({"cmd": "shared_resync_stats"})["requests"]]
    t0 = time.time()
    session.coop_abort_battle(x.host, x.client)
    r.ev["abort s"] = round(time.time() - t0, 1)
    sv = lambda gc: {str(s["id"]): s.get("voice") for s in vp(gc).get("soldiers") or []}  # noqa: E731
    ok, _ = wait_until(lambda: all(k in sv(gc) for gc in (x.host, x.client) for k in want), UI_S)
    hs, cs = sv(x.host), sv(x.client)
    got = {k: [hs.get(k), cs.get(k)] for k in want}
    rq = [x.host.ok({"cmd": "shared_resync_stats"})["requests"], x.client.ok({"cmd": "shared_resync_stats"})["requests"]]
    r.ev["soldier voices host / client"], r.ev["unit voices"] = got, want
    r.ev["restream requests host / client before / after"] = [rq0, rq]
    r.cell("soldiersListed", ok, f"soldiers host {sorted(hs)} client {sorted(cs)} (want {sorted(want)})")
    r.cell("hostSoldiers", all(hs.get(k) == v for k, v in want.items()),
           f"host soldier / unit voice {[(k, hs.get(k), v) for k, v in want.items() if hs.get(k) != v]}")
    r.cell("clientSoldiers", all(cs.get(k) == v for k, v in want.items()),
           f"client soldier / unit voice {[(k, cs.get(k), v) for k, v in want.items() if cs.get(k) != v]}")
    r.cell("noRestream", rq == rq0, f"restream requests {rq0} -> {rq}")


def run_one(rid, fn, x, results):
    r = Row(rid)
    try:
        fn(r, x)
    except GuardMiss as e:
        r.ev["guardMiss"] = str(e)
    except Exception as e:
        r.cell("exception", False, short(e, 800))
    if any(f.startswith(("guard:", "exception")) for f in r.fails):
        for gc in (x.host, x.client):
            try:
                gc.cmd({"cmd": "inject_input", "kind": "modstate", "mod": "none"})
                while top(gc) == VOICE:
                    gc.cmd({"cmd": "click_widget", "match": "CANCEL"})
                    time.sleep(SETTLE_S)
            except Exception as e:
                r.ev["settleAfterMiss"] = short(e)
    r.ev["cellsPassed"], r.ev["wallS"] = r.passed, round(time.time() - r.t0, 1)
    print(f"EVIDENCE {rid}: {json.dumps(r.ev, sort_keys=True, default=str)}", flush=True)
    results[rid] = not r.fails
    print(f"PASS {rid}" if not r.fails else f"FAIL {rid}: {len(r.fails)} cell(s): " + " | ".join(r.fails), flush=True)


def board_and_land(js):
    """Every soldier of the shared base boards the Skyranger, which flies to a fresh terror site and lands; both
    machines then close their briefings and stop on the pre-battle equip screens."""
    host, client = js.host, js.client
    b0 = session._campaign_base0(host)
    cid = session._campaign_skyranger(host)["id"]
    roster = sorted(s["id"] for b in host.ok({"cmd": "get_soldiers"})["bases"] for s in b["soldiers"])
    for sid in roster:
        host.ok({"cmd": "craft_assign", "craft_id": cid, "soldier_id": sid, "on": True})

    def aboard(gc):
        return sorted(s["id"] for b in gc.ok({"cmd": "get_soldiers"})["bases"] for s in b["soldiers"]
                      if s["craftId"] == cid)
    for gc in (host, client):
        gc.wait_for(f"{gc.name} squad aboard", lambda gc=gc: aboard(gc) == roster or None, timeout=40, interval=0.5)
    site = host.ok({"cmd": "spawn_mission_site", "mission": "STR_ALIEN_TERROR", "deployment": "STR_TERROR_MISSION",
                    "lon": b0["lon"] + 0.35, "lat": b0["lat"] + 0.10, "race": "STR_SECTOID", "hours": 240})["site_id"]
    host.wait_for("site on host", lambda: any(s["id"] == site for s in host.ok({"cmd": "geo_state"})["missionSites"])
                  or None, timeout=30)
    host.ok({"cmd": "craft_force", "craft_id": cid, "status": "STR_OUT", "lon": b0["lon"] + 0.34,
             "lat": b0["lat"] + 0.10, "dest": f"site:{site}", "fuel": 999999, "lowFuel": False})

    def landing():
        if session.has_state(host, "ConfirmLandingState"):
            return True
        host.cmd({"cmd": "geo_set_speed", "idx": 2})
        return None
    host.wait_for("ConfirmLandingState on host", landing, timeout=90, interval=0.5)
    host.ok({"cmd": "confirm_landing"})
    host.wait_for("host briefing", lambda: session.has_state(host, "BriefingState") or None, timeout=180, interval=0.5)
    deadline = time.time() + ENTRY_S
    while time.time() < deadline:
        tops = [top(gc) for gc in (host, client)]
        if tops == [INV, INV] and (session.event_state(host).get("equip") or {}).get("hostOpen"):
            return roster
        for gc, t in zip((host, client), tops):
            if t == INV:
                continue
            if t == "BriefingState":
                gc.cmd({"cmd": "close_briefing"})
            elif "CoopState" in t:
                gc.cmd({"cmd": "coop_dialog_back"})
            else:
                gc.cmd({"cmd": "dismiss_popup"})
        time.sleep(0.5)
    raise TimeoutError(f"equip screens: host {stack(host)} client {stack(client)}")


def setup(x):
    """Each machine's seat; the soldier battle units by seat (from the host's battle_state); unit -> soldier id."""
    seat = {gc.name: gc.cmd({"cmd": "synced_options_state"}).get("localSeat") for gc in (x.host, x.client)}
    units = [u for u in x.host.cmd({"cmd": "battle_state"}).get("units") or [] if u.get("soldierId", -1) >= 0 and u.get("faction") == 0]
    x.soldier = {u["id"]: u["soldierId"] for u in units}
    x.own = [u["id"] for u in units if u.get("coop") == seat["client"]]
    x.partner = [u["id"] for u in units if u.get("coop") == seat["host"]]
    x.picked = {}
    x.repairs0 = [repairs(x.host), repairs(x.client)]
    info = {"seats": seat, "units": [{k: u.get(k) for k in ("id", "soldierId", "owner", "coop", "faction", "tu")}
                                     for u in units], "own": x.own, "partner": x.partner,
            "equip host": session.event_state(x.host).get("equip"),
            "selected host / client": [(vp(gc).get("battle") or {}).get("selectedUnit") for gc in (x.host, x.client)]}
    if len(x.own) < 3 or len(x.partner) < 2:
        raise RuntimeError(f"not enough own / host units: {info}")
    return info


ROWS = (("battle_start_voices", row_battle_start), ("equip_client_pick", row_equip_client_pick),
        ("battle_client_pick", row_battle_client_pick), ("battle_host_pick", row_battle_host_pick),
        ("partner_refused", row_partner_refused), ("unknown_voice_refused", row_unknown_voice_refused),
        ("created_unit_voices", row_created_unit_voices), ("after_battle_voices", row_after_battle_voices))


def main():
    t0, results, walls, js, info = time.time(), {}, {}, None, None
    try:
        js = shared_fixture.bring_up(BOOT, PORTS, mods=(MOD,))
        walls["bring-up"] = round(time.time() - t0, 1)
        x = SimpleNamespace(host=js.host, client=js.client)
        t1 = time.time()
        board_and_land(js)
        walls["landing to equip screens"] = round(time.time() - t1, 1)
        info = setup(x)
        print(f"EVIDENCE boot: {json.dumps(info, sort_keys=True, default=str)}", flush=True)
    except Exception as e:
        print(f"CAPTURE boot miss: {short(e, 1500)}", flush=True)
        for rid, _fn in ROWS:
            results[rid] = False
            print(f"EVIDENCE {rid}: {json.dumps({'boot': BOOT})}\nFAIL {rid}: boot", flush=True)
    try:
        for rid, fn in (ROWS if info is not None else ()):
            t1 = time.time()
            run_one(rid, fn, x, results)
            walls[rid] = round(time.time() - t1, 1)
    finally:
        try:
            js is not None and js.shutdown()
        except Exception as e:
            print(f"[voice_battle] shutdown: {short(e)}", flush=True)
    failed = [rid for rid, _ in ROWS if not results.get(rid)]
    print(f"\ntest_coop_voice_battle: {len(ROWS) - len(failed)}/{len(ROWS)} passed (fail={failed}) walls {walls} "
          f"in {time.time() - t0:.1f}s", flush=True)
    return 0 if not failed else 2


if __name__ == "__main__":
    sys.exit(main())
