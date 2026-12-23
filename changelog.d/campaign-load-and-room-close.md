### Fixed
- Co-op campaigns: the second player gets the campaign much faster on a slow
  connection. The game sent it in 3 KB pieces and waited for an answer after
  each one, so a large campaign took over a minute and a half at 80 ms of
  delay. It now sends 32 KB pieces.
- Public rooms: a host who quits the game with a room open no longer crashes
  on the way out, and the room leaves the list at once.
- Public rooms: a host who left a game and opened a new room right away could
  end up with two rooms in the list, one of them dead. Now only the new one
  is there.
