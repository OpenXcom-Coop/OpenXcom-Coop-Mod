### Fixed
- Co-op SEPARATE campaigns: joining a new campaign over a slow connection
  (about 200 ms ping) no longer shows both players a false desync report. The
  second player's game had compared its own starting world with the host's
  while the host's campaign was still being sent. Both players got the report
  window and the host sent the whole campaign a second time.
