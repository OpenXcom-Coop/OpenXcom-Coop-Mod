"""a thin, ADDITIVE wrapper so the CI suite's `test_*.py` discovery
(tools/ci/run_coop_suite.ps1, plan_shards.ps1) runs repro_door_deterministic.py as its own entry. That file
covers two door cases, and CI's `test_*.py` discovery would not run it on its own.

repro_door_deterministic.py keeps its importers (test_bringup_leak_sweep,
test_staging_order): this file runs it as `__main__` (runpy), so its own exception -> exit-code
mapping, output and exit code are exactly those of `python repro_door_deterministic.py`.

Run:  python tools/coop_test/test_door_deterministic.py
"""

import os
import runpy
import sys

SILENT_SKIP = "needs more soldiers of each player than a craft has that three or four players share"

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

if __name__ == "__main__":
    runpy.run_path(os.path.join(HERE, "repro_door_deterministic.py"), run_name="__main__")
