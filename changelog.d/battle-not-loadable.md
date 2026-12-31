### Fixed
- Co-op battles: a battle that the second player's game cannot load, because
  their copy of a mod misses a map file, no longer leaves both players waiting
  forever. Both now read who cannot load it and which file is missing. A
  landing is called off and the campaign goes on, a custom battle ends. A base
  defense, the next part of a mission and a battle that runs already wait until
  that player is back with the file (issue 495).
