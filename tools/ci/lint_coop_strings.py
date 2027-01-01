#!/usr/bin/env python
"""
lint_coop_strings.py

Assert **zero UNACCOUNTED `STR_COOP_*` keys**.

The exact wording matters and this script implements it literally: the
assert is "zero UNACCOUNTED", **not** "zero orphaned". An ORPHANED key (present
in the .yml files, referenced from nowhere in src/) is perfectly legal as long
as it has a row in the whitelist saying so and naming who owns it - the
reserved placeholder keys stay in the whitelist as accounted orphans. This
script does not assert zero orphans.

THE WHITELIST is `tools/coop_test/COOP_STRING_DISPOSITIONS.md`, whose own
"Parse contract" section defines the format this script reads:

  * a whitelist entry is any line in that file starting with `| STR_COOP_`;
  * one key per line, exactly one row per key;
  * the KEY column is the BARE identifier - no backticks, no quotes. That is
    load-bearing: the PLANNED KEYS rows are written WITH backticks precisely so
    this scan cannot pick them up, and a planned key can only become greppable
    by being moved into the WHITELIST table unquoted.

WHAT IT CHECKS
  1. UNACCOUNTED - a `STR_COOP_*` key defined in a language file with no
     whitelist row. This is the main assert.
  2. STALE ROW - a whitelist row for a key that no longer exists in the
     language files. The disposition table is a LIVING document: a
     change that deletes a key deletes its row in the same commit.
  3. DUPLICATE ROW - two rows for one key ("exactly one row per key").
  4. LANGUAGE SKEW - a key present in en-US.yml but not en-GB.yml or vice
     versa. Keys live in BOTH files; a change to one changes both.

  5. REFUSAL WITHOUT TEXT - an id the host answers a campaign order with
     (`failReason = "STR_..."`, `rejectHostCmd(..., "STR_...")` and the
     table in failSentence, src/CoopMod) that no English language file under
     bin/common defines, and that not every stock game defines either. The
     player would read the id.
  6. ONE OTHER PLAYER - a text a player reads that speaks as if there were one
     other player only: "the other player", "your partner", "both players",
     "the two games". A game has two to four players. Name the player ({0},
     CoopNames::list for several) or write "the other players", "all players".
     Checked: every value in the two language files, and the literals in
     src/CoopMod and src/Engine/Options.cpp on a line that sets a window's
     text, a help text or an option's name. The STR_SAVE_UPGRADE_* texts are
     exempt: they are about saves of versions that had two players only.

It deliberately does NOT check the deployed copy under bin/x64/Release/** -
that is a gitignored deploy artifact, and the robocopy that stages it is a
harness step, not a source-of-truth question.

Usage:
    python tools/ci/lint_coop_strings.py [REPO_ROOT]

REPO_ROOT defaults to the current working directory (run it from the repo or
worktree root). Exits 0 with a summary line when clean; exits 1 and prints one
line per problem otherwise.
"""

import os
import re
import sys

WHITELIST_REL = os.path.join("tools", "coop_test", "COOP_STRING_DISPOSITIONS.md")
LANG_REL = [
    os.path.join("bin", "common", "Language", "en-US.yml"),
    os.path.join("bin", "common", "Language", "en-GB.yml"),
]

# The parse contract, verbatim: "every line in the WHITELIST table that starts
# with `| STR_COOP_`". The KEY column is the bare identifier.
ROW_RE = re.compile(r"^\|\s*(STR_COOP_[A-Z0-9_]+)\s*\|")

# A language-file DEFINITION, not a mention: two leading spaces, the key, a
# colon. Comment lines start with '#' after the indent and never match.
KEY_RE = re.compile(r"^\s+(STR_COOP_[A-Z0-9_]+)\s*:")


REFUSAL_REL = [
    os.path.join("src", "CoopMod", "SharedEcon.cpp"),
    os.path.join("src", "CoopMod", "SeparateEcon.cpp"),
]
REFUSAL_RE = re.compile(r'(?:failReason = |rejectHostCmd\([^"]*|^\t\t\{ "[^"]*", )"(STR_[A-Z0-9_]+)"')
ANY_KEY_RE = re.compile(r"^\s+\"?(STR_[A-Z0-9_]+)\"?\s*:")


ONE_OTHER_RE = re.compile(r"\b(other player(?!s\b|s')|partner\w*|both players|both have|two (?:games|players)|2 players)\b", re.I)
ONE_OTHER_EXEMPT = "STR_SAVE_UPGRADE_"
VALUE_RE = re.compile(r"^\s+\"?(\w+)\"?\s*:\s*\"(.*)\"\s*$")
SHOWN_RE = re.compile(r"setText\(|OptionInfo\(|\bdesc = ")
LITERAL_RE = re.compile(r'"((?:[^"\\\n]|\\.)*)"')


def read_lines(path):
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        return f.read().splitlines()


def whitelist_rows(root):
    """Returns (ordered list of keys, list of duplicate keys)."""
    path = os.path.join(root, WHITELIST_REL)
    if not os.path.isfile(path):
        print("lint_coop_strings: MISSING whitelist %s" % WHITELIST_REL)
        sys.exit(1)
    keys = []
    dupes = []
    for line in read_lines(path):
        m = ROW_RE.match(line)
        if not m:
            continue
        key = m.group(1)
        if key in keys:
            dupes.append(key)
        else:
            keys.append(key)
    return keys, dupes


def language_keys(root, rel):
    path = os.path.join(root, rel)
    if not os.path.isfile(path):
        print("lint_coop_strings: MISSING language file %s" % rel)
        sys.exit(1)
    keys = []
    for line in read_lines(path):
        m = KEY_RE.match(line)
        if m and m.group(1) not in keys:
            keys.append(m.group(1))
    return keys


def main():
    root = sys.argv[1] if len(sys.argv) > 1 else "."
    rows, dupes = whitelist_rows(root)
    per_file = [(rel, language_keys(root, rel)) for rel in LANG_REL]

    problems = []

    for key in dupes:
        problems.append("DUPLICATE ROW: %s appears more than once in %s "
                        "(the parse contract says exactly one row per key)"
                        % (key, WHITELIST_REL))

    defined = set()
    for _rel, keys in per_file:
        defined.update(keys)

    # 1. UNACCOUNTED - the main assert.
    for key in sorted(defined):
        if key not in rows:
            problems.append("UNACCOUNTED: %s is defined in the language files but has "
                            "no row in %s - add one in the SAME commit that minted it "
                            "(see HOW TO APPEND A ROW)" % (key, WHITELIST_REL))

    # 2. STALE ROW.
    for key in rows:
        if key not in defined:
            problems.append("STALE ROW: %s has a whitelist row but is not defined in "
                            "either language file - a change that deletes a key deletes "
                            "its row in the same commit" % key)

    # 4. LANGUAGE SKEW.
    us_rel, us_keys = per_file[0]
    gb_rel, gb_keys = per_file[1]
    for key in sorted(set(us_keys) - set(gb_keys)):
        problems.append("LANGUAGE SKEW: %s is in %s but not %s" % (key, us_rel, gb_rel))
    for key in sorted(set(gb_keys) - set(us_keys)):
        problems.append("LANGUAGE SKEW: %s is in %s but not %s" % (key, gb_rel, us_rel))

    # 5. REFUSAL WITHOUT TEXT.
    def texts(*parts):
        # bin/common keeps the engine's and the mod's own texts in subfolders of Language
        return {m.group(1) for folder, _dirs, files in os.walk(os.path.join(root, "bin", *(parts + ("Language",))))
                if "en-US.yml" in files
                for m in map(ANY_KEY_RE.match, read_lines(os.path.join(folder, "en-US.yml"))) if m}

    shown = texts("common") | (texts("standard", "xcom1") & texts("standard", "xcom2"))
    refusals = {k for rel in REFUSAL_REL for line in read_lines(os.path.join(root, rel))
                for k in REFUSAL_RE.findall(line)}
    if not refusals:
        problems.append("REFUSAL WITHOUT TEXT: found no refusal in %s - the pattern is stale" % (REFUSAL_REL,))
    for key in sorted(refusals - shown):
        problems.append("REFUSAL WITHOUT TEXT: the host answers an order with %s, which no English "
                        "language file defines" % key)

    # 6. ONE OTHER PLAYER.
    def one_other(where, text):
        m = ONE_OTHER_RE.search(text)
        if m:
            problems.append("ONE OTHER PLAYER: %s says \"%s\" - a game has two to four players: name the "
                            "player, or write \"the other players\" / \"all players\": %s" % (where, m.group(0), text))

    for rel in LANG_REL:
        key = ""
        for line in read_lines(os.path.join(root, rel)):
            m = VALUE_RE.match(line)
            if not m:
                key = line.strip().rstrip(":") if line.rstrip().endswith(":") else key   # a text with "one" and "other"
                continue
            name = key + "/" + m.group(1) if m.group(1) in ("zero", "one", "few", "many", "other") else m.group(1)
            if not name.startswith(ONE_OTHER_EXEMPT):
                one_other("%s in %s" % (name, rel), m.group(2))
    sources = [os.path.join("src", "Engine", "Options.cpp")]
    for folder, _dirs, files in os.walk(os.path.join(root, "src", "CoopMod")):
        sources += sorted(os.path.relpath(os.path.join(folder, f), root) for f in files
                          if f.endswith(".cpp") and not f.startswith("TestServer"))
    for rel in sources:
        for number, line in enumerate(read_lines(os.path.join(root, rel)), 1):
            if SHOWN_RE.search(line) and not line.lstrip().startswith("//"):
                for text in LITERAL_RE.findall(line):
                    one_other("%s:%d" % (rel, number), text)

    if problems:
        for p in problems:
            print(p)
        print("lint_coop_strings: FAIL - %d problem(s); %d whitelist row(s), "
              "%d key(s) defined" % (len(problems), len(rows), len(defined)))
        return 1

    print("lint_coop_strings: OK - %d STR_COOP_* keys, %d whitelist rows, "
          "zero UNACCOUNTED" % (len(defined), len(rows)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
