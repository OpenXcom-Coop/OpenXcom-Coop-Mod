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
#include <vector>

namespace OpenXcom
{

class Game;
class Language;

/// The players a machine waits for, by what they are doing. Each list is in the order of the seats.
struct CoopAbsent
{
	std::vector<int> repairing; // get a fresh copy of the battle
	std::vector<int> left;      // gone, with the Disconnect button
	std::vector<int> gone;      // gone, the connection was lost
	std::vector<int> loading;   // here, without the world or the battle yet
	bool empty() const { return repairing.empty() && left.empty() && gone.empty() && loading.empty(); }
};

/**
 * Who the game waits for. A player who leaves a running game stops it for everybody until that player is back, and every
 * machine says for whom.
 */
namespace CoopAbsence
{

/// Every other player who does not play right now.
CoopAbsent others();
/// One line for each kind: "Waiting for Anna and Ben to reconnect...", then "Waiting for Carl to load...". Empty for nobody.
std::string text(const Language *lang, const CoopAbsent &absent);

/// A client that plays: the players who left the running game and are not back in it. Players who load together with
/// everybody, at the start of a game or a battle, are not in it.
CoopAbsent waitedFor();
/// Once per frame. Opens the waiting window of a client that plays. @a quiet = nothing of the battle is still being shown.
void pump(Game *game, bool quiet);

}

}
