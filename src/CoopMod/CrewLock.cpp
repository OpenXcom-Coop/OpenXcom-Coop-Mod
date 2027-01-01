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
#include "CrewLock.h"
#include <algorithm>
#include <exception>
#include <iterator>
#include "BattleAuthority.h"
#include "CoopNames.h"
#include "CoopPlayerColours.h"
#include "CoopPlayers.h"
#include "CoopPlayerText.h"
#include "CrewOrder.h"
#include "connectionTCP.h"
#include "../Battlescape/BattlescapeGame.h"
#include "../Battlescape/BattlescapeGenerator.h"
#include "../Battlescape/Pathfinding.h"
#include "../Engine/Game.h"
#include "../Engine/Language.h"
#include "../Engine/Logger.h"
#include "../Engine/Options.h"
#include "../Engine/RNG.h"
#include "../Interface/Text.h"
#include "../Interface/TextButton.h"
#include "../Interface/Window.h"
#include "../Mod/RuleCraft.h"
#include "../Savegame/Base.h"
#include "../Savegame/BattleUnit.h"
#include "../Savegame/Craft.h"
#include "../Savegame/SavedBattleGame.h"
#include "../Savegame/SavedGame.h"
#include "../Savegame/Soldier.h"
#include "../Savegame/Tile.h"

namespace OpenXcom
{

namespace
{

/// The seat in whose turn a unit moves. The host moves everybody who has no player.
int seatOf(const BattleUnit *unit)
{
	const Soldier *soldier = unit->getGeoscapeSoldier();
	const int seat = soldier ? soldier->getOwnerPlayerId() : (int)unit->getCoopSeat();
	return seat > 0 && seat < COOP_MAX_SEATS ? seat : 0;
}

/// Is this place out of the craft: beside its map, or on the ground where its map has nothing?
bool outside(const SavedBattleGame &map, const SDL_Rect &craft, const Position &at)
{
	if (at.x < craft.x || at.y < craft.y || at.x >= craft.x + craft.w || at.y >= craft.y + craft.h)
		return true;
	const Tile *tile = map.getTile(at);
	return at.z == 0 && !tile->getMapData(O_FLOOR) && !tile->getMapData(O_OBJECT);
}

/// Can the unit walk out of the craft past everybody who is on the map?
bool hasWayOut(const SavedBattleGame &map, const SDL_Rect &craft, const BattleUnit *unit)
{
	std::set<int> seen;
	std::vector<Position> open(1, unit->getPosition());
	seen.insert(map.getTileIndex(open.front()));
	while (!open.empty())
	{
		const Position at = open.back();
		open.pop_back();
		if (outside(map, craft, at))
			return true;
		for (int direction = 0; direction <= Pathfinding::DIR_DOWN; ++direction)
		{
			const PathfindingStep step = map.getPathfinding()->getTUCost(at, direction, unit, nullptr, BAM_NORMAL);
			if (step.cost.time != Pathfinding::INVALID_MOVE_COST && seen.insert(map.getTileIndex(step.pos)).second)
				open.push_back(step.pos);
		}
	}
	return false;
}

}

namespace CrewLock
{

/**
 * Can the turns of the players lock a soldier in? They can when the host plays with traditional turns. A client knows
 * that from the host.
 */
bool possible(Game *game)
{
	if (!connectionTCP::getCoopStatic()
		|| !(game->getCoopMod()->isSharedCampaign() || game->getCoopMod()->isSeparateCampaign()))
		return false;
	return connectionTCP::getHost() ? coopSessionTurnModeFromOptions() == CoopTurnMode::Traditional
		: connectionTCP::_traditional_turns;
}

/**
 * Puts a craft's crew on a map with this craft alone, as the battle will do it, and looks who can walk out of it before
 * the players with a later turn have moved.
 * @param game The game.
 * @param craft The craft.
 * @param places Gets the place of each soldier, counted from the corner of the craft's map.
 * @return The soldiers who are locked in.
 */
std::set<const Soldier*> check(Game *game, Craft *craft, std::map<const Soldier*, Position> *places)
{
	std::set<const Soldier*> locked;
	// a battle on this machine has its own terrain loaded: it stays untouched
	if (!craft->getRules()->getBattlescapeTerrainData() || game->getSavedGame()->getSavedBattle())
		return locked;
	const uint64_t seed = RNG::getSeed();
	RNG::setSeed(1); // the same craft map on every machine, for a craft that has several
	try
	{
		SavedBattleGame map(game->getMod(), game->getLanguage(), true);
		BattlescapeGenerator generator(game, &map);
		generator.runCraftOnly(craft);
		SDL_Rect area = generator.getCraftPos();
		area.x *= 10;
		area.y *= 10;
		if (places)
			for (const BattleUnit *unit : *map.getUnits())
				if (unit->getGeoscapeSoldier())
					(*places)[unit->getGeoscapeSoldier()] = unit->getPosition() - Position(area.x, area.y, 0);
		for (int seat = 0; seat < COOP_MAX_SEATS; ++seat)
		{
			// their turn: nobody of theirs is in their way, and the players before them have had the chance to go
			for (BattleUnit *unit : *map.getUnits())
				if (seatOf(unit) == seat)
					unit->setTile(nullptr, &map);
			for (const BattleUnit *unit : *map.getUnits())
				if (seatOf(unit) == seat && unit->getGeoscapeSoldier() && !hasWayOut(map, area, unit))
					locked.insert(unit->getGeoscapeSoldier());
		}
	}
	catch (const std::exception &e)
	{
		Log(LOG_WARNING) << "[coop] no answer who can leave " << craft->getRules()->getType() << " " << craft->getId() << ": " << e.what();
		locked.clear();
	}
	RNG::setSeed(seed);
	return locked;
}

/**
 * The names of the soldiers who are locked in, in the order in which the crew is listed.
 * @param game The game.
 * @param base The base.
 * @param craft One of its crafts, or null for all of them.
 */
std::vector<std::string> names(Game *game, Base *base, const Craft *craft)
{
	std::vector<std::string> result;
	if (!possible(game))
		return result;
	const std::vector<Soldier*> soldiers = CrewOrder::everyone(game, base);
	for (Craft *other : *base->getCrafts())
	{
		std::vector<Soldier*> crew;
		std::copy_if(soldiers.begin(), soldiers.end(), std::back_inserter(crew),
			[&](const Soldier *soldier) { return soldier->getCraft() == other; });
		if ((craft && other != craft) || crew.empty())
			continue;
		if (CrewOrder::players(crew) < 2 && other->getVehicles()->empty())
			continue; // one player alone is in nobody's way
		const std::set<const Soldier*> locked = check(game, other, nullptr);
		for (const Soldier *soldier : crew)
			if (locked.count(soldier))
				result.push_back(soldier->getName());
	}
	return result;
}

/**
 * Writes a sentence with a list of names into a text. When the text has no room for all of them, it names as many as fit
 * and says how many more there are.
 */
void write(Text *text, const Language *lang, const std::string &sentence, const std::vector<std::string> &names)
{
	for (size_t shown = names.size(); shown > 0; --shown)
	{
		std::vector<std::string> list(names.begin(), names.begin() + shown);
		if (shown < names.size())
			list.push_back(lang->getString("STR_COOP_NAMES_MORE").arg(std::to_string(names.size() - shown)));
		text->setText(lang->getString(sentence).arg(CoopNames::list(lang, list)));
		if (text->getTextHeight() <= text->getHeight() && text->getTextWidth() <= text->getWidth())
			break;
	}
}

/**
 * Makes a text red with a dark outline. The reds of the base screens have no match among the colours of the geoscape,
 * which has two reds of its own.
 * @param text The text.
 * @param game The game.
 * @param palette The palette of its screen.
 * @param geoscape Is that the geoscape's palette?
 */
void paint(CoopPlayerText *text, const Game *game, const SDL_Color *palette, bool geoscape)
{
	const int red = 2; // the seat with this colour
	Uint8 shades[CoopPlayerColours::SHADES];
	if (!geoscape || !CoopPlayerColours::seatShades(red, "PAL_GEOSCAPE", shades))
	{
		CoopPlayerColours::outlinedShades(game->getMod(), palette, red, shades);
	}
	else
	{
		int dark = 1;
		for (int i = 2; i < 224; ++i) // a window's background changes the colours behind these
			if (palette[i].r + palette[i].g + palette[i].b < palette[dark].r + palette[dark].g + palette[dark].b)
				dark = i;
		shades[3] = shades[4] = (Uint8)dark;
	}
	text->setPlayerShades(shades);
}

}

/**
 * The window that names the soldiers who are locked in.
 * @param names Their names.
 * @param palette The palette of the screen under it.
 */
CrewLockState::CrewLockState(const std::vector<std::string> &names, SDL_Color *palette)
{
	_screen = false;

	_window = new Window(this, 256, 120, 32, 40, POPUP_BOTH);
	_txtMessage = new Text(236, 74, 42, 52);
	_btnOk = new TextButton(120, 16, 100, 134);

	setStatePalette(palette);

	add(_window, "window", "sackSoldier");
	add(_txtMessage, "text", "sackSoldier");
	add(_btnOk, "button", "sackSoldier");

	centerAllSurfaces();
	setWindowBackground(_window, "sackSoldier");

	_txtMessage->setAlign(ALIGN_CENTER);
	_txtMessage->setVerticalAlign(ALIGN_MIDDLE);
	_txtMessage->setWordWrap(true, false, true); // a name stays whole, also one with a hyphen
	CrewLock::write(_txtMessage, _game->getLanguage(), "STR_COOP_CREW_LOCKED_IN", names);

	_btnOk->setText(tr("STR_OK"));
	_btnOk->onMouseClick((ActionHandler)&CrewLockState::btnOkClick);
	_btnOk->onKeyboardPress((ActionHandler)&CrewLockState::btnOkClick, Options::keyOk);
	_btnOk->onKeyboardPress((ActionHandler)&CrewLockState::btnOkClick, Options::keyCancel);
}

/**
 * Closes the window.
 * @param action Pointer to an action.
 */
void CrewLockState::btnOkClick(Action *)
{
	_game->popState();
}

}
