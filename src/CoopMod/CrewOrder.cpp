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
#include "CrewOrder.h"
#include <algorithm>
#include <map>
#include "CoopPlayers.h"
#include "CoopSide.h"
#include "SharedEcon.h"
#include "connectionTCP.h"
#include "../Engine/Game.h"
#include "../Engine/Options.h"
#include "../Savegame/Base.h"
#include "../Savegame/Craft.h"
#include "../Savegame/SavedGame.h"
#include "../Savegame/Soldier.h"

namespace OpenXcom
{

namespace CrewOrder
{

namespace
{

/// The soldiers per seat, each player's in the order of the list. Soldiers without a player are in @a rest.
std::map<int, std::vector<Soldier*>> bySeat(const std::vector<Soldier*>& soldiers, std::vector<Soldier*>& rest)
{
	std::map<int, std::vector<Soldier*>> seats;
	for (Soldier* soldier : soldiers)
	{
		const int seat = soldier->getOwnerPlayerId();
		if (seat >= 0 && seat < COOP_MAX_SEATS)
			seats[seat].push_back(soldier);
		else
			rest.push_back(soldier);
	}
	return seats;
}

/// The places in the list that the soldiers of one craft hold (nullptr: the soldiers without a craft).
std::vector<size_t> placesOf(const std::vector<Soldier*>& order, const Craft* craft)
{
	std::vector<size_t> places;
	for (size_t i = 0; i < order.size(); ++i)
		if (order[i]->getCraft() == craft)
			places.push_back(i);
	return places;
}

std::vector<Soldier*> at(const std::vector<Soldier*>& order, const std::vector<size_t>& places)
{
	std::vector<Soldier*> soldiers;
	for (size_t place : places)
		soldiers.push_back(order[place]);
	return soldiers;
}

void put(std::vector<Soldier*>& order, const std::vector<size_t>& places, const std::vector<Soldier*>& soldiers)
{
	for (size_t i = 0; i < places.size(); ++i)
		order[places[i]] = soldiers[i];
}

}

/**
 * Deals the soldiers in turn among their players: the first of the host, the first of the second player, and so on.
 * Each player's soldiers keep their order. Soldiers without a player go last.
 */
std::vector<Soldier*> inTurn(const std::vector<Soldier*>& soldiers)
{
	std::vector<Soldier*> dealt, rest;
	const auto seats = bySeat(soldiers, rest);
	for (size_t round = 0; dealt.size() + rest.size() < soldiers.size(); ++round)
		for (const auto& seat : seats)
			if (round < seat.second.size())
				dealt.push_back(seat.second[round]);
	dealt.insert(dealt.end(), rest.begin(), rest.end());
	return dealt;
}

/**
 * Puts the soldiers one player after the other, the host's first. Each player's soldiers keep their order.
 */
std::vector<Soldier*> inSequence(const std::vector<Soldier*>& soldiers)
{
	std::vector<Soldier*> sequence, rest;
	for (const auto& seat : bySeat(soldiers, rest))
		sequence.insert(sequence.end(), seat.second.begin(), seat.second.end());
	sequence.insert(sequence.end(), rest.begin(), rest.end());
	return sequence;
}

/**
 * How many players the soldiers belong to.
 */
int players(const std::vector<Soldier*>& soldiers)
{
	std::vector<Soldier*> rest;
	return (int)bySeat(soldiers, rest).size();
}

/**
 * The soldiers of a base in the order in which they leave their craft. That is the order of the roster. In a Separate
 * campaign a craft whose crew nobody has put in another order yet is dealt in turn among the players: its crew holds
 * the same places of the roster, in that order.
 */
std::vector<Soldier*> leaving(Base* base)
{
	std::vector<Soldier*> order(*base->getSoldiers());
	if (connectionTCP::isSeparateCampaignStatic())
		for (const Craft* craft : *base->getCrafts())
			if (!craft->isCrewOrderByHand())
			{
				const std::vector<size_t> places = placesOf(order, craft);
				put(order, places, inTurn(at(order, places)));
			}
	return order;
}

/**
 * The soldiers of a base that this machine's player sees in a soldier list, in the order in which they leave the craft:
 * their own and those of every player on the same side.
 */
std::vector<Soldier*> everyone(Game* game, Base* base)
{
	std::vector<Soldier*> soldiers = leaving(base);
	const SavedGame* save = game->getSavedGame();
	if (CoopSide::pvpOneWorld(save))
	{
		const bool aliens = CoopSide::thisMachinePlaysAliens(save);
		soldiers.erase(std::remove_if(soldiers.begin(), soldiers.end(), [&](const Soldier* soldier)
			{
				return !SharedEcon::ownsSoldier(game, soldier)
					&& CoopSide::seatPlaysAliens(CoopSide::gamemode(save), soldier->getOwnerPlayerId()) != aliens;
			}), soldiers.end());
	}
	return soldiers;
}

/**
 * The rows of a soldier list: everyone(), or this player's own soldiers alone while the player has chosen that.
 */
std::vector<Soldier*> listed(Game* game, Base* base)
{
	std::vector<Soldier*> soldiers = everyone(game, base);
	if (Options::coopOwnSoldiersOnly)
		soldiers.erase(std::remove_if(soldiers.begin(), soldiers.end(), [&](const Soldier* soldier)
			{ return !SharedEcon::ownsSoldier(game, soldier); }), soldiers.end());
	return soldiers;
}

/**
 * The list after ALTERNATE or SEQUENCE. The crew of a craft is arranged on the places it holds in the list, and so are
 * the soldiers without a craft.
 * @param order The list.
 * @param craft The craft whose list it is: the crews of the others stay as they are. Null arranges every crew.
 * @param alternate True: in turn. False: one player after the other.
 */
std::vector<Soldier*> arranged(const std::vector<Soldier*>& order, const Craft* craft, bool alternate)
{
	std::vector<Soldier*> result(order);
	std::vector<const Craft*> crafts(1, nullptr);
	for (const Soldier* soldier : order)
		if (std::find(crafts.begin(), crafts.end(), soldier->getCraft()) == crafts.end()
			&& (!craft || soldier->getCraft() == craft))
			crafts.push_back(soldier->getCraft());
	for (const Craft* group : crafts)
	{
		const std::vector<size_t> places = placesOf(order, group);
		put(result, places, alternate ? inTurn(at(order, places)) : inSequence(at(order, places)));
	}
	return result;
}

/**
 * Puts soldiers of a base into a new order, on every machine in the same way. The named soldiers share the places they
 * hold in leaving(), every other soldier keeps its place. Numbers that are not at the base (any more) are skipped.
 * A crew that is dealt in turn afterwards counts as nobody's order: who joins it later is dealt in too.
 */
void change(Base* base, const std::vector<int>& ids)
{
	std::vector<Soldier*> order = leaving(base);
	std::vector<Soldier*> named;
	for (int id : ids)
		for (Soldier* soldier : order)
			if (soldier->getId() == id && std::find(named.begin(), named.end(), soldier) == named.end())
			{
				named.push_back(soldier);
				break;
			}
	std::vector<size_t> places;
	for (size_t i = 0; i < order.size(); ++i)
		if (std::find(named.begin(), named.end(), order[i]) != named.end())
			places.push_back(i);
	put(order, places, named);
	if (connectionTCP::isSeparateCampaignStatic())
		for (Craft* craft : *base->getCrafts())
		{
			const std::vector<Soldier*> crew = at(order, placesOf(order, craft));
			craft->setCrewOrderByHand(crew != inTurn(crew));
		}
	*base->getSoldiers() = order;
}

}

}
