### Fixed
- Reports: every desync, campaign desync, crash and player report has a file
  of its own. Two reports within the same second used to share one file, so
  one of them was lost and the other could be sent in its place.
- Crash reports work wherever the game is installed. When the game's folder
  had a letter such as é or ä in its name, a crash was never offered as a
  report, and with a letter that Windows does not have in its own language
  setting, such as ж, the memory dump and the crash log were not written.
- Upgrading an old co-op save: every warning and error, and the list of
  changes in the "Save Upgraded" window, can now be translated and is in plain
  words. They were fixed English sentences, also with another language chosen.
  New texts show in English until somebody translates them.
