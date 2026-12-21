"""PvP campaign where the host plays the aliens (game mode 3): X-COM's notices on the host's one world.

The host runs the world and plays the aliens; the X-COM client keeps a replica. When an X-COM base finds an alien base,
the roll happens in the host's world, the host does not show the found-base window (it is X-COM's notice), and the
X-COM client shows it through the found-base relay.

One campaign (lobby key 53341, user dirs pvpha_notices_host / pvpha_notices_client), both machines with
mods/Coop_AlienBaseSight_Test (the access lift spots every alien base within 600 nautical miles at the daily check):
pvp_fixture.start_pvp_campaign(alien_player="host"), then the clock at its slowest step, set_seed 241 on both machines
and every pending Geoscape event of the host's world pushed 90 days out. A bring-up miss prints one CAPTURE line and
FAILs every cell "blocked: boot".

Rows and cells (machine):
  alien_base_found  the host places an alien base AB AB_LON_OFF east of XcomBase (on the host only: the host's world
                 is the world), then speed index 4 until the host's world marks AB discovered (bound FIND_S), windows
                 closed on both machines as they come. found_host_hidden: the host pushed no AlienBaseState since the
                 row mark, and its log shows the found-base window dropped as not shown. found_client: within RELAY_S
                 the client pushed AlienBaseState and holds AB with the host's id and co-op id, discovered. A host
                 that does not find AB FAILs both cells "blocked"; a client that holds no copy of AB FAILs found_client
                 "blocked".

Screens pushed are read from the "[coop-ui] push" lines of each instance's openxcom.log after the row mark. One PASS /
FAIL line per cell, one EVIDENCE line per row; a cell whose precondition was not reached FAILs "blocked: <why>". No
skip path. Exit 0 only when every cell passes, else 2.

Run:  py -3 tools/coop_test/test_pvp_host_aliens_notices.py
"""

import json
import math
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir, cpu_load  # noqa: E402
import harness  # noqa: E402
import geo  # noqa: E402
import pvp_fixture as PF  # noqa: E402
import session  # noqa: E402

KEY = "53341"
BASE = "XcomBase"
MOD_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mods", "Coop_AlienBaseSight_Test")
SEED = 241
EVENT_PUSH_MIN = 60 * 24 * 90
AB_LON_OFF = 0.02          # radians east of XcomBase: about 60 nautical miles, inside the access lift's 600
FIND_S, RELAY_S = 90, 15
FOUND = "AlienBaseState"
DROPPED = "[coop] alien side: "

RESULTS = []


# ---------------------------------------------------------------- reads (never raise)
def safe(fn, default=None):
    try:
        return fn()
    except Exception as e:  # noqa: BLE001
        return default if default is not None else {"error": f"{type(e).__name__}: {str(e)[:200]}"}


def q(gc, cmd, **kw):
    return safe(lambda: gc.cmd(dict({"cmd": cmd}, **kw)))


def stack(gc):
    return safe(lambda: session.states_stripped(gc), [])


def top(gc):
    s = stack(gc)
    return s[-1] if s else ""


def geo_state(gc):
    return q(gc, "geo_state")


def alien_bases(gc):
    return q(gc, "alien_base_state").get("alienBases") or []


def mark(gc):
    return geo._log_cursor(gc)


def pushes(gc, cur):
    events, _ = geo._read_coop_ui(gc, cur)
    return [t for op, t, _ in events if op == "push"]


def log_lines(gc, cur, needle):
    try:
        with open(geo._log_path(gc), "r", encoding="utf-8", errors="replace", newline="") as f:
            f.seek(cur)
            return [ln.strip() for ln in f.read().splitlines() if needle in ln]
    except OSError:
        return []


def wrap_lon(lon):
    return lon % (2 * math.pi)


# ---------------------------------------------------------------- the campaign
class Campaign:
    def __init__(self):
        self.host = GameClient("host", None, make_user_dir("pvpha_notices_host", mods=[MOD_DIR]))
        self.client = GameClient("client", None, make_user_dir("pvpha_notices_client", mods=[MOD_DIR]))
        self.base_id = None
        self.boot_error = None

    def both(self):
        return (self.host, self.client)

    def xbase(self, gc):
        for b in geo_state(gc).get("bases") or []:
            if (b.get("coopBaseId") == self.base_id) if self.base_id is not None else (b.get("name") == BASE):
                return b
        return None

    def speed(self, idx):
        for gc in self.both():
            if top(gc) == "GeoscapeState":
                q(gc, "geo_set_speed", idx=idx)

    def boot(self):
        for gc in self.both():
            gc.spawn()
            gc.connect()
        PF.start_pvp_campaign(self.host, self.client, KEY, alien_player="host")
        geo.slow_clock(*self.both())
        for gc in self.both():
            gc.ok({"cmd": "set_seed", "seed": SEED})
        pinned = []
        for ev in self.host.ok({"cmd": "geo_events"}).get("events", []):
            if not ev.get("over"):
                self.host.ok({"cmd": "set_event_countdown", "name": ev["name"], "minutes": EVENT_PUSH_MIN})
                pinned.append(ev["name"])
        b = self.xbase(self.host)
        self.base_id = (b or {}).get("coopBaseId")
        print(f"EVIDENCE boot: {json.dumps({'cpu': safe(cpu_load), 'pinned': pinned, 'baseId': self.base_id})}",
              flush=True)


class Row:
    def __init__(self, name, cells):
        self.name, self.cells, self.done, self.ev = name, list(cells), [], {"cpu": safe(cpu_load)}

    def cell(self, name, ok, detail):
        print(f"{'PASS' if ok else 'FAIL'} {self.name}.{name}: {detail}", flush=True)
        RESULTS.append((f"{self.name}.{name}", bool(ok)))
        self.done.append(name)

    def block(self, names, why):
        for n in names:
            if n not in self.done:
                self.cell(n, False, f"blocked: {why}")

    def finish(self, err=None):
        self.block(self.cells, err or "not reached")
        print(f"EVIDENCE {self.name}: {json.dumps(self.ev, sort_keys=True, default=str)[:6000]}", flush=True)


# ---------------------------------------------------------------- rows
def close_windows(c, texts):
    """Close every window on top of either machine; record the texts of each found-base window first."""
    for gc in c.both():
        t = top(gc)
        if t == FOUND:
            session.wait_widget_ready(gc, "OK", timeout=2)
            texts[gc.name].append([w.get("text") for w in q(gc, "list_widgets").get("widgets") or []
                                   if w.get("text") and w.get("visible") is True])
        if t not in ("GeoscapeState", "SaveGameState"):
            q(gc, "dismiss_popup")


def row_alien_base_found(c, row):
    h, k = c.host, c.client
    b = c.xbase(h)
    if not b:
        row.block(row.cells, f"the host's world holds no {BASE}")
        return
    geo.slow_clock(h, k)
    before_h = {a.get("coopId") for a in alien_bases(h)}
    before_k = alien_bases(k)
    hm, km = mark(h), mark(k)
    spawn = q(h, "spawn_alien_base", lon=wrap_lon(b["lon"] + AB_LON_OFF), lat=b["lat"])
    ab_id = spawn.get("alien_base_id")
    ab = next((a for a in alien_bases(h) if a.get("id") == ab_id and a.get("coopId") not in before_h), None)
    row.ev.update(spawn=spawn, hostAtSpawn=ab, xcomBase={"lon": b["lon"], "lat": b["lat"]},
                  clientBasesBefore=before_k)
    if not ab:
        row.block(row.cells, f"the host's world holds no new alien base after spawn_alien_base ({spawn})")
        return
    coop_id = ab.get("coopId")

    def host_ab():
        return next((a for a in alien_bases(h) if a.get("coopId") == coop_id), None)

    def client_ab():
        return next((a for a in alien_bases(k) if a.get("id") == ab_id and a.get("coopId") == coop_id), None)

    texts = {"host": [], "client": []}
    t0, found_s = time.time(), None
    while time.time() - t0 < FIND_S:
        if (host_ab() or {}).get("discovered") is True:
            found_s = round(time.time() - t0, 2)
            break
        close_windows(c, texts)
        c.speed(4)
        time.sleep(0.2)
    geo.slow_clock(h, k)
    t1, copy = time.time(), None
    while found_s is not None and time.time() - t1 < RELAY_S:
        copy = client_ab()
        if copy and FOUND in pushes(k, km):
            break
        close_windows(c, texts)
        time.sleep(0.2)
    close_windows(c, texts)
    hp, kp = pushes(h, hm), pushes(k, km)
    drops = [ln for ln in log_lines(h, hm, DROPPED) if FOUND in ln]
    others = [a for a in alien_bases(h) if a.get("coopId") != coop_id and a.get("discovered") is True]
    row.ev.update(foundS=found_s, hostAb=host_ab(), clientAb=copy, clientBases=alien_bases(k), hostPushes=hp,
                  clientPushes=kp, hostDropped=drops, otherHostBasesDiscovered=others, foundWindowTexts=texts,
                  hostStack=stack(h), clientStack=stack(k), date=geo_state(h).get("time"))
    if found_s is None:
        row.block(row.cells, f"the host's world did not mark AB (id {ab_id}, coopId {coop_id}) discovered within "
                  f"{FIND_S} s at speed index 4 ({host_ab()})")
        return
    if FOUND in hp:
        row.cell("found_host_hidden", False, f"host pushed {FOUND} {hp.count(FOUND)} time(s) since the mark ({hp})")
    elif not drops:
        row.cell("found_host_hidden", False, f"blocked: the host found AB but its log shows no {FOUND} dropped as "
                 f"not shown (host pushes {hp})")
    else:
        row.cell("found_host_hidden", True, f"the host found AB (id {ab_id}, coopId {coop_id}) {found_s} s into "
                 f"speed index 4 and showed no {FOUND}; its gate dropped it ({drops[0]})")
    if not copy:
        row.cell("found_client", False, f"blocked: the client holds no copy of AB (id {ab_id}, coopId {coop_id}) "
                 f"within {RELAY_S} s (client alien bases {alien_bases(k)})")
    elif FOUND not in kp or copy.get("discovered") is not True:
        row.cell("found_client", False, f"client pushed {kp} (want {FOUND}); client copy {copy}")
    else:
        row.cell("found_client", True, f"the client showed {FOUND} and holds AB with the host's ids {copy} "
                 f"(window texts {texts['client'][:1]})")


ROWS = [
    ("alien_base_found", row_alien_base_found, ["found_host_hidden", "found_client"]),
]


def main():
    t0 = time.time()
    c = Campaign()
    try:
        try:
            c.boot()
        except Exception as e:  # noqa: BLE001
            c.boot_error = f"{type(e).__name__}: {str(e)[:300]}"
            cap = {gc.name: {"stack": stack(gc), "dialog": q(gc, "coop_dialog_info"), "coop": q(gc, "get_coop")}
                   for gc in c.both()}
            print(f"CAPTURE boot: {c.boot_error}: {json.dumps(cap, sort_keys=True, default=str)[:3000]}", flush=True)
        for name, fn, cells in ROWS:
            row = Row(name, cells)
            t_row, err = time.time(), None
            if c.boot_error:
                err = "boot"
            else:
                try:
                    fn(c, row)
                except Exception as e:  # noqa: BLE001
                    err = f"{type(e).__name__}: {str(e)[:300]}"
                    print(f"CAPTURE {name}: {err}; host {stack(c.host)}; client {stack(c.client)}", flush=True)
            row.ev["wallS"] = round(time.time() - t_row, 1)
            row.finish(err)
    finally:
        safe(lambda: harness.shutdown_clients(c.host, c.client), 0)
    passed = sum(1 for _, ok in RESULTS if ok)
    print(f"\n==== host plays the aliens: X-COM's notices on the host's one world: {passed}/{len(RESULTS)} cells PASS, "
          f"wall {time.time() - t0:.1f} s, cpu {safe(cpu_load)} ====")
    for n, ok in RESULTS:
        if not ok:
            print(f"  FAIL {n}")
    sys.exit(0 if RESULTS and passed == len(RESULTS) else 2)


if __name__ == "__main__":
    main()
