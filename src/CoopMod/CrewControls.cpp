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
#include "CrewControls.h"
#include "CoopPlayers.h"
#include "CoopPlayerText.h"
#include "CrewLock.h"
#include "CrewOrder.h"
#include "SharedEcon.h"
#include "../Engine/Font.h"
#include "../Engine/Game.h"
#include "../Engine/Options.h"
#include "../Engine/State.h"
#include "../Engine/Unicode.h"
#include "../Interface/TextButton.h"
#include "../Interface/TextList.h"
#include "../Interface/ToggleTextButton.h"
#include "../Mod/Mod.h"
#include "../Savegame/Soldier.h"
#include <algorithm>

namespace OpenXcom
{

namespace
{

/// The row of buttons: its place on the screen, and the gap to the list above it.
const int ROW_Y = 156, ROW_GAP = 4;
/// The text about the soldiers who are locked in stands in place of the list's last row.
const int TEXT_Y = 145, TEXT_HEIGHT = 9, LIST_ROW = 8;
/// The greys of another player's soldier who is aboard, and of one who is not.
const Uint8 DARK_ABOARD = 5, DARK_ASHORE = 8;
/// Room for a player's name in the rank column, up to the arrows.
const int NAME_WIDTH = 72;

/// As much of a text as fits into @a width pixels of the small font.
std::string fitting(const Game *game, const std::string &text, int width)
{
	const Font *font = game->getMod()->getFont("FONT_SMALL");
	const UString letters = Unicode::convUtf8ToUtf32(text);
	UString shown;
	for (UCode letter : letters)
	{
		width -= font->getCharSize(letter).w;
		if (width < 0)
			break;
		shown.push_back(letter);
	}
	return Unicode::convUtf32ToUtf8(shown);
}

}

CrewControls::CrewControls() : _btnAlternate(nullptr), _btnSequence(nullptr), _btnOwnOnly(nullptr), _list(nullptr), _txtLocked(nullptr),
	_fullHeight(0), _locked(false), _announce(false)
{
}

/**
 * Creates the three buttons and the text above them, hidden until update().
 * @param state The screen.
 * @param list Its soldier list.
 * @param category The interface category of the screen.
 */
void CrewControls::create(State *state, TextList *list, const std::string &category, ActionHandler alternate,
	ActionHandler sequence, ActionHandler ownOnly)
{
	_list = list;
	_fullHeight = list->getHeight();
	_btnAlternate = new TextButton(96, 16, 8, ROW_Y);
	_btnSequence = new TextButton(96, 16, 112, ROW_Y);
	_btnOwnOnly = new ToggleTextButton(96, 16, 216, ROW_Y);
	state->add(_btnAlternate, "button", category);
	state->add(_btnSequence, "button", category);
	state->add(_btnOwnOnly, "button", category);
	_txtLocked = new CoopPlayerText(288, TEXT_HEIGHT, 16, TEXT_Y);
	state->add(_txtLocked);
	_txtLocked->setWordWrap(true);
	_txtLocked->setVisible(false);
	_btnAlternate->setText(state->tr("STR_COOP_CREW_ALTERNATE"));
	_btnAlternate->onMouseClick(alternate);
	_btnSequence->setText(state->tr("STR_COOP_CREW_SEQUENCE"));
	_btnSequence->onMouseClick(sequence);
	_btnOwnOnly->setText(state->tr("STR_COOP_CREW_OWN_ONLY"));
	_btnOwnOnly->onMouseClick(ownOnly);
	_btnOwnOnly->setPressed(Options::coopOwnSoldiersOnly);
	for (TextButton *button : { _btnAlternate, _btnSequence, static_cast<TextButton*>(_btnOwnOnly) })
		button->setVisible(false);
}

/**
 * The buttons are there while the base has soldiers of another player. The two that arrange everybody are hidden while
 * the list hides the others, and ALTERNATE with three or more players: their soldiers would stand in each other's way.
 * The text is there while a soldier is locked in.
 */
void CrewControls::update(Game *game, State *state, Base *base, const Craft *craft, bool active)
{
	const std::vector<Soldier*> soldiers = active ? CrewOrder::everyone(game, base) : std::vector<Soldier*>();
	const bool mixed = std::any_of(soldiers.begin(), soldiers.end(), [&](const Soldier *soldier)
		{ return !SharedEcon::ownsSoldier(game, soldier); });
	const bool arrange = mixed && !Options::coopOwnSoldiersOnly;
	_btnAlternate->setVisible(arrange && CrewOrder::players(soldiers) == 2);
	_btnSequence->setVisible(arrange && CrewOrder::players(soldiers) > 1);
	_btnOwnOnly->setVisible(mixed);
	if (_btnOwnOnly->getPressed() != Options::coopOwnSoldiersOnly)
		_btnOwnOnly->setPressed(Options::coopOwnSoldiersOnly);
	_txtLocked->setVisible(false);
	if (active)
	{
		_names = CrewLock::names(game, base, craft);
		_announce = !_names.empty() && (_announce || !_locked);
		_locked = !_names.empty();
		if (_locked)
		{
			CrewLock::paint(_txtLocked, game, state->getPalette(), false);
			CrewLock::write(_txtLocked, game->getLanguage(), "STR_COOP_CREW_LOCKED", _names);
			_txtLocked->setVisible(true);
		}
	}
	const int height = (mixed ? _btnOwnOnly->getY() - ROW_GAP - _list->getY() : _fullHeight) - (_txtLocked->getVisible() ? LIST_ROW : 0);
	if (_list->getHeight() != height)
		_list->setHeight(height);
}

/**
 * Runs while the list is the screen on top, so the window never covers another one.
 */
void CrewControls::think(Game *game, State *state)
{
	if (_announce)
	{
		_announce = false;
		game->pushState(new CrewLockState(_names, state->getPalette()));
	}
}

void CrewControls::ownOnlyClick()
{
	Options::coopOwnSoldiersOnly = _btnOwnOnly->getPressed();
}

/**
 * Another player's soldier is dark, and the player's name stands in place of the rank.
 */
void CrewControls::drawOther(Game *game, size_t row, const Soldier *soldier, bool aboard)
{
	const int seat = soldier->getOwnerPlayerId();
	const bool known = seat >= 0 && seat < COOP_MAX_SEATS;
	_list->setCellText(row, 1, known ? fitting(game, CoopPlayers::name(seat), NAME_WIDTH) : std::string());
	_list->setRowColor(row, aboard ? DARK_ABOARD : DARK_ASHORE);
}

}
