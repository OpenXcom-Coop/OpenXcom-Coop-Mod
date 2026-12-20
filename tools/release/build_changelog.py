#!/usr/bin/env python3
"""Fold the release note fragments in changelog.d/ into CHANGELOG.md.

    py -3 tools/release/build_changelog.py --version X.Y.Z [--date YYYY-MM-DD] [--dry-run]

Gathers every changelog.d/*.md fragment (README.md excepted) and any bullets
still under "## [Unreleased]", groups them in the order of the release-section
template comment in CHANGELOG.md, and writes them as "## [X.Y.Z] - <date>"
below that comment, above the newest released section. Within a group the
fragments come newest first (by the commit that first added each file), then
the bullets that were under [Unreleased], in their order. It then empties
[Unreleased], removes the fragments with "git rm" and stages CHANGELOG.md.

--dry-run prints the new section and changes nothing.

Before writing, it runs the same extraction as the "Release notes from
CHANGELOG" step of .github/workflows/ci-main.yml and refuses to write unless
that step would read exactly the new section. Python 3 standard library only.
"""

import argparse
import datetime
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CHANGELOG = ROOT / "CHANGELOG.md"
FRAGMENT_DIR = ROOT / "changelog.d"
UNRELEASED_HEADING = "## [Unreleased]"
TEMPLATE_START = "<!-- Template for the next release section"
TEMPLATE_END = "-->"
# The template's example heading must never name a real version: the CI
# extractor takes the FIRST "## [<v>]" line, even one inside the comment.
TEMPLATE_EXAMPLE_HEADING = "## [X.Y.Z] - YYYY-MM-DD"
UTF8_BOM = b"\xef\xbb\xbf"


class Error(Exception):
    pass


def git(*args):
    result = subprocess.run(
        ["git", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8"
    )
    if result.returncode != 0:
        raise Error("git %s failed: %s" % (" ".join(args), result.stderr.strip()))
    return result.stdout


def parse_entries(numbered_lines, source, groups):
    """Parse '### <group>' headings and '- ' bullets with indented continuation
    lines. Returns [(group, [bullet, ...]), ...] in file order, each bullet a
    list of lines."""
    sections = []
    bullets = None
    bullet = None
    for number, line in numbered_lines:
        text = line.rstrip()
        if not text:
            bullet = None
            continue
        heading = re.match(r"^###\s+(\S.*)$", text)
        if heading:
            name = heading.group(1).strip()
            if name not in groups:
                raise Error(
                    "%s:%d: unknown group '### %s' (use one of: %s)"
                    % (source, number, name, ", ".join("### " + g for g in groups))
                )
            bullets = []
            sections.append((name, bullets))
            bullet = None
            continue
        if bullets is None:
            raise Error(
                "%s:%d: the first line must be one of: %s"
                % (source, number, ", ".join("### " + g for g in groups))
            )
        if text.startswith("- "):
            bullet = [text]
            bullets.append(bullet)
            continue
        if text[0] in " \t" and bullet is not None:
            bullet.append(text)
            continue
        raise Error(
            "%s:%d: expected a '- ' bullet or an indented continuation line, got: %s"
            % (source, number, text)
        )
    return sections


def first_added(path):
    """Commit time of the commit that first added the file, or None if it is
    not committed yet."""
    rel = path.relative_to(ROOT).as_posix()
    stamps = git("log", "--diff-filter=A", "--format=%ct", "--", rel).split()
    return int(stamps[-1]) if stamps else None


def ci_extract(lines, version):
    """The "Release notes from CHANGELOG" step of ci-main.yml, line for line:
    the first line matching ^##\\s*\\[?<v>\\]? starts the section, which runs
    to the next line starting with '## '. Returns (heading index, body)."""
    pattern = re.compile(r"^##\s*\[?" + re.escape(version) + r"\]?", re.IGNORECASE)
    start = next((i for i, line in enumerate(lines) if pattern.search(line)), None)
    if start is None:
        return None, None
    body = []
    for line in lines[start + 1:]:
        if re.match(r"^##\s", line):
            break
        body.append(line)
    return start, "\n".join(body).strip()


def build(version, date):
    raw = CHANGELOG.read_bytes()
    bom = raw.startswith(UTF8_BOM)
    text = (raw[len(UTF8_BOM):] if bom else raw).decode("utf-8")
    newline = "\r\n" if "\r\n" in text else "\n"
    if newline == "\r\n" and "\n" in text.replace("\r\n", ""):
        raise Error("CHANGELOG.md mixes CRLF and LF line endings; fix that first")
    lines = text.split(newline)

    # Locate [Unreleased], the template comment and the newest released section.
    unreleased = [i for i, line in enumerate(lines) if line.strip() == UNRELEASED_HEADING]
    if len(unreleased) != 1:
        raise Error("CHANGELOG.md needs exactly one '%s' line" % UNRELEASED_HEADING)
    u = unreleased[0]
    t_start = next(
        (i for i in range(u + 1, len(lines)) if lines[i].startswith(TEMPLATE_START)), None
    )
    if t_start is None:
        raise Error("CHANGELOG.md has no '%s' comment below [Unreleased]" % TEMPLATE_START)
    t_end = next(
        (i for i in range(t_start + 1, len(lines)) if lines[i].strip() == TEMPLATE_END), None
    )
    if t_end is None:
        raise Error("the template comment in CHANGELOG.md is not closed with '-->'")
    for i in range(u + 1, t_start):
        if re.match(r"^##\s", lines[i]):
            raise Error(
                "CHANGELOG.md:%d: a '## ' heading sits between [Unreleased] and the "
                "template comment" % (i + 1)
            )
    groups = []
    for line in lines[t_start + 1:t_end]:
        heading = re.match(r"^###\s+(\S.*)$", line.rstrip())
        if heading and heading.group(1).strip() not in groups:
            groups.append(heading.group(1).strip())
    if not groups:
        raise Error("the template comment in CHANGELOG.md lists no '### ' groups")
    insert_at = t_end + 1
    while insert_at < len(lines) and not lines[insert_at].strip():
        insert_at += 1
    if insert_at < len(lines) and not lines[insert_at].startswith("## ["):
        raise Error(
            "CHANGELOG.md:%d: expected the newest released section ('## [') below the "
            "template comment" % (insert_at + 1)
        )
    released = re.compile(r"^##\s*\[" + re.escape(version) + r"\]")
    for i, line in enumerate(lines):
        if (i < t_start or i > t_end) and released.match(line):
            raise Error("CHANGELOG.md:%d: there is already a section for %s" % (i + 1, version))

    # Gather the fragments (newest first) and the [Unreleased] bullets.
    fragments = []
    for path in sorted(FRAGMENT_DIR.glob("*.md")):
        if path.name.lower() == "readme.md":
            continue
        frag_lines = path.read_text(encoding="utf-8-sig").splitlines()
        source = path.relative_to(ROOT).as_posix()
        sections = parse_entries(enumerate(frag_lines, 1), source, groups)
        if not sections:
            raise Error("%s is empty" % source)
        for name, bullets in sections:
            if not bullets:
                raise Error("%s: '### %s' has no bullet" % (source, name))
        fragments.append((first_added(path), path, sections))
    fragments.sort(key=lambda f: (f[0] is not None, -(f[0] or 0), f[1].name))
    unreleased_sections = parse_entries(
        ((i + 1, lines[i]) for i in range(u + 1, t_start)), "CHANGELOG.md", groups
    )

    by_group = {name: [] for name in groups}
    for _, _, sections in fragments:
        for name, bullets in sections:
            by_group[name].extend(bullets)
    for name, bullets in unreleased_sections:
        by_group[name].extend(bullets)
    if not any(by_group.values()):
        raise Error("nothing to release: no fragments in changelog.d/ and no bullets under [Unreleased]")

    section = ["## [%s] - %s" % (version, date)]
    for name in groups:
        if by_group[name]:
            section.append("### " + name)
            for bullet in by_group[name]:
                section.extend(bullet)

    template = lines[t_start:insert_at]
    old_example = [line for line in template if re.match(r"^##\s", line)]
    template = [TEMPLATE_EXAMPLE_HEADING if re.match(r"^##\s", line) else line for line in template]
    new_lines = lines[:u + 1] + [""] + template + section + [""] + lines[insert_at:]

    heading_at, body = ci_extract(new_lines, version)
    expected = "\n".join(section[1:]).strip()
    if heading_at != u + 2 + len(template) or body != expected:
        raise Error(
            "the ci-main.yml extraction would not read the new section (first match at "
            "line %s); nothing written" % (None if heading_at is None else heading_at + 1)
        )

    out = newline.join(new_lines).encode("utf-8")
    return {
        "bytes": (UTF8_BOM if bom else b"") + out,
        "section": section,
        "fragments": [f[1] for f in fragments],
        "counts": {name: len(by_group[name]) for name in groups},
        "template_changed": [line for line in old_example if line != TEMPLATE_EXAMPLE_HEADING],
    }


def main():
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--version", required=True, help="release version, X.Y.Z")
    parser.add_argument("--date", default=datetime.date.today().isoformat(),
                        help="release date, YYYY-MM-DD (default: today)")
    parser.add_argument("--dry-run", action="store_true",
                        help="print the new section and change nothing")
    args = parser.parse_args()

    try:
        if not re.fullmatch(r"\d+\.\d+\.\d+", args.version):
            raise Error("--version must look like 2.0.7")
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", args.date):
            raise Error("--date must look like 2026-12-31")
        datetime.date.fromisoformat(args.date)
        result = build(args.version, args.date)
        rels = [p.relative_to(ROOT).as_posix() for p in result["fragments"]]

        if args.dry_run:
            print("\n".join(result["section"]))
            print("\n(dry run) would remove %d fragment(s): %s"
                  % (len(rels), ", ".join(rels) or "none"), file=sys.stderr)
            for line in result["template_changed"]:
                print("(dry run) would change the template's example heading '%s' to '%s'"
                      % (line, TEMPLATE_EXAMPLE_HEADING), file=sys.stderr)
            return 0

        if rels:
            dirty = git("status", "--porcelain", "--untracked-files=all", "--", *rels)
            if dirty.strip():
                raise Error("commit or remove these fragments first:\n" + dirty.rstrip())
        CHANGELOG.write_bytes(result["bytes"])
        if rels:
            git("rm", "-q", "--", *rels)
        git("add", "--", "CHANGELOG.md")
        counts = ", ".join("%s %d" % (k, v) for k, v in result["counts"].items() if v)
        print("Wrote '%s' to CHANGELOG.md (%s)." % (result["section"][0], counts))
        print("Removed %d fragment(s) with git rm and staged CHANGELOG.md." % len(rels))
        for line in result["template_changed"]:
            print("Changed the template's example heading '%s' to '%s'."
                  % (line, TEMPLATE_EXAMPLE_HEADING))
        print("Next: review 'git diff --cached', commit, merge to main, then push tag v%s."
              % args.version)
        return 0
    except (Error, ValueError, UnicodeDecodeError) as exc:
        print("build_changelog: error: %s" % exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
