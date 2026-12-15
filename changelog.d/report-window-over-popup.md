### Fixed
- Co-op campaigns: when the desync and crash report window is open over a
  geoscape window that points at the other player's base (such as a craft's
  destination confirm) and that base is removed, the window under the report
  now closes, and the report window stays on top as it was. Before, the window
  under it stayed open after the base was gone, and its OK read the removed
  base from freed memory and sent an order to fly the craft to the empty spot.
