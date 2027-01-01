### Fixed
- A player whose computer went to sleep, crashed or lost the network without a
  word now counts as lost after 15 seconds on every kind of connection. Over a
  direct connection the other player used to wait without an end (#484).
- A direct connection no longer keeps a whole processor core busy while the
  game waits (#491).
- A player with a slow or frozen connection no longer holds up the host's
  battle, and no message to that player is thrown away while the player stays.
