### Added
- Co-op: a host takes in up to three other players, over TCP and over UDP. Each
  has a place of its own. When one of them leaves or is lost, the others stay
  connected, and the game waits until the missing player is back (#63, #492).

### Fixed
- Co-op: a host over UDP takes players again after it has refused one.
- Co-op: a player without a name is told so and is not let in.
