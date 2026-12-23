### Fixed
- A base always keeps a name. When you emptied the name field and clicked
  elsewhere, the base had no name, and in a Shared or Separate campaign the
  other player then got an old copy of the campaign instead of the current one
  at the next repair or join. Now an empty field brings the old name back, and
  a save that already holds a base without a name works again.
- Co-op: a base name typed quickly by the second player no longer loses
  letters.
- Co-op: when a copy of the campaign for the other player cannot be made, an
  older copy is no longer sent in its place.
- Co-op: the mod's own files work when the user folder has a letter such as
  é, ñ or ж in its name, for example because the Windows account has one.
  Before, the player name, the added servers, the filters and the last
  addresses were not kept, and automatic reports could not be sent.
- Co-op: a damaged cursor message from the other player no longer ends your
  game. It is ignored.
- NEW BATTLE: Enter starts the battle and nothing else. Before, it also opened
  the co-op screen over the battle.
- Co-op: the globe and the battle map stop moving when you let go of an arrow
  key or a globe arrow while the chat is open. Before, they kept moving, even
  after the chat was closed.
- Reports: when the text of a bug report or feature request cannot be saved to
  disk, a short notice says so as the form closes. Before, the text was lost
  without a word when the game closed, and the game tried to save it again many
  times a second.
- Reports: the Windows or Linux account name is now also taken out when it has
  an apostrophe in it, and out of home folders under /var/home.
