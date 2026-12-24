### Fixed
- Co-op: when both players leave at the same moment, the host now gets where it
  wanted to go: to the main menu after Abandon Game or Save & Quit, and to the
  host window or the server list after Disconnect in the lobby. Before, the
  host could end on an empty screen with the window "Waiting for ... to
  reconnect", or with that window over the host window.
- Co-op ironman campaigns: the host's Save and Abandon Game writes the campaign
  also when the other player leaves at the same moment. Before, that window
  came instead of the save, and Abandon Game in it left without saving.
