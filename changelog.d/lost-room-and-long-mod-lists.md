### Fixed
- Co-op: a game hosted as PUBLIC (UDP) or PRIVATE (UDP) is opened again by
  itself when the matchmaking server is restarted or the connection to it
  breaks off. Before, the lobby went on waiting although nobody could find or
  join the game any more, and one processor core ran at full load. When the
  server stays away for a minute, the host goes back to the host window and
  reads why.
- Co-op: when the other player has left a running campaign or battle, the
  host's game waits for the matchmaking server for as long as it takes, and the
  other player can come back once it is there again. Before, a battle was ended
  after a minute without the server, and a campaign waited for a player who
  could not come back.
- Co-op: joining by IP address over UDP works with a long list of mods (about
  20 or more). It had always said "No game was found", and the game was missing
  from the server browser on the local network. When the mods differ, the list
  of differences is shown.
