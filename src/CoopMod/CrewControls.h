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
#include "../Engine/InteractiveSurface.h"

namespace OpenXcom
{

class Base;
class CoopPlayerText;
class Craft;
class Game;
class Soldier;
class State;
class TextButton;
class TextList;
class ToggleTextButton;

/**
 * What a list with the soldiers of all players has besides the plain list: the buttons ALTERNATE, SEQUENCE and MY SOLDIERS
 * ONLY in a row under it, and the look of another player's soldier. The base's and the craft's soldier list have one each.
 * As long as nobody else has soldiers at the base, the buttons are gone and the list has its full height.
 * With traditional turns a red text above the buttons names the soldiers who are locked in their craft. A window names
 * them too, when the list opens and when a change of the order locks somebody in.
 */
class CrewControls
{
private:
	TextButton *_btnAlternate, *_btnSequence;
	ToggleTextButton *_btnOwnOnly;
	TextList *_list;
	CoopPlayerText *_txtLocked;
	int _fullHeight;
	bool _locked, _announce;
	std::vector<std::string> _names;
public:
	CrewControls();
	/// Adds the buttons to a screen, before it centers its surfaces.
	void create(State *state, TextList *list, const std::string &category, ActionHandler alternate, ActionHandler sequence,
		ActionHandler ownOnly);
	/// Shows the buttons and the text this list needs now and leaves room for them. @a craft: the craft whose list it is,
	/// null for the base's. @a active: the list shows the base's soldiers.
	void update(Game *game, State *state, Base *base, const Craft *craft, bool active);
	/// Opens the window with the soldiers who are locked in, once for each time update() has found the first of them.
	void think(Game *game, State *state);
	/// MY SOLDIERS ONLY was pressed.
	void ownOnlyClick();
	/// Gives a row of the list the look of another player's soldier. @a aboard: the soldier is in this craft, or in any.
	void drawOther(Game *game, size_t row, const Soldier *soldier, bool aboard);
};

}
