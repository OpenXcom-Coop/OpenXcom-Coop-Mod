#pragma once
/*
 * Copyright 2010-2016 OpenXcom Developers.
 * Copyright 2023-2026 XComCoopTeam (https://www.moddb.com/mods/openxcom-coop-mod)
 *
 * This file is part of OpenXcom.
 *
 * OpenXcom is free software: you can redistribute it and/or modify
 * it under the terms of the GNU General Public License as published by
 * the Free Software Foundation, either version 3 of the License, or
 * (at your option) any later version.
 *
 * OpenXcom is distributed in the hope that it will be useful,
 * but WITHOUT ANY WARRANTY; without even the implied warranty of
 * MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
 * GNU General Public License for more details.
 *
 * You should have received a copy of the GNU General Public License
 * along with OpenXcom.  If not, see <http://www.gnu.org/licenses/>.
 */

#include <cstdint>
#include <vector>

namespace OpenXcom
{

// the save hook pairs take YAML nodes. Declared inside OpenXcom, where Engine/Yaml.h defines them: every file that
// includes SavedGame.h includes this header.
namespace YAML { class YamlNodeReader; class YamlNodeWriter; }

class BattlescapeState;
class SavedBattleGame;
class SavedGame;

/// What a save says about hotseat, read while the save loads and kept on its SavedGame. The running game takes it over
/// with coopHotseatAdopt() once the whole save has loaded, so a save that fails to load changes nothing.
struct CoopHotseatSaved
{
	bool on = false;
	bool reactionFire = false;
	int phase = 0;                   // the battle's: whose turn it is (CoopHotseatPhase)
	std::vector<std::uint8_t> stash; // the battle's: the explored map of the player not at the keyboard
	int lastAlien = -1;              // the battle's: the alien player 2 commanded last
};

/**
 * the battle half of
 * the local HOTSEAT mode the NEW BATTLE screen arms (connectionTCP::_isHotseatActive, issue #136).
 * Player 1 commands X-COM on vanilla's player side; player 2 commands the aliens on vanilla's alien
 * side. One battle round is one vanilla round (X-COM, aliens, civilians): the turn counter, time units,
 * wounds, fire and reinforcements run as in a normal battle.
 *
 * MECHANISM: for player 2's turn FACTION_PLAYER and FACTION_HOSTILE swap on every
 * unit (convertToFaction() only - original factions stay, i.e. vanilla's mind-control state) and the
 * active side reads FACTION_PLAYER (SavedBattleGame::coopSetSide()), so every vanilla player rule
 * (selection, sight, the map, the HUD, END TURN) serves player 2. The swap is made when the aliens'
 * turn screen closes (BattlescapeState::init()) and undone at the top of BattlescapeGame::endTurn()
 * when player 2 ends the turn, so no side start ever runs while swapped (BattleUnit::prepareNewTurn()
 * reverts a swapped faction).
 *
 * MAPS: one stash holds the explored map of the player who is not at the keyboard (the vanilla
 * per-tile discovered bits, CoopFog.h's 3-bit byte); each hand-over swaps it with the live bits. Player
 * 2's first turn starts from an unexplored map, as in older versions.
 *
 * Local only: no wire, no hash. Every function is a no-op unless coopHotseatBattle(), so single player
 * without the toggle and every co-op battle are byte-identical.
 */

/// True while a hotseat battle may run: the NEW BATTLE toggle is armed and this machine is in no co-op
/// session (connectionTCP::getCoopStatic() false).
bool coopHotseatBattle();

/// True during player 2's turn (factions swapped, the side reading FACTION_PLAYER).
bool coopHotseatAlienTurn();

/// True between player 1's END TURN and the hand-over to player 2 (side FACTION_HOSTILE, factions not yet
/// swapped). BattlescapeGame::think() runs no alien AI then: the frame in which a key or click closes the
/// aliens' turn screen runs BattlescapeState::think() before BattlescapeState::init() hands the battle over.
bool coopHotseatAwaitsPlayer2(const SavedBattleGame* s);

/// The briefing's OK: a battle (or a mission stage) starts on player 1's turn, no stash. A battle screen that is only
/// built again (the options' OK) or that shows a loaded battle keeps the turn and both maps.
void coopHotseatOnBattleStart();

/// BattlescapeState::init()'s first statement: once the aliens' turn screen has closed (side
/// FACTION_HOSTILE right after player 1's turn), hand the battle to player 2.
void coopHotseatOnInit(BattlescapeState* bs, SavedBattleGame* s);

/// BattlescapeGame::endTurn()'s first statement: player 2 ended the turn - hand the battle back (the
/// side reads FACTION_HOSTILE again) before vanilla's end-of-side work runs.
void coopHotseatOnEndTurn(SavedBattleGame* s);

/// BattlescapeState::finishBattle()'s first statement: a battle that ends on player 2's turn (an abort)
/// gets its real factions and X-COM's explored map back before the debriefing reads them.
void coopHotseatOnFinishBattle(SavedBattleGame* s);

/// DebriefingState's constructor: clear the battle's hotseat state. A New Battle's hotseat is scoped to that one
/// battle, so the toggle is disarmed; a campaign's (campaign = true) stays armed for its next battles until the
/// player presses DISABLE HOTSEAT in the HOST window or returns to the main menu.
void coopHotseatOnDebriefing(bool campaign);

/// Map::hiddenMovementShown(): true = force the HIDDEN MOVEMENT screen. In a hotseat battle every
/// non-player side (the end of player 2's turn, the civilians' turn) is hidden from both players.
bool coopHotseatHidesMap(const SavedBattleGame* s);

/// For a human alien side, BattlescapeGame::init() arms the start-of-turn
/// panic check on player 2's turn from turn 1; think() then runs coopHandlePanickingHotseat().
bool coopHotseatArmsPanic(const SavedBattleGame* s);

/// UnitWalkBState's walk-step reaction check - true = no reaction fire on a walk step, i.e. a
/// hotseat battle whose REACT FIRE toggle is off (as in older versions' UnitWalkBState; the other triggers stay).
bool coopHotseatWalkReactionOff();

/// coopFactionHumanCommanded() outside a co-op battle - in a hotseat battle a human commands
/// both FACTION_PLAYER and FACTION_HOSTILE (the human-commanded checks then skip the AI weapon-use
/// delay and the AI "aggro" step of a reaction).
bool coopHotseatFactionHuman(int faction);

/// for its lifetime on player 2's turn the real factions are back, so
/// BattlescapeGame::checkForCasualties() keeps vanilla's kill accounting (who killed whom, the killer's
/// morale, the mind-control credit). Nest-safe: only the outermost guard swaps.
struct CoopHotseatRealFactions
{
	explicit CoopHotseatRealFactions(SavedBattleGame* s);
	~CoopHotseatRealFactions();
	CoopHotseatRealFactions(const CoopHotseatRealFactions&) = delete;
	CoopHotseatRealFactions& operator=(const CoopHotseatRealFactions&) = delete;
	SavedBattleGame* _s;
	bool _active;
};

/// the BATTLE-save hook pair, beside BattleAuthority.h's coopSaveActiveSeat /
/// coopLoadActiveSeat in SavedBattleGame::save() / ::load(). A hotseat battle's save carries whose turn it
/// is, the stashed explored map, player 2's last alien and the REACT FIRE toggle; the load keeps them in @a saved.
/// Outside hotseat nothing is written (an SP save stays byte-identical); a battle without the keys is no hotseat battle.
void coopSaveHotseat(YAML::YamlNodeWriter& writer);
void coopLoadHotseat(const YAML::YamlNodeReader& reader, CoopHotseatSaved& saved);

/// The CAMPAIGN-save pair, in SavedGame::save() / ::load(): a campaign that plays its battles in hotseat says so in its
/// save, with the REACT FIRE toggle. Nothing is written for any other game.
void coopSaveCampaignHotseat(YAML::YamlNodeWriter& writer, bool campaign);
void coopLoadCampaignHotseat(const YAML::YamlNodeReader& reader, CoopHotseatSaved& saved);

/// A loaded game becomes the running game: hotseat is on or off as that save says, and a hotseat battle resumes its
/// turn and maps. Called by every loader after Game::setSavedGame().
void coopHotseatAdopt(const SavedGame* save);

} // namespace OpenXcom
