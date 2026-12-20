### Changed
- The engine is now OpenXcom Extended 8.7.1. It was 8.4.2. Mods that need
  OXCE 8.5, 8.6 or 8.7 now load, and the fixes and modding features of those
  upstream versions are included.
- Mods are checked more strictly when the game loads them, as upstream OXCE
  does since 8.5.1 and 8.7.1. A mod that names a research topic or an item
  script that does not exist now stops with an error message. Before, it
  loaded. For this reason X-Com Files needs version 4.2 (3.9 and 4.1 no
  longer load) and the 40K ROSIGMA submod needs version 3.3 (3.1 no longer
  loads).
- The arrows that reorder research projects in the base's research list are
  hidden by default, as in upstream OXCE. Before, they were always shown. To
  show them, set "oxceBaseResearchReorder: true" in options.cfg.
- Co-op campaigns: sending anything to another base now costs at least 1, the
  price the transfer screen shows. Before, a transfer between two bases at the
  same spot was free.

### Added
- Co-op campaigns now handle these mod features of OXCE 8.5 to 8.7 on both
  players' machines:
  - Event lists on a research topic, a manufacturing project or a soldier
    transformation. The event is picked once, by the host. In a SEPARATE
    campaign it belongs to the player whose base or soldier caused it.
  - Research topics that keep their item while the research runs and give it
    back afterwards. Both players see the same item count when the research
    starts, is cancelled or finishes.
  - A mod's transfer price factor. The host charges the price the transfer
    screen shows.
  - The count of craft lost in dogfights on the Statistics screen. In a SHARED
    campaign the second player sees it rise at once, in a SEPARATE campaign
    after their next join.
  - Voice sets. A soldier has the same voice on both machines, and a voice
    picked on the voice screen, at a base or in a battle, reaches the other
    player.
