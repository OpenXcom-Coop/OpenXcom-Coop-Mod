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
#include <map>
#include <set>
#include <string>
#include <vector>
#include <SDL.h>
#include "../Battlescape/Position.h"
#include "../Engine/State.h"

namespace OpenXcom
{

class Base;
class CoopPlayerText;
class Craft;
class Game;
class Language;
class Soldier;
class Text;
class TextButton;
class Window;

/**
 * Soldiers who cannot leave the craft in the first turn. With traditional turns the players move one after the other, the
 * host first. A soldier is locked in when every way out of the craft leads past a soldier (or a tank) of a player whose
 * turn comes later. Nothing is forbidden: the soldier lists and the landing question name them.
 *
 * The answer comes from the battle's own code: BattlescapeGenerator places the crew on a map of the craft alone, by the
 * craft's own layout, the one saved for its type, or the order in which the crew leaves, and Pathfinding looks for a way.
 */
namespace CrewLock
{

/// Can this game lock a soldier in at all? Only with traditional turns.
bool possible(Game *game);
/// The soldiers of a craft who are locked in, whatever the turns are. @a places gets where each soldier will stand.
std::set<const Soldier*> check(Game *game, Craft *craft, std::map<const Soldier*, Position> *places);
/// The names of the soldiers at a base who are locked in: in one craft, or in any (null). Empty without traditional turns.
std::vector<std::string> names(Game *game, Base *base, const Craft *craft);
/// Writes a sentence with these names into a text, as many as the text has room for.
void write(Text *text, const Language *lang, const std::string &sentence, const std::vector<std::string> &names);
/// Makes a text red on the palette of its screen.
void paint(CoopPlayerText *text, const Game *game, const SDL_Color *palette, bool geoscape);

}

/**
 * The window that names the soldiers who are locked in.
 */
class CrewLockState : public State
{
private:
	Window *_window;
	Text *_txtMessage;
	TextButton *_btnOk;
public:
	/// Creates the window over a screen of the base with this palette.
	CrewLockState(const std::vector<std::string> &names, SDL_Color *palette);
	/// Handler for clicking the OK button.
	void btnOkClick(Action *action);
};

}
