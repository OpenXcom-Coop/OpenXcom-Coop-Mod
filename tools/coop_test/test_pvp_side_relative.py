"""A thin wrapper so the CI suite's `test_*.py` discovery (tools/ci/run_coop_suite.ps1, plan_shards.ps1)
runs repro_pvp_side_relative.py as its own entry. That file makes checks no `test_*` makes (`battle_visibility_rule`),
and the discovery would not run it otherwise.

This file runs it as `__main__` (runpy), so its own exception -> exit-code mapping, output and exit code are
exactly those of `python repro_pvp_side_relative.py`. Same shape as test_door_deterministic.py.

Run:  python tools/coop_test/test_pvp_side_relative.py
"""

import os
import runpy
import sys

SILENT_NO_COMPARE = "makes one copy of the battle wrong on purpose and leaves it wrong"

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

if __name__ == "__main__":
    runpy.run_path(os.path.join(HERE, "repro_pvp_side_relative.py"), run_name="__main__")
