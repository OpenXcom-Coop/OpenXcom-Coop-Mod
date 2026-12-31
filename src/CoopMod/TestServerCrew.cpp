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
#include "TestServer.h"
#include "CraftSeats.h"
#include "../Engine/Game.h"
#include "../Mod/RuleCraft.h"
#include "../Mod/RuleItem.h"
#include "../Savegame/Base.h"
#include "../Savegame/Craft.h"
#include "../Savegame/SavedGame.h"
#include "../Savegame/Soldier.h"
#include "../Savegame/Vehicle.h"

namespace OpenXcom
{

namespace
{

/// The craft a request names: base (its name), craft_id and craft_type.
Craft* requestedCraft(Game* game, const Json::Value& req)
{
	if (!game->getSavedGame())
		return nullptr;
	const std::string baseName = req.get("base", "").asString();
	const std::string type = req.get("craft_type", "").asString();
	const int id = req.get("craft_id", -1).asInt();
	for (Base* base : *game->getSavedGame()->getBases())
		if (base->getName() == baseName)
			for (Craft* craft : *base->getCrafts())
				if (craft->getId() == id && (type.empty() || craft->getRules()->getType() == type))
					return craft;
	return nullptr;
}

}

/**
 * Crews: who sits in a craft, and in which order (executeOwnerScreens tries it first). True = @a cmd was handled here.
 *
 * craft_seat_shares: with `capacity` and `players` the share of every seat (`first` = the seat that is dealt to first,
 * `size` = how many units of that size fit into each share). With base, craft_id and craft_type the free places this
 * machine's player has on that craft, and its vehicles with the seats of their owners.
 * craft_crew_raw: TEST-ONLY write on this machine alone. The first `count` soldiers of the base are the craft's crew,
 * past every check (base, craft_id, craft_type).
 * soldier_split: this world as a game of `players` players whose soldiers have no owner yet, saved and loaded again
 * beside the running game. The number and the seat of every soldier, in the order of the roster. `start` = dealt as at
 * the start of a new campaign instead.
 */
bool TestServer::executeCrews(const std::string& cmd, const Json::Value& req, Json::Value& resp)
{
	if (cmd == "craft_seat_shares")
	{
		if (req.isMember("base"))
		{
			Craft* craft = requestedCraft(_game, req);
			resp["ok"] = craft != nullptr;
			if (!craft)
			{
				resp["error"] = "craft_seat_shares: craft not found";
				return true;
			}
			resp["free"] = craft->getSpaceAvailable();
			resp["vehicles"] = Json::Value(Json::arrayValue);
			for (const Vehicle* vehicle : *craft->getVehicles())
			{
				Json::Value row(Json::objectValue);
				row["type"] = vehicle->getRules()->getType();
				row["seat"] = vehicle->getCoop();
				resp["vehicles"].append(row);
			}
			return true;
		}
		std::vector<int> seats;
		for (int seat = 0; seat < req.get("players", 2).asInt(); ++seat)
			seats.push_back(seat);
		const int size = req.get("size", 1).asInt();
		resp["shares"] = Json::Value(Json::arrayValue);
		resp["fits"] = Json::Value(Json::arrayValue);
		for (int seat : seats)
		{
			const int share = CraftSeats::share(req.get("capacity", 0).asInt(), seats, req.get("first", 0).asInt(), seat);
			resp["shares"].append(share);
			resp["fits"].append(share / (size > 0 ? size : 1));
		}
		resp["ok"] = true;
		return true;
	}
	if (cmd == "craft_crew_raw")
	{
		Craft* craft = requestedCraft(_game, req);
		resp["ok"] = craft != nullptr;
		if (!craft)
		{
			resp["error"] = "craft_crew_raw: craft not found";
			return true;
		}
		int left = req.get("count", 0).asInt();
		for (Soldier* soldier : *craft->getBase()->getSoldiers())
			soldier->setCraft(left-- > 0 ? craft : nullptr);
		return true;
	}
	if (cmd == "soldier_split")
	{
		const std::string file = "harness_soldier_split.sav";
		std::vector<std::string> names;
		for (int seat = 0; seat < req.get("players", 2).asInt(); ++seat)
			names.push_back("Player " + std::to_string(seat + 1));
		SavedGame world;
		_game->getSavedGame()->save(file, _game->getMod());
		world.load(file, _game->getMod(), _game->getLanguage());
		world.setCoopPlayers(names);
		for (Base* base : *world.getBases())
			for (Soldier* soldier : *base->getSoldiers())
				soldier->setOwnerPlayerId(999);
		if (req.get("start", false).asBool())
			world.dealSharedStartingSoldiers();
		world.save(file, _game->getMod());
		SavedGame loaded;
		loaded.load(file, _game->getMod(), _game->getLanguage());
		resp["soldiers"] = Json::Value(Json::arrayValue);
		for (Base* base : *loaded.getBases())
			for (Soldier* soldier : *base->getSoldiers())
			{
				Json::Value row(Json::objectValue);
				row["id"] = soldier->getId();
				row["seat"] = soldier->getOwnerPlayerId();
				resp["soldiers"].append(row);
			}
		resp["ok"] = true;
		return true;
	}
	return false;
}

}
