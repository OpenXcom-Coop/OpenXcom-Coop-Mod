### Fixed
- Co-op custom battles: a player whose own battle is still loaded and who joins
  another player's game now comes into that player's lobby. The game asks
  first, "Leave your battle and join?", because the own battle ends when the
  other player's game lets you in. No keeps the battle, and so does a join that
  fails. Before, the own battle was gone without a question and the player had
  to place the first base of a new campaign, or it stayed loaded under the
  other player's lobby with a Resume Game button.
- Co-op custom battles: after "Server error. Connection closed." the second
  player is now in the main menu, whatever window was open over the battle.
  Before, the player stayed in the other player's battle without a connection.
- Co-op: the background sound of a battle now ends when the player leaves for
  the main menu or the server list, or loses the connection. Before, it went on
  playing there.
