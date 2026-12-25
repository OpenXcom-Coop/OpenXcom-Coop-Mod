### Fixed
- Co-op over PRIVATE (TCP): only a player who passed the password can do
  anything to the host's game. Before, a modified client could skip the
  password, read the campaign or throw the host out of its own session.
- Co-op: a garbled network message no longer ends the game. The host or the
  joiner only loses that connection. This covers both ways to connect, the
  server list and the search for games on the local network.
- Co-op over PRIVATE (TCP): a web browser, a port scan or a connection that
  breaks off no longer closes the host's lobby or shows "has left the server",
  and a silent connection no longer keeps the friend from joining.
- Custom Battle: the sides picked in the lobby stay when the friend joins with
  a password, and when a friend leaves the lobby. Before, a battle with the
  host as the aliens became a co-op battle, and the host read that the friend
  "has left the server" while the friend was joining.
- Co-op: YES on "Kick this player?" no longer kicks the next player when the
  one it was about has already left.
