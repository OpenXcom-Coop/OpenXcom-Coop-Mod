"""test_report_bundle_info.py: every desync and crash report bundle carries the build version, the active mod list
(id + version) and the player's option values in its info json, however large openxcom.log has grown (issue #251: a
desync bundle whose log member was the last 256 KiB held no startup lines, so the reporter's mods and options were
unknown).
Every machine loads the test mod Coop_JoinCheck_A2_Test (folder name != its id Coop_JoinCheck_A_Test, version "2.0")
and sets its own battleScrollSpeed (host 11, client 13, crash game 17); the host and the crash game also set `password`
SECRET and `useOpenGLShader` to an absolute path under the user's home folder. The expected version of each machine is
its own "OpenXcom Version:" startup log line, read before the log is padded.
Rows:
  desync  two machines (key 48848, dirs report_bundle_info_host / _client): raw.bring_up_lobby, drive_to_battlescape
     (set_seed SEED_MAP), each log padded with PAD_BYTES (> 256 KiB) of filler lines, the client-only `set_stat
     reactions` poke of H2 and the host's real-UI kneel of H (test_desync_notice's poke / kneel; H / H2 = the first two
     live seat-0 player units), then wait <= W_ZIP s for one new zip in each machine's desync-reports.
     desync-client FIX / desync-host FIX: that machine's desync-info.json holds INFO (below) with its own option value.
     desync-log_tail GUARD: each zip's openxcom.log is exactly the 262144-byte tail and holds no "Active mods:" line
     (the issue's condition: the log alone cannot name the mods).
  crash   one game (dir report_bundle_info_crash): test_crash_reporter's planted crash-pending.json marker, boot to the
     prompt, BUNDLE, wait <= W_ZIP s for the crash-reports zip. crash-info FIX: crash-info.json holds INFO.
  no_crash GUARD: no new crash_*.log in this lane's crash folder over the whole run (read after the shutdowns).
INFO: build.version == the machine's startup version; mods holds {"id": "xcom1"} and {"id": "Coop_JoinCheck_A_Test",
"version": "2.0"} as objects; options.battleScrollSpeed == the machine's value and options.psiStrengthEval == false
(the display option behind #251); no `password` option and SECRET nowhere in the json; no key binding (`keyOk`,
`keyBattleKneel`); where set, options.useOpenGLShader == the shader's file name only; the build / mods / options
blocks hold neither the home folder path nor the planted shader folder (either slash form).
A build without the info fails desync-client, desync-host and crash-info; desync-log_tail and no_crash pass on it.
EVIDENCE per row; a failed cell prints its checks. One run in the foreground, no skip path; exit 0 iff every cell
passes, else 2.
"""
import json
import os
import re
import sys
import time
import zipfile
from types import SimpleNamespace
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness  # noqa: E402
import session  # noqa: E402
from harness import GameClient, make_user_dir  # noqa: E402
import repro_atom_walk as raw  # noqa: E402
import test_crash_reporter as tcr  # noqa: E402
import test_desync_notice as tdn  # noqa: E402

KEY, TAG = "48848", "report_bundle_info"
SEED_MAP = 1                                   # test_desync_notice's map (its poke / kneel are proven there)
MOD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mods", "Coop_JoinCheck_A2_Test")
MOD_ID, MOD_VERSION = "Coop_JoinCheck_A_Test", "2.0"
SCROLL = {"host": 11, "client": 13, "crash": 17}  # battleScrollSpeed per machine (default 8)
SECRET = "bundle-info-secret-7f3a"
HOME = os.path.expanduser("~")
SHADER_DIR = os.path.join(HOME, "oxc-bundle-info-shaders")   # never created: the option only has to hold the path
SHADER = os.path.join(SHADER_DIR, "Bundle.OpenGL.shader")
PAD_BYTES = 320 * 1024                         # > the desync bundle's 256 KiB log tail
TAIL_BYTES = 256 * 1024
POLL, W_ZIP = 0.25, 30.0
VERSION_RE = re.compile(r"OpenXcom Version: (.+)$")


def short(e, n=400):
    return ("%s: %s" % (type(e).__name__, e))[:n]


def js(v):
    return json.dumps(v, sort_keys=True, default=str)


def options_for(who):
    o = {"battleScrollSpeed": SCROLL[who]}
    if who in ("host", "crash"):
        o.update({"password": SECRET, "useOpenGLShader": "'%s'" % SHADER.replace("\\", "/")})
    return o


def log_path(d):
    return os.path.join(d, "openxcom.log")


def startup_version(d):
    """the 'OpenXcom Version:' startup line of this session's log, or None"""
    try:
        with open(log_path(d), encoding="utf-8", errors="replace") as f:
            for ln in f:
                m = VERSION_RE.search(ln.rstrip("\r\n"))
                if m:
                    return m.group(1).strip()
    except OSError:
        pass
    return None


def pad_log(d):
    """append PAD_BYTES of filler lines in one write (the game appends per line with shared access)"""
    line = "[00-00-0000_00-00-00.000]\t[DEBUG]\t[bundle-info-pad] %s\n" % ("x" * 100)
    blob = (line * (PAD_BYTES // len(line) + 1)).encode("ascii")
    with open(log_path(d), "ab") as f:
        f.write(blob)
    return os.path.getsize(log_path(d))


def read_zip(p, info_name):
    z = {"path": p}
    try:
        with zipfile.ZipFile(p) as zf:
            z["members"] = {i.filename: i.file_size for i in zf.infolist()}
            if info_name in z["members"]:
                z["raw"] = zf.read(info_name).decode("utf-8", errors="replace")
                z["info"] = json.loads(z["raw"])
            if "openxcom.log" in z["members"]:
                z["log"] = zf.read("openxcom.log")
    except Exception as e:
        z["error"] = short(e, 200)
    return z


def forbidden_paths():
    out = set()
    for p in (HOME, SHADER_DIR):
        out.update({p, p.replace("\\", "/"), p.replace("\\", "\\\\")})
    return sorted(out)


def info_checks(z, version, scroll, shader):
    """INFO on one zip -> (ok, evidence)"""
    info = z.get("info") or {}
    build, mods, opts = info.get("build"), info.get("mods"), info.get("options")
    mods_l = mods if isinstance(mods, list) else []
    opts_d = opts if isinstance(opts, dict) else {}
    blocks = js({"build": build, "mods": mods, "options": opts})
    chk = {
        "zip read": "error" not in z and bool(info),
        "build.version": isinstance(build, dict) and build.get("version") == version and bool(version),
        "mods xcom1": any(isinstance(m, dict) and m.get("id") == "xcom1" for m in mods_l),
        "mods test mod": any(isinstance(m, dict) and m.get("id") == MOD_ID and m.get("version") == MOD_VERSION for m in mods_l),
        "options.battleScrollSpeed": opts_d.get("battleScrollSpeed") == scroll,
        "options.psiStrengthEval": opts_d.get("psiStrengthEval") is False,
        "no password": "password" not in opts_d and SECRET not in (z.get("raw") or ""),
        "no key bindings": not any(k in opts_d for k in ("keyOk", "keyBattleKneel")),
        "shader file name only": (not shader) or opts_d.get("useOpenGLShader") == os.path.basename(SHADER),
        "no home / shader folder": not any(p in blocks for p in forbidden_paths()),
    }
    ev = {"failed": [k for k, v in chk.items() if not v], "want version": version, "build": build,
          "mods": mods, "options count": len(opts_d), "options picked": {k: opts_d.get(k) for k in (
              "battleScrollSpeed", "psiStrengthEval", "useOpenGLShader", "language", "CoopTurnMode")},
          "info keys": sorted(info.keys()), "members": z.get("members"), "error": z.get("error")}
    return all(chk.values()), ev


def cell(results, cid, kind, label, ok, ev):
    print("%s %s %s: %s%s" % ("PASS" if ok else "FAIL", cid, kind, label, "" if ok else "  (seen: %s)" % js(ev)[:1500]),
          flush=True)
    results[cid] = bool(ok)


def new_desync_zips(d, before):
    return sorted(os.path.join(d, "desync-reports", n) for n in tdn.listing(SimpleNamespace(user_dir=d))
                  if n not in before and n.endswith(".zip"))


def row_desync(results, walls):
    t0, cells = time.time(), ("desync-client", "desync-host", "desync-log_tail")
    x = SimpleNamespace(host=None, client=None)
    try:
        x.host = GameClient("host", 1, make_user_dir(TAG + "_host", mods=[MOD], options=options_for("host")))
        x.client = GameClient("client", 2, make_user_dir(TAG + "_client", mods=[MOD], options=options_for("client")))
        raw.bring_up_lobby(x.host, x.client, KEY)
        session.drive_to_battlescape(x.host, x.client, {}, seat_count=2,
                                     pre_ok=lambda gc: gc.ok({"cmd": "set_seed", "seed": SEED_MAP}))
        walls["desync boot"] = round(time.time() - t0, 1)
        hs = session.battle_state(x.host)
        seat0 = sorted(u["id"] for u in hs.get("units") or []
                       if u.get("faction") == 0 and not u.get("isOut") and u.get("coop") == 0)
        if len(seat0) < 2:
            raise tdn.Stop("not reached: fewer than two live seat-0 player units (%s)" % seat0)
        h_uid, h2_uid = seat0[0], seat0[1]
        ver = {gc.name: startup_version(gc.user_dir) for gc in (x.host, x.client)}
        before = {gc.name: tdn.listing(gc) for gc in (x.host, x.client)}
        pad = {gc.name: pad_log(gc.user_dir) for gc in (x.host, x.client)}
        pev = tdn.poke(x, h2_uid)
        _s0, kev = tdn.kneel(x, h_uid)
        zs = {}
        tz = time.time()
        while time.time() - tz < W_ZIP:
            zs = {gc.name: new_desync_zips(gc.user_dir, before[gc.name]) for gc in (x.host, x.client)}
            if all(zs.values()):
                break
            time.sleep(POLL)
        walls["desync zips"] = round(time.time() - tz, 1)
        print("EVIDENCE desync: %s" % js({"H": h_uid, "H2": h2_uid, "startup version": ver, "log bytes after pad": pad,
                                          "poke": {k: pev.get(k) for k in ("set_stat", "diff")}, "kneel": kev,
                                          "zips": zs, "zips s": walls["desync zips"]}), flush=True)
        read = {n: (read_zip(v[0], "desync-info.json") if len(v) == 1 else {"error": "zips %s" % v}) for n, v in zs.items()}
        for n in ("client", "host"):
            ok, ev = info_checks(read[n], ver[n], SCROLL[n], n == "host")
            cell(results, "desync-" + n, "FIX", "the %s's desync-info.json carries build.version, the mod list (id + "
                 "version), its options (battleScrollSpeed %d), none of the excluded values" % (n, SCROLL[n]), ok, ev)
        tails = {n: {"log bytes": len(z.get("log") or b""), "Active mods line": b"Active mods:" in (z.get("log") or b""),
                     "version line": b"OpenXcom Version:" in (z.get("log") or b"")} for n, z in read.items()}
        cell(results, "desync-log_tail", "GUARD", "each zip's openxcom.log is the %d-byte tail without the startup lines"
             % TAIL_BYTES, all(t["log bytes"] == TAIL_BYTES and not t["Active mods line"] and not t["version line"]
                               for t in tails.values()), tails)
    except Exception as e:  # a WAIT or construction miss: every cell not judged FAILs
        print("CAPTURE desync: %s" % js({"error": short(e, 800), "host": tdn.listing(x.host) if x.host else None,
                                         "client": tdn.listing(x.client) if x.client else None}), flush=True)
        for c in cells:
            if c not in results:
                cell(results, c, "-", "not reached", False, {"error": short(e, 300)})
    finally:
        for gc in (x.client, x.host):
            if gc is not None and gc.proc is not None:
                try:
                    gc.shutdown()
                except Exception as e:
                    print("FAIL shutdown (%s): %s" % (gc.name, short(e, 300)), flush=True)
    walls["desync"] = round(time.time() - t0, 1)


def row_crash(results, walls):
    t0, g = time.time(), None
    try:
        d = make_user_dir(TAG + "_crash", mods=[MOD], options=options_for("crash"))
        tcr.plant_marker(d, tcr.MARKER_TS, tcr.MARKER_EXC)
        g = GameClient("crash", None, d)
        g.spawn()
        g.connect(timeout=tcr.W_BOOT)
        which, seq = tcr.settle(g)
        if which != "prompt":
            raise RuntimeError("not reached: the crash prompt (settled %s, tops %s)" % (which, seq))
        ver = startup_version(d)
        pe = tcr.press(g, "BUNDLE", tcr.PROMPT)
        tz = time.time()
        while time.time() - tz < W_ZIP and not tcr.zips(d):
            time.sleep(POLL)
        zs = tcr.zips(d)
        walls["crash zip"] = round(time.time() - tz, 1)
        print("EVIDENCE crash: %s" % js({"startup version": ver, "press": pe, "zips": zs}), flush=True)
        z = read_zip(zs[0], "crash-info.json") if len(zs) == 1 else {"error": "zips %s" % zs}
        ok, ev = info_checks(z, ver, SCROLL["crash"], True)
        cell(results, "crash-info", "FIX", "crash-info.json carries build.version, the mod list (id + version), the "
             "options (battleScrollSpeed %d), none of the excluded values" % SCROLL["crash"], ok, ev)
    except Exception as e:
        print("CAPTURE crash: %s" % js({"error": short(e, 800)}), flush=True)
        if "crash-info" not in results:
            cell(results, "crash-info", "-", "not reached", False, {"error": short(e, 300)})
    finally:
        if g is not None and g.proc is not None:
            try:
                g.shutdown()
            except Exception as e:
                print("FAIL shutdown (crash): %s" % short(e, 300), flush=True)
    walls["crash"] = round(time.time() - t0, 1)


def main():
    t0, results, walls, cr0 = time.time(), {}, {}, session._crash_log_snapshot()
    print("[test_report_bundle_info] slot %d, exe %s" % (harness.HARNESS_SLOT, harness.EXE), flush=True)
    row_desync(results, walls)
    row_crash(results, walls)
    new = sorted(session._crash_log_snapshot() - cr0)
    cell(results, "no_crash", "GUARD", "no new crash_*.log in this lane's crash folder over the run", not new, {"crash": new})
    failed = [c for c, ok in results.items() if not ok]
    print("\ntest_report_bundle_info: %d/%d cells passed (fail=%s) walls %s in %.1fs" % (
        len(results) - len(failed), len(results), failed, js(walls), time.time() - t0), flush=True)
    return 2 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
