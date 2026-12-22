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
#include "SaveGameState.h"
#include <sstream>
#include "../Engine/Logger.h"
#include "../Engine/Game.h"
#include "../Engine/Exception.h"
#include "../Engine/Options.h"
#include "../Engine/Screen.h"
#include "../Engine/CrossPlatform.h"
#include "../Engine/LocalizedText.h"
#include "../Engine/Unicode.h"
#include "../Interface/Text.h"
#include "ErrorMessageState.h"
#include "MainMenuState.h"
#include "../Savegame/SavedGame.h"
#include "../Mod/Mod.h"
#include "../Mod/RuleInterface.h"
#include "../CoopMod/CoopState.h"
#include "../CoopMod/BattleAuthority.h"

namespace OpenXcom
{

/**
 * Initializes all the elements in the Save Game screen.
 * @param game Pointer to the core game.
 * @param origin Game section that originated this state.
 * @param filename Name of the save file without extension.
 * @param palette Parent state palette.
 */
SaveGameState::SaveGameState(OptionsOrigin origin, const std::string &filename, SDL_Color *palette, bool quitAfterSave) : _firstRun(0), _origin(origin), _filename(filename), _type(SAVE_DEFAULT), _quitAfterSave(quitAfterSave)
{
	buildUi(palette);
}

/**
 * Initializes all the elements in the Save Game screen.
 * @param game Pointer to the core game.
 * @param origin Game section that originated this state.
 * @param type Type of auto-save being used.
 * @param palette Parent state palette.
 */
SaveGameState::SaveGameState(OptionsOrigin origin, SaveType type, SDL_Color *palette, int currentTurn, bool quitAfterSave, bool openNewGame) : _firstRun(0), _origin(origin), _type(type), _quitAfterSave(quitAfterSave), _openNewGame(openNewGame) // coop
{
	switch (type)
	{
	case SAVE_QUICK:
		_filename = SavedGame::QUICKSAVE;
		break;
	case SAVE_INSTA:
		_filename = "Instasave_" + CrossPlatform::sanitizeFilename(CrossPlatform::now()) + ".sav";
		break;
	case SAVE_AUTO_GEOSCAPE:
		if (Options::oxceGeoAutosaveFrequency > 0 && Options::oxceGeoAutosaveSlots >= 2 && Options::oxceGeoAutosaveSlots <= 10 && currentTurn > 0)
		{
			// multi-slot autosave
			int slotIndex = (currentTurn / Options::oxceGeoAutosaveFrequency) % Options::oxceGeoAutosaveSlots;
			_filename = "_" + std::to_string(slotIndex) + SavedGame::AUTOSAVE_GEOSCAPE;
		}
		else
		{
			// classic autosave
			_filename = SavedGame::AUTOSAVE_GEOSCAPE;
		}
		break;
	case SAVE_AUTO_BATTLESCAPE:
		if (currentTurn > 0 && Options::autosaveSlots >= 2 && Options::autosaveSlots <= 10)
		{
			// multi-slot autosave
			int slotIndex = (currentTurn / Options::autosaveFrequency) % Options::autosaveSlots;
			_filename = "_" + std::to_string(slotIndex) + SavedGame::AUTOSAVE_BATTLESCAPE;
		}
		else
		{
			// classic autosave
			_filename = SavedGame::AUTOSAVE_BATTLESCAPE;
		}
		break;
	case SAVE_IRONMAN:
	case SAVE_IRONMAN_END:
		_filename = CrossPlatform::sanitizeFilename(connectionTCP::coopPvpSaveOwner(_game->getSavedGame())->getName()) + ".sav"; // coop
		break;
	default:
		break;
	}

	buildUi(palette);
}

/**
 *
 */
SaveGameState::~SaveGameState()
{

}

/**
 * Builds the interface.
 * @param palette Parent state palette.
 */
void SaveGameState::buildUi(SDL_Color *palette)
{
	_screen = false;

	// Create objects
	_txtStatus = new Text(320, 17, 0, 92);

	// Set palette
	setStatePalette(palette);

	if (_origin == OPT_BATTLESCAPE)
	{
		add(_txtStatus, "textLoad", "battlescape");
		_txtStatus->setHighContrast(true);
	}
	else
	{
		add(_txtStatus, "textLoad", "geoscape");
	}

	centerAllSurfaces();

	// Set up objects
	_txtStatus->setBig();
	_txtStatus->setAlign(ALIGN_CENTER);
	_txtStatus->setText(tr("STR_SAVING_GAME"));

}

/**
 * Saves the current save.
 */
void SaveGameState::think()
{
	State::think();
	// Make sure it gets drawn properly
	if (_firstRun < 10)
	{
		_firstRun++;
	}
	else
	{
		_game->popState();

		// Drain first: every
		// mid-battle coop save funnels here - the quick-save/insta-save
		// keys (BattlescapeState.cpp, vanilla-gated on ironman/preview only,
		// NOT on busy), the pause-menu Save (vanilla-gated on !busy
		// already), ListSave SAVE & QUIT, and the harness's test command
		// (save_game_ui type:"quick_battle") - so ONE shared gate here,
		// before any write, covers all of them regardless of how busy-gated
		// each trigger's own UI happens to be (a client-origin action can
		// start executing on the host between "Save is enabled" and the
		// click). If a coop battle is live and NOT quiescent, defer: arm
		// the latch with exactly the constructor arguments needed to
		// re-push this SAME SaveGameState once the battle drains (
		// coopBattleQuiescent() preserves the isBattlescapeStateLive
		// guard), and return without writing - the deferred re-push runs
		// the vanilla backup+move exactly once, never duplicated.
		if (isCoopBattle() && !coopBattleQuiescent())
		{
			armDeferredBattleSave(static_cast<int>(_origin), _type != SAVE_DEFAULT,
				static_cast<int>(_type), _filename, _quitAfterSave);
			return;
		}

		switch (_type)
		{
		case SAVE_DEFAULT:
			// manual save, close the save screen
			_game->popState();
			if (!_game->getSavedGame()->isIronman())
			{
				// and pause screen too
				_game->popState();
			}

			// coop

			break;
		case SAVE_INSTA:
			// timestamp is visible already, no need to repeat it
			_game->getSavedGame()->setName(tr("STR_INSTA_SAVE"));
			break;
		case SAVE_QUICK:
		case SAVE_AUTO_GEOSCAPE:
		case SAVE_AUTO_BATTLESCAPE:
			// automatic save, give it a default name
			_game->getSavedGame()->setName(_filename);
		default:
			break;
		}

		// Host-save authority: a coop client never writes save data to disk -
		// the host save (with the embedded client world) is the single
		// authority. Swallow the save silently; UI states were popped above.
		if (!_game->getCoopMod()->localSavesAllowed())
		{
			// issue #81: a machine that may not write locally has nothing to
			// quit-after-save on, but it still asked to leave. Honour the quit.
			if (_quitAfterSave)
			{
				quitToMainMenu();
				return;
			}
			if (_type == SAVE_IRONMAN_END)
			{
				// issue #82: the rescale and the world teardown both live in
				// GoToMainMenuState::init, which runs after the popped states are freed.
				_game->setState(new GoToMainMenuState(false, _openNewGame));
			}
			// a SHARED replica must never write to disk. Autosaves stay
			// silent (they fire automatically), but a user-initiated save gets an
			// explicit refusal popup (same UX as the PauseState "cannot save"
			// dialog) so the player understands nothing was written.
			else if (_game->getCoopMod()->isSharedReplica()
				&& _type != SAVE_AUTO_GEOSCAPE && _type != SAVE_AUTO_BATTLESCAPE)
			{
				_game->pushState(new CoopState(123));
			}
			return;
		}

		// Save the game
		try
		{

			// host-save authority: a host geoscape save pulls fresh client progress
			// before writing, so the embedded client world is current. Ironman-end
			// is excluded (it needs the immediate write + MainMenu transition below).
			// issue #81: NEVER defer a "save and quit". The deferral waits on a
			// fresh client blob, and this button exists precisely for the case
			// where the client is gone - the wait would never end. Write now
			// with whatever blob is in the store (same staleness guarantee the
			// autosaves and the COOP_DLG_HOST_SAVE_WAIT cancel already have).
			// coop: nor in a PvP campaign whose client plays the aliens (gamemode 2). That client has no world of its own
			// to send (only an unplaced stand-in base, so it never answers the request) and the save embeds a stand-in
			// world for it, so write now.
			bool deferHostSave = false;
			if (!_quitAfterSave && (_game->getCoopMod()->isCoopSession() == true && _game->getCoopMod()->getServerOwner() == true && _game->getSavedGame() && !_game->getSavedGame()->getSavedBattle()) && _game->getCoopMod()->coopMissionEnd == false && _type != SAVE_IRONMAN_END
				&& !(_game->getCoopMod()->isSharedCampaign() || _game->getCoopMod()->isSeparateCampaign())
				&& connectionTCP::_coopGamemode != 2)
			{

				if (_type != SAVE_AUTO_GEOSCAPE && _type != SAVE_AUTO_BATTLESCAPE)
				{
					const long long coopOldSaveID = connectionTCP::saveID; // coop
					connectionTCP::saveID = _game->getCoopMod()->getDateTimeCoop();
					connectionTCP::rekeyHostClientBlobs(coopOldSaveID); // a partner who drops before its fresh world lands keeps its world
				}

				// Arm the deferral and SKIP the immediate write. The
				// single write happens once the client's fresh world blob arrives
				// (MAP_RESULT_SAVE_PROGRESS handler -> writePendingHostSave), so
				// the .sav is serialized+written once, not twice, and always
				// embeds the freshest client world instead of a round-trip-stale one.
				connectionTCP::session.armDeferredSave(_filename);

				CoopState* coopWindow = new CoopState(COOP_DLG_HOST_SAVE_WAIT);
				_game->pushState(coopWindow);

				deferHostSave = true;
			}

			if (deferHostSave)
			{
				// deferred: the handler writes it. Clear the impatient-user input
				// queue and return without an immediate emit.
				SDL_Event e;
				while (SDL_PollEvent(&e))
				{
					// do nothing
				}
				return;
			}

			std::string backup = _filename + ".bak";
			// coop: a co-op wait dialog's SAVE & QUIT reaches this write with a practice screen open (a preview, a base
			// equipment screen - vanilla has no save path there): write the world as vanilla holds it once that screen is closed.
			CoopPracticeBattleHidden coopPracticeHidden(_game->getSavedGame());
			_game->getCoopMod()->coopPvpSaveWorld(backup); // coop: the live world; while the gm3 alien host borrows, its own world with the X-COM world embedded
			std::string fullPath = Options::getMasterUserFolder() + _filename;
			std::string bakPath = Options::getMasterUserFolder() + backup;

			// coop: a co-op save's rename retries while another process holds the file
			// (CrossPlatform::moveFileRetry), and a rename that still fails is reported as vanilla reports it: the save stays in the
			// backup. A vanilla save moves once, as before. Co-op = localSavesAllowed()'s own split (a session, or a connected player).
			const bool coopSave = _game->getCoopMod()->isCoopSession() || _game->getCoopMod()->getCoopStatic();
			if (!(coopSave ? CrossPlatform::moveFileRetry(bakPath, fullPath) : CrossPlatform::moveFile(bakPath, fullPath)))
			{
				throw Exception("Save backed up in " + backup);
			}

			// coop: a co-op ironman save that quits (a wait dialog's SAVE & QUIT, the borrowed battle's SAVE AND
			// ABANDON) leaves through quitToMainMenu below, the session's own teardown, as issue #81's SAVE & QUIT does.
			if (_type == SAVE_IRONMAN_END && !_quitAfterSave)
			{
				// issue #82: the rescale and the world teardown both live in
				// GoToMainMenuState::init, which runs after the popped states are freed.
				_game->setState(new GoToMainMenuState(false, _openNewGame));
			}

			// Clear the SDL event queue (i.e. ignore input from impatient users)
			SDL_Event e;
			while (SDL_PollEvent(&e))
			{
				// do nothing
			}

			// issue #81: "save and quit". The file is on disk, so leave. A coop
			// save that bailed out (saveError) wrote nothing - report it and
			// stay put rather than quitting on top of a lost campaign.
			if (_quitAfterSave)
			{
				if (connectionTCP::saveError)
				{
					connectionTCP::saveError = false;
					_game->pushState(new CoopState(995));
				}
				else
				{
					quitToMainMenu();
				}
			}
		}
		catch (Exception &e)
		{
			error(e.what());
		}
		catch (YAML::Exception &e)
		{
			error(e.what());
		}
	}
}

/**
 * Issue #81: leaves the co-op session and returns to the main menu once a
 * "save and quit" has written its file. Same shape as AbandonGameState's YES;
 * the explicit teardown here runs as the "main" one so it can never push a
 * replacement wait dialog on the way out.
 */
void SaveGameState::quitToMainMenu()
{
	_game->resetTouchButtonFlags();

	// Same capture-before-teardown as
	// CoopState::btnAbandonClick - SAVE & QUIT's own end-control path onto
	// the identical GoToMainMenuState chokepoint. peerAbsent is true only
	// when this SAVE & QUIT is closing a mid-battle co-op pause, never
	// for issue #81's original pre-battle campaign-wait case.
	const bool seatLeftTeardown = coopBattleAuthority().peerAbsent;

	// Role is cleared AFTER the teardown, never before: disconnectTCP branches
	// on it, and clearing it early makes the host tear down as a client.
	_game->getCoopMod()->disconnectTCP(true);
	_game->getCoopMod()->setServerOwner(false);
	connectionTCP::session.resetSession();

	if (seatLeftTeardown)
	{
		Log(LOG_INFO) << "[coop] battle ended: reason=\"seatLeft\" (SAVE & QUIT, local teardown, no debrief)";
	}

	// issue #82: GoToMainMenuState::init owns the geoscape rescale and drops the
	// SavedGame (battle included) once the popped states have actually been freed.
	_game->setState(new GoToMainMenuState(false));
}

/**
 * Pops up a window with an error message.
 * @param msg Error message.
 */
void SaveGameState::error(const std::string &msg)
{
	Log(LOG_ERROR) << msg;
	std::ostringstream error;
	error << tr("STR_SAVE_UNSUCCESSFUL") << Unicode::TOK_NL_SMALL << msg;
	if (_origin != OPT_BATTLESCAPE)
		_game->pushState(new ErrorMessageState(error.str(), _palette, _game->getMod()->getInterface("errorMessages")->getElement("geoscapeColor")->color, "BACK01.SCR", _game->getMod()->getInterface("errorMessages")->getElement("geoscapePalette")->color));
	else
		_game->pushState(new ErrorMessageState(error.str(), _palette, _game->getMod()->getInterface("errorMessages")->getElement("battlescapeColor")->color, "TAC00.SCR", _game->getMod()->getInterface("errorMessages")->getElement("battlescapePalette")->color));
}

}
