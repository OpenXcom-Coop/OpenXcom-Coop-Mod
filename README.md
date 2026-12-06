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

Two-player co-op for "UFO: Enemy Unknown" ("X-COM: UFO Defense") and
"X-COM: Terror From the Deep". Play a whole campaign or a custom battle with a
friend over the internet or a LAN, or take turns on one machine in hotseat mode.

OpenXcom Coop is built on [OpenXcom Extended (OXCE)](https://github.com/MeridianOXC/OpenXcom)
8.4.2. Single-player play and OXCE mod support work as they do in OXCE. The
co-op layer is added on top.

## Features

- **Two campaign modes.** Co-op (Separate) gives each player their own bases,
  funds and research in the same world. Co-op (Shared) runs one set of bases,
  funds, research, manufacturing and craft for both players, and a squad can
  mix soldiers from both.
- **Co-op custom battles** from the New Battle screen, including player versus
  player battles where one side commands the aliens.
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

Both players need the same build and the same mods in the same load order.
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
under **Mods** in the main menu. The [mod portal](https://openxcom.mod.io/)
lists hundreds of them.

## Play together

The two players need different names. Every new player starts as "Jane
Kelly", so change yours in **PLAYER NAME** on the server browser
(**New Battle** > **COOP**) before you join.

### Join a game

The partner joins the same way for every kind of game:

1. **New Battle** > **COOP** opens the **SERVER BROWSER**.
2. Pick the host's game from the list, or press **Direct Connect**, enter the
   host's IP address and port (61008 by default) and press **JOIN**.
3. Press **OK** on "You have joined". You wait in the lobby until the host
   starts.

### Campaign

1. Host: **New Game** > **Co-op (Shared)** or **Co-op (Separate)** > pick the
   difficulty > **OK**.
2. Host: in the host window, pick the visibility (private TCP, private UDP or
   public UDP), add a password if you want one, and press **START HOST**.
3. Partner: join the game.
4. Host: press **OK** on "has joined the game", then **START CAMPAIGN**, then
   **OK** to confirm.
5. Host: place your first base.
   - Shared: press **RESUME** to start.
   - Separate: the partner places their own first base. Then press **BEGIN**.

To continue a saved campaign, the host picks the save from **Load Game** in
the main menu. The host window opens, so press **START HOST**. When the
partner has joined, press **RESUME CAMPAIGN** and then **RESUME**.

### Custom battle

1. Host: **New Battle** > **COOP** > **Host** > **START HOST**.
2. Partner: join the game.
3. Host: press **OK** on "has joined the game". For a player versus player
   battle, click a player's row in the lobby to move them to the other team.
4. Host: press **BATTLE SETTINGS**, set up the mission on the New Battle
   screen and press **OK**. The battle starts for both players.

### Hotseat

Hotseat plays on one machine. Player 1 commands X-Com and Player 2 the aliens.

- Custom battle: on **New Battle**, press **HOTSEAT**, then **OK**.
  **REACT FIRE** turns on reaction fire between the players.
- Campaign: on the Geoscape, press **OPTIONS** > **CO-OP**. Set the visibility
  list to **HOTSEAT MODE** and press **ENABLE HOTSEAT**. The same button then
  reads **DISABLE HOTSEAT** to turn it off.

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
- The co-op test harness drives two real game instances from Python. See
  [tools/coop_test/README.md](tools/coop_test/README.md).
- Add player-facing changes to the `[Unreleased]` section of
  [CHANGELOG.md](CHANGELOG.md). A release is cut by pushing a `v<version>` tag,
  and the release notes come from that version's section.

## Credits and license

OpenXcom Coop is built on [OpenXcom](https://github.com/OpenXcom/OpenXcom) by
the OpenXcom team and [OpenXcom Extended](https://github.com/MeridianOXC/OpenXcom)
by Meridian and its contributors. Co-op code is by the
[OpenXcom Coop contributors](https://github.com/OpenXcom-Coop/OpenXcom-Coop-Mod/graphs/contributors).

Licensed under the GNU GPL v3. See [LICENSE.txt](LICENSE.txt). Uses modified
code from SDL\_gfx (LGPL) with permission from its author. X-COM game data is
not included and remains the property of its owners.
