# Changelog

User-facing release notes for OpenXcom Coop Mod. Each pull request adds its
release note as a new file in [changelog.d/](changelog.d/README.md) and does
not edit this file. To cut a release, run
`py -3 tools/release/build_changelog.py --version <version>`: it folds those
files into a new `## [<version>]` section here. Merge that to `main`, then push
the `v<version>` tag. The release pipeline publishes that section as the GitHub
release body. Nightlies use auto-generated notes and do not read this file.

Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Newest first.

## [Unreleased]
### Fixed
- Co-op battles: the host now decides which enemies the second player's soldiers
  see. Before, the second player's game worked this out on its own, so the two
  players could disagree, for example after one of them switched their personal
  lights off at night, and an alien that walked out of view stayed drawn on the
  second player's map for one more step. The battle's desync check now covers what
  each unit sees, and the automatic repair fixes a difference.
- Co-op: when either player changes the shared "UFO Extender accuracy" option
  during a battle, the accuracy number on both players' crosshairs now appears
  or disappears at once. Before, each crosshair kept the old setting until that
  player pressed OK in their own options, or until the next battle.
- Co-op SHARED and SEPARATE campaigns: a soldier recovered from a rescued
  civilian after a battle (mods whose civilians join as recruits) now belongs
  to a player as soon as it is made. In SEPARATE that is the player whose base
  it is sent to. Before, no player's soldier list showed these soldiers. Later
  the second player's game listed some of them as owned (after a rejoin or a
  desync repair, and in SEPARATE after any command), but the host still treated
  them as unowned and refused changes to them, such as a new armor.
- Co-op: when the host presses OK in the battle's options while the other
  player's soldier is moving, the other player is no longer locked. Before,
  the host's game dropped that move halfway, and the other player stayed on
  "Order sent - waiting for the host" with nothing moving and could give no
  more orders. Now the options screen closes at once and the host's battle
  screen applies the new options when the move ends.
- Co-op SHARED campaigns: soldiers that a geoscape event sends now belong to a
  player as soon as they arrive, so they show in that player's soldier lists.
  Before, no player owned them until the world was loaded again. After a rejoin
  or a desync repair the second player saw some of them as their own, but the
  host still treated them as unowned and refused the second player's changes,
  such as a new armor.
- Co-op: joining a lobby is refused when the two players run different builds
  or different mod lists (another mod, another version of a mod, or the same
  mods in another load order), on every join path: the online and LAN server
  lists, Direct Connect (TCP and UDP), saved servers and the password retry. A
  refused join shows the incompatible-mods screen instead of the password
  prompt or a "Connecting..." dialog that never closed. The screen now names
  both builds when they differ, and marks a mod at another version or loaded
  in another order. The joining player's game does the check, so it needs
  this version.
- Co-op SHARED campaigns: a soldier gifted between players during a battle no
  longer duplicates after the mission ends. Transferring a soldier back and forth
  in the battlescape used to leave a second copy of it in the shared roster once
  the mission finished; the shared world now moves the soldier by ownership alone,
  so the roster stays intact.
- Co-op SHARED campaigns: hiring soldiers, scientists, or engineers is no longer
  blocked with "not enough store space" when a base's general stores are full but
  its living quarters have room. Personnel occupy quarters, not stores, so a
  zero-store hire must not be rejected just because existing stores are at capacity.
- Hotseat mode can be started again. Enable it with the new HOTSEAT button on the
  New Battle screen, then press OK to launch — two players share one machine
  (Player 1 commands X-Com, Player 2 the aliens), passing the keyboard each turn
  with a line-of-sight blackout in between. The earlier menu redesign had buried
  the toggle inside the network host dialog with no way to actually begin a battle.
  An optional REACT FIRE toggle appears while hotseat is armed.
- Hotseat can be started in a single-player campaign again. On the Geoscape, open
  OPTIONS > CO-OP, pick HOTSEAT MODE in the HOST window and press ENABLE HOTSEAT.
  The Geoscape stays single player; in the next battle Player 1 commands X-Com and,
  when X-Com ends its turn, Player 2 takes the aliens on the same machine. The
  option had been dropped from the HOST window when hotseat moved to the New
  Battle screen. Hotseat stays on for the campaign's later battles until you press
  DISABLE HOTSEAT in the same window or return to the main menu.
- Mods menu: a base game that asks for a newer OXCE than this build, such as
  X-Piratez, can now be picked in the Base game list. Its warning now reads
  "This mod requires OXCE v... to run correctly. Enable this mod anyway?" and
  has a Yes button beside Cancel. Features the mod takes from the newer OXCE do
  not work on this build. A base game that needs another engine, and any other
  mod that asks for a newer OXCE, is still refused.
- Co-op battles: the joining player's unit up/down buttons (and their keys) now
  move their own soldiers between levels with a flying suit or a grav lift.
  They had been limited to the host, which showed "Only the host can move a
  unit between levels".
- Medals for shooting down UFOs (X-Piratez's "Airgal", X-Com Files' "UFOs Shot
  Down") are no longer given at their top level to every soldier after any
  mission. The engine did not know this medal type, so it awarded every level
  at once. Pilots now earn it when their craft shoots down a UFO, as in newer
  OXCE. Medals already awarded in existing saves are kept.
### Changed
- Crash and desync report screens: OPEN FOLDER opens the reports folder with
  the report zip already selected (Windows and macOS), ready to drag into the
  GitHub issue. REPORT ON GITHUB opens the "Report a problem" issue template.

<!-- Template for the next release section (keep this comment ABOVE the newest
     released section: the notes extractor reads from "## [<v>]" until the next
     line starting with "## ", so a commented heading below a real section would
     leak a dangling "<!-" into the release body):
## [2.0.7] - 2026-XX-XX
### Added
- ...
### Fixed
- ...
### Changed
- ...
-->

## [2.0.6] - 2026-07-31

A maintenance release on top of 2.0.0: the Linux download is a self-contained
AppImage again, plus two co-op crash fixes and clearer soldier-arrival alerts.

### Fixed
- The Linux download is a self-contained AppImage again (as in v1.8.4) instead
  of a bare dynamically-linked binary, so it no longer needs matching system
  SDL libraries or a new-enough glibc to start. Built on an older base (glibc
  2.31) for broad distro support. Run `OpenXcoop-x86_64.AppImage` from the
  extracted folder, next to the data folders (see the bundled `HOW_TO_RUN.txt`).
- Fixed a crash at the end of the month when one of your bases came under
  attack in a co-op game.
- Fixed a crash for the second player when ordered soldiers arrived at a base
  in SHARED mode. Soldier-arrival alerts now list every incoming soldier for
  both players and label each with its owner's name.

## [2.0.0] - 2026-07-28

The first official release since v1.8.4, and the biggest update the mod has
had: a brand-new SHARED campaign mode, host-authoritative saving, an automatic
save upgrader, in-game voting, and a long list of desync, crash and item-loss
fixes. Windows x64, Windows XP (32-bit) and Linux packages now ship together
with every release.

### Added
- **SHARED co-op campaign** — a second co-op mode where both players run one
  world together: shared bases, funds, research, manufacturing and craft.
  Either player can command any craft, fly interceptions and dogfights, and a
  battle can mix soldiers from both players in a single squad. The campaign
  type is chosen at NEW GAME (Solo / Co-op (Separate) / Co-op (Shared)).
  Includes a periodic desync checksum with automatic repair, live economy
  refresh, and a landing broker so simultaneous craft arrivals stay ordered.
- **Save upgrader** — saves from older versions (including legacy v1.8.4 co-op
  saves) are detected on load and upgraded in-game, step by step, to the
  current format; mid-battle saves are supported. Solo saves are never
  touched.
- **Host-authoritative saving** — the host's save now embeds the client's
  world, making it the single authority for both players' campaigns; clients
  resume straight from the host's copy, so there is no more guessing which
  machine has the "right" save.
- **Multiplayer voting** — in-game vote dialogs (for example, voting to abort
  a battle), with matching lobby improvements.
- **Clipboard paste** — text fields accept paste (Ctrl+V) on Windows, Linux
  and macOS.
- **Skirmish co-op lobby** — NEW BATTLE co-op is redesigned around a
  host-driven lobby with a BATTLE SETTINGS screen and a join popup shown over
  the lobby; battles in progress can be rejoined.
- **Soldier gifting and transfers** — gift soldiers to the other player
  (optionally with their gear), including a reworked in-battle gifting flow,
  and transfer soldiers between players with rollback if the receiver cannot
  take them.
- **Server browser** — the server list can aggregate multiple rendezvous
  servers.
- **Geoscape ally indicator** — your partner's craft and bases are marked on
  the globe.
- **Off-turn scanner indicators** in battle while it is not your turn.
- **Crash reporting** — crash logs are actionable and minidumps are written
  next to them.
- Text labels in the Add Server menu and a Hotseat tooltip in the Host menu.

### Changed
- The neutral side in battle is reported as "Outsiders Activity" instead of
  "Alien Activity".
- The main menu shows a readable version block (coop version plus the OXCE
  engine version), and official releases drop the channel suffix.
- Equipment stored at the other player's bases is hidden from your own
  equip screens.
- Release packaging: the Windows x64, Windows XP i686 and Linux x86_64
  packages are built, tested and published together, and every package now
  includes the co-op art, a working official-server `rendezvous.json` and
  `LICENSE.txt`.

### Fixed
- Geoscape sync no longer floods the connection: position updates ride a
  last-write-wins lane, packet queues are thread-safe, and the "TX queue
  full" / multi-second-ping stalls are gone.
- Purchases and transfers between players: fixed a use-after-free when
  transferring a craft with crew; the receiver validates the target base
  before acknowledging, so goods are no longer silently lost; restored the
  dropped transfer notification; a transfer can no longer be applied twice;
  and a client's out-craft keeps its co-op destination across a host save.
- Battlescape item sync: battles no longer lose or duplicate items across
  machines, and a proximity-grenade blast no longer sweeps every loose item
  off the other player's floor.
- Mid-battle disconnects: a peer dropping mid-battle no longer freezes the
  game (or dumps you into a lobby), the host is no longer trapped behind the
  reconnect dialog, and "Waiting for host to resume" can no longer strand a
  client forever.
- Returning to the main menu tears the co-op session down cleanly, fixing
  crashes and palette corruption after leaving a battle.
- SHARED mode: mission sites and waypoints keep a consistent lifecycle on
  both machines, and UFO/mission detection stays in parity.
- SEPARATE mode: duplicate mission ids are de-duplicated at the snapshot
  sender.
- Chryssalid zombies no longer double-spawn in co-op battles.
- The cursor no longer misbehaves during the other player's turn.
- Craft status stays in sync between players.
- Password-protected lobbies can be joined — and left — cleanly.
- Co-op menu entry points no longer crash when no save is active.
- Fixed a crash when unloading a weapon at a base.
