### Fixed
- PvP battles: the second player's game no longer crashes at the start of a
  battle when the crash of the UFO killed one of the aliens it plays. The
  equipment screen could open on the dead alien.
- Co-op battles: when the second player leaves while both are on the first
  equipment screen, the host is told at once and can save and quit. In a battle
  that started with a dead alien the window came only with turn 1. When the
  second player was already back by then, nothing could close it.
- Co-op battles: when the game cannot repair a battle whose two copies differ,
  the second player is told so and gets a Disconnect button. It read "Waiting
  for host to resume the game.", or showed nothing, with no way to leave.
- Co-op battles: when a step of the battle gets lost on its way to the second
  player, the host sends the battle again, as after every other difference.
  The second player's battle stood still for good. A game that stands still for
  a moment also no longer loses messages.
- Co-op battles: the second player's game refuses impossible values from a
  modified host. They could crash it or fill its memory.
- Hosting a co-op campaign under another player name than the one that created
  it now says who can host it. The window read "Go to Geoscape to begin the
  co-op mission.".
