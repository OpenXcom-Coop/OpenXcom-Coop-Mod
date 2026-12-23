### Fixed
- Co-op SEPARATE and PvP campaigns: when a production finishes a unit and
  starts the next one, the materials, craft and engineers it takes now leave
  the second player's game in the same hour. Only the host's stores had
  changed, which raised a desync report and made the second player's game load
  the whole campaign again after every unit but the last.
- Co-op campaigns: the second player now sees the days left on a facility under
  construction go down each day. The number had stayed where it started until
  the facility was finished.
- Co-op campaigns with a mod whose research topics rule out others: when a
  finished topic ends a running project, the project now ends for the second
  player on the same day, and its scientists and the item it studied come back.
  Before, the second player saw it running until the game sent the whole
  campaign again.
