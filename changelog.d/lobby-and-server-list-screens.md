### Fixed
- Hosting, joining and saved servers: a port with too many digits, or an empty
  one, no longer closes the game or uses another port than the one shown. The
  game says that the port is not valid (1 to 65535), and you stay on the
  screen.
- Co-op campaigns: DISCONNECT and then CANCEL in a running campaign no longer
  throws the unsaved progress away. The game now asks first: SAVE & QUIT,
  ABANDON GAME or CANCEL.
- ADD SERVER and FILTER: only the button or the OK key adds a server or saves
  the filters. Any key did it before, and Escape closed the server list too.
- FILTER shows the saved filters instead of "any" everywhere, so changing one
  no longer resets the others, and the server list says how many games the
  filter hides.
- Saved servers: removing one of two servers that differ only in the port
  removes the one you picked.
- The lobby says that all players are connected and who acts next. It kept
  saying "Waiting for players". The hint about switching teams no longer shows
  in a resumed game, where the teams are fixed.
