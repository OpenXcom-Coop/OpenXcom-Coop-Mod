#!/usr/bin/env python3
"""Every test file with three or four games stands in exactly one list of tools/ci/many_games.json: "run" (CI runs it) or
"waiting" (with a reason). A name without such a file is an error too. Exit 0 = clean, 1 = findings."""
import glob
import json
import os
import re
import sys

CI = os.path.dirname(os.path.abspath(__file__))
TESTS = os.path.join(os.path.dirname(CI), "coop_test")


def main():
    with open(os.path.join(CI, "many_games.json"), encoding="utf-8") as f:
        lists = json.load(f)
    run, waiting = lists["run"], lists["waiting"]
    files = set()
    for path in glob.glob(os.path.join(TESTS, "test_*.py")):
        with open(path, encoding="utf-8") as f:
            if re.search(r"^GAMES *= *[3-9]", f.read(), re.MULTILINE):
                files.add(os.path.basename(path)[:-3])
    bad = ["%s: three or four games, but in neither list" % n for n in sorted(files - set(run) - set(waiting))]
    bad += ["%s: in both lists" % n for n in sorted(set(run) & set(waiting))]
    bad += ["%s: in two places of \"run\"" % n for n in sorted({n for n in run if run.count(n) > 1})]
    bad += ["%s: no test file with a line GAMES = 3 or GAMES = 4" % n for n in sorted((set(run) | set(waiting)) - files)]
    bad += ["%s: waits without a reason" % n for n, why in sorted(waiting.items()) if not str(why).strip()]
    for line in bad:
        print("many_games.json: " + line)
    print("lint_many_games: %d run, %d wait, %d finding(s)" % (len(run), len(waiting), len(bad)))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
