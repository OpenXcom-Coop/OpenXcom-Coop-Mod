"""test_lobby_random_actions_udp.py: the same as test_lobby_random_actions.py over direct UDP, where a line can break too.

usage: test_lobby_random_actions_udp.py [--actions N] [--seed N] [-v]. Exit 0 only when no check failed, else 1."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_lobby_random_actions import main  # noqa: E402

GAMES = 4

if __name__ == "__main__":
    sys.exit(main(("udp",), 50))
