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
#include "CrewLock.h"
#include "CrewOrder.h"
#include "../Basescape/CraftSoldiersState.h"
#include "../Basescape/SoldiersState.h"
#include "../Engine/Game.h"
#include "../Engine/RNG.h"
#include "../Interface/TextList.h"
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
 * crew_rows: the rows of the soldier list on top (a craft's or a base's): the soldier's number, the text of the cells and
 * how bright the row's text is (red, green and blue of its clearest shade added up).
 * crew_order: the soldiers of a base in the order in which they leave their craft, now (`order`) and in this world after a
 * save and a load beside the running game (`saved`), and the crafts whose crew a player has put in order (`byHand`).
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
	if (cmd == "crew_rows")
	{
		State* top = _game->getStates().empty() ? nullptr : _game->getStates().back();
		std::vector<int> ids;
		if (const auto* craftList = dynamic_cast<CraftSoldiersState*>(top))
			ids = craftList->harnessDisplayedSoldierIds();
		else if (const auto* baseList = dynamic_cast<SoldiersState*>(top))
			ids = baseList->harnessDisplayedSoldierIds();
		const TextList* list = nullptr;
		for (Surface* surface : top ? top->getSurfaces() : std::vector<Surface*>())
			if (!list)
				list = dynamic_cast<TextList*>(surface);
		if (!list || list->getTexts() != ids.size())
		{
			resp["error"] = "crew_rows: no soldier list on top";
			return true;
		}
		resp["rows"] = Json::Value(Json::arrayValue);
		for (size_t row = 0; row < ids.size(); ++row)
		{
			Json::Value entry(Json::objectValue);
			entry["id"] = ids[row];
			for (size_t cell = 0; cell < list->getCellCount(row); ++cell)
				entry["cells"].append(list->getCellText(row, cell));
			const SDL_Color& c = list->getPalette()[list->harnessCellColor(row, 0) + 1];
			entry["bright"] = c.r + c.g + c.b;
			resp["rows"].append(entry);
		}
		resp["ok"] = true;
		return true;
	}
	if (cmd == "crew_order")
	{
		const std::string file = "harness_crew_order.sav";
		SavedGame world;
		_game->getSavedGame()->save(file, _game->getMod());
		world.load(file, _game->getMod(), _game->getLanguage());
		resp["byHand"] = Json::Value(Json::arrayValue);
		for (SavedGame* save : { _game->getSavedGame(), &world })
			for (Base* base : *save->getBases())
				if (base->getName() == req.get("base", "").asString())
				{
					Json::Value& order = resp[save == &world ? "saved" : "order"] = Json::Value(Json::arrayValue);
					for (const Soldier* soldier : CrewOrder::leaving(base))
						order.append(soldier->getId());
					for (const Craft* craft : *base->getCrafts())
						if (save == &world && craft->isCrewOrderByHand())
							resp["byHand"].append(craft->getId());
				}
		resp["ok"] = true;
		return true;
	}
	if (cmd == "crew_places" || cmd == "crew_own_layout")
	{
		Craft* craft = requestedCraft(_game, req);
		if (!craft)
		{
			resp["error"] = cmd + ": craft not found";
			return true;
		}
		if (cmd == "crew_own_layout")
		{
			craft->resetCustomDeployment();
			for (const Json::Value& at : req["places"]) // [soldier, x, y, z]
				craft->getCustomSoldierDeployment()[at[0u].asInt()] =
					std::make_pair(Position(at[1u].asInt(), at[2u].asInt(), at[3u].asInt()), 0);
			resp["ok"] = true;
			return true;
		}
		const uint64_t seed = RNG::getSeed();
		const Uint32 start = SDL_GetTicks();
		std::map<const Soldier*, Position> places;
		const std::set<const Soldier*> locked = CrewLock::check(_game, craft, &places);
		resp["ms"] = (int)(SDL_GetTicks() - start);
		resp["seeds"] = Json::Value(Json::arrayValue); // the state of the random numbers before and after the check
		resp["seeds"].append(Json::Value::Int64((int64_t)seed));
		resp["seeds"].append(Json::Value::Int64((int64_t)RNG::getSeed()));
		resp["places"] = Json::Value(Json::arrayValue);
		resp["locked"] = Json::Value(Json::arrayValue);
		for (const Soldier* soldier : CrewOrder::leaving(craft->getBase()))
		{
			if (places.count(soldier))
			{
				Json::Value at;
				at["id"] = soldier->getId();
				at["x"] = places[soldier].x;
				at["y"] = places[soldier].y;
				at["z"] = places[soldier].z;
				resp["places"].append(at);
			}
			if (locked.count(soldier))
				resp["locked"].append(soldier->getId());
		}
		resp["ok"] = true;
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
