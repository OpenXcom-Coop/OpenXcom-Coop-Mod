### Fixed
- Public and private UDP games: a game that is closed in the moment in which the
  other player gets through to it no longer crashes on the way out. This goes
  for the host and for the player who joins.
- A host who presses DISCONNECT in that moment has left the game. Before, it
  went on in the background, and a message over the HOST window said that the
  player had joined.
