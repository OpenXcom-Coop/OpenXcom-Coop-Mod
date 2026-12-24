### Fixed
- Co-op battles: a connection that ends while a player's game compares its copy
  of the battle no longer counts as a desync. When the host's game closed or
  dropped out at that moment, the second player got a desync report on top of
  "Server connection lost", although both battles were equal. The same moment
  could also leave values out of a battle the host was saving: the whole
  battle is now written as a co-op battle.
