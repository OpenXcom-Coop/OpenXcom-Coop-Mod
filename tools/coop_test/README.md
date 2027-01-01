# Coop test harness

Autonomous, two-client testing for the coop mod. A small command server built
into the game lets Python drivers spawn real game instances, drive them through
menus / saves / lobby / geoscape / battle, read live state, and assert that host
and client stay in sync. No human input, no external mod, no pre-existing save.

## Requirements

- A built `bin/x64/Release/OpenXcom.exe` (see the top-level build docs).
- Python 3.8+ on Windows or Linux.

On Linux, build with CMake and stage the game where the tests look for it. The
UFO data is only linked. Run the script again after every build:

```
sh tools/ci/stage_data.sh <folder with the UFO data>
export SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy
python3 tools/coop_test/boot_check.py
```

`windows_only_tests.json` lists the tests of things that only the Windows build
has, with the reason. Everything else runs on both systems. A hung game leaves
the stacks of its threads as text when `gdb` is installed.

## Quick start

```
python tools/coop_test/boot_check.py          # single-instance smoke test
python tools/coop_test/test_geoscape_sync.py  # two instances, geoscape sync check
```

Each driver spawns its own game window(s), runs, and tears them down. Windows
are small (640x400) and never grab the mouse, so you can keep working while a
test runs.

## How it works

- In-game server: `src/CoopMod/TestServer.{h,cpp}`. It starts only when the
  `OXC_TEST_PORT` env var is set, so it is inert in normal play. It listens on
  `127.0.0.1:<port>` and speaks newline-delimited JSON.
- Threading: a socket IO thread does I/O only and queues commands into a
  mutex-guarded inbox. A per-frame pump in `Game::run()` drains the inbox on the
  main thread, runs the command against the real game objects, and queues the
  JSON reply. All game-state access is therefore race-free.
- Handlers invoke the real `State` methods (`Profile::buttonOK`,
  `BuildNewBaseState::placeAt`, `UnitWalkBState`, ...) rather than faking SDL
  input, so a command exercises the same path a human click would.
- Driver side: `harness.py` provides `GameClient` (spawn + socket +
  `cmd`/`ok`/`wait_for`) and `make_user_dir` (a hermetic, isolated user folder).

```
Python driver  --JSON+newline-->  TestServer IO thread  --inbox(mutex)-->
  pump() (main thread)  -->  execute()  -->  real game objects  -->  outbox  --reply-->
```

Two game instances also connect to each other over the real coop link
(`connectionTCP`); that link is what the tests actually exercise.

## Isolation (runs on any machine)

`make_user_dir()` writes a fresh minimal `options.cfg` (see `HERMETIC_OPTIONS`)
that pins the stock `xcom1` master with no external mods, intro/audio/mouse
capture off, and a 640x400 window. OpenXcom defaults every other key and
resolves data (`UFO`/`TFTD`/`standard`/`common`) from the exe's own directory.
No local config is read and no save is needed: the tests bootstrap a brand-new
campaign each run.

## Tests with three or four games

A file that starts more than two games says so in a line `GAMES = 3` or
`GAMES = 4` at the start of a line. The runners read it: CI gives such a test a
whole machine, `run_parallel.py` and `tools/ci/run_local_suite.ps1` run these
tests last, on half as many lanes. `tools/ci/many_games.json` names the green ones under
`"run"`. The others wait there with a reason and are left out, except when they are
named on the command line. A new file goes into one of the two lists.

`party.py` starts a host with one, two or three clients and drives them
together: `Party(tag, players)`, then `start_campaign("shared")`,
`start_campaign("separate")` or `start_battle(turn_mode)`. A seat is a player's
number, 0 is the host. `seat(n)` is one game, `wait_all` waits for every game,
`assert_worlds_equal` and `assert_battles_equal` compare all of them, and
`slow`, `cut`, `freeze`, `drop`, `leave` and `rejoin` do something to one player.
The test command `session_seats` tells who plays, as one game knows it. Fault
commands take a `"seat"` on the host. `OXC_PARTY_PLAYERS=2` runs a party file
with fewer games than it names.

## A game that crashes

With `--log-dir` the runner reads the log of every test that has passed. When one
of its games crashed by itself, the test is red: a game that crashes while the test
closes it is easily missed. A file that crashes a game on purpose has the line
`CRASHES_A_GAME = True`.

## Silent players

`run_parallel.py --silent 1` runs the existing files with two more players who
join and do nothing (`silent.py`): players 3 and 4, or players 2 and 3 with
`--silent 2`, where the test's client is player 4. At the end of a test the
worlds of all four must be equal. The test files stay as they are: with
`--silent 2` the harness exchanges the numbers of players 2 and 4 in every
command and answer, so a test always finds its client at seat 1. Only what a
test reads from a save, a log or a report has the real number, that is
`harness.CLIENT_SEAT`. A file that cannot run this way says why in a line
`SILENT_SKIP = "reason"`. The runner prints these files and their reasons.
With `--silent-players 1` only one more player joins, so three games run instead
of four: player 3 in the first way, player 2 in the second.

## Everybody plays

`everybody_plays.py --players 4 --mode shared` lets every player press things at
random at the same time: on the globe, in the bases and in battle. After each
round all games are compared, and nobody may have asked for a repair. Modes:
`shared`, `separate`, `battle` (a custom battle), and with some players as the
aliens `pvp` (a campaign) and `sides` (a custom battle). `--rounds`, `--presses`
(per player and round) and `--minutes` say how long it runs. It prints its seed,
and `--seed` presses the same things again. Start it by hand, no runner takes
it. All presses are in `presses.txt` next to the host's log.

## Everybody fights

`everybody_fights.py --battles 10 --rounds 8 --presses 40` plays custom battles of
four players by random moves, one after the other, each to the page after the battle:
all together and in teams, at the same time and one player after the other. The units
start close to each other, and everybody attacks what it sees. All copies are
compared after each round, and the results on the page. With `--away 30` a player
leaves in 30 of 100 rounds, or its game is killed, and comes back. A failed battle
prints every field that differs and the command that plays it again. `--only
XXAA/traditional` plays one kind, `--players 3` the kinds for three. Start it by hand, no runner takes it. Ten battles
take about 10 minutes.

## Everybody works

`everybody_works.py --players 4 --mode shared --months 4` runs one campaign in
which every player gives real orders at the same time: buy, sell, hire, research,
produce, build, transfer, new bases, crews, craft in the air, dogfights, landings,
votes, the speed of the clock. After each round all worlds are compared, and the
clock has to go on for everybody. Modes: `shared` and `separate`. `--orders` (per
player and round), `--minutes` and `--seed` as above. Four months take about 10
minutes. Start it by hand, no runner takes it. All orders and their answers are in
`orders.txt` next to the host's log.

## An evening

`everybody_evening.py --mode shared --minutes 25` plays one campaign with four
players from the lobby to the final mission, all at random: join, leave and change
sides before START, orders of everybody at the same time, attacks on bases, and
battles of random moves, each to its end. At moments nobody chose a player leaves
by the menu or is killed and comes back, and once at least the host presses SAVE &
QUIT and everybody goes on from the save. After each part all games are equal,
nobody asked for a repair, no window stays and the clock runs. Modes: `shared`,
`separate` and `pvp` (`--sides XAXA`: seats 2 and 4 play the aliens). `--players 3`
plays it with three. With `--one-leaves` too, a fourth player leaves the lobby for good
before START, and the players behind move up. `--months`, `--seed` as above. Start it by hand, no runner takes it. What every player did is
in `evening.txt` next to the host's log.

## Tests

- `boot_check.py` - single-instance install smoke test.
- `test_geoscape_sync.py` - two instances; geoscape host/client sync check.
- `test_gift_fresh.py` - gifting a soldier (ownership change) on a fresh campaign.
- `test_bug_fixes.py` - owner resolution, notice display, dialog flicker, etc.
  Exposes `bootstrap_fresh_session()` and `own_base()` reused by other tests.
- `test_gift_rollback.py` - host-save-is-authority rollback of a gift, both directions.
- `test_report_two_players.py` - one game: the reports of two players wait side by side, and their windows come one after the other.
- `test_party_abort_vote.py` - three players: everybody with a living soldier is asked whether to give up the battle, one NO is enough to go on, a player without a living soldier is not asked.
- `test_party_battle_repair.py` - three players: one player's copy of the battle goes wrong, only that player gets it again, and both reports name the player.
- `test_party_full_craft.py` - four players fill the Skyranger, everybody equips and walks out, and the soldiers go home with their owners.
- `test_party_lines.py` - three players: a copy of the world that the host holds back for one player, and the messages that wait for a player on a slow line, hold up nobody else.
- `test_party_slow_line.py` - four players, one of them on a slow line: orders, the start of a battle, steps and turns, nobody loses the session.
- `test_party_wounded_vote.py` - three players: an order given while the host is asked about the fatally wounded waits once, names the host, and runs when the battle goes on.
- `test_party_traffic.py` - three players, one month: every world is equal after each order, and the host does not send more than 600 kB to a player.
- `test_party_seats.py` - one player is slow, silent, dropped and back, or leaves and joins again; the others stay as they are.
- `test_silent_player.py` - a player who does nothing holds nobody up: three days of a Separate campaign, a battle with traditional and with parallel turns, an abort vote.
- `test_server_browser.py` - rendezvous-server combobox state (offline path).
- `test_server_list_screens.py` - ADD SERVER, FILTER, DIRECT CONNECT and HOST: keys, saved filters, removing a saved server, invalid ports, missing addresses.
- `test_server_list_requests.py` - the room list while an earlier request is still open: REFRESH, the list opened again, another server.
- `test_room_not_opened_again.py` - no room can be opened for the next player, or the open one is out of reach: the lobby of a campaign or battle, and a running campaign.
- `test_party_rooms.py` - four games: one room, public or on the local network, brings in every player of the lobby, one of them over the relay, and the one who is missing in a battle.
- `test_party_rooms_bad_line.py` - a custom battle of four players in a public room whose lines lose packets and drop out (`bad_line.py`): lost while the battle is sent, a turn with dropouts, the host's own line down. `--long` adds a player who is lost again on the way back.
- `test_party_rooms_bad_line_campaign.py` - the same for a Shared campaign of three players: lost while the world is sent, days with dropouts, lost in a landing. `--long` adds two lost players at once and the host's own line down on the globe.
- `test_player_arrives_too_late.py` - a player gets through to a game in the moment in which the host leaves or either game is closed.
- `test_lobby_lines.py` - the lobby's line and team hint in each kind of lobby, and leaving a running campaign from the HOST window.
- `test_lobby_details_line.py` - the funds, bases and crafts of each player in the lobby are right, and the same on both machines.
- `test_lobby_ready.py` - a campaign, a resumed campaign and a custom battle start only after every player has pressed READY, and a changed setting takes READY back. The host stays READY when the last guest leaves. In every other test the games press READY by themselves (`auto_ready`, switched on by `GameClient.connect`).
- `test_player_name_missing.py` - nobody hosts or joins without a player name: HOST in the server list, the HOST window, DIRECT CONNECT and a saved server.
- `test_host_name_new_campaign.py` - a new campaign is hosted under the saved name without a visit to the server list, a saved campaign under the name of its host.
- `test_save_many_players.py` - a campaign with three or four players is saved at a format of its own, two-player saves keep theirs.
- `test_lobby_many_players.py` - four games: the same four rows on every machine, READY of each, who gets a window and who a chat line at a join, a leave and a return, and four names in the save.
- `test_lobby_seat_moves.py` - three games: the middle player leaves the lobby and the last one moves to that place, READY and DETAILS go with the player.
- `test_lobby_random_actions.py` - four games do random things in the lobby: join, leave, disappear, change sides and settings, READY, START, another save or kind of game. After each one all lists say the same, and START is there exactly when everybody is READY. A short run over TCP and in a public room. `test_lobby_random_actions_udp.py` is the same over direct UDP. A long one by hand: `test_lobby_random_actions.py tcp udp room --actions 200 --seed 5`. The last line names the seed of the run.
- `test_solo_battle_many_players.py` - three games: a custom battle that the host began alone goes on with three, the soldiers are dealt at CONTINUE BATTLE, every joined player walks one.
- `test_battle_save_many_players.py` - three games: the save of a custom battle names its players, and goes on only with them, each with the own soldiers.
- `test_resume_many_players.py` - three games, Shared and Separate: the resumed lobby waits for everybody of the save and refuses a stranger and a name that is taken.
- `test_chat_many_players.py` - four games: each line once on every machine, chat of the own side, a long line, a player who left.
- `test_custom_battle_many_squads.py` - three games: every player brings a soldier to a custom battle.
- `test_skirmish_battle_turn_control.py` - a battle reached the skirmish way
  (NEW BATTLE > COOP > lobby > BATTLE SETTINGS > OK) must run the coop turn-init
  handshake: `battleInit` on both machines, exactly one with `coopTurn==2` +
  `activeSync`, disjoint selectable sets, and a walk driven from the simulation
  owner reaching the peer. Prints every sub-condition of the init gate
  (`BattlescapeState.cpp:1284`) on failure, and prints the pre-drain snapshot -
  the state that gets mistaken for "skirmish never turn-inits".
- `test_campaign_then_skirmish_debrief.py` - after a co-op campaign has populated
  the client's time-sync cache, a later Skirmish in the same process must retain
  its `monthsPassed == -1` marker and leave debriefing for the main menu rather
  than the geoscape.
- `test_skirmish_debrief_disconnect.py` - after a Custom Battle has reached its
  debriefing screen, a client disconnect must leave the host on that debriefing
  and must not reopen `LobbyMenu` underneath the disconnect notice.
- `test_script_battle_values.py` - every battle value that a mod script can
  change (stats, movement type, move costs, maximum armor, indicators, item
  levels, inventory move cost) stays equal on both machines, with two test mods
  under `mods/Coop_Script*Values_Test`. Reads them with `battle_script_values`.
- `test_ufo_notice.py` - when one player detects a UFO, the peer gets the notice
  too (both `UfoDetectedState` popups); checks both directions.
- `test_client_zero_disk.py` - host-save authority: after a full session with
  aggressive autosaves and host/client saves through the real save funnel, the
  client's user dir contains zero `.sav`/`.asav`/`.data` files (and the host
  dir no `.data` sidecars - world blobs live in memory + the host .sav embed).
- `test_new_campaign_flow.py` - redesigned campaign flow e2e: Solo/Co-op New
  Game split (D1 solo-hosting refusal), host-driven lobby + START CAMPAIGN,
  parallel base building, coop markers + locked player list.
- `test_resume_flow.py` - resume e2e: menu load -> host window -> resume
  lobby, wrong-name refusal, registered client with an empty user dir gets its
  world back (roster + markers intact).
- `test_rejoin_flow.py` - mid-session hard-kill -> host freeze dialog ->
  direct rejoin (no lobby) -> RESUME; roster intact, zero-disk.
- `test_coop_base_equip_visibility.py` - issue #33: items a player reserved by
  equipping soldiers at a base must not appear as free/available equipment to a
  peer visiting that base, nor to the owner when the reserving soldier is a
  stripped co-op guest; checks all four host/client directions.
- `test_coop_transferred_equipment.py` - two scenarios for a vanilla-transferred
  equipped soldier. (1) conservation: the transfer must not duplicate the gear -
  the world-wide item total is unchanged and the client-base equip screen shows
  the same number of item instances to the visiting host as to the client.
  (2) the two equip screens must agree: with "Alternate craft equipment
  management" ON, a soldier equipped with a weapon in each hand + rockets in the
  backpack is transferred to the peer base and seated on the peer's craft; the
  co-op trade confirmation must not fail (see below), and
  `Bases > Soldiers > Inventory` and `Bases > Equip craft > ... > Inventory` must
  then show the same items in the same slots on the soldier AND the same free
  items on the ground pane.

  The confirmation check is the regression guard for the double-book bug:
  `TransferItemsState::completeTransfer()` (the immediate, non-ACK-gated path)
  applies the funds debit, the source-store removal and the co-op limit
  decrements locally, then sends the same `"transfer"` packet the ACK-gated
  `createPendingTransfers()` sends. The peer's `transfer_completed` used to
  re-apply all of it via `Base::removePendingTransfers()`, whose store
  re-validation then found nothing left to remove and failed outright - CoopState
  552 "Failed to remove items from your base." on the sender while the receiver
  had already added the goods, with the pending-transfer list never cleared. The
  packet now carries `already_applied`, echoed back in the ACK, and the sender
  only clears its pending list for that path.
- `test_coop_transfer_equipment_option.py` - the "Alternate craft equipment
  management" option drives transfer behaviour: OFF strips the soldier's gear
  (empty layout at the peer base), ON keeps its loadout. Runs both modes.
- `test_coop_quarters_accounting.py` - the base that HOUSES a soldier is the one
  that pays for it. A transfer keeps the soldier in the SENDER's roster (tagged
  `coopBase` = the destination), and `Base::getUsedQuarters()` skips soldiers
  with `coopBase != -1` on a real own base. Moves THREE soldiers each way - one transfer would not
  have caught the roster being pruned between moves.
- `test_coop_peer_equip_screens.py` - a transferred soldier must keep its full
  loadout on BOTH equip screens at a peer's co-op base. `deployXCOM` numbered
  item `coopID`s only in its craft branch, so base-inventory items all kept
  `coopID 0`; the craft's `coopItems` manifest (written from that same screen)
  was all-zero too, and `BattleUnit::hasCoopItem` collapsed into a TYPE-only
  match - `placeItemByLayout` then refused a visitor's OWN weapon whenever the
  peer had ever equipped that item type on that craft. Asserts (a) no deployed
  soldier's layout items are left on the ground, (b) both screens put the same
  items in the same slots, (c) both hold the same item instances (`all`), and
  checks all of it at a plain own base first, so a coop-only divergence fails
  while stock behaviour is left alone. Deliberately does NOT assert ground-pane
  equality - the two screens deploy different unit sets (all base soldiers vs.
  the craft crew) and loose weapons auto-chamber ammo, both of which reproduce
  with no coop base in sight.
- `test_coop_guest_craft_seat.py` - taking a guest soldier OFF a craft at a
  peer's co-op base must stick across a trip to the geoscape. `Soldier::
  _coopCraft` is the persisted guest seat and a co-op base is rebuilt from it on
  every entry, but `SoldiersState`/`CraftInfoState`/`CoopState` only ever wrote
  it inside `if (soldier->getCraft())` - so an unassign left a stale craft id and
  the next rebuild re-seated the soldier. Runs both directions (host visiting the
  client's base and vice versa).
- `test_coop_transfer_equipment_counts.py` - with the option ON the gear's item
  counts actually move, immediately (0-hour transfer, matching the instant
  soldier move): the sending base's stored count drops and the receiving base's
  stored count rises by the same amount, world total conserved. OFF moves
  nothing.
- `test_save_upgrade.py` - in-game Save Upgrader units/e2e on synthetic legacy
  fixtures (`fixtures/synth.py`): SchemaDetector classification table
  (dual / dual+saveID / embed / sidecar / solo / current / unknown-future /
  malformed), the disk-less self-test, the DUAL 1->2 runner e2e (backup naming +
  original preserved, upgraded header/body shape + embedded client world),
  embed + sidecar recovery, and the negatives (mid-battle refused, gamemode
  mismatch refused, skip-client warns + 0 client worlds).
- `test_coop_alien_launcher_item_loss.py` - issue #74: an alien firing a blaster
  launcher must not disturb anyone else's items on the peer. The replayed shot
  named its weapon by TYPE plus `BattlescapeState::_hand` - a sticky string only
  a local hand-button click ever writes, so an AI actor's shot carried whatever
  hand the sender's player last used. The peer looked in the wrong hand and then
  fabricated a `new BattleItem` to shoot with, which (a) has no ammo, so the peer
  never spent the blaster bomb the shooter spent, and (b) post-increments
  `SavedBattleGame::getCurrentItemId()`, so the receiver's item-id counter ran
  ahead of the sender's for the rest of the battle and every id in the protocol
  then denoted a different instance on the two machines. Asserts the FULL item
  census (id -> type + owning unit) is identical on both machines after the shot,
  that the soldier's launcher never changes hands, and that a freshly spawned
  item still gets the SAME id on both. Runs the launcher in the claimed hand
  (control, passes pre-fix) and in the other one (the AI case, red pre-fix).
- `test_coop_inventory_item_theft.py` - issue #74, the REPORTED SYMPTOM end to
  end. Chains the two halves: (1) the alien's shot drifts the two machines'
  item-id spaces apart (see above), so the same logical item now carries
  different ids on each; (2) a soldier then DROPS its own blaster launcher - a
  mundane mid-battle action - and on the peer `moveCoopInventory`'s (id, name)
  lookup lands on ANOTHER soldier's launcher, which
  `TileEngine::itemMoveInventory` re-owners onto the ground. Result before the
  fix: `client: the VICTIM soldier 1 had its blaster launcher (item 79) moved
  from (1, 'STR_RIGHT_HAND') to (-1, 'STR_GROUND') by the peer's replayed
  inventory action - nobody touched it`, while the host still shows it in hand.
  The drop matters: `itemMoveInventory` only re-owners an item whose destination
  is the ground, so a hand-to-hand move corrupts the slot but not the owner.
- `test_coop_pvp_blaster.py` - issue #74 in the REPORTER'S setup: a PvP skirmish
  (`coop_gamemode` 2/3, a human on the alien side) where the alien player fires a
  blaster launcher. Blast item destruction is vanilla - `DT_HE` sets
  `ToItem = 1.0f` (Mod.cpp), and a launcher's armor 40 loses to a power-200 bomb
  - but it was applied on the HOST only: `TileEngine::hitUnit` early-returns
  `true` on a client, which short-circuits both item tests inside
  `TileEngine::explode`, and (unlike `TileEngine::hit`) explode was never brought
  under host authority. Before the fix: `host destroyed 32 items, client
  destroyed 1`, the host's X-COM squad stripped of gear the peer still sees.
  The host now ships the destroyed set as `explode_items` and the client applies
  exactly that, removing nothing of its own accord. Uses `lobby_set_team` to pick
  the PvP mode.
- `test_coop_blast_item_damage.py` - the same blast in a SHARED battle. Passes
  before AND after the fix, because a power-200 bomb is so far above a launcher's
  armor 40 that every item in radius dies on any roll, and point-blank it kills
  the squad, after which the death path converges both machines anyway. Kept as
  a coverage check; it settles nothing on its own. `I74_BLAST_RANGE` moves the
  alien out (default 2 = point-blank), but at range terrain absorbs the blast.
  **SHARED: measured, understood, deliberately NOT guarded by a test.**
  `TileEngine::explode` draws `damage = type->getRandomDamage(power_)` once per
  TILE from each machine's own RNG stream, and both machines DO evaluate the item
  loop. Instrumenting one blast, same tile, same explosion:

      host  : tile=45,39,1 damage=279 overkill=0 [80:STR_BLASTER_LAUNCHER(a40,ground)]
      client: tile=45,39,1 damage=109 overkill=0 [80:STR_BLASTER_LAUNCHER(a40,ground)]

  The streams are wildly apart, but they only DISAGREE about an item when its
  armor falls between the two rolls. A blaster bomb (power 200, radius 10) has no
  such band - every covered tile rolls hundreds, everything past the radius rolls
  nothing - so both machines destroy an identical set. Measured: 15/24 seeded
  armor-40 items destroyed, on both, three runs, with AND without the fix.
  Only a weak blast produces a straddle band: a STR_GRENADE (power 50) against
  armor-40 items did diverge (`host 8/8, client 0/8`, twice) - but that is ONE
  roll per tile, so ~30% of runs destroy nothing and the test fails itself. CI
  duly failed it. Three test shapes were tried and all three were discarded:
  marginal-single-tile (flaky), low-armor (passes unfixed - both destroy
  everything), multi-tile-strong-blast (passes unfixed - no straddle band).

  Note also `overkill=0` on BOTH machines above: the CARRIED-item branch
  (`bu->getOverKillDamage()`) did not fire at all, so it is not the cause it
  looks like either.

  So SHARED's exposure is real but narrow and probabilistic, where PvP's is
  deterministic and severe (host 32 items vs client 1). The fix covers both
  identically - it is gated on `getCoopStatic() && getHost()` with no gamemode
  condition - and `test_coop_pvp_blaster.py` is the regression guard. A SHARED
  guard would need a weak-blast geometry with enough independent straddling tiles
  to be reliable; not attempted further.
- `test_save_upgrade_flow.py` - the load-gate + full flow on a REAL save: a real
  campaign save is stripped into a legacy DUAL pair; loading it through the real
  `LoadGameState` must hit the upgrade dialog (not load as solo); then the
  upgraded save loads through the menu -> resume lobby and a fresh client rejoins
  with the exact name and is served its world (roster intact, zero-disk).

### JOINT campaign tests

A JOINT campaign is ONE host-authoritative world shared by both players (bases,
funds, research, manufacture, crafts), each player keeping control of their own
soldiers in battle. SEPARATE (the classic two-mirrored-economies mode) is
unchanged and is what every test above still exercises.

**Use `joint_fixture.py`** - do not hand-roll the bring-up:

```python
js = joint_fixture.bring_up("jbuy", (48670, 48671, 47970))  # host/client/coop ports
host, client = js.host, js.client
try:
    ...
    js.finish()          # world equality + the replica's zero-disk invariant
finally:
    js.shutdown()
```

- `bring_up(tag, ports)` - host creates a JOINT campaign, client joins, the host
  streams the authoritative world, both settle on the geoscape. Cleans up its own
  processes if bring-up throws.
- `assert_world_equal(host, client, tag)` - **the JOINT promise, asserted**: a
  deep compare of both machines' introspection dumps (funds, tech, and per base
  in INDEX order: coords/coopBaseId/facilities/stores/transfers/research/
  productions/craft identity+status/free personnel/roster with `ownerPlayerId`).
  Wired into every JOINT test's final state. Polls, because an in-flight
  `joint_apply` is a legitimate transient skew. Known-volatile fields are excluded
  **with reasons** - see the module docstring before adding to it.

| test | proves |
|---|---|
| `test_joint_flag.py` | campaignType JOINT end-to-end + save YAML round-trip |
| `test_joint_bootstrap.py` | the client adopts the streamed replica; no mirror bases; replica saves refused |
| `test_joint_resume.py` | save -> reload -> rejoin re-streams the world |
| `test_joint_purchase.py` | the `joint_cmd`/`joint_apply` protocol + funds authority |
| `test_joint_sim.py` | host-only simulation; the replica's sim is frozen; month-end sync |
| `test_joint_commerce.py` | sell / hire / cross-base transfer / containment |
| `test_joint_research.py`, `test_joint_manufacture.py` | research + manufacture start/allocate/cancel, incl. the two-players-one-project race |
| `test_joint_facilities.py`, `test_joint_newbase.py` | facilities, dismantle, sack; atomic new-base creation + base-index lock-step |
| `test_joint_craft.py` | shared craft command + interception; the host sims the dogfight, both machines spectate the same fight |
| `test_joint_deploy.py`, `test_joint_battle.py` | mixed-owner squads: control split follows soldier ownership; post-battle worlds identical |
| `test_joint_landing.py` | the landing broker asks the seat that gave the order |
| `test_joint_refresh.py`, `test_joint_resync.py` | live screen refresh on apply; desync detect -> auto-repair |
| `test_shared_equip_transfer.py` | equipping + moving soldiers around a SHARED world: real drag-drop equipping, both equip screens agree, a craft seat sticks when cleared, a second base built, then an intra-world `transfer` shared_cmd - the soldier arrives at the right base **unassigned from any craft**, with its layout intact and its **owner unchanged** (only a gift changes ownership), identically on both machines |
| `test_joint_world_equal.py` | the equality helper itself, **including a negative control** |
| `test_joint_disconnect.py` | client killed with a command in flight -> no half-apply; rejoin restores one world |
| `test_joint_month_run.py` | the long run: 2 month ends + a battle in one campaign |
| `test_shared_world_equal.py` | the equality helper itself, **including a negative control** |
| `test_shared_disconnect.py` | client killed with a command in flight -> no half-apply; rejoin restores one world |
| `test_shared_month_run.py` | the long run: 2 month ends + a battle in one campaign |
| `test_shared_production_unit_sync.py` | a finished unit of a running 40x batch reaches the client's stores in the hour the host makes it, on an ordinary hour and in the month-roll hour, with no repair resync |
| `test_separate_campaign_core.py` | focused schema-3 Separate core: named unified world, full single-player Monthly Report income, and the global eight-base cap |
| `test_separate_campaign_ui.py` | focused Separate UI: foreign-base permissions, purple mini-base border, direct globe navigation, and BASES selecting an own base |
| `test_separate_campaign_soldiers.py` | focused Separate personnel: foreign-base arrival cleanup, owner-prefixed popup, and private Soldier List views |
| `test_separate_campaign_craft.py` | focused Separate craft: owner-filtered crew icons/list and the two-player 7+7 Skyranger quota |
| `test_separate_campaign_dogfight.py` | focused Separate interception: locally owned craft rows, concurrent owner-only dogfight windows, and host-authoritative craft/UFO damage sync |
| `test_separate_campaign_radar.py` | own and foreign Separate bases have equivalent radar detection rates with identical facilities and UFO distance |
| `test_separate_campaign_component_contract.py` | SeparateCon player/faction/research save component and build integration |
| `test_separate_campaign_research_ownership_contract.py` | research is player-name scoped by default and instantly copied only in Shared Research mode |
| `test_separate_campaign_profiles.py` | live private-default and instant-shared research policies plus faction comparison |
| `test_separate_campaign_legacy_research_contract.py` | old global Separate discoveries migrate once to the host profile only |
| `test_separate_campaign_research_query_contract.py` | player/base-scoped research queries with safe solo/Shared fallback |
| `test_separate_campaign_research_availability_contract.py` | research dependencies, unlocks and repeatable bonuses use the base owner's tree |
| `test_separate_campaign_research_sharing_option_contract.py` | the single host-authoritative Shared Research toggle is disabled by default |
| `test_separate_campaign_research_faction_warning_contract.py` | different faction/difficulty selections recommend and apply private research after initial base placement |
| `test_separate_campaign_research_completion_contract.py` | completed research is recorded for the base owner and mirrored through the authoritative completion packet |
| `test_separate_campaign_facility_damage.py` | host-authoritative facility damage produces the same final layout on both peers |
| `test_separate_campaign_mission.py` | owner-only landing prompt and crash-free client YES battle start |
| `test_two_landings_at_once.py` | a YES that reaches the host while a landing, a base defence or the final mission starts opens no second battle; the craft is asked about again after the battle (Separate and Shared) |
| `test_separate_single_world.py` | full end-to-end Separate integration, including save/resume; retained as the slower aggregate regression |
| `test_separate_world_ids.py` | the client's copy holds the host's ids for crafts, soldiers and UFOs, and every unit of a production, random items included, in the hour the host makes it |
| `test_separate_single_world_contract.py` | build-independent source guard for Separate host battle authority, wire isolation, ownership policy, funding and the global base cap |
| `test_inventory_rename.py` | a new name given in the inventory screen of a base reaches the other player, Separate and Shared, from the client and from the host |
| `test_separate_visitor_actions.py` | a visitor at another player's base: sack/rename go through the host, no local reorder, destination capacity, rearm refused with a message, one base order, 9+ base mini strip |
| `test_separate_four_names.py` | a player list of four in two games: the waiting windows of host and client name everybody without a first base and BEGIN comes only after the last, a fourth of the starting money each, and the transfer list names the owners of the bases |
| `test_separate_month_money_table.py` | the month end of a Separate campaign with two, three and four players: every wallet, the bonus, the report's Player Costs and the world's income and expenditure against the formulas |
| `test_separate_month_of_four.py` | four games: orders of all at the same moment, a battle with soldiers of all four, the month's end against the formula, a save, and a resume that waits for the last player |
| `test_separate_orders_of_three.py` | three games: an order belongs to the player who gave it, the refusal reaches only that player, read marks and gifts name the right player |
| `test_separate_player_gone_on_globe.py` | three games: the last player's game dies while the second has a purchase window open; both waiting windows name the player, the clock stands, and the window goes on after the return |
| `test_separate_research_of_three.py` | three games: private research stays with the player whose base did it, shared research reaches all |
| `test_separate_one_leaves_lobby.py` | four games: the third player leaves the lobby before START, the fourth moves up, and the three get the shares, wallets and seats of a campaign for three, through a battle, a month, a save and a resume |
| `test_separate_start_of_four.py` | four games: BEGIN waits for the last first base and names who is missing, uploads side by side, the first world and the starting money of four |
| `test_separate_third_players_base.py` | three games: the last player's base is visited, defended with guests, lost and built again; a soldier is given away during the battle; who is asked, who reads what, who pays |
| `test_separate_third_players_craft.py` | three games: the last player's craft lands with guests while the second player is in a base; who commands whom, who can sell the loot, and whose base screens open |
| `test_separate_to_whom.py` | three games: the gift window has a button for each other player, and the list of bases of a transfer names their owners |
| `test_separate_owner_screens.py` | the production, research and prisoner overviews, the soldier window, the first containment check after a load and INTERCEPT in the UFO tracker lead each player to its own bases and missions only |
| `test_separate_owner_notices.py` | fuel, craft ready and dogfight notices reach the owner of the base or craft; the buttons of the "we can now ..." windows open an own base; the monthly psi training window lists own soldiers only |
| `test_partner_mark_in_base.py` | a player's "+" on the partner's geoscape sits on BASES while that player is in a base, also when a notification, the Intercept window or an event opened the base screen (SHARED, UDP) |

The 40K/ROSIGMA tests are local-only: `local_only_tests.json` keeps them out of every runner's discovery, and without their mods they exit non-zero with a "needs ... at <path>" message.

#### PvP campaigns

A PvP campaign (a Separate campaign with one player on the Alien team) is one world
on the host's machine, whichever side the host plays. Use `pvp_fixture.py` for the
bring-up.

| test | proves |
|---|---|
| `test_shared_campaign_alien_pick_refused.py` | a new Shared campaign lobby refuses every Alien team pick with a dialog; Separate and Custom Battle lobbies keep theirs |
| `test_pvp_campaign_alien_world.py` | the client plays the aliens: its machine holds the host's one world, its X-COM commands are refused, a rejoin and a save keep it; its globe shows every change on the host within a second, also while the clock stands |
| `test_pvp_campaign_alien_globe_rules.py` | what the alien player's globe shows, checked on the machine that runs the world |
| `test_pvp_campaign_alien_player_globe.py` | the same rules on the alien player's own globe: every UFO, site and alien base, X-COM bases once found, X-COM craft in detection range |
| `test_pvp_campaign_alien_player_screens.py` | the alien player's Geoscape screens: dead buttons, UFO and mission windows |
| `test_pvp_campaign_alien_info_screens.py` | the alien player's Ufopaedia, tech tree, lists and notes show nothing of X-COM's; the Funding screen shows X-COM's real funding |
| `test_pvp_campaign_hyperwave_ufo_alert.py` | the alien player's UFO window always has the hyper-wave details, and it stops the host's clock at once |
| `test_pvp_campaign_progress_kept.py` | the X-COM player's funds, purchase, research and facility survive a client rejoin and a host reload |
| `test_pvp_campaign_desync_check.py` | a changed fund on the client is reported once per machine and repaired after the start, a battle, a rejoin and a reload; after a battle the wounded soldier leaves its craft on both machines without a desync; a loaded PvP save offers no hotseat |
| `test_pvp_campaign_world_rules.py` | X-COM's soldiers, wallet, research and radar in both layouts; the X-COM player fills the whole craft, also after a rejoin, a second hosting and a reload; hired and event soldiers are the X-COM player's; a running campaign that the host leaves and hosts again stays PvP, its next battle and both players' lobbies included, a co-op one stays co-op, and the host's new lobby reads RESUME CAMPAIGN however late its network thread starts |
| `test_pvp_campaign_endings.py` | both players see X-COM's ending; the alien player's report in X-COM's debt months |
| `test_pvp_campaign_final_mission.py` | the final mission's endings, won and lost, also when the ending reaches the client before the battle's last events |
| `test_pvp_base_defense_screen.py` | both players see the base-defence window with the same shots; only the X-COM player presses its buttons |
| `test_pvp_old_save_upgrade.py` | older PvP saves upgrade to one world in both layouts, the original file untouched, and resume |
| `test_pvp_host_aliens_start.py` | the host plays the aliens: the start, with drops before and after the X-COM player's first base |
| `test_pvp_host_aliens_resume.py` | the host plays the aliens: saves made during the start resume |
| `test_pvp_dogfight.py` | the X-COM player's dogfight in both layouts: a craft shot down in it is gone on both machines with its crew's return, a pilot's experience reaches the X-COM client, only the X-COM player sees the fight |
| `test_pvp_host_aliens_geoscape.py` | the host plays the aliens: X-COM's actions, notices, radar, dogfight and save on the host's Geoscape |
| `test_pvp_host_aliens_month.py` | the host plays the aliens: autosaves, an event and the month end with one wallet |
| `test_pvp_host_aliens_notices.py` | the host plays the aliens: X-COM's notice of a found alien base reaches the X-COM player only |
| `test_pvp_host_results.py` | in both layouts research from a despawned site, an event and a story arc, and the items of a random production, are on the other machine at once, without a repair; only the X-COM player gets the arc's article; the hours of X-COM's transfers count down on both machines alike |
| `test_pvp_host_aliens_landing.py` | the host plays the aliens: the X-COM player's landings and final mission |
| `test_pvp_battle_target.py` | the host plays the aliens: a battle keeps its mission site as its target |
| `test_pvp_host_aliens_battle_end.py` | the host plays the aliens: craft deployment, pre-battle screens, debriefing and storage screen |
| `test_pvp_host_aliens_after_battle.py` | the host plays the aliens: X-COM's after-battle screens open for the X-COM player only |
| `test_pvp_host_aliens_battle_saves.py` | the host plays the aliens: a mid-battle save resumes in the battle |
| `test_resume_battle_targets.py` | the host plays the aliens: a resumed battle finds its alien base or landed UFO again |
| `test_pvp_host_aliens_battle_rejoin.py` | the host plays the aliens: a drop and rejoin in a battle, and the final mission's second part |
| `test_ironman_host_aliens_battle.py` | the host plays the aliens: an ironman host keeps its ironman rules in a battle |
| `test_pvp_host_aliens_rosigma.py` | the host plays the aliens with ROSIGMA: the month-zero Strategy Selection window (local-only) |

#### Shared / replicated JOINT dogfights

The host simulates EVERY JOINT dogfight and streams a per-tick state frame
(`df_state`); every player opens a render-only `DogfightState` and can issue
stance / weapon / disengage commands (`df_cmd`, arbitrated host-side in
receive-order). Membership rides `df_open` with a monotonic `membershipEpoch`
that guards `df_state` against the HK-reshuffle out-of-order race. So there is
no exclusive "flyer" to route an HK to, and XP and
`_dest`/waypoints are host-authoritative, since a replica's `update()`
early-returns before any sim/award code.

| test | proves |
|---|---|
| `test_joint_hk_dogfight.py` | an HK attack on a client-commanded craft opens the SAME fight on both machines (no host-only routing); outcome mirrored |
| `test_joint_intercept_spectate.py` | a regular (non-HK) intercept is spectated on both machines; ONE authoritative crash (status + crashId), world-equal |
| `test_joint_dogfight_control.py` | any player commands a shared fight: stance/weapon/disengage via `df_cmd`, host arbitrates receive-order (last-received-wins); synced UFO-stance marker; client-local minimize |
| `test_joint_dogfight_present.py` | presentation policy: a host-commanded fight opens FULL on the host / a minimized icon on the client, and a minimized client still commands the host |
| `test_joint_dogfight_xp.py` | pilot dogfight XP is host-authoritative - EQUAL on both machines, lands on the host `Soldier`, rides the roster stream; a replica is refused the award and never accrues XP locally |
| `test_joint_dogfight_dest.py` | after a dogfight ends in auto-return, the replica craft's `_dest`/status match the host - no lag, no orphan waypoint to the downed UFO (the replica never sets `_dest` locally) |
| `test_joint_dogfight_concurrent.py` | up to 4 concurrent interceptions hold ONE membership set on both machines; an HK interrupt-all-and-restart converges both to the new set atomically (epoch lock-step, no stale window, no old-epoch `df_state`); exercises per-(craft,ufo) command targeting |

Traps worth knowing before you write a JOINT test:

- Per-machine scaffolding (`give_items`, `add_base`, `spawn_craft`,
  `set_soldier_owner`, `discover_research`, `set_funds`) must be called on **both**
  machines or you manufacture a desync. `set_funds` on one machine is a *real*
  desync - funds are a checksum field, so it auto-repairs ~3 s later by
  restreaming the world, wiping any open screen.
- A popup on **either** machine stalls the shared clock (co-op only advances while
  both players are on the geoscape at the same speed). Drain both sides - but
  never dismiss `ConfirmLandingState`: `dismiss_popup`/`geo_run` auto-decline it.
- **`geo.skip_ingame_time()` / `skip_realtime()` do not stop time when they
  return.** The geoscape timer fires every `geoClockSpeed`=80 ms, and at
  `speed_idx=5` one tick advances a whole game DAY (24 hourly sim steps) - a 0.5 s
  poll is ~6 game days. So anything you seed or read AFTER a skip is racing a
  running sim: a production seeded one hour short of completion can finish between
  the host and the client baseline read, and then "+1 on both" is unreachable
  because the replica's baseline already counts the delivered item (this was the
  `test_shared_manufacture` COMPLETION flake). Call `geo.slow_clock(host, client)`
  first - it drops both sides to the 5-second step (~58 s real per game hour) so no
  hourly step can fire inside the setup window - then let the next `skip_*`
  re-apply the fast speed. Asserting the host/client baseline is equal before you
  wait on a delta turns any residual straddle into an instant, readable failure.
- New TestServer hooks go in `TestServer::executeJoint10`; the old `execute`
  if/else chain is at MSVC's 128-block nesting limit (C1061).

Traps worth knowing before you write a BATTLESCAPE test:

- **`BattlescapeState` existing is not the same as the battle having started.**
  The coop turn-init handshake that sets `_battleInit` lives in
  `BattlescapeState::think()`, which only runs while `_popups` is empty *and*
  `BattlescapeState` is the top state. A driver that stops as soon as
  `battle_state` reports `inBattle` is typically still sitting under
  `NextTurnState`, and will read `battleInit=False`, `coopTurn=0`,
  `playerTurn=3`, `activeSync=False` on both machines, with every player unit
  `selectable` on both (`BattleUnit::isSelectable` falls through to the vanilla
  branch until the split is initialised). That looks exactly like "coop never
  initialises", but it is the undismissed popup. Drain to `BattlescapeState`
  (see `drain_to_tactical` in `test_skirmish_battle_turn_control.py` /
  `test_coop_resume_battle_control.py`) and re-read.
- A coop battle action only replicates from the machine where
  `activeSync == true`. Driving a unit from the passive side proves nothing -
  the coop battle states (`UnitWalkBState`, `ProjectileFlyBState`,
  `MeleeAttackBState`, `PsiAttackBState`, ...) gate their packet send on it.
  It is not simply "the host": read `activeSync` and drive from that side.
- Prefer a walk over a shot when asserting replication: a shot can legitimately
  miss, so an unchanged victim is ambiguous, while a position is not.

Full suite (serial) is ~20 min; no test exceeds ~2 min. Every test runs once and
nothing is retried: a rerun hides a flaky test.

`session.py` is the shared campaign dance (`new_campaign` / `resume_campaign`
/ `assert_client_zero_disk`) used by every test; `joint_fixture.py` builds the
JOINT bring-up + world equality on top of it.

`harness.py` is the shared library (not a test). Set `OXC_TEST_EXE` to point the
whole suite at another build - e.g. `bin/x64/Release-nofix/OpenXcom.exe` - to
watch a regression test go red against a binary without the fix. That tree needs
its own staged data (`tools/worktree_bootstrap.ps1`).

## Command catalog (TestServer::execute)

- Introspection: `ping`, `get_state`, `get_coop`, `get_soldiers`,
  `get_mirror_soldiers`, `has_coop_file`, `coop_stats`, `set_option`,
  `month_scores` (every month's score points on this machine).
- Session flow: `load_save`, `load_save_menu` (real LoadGameState routing),
  `save_game`, `save_game_ui` (through the real SaveGameState funnel: `type` =
  `quick` | `auto_geoscape`), `open_new_game` (`mode`: `solo` | `coop`),
  `newgame_ok`, `place_first_base`, `profile_ok`, `host_tcp`, `join_tcp`,
  `lobby_state`, `lobby_start_campaign`, `lobby_resume_campaign`,
  `coop_dialog_back`, `save_markers`, `lobby_ready` (legacy),
  `client_reload_progress`, `quit`.
- Gift / UI: `gift` (change a soldier's owner), `gift_targets`,
  `open_gift_dialog`, `rename_soldier`, `open_soldiers`, `soldiers_ok`,
  `soldiers_inventory` (right-click-equip a base's soldiers), `inventory_ground`
  (read the open inventory's ground pane: `items`=ground, `carried`=on units,
  `all`=every instance incl. loaded ammo, `soldiers`=per-unit per-slot loadout
  with x/y and loaded ammo - use this to compare two equip screens item for
  item), `open_craft_equipment` / `craft_inventory` / `craft_equipment_ok` (the
  craft-side twins of open_soldiers/soldiers_inventory/soldiers_ok: the real
  `Bases > Equip craft > <craft> > Equipment > Inventory` path; select the base
  with `base`=name or `coop:true`, and the craft with `craft_id`), `base_report`
  (storage + `crafts` + per-soldier reserved layout items; `coop:true` picks the
  visited base), `give_layout` (reserve an `item` on a base's soldiers, optional
  `slot`=belt|right|left|backpack, `qty` entries per soldier, and a `name`
  filter), `inventory_move` (BASE equip screens only - the top InventoryState
  that soldiers_inventory / craft_inventory opened: move one item the way a
  Ctrl-click (`Inventory::fitItem`) or, for `slot`=ground, a paper-doll drop
  (`Inventory::quickDrop`) does; it writes no co-op item manifest: `name`=soldier,
  `item`, `slot`=right|left|backpack|belt|ground, `from`=ground|unit; reports
  `moved`, `landedSlot`/`landedOnUnit` read back after the move, and `path`; a
  battle's inventory is refused - mid-battle, use `inventory_click`),
  `set_coop_base` (force a soldier's coopBase, e.g. to make it a
  stripped guest), `transfer_to_coop_base` (vanilla base->base transfer of a
  soldier to a peer base, no ownership change), `incoming_transfers` (a base's
  pending incoming item/soldier transfers), `visit_coop_base`, `leave_base`,
  `cancel_dialog`, `show_notice`, `get_notices`, `dismiss_notice`,
  `get_palettes`.
- Geoscape: `geo_state`, `geo_set_speed`, `dismiss_popup`, `craft_dispatch`,
  `confirm_landing`, `craft_order` (`target`/`return`/`patrol`), `intercept_list`,
  `geo_membership` (the UFO / mission id sets the last position snapshot this
  machine built was compared by, and how many snapshots were flagged for the
  reliable resend on a membership change).
- Dogfights (shared JOINT): `dogfight_state` (per-open-fight introspection on each
  machine: `craftId/ufoId/currentDist/targetDist/mode/ufoIsAttacking/minimized/
  ended/isReplicaView/epoch/ufoStance/weaponEnabled[]/projectileCount/statusText`,
  plus the machine's membership `epoch`), `dogfight_action` (drive a fight's stance /
  weapon toggle / minimize / disengage, `minimizeClick` = the minimise button of the
  second player's window; targets a specific `(craft_id,ufo_id)` fight or
  the first live one), `spawn_ufo`, `set_ufo_damage`, `set_ufo_hunt` (make a UFO an
  HK hunting a craft), `assign_crew` (seat a soldier on a craft, call on both), and
  `award_dogfight_xp` (HOST-only: award deterministic dogfight XP to a live fight's
  crew, for the pilot XP propagation test).
- Battlescape: `close_briefing`, `battle_inventory`, `battle_state`,
  `battle_action` (`select` / `move` / `shoot` / `end_turn` / `abort`),
  `battle_items` (every BattleItem instance: `id`/`type`/`owner`/`slot`/`isAmmo`/
  `qty`/`fuse`/`ammo[]` and, for a floor item, its tile `tx`/`ty`/`tz`, plus
  per-type `counts` - diff two machines' dumps to catch an item that vanishes on
  one side only), `battle_give` (`unit`, `item`, optional
  `ammo` loaded into slot 0, `slot`=right|left|ground|<inventory id>, `fuse` to
  prime it, `clear_hands`; `slot`=ground drops it straight onto the unit's tile
  via `createItemForTile`, which is the only reliable way to place a known number
  of loose items - the inventory route no-ops under several co-op guards;
  places explicitly rather than via `BattleUnit::addItem`, whose auto-loadout
  heuristics refuse to hand a geoscape soldier a weapon - call it on BOTH
  machines, nothing replicates a mid-battle item spawn, and compare the returned
  ids), `battle_fire` (`unit`, `mode`=snap|aimed|auto|**launch**, `weapon_id`,
  `target` unit or x/y/z, `waypoints[]` for a launch, `tu` to top the actor up,
  `hand` to stamp `BattlescapeState::_hand`; `mode`=`throw` lobs a primed
  grenade), `battle_drop` (`x`/`y`/`z`, `item`, `count`, `prime` [+`fuse`] -
  loose items on an ARBITRARY tile's floor, optionally with an armed fuse;
  `battle_give` with `slot`=ground can only reach the unit's own tile),
  `battle_prox` (`unit` - run the real `checkForProximityGrenades`, the call
  `UnitWalkBState` makes after every step, incl. its host-side coop packet; a
  deterministic trigger with no pathfinding or TU budget in the way),
  `battle_teleport`, and
  `battle_open_inventory` / `battle_close_inventory` (open a unit's inventory
  MID-BATTLE via the real `btnInventoryClick`; drive it with `inventory_click`,
  the real-UI clicks - `inventory_move` refuses a battle's inventory, it serves
  the base equip screens only).

  `battle_state` also reports `activeSync` (`_isActivePlayerSync`): the coop
  battle states only emit their packet when it is true, so a driver has to fire
  from THAT machine or the action never reaches the peer. It reports the
  coop-init gate field by field too - `battleInit`, `coopSession`, `coopStatic`,
  `coopCampaign`, `isBusy`, `panicHandled`, `isPreview`, `clientPanicHandle`,
  `side` - plus `coopTurn`, `playerTurn`, `waitBC`/`waitBH`.
- Lobby: `lobby_set_team` (host-only; puts lobby row <row> on `XCOM`/`Alien`
  through the real `LobbyMenu::setPlayerTeam`, which is what selects the co-op
  game mode - both XCOM = PVE (1), client Alien = PVP (2), host Alien = PVP2 (3),
  both Alien = PVE2 (4); the reply carries the resulting `gamemode`, and which
  row holds which player is not fixed, so check it rather than assuming).
  `lobby_row_click` is a real click on the row of player `name`: `left` changes the
  side, `right` asks "Kick this player?".
- A busy host: `hold_udp_start` (`ms`) holds the game's next room connection once it receives, before the session's state is set.
- Hostile messages: `send_peer_text` sends the partner a raw text as if the game had
  sent it. `test_tcp_host_safety.py` has a plain socket for the host's game port
  (`Stranger`) and a server that answers with garbage (`Answerer`).
- A lost matchmaking server: `rendezvous_stub.py` has `drop_host` (the server and a waiting host lose each other),
  `down` and `up`, and `room_service_stub.py` has `down`, `up` and `forget_rooms`. `host_offline_limit` (`ms`) shortens
  the minute that a waiting host goes on without its server, and 0 puts it back. `hold_opened_room` (`ms`) holds the next
  room that the room service opens until the host cancels, by DISCONNECT or by closing the game. `hold_arrived_player`
  (`ms`) does the same with the next player who gets through to the host, or on a client with its own next join: the
  connection between the two games then starts just too late.
- Both players leave at once: `connection_end_hold` (`at`, `timeoutMs`) stops this machine's game thread once until the
  connection to the other player has ended: `click` in the frame that handles its next click, `teardown` at the start of
  its next disconnect. The loss then falls into the moment of its own leave. `thread` (TCP host) stops the network thread
  instead, which has read the end of the connection: it says so only after this machine has left.
- The last message of a player who leaves a battle: `connection_end_hold` with `leave` (host) stops the game thread at once,
  until that message waits for it and the connection has ended. `read` (TCP host) makes the network thread late, as on a busy
  computer: it stops for `timeoutMs` whenever something waits to be read, until the next call with 0.
- An error that comes back in every frame: `raise_error` with `kind` `step` (a C++ error) or `step_memory` (a memory error
  that becomes one) fails every network step for `ms`. `step_count` answers how many failed.
- Slow joins: `hold_join_connect` (`ms`, client) makes the connect call of the next
  join take that much longer, as to an address that never answers.
- Server browser: `open_server_browser`, `server_combo`, `combo_open`,
  `screenshot`.
- Save upgrader (drives the Phase A engine headless, no UI): `upgrade_detect`
  (`file` -> `kind`/`variant`/`schema`/`needsUpgrade`), `upgrade_run`
  (`host` [, `client`, `clientName`, `hostName`, `skip`] -> runs
  `UpgradeRunner` preflight+execute; returns `errors`/`warnings`/`report`
  (language keys), `errorTexts`/`warningTexts`/`reportTexts` (what the player
  reads), `reportArgs` (the names and numbers of each report line),
  `success`/`upgradedPath`), `upgrade_selftest` (`runSelfTest` -> `pass` + `log`).

Add a command by extending `TestServer::execute`. Add a test by composing
`GameClient` calls and asserts in a new `test_*.py`.
