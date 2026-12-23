### Fixed
- Co-op campaigns: the second player gets the campaign much faster on a slow
  connection. The game sent it in 3 KB pieces and waited for an answer after
  each one, so a large campaign took over a minute and a half at 80 ms of
  delay. It now sends 48 KB pieces.
- Co-op over UDP: a slow connection no longer clogs up. The game sent every
  message again after 60 ms, even when the first copy was still on its way, so
  on a slow link the copies crowded out everything else, the campaign included.
  The wait now follows the connection's own delay.
- Public rooms: a host who quits the game with a room open no longer crashes
  on the way out, and the room leaves the list at once.
- Public rooms: a host who left a game and opened a new room right away could
  end up with two rooms in the list, one of them dead. Now only the new one
  is there.
- Co-op campaigns: the second player no longer misses the debriefing after a
  landing where every alien died in the crash. If the host's campaign arrived
  at the moment they pressed OK on that message, they went straight back to the
  geoscape.
