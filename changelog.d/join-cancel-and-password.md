### Fixed
- Co-op: a join you cancel is over at once. Before, an address that did not
  answer froze the game for about 20 seconds when you pressed JOIN again, and
  closed the lobby without a word if you hosted a game instead. A cancelled
  UDP join could still put you into the host's game, or show "Connection
  closed." over your own lobby.
- Co-op: when the join after a cancelled one fails, the game says why. Before,
  "Connecting..." closed and nothing else happened.
- Co-op over PRIVATE (TCP): CANCEL at the password prompt takes you back to
  the screen you joined from and frees the place at the host. Before, you
  landed in a lobby of your own, and nobody else could join the host.
- Co-op over UDP: Direct Connect and saved servers ask for the password of a
  game that has one. Before, the game answered "Incorrect password." without
  asking.
- Co-op over PRIVATE (TCP): a password goes only to the host you typed it for.
  Before, the password of your own last game, or of the last host, was sent to
  the next host you joined. Joining a game with a password again now asks for
  it again, as it does over UDP.
