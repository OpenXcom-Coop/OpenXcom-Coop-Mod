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
#include "CoopBattleSale.h"
#include <set>
#include "CoopSide.h"
#include "connectionTCP.h"
#include "../Engine/Game.h"
#include "../Engine/Logger.h"
#include "../Savegame/Base.h"
#include "../Savegame/BattleUnit.h"
#include "../Savegame/SavedBattleGame.h"
#include "../Savegame/SavedGame.h"
#include "../Savegame/Soldier.h"

namespace OpenXcom
{

namespace CoopBattleSale
{

namespace
{
std::vector<Player> g_players;
int g_baseKey = 0; // the base's coop id
const int SEATS = 4;

// The campaigns in which the sale after a battle is shared: every player has an own wallet there.
bool sharesSales(const SavedGame *save)
{
	return save && save->isSeparateCoopCampaign();
}

// A player of the aliens has no part in X-COM's sale, whatever unit that player commanded.
void add(std::set<int> &seats, const SavedGame *save, int seat)
{
	if (seat >= 0 && seat < SEATS && !CoopSide::seatPlaysAliens(CoopSide::gamemode(save), seat))
		seats.insert(seat);
}
}

void clear()
{
	g_players.clear();
	g_baseKey = 0;
}

void noteUnits(SavedGame *save)
{
	clear();
	SavedBattleGame *battle = save ? save->getSavedBattle() : nullptr;
	if (!battle || !sharesSales(save))
		return;
	// A unit counts for the player it belongs to and for the player who commanded it at the end. The dead count too.
	std::set<int> seats;
	for (auto *unit : *battle->getUnits())
	{
		if (!unit || unit->getOriginalFaction() != FACTION_PLAYER)
			continue;
		add(seats, save, (int)unit->getCoopSeat());
		if (const Soldier *soldier = unit->getGeoscapeSoldier())
			add(seats, save, soldier->getOwnerPlayerId() == 999 ? 0 : soldier->getOwnerPlayerId());
	}
	for (int seat : seats)
	{
		const std::string name = connectionTCP::seatName(seat);
		if (!name.empty())
			g_players.push_back({ seat, name });
	}
}

void noteBase(const SavedGame *save, const Base *base)
{
	if (!base || !sharesSales(save))
	{
		clear();
		return;
	}
	g_baseKey = base->_coop_base_id;
	for (int seat = 0; seat < SEATS && g_players.empty(); ++seat)
	{
		const std::string name = connectionTCP::seatName(seat);
		if (!name.empty() && base->isOwnedByPlayer(name))
			g_players.push_back({ seat, name });
	}
	std::string names;
	for (const auto &player : g_players)
		names += (names.empty() ? "" : ", ") + player.name;
	Log(LOG_INFO) << "[coop-debrief] the sale after this battle is shared by: " << names;
}

Json::Value toJson()
{
	Json::Value sale(Json::objectValue);
	sale["base"] = g_baseKey;
	sale["players"] = Json::Value(Json::arrayValue);
	for (const auto &player : g_players)
	{
		Json::Value p(Json::objectValue);
		p["seat"] = player.seat;
		p["name"] = player.name;
		sale["players"].append(p);
	}
	return sale;
}

void fromJson(const Json::Value &sale)
{
	clear();
	if (!sale.isObject())
		return;
	g_baseKey = sale.get("base", 0).asInt();
	for (const auto &p : sale["players"])
		g_players.push_back({ p.get("seat", 0).asInt(), p.get("name", "").asString() });
}

const std::vector<Player> &players()
{
	return g_players;
}

bool shares(const std::string &name)
{
	for (const auto &player : g_players)
		if (player.name == name)
			return true;
	return false;
}

bool isShared(Game *game)
{
	return g_players.size() > 1 && game && sharesSales(game->getSavedGame())
		&& shares(connectionTCP::seatName(connectionTCP::localSeat()));
}

bool isAt(const Base *base)
{
	return base && !g_players.empty() && base->_coop_base_id == g_baseKey;
}

bool allows(const std::string &cmd, const Json::Value &payload, const Base *base, const std::string &name)
{
	if (!isAt(base) || !shares(name) || !payload.isObject())
		return false;
	if (cmd == "sel_open" || cmd == "sel_set" || cmd == "sel_close")
		return payload.get("key", "").asString().compare(0, 7, "sell|d|") == 0;
	return cmd == "sell" && payload.get("debrief", false).asBool() && payload["soldiers"].empty()
		&& payload["crafts"].empty() && payload.get("scientists", 0).asInt() == 0 && payload.get("engineers", 0).asInt() == 0;
}

std::vector<int64_t> parts(int64_t total)
{
	const int64_t count = (int64_t)g_players.size();
	std::vector<int64_t> out;
	for (int64_t i = 0; i < count; ++i)
		out.push_back(total / count + (i < total % count ? 1 : 0));
	return out;
}

void pay(SavedGame *save, int64_t total)
{
	const std::vector<int64_t> shares = parts(total);
	for (size_t i = 0; save && i < g_players.size(); ++i)
	{
		SeparateFundsScope wallet(save, g_players[i].name);
		save->setFunds(save->getFunds() + shares[i]);
	}
}

Json::Value wallets(SavedGame *save)
{
	Json::Value out(Json::objectValue);
	for (const auto &player : g_players)
		out[player.name] = Json::Value::Int64(save->getSeparatePlayerFunds(player.name));
	return out;
}

void adoptWallets(SavedGame *save, const Json::Value &wallets)
{
	if (!save || !wallets.isObject())
		return;
	for (const auto &name : wallets.getMemberNames())
	{
		SeparateFundsScope wallet(save, name);
		save->setFundsRaw(wallets[name].asInt64());
	}
}

}

}
