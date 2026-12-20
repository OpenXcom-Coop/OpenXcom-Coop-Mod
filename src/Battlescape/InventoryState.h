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
#include <map>
#include "../Engine/State.h"
#include "../Interface/TextButton.h"
#include "../Savegame/EquipmentLayoutItem.h"


namespace OpenXcom
{

class Surface;
class Text;
class TextEdit;
class NumberText;
class InteractiveSurface;
class Inventory;
class SavedBattleGame;
class BattlescapeState;
class BattleUnit;
class BattlescapeButton;
class Base;
class Tile;

/**
 * Screen which displays soldier's inventory.
 */
class InventoryState : public State
{
private:
	Surface *_bg, *_soldier;
	Text *_txtItem, *_txtAmmo, *_txtWeight, *_txtTus, *_txtStatLine1, *_txtStatLine2, *_txtStatLine3, *_txtStatLine4, *_txtPosition;
	Text *_txtNameStatic;
	TextEdit *_txtName;
	Text *_txtCoopOwner; // coop: "Owner: <name>" over a partner's soldier on the pre-battle screen
	TextEdit *_btnQuickSearch;
	BattlescapeButton *_btnOk, *_btnPrev, *_btnNext, *_btnUnload, *_btnGround, *_btnRank, *_btnArmor;
	BattlescapeButton *_btnCreateTemplate, *_btnApplyTemplate;
	BattlescapeButton *_btnLinks;
	Surface *_selAmmo;
	Inventory *_inv;
	std::vector<EquipmentLayoutItem*> _curInventoryTemplate, _tempInventoryTemplate;
	SavedBattleGame *_battleGame;
	const bool _tu, _noCraft;
	BattlescapeState *_parent;
	Base *_base;
	std::map<Soldier*, Craft*> _backup;
	/// coop: each soldier's personal template (serialized) when the screen opened.
	std::map<Soldier*, std::string> _personalAtOpen;
	/// coop: a Separate base screen's partner soldiers that share its pile but are not built on it: soldier id -> the gear
	/// each carries here (its saved layout until the partner's gear comes).
	std::map<int, std::string> _coopHiddenGear;
	/// coop: the items a hidden soldier's gear holds off the pile (no entry: its saved layout's items, still off the pile
	/// since BattlescapeGenerator built the screen).
	std::map<int, std::vector<BattleItem*> > _coopHeld;
	/// coop: puts the items hidden soldier @a id holds back on the pile.
	void coopReleaseHeld(int id, Tile *groundTile);
	/// coop: true for a base screen of a one-world campaign (SHARED or Separate).
	bool oneWorldBaseScreen() const;
	/// coop: true for a base screen of a Separate single-world campaign.
	bool separateBaseScreen() const;
	/// coop: sends the layouts this screen changed to the host (soldier_layout).
	void submitOneWorldLayouts();
	bool _resetCustomDeploymentBackup;
	std::string _currentTooltip;
	std::string _currentDamageTooltip;
	int _mouseHoverItemFrame = 0;
	BattleItem *_mouseHoverItem = nullptr;
	BattleItem *_currentDamageTooltipItem = nullptr;
	bool _reloadUnit;
	int _globalLayoutIndex;
	int _prev_key = 0, _key_repeats = 0;
	/// Helper method for Create Template button
	void _createInventoryTemplate(std::vector<EquipmentLayoutItem*> &inventoryTemplate);
	/// Helper method for Apply Template button
	void _applyInventoryTemplate(std::vector<EquipmentLayoutItem*> &inventoryTemplate);
	/// Fills an emptied unit from the ground to a template; true when an item was missing.
	bool _fillFromGround(BattleUnit *unit, const std::vector<EquipmentLayoutItem*> &inventoryTemplate, const BattleItem *cursor, bool coopAdopt, bool keepCursor,
		std::vector<BattleItem*> *hold = nullptr, Tile *holdTile = nullptr, std::vector<EquipmentLayoutItem*> *holdFilled = nullptr);
public:
	/// Creates the Inventory state.
	InventoryState(bool tu, BattlescapeState *parent, Base *base, bool noCraft = false);
	/// Cleans up the Inventory state.
	~InventoryState();
	/// Updates all soldier info.
	void setGlobalLayoutIndex(int index, bool armorChanged);
	void init() override;
	/// Handler for pressing on the Name edit.
	void edtSoldierPress(Action *action);
	/// Handler for changing text on the Name edit.
	void edtSoldierChange(Action *action);
	/// Updates the soldier info (Weight, TU).
	void updateStats();
	/// Saves the soldiers' equipment-layout.
	void saveEquipmentLayout();
	/// Handler for clicking the Armor button.
	void btnArmorClick(Action *action);
	void btnArmorClickRight(Action *action);
	void btnDiaryLightClick(Action *action);
	void btnArmorClickMiddle(Action *action);
	/// Methods for handling the global equipment layout save/load hotkeys.
	void saveGlobalLayout(int index, bool includingArmor);
	void loadGlobalLayout(int index);
	bool loadGlobalLayoutArmor(int index);
	bool tryArmorChange(const std::string& armorName);
	void btnGlobalEquipmentLayoutClick(Action *action);
	/// Handler for clicking the Load button.
	void btnInventoryLoadClick(Action *action);
	/// Handler for clicking the Save button.
	void btnInventorySaveClick(Action *action);
	/// Handler for clicking the Ufopaedia button.
	void btnUfopaediaClick(Action *action);
	/// Handler for clicking the OK button.
	void btnOkClick(Action *action);
	/// Handlers for Quick Search.
	void btnQuickSearchToggle(Action *action);
	void btnQuickSearchApply(Action *action);
	/// Handler for clicking the Previous button.
	void btnPrevClick(Action *action);
	/// Handler for clicking the Next button.
	void btnNextClick(Action *action);
	/// Handler for clicking the Unload button.
	void btnUnloadClick(Action *action);
	/// Handler for clicking on the Ground -> button.
	void btnGroundClickForward(Action *action);
	void btnGroundClickBackward(Action *action);
	/// Handler for clicking the Rank button.
	void btnRankClick(Action *action);
	/// Handler for clicking the Links button.
	void btnLinksClick(Action *action);
	/// Handler for clicking on the Create Template button.
	void btnCreateTemplateClick(Action *action);
	void btnCreatePersonalTemplateClick(Action *action);
	/// Handler for clicking the Apply Template button.
	void btnApplyTemplateClick(Action *action);
	void btnApplyPersonalTemplateClick(Action *action);
	void btnShowPersonalTemplateClick(Action *action);
	/// Handler for hitting the Clear Inventory hotkey.
	void onClearInventory(Action *action);
	/// Handler for hitting the Auto-equip hotkey.
	void onAutoequip(Action *action);
	/// Handler for clicking on the inventory.
	void invClick(Action *action);
	/// Handler for showing item info.
	void calculateCurrentDamageTooltip();
	void invMouseOver(Action *action);
	/// Handler for hiding item info.
	void invMouseOut(Action *action);
	/// Handler for hitting the [Move Ground Inventory To Base] hotkey.
	void onMoveGroundInventoryToBase(Action *action);
	/// Handles keypresses.
	void handle(Action *action) override;
	/// Runs state functionality every cycle.
	void think() override;
	/// Handler for showing tooltip with extra information (day/night indicator).
	void txtTooltipInExtraOK(Action *action);
	/// Handler for showing tooltip.
	void txtTooltipIn(Action *action);
	/// Handler for hiding tooltip.
	void txtTooltipOut(Action *action);
	/// Handler for showing armor tooltip.
	void txtArmorTooltipIn(Action *action);
	/// Handler for hiding armor tooltip.
	void txtArmorTooltipOut(Action *action);

	// test harness only: the inventory view, so the TestServer can select a unit in it
	Inventory *getInventoryForTest() const { return _inv; }

	/// coop: this screen's battle (its units and its pile).
	SavedBattleGame *coopBattle() const { return _battleGame; }
	/// coop: what @a unit carries on this screen, as layout text with its entries sorted.
	std::string coopGearOf(BattleUnit *unit) const;
	/// coop: rebuilds each unit's gear, and each hidden soldier's (@a hidden: soldier id, gear), from this screen's pile.
	void coopAdoptGear(const std::vector<std::pair<BattleUnit*, std::string> > &gear, bool keepCursor,
		const std::vector<std::pair<int, std::string> > &hidden = std::vector<std::pair<int, std::string> >());
	/// coop: the partner soldiers a Separate base screen does not build though they share its pile (soldier ids).
	std::vector<int> coopHiddenSoldiers() const;
	/// coop: true when soldier @a id is one of coopHiddenSoldiers().
	bool coopHidesSoldier(int id) const { return _coopHiddenGear.count(id) != 0; }
	/// coop: the gear hidden soldier @a id carries on this screen, as coopGearOf() text.
	std::string coopHiddenGearOf(int id) const;
	/// coop: the shown unit's armor is not its soldier's (an armor change landed while this base screen was open).
	bool coopArmorStale() const;

private:
	/// Update the visibility and icons for the template buttons.
	void updateTemplateButtons(bool isVisible);
	/// Refresh the hover status of the mouse.
	void refreshMouse();
};

}
