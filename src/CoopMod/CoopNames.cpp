/*
 * Copyright 2010-2026 OpenXcom Developers.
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
#include "CoopNames.h"
#include "connectionTCP.h"
#include "../Battlescape/BattlescapeState.h"
#include "../Engine/Game.h"
#include "../Engine/Language.h"
#include "../Savegame/SavedBattleGame.h"

namespace OpenXcom
{

namespace
{

/**
 * Puts two texts into the places {0} and {1} of a pattern. One pass over the pattern, so a name that holds "{1}" itself
 * stays as the player wrote it.
 */
std::string joinPair(const std::string &pattern, const std::string &first, const std::string &second)
{
	std::string text;
	for (size_t i = 0; i < pattern.size(); )
	{
		if (pattern.compare(i, 3, "{0}") == 0)
		{
			text += first;
			i += 3;
		}
		else if (pattern.compare(i, 3, "{1}") == 0)
		{
			text += second;
			i += 3;
		}
		else
		{
			text += pattern[i++];
		}
	}
	return text;
}

/**
 * The other player's name in a battle of two players that keeps no list of its players (a custom battle): the live
 * connection knows it. Empty for every other seat.
 */
std::string peerName(int seat)
{
	SavedBattleGame *battle = connectionTCP::getStaticBattle();
	BattlescapeState *screen = battle ? battle->getBattleState() : nullptr;
	if (!connectionTCP::isBattlescapeStateLive(screen) || connectionTCP::seatCount() != 2 || seat != connectionTCP::partnerSeat())
	{
		return "";
	}
	return screen->getGame()->getCoopMod()->getCurrentClientName();
}

}

/**
 * Puts names into one list: "Anna", "Anna and Ben", "Anna, Ben and Carl".
 * @param lang The game's language.
 * @param names The names in the order in which they are listed.
 * @return The list, empty without a name.
 */
std::string CoopNames::list(const Language *lang, const std::vector<std::string> &names)
{
	if (names.empty())
	{
		return "";
	}
	std::string text = names.front();
	for (size_t i = 1; i < names.size(); ++i)
	{
		const bool last = i + 1 == names.size();
		text = joinPair(lang->getString(last ? "STR_COOP_NAMES_LAST" : "STR_COOP_NAMES_NEXT"), text, names[i]);
	}
	return text;
}

/**
 * Puts the names of these seats into one list.
 * @param lang The game's language.
 * @param seats The seats in the order in which they are listed.
 * @return The list, empty without a seat.
 */
std::string CoopNames::ofSeats(const Language *lang, const std::vector<int> &seats)
{
	std::vector<std::string> names;
	for (int seat : seats)
	{
		std::string name = connectionTCP::seatName(seat);
		if (name.empty())
			name = peerName(seat);
		names.push_back(name.empty() ? std::string(lang->getString("STR_COOP_PLAYER_NUMBER").arg(seat + 1)) : name);
	}
	return list(lang, names);
}

/**
 * A sentence about players, such as "Waiting for Anna and Ben to reconnect...".
 * @param lang The game's language.
 * @param id The text with {0} for the list.
 * @param idNoNames The text for the case that no name is known, "Waiting for players to reconnect...".
 * @param names The names in the order in which they are listed.
 * @return The sentence.
 */
std::string CoopNames::sentence(const Language *lang, const std::string &id, const std::string &idNoNames, const std::vector<std::string> &names)
{
	return names.empty() ? std::string(lang->getString(idNoNames)) : std::string(lang->getString(id).arg(list(lang, names)));
}

}
