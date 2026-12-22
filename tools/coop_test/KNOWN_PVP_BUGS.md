# Known PvP Bugs

PvP campaign bugs found in manual testing, with their state today and the tests
that cover them. None of them is open.

## B1: No alien events spawned when host is alien (gamemode 3)

**Symptoms:** When the host plays aliens (gamemode 3), the geoscape spawns no alien
activity — no flying UFOs, landed UFOs, terror missions, or alien bases. The XCOM
player has nothing to intercept or fight.

**Status:** FIXED. A PvP campaign is one world that the host runs, whichever side
the host plays: the host starts the alien missions and creates the UFOs, and the
XCOM player's game holds a copy of that world.

**Tests:** `test_pvp_campaign_ufo_spawn.py` runs both modes past a month end. It
never spawns a UFO itself: the host's own simulation must create one, and the
client must hold exactly the host's UFOs. `test_pvp_host_aliens_start.py` (cells
`month_zero_once`) checks that the host's world has alien missions from the first
day.

## B2: No end-of-month report when host is alien (gamemode 3)

**Symptoms:** Month-end rolls without showing the monthly financial/summary report
to the XCOM player.

**Status:** FIXED. The host runs the month end of the one world and both players
get the report. The XCOM player's shows the real balance, the alien player's shows
$1,000.

**Tests:** `test_pvp_host_aliens_month.py` (row `month_funds`) waits until both
machines show the report and reads both balances. `test_pvp_campaign_month.py`
rolls the month in both modes.

## B3: "Duplicate bases from a previous campaign" — MIS-DIAGNOSED (no cross-campaign leak)

**Original report:** starting a second PvP campaign in the same process supposedly
leaves a stale base from the first campaign on the geoscape as a duplicate.

**Reality:** the engine does NOT leak bases across campaigns. Two things made the
original repro look like a bug:

1. **Mis-wired teardown.** The old repro's `abort_to_main_menu` drove
   `dismiss_popup` to get back to the main menu between campaigns. On a bare
   `GeoscapeState` there is no `CoopState` to pop, so `dismiss_popup` is a no-op
   (TestServer.cpp) — the process never returned to the menu, and the run
   *errored* on the `MainMenuState` wait instead of testing anything.
2. **coopIcon-blind classifier.** The old "real base" filter keyed only on
   `coopBase`, so a `_coopIcon` mirror (which has `coopBase==false`) was
   miscounted as a real base. The engine's own predicate is
   `coopBase==false AND coopIcon==false` (TestServer.cpp).

**Why no leak is possible:** campaign 2's `newgame_ok` calls
`Game::setSavedGame(save)`, which `delete`s the previous `SavedGame` and its
entire base list — real bases *and* any `_coopIcon` mirror. `startCampaign()`
also mints a fresh `saveID` and clears both `coopFilesHost`/`coopFilesClient`
(LobbyMenu.cpp), and the world blobs are `saveID`-keyed, so a stale blob cannot
be re-applied under the new campaign either. `resetSession()` (run on the
abandon-to-menu path) additionally resets `saveID` to 0 and empties the blob
maps.

**Repro is now a hard assertion:** `tools/coop_test/test_pvp_duplicate_bases.py`
tears down between campaigns with the real `disconnect_to_menu` command
(disconnectTCP + `setServerOwner(false)` + `resetSession` + `GoToMainMenuState`)
and *proves* the process is pristine (MainMenuState up, `hasSave==false`,
`saveID==0`) before campaign 2. It then asserts, after each campaign's XCOM-side
placement, exactly one real base (`coopBase==false AND coopIcon==false`) named
`XcomBase` at the placed coordinates, zero `_coopIcon` mirrors named `XcomBase`,
and one real base total. It **passes** for both gm2 (client=alien) and gm3
(host=alien): each campaign shows a fresh `XcomBase` (its `coopBaseId` changes
every campaign), with no carry-over.

**Status:** RESOLVED as a repro/classifier defect — no engine change was needed
for the cross-campaign story.

### Within-campaign `_coopIcon` self-mirror: no campaign can show it

A `_coopIcon` display copy of the partner's base could sit beside a real base of
the same name on the same machine. Two places set the flag today, the handlers of
the `coopBase` and `coopBase2` messages (connectionTCP.cpp). In a SHARED, SEPARATE
or PvP campaign the join does not send these messages and both handlers return at
once. Only a Custom Battle session still runs them, and a Custom Battle has no
geoscape to show a copy on.

### Optional engine hardening (deferred)

`playersBases` and `playersFunds` (lobby detail text) are set by the join handshake
and are not reset by `resetSession()`. They are display values, not base-list state,
and there is no failing case, so clearing them there is optional. The marker state
`j_markers` and `onceTime` is cleared when a session ends.
