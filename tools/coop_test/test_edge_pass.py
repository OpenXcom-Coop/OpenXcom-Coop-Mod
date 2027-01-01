"""a thin, ADDITIVE wrapper so the CI suite's `test_*.py` discovery
(tools/ci/run_coop_suite.ps1, plan_shards.ps1) runs repro_edge_pass.py as its own entry. That file makes checks no
`test_*` makes (the low-TU NOT_ENOUGH_TU walk deny), and CI never ran it.

repro_edge_pass.py is not edited by this wrapper (it has no importers): this file runs it as `__main__`
(runpy), so its own exception -> exit-code mapping, output and exit code are exactly those of
`python repro_edge_pass.py`. Shape: test_door_deterministic.py.

Run:  python tools/coop_test/test_edge_pass.py
"""

import os
import runpy
import sys

SILENT_SKIP = "needs more soldiers of each player than a craft has that three or four players share"

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

if __name__ == "__main__":
    runpy.run_path(os.path.join(HERE, "repro_edge_pass.py"), run_name="__main__")
