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
#include <map>
#include <vector>
#include <string>

namespace OpenXcom
{

enum class NewBattleSelectType { MISSION = 0, TERRAIN, ALIENRACE, GLOBETEXTURE };

class TextButton;
class TextEdit;
class TextList;
class ToggleTextButton;
class Window;
class Text;
class ComboBox;
class Slider;
class Frame;
class Craft;
class SavedGame;

/**
 * New Battle that displays a list
 * of options to configure a new
 * standalone mission.
 */
class NewBattleState : public State
{
private:
	Window *_window;
	Frame *_frameLeft, *_frameRight;
	Text *_txtTitle, *_txtMapOptions, *_txtAlienOptions;
	Text *_txtMission, *_txtCraft, *_txtDarkness, *_txtTerrain, *_txtDifficulty, *_txtAlienRace, *_txtAlienTech, *_txtDepth;
	ComboBox *_cbxMission, *_cbxCraft, *_cbxTerrain, *_cbxDifficulty, *_cbxAlienRace;
	Slider *_slrDarkness, *_slrAlienTech, *_slrDepth;
	TextButton *_btnOk, *_btnCancel, *_btnEquip, *_btnRandom, *_btnCoop;
	TextButton *_btnMission, *_btnTerrain, *_btnAlienRace;
	Text *_txtGlobeTexture;
	TextButton *_btnGlobeTexture;
	TextButton *_btnGlobeTextureToggle;
	ToggleTextButton *_btnUfoLanded;
	// hotseat (local pass-and-play): arm the mode + optional reaction fire
	ToggleTextButton *_btnHotseat, *_btnHotseatReactionFire;
	ToggleTextButton *_btnReady; // coop: the host's READY, in the place of HOTSEAT
	TextList *_lstSelect;
	TextEdit *_btnQuickSearch;
	std::map<Surface*, bool> _surfaceBackup;
	std::vector<std::string> _missionTypes, _terrainTypes, _alienRaces, _crafts;
	std::vector<std::string> _globeTextures;
	std::vector<int> _globeTextureIDs;
	Craft *_craft;
	NewBattleSelectType _selectType;
	bool _isRightClick;
	bool _depthVisible, _globeTextureVisible;
	size_t _selectedGlobeTexture;
	std::vector<size_t> _filtered;

	static const int TFTD_DEPLOYMENTS = 22;
	void fillList(NewBattleSelectType selectType, bool isRightClick);
	void cleanup();
	void openEquipCraftScreen();
	bool isCustomBattleCraftLocked() const;
	void enforceLockedCraftSelection();
public:
	/// Creates the New Battle state.
	NewBattleState();
	/// Cleans up the New Battle state.
	~NewBattleState();
	/// Handle keypresses.
	void handle(Action* action) override;
	/// Resets state.
	void init() override;
	/// Shows READY to the host of a co-op battle.
	void think() override;
	/// Handler for pressing READY.
	void btnReadyPress(Action *action);
	/// Loads New Battle settings.
	void load(const std::string &filename = "battle");
	/// Saves New Battle settings.
	void save(const std::string &filename = "battle");
	/// Initializes a blank savegame.
	void initSave();
	/// Handler for clicking the OK button.
	void btnOkClick(Action *action);
	// coop
	void btnCoopClick(Action *action);
	// hotseat (local pass-and-play)
	void btnHotseatClick(Action *action);
	void btnHotseatReactionFireClick(Action *action);
	/// Handler for clicking the Cancel button.
	void btnCancelClick(Action *action);
	/// Handler for clicking the Randomize button.
	void btnRandomClick(Action *action);
	/// Handler for clicking the Equip Craft button.
	void btnEquipClick(Action *action);
	/// Everything chosen on this screen for the battle, without the crew: another text after any change.
	std::string settingsKey() const;
	/// Called by the host confirmation dialog: lock the craft and open equipment.
	void confirmEquipCraftLock();
	/// Handler for changing the Mission combobox.
	void cbxMissionChange(Action *action);
	/// Handler for changing the Craft combobox.
	void cbxCraftChange(Action *action);
	/// Updates the depth slider accordingly when terrain selection changes.
	void cbxTerrainChange(Action *action);
	/// Handler for clicking the Mission... button.
	void btnMissionChange(Action *action);
	/// Handler for clicking the Terrain... button.
	void btnTerrainChange(Action *action);
	/// Handlers for clicking the Globe Texture buttons.
	void btnGlobeTextureChange(Action *action);
	void btnGlobeTextureToggle(Action *action);
	/// Handler for clicking the Alien Race... button.
	void btnAlienRaceChange(Action *action);
	/// Handler for clicking the Select list.
	void lstSelectClick(Action *action);
	/// Handlers for Quick Search.
	void btnQuickSearchToggle(Action *action);
	void btnQuickSearchApply(Action *action);
	// coop
	void startCoopMission();
	/// Test hook: arm/disarm local hotseat exactly as the on-screen toggle would.
	void harnessSetHotseat(bool on);
	/// Test hook -
	/// stamp ONE soldier assigned to the currently selected craft with a coop
	/// seat (Soldier::setCoop()), BEFORE OK generates the battle. A plain
	/// NEW BATTLE > COOP classic skirmish never calls Soldier::setCoop(), so
	/// every soldier defaults to seat 0 (host); this gives a non-host seat a
	/// real, commandable unit to drive a client-intent repro with. Returns
	/// the stamped soldier's id, or -1 if the craft has no soldiers.
	/// @a index (default 0) selects the Nth soldier on the craft
	/// instead of always the first, so a second call can stamp a SECOND,
	/// different soldier to the same seat (repro_atom_kneel.py's burst/
	/// drain proof needs two real client-owned units).
	int harnessSeatOneSoldier(int seat, int index = 0);
	/// Test hook -
	/// pick the MISSION by ruleset name, exactly as clicking the combo box
	/// would (setSelected + cbxMissionChange, which is what rebuilds the
	/// terrain list). The door atom's fixture has to CONTAIN a door, and the
	/// default selection is roll-dependent terrain: measured over three boots
	/// it produced 2, 7 and 11 doors at Chebyshev distances 5..34 from the
	/// nearest soldier, and ZERO ufo doors - so neither "a door is reachable"
	/// nor "a ufo door exists at all" is true by construction without this.
	/// Returns false (and changes nothing) for a name this build's mission
	/// list does not offer. Test-only; no game code calls it.
	bool harnessSelectMission(const std::string& type);
	/// The mission names this build's NEW BATTLE screen offers, in combo-box
	/// order - so a test can pick one that exists instead of hard-coding a
	/// ruleset string that a mod may not define.
	const std::vector<std::string>& harnessMissionTypes() const { return _missionTypes; }
	/// Test hook - pick the CRAFT by ruleset name, exactly as
	/// clicking the combo would (setSelected + cbxCraftChange, which re-seats the
	/// soldiers and, in coop, sends the existing craft_list/selected_craft_id
	/// message). Returns false (changes nothing) for a name not offered. Test-only.
	bool harnessSelectCraft(const std::string& type);
	const std::vector<std::string>& harnessCrafts() const { return _crafts; }
	/// Test hook - pick the ALIEN RACE by ruleset name from the
	/// list cbxMissionChange built for the CURRENT mission (call after
	/// harnessSelectMission). No change handler exists for this combo; the race is
	/// read at generation. Returns false (changes nothing) for a name not offered.
	bool harnessSelectAlienRace(const std::string& race);
	const std::vector<std::string>& harnessAlienRaces() const { return _alienRaces; }
};

}
