"""test_text_fidelity.py: each player reads its own language on the SHARED cannot-reequip list, the SHARED geoscape
alerts, a SEPARATE partner's craft window and the SEPARATE month-end economy warning. The host stays en-US (its texts are the guards), the client runs
`language: fr` (German keeps "SKYRANGER"); lobby ports 47348 / 47349, control ports ephemeral.

The SHARED boot (shared_fixture.bring_up "text_fidelity_shared"): guard:language the client's own Skyranger reads
"PATROUILLE", the host's "PATROLLING". Rows in order, the battle last:
  arrival_row     host buy STR_RIFLE x1; skip 6 game days (speed 5) to ItemsArrivingState on top of BOTH (the hit may
                  be the client's); items_arriving_rows: clientRows == ["Fusil"] [fix], guard:hostRows == ["Rifle"].
  rearm_alert     host sells INTERCEPTOR-2's clips to 0, craft_force {craft_id 2, ammo 0, STR_REARMING}; skip 180 game
                  minutes (speed 4) to CraftErrorState on both; its Text captions: clientSentence == [FR_REARM] [fix],
                  guard:hostSentence == [EN_REARM]; then craft 2 STR_READY.
  cannot_reequip  test_campaign_followups' loadout sells, squad[0] given the rifle-set layout on both (fu.RIFLE_SET),
                  battle (SEED_S), strip squad[0], autoEnd, loadGamePushes0, kill_unit_real {faction 1}, ending,
                  procedure; CannotReequipState rows sorted: clientCraft == 3 x "MERCURE-1" [fix]; guard:hostRows ==
                  HOST_ROWS (Rifle Clip 3, measured); guard:clientItems == the French names; guard:qty the client's
                  (item key, qty) == the host's.
The SEPARATE boot (session.new_campaign + geo.wait_both_ready):
  partner_craft   host spawn_mission_site STR_ALIEN_TERROR at base + (0.35, 0.10), craft_force SKYRANGER-1 STR_OUT at
                  base + (0.05, 0) to site:<id>, speed idx 0; the host's Skyranger in the client's world (one
                  world: the same craft at the host's base) polled to STR_OUT (<= 10 s; landing comes at ~76 s): name
                  == "MERCURE-1" and status (displayStatus) == "DESTINATION : SITE DE TERREUR-<id>" [fix];
                  guard:partnerBase HostBase, guard:partnerStatus STR_OUT, guard:hostOwn == "DESTINATION:
                  TERROR SITE-<id>", guard:clientOwn == "PATROUILLE".
  economy_warning the client's wallet at -7123457, the host's at 900000000; the host's clock into the last day of the
                  month: the client's one warning (craft_error_messages) starts with FR_WARNING [fix] and holds its
                  funds; guard:hostWarnings == [].

Without the fix (the geo_state craft `name` probe and this file; ONE run, exit 2): exactly the [fix] cells fail (the
client shows the host's "Rifle", English sentence, "SKYRANGER-1", "DESTINATION: TERROR SITE-<id>"); every guard cell
passes. French text is written as escapes from the measured constants. An EVIDENCE line precedes every verdict; every
row runs after a failure; a precondition miss fails its row on a `fixture` cell after a CAPTURE line, a boot miss
fails its rows "boot" with ONE CAPTURE line (setup failure). One run, no skip path; exit 0 only when guard:language
and every row pass, else 2. Foreground.

Run:  python tools/coop_test/test_text_fidelity.py
"""

import calendar
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir, shutdown_clients
import geo
import session
import shared_fixture
import test_battle_end_campaign as camp
import battle_end_helpers as separate_end
import test_campaign_followups as fu
from test_battle_end_campaign import stack, top, wait_until, short

FR = {"language": "fr"}
PORTS = {"shared": "47348", "separate": "47349"}   # the lobby ports
# Measured constants (deployed standard\xcom1\Language fr.yml / en-US.yml, sha256 equal to bin\standard): the en values
# are rendered by the host, the fr values by the French client or composed by vanilla's tr(key).arg(...) rule.
FR_PATROLLING, EN_PATROLLING = "PATROUILLE", "PATROLLING"   # STR_PATROLLING fr :289 / en-US :287
FR_RIFLE, EN_RIFLE = "Fusil", "Rifle"                        # STR_RIFLE fr :827 / en-US :825
CLIPS = ("STR_STINGRAY_MISSILES", "STR_CANNON_ROUNDS_X50")  # INTERCEPTOR-2's clips (craftWeapons.rul, measured)
EN_REARM = "Not enough Stingray Missiles to rearm INTERCEPTOR-2 at HostBase"   # rendered on both (measured)
FR_REARM = "Pas assez de Missile Stingray pour r\u00e9armer INTERCEPTEUR-2 \u00e0 HostBase"   # fr :206 :532 :567 :243
HOST_ROWS = [["Rifle Clip", "3", "SKYRANGER-1"], ["Rifle", "1", "SKYRANGER-1"],
             ["Grenade", "1", "SKYRANGER-1"]]               # the host's CannotReequipState rows (measured)
ITEMS = {"Rifle Clip": ("STR_RIFLE_CLIP", "Chargeur de Fusil"), "Rifle": ("STR_RIFLE", "Fusil"),
         "Grenade": ("STR_GRENADE", "Grenade")}             # en-US :826 / :825 / :839 -> key, fr :828 / :827 / :841
FR_CRAFT = "MERCURE-1"                            # STR_CRAFTNAME {0}-{1} (fr :243) with STR_SKYRANGER (fr :564)
FR_DEST = "DESTINATION : SITE DE TERREUR-{}"      # STR_DESTINATION_UC_ fr :293 with STR_TERROR_SITE fr :378
EN_DEST = "DESTINATION: TERROR SITE-{}"           # STR_DESTINATION_UC_ en-US :291 with STR_TERROR_SITE en-US :376
NOTE_ARRIVAL = "the second player reads the host's arrival row"
NOTE_ALERT = "the second player reads the host's alert text"
NOTE_REEQUIP = "the second player's cannot-reequip list names the craft in the host's language"
NOTE_PARTNER = "the partner's craft window reads the craft owner's language"
HOST_OWN = "the host keeps its own language"
EN_ROUTE_S, TOPS_S, STORES_S, SITE_S, PROBE_S = 30, 20, 30, 30, 10
SKIP = ("hit", "game_minutes", "timed_out", "dismissed")   # the skip_ingame_time fields an EVIDENCE line keeps
ORDER = ("guard:language", "arrival_row", "rearm_alert", "cannot_reequip", "partner_craft", "economy_warning")
FR_WARNING = "Les fonds "                                      # STR_ECONOMY_WARNING, OXCE/fr :422
DEBT = 7123457                                                 # the client's debt, found again in the warning's digits
NOTE_WARNING = "the second player's economy warning is in the host's language"


# ===================== probes =====================


def safe(fn):
    try:
        return fn()
    except Exception as e:
        return {"probeError": short(e)}


def crafts(gc, mirror):
    """The crafts (with their base name) of this machine's own bases (mirror False) or the partner's bases (True), geo_state."""
    out = []
    for b in gc.ok({"cmd": "geo_state"}).get("bases") or []:
        if bool(b.get("coopBase") or b.get("coopIcon")) == mirror:
            out += [dict(c, base=b.get("name")) for c in b.get("crafts") or []]
    return out


def craft(gc, ctype, cid=None, mirror=False):
    return next((c for c in crafts(gc, mirror) if c.get("type") == ctype and cid in (None, c.get("id"))), {})


def captions(gc):
    """The top state's non-empty plain Text captions (TextButtons excluded), list_widgets."""
    return [w.get("text") for w in gc.cmd({"cmd": "list_widgets"}).get("widgets") or []
            if str(w.get("type", "")).endswith("::Text") and w.get("text")]


def dump(gc):
    """The setup-failure dump of one machine: stack, items_arriving_rows, list_widgets texts, followup_state rows and
    the geo_state crafts."""
    keys = ("base", "id", "type", "coop", "name", "status", "displayStatus")
    return {"stack": safe(lambda: stack(gc)),
            "items_arriving_rows": safe(lambda: gc.cmd({"cmd": "items_arriving_rows"})),
            "list_widgets": safe(lambda: [[str(w.get("type")).replace("class OpenXcom::", ""), w.get("text")]
                                          for w in gc.cmd({"cmd": "list_widgets"}).get("widgets") or []
                                          if w.get("text")]),
            "followup_state": safe(lambda: {k: v for k, v in gc.cmd({"cmd": "followup_state"}).items()
                                            if k in ("state", "isTop", "rows", "error")}),
            "crafts": safe(lambda: [{k: c.get(k) for k in keys} for mr in (False, True) for c in crafts(gc, mr)])}


def capture(label, err, m):
    dumps = json.dumps({gc.name: dump(gc) for gc in m}, sort_keys=True, default=str)
    print(f"CAPTURE {label} (missed: {err}): {dumps}", flush=True)


def miss(label, err, m):
    """A setup failure: ONE CAPTURE line with both machines' dumps, then raise."""
    capture(label, err, m)
    raise camp.FixtureMiss(f"{label}: {err[:600]}")


def tops(m, cls, label, ev):
    """`cls` on top of BOTH machines (the skip's hit may be either machine's)."""
    for gc in m:
        ok, secs = wait_until(lambda gc=gc: top(gc) == cls, TOPS_S, 0.1)
        ev.setdefault("tops", {})[gc.name] = [ok, secs]
        if not ok:
            miss(label, f"{gc.name} top {top(gc)} after {secs}s (want {cls})", m)


def drain(m):
    out = {gc.name: geo.drain_popups(gc)[0] for gc in m}
    geo.slow_clock(*m)
    return out


# ===================== verdicts =====================


def verdict(label, cells, results):
    """cells = [(name, got, want, note)]: ONE EVIDENCE line (every cell), then PASS / FAIL naming each failing cell."""
    print(f"EVIDENCE {label}: " + "; ".join(f"{n} {'ok' if g == w else 'BAD'} got={g!a} want={w!a}"
                                             for n, g, w, _ in cells), flush=True)
    bad = [c for c in cells if c[1] != c[2]]
    if bad:
        print(f"FAIL {label}: " + " | ".join(f"{n}: got {g!a}, want {w!a}" + (f" - {note}" if note else "")
                                             for n, g, w, note in bad), flush=True)
    else:
        print(f"PASS {label}", flush=True)
    results[label] = not bad


def run_row(rid, fn, results, walls, m, cleanup=None):
    """One row: its steps and cells (fn(ev)), its cleanup (always), an EVIDENCE context line, the verdict."""
    t0, ev = time.time(), {}
    try:
        cells = fn(ev)
    except camp.FixtureMiss as e:
        cells = [("fixture", short(e), "ok", "SETUP-FAILURE (CAPTURE above)")]
    except Exception as e:
        capture(rid, short(e), m)
        cells = [("run", short(e), "ok", "SETUP-FAILURE")]
    if cleanup:
        ev["cleanup"] = safe(cleanup)
    walls[rid] = ev["wall"] = round(time.time() - t0, 2)
    print(f"EVIDENCE {rid} context: {json.dumps(ev, sort_keys=True, default=str)}", flush=True)
    verdict(rid, cells, results)


# ===================== SHARED boot rows =====================


def row_arrival(host, client, ev):
    m = (host, client)
    geo.slow_clock(host, client)
    ev["predrain"] = {gc.name: geo.drain_popups(gc)[0] for gc in m}
    buy = host.cmd({"cmd": "buy", "item": "STR_RIFLE", "count": 1})
    ev["buy"] = {k: buy.get(k) for k in ("ok", "error")}
    en_route = lambda gc: any(t.get("rule") == "STR_RIFLE" for b in gc.ok({"cmd": "geo_state"})["bases"]
                              for t in b.get("transfers") or [])
    for gc in m:
        ok, secs = wait_until(lambda gc=gc: en_route(gc), EN_ROUTE_S)
        ev.setdefault("enRoute", {})[gc.name] = [ok, secs]
        if not ok:
            miss("arrival_row buy", f"no STR_RIFLE transfer on the {gc.name} after {secs}s ({ev['buy']})", m)
    ev["skip"] = {k: v for k, v in geo.skip_ingame_time(host, client, 60 * 24 * 6, speed_idx=5, real_timeout=220,
                                                        interest=geo.popup("ItemsArrivingState")).items() if k in SKIP}
    tops(m, "ItemsArrivingState", "arrival_row arrival", ev)
    rows = ev["rows"] = {gc.name: gc.cmd({"cmd": "items_arriving_rows"}).get("rows") for gc in m}
    return [("clientRows", rows["client"], [FR_RIFLE], NOTE_ARRIVAL),
            ("guard:hostRows", rows["host"], [EN_RIFLE], HOST_OWN)]


def row_rearm(host, client, ev):
    m = (host, client)
    stores = lambda gc: session._campaign_base0(gc).get("items") or {}
    stock = stores(host)
    ev["sells"] = [(c, stock[c], host.cmd({"cmd": "sell", "item": c, "count": stock[c]}).get("ok"))
                   for c in CLIPS if stock.get(c, 0) > 0]
    ok, secs = wait_until(lambda: all(stores(gc).get(c, 0) == 0 for gc in m for c in CLIPS), STORES_S)
    if not ok:
        miss("rearm_alert sells", f"clip stock not 0 on both after {secs}s ({ev['sells']})", m)
    cf = host.cmd({"cmd": "craft_force", "craft_id": 2, "ammo": 0, "status": "STR_REARMING"})
    ev["rearming"] = {k: cf.get(k) for k in ("ok", "status", "error")}
    if not cf.get("ok"):
        miss("rearm_alert craft_force", f"host craft_force INTERCEPTOR-2 STR_REARMING answered {cf}", m)
    ev["skip"] = {k: v for k, v in geo.skip_ingame_time(host, client, 180, speed_idx=4,
                                                        interest=geo.popup("CraftErrorState")).items() if k in SKIP}
    tops(m, "CraftErrorState", "rearm_alert alert", ev)
    cap = ev["captions"] = {gc.name: captions(gc) for gc in m}
    return [("clientSentence", cap["client"], [FR_REARM], NOTE_ALERT),
            ("guard:hostSentence", cap["host"], [EN_REARM], HOST_OWN)]


def row_reequip(js, ev):
    host, client = js.host, js.client
    m = (host, client)
    ctx = {"boot": "cannot_reequip"}
    stock = fu.base_items(host)
    ev["sells"] = [(t, stock[t], host.cmd({"cmd": "sell", "item": t, "count": stock[t]}).get("ok"))
                   for t in fu.LOADOUT_TYPES if stock.get(t, 0) > 0]
    ok, secs = wait_until(lambda: all(fu.base_items(gc).get(t, 0) == 0 for gc in m for t in fu.LOADOUT_TYPES), STORES_S)
    if not ok:
        miss("cannot_reequip sells", f"loadout stock not 0 on both after {secs}s ({ev['sells']})", m)
    # squad[0] gets the rifle-set layout before the battle, so auto-equip never picks it
    squad, uid = fu.battle(js, ctx, m, layouts={0: fu.RIFLE_SET})   # camp.capture (a CAPTURE line) + FixtureMiss
    rh, rc = separate_end.both(host, client, {"cmd": "battle_strip_unit", "unit": uid[squad[0]]})
    ev["squad"], ev["strip"] = squad, {"host": rh.get("deleted"), "client": rc.get("deleted")}
    ev["rifleSet"] = ctx.get("rifleSet")
    if not (rh.get("ok") and rc.get("ok") and rh.get("deleted")
            and sorted(rh["deleted"]) == sorted(rc.get("deleted") or [])):
        camp.capture("cannot_reequip strip", f"battle_strip_unit answered host {rh} client {rc}", m)
    ae = host.cmd({"cmd": "set_option", "name": "battleAutoEnd", "value": True})
    if ae.get("value") is not True:
        camp.capture("cannot_reequip battleAutoEnd", f"host set_option battleAutoEnd answered {ae}", m)
    ctx["loadGamePushes0"] = camp.log_count(client, camp.LOADGAME_PUSH)   # the baseline: the join-time push
    k = host.cmd({"cmd": "battle_action", "action": "kill_unit_real", "faction": 1})
    if not k.get("ok") or sorted(k.get("killed") or []) != fu.HOSTILES:
        camp.capture("cannot_reequip kill", f"kill_unit_real faction 1 answered {k} (want the 15 hostiles)", m)
    fu.ending(host, client, ctx, m)
    fu.procedure(js, ctx)
    hr, cr = ctx["host"]["rows"].get("CannotReequipState"), ctx["client"]["rows"].get("CannotReequipState")
    ev["rows"] = {"host": hr, "client": cr}
    ev["procedure"] = {"ending": ctx.get("ending"), "debOk": ctx["deb"]["ok"], "adopt": ctx.get("adopt"),
                       "clientChain": (ctx["client"].get("record") or {}).get("chain"),
                       "clientScreens": ctx["client"].get("screens"), "hostScreens": ctx["host"].get("screens"),
                       "zeroDisk": ctx.get("zeroDisk"), "loadGamePushes": ctx.get("loadGamePushes"),
                       "fatalVoteArmed": ctx.get("fatalVoteArmed")}
    if hr is None or cr is None:
        miss("cannot_reequip rows", f"CannotReequipState rows not read on both machines (host {hr!r}, client "
                                    f"{cr!r})", m)
    en_key = {en: v[0] for en, v in ITEMS.items()}
    fr_key = {v[1]: v[0] for v in ITEMS.values()}
    return [("clientCraft", [r[2] for r in sorted(cr)], [FR_CRAFT] * len(HOST_ROWS), NOTE_REEQUIP),
            ("guard:hostRows", sorted(hr), sorted(HOST_ROWS), "the measured en-US rows"),
            ("guard:clientItems", sorted(r[0] for r in cr), sorted(v[1] for v in ITEMS.values()), "the French item names"),
            ("guard:qty", sorted((fr_key.get(r[0], r[0]), r[1]) for r in cr),
             sorted((en_key.get(r[0], r[0]), r[1]) for r in hr), "the client's (item key, qty) == the host's")]


# ===================== SEPARATE boot row =====================


def row_partner(host, client, ev):
    m = (host, client)
    b0, sky = session._campaign_base0(host), session._campaign_skyranger(host)
    site = host.ok({"cmd": "spawn_mission_site", "mission": "STR_ALIEN_TERROR", "deployment": "STR_TERROR_MISSION",
                    "lon": b0["lon"] + 0.35, "lat": b0["lat"] + 0.10, "race": "STR_SECTOID", "hours": 240})
    sid = ev["siteId"] = site["site_id"]
    on_host = lambda: any(s.get("id") == sid for s in host.ok({"cmd": "geo_state"}).get("missionSites") or [])
    ok, secs = wait_until(on_host, SITE_S)
    if not ok:
        miss("partner_craft site", f"mission site {sid} not on the host after {secs}s", m)
    cf = host.ok({"cmd": "craft_force", "craft_id": sky["id"], "status": "STR_OUT", "lon": b0["lon"] + 0.05,
                  "lat": b0["lat"], "dest": f"site:{sid}", "fuel": 999999, "lowFuel": False})
    sp = host.cmd({"cmd": "geo_set_speed", "idx": 0})
    ev["craft_force"] = {k: cf.get(k) for k in ("ok", "craft_id", "status", "displayStatus")}
    ev["geo_set_speed"] = {k: sp.get(k) for k in ("ok", "error")}
    ok, secs = wait_until(lambda: craft(client, "STR_SKYRANGER", sky["id"], mirror=True).get("status") == "STR_OUT", PROBE_S, 0.25)
    partner = craft(client, "STR_SKYRANGER", sky["id"], mirror=True)
    own_h, own_c = craft(host, "STR_SKYRANGER", sky["id"]), craft(client, "STR_SKYRANGER")
    ev.update(partnerOutS=[ok, secs], partner=partner, hostOwn=own_h, clientOwn=own_c,
              speed={gc.name: gc.cmd({"cmd": "geo_state"}).get("timeSpeedIndex") for gc in m},
              hostTop=top(host))
    return [("name", partner.get("name"), FR_CRAFT, NOTE_PARTNER),
            ("status", partner.get("displayStatus"), FR_DEST.format(sid), NOTE_PARTNER),
            ("guard:partnerBase", partner.get("base"), "HostBase", "the host's Skyranger at the host's base in the client's world"),
            ("guard:partnerStatus", partner.get("status"), "STR_OUT", f"polled {secs}s"),
            ("guard:hostOwn", own_h.get("displayStatus"), EN_DEST.format(sid), HOST_OWN),
            ("guard:clientOwn", own_c.get("displayStatus"), FR_PATROLLING, "the client's own Skyranger renders French")]


def row_economy_warning(host, client, ev):
    m = (host, client)
    for gc in m:
        geo.drain_popups(gc)
        gc.ok({"cmd": "set_funds", "player": "HostPlayer", "value": 900000000})
        gc.ok({"cmd": "set_funds", "player": "ClientPlayer", "value": -DEBT})
    t = host.ok({"cmd": "geo_state"})["time"]
    last = calendar.monthrange(t["year"], t["month"])[1]
    host.ok({"cmd": "set_geo_day", "day": last - 1, "hour": 23})

    def keep_warning(_gc):
        return None
    keep_warning.keep = ["CraftErrorState"]

    def warnings(gc):
        """The open alerts that hold the client's debt (its digits, whatever the grouping)."""
        return [x for x in gc.ok({"cmd": "craft_error_messages"})["messages"]
                if str(DEBT) in "".join(ch for ch in x if ch.isdigit())]

    def step():   # close every other popup and keep the clock running until the client's warning is open
        for gc in m:
            geo.drain_popups(gc, interest=keep_warning)
            if geo.on_geoscape(gc):
                gc.cmd({"cmd": "geo_set_speed", "idx": 3})
        return warnings(client)
    ok, secs = wait_until(step, 60, 0.3)
    for gc in m:
        gc.cmd({"cmd": "geo_set_speed", "idx": 0})
    got = warnings(client)
    ev.update(waited=[ok, secs], day=host.ok({"cmd": "geo_state"})["time"]["day"], client=got)
    if not ok:
        miss("economy_warning", f"no warning on the client after {secs}s", m)
    return [("clientSentence", [x[:len(FR_WARNING)] for x in got], [FR_WARNING], NOTE_WARNING),
            ("guard:hostWarnings", warnings(host), [], "only the player in the red is warned")]


# ===================== boots =====================


def boot_shared(results, walls):
    t0, js, crash0 = time.time(), None, session._crash_log_snapshot()
    rows = ("guard:language", "arrival_row", "rearm_alert", "cannot_reequip")
    try:
        try:
            js = shared_fixture.bring_up("text_fidelity_shared", (0, 0, PORTS["shared"]), client_options=FR)
        except Exception as e:
            print(f"CAPTURE shared boot: boot miss {short(e, 800)} (bring_up shut both machines down)", flush=True)
            for rid in rows:
                verdict(rid, [("boot", short(e), "ok", "SETUP-FAILURE")], results)
            return
        host, client = js.host, js.client
        m = (host, client)
        walls["shared bring-up"] = round(time.time() - t0, 2)
        sky = {gc.name: safe(lambda gc=gc: craft(gc, "STR_SKYRANGER", 1)) for gc in m}
        own = json.dumps({gc.name: safe(lambda gc=gc: crafts(gc, False)) for gc in m}, sort_keys=True, default=str)
        print(f"EVIDENCE shared boot: walls={walls}; own crafts={own}", flush=True)
        verdict("guard:language", [("guard:lang", sky["client"].get("displayStatus"), FR_PATROLLING,
                         "the client's own Skyranger renders French"),
                        ("guard:hostLang", sky["host"].get("displayStatus"), EN_PATROLLING, HOST_OWN)], results)
        run_row("arrival_row", lambda ev: row_arrival(host, client, ev), results, walls, m, cleanup=lambda: drain(m))
        run_row("rearm_alert", lambda ev: row_rearm(host, client, ev), results, walls, m,
                cleanup=lambda: [host.cmd({"cmd": "craft_force", "craft_id": 2, "status": "STR_READY"}), drain(m)])
        run_row("cannot_reequip", lambda ev: row_reequip(js, ev), results, walls, m)
    except Exception as e:
        print(f"CAPTURE shared boot: {short(e, 800)}", flush=True)
        for rid in rows:
            if rid not in results:
                verdict(rid, [("run", short(e), "ok", "SETUP-FAILURE")], results)
    finally:
        if js is not None:
            try:
                js.shutdown()
            except Exception as e:
                print(f"[text_fidelity] shutdown shared: {short(e)}", flush=True)
        walls["shared"] = round(time.time() - t0, 2)
        crashes = sorted(session._crash_log_snapshot() - crash0)
        print(f"[text_fidelity] shared boot walls={walls} newCrashLogs={crashes}", flush=True)


def boot_separate(results, walls):
    t0, crash0 = time.time(), session._crash_log_snapshot()
    host = GameClient("host", 0, make_user_dir("text_fidelity_separate_host"))
    client = GameClient("client", 0, make_user_dir("text_fidelity_separate_client", options=FR))
    m = (host, client)
    try:
        try:
            for step in (host.spawn, client.spawn, host.connect, client.connect):
                step()
            session.new_campaign(host, client, port=PORTS["separate"])
            geo.wait_both_ready(host, client)
        except Exception as e:
            capture("separate boot: boot miss", short(e, 800), m)
            for rid in ("partner_craft", "economy_warning"):
                verdict(rid, [("boot", short(e), "ok", "SETUP-FAILURE")], results)
            return
        walls["separate bring-up"] = round(time.time() - t0, 2)
        run_row("economy_warning", lambda ev: row_economy_warning(host, client, ev), results, walls, m, cleanup=lambda: drain(m))
        run_row("partner_craft", lambda ev: row_partner(host, client, ev), results, walls, m)
    finally:
        try:
            shutdown_clients(host, client)
        except Exception as e:
            print(f"[text_fidelity] shutdown separate: {short(e)}", flush=True)
        walls["separate"] = round(time.time() - t0, 2)
        crashes = sorted(session._crash_log_snapshot() - crash0)
        print(f"[text_fidelity] separate boot walls={walls} newCrashLogs={crashes}", flush=True)


def main():
    t0, results, walls = time.time(), {}, {}
    boot_shared(results, walls)
    boot_separate(results, walls)
    failed = [k for k in ORDER if not results.get(k)]
    print(f"\ntest_text_fidelity: {len(ORDER) - len(failed)}/{len(ORDER)} passed (fail={failed}) in "
          f"{time.time() - t0:.1f}s (walls {walls})", flush=True)
    return 0 if not failed else 2


if __name__ == "__main__":
    sys.exit(main())
