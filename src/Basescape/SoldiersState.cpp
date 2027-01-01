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
#include "SoldiersState.h"
#include <climits>
#include "../Engine/Screen.h"
#include "../Engine/Game.h"
#include "../Mod/Mod.h"
#include "../Mod/RuleSoldierTransformation.h"
#include "../Engine/LocalizedText.h"
#include "../Engine/Options.h"
#include "../Interface/ComboBox.h"
#include "../Engine/Action.h"
#include "../Geoscape/AllocatePsiTrainingState.h"
#include "../Geoscape/AllocateTrainingState.h"
#include "../Interface/TextButton.h"
#include "../Interface/Window.h"
#include "../Interface/Text.h"
#include "../Interface/TextList.h"
#include "../Savegame/Base.h"
#include "../Savegame/EquipmentLayoutItem.h"
#include "../Savegame/ItemContainer.h"
#include "../Mod/RuleItem.h"
#include "../Savegame/BattleUnit.h"
#include "../Savegame/Soldier.h"
#include "../Savegame/SavedGame.h"
#include "SoldierInfoState.h"
#include "SoldierMemorialState.h"
#include "SoldierTransformationState.h"
#include "SoldierTransformationListState.h"
#include "../Battlescape/InventoryState.h"
#include "../Battlescape/BattlescapeGenerator.h"
#include "../Savegame/SavedBattleGame.h"
#include <algorithm>
#include "../Engine/Unicode.h"

#include "../Savegame/Vehicle.h"
#include "../CoopMod/connectionTCP.h" // coop
#include "../CoopMod/GiftSoldierMenu.h" // coop
#include "../CoopMod/SharedEcon.h" // coop (soldier ownership parity)
#include "../CoopMod/CoopSide.h"
#include "../CoopMod/CrewOrder.h" // coop

namespace OpenXcom
{

/**
 * Initializes all the elements in the Soldiers screen.
 * @param game Pointer to the core game.
 * @param base Pointer to the base to get info from.
 */
SoldiersState::SoldiersState(Base *base) : _base(base), _origSoldierOrder(CrewOrder::leaving(_base)), _dynGetter(NULL), _mainOffset(0)
{
	bool isPsiBtnVisible = Options::anytimePsiTraining && _base->getAvailablePsiLabs() > 0;
	bool isTrnBtnVisible = _base->getAvailableTraining() > 0;
	std::vector<RuleSoldierTransformation* > availableTransformations;
	_game->getSavedGame()->getAvailableTransformations(availableTransformations, _game->getMod(), _base);
	bool isTransformationAvailable = availableTransformations.size() > 0;

	// if both training buttons would be displayed, or if there are any transformations, switch to combobox
	bool showCombobox = isTransformationAvailable || (isPsiBtnVisible && isTrnBtnVisible) || Options::oxceAlternateCraftEquipmentManagement;
	// 3 buttons or 2 buttons?
	bool showThreeButtons = !showCombobox && (isPsiBtnVisible || isTrnBtnVisible);

	// Create objects
	_window = new Window(this, 320, 200, 0, 0);
	if (showThreeButtons)
	{
		_btnOk = preAdd(new TextButton(96, 16, 216, 176));
		_btnMemorial = preAdd(new TextButton(96, 16, 8, 176));
	}
	else
	{
		_btnOk = preAdd(new TextButton(148, 16, 164, 176));
		_btnMemorial = preAdd(new TextButton(148, 16, 8, 176));
	}
	_btnPsiTraining = preAdd(new TextButton(96, 16, 112, 176));
	_btnTraining = preAdd(new TextButton(96, 16, 112, 176));
	_cbxScreenActions = preAdd(new ComboBox(this, 148, 16, 8, 176, true));
	_txtTitle = new Text(168, 17, 16, 8);
	_cbxSortBy = new ComboBox(this, 120, 16, 192, 8, false);
	_txtName = new Text(114, 9, 16, 32);
	_txtRank = new Text(102, 9, 122, 32);
	_txtCraft = new Text(82, 9, 220, 32);
	_lstSoldiers = new TextList(288, 128, 8, 40);

	// Set palette
	setInterface("soldierList");

	add(_window, "window", "soldierList");
	add(_btnOk, "button", "soldierList");
	add(_txtTitle, "text1", "soldierList");
	add(_txtName, "text2", "soldierList");
	add(_txtRank, "text2", "soldierList");
	add(_txtCraft, "text2", "soldierList");
	add(_lstSoldiers, "list", "soldierList");
	// coop: the list shows the soldiers of all players
	_crewControls.create(this, _lstSoldiers, "soldierList", (ActionHandler)&SoldiersState::btnAlternateClick,
		(ActionHandler)&SoldiersState::btnSequenceClick, (ActionHandler)&SoldiersState::btnOwnOnlyClick);
	add(_cbxSortBy, "button", "soldierList");
	if (showCombobox)
	{
		add(_cbxScreenActions, "button", "soldierList");
	}
	else
	{
		add(_btnMemorial, "button", "soldierList");
		add(_btnPsiTraining, "button", "soldierList");
		add(_btnTraining, "button", "soldierList");
	}

	centerAllSurfaces();

	// Set up objects
	setWindowBackground(_window, "soldierList");

	_btnOk->setText(tr("STR_OK"));
	_btnOk->onMouseClick((ActionHandler)&SoldiersState::btnOkClick);
	_btnOk->onKeyboardPress((ActionHandler)&SoldiersState::btnOkClick, Options::keyCancel);
	_btnOk->onKeyboardPress((ActionHandler)&SoldiersState::btnInventoryClick, Options::keyBattleInventory);
	_btnOk->onKeyboardPress((ActionHandler)&SoldiersState::btnTransformationsOverviewClick, SDLK_t);

	_btnPsiTraining->setText(tr("STR_PSI_TRAINING"));
	_btnPsiTraining->onMouseClick((ActionHandler)&SoldiersState::btnPsiTrainingClick);
	_btnPsiTraining->setVisible(isPsiBtnVisible);

	_btnTraining->setText(tr("STR_TRAINING"));
	_btnTraining->onMouseClick((ActionHandler)&SoldiersState::btnTrainingClick);
	_btnTraining->setVisible(isTrnBtnVisible);

	_btnMemorial->setText(tr("STR_MEMORIAL"));
	_btnMemorial->onMouseClick((ActionHandler)&SoldiersState::btnMemorialClick);

	_availableOptions.clear();
	if (showCombobox)
	{
		_btnMemorial->setVisible(false);
		_btnPsiTraining->setVisible(false);
		_btnTraining->setVisible(false);

		_availableOptions.push_back("STR_SOLDIER_INFO");
		_availableOptions.push_back("STR_MEMORIAL");
		_availableOptions.push_back("STR_INVENTORY");

		if (isPsiBtnVisible)
			_availableOptions.push_back("STR_PSI_TRAINING");

		if (isTrnBtnVisible)
			_availableOptions.push_back("STR_TRAINING");

		if (isTransformationAvailable)
		{
			_mainOffset = _availableOptions.size();
			_availableOptions.push_back("STR_TRANSFORMATIONS_OVERVIEW");
		}

		bool refreshDeadSoldierStats = false;
		for (const auto* transformationRule : availableTransformations)
		{
			_availableOptions.push_back(transformationRule->getName());
			if (transformationRule->isAllowingDeadSoldiers())
			{
				refreshDeadSoldierStats = true;
			}
		}
		if (refreshDeadSoldierStats)
		{
			for (auto* deadMan : *_game->getSavedGame()->getDeadSoldiers())
			{
				deadMan->prepareStatsWithBonuses(_game->getMod()); // refresh stats for sorting
			}
		}

		_cbxScreenActions->setOptions(_availableOptions, true);
		_cbxScreenActions->setSelected(0);
		_cbxScreenActions->onChange((ActionHandler)&SoldiersState::cbxScreenActionsChange);
	}

	_txtTitle->setBig();
	_txtTitle->setAlign(ALIGN_LEFT);
	_txtTitle->setText(tr("STR_SOLDIER_LIST"));

	_txtName->setText(tr("STR_NAME_UC"));

	_txtRank->setText(tr("STR_RANK"));

	_txtCraft->setText(tr("STR_CRAFT"));

	// populate sort options
	std::vector<std::string> sortOptions;
	sortOptions.push_back(tr("STR_ORIGINAL_ORDER"));
	_sortFunctors.push_back(NULL);

#define PUSH_IN(strId, functor) \
	sortOptions.push_back(tr(strId)); \
	_sortFunctors.push_back(new SortFunctor(_game, functor));

	PUSH_IN("STR_ID", idStat);
	PUSH_IN("STR_NAME_UC", nameStat);
	PUSH_IN("STR_CRAFT", craftIdStat);
	PUSH_IN("STR_SOLDIER_TYPE", typeStat);
	PUSH_IN("STR_RANK", rankStat);
	PUSH_IN("STR_IDLE_DAYS", idleDaysStat);
	PUSH_IN("STR_MISSIONS2", missionsStat);
	PUSH_IN("STR_KILLS2", killsStat);
	PUSH_IN("STR_WOUND_RECOVERY2", woundRecoveryStat);
	if (_game->getMod()->isManaFeatureEnabled() && !_game->getMod()->getReplenishManaAfterMission())
	{
		PUSH_IN("STR_MANA_MISSING", manaMissingStat);
	}
	PUSH_IN("STR_TIME_UNITS", tuStat);
	PUSH_IN("STR_STAMINA", staminaStat);
	PUSH_IN("STR_HEALTH", healthStat);
	PUSH_IN("STR_BRAVERY", braveryStat);
	PUSH_IN("STR_REACTIONS", reactionsStat);
	PUSH_IN("STR_FIRING_ACCURACY", firingStat);
	PUSH_IN("STR_THROWING_ACCURACY", throwingStat);
	PUSH_IN("STR_MELEE_ACCURACY", meleeStat);
	PUSH_IN("STR_STRENGTH", strengthStat);
	if (_game->getMod()->isManaFeatureEnabled())
	{
		// "unlock" is checked later
		PUSH_IN("STR_MANA_POOL", manaStat);
	}
	PUSH_IN("STR_PSIONIC_STRENGTH", psiStrengthStat);
	PUSH_IN("STR_PSIONIC_SKILL", psiSkillStat);

#undef PUSH_IN

	size_t selIdx = Options::oxceBaseSoldierInfoColumnDefault;
	if (selIdx >= sortOptions.size())
	{
		selIdx = 0;
		Options::oxceBaseSoldierInfoColumnDefault = 0;
	}
	{
		SortFunctor* compFunc = _sortFunctors[selIdx];
		_dynGetter = NULL;
		if (compFunc)
		{
			if (selIdx != 2 && selIdx != 3)
			{
				_dynGetter = compFunc->getGetter();
			}
		}
	}

	_cbxSortBy->setOptions(sortOptions);
	_cbxSortBy->setSelected(selIdx);
	_cbxSortBy->onChange((ActionHandler)&SoldiersState::cbxSortByChange);
	if (selIdx == 0)
	{
		_cbxSortBy->setText(tr("STR_SORT_BY"));
	}

	//_lstSoldiers->setArrowColumn(188, ARROW_VERTICAL);
	_lstSoldiers->setColumns(3, 106, 98, 76);
	_lstSoldiers->setAlign(ALIGN_RIGHT, 3);
	_lstSoldiers->setSelectable(true);
	_lstSoldiers->setBackground(_window);
	_lstSoldiers->setMargin(8);
	_lstSoldiers->onLeftArrowClick((ActionHandler)&SoldiersState::lstItemsLeftArrowClick);
	_lstSoldiers->onRightArrowClick((ActionHandler)&SoldiersState::lstItemsRightArrowClick);
	_lstSoldiers->onMouseClick((ActionHandler)&SoldiersState::lstSoldiersClick);
	_lstSoldiers->onMouseClick((ActionHandler)&SoldiersState::lstSoldiersClick, SDL_BUTTON_RIGHT);
	_lstSoldiers->onMousePress((ActionHandler)&SoldiersState::lstSoldiersMousePress);
	// coop: transfer the hovered soldier to another player
	_lstSoldiers->onKeyboardPress((ActionHandler)&SoldiersState::lstSoldiersGiveUnitPress, Options::giveUnit);

}

/**
 * cleans up dynamic state
 */
SoldiersState::~SoldiersState()
{
	_sharedRefresh.unbind(this);
	for (auto* sortFunctor : _sortFunctors)
	{
		delete sortFunctor;
	}
}

/**
 * Sorts the soldiers list by the selected criterion
 * @param action Pointer to an action.
 */
void SoldiersState::cbxSortByChange(Action *action)
{
	bool ctrlPressed = _game->isCtrlPressed();
	size_t selIdx = _cbxSortBy->getSelected();
	if (selIdx == (size_t)-1)
	{
		return;
	}
	if (_game->isAltPressed(true))
	{
		Options::oxceBaseSoldierInfoColumnDefault = selIdx;
	}

	SortFunctor *compFunc = _sortFunctors[selIdx];
	_dynGetter = NULL;
	// One-world campaigns (SHARED and Separate) never reorder the host-owned
	// roster locally: the sort runs on a copy of the player's own soldiers, the
	// result goes to the host as soldier_order, and the list refreshes when it
	// lands, so every machine shows the same order. The own soldiers stay on the
	// places they hold among the soldiers of all players. "Original order" puts
	// every soldier of the list back.
	const bool oneWorld = _game->getCoopMod()->isSharedCampaign() || _game->getCoopMod()->isSeparateCampaign();
	std::vector<Soldier*> ownOrder;
	std::vector<Soldier*> *roster = _base->getSoldiers();
	if (oneWorld)
	{
		ownOrder = compFunc ? SharedEcon::visibleSoldiers(_game, _base) : CrewOrder::listed(_game, _base);
		roster = &ownOrder;
	}
	const std::vector<Soldier*> unsorted = ownOrder;
	if (compFunc)
	{
		if (selIdx != 2 && selIdx != 3)
		{
			_dynGetter = compFunc->getGetter();
		}

		// if CTRL is pressed, we only want to show the dynamic column, without actual sorting
		if (!ctrlPressed)
		{
			if (selIdx == 2)
			{
				std::stable_sort(roster->begin(), roster->end(),
					[](const Soldier* a, const Soldier* b)
					{
						return Unicode::naturalCompare(a->getName(), b->getName());
					}
				);
			}
			else if (selIdx == 3)
			{
				std::stable_sort(roster->begin(), roster->end(),
					[](const Soldier* a, const Soldier* b)
					{
						if (a->getCraft())
						{
							if (b->getCraft())
							{
								if (a->getCraft()->getRules() == b->getCraft()->getRules())
								{
									return a->getCraft()->getId() < b->getCraft()->getId();
								}
								else
								{
									return a->getCraft()->getRules() < b->getCraft()->getRules();
								}
							}
							else
							{
								return true; // a < b
							}
						}
						return false; // b > a
					}
				);
			}
			else
			{
				std::stable_sort(roster->begin(), roster->end(), *compFunc);
			}
			if (_game->isShiftPressed())
			{
				std::reverse(roster->begin(), roster->end());
			}
		}
	}
	else
	{
		// restore original ordering, ignoring (of course) those
		// soldiers that have been sacked since this state started
		for (const auto* origSoldier : _origSoldierOrder)
		{
			auto soldierIt = std::find(roster->begin(), roster->end(), origSoldier);
			if (soldierIt != roster->end())
			{
				Soldier *s = *soldierIt;
				roster->erase(soldierIt);
				roster->insert(roster->end(), s);
			}
		}
	}

	if (oneWorld && ownOrder != unsorted)
	{
		SharedEcon::submitSoldierOrder(_game, _base, ownOrder, unsorted);
	}

	size_t originalScrollPos = _lstSoldiers->getScroll();
	initList(originalScrollPos);
}

/**
 * Updates the soldiers list
 * after going to other screens.
 */
void SoldiersState::init()
{
	State::init();

	// resets the savegame when coming back from the inventory
	_game->getSavedGame()->setBattleGame(0);
	_base->setInBattlescape(false);

	_base->prepareSoldierStatsWithBonuses(); // refresh stats for sorting
	initList(_lstSoldiers->getScroll());

	// Silent live refresh. In SHARED this roster is shared, so the peer's
	// sack / craft_assign / arriving hire belongs on THIS list, live.
	_sharedRefresh.bind(_game, this, _base, true /*wantProgress: wound recovery*/);
}

/**
 * Applies a pending live refresh: refill in place, keep the scroll.
 */
void SoldiersState::think()
{
	State::think();

	if (_sharedRefresh.consume())
	{
		if (SharedEcon::baseIndex(_game, _base) < 0)
		{
			_game->popState(); // this base is gone
			return;
		}
		_base->prepareSoldierStatsWithBonuses();
		initList(_lstSoldiers->getScroll());
	}
	_crewControls.think(_game, this); // coop: names the soldiers who are locked in
}

/**
 * Shows the soldiers in a list at specified offset/scroll.
 */
void SoldiersState::initList(size_t scrl)
{
	_lstSoldiers->clearList();

	_filteredListOfSoldiers.clear();
	_filteredIndicesOfSoldiers.clear();

	std::string selAction = "STR_SOLDIER_INFO";
	if (!_availableOptions.empty())
	{
		selAction = _availableOptions.at(_cbxScreenActions->getSelected());
	}

	int offset = 0;
	_crewControls.update(_game, this, _base, nullptr, selAction == "STR_SOLDIER_INFO"); // coop
	if (selAction == "STR_SOLDIER_INFO")
	{
		_lstSoldiers->setArrowColumn(188, ARROW_VERTICAL);

		// Both one-world campaign types show the soldiers of all players in the order
		// in which they leave the craft, in a local copy: the authoritative unified
		// roster is never mutated.
		_filteredListOfSoldiers = CrewOrder::listed(_game, _base);
	}
	else
	{
		offset = 20;
		_lstSoldiers->setArrowColumn(-1, ARROW_VERTICAL);

		// filtered list of soldiers eligible for transformation
		RuleSoldierTransformation* transformationRule = _game->getMod()->getSoldierTransformation(selAction);
		if (transformationRule)
		{
			int idx = -1;
			for (auto* soldier : *_base->getSoldiers())
			{
				idx++;
				if (soldier->getCraft() && soldier->getCraft()->getStatus() == "STR_OUT")
				{
					// soldiers outside of the base are not eligible
					continue;
				}
				// One-world campaigns: only the local player's soldiers, as the
				// soldier info view lists them.
				if (!SharedEcon::ownsSoldier(_game, soldier)) continue;
				if (soldier->isEligibleForTransformation(transformationRule))
				{
					_filteredListOfSoldiers.push_back(soldier);
					_filteredIndicesOfSoldiers.push_back(idx);
				}
			}
			for (auto* deadMan : *_game->getSavedGame()->getDeadSoldiers())
			{
				if (!SharedEcon::ownsSoldier(_game, deadMan)) continue;
				if (deadMan->isEligibleForTransformation(transformationRule))
				{
					_filteredListOfSoldiers.push_back(deadMan);
					_filteredIndicesOfSoldiers.push_back(-1); // invalid
				}
			}
		}
	}

	if (_dynGetter != NULL)
	{
		_lstSoldiers->setColumns(4, 106, 98 - offset, 60 + offset, 16);
	}
	else
	{
		_lstSoldiers->setColumns(3, 106, 98 - offset, 76 + offset);
	}
	_txtCraft->setX(_txtRank->getX() + 98 - offset);

	BaseSumDailyRecovery recovery = _base->getSumRecoveryPerDay();
	unsigned int row = 0;
	for (const auto* soldier : _filteredListOfSoldiers)
	{

		std::string craftString = soldier->getCraftString(_game->getLanguage(), recovery);

		if (_dynGetter != NULL)
		{
			// call corresponding getter
			int dynStat = (*_dynGetter)(_game, soldier);
			std::ostringstream ss;
			if (SharedEcon::ownsSoldier(_game, soldier)) // coop: no numbers of another player's soldier
				ss << dynStat;
			_lstSoldiers->addRow(4, soldier->getName(true).c_str(), tr(soldier->getRankString()).c_str(), craftString.c_str(), ss.str().c_str());
		}
		else
		{
			_lstSoldiers->addRow(3, soldier->getName(true).c_str(), tr(soldier->getRankString()).c_str(), craftString.c_str());
		}

		if (soldier->getCraft() == 0)
		{
			_lstSoldiers->setRowColor(row, _lstSoldiers->getSecondaryColor());
		}
		if (soldier->getDeath())
		{
			_lstSoldiers->setRowColor(row, _txtCraft->getColor());
		}
		if (!SharedEcon::ownsSoldier(_game, soldier)) // coop
			_crewControls.drawOther(_game, row, soldier, soldier->getCraft() != 0);
		row++;
	}
	if (scrl)
		_lstSoldiers->scrollTo(scrl);
	_lstSoldiers->draw();
}


/**
 * Reorders a soldier up.
 * @param action Pointer to an action.
 */
void SoldiersState::lstItemsLeftArrowClick(Action *action)
{
	unsigned int row = _lstSoldiers->getSelectedRow();
	if (row > 0)
	{
		if (action->getDetails()->button.button == SDL_BUTTON_LEFT)
		{
			moveSoldierUp(action, row);
		}
		else if (action->getDetails()->button.button == SDL_BUTTON_RIGHT)
		{
			moveSoldierUp(action, row, true);
		}
	}
	_cbxSortBy->setText(tr("STR_SORT_BY"));
	_cbxSortBy->setSelected(-1);
}

/**
 * Moves a soldier up on the list.
 * @param action Pointer to an action.
 * @param row Selected soldier row.
 * @param max Move the soldier to the top?
 */
void SoldiersState::moveSoldierUp(Action *action, unsigned int row, bool max)
{
	// One-world campaigns (SHARED and Separate) never reorder the host-owned
	// roster locally, and the row is an index into the shown list, not into
	// _base->getSoldiers(). Every player may move every soldier of the list, at
	// every base. The new order goes to the host (soldier_order); the list
	// refreshes when it lands.
	if (_game->getCoopMod()->isSharedCampaign() || _game->getCoopMod()->isSeparateCampaign())
	{
		if (!SharedEcon::submitSoldierMove(_game, _base, _filteredListOfSoldiers, row, true, max))
			return;
		if (!max && action)
		{
			if (row != _lstSoldiers->getScroll())
			{
				SDL_WarpMouse(action->getLeftBlackBand() + action->getXMouse(), action->getTopBlackBand() + action->getYMouse() - static_cast<Uint16>(8 * action->getYScale()));
			}
			else
			{
				_lstSoldiers->scrollUp(false);
			}
		}
		return;
	}
	Soldier *s = _base->getSoldiers()->at(row);
	if (max)
	{
		_base->getSoldiers()->erase(_base->getSoldiers()->begin() + row);
		_base->getSoldiers()->insert(_base->getSoldiers()->begin(), s);
	}
	else
	{
		_base->getSoldiers()->at(row) = _base->getSoldiers()->at(row - 1);
		_base->getSoldiers()->at(row - 1) = s;
		if (row != _lstSoldiers->getScroll())
		{
			SDL_WarpMouse(action->getLeftBlackBand() + action->getXMouse(), action->getTopBlackBand() + action->getYMouse() - static_cast<Uint16>(8 * action->getYScale()));
		}
		else
		{
			_lstSoldiers->scrollUp(false);
		}
	}
	initList(_lstSoldiers->getScroll());
}

/**
 * Reorders a soldier down.
 * @param action Pointer to an action.
 */
void SoldiersState::lstItemsRightArrowClick(Action *action)
{
	unsigned int row = _lstSoldiers->getSelectedRow();
	size_t numSoldiers = _base->getSoldiers()->size();
	if (0 < numSoldiers && INT_MAX >= numSoldiers && row < numSoldiers - 1)
	{
		if (action->getDetails()->button.button == SDL_BUTTON_LEFT)
		{
			moveSoldierDown(action, row);
		}
		else if (action->getDetails()->button.button == SDL_BUTTON_RIGHT)
		{
			moveSoldierDown(action, row, true);
		}
	}
	_cbxSortBy->setText(tr("STR_SORT_BY"));
	_cbxSortBy->setSelected(-1);
}

/**
 * Moves a soldier down on the list.
 * @param action Pointer to an action.
 * @param row Selected soldier row.
 * @param max Move the soldier to the bottom?
 */
void SoldiersState::moveSoldierDown(Action *action, unsigned int row, bool max)
{
	// One-world campaigns (SHARED and Separate) never reorder the host-owned
	// roster locally, and the row is an index into the shown list, not into
	// _base->getSoldiers(). Every player may move every soldier of the list, at
	// every base. The new order goes to the host (soldier_order); the list
	// refreshes when it lands.
	if (_game->getCoopMod()->isSharedCampaign() || _game->getCoopMod()->isSeparateCampaign())
	{
		if (!SharedEcon::submitSoldierMove(_game, _base, _filteredListOfSoldiers, row, false, max))
			return;
		if (!max && action)
		{
			if (row != _lstSoldiers->getVisibleRows() - 1 + _lstSoldiers->getScroll())
			{
				SDL_WarpMouse(action->getLeftBlackBand() + action->getXMouse(), action->getTopBlackBand() + action->getYMouse() + static_cast<Uint16>(8 * action->getYScale()));
			}
			else
			{
				_lstSoldiers->scrollDown(false);
			}
		}
		return;
	}
	Soldier *s = _base->getSoldiers()->at(row);
	if (max)
	{
		_base->getSoldiers()->erase(_base->getSoldiers()->begin() + row);
		_base->getSoldiers()->insert(_base->getSoldiers()->end(), s);
	}
	else
	{
		_base->getSoldiers()->at(row) = _base->getSoldiers()->at(row + 1);
		_base->getSoldiers()->at(row + 1) = s;
		if (row != _lstSoldiers->getVisibleRows() - 1 + _lstSoldiers->getScroll())
		{
			SDL_WarpMouse(action->getLeftBlackBand() + action->getXMouse(), action->getTopBlackBand() + action->getYMouse() + static_cast<Uint16>(8 * action->getYScale()));
		}
		else
		{
			_lstSoldiers->scrollDown(false);
		}
	}
	initList(_lstSoldiers->getScroll());
}

/**
 * Returns to the previous screen.
 * @param action Pointer to an action.
 */
void SoldiersState::btnOkClick(Action *)
{
	_game->popState();
}

/**
 * coop: ALTERNATE. Every craft's crew leaves it in turn, a soldier of each player.
 */
void SoldiersState::btnAlternateClick(Action *)
{
	SharedEcon::submitSoldierOrder(_game, _base, CrewOrder::arranged(_filteredListOfSoldiers, nullptr, true), _filteredListOfSoldiers);
}

/**
 * coop: SEQUENCE. Every craft's crew leaves it one player after the other.
 */
void SoldiersState::btnSequenceClick(Action *)
{
	SharedEcon::submitSoldierOrder(_game, _base, CrewOrder::arranged(_filteredListOfSoldiers, nullptr, false), _filteredListOfSoldiers);
}

/**
 * coop: MY SOLDIERS ONLY. The list hides or shows the soldiers of the other players.
 */
void SoldiersState::btnOwnOnlyClick(Action *)
{
	_crewControls.ownOnlyClick();
	initList(0);
}

/**
 * Opens the Psionic Training screen.
 * @param action Pointer to an action.
 */
void SoldiersState::btnPsiTrainingClick(Action *)
{
	_game->pushState(new AllocatePsiTrainingState(_base));
}

/**
 * Opens the Martial Training screen.
 * @param action Pointer to an action.
 */
void SoldiersState::btnTrainingClick(Action *)
{
	_game->pushState(new AllocateTrainingState(_base));
}

/**
 * Opens the Memorial screen.
 * @param action Pointer to an action.
 */
void SoldiersState::btnMemorialClick(Action *)
{
	_game->pushState(new SoldierMemorialState);
}

/**
 * Opens the Transformations Overview screen.
 * @param action Pointer to an action.
 */
void SoldiersState::btnTransformationsOverviewClick(Action *)
{
	if (_mainOffset > 0)
	{
		// needed in SoldierTransformationListState::lstTransformationsClick()
		_cbxScreenActions->setSelected(_mainOffset);

		_game->pushState(new SoldierTransformationListState(_base, _cbxScreenActions));
	}
}

/**
 * Opens the selected screen from the combo box
 * @param action Pointer to an action
 */
void SoldiersState::cbxScreenActionsChange(Action *action)
{
	const std::string selAction = _availableOptions.at(_cbxScreenActions->getSelected());

	if (selAction == "STR_MEMORIAL")
	{
		_cbxScreenActions->setSelected(0);
		_game->pushState(new SoldierMemorialState);
	}
	else if (selAction == "STR_INVENTORY")
	{
		_cbxScreenActions->setSelected(0);
		btnInventoryClick(nullptr);
	}
	else if (selAction == "STR_PSI_TRAINING")
	{
		_cbxScreenActions->setSelected(0);
		_game->pushState(new AllocatePsiTrainingState(_base));
	}
	else if (selAction == "STR_TRAINING")
	{
		_cbxScreenActions->setSelected(0);
		_game->pushState(new AllocateTrainingState(_base));
	}
	else if (selAction == "STR_TRANSFORMATIONS_OVERVIEW")
	{
		_game->pushState(new SoldierTransformationListState(_base, _cbxScreenActions));
	}
	else
	{
		// "STR_SOLDIER_INFO" or any available soldier transformation
		initList(0);
	}
}

/**
* Displays the inventory screen for the soldiers inside the base.
* @param action Pointer to an action.
*/
void SoldiersState::btnInventoryClick(Action *)
{
	// Separate single world: the screen shows only this player's soldiers
	// (BattlescapeGenerator::deployXCOM), so it needs one of them to show.
	bool canShow = _base->getAvailableSoldiers(true, true) > 0;
	if (canShow && _game->getCoopMod() && _game->getCoopMod()->isSeparateCampaign())
	{
		canShow = false;
		for (const Soldier* soldier : SharedEcon::visibleSoldiers(_game, _base))
		{
			if ((soldier->hasFullHealth() || soldier->canDefendBase())
				&& (!soldier->getCraft() || soldier->getCraft()->getStatus() != "STR_OUT"))
			{
				canShow = true;
				break;
			}
		}
	}
	if (canShow)
	{
		SavedBattleGame *bgame = new SavedBattleGame(_game->getMod(), _game->getLanguage());
		_game->getSavedGame()->setBattleGame(bgame);
		bgame->setMissionType("STR_BASE_DEFENSE");

		if (_game->isCtrlPressed() && _game->isAltPressed())
		{
			_game->getSavedGame()->setDisableSoldierEquipment(true);
		}

		SharedEcon::baseEquipOpen(_game, _base); // coop: the soldiers' gear before vanilla's open (Ctrl+Alt clears it)
		BattlescapeGenerator bgen = BattlescapeGenerator(_game);
		bgen.setBase(_base);
		bgen.runInventory(0);

		// pre-select the soldier under the mouse cursor (if possible)
		if (_availableOptions.empty() || _cbxScreenActions->getSelected() == 0)
		{
			size_t idx = _lstSoldiers->getSelectedRow();
			// coop: not another player's soldier, then the first own one stays selected (BattlescapeGenerator::runInventory)
			if (idx < _filteredListOfSoldiers.size() && SharedEcon::ownsSoldier(_game, _filteredListOfSoldiers[idx]))
			{
				int soldierId = _filteredListOfSoldiers[idx]->getId();
				for (auto* unit : *bgame->getUnits())
				{
					if (unit->getId() == soldierId)
					{
						bgame->setSelectedUnit(unit);
						break;
					}
				}
			}
		}

		_game->getScreen()->clear();
		_game->pushState(new InventoryState(false, 0, _base, true));
	}
}

/**
 * Shows the selected soldier's info.
 * @param action Pointer to an action.
 */
void SoldiersState::lstSoldiersClick(Action *action)
{
	double mx = action->getAbsoluteXMouse();
	if (mx >= _lstSoldiers->getArrowsLeftEdge() && mx < _lstSoldiers->getArrowsRightEdge())
	{
		return;
	}

	std::string selAction = "STR_SOLDIER_INFO";
	if (!_availableOptions.empty())
	{
		selAction = _availableOptions.at(_cbxScreenActions->getSelected());
	}
	if (selAction == "STR_SOLDIER_INFO")
	{
		if (action->getDetails()->button.button == SDL_BUTTON_RIGHT)
		{
			btnInventoryClick(nullptr);
		}
		else
		{
			// The list has an order of its own in both one-world campaign types, so the
			// display row is NOT the base-roster index SoldierInfoState expects. Map
			// it back to the authoritative roster index.
			size_t _row = _lstSoldiers->getSelectedRow();
			int _baseIdx = (int)_row;
			if (_row < _filteredListOfSoldiers.size())
			{
				Soldier* _sel = _filteredListOfSoldiers[_row];
				if (!SharedEcon::ownsSoldier(_game, _sel)) return; // coop: another player's soldier can be moved in the order, nothing else
				auto& _all = *_base->getSoldiers();
				for (size_t _i = 0; _i < _all.size(); ++_i)
					if (_all[_i] == _sel) { _baseIdx = (int)_i; break; }
			}
			_game->pushState(new SoldierInfoState(_base, _baseIdx));
		}
	}
	else if (action->getDetails()->button.button == SDL_BUTTON_RIGHT)
	{
		size_t idx = _lstSoldiers->getSelectedRow();
		if (idx < _filteredIndicesOfSoldiers.size())
		{
			int soldierId = _filteredIndicesOfSoldiers[idx];
			if (soldierId > -1)
			{
				_game->pushState(new SoldierInfoState(_base, soldierId));
			}
		}
	}
	else
	{
		RuleSoldierTransformation *transformationRule = _game->getMod()->getSoldierTransformation(selAction);
		if (transformationRule)
		{
			_game->pushState(new SoldierTransformationState(
				transformationRule,
				_base,
				_filteredListOfSoldiers.at(_lstSoldiers->getSelectedRow()),
				&_filteredListOfSoldiers));
		}
	}
}

/**
 * Handles the mouse-wheels on the arrow-buttons.
 * @param action Pointer to an action.
 */
void SoldiersState::lstSoldiersMousePress(Action *action)
{
	if (Options::changeValueByMouseWheel == 0)
		return;
	unsigned int row = _lstSoldiers->getSelectedRow();
	size_t numSoldiers = _base->getSoldiers()->size();
	if (action->getDetails()->button.button == SDL_BUTTON_WHEELUP &&
		row > 0)
	{
		if (action->getAbsoluteXMouse() >= _lstSoldiers->getArrowsLeftEdge() &&
			action->getAbsoluteXMouse() <= _lstSoldiers->getArrowsRightEdge())
		{
			moveSoldierUp(action, row);
		}
	}
	else if (action->getDetails()->button.button == SDL_BUTTON_WHEELDOWN &&
		0 < numSoldiers && INT_MAX >= numSoldiers && row < numSoldiers - 1)
	{
		if (action->getAbsoluteXMouse() >= _lstSoldiers->getArrowsLeftEdge() &&
			action->getAbsoluteXMouse() <= _lstSoldiers->getArrowsRightEdge())
		{
			moveSoldierDown(action, row);
		}
	}
}


/**
 * Coop: opens the gift dialog for the hovered soldier.
 * @param action Pointer to an action.
 */
void SoldiersState::lstSoldiersGiveUnitPress(Action *)
{
	if (_game->getCoopMod()->getCoopStatic() != true || _game->getCoopMod()->getCoopCampaign() != true)
	{
		return;
	}
	if (CoopSide::pvpOneWorld(_game->getSavedGame())
		&& !CoopSide::seatHasAlly(_game->getSavedGame(), connectionTCP::localSeat())) return; // no gift to an opponent
	unsigned int row = _lstSoldiers->getSelectedRow();
	if (row >= _filteredListOfSoldiers.size())
	{
		return;
	}
	Soldier *soldier = _filteredListOfSoldiers[row];
	if (!SharedEcon::ownsSoldier(_game, soldier)) return; // another player's soldier is not this player's to give
	_game->pushState(new GiftSoldierMenu(soldier, GiftSoldierMenu::resolveOwnerId(soldier), _base));
}

/**
 * Test automation: the soldier ids this screen actually displays.
 */
void SoldiersState::harnessSort(size_t index)
{
	_cbxSortBy->setSelected(index);
	cbxSortByChange(nullptr);
}

std::vector<int> SoldiersState::harnessDisplayedSoldierIds() const
{
	std::vector<int> ids;
	for (const auto* s : _filteredListOfSoldiers)
		ids.push_back(s->getId());
	return ids;
}

bool SoldiersState::harnessSelectAction(const std::string &action)
{
	for (size_t i = 0; i < _availableOptions.size(); ++i)
	{
		if (_availableOptions[i] == action)
		{
			_cbxScreenActions->setSelected(i);
			cbxScreenActionsChange(nullptr);
			return true;
		}
	}
	return false;
}

}
