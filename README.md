# OpenXcom Coop

[![CI][ci-badge]][ci-url]
[![Latest release][release-badge]][release-url]
[![Discord][discord-badge]][discord-url]

[ci-badge]: https://github.com/OpenXcom-Coop/OpenXcom-Coop-Mod/actions/workflows/ci-main.yml/badge.svg?branch=main
[ci-url]: https://github.com/OpenXcom-Coop/OpenXcom-Coop-Mod/actions/workflows/ci-main.yml
[release-badge]: https://img.shields.io/github/v/release/OpenXcom-Coop/OpenXcom-Coop-Mod
[release-url]: https://github.com/OpenXcom-Coop/OpenXcom-Coop-Mod/releases/latest
[discord-badge]: https://img.shields.io/badge/Discord-join%20the%20community-5865F2?logo=discord&logoColor=white
[discord-url]: https://discord.com/invite/bdVWN5dsCn

Co-op for two to four players for "UFO: Enemy Unknown" ("X-COM: UFO Defense")
and "X-COM: Terror From the Deep". Play a whole campaign or a custom battle with
friends over the internet or a LAN, or take turns on one machine in hotseat mode.

OpenXcom Coop is built on [OpenXcom Extended (OXCE)](https://github.com/MeridianOXC/OpenXcom).
Single-player play and OXCE mod support work as they do in OXCE. The
co-op layer is added on top.

## Features

- **Two to four players** in every mode. Hotseat is for two.
- **Two campaign modes.** Co-op (Separate) gives each player their own bases,
  funds and research in the same world. Co-op (Shared) runs one set of bases,
  funds, research, manufacturing and craft for all players. In both, a squad
  can mix soldiers from all players.
- **Co-op custom battles** from the New Battle screen.
- **Player versus player** in teams, as a custom battle or as a Separate
  campaign: some players command X-COM, the others the aliens.
- **Hotseat** on one machine: Player 1 commands X-Com, Player 2 the aliens.
- **Turn modes.** Players act in parallel during their side's turn, or in the
  traditional one-after-the-other order.
- **Connections.** Online server browser, LAN discovery, and Direct Connect by
  IP address. Games can be password protected.
- **Mod support.** Works with large mods such as The X-Com Files and UNEXCOM.

## Download

| Channel | Platforms | Link |
|---|---|---|
| Stable | Windows 64-bit, Windows XP 32-bit, Linux x86_64 (AppImage) | [Latest release][release-url] |
| Nightly | The above plus macOS Apple Silicon | [Nightly build](https://github.com/OpenXcom-Coop/OpenXcom-Coop-Mod/releases/tag/nightly) |

The nightly build is published from `main` after every merge. It has the
newest fixes and may have new bugs.

All players need the same build and the same mods in the same load order.
The game refuses the join otherwise and lists the mods that differ.

## Install

1. Extract the download into its own folder.
2. Copy the game data from your own copy of the original games. The packages
   contain no X-COM game data.
   - UFO: Enemy Unknown / X-COM: UFO Defense into `UFO/`
   - X-COM: Terror From the Deep into `TFTD/`

   Each folder needs at least `GEODATA`, `GEOGRAPH`, `MAPS`, `ROUTES`,
   `SOUND`, `TERRAIN`, `UFOGRAPH` and `UNITS`. Steam installs keep these in
   `Steam\SteamApps\common\XCom UFO Defense\XCOM` and
   `Steam\SteamApps\common\X-COM Terror from the Deep\TFD`. Do not use data
   from modded installs such as XcomUtil.
3. Start the game from that folder. Each package's `HOW_TO_RUN.txt` names the
   file to run on that platform.

Mods go in the `mods` folder of your OpenXcom user folder and are turned on
under **Mods** in the main menu.

## Play together

### Join a game

Everybody joins the same way for every kind of game:

1. **New Battle** > **COOP** opens the **SERVER BROWSER**. Enter your player
   name. For a saved campaign it has to be the name you had there.
2. Pick the host's game from the list, or press **Direct Connect**, enter the
   host's IP address and port (61008 by default) and press **JOIN**.
3. Press **OK** on "You have joined". You are in the lobby now.
4. Press **READY** when you want to start. You can take it back until the host
   starts.

A game has four places, and the list shows how many are taken. Nobody new can
join after the start.

### Campaign

1. Host: **New Game** > **Co-op (Shared)** or **Co-op (Separate)** > pick the
   difficulty > **OK**.
2. Host: in the host window, pick the visibility (private TCP, private UDP or
   public UDP), add a password if you want one, and press **START HOST**.
3. The others join the game. Everybody presses **READY**, the host too.
4. Host: press **START CAMPAIGN**, then **OK** to confirm.
5. Place the first base.
   - Shared: the host places it, and the campaign begins.
   - Separate: every player places their own. When everybody has one, the host
     presses **BEGIN**.

To continue a saved campaign, the host picks the save from **Load Game** in
the main menu and presses **START HOST**. Everybody who played in it has to
join under the same name. When everybody has pressed **READY**, the host
presses **RESUME CAMPAIGN**.

### Custom battle

1. Host: **New Battle** > **COOP** > **Host** > **START HOST**.
2. The others join the game.
3. Host: for a player versus player battle, click a player's row in the lobby
   to move them to the other team. Every split is possible.
4. Host: press **BATTLE SETTINGS** and set up the mission on the New Battle
   screen. Press **EQUIP CRAFT** there and choose your soldiers.
5. The others: press **EQUIP CRAFT** in the lobby and choose your soldiers. A
   player who does not has none in the battle.
6. Everybody presses **READY**. The host has that button on the New Battle
   screen too, and then presses **OK** there to start.

### Rules to know

- **Soldiers.** Each player commands their own soldiers, and nobody else can
  sack, transfer or rename them. You can give a soldier to another player.
- **Places in a craft.** In Separate campaigns and custom battles they are
  dealt in turn, the owner of the craft first: 14 places are 7 and 7 for two
  players, and 5, 5 and 4 for three. In a Shared campaign there is no limit for
  each player.
- **Turns.** In parallel turns everybody acts at the same time, and the aliens'
  turn begins when everybody has pressed END TURN. In traditional turns one
  player acts after the other.
- **Time on the globe.** The slowest chosen speed counts, and time stands still
  while somebody has another screen open.
- **Landing.** In a Shared campaign everybody is asked, and the first YES lands.
  In a Separate campaign the owner of the craft decides. The final mission
  needs a YES from everybody.
- **Ending a battle early.** ABORT needs a YES from every player who still has
  a living soldier. In a player versus player battle the alien side can
  surrender at any time.
- **When somebody leaves** or loses the connection, the game waits and says for
  whom. That player joins again under the same name and has their soldiers
  back, and the game goes on by itself when everybody is there. The host can
  also save the game and quit.
- **When the host leaves,** the game ends for everybody. The host has the save
  and can go on from it later.

### Hotseat

Hotseat plays on one machine. Player 1 commands X-Com and Player 2 the aliens.

- Custom battle: on **New Battle**, press **HOTSEAT**, then **OK**.
  **REACT FIRE** turns on reaction fire between the players.
- Solo campaign: on the Geoscape, press **OPTIONS** > **HOTSEAT**, then
  **ENABLE HOTSEAT**. The same button then reads **DISABLE HOTSEAT** to turn it
  off.

## Help and bug reports

- Questions and play sessions: [Discord][discord-url]
- Bugs: [open an issue](https://github.com/OpenXcom-Coop/OpenXcom-Coop-Mod/issues).
  Attach the desync or crash report the game saved, and say which campaign
  mode you were playing.
- Release notes: [CHANGELOG.md](CHANGELOG.md)

## Building from source

Windows (Visual Studio 2022): open `src/OpenXcom.2010.sln` and build
**Release | x64**. All dependencies are in `deps/`. See
[how_to_build_coop_mod.txt](how_to_build_coop_mod.txt) for Win32 and static
builds. For full rebuilds, build serially; parallel compilation can run the
compiler out of heap.

Linux and macOS: CMake. See
[`.github/workflows/ci-main.yml`](.github/workflows/ci-main.yml) for the exact
packages and commands CI uses on each platform, and [README-OSX.md](README-OSX.md)
for macOS notes.

Upstream OpenXcom's [compiling guide](https://ufopaedia.org/index.php/Compiling_(OpenXcom))
covers the shared SDL 1.2 dependencies.

## Contributing

- Branch from `main` and open a pull request against `main`. CI builds the
  Windows, Windows XP and Linux packages and runs the co-op test suite on
  each pull request.
- The co-op test harness drives two to four real game instances from Python. See
  [tools/coop_test/README.md](tools/coop_test/README.md).
- Add each player-facing change as a new release note file in
  [changelog.d/](changelog.d/README.md), one file per pull request, and do not
  edit [CHANGELOG.md](CHANGELOG.md). To cut a release, run
  `py -3 tools/release/build_changelog.py --version <version>`, merge its
  result to `main`, then push the `v<version>` tag. The release notes come from
  that version's section of CHANGELOG.md.

## Credits and license

OpenXcom Coop is built on [OpenXcom](https://github.com/OpenXcom/OpenXcom) by
the OpenXcom team and [OpenXcom Extended](https://github.com/MeridianOXC/OpenXcom)
by Meridian and its contributors. Co-op code is by the
[OpenXcom Coop contributors](https://github.com/OpenXcom-Coop/OpenXcom-Coop-Mod/graphs/contributors).

Licensed under the GNU GPL v3. See [LICENSE.txt](LICENSE.txt). Uses modified
code from SDL\_gfx (LGPL) with permission from its author, and a modified copy
of [libjuice](libs/libjuice/README.md) (MPL 2.0). X-COM game data is not
included and remains the property of its owners.
