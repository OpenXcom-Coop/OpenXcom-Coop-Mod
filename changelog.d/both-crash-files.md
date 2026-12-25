### Fixed
- Crash reports: when the game survives an error and a later one ends it, the
  report now holds the memory dump and the log of both. It had held the first
  error only, and nothing but a log was kept of the one that ended the game.
  This is one report and one message, as before.
- Crash reports: the game now also saves a memory dump and a log, and offers a
  report, when it runs out of stack memory or is ended from within its own
  code. It had closed without a trace.
