### Fixed
- Joining a game from the server list no longer stays on "Connecting..." for
  good now and then. It happened when the host's game was busy at the moment
  of the connection.
- Hosting: when the other player leaves the lobby and the game cannot be
  listed again, a loaded campaign stays open. The host goes back to the host
  window and reads why. Before, the campaign was closed without being saved.
- Running co-op campaigns and battles: when the other player is gone and no
  room can be opened for them, the waiting window says why nobody can join,
  and the game keeps trying. Before, the host waited without a word, or for
  a player who could not come back.
- The server list: REFRESH, another server, or opening the list again asks at
  once, even while an earlier request is still open. A late answer no longer
  replaces a newer one or shows the rooms of another server.
- ADD SERVER and DIRECT CONNECT say that the address of the host is missing.
  Before, a server without an address was saved, and joining failed with a
  message about the network.
