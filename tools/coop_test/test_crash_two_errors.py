"""test_crash_two_errors.py: a run that survives an error and is ended by a later one keeps the files of both, and both
go into its crash report.

The crash handler sees every serious error before the code that may handle it, and dumps the first one of a run. When
that one is handled (the C++ runtime turns the memory error of a type check on a freed object into an ordinary C++ error)
the game runs on, and the error that ends it later used to get a log and no dump. The crash report then held the first
error only. raise_error (TestServer.cpp) raises real errors: {kind: handled} is the one the game survives, every other
kind ends the process.

On disk (harness.CRASH_DIR), one game per row:
  SURVIVED     handled, then a normal exit: one pair. The next start offers it as before: a report with one pair.
  SINGLE       memory alone: one pair, and a report with one pair.
  MEMORY       handled, handled, memory (main thread): three logs, two dumps (the first error's and the ending one's),
               the ending log names the first dump. Next start, Always send: ONE report, both pairs in it, uploaded as
               it is; the start after it offers nothing.
  DIVIDE       handled, divide (the last-chance filter, which writes the crash marker): the same two pairs and no third
               dump. Next start, Ask: one window, both pairs in its zip, SEND ONCE sends that zip; then nothing.
  TWICE        two threads fail at the same moment: two whole dumps, no third one, ONE report with both.
  NOEXCEPT, TERMINATE, THREAD, CPP, CPP_THREAD, ABORT, PURE_CALL, HEAP, STACK
               handled, then the error of that kind: two dumps, and the ending log names the first one.
  REPEATED     an error that comes back in every frame (step, then step_memory) and a normal exit: three logs of each
               error, one dump, the game answers all the time, its own log counts the errors (1, 10, 100). The next start
               sends one report with that log in it.
  REPEATED_END the same memory error five times, each one survived, then once more as the end of the run: the ending
               error has its own log and dump although its kind already had its three logs.
Fabricated files, one start each:
  NO_END_DUMP  the ending error got its log and no dump: the report holds that log and the first pair, and says so.
  TOO_LARGE    both dumps do not fit into 20 MiB: the report goes out without the ending error's dump and says so.
Every exit code is the one the same error alone has. Uploads go to report_relay_mock.MockRelay, never to the real relay.
Per row: ONE EVIDENCE line, PASS/FAIL per cell. A run whose every cell passes deletes the crash files it made.
Run: python tools/coop_test/test_crash_two_errors.py      exit 0 iff every cell passes, else 2
"""
import io
import json
import os
import struct
import sys
import time
import zipfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness  # noqa: E402
import test_crash_reporter as tcr  # noqa: E402
from harness import GameClient, make_user_dir  # noqa: E402
from report_relay_mock import MockRelay  # noqa: E402

CRASHES_A_GAME = True       # on purpose, so the runner does not count it
AV, DIV, CXX, HEAP, STACK = 0xC0000005, 0xC0000094, 0xE06D7363, 0xC0000374, 0xC00000FD
FASTFAIL = 0xC0000409
ENDED = "This error ended the game. The first error of this run: "
PAIR = ["crash-info.json", "crash-log.txt", "crash.dmp", "openxcom.log"]
BOTH = sorted(PAIR + ["first-error-log.txt", "first-error.dmp"])
LIMIT = 20 * 1024 * 1024
W_END = 25.0
D = harness.CRASH_DIR
results, made = {}, set()


def cell(cid, label, ok, seen=None):
    results[cid] = bool(ok)
    print("%s %s: %s%s" % ("PASS" if ok else "FAIL", cid, label, "" if ok else " (seen: %s)" % json.dumps(seen, default=str)[:700]),
          flush=True)
    return bool(ok)


def names():
    return set(n for n in os.listdir(D) if n.startswith("crash_")) if os.path.isdir(D) else set()


def read(path):
    with open(path, "rb") as f:
        return f.read()


def text(name):
    return read(os.path.join(D, name)).decode("utf-8", errors="replace")


def dump_error(data):
    """(exception code, its first two parameters) of a minidump, None when it has no exception stream, or an error text"""
    try:
        sig, _v, n, rva = struct.unpack_from("<IIII", data, 0)
        if sig != 0x504D444D:
            return "not a minidump"
        for i in range(n):
            kind, _size, at = struct.unpack_from("<III", data, rva + 12 * i)
            if kind == 6:  # ExceptionStream: thread id, alignment, then the exception record
                code, _flags, _rec, _addr, count, _pad, p0, p1 = struct.unpack_from("<IIQQIIQQ", data, at + 8)
                return (code, p0, p1) if count >= 2 else (code,)
        return None
    except struct.error as e:
        return "bad minidump: %s" % e


def seq(name):
    return int(name.rsplit(".", 1)[0].rsplit("_", 1)[1])


def start(d, relay=None):
    old = os.environ.pop("OXC_REPORT_URL", None)
    g = GameClient("two-errors", None, d)
    try:
        if relay:
            os.environ["OXC_REPORT_URL"] = relay.url
        g.spawn()
    finally:
        os.environ.pop("OXC_REPORT_URL", None)
        if old is not None:
            os.environ["OXC_REPORT_URL"] = old
    g.connect(timeout=60)
    return g, tcr.settle(g)[0]


def crash_run(row, kinds, d):
    """one game that raises `kinds` in turn; the last one ends it. -> what it left behind"""
    before = names()
    g, _top = start(d)
    texts = []
    for k in kinds[:-1]:
        r = g.cmd({"cmd": "raise_error", "kind": k})
        texts.append(r.get("text"))
        if not r.get("ok"):
            raise RuntimeError("%s: raise_error %s: %s" % (row, k, r))
    alive = g.cmd({"cmd": "ping"}).get("pong")
    g.sock.settimeout(1.0)
    try:
        g.cmd({"cmd": "raise_error", "kind": kinds[-1]})
    except Exception:  # the process ends before it can answer
        pass
    try:
        rc = g.proc.wait(timeout=W_END) & 0xFFFFFFFF
    except Exception:
        rc = "still running after %.0f s" % W_END
        g.proc.kill()
        g.proc.wait()
    g.sock.close()
    new = sorted(names() - before, key=seq)
    made.update(new)
    logs, dumps = [n for n in new if n.endswith(".log")], [n for n in new if n.endswith(".dmp")]
    ended = [n for n in logs if ENDED in text(n)]
    out = {"texts": texts, "alive": alive, "rc": rc if isinstance(rc, str) else "0x%X" % rc, "logs": logs, "dumps": dumps,
           "ended": ended, "names": [text(n).split(ENDED)[1].splitlines()[0] for n in ended],
           "errors": [dump_error(read(os.path.join(D, n))) for n in dumps],
           "classic": sorted(n for n in os.listdir(d) if n.endswith(".dmp")),
           "marker": os.path.exists(os.path.join(d, "crash-pending.json")),
           "bytes": [os.path.getsize(os.path.join(D, n)) for n in dumps]}
    print("EVIDENCE %s: %s" % (row, json.dumps(out)), flush=True)
    return out


def two_pairs(o, logs, after=0):
    """the first error's pair and the ending error's pair, and nothing else; the ending log names the first dump and is
    the last one but `after`"""
    return (len(o["dumps"]) == 2 and len(o["logs"]) == logs and len(o["ended"]) == 1 and o["ended"][0] == o["logs"][-1 - after]
            and o["names"] == [o["dumps"][0]] and seq(o["dumps"][0]) == seq(o["logs"][0])
            and seq(o["dumps"][1]) == seq(o["ended"][0]) and o["classic"] == [])


def unzip(data):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return {n: z.read(n) for n in z.namelist()}


def report_ok(m, o, said=b"raise_error handled"):
    """a report's members against the files on disk: both pairs, each under the name of its error"""
    info = json.loads(m["crash-info.json"].decode("utf-8")) if "crash-info.json" in m else {}
    first = (info.get("crash") or {}).get("firstError") or {}
    chk = {"members": sorted(m) == BOTH}
    if chk["members"] and len(o["dumps"]) == 2:
        chk["first dump"] = m["first-error.dmp"] == read(os.path.join(D, o["dumps"][0]))
        chk["crash dump"] = m["crash.dmp"] == read(os.path.join(D, o["dumps"][1]))
        chk["crash log"] = ENDED + o["dumps"][0] in m["crash-log.txt"].decode("utf-8")
        chk["first log"] = ENDED not in m["first-error-log.txt"].decode("utf-8") and b"SEH exception" in m["first-error-log.txt"]
        chk["info"] = (os.path.basename(first.get("dump", "")) == o["dumps"][0] and "crash.dmp" in first.get("files", "")
                       and "noCrashDump" not in first)
        chk["game log"] = said in m["openxcom.log"]  # the crashed session's own log
    return all(chk.values()) and len(o["dumps"]) == 2, {"members": sorted(m), "failed": [k for k, v in chk.items() if not v],
                                                        "crash": info.get("crash")}


def next_start(row, d, o, relay, mode, check, label):
    """the start after the crash sends or offers ONE report; the start after that offers nothing"""
    g, top = start(d, relay)
    try:
        zs = tcr.wait_zip(d)
        m = unzip(read(zs[0])) if len(zs) == 1 else {}
        ok, why = check(m, o)
        cell(row + "-report", "the next start writes one report: " + label, ok and tcr.rs(g).get("raiseCount") == 1,
             [why, tcr.rs(g).get("raiseCount"), zs])
        if mode == 1:  # Always send
            reqs = relay.wait(1)
            cell(row + "-upload", "it is sent once, as the zip is", top == "menu" and len(reqs) == 1 and len(zs) == 1
                 and reqs[0]["body"] == read(zs[0]), {"top": top, "requests": len(reqs)})
        else:  # Ask every time
            w = tcr.rs(g).get("window") or {}
            pe = tcr.press(g, "SEND ONCE", tcr.WINDOW) if top == "window" else {}
            reqs = relay.wait(1) if pe else []
            cell(row + "-window", "one window for that zip; SEND ONCE sends it", top == "window" and len(zs) == 1
                 and tcr.npath(w.get("zipPath")) == tcr.npath(zs[0]) and len(reqs) == 1 and reqs[0]["body"] == read(zs[0]),
                 {"top": top, "press": pe, "requests": len(reqs)})
            t0 = time.time()
            while time.time() - t0 < 10 and tcr.lw(g)[0] != tcr.MENU:
                time.sleep(0.1)
    finally:
        g.shutdown()
    g, top = start(d, relay)
    try:
        s = tcr.rs(g)
        cell(row + "-once", "the start after that offers nothing: no second report, nothing sent",
             top == "menu" and s.get("raiseCount") == 0 and len(tcr.zips(d)) == 1 and relay.count() == 1,
             {"top": top, "raiseCount": s.get("raiseCount"), "zips": tcr.zips(d), "requests": relay.count(), "ledger": tcr.ledger(d)})
    finally:
        g.shutdown()


def one_pair_report(m, _o):
    info = json.loads(m["crash-info.json"].decode("utf-8")) if "crash-info.json" in m else {}
    return sorted(m) == PAIR and "firstError" not in info.get("crash", {}), {"members": sorted(m), "crash": info.get("crash")}


def user_dir(row, mode):
    d = make_user_dir("two_errors_" + row.lower(), options={"coopAutoReport": mode})
    tcr.write_ledger(d)
    return d


def row_survived():
    d, before = user_dir("SURVIVED", 1), names()
    g, _top = start(d)
    r = g.cmd({"cmd": "raise_error", "kind": "handled"})
    g.shutdown()
    new = sorted(names() - before, key=seq)
    made.update(new)
    print("EVIDENCE SURVIVED: %s" % json.dumps({"text": r.get("text"), "new": new, "rc": g.proc.poll()}), flush=True)
    cell("SURVIVED-files", "a handled error and a normal exit leave one pair, without the ended line",
         r.get("ok") and g.proc.poll() == 0 and sorted(n[-4:] for n in new) == [".dmp", ".log"]
         and not any(ENDED in text(n) for n in new if n.endswith(".log")), new)
    with MockRelay() as relay:
        next_start("SURVIVED", d, None, relay, 1, one_pair_report, "one pair, as before")


def row_single():
    d = user_dir("SINGLE", 1)
    o = crash_run("SINGLE", ["memory"], d)
    cell("SINGLE-files", "one error leaves one pair and exit code 3", len(o["dumps"]) == 1 and len(o["logs"]) == 1
         and not o["ended"] and seq(o["dumps"][0]) == seq(o["logs"][0]) and o["rc"] == "0x3" and o["errors"] == [(AV, 1, 0)], o)
    with MockRelay() as relay:
        next_start("SINGLE", d, o, relay, 1, one_pair_report, "one pair")


def row_memory():
    d = user_dir("MEMORY", 1)
    o = crash_run("MEMORY", ["handled", "handled", "memory"], d)
    cell("MEMORY-survived", "the game runs on after each handled error", o["alive"] and
         o["texts"] == ["Access violation - no RTTI data!"] * 2, o)
    cell("MEMORY-files", "three logs, two dumps: the first error (a read) and the ending one (a write to 0); exit code 3",
         two_pairs(o, 3) and o["errors"][0][:2] == (AV, 0) and o["errors"][1] == (AV, 1, 0) and o["rc"] == "0x3", o)
    with MockRelay() as relay:
        next_start("MEMORY", d, o, relay, 1, report_ok, "both pairs, each under its name")


def row_divide():
    d = user_dir("DIVIDE", 0)
    o = crash_run("DIVIDE", ["handled", "divide"], d)
    cell("DIVIDE-files", "two pairs, the crash marker, and no third dump", two_pairs(o, 2) and o["marker"]
         and [e[0] for e in o["errors"]] == [AV, DIV] and o["rc"] == "0x%X" % DIV, o)
    with MockRelay() as relay:
        next_start("DIVIDE", d, o, relay, 0, report_ok, "both pairs, each under its name")


def row_twice():
    d = user_dir("TWICE", 1)
    o = crash_run("TWICE", ["memory_twice"], d)
    o["dumps"].sort(key=lambda n: [n] != o["names"])  # the first error's dump first: the two threads log in any order
    cell("TWICE-files", "two logs and two whole dumps, both of a write to 0; one ending log, which names the other error's "
         "dump; no third dump", len(o["dumps"]) == 2 and len(o["logs"]) == 2 and len(o["ended"]) == 1
         and o["names"] == o["dumps"][:1] and seq(o["ended"][0]) == seq(o["dumps"][1]) and o["classic"] == []
         and o["errors"] == [(AV, 1, 0)] * 2 and min(o["bytes"]) > 100000 and o["rc"] == "0x%X" % AV, o)
    with MockRelay() as relay:
        next_start("TWICE", d, o, relay, 1, lambda m, x: report_ok(m, x, b"raise_error memory_twice"), "both pairs, each under its name")


# row: (kind, exit code, what the ending dump's exception record says; None: a dump without one)
ENDS = {
    "NOEXCEPT": ("memory_noexcept", None, AV),
    "TERMINATE": ("memory_terminate", FASTFAIL, AV),
    "THREAD": ("memory_thread", AV, AV),
    "CPP": ("cpp", CXX, CXX),
    "CPP_THREAD": ("cpp_thread", FASTFAIL, None),
    "ABORT": ("abort", FASTFAIL, None),
    "PURE_CALL": ("pure_call", FASTFAIL, None),
    "HEAP": ("heap", HEAP, HEAP),
    "STACK": ("stack", None, STACK),
}


def row_ends(row):
    kind, rc, code = ENDS[row]
    o = crash_run(row, ["handled", kind], user_dir(row, 0))
    last = o["errors"][1] if len(o["errors"]) == 2 else "no dump"
    after = 1 if row == "TERMINATE" else 0  # std::terminate writes its own log after the memory error's, as it always did
    cell(row + "-files", "%s after a handled error: two pairs, the ending dump is of that error" % kind,
         two_pairs(o, 2 + after, after) and (last[0] if last else None) == code and (rc is None or o["rc"] == "0x%X" % rc), o)


def flood(g, kind, ms):
    """the error comes back in every frame for ms milliseconds -> (failed frames, the slowest answer in seconds)"""
    r = g.cmd({"cmd": "raise_error", "kind": kind, "ms": ms})
    if not r.get("ok"):
        raise RuntimeError("raise_error %s: %s" % (kind, r))
    slowest, t0 = 0.0, time.time()
    while time.time() - t0 < ms / 1000.0 + 0.2:
        t1 = time.time()
        g.cmd({"cmd": "ping"})
        slowest = max(slowest, time.time() - t1)
        time.sleep(0.02)
    return g.cmd({"cmd": "raise_error", "kind": "step_count"}).get("count"), round(slowest, 3)


def row_repeated():
    d, before = user_dir("REPEATED", 1), names()
    g, _top = start(d)
    cxx, memory = flood(g, "step", 1000), flood(g, "step_memory", 1000)
    g.shutdown()
    new = sorted(names() - before, key=seq)
    made.update(new)
    logs, dumps = [text(n) for n in new if n.endswith(".log")], [n for n in new if n.endswith(".dmp")]
    kinds = [sum(needle in t for t in logs) for needle in ("Exception in updateCoopTask: raise_error step", "SEH exception",
                                                           "Exception in updateCoopTask: Access violation")]
    counted = [line.split("[crash-log] ")[1] for line in read(os.path.join(d, "openxcom.log")).decode("utf-8", "replace").splitlines()
               if "[crash-log] " in line]
    ev = {"failed frames, slowest answer": [cxx, memory], "logs": len(logs), "of each error": kinds, "dumps": dumps, "game log": counted}
    print("EVIDENCE REPEATED: %s" % json.dumps(ev), flush=True)
    cell("REPEATED-alive", "both errors came back in many frames and the game answered", min(cxx[0], memory[0]) >= 20
         and max(cxx[1], memory[1]) < 3.0 and g.proc.poll() == 0, ev)
    cell("REPEATED-files", "three logs of each error and one dump", len(logs) == 9 and kinds == [3, 3, 3] and len(dumps) == 1, ev)
    cell("REPEATED-counted", "the game's log names both errors, the first time and the 10th", all(
        [said in c for c in counted if "times in this run" not in c].count(True) == 1
        and any(said in c and "(10 times in this run)" in c for c in counted) for said in ("raise_error step", "Access violation"))
        and len(counted) <= 8, counted)
    with MockRelay() as relay:
        next_start("REPEATED", d, None, relay, 1, lambda m, x: (one_pair_report(m, x)[0] and b"(10 times in this run)" in m["openxcom.log"],
                                                               sorted(m)), "one pair, the game's log with the count")


def row_repeated_end():
    d = user_dir("REPEATED_END", 1)
    o = crash_run("REPEATED_END", ["caught"] * 5 + ["memory_noexcept"], d)
    cell("REPEATED_END-files", "three logs of the survived errors, then the ending one's log; two dumps, both of a write to 0",
         two_pairs(o, 4) and o["errors"] == [(AV, 1, 0)] * 2, o)
    with MockRelay() as relay:
        next_start("REPEATED_END", d, o, relay, 1, lambda m, x: report_ok(m, x, b"raise_error caught"), "both pairs, each under its name")


def fabricate(n, dump, ended=None):
    base = os.path.join(D, "crash_%s_%03d_%d" % (time.strftime("%Y%m%d_%H%M%S"), n % 1000, n))
    os.makedirs(D, exist_ok=True)
    with open(base + ".log", "w", encoding="utf-8", newline="\n") as f:
        f.write("==== Crash/Log ====\nSEH exception (fabricated %d)\n%s" % (n, (ENDED + ended + "\n") if ended else ""))
    if dump is not None:
        with open(base + ".dmp", "wb") as f:
            f.write(dump)
    made.update(os.path.basename(base) + x for x in (".log", ".dmp") if os.path.exists(base + x))
    return os.path.basename(base)


def row_fabricated(row, first_dump, end_dump, reason):
    d = user_dir(row, 1)
    a = fabricate(99101, first_dump)
    b = fabricate(99102, end_dump, a + ".dmp")

    def check(m, _o):
        info = json.loads(m["crash-info.json"].decode("utf-8")) if "crash-info.json" in m else {}
        crash = info.get("crash") or {}
        chk = {"members": sorted(m) == [n for n in BOTH if n != "crash.dmp"], "first dump": m.get("first-error.dmp") == first_dump,
               "ending log": b"fabricated 99102" in m.get("crash-log.txt", b""), "first log": b"fabricated 99101" in m.get("first-error-log.txt", b""),
               "said": reason in (crash.get("firstError") or {}).get("noCrashDump", ""),
               "log named": os.path.basename(crash.get("log", "")) == b + ".log"}
        return all(chk.values()), {"members": sorted(m), "failed": [k for k, v in chk.items() if not v], "crash": crash}
    with MockRelay() as relay:
        next_start(row, d, None, relay, 1, check, "the ending error's log, the first pair, and why its dump is missing")
        reqs = relay.wait(1, timeout=0.5)
        print("EVIDENCE %s: upload %s bytes" % (row, len(reqs[0]["body"]) if reqs else None), flush=True)
        cell(row + "-size", "the upload is not larger than 20 MiB", len(reqs) == 1 and len(reqs[0]["body"]) <= LIMIT, len(reqs))


def main():
    t0 = time.time()
    if os.name != "nt":
        print("WINDOWS ONLY: no other build writes crash dumps, nothing was tested")
        return 3
    rows = [("SURVIVED", row_survived), ("SINGLE", row_single), ("MEMORY", row_memory), ("DIVIDE", row_divide),
            ("TWICE", row_twice)]
    rows += [(k, lambda k=k: row_ends(k)) for k in ENDS]
    rows += [("REPEATED", row_repeated), ("REPEATED_END", row_repeated_end)]
    rows += [("NO_END_DUMP", lambda: row_fabricated("NO_END_DUMP", b"FIRST-DUMP" * 50, None, "could not be written")),
             ("TOO_LARGE", lambda: row_fabricated("TOO_LARGE", os.urandom(12 << 20), os.urandom(12 << 20), "larger than 20 MiB"))]
    only = sys.argv[1:]
    for row, fn in rows:
        if only and row not in only:
            continue
        t1 = time.time()
        try:
            fn()
        except Exception as e:
            cell(row + "-error", "the row ran to its end", False, "%s: %s" % (type(e).__name__, e))
        print("ROW %s %.1f s" % (row, time.time() - t1), flush=True)
    failed = [c for c, ok in results.items() if not ok]
    if not failed:
        for n in made:
            os.remove(os.path.join(D, n))
    print("\ntest_crash_two_errors: %d/%d cells passed (fail=%s) in %.1f s" % (len(results) - len(failed), len(results), failed,
                                                                             time.time() - t0), flush=True)
    return 2 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
