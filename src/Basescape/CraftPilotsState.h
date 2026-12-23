#pragma once
/*
 * Copyright 2010-2015 OpenXcom Developers.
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

namespace OpenXcom
{

class Base;
class TextButton;
class Window;
class Text;
class TextList;

/**
 * Displays info about craft pilot(s).
 */
class CraftPilotsState : public State
{
private:
	Base *_base;
	bool coopHoldsGoneBase() const override { return coopBaseGone(_base) || coopCraftGone(_base, _coopCraft, _craft); } // coop
	mutable size_t _craft; // coop: follows the craft when an earlier one leaves the base
	std::pair<std::string, int> _coopCraft; // coop: the type and number of this screen's craft

	TextButton *_btnOk, *_btnAdd, *_btnRemoveAll;
	Window *_window;
	Text *_txtTitle, *_txtFiringAcc, *_txtReactions, *_txtBravery, *_txtPilots;
	Text *_txtRequired;
	TextList *_lstPilots;
	Text *_txtAccuracyBonus, *_txtAccuracyBonusValue;
	Text *_txtDodgeBonus, *_txtDodgeBonusValue;
	Text *_txtApproachSpeed, *_txtApproachSpeedValue;
	/// Updates the UI data.
	void updateUI();
public:
	/// Creates the Craft Pilots state.
	CraftPilotsState(Base *base, size_t craft);
	/// Cleans up the Craft Pilots state.
	~CraftPilotsState();
	/// Initializes the state.
	void init() override;
	/// Handler for clicking the OK button.
	void btnOkClick(Action *action);
	/// Handler for clicking the Add button.
	void btnAddClick(Action *action);
	/// Handler for clicking the RemoveAll button.
	void btnRemoveAllClick(Action *action);
};

}
