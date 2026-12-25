### Fixed
- Running co-op campaigns and battles: while the host waits for the other
  player and the matchmaking server does not answer for a minute, the waiting
  window says that nobody can join and why, until the server answers again.
  Before, it went on waiting as if the game could still be found.
- The same window only advises what the host can do there. When another program
  uses the host's port, it says to close that program. Before, it also advised
  to choose another port, or another visibility, which only the host window
  has.
- Public and private UDP games: a host who closes the game in the moment in
  which its room is opened again, about a second after the other player has
  left, no longer gets a crash on the way out.
- A host who presses DISCONNECT in that moment is no longer found on the local
  network with a game that is closed.
