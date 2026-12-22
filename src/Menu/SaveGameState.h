#pragma once
/*
 * Copyright 2010-2016 OpenXcom Developers.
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
#include "../Engine/State.h"
#include <SDL.h>
#include <string>
#include "OptionsBaseState.h"
#include "../Savegame/SavedGame.h"

namespace OpenXcom
{

class Text;

/**
 * Saves the current game, with an optional message.
 */
class SaveGameState : public State
{
private:
	int _firstRun;
	OptionsOrigin _origin;
	Text *_txtStatus;
	std::string _filename;
	SaveType _type;
	/// Issue #81: leave for the main menu once this file is written, instead of
	/// falling back to whatever pushed the save list ("save and quit").
	bool _quitAfterSave;
	/// coop: SAVE_IRONMAN_END leads to the main menu with its New Game dropdown open.
	bool _openNewGame = false;
public:
	/// Creates the Save Game state.
	SaveGameState(OptionsOrigin origin, const std::string &filename, SDL_Color *palette, bool quitAfterSave = false);
	/// Creates the Load Game state.
	SaveGameState(OptionsOrigin origin, SaveType type, SDL_Color *palette, int currentTurn = 0, bool quitAfterSave = false, bool openNewGame = false); // coop: quitAfterSave, openNewGame
	/// Cleans up the Save Game state.
	~SaveGameState();
	/// Creates the interface.
	void buildUi(SDL_Color *palette);
	/// Saves the game.
	void think() override;
	/// Shows an error message.
	void error(const std::string &msg);
	/// Issue #81: drops the session and returns to the main menu after a
	/// "save and quit".
	void quitToMainMenu();
};

}
