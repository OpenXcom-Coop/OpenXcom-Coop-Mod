"""PvP dogfight: XCOM player intercepts a UFO, alien player stays on geoscape.

Dogs differs from SHARED: only the combatant (XCOM) sees the dogfight.
The alien player has no craft -- verifies no crash and geoscape
stays live while the XCOM player's dogfight runs.

Tests both gm2 (host=XCOM) and gm3 (client=XCOM). Both play on the host's one
world. In gm3 the UFO is made in the host's world and the X-COM client sends one
of its base's Interceptors at it: the host holds the fight and does not show it,
the client shows it (its dogfight_state lists it visible) and drives it.

Before that fight, rows in which a dogfight changes the X-COM player's base. Only the host runs a dogfight, so it must
tell the other machine, whoever plays X-COM:
  lost_interceptor  gm2 and gm3: the base's Interceptor is shot down.
  pilot             gm3 only: an Avenger with one soldier aboard shoots down a UFO, and its pilot gains experience (mod
                    Coop_SoldierEffects_Test on both machines: the Avenger has one pilot seat, a pilot always gains. The
                    other rows' crafts have no pilot, so for them the mod changes nothing).
  lost_transport    gm2 and gm3: the Skyranger is shot down with its crew, and the crew escapes to the base.
A lost craft gets fatal damage on the host, as the UFO's fire does. Within APPLY_S of the change on the host the other
machine has the host's crafts, soldiers with their seats, soldier transfers with their hours, dead soldiers and count of
crafts lost in dogfights (pilot: every soldier's stats and daily dogfight experience). Then QUIET_S with the clock running:
equal world checksums, no resync request and no desync report on either machine. "setup:" marks a row whose staging did
not take.

Run:  python tools/coop_test/test_pvp_dogfight.py [gm2] [gm3] [a row's name]
A failed row can leave its craft on the other machine, which fails the later rows at "setup:". Name one row to run it
alone, without the fight.
Exit 0 = pass; 2 = failure.
"""

import glob, json, os, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir, LAND_LON, LAND_LAT
import battle_end_helpers as ending
import session, geo

SILENT_NO_COMPARE = "gives one of the two games a craft that the other one never gets"

PORT = "48003"
BASE = "XB"
INTERCEPTOR, SKYRANGER, AVENGER = "STR_INTERCEPTOR", "STR_SKYRANGER", "STR_AVENGER"
PILOT_MOD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mods", "Coop_SoldierEffects_Test")
# A desync report is still written, but its window does not stay open over the geoscape (2 = never send).
OPTIONS = {"coopAutoReport": 2}
ROWS = {2: ("lost_interceptor", "lost_transport"), 3: ("lost_interceptor", "pilot", "lost_transport")}
FATAL = 100000      # craft damage above every craft's maximum
GAIN = {"firing": 1, "reactions": 1, "bravery": 10}     # one shot-down UFO at 100 % (DogfightState)
FIGHT_S = 60        # the dogfight window is open on the X-COM player's machine
END_S = 120         # the host has removed the craft, or the pilot has gained experience there
APPLY_S = 2.0       # below the 3 s a checksum mismatch must last, so a repair cannot pass as the command's own result
QUIET_S = 5.0       # above those 3 s

def _states(gc):
	return [s.replace("class OpenXcom::", "") for s in gc.cmd({"cmd":"get_state"})["states"]]
def _has(gc, name): return any(name in s for s in _states(gc))
def _geo(gc): return gc.ok({"cmd": "geo_state"})
def _fail(fails, msg): print(f"  FAIL {msg}"); fails.append(msg)

def _pump(host, client, n=1):
	geo.skip_realtime(host, client, n, speed_idx=0, stuck_timeout=None)

def _df_state(gc):
	return gc.ok({"cmd": "dogfight_state"}).get("dogfights", [])

def _craft_view(gc):
	"""What a lost craft changes on one machine."""
	g = _geo(gc)
	p = gc.ok({"cmd": "transform_probe", "base": BASE})
	return {"crafts": {b["name"]: sorted([c["type"], c["id"]] for c in b["crafts"]) for b in g["bases"]},
	        "soldiers": {s["id"]: [s["where"], s["craftId"]] for s in p["soldiers"]},
	        "transfers": sorted([t["soldierId"], t["hours"]] for t in p["transfers"] if t["kind"] == "soldier"),
	        "lost in dogfights": g["craftLostDogfight"]}

def _pilot_view(gc):
	"""Every base soldier's training, recovery and dogfight state on one machine."""
	return {"soldiers": {s["id"]: s for s in gc.ok({"cmd": "soldier_carry"})["soldiers"]}}

def _differences(want, got):
	"""The parts of two views that differ, as {part: [host, other machine]}; soldiers as {id: [host, other machine]}."""
	out = {k: [want[k], got[k]] for k in want if k != "soldiers" and want[k] != got[k]}
	a, b = want["soldiers"], got["soldiers"]
	ids = {i: [a.get(i), b.get(i)] for i in sorted(set(a) | set(b)) if a.get(i) != b.get(i)}
	if ids:
		out["soldiers"] = ids
	return out

def _crew(gc, craft_type, craft_id):
	base = next(b for b in gc.ok({"cmd": "get_soldiers"})["bases"] if b["name"] == BASE)
	return sorted(s["id"] for s in base["soldiers"] if s["craft"] == craft_type and s["craftId"] == craft_id)

def _keep_running(*gcs):
	"""Both clocks at the 5 second step, popups closed."""
	for gc in gcs:
		top = ending.top(gc) or ""
		if "CoopState" in top:
			gc.cmd({"cmd": "coop_dialog_back"})
		elif top != "GeoscapeState":
			gc.cmd({"cmd": "dismiss_popup"})
		gc.cmd({"cmd": "geo_set_speed", "idx": 0})

def _open_fight(host, client, xcom, craft_type, craft_id, half_shot):
	"""A dogfight for the craft, open on the X-COM player's machine. An Interceptor or Avenger reaches its UFO, a UFO hunts
	down a transport. half_shot: one more hit brings the UFO down. Returns the UFO's id."""
	site = next(b for b in _geo(host)["bases"] if b["name"] == BASE)
	ufo = host.ok({"cmd": "spawn_ufo", "type": "STR_MEDIUM_SCOUT", "mission": "STR_ALIEN_RESEARCH",
	               "region": "STR_NORTH_AMERICA", "race": "STR_SECTOID", "trajectory": "P0", "state": "flying",
	               "speed": 1, "lon": site["lon"] + 0.03, "lat": site["lat"]})["ufo_id"]
	if half_shot:
		full = host.ok({"cmd": "set_ufo_damage", "ufo_id": ufo, "damage": 0})["damageMax"]
		host.ok({"cmd": "set_ufo_damage", "ufo_id": ufo, "damage": full // 2})
	def ufo_seen():
		_keep_running(host, client)      # an open popup on the host holds back its position snapshot
		return any(u["id"] == ufo for u in _geo(client)["ufos"]) or None
	client.wait_for("the UFO on the client", ufo_seen, timeout=30, interval=0.1)
	now = next(u for u in _geo(host)["ufos"] if u["id"] == ufo)
	order = {"cmd": "craft_force", "base": BASE, "craft_id": craft_id, "craft_type": craft_type, "status": "STR_OUT",
	         "lon": now["lon"], "lat": now["lat"], "dest": "base" if craft_type == SKYRANGER else f"ufo:{ufo}"}
	if craft_type != AVENGER:            # an Avenger's fuel above its maximum would go back to the stores as elerium
		order.update({"fuel": 999999, "lowFuel": False})
	host.ok(order)
	if craft_type == SKYRANGER:
		host.ok({"cmd": "set_ufo_hunt", "ufo_id": ufo, "craft_id": craft_id, "craft_type": craft_type})
	def fight_open():
		_keep_running(host, client)
		return any(d["visible"] and d["base"] == BASE and d["craftId"] == craft_id and d["craftType"] == craft_type
		           for d in _df_state(xcom)) or None
	xcom.wait_for("dogfight window", fight_open, timeout=FIGHT_S, interval=0.1)
	return ufo

def _clear_sky(host, client, ufo):
	"""The row's UFO is gone on both machines and every craft is home: a UFO or craft left there joins the next fight, which
	holds back the removal of a lost craft."""
	host.ok({"cmd": "set_ufo_damage", "ufo_id": ufo, "damage": FATAL})
	def clear():
		_keep_running(host, client)
		return all(u["id"] != ufo for gc in (host, client) for u in _geo(gc)["ufos"]) \
			and all(c["status"] != "STR_OUT" for b in _geo(host)["bases"] for c in b["crafts"]) or None
	host.wait_for("the row's UFO gone and every craft home", clear, timeout=FIGHT_S, interval=0.1)

def _lose_craft(host, client, xcom, craft_type, ev):
	"""The base's craft of this type is shot down. Returns the host's view the moment the craft is gone there."""
	start = _craft_view(host)
	assert start == _craft_view(client), f"setup: the machines differ before the loss: {_differences(start, _craft_view(client))}"
	craft_id = min(i for t, i in start["crafts"][BASE] if t == craft_type)
	crew = _crew(host, craft_type, craft_id)
	assert bool(crew) == (craft_type == SKYRANGER), f"setup: crew {crew} aboard {craft_type} {craft_id}"
	ev["ufo"] = _open_fight(host, client, xcom, craft_type, craft_id, False)
	host.ok({"cmd": "craft_force", "base": BASE, "craft_id": craft_id, "craft_type": craft_type, "damage": FATAL})
	def gone():
		_keep_running(host, client)
		now = _craft_view(host)
		return now if [craft_type, craft_id] not in now["crafts"][BASE] else None
	after = host.wait_for("the craft's removal on the host", gone, timeout=END_S, interval=0.05)
	ev.update({"craft": [craft_type, craft_id], "crew": crew, "transfers": after["transfers"]})
	assert all(after["soldiers"].get(i, [None])[0] == "transfer" for i in crew) \
		and [t[0] for t in after["transfers"]] == sorted([t[0] for t in start["transfers"]] + crew) \
		and after["lost in dogfights"] == start["lost in dogfights"] + 1, f"setup: the crew did not escape on the host: {after}"
	return after

def _win_with_pilot(host, client, xcom, ev):
	"""An Avenger with one soldier aboard shoots down a UFO. Returns the host's view the moment the pilot has gained."""
	ids = [gc.ok({"cmd": "spawn_craft", "type": AVENGER, "weapon": "STR_CANNON_UC", "base": BASE})["craft_id"]
	       for gc in (client, host)]
	assert ids[0] == ids[1], f"setup: craft ids {ids}"
	pilot = max(_pilot_view(host)["soldiers"])
	for gc in (client, host):
		gc.ok({"cmd": "assign_crew", "soldier_id": pilot, "craft_id": ids[0], "craft_type": AVENGER})
		assert _crew(gc, AVENGER, ids[0]) == [pilot], f"setup: crew {_crew(gc, AVENGER, ids[0])} on {gc.name}, want {[pilot]}"
	start = _pilot_view(host)
	assert start == _pilot_view(client), f"setup: the machines differ before the fight: {_differences(start, _pilot_view(client))}"
	ufo = ev["ufo"] = _open_fight(host, client, xcom, AVENGER, ids[0], True)
	def gained():
		xcom.cmd({"cmd": "dogfight_action", "action": "aggressive", "craft_id": ids[0], "ufo_id": ufo})
		_keep_running(host, client)
		now = _pilot_view(host)
		return now if now["soldiers"][pilot]["dogfight"] != start["soldiers"][pilot]["dogfight"] else None
	after = host.wait_for("the pilot's experience on the host", gained, timeout=END_S, interval=0.05)
	got = [{k: after["soldiers"][pilot][part][k] - start["soldiers"][pilot][part][k] for k in GAIN} for part in ("stats", "dogfight")]
	ev.update({"pilot": pilot, "gained [stats, daily experience]": got})
	assert got == [GAIN, GAIN], f"setup: the pilot gained {got} on the host"
	return after

def _base_row(fails, tag, row, host, client, xcom):
	"""One row of the X-COM player's base. True when it holds."""
	name, ev, bad = f"{tag}-{row}", {}, []
	view = _pilot_view if row == "pilot" else _craft_view
	def reports(gc): return len(glob.glob(os.path.join(gc.user_dir, "desync-reports", "*.zip")))
	def checksum(gc): return {k: v for k, v in gc.ok({"cmd": "shared_checksum"}).items() if k.startswith("chk")}
	try:
		for gc in (host, client):
			gc.ok({"cmd": "shared_reset_resync_stats"})
			gc.ok({"cmd": "shared_reset_stats"})
		had = {gc.name: reports(gc) for gc in (host, client)}
		if row == "pilot":
			after = _win_with_pilot(host, client, xcom, ev)
		else:
			after = _lose_craft(host, client, xcom, INTERCEPTOR if row == "lost_interceptor" else SKYRANGER, ev)
		same, secs = ending.wait_until(lambda: view(client) == after, APPLY_S, 0.05)
		ev.update({"client equal": same, "s": secs, "host last fail": host.ok({"cmd": "shared_stats"})["lastFail"]})
		if not same:
			bad.append(f"the client differs from the host [host, client]: {json.dumps(_differences(after, view(client)))}")
		end = time.time() + QUIET_S
		while time.time() < end:
			_keep_running(host, client)
			time.sleep(0.25)
		ev["resync"] = {gc.name: gc.ok({"cmd": "shared_resync_stats"})["requests"] for gc in (host, client)}
		ev["reports"] = {gc.name: reports(gc) - had[gc.name] for gc in (host, client)}
		if row != "pilot":
			ev["craft on the client after the quiet time"] = ev["craft"] in _craft_view(client)["crafts"][BASE]
		sums = [checksum(gc) for gc in (host, client)]
		if sums[0] != sums[1]:
			bad.append("checksum [host, client]: " + json.dumps({k: [v, sums[1].get(k)] for k, v in sums[0].items() if v != sums[1].get(k)}))
		if any(ev["resync"].values()) or any(ev["reports"].values()):
			bad.append(f"desync: resync requests {ev['resync']}, reports {ev['reports']} (want none)")
		_clear_sky(host, client, ev["ufo"])
	except (AssertionError, TimeoutError, RuntimeError) as e:
		bad.append(f"{type(e).__name__}: {e}")
	if any(gc.proc.poll() is not None for gc in (host, client)):
		bad.append("a game process died")
	print(f"EVIDENCE {name}: {json.dumps(ev, sort_keys=True, default=str)}", flush=True)
	if bad:
		_fail(fails, f"{name}: " + " | ".join(bad))
		# A repair replaces the client's world: the next row starts after it.
		ending.wait_until(lambda: not client.ok({"cmd": "shared_resync_stats"})["pending"] and ending.geo_clean(client), 30, 0.25)
	else:
		print(f"PASS {name}", flush=True)
	return not bad

def test_dogfight(fails, alien_player, expect_mode, only=()):
	"""only: the rows to run, without the fight; all rows and the fight when empty."""
	tag = f"gm{expect_mode}_{alien_player}"
	print(f"\n--- dogfight {tag} ---")

	setup = {"mods": (PILOT_MOD,) if expect_mode == 3 else (), "options": OPTIONS}
	host = GameClient("host", 49650, make_user_dir(f"pvp_df_{tag}_host", **setup))
	client = GameClient("client", 49651, make_user_dir(f"pvp_df_{tag}_client", **setup))
	try:
		host.spawn(); host.connect(); client.spawn(); client.connect()

		host.ok({"cmd":"open_new_game","mode":"coop"})
		host.wait_for('x',lambda:_has(host,'NewGameState')); host.ok({"cmd":"newgame_ok"})
		host.wait_for('x',lambda:_has(host,'HostMenu'))
		host.ok({"cmd":"host_tcp","server":"TestSrv","port":PORT,"player":"HostPlayer"})
		host.wait_for('x',lambda:_has(host,'LobbyMenu'))
		client.ok({"cmd":"join_tcp","ip":"127.0.0.1","port":PORT,"player":"ClientPlayer"})
		client.wait_for('x',lambda:_has(client,'LobbyMenu'),timeout=120)
		for g in (host,client):g.wait_for('x',lambda g=g:_has(g,'Profile'));g.ok({"cmd":"profile_ok"})
		host.wait_for('x',lambda:host.cmd({"cmd":"lobby_state"}).get("startEligible"))
		host.wait_for('START CAMPAIGN shown',lambda:host.cmd({"cmd":"lobby_state"}).get("buttonVisible") or None,timeout=10)
		ls=host.cmd({"cmd":"lobby_state"})
		want='ClientPlayer' if alien_player=='client' else 'HostPlayer'
		gm=-1
		for i,n in enumerate(ls.get('players',[])):
			if want in n:r=host.ok({"cmd":"lobby_set_team","row":i,"team":"Alien"});gm=r["gamemode"];break
		if gm!=expect_mode:_fail(fails,f"{tag}: expected {expect_mode} got {gm}");return

		session.start_campaign_via_button(host)
		xcom_gc=client if alien_player=='host' else host

		xcom_gc.wait_for('XCOM base placement screen', lambda: _has(xcom_gc, 'BuildNewBaseState') or None, timeout=60)
		if _has(xcom_gc,'BuildNewBaseState'):
			xcom_gc.ok({"cmd":"place_first_base","lon":LAND_LON,"lat":LAND_LAT,"name":BASE})
		time.sleep(2)
		session.press_back_when_shown(host, "host BEGIN", codes=(60, 62))  # once the wait dialog shows its button
		for g in (host,client):g.wait_for('x',lambda g=g:_has(g,'GeoscapeState')and not _has(g,'CoopState'),timeout=120)
		print(f"PASS {tag}: both on geoscape")

		geo.slow_clock(host, client)
		held = [_base_row(fails, tag, row, host, client, xcom_gc) for row in ROWS[expect_mode] if not only or row in only]
		if only or not all(held):
			return

		b0 = _geo(xcom_gc)
		base0 = next(b for b in b0.get("bases",[]) if not b.get("coopBase"))
		base_lon, base_lat = base0["lon"], base0["lat"]

		if expect_mode == 3:
			# The host's world is the only world: the X-COM client is its replica, so the UFO is made on the host
			# and the client uses an Interceptor its base already holds.
			icpt = next((c for c in base0.get("crafts", []) if c.get("type") == "STR_INTERCEPTOR" and not c.get("coop")), None)
			if not icpt:
				_fail(fails, f"{tag}: the X-COM client's base holds no Interceptor: {base0.get('crafts')}")
				return
			interceptor_id = icpt["id"]
		else:
			sc = xcom_gc.ok({"cmd": "spawn_craft", "type": "STR_INTERCEPTOR",
			                 "weapon": "STR_STINGRAY"})
			if not sc.get("ok"):
				_fail(fails, f"{tag}: spawn_craft failed: {sc}")
				return
			interceptor_id = sc["craft_id"]
		print(f"    interceptor id={interceptor_id}")

		ufo_gc = host if expect_mode == 3 else xcom_gc
		ufo = ufo_gc.ok(dict({"cmd": "spawn_ufo", "type": "STR_SMALL_SCOUT",
		                      "mission": "STR_ALIEN_RESEARCH",
		                      "region": "STR_NORTH_AMERICA", "race": "STR_SECTOID",
		                      "trajectory": "P0", "state": "flying", "speed": 1,
		                      "lon": base_lon + 0.03, "lat": base_lat},
		                     **({"detected": True} if expect_mode == 3 else {})))
		ufo_id = ufo["ufo_id"]
		print(f"    ufo id={ufo_id}")
		if expect_mode == 3:
			xcom_gc.wait_for("the host's UFO on the X-COM client",
			                 lambda: any(u.get("id") == ufo_id for u in _geo(xcom_gc).get("ufos", [])) or None, timeout=10)

		_pump(host, client, 2)
		time.sleep(0.5)

		xcom_gc.ok({"cmd": "craft_order", "order": "target",
		            "craft_id": interceptor_id, "craft_type": "STR_INTERCEPTOR",
		            "ufo_id": ufo_id})
		print(f"    intercept commanded")

		def _shown():
			dfs = _df_state(xcom_gc)
			return [d for d in dfs if d.get("visible")] if expect_mode == 3 else dfs
		deadline = time.time() + 120
		while time.time() < deadline:
			_pump(host, client, 1)
			if _shown():
				break
			time.sleep(0.2)
		dfs = _shown()
		if not dfs:
			_fail(fails, f"{tag}: dogfight never opened on XCOM ({xcom_gc.ok({'cmd': 'dogfight_state'}).get('count')} held there)")
			return
		df = dfs[0]
		print(f"PASS {tag}: dogfight open on XCOM (dist={df.get('dist')}, mode={df.get('mode')})")
		if expect_mode == 3:
			hd = host.ok({"cmd": "dogfight_state"})
			if (hd.get("count") or 0) >= 1 and hd.get("visibleCount") == 0:
				print(f"PASS {tag}: the alien host holds the fight and does not show it "
				      f"(count {hd.get('count')}, visible {hd.get('visibleCount')})")
			else:
				_fail(fails, f"{tag}: host dogfights {hd.get('count')} visible {hd.get('visibleCount')} (want >= 1, 0)")
				return

		xcom_gc.ok({"cmd": "dogfight_action", "action": "aggressive"})
		ok = False
		for _ in range(40):
			_pump(host, client, 1)
			df = _df_state(xcom_gc)
			if df and df[0].get("mode") == 3:
				ok = True
				break
			time.sleep(0.15)
		if ok:
			print(f"PASS {tag}: stance changed to aggressive")
		else:
			_fail(fails, f"{tag}: aggressive stance not applied")
			return

		xcom_gc.ok({"cmd": "dogfight_action", "action": "disengage"})
		deadline = time.time() + 60
		ended = False
		while time.time() < deadline:
			_pump(host, client, 1)
			dfs = _df_state(xcom_gc)
			if not dfs or dfs[0].get("ended"):
				ended = True
				break
			time.sleep(0.2)
		if ended:
			print(f"PASS {tag}: dogfight ended after disengage")
		else:
			_fail(fails, f"{tag}: dogfight did not end")
			return

		for gc,label in ((host,"host"),(client,"client")):
			geoscope = _has(gc, "GeoscapeState") and not _has(gc, "BattlescapeState")
			if geoscope:
				print(f"PASS {tag}: {label} still on geoscape")
			else:
				st = _states(gc)
				_fail(fails, f"{tag}: {label} left geoscape: {[s.split('::')[-1] for s in st[-5:]]}")
				return

	except Exception as e:
		print(f"[ERROR] {tag}: {e}")
		_fail(fails, str(e))
	finally:
		host.shutdown(); client.shutdown()

def main():
	fails, args = [], sys.argv[1:]
	known = {"gm2", "gm3", *ROWS[2], *ROWS[3]}
	assert set(args) <= known, f"unknown name in {args}, known: {sorted(known)}"
	only = [a for a in args if a not in ("gm2", "gm3")]
	for mode, alien_player in ((2, "client"), (3, "host")):
		if (f"gm{mode}" in args or not {"gm2", "gm3"} & set(args)) and (not only or set(only) & set(ROWS[mode])):
			t0 = time.time()
			test_dogfight(fails, alien_player, mode, only)
			print(f"  (gm{mode}: {time.time() - t0:.1f} s)")
	print("\n==== PvP dogfight summary ====")
	if fails:
		for f in fails:print(f"  FAIL {f}")
		sys.exit(2)
	print(f"  {' '.join(args) or 'gm2 + gm3'} dogfight PASS")
	sys.exit(0)

if __name__=="__main__":
	main()
