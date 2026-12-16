### Added
- Co-op SHARED and SEPARATE campaigns: each player now sees the other
  player's mouse on the geoscape, the base site pick and the craft destination
  pick. Over the planet it is a small point with a circle around it and the
  player's name, at the same place on the planet whatever each player's
  rotation and zoom. When that place is on the far side of the globe, an arrow
  beside the globe points toward it. When the place is out of your view, an
  arrow at the edge of the screen points toward it. Off the planet it is the
  game's arrow at the same spot of the screen. Where that spot is over your
  planet, the arrow moves out to just past the planet's edge, or when you are
  zoomed in, an arrow at the edge of the screen points toward it. It goes
  away when the other player leaves the globe. PvP opponents do not see each
  other's mouse.
- Co-op: each player has a colour, green for the host and blue for the second
  player. While both are connected, each player's own mouse cursor is drawn in
  their colour on every screen, and so are the other player's cursor and name,
  the other player's pointer and name on the inventory screens, and the "+"
  marks on the geoscape buttons that show where the other player is. Before,
  the pointer, its name and the "+" marks had one colour for every player.
- Co-op: the new option "Show Other Players' Cursors" (Multiplayer options)
  and the key "Show or Hide Other Players' Cursors" (H unless you change it in
  Controls) hide or show the other player's cursor, the inventory pointer
  included.
### Changed
- Co-op SHARED campaigns: the second player now gets the globe at START
  CAMPAIGN and watches the host place the first base. "Downloading map..."
  shows only while the host's world arrives. Then a strip at the top of the
  globe reads "<host> is selecting a site for the new base", with a Disconnect
  button. The second player can turn and zoom its globe but cannot place the
  base or open other screens, sees the base radar circles follow the host's
  mouse, and sees the base name window with each letter as the host types it.
  With the custom initial base option the strip reads "<host> is building the
  base" while the host places the access lift. When the base is named, the
  globe keeps its rotation and zoom, and both start on the host's BEGIN as
  before. The same happens for a second player who joins again during the
  placement, and for a campaign resumed from the save made at START CAMPAIGN,
  which now puts the host back on its site pick. Before, the second player
  waited on "Downloading map..." until the base was named, a second player who
  joined again could not load the world until then while the host got a
  "Save failed (MEMORY)" window each time it asked, and that resumed save left
  the host on a geoscape with no base.
