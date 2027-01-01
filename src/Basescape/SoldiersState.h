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
#include "../CoopMod/SharedEcon.h"
#include "../CoopMod/CrewControls.h"
#include <vector>
#include "SoldierSortUtil.h"

namespace OpenXcom
{

class TextButton;
class Window;
class Text;
class TextList;
class ComboBox;
class Base;
class Soldier;
struct SortFunctor;

/**
 * Soldiers screen that lets the player
 * manage all the soldiers in a base.
 */
class SoldiersState : public State
{
private:
	TextButton *_btnOk, *_btnPsiTraining, *_btnTraining, *_btnMemorial;
	Window *_window;
	Text *_txtTitle, *_txtName, *_txtRank, *_txtCraft;
	ComboBox *_cbxSortBy, *_cbxScreenActions;
	TextList *_lstSoldiers;
	Base *_base;
	bool coopHoldsGoneBase() const override { return coopBaseGone(_base); } // coop
	std::vector<Soldier *> _origSoldierOrder, _filteredListOfSoldiers;
	std::vector<int> _filteredIndicesOfSoldiers;
	std::vector<SortFunctor *> _sortFunctors;
	getStatFn_t _dynGetter;
	std::vector<std::string> _availableOptions;
	size_t _mainOffset;
	///initializes the display list based on the craft soldier's list and the position to display
	/// Live refresh - a peer's sack / craft_assign / hire arrival changes
	/// this roster, which in SHARED is the ONE shared roster.
	SharedEcon::ScreenRefresh _sharedRefresh;
	void initList(size_t scrl);
	CrewControls _crewControls; // coop: the buttons of a list with the soldiers of all players
public:
	/// Creates the Soldiers state.
	SoldiersState(Base *base);
	/// Cleans up the Soldiers state.
	~SoldiersState();
	/// Handler for changing the sort by combobox.
	void cbxSortByChange(Action *action);
	/// Updates the soldier names.
	void init() override;
	/// Test automation: the soldier ids this screen actually displays (the built
	/// _filteredListOfSoldiers). In SHARED this is what each player SEES in the roster.
	std::vector<int> harnessDisplayedSoldierIds() const;
	/// Test automation: pick sort option <index> and run the real sort handler.
	void harnessSort(size_t index);
	/// Test automation: pick screen action <action> (a soldier transformation
	/// name, or STR_SOLDIER_INFO) and run the real handler. False if not offered.
	bool harnessSelectAction(const std::string &action);
	/// Applies a pending live refresh.
	void think() override;
	/// Handler for clicking the Soldiers reordering button.
	void lstItemsLeftArrowClick(Action *action);
	/// Moves a soldier up.
	void moveSoldierUp(Action *action, unsigned int row, bool max = false);
	/// Handler for clicking the Soldiers reordering button.
	void lstItemsRightArrowClick(Action *action);
	/// Moves a soldier down.
	void moveSoldierDown(Action *action, unsigned int row, bool max = false);
	/// Handler for clicking the OK button.
	void btnOkClick(Action *action);
	/// coop: handler for clicking the Alternate button.
	void btnAlternateClick(Action *action);
	/// coop: handler for clicking the Sequence button.
	void btnSequenceClick(Action *action);
	/// coop: handler for clicking the My Soldiers Only button.
	void btnOwnOnlyClick(Action *action);
	/// Handler for clicking the Psi Training button.
	void btnPsiTrainingClick(Action *action);
	void btnTrainingClick(Action *action);
	/// Handler for clicking the Memorial button.
	void btnMemorialClick(Action *action);
	/// Handler for clicking the Transformations Overview button/hotkey.
	void btnTransformationsOverviewClick(Action *action);
	/// Handler for changing the screen actions combo box.
	void cbxScreenActionsChange(Action *action);
	/// Handler for clicking the Inventory button.
	void btnInventoryClick(Action *action);
	/// Handler for clicking the Soldiers list.
	void lstSoldiersClick(Action *action);
	/// Handler for pressing-down a mouse-button in the list.
	void lstSoldiersMousePress(Action *action);
	/// Coop: handler for the give-unit key on the hovered soldier.
	void lstSoldiersGiveUnitPress(Action *action);
};

}
