### Fixed
- Co-op: when the other player leaves while the host has the CO-OP lobby open
  over a running campaign or battle, the host now gets the "Waiting for ... to
  reconnect" window at once, with Save & Quit and Abandon Game. Before, Resume
  Game led to a globe on which the clock stood still without a word, or to a
  battle that the host could play on alone.
- Co-op: the other player can come back while the host still has that lobby
  open. Before, they ended in an empty lobby and never got into the game.
- Co-op campaign: when the connection broke while the host had that lobby open,
  the host's campaign could close without a chance to save.
- Public games: after a player left a running campaign and came back, the CO-OP
  lobby offered the host Start Campaign and the other player no way back to the
  game. Both now get Resume Game.
