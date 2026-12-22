### Fixed
- Co-op campaigns: the geoscape now uses far less of the internet connection.
  Before, the host's game sent the whole map to the other player hundreds of
  times per second, even when nothing on it had changed, which could take
  several gigabytes per hour. Now it sends the map when it changes.
- Co-op over UDP: two connected games no longer keep answering each other's
  connection packets while nothing happens.
