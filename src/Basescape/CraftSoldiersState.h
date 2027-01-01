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
#include "../Engine/TouchState.h"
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
class Craft;
class Soldier;
struct SortFunctor;

/**
 * Select Squad screen that lets the player
 * pick the soldiers to assign to a craft.
 */
class CraftSoldiersState : public TouchState
{
private:
	TextButton *_btnOk;
	TextButton *_btnPreview;
	Window *_window;
	Text *_txtTitle, *_txtName, *_txtRank, *_txtCraft, *_txtAvailable, *_txtUsed;
	ComboBox *_cbxSortBy;
	TextList *_lstSoldiers;

	Base *_base;
	bool coopHoldsGoneBase() const override { return coopBaseGone(_base) || coopCraftGone(_base, _coopCraft, _craft); } // coop
	mutable size_t _craft; // coop: follows the craft when an earlier one leaves the base
	std::pair<std::string, int> _coopCraft; // coop: the type and number of this screen's craft
	Uint8 _otherCraftColor;
	std::vector<Soldier *> _origSoldierOrder;
	/// The rows of the list: the soldiers this player sees at the base, a
	/// non-destructive local copy the list display + row-indexing go through.
	std::vector<Soldier *> _viewSoldiers;
	CrewControls _crewControls; // coop: the buttons of a list with the soldiers of all players
	std::vector<SortFunctor *> _sortFunctors;
	getStatFn_t _dynGetter;
	/// Live refresh - two players plausibly edit ONE shared squad at once,
	/// so this is the screen where a stale list is most visible.
	SharedEcon::ScreenRefresh _sharedRefresh;
	/// initializes the display list based on the craft soldier's list and the position to display
	void initList(size_t scrl);
	/// coop: arranges the crew in turn, or one player after the other.
	void arrangeCrew(bool alternate);
public:
	/// Creates the Craft Soldiers state.
	CraftSoldiersState(Base *base, size_t craft);
	/// Cleans up the Craft Soldiers state.
	~CraftSoldiersState();
	/// Handler for changing the sort by combobox.
	void cbxSortByChange(Action *action);
	/// Handler for clicking the OK button.
	void btnOkClick(Action *action);
	/// coop: handler for clicking the Alternate button.
	void btnAlternateClick(Action *action);
	/// coop: handler for clicking the Sequence button.
	void btnSequenceClick(Action *action);
	/// coop: handler for clicking the My Soldiers Only button.
	void btnOwnOnlyClick(Action *action);
	/// Handler for clicking the Preview button.
	void btnPreviewClick(Action *action);
	/// Updates the soldiers list.
	void init() override;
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
	/// Handler for clicking the Soldiers list.
	void lstSoldiersClick(Action *action);
	/// Handler for pressing-down a mouse-button in the list.
	void lstSoldiersMousePress(Action *action);
	/// Coop: handler for the give-unit key on the hovered soldier.
	void lstSoldiersGiveUnitPress(Action *action);
	/// Handler for clicking the De-assign All Soldiers button.
	void btnDeassignAllSoldiersClick(Action *action);
	void btnDeassignCraftSoldiersClick(Action *action);
	/// coop: routes a de-assign button through the host (one-world campaigns).
	bool submitOneWorldDeassign(Craft *craft);
	/// Harness: toggle a soldier's assignment by id, driving the same
	/// path as a left-click (SHARED -> craft_assign command; SEPARATE -> local).
	void harnessToggle(int soldierId);
	/// Harness: the "SPACE USED" header this screen is showing. It is
	/// written only by initList, so a change proves the live refresh actually ran.
	std::string harnessUsedText() const;
	/// Test automation: soldier ids the craft-crew screen displays (those of all players).
	std::vector<int> harnessDisplayedSoldierIds() const;
	/// Test automation: picks sort option @a index through the real handler.
	void harnessSort(size_t index);
	/// Test automation (SHARED capacity): numeric shared-craft space, so a test can assert
	/// both seats agree and the ship is NOT halved. used = combined (all owners aboard),
	/// available = full max - used, max = the craft's real unit capacity.
	int harnessSpaceUsed() const;
	int harnessSpaceAvailable() const;
	int harnessMaxUnits() const;
	/// Local player's displayed use (SEPARATE) or combined use (other modes).
	int displayedSpaceUsed() const;
};

}
