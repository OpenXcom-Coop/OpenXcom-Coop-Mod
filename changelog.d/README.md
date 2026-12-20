# Release note fragments

Each pull request with a player-facing change adds its release note here as
ONE new file. Pull requests no longer edit [CHANGELOG.md](../CHANGELOG.md), so
open pull requests do not conflict with each other on it.

## Rules

- Add one new file, `changelog.d/<short-topic>.md`. Give it a unique name that
  says what changed, for example `client-unit-up-down.md` or
  `shoot-down-medals.md`.
- Never edit another pull request's file, and never edit the `[Unreleased]`
  list in `CHANGELOG.md`.
- The file's first line is `### Added`, `### Fixed` or `### Changed`.
- The player-facing bullet(s) follow, in the style of the entries in
  `CHANGELOG.md`: start with `- `, say what the player sees now and what
  happened before, wrap lines at about 78 characters and indent continuation
  lines by two spaces.
- A pull request with notes in two groups puts the second heading and its
  bullets below the first.

Example, `changelog.d/client-unit-up-down.md`:

```markdown
### Fixed
- Co-op battles: the joining player's unit up/down buttons (and their keys) now
  move their own soldiers between levels with a flying suit or a grav lift.
  They had been limited to the host, which showed "Only the host can move a
  unit between levels".
```

## Cutting a release

`tools/release/build_changelog.py` folds every fragment, and any bullets still
under `[Unreleased]`, into a new `## [<version>]` section of `CHANGELOG.md`
and removes the fragments with `git rm`. Within a group, the newest fragment
comes first. Preview the section first, then write it:

```powershell
py -3 tools/release/build_changelog.py --version 2.0.7 --dry-run
py -3 tools/release/build_changelog.py --version 2.0.7
```

Merge the result to `main`, then push the `v<version>` tag. The release
workflow publishes that section as the release notes.
