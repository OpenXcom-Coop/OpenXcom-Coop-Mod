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
#include "ConfirmCydoniaState.h"
#include "../Engine/Game.h"
#include "../Mod/Mod.h"
#include "../Interface/Window.h"
#include "../Interface/Text.h"
#include "../Interface/TextButton.h"
#include "../Battlescape/BattlescapeGenerator.h"
#include "../Battlescape/BriefingState.h"
#include "../Savegame/SavedBattleGame.h"
#include "../Savegame/SavedGame.h"
#include "../Savegame/BattleUnit.h"
#include "../Savegame/Craft.h"
#include "../Savegame/Base.h"
#include "../Savegame/Soldier.h"
#include "../Savegame/Vehicle.h"
#include "../Mod/AlienDeployment.h"
#include "../Engine/Options.h"
#include "../CoopMod/connectionTCP.h"
#include "../CoopMod/SeparateEcon.h"
#include "../CoopMod/CoopState.h"
#include "../CoopMod/CoopSide.h"
#include "SelectDestinationState.h"
#include "../CoopMod/CoopHandshake.h"
#include "../CoopMod/CoopBattleSetup.h"

namespace OpenXcom
{
// coop: closes the geoscape windows that hold an object (connectionTCP.cpp)
bool coopCloseMirrorHolders(Game* game, const std::vector<Target*>& doomed);

ConfirmCydoniaState::ConfirmCydoniaState(Craft *craft) : _craft(craft)
{
	_screen = false;

	// Create objects
	_window = new Window(this, 256, 160, 32, 20);
	_btnYes = new TextButton(80, 20, 70, 142);
	_btnNo = new TextButton(80, 20, 170, 142);
	_txtMessage = new Text(224, 48, 48, 76);

	// Set palette
	setInterface("confirmCydonia");

	add(_window, "window", "confirmCydonia");
	add(_btnYes, "button", "confirmCydonia");
	add(_btnNo, "button", "confirmCydonia");
	add(_txtMessage, "text", "confirmCydonia");

	centerAllSurfaces();

	// Set up objects
	setWindowBackground(_window, "confirmCydonia");

	_btnYes->setText(tr("STR_YES"));
	_btnYes->onMouseClick((ActionHandler)&ConfirmCydoniaState::btnYesClick);
	_btnYes->onKeyboardPress((ActionHandler)&ConfirmCydoniaState::btnYesClick, Options::keyOk);

	_btnNo->setText(tr("STR_NO"));
	_btnNo->onMouseClick((ActionHandler)&ConfirmCydoniaState::btnNoClick);
	_btnNo->onKeyboardPress((ActionHandler)&ConfirmCydoniaState::btnNoClick, Options::keyCancel);

	_txtMessage->setAlign(ALIGN_CENTER);
	_txtMessage->setBig();
	_txtMessage->setWordWrap(true);
	_txtMessage->setText(tr("STR_ARE_YOU_SURE_CYDONIA"));
}

/**
 *
 */
ConfirmCydoniaState::~ConfirmCydoniaState()
{
}

/**
 * Returns to the previous screen.
 * @param action Pointer to an action.
 */
void ConfirmCydoniaState::btnYesClick(Action *)
{
	if (connectionTCP::getCoopStatic())
	{
		// A one-world campaign client (Shared or Separate) asks the host to start
		// Cydonia: the host runs every battle.
		if ((_game->getCoopMod()->isSharedCampaign() || _game->getCoopMod()->isSeparateCampaign())
			&& !_game->getCoopMod()->getServerOwner())
		{
			SeparateEcon::requestCydonia(_game, _craft);
			_game->popState();
			// coop: the X-COM player of a campaign where the host plays the aliens leaves the destination picker as well
			// and waits for the host's battle in the "Waiting for" box
			if (CoopSide::xcomReplicaOnOneWorld(_game->getSavedGame()))
			{
				if (!_game->getStates().empty() && dynamic_cast<SelectDestinationState*>(_game->getStates().back()))
					_game->popState();
				SeparateEcon::clearXcomBattleRefusal();
				_game->pushState(new CoopState(3));
			}
			return;
		}
		// The final mission needs the YES of every player on this side: the others are asked first.
		if ((_game->getCoopMod()->isSharedCampaign() || _game->getCoopMod()->isSeparateCampaign())
			&& _game->getCoopMod()->finalMissionNeedsVote(connectionTCP::localSeat()))
		{
			const std::string craft = SeparateEcon::craftMessage("final_mission", _game, _craft).toStyledString();
			_game->popState();
			_game->getCoopMod()->askFinalMission(connectionTCP::localSeat(), craft);
			return;
		}
		// Cydonia rides the SAME battle-start handshake as the skirmish and
		// mission-confirm entry points (NewBattleState::btnOkClick,
		// ConfirmLandingState::btnYesClick) - vanilla generates the battle exactly
		// like SP below, then CoopHandshake::offerBattle() ships it. The
		// per-soldier/vehicle seat-tag pass this branch runs (as older
		// versions do on the SHARED path) keeps Soldier::getCoop() carrying
		// fresh ownership before generation; startCoopMission() below reads it
		// back off each generated BattleUnit's geoscape soldier to stamp the
		// battle-time seat tag (BattleUnit::setCoopSeat()) offerBattle()/the
		// admission arbiter expect. The handshake covers both campaign types
		// under gamemode 0/1, so no changeHost hand-off or CoopState(88) wait
		// dialog runs here.
		stampSeats();
	}

	_game->popState();
	if (connectionTCP::getCoopStatic())
	{
		// coop: the destination picker closes, with any other geoscape window on this craft. A host that answers the
		// second player's request has no picker: the screen under the question is its globe, which has to stay.
		coopCloseMirrorHolders(_game, { _craft });
	}
	else
	{
		_game->popState();
	}
	startCoopMission();
}

void ConfirmCydoniaState::stampSeats()
{
	for (auto* soldier : *_craft->getBase()->getSoldiers())
	{
		if (soldier->getCraft() != _craft)
			continue;
		int owner = soldier->getOwnerPlayerId();
		soldier->setCoop((owner == 0 || owner == 999) ? 0 : 1);
		soldier->setCoopBase(-1);
	}
	for (auto* vehicle : *_craft->getVehicles())
	{
		vehicle->setCoop(0);
		vehicle->setCoopBase(-1);
	}
}

void ConfirmCydoniaState::startAgreedMission()
{
	stampSeats();
	startCoopMission();
}

void ConfirmCydoniaState::startCoopMission()
{
	// The shared path can be re-entered by delayed network callbacks. Never
	// replace an already-streamed Mars map with a second random generation.
	if ((_game->getCoopMod()->isSharedCampaign() || _game->getCoopMod()->isSeparateCampaign()) && _game->getSavedGame()
		&& _game->getSavedGame()->getSavedBattle())
	{
		return;
	}

	if (connectionTCP::getCoopStatic())
	{
		_game->getCoopMod()->coopInventory = true;
	}

	SavedBattleGame *bgame = new SavedBattleGame(_game->getMod(), _game->getLanguage());
	if (_craft && _craft->getBase())
		bgame->setBattleOwnerPlayerName(_craft->getBase()->getOwnerPlayerName());
	_game->getSavedGame()->setBattleGame(bgame);
	BattlescapeGenerator bgen = BattlescapeGenerator(_game);
	for (auto& ad : _game->getMod()->getDeploymentsList())
	{
		AlienDeployment *deployment = _game->getMod()->getDeployment(ad);
		if (deployment->isFinalDestination())
		{
			bgame->setMissionType(ad);
			bgen.setAlienRace(deployment->getRace());
			break;
		}
	}
	bgen.setCraft(_craft);
	if (connectionTCP::getCoopStatic())
	{
		// a SEPARATE partner's guests
		// seated on this craft - and its tanks parked on it - join Cydonia as they join every host-craft
		// landing (ConfirmLandingState::btnYesClick): merged onto the craft BEFORE generation, so the generator deploys
		// them. The store is the host's, so this is a no-op on any other machine and when nothing was contributed.
		coopMergeGuestContributions(_game, _craft);
	}
	bgen.run();

	if (connectionTCP::getCoopStatic())
	{
		// Stamp each generated BattleUnit's seat tag from the
		// Soldier::getCoop() ownership btnYesClick just refreshed - the
		// admission arbiter's not_your_unit check (connectionTCP.cpp) reads
		// BattleUnit::getCoopSeat(), not the geoscape Soldier.
		// CoopHandshake::offerBattle() below also runs
		// assignSeatsAndFactions() (CoopState.cpp) on the HOST machine, which
		// does this exact stamp itself (plus the canonical-faction funnel and
		// the out-of-roster validity check), so this loop is redundant on the
		// host path. It is left in place: no Cydonia test covers its removal.
		// Harmless: assignSeatsAndFactions() overwrites whatever this loop set,
		// with the identical value, a few lines later.
		for (auto* unit : *bgame->getUnits())
		{
			Soldier* soldier = unit->getGeoscapeSoldier();
			if (soldier)
			{
				unit->setCoopSeat((CoopSeat)soldier->getCoop());
			}
		}

		// offerBattle() is a pure network side effect - it never
		// touches the state stack (see CoopHandshake.h's top doc comment for
		// the crash that taught this). BriefingState is pushed exactly like
		// vanilla SP, unconditionally; a refused/corrupt handshake unwinds it
		// via coopUnwindToSafeState() instead (connectionTCP.cpp). offerBattle()
		// itself no-ops (logs) on a non-host machine (only the
		// coop-session's server owner drives Cydonia generation).
		// Labels + deployment BEFORE the offer builds its
		// blob snapshot (the ORDERING TRAP in CoopHandshake.h). One of FOUR identical call
		// sites; no-op off the coop host.
		// the partner's tank copies leave the craft now that their units exist (CoopBattleSetup.h)
		coopDropMergedGuestVehicles(_game);
		CoopHandshake::mintMissionLabels(_game, _craft, nullptr);
		CoopHandshake::offerBattle(_game, connectionTCP::_coopGamemode);
	}

	_game->pushState(new BriefingState(_craft));
}

/**
 * Returns to the previous screen.
 * @param action Pointer to an action.
 */
void ConfirmCydoniaState::btnNoClick(Action *)
{
	_game->popState();
}

}
