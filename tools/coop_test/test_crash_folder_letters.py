"""test_crash_folder_letters.py: a crash is written and reported when the game's own folder has a letter outside plain
English in its name.

The game keeps its crash files in the folder "crashlogs" beside the exe. The harness names that folder for each game
(OXC_CRASHLOG_DIR), so each row here gives one with such a letter, crashes the game with a real error (raise_error, as
test_crash_two_errors does) and starts it again with the same user folder.

  ACCENT    "caf\u00e9", a letter the system code page of a Western Windows has; one memory error on the main thread.
            Next start: the crash is found by a look into the folder.
  CYRILLIC  "\u0418\u0433\u0440\u0430", letters such a code page does not have; an error the game survives, then a division
            by zero. Next start: the crash is found through the marker file, which names the crash files.
Cells per row:
  -files    the crash files are in that folder: a log and a dump, or two of each
  -report   the next start opens the report window for one zip that holds these dumps, byte for byte, and these logs, and
            names the dump by its place in the folder
  -folder   the game names the folder with its letters
Run: python tools/coop_test/test_crash_folder_letters.py      exit 0 iff every cell passes, else 2
"""
import json
import os
import sys
import time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness  # noqa: E402
import test_crash_reporter as tcr  # noqa: E402
import test_crash_two_errors as tce  # noqa: E402
from harness import make_user_dir  # noqa: E402

CRASHES_A_GAME = True       # on purpose, so the runner does not count it
ROWS = (("ACCENT", "caf\u00e9", ["memory"]), ("CYRILLIC", "\u0418\u0433\u0440\u0430", ["handled", "divide"]))


def when(log):
    """a crash log's time line; the report shortens the paths in the rest of it"""
    return [ln for ln in log.splitlines() if ln.startswith(b"Time: ")]


def run_row(row, letters, kinds):
    d = make_user_dir("crash_letters_" + row.lower(), options={"coopAutoReport": 0})
    folder = os.path.join(d, letters)
    os.makedirs(folder)
    harness.CRASH_DIR = tce.D = folder  # what the harness hands to each game it starts, and where the helpers look
    tcr.write_ledger(d)
    o = tce.crash_run(row, kinds, d)
    n = len(kinds)
    tce.cell(row + "-files", "%d crash log(s) and %d dump(s) in the folder" % (n, n),
             len(o["logs"]) == n and len(o["dumps"]) == n and min(o["bytes"]) > 10000, {"files": os.listdir(folder)})
    g, top = tce.start(d)
    try:
        zs = tcr.wait_zip(d)
        m = tce.unzip(tce.read(zs[0])) if len(zs) == 1 else {}
        ok, why = tce.report_ok(m, o) if n == 2 else tce.one_pair_report(m, o)
        crash = json.loads(m["crash-info.json"].decode("utf-8")).get("crash") or {} if "crash-info.json" in m else {}
        place = os.path.join(os.path.basename(d), letters, (o["dumps"] or ["no dump"])[-1])  # the report shortens the home folder
        ok = (ok and m["crash.dmp"] == tce.read(os.path.join(folder, o["dumps"][-1]))
              and when(m["crash-log.txt"]) == when(tce.read(os.path.join(folder, o["logs"][-1])))
              and (tcr.npath(crash.get("dump")) or "").endswith(os.path.normcase(place)))
        tce.cell(row + "-report", "the next start opens the window for one zip with these files", top == "window" and ok,
                 {"top": top, "zips": zs, "why": why, "dump": crash.get("dump")})
        said = g.cmd({"cmd": "crashlog_probe"}).get("dir")
        tce.cell(row + "-folder", "the game names the folder with its letters", tcr.npath(said) == tcr.npath(folder), said)
    finally:
        g.shutdown()


def main():
    t0 = time.time()
    if os.name != "nt":
        print("WINDOWS ONLY: no other build writes crash dumps, nothing was tested")
        return 3
    for row, letters, kinds in ROWS:
        t1 = time.time()
        try:
            run_row(row, letters, kinds)
        except Exception as e:
            tce.cell(row + "-error", "the row ran to its end", False, "%s: %s" % (type(e).__name__, e))
        print("ROW %s %.1f s" % (row, time.time() - t1), flush=True)
    failed = [c for c, ok in tce.results.items() if not ok]
    print("\ntest_crash_folder_letters: %d/%d cells passed (fail=%s) in %.1f s" % (
        len(tce.results) - len(failed), len(tce.results), failed, time.time() - t0), flush=True)
    return 2 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
