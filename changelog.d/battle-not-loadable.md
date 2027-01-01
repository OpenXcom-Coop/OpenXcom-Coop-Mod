### Fixed
- Co-op battles: when another player's game cannot load a battle, because that
  copy of a mod misses a map file, the host no longer waits forever. Everybody
  reads who cannot load it and which file is missing. A landing is called off
  and the campaign goes on, and a custom battle ends. A base defense, the next
  part of a mission and a running battle wait until that player is back with
  the file (#495).
