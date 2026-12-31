#pragma once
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
#include <cstdint>
#include <string>
#include <vector>
#include <json/json.h>

namespace OpenXcom
{

class Base;
class Game;
class SavedGame;

/**
 * Separate campaign: what is sold on the page after a battle belongs to every player who had a unit in that battle. They
 * edit one list there, one OK sells all of it, and the money goes to them in equal shares. The recovered items lie in the
 * stores of one base, so what is not sold on that page is its owner's alone.
 *
 * The host notes the players when its debriefing starts and sends them with the debriefing's result, so every machine
 * holds the same list. The players are named: a player who is away gets the share too.
 */
namespace CoopBattleSale
{
	struct Player
	{
		int seat;
		std::string name;
	};

	/// Host, before the debriefing takes the battle apart: who has a unit in it. Another campaign or no battle: nobody.
	void noteUnits(SavedGame *save);
	/// Host: the base that the recovered items went to. Its owner is the only player when no unit had one.
	void noteBase(const SavedGame *save, const Base *base);
	/// The players and the base for the debriefing's result.
	Json::Value toJson();
	/// The other machines: the host's list.
	void fromJson(const Json::Value &sale);
	void clear();

	/// The players who share, by seat.
	const std::vector<Player> &players();
	/// Does this player share the last battle's sale?
	bool shares(const std::string &name);
	/// Is there a list that this machine's player edits together with others?
	bool isShared(Game *game);
	/// Is this the base that the last battle's items went to?
	bool isAt(const Base *base);
	/// May this player give this order at the battle's base although another player owns it? The sale of recovered items
	/// on the page after the battle, and the edits of its list.
	bool allows(const std::string &cmd, const Json::Value &payload, const Base *base, const std::string &name);

	/// The shares of a sum in whole dollars. What does not divide goes to the first players, one dollar each.
	std::vector<int64_t> parts(int64_t total);
	/// Host: pays a sale to the players' wallets.
	void pay(SavedGame *save, int64_t total);
	/// The wallets after a sale, for the other machines.
	Json::Value wallets(SavedGame *save);
	/// The other machines: takes the host's wallets over.
	void adoptWallets(SavedGame *save, const Json::Value &wallets);
}

}
