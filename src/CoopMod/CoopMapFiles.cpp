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
#include <istream>
#include <SDL.h>
#include "CoopMapFiles.h"
#include "CoopState.h"
#include "../Engine/FileMap.h"
#include "../Engine/Game.h"
#include "../Engine/Language.h"
#include "../Engine/Logger.h"
#include "../Geoscape/GeoscapeState.h"
#include "../Menu/MainMenuState.h"
#include "../Mod/MapDataSet.h"
#include "../Savegame/SavedBattleGame.h"

namespace OpenXcom
{

namespace
{
const int kMcdPartBytes = 62; // one part's record in an MCD file (MapDataSet::loadData)

std::string g_calledOffText; // the window about another player's game that still has to open
std::string g_waitsText;     // the words of the host's waiting window
Uint32 g_screenUpSince = 0;  // since when the screen for the host's window is on top
const Uint32 kScreenSettleMs = 500;

std::string partnerText(Game* game, const std::string& player, const std::string& file)
{
	return game->getLanguage()->getString("STR_COOP_MAP_FILE_MISSING_PARTNER").arg(player).arg(file);
}
}

Json::Value coopBattleMapSets(SavedBattleGame* battle)
{
	Json::Value sets(Json::arrayValue);
	for (const MapDataSet* set : *battle->getMapDataSets())
	{
		Json::Value one(Json::objectValue);
		one["name"] = set->getName();
		one["parts"] = (int)set->getSize();
		sets.append(one);
	}
	return sets;
}

std::string coopMissingMapFile(const Json::Value& sets)
{
	if (!sets.isArray())
		return "";
	for (const Json::Value& set : sets)
	{
		const std::string base = "TERRAIN/" + set.get("name", "").asString();
		for (const char* ext : { ".MCD", ".PCK", ".TAB" })
		{
			if (!FileMap::fileExists(base + ext))
				return base + ext;
		}
		const auto mcd = FileMap::getIStream(base + ".MCD");
		mcd->seekg(0, std::ios::end);
		if ((long long)mcd->tellg() < (long long)set.get("parts", 0).asInt() * kMcdPartBytes)
			return base + ".MCD";
	}
	return "";
}

void coopShowOwnMapFileMissing(Game* game, const std::string& file, bool leaves)
{
	Log(LOG_ERROR) << "[coop-handshake] this machine cannot load the battle: " << file << " is missing or damaged";
	game->pushState(new CoopState(COOP_DLG_MAP_FILE_MISSING, leaves ? 1 : 0,
		game->getLanguage()->getString("STR_COOP_MAP_FILE_MISSING").arg(file)));
}

void coopNotePartnerMapFileMissing(Game* game, const std::string& player, const std::string& file)
{
	g_calledOffText = partnerText(game, player, file) + "\n\n" + std::string(game->getLanguage()->getString("STR_COOP_BATTLE_CALLED_OFF"));
}

std::string coopTakeCalledOffText()
{
	std::string text;
	text.swap(g_calledOffText);
	return text;
}

void coopMapFileMissingPump(Game* game)
{
	if (g_calledOffText.empty() || game->getStates().empty())
		return;
	State* top = game->getStates().back();
	if (!dynamic_cast<GeoscapeState*>(top) && !dynamic_cast<MainMenuState*>(top))
	{
		g_screenUpSince = 0;
		return;
	}
	// a screen's own window unfolds only while the screen is on top
	if (!g_screenUpSince)
		g_screenUpSince = SDL_GetTicks();
	if (SDL_GetTicks() - g_screenUpSince < kScreenSettleMs)
		return;
	g_screenUpSince = 0;
	std::string text;
	text.swap(g_calledOffText);
	game->pushState(new CoopState(COOP_DLG_MAP_FILE_MISSING, 0, text));
}

void coopSetWaitsForMapFile(Game* game, const std::string& player, const std::string& file)
{
	g_waitsText = file.empty() ? "" : partnerText(game, player, file);
}

std::string coopWaitsForMapFile()
{
	return g_waitsText;
}

}
