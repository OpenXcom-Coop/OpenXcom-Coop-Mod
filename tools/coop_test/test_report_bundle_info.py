"""test_report_bundle_info.py: every desync and crash report bundle carries the same header (schema, report, generated,
build, active mods with id + version, the player's option values, the session: role, seat, players, who is connected, the
game's number, mode, screen, mission, turn)
however large openxcom.log has grown (issue #251: a desync bundle whose log member was the last 256 KiB held no startup
lines, so the reporter's mods and options were unknown), keeps its report-specific fields in one object ("desync" or
"crash"), and leaves no home-folder path, account name or non-loopback IP address in any text member or in the
notice's GitHub issue link (reports are posted publicly). A crash report is bundled on the next launch, so it must
carry the crashed session's own log and the values that session ran with, not the next launch's.
Every machine loads the test mod Coop_JoinCheck_A2_Test (folder name != its id Coop_JoinCheck_A_Test, version "2.0")
and sets its own battleScrollSpeed (host 11, client 13); the host also sets `password` SECRET and `useOpenGLShader` to
an absolute path under the user's home folder. The expected version of each machine is its own "OpenXcom Version:"
startup log line, read before the log is padded. PROBE is one log line holding a Windows, macOS and Linux home path of
another account (PROBE_USER, the Windows one under "OneDrive - PROBE_ORG"), this account's home path in both slash
forms, a public IP with a port, a LAN IP, a loopback address with a port and a 4-part version.
Rows:
  desync  two machines (key 48848, dirs report_bundle_info_h\u00f3st, whose accent the log and zip paths carry, and _client): raw.bring_up_lobby, drive_to_battlescape
     (set_seed SEED_MAP), each log padded with PAD_BYTES (> 256 KiB) of filler lines and then PROBE, the client-only
     `set_stat reactions` poke of H2 and the host's real-UI kneel of H (test_desync_notice's poke / kneel; H / H2 = the
     first two live seat-0 player units), then wait <= W_ZIP s for one new zip in each machine's desync-reports.
     desync-client FIX / desync-host FIX: that machine's desync-info.json holds INFO (below) with its own option value.
     desync-scrub FIX: SCRUB on both zips; the host's desync.peerBundlePath starts "<home>" and ends with the client
     zip's file name.
     desync-notice FIX: each machine's report window (report_state, polled <= W_NOTICE s) is up and its githubUrl's
     decoded query names that machine's zip file name and holds neither home path form nor the account name.
     desync-log_tail GUARD: each zip's openxcom.log is the 262144-byte tail (within TAIL_SLACK bytes: the scrub
     shortens paths and addresses) and holds no "Active mods:" or "OpenXcom Version:" line (the issue's condition).
     desync-session FIX: each machine's session: role = that machine ("host" / "client"), seat 0 / 1, players 2,
     connected [0, 1], game = the host's session number (session_seats) in 8 hex digits, mode MODE, mission = the
     host's battle_state missionType (not empty), turn = the host's battle_state turn, screen not empty.
  crash   the desync row's host crashes in its battle: its top state, missionType and turn are read, CRASHED_LINE is
     appended to its log, test_crash_reporter's crash-pending.json marker is planted in its folder (the dump plus the
     marker CrossPlatform::crashDump writes), the game is killed and the client shut down. Its options.cfg then gets
     battleScrollSpeed NEXT_SCROLL, the folder boots again to the crash report window, wait <= W_ZIP s for the zip.
     crash-info FIX: crash-info.json holds INFO with the crashed session's values (battleScrollSpeed 11, not
     NEXT_SCROLL).
     crash-log FIX: the zip's openxcom.log is the crashed session's: it holds CRASHED_LINE and no "previous crash
     detected" line (only the next launch writes it).
     crash-context FIX: crash.contextFrom "crashed session"; session role "host", mode MODE, screen / mission / turn =
     the values read before the kill.
     crash-scrub FIX: SCRUB on the zip (the probe line is the one padded into the crashed session's log); crash.dump
     and crash.log start "<home>".
     crash-notice FIX: as desync-notice, for the crash report window.
  parity FIX: desync-info.json (both machines) and crash-info.json have the top-level keys COMMON plus their own report
     object only ("desync" / "crash"), schema 2, report "desync" / "crash", generated "YYYY-MM-DD HH:MM:SS", the same
     build keys, the same option ids and the session keys SESSION_FIELDS; the desync object holds bucket, expect, got,
     seq, kind, role; the crash object holds source, timestamp, exception, crash_version, dump, log, contextFrom.
  no_crash GUARD: no new crash_*.log in this lane's crash folder over the whole run (read after the shutdowns).
INFO: build.version == the machine's startup version; mods holds {"id": "xcom1"} and {"id": "Coop_JoinCheck_A_Test",
"version": "2.0"} as objects; options.battleScrollSpeed == the machine's value and options.psiStrengthEval == false
(the display option behind #251); no `password` option and SECRET nowhere in the json; no key binding (`keyOk`,
`keyBattleKneel`); where set, options.useOpenGLShader == the shader's file name only; the build / mods / options
blocks hold neither the home folder path nor the planted shader folder (either slash form).
SCRUB: every member but crash.dmp, case-insensitive: no home path form, no account name, no PROBE_USER, no
PROBE_ORG, no PUBLIC_IP, no LAN_IP; and PROBE's line now holds "<home>", "OneDrive - <org>", "<ip>:5000", "<lan-ip>",
"127.0.0.1:65000" and "v1.2.3.4" (loopback and versions stay).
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
from urllib.parse import parse_qs, urlsplit
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness  # noqa: E402
import session  # noqa: E402
from harness import GameClient, make_user_dir  # noqa: E402
import repro_atom_walk as raw  # noqa: E402
import test_crash_reporter as tcr  # noqa: E402
import test_desync_notice as tdn  # noqa: E402

SILENT_SKIP = "counts players, votes or messages and expects the numbers of two players"

KEY, TAG = "48848", "report_bundle_info"
SEED_MAP = 1                                   # test_desync_notice's map (its poke / kneel are proven there)
MOD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mods", "Coop_JoinCheck_A2_Test")
MOD_ID, MOD_VERSION = "Coop_JoinCheck_A_Test", "2.0"
SCROLL = {"host": 11, "client": 13}            # battleScrollSpeed per machine (default 8)
NEXT_SCROLL = 19                               # the crashed folder's options.cfg value at the next launch
MODE = "custom battle"                         # raw.bring_up_lobby + drive_to_battlescape: a co-op custom battle
CRASHED_LINE = "[00-00-0000_00-00-00.000]\t[INFO]\t[bundle-info-crashed-session] written before the crash\n"
SECRET = "bundle-info-secret-7f3a"
HOME = os.path.expanduser("~")
# the account name in the short form of Windows, when the folder of the test games is written with it ("RUNNER~1"), or ""
SHORT_USER = (re.findall(r"[\\/]users[\\/]+([^\\/]+~\d+)[\\/]", harness.TEMP_ROOT, re.IGNORECASE) or [""])[0]
USER = os.environ.get("USERNAME") or os.environ.get("USER") or ""
SHADER_DIR = os.path.join(HOME, "oxc-bundle-info-shaders")   # never created: the option only has to hold the path
SHADER = os.path.join(SHADER_DIR, "Bundle.OpenGL.shader")
PAD_BYTES = 320 * 1024                         # > the desync bundle's 256 KiB log tail
TAIL_BYTES, TAIL_SLACK = 256 * 1024, 2048
POLL, W_ZIP, W_NOTICE = 0.25, 30.0, 15.0
VERSION_RE = re.compile(r"OpenXcom Version: (.+)$")
GENERATED_RE = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")
PROBE_USER, PROBE_ORG = "probeuser", "Probe Org"
PUBLIC_IP, LAN_IP = "203.0.113.7", "192.168.1.20"
# home folders with an apostrophe in the name, those that Windows names in its short form and those of a Linux whose /home
# is a link to /var/home: (label, the path as the log has it, what the report must hold). Each stands in PROBE as
# label|path|. A quote that closes a quoted path is not part of the name, and a folder that only looks like a home folder
# stays.
HOMES = (
    ("apostrophe", "C:\\Users\\Pat.O'%s\\Documents" % PROBE_USER, "<home>\\Documents"),
    ("apostrophe-end", "C:\\Users\\%s'\\Documents" % PROBE_USER, "<home>\\Documents"),
    ("apostrophe-last", "C:/Users/Pat.O'%s" % PROBE_USER, "<home>"),
    ("apostrophe-org", "C:\\Users\\%s\\OneDrive - O'%s\\x" % (PROBE_USER, PROBE_ORG), "<home>\\OneDrive - <org>\\x"),
    ("quoted", "'C:\\Users\\%s' and 'D:\\games\\x'" % PROBE_USER, "'<home>' and 'D:\\games\\x'"),
    ("short-name", "C:\\Users\\%s~1\\AppData\\x" % PROBE_USER[:6].upper(), "<home>\\AppData\\x"),
    ("short-name-slash", "c:/users/%s~1/AppData/x" % PROBE_USER[:6].upper(), "<home>/AppData/x"),
    ("var-home", "/var/home/%s/.local/x" % PROBE_USER, "<home>/.local/x"),
    ("var-other", "/var/homework/x /srv/var/x", "/var/homework/x /srv/var/x"),
)
PROBE = ("[00-00-0000_00-00-00.000]\t[INFO]\t[bundle-info-probe] win C:\\Users\\%s\\OneDrive - %s\\Documents\\x.sav "
         "mac /Users/%s/x linux /home/%s/x own %s own2 %s peer remote=%s:5000 lan %s loopback 127.0.0.1:65000 "
         "mod v1.2.3.4 %s\n" % (PROBE_USER, PROBE_ORG, PROBE_USER, PROBE_USER, os.path.join(HOME, "probe.sav"),
                                HOME.replace("\\", "/").upper() + "/probe2.sav", PUBLIC_IP, LAN_IP,
                                " ".join("%s|%s|" % (k, raw) for k, raw, _ in HOMES)))
PROBE_KEEPS = ("<home>", "OneDrive - <org>", "<ip>:5000", "<lan-ip>", "127.0.0.1:65000", "v1.2.3.4")
COMMON = {"schema", "report", "generated", "build", "mods", "options", "session"}
SESSION_FIELDS = {"role", "seat", "players", "connected", "game", "mode", "screen", "mission", "turn"}
DESYNC_FIELDS = {"bucket", "expect", "got", "seq", "kind", "role"}
CRASH_FIELDS = {"source", "timestamp", "exception", "crash_version", "dump", "log", "contextFrom"}


def short(e, n=400):
    return ("%s: %s" % (type(e).__name__, e))[:n]


def js(v):
    return json.dumps(v, sort_keys=True, default=str)


def options_for(who):
    o = {"battleScrollSpeed": SCROLL[who]}
    if who == "host":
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


def append_log(d, blob):
    """one write at the end of the log (the game appends per line with shared access)"""
    with open(log_path(d), "ab") as f:
        f.write(blob)
    return os.path.getsize(log_path(d))


def pad_log(d):
    """PAD_BYTES of filler lines, then PROBE"""
    line = "[00-00-0000_00-00-00.000]\t[DEBUG]\t[bundle-info-pad] %s\n" % ("x" * 100)
    return append_log(d, (line * (PAD_BYTES // len(line) + 1) + PROBE).encode("utf-8"))


def read_zip(p, info_name):
    z = {"path": p}
    try:
        with zipfile.ZipFile(p) as zf:
            z["members"] = {i.filename: i.file_size for i in zf.infolist()}
            z["texts"] = {n: zf.read(n).decode("utf-8", errors="replace") for n in z["members"] if n != "crash.dmp"}
            if info_name in z["members"]:
                z["raw"] = z["texts"][info_name]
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


def home_leaks(text):
    """the home path forms and the account name found in text (case-insensitive)"""
    low = (text or "").lower()
    forms = {HOME.lower(), HOME.replace("\\", "/").lower(), HOME.replace("\\", "\\\\").lower()}
    out = [f for f in sorted(forms) if f in low]
    if len(USER) >= 3 and USER.lower() in low:
        out.append("account name")
    if SHORT_USER and SHORT_USER.lower() in low:
        out.append("short account name")
    return out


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


def scrub_checks(z, paths):
    """SCRUB on one zip; paths = {label: a path field of its info json that must start '<home>'} -> (ok, evidence)"""
    texts = z.get("texts") or {}
    leaks = {}
    for n, t in texts.items():
        low = t.lower()
        found = home_leaks(t) + [w for w in (PROBE_USER, PROBE_ORG.lower(), PUBLIC_IP, LAN_IP) if w in low]
        if found:
            leaks[n] = found
    probe = [ln for ln in (texts.get("openxcom.log") or "").splitlines() if "[bundle-info-probe]" in ln]
    chk = {"zip read": "error" not in z and bool(texts), "no leak in any text member": not leaks,
           "probe line in the log": len(probe) == 1,
           "probe keeps": bool(probe) and all(k in probe[0] for k in PROBE_KEEPS)}
    for name, _, want in HOMES:
        chk["probe %s reads %s" % (name, want)] = bool(probe) and "%s|%s|" % (name, want) in probe[0]
    for label, v in paths.items():
        chk["%s starts %s" % (label, harness.REPORT_TEMP_ROOT)] = \
            isinstance(v, str) and v.startswith(harness.REPORT_TEMP_ROOT)
    ev = {"failed": [k for k, v in chk.items() if not v], "leaks": leaks, "probe": probe[:1],
          "paths": paths, "members": z.get("members"), "error": z.get("error")}
    return all(chk.values()), ev


def wait_notice(g, zip_path):
    """report_state until the report window on top names zip_path's file (<= W_NOTICE s) -> {live, zipPath, reportUrl}"""
    name, d, tz = os.path.basename(zip_path or ""), {}, time.time()
    while time.time() - tz < W_NOTICE:
        w = tcr.q(g, {"cmd": "report_state"}).get("window") or {}
        d = {"live": bool(w), "zipPath": w.get("zipPath"), "reportUrl": w.get("githubUrl")}
        if d.get("live") is True and name and os.path.basename(d.get("zipPath") or "") == name:
            break
        time.sleep(POLL)
    return d


def url_checks(d, zip_path):
    """the notice's reportUrl -> (ok, evidence)"""
    url = d.get("reportUrl") or ""
    qs = parse_qs(urlsplit(url).query)
    text = "\n".join(v for vals in qs.values() for v in vals)
    name = os.path.basename(zip_path or "")
    chk = {"notice live on this zip": d.get("live") is True and bool(name)
           and os.path.basename(d.get("zipPath") or "") == name,
           "url has title and body": bool(qs.get("title")) and bool(qs.get("body")),
           "body names the zip file": bool(name) and name in "".join(qs.get("body") or []),
           "no home path or account name": not home_leaks(text)}
    ev = {"failed": [k for k, v in chk.items() if not v], "zip": name, "leaks": home_leaks(text),
          "body": "".join(qs.get("body") or [])[:600], "live": d.get("live"), "zipPath": d.get("zipPath"),
          "error": d.get("error")}
    return all(chk.values()), ev


def parity_checks(dinfos, cinfo):
    """parity over the desync infos (machine -> info) and the crash info -> (ok, evidence)"""
    def keys(v):
        return set(v) if isinstance(v, dict) else set()
    chk = {}
    for n, di in dinfos.items():
        chk[n + " keys"] = keys(di) == COMMON | {"desync"}
        chk[n + " schema / report"] = di.get("schema") == 2 and di.get("report") == "desync"
        chk[n + " generated"] = bool(GENERATED_RE.match(str(di.get("generated"))))
        chk[n + " desync object"] = keys(di.get("desync")) >= DESYNC_FIELDS
        chk[n + " build keys"] = bool(keys(di.get("build"))) and keys(di.get("build")) == keys(cinfo.get("build"))
        chk[n + " option ids"] = bool(keys(di.get("options"))) and keys(di.get("options")) == keys(cinfo.get("options"))
        chk[n + " session keys"] = keys(di.get("session")) == SESSION_FIELDS
    chk["crash session keys"] = keys(cinfo.get("session")) == SESSION_FIELDS
    chk["crash keys"] = keys(cinfo) == COMMON | {"crash"}
    chk["crash schema / report"] = cinfo.get("schema") == 2 and cinfo.get("report") == "crash"
    chk["crash generated"] = bool(GENERATED_RE.match(str(cinfo.get("generated"))))
    chk["crash object"] = keys(cinfo.get("crash")) >= CRASH_FIELDS
    ev = {"failed": [k for k, v in chk.items() if not v],
          "desync keys": {n: sorted(keys(di)) for n, di in dinfos.items()}, "crash keys": sorted(keys(cinfo)),
          "desync objects": {n: sorted(keys(di.get("desync"))) for n, di in dinfos.items()},
          "crash object": sorted(keys(cinfo.get("crash"))),
          "sessions": {**{n: di.get("session") for n, di in dinfos.items()}, "crash": cinfo.get("session")},
          "generated": {**{n: di.get("generated") for n, di in dinfos.items()}, "crash": cinfo.get("generated")}}
    return bool(dinfos) and bool(cinfo) and all(chk.values()), ev


def session_checks(ses, want):
    """one info's session against the wanted values (a value None = only 'not empty') -> (ok, evidence)"""
    ses = ses if isinstance(ses, dict) else {}
    chk = {}
    for k, v in want.items():
        chk[k] = ses.get(k) not in (None, "", "unknown") if v is None else ses.get(k) == v
    return all(chk.values()), {"failed": [k for k, v in chk.items() if not v], "session": ses, "want": want}


def cell(results, cid, kind, label, ok, ev):
    print("%s %s %s: %s%s" % ("PASS" if ok else "FAIL", cid, kind, label, "" if ok else "  (seen: %s)" % js(ev)[:1500]),
          flush=True)
    results[cid] = bool(ok)


def new_desync_zips(d, before):
    return sorted(os.path.join(d, "desync-reports", n) for n in tdn.listing(SimpleNamespace(user_dir=d))
                  if n not in before and n.endswith(".zip"))


def row_desync(results, walls, infos, x):
    """x.host / x.client stay running for the crash row; main shuts them down"""
    t0 = time.time()
    cells = ("desync-client", "desync-host", "desync-scrub", "desync-notice", "desync-log_tail", "desync-session")
    try:
        x.host = GameClient("host", 1, make_user_dir(TAG + "_h\u00f3st", mods=[MOD], options=options_for("host")))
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
            infos[n] = read[n].get("info") or {}
            ok, ev = info_checks(read[n], ver[n], SCROLL[n], n == "host")
            cell(results, "desync-" + n, "FIX", "the %s's desync-info.json carries build.version, the mod list (id + "
                 "version), its options (battleScrollSpeed %d), none of the excluded values" % (n, SCROLL[n]), ok, ev)
        peer = (infos["host"].get("desync") or {}).get("peerBundlePath")
        scr = {n: scrub_checks(read[n], {"desync.peerBundlePath": peer} if n == "host" else {}) for n in ("client", "host")}
        cz_name = os.path.basename(zs["client"][0]) if len(zs.get("client") or []) == 1 else None
        peer_ok = isinstance(peer, str) and bool(cz_name) and peer.replace("\\", "/").endswith("/" + cz_name)
        cell(results, "desync-scrub", "FIX", "no home path, account name, probe user / org or non-loopback IP in any "
             "member of either zip; the probe line keeps its markers; peerBundlePath '<home>...' ends with the client "
             "zip's name", all(ok for ok, _ in scr.values()) and peer_ok,
             {**{n: ev for n, (_, ev) in scr.items()}, "peerBundlePath": peer, "client zip": cz_name})
        tn = time.time()
        urls = {gc.name: url_checks(wait_notice(gc, (zs.get(gc.name) or [None])[0]), (zs.get(gc.name) or [None])[0])
                for gc in (x.client, x.host)}
        walls["desync notices"] = round(time.time() - tn, 1)
        cell(results, "desync-notice", "FIX", "each machine's notice link names its zip file and holds no home path or "
             "account name", all(ok for ok, _ in urls.values()), {n: ev for n, (_, ev) in urls.items()})
        tails = {n: {"log bytes": len(z.get("log") or b""), "Active mods line": b"Active mods:" in (z.get("log") or b""),
                     "version line": b"OpenXcom Version:" in (z.get("log") or b"")} for n, z in read.items()}
        cell(results, "desync-log_tail", "GUARD", "each zip's openxcom.log is the %d-byte tail (+- %d) without the "
             "startup lines" % (TAIL_BYTES, TAIL_SLACK),
             all(abs(t["log bytes"] - TAIL_BYTES) <= TAIL_SLACK and not t["Active mods line"] and not t["version line"]
                 for t in tails.values()), tails)
        hb = session.battle_state(x.host)
        game = x.host.ok({"cmd": "session_seats"})["sessionNumber"]
        ses = {n: session_checks(infos[n].get("session"), {"role": n, "seat": seat, "players": 2, "connected": [0, 1],
                                                             "game": "%08x" % game if game else None, "mode": MODE,
                                                             "mission": hb.get("missionType"), "turn": hb.get("turn"),
                                                             "screen": None})
               for n, seat in (("client", 1), ("host", 0))}
        cell(results, "desync-session", "FIX", "each machine's session names its role, its seat, how many players "
             "there are and who is connected, the game's number (the same on both), mode %r, the battle's mission "
             "and turn, and a screen" % MODE, bool(game) and bool(hb.get("missionType")) and all(ok for ok, _ in ses.values()),
             {**{n: ev for n, (_, ev) in ses.items()}, "host missionType": hb.get("missionType"), "host turn": hb.get("turn"), "game": game})
    except Exception as e:  # a WAIT or construction miss: every cell not judged FAILs
        print("CAPTURE desync: %s" % js({"error": short(e, 800), "host": tdn.listing(x.host) if x.host else None,
                                         "client": tdn.listing(x.client) if x.client else None}), flush=True)
        for c in cells:
            if c not in results:
                cell(results, c, "-", "not reached", False, {"error": short(e, 300)})
    walls["desync"] = round(time.time() - t0, 1)


def row_crash(results, walls, infos, x):
    """the desync row's host crashes in its battle; the next launch of its folder bundles the crash"""
    t0, g = time.time(), None
    cells = ("crash-info", "crash-log", "crash-context", "crash-scrub", "crash-notice")
    try:
        if x.host is None or x.host.proc is None or x.host.proc.poll() is not None:
            raise RuntimeError("not reached: the desync row left no running host")
        d = x.host.user_dir
        ver = startup_version(d)
        hb = session.battle_state(x.host)
        want = {"role": "host", "seat": 0, "players": 2, "connected": [0, 1], "mode": MODE, "screen": tcr.lw(x.host)[0], "mission": hb.get("missionType"),
                "turn": hb.get("turn")}
        append_log(d, CRASHED_LINE.encode("utf-8"))
        tcr.plant_marker(d, tcr.MARKER_TS, tcr.MARKER_EXC)
        x.host.kill()
        try:
            x.client.shutdown()
        except Exception as e:  # the peer just vanished; the client's exit code is not this row's question
            print("NOTE client shutdown after the host's kill: %s" % short(e, 300), flush=True)
        cfg = os.path.join(d, "options.cfg")
        with open(cfg, encoding="utf-8") as f:
            text = f.read()
        text, n = re.subn(r"(battleScrollSpeed:\s*)\d+", lambda m: m.group(1) + str(NEXT_SCROLL), text)
        if n != 1:
            raise RuntimeError("not reached: %d battleScrollSpeed keys in %s" % (n, cfg))
        with open(cfg, "w", encoding="utf-8") as f:
            f.write(text)
        walls["crash setup"] = round(time.time() - t0, 1)
        g = GameClient("crash", None, d)
        g.spawn()
        g.connect(timeout=tcr.W_BOOT)
        which, seq = tcr.settle(g)
        if which != "window":
            raise RuntimeError("not reached: the crash report window (settled %s, tops %s)" % (which, seq))
        pe = "the zip is written at launch"
        tz = time.time()
        while time.time() - tz < W_ZIP and not tcr.zips(d):
            time.sleep(POLL)
        zs = tcr.zips(d)
        walls["crash zip"] = round(time.time() - tz, 1)
        print("EVIDENCE crash: %s" % js({"startup version": ver, "want session": want, "press": pe, "zips": zs,
                                         "folder": sorted(os.listdir(d))}), flush=True)
        z = read_zip(zs[0], "crash-info.json") if len(zs) == 1 else {"error": "zips %s" % zs}
        infos["crash"] = z.get("info") or {}
        ok, ev = info_checks(z, ver, SCROLL["host"], True)
        cell(results, "crash-info", "FIX", "crash-info.json carries the crashed session's build.version, mod list (id "
             "+ version) and options (battleScrollSpeed %d, not the next launch's %d), none of the excluded values"
             % (SCROLL["host"], NEXT_SCROLL), ok, ev)
        log = (z.get("texts") or {}).get("openxcom.log") or ""
        lc = {"crashed line": "[bundle-info-crashed-session]" in log, "next launch line": tcr.NEXT_LAUNCH_LINE in log,
              "log bytes": len(log)}
        cell(results, "crash-log", "FIX", "the zip's openxcom.log is the crashed session's (its last line before the "
             "crash, no %r line)" % tcr.NEXT_LAUNCH_LINE, lc["crashed line"] and not lc["next launch line"], lc)
        crash = infos["crash"].get("crash") or {}
        ok, ev = session_checks(infos["crash"].get("session"), want)
        ev["contextFrom"] = crash.get("contextFrom")
        cell(results, "crash-context", "FIX", "crash.contextFrom 'crashed session' and the session the game crashed in "
             "(host, %r, its screen, mission and turn)" % MODE, ok and crash.get("contextFrom") == "crashed session", ev)
        ok, ev = scrub_checks(z, {"crash.dump": crash.get("dump"), "crash.log": crash.get("log")})
        cell(results, "crash-scrub", "FIX", "no home path, account name, probe user / org or non-loopback IP in any "
             "member but crash.dmp; the probe line keeps its markers; crash.dump / crash.log start '<home>'", ok, ev)
        zp = zs[0] if len(zs) == 1 else None
        ok, ev = url_checks(wait_notice(g, zp), zp)
        cell(results, "crash-notice", "FIX", "the crash notice link names the zip file and holds no home path or "
             "account name", ok, ev)
    except Exception as e:
        print("CAPTURE crash: %s" % js({"error": short(e, 800)}), flush=True)
        for c in cells:
            if c not in results:
                cell(results, c, "-", "not reached", False, {"error": short(e, 300)})
    finally:
        if g is not None and g.proc is not None:
            try:
                g.shutdown()
            except Exception as e:
                print("FAIL shutdown (crash): %s" % short(e, 300), flush=True)
    walls["crash"] = round(time.time() - t0, 1)


def main():
    t0, results, walls, infos, cr0 = time.time(), {}, {}, {}, session._crash_log_snapshot()
    print("[test_report_bundle_info] slot %d, exe %s" % (harness.HARNESS_SLOT, harness.EXE), flush=True)
    x = SimpleNamespace(host=None, client=None)
    try:
        row_desync(results, walls, infos, x)
        row_crash(results, walls, infos, x)
    finally:
        for gc in (x.client, x.host):
            if gc is not None and gc.proc is not None:
                try:
                    gc.shutdown()
                except Exception as e:
                    print("FAIL shutdown (%s): %s" % (gc.name, short(e, 300)), flush=True)
    ok, ev = parity_checks({n: infos[n] for n in ("client", "host") if infos.get(n)}, infos.get("crash") or {})
    cell(results, "parity", "FIX", "desync-info.json and crash-info.json share the header %s and differ only in their "
         "own report object" % sorted(COMMON), ok, ev)
    new = sorted(session._crash_log_snapshot() - cr0)
    cell(results, "no_crash", "GUARD", "no new crash_*.log in this lane's crash folder over the run", not new, {"crash": new})
    failed = [c for c, ok in results.items() if not ok]
    print("\ntest_report_bundle_info: %d/%d cells passed (fail=%s) walls %s in %.1fs" % (
        len(results) - len(failed), len(results), failed, js(walls), time.time() - t0), flush=True)
    return 2 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
