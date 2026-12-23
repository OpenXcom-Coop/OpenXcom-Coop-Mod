### Changed
- Co-op PvP campaigns (one player on X-COM, the other on the aliens) now run as
  one world on the host's machine, whichever side the host plays, as SHARED and
  SEPARATE campaigns already do. Before, each player's game kept its own world,
  and the host's game held a copy of the other player's from certain moments.
- PvP campaigns: the alien player's globe now shows X-COM as the aliens know it.
  An X-COM base appears once a UFO has found it, and an X-COM craft while it is
  within detection range of a UFO or an alien base. Every UFO, mission site and
  alien base is shown. Before, every X-COM base and every X-COM craft in flight
  was always shown, and an alien base only once X-COM had found it.
- PvP campaigns: the alien player no longer has a base of its own, and the
  window of an X-COM base on its globe has only Cancel. Before, "Go to Base" in
  that window opened a base of the alien player's own.
- PvP campaigns: the alien player no longer gets X-COM's "Lost in service",
  medal and promotion windows after a battle.
- PvP campaigns: both players now see the base defence screen, with the same
  shots and the same result. The X-COM player presses the buttons. Before, the
  alien player did not see it.
- PvP campaigns: the alien player now gets a message when its forces destroy an
  X-COM base with an attack on an undefended base or with missiles. Before, the
  base disappeared from its globe without a message.
- PvP campaigns with the host on the aliens: the X-COM player now gets an "under
  attack!" message when a base without defences is attacked and no battle
  follows. Before, that player was told only the result.
- PvP campaigns saved with an older version are upgraded when the host loads
  them and confirms, and the original file is kept. A campaign that version 2.0.6
  or older saved in the middle of a battle while the host played the aliens is
  still refused.
- A SHARED campaign lobby no longer accepts the Alien team. Start a SEPARATE
  campaign to play as the aliens.

### Fixed
- PvP campaigns with the host on the aliens: what the X-COM player bought,
  built or researched, and the month's income, no longer goes back to an earlier
  state when that player rejoins or when the host saves and quits after a lost
  connection.
