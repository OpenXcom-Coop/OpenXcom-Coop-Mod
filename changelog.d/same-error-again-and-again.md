### Fixed
- An error that the game survives but that comes back all the time no longer
  fills the "crashlogs" folder. A run now writes at most three files for the
  same error and counts the rest in the game's log, which goes into a crash
  report. Before, such an error wrote hundreds of files a second.
