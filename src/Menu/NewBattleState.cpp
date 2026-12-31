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
#include "NewBattleState.h"
#include <cmath>
#include <algorithm>
#include "../Engine/Yaml.h"
#include "../Engine/Game.h"
#include "../Mod/Mod.h"
#include "../Mod/RuleItem.h"
#include "../Engine/LocalizedText.h"
#include "../Interface/TextButton.h"
#include "../Interface/TextEdit.h"
#include "../Interface/TextList.h"
#include "../Interface/ToggleTextButton.h"
#include "../Interface/Window.h"
#include "../Interface/Text.h"
#include "../Interface/ComboBox.h"
#include "../Interface/Slider.h"
#include "../Interface/Frame.h"
#include "../Savegame/SavedBattleGame.h"
#include "../Savegame/SavedGame.h"
#include "../Savegame/Base.h"
#include "../Savegame/Craft.h"
#include "../Savegame/ItemContainer.h"
#include "../Savegame/Soldier.h"
#include "../Battlescape/BattlescapeGenerator.h"
#include "../Battlescape/BriefingState.h"
#include "../Savegame/Ufo.h"
#include "../Savegame/MissionSite.h"
#include "../Savegame/AlienBase.h"
#include "../Mod/RuleCraft.h"
#include "../Mod/RuleTerrain.h"
#include "../Mod/AlienDeployment.h"
#include "../Engine/RNG.h"
#include "../Engine/Action.h"
#include "../Engine/Options.h"
#include "../Engine/Logger.h"
#include "../Basescape/CraftInfoState.h"
#include "../Engine/CrossPlatform.h"
#include "../Mod/RuleAlienMission.h"
#include "../Mod/AlienRace.h"
#include "../Mod/RuleGlobe.h"
#include "../Mod/Texture.h"

#include "../Savegame/Waypoint.h"
#include "../CoopMod/CoopState.h"
#include "../CoopMod/connectionTCP.h"
#include "../CoopMod/CoopHandshake.h"
#include "../CoopMod/CoopLobby.h"
#include "../CoopMod/CoopPlayers.h"
#include "../CoopMod/CoopBattleSetup.h" // coop: the clients' chosen Custom Battle squads

namespace OpenXcom
{

/**
 * Initializes all the elements in the New Battle window.
 * @param game Pointer to the core game.
 */
NewBattleState::NewBattleState() :
	_craft(0), _selectType(NewBattleSelectType::MISSION), _isRightClick(false),
	_depthVisible(false), _globeTextureVisible(false), _selectedGlobeTexture(0)
{
	// Create objects
	_window = new Window(this, 320, 200, 0, 0, POPUP_BOTH);
	_btnQuickSearch = new TextEdit(this, 48, 9, 264, 183);
	_txtTitle = new Text(304, 17, 8, 9);

	_txtMapOptions = new Text(148, 9, 8, 68);
	_frameLeft = new Frame(148, 96, 8, 78);
	_txtAlienOptions = new Text(148, 9, 164, 68);
	_frameRight = new Frame(148, 96, 164, 78);

	_btnUfoLanded = new ToggleTextButton(100, 16, 212, 8);

	_txtMission = new Text(100, 9, 8, 30);
	_cbxMission = new ComboBox(this, 214, 16, 98, 26);
	_btnMission = new TextButton(16, 16, 81, 26);

	_txtCraft = new Text(100, 9, 8, 50);
	_cbxCraft = new ComboBox(this, 106, 16, 98, 46);
	_btnEquip = new TextButton(106, 16, 206, 46);

	_txtDarkness = new Text(120, 9, 22, 83);
	_slrDarkness = new Slider(120, 16, 22, 93);

	_txtTerrain = new Text(120, 9, 22, 113);
	_cbxTerrain = new ComboBox(this, 120, 16, 22+9, 123);
	_btnTerrain = new TextButton(16, 16, 5+9, 123);

	_txtDepth = new Text(120, 9, 22, 143);
	_slrDepth = new Slider(120, 16, 22, 153);

	_txtGlobeTexture = new Text(120, 9, 22, 143);
	_btnGlobeTexture = new TextButton(120, 16, 22, 153);
	_btnGlobeTextureToggle = new TextButton(16, 16, 145, 153);

	_txtDifficulty = new Text(120, 9, 178, 83);
	_cbxDifficulty = new ComboBox(this, 120, 16, 178, 93);

	_txtAlienRace = new Text(120, 9, 178, 113);
	_cbxAlienRace = new ComboBox(this, 120, 16, 178+9, 123);
	_btnAlienRace = new TextButton(16, 16, 161+9, 123);

	_txtAlienTech = new Text(120, 9, 178, 143);
	_slrAlienTech = new Slider(120, 16, 178, 153);

	// coop + hotseat share the bottom button row (5 slots, width 58, pitch 61)
	_btnHotseat = new ToggleTextButton(58, 16, 8, 176);
	_btnReady = new ToggleTextButton(58, 16, 8, 176); // in a co-op session, which excludes hotseat
	_btnCoop = new TextButton(58, 16, 69, 176);
	// hotseat and networked co-op are mutually exclusive, so the reaction-fire
	// toggle occupies the COOP slot while hotseat is armed
	_btnHotseatReactionFire = new ToggleTextButton(58, 16, 69, 176);
	_btnOk = new TextButton(58, 16, 130, 176);
	_btnCancel = new TextButton(58, 16, 191, 176);
	_btnRandom = new TextButton(58, 16, 252, 176);

	_lstSelect = new TextList(288, 144, 8, 28);

	// Set palette
	setInterface("newBattleMenu");

	add(_window, "window", "newBattleMenu");
	add(_btnQuickSearch, "button1", "newBattleMenu");
	add(_txtTitle, "heading", "newBattleMenu");
	add(_txtMapOptions, "heading", "newBattleMenu");
	add(_frameLeft, "frames", "newBattleMenu");
	add(_txtAlienOptions, "heading", "newBattleMenu");
	add(_frameRight, "frames", "newBattleMenu");

	add(_btnUfoLanded, "button1", "newBattleMenu");

	add(_txtMission, "text", "newBattleMenu");
	add(_txtCraft, "text", "newBattleMenu");
	add(_btnEquip, "button1", "newBattleMenu");

	add(_txtDarkness, "text", "newBattleMenu");
	add(_slrDarkness, "button1", "newBattleMenu");
	add(_txtDepth, "text", "newBattleMenu");
	add(_slrDepth, "button1", "newBattleMenu");
	add(_txtGlobeTexture, "text", "newBattleMenu");
	add(_btnGlobeTexture, "button1", "newBattleMenu");
	add(_btnGlobeTextureToggle, "button1", "newBattleMenu");
	add(_txtTerrain, "text", "newBattleMenu");
	add(_txtDifficulty, "text", "newBattleMenu");
	add(_txtAlienRace, "text", "newBattleMenu");
	add(_txtAlienTech, "text", "newBattleMenu");
	add(_slrAlienTech, "button1", "newBattleMenu");

	// coop + hotseat
	add(_btnHotseat, "button2", "newBattleMenu");
	add(_btnReady, "button2", "newBattleMenu");
	add(_btnCoop, "button2", "newBattleMenu");
	add(_btnHotseatReactionFire, "button2", "newBattleMenu");
	add(_btnOk, "button2", "newBattleMenu");
	add(_btnCancel, "button2", "newBattleMenu");
	add(_btnRandom, "button2", "newBattleMenu");

	add(_btnMission, "button1", "newBattleMenu");
	add(_btnTerrain, "button1", "newBattleMenu");
	add(_btnAlienRace, "button1", "newBattleMenu");

	add(_lstSelect, "list", "newBattleMenu");

	add(_cbxTerrain, "button1", "newBattleMenu");
	add(_cbxAlienRace, "button1", "newBattleMenu");
	add(_cbxDifficulty, "button1", "newBattleMenu");
	add(_cbxCraft, "button1", "newBattleMenu");
	add(_cbxMission, "button1", "newBattleMenu");

	centerAllSurfaces();

	// Set up objects
	setWindowBackground(_window, "newBattleMenu");

	_txtTitle->setAlign(ALIGN_CENTER);
	_txtTitle->setBig();
	_txtTitle->setText(tr("STR_MISSION_GENERATOR"));

	_txtMapOptions->setText(tr("STR_MAP_OPTIONS"));

	_frameLeft->setThickness(3);

	_txtAlienOptions->setText(tr("STR_ALIEN_OPTIONS"));

	_frameRight->setThickness(3);

	_btnUfoLanded->setText(tr("STR_LANDED"));
	_btnUfoLanded->setVisible(Options::oxceCrashedOrLanded > 0);
	_btnUfoLanded->setPressed(Options::oxceCrashedOrLanded > 1);
	_txtTitle->setAlign(_btnUfoLanded->getVisible() ? ALIGN_LEFT : ALIGN_CENTER);

	_txtMission->setText(tr("STR_MISSION"));

	_txtCraft->setText(tr("STR_CRAFT"));

	_txtDarkness->setText(tr("STR_MAP_DARKNESS"));

	_txtDepth->setText(tr("STR_MAP_DEPTH"));

	_txtTerrain->setText(tr("STR_MAP_TERRAIN"));

	_txtGlobeTexture->setText(tr("STR_GLOBE_TEXTURE"));
	_txtGlobeTexture->setVisible(false);

	_txtDifficulty->setText(tr("STR_DIFFICULTY"));

	_txtAlienRace->setText(tr("STR_ALIEN_RACE"));

	_txtAlienTech->setText(tr("STR_ALIEN_TECH_LEVEL"));

	if (Options::debug)
	{
		_missionTypes = _game->getMod()->getDeploymentsList();
	}
	else
	{
		_missionTypes.reserve(_game->getMod()->getDeploymentsList().size());
		for (auto& deploymentName : _game->getMod()->getDeploymentsList())
		{
			auto* depl = _game->getMod()->getDeployment(deploymentName);
			if (depl && !depl->isHidden())
			{
				_missionTypes.push_back(deploymentName);
			}
		}
	}
	// ignore, hardcoded
	{
		auto itr = std::find(_missionTypes.begin(), _missionTypes.end(), RuleCraft::DEFAULT_CRAFT_DEPLOYMENT_PREVIEW);
		if (itr != _missionTypes.end())
		{
			_missionTypes.erase(itr);
		}
	}
	_cbxMission->setOptions(_missionTypes, true);
	_cbxMission->onChange((ActionHandler)&NewBattleState::cbxMissionChange);

	for (auto& craftType : _game->getMod()->getCraftsList())
	{
		RuleCraft *rule = _game->getMod()->getCraft(craftType);
		if (rule->isForNewBattle())
		{
			_crafts.push_back(craftType);
		}
	}
	_cbxCraft->setOptions(_crafts, true);
	_cbxCraft->onChange((ActionHandler)&NewBattleState::cbxCraftChange);

	_slrDarkness->setRange(0, 15);

	_slrDepth->setRange(1, 3);

	_cbxTerrain->onChange((ActionHandler)&NewBattleState::cbxTerrainChange);

	for (auto& pair : _game->getMod()->getGlobe()->getTexturesRaw())
	{
		if (pair.first >= 0 && !pair.second->isCosmeticOcean())
		{
			_globeTextures.push_back("GLOBE_TEXTURE_" + std::to_string(pair.first));
			_globeTextureIDs.push_back(pair.first);
		}
	}

	_btnGlobeTexture->setText(tr(_globeTextures[_selectedGlobeTexture]));
	_btnGlobeTexture->onMouseClick((ActionHandler)&NewBattleState::btnGlobeTextureChange);
	_btnGlobeTexture->onMouseClick((ActionHandler)&NewBattleState::btnGlobeTextureChange, SDL_BUTTON_RIGHT);
	_btnGlobeTexture->setVisible(false);

	_btnGlobeTextureToggle->setText("*");
	_btnGlobeTextureToggle->onMouseClick((ActionHandler)&NewBattleState::btnGlobeTextureToggle);
	_btnGlobeTextureToggle->setVisible(false);

	std::vector<std::string> difficulty;
	difficulty.push_back(tr("STR_1_BEGINNER"));
	difficulty.push_back(tr("STR_2_EXPERIENCED"));
	difficulty.push_back(tr("STR_3_VETERAN"));
	difficulty.push_back(tr("STR_4_GENIUS"));
	difficulty.push_back(tr("STR_5_SUPERHUMAN"));
	_cbxDifficulty->setOptions(difficulty);

	_slrAlienTech->setRange(0, _game->getMod()->getAlienItemLevels().size()-1);
	if (_game->getMod()->getAlienItemLevels().size() <= 1)
	{
		_slrAlienTech->setVisible(false);
		_txtAlienTech->setVisible(false);
	}

	_btnEquip->setText(tr("STR_EQUIP_CRAFT"));
	_btnEquip->onMouseClick((ActionHandler)&NewBattleState::btnEquipClick);

	_btnRandom->setText(tr("STR_RANDOMIZE"));
	_btnRandom->onMouseClick((ActionHandler)&NewBattleState::btnRandomClick);

	_btnOk->setText(tr("STR_OK"));
	_btnOk->onMouseClick((ActionHandler)&NewBattleState::btnOkClick);
	_btnOk->onKeyboardPress((ActionHandler)&NewBattleState::btnOkClick, Options::keyOk);

	// coop
	_btnCoop->setText("COOP");
	_btnCoop->onMouseClick((ActionHandler)&NewBattleState::btnCoopClick);

	// hotseat: local pass-and-play (Player 1 = X-Com, Player 2 = aliens on the
	// same machine). This toggle only arms the mode; the existing OK button
	// launches the battle with the flag honored. While hotseat is armed the
	// COOP button is swapped for the reaction-fire toggle.
	_btnHotseat->setText("HOTSEAT");
	_btnHotseat->setPressed(_game->getCoopMod()->_isHotseatActive);
	_btnHotseat->onMouseClick((ActionHandler)&NewBattleState::btnHotseatClick);

	_btnReady->setText(tr("STR_COOP_LOBBY_READY"));
	_btnReady->onMousePress((ActionHandler)&NewBattleState::btnReadyPress);
	_btnReady->setVisible(false);

	_btnHotseatReactionFire->setText("REACT FIRE");
	_btnHotseatReactionFire->setPressed(connectionTCP::_isHotseatReactionFireEnabled);
	_btnHotseatReactionFire->onMouseClick((ActionHandler)&NewBattleState::btnHotseatReactionFireClick);
	_btnHotseatReactionFire->setVisible(_game->getCoopMod()->_isHotseatActive);
	_btnCoop->setVisible(!_game->getCoopMod()->_isHotseatActive);

	_btnCancel->setText(tr("STR_CANCEL"));
	_btnCancel->onMouseClick((ActionHandler)&NewBattleState::btnCancelClick);
	_btnCancel->onKeyboardPress((ActionHandler)&NewBattleState::btnCancelClick, Options::keyCancel);

	load();

	// -------------------------------

	bool showExtraButtons = _missionTypes.size() > TFTD_DEPLOYMENTS;
	if (!showExtraButtons)
	{
		_cbxTerrain->setX(_txtTerrain->getX());
		_cbxAlienRace->setX(_txtAlienRace->getX());
	}

	_btnMission->setText("...");
	_btnMission->onMouseClick((ActionHandler)&NewBattleState::btnMissionChange);
	_btnMission->onMouseClick((ActionHandler)&NewBattleState::btnMissionChange, SDL_BUTTON_RIGHT);
	_btnMission->setVisible(showExtraButtons);

	_btnTerrain->setText("...");
	_btnTerrain->onMouseClick((ActionHandler)&NewBattleState::btnTerrainChange);
	_btnTerrain->onMouseClick((ActionHandler)&NewBattleState::btnTerrainChange, SDL_BUTTON_RIGHT);
	_btnTerrain->setVisible(showExtraButtons);

	_btnAlienRace->setText("...");
	_btnAlienRace->onMouseClick((ActionHandler)&NewBattleState::btnAlienRaceChange);
	_btnAlienRace->onMouseClick((ActionHandler)&NewBattleState::btnAlienRaceChange, SDL_BUTTON_RIGHT);
	_btnAlienRace->setVisible(showExtraButtons);

	_lstSelect->setColumns(1, 280);
	_lstSelect->setBackground(_window);
	_lstSelect->setAlign(ALIGN_CENTER);
	_lstSelect->setMargin(8);
	_lstSelect->setSelectable(true);
	_lstSelect->onMouseClick((ActionHandler)&NewBattleState::lstSelectClick);
	_lstSelect->onMouseClick((ActionHandler)&NewBattleState::lstSelectClick, SDL_BUTTON_RIGHT);
	_lstSelect->onMouseClick((ActionHandler)&NewBattleState::lstSelectClick, SDL_BUTTON_MIDDLE);
	_lstSelect->setVisible(false);

	_btnQuickSearch->setText(""); // redraw
	_btnQuickSearch->onEnter((ActionHandler)&NewBattleState::btnQuickSearchApply);
	_btnQuickSearch->setVisible(false);

	_btnCancel->onKeyboardRelease((ActionHandler)&NewBattleState::btnQuickSearchToggle, Options::keyToggleQuickSearch);

	// coop
	connectionTCP::_coopCampaign = false;

}

/**
 *
 */
NewBattleState::~NewBattleState()
{

}

/**
 * Handle key shortcuts.
 * @param action Pointer to an action.
 */
void NewBattleState::handle(Action* action)
{
	State::handle(action);

	if (action->getDetails()->type == SDL_KEYDOWN)
	{
		// F11 - show/hide "UFO crashed" toggle button
		if (action->getDetails()->key.keysym.sym == SDLK_F11)
		{
			_btnUfoLanded->setVisible(!_btnUfoLanded->getVisible());
			_txtTitle->setAlign(_btnUfoLanded->getVisible() ? ALIGN_LEFT : ALIGN_CENTER);
		}
	}
}

/**
 * Resets the menu music and savegame
 * when coming back from the battlescape.
 */
void NewBattleState::init()
{
	State::init();

	if (_craft == 0)
	{
		load();
	}

	if (isCustomBattleCraftLocked())
	{
		enforceLockedCraftSelection();
		_btnRandom->setVisible(false);
	}
	else if (_surfaceBackup.empty())
	{
		// A Custom Battle craft lock is session-scoped. When the connection is
		// torn down, CoopSession::onClientDrop clears it and the Battle Generator
		// must restore its normal craft-changing controls.
		_btnRandom->setVisible(true);
	}

	// coop
	if (_game->getCoopMod()->getCoopStatic() == true)
	{

		if (_game->getCoopMod()->getHost() == true)
		{

			Json::Value root;

			root["state"] = "craft_list";
			root["selected_craft_id"] = Json::UInt(_cbxCraft->getSelected());

			_game->getCoopMod()->sendTCPPacketData(root.toStyledString());


		}

	}

	// keep the hotseat controls in sync with the mode on (re)entry
	_btnHotseat->setPressed(_game->getCoopMod()->_isHotseatActive);
	_btnHotseatReactionFire->setPressed(connectionTCP::_isHotseatReactionFireEnabled);
	_btnHotseatReactionFire->setVisible(_game->getCoopMod()->_isHotseatActive);
	_btnCoop->setVisible(!_game->getCoopMod()->_isHotseatActive);

	save();

}

/**
 * A host with a player in its lobby gets READY in the place of HOTSEAT.
 */
void NewBattleState::think()
{
	State::think();
	if (!_surfaceBackup.empty())
		return; // a list covers the screen

	const bool shown = _game->getCoopMod()->getCoopStatic() && _game->getCoopMod()->getServerOwner()
		&& connectionTCP::session.clientInLobby && CoopLobby::beforeStart(_game);
	if (_btnReady->getVisible() != shown)
	{
		_btnReady->setVisible(shown);
		_btnHotseat->setVisible(!shown);
	}
	const bool ready = CoopLobby::ready(CoopPlayers::mySeat());
	if (_btnReady->getPressed() != ready)
		_btnReady->setPressed(ready);
}

void NewBattleState::btnReadyPress(Action *)
{
	CoopLobby::press(_game, _btnReady->getPressed());
}

std::string NewBattleState::settingsKey() const
{
	std::string key;
	for (const ComboBox *box : { _cbxMission, _cbxCraft, _cbxTerrain, _cbxAlienRace, _cbxDifficulty })
		key += std::to_string(box->getSelected()) + " ";
	for (const Slider *slider : { _slrDarkness, _slrAlienTech, _slrDepth })
		key += std::to_string(slider->getValue()) + " ";
	return key + (_globeTextureVisible ? std::to_string(_selectedGlobeTexture) : "-")
		+ (_btnUfoLanded->getVisible() ? (_btnUfoLanded->getPressed() ? " landed" : " crashed") : "");
}

/**
 * Loads new battle data from a YAML file.
 * @param filename YAML filename.
 */
void NewBattleState::load(const std::string &filename)
{
	std::string s = Options::getMasterUserFolder() + filename + ".cfg";
	if (!CrossPlatform::fileExists(s))
	{
		initSave();
	}
	else
	{
		try
		{
			YAML::YamlRootNodeReader cfgReader(s);
			_cbxMission->setSelected(std::min(cfgReader["mission"].readVal<size_t>(0), _missionTypes.size() - 1));
			cbxMissionChange(0);
			_cbxCraft->setSelected(std::min(cfgReader["craft"].readVal<size_t>(0), _crafts.size() - 1));
			_slrDarkness->setValue(cfgReader["darkness"].readVal<size_t>(0));
			_cbxTerrain->setSelected(std::min(cfgReader["terrain"].readVal<size_t>(0), _terrainTypes.size() - 1));
			cbxTerrainChange(0);
			{
				_selectedGlobeTexture = std::min(cfgReader["globeTexture"].readVal<size_t>(0), _globeTextures.size() - 1);
				_btnGlobeTexture->setText(tr(_globeTextures[_selectedGlobeTexture]));
			}
			_cbxAlienRace->setSelected(std::min(cfgReader["alienRace"].readVal<size_t>(0), _alienRaces.size() - 1));
			_cbxDifficulty->setSelected(cfgReader["difficulty"].readVal<size_t>(0));
			_slrAlienTech->setValue(cfgReader["alienTech"].readVal<size_t>(0));

			if (cfgReader["base"])
			{
				const Mod *mod = _game->getMod();
				SavedGame *save = new SavedGame();

				Base *base = new Base(mod);
				base->load(cfgReader["base"], save, false);
				save->getBases()->push_back(base);

				// Add research
				save->makeAllResearchDiscovered(mod);

				// Generate items
				base->getStorageItems()->clear();
				for (auto& itemType : mod->getItemsList())
				{
					RuleItem *rule = _game->getMod()->getItem(itemType);
					if (rule->getBattleType() != BT_CORPSE && rule->isRecoverable())
					{
						base->getStorageItems()->addItem(rule, 1);
					}
				}

				// Fix invalid contents
				if (base->getCrafts()->empty())
				{
					std::string craftType = _crafts[_cbxCraft->getSelected()];
					_craft = new Craft(_game->getMod()->getCraft(craftType), base, save->getId(craftType));
					base->getCrafts()->push_back(_craft);
				}
				else
				{
					_craft = base->getCrafts()->front();
				}

				_game->setSavedGame(save);
			}
			else
			{
				initSave();
			}
		}
		catch (YAML::Exception &e)
		{
			Log(LOG_WARNING) << e.what();
			initSave();
		}
	}

	YAML::YamlRootNodeReader starterBaseReader(_game->getMod()->getDefaultStartingBase(), "(starting base template)");
	if (const auto& globalTemplates = starterBaseReader["globalTemplates"])
	{
		_game->getSavedGame()->loadTemplates(globalTemplates, _game->getMod());
	}
	if (const auto& ufopediaRuleStatus = starterBaseReader["ufopediaRuleStatus"])
	{
		_game->getSavedGame()->loadUfopediaRuleStatus(ufopediaRuleStatus);
	}

}

/**
 * Saves new battle data to a YAML file.
 * @param filename YAML filename.
 */
void NewBattleState::save(const std::string &filename)
{
	YAML::YamlRootNodeWriter writer;
	writer.setAsMap();
	writer.write("mission", _cbxMission->getSelected());
	writer.write("craft", _cbxCraft->getSelected());
	writer.write("darkness", _slrDarkness->getValue());
	writer.write("terrain", _cbxTerrain->getSelected());
	writer.write("globeTexture", _selectedGlobeTexture);
	writer.write("alienRace", _cbxAlienRace->getSelected());
	writer.write("difficulty", _cbxDifficulty->getSelected());
	writer.write("alienTech", _slrAlienTech->getValue());
	_game->getSavedGame()->getBases()->front()->save(writer["base"]);

	std::string filepath = Options::getMasterUserFolder() + filename + ".cfg";
	if (!CrossPlatform::writeFile(filepath, writer.emit().yaml))
	{
		Log(LOG_WARNING) << "Failed to save " << filepath;
		return;
	}
}

/**
 * Initializes a new savegame with
 * everything available.
 */
void NewBattleState::initSave()
{
	const Mod *mod = _game->getMod();
	SavedGame *save = new SavedGame();
	Base *base = new Base(mod);
	YAML::YamlRootNodeReader startingBaseReader(_game->getMod()->getDefaultStartingBase(), "(starting base template)");
	base->load(startingBaseReader, save, true, true);
	save->getBases()->push_back(base);

	// Kill everything we don't want in this base
	for (auto* soldier : *base->getSoldiers())
	{
		delete soldier;
	}
	base->getSoldiers()->clear();
	for (auto* xcraft : *base->getCrafts())
	{
		delete xcraft;
	}
	base->getCrafts()->clear();
	base->getStorageItems()->clear();

	_craft = new Craft(mod->getCraft(_crafts[_cbxCraft->getSelected()]), base, 1);
	base->getCrafts()->push_back(_craft);

	// Generate soldiers
	bool psiStrengthEval = (Options::psiStrengthEval && save->isResearched(mod->getPsiRequirements()));
	for (int i = 0; i < 30; ++i)
	{
		int randomType = RNG::generate(0, mod->getSoldiersList().size() - 1);
		RuleSoldier* ruleSoldier = mod->getSoldier(mod->getSoldiersList().at(randomType), true);
		int nationality = save->selectSoldierNationalityByLocation(mod, ruleSoldier, nullptr); // -1
		Soldier *soldier = mod->genSoldier(save, ruleSoldier, nationality);

		for (int n = 0; n < 5; ++n)
		{
			if (RNG::percent(70))
				continue;
			soldier->promoteRank();

			UnitStats* stats = soldier->getCurrentStatsEditable();
			stats->tu			+= RNG::generate(0, 5);
			stats->stamina		+= RNG::generate(0, 5);
			stats->health		+= RNG::generate(0, 5);
			stats->bravery		+= RNG::generate(0, 5);
			stats->reactions	+= RNG::generate(0, 5);
			stats->firing		+= RNG::generate(0, 5);
			stats->throwing		+= RNG::generate(0, 5);
			stats->strength		+= RNG::generate(0, 5);
			stats->mana			+= RNG::generate(0, 5);
			stats->psiStrength	+= RNG::generate(0, 5);
			stats->melee		+= RNG::generate(0, 5);
			stats->psiSkill		+= RNG::generate(0, 20);
		}
		UnitStats* stats = soldier->getCurrentStatsEditable();
		stats->bravery = (int)ceil(stats->bravery / 10.0) * 10; // keep it a multiple of 10

		// update again, could have been changed since soldier creation
		soldier->calcStatString(mod->getStatStrings(), psiStrengthEval);

		base->getSoldiers()->push_back(soldier);

		int space = _craft->getSpaceAvailable();
		if (_craft->validateAddingSoldier(space, soldier) == CPE_None)
		{
			soldier->setCraft(_craft);
		}
	}

	// Generate items
	for (auto& itemType : mod->getItemsList())
	{
		const RuleItem *rule = _game->getMod()->getItem(itemType);
		if (rule->getBattleType() != BT_CORPSE && rule->isRecoverable())
		{
			int howMany = rule->getBattleType() == BT_AMMO ? 2 : 1;
			base->getStorageItems()->addItem(rule, howMany);
			if (rule->getBattleType() != BT_NONE && rule->isInventoryItem())
			{
				_craft->getItems()->addItem(rule, howMany);
			}
		}
	}

	// Add research
	save->makeAllResearchDiscovered(mod);

	_game->setSavedGame(save);
	cbxMissionChange(0);
}

/**
 * Starts the battle.
 * @param action Pointer to an action.
 */
void NewBattleState::btnOkClick(Action *)
{

	if (_missionTypes[_cbxMission->getSelected()] != "STR_BASE_DEFENSE" && _craft->getNumTotalUnits() == 0)
	{
		return;
	}

	// coop
	if (_game->getCoopMod()->getChatMenu())
	{

		if (_game->getCoopMod()->getChatMenu()->isActive() == true)
		{
			return;
		}

	}

	// Everybody in the lobby has to press READY first, the host here or in the lobby.
	if (_btnReady->getVisible() && !CoopLobby::everybodyReady(_game))
	{
		_game->pushState(new CoopState(COOP_DLG_NOT_READY));
		return;
	}

	// Classic/SHARED skirmish co-op runs the SAME vanilla generation as SP
	// below and hands the result to CoopHandshake::offerBattle() (the
	// battle-start handshake). The legacy PvP/PvE2 changeHost4 handoff and
	// BriefingState::setupCoop() dispatch stay quarantined. This guard is
	// false on every SP click, so the SP battle-generation path below is
	// byte-for-byte untouched.
	const bool coopSkirmish = _game->getCoopMod()->getCoopStatic() == true;

	if (_craft)
	{
		// just in case somebody manually edited battle.cfg
		_craft->resetCustomDeployment();
	}
	save();

	SavedBattleGame *bgame = new SavedBattleGame(_game->getMod(), _game->getLanguage());
	_game->getSavedGame()->setBattleGame(bgame);
	bgame->setMissionType(_missionTypes[_cbxMission->getSelected()]);
	BattlescapeGenerator bgen = BattlescapeGenerator(_game);
	Base *base = 0;

	bgen.setTerrain(_game->getMod()->getTerrain(_terrainTypes[_cbxTerrain->getSelected()]));

	if (_globeTextureVisible)
	{
		int textureId = _globeTextureIDs[_selectedGlobeTexture];
		auto* globeTexture = _game->getMod()->getGlobe()->getTexture(textureId);
		bgen.setWorldTexture(nullptr, globeTexture);
	}

	// base defense
	if (_missionTypes[_cbxMission->getSelected()] == "STR_BASE_DEFENSE")
	{
		base = _craft->getBase();
		bgen.setBase(base);
		_craft = 0;
	}
	// alien base
	else if (_game->getMod()->getDeployment(bgame->getMissionType())->isAlienBase())
	{
		AlienBase *b = new AlienBase(_game->getMod()->getDeployment(bgame->getMissionType()), -1);
		b->setId(1);
		b->setAlienRace(_alienRaces[_cbxAlienRace->getSelected()]);
		_craft->setDestination(b);
		bgen.setAlienBase(b);
		_game->getSavedGame()->getAlienBases()->push_back(b);
	}
	// ufo assault
	else if (_craft && _game->getMod()->getUfo(_missionTypes[_cbxMission->getSelected()]))
	{
		Ufo *u = new Ufo(_game->getMod()->getUfo(_missionTypes[_cbxMission->getSelected()]), 1);
		u->setId(1);
		_craft->setDestination(u);
		bgen.setUfo(u);
		// either ground assault or ufo crash
		bool ufoLanded = _btnUfoLanded->getVisible() ? _btnUfoLanded->getPressed() : RNG::generate(0, 1) == 1;
		if (ufoLanded)
		{
			u->setStatus(Ufo::LANDED);
			bgame->setMissionType("STR_UFO_GROUND_ASSAULT");
		}
		else
		{
			u->setStatus(Ufo::CRASHED);
			bgame->setMissionType("STR_UFO_CRASH_RECOVERY");
		}
		_game->getSavedGame()->getUfos()->push_back(u);
	}
	// mission site
	else
	{
		const AlienDeployment *deployment = _game->getMod()->getDeployment(bgame->getMissionType());
		const RuleAlienMission *mission = _game->getMod()->getAlienMission(_game->getMod()->getAlienMissionList().front()); // doesn't matter
		MissionSite *m = new MissionSite(mission, deployment, nullptr);
		m->setId(1);
		m->setAlienRace(_alienRaces[_cbxAlienRace->getSelected()]);
		_craft->setDestination(m);
		bgen.setMissionSite(m);
		_game->getSavedGame()->getMissionSites()->push_back(m);
	}

	if (_craft)
	{
		_craft->setSpeed(0);
		bgen.setCraft(_craft);
	}

	_game->getSavedGame()->setDifficulty((GameDifficulty)_cbxDifficulty->getSelected());

	bgen.setWorldShade(_slrDarkness->getValue());
	bgen.setAlienRace(_alienRaces[_cbxAlienRace->getSelected()]);
	bgen.setAlienItemlevel(_slrAlienTech->getValue());
	bgame->setDepth(_slrDepth->getValue());

	// coop: the squads the clients chose in their own EQUIP CRAFT join the host's craft (or base) before generation,
	// seated for their players (after save(), so the host's battle.cfg never keeps them)
	if (coopSkirmish)
		coopMergeCustomBattleSquads(_game, _craft, _craft ? _craft->getBase() : base);

	bgen.run();

	_game->popState();
	_game->popState();

	// offerBattle() is a pure network side effect - it never
	// touches the state stack (see CoopHandshake.h's top doc comment for why
	// a first attempt that deferred this push crashed Game::run() with an
	// empty state stack). BriefingState is pushed exactly like vanilla SP,
	// unconditionally; a refused/corrupt handshake unwinds it via
	// coopUnwindToSafeState() instead (connectionTCP.cpp).
	if (coopSkirmish)
	{
		// Mint the two BriefingState display labels and
		// resolve this battle's deployment BEFORE offerBattle() snapshots the blob
		// and builds the offer - the ORDERING TRAP in CoopHandshake.h. One of FOUR identical
		// call sites; no-op off the coop host.
		CoopHandshake::mintMissionLabels(_game, _craft, base);
		CoopHandshake::offerBattle(_game, connectionTCP::_coopGamemode);
	}
	_game->pushState(new BriefingState(_craft, base));

	_craft = 0;

}

void NewBattleState::btnCoopClick(Action *action)
{
	_game->getCoopMod()->createCoopMenu();
}

/**
 * Arms/disarms local hotseat mode. Launching still happens via the OK button.
 * @param action Pointer to an action.
 */
void NewBattleState::btnHotseatClick(Action *)
{
	bool on = _btnHotseat->getPressed();
	_game->getCoopMod()->_isHotseatActive = on;

	// Local hotseat and networked co-op can't run together; while hotseat is
	// armed, swap the (now-irrelevant) COOP button for the reaction-fire toggle.
	_btnCoop->setVisible(!on);
	_btnHotseatReactionFire->setVisible(on);
}

/**
 * Toggles whether reaction fire is allowed during a hotseat battle.
 * @param action Pointer to an action.
 */
void NewBattleState::btnHotseatReactionFireClick(Action *)
{
	connectionTCP::_isHotseatReactionFireEnabled = _btnHotseatReactionFire->getPressed();
}

/**
 * Test hook: arm/disarm hotseat by driving the real toggle handler, so the
 * harness exercises the same code path a player's click would.
 */
void NewBattleState::harnessSetHotseat(bool on)
{
	_btnHotseat->setPressed(on);
	btnHotseatClick(nullptr);
}

/**
 * Stamp the first
 * soldier assigned to the currently selected craft with a coop seat, before
 * OK generates the battle. See this method's own header doc comment for why
 * a plain classic skirmish otherwise leaves the harness with no non-host-
 * owned unit to drive a client-intent repro against.
 *
 * @a index (default 0: the first soldier)
 * selects the Nth soldier assigned to the craft instead of always the first,
 * so a second call with a different index can stamp a SECOND, DIFFERENT
 * soldier to the same seat - needed by repro_atom_kneel.py's burst/drain
 * proof, which drives two real client-owned units through a mixed turn+
 * kneel burst (a live host-side "busy" admission race was ATTEMPTED with
 * this same two-unit setup but could not be made to land - see that repro's
 * own run_burst_drain_proof() doc comment for the diagnostic finding).
 */
int NewBattleState::harnessSeatOneSoldier(int seat, int index)
{
	if (!_craft)
	{
		return -1;
	}
	int seen = 0;
	for (auto* soldier : *_craft->getBase()->getSoldiers())
	{
		if (soldier->getCraft() == _craft)
		{
			if (seen++ < index)
			{
				continue;
			}
			soldier->setCoop(seat);
			return soldier->getId();
		}
	}
	return -1;
}

/**
 * See this method's
 * declaration for why the door atom's fixture needs it. Drives the SAME two
 * calls the combo box's own change handler does - setSelected() then
 * cbxMissionChange(), which is what rebuilds _terrainTypes and re-selects a
 * terrain (this file, :1089-1105) - so the state left behind is exactly the
 * state a player clicking that row would have produced. Test-only.
 */
bool NewBattleState::harnessSelectMission(const std::string& type)
{
	for (size_t i = 0; i < _missionTypes.size(); ++i)
	{
		if (_missionTypes[i] == type)
		{
			_cbxMission->setSelected(i);
			cbxMissionChange(nullptr);
			return true;
		}
	}
	return false;
}

/**
 * See this method's declaration for why the Lightning-
 * contact fixtures need it. Drives the SAME two calls the combo box's own
 * change handler does - setSelected() then cbxCraftChange(), which re-seats
 * the soldiers and, in coop, sends the existing craft_list/selected_craft_id
 * message (this file, :1146-1154) - so the state left behind is exactly the
 * state a player clicking that row would have produced. Test-only.
 */
bool NewBattleState::harnessSelectCraft(const std::string& type)
{
	for (size_t i = 0; i < _crafts.size(); ++i)
	{
		if (_crafts[i] == type)
		{
			_cbxCraft->setSelected(i);
			cbxCraftChange(nullptr);
			return true;
		}
	}
	return false;
}

/**
 * See this method's declaration for why the Lightning-
 * contact fixtures need it. No change handler exists for this combo - the
 * race is read at generation - so this only moves the selection. Call after
 * harnessSelectMission(), which is what rebuilds _alienRaces for the current
 * mission. Test-only.
 */
bool NewBattleState::harnessSelectAlienRace(const std::string& race)
{
	for (size_t i = 0; i < _alienRaces.size(); ++i)
	{
		if (_alienRaces[i] == race)
		{
			_cbxAlienRace->setSelected(i);
			return true;
		}
	}
	return false;
}

/**
 * Returns to the previous screen.
 * @param action Pointer to an action.
 */
void NewBattleState::btnCancelClick(Action *)
{
	if (!_surfaceBackup.empty())
	{
		cleanup();
		return;
	}

	save();
	// hotseat is a per-skirmish choice; don't let an armed toggle bleed into a
	// campaign battle launched later.
	_game->getCoopMod()->_isHotseatActive = false;
	_game->setSavedGame(0);
	_game->popState();
}

/**
 * Randomize the state
 * @param action Pointer to an action.
 */
void NewBattleState::btnRandomClick(Action *)
{
	// Randomize rebuilds the entire generated base and may choose another craft.
	// Once equipment preparation begins, preserve that craft and its loadout.
	if (isCustomBattleCraftLocked())
	{
		return;
	}

	initSave();

	_cbxMission->setSelected(RNG::generate(0, _missionTypes.size()-1));
	cbxMissionChange(0);
	_cbxCraft->setSelected(RNG::generate(0, _crafts.size() - 1));
	cbxCraftChange(0);
	_slrDarkness->setValue(RNG::generate(0, 15));
	_cbxTerrain->setSelected(RNG::generate(0, _terrainTypes.size() - 1));
	cbxTerrainChange(0);
	_cbxAlienRace->setSelected(RNG::generate(0, _alienRaces.size()-1));
	_cbxDifficulty->setSelected(RNG::generate(0, 4));
	_slrAlienTech->setValue(RNG::generate(0, _game->getMod()->getAlienItemLevels().size()-1));
}

/**
 * Shows the Craft Info screen.
 * @param action Pointer to an action.
 */
void NewBattleState::btnEquipClick(Action *)
{
	// In a hosted Custom Battle, the first EQUIP CRAFT click is a one-way
	// transition: the host confirms the currently selected craft, the craft id is
	// broadcast to clients, and only then may either side edit its equipment.
	if (_game->getCoopMod()->getCoopStatic()
		&& _game->getCoopMod()->getServerOwner()
		&& connectionTCP::session.lobbyMode == 0
		&& !isCustomBattleCraftLocked())
	{
		_game->pushState(new CoopState(COOP_DLG_CONFIRM_EQUIP_CRAFT));
		return;
	}

	openEquipCraftScreen();
}

void NewBattleState::confirmEquipCraftLock()
{
	if (!_game->getCoopMod()->lockCustomBattleCraft(_cbxCraft->getSelected()))
	{
		return;
	}

	enforceLockedCraftSelection();
	_btnRandom->setVisible(false);
	openEquipCraftScreen();
}

bool NewBattleState::isCustomBattleCraftLocked() const
{
	return _game->getCoopMod()->getCoopStatic()
		&& connectionTCP::session.lobbyMode == 0
		&& _game->getCoopMod()->isCustomBattleCraftLocked();
}

void NewBattleState::enforceLockedCraftSelection()
{
	const int lockedCraftId = _game->getCoopMod()->getLockedCustomBattleCraftId();
	if (lockedCraftId < 0 || static_cast<std::size_t>(lockedCraftId) >= _crafts.size())
	{
		return;
	}

	const std::size_t locked = static_cast<std::size_t>(lockedCraftId);
	_game->getCoopMod()->_coop_selected_craft_id = locked;
	if (_cbxCraft->getSelected() != locked)
	{
		_cbxCraft->setSelected(locked);
	}

	if (_craft)
	{
		_craft->changeRules(_game->getMod()->getCraft(_crafts[locked]));
	}
}

void NewBattleState::openEquipCraftScreen()
{

	// coop
	if (_game->getCoopMod()->getCoopStatic() == true)
	{
		// a player who goes back to the crew is not ready any more
		CoopLobby::press(_game, false);

		// a Custom Battle client choosing its squad: from now on its craft's crew goes to the host (sendCustomBattleSquad)
		if (!_game->getCoopMod()->getServerOwner() && connectionTCP::session.lobbyMode == 0)
			connectionTCP::session.customBattleSquadChosen = true;

		RuleCraft* temp_craft = _game->getMod()->getCraft(_crafts[_game->getCoopMod()->_coop_selected_craft_id]);

		_craft->changeRules(temp_craft);

		_cbxCraft->setSelected(_game->getCoopMod()->_coop_selected_craft_id);

		int count = 0;
		Craft* tmpCraft = new Craft(_craft->getRules(), _craft->getBase(), 0);

		// temporarily re-assign all soldiers to a dummy craft
		for (auto* soldier : *_craft->getBase()->getSoldiers())
		{
			if (soldier->getCraft() == _craft)
			{
				soldier->setCraft(tmpCraft);
				count++;
			}
		}
		// try assigning all soldiers back while validating constraints
		for (auto* soldier : *_craft->getBase()->getSoldiers())
		{
			if (count <= 0)
			{
				break;
			}
			if (soldier->getCraft() == tmpCraft)
			{
				count--;
				int space = _craft->getSpaceAvailable();
				if (_craft->validateAddingSoldier(space, soldier) == CPE_None)
				{
					soldier->setCraft(_craft);
				}
				else
				{
					soldier->setCraft(0);
				}
			}
		}
		delete tmpCraft;

	}

	_game->pushState(new CraftInfoState(_game->getSavedGame()->getBases()->front(), 0));
}

/**
 * Updates Map Options based on the
 * current Mission type.
 * @param action Pointer to an action.
 */
void NewBattleState::cbxMissionChange(Action *)
{
	AlienDeployment *ruleDeploy = _game->getMod()->getDeployment(_missionTypes[_cbxMission->getSelected()]);
	std::set<std::string> terrains;

	// Get terrains associated with this mission
	std::vector<std::string> deployTerrains, globeTerrains;
	deployTerrains = ruleDeploy->getTerrains();
	if (deployTerrains.empty())
	{
		globeTerrains = _game->getMod()->getGlobe()->getTerrains("");
	}
	else
	{
		globeTerrains = _game->getMod()->getGlobe()->getTerrains(ruleDeploy->getType());
	}
	for (const auto& terrain : deployTerrains)
	{
		terrains.insert(terrain);
	}
	for (const auto& terrain : globeTerrains)
	{
		terrains.insert(terrain);
	}
	_terrainTypes.clear();
	std::vector<std::string> terrainStrings;
	for (const auto& terrain : terrains)
	{
		_terrainTypes.push_back(terrain);
		terrainStrings.push_back("MAP_" + terrain);
	}

	// Hide controls that don't apply to mission
	_txtDarkness->setVisible(ruleDeploy->getShade() == -1);
	_slrDarkness->setVisible(ruleDeploy->getShade() == -1);
	_txtTerrain->setVisible(_terrainTypes.size() > 1);
	_cbxTerrain->setVisible(_terrainTypes.size() > 1);
	_cbxTerrain->setOptions(terrainStrings, true);
	_cbxTerrain->setSelected(0);
	_btnTerrain->setVisible(_missionTypes.size() > TFTD_DEPLOYMENTS && _terrainTypes.size() > 1);
	cbxTerrainChange(0);
}

/**
 * Updates craft accordingly.
 * @param action Pointer to an action.
 */
void NewBattleState::cbxCraftChange(Action *)
{

	// The host's confirmation freezes the craft id for the rest of this Custom
	// Battle session. A dropdown selection made after that is immediately
	// restored and is never sent to the client.
	if (isCustomBattleCraftLocked())
	{
		enforceLockedCraftSelection();
		return;
	}

	// coop
	if (_game->getCoopMod()->getCoopStatic() == true)
	{

		Json::Value root;

		root["state"] = "craft_list";
		root["selected_craft_id"] = Json::UInt(_cbxCraft->getSelected());

		_game->getCoopMod()->_coop_selected_craft_id = Json::UInt(_cbxCraft->getSelected());

		_game->getCoopMod()->sendTCPPacketData(root.toStyledString());

	}

	_craft->changeRules(_game->getMod()->getCraft(_crafts[_cbxCraft->getSelected()]));

	int count = 0;
	Craft* tmpCraft = new Craft(_craft->getRules(), _craft->getBase(), 0);

	// temporarily re-assign all soldiers to a dummy craft
	for (auto* soldier : *_craft->getBase()->getSoldiers())
	{
		if (soldier->getCraft() == _craft)
		{
			soldier->setCraft(tmpCraft);
			count++;
		}
	}
	// try assigning all soldiers back while validating constraints
	for (auto* soldier : *_craft->getBase()->getSoldiers())
	{
		if (count <= 0)
		{
			break;
		}
		if (soldier->getCraft() == tmpCraft)
		{
			count--;
			int space = _craft->getSpaceAvailable();
			if (_craft->validateAddingSoldier(space, soldier) == CPE_None)
			{
				soldier->setCraft(_craft);
			}
			else
			{
				soldier->setCraft(0);
			}
		}
	}
	delete tmpCraft;

	// FIXME? HWPs can still violate the constraints (e.g. when switching from Avenger to Lightning)
}

/**
 * Updates the depth slider accordingly when terrain selection changes.
 * @param action Pointer to an action.
 */
void NewBattleState::cbxTerrainChange(Action *)
{
	AlienDeployment *ruleDeploy = _game->getMod()->getDeployment(_missionTypes[_cbxMission->getSelected()]);
	int minDepth = 0;
	int maxDepth = 0;
	if (ruleDeploy->getMaxDepth() > 0 || _game->getMod()->getTerrain(_terrainTypes.at(_cbxTerrain->getSelected()))->getMaxDepth() > 0 ||
		(!ruleDeploy->getTerrains().empty() && _game->getMod()->getTerrain(ruleDeploy->getTerrains().front())->getMaxDepth() > 0))
	{
		minDepth = 1;
		maxDepth = 3;
	}
	_depthVisible = (minDepth != maxDepth);
	_txtDepth->setVisible(_depthVisible);
	_slrDepth->setVisible(_depthVisible);
	_slrDepth->setRange(minDepth, maxDepth);
	_slrDepth->setValue(minDepth);

	{
		int found = ruleDeploy->hasTextureBasedScript(_game->getMod());
		if (found == -1)
		{
			// there is no map script on the alien deployment at all, perform the check on the terrain
			auto* ruleTerrain = _game->getMod()->getTerrain(_terrainTypes[_cbxTerrain->getSelected()]);
			found = ruleTerrain->hasTextureBasedScript(_game->getMod());
		}
		_globeTextureVisible = (found == 1);

		_txtGlobeTexture->setVisible(_globeTextureVisible);
		_btnGlobeTexture->setVisible(_globeTextureVisible);

		// if both are visible
		if (_globeTextureVisible && _depthVisible)
		{
			// hide the depth slider
			_txtDepth->setVisible(false);
			_slrDepth->setVisible(false);
			// and allow toggling between the texture selector and depth slider
			_btnGlobeTextureToggle->setVisible(true);
		}
		else
		{
			// not needed
			_btnGlobeTextureToggle->setVisible(false);
		}
	}

	// Get races "supported" by this mission
	_alienRaces = _game->getMod()->getAlienRacesList();
	int maxAlienRank = ruleDeploy->getMaxAlienRank();
	for (auto iter = _alienRaces.begin(); iter != _alienRaces.end();)
	{
		const auto& alienRace = (*iter);
		if (alienRace.find("_UNDERWATER") != std::string::npos)
		{
			iter = _alienRaces.erase(iter);
		}
		else
		{
			std::string raceName = (minDepth != maxDepth) ? alienRace + "_UNDERWATER" : alienRace;
			auto* raceRules = _game->getMod()->getAlienRace(raceName);
			if (!raceRules || maxAlienRank >= raceRules->getMembers())
			{
				// not enough members or race doesn't exist
				iter = _alienRaces.erase(iter);
			}
			else
			{
				++iter;
			}
		}
	}
	_cbxAlienRace->setOptions(_alienRaces, true);
	if (_cbxAlienRace->getSelected() >= _alienRaces.size())
	{
		_cbxAlienRace->setSelected(0);
	}
}

/**
 * Shows the advanced mission selector.
 */
void NewBattleState::btnMissionChange(Action *action)
{
	fillList(NewBattleSelectType::MISSION, _game->isRightClick(action));
}

/**
 * Shows the advanced terrain selector.
 */
void NewBattleState::btnTerrainChange(Action *action)
{
	fillList(NewBattleSelectType::TERRAIN, _game->isRightClick(action));
}

/**
 * Shows the advanced globe texture selector.
 */
void NewBattleState::btnGlobeTextureChange(Action *action)
{
	fillList(NewBattleSelectType::GLOBETEXTURE, _game->isRightClick(action));
}

/**
 * Toggles between the globe texture selector and depth slider.
 */
void NewBattleState::btnGlobeTextureToggle(Action *action)
{
	_txtDepth->setVisible(!_txtDepth->getVisible());
	_slrDepth->setVisible(!_slrDepth->getVisible());

	_txtGlobeTexture->setVisible(!_txtGlobeTexture->getVisible());
	_btnGlobeTexture->setVisible(!_btnGlobeTexture->getVisible());
}

/**
 * Shows the advanced alien race selector.
 */
void NewBattleState::btnAlienRaceChange(Action *action)
{
	fillList(NewBattleSelectType::ALIENRACE, _game->isRightClick(action));
}

/**
 * Fills the advanced selector with data.
 */
void NewBattleState::fillList(NewBattleSelectType selectType, bool isRightClick)
{
	_selectType = selectType;
	_isRightClick = isRightClick;

	bool firstRun = false;
	if (_surfaceBackup.empty())
	{
		firstRun = true;
		for (auto* surface : _surfaces)
		{
			_surfaceBackup[surface] = surface->getVisible();
			surface->setVisible(false);
		}
		_window->setVisible(true);
		_txtTitle->setVisible(true);
		_btnCancel->setVisible(true);
		_btnRandom->setVisible(false);
		_lstSelect->setVisible(true);
		_btnQuickSearch->setVisible(Options::oxceQuickSearchButton);
	}

	std::string searchString = _btnQuickSearch->getText();
	Unicode::upperCase(searchString);

	size_t counter = 0;
	auto fill = [&](const std::vector<std::string>& list, bool prefix, size_t scroll)
	{
		for (auto& m : list)
		{
			if (!searchString.empty())
			{
				std::string itemName;
				if (_isRightClick) { itemName = m; } else { itemName = tr(prefix ? "MAP_" + m : m); }
				Unicode::upperCase(itemName);
				if (itemName.find(searchString) == std::string::npos)
				{
					counter++;
					continue;
				}
			}
			_filtered.push_back(counter);
			counter++;
			_lstSelect->addRow(1, _isRightClick ? m.c_str() : tr(prefix ? "MAP_" + m : m).c_str());
		}
		if (firstRun && _lstSelect->isScrollbarVisible()) _lstSelect->scrollTo(scroll);
	};

	_filtered.clear();
	_lstSelect->clearList();
	if (_selectType == NewBattleSelectType::MISSION)
	{
		fill(_missionTypes, false, _cbxMission->getSelected());
	}
	else if (_selectType == NewBattleSelectType::TERRAIN)
	{
		fill(_terrainTypes, true, _cbxTerrain->getSelected());
	}
	else if (_selectType == NewBattleSelectType::GLOBETEXTURE)
	{
		fill(_globeTextures, false, _selectedGlobeTexture);
	}
	else if (_selectType == NewBattleSelectType::ALIENRACE)
	{
		fill(_alienRaces, false, _cbxAlienRace->getSelected());
	}
}

/**
 * L-click: Selects an item from the advanced selector and closes the selector.
 * R-click: Displays the code of the selected item.
 * M-click: Displays the translation of the selected item.
 */
void NewBattleState::lstSelectClick(Action *action)
{
	auto selected = _lstSelect->getSelectedRow();

	// quick toggle
	if (_game->isRightClick(action) || _game->isMiddleClick(action))
	{
		auto& list =
			(_selectType == NewBattleSelectType::MISSION ? _missionTypes :
			(_selectType == NewBattleSelectType::TERRAIN ? _terrainTypes :
			(_selectType == NewBattleSelectType::GLOBETEXTURE ? _globeTextures : _alienRaces)));
		std::string s = list[_filtered[selected]];
		if (_game->isMiddleClick(action))
		{
			s = tr((_selectType == NewBattleSelectType::TERRAIN) ? "MAP_" + s : s);
		}
		_lstSelect->setCellText(selected, 0, s.c_str());
		return;
	}

	// restore the GUI
	cleanup();

	// select the new value
	if (_selectType == NewBattleSelectType::MISSION)
	{
		_cbxMission->setSelected(_filtered[selected]);
		cbxMissionChange(0);
	}
	else if (_selectType == NewBattleSelectType::TERRAIN)
	{
		_cbxTerrain->setSelected(_filtered[selected]);
		cbxTerrainChange(0);
	}
	else if (_selectType == NewBattleSelectType::GLOBETEXTURE)
	{
		_selectedGlobeTexture = _filtered[selected];
		_btnGlobeTexture->setText(tr(_globeTextures[_selectedGlobeTexture]));
	}
	else if (_selectType == NewBattleSelectType::ALIENRACE)
	{
		_cbxAlienRace->setSelected(_filtered[selected]);
	}
}

/**
 * Restores the GUI after closing the advanced selector.
 */
void NewBattleState::cleanup()
{
	_btnQuickSearch->setText("");
	_btnQuickSearch->setVisible(false);

	for (auto& surfacePair : _surfaceBackup)
	{
		surfacePair.first->setVisible(surfacePair.second);
	}
	_surfaceBackup.clear();
}

/**
 * Quick search toggle.
 * @param action Pointer to an action.
 */
void NewBattleState::btnQuickSearchToggle(Action *action)
{
	if (_surfaceBackup.empty())
	{
		return;
	}

	if (_btnQuickSearch->getVisible())
	{
		_btnQuickSearch->setText("");
		_btnQuickSearch->setVisible(false);
		btnQuickSearchApply(action);
	}
	else
	{
		_btnQuickSearch->setVisible(true);
		_btnQuickSearch->setFocus(true);
	}
}

/**
 * Quick search.
 * @param action Pointer to an action.
 */
void NewBattleState::btnQuickSearchApply(Action *)
{
	fillList(_selectType, _isRightClick);
}

// coop pve
void NewBattleState::startCoopMission()
{
	// Legacy skirmish coop battle-start choreography. Quarantined: there is no
	// BriefingState::setupCoop() to drive. btnOkClick's coop branch already popups and
	// returns before setting up the callback target this drives from, so this body
	// is defense in depth for any caller that still reaches it.
	_game->pushState(new CoopState(COOP_DLG_BATTLE_UNAVAILABLE));

	_craft = 0;




}

}
