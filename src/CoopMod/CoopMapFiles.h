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
#include <string>
#include <json/json.h>

namespace OpenXcom
{

class Game;
class SavedBattleGame;

// A battle that the second player's game cannot load because a map file is missing there. The join check compares the
// mods' names, versions and order, not their files, so the first battle that needs the file finds it out.

// The map files a battle needs, for the host's battle_offer: [{"name", "parts"}], one entry per map data set.
Json::Value coopBattleMapSets(SavedBattleGame* battle);
// The first of these files that this machine does not have, or has with fewer parts ("TERRAIN/PLANE.MCD"). Empty when
// every one is there, and for an offer without the list.
std::string coopMissingMapFile(const Json::Value& sets);

// This machine's own battle_offer cannot be loaded: the window that says so. `leaves`: the battle waits for this player
// (it runs already, or cannot be called off), so its button leaves the game, and the player can come back with the file.
void coopShowOwnMapFileMissing(Game* game, const std::string& file, bool leaves);

// The host's side, and that of the other players. `player` cannot load the battle that was offered.
// The start was called off: the window opens once the screen the start fell back to is up (coopMapFileMissingPump).
void coopNotePartnerMapFileMissing(Game* game, const std::string& player, const std::string& file);
void coopMapFileMissingPump(Game* game);
// Its words for another window that opens first, "" when there are none. They are not shown again.
std::string coopTakeCalledOffText();
// The battle waits for that player: the words of the waiting window, "" when the last refusal had another reason.
void coopSetWaitsForMapFile(Game* game, const std::string& player, const std::string& file);
std::string coopWaitsForMapFile();

}
