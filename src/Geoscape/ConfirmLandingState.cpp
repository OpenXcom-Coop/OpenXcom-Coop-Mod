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
#include "CraftErrorState.h"
#include "ConfirmLandingState.h"
#include "GeoscapeState.h"
#include <sstream>
#include "../Engine/Game.h"
#include "../Engine/LocalizedText.h"
#include "../Interface/Window.h"
#include "../Interface/Text.h"
#include "../Interface/TextButton.h"
#include "../Engine/SurfaceSet.h"
#include "../Savegame/SavedBattleGame.h"
#include "../Savegame/SavedGame.h"
#include "../Savegame/Craft.h"
#include "../Savegame/Target.h"
#include "../Savegame/Ufo.h"
#include "../Savegame/AlienMission.h"
#include "../Savegame/Base.h"
#include "../Savegame/Soldier.h"
#include "../Savegame/Vehicle.h"
#include "../Savegame/MissionSite.h"
#include "../Savegame/AlienBase.h"
#include "../Battlescape/BriefingState.h"
#include "../Battlescape/BattlescapeGenerator.h"
#include "../Engine/Exception.h"
#include "../Engine/Options.h"
#include "../Mod/RuleStartingCondition.h"
#include "../Mod/AlienDeployment.h"
#include "../Mod/AlienRace.h"
#include "../Mod/Mod.h"
#include "../Mod/Texture.h"
#include "../Basescape/CraftSoldiersState.h"

#include "../CoopMod/SharedEcon.h"
#include "../CoopMod/connectionTCP.h"
#include "../CoopMod/CoopHandshake.h"
#include "../CoopMod/CoopBattleSetup.h"
#include "../CoopMod/SeparateEcon.h"
#include "../CoopMod/CoopSide.h"
#include "../CoopMod/CoopState.h"
#include "../CoopMod/CoopPlayerText.h"
#include "../CoopMod/CrewLock.h"

namespace OpenXcom
{

/**
 * Initializes all the elements in the Confirm Landing window.
 * @param craft Pointer to the craft to confirm.
 * @param missionTexture Texture specific to the mission (can be either specific/fixed or taken from the globe).
 * @param globeTexture Globe texture of the landing site.
 * @param shade Shade of the landing site.
 */
ConfirmLandingState::ConfirmLandingState(Craft *craft, Texture *missionTexture, Texture *globeTexture, int shade, bool sharedBroker) : _craft(craft), _missionTexture(missionTexture), _globeTexture(globeTexture), _shade(shade), _sharedBroker(sharedBroker)
{
	_screen = false;

	// Create objects
	_window = new Window(this, 216, 160, 20, 20, POPUP_BOTH);
	_btnYes = new TextButton(80, 20, 40, 150);
	_btnNo = new TextButton(80, 20, 136, 150);
	_txtMessage = new Text(206, 80, 25, 40);
	_txtBegin = new Text(206, 17, 25, 130);
	_sprite = new Surface(24, 24, 202, 30);

	// Set palette
	setInterface("confirmLanding");

	add(_window, "window", "confirmLanding");
	add(_btnYes, "button", "confirmLanding");
	add(_btnNo, "button", "confirmLanding");
	add(_txtMessage, "text", "confirmLanding");
	add(_txtBegin, "text", "confirmLanding");
	add(_sprite);

	centerAllSurfaces();

	// Set up objects
	setWindowBackground(_window, "confirmLanding");

	_btnYes->setText(tr("STR_YES"));
	_btnYes->onMouseClick((ActionHandler)&ConfirmLandingState::btnYesClick);
	_btnYes->onKeyboardPress((ActionHandler)&ConfirmLandingState::btnYesClick, Options::keyOk);

	if (_game->isCtrlPressed())
	{
		_btnNo->setText(tr("STR_PATROL"));
	}
	else
	{
		_btnNo->setText(tr("STR_NO"));
	}
	_btnNo->onMouseClick((ActionHandler)&ConfirmLandingState::btnNoClick);
	_btnNo->onKeyboardPress((ActionHandler)&ConfirmLandingState::btnNoClick, Options::keyCancel);
	_btnNo->onKeyboardPress((ActionHandler)&ConfirmLandingState::togglePatrolButton, SDLK_LCTRL);
	_btnNo->onKeyboardRelease((ActionHandler)&ConfirmLandingState::togglePatrolButton, SDLK_LCTRL);
	_btnNo->onKeyboardPress((ActionHandler)&ConfirmLandingState::togglePatrolButton, SDLK_RCTRL);
	_btnNo->onKeyboardRelease((ActionHandler)&ConfirmLandingState::togglePatrolButton, SDLK_RCTRL);

	_txtMessage->setBig();
	_txtMessage->setAlign(ALIGN_CENTER);
	_txtMessage->setWordWrap(true);
	_txtMessage->setText(tr("STR_CRAFT_READY_TO_LAND_NEAR_DESTINATION")
						 .arg(_craft->getName(_game->getLanguage()))
						 .arg(_craft->getDestination()->getName(_game->getLanguage())));

	_txtBegin->setBig();
	_txtBegin->setAlign(ALIGN_CENTER);
	std::ostringstream ss;
	ss << Unicode::TOK_COLOR_FLIP << tr("STR_BEGIN_MISSION");
	_txtBegin->setText(ss.str());

	// coop: names the soldiers who cannot leave the craft in the first turn
	const std::vector<std::string> lockedIn = CrewLock::names(_game, _craft->getBase(), _craft);
	if (!lockedIn.empty())
	{
		CoopPlayerText *txtLocked = new CoopPlayerText(206, 18, _window->getX() + 5, _window->getY() + 91);
		add(txtLocked);
		txtLocked->setAlign(ALIGN_CENTER);
		txtLocked->setWordWrap(true, false, true); // a name stays whole, also one with a hyphen
		CrewLock::paint(txtLocked, _game, getPalette(), true);
		CrewLock::write(txtLocked, _game->getLanguage(), "STR_COOP_CREW_LOCKED", lockedIn);
	}

	SurfaceSet *sprites = _game->getMod()->getSurfaceSet("DayNightIndicator", false);
	if (sprites != 0)
	{
		if (_shade <= 0)
		{
			// day (0)
			sprites->getFrame(0)->blitNShade(_sprite, 0, 0);
		}
		else if (_shade > _game->getMod()->getMaxDarknessToSeeUnits())
		{
			// night (10-15); note: this is configurable in the ruleset (in OXCE only)
			sprites->getFrame(1)->blitNShade(_sprite, 0, 0);
		}
		else
		{
			// dusk/dawn (1-9)
			sprites->getFrame(2)->blitNShade(_sprite, 0, 0);
		}
	}
}

/**
 *
 */
ConfirmLandingState::~ConfirmLandingState()
{

}

/*
 * Make sure we aren't returning to base.
 */
void ConfirmLandingState::init()
{
	State::init();
	Base* b = dynamic_cast<Base*>(_craft->getDestination());
	if (b == _craft->getBase())
		_game->popState();
}

/**
 * A brokered question can be open on several machines. Once it is decided, the windows of the players who have not
 * answered yet close here.
 */
void ConfirmLandingState::think()
{
	State::think();
	if (_closed && !_game->getStates().empty() && _game->getStates().back() == this)
	{
		_game->popState();
	}
}

/**
 * Reports the answer to a brokered question. This copy only asks: the host owns the world and does the rest.
 */
void ConfirmLandingState::answerBrokered(bool yes, bool patrol)
{
	for (State* state : _game->getStates())
		if (GeoscapeState* globe = dynamic_cast<GeoscapeState*>(state))
			globe->landingAnswered(_question);
	// Close this copy first: on a Separate host the answer to its own craft's prompt
	// starts the battle at once, and the briefing it pushes must stay on top.
	_game->popState();
	if (_game->getCoopMod()->isSharedCampaign())
		SharedEcon::submitLandReply(_game, _craft, yes, patrol);
	else
		SeparateEcon::submitLandReply(_game, _craft, yes, patrol);
}

/**
* Checks the starting condition.
*/
std::string ConfirmLandingState::checkStartingCondition()
{
	if (_craft->areBannedArmorsOnboard())
	{
		return tr("STR_ARMOR_NOT_ALLOWED_ONBOARD");
	}

	Ufo* u = dynamic_cast<Ufo*>(_craft->getDestination());
	MissionSite* m = dynamic_cast<MissionSite*>(_craft->getDestination());
	AlienBase* b = dynamic_cast<AlienBase*>(_craft->getDestination());

	AlienDeployment *ruleDeploy = 0;
	if (u != 0)
	{
		std::string ufoMissionName = u->getRules()->getType();
		if (_missionTexture && _missionTexture->isFakeUnderwater())
		{
			ufoMissionName = u->getRules()->getType() + "_UNDERWATER";
		}
		ruleDeploy = _game->getMod()->getDeployment(ufoMissionName);
	}
	else if (m != 0)
	{
		ruleDeploy = _game->getMod()->getDeployment(m->getDeployment()->getType());
	}
	else if (b != 0)
	{
		AlienRace *race = _game->getMod()->getAlienRace(b->getAlienRace());
		ruleDeploy = _game->getMod()->getDeployment(race->getBaseCustomMission());
		if (!ruleDeploy) ruleDeploy = _game->getMod()->getDeployment(b->getDeployment()->getType());
	}
	else
	{
		// irrelevant for this check
		return "";
	}

	if (ruleDeploy == 0)
	{
		// just in case
		return "";
	}

	RuleStartingCondition *rule = _game->getMod()->getStartingCondition(ruleDeploy->getStartingCondition());
	if (!rule && _missionTexture)
	{
		rule = _game->getMod()->getStartingCondition(_missionTexture->getStartingCondition());
	}
	if (rule != 0)
	{
		if (rule->requiresCommanderOnboard() && !_craft->isCommanderOnboard())
		{
			if (!u || u->getStatus() == Ufo::LANDED || u->getStatus() == Ufo::CRASHED)
			{
				return tr("STR_STARTING_CONDITION_COMMANDER");
			}
		}
		if (!rule->isCraftPermitted(_craft->getRules()->getType()))
		{
			return tr("STR_STARTING_CONDITION_CRAFT"); // simple message without details/argument
		}
		if (!_craft->areOnlyPermittedSoldierTypesOnboard(rule))
		{
			return tr("STR_STARTING_CONDITION_SOLDIER_TYPE"); // simple message without details/argument
		}

		if (!_craft->areRequiredItemsOnboard(rule->getRequiredItems()))
		{
			return tr("STR_STARTING_CONDITION_ITEM"); // simple message without details/argument
		}
		else
		{
			if (rule->getDestroyRequiredItems())
			{
				_craft->destroyRequiredItems(rule->getRequiredItems());
			}
		}
	}
	return "";
}

/**
 * Enters the mission.
 * @param action Pointer to an action.
 */
void ConfirmLandingState::btnYesClick(Action *)
{

	// Landing broker: this is the copy shown on the commanding seat's
	// machine, which is a REPLICA - it cannot generate the battle and must not
	// touch the shared world. Report the answer; the host does the rest.
	if (_sharedBroker)
	{
		answerBrokered(true, false);
		// coop: the X-COM player of a campaign where the host plays the aliens waits for the host's battle in the
		// "Waiting for" box; the battle's start or the host's refusal closes it.
		if (CoopSide::xcomReplicaOnOneWorld(_game->getSavedGame()))
		{
			SeparateEcon::clearXcomBattleRefusal();
			_game->pushState(new CoopState(3));
		}
		return;
	}

	// Classic/SHARED campaign co-op runs the SAME vanilla generation as SP
	// below and hands the result to CoopHandshake::offerBattle() (the
	// battle-start handshake). This is the SINGLE generation+offer point for
	// SHARED - the battle is generated here once and never regenerated.
	// The legacy PvP/PvE2 changeHost merge and
	// BriefingState::setupCoop() dispatch stay quarantined. This guard is
	// false on every SP click, so the SP battle-generation path below is
	// byte-for-byte untouched.
	const bool coopLanding = connectionTCP::getCoopStatic() == true;

	{
		std::string message = checkStartingCondition();
		if (!message.empty())
		{
			_craft->returnToBase();
			_game->popState();
			// coop: the alien player's machine never shows an X-COM craft's error; the X-COM player gets it
			if (_game->getSavedGame()->pvpOneWorldAlienHere())
				SeparateEcon::refuseXcomBattle(_game, message);
			else
				_game->pushState(new CraftErrorState(0, message));
			return;
		}

		_game->popState();
		Ufo *u = dynamic_cast<Ufo *>(_craft->getDestination());
		MissionSite *m = dynamic_cast<MissionSite *>(_craft->getDestination());
		AlienBase *b = dynamic_cast<AlienBase *>(_craft->getDestination());

		SavedBattleGame *bgame = new SavedBattleGame(_game->getMod(), _game->getLanguage());
		if (coopLanding && _craft->getBase())
		{
			// The battle belongs to the player whose craft launched it; a faction's mission
			// keeps scoring for the faction that owns the mission.
			bgame->setBattleOwnerPlayerName(_craft->getBase()->getOwnerPlayerName());
			if (_game->getCoopMod()->isSeparateCampaign()
				&& _game->getSavedGame()->getSeparateCampaign().haveDifferentFactions())
			{
				std::string factionScoreOwner;
				if (u && u->getMission()) factionScoreOwner = u->getMission()->getOwnerPlayerName();
				else if (m) factionScoreOwner = m->getOwnerPlayerName();
				else if (b) factionScoreOwner = b->getOwnerPlayerName();
				bgame->setFactionScoreOwnerPlayerName(factionScoreOwner);
			}
			// The host generates every single-world battle, including one requested by a
			// client-owned craft. Bind briefing/equipment/debriefing context to that
			// craft's real base rather than whichever base the host last viewed.
			if (_game->getCoopMod()->isSharedCampaign() || _game->getCoopMod()->isSeparateCampaign())
			{
				const int missionBase = SeparateEcon::baseIndex(_game, _craft->getBase());
				if (missionBase >= 0)
					_game->getSavedGame()->setSelectedBase(static_cast<size_t>(missionBase));
			}
		}
		_game->getSavedGame()->setBattleGame(bgame);
		BattlescapeGenerator bgen(_game);
		bgen.setWorldTexture(_missionTexture, _globeTexture);
		bgen.setWorldShade(_shade);
		bgen.setCraft(_craft);
		if (u != 0)
		{
			if (u->getStatus() == Ufo::CRASHED)
				bgame->setMissionType("STR_UFO_CRASH_RECOVERY");
			else
				bgame->setMissionType("STR_UFO_GROUND_ASSAULT");
			bgen.setUfo(u);
			const AlienDeployment *customWeaponDeploy = _game->getMod()->getDeployment(u->getCraftStats().craftCustomDeploy);
			if (_missionTexture && _missionTexture->isFakeUnderwater())
			{
				const std::string ufoUnderwaterMissionName = u->getRules()->getType() + "_UNDERWATER";
				const AlienDeployment *ufoUnderwaterMission = _game->getMod()->getDeployment(ufoUnderwaterMissionName, true);
				bgen.setAlienCustomDeploy(customWeaponDeploy, ufoUnderwaterMission);
			}
			else
			{
				bgen.setAlienCustomDeploy(customWeaponDeploy);
			}
			bgen.setAlienRace(u->getAlienRace());
		}
		else if (m != 0)
		{
			bgame->setMissionType(m->getDeployment()->getType());
			bgen.setMissionSite(m);
			bgen.setAlienCustomDeploy(m->getMissionCustomDeploy());
			bgen.setAlienRace(m->getAlienRace());
		}
		else if (b != 0)
		{
			AlienRace *race = _game->getMod()->getAlienRace(b->getAlienRace());
			bgame->setMissionType(b->getDeployment()->getType());
			bgen.setAlienBase(b);
			bgen.setAlienRace(b->getAlienRace());
			bgen.setAlienCustomDeploy(_game->getMod()->getDeployment(race->getBaseCustomDeploy()), _game->getMod()->getDeployment(race->getBaseCustomMission()));
			bgen.setWorldTexture(0, _globeTexture);
		}
		else
		{
			throw Exception("No mission available!");
		}

		if (coopLanding)
		{
			// Merge any
			// client-contributed SEPARATE guest onto this craft BEFORE the
			// stamp below reads ownership, and BEFORE vanilla generation
			// so the generator actually deploys it. A no-op when
			// nothing was ever contributed for this craft. Body:
			// CoopBattleSetup.h/CoopState.cpp; no logic here.
			coopMergeGuestContributions(_game, _craft);
			// The owner->seat stamp (byte-identical at the three other stamp
			// sites). Stamp BEFORE generate - the same order Cydonia and both
			// base-defense arms use. Body: CoopBattleSetup.h/
			// CoopState.cpp; no logic here.
			coopStampCraftSeats(_craft);
		}

		bgen.run();

		// offerBattle() is a pure network side effect - it
		// never touches the state stack (see CoopHandshake.h's top doc
		// comment for why a first attempt that deferred this push crashed
		// Game::run() with an empty state stack). BriefingState is pushed
		// exactly like vanilla SP, unconditionally; a refused/corrupt
		// handshake unwinds it via coopUnwindToSafeState() instead
		// (connectionTCP.cpp) - GeoscapeState is still on the stack
		// underneath, so that unwind lands the host back on the geoscape.
		if (coopLanding)
		{
			// Labels + deployment BEFORE the offer builds
			// its blob snapshot (the ORDERING TRAP in CoopHandshake.h - the BriefingState push
			// two lines below is what mints them in vanilla). One of FOUR identical
			// call sites; no-op off the coop host.
			// the partner's tank copies leave the craft now that their units exist (CoopBattleSetup.h)
			coopDropMergedGuestVehicles(_game);
			CoopHandshake::mintMissionLabels(_game, _craft, nullptr);
			CoopHandshake::offerBattle(_game, connectionTCP::_coopGamemode);
		}
		_game->pushState(new BriefingState(_craft));
	}

}

void ConfirmLandingState::startCoopMission()
{
	// SHARED: the host generates the authoritative battle exactly ONCE and ships it. A
	// second call here would run bgen.run() again and replace the world with a NEW random
	// map, stranding the client (which already loaded the first) on a different map. If a
	// battle already exists, this is a re-entry - do nothing.
	if ((_game->getCoopMod()->isSharedCampaign() || _game->getCoopMod()->isSeparateCampaign()) && _game->getSavedGame()
		&& _game->getSavedGame()->getSavedBattle())
	{
		return;
	}

	// The quarantine covers every co-op entry to this function.
	if (connectionTCP::getCoopStatic())
	{
		_game->pushState(new CoopState(COOP_DLG_BATTLE_UNAVAILABLE));
		return;
	}

	_game->getCoopMod()->coopInventory = true;

	// The host generates every single-world battle, including one requested by a
	// client-owned craft. Bind briefing/equipment/debriefing context to that
	// craft's real base rather than whichever base the host last viewed.
	if (_craft && _craft->getBase()
		&& (_game->getCoopMod()->isSharedCampaign()
			|| _game->getCoopMod()->isSeparateCampaign()))
	{
		const int missionBase = SeparateEcon::baseIndex(_game, _craft->getBase());
		if (missionBase >= 0)
			_game->getSavedGame()->setSelectedBase(static_cast<size_t>(missionBase));
	}

	std::string message = checkStartingCondition();
	if (!message.empty())
	{
		_craft->returnToBase();
		_game->popState();
		_game->pushState(new CraftErrorState(0, message));
		return;
	}

	//_game->popState();
	Ufo* u = dynamic_cast<Ufo*>(_craft->getDestination());
	MissionSite* m = dynamic_cast<MissionSite*>(_craft->getDestination());
	AlienBase* b = dynamic_cast<AlienBase*>(_craft->getDestination());

	SavedBattleGame *bgame = new SavedBattleGame(_game->getMod(), _game->getLanguage());
	std::string battleOwner = (_craft && _craft->getBase())
		? _craft->getBase()->getOwnerPlayerName() : std::string();
	// Mission ownership controls who may launch a faction-specific mission; the
	// battle itself belongs to the player whose craft actually launched it.
	bgame->setBattleOwnerPlayerName(battleOwner);
	if (_game->getCoopMod()->isSeparateCampaign()
		&& _game->getSavedGame()->getSeparateCampaign().haveDifferentFactions())
	{
		std::string factionScoreOwner;
		if (u && u->getMission()) factionScoreOwner = u->getMission()->getOwnerPlayerName();
		else if (m) factionScoreOwner = m->getOwnerPlayerName();
		else if (b) factionScoreOwner = b->getOwnerPlayerName();
		bgame->setFactionScoreOwnerPlayerName(factionScoreOwner);
	}
	_game->getSavedGame()->setBattleGame(bgame);
	BattlescapeGenerator bgen(_game);
	bgen.setWorldTexture(_missionTexture, _globeTexture);
	bgen.setWorldShade(_shade);
	bgen.setCraft(_craft);
	if (u != 0)
	{
		if (u->getStatus() == Ufo::CRASHED)
			bgame->setMissionType("STR_UFO_CRASH_RECOVERY");
		else
			bgame->setMissionType("STR_UFO_GROUND_ASSAULT");
		bgen.setUfo(u);
		const AlienDeployment *customWeaponDeploy = _game->getMod()->getDeployment(u->getCraftStats().craftCustomDeploy);
		if (_missionTexture && _missionTexture->isFakeUnderwater())
		{
			const std::string ufoUnderwaterMissionName = u->getRules()->getType() + "_UNDERWATER";
			const AlienDeployment *ufoUnderwaterMission = _game->getMod()->getDeployment(ufoUnderwaterMissionName, true);
			bgen.setAlienCustomDeploy(customWeaponDeploy, ufoUnderwaterMission);
		}
		else
		{
			bgen.setAlienCustomDeploy(customWeaponDeploy);
		}
		bgen.setAlienRace(u->getAlienRace());
	}
	else if (m != 0)
	{
		bgame->setMissionType(m->getDeployment()->getType());
		bgen.setMissionSite(m);
		bgen.setAlienCustomDeploy(m->getMissionCustomDeploy());
		bgen.setAlienRace(m->getAlienRace());
	}
	else if (b != 0)
	{
		AlienRace *race = _game->getMod()->getAlienRace(b->getAlienRace());
		bgame->setMissionType(b->getDeployment()->getType());
		bgen.setAlienBase(b);
		bgen.setAlienRace(b->getAlienRace());
		bgen.setAlienCustomDeploy(_game->getMod()->getDeployment(race->getBaseCustomDeploy()), _game->getMod()->getDeployment(race->getBaseCustomMission()));
		bgen.setWorldTexture(0, _globeTexture);
	}
	else
	{
		throw Exception("No mission available!");
	}
	bgen.run();
	_game->pushState(new BriefingState(_craft));
}

/**
 * Returns the craft to base and closes the window.
 * @param action Pointer to an action.
 */
void ConfirmLandingState::btnNoClick(Action *)
{
	// Landing broker: same as btnYesClick - report, mutate nothing. CTRL
	// still means "patrol here" rather than "return to base"; the host applies it.
	if (_sharedBroker)
	{
		answerBrokered(false, _game->isCtrlPressed());
		return;
	}

	if (_game->isCtrlPressed())
	{
		_craft->setDestination(0);
	}
	else
	{
		_craft->returnToBase();
	}
	_game->popState();
}

/**
 * Toggles No/Patrol button.
 * @param action Pointer to an action.
 */
void ConfirmLandingState::togglePatrolButton(Action *)
{
	if (_game->isCtrlPressed())
	{
		_btnNo->setText(tr("STR_PATROL"));
	}
	else
	{
		_btnNo->setText(tr("STR_NO"));
	}
}

}
