# `STR_COOP_*` disposition table (CI whitelist)

Every `STR_COOP_*` key in the language files has a row in this table. A change
that adds, wires, re-words or retires a `STR_COOP_*` key edits this file **in
the same commit**. See [HOW TO APPEND A ROW](#how-to-append-a-row).

## What this file is for

**`tools/ci/lint_coop_strings.py`** (run it with no arguments from the repo
root; exit 0 = clean) asserts **zero UNACCOUNTED `STR_COOP_*` keys** against
this table, which is the lint's **whitelist**. A key is ACCOUNTED FOR when, and
only when, it has a row in the [WHITELIST](#whitelist) below. An ORPHAN key is
allowed as long as its row says so.

## Parse contract

- The whitelist is **every line in the WHITELIST table that starts with
  `| STR_COOP_`**. Nothing outside that table is a whitelist entry - in
  particular the [PLANNED KEYS](#planned-keys) section is INFORMATIONAL and
  its keys are deliberately NOT yet in the `.yml` files.
- Column order is stable and MUST NOT be reordered:
  `| KEY | STATE | PENDING | DISPOSITION |`
- **One key per line. Exactly one row per key. No key appears twice.**
- `KEY` is the BARE identifier - no backticks, no quotes. The PLANNED KEYS rows
  below are deliberately written WITH backticks so that a grep for lines
  starting `| STR_COOP_` cannot pick them up, and a key can only become
  greppable by being moved into the WHITELIST table unquoted.
- `STATE` is one of:
  - `WIRED` - referenced from `src/` today.
  - `ORPHAN` - present in the `.yml` files, referenced from nowhere in `src/`.
  - `INERT` - intentionally present but unreferenced after the code that
    showed it was removed. An `INERT` key is accounted for and must NOT be
    reported by the lint.
- `PENDING` names a later change that still affects the row (`-` when none
  does).
- Keys live in BOTH `bin/common/Language/en-US.yml` and
  `bin/common/Language/en-GB.yml`. A change to a value changes BOTH, and then
  copies `bin/common` + `bin/standard` into `bin/x64/Release/` (robocopy)
  before running the harness - otherwise the banner renders as its raw `STR_`
  key and any test asserting exact text fails for the wrong reason.

## WHITELIST

| KEY | STATE | PENDING | DISPOSITION |
|---|---|---|---|
| STR_COOP_TURN_OVER | INERT | - | Retired: the client's END TURN press arms the readiness tally (`bt_end_turn_ready`) instead of being refused, so no code raises this key. The value ("Only the host can end the turn") stays in both `.yml` files but is unreferenced from `src/`. DISTINCT from STR_COOP_DENY_TURN_OVER, which keeps its own text and its own (unrelated) wire deny reason. |
| STR_COOP_ACTION_TIMEOUT | WIRED | - | `CoopBattleUi::showIntentTimeout()`, raised by `CoopArbiter::tickIntentTimeout()` at the pump point when an intent goes unanswered for `Options::coopIntentTimeoutSeconds` (default 10, a real `Options.inc.h` + `Options.cpp` OptionInfo, never a `connectionTCP` static). Firing it RELEASES the one-slot input lock, so a lost intent never locks its unit for the rest of the battle. A late `bt_ack`/`bt_deny` for that iseq is then permanently ignored; a late `bt_action_end` still applies. |
| STR_COOP_WAIT_FOR_PLAYER_ACTION | WIRED | - | The seat-attributed wait banner: `CoopBattleUi::tick()` + `waitBannerText()`, fed by `CoopArbiter::busyOwnerSeat()`. Shown when the seat blocking this machine is NOT this machine's own (suppressed when the running chain is your own action) and the seat can be NAMED; otherwise the generic `STR_COOP_DENY_BUSY` row is used, so an empty `{0}` can never render. |
| STR_COOP_END_TURN_TALLY | WIRED | - | Painted onto `_txtCoopEndTurn` via `BattlescapeState::setCoopEndTurnText()`, fed by `src/CoopMod/CoopEndTurn.h`'s readiness-tally engine: `tr("STR_COOP_END_TURN_TALLY").arg(count).arg(needed)` renders exactly `"END TURN {0}/{1}"` (e.g. count 1 of needed 2 -> `"END TURN 1/2"`), hidden (empty string) whenever this machine's own tally count is 0. |
| STR_COOP_XCOM_MOVEMENT | WIRED | - | PvP: `showOffTurnSide()` (run by `CoopBattleUi::tick()`) paints it on the END TURN text's line (`_txtCoopEndTurn`) on the alien player's machine off its own turn. |
| STR_COOP_ALIEN_MOVEMENT | WIRED | - | PvP: the same line on the X-COM player's machine off its own turn. |
| STR_COOP_DESYNC_OPEN_FOLDER | WIRED | - | `CoopReportState`'s OPEN FOLDER button (CoopReport.cpp; shows the report zip in its folder). |
| STR_COOP_DESYNC_REPORT_GITHUB | WIRED | - | `CoopReportState`'s REPORT ON GITHUB button (CoopReport.cpp; a prefilled new-issue page). |
| STR_COOP_DESYNC_HEADLINE_TERM | ORPHAN | reserved | ACCOUNTED PLACEHOLDER: the attribution headline for the inert sync-check variant. No code shows it; the `.yml` value stays. |
| STR_COOP_REPORT_TITLE_DESYNC | WIRED | - | The report window's title for a battle or campaign desync (`CoopReportState`, CoopReport.cpp). |
| STR_COOP_REPORT_TITLE_CRASH | WIRED | - | The report window's title for a crash found at the next launch. |
| STR_COOP_REPORT_STATUS_BATTLE_REPAIRED | WIRED | - | The report window's first line after a battle desync the automatic repair fixed. |
| STR_COOP_REPORT_STATUS_BATTLE_NOT_REPAIRED | WIRED | - | The report window's first line after a battle desync the automatic repair did not fix. |
| STR_COOP_REPORT_STATUS_WORLD_REPAIRED | WIRED | - | The report window's first line after a campaign (world checksum) desync the automatic resync fixed. |
| STR_COOP_REPORT_STATUS_WORLD_NOT_REPAIRED | WIRED | - | The report window's first line after a campaign desync that persisted through the automatic resync. |
| STR_COOP_REPORT_STATUS_BATTLE_REPAIRED_HOST | WIRED | - | The same on the host's computer: a repaired battle ({0} = the player whose copy was wrong). |
| STR_COOP_REPORT_STATUS_BATTLE_NOT_REPAIRED_HOST | WIRED | - | The same on the host's computer: a battle that could not be repaired ({0} = the player whose copy was wrong). |
| STR_COOP_REPORT_STATUS_WORLD_REPAIRED_HOST | WIRED | - | The same on the host's computer: a repaired campaign ({0} = the player whose copy was wrong). |
| STR_COOP_REPORT_STATUS_WORLD_NOT_REPAIRED_HOST | WIRED | - | The same on the host's computer: a campaign that could not be repaired ({0} = the player whose copy was wrong). |
| STR_COOP_REPORT_STATUS_CRASH | WIRED | - | The report window's first line for a crash. |
| STR_COOP_REPORT_SEND_QUESTION | WIRED | - | The report window's send line while the report waits for the player (Ask every time). |
| STR_COOP_REPORT_SENDING | WIRED | - | The report window's send line while the upload runs. |
| STR_COOP_REPORT_SENT | WIRED | - | The report window's send line after the relay accepted the report. |
| STR_COOP_REPORT_FAILED | WIRED | - | The report window's send line after the upload failed. |
| STR_COOP_REPORT_NOT_SENT | WIRED | - | The report window's send line for Never send and DON'T SEND. |
| STR_COOP_REPORT_CONTENTS_BATTLE | WIRED | - | What a battle desync report holds and does not hold. |
| STR_COOP_REPORT_CONTENTS_WORLD | WIRED | - | What a campaign desync report holds and does not hold. |
| STR_COOP_REPORT_CONTENTS_CRASH | WIRED | - | What a crash report holds. |
| STR_COOP_REPORT_FUTURE | WIRED | - | The label over the report window's setting buttons. |
| STR_COOP_REPORT_BUTTON_ASK | WIRED | - | The report window's Ask every time setting button. |
| STR_COOP_REPORT_BUTTON_ALWAYS | WIRED | - | The report window's Always send setting button. |
| STR_COOP_REPORT_BUTTON_NEVER | WIRED | - | The report window's Never send setting button. |
| STR_COOP_REPORT_SEND_ONCE | WIRED | - | The report window's SEND ONCE button (sends this report, the setting unchanged). |
| STR_COOP_REPORT_DONT_SEND | WIRED | - | The report window's DON'T SEND button (Ask every time). |
| STR_COOP_REPORT_MODE_ASK | WIRED | - | The Multiplayer options value of the report setting `coopAutoReport` = 0. |
| STR_COOP_REPORT_MODE_ALWAYS | WIRED | - | The Multiplayer options value of `coopAutoReport` = 1. |
| STR_COOP_REPORT_MODE_NEVER | WIRED | - | The Multiplayer options value of `coopAutoReport` = 2. |
| STR_COOP_REPORT_OPTION_DESC | WIRED | - | The Multiplayer options help line of the report setting (OptionsMultiplayer.cpp). |
| STR_COOP_OPTION_FOOTSTEPS_DESC | WIRED | - | The Multiplayer options help line of `EnableOtherPlayerFootsteps` (OptionsMultiplayer.cpp). |
| STR_COOP_OPTION_CAMERA_DESC | WIRED | - | The Multiplayer options help line of `coopFollowPeerActions` (OptionsMultiplayer.cpp). |
| STR_COOP_OPTION_CANCEL_SPOTTED_DESC | WIRED | - | The Multiplayer options help line of `coopCancelOnEnemySpotted` (OptionsMultiplayer.cpp). |
| STR_COOP_OPTION_CANCEL_HIT_DESC | WIRED | - | The Multiplayer options help line of `coopCancelOnOwnUnitHit` (OptionsMultiplayer.cpp). |
| STR_COOP_OPTION_CANCEL_CONTACT_DESC | WIRED | - | The Multiplayer options help line of `coopCancelOnVisibilityGain` (OptionsMultiplayer.cpp). |
| STR_COOP_OPTION_CANCEL_ACTION_DESC | WIRED | - | The Multiplayer options help line of `coopCancelOnAnyPartnerAction` (OptionsMultiplayer.cpp). |
| STR_COOP_OPTION_TIMEOUT_DESC | WIRED | - | The Multiplayer options help line of `coopIntentTimeoutSeconds` (OptionsMultiplayer.cpp). |
| STR_COOP_OPTION_ANIMATE_DESC | WIRED | - | The Multiplayer options help line of `coopGhostStepper` (OptionsMultiplayer.cpp). |
| STR_COOP_OPTION_DEBUG_DESC | WIRED | - | The Multiplayer options help line of `debugMode` (OptionsMultiplayer.cpp). |
| STR_COOP_OPTION_LOG_INFO_DESC | WIRED | - | The Multiplayer options help line of `logInfoToFile` (OptionsMultiplayer.cpp). |
| STR_COOP_OPTION_LOG_PACKETS_DESC | WIRED | - | The Multiplayer options help line of `logPacketMessages` (OptionsMultiplayer.cpp). |
| STR_COOP_OPTION_LOG_HOTSEAT_DESC | WIRED | - | The Multiplayer options help line of `EnableHotseatDebugMode` (OptionsMultiplayer.cpp). |
| STR_COOP_REPORT_NOTICE_DESYNC_SENT | WIRED | - | The corner notice after an automatic desync report was sent. |
| STR_COOP_REPORT_NOTICE_CRASH_SENT | WIRED | - | The corner notice after an automatic crash report was sent. |
| STR_COOP_REPORT_NOTICE_DESYNC_SENT_ONCE | WIRED | - | The corner notice after SEND ONCE sent a desync report. |
| STR_COOP_REPORT_NOTICE_CRASH_SENT_ONCE | WIRED | - | The corner notice after SEND ONCE sent a crash report. |
| STR_COOP_REPORT_NOTICE_DESYNC_REPAIRED | WIRED | - | The corner notice for a repaired desync under Never send. |
| STR_COOP_REPORT_NOTICE_DESYNC | WIRED | - | The corner notice's first line for a desync that was not repaired, or whose upload failed. |
| STR_COOP_REPORT_NOTICE_CRASH | WIRED | - | The corner notice for a crash under Never send, and its first line when the upload failed. |
| STR_COOP_REPORT_NOTICE_FAILED | WIRED | - | The corner notice's second line when an upload failed. |
| STR_COOP_REPORT_NOTICE_CLICK | WIRED | - | The corner notice's last line (a click opens the report window). |
| STR_COOP_FOLLOW_ONLY_WHEN_IDLE | WIRED | - | The row under "Follow Teammate Actions with Camera" on the Multiplayer options page (`Options.cpp`), shown while that option is on. |
| STR_COOP_FOLLOW_ONLY_WHEN_IDLE_DESC | WIRED | - | The help line of that row (`OptionsMultiplayerState::lstOptionsMouseOver` adds `_DESC` to the row's key). |
| STR_COOP_FEEDBACK_FAILED | WIRED | - | The send dialog's text after a bug report's or feature request's send failed; {0} is one of the REASON keys (CoopFeedback::statusText). |
| STR_COOP_FEEDBACK_REASON_OFFLINE | WIRED | - | The FAILED line's reason when no answer came (CoopFeedback::statusText). |
| STR_COOP_FEEDBACK_REASON_REFUSED | WIRED | - | The FAILED line's reason when the relay answered an error; {0} is the HTTP status (CoopFeedback::statusText). |
| STR_COOP_FEEDBACK_REASON_BUSY | WIRED | - | The FAILED line's reason when the relay answered 429 (CoopFeedback::statusText). |
| STR_COOP_FEEDBACK_TOO_LARGE | WIRED | - | The form's dialog after a screenshot was refused for the image limit, or a send refused for it (FeedbackState, CoopFeedback::statusText). |
| STR_COOP_FEEDBACK_NOTICE_SENT_BUG | WIRED | - | The corner notice after a bug report was sent (CoopFeedback::think). |
| STR_COOP_FEEDBACK_NOTICE_SENT_FEATURE | WIRED | - | The corner notice after a feature request was sent (CoopFeedback::think). |
| STR_COOP_FEEDBACK_NOTICE_FAILED_BUG | WIRED | - | The corner notice after a bug report's send failed (CoopFeedback::think). |
| STR_COOP_FEEDBACK_NOTICE_FAILED_FEATURE | WIRED | - | The corner notice after a feature request's send failed (CoopFeedback::think). |
| STR_COOP_FEEDBACK_TITLE_BUG | WIRED | - | The bug report form's title (FeedbackState). |
| STR_COOP_FEEDBACK_TITLE_FEATURE | WIRED | - | The feature request form's title (FeedbackState). |
| STR_COOP_FEEDBACK_DESCRIPTION_BUG | WIRED | - | The bug report form's label above the description box (FeedbackState). |
| STR_COOP_FEEDBACK_DESCRIPTION_FEATURE | WIRED | - | The feature request form's label above the description box (FeedbackState). |
| STR_COOP_FEEDBACK_CONTACT_BUG | WIRED | - | The bug report form's label above the contact box (FeedbackState). |
| STR_COOP_FEEDBACK_CONTACT_FEATURE | WIRED | - | The feature request form's label above the contact box (FeedbackState). |
| STR_COOP_FEEDBACK_SCREENSHOTS | WIRED | - | The form's screenshot count above the shown screenshot; {0} is the number of screenshots (FeedbackState). |
| STR_COOP_FEEDBACK_ADD_SCREENSHOT | WIRED | - | The form's button that adds a screenshot (FeedbackState). |
| STR_COOP_FEEDBACK_CLEAR | WIRED | - | The form's button that empties the report after a question (FeedbackState). |
| STR_COOP_FEEDBACK_CLOSE | WIRED | - | The form's button that closes it and keeps the report (FeedbackState). |
| STR_COOP_FEEDBACK_SEND | WIRED | - | The form's button that sends the report (FeedbackState). |
| STR_COOP_FEEDBACK_HINT_DESCRIPTION | WIRED | - | The bug report form's hint line for the description box (FeedbackState). |
| STR_COOP_FEEDBACK_HINT_DESCRIPTION_FEATURE | WIRED | - | The feature request form's hint line for the description box (FeedbackState). |
| STR_COOP_FEEDBACK_HINT_CONTACT | WIRED | - | The form's hint line for the contact box (FeedbackState). |
| STR_COOP_FEEDBACK_HINT_ADD_SCREENSHOT | WIRED | - | The form's hint line for ADD SCREENSHOT; {0} is the screenshot key, {1} Shift plus it (FeedbackState). |
| STR_COOP_FEEDBACK_DELETE_SHOT | WIRED | - | The strip over the form's shown screenshot while the mouse is on it; a click deletes the screenshot (FeedbackState). |
| STR_COOP_FEEDBACK_HINT_SEND | WIRED | - | The form's hint line for SEND (FeedbackState). |
| STR_COOP_FEEDBACK_HINT_CLEAR | WIRED | - | The form's hint line for CLEAR (FeedbackState). |
| STR_COOP_FEEDBACK_NO_SCREENSHOT_KEY | WIRED | - | The form's dialog when ADD SCREENSHOT is pressed with no screenshot key bound, and ADD SCREENSHOT's hint then (FeedbackState). |
| STR_COOP_FEEDBACK_NEED_DESCRIPTION_BUG | WIRED | - | The bug report form's dialog after SEND with a blank description (FeedbackState). |
| STR_COOP_FEEDBACK_NEED_DESCRIPTION_FEATURE | WIRED | - | The feature request form's dialog after SEND with a blank description (FeedbackState). |
| STR_COOP_FEEDBACK_NOT_SAVED | WIRED | - | The corner notice after a report form closed whose draft could not be written to disk (FeedbackState::saveOnClose). |
| STR_COOP_FEEDBACK_FULL | WIRED | - | The form's dialog when ADD SCREENSHOT is pressed with 10 screenshots (FeedbackState). |
| STR_COOP_FEEDBACK_MODE_TITLE | WIRED | - | The first line of screenshot mode's reminder along the top edge (CoopFeedback::drawShotMode). |
| STR_COOP_FEEDBACK_MODE_KEYS | WIRED | - | The second line of screenshot mode's reminder; {0} is the screenshot key, {1} Shift plus it (CoopFeedback::drawShotMode). |
| STR_COOP_FEEDBACK_PREPARING | WIRED | - | The send dialog's text while the report is put together, before it is sent (FeedbackState). |
| STR_COOP_FEEDBACK_SENDING | WIRED | - | The send dialog's text while the report is being sent (FeedbackState). |
| STR_COOP_FEEDBACK_THANKS_BUG | WIRED | - | The send dialog's text after a bug report was sent (CoopFeedback::statusText). |
| STR_COOP_FEEDBACK_THANKS_FEATURE | WIRED | - | The send dialog's text after a feature request was sent (CoopFeedback::statusText). |
| STR_COOP_FEEDBACK_RETURN_TO_GAME | WIRED | - | The send dialog's one button: closes the dialog, the form and the pause menu under it; the send goes on (FeedbackState). |
| STR_COOP_FEEDBACK_CLEAR_QUESTION | WIRED | - | The question CLEAR asks before it empties the report (FeedbackState). |
| STR_COOP_FEEDBACK_REPORT_BUG | WIRED | - | The pause menu's button, with a bug icon, that opens the bug report form (PauseState). |
| STR_COOP_FEEDBACK_REQUEST_FEATURE | WIRED | - | The pause menu's button, with a lightbulb icon, that opens the feature request form (PauseState). |
| STR_COOP_ORDER_SENT | WIRED | - | The "order sent" IN-FLIGHT indicator: `CoopBattleUi::showOrderSent()`, raised by `CoopArbiter::sendClientIntent()` the moment the `bt_intent` envelope ships and cleared when the round trip ends (an applied `bt_action_end`, or replaced by a deny/pending/timeout). Without it the window between the click and the host's answer shows NOTHING. Its own key because it says something different from `STR_COOP_DENY_BUSY`: *your* order is in flight, not *the host* is busy. |
| STR_COOP_DENY_BUSY | WIRED | - | Deny table, `kReasonStrTable` (connectionTCP.cpp). Also the fallback wording of the wait banner when the blocking seat cannot be named. |
| STR_COOP_DENY_PATH_CHANGED | WIRED | - | Deny table, `kReasonStrTable` (connectionTCP.cpp). |
| STR_COOP_DENY_COST_CHANGED | WIRED | - | Deny table, `kReasonStrTable` (connectionTCP.cpp). |
| STR_COOP_DENY_TARGET_MOVED | WIRED | - | Deny table, `kReasonStrTable` (connectionTCP.cpp). |
| STR_COOP_DENY_TARGET_DEAD | WIRED | - | Deny table, `kReasonStrTable` (connectionTCP.cpp). |
| STR_COOP_DENY_WEAPON_MISSING | WIRED | - | Deny table, `kReasonStrTable` (connectionTCP.cpp). |
| STR_COOP_DENY_ITEM_MISSING | WIRED | - | The `inv_move` admission deny `item_missing`, `kReasonStrTable` row - the placed item is no longer the actor's own or loose on its tile (a partner's explosion removed it, another unit took it). Shown on the banner and on the inventory's own message line (`CoopBattleUi::inventoryLineText()`). |
| STR_COOP_DENY_NOT_YOUR_UNIT | WIRED | - | Deny table, `kReasonStrTable` (connectionTCP.cpp). |
| STR_COOP_DENY_PLAYERS_UNIT | WIRED | - | The refusal above in a battle with three or four players: it names the player whose soldier it is (`showNotYourUnit()`, connectionTCP.cpp). An order that the host refuses keeps the text above. |
| STR_COOP_GIFT_TO_WHOM | WIRED | - | The question of the window that gives a soldier away (`GiftSoldierMenu`), in a battle and in a campaign. |
| STR_COOP_GIFT_RECEIVED | WIRED | - | The window of the player who has received a soldier in a battle (`coopGiftPump`, connectionTCP.cpp). |
| STR_COOP_DENY_TURN_OVER | WIRED | - | Deny table, `kReasonStrTable` (connectionTCP.cpp). Keeps its own text. |
| STR_COOP_DENY_NOT_YOUR_GO | WIRED | - | LOCAL-only refusal reason (never a wire deny) - `kReasonStrTable` row (connectionTCP.cpp), rendered with the baton holder's seat name (`showDeny`'s templated arm) via `coopRefuseIfNotMayCommand()`/`BattlescapeState::btnKneelClick` and the two map refusers (`coopBlockLocalExecution`/`coopBlockWalkArm`). |
| STR_COOP_DENY_READY_WAIT | WIRED | - | Parallel-mode refusal for a player who has pressed END TURN - `kReasonStrTable` row `ready_wait` (connectionTCP.cpp): LOCAL-only (never a wire deny): shown by `coopRefuseIfNotMayCommand()`, `coopRefuseIfReadied()`, the map refusers and the inventory guard; `CoopBattleUi::tick()` clears it from the banner once the player is no longer readied. |
| STR_COOP_DENY_CANNOT_USE | WIRED | - | The combat admission deny `cannot_use`, `kReasonStrTable` row. The host denies it when `SavedBattleGame::canUseWeapon()` refuses with no message (AI delay, psi, mana) or the weapon has no configuration for the ordered action; every other combat deny reuses vanilla's own key, so this is the one reason vanilla has no text for. |
| STR_COOP_WAIT_TURN | WIRED | - | The persistent off-turn banner, DISTINCT from the refusal above: `waitBannerText()`'s first branch (connectionTCP.cpp), painted onto `_txtCoopWait` via `CoopBattleUi::tick()`'s per-frame driver whenever `turnMode==traditional` and `activeSeat != localSeat`. |
| STR_COOP_CANCEL_ENEMY_SPOTTED | WIRED | - | Cancel table (connectionTCP.cpp). Reused by the walk halt presenter for `reason:"spot"`. |
| STR_COOP_CANCEL_UNIT_UNDER_FIRE | WIRED | - | Cancel table (connectionTCP.cpp). Reused by the walk halt presenter for `reason:"reaction"`. |
| STR_COOP_CANCEL_UNIT_DOWN | WIRED | - | Cancel table (connectionTCP.cpp). Reused by the walk halt presenter for `reason:"unit_down"`. |
| STR_COOP_CANCEL_NEW_CONTACT | WIRED | - | Cancel table (connectionTCP.cpp). |
| STR_COOP_CANCEL_PAUSED | WIRED | - | The reason `paused` (`kReasonStrTable`, connectionTCP.cpp): an order that waited was given up because a player left or a copy of the battle is repaired, or the host refused an order sent during the pause. |
| STR_COOP_CANCEL_EVENT | WIRED | - | Unknown-cause fallback, "Order cancelled - {0}" (connectionTCP.cpp). The walk halt presenter never reuses this shape: a halted walk is not a cancelled order and must never render a raw wire enum in a `{0}` slot. |
| STR_COOP_HALT_PATH_BLOCKED | WIRED | - | The `blocked` row of the WALK HALT presenter, `CoopBattleUi::showWalkHalt()`, raised on the CLIENT apply path when a `bt_action_end` carrying `halted:true` + `reason:"blocked"` resolves an action THIS client ordered. The halt enum is DISTINCT from the deny enum, and its table has NO `{0}` catch-all - an unknown reason shows nothing and logs. Of the eight reasons this is the ONLY coop key: `spot`/`reaction`/`unit_down` reuse the three `_CANCEL_` rows above, `no_tu`/`no_energy` reuse VANILLA's own `STR_NOT_ENOUGH_TIME_UNITS`/`STR_NOT_ENOUGH_ENERGY` (the exact strings vanilla writes to `_action.result` at UnitWalkBState's two guards), and `prox` (`STR_COOP_HALT_PROXIMITY`) / `fall` (`STR_COOP_HALT_FELL`) are reserved and not in the `.yml` files because the walk code cannot produce either - adding them now would create orphans. WORDING: a halted walk is NOT "cancelled" (the unit moved), so it reads "Move stopped - path blocked", never "Order cancelled - ...". |
| STR_COOP_DESYNC_HALTED | WIRED | - | Sticky desync banner (`CoopBattleUi::showDesyncHalted()` in connectionTCP.cpp, CoopBattleUi.h), "Desync detected - battle halted"; shown from the desync until the automatic repair replaces the battle, and kept by a held or failed repair. |
| STR_COOP_EQUIP_FROZEN | WIRED | - | The pre-battle equip FREEZE notice, raised through the `_txtCoopWait` presenter by `CoopBattleUi::showEquipFrozen()` - on the HOST from `CoopHandshake::freezePreBattleEquip()` (the skipped `InventoryState` push in `BriefingState::btnOkClick`), only on a multi-stage mission's NEXT-STAGE briefing: a fresh co-op battle equips on the pre-battle equip screen. Unusual for this table: it explains a screen that was SKIPPED, not a button that was refused, so it is raised at the skip. |
| STR_COOP_WAITING_FOR_JOIN | WIRED | - | Host input freeze banner. Raised by `CoopBattleUi::freezeBattleInputUntilActive()` (called from the top of `BattlescapeState::handle`) each time it refuses a HOST input while the battle handshake has not yet reached phase Active. The coop blob snapshot and the `battle_offer` send happen AFTER `SavedBattleGame::startFirstTurn()` (`CoopHandshake::emitPreparedOffer()`), so the host enters `BattlescapeState` before the client holds the blob. Notice class, never Sticky (would block every later banner for the rest of the battle). Like `STR_COOP_EQUIP_FROZEN` it explains an absence (no client has joined the handshake yet), not a refused press. |
| STR_COOP_WAITING_FOR_EQUIP | WIRED | - | Shown on the pre-battle equip screen's own message line (`Inventory::showWarning`) while THIS seat is ready and another seat that has something to equip is not; {0} = seatDisplayName() of the lowest such seat. Kept steady by the equip pump. |
| STR_COOP_ABORT_HOST_ONLY | INERT | - | Retired: either player's ABORT opens vanilla's `AbortMissionState` and its OK asks the unanimous abort vote (`coopAbortVoteRequest()`), so `Control::Abort` and its `controlStrKey()` row do not exist and nothing in `src/` references this key. The `.yml` value STAYS (both files). |
| STR_COOP_ZERO_TU_HOST_ONLY | WIRED | - | `BattlescapeState::btnZeroTUsClick` -> `BattleUnit::clearTimeUnits()`, a local state mint straight into the `unitsStats` bucket. |
| STR_COOP_REACTIONS_HOST_ONLY | INERT | - | Retired on the client: the client's hand right-click sends a `reaction_hands` intent the host runs with vanilla's own toggle (`coopInterceptReactionHands()`), so the client never reaches this string. `Control::HandReaction` stays for its HOST ownership term, which shows `STR_COOP_DENY_NOT_YOUR_UNIT`; `controlStrKey()` still maps the value to this key, but only the client-side authority term ever presented it. The `.yml` value STAYS (both files). The toggled fields (`preferredHandForReactions`, `reactionsDisabledFor{Left,Right}Hand`) are serialized (BattleUnit.cpp) and are NOT on `saveBlobExcludedUnitKey`'s list, so a local client toggle diverges saveBlob immediately. |
| STR_COOP_LEVEL_CHANGE_HOST_ONLY | INERT | - | Retired: a client's unit up/down press (`BattlescapeState::btnUnitUpClick` / `btnUnitDownClick`, gated by `coopRefuseIfNotMayCommand()` like the kneel button) reaches `BattlescapeGame::moveUpDown()`, which sends it as a `walk` order to the tile above or below through `coopInterceptWalkConfirm()`, so `Control::LevelChange` and its `controlStrKey()` row do not exist and nothing in `src/` references this key. The `.yml` value STAYS (both files). |
| STR_COOP_SPECTATOR_MODE | WIRED | - | The battle-ENTRY spectator notice, raised by `CoopBattleUi::showSpectatorMode()` from `CoopHandshake::selectOwnUnitAtEntry()` when this machine's seat commands no unit at all, so the entry auto-select had nothing to select. A REAL path, not defensive framing: a plain classic "NEW BATTLE > COOP" skirmish never calls `Soldier::setCoop()`, so without the harness's `newbattle_seat_soldier` test command the joining client owns ZERO battle units - which is exactly the fixture `test_input_gating.py`'s spectator scenario drives. Like `STR_COOP_EQUIP_FROZEN` it explains an absence rather than a refused press, and it is an entry notice, not sticky. |
| STR_COOP_SQUAD_LEFT_OUT | WIRED | - | The battle-ENTRY notice of a custom battle with three or more players: how many of this player's soldiers found no place on the craft, raised by `CoopBattleUi::showSquadLeftOut()` from `CoopHandshake::selectOwnUnitAtEntry()` |
| STR_COOP_CLIENT_CANNOT_SAVE | WIRED | - | `CoopState` code 123: the second player asked for a save of the campaign (`SaveGameState::think`, `PauseState::btnSaveClick`). |
| STR_COOP_LOCAL_LOAD_BLOCKED | WIRED | - | Two sites: the battlescape quick-load hotkey (`BattlescapeState::handle`, through the `localLoadsAllowed()` wrapper) and `LoadGameState::init`'s own chokepoint. SESSION-scoped, not client-only: `connectionTCP::localLoadsAllowed()` is false for the HOST too while a session is live. Presenter no-ops with no live battle, so a geoscape-side local load stays log-only - stated limit. |
| STR_COOP_CHAT_SYSTEM | WIRED | - | The player column of a LOCAL system chat line (`ChatMenu::addSystemMessage`, composed by `coopSyncedChat()` in connectionTCP.cpp on every machine, never sent on the wire), distinct from typed chat. Today its one user is the synced-option change line. |
| STR_COOP_CHAT_TO_SIDE | WIRED | - | The empty input box of the chat window (`ChatMenu::draw()`) in a game with X-COM and alien players while this player has an ally: the next message goes to the own team. TAB switches. |
| STR_COOP_CHAT_TO_ALL | WIRED | - | The same box after TAB: the next message goes to everybody. |
| STR_COOP_CHAT_SIDE_LINE | WIRED | - | `ChatMenu::senderText()`: the writer of a line that only one team reads, in the chat window and in the mini chat. |
| STR_COOP_SYNCED_OPTION_CHANGED | WIRED | - | The synced game option change line, posted on every machine when the host applies a change: {0} = the requester's player name, {1} = the option's own Advanced-screen description (`tr(description)`), {2} = `STR_YES` / `STR_NO` or the number. Host at apply, client at `synced_option_set`; never at a join or a battle_offer re-assert. |
| STR_COOP_SYNCED_OPTION | WIRED | - | The `[Synced] ` prefix on each synced option's row name in the Advanced options screen while a co-op session is active: {0} = the option's own description (`tr(description)`). Applied by `CoopSyncedOptions::rowName()` in connectionTCP.cpp (OptionsAdvancedState::addSettings); never sent on the wire. |
| STR_COOP_PLAYER | WIRED | - | `TransferBaseState`: the heading over the owners' names, only in a Separate campaign with three or four players. |
| STR_COOP_NAMES_LAST | WIRED | - | `CoopNames::list()` (CoopNames.cpp), the text for a list of players: puts the last name behind the others, "Anna and Ben", "Anna, Ben and Carl". |
| STR_COOP_NAMES_NEXT | WIRED | - | `CoopNames::list()`: puts each name between the first and the last behind the ones before it. |
| STR_COOP_NAMES_MORE | WIRED | - | `CrewLock::write()`: the last entry of a list of names that has no room for all of them: {0} = how many are not named, "Anna, Ben and 3 more". |
| STR_COOP_PLAYER_NUMBER | WIRED | - | `CoopNames::ofSeats()`: stands for a player whose name this machine does not know yet; {0} = the seat, counted from 1. |
| STR_COOP_WAITING_FOR | WIRED | - | CoopState's waiting windows: the wait for a battle to start ({0} = the list of players). |
| STR_COOP_WAITING_FOR_BASES | WIRED | - | CoopState's waiting windows: the wait for first bases, for the host and, with three or four players, for a player who has placed one ({0} = those without a base). |
| STR_COOP_WAITING_FOR_BASES_ANY | WIRED | - | The same wait without a known name, and with two players the wait of a player who has placed a base. |
| STR_COOP_WAITING_FOR_BEGIN | WIRED | - | The wait of a player who has placed a base, with three or four players when every player has one ({0} = the host). |
| STR_COOP_WAITING_FOR_LOAD | WIRED | - | CoopState's waiting windows: the host's wait for players who load the campaign ({0} = the list of players). |
| STR_COOP_WAITING_FOR_LOAD_ANY | WIRED | - | The same wait without a known name. |
| STR_COOP_WAITING_FOR_RECONNECT | WIRED | - | CoopState's waiting windows: the wait for lost players ({0} = the list of players). |
| STR_COOP_WAITING_FOR_RECONNECT_ANY | WIRED | - | The same wait without a known name. |
| STR_COOP_WAITING_FOR_LEFT | WIRED | - | CoopState's waiting windows: players who left a battle by choice, one or several ({0} = the list of players). |
| STR_COOP_WAITING_FOR_LEFT_ANY | WIRED | - | The same wait without a known name. |
| STR_COOP_REPAIRING_WITH | WIRED | - | CoopState's waiting windows: the host's window while a battle copy is repaired ({0} = the list of players). |
| STR_COOP_REPAIRING | WIRED | - | The same window without a known name. |
| STR_COOP_ALSO_ON_SCREEN | WIRED | - | The presence label on a SHARED Sell / Transfer / Alien Containment screen while another player has the same screen (same selection key) open: {0} = the other players' roster names. Drawn by SharedEcon::SelectionBinder; never sent on the wire. |
| STR_COOP_EACH_PLAYER_GETS | WIRED | - | In a Separate campaign, in place of the funds on the Sell screen of the page after a battle in which several players had a unit: {0} = each player's share of the value of the sales, in whole dollars. Drawn by SellState::showSaleTotal(); never sent on the wire. |
| STR_COOP_SPLIT_WITH | WIRED | - | The line over the buttons of the same screen: {0} = the names of the other players who get a share, each in its player's colour, on the screen or not. Drawn by SharedEcon::SelectionBinder in the place of STR_COOP_ALSO_ON_SCREEN; never sent on the wire. |
| STR_COOP_ALIEN_MISSILES_DESTROYED_XCOM_BASE | WIRED | - | The message the alien player of a PvP campaign gets when a missile strike of its forces destroys an X-COM base: {0} = the base's name. SharedEcon::baseDestroyedText picks it over `STR_ALIEN_MISSILES_HAVE_DESTROYED_OUR_BASE`, which every X-COM player gets. Shown by GeoscapeState::showBaseDestroyed on an alien host and by the `base_destroyed` applier on an alien client; the text is never sent on the wire. |
| STR_COOP_ALIEN_BRIEFING | WIRED | - | The briefing text on the machine of a player who plays the aliens, against X-COM players or with every player on the aliens, in place of the mission's own text, which holds X-COM's orders. BriefingState's constructor, also when the briefing is opened again during the battle. |
| STR_COOP_XCOM_HAS_LEFT | WIRED | - | The message over the alien player's debriefing when X-COM aborted a PvP mission, which needs no vote (CoopState 562, connectionTCP::coopTellBattleGivenUp). |
| STR_COOP_ALIENS_HAVE_SURRENDERED | WIRED | - | The message over X-COM's debriefing when the alien side of a PvP battle gave up (CoopState 568, connectionTCP::coopTellBattleGivenUp). |
| STR_COOP_ALIENS_SURRENDER_QUESTION | WIRED | - | The question in the ABORT window of a player who plays the aliens against X-COM players, without the numbers of X-COM's units (AbortMissionState). |
| STR_COOP_CAMPAIGN_NEEDS_XCOM_PLAYER | WIRED | - | The text of the small dialog a NEW co-op campaign lobby opens when a team pick would put both players on the Alien team (no PvE2 campaigns): LobbyMenu::setPlayerTeam refuses the pick and pushes CampaignTeamRefusedState (file-local, LobbyMenu.cpp), one OK button that closes it; the row keeps its team and nothing is sent. Never shown in a Custom Battle lobby (PvE2 stays a Custom Battle mode), in a resume lobby or in single player. |
| STR_COOP_SHARED_CAMPAIGN_NO_ALIEN_TEAM | WIRED | - | The text of the small dialog a NEW co-op campaign lobby whose campaign type is Shared opens on any pick that would put a player on the Alien team: LobbyMenu::setPlayerTeam refuses the pick and pushes CampaignTeamRefusedState (the dialog of STR_COOP_CAMPAIGN_NEEDS_XCOM_PLAYER), one OK button that closes it; the row keeps its team and nothing is sent. Never shown in a Separate campaign lobby (an Alien pick there starts a PvP campaign), in a Custom Battle lobby, in a resume lobby or in single player. |
| STR_COOP_EQUIP_OWNER | WIRED | - | The pre-battle equip screen's owner line over a partner's soldier (`coopEquipApplyViewLook()`), the same "Owner: <name>" line the released game shows in `InventoryState`. |
| STR_COOP_MISSION_BELONGS_TO_PLAYER | WIRED | - | Separate campaign: the refusal shown when a player sends a craft to the partner's mission (`MissionDetectedState`, `MultipleTargetsState`, `UfoDetectedState`). |
| STR_COOP_MISSION_OWNER | WIRED | - | Separate campaign: the "Owner: <name>" line on the UFO, mission and alien base detection windows (`UfoDetectedState`, `MissionDetectedState`, `AlienBaseState`). |
| STR_COOP_FINAL_MISSION | WIRED | - | The title of the vote window that asks every player before the final mission (`connectionTCP::openVoteMenu`). |
| STR_COOP_VOTE_EVERYBODY | WIRED | - | The rule line of the vote window for ABORT and the final mission (`VoteMenu`). |
| STR_COOP_SHARED | WIRED | - | Separate campaign: the owner name shown by STR_COOP_MISSION_OWNER for a target both players share. |
| STR_COOP_NOT_YOUR_SOLDIER | WIRED | - | Separate campaign command refusal (`SharedEcon` soldier commands): the soldier belongs to the partner. Distinct from the battle deny STR_COOP_DENY_NOT_YOUR_UNIT, which answers a battle order. |
| STR_COOP_CRAFT_OTHERS_ABOARD | WIRED | - | The Transfer screen's message on a craft with another player's soldiers aboard (`SharedEcon::craftTransferRefusal`), and the host's refusal of an order for such a craft (`transferValidate`, shown in COOP_DLG_SHARED_FAIL). {0} = the soldiers' owners. |
| STR_COOP_NOT_YOUR_CRAFT | WIRED | - | Separate campaign: the notice a visitor gets for a click that would change the partner's craft (`SeparateEcon::refuseForeignCraftChange`; craft screen, pilots, item arrows, craft templates). |
| STR_COOP_CREW_ALTERNATE | WIRED | - | Button under the base's and the craft's soldier list (`CrewControls`): the crew leaves the craft in turn, a soldier of each player. Shown while the soldiers of exactly two players are at the base. |
| STR_COOP_CREW_SEQUENCE | WIRED | - | Button of the same lists: the crew leaves the craft one player after the other, the host's soldiers first. |
| STR_COOP_CREW_OWN_ONLY | WIRED | - | Switch of the same lists: only the player's own soldiers are listed, and a move keeps them on the places they hold. |
| STR_COOP_CREW_LOCKED_IN | WIRED | - | With traditional turns, the window over the base's or the craft's soldier list (`CrewLockState`) when soldiers cannot leave their craft in the first turn: {0} = their names. Opens with the list and when a change of the order locks the first one in. |
| STR_COOP_CREW_LOCKED | WIRED | - | The same as a red line under these lists (`CrewControls`) and on the landing question, as long as somebody is locked in: {0} = the names. |
| STR_COOP_MONTHLY_LIMIT_REACHED | WIRED | - | A refused campaign order (`SharedEcon::showFail`): the order holds more than the monthly purchase limit leaves. |
| STR_COOP_NOT_FOR_SALE | WIRED | - | A refused campaign order (`SharedEcon::showFail`): the Purchase screen does not offer this row at this base. |
| STR_COOP_REFUSED_BASE_GONE | WIRED | - | A refused campaign order (`SharedEcon::showFail`): the sentence for the host's short reason, `failSentence` maps it. |
| STR_COOP_REFUSED_CRAFT_GONE | WIRED | - | A refused campaign order (`SharedEcon::showFail`): the sentence for the host's short reason, `failSentence` maps it. |
| STR_COOP_REFUSED_CRAFT_BUSY | WIRED | - | A refused campaign order (`SharedEcon::showFail`): the sentence for the host's short reason, `failSentence` maps it. |
| STR_COOP_REFUSED_TARGET_GONE | WIRED | - | A refused campaign order (`SharedEcon::showFail`): the sentence for the host's short reason, `failSentence` maps it. |
| STR_COOP_REFUSED_SOLDIER_GONE | WIRED | - | A refused campaign order (`SharedEcon::showFail`): the sentence for the host's short reason, `failSentence` maps it. |
| STR_COOP_REFUSED_SOLDIER_BUSY | WIRED | - | A refused campaign order (`SharedEcon::showFail`): the sentence for the host's short reason, `failSentence` maps it. |
| STR_COOP_REFUSED_NO_TRAINING_SPACE | WIRED | - | A refused campaign order (`SharedEcon::showFail`): the sentence for the host's short reason, `failSentence` maps it. |
| STR_COOP_REFUSED_FACILITY_GONE | WIRED | - | A refused campaign order (`SharedEcon::showFail`): the sentence for the host's short reason, `failSentence` maps it. |
| STR_COOP_REFUSED_FACILITY_LIMIT | WIRED | - | A refused campaign order (`SharedEcon::showFail`): the base has the maximum number of that facility. |
| STR_COOP_REFUSED_FACILITY_NEEDS | WIRED | - | A refused campaign order (`SharedEcon::showFail`): the base lacks a base function that the facility requires. |
| STR_COOP_REFUSED_PROJECT_GONE | WIRED | - | A refused campaign order (`SharedEcon::showFail`): the sentence for the host's short reason, `failSentence` maps it. |
| STR_COOP_REFUSED_OTHER | WIRED | - | A refused campaign order (`SharedEcon::showFail`): the sentence for the host's short reason, `failSentence` maps it. |
| STR_COOP_ACTION_REFUSED | WIRED | - | Separate campaign command refusal (`SharedEcon`) for a command aimed at the partner's base that the base owner rules do not allow. Battle orders never use it (distinct deny rows). |
| STR_COOP_BASE_PLACE_KEPT | WIRED | - | The host's refusal of an order for a new base in a Separate campaign when the only free places of the eight are kept for players who have no base (`SharedEcon::newBaseRefusal`). Sent as the refusal's reason and shown in the refusal window (COOP_DLG_SHARED_FAIL). |
| STR_COOP_HOST_SELECTING_BASE_SITE | WIRED | - | Shared campaign start: the second player's watch strip (`CoopSiteWatchState`) while the host places the first base; {0} is the host's name. |
| STR_COOP_LOBBY_READY | WIRED | - | The READY button of the lobby (`LobbyMenu`) and of the host's battle settings (`NewBattleState`), and the mark in the lobby's Status column. |
| STR_COOP_LOBBY_NOT_READY | WIRED | - | The mark in the lobby's Status column for a player who has not pressed READY. |
| STR_COOP_LOBBY_STATUS | WIRED | - | The heading of the lobby's READY column. |
| STR_COOP_LOBBY_PRESS_READY | WIRED | - | The lobby's line (`LobbyMenu::waitingText`) for a player who has not pressed READY, once somebody has joined: `{N}` = how many players are here. |
| STR_COOP_LOBBY_CHOOSE_THEN_READY | WIRED | - | The same line for the host of a new custom battle: a setting changed later takes READY back, so the settings come first. |
| STR_COOP_LOBBY_CHOOSE_AND_EQUIP | WIRED | - | The same line while the host has not opened EQUIP CRAFT in the battle settings. Before that nobody else can choose soldiers. Not when everybody plays the aliens. |
| STR_COOP_LOBBY_EQUIP_THEN_READY | WIRED | - | The same line for another player on X-COM's side who has not opened the own EQUIP CRAFT: without it that player has no soldiers in the battle. |
| STR_COOP_LOBBY_ALL_READY_PRESS | WIRED | - | The same line for the host when everybody has pressed READY: `{0}` = the button that starts. |
| STR_COOP_LOBBY_ALL_READY_BATTLE | WIRED | - | The same for the others before a custom battle: `{0}` = the host's name. |
| STR_COOP_LOBBY_ALL_READY_CAMPAIGN | WIRED | - | The same for the others before a new campaign: `{0}` = the host's name. |
| STR_COOP_LOBBY_ALL_READY_RESUME | WIRED | - | The same for the others before a saved campaign: `{0}` = the host's name. |
| STR_COOP_LOBBY_WAITING_FOR_READY | WIRED | - | The same line for a player who has pressed READY: `{0}` = the names of those who have not. |
| STR_COOP_LOBBY_ONE_JOINS | WIRED | - | The same line while another player's game is not done with its join. |
| STR_COOP_LOBBY_SOME_JOIN | WIRED | - | The same for more than one player, `{0}` = their names. |
| STR_COOP_LOBBY_JOINING | WIRED | - | The Status column of a player whose game is not done with its join. |
| STR_COOP_LOBBY_MISSING | WIRED | - | The Status column of a player of the saved campaign who is not in the lobby. |
| STR_COOP_PLAYER_HAS_JOINED | WIRED | - | The chat line of the other players when `{0}` joins. |
| STR_COOP_PLAYER_HAS_LEFT | WIRED | - | The host's window and the chat line of the other players when `{0}` leaves. |
| STR_COOP_PLAYERS_HAVE_LEFT | WIRED | - | The same window of the host when more than one player has left before its OK. |
| STR_COOP_LOBBY_SETTINGS_CHANGED | WIRED | - | The same line after a changed setting took READY back for all, until this player presses it again. |
| STR_COOP_LOBBY_BATTLE_NEEDS_READY | WIRED | - | The dialog (`COOP_DLG_NOT_READY`) on OK in the battle settings while somebody has not pressed READY: `{0}` = the names. No battle is made. |
| STR_COOP_INVALID_PORT | WIRED | - | The dialog (`COOP_DLG_INVALID_PORT`) over HOST, DIRECT CONNECT, ADD SERVER or the server list when the typed or saved port is not a whole number from 1 to 65535. OK returns to that window, nothing is saved or sent. |
| STR_COOP_NO_PLAYER_NAME | WIRED | - | The dialog (`COOP_DLG_NO_PLAYER_NAME`) on HOST or JOIN with an empty player name: in the server list, the HOST window and the DIRECT CONNECT window. |
| STR_COOP_NO_ADDRESS | WIRED | - | The dialog (`COOP_DLG_NO_ADDRESS`) over DIRECT CONNECT, ADD SERVER or the server list when the typed or saved address is empty or still the placeholder. OK returns to that window, nothing is saved or sent. |
| STR_COOP_NOBODY_CAN_JOIN | WIRED | - | The host's waiting window while its running game waits for the second player and the last try to open a room for them failed, or the server that has the room has been silent for a minute. `{0}` = one of the STR_COOP_NO_ROOM_* texts. The "Waiting for ... to reconnect" line follows. |
| STR_COOP_NO_ROOM_PORT_IN_USE | WIRED | - | The reason in STR_COOP_NOBODY_CAN_JOIN: another program has the host's port (`{0}`). Picked by `waitingHostTrouble()`, as the three below. The HOST window has a text of its own, which advises another port. |
| STR_COOP_NO_ROOM_PORT | WIRED | - | The reason in STR_COOP_NOBODY_CAN_JOIN: the host's port (`{0}`) cannot be opened, and no other program has it. |
| STR_COOP_NO_ROOM_SERVER_SILENT | WIRED | - | The reason in STR_COOP_NOBODY_CAN_JOIN: the matchmaking server does not answer. `{0}` = the technical reason. |
| STR_COOP_NO_ROOM_REFUSED | WIRED | - | The reason in STR_COOP_NOBODY_CAN_JOIN: the matchmaking server refused the room. `{0}` = its answer. |
| STR_COOP_LEAVE_RUNNING_CAMPAIGN | WIRED | - | The question (`COOP_DLG_LEAVE_CAMPAIGN`) on CANCEL in the HOST window over a co-op campaign that was started or resumed on this machine: SAVE & QUIT, ABANDON GAME or CANCEL. |
| STR_COOP_DISCONNECT | WIRED | - | The Disconnect button of the second player's watch strip (`CoopSiteWatchState`): leaves the session for the main menu. |
| STR_COOP_DISCONNECT_QUESTION | WIRED | - | The question (`CoopState` 565, YES / NO) that Escape opens over the second player's hold (`CoopState` 68) while it waits for the host to resume the game. |
| STR_COOP_JOIN_LEAVES_BATTLE | WIRED | - | The question (`CoopState` 567, YES / NO) before a player whose own custom battle is loaded joins another player's game, from the server list or the Direct Connect window. |
| STR_COOP_REPAIR_FAILED_HOLD | WIRED | - | The second player's hold (`CoopState` 68) after a repair of the battle that failed; its button is STR_COOP_DISCONNECT. |
| STR_COOP_MAP_FILE_MISSING | WIRED | - | The window (`CoopState` 568) of a player whose game cannot load the battle because a map file of a mod is missing there or is another version; {0} is the file. Its button is OK, or STR_COOP_DISCONNECT when the battle waits for this player. |
| STR_COOP_MAP_FILE_MISSING_PARTNER | WIRED | - | The same on the host: the window (`CoopState` 568) after a start that was called off, and the words of the waiting window (`CoopState` 62) when the battle waits; {0} is the player, {1} the file. |
| STR_COOP_BATTLE_CALLED_OFF | WIRED | - | The second paragraph of the host's window (`CoopState` 568) after a battle start that was called off. |
| STR_COOP_HOST_BUILDING_BASE | WIRED | - | Shared campaign start: the second player's watch strip (`CoopSiteWatchState`) while the host builds the first base after naming it (the custom initial base option: access lift and start facilities); {0} is the host's name. |

## Rules for new keys

- Every refusal gets a reason-specific key. A generic key such as "Action
  refused" is never added: distinct refusals are never collapsed into one
  message.
- Never add a second key for a sentence a live key already says (both
  ownership refusals reuse `STR_COOP_DENY_NOT_YOUR_UNIT`; busy waits reuse
  `STR_COOP_DENY_BUSY`). Two keys for one sentence let a translator make the
  wire deny and the local refusal disagree about the same fact.

## PLANNED KEYS

**INFORMATIONAL ONLY - these are NOT whitelist entries and are NOT in the
`.yml` files yet.** The change that adds a key moves it into the WHITELIST
table above, in the same commit.

| KEY (planned, backticked on purpose - see the parse contract) | NOTE |
|---|---|
| `STR_COOP_HALT_PROXIMITY` | halt `reason:"prox"`. Not producible by the current walk code. |
| `STR_COOP_HALT_FELL` | halt `reason:"fall"`. Not producible by the current walk code. |

`no_tu` and `no_energy` deliberately add NOTHING: the halt presenter reuses
vanilla `STR_NOT_ENOUGH_TIME_UNITS` / `STR_NOT_ENOUGH_ENERGY`. Those are not
`STR_COOP_*` keys and never enter this table.

## HOW TO APPEND A ROW

In the SAME commit that adds, wires, re-words or retires the key:

1. Add or edit the key in **both** `bin/common/Language/en-US.yml` and
   `bin/common/Language/en-GB.yml`.
2. Add **one** row to the WHITELIST table above (or edit the existing row -
   never add a second row for a key that already has one). Keep the column
   order `| KEY | STATE | PENDING | DISPOSITION |`.
3. If you moved a key out of PLANNED KEYS, delete its planned row.
4. Set `STATE` truthfully: `WIRED` once `src/` references it, `INERT` if the
   change deliberately left it present-but-unreferenced, `ORPHAN` otherwise.
5. Copy `bin/common` + `bin/standard` into `bin/x64/Release/` (robocopy)
   before running the harness, and assert **exact text**, never non-emptiness.
