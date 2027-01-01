/*
 * Copyright 2010-2016 OpenXcom Developers.
 * Copyright 2023-2026 XComCoopTeam (https://www.moddb.com/mods/openxcom-coop-mod)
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

#include "../Battlescape/BattlescapeGame.h"
#include "../Engine/Game.h"
#include "../Engine/Options.h"
#include "../Interface/Text.h"
#include "../Interface/TextButton.h"
#include "../Interface/Window.h"
#include "../Mod/Mod.h"
#include "../Savegame/SavedBattleGame.h"
#include "../Savegame/SavedGame.h"
#include "../Menu/AbandonGameState.h"
#include "../Menu/ListLoadState.h"
#include "../Menu/ListSaveState.h"
#include "../Menu/OptionsBattlescapeState.h"
#include "../Menu/OptionsGeoscapeState.h"
#include "../Menu/OptionsVideoState.h"
#include "../Menu/PauseState.h"
#include "../Geoscape/GeoscapeState.h"
#include "../Geoscape/CraftErrorState.h"
#include "../Engine/Language.h"
#include "CoopState.h"
#include "CoopNames.h"
#include "CoopPlayers.h"
#include "CoopLobby.h"
#include "FeedbackState.h" // coop: the report form stays on top when a dialog here closes the screen under it
#include "CoopConnectFailure.h"
#include "DirectConnect.h"
#include "SharedEcon.h" // Crash-report bundle handlers
#include "SeparateEcon.h"
#include "SeparateResearchModeWarningState.h"

#include "../Basescape/BasescapeState.h"

#include "../Savegame/Soldier.h"
#include "../Savegame/EquipmentLayoutItem.h"
#include "../Savegame/ItemContainer.h"
#include "../Mod/RuleItem.h"
#include "../Savegame/Vehicle.h"
#include "../Savegame/BattleUnit.h"
#include "../Savegame/Craft.h"
#include "../Mod/RuleSoldier.h"
#include "../Engine/Yaml.h"
#include "CoopBattleSetup.h"
#include "CoopSide.h"
#include "CraftSeats.h"
#include "BattleAuthority.h"
#include "CoopAbsence.h"
#include "connectionUDP/connection_rendezvous_glue.h"
#include "CoopHandshake.h" // coop: the battle-download dialog's progress
#include "CoopMapFiles.h"
#include "CoopSide.h"
#include <algorithm>
#include <map>
#include <cstdint>
#include <iterator>

#include "../Menu/SaveGameState.h"
#include "../Menu/LoadGameState.h"

#include "../Menu/MainMenuState.h"
#include "../Menu/NewBattleState.h"

namespace OpenXcom
{

Globe *currentGlobe = 0;
// coop: BasescapeState's guest-seat latch (BasescapeState.cpp :71); cleared before each view of the partner's base.
extern bool _coop_base_init;

namespace
{
// Layout of the host-wait dialog family (60/62/64) - issues #79/#81.
//
// These dialogs are strips that sit over a live geoscape/battlescape, so they
// are sized to their CONTENT: inner padding, one wrapped title, and one or two
// button rows. Nothing is positioned by absolute screen coordinate; every row
// is measured from the window, which is what keeps the margins even and the
// window cropped to what it actually holds.
const int kWaitW       = 216;  // shared with the other CoopState dialogs
const int kWaitPad     = 8;    // inner margin: border to content, all four sides
const int kWaitGap     = 6;    // between the title and a row, and between rows
const int kWaitBtnH    = 17;   // _btnBack's stock height; the pair matches it
const int kWaitBtnW    = 99;   // two of these + kWaitGap fit the padded width
const int kWaitActionW = 100;  // BEGIN, centered on its own row
const int kWaitTitleH  = 22;   // two small wrapped lines
const int kWaitCenterY = 100;  // the dialogs stay centered on this line
const int kHoldTitleH  = 26;   // the second player's hold (65/68): two small wrapped lines, more when the text needs them

// issue #91: how long the client sits in the resume hold, with the host provably
// back on its geoscape, before it stops waiting for a release that is not coming.
// Counted in 500ms think gates, so 40 == ~20s.
const int kHoldGiveUpTicks = 40;
// The peer counts as "on the geoscape" if its `time` heartbeat is this fresh. Same
// grace the host uses to freeze the shared clock on a quiet peer
// (GeoscapeState::timeAdvance), and comfortably above the 100 ms heartbeat gap.
const Uint32 kPeerLiveGraceMs = 1000;

// padding, title, one button row, padding. ONE row is all these dialogs ever
// need: the escape hatch and the BEGIN action are mutually exclusive
// (see setWaitAction), so the window never has to grow or leave a hole.
const int kWaitH = kWaitPad + kWaitTitleH + kWaitGap + kWaitBtnH + kWaitPad;
// the same with a second row, for CANCEL
const int kLeaveH = kWaitH + kWaitGap + kWaitBtnH;
}

/// Room for the reason below the one-line title of a 160 pixel high window.
static void makeRoomForReason(Text* title)
{
	title->setSmall();
	title->setVerticalAlign(ALIGN_MIDDLE);
	title->setY(title->getY() - 38);
	title->setHeight(72);
}

/**
 * Initializes all the elements in the Pause window.
 * @param game Pointer to the core game.
 * @param origin Game section that originated this state.
 */
CoopState::CoopState(int state, int value, const std::string& text) : _value(value)
{
	_screen = false;

	global_state = state;
	// the game's push line names the class only; several flakes turn on WHICH dialog was up
	Log(LOG_INFO) << "[coop-dialog] open code=" << state << " value=" << value;

	int x = 20;

	if (state == COOP_DLG_BATTLE_DOWNLOAD)
	{
		// coop: room for two wrapped lines - who started the mission, and how much of the battle has arrived
		_window = new Window(this, 216, 160, x, 20, POPUP_BOTH);
		_txtTitle = new Text(206, 40, x + 5, 80);
	}
	else if (state == COOP_DLG_CLIENT_HOLD || state == COOP_DLG_CLIENT_RESUME_HOLD)
	{
		// compact variant: a third of the standard height, vertically
		// centered, with room for two small wrapped lines (no button)
		_window = new Window(this, 216, 54, x, 73, POPUP_BOTH);
		_txtTitle = new Text(206, kHoldTitleH, x + 5, 88);
	}
	else if (isHostWaitDialog(state) || state == COOP_DLG_WAIT_OTHERS)
	{
		// One content-sized strip for the whole host-wait family (60/62/64), and for a client's wait for other players:
		// padding, a wrapped title, and a single button row that holds either
		// the escape hatch or the dialog's own action - never both.
		_window = new Window(this, kWaitW, kWaitH, x,
							 kWaitCenterY - kWaitH / 2, POPUP_BOTH);
		_txtTitle = new Text(kWaitW - 2 * kWaitPad, kWaitTitleH, x + kWaitPad,
							 kWaitCenterY - kWaitH / 2 + kWaitPad);
	}
	else if (state == COOP_DLG_LEAVE_CAMPAIGN)
	{
		_window = new Window(this, kWaitW, kLeaveH, x,
							 kWaitCenterY - kLeaveH / 2, POPUP_BOTH);
		_txtTitle = new Text(kWaitW - 2 * kWaitPad, kWaitTitleH, x + kWaitPad,
							 kWaitCenterY - kLeaveH / 2 + kWaitPad);
	}
	else if (state == COOP_DLG_SHARED_FAIL || state == COOP_DLG_HOST_FAILED || state == COOP_DLG_INVALID_PORT || state == COOP_DLG_NO_ADDRESS || state == COOP_DLG_NO_PLAYER_NAME || state == COOP_DLG_MAP_FILE_MISSING || state == 440 || state == 16)
	{
		// the connection failures (440, 16, COOP_DLG_HOST_FAILED) carry the reason the network threads noted
		// The host's rejection reason is a full sentence (a translated
		// STR_ id or a raw validator message), so give the title room to wrap
		// instead of the standard one-liner strip.
		_window = new Window(this, 216, 160, x, 20, POPUP_BOTH);
		_txtTitle = new Text(206, 72, x + 5, 62);
	}
	else if (state == COOP_DLG_CONFIRM_EQUIP_CRAFT)
	{
		// content-sized confirm: a wrapped question plus one YES/NO row,
		// horizontally centered instead of the legacy x=20 strip
		_window = new Window(this, 216, 96, 52, 52, POPUP_BOTH);
		_txtTitle = new Text(196, 44, 62, 62);
	}
	else if (state == COOP_DLG_NOT_READY || state == COOP_DLG_PLAYER_HAS_LEFT)
	{
		// the same notice with room for the names of three players
		_window = new Window(this, 216, 82, 52, 59, POPUP_BOTH);
		_txtTitle = new Text(196, 36, 62, 69);
	}
	else if (state == COOP_DLG_VOTE_COOLDOWN || state == COOP_DLG_XCOM_RETREATED || state == COOP_DLG_ALIENS_SURRENDERED)
	{
		// content-sized notice: two wrapped lines plus a single OK row
		_window = new Window(this, 216, 64, 52, 68, POPUP_BOTH);
		_txtTitle = new Text(196, 18, 62, 78);
	}
	else if (state == COOP_DLG_CONFIRM_DISCONNECT)
	{
		// a question over the resume hold, just large enough to cover that window
		_window = new Window(this, 216, 64, x, 68, POPUP_BOTH);
		_txtTitle = new Text(206, 9, x + 5, 82);
	}
	else if (state == COOP_DLG_JOIN_LEAVES_BATTLE)
	{
		// the same question window with two lines, centered over the server list or the Direct Connect window
		x = 52;
		_window = new Window(this, 216, 64, x, 68, POPUP_BOTH);
		_txtTitle = new Text(206, 18, x + 5, 76);
	}
	else
	{
		_window = new Window(this, 216, 160, x, 20, POPUP_BOTH);
		_txtTitle = new Text(206, 17, x + 5, 100);
	}
	_btnBack = new TextButton(100, 17, x + 55, 150);
	_btnYes = new TextButton(80, 20, 40, 150);
	// issues #79/#81: the host's escape hatch, side by side under the wait
	// message. layoutWaitRows() places them; hidden everywhere else.
	_btnSaveQuit = new TextButton(kWaitBtnW, kWaitBtnH, x + kWaitPad, 150);
	_btnAbandon = new TextButton(kWaitBtnW, kWaitBtnH, x + kWaitPad, 150);

	// Set palette
	setInterface("pauseMenu", false, _game->getSavedGame() ? _game->getSavedGame()->getSavedBattle() : 0);

	add(_window, "window", "pauseMenu");
	add(_txtTitle, "text", "pauseMenu");
	add(_btnBack, "button", "pauseMenu");
	add(_btnYes, "button", "pauseMenu");
	add(_btnSaveQuit, "button", "pauseMenu");
	add(_btnAbandon, "button", "pauseMenu");

	centerAllSurfaces();

	// Set up objects
	setWindowBackground(_window, "pauseMenu");

	_origin = OPT_GEOSCAPE;

	if (_game->getSavedGame())
	{
		if (_game->getSavedGame()->getSavedBattle())
		{

			applyBattlescapeTheme("pauseMenu");
			_origin = OPT_BATTLESCAPE;

		}
	}

	_txtTitle->setAlign(ALIGN_CENTER);
	_txtTitle->setBig();
	_txtTitle->setText("WAIT");

	_btnBack->setVisible(false);
	_btnYes->setVisible(false);
	_btnSaveQuit->setVisible(false);
	_btnAbandon->setVisible(false);


	_btnBack->setText(tr("OK"));
	_btnBack->onMouseClick((ActionHandler)&CoopState::previous);

	_btnYes->setText(tr("STR_YES"));
	_btnYes->onMouseClick((ActionHandler)&CoopState::btnYesClick);
	_btnYes->onKeyboardPress((ActionHandler)&CoopState::btnYesClick, Options::keyOk);

	_btnSaveQuit->setText("SAVE & QUIT");
	_btnSaveQuit->onMouseClick((ActionHandler)&CoopState::btnSaveQuitClick);

	_btnAbandon->setText("ABANDON GAME");
	_btnAbandon->onMouseClick((ActionHandler)&CoopState::btnAbandonClick);

	// HostLoadProgress (client)
	if (isWorldDownloadDialog(state))
	{
		_game->getCoopMod()->load_state = "Downloading map";

		_txtTitle->setText(_game->getCoopMod()->load_state + "...");

		_btnBack->setText("Disconnect");
		_btnBack->setVisible(true);

		// Fresh load-wait dialog, clear any stale busy signal so the
		// first host reply drives the retry state machine cleanly.
		connectionTCP::loadProgressBusy = false;
	}

	// THE single SHARED command-rejection dialog. Every command failure
	// path reaches this through SharedEcon::showFail, on the replica (from
	// shared_fail) and on the host (its own command failing validation). The text is
	// the host validator's reason, already translated by showFail - same
	// static-string idiom as the join-refusal dialog (63) above.
	if (state == COOP_DLG_SHARED_FAIL)
	{
		_txtTitle->setSmall();
		_txtTitle->setWordWrap(true);
		_txtTitle->setText(connectionTCP::sharedFailReason.empty()
							   ? "The host rejected your command."
							   : connectionTCP::sharedFailReason);

		_btnBack->setText(tr("OK"));
		_btnBack->setVisible(true);
	}

	if (state == COOP_DLG_INVALID_PORT || state == COOP_DLG_NO_ADDRESS || state == COOP_DLG_NO_PLAYER_NAME)
	{
		_txtTitle->setSmall();
		_txtTitle->setWordWrap(true);
		_txtTitle->setText(tr(state == COOP_DLG_INVALID_PORT ? "STR_COOP_INVALID_PORT"
			: state == COOP_DLG_NO_ADDRESS ? "STR_COOP_NO_ADDRESS" : "STR_COOP_NO_PLAYER_NAME"));

		_btnBack->setText(tr("OK"));
		_btnBack->setVisible(true);
	}

	// The host window's CANCEL over a campaign that ran here: the wait dialogs' two ways out, and a way back.
	if (state == COOP_DLG_LEAVE_CAMPAIGN)
	{
		_txtTitle->setSmall();
		_txtTitle->setWordWrap(true);
		_txtTitle->setText(tr("STR_COOP_LEAVE_RUNNING_CAMPAIGN"));

		layoutWaitRows(false);
		_btnSaveQuit->setVisible(true);
		_btnAbandon->setVisible(true);

		_btnBack->setText(tr("STR_CANCEL"));
		_btnBack->onKeyboardPress((ActionHandler)&CoopState::previous, Options::keyCancel);
		_btnBack->setX(_window->getX() + (kWaitW - kWaitActionW) / 2);
		_btnBack->setY(_btnSaveQuit->getY() + kWaitBtnH + kWaitGap);
		_btnBack->setVisible(true);
	}

	// Custom Battle: equipment is shared against one fixed craft type. The host
	// confirms this irreversible session transition before the equipment screen
	// is opened and before clients receive their EQUIP CRAFT lobby button.
	if (state == COOP_DLG_CONFIRM_EQUIP_CRAFT)
	{
		_txtTitle->setSmall();
		_txtTitle->setWordWrap(true);
		_txtTitle->setAlign(ALIGN_CENTER);
		_txtTitle->setText(
			"Open EQUIP CRAFT?\n\n"
			"The selected craft will be locked for this multiplayer session.");

		_btnYes->setX(72);
		_btnYes->setY(118);
		_btnYes->setWidth(80);
		_btnYes->setHeight(20);
		_btnYes->setVisible(true);

		_btnBack->setText(tr("STR_NO"));
		_btnBack->setX(168);
		_btnBack->setY(118);
		_btnBack->setWidth(80);
		_btnBack->setHeight(20);
		_btnBack->setVisible(true);
	}

	if (state == COOP_DLG_CONFIRM_DISCONNECT || state == COOP_DLG_JOIN_LEAVES_BATTLE)
	{
		_txtTitle->setSmall();
		_txtTitle->setText(tr(state == COOP_DLG_CONFIRM_DISCONNECT ? "STR_COOP_DISCONNECT_QUESTION" : "STR_COOP_JOIN_LEAVES_BATTLE"));

		_btnYes->setX(_window->getX() + 20);
		_btnYes->setY(_window->getY() + 34);
		_btnYes->setVisible(true);

		_btnBack->setText(tr("STR_NO"));
		_btnBack->onKeyboardPress((ActionHandler)&CoopState::previous, Options::keyCancel);
		_btnBack->setX(_window->getX() + 116);
		_btnBack->setY(_window->getY() + 34);
		_btnBack->setWidth(80);
		_btnBack->setHeight(20);
		_btnBack->setVisible(true);
	}

	// A player may start at most one vote every 30 seconds. The host sends the
	// authoritative remaining time, and this ordinary CoopState explains why
	// the new vote request was rejected.
	if (state == COOP_DLG_VOTE_COOLDOWN)
	{
		const int seconds = std::max(1, _value);
		_txtTitle->setSmall();
		_txtTitle->setWordWrap(true);
		_txtTitle->setAlign(ALIGN_CENTER);
		_txtTitle->setText(
			"Please wait " + std::to_string(seconds)
			+ (seconds == 1 ? " second" : " seconds")
			+ " before starting another vote.");

		_btnBack->setText(tr("OK"));
		_btnBack->setX(110);
		_btnBack->setY(105);
		_btnBack->setVisible(true);
	}

	if (state == COOP_DLG_NOT_READY || state == COOP_DLG_PLAYER_HAS_LEFT)
	{
		_txtTitle->setSmall();
		_txtTitle->setWordWrap(true);
		_txtTitle->setText(state == COOP_DLG_PLAYER_HAS_LEFT ? CoopLobby::leftText(_game)
			: std::string(tr("STR_COOP_LOBBY_BATTLE_NEEDS_READY").arg(CoopLobby::notReadyNames(_game))));

		_btnBack->setText(tr("OK"));
		_btnBack->setX(110);
		_btnBack->setY(114);
		_btnBack->setVisible(true);
	}

	if (state == COOP_DLG_XCOM_RETREATED || state == COOP_DLG_ALIENS_SURRENDERED)
	{
		_txtTitle->setSmall();
		_txtTitle->setWordWrap(true);
		_txtTitle->setAlign(ALIGN_CENTER);
		_txtTitle->setText(tr(state == COOP_DLG_XCOM_RETREATED ? "STR_COOP_XCOM_HAS_LEFT" : "STR_COOP_ALIENS_HAVE_SURRENDERED"));

		_btnBack->setText(tr("STR_OK"));
		_btnBack->setX(110);
		_btnBack->setY(105);
		_btnBack->setVisible(true);
	}

	// Quarantined coop battle-entry/battle-resume choreography: every stub site pushes this
	// instead of starting/resuming a coop battle. OK falls through to the default
	// _game->popState() in previous(), so the caller's own return (to geoscape or
	// lobby) is what the player sees underneath.
	if (state == COOP_DLG_BATTLE_UNAVAILABLE)
	{
		_txtTitle->setSmall();
		_txtTitle->setWordWrap(true);
		_txtTitle->setAlign(ALIGN_CENTER);
		_txtTitle->setText("Coop battles are unavailable in this build.");

		_btnBack->setText(tr("OK"));
		_btnBack->setVisible(true);
	}

	// A map file of the battle is missing on this player's machine, or on the other player's.
	if (state == COOP_DLG_MAP_FILE_MISSING)
	{
		_txtTitle->setSmall();
		_txtTitle->setWordWrap(true);
		_txtTitle->setVerticalAlign(ALIGN_MIDDLE);
		_txtTitle->setText(text);
		_btnBack->setText(tr(value == 1 ? "STR_COOP_DISCONNECT" : "OK"));
		_btnBack->setVisible(true);
	}

	// Transfer or purchase failed
	if (state == 551)
	{

		_txtTitle->setSmall();
		_txtTitle->setText("The items could not be sent.");

		_btnBack->setText(tr("OK"));
		_btnBack->setVisible(true);
	}

	if (state == 552)
	{

		_txtTitle->setSmall();
		_txtTitle->setText("Failed to remove items from your base.");

		_btnBack->setText(tr("OK"));
		_btnBack->setVisible(true);
	}

	if (state == 553)
	{

		_txtTitle->setSmall();
		_txtTitle->setText("Base not found for transferring items.");

		_btnBack->setText(tr("OK"));
		_btnBack->setVisible(true);
	}

	// save error
	if (state == 994)
	{

		_txtTitle->setSmall();
		_txtTitle->setText("Save failed (FILE), please try again.");

		_btnBack->setText(tr("OK"));
		_btnBack->setVisible(true);

	}

	// Warning: logPacketMessages is enabled
	if (state == 942)
	{
		_txtTitle->setSmall();
		_txtTitle->setText("Disable Write packet messages to log files\n to avoid latency or crashes.");
		_btnBack->setText(tr("OK"));
		_btnBack->setVisible(true);
	}

	// save error 2
	if (state == 995)
	{

		_txtTitle->setSmall();
		_txtTitle->setText("Save failed (MEMORY), please try again.");

		_btnBack->setText(tr("OK"));
		_btnBack->setVisible(true);
	}

	// refused by a join gate (roster / duplicate name)
	if (state == 63)
	{
		_txtTitle->setSmall();
		_txtTitle->setText(connectionTCP::joinRefusalReason.empty()
							   ? "You are not a player in this campaign."
							   : connectionTCP::joinRefusalReason);

		_btnBack->setText(tr("OK"));
		_btnBack->setVisible(true);
	}

	// Host waits on a peer: resuming players finishing their load
	// and a mid-session drop waiting for a reconnect are the SAME
	// dialog - see COOP_DLG_WAIT_PLAYERS. Wording comes from waitingTitle(), so
	// it follows the peer instead of the push site; the shared host-wait block
	// below does the rest. It closes by itself once everybody is here (think()).
	if (state == COOP_DLG_WAIT_PLAYERS)
	{
		wentOnByItself = false;
	}

	// non-host player finished early (base placed / world loaded) and holds
	// with frozen time until the host resumes the campaign
	if (state == COOP_DLG_CLIENT_HOLD || state == COOP_DLG_CLIENT_RESUME_HOLD)
	{
		_txtTitle->setSmall();
		_txtTitle->setWordWrap(true);
		// fresh new-campaign base building vs. a mid-session rejoin: same hold,
		// different reason. The rejoining client's bases already exist - it is
		// only waiting for the host to un-freeze the session.
		if (state == COOP_DLG_CLIENT_RESUME_HOLD)
		{
			const std::string others = CoopAbsence::text(_game->getLanguage(), CoopAbsence::others());
			setHoldTitle(others.empty() ? "Waiting for host to resume the game." : others);
			// this window shows no button, so its text takes the cancel key
			_txtTitle->onKeyboardPress((ActionHandler)&CoopState::resumeHoldCancelPress, Options::keyCancel);
		}
		else
		{
			_txtTitle->setText(basesHoldTitle());
			_txtTitle->setHeight(std::max(_txtTitle->getHeight(), _txtTitle->getTextHeight()));
		}

		_btnBack->setVisible(false);

		// consume any stale release from a previous hold
		connectionTCP::session.consumeCampaignBegun();
	}

	// a client that plays reads whom the game waits for, and may leave
	if (state == COOP_DLG_WAIT_OTHERS)
	{
		_txtTitle->setSmall();
		_txtTitle->setWordWrap(true);
		_txtTitle->setVerticalAlign(ALIGN_MIDDLE);
		_txtTitle->setText(CoopAbsence::text(_game->getLanguage(), CoopAbsence::waitedFor()));
		_btnBack->setText(tr("STR_COOP_DISCONNECT"));
		_btnBack->onKeyboardPress((ActionHandler)&CoopState::previous, Options::keyCancel);
		_btnBack->setVisible(true);
		layoutWaitRows(true);
	}

	// the host identity is locked to the save
	if (state == COOP_DLG_HOST_NOT_OWNER)
	{
		std::string owner = "its creator";
		if (_game->getSavedGame() && !_game->getSavedGame()->getCoopPlayers().empty())
		{
			owner = _game->getSavedGame()->getCoopPlayers()[0];
		}
		_txtTitle->setSmall();
		_txtTitle->setText("This campaign can only be hosted by " + owner + ".");

		_btnBack->setText(tr("OK"));
		_btnBack->setVisible(true);
	}

	// solo campaigns can never be hosted as co-op
	if (state == 61)
	{
		_txtTitle->setSmall();
		_txtTitle->setText("This is a solo campaign. Co-op campaigns are created from the New Game menu.");

		_btnBack->setText(tr("OK"));
		_btnBack->setVisible(true);
	}

	// new-campaign base building: host waits until every player has placed
	// a base; the button turns into RESUME when they have
	if (state == COOP_DLG_WAIT_BASES)
	{
		_btnBack->setText(alienHostBaseWait() ? "RESUME" : "BEGIN");
	}

	// issues #79/#81: every HOST-side campaign wait blocks on a peer that may
	// never come back (a client that quit, crashed, or simply never joined).
	// Without an exit the host is trapped in the dialog and cannot even save.
	// Both buttons are live from the first frame - they must work precisely
	// when nothing else on this dialog does.
	if (isHostWaitDialog(state))
	{
		// one title treatment for the family: small, wrapped, and centered in
		// its box so a one-line message doesn't hang off the top of it
		_txtTitle->setSmall();
		_txtTitle->setWordWrap(true);
		_txtTitle->setVerticalAlign(ALIGN_MIDDLE);

		// wording, visibility and layout all come from the one state machine
		setWaitAction(state != COOP_DLG_WAIT_PLAYERS && waitSatisfied());
	}

	// Main campaign base defense
	if (state == 77)
	{

		_txtTitle->setText(CoopNames::sentence(_game->getLanguage(), "STR_COOP_WAITING_FOR", "STR_COOP_WAITING_FOR_RECONNECT_ANY", waitedPlayers()));
		fitTitle();

		_btnBack->setText("Disconnect");
		_btnBack->setVisible(true);

		Json::Value obj;
		obj["state"] = "sendCraft";
		_game->getCoopMod()->sendTCPPacketData(obj.toStyledString());

	}

	if (state == 88)
	{
		_txtTitle->setText(CoopNames::sentence(_game->getLanguage(), "STR_COOP_WAITING_FOR", "STR_COOP_WAITING_FOR_RECONNECT_ANY", waitedPlayers()));
		fitTitle();

		_btnBack->setText("Disconnect");
		_btnBack->setVisible(true);


		// coop new  battle
		if (_game->getCoopMod()->getCoopCampaign() == false && _game->getCoopMod()->getCoopStatic() == true)
		{

			Base* selected_base = _game->getSavedGame()->getSelectedBase();

			for (auto* soldier : *selected_base->getSoldiers())
			{

				// new coop soldier
				if (soldier->getCraft())
				{

					soldier->setCoopBase(selected_base->_coop_base_id);
					soldier->setCoopCraft(soldier->getCraft()->getId());
					soldier->setCoopCraftType(soldier->getCraft()->getType());
				}
				else
				{

					soldier->setCoopBase(-1);
					// clear the persisted seat too, or a soldier taken off the craft is
					// re-seated from the stale id when the co-op base is next rebuilt
					// (the sibling block below already does this).
					soldier->setCoopCraft(-1);
					soldier->setCoopCraftType("");
				}
			}
		}

		Json::Value obj;
		obj["state"] = "sendCraft";
		_game->getCoopMod()->sendTCPPacketData(obj.toStyledString());

	}

	if (state == 0)
	{
	}

	if (state == 99)
	{
		_txtTitle->setSmall();
		_txtTitle->setText("Completed Research by\n " + _game->getCoopMod()->getCurrentClientName() + ".");
		_btnBack->setVisible(true);
	}

	if (state == 150)
	{
		_txtTitle->setSmall();
		_txtTitle->setText("Items received from " + _game->getCoopMod()->getCurrentClientName() + ".\nTransferred to " + _game->getCoopMod()->current_base_name + " base.");
		_btnBack->setVisible(true);
	}

	// base orig
	if (state == 66)
	{
		_txtTitle->setSmall();
		_txtTitle->setText("Go to Geoscape to begin the co-op mission.");
		_btnBack->setVisible(true);
	}

	// coop: the host's battle streaming in (an accepted battle_offer) - think() shows the received share
	if (state == COOP_DLG_BATTLE_DOWNLOAD)
	{
		_txtTitle->setSmall();
		_txtTitle->setWordWrap(true);
		_txtTitle->setText(battleDownloadTitle(0, "..."));
		_btnBack->setText("Disconnect");
		_btnBack->setVisible(true);
	}

	// coop: the campaign debriefing's OK waits for the host's post-battle world
	if (state == COOP_DLG_CAMPAIGN_RETURN)
	{
		_txtTitle->setText("Loading campaign...");
		_btnBack->setText("Disconnect");
		_btnBack->setVisible(true);
	}

	// DOWNLOAD MAP
	if (state == 1)
	{
		_txtTitle->setText("Downloading map...");
		_btnBack->setText("Disconnect");
		_btnBack->setVisible(true);

	}

	// CLIENT WAITING
	if (state == 3)
	{
		_txtTitle->setText(CoopNames::sentence(_game->getLanguage(), "STR_COOP_WAITING_FOR", "STR_COOP_WAITING_FOR_RECONNECT_ANY", waitedPlayers()));
		fitTitle();

		_btnBack->setText("Disconnect");
		_btnBack->setVisible(true);

	}

	// CLIENT DATA
	if (state == 4)
	{

		// coop new  battle
		if (_game->getCoopMod()->getCoopCampaign() == false && _game->getCoopMod()->getCoopStatic() == true)
		{

			Base* selected_base = _game->getSavedGame()->getSelectedBase();

			for (auto* soldier : *selected_base->getSoldiers())
			{

				// new coop soldier
				if (soldier->getCraft())
				{

					soldier->setCoopBase(selected_base->_coop_base_id);
					soldier->setCoopName(soldier->getName());
					soldier->setCoopCraft(soldier->getCraft()->getId());
					soldier->setCoopCraftType(soldier->getCraft()->getType());
				}
				else
				{

					soldier->setCoopBase(-1);
					soldier->setCoopCraft(-1);
					soldier->setCoopCraftType("");
				}

			}

		}

		_game->getCoopMod()->load_state = "Please wait";

		_txtTitle->setText(_game->getCoopMod()->load_state + "...");

		_btnBack->setText("Disconnect");
		_btnBack->setVisible(true);

	}



	if (state == 100)
	{
		_txtTitle->setVisible(true);
		_txtTitle->setText("PLayer Connected!");
	}

	// TCP
	if (state == 15)
	{
		_txtTitle->setText("Connecting...");
		_btnBack->setVisible(true);
		_btnBack->setText(tr("STR_CANCEL_UC"));

	}

	// WRONG PASSWORD
	if (state == 441)
	{

		connectionTCP::forceCloseCoopStateMenu = true;

		_txtTitle->setSmall();
		_txtTitle->setText("Incorrect password.\nConnection closed.");
		_btnBack->setVisible(true);
		_game->getCoopMod()->setServerOwner(false);
		_game->getCoopMod()->disconnectTCP();

	}

	// SERVER ERROR
	if (state == 440)
	{

		const std::string reason = coopTakeConnectFailure();
		// The second player of a running custom battle loses the host's battle with the connection, whatever window lies over
		// it. Read before the teardown. A campaign's second player is on the way to the main menu after it.
		_leavesHostsBattle = connectionTCP::session.role == CoopRole::Client && !_game->getCoopMod()->getCoopCampaign()
			&& _game->getSavedGame() && _game->getSavedGame()->getSavedBattle()
			&& !connectionTCP::session.joinsOverOwnBattle;
		_txtTitle->setSmall();
		_txtTitle->setWordWrap(true);
		_txtTitle->setVerticalAlign(ALIGN_MIDDLE);
		_txtTitle->setText(reason.empty() ? "Server error.\nConnection closed." : "Connection closed.\n\n" + reason);
		_btnBack->setVisible(true);
		_game->getCoopMod()->setServerOwner(false);
		_game->getCoopMod()->disconnectTCP();
		if (!_leavesHostsBattle)
			FeedbackLift::popUnderForm(_game); // coop: a report form on top stays on top

	}

	// this machine could not start hosting: the -6 arm (connectionTCP::updateCoopTask) has already left the lobby
	// the way the host's DISCONNECT does, so this dialog sits over the host window and OK just closes it
	if (state == COOP_DLG_HOST_FAILED)
	{
		const std::string reason = coopTakeConnectFailure();
		_txtTitle->setSmall();
		_txtTitle->setWordWrap(true);
		_txtTitle->setVerticalAlign(ALIGN_MIDDLE);
		const bool hasHeading = reason.find("\n\n") != std::string::npos;
		_txtTitle->setText(reason.empty() ? "Could not start hosting." : hasHeading ? reason : "Could not start hosting.\n\n" + reason);
		_btnBack->setText(tr("OK"));
		_btnBack->setVisible(true);
	}

	if (state == 16)
	{
		const std::string reason = coopTakeConnectFailure();
		if (reason.empty())
		{
			_txtTitle->setText("Cannot connect to server");
		}
		else
		{
			_txtTitle->setSmall();
			_txtTitle->setWordWrap(true);
			_txtTitle->setText("Cannot connect to the host.\n\n" + reason);
		}
		_txtTitle->setVerticalAlign(ALIGN_MIDDLE);
		_btnBack->setVisible(true);
		_game->getCoopMod()->disconnectTCP();
		FeedbackLift::popUnderForm(_game); // coop: a report form on top stays on top
	}

	if (state == 20)
	{
		const std::string why = coopConnectionEnd();
		if (!why.empty())
			makeRoomForReason(_txtTitle);
		_txtTitle->setText(why.empty() ? _game->getCoopMod()->getCurrentClientName() + " has left the server" : "Connection closed.\n\n" + why);
		fitTitle();
		_btnBack->setVisible(true);

		// disconnect: the lobby keeps the sides
		_game->getCoopMod()->disconnectTCP();
	}

	if (state == 21)
	{
		// Captured BEFORE disconnectTCP()
		// below - its own ctor-time call, per the comment at that function's
		// top - tears the client's authority/session down. State 21 exists
		// for exactly one reason (the host is gone), so any live battle
		// under it is HOST-LEFT asymmetry's own end: the survivor's OK below
		// (previous(), global_state==21) is the end-only control, and
		// `reason:"seatLeft"` is logged here the same as the client-left
		// survivor's ABANDON/SAVE&QUIT (CoopState::btnAbandonClick).
		const bool hadLiveBattle = _game->getSavedGame()
			&& _game->getSavedGame()->getSavedBattle() != nullptr;
		_ownBattleStays = hadLiveBattle && connectionTCP::session.joinsOverOwnBattle;
		connectionTCP::_coopGamemode = 0;
		std::string why = coopConnectionEnd();
		// the host's custom battle ended because this machine misses a map file: that window lies under this one now
		for (State* st : _game->getStates())
		{
			CoopState* cs = dynamic_cast<CoopState*>(st);
			if (cs && cs->getStateCode() == COOP_DLG_MAP_FILE_MISSING)
				why = cs->getTitleText();
		}
		// or because another player's game misses one, which this player has had no chance to read yet
		const std::string calledOff = coopTakeCalledOffText();
		if (!calledOff.empty())
			why = calledOff;
		if (!why.empty())
			makeRoomForReason(_txtTitle);
		_txtTitle->setText(why.empty() ? "Server connection lost" : "Server connection lost.\n\n" + why);
		_btnBack->setVisible(true);
		_game->getCoopMod()->disconnectTCP();
		if (hadLiveBattle && !_ownBattleStays)
		{
			Log(LOG_INFO) << "[coop] battle ended: reason=\"seatLeft\" (host connection lost, local teardown, no debrief)";
		}
	}

	// out of sync
	if (state == 999)
	{

		_txtTitle->setText("ERROR: Out Of Sync");
		_btnBack->setVisible(true);

		// disconnect
		connectionTCP::_coopGamemode = 0;
		_game->getCoopMod()->disconnectTCP();

	}

	// JSON ERROR
	if (state == 250)
	{

		_txtTitle->setText("ERROR: Invalid or corrupted packet data");
		_btnBack->setVisible(true);

		// disconnect
		connectionTCP::_coopGamemode = 0;
		_game->getCoopMod()->disconnectTCP();
	}

	// Mod Compatibility
	if (state == 1000)
	{
		_txtTitle->setSmall();
		_txtTitle->setText("Mod Compatibility Issue.\nMake sure that all players have the same mods.");
		_btnBack->setVisible(true);

		// disconnect
		connectionTCP::_coopGamemode = 0;
		_game->getCoopMod()->disconnectTCP();

		FeedbackLift::popUnderForm(_game); // coop: a report form on top stays on top

	}

	// new  battle
	if (state == 3000)
	{
		_txtTitle->setSmall();
		_txtTitle->setText("Please click the 'New Battle' button\n in the main menu to join the session.");
		_btnBack->setVisible(true);

		// disconnect
		connectionTCP::_coopGamemode = 0;
		_game->getCoopMod()->disconnectTCP();

		FeedbackLift::popUnderForm(_game); // coop: a report form on top stays on top
	}

	// Remove manually added server
	if (state == 1234)
	{

		std::string message =
			"Remove this manually added server?\n\n"
			"Removes it from your saved server list.";

		_txtTitle->setSmall();
		_txtTitle->setText(message);
		_btnBack->setVisible(true);

		_btnBack->setText(tr("STR_NO"));

		_btnBack->setX(136);
		_btnBack->setY(150);
		_btnBack->setWidth(80);
		_btnBack->setHeight(20);

		_txtTitle->setHeight(40);
		_txtTitle->setY(80);

		_btnYes->setVisible(true);

	}

	// The second player asked for a save: the host holds the only one
	if (state == 123)
	{
		_txtTitle->setSmall();
		_txtTitle->setWordWrap(true);
		_txtTitle->setHeight(40);
		_txtTitle->setY(_txtTitle->getY() - 20);
		_txtTitle->setText(tr("STR_COOP_CLIENT_CANNOT_SAVE"));

		_btnBack->setText(tr("STR_OK"));
		_btnBack->setVisible(true);
	}

}

/**
 *
 */
CoopState::~CoopState()
{
}

/**
 * Activates the dialog.
 */
void CoopState::init()
{
	State::init();

	// Open the world download dialog first and only then ask the host for the
	// world. One request per dialog: a later init() is only the dialog coming
	// back to the top of the stack.
	if (_downloadRequestedState == global_state)
	{
		return;
	}
	if (global_state == COOP_DLG_WORLD_DOWNLOAD)
	{
		_downloadRequestedState = global_state;
		_game->getCoopMod()->load_state = "Downloading map";
		_game->getCoopMod()->sendTCPPacketData("{\"state\" : \"request_load_progress\"}");
	}
}

void CoopState::requestCampaignWorld()
{
	global_state = COOP_DLG_WORLD_DOWNLOAD;
	_downloadRequestedState = global_state;
	_game->getCoopMod()->load_state = "Downloading map";
	_txtTitle->setText("Downloading map...");
	_game->getCoopMod()->sendTCPPacketData("{\"state\" : \"request_load_progress\"}");
}

/// "." / ".." / "..." padded with spaces to three characters.
static std::string loadingDots(const char* dots)
{
	std::string d = dots ? dots : "";
	while (d.size() < 3)
		d += ' ';
	return d;
}

std::string CoopState::battleDownloadTitle(int percent, const char* dots) const
{
	std::string host = CoopPlayers::name(0);
	if (host.empty())
		host = "The host";
	// the moving dots last, padded to three, so the line around them stays put as they move
	return host + " is starting a mission\nLoading battle " + std::to_string(percent) + "%" + loadingDots(dots);
}

std::string CoopState::getTitleText() const
{
	return _txtTitle ? _txtTitle->getText() : "";
}

std::string CoopState::getBackText() const
{
	return _btnBack ? _btnBack->getText() : "";
}

bool CoopState::isBackVisible() const
{
	return _btnBack && _btnBack->getVisible();
}

int CoopState::getWindowHeight() const
{
	return _window ? _window->getHeight() : 0;
}

/**
 * Issues #79/#81: place the rows of a host-wait dialog, measured from the
 * window itself. centerAllSurfaces has already shifted every surface by the
 * screen delta, so working off _window->getX()/getY() keeps the content pinned
 * to its own window at any display scale - an absolute setY would not.
 * Every widget already has its final SIZE from the constructor; this only moves
 * them, so nothing re-wraps or re-renders.
 * @param withAction The row holds BEGIN rather than the escape hatch.
 */
void CoopState::layoutWaitRows(bool withAction)
{
	// two lines, or as many as the title has
	const int titleH = std::max(kWaitTitleH, _txtTitle->getTextHeight());
	const int windowH = kWaitH + titleH - kWaitTitleH;
	if (_window->getHeight() != windowH)
	{
		_window->setHeight(windowH);
		_window->setY(kWaitCenterY - windowH / 2);
		_txtTitle->setHeight(titleH);
	}
	const int wx = _window->getX();
	const int wy = _window->getY();
	const int row = wy + kWaitPad + titleH + kWaitGap;

	_txtTitle->setX(wx + kWaitPad);
	_txtTitle->setY(wy + kWaitPad);

	if (withAction)
	{
		_btnBack->setX(wx + (kWaitW - kWaitActionW) / 2);
		_btnBack->setY(row);
	}
	else
	{
		_btnSaveQuit->setX(wx + kWaitPad);
		_btnSaveQuit->setY(row);
		_btnAbandon->setX(wx + kWaitW - kWaitPad - kWaitBtnW);
		_btnAbandon->setY(row);
	}
}

/**
 * Issues #79/#81: switch a host-wait dialog between its two states.
 *
 * WAITING  the peer is missing, so there is nothing to BEGIN and the
 *          only useful actions are leaving - SAVE & QUIT / ABANDON GAME.
 * READY    the peer is back, so the wait is over and quitting the campaign is
 *          not what this dialog is for; BEGIN is the only action. The wait for
 *          players who load or come back has none: it closes by itself.
 *
 * They are mutually exclusive, which is why one button row is enough. Driven
 * from think() in BOTH directions: a peer that drops again gets the escape
 * hatch back rather than being left with a BEGIN for nobody.
 */
/**
 * Issues #79/#81: what a host-wait dialog is waiting on, worded from the peer's
 * CURRENT presence rather than from whatever the push site assumed.
 *
 * This is why the resume-ack wait and the reconnect freeze are one dialog: they
 * only ever differed in this sentence, and the difference is a property of the
 * session, not of the two call sites. A client that drops while the host is
 * already waiting now re-words the dialog it is in - it used to keep claiming
 * the player was loading, because the freeze push was suppressed.
 */
std::string CoopState::waitingTitle() const
{
	const std::vector<std::string> names = waitedPlayers();
	const Language* lang = _game->getLanguage();
	// With three or four players a host that plays the aliens reads whose first base is missing too.
	if (global_state == COOP_DLG_WAIT_BASES && (!alienHostBaseWait() || _game->getSavedGame()->getCoopPlayers().size() > 2))
	{
		return CoopNames::sentence(lang, "STR_COOP_WAITING_FOR_BASES", "STR_COOP_WAITING_FOR_BASES_ANY", names);
	}
	CoopAbsent absent;
	if (harnessWaitedPlayers.empty())
		absent = CoopAbsence::others();
	// while somebody is missing at the start: who still places a first base loads nothing
	if (!absent.left.empty() || !absent.gone.empty())
		absent.loading.erase(std::remove_if(absent.loading.begin(), absent.loading.end(), [this](int seat) {
			return CoopSide::firstBaseMissing(_game->getSavedGame(), CoopPlayers::name(seat)); }), absent.loading.end());
	// coop: the repair's titles, above the lobby wording (the second player stays attached)
	if (const int repair = coopResyncTitleState())
	{
		if (repair == 1 && !absent.repairing.empty())
			return CoopAbsence::text(lang, absent);
		if (repair == 1)
			return CoopNames::sentence(lang, "STR_COOP_REPAIRING_WITH", "STR_COOP_REPAIRING", names);
		return "The battle could not be repaired.\nSave and quit, or abandon it.";
	}
	// the returned player's game cannot load the battle: its refusal is what the window waits on
	if (coopResumedOfferFailed() && !coopWaitsForMapFile().empty())
	{
		return coopWaitsForMapFile();
	}
	if (absent.empty() ? connectionTCP::session.clientInLobby : absent.left.empty() && absent.gone.empty())
	{
		return absent.empty() ? CoopNames::sentence(lang, "STR_COOP_WAITING_FOR_LOAD", "STR_COOP_WAITING_FOR_LOAD_ANY", names)
							  : CoopAbsence::text(lang, absent);
	}
	const HostRoomTrouble noRoom = hostRoomTrouble();
	if (!noRoom.textId.empty())
	{
		// whoever is not here, for whatever reason, has to reconnect and cannot
		absent.gone.insert(absent.gone.end(), absent.left.begin(), absent.left.end());
		std::sort(absent.gone.begin(), absent.gone.end());
		absent.left.clear();
	}
	const std::string reconnect = absent.empty()
		? CoopNames::sentence(lang, "STR_COOP_WAITING_FOR_RECONNECT", "STR_COOP_WAITING_FOR_RECONNECT_ANY", names)
		: CoopAbsence::text(lang, absent);
	if (!noRoom.textId.empty())
	{
		const std::string why = tr(noRoom.textId).arg(noRoom.detail);
		return std::string(tr("STR_COOP_NOBODY_CAN_JOIN").arg(why)) + "\n" + reconnect;
	}
	// A deliberate leave (battle_leave{reasonKey})
	// names itself instead of reading as a silent connection loss. Keeps
	// "to reconnect" in BOTH branches - existing dialog-wording assertions
	// (test_lobby_dialogs.py, test_resume_game_in_battle.py) only check for
	// that substring, never an exact match.
	if (!absent.left.empty())
		return reconnect;
	if (absent.empty() && coopBattleAuthority().peerLeftByChoice)
	{
		if (names.empty())
			return tr("STR_COOP_WAITING_FOR_LEFT_ANY");
		return tr("STR_COOP_WAITING_FOR_LEFT", (unsigned)names.size()).arg(CoopNames::list(lang, names));
	}
	const std::string why = coopConnectionEnd();
	return (why.empty() ? "" : why + "\n") + reconnect;
}

/**
 * A title that is wider than its one line gets the small font and as many lines as it needs, around the same middle.
 */
void CoopState::fitTitle()
{
	if (_txtTitle->getTextWidth() <= _txtTitle->getWidth())
		return;
	const int middle = _txtTitle->getY() + _txtTitle->getHeight() / 2;
	_txtTitle->setSmall();
	_txtTitle->setWordWrap(true);
	_txtTitle->setHeight(_txtTitle->getTextHeight());
	_txtTitle->setY(middle - _txtTitle->getHeight() / 2);
}

std::vector<std::string> CoopState::harnessWaitedPlayers;
bool CoopState::wentOnByItself = false;
bool CoopState::harnessKeepsWaiting = false;

/**
 * The names of the players this window waits for.
 */
std::vector<std::string> CoopState::waitedPlayers() const
{
	if (!harnessWaitedPlayers.empty())
		return harnessWaitedPlayers;
	// the first bases of a Separate campaign: the players who have none yet
	if (global_state == COOP_DLG_WAIT_BASES && _game->getCoopMod()->isSeparateCampaign())
	{
		const std::vector<std::string> noBase = SeparateEcon::playersWithoutBase(_game->getSavedGame());
		if (!noBase.empty())
			return noBase;
	}
	std::vector<std::string> open, others;
	for (int seat : CoopPlayers::others())
	{
		const CoopPlayer player = CoopPlayers::player(seat);
		if (player.name.empty())
			continue;
		others.push_back(player.name);
		if (!player.connected() || player.state == CoopPlayerState::Loading)
			open.push_back(player.name);
	}
	return open.empty() ? others : open; // everybody is in the game: the wait is for an answer
}

/**
 * The text of a player who has placed the first base: whose base is still missing, then that the host has to go on.
 * With two players the host sends no names.
 */
std::string CoopState::basesHoldTitle() const
{
	const CoopAbsent away = CoopAbsence::waitedFor();
	if (!away.left.empty() || !away.gone.empty())
		return CoopAbsence::text(_game->getLanguage(), away);
	std::vector<std::string> names = harnessWaitedPlayers;
	const bool known = !names.empty() || SeparateEcon::hostFirstBases(names);
	if (known && names.empty())
		return tr("STR_COOP_WAITING_FOR_BEGIN").arg(CoopPlayers::name(0));
	return CoopNames::sentence(_game->getLanguage(), "STR_COOP_WAITING_FOR_BASES", "STR_COOP_WAITING_FOR_BASES_ANY", names);
}

/**
 * Whether the host's wait for the first bases is open under this window.
 */
bool CoopState::liesOverBasesWait() const
{
	for (State *state : _game->getStates())
	{
		const CoopState *dialog = dynamic_cast<CoopState*>(state);
		if (dialog && dialog != this && dialog->global_state == COOP_DLG_WAIT_BASES)
			return true;
	}
	return false;
}

/**
 * The same dialog's wording once the wait is over.
 */
std::string CoopState::readyTitle() const
{
	if (alienHostBaseWait()) return "All players connected";
	return global_state == COOP_DLG_WAIT_BASES ? "All bases placed."
											   : "All players connected";
}

/**
 * The base-wait dialog of a host that plays the aliens on one world: it places no base of its own, so it uses the
 * words of the player wait.
 */
bool CoopState::alienHostBaseWait() const
{
	SavedGame* save = _game->getSavedGame();
	return global_state == COOP_DLG_WAIT_BASES && save && save->pvpOneWorldAlienHere();
}

/**
 * Is the thing this host-wait dialog waits for satisfied right now? Campaign
 * base placement waits until the authoritative host world contains a base of
 * every player; the player wait is answered by resume_ack.
 */
bool CoopState::waitSatisfied() const
{
	if (global_state == COOP_DLG_WAIT_BASES)
	{
		// the player list is complete since the start of the campaign, so nobody's base is forgotten. An alien player
		// never places one.
		if (_game->getCoopMod()->isSeparateCampaign() && _game->getSavedGame()->getCoopPlayers().size() > 2)
			return SeparateEcon::playersWithoutBase(_game->getSavedGame()).empty();
		// Two players, the client plays the aliens: the host's own base is the only one.
		if (connectionTCP::getCoopGamemode() == 2)
			return true;
		if ((_game->getCoopMod()->isSharedCampaign() || _game->getCoopMod()->isSeparateCampaign()))
		{
			const std::string owner = _game->getCoopMod()->getCurrentClientName();
			for (Base* base : *_game->getSavedGame()->getBases())
				if (base && base->isOwnedByPlayer(owner)) return true;
			return false;
		}
		return false;
	}
	// coop: the game never goes on over a refused or mismatched rejoin / repair - admission stays closed.
	if (!connectionTCP::session.resumeAck || coopResumedOfferFailed())
		return false;
	// one player is here again, another one may not be
	for (int seat : CoopPlayers::clients())
		if (!CoopPlayers::player(seat).playing())
			return false;
	return true;
}

void CoopState::setWaitAction(bool ready)
{
	_txtTitle->setText(ready ? readyTitle() : waitingTitle());

	_btnBack->setVisible(ready);
	_btnSaveQuit->setVisible(!ready);
	_btnAbandon->setVisible(!ready);

	layoutWaitRows(ready);
}

std::string CoopState::getSaveQuitText() const
{
	return _btnSaveQuit ? _btnSaveQuit->getText() : "";
}

bool CoopState::isSaveQuitVisible() const
{
	return _btnSaveQuit && _btnSaveQuit->getVisible();
}

std::string CoopState::getAbandonText() const
{
	return _btnAbandon ? _btnAbandon->getText() : "";
}

bool CoopState::isAbandonVisible() const
{
	return _btnAbandon && _btnAbandon->getVisible();
}

/**
 * The host has no RESUME after a failed repair, so nothing releases this hold any more: the words of the wait would be
 * wrong. The button sits inside the hold's small window, below the two lines.
 */
void CoopState::showRepairFailed()
{
	_holdGaveUp = true; // the give-up of a silent hold has nothing left to offer
	setHoldTitle(tr("STR_COOP_REPAIR_FAILED_HOLD"));
	_txtTitle->setY(_window->getY() + 8);
	_btnBack->setText(tr("STR_COOP_DISCONNECT"));
	_btnBack->setY(_window->getY() + 31);
	_btnBack->setVisible(true);
}

/**
 * The cancel key on the second player's resume hold asks whether to disconnect. Not once the hold shows its own button
 * (a failed repair, a release that never came), and not when the host's release is here: the hold closes by itself then.
 */
void CoopState::resumeHoldCancelPress(Action *)
{
	if (!isBackVisible() && !connectionTCP::session.campaignBegun)
	{
		_game->pushState(new CoopState(COOP_DLG_CONFIRM_DISCONNECT));
	}
}

/**
 * The resume hold is made for two lines. It grows around its middle for a longer text, and goes back afterwards.
 */
void CoopState::setHoldTitle(const std::string &title)
{
	if (_txtTitle->getText() == title)
		return;
	_txtTitle->setText(title);
	const int grow = std::max(kHoldTitleH, _txtTitle->getTextHeight()) - _txtTitle->getHeight();
	if (grow != 0)
	{
		_txtTitle->setHeight(_txtTitle->getHeight() + grow);
		_window->setHeight(_window->getHeight() + grow);
		_window->setY(_window->getY() - grow / 2);
		_txtTitle->setY(_txtTitle->getY() - grow / 2);
	}
}

CoopState *CoopState::resumeHoldBelow() const
{
	const std::list<State*> &states = _game->getStates();
	if (states.size() < 2 || states.back() != this)
	{
		return nullptr;
	}
	CoopState *below = dynamic_cast<CoopState*>(*std::prev(states.end(), 2));
	return below && (below->global_state == COOP_DLG_CLIENT_RESUME_HOLD || below->global_state == COOP_DLG_WAIT_OTHERS) ? below : nullptr;
}

void CoopState::think()
{

	State::think();

	// The disconnect question lives only as long as the window under it waits for the host. That window does not think
	// while the question covers it: once the question is gone it acts on the release, or shows its own button.
	if (global_state == COOP_DLG_CONFIRM_DISCONNECT)
	{
		const CoopState *hold = resumeHoldBelow();
		const bool waits = hold && (hold->global_state == COOP_DLG_WAIT_OTHERS ? !CoopAbsence::waitedFor().empty()
			: !hold->isBackVisible() && !connectionTCP::session.campaignBegun);
		if (!waits)
		{
			_game->popState();
		}
		return;
	}

	// another player left while this window was open or covered
	if (global_state == COOP_DLG_PLAYER_HAS_LEFT)
	{
		_txtTitle->setText(CoopLobby::leftText(_game));
		return;
	}

	if (global_state == COOP_DLG_WAIT_OTHERS)
	{
		const std::string title = CoopAbsence::text(_game->getLanguage(), CoopAbsence::waitedFor());
		if (title.empty())
		{
			_game->popState(); // everybody plays again
		}
		else if (title != _txtTitle->getText())
		{
			_txtTitle->setText(title);
			layoutWaitRows(true);
		}
		return;
	}

	// coop: the host plays the aliens and started no battle for this X-COM player's request: the "Waiting for" box closes
	// once it is the top state again and shows the reason, if any
	if (global_state == 3 && !_game->getStates().empty() && _game->getStates().back() == this)
	{
		std::string refusal;
		if (SeparateEcon::takeXcomBattleRefusal(&refusal))
		{
			Log(LOG_INFO) << "[coop] client: the waiting box closes - the host started no battle";
			_game->popState();
			if (!refusal.empty())
				_game->pushState(new CraftErrorState(0, refusal));
			return;
		}
	}

	// coop: the battle-download dialog lives exactly as long as the battle arrives. Once the blob has
	// loaded (the client's unwind normally removes this dialog first), was refused (corrupt) or the
	// handshake was torn down, it closes itself; while it arrives the title shows the received share.
	if (global_state == COOP_DLG_BATTLE_DOWNLOAD)
	{
		std::uint64_t have = 0, want = 0;
		if (!CoopHandshake::clientBlobProgress(&have, &want))
		{
			if (!_game->getStates().empty() && _game->getStates().back() == this)
			{
				Log(LOG_INFO) << "[coop-dialog] battle download closes - the battle no longer arrives";
				_game->popState();
			}
			return;
		}
		const int pct = want > 0 ? (int)std::min<std::uint64_t>(100, have * 100 / want) : 0;
		static const char* const kDots[] = { ".", "..", "..." };
		_txtTitle->setText(battleDownloadTitle(pct, kDots[(SDL_GetTicks() / 500) % 3]));
		return;
	}
	// coop: the campaign-return dialog lives while the debriefing's OK waits for the host's world; the leave for
	// the geoscape normally replaces the whole stack first.
	if (global_state == COOP_DLG_CAMPAIGN_RETURN)
	{
		if (!connectionTCP::coopCampaignReturnPending())
		{
			if (!_game->getStates().empty() && _game->getStates().back() == this)
			{
				Log(LOG_INFO) << "[coop-dialog] campaign return closes - nothing waits for the world";
				_game->popState();
			}
			return;
		}
		static const char* const kDots[] = { ".", "..", "..." };
		_txtTitle->setText("Loading campaign " + std::to_string(connectionTCP::coopCampaignReturnPercent()) + "%"
			+ loadingDots(kDots[(SDL_GetTicks() / 500) % 3]));
		return;
	}

	static Uint32 lastUpdate = 0;
	Uint32 now = SDL_GetTicks();

	if (now - lastUpdate >= 500)
	{

		lastUpdate = now;

		// Bounded retry when the host replies "busy" to the client's
		// request_load_progress. Without this the load-wait dialog (52) hangs
		// forever (no timeout). On the busy signal, wait ~2s then re-send; after
		// a bounded number of retries, fall back to the disconnect error UX.
		if (isWorldDownloadDialog(global_state))
		{
			const int kMaxLoadRetries = 15;
			if (connectionTCP::loadProgressBusy)
			{
				connectionTCP::loadProgressBusy = false;
				_loadWaitTicks = 4; // ~2s at the 500ms gate before retrying
				std::vector<std::string> noBase;
				_waitsForBases = SeparateEcon::hostFirstBases(noBase) && !noBase.empty();
				if (_waitsForBases)
					_loadRetries = 0; // the world comes when the host has placed its base, however long that takes
			}
			if (_loadWaitTicks > 0 && --_loadWaitTicks == 0)
			{
				if (_loadRetries < kMaxLoadRetries)
				{
					_loadRetries++;
					Json::Value root;
					root["state"] = "request_load_progress";
					_game->getCoopMod()->sendTCPPacketData(root.toStyledString());
					Log(LOG_INFO) << "[coop] load progress retry " << _loadRetries << "/" << kMaxLoadRetries;
				}
				else
				{
					_txtTitle->setSmall();
					_txtTitle->setText("Host is busy; could not load progress.");
					_btnBack->setText("Disconnect");
					_btnBack->setVisible(true);
				}
			}
		}

		// Force-close the co-op state menu
		if (connectionTCP::forceCloseCoopStateMenu == true && global_state == 15)
		{

			_game->popState();
	
		}

		if (global_state == 1)
		{

			if (state_counter == 0)
			{
				_txtTitle->setText("Downloading map.");
				state_counter = 1;
			}
			else if (state_counter == 1)
			{
				_txtTitle->setText("Downloading map..");
				state_counter = 2;
			}
			else if (state_counter == 2)
			{
				_txtTitle->setText("Downloading map...");
				state_counter = 0;
			}

		}
		else if (global_state == 4 || isWorldDownloadDialog(global_state))
		{

			// coop: the share of the world arriving on this machine, while a stream with a known size arrives
			static const char* const kDots[] = { ".", "..", "..." };
			const int pct = connectionTCP::coopStreamPercent();
			if (_waitsForBases && pct < 0 && isWorldDownloadDialog(global_state))
				_txtTitle->setText(basesHoldTitle());
			else
				_txtTitle->setText(_game->getCoopMod()->load_state + (pct >= 0 ? " " + std::to_string(pct) + "%" : "")
					+ (pct >= 0 ? loadingDots(kDots[state_counter]) : std::string(kDots[state_counter])));
			state_counter = (state_counter + 1) % 3;

		}
		else if (isHostWaitDialog(global_state))
		{

			// One poll for the whole family. Tracks BOTH directions: a peer that
			// drops after having been ready must get the escape hatch back, not
			// a BEGIN for somebody who is not there.
			const bool ready = waitSatisfied();
			const std::vector<int> loading = CoopPlayers::loading();
			std::vector<int> placing;
			for (int seat : loading)
				if (CoopSide::firstBaseMissing(_game->getSavedGame(), CoopPlayers::name(seat)))
					placing.push_back(seat);
			if (global_state == COOP_DLG_WAIT_PLAYERS && !loading.empty() && CoopPlayers::missing().empty()
				&& (placing.size() == loading.size() || SeparateEcon::hostPlacesFirstBase(_game->getSavedGame())))
			{
				// everybody is back, and who has no first base yet places it: only the wait for that base goes on. The
				// world can be sent to the others when this host has placed its own.
				CoopPlayersKeeper::setState(placing, CoopPlayerState::Playing);
				connectionTCP::session.sessionLive();
				_game->popState();
			}
			else if (ready && global_state == COOP_DLG_WAIT_PLAYERS)
			{
				// everybody is here and has loaded: the game goes on without a click
				if (liesOverBasesWait())
				{
					// the campaign has not begun: the window below waits for the first bases and has the BEGIN
					connectionTCP::session.sessionLive();
					_game->popState();
				}
				else if (!harnessKeepsWaiting)
				{
					wentOnByItself = true;
					letTheGameGoOn();
					_game->popState();
				}
			}
			else if (ready != _btnBack->getVisible())
			{
				setWaitAction(ready);
			}
			else if (!ready)
			{
				// still waiting, but WHO we are waiting on can change under us
				// (the loading client just dropped) - re-word in place
				_txtTitle->setText(waitingTitle());
				layoutWaitRows(false);
			}

		}
		else if (global_state == COOP_DLG_CLIENT_HOLD || global_state == COOP_DLG_CLIENT_RESUME_HOLD)
		{
			// another player may leave or come back while this one waits
			if (global_state == COOP_DLG_CLIENT_RESUME_HOLD && !_holdGaveUp && !connectionTCP::session.campaignBegun)
			{
				const std::string others = CoopAbsence::text(_game->getLanguage(), CoopAbsence::others());
				std::vector<std::string> noBase;
				const bool placing = SeparateEcon::hostFirstBases(noBase) && !noBase.empty(); // the campaign has not begun
				setHoldTitle(placing ? basesHoldTitle() : others.empty() ? "Waiting for host to resume the game." : others);
			}

			// released when the host begins/resumes the campaign
			if (connectionTCP::session.campaignBegun)
			{
				connectionTCP::session.consumeCampaignBegun();
				_game->popState();
			}
			else if (global_state == COOP_DLG_CLIENT_HOLD && _txtTitle->getText() != basesHoldTitle())
			{
				_txtTitle->setText(basesHoldTitle()); // one more player has a base, or a player has left
				_txtTitle->setHeight(std::max(_txtTitle->getHeight(), _txtTitle->getTextHeight()));
			}
			// issue #91: nothing else can release this dialog - it has no button and
			// no timeout - so a release that never comes freezes the client for good
			// while the host plays on. We can tell the two apart: only the TOP state
			// thinks, so a host still deliberating behind its own wait dialog emits no
			// `time` heartbeat, while a host that has moved on sends one every 100 ms.
			// Heartbeats arriving WHILE we are held mean no RESUME click is coming and
			// waiting longer cannot help - so stop waiting and let the player leave.
			// Only the streamed-world hold (68) qualifies: the base-placing hold (65)
			// belongs to a lobby where the host legitimately has no geoscape at all.
			else if (global_state == COOP_DLG_CLIENT_RESUME_HOLD && !_holdGaveUp)
			{
				const Uint32 peerAgeMs = SDL_GetTicks()
					- _game->getCoopMod()->lastPeerTimePacketMs.load();
				_holdWatchTicks = (peerAgeMs < kPeerLiveGraceMs) ? _holdWatchTicks + 1 : 0;

				if (_holdWatchTicks >= kHoldGiveUpTicks)
				{
					_holdGaveUp = true;

					_txtTitle->setSmall();
					_txtTitle->setWordWrap(true);
					_txtTitle->setText("Lost synchronization with the host.\n"
									   "Returning to the main menu.");

					_btnBack->setText(tr("OK"));
					_btnBack->setVisible(true);

					Log(LOG_ERROR) << "[coop] the host never released this resume hold"
						" and is back on its geoscape; offering the disconnect";
				}
			}

		}
		else if (global_state == 15)
		{

			if (state_counter == 0)
			{
				_txtTitle->setText("Connecting.");
				state_counter = 1;
			}
			else if (state_counter == 1)
			{
				_txtTitle->setText("Connecting..");
				state_counter = 2;
			}
			else if (state_counter == 2)
			{
				_txtTitle->setText("Connecting...");
				state_counter = 0;
			}

		}
	}

	//  coop fix
	if (_game->getCoopMod()->isCoopSession() == true && _game->getCoopMod()->getCoopStatic() == false && _btnBack->getVisible() == false)
	{
		_btnBack->setVisible(true);
		_txtTitle->setText("Connection cannot be established.");
		_txtTitle->setSmall();

		_game->getCoopMod()->disconnectTCP();

	}

}

void CoopState::previous(Action *)
{
	const bool warnDifferentFactionResearch = global_state == COOP_DLG_WAIT_BASES
		&& _game->getCoopMod()->isSeparateEconomy()
		&& Options::EnableResearchSync
		&& _game->getSavedGame()->getSeparateCampaign().haveDifferentFactions();

	// The host clicked BEGIN on a waiting dialog.
	if (isHostWaitDialog(global_state))
	{
		letTheGameGoOn();
	}

	// issue #91: OK on a resume hold that the host never released. Nothing on this
	// side can recover the session - the world we hold is frozen behind a dialog no
	// campaign_begun is coming for - so tear the connection down and leave. The
	// client teardown inside disconnectTCP() usually makes the main-menu transition
	// itself; the explicit setState covers the gates where it does not.
	// The same for a battle that this machine cannot load while the host's side of it goes on waiting.
	if (global_state == COOP_DLG_CLIENT_RESUME_HOLD || (global_state == COOP_DLG_MAP_FILE_MISSING && _value == 1))
	{
		leaveTheHost();
		return;
	}

	// This window opens on its own, maybe under the mouse of a player who is clicking: its button asks first.
	if (global_state == COOP_DLG_WAIT_OTHERS)
	{
		_game->pushState(new CoopState(COOP_DLG_CONFIRM_DISCONNECT));
		return;
	}

	// disconnect
	// COOP_DLG_CLIENT_LOAD_WAIT (52) added - its "Disconnect" button
	// must actually tear the connection down, not merely pop the dialog and leave
	// the client half-attached.
	if (global_state == 1 || global_state == 88 || global_state == 3 || global_state == 4 || global_state == 15 || isWorldDownloadDialog(global_state)
		|| global_state == COOP_DLG_BATTLE_DOWNLOAD || global_state == COOP_DLG_CAMPAIGN_RETURN) // coop: their Disconnect tears the link down too
	{

		_game->getCoopMod()->disconnectTCP();
		// coop: on a client that
		// holds a campaign world, disconnectTCP() has already replaced the whole state stack, this dialog included, with
		// GoToMainMenuState (its client branch, the issue #82 way out). A second pop here removed that state too, the stack was
		// empty, and Game::run crashed reading it. Pop only while this dialog is still the top state: the host, and a client
		// with no campaign world, close the dialog exactly as before.
		if (!_game->getStates().empty() && _game->getStates().back() == this)
		{
			_game->popState();
		}

	}
	// issue #93: "Server connection lost". The host is gone, so there is no
	// session left to return to - and a client sitting in a co-op battle must not
	// be handed a solo game to carry on with. OK is an acknowledgement, and the
	// acknowledgement is what takes the player out. (The teardown used to jump to
	// the main menu on its own, wiping this message before it could be read.)
	// A join that failed before the host let this player in has taken nothing from its own custom battle: back to the list.
	else if (global_state == 21 && _ownBattleStays)
	{
		_game->popState();
		_game->getCoopMod()->closeConnectingDialog();
	}
	else if (global_state == 21 || _leavesHostsBattle)
	{
		_game->setState(new GoToMainMenuState(false));
	}
	// coop: the constructors of
	// 440 / 16 / 1000 / 3000 run disconnectTCP() and then pop the state under them. On a client that holds a campaign world,
	// disconnectTCP() has already replaced the whole stack with GoToMainMenuState (issue #82), so that pop removed it and the dialog
	// became the only state. Popping it here emptied the stack and Game::run crashed reading it. The only state leaves through
	// GoToMainMenuState instead, as 21 does; every other dialog pops exactly as before.
	else if (_game->getStates().size() == 1 && _game->getStates().back() == this)
	{
		_game->setState(new GoToMainMenuState(false));
	}
	else
	{
		_game->popState();
		if (warnDifferentFactionResearch)
			_game->pushState(new SeparateResearchModeWarningState());
	}


}

/**
 * The host's wait is over: every other player is released from the "waiting for players" hold.
 */
void CoopState::letTheGameGoOn()
{
	connectionTCP::session.sessionLive();

	if (global_state == COOP_DLG_WAIT_BASES
		&& (_game->getCoopMod()->isSharedCampaign() || _game->getCoopMod()->isSeparateCampaign()))
	{
		// Do not stream here. Popping this dialog lets GeoscapeState::init
		// finish the new world first (month zero, maintenance and starting
		// craft assignments). It then streams that settled authoritative world
		// and opens COOP_DLG_WAIT_PLAYERS until the client has adopted it.
		return;
	}
	// A finale vote the client missed must reach it before the release.
	_game->getCoopMod()->sendPendingFactionFinale();
	Json::Value root;
	root["state"] = "campaign_begun";
	_game->getCoopMod()->sendTCPPacketData(root.toStyledString());
	SeparateEcon::resendBaseDefense(_game); // coop: an open base defence reaches the rejoined player again
}

/**
 * A client leaves the game for the main menu. The host hears that the player left on purpose.
 */
void CoopState::leaveTheHost()
{
	_game->getCoopMod()->tellHostOfLeave();
	_game->getCoopMod()->disconnectTCP();

	// issue #82: GoToMainMenuState is the chokepoint that drops the world on the
	// way out, so a transition already heading there counts as "we are leaving".
	if (_game->getStates().empty()
		|| (dynamic_cast<MainMenuState*>(_game->getStates().back()) == nullptr
			&& dynamic_cast<GoToMainMenuState*>(_game->getStates().back()) == nullptr))
	{
		_game->setState(new GoToMainMenuState(false));
	}
}

/**
 * Issue #81: SAVE & QUIT on a host campaign-wait dialog. Opens the ordinary
 * save-slot list; once the file is written, SaveGameState leaves for the main
 * menu instead of returning here (the whole point is to get OUT of the wait).
 * The session teardown rides the main-menu transition, as it does everywhere
 * else - see MainMenuState's constructor.
 */
void CoopState::btnSaveQuitClick(Action *)
{
	// coop: a named ironman campaign has one file. Save to it and leave, as
	// vanilla's SAVE AND ABANDON GAME does (no list: a typed name would start a second file).
	// An unnamed world (the campaign-start waits) keeps the list.
	SavedGame* owner = _game->getSavedGame();
	if (owner && owner->isIronman() && !owner->getName().empty())
	{
		_game->pushState(new SaveGameState(_origin, SAVE_IRONMAN_END, _palette, 0, true));
		return;
	}
	_game->pushState(new ListSaveState(_origin, true));
}

/**
 * Issue #81: ABANDON GAME on a host campaign-wait dialog. Straight to the main
 * menu, nothing written - the same contract as AbandonGameState's YES, minus
 * the confirmation step (the host already chose this over SAVE & QUIT).
 */
void CoopState::btnAbandonClick(Action *)
{
	_game->resetTouchButtonFlags();

	// Captured BEFORE disconnectTCP()
	// below clears BattleAuthority::peerAbsent - that flag IS "this ABANDON
	// is closing a mid-battle co-op pause" (as opposed to issue #81's
	// original case, ABANDON on the host's own PRE-battle campaign wait,
	// where nothing is paused and no battle is being ended). This end
	// control is a LOCAL teardown only (no `battle_end` wire atom, no
	// debrief); `reason:"seatLeft"` is logged, never wired anywhere else.
	const bool seatLeftTeardown = coopBattleAuthority().peerAbsent;

	// Tear the session down FIRST and as the "main" teardown: that path never
	// pushes a replacement dialog, so abandoning can't resurrect the very wait
	// dialog we are leaving. Role is cleared AFTER the teardown, never before -
	// disconnectTCP branches on it, and clearing it early makes the host tear
	// down as a client (the disconnect->cancel bug family).
	_game->getCoopMod()->disconnectTCP(true);
	_game->getCoopMod()->setServerOwner(false);
	connectionTCP::session.resetSession();

	if (seatLeftTeardown)
	{
		Log(LOG_INFO) << "[coop] battle ended: reason=\"seatLeft\" (ABANDON, local teardown, no debrief)";
	}

	// issue #82: GoToMainMenuState::init does the geoscape rescale and drops the
	// SavedGame - after the popped states are freed, not before them.
	_game->setState(new GoToMainMenuState(false));
}

void CoopState::btnYesClick(Action *)
{

	if (global_state == COOP_DLG_CONFIRM_DISCONNECT)
	{
		// the hold's own Disconnect: it replaces the whole stack, this question included
		if (CoopState *hold = resumeHoldBelow())
		{
			hold->leaveTheHost();
		}
		return;
	}

	if (global_state == COOP_DLG_JOIN_LEAVES_BATTLE)
	{
		// back to the window that asked, which goes on with the join
		_game->popState();
		State* asked = _game->getStates().back();
		if (ServerList* list = dynamic_cast<ServerList*>(asked))
		{
			list->joinAfterQuestion();
		}
		else if (DirectConnect* direct = dynamic_cast<DirectConnect*>(asked))
		{
			direct->joinAfterQuestion();
		}
		return;
	}

	if (global_state == COOP_DLG_CONFIRM_EQUIP_CRAFT)
	{
		NewBattleState* newBattle = nullptr;
		for (State* state : _game->getStates())
		{
			if (NewBattleState* candidate = dynamic_cast<NewBattleState*>(state))
			{
				newBattle = candidate;
			}
		}

		// Remove the confirmation first. The NewBattleState remains underneath and
		// opens CraftInfoState only after the host-side lock packet is sent.
		_game->popState();
		if (newBattle)
		{
			newBattle->confirmEquipCraftLock();
		}
		return;
	}

	if (global_state == 1234)
	{

		connectionTCP::canRemoveManuallyAddedServer = true;

		_game->popState();

	}

}

void CoopState::setGlobe(Globe *globe)
{
	currentGlobe = globe;
}

// canonical seat -> faction mapping, by gamemode. Single source of
// truth for BOTH the per-unit assignment loop in assignSeatsAndFactions()
// below AND (via coopBattleAuthority().setSeatFaction()) the seat->faction
// store that the real battle_offer seatMap (connectionTCP.cpp) and
// BattleAuthority::factionOf()/mySideActive()/commandsUnit()/isSpectator()
// all read.
//
// EXTERNAL linkage, declared in CoopBattleSetup.h: CoopHandshake::offerResumedBattle()
// (connectionTCP.cpp, a different translation unit) reuses this SAME canonical map
// for its disk-resume seat-store rebuild (never assignSeatsAndFactions(), a
// generation-time pass).
UnitFaction coopSeatCanonicalFaction(int gamemode, int seat)
{
	// PvP: the side the seat's player picked. Every other mode seats player-side units only (with every player on the
	// aliens too: assignSeatsAndFactions() makes them the player side).
	return CoopSide::seatPlaysAliens(gamemode, seat) ? FACTION_HOSTILE : FACTION_PLAYER;
}

// See CoopBattleSetup.h.
int coopSeatForUnownedUnit(int faction)
{
	for (int seat = 0; seat < 4; ++seat) // kMaxSeats (private, stays 4)
	{
		if (coopBattleAuthority().seatMapped(seat) && coopBattleAuthority().factionOf(seat) == faction)
			return seat;
	}
	return (int)COOP_SEAT_NONE;
}

// The battle's seats that command @a faction, in order.
static std::vector<int> coopSeatsOfFaction(int faction)
{
	std::vector<int> found;
	for (int seat = 0; seat < CoopSide::MAX_SEATS; ++seat)
		if (coopBattleAuthority().seatMapped(seat) && coopBattleAuthority().factionOf(seat) == faction)
			found.push_back(seat);
	return found;
}

// The seat of the player who made a new unit of @a faction out of @a from or with its item, none when that player is
// not on that side. A Chryssalid out of a zombie stays with the zombie's player; a zombie belongs to whoever struck
// the dead victim last.
static int coopSeatOfMaker(SavedBattleGame* save, int faction, const BattleUnit* from)
{
	if (!save || !from)
		return (int)COOP_SEAT_NONE;
	const std::vector<int> seats = coopSeatsOfFaction(faction);
	const auto commands = [&seats](const BattleUnit* unit)
	{
		return std::find(seats.begin(), seats.end(), (int)unit->getCoopSeat()) != seats.end();
	};
	if (commands(from))
		return (int)from->getCoopSeat();
	if (!from->isOut())
		return (int)COOP_SEAT_NONE;
	for (const auto* unit : *save->getUnits())
		if (unit && unit->getId() == from->getMurdererId() && commands(unit))
			return (int)unit->getCoopSeat();
	return (int)COOP_SEAT_NONE;
}

// The seat among those that command @a faction with the fewest living units; the lowest one when several are equal.
static int coopSeatWithFewestUnits(SavedBattleGame* save, int faction)
{
	int best = (int)COOP_SEAT_NONE, fewest = 0;
	for (int seat : coopSeatsOfFaction(faction))
	{
		int living = 0;
		for (const auto* unit : *save->getUnits())
			if (unit && (int)unit->getCoopSeat() == seat && !unit->isOut())
				++living;
		if (best == (int)COOP_SEAT_NONE || living < fewest)
		{
			best = seat;
			fewest = living;
		}
	}
	return best;
}

void coopStampSpawnedUnitSeat(BattleUnit* unit, const BattleUnit* from)
{
	if (!unit || unit->getCoopSeat() != COOP_SEAT_NONE)
		return;
	const int faction = (int)unit->getOriginalFaction();
	const int gamemode = CoopSide::gamemode(connectionTCP::getStaticSave());
	SavedBattleGame* save = connectionTCP::getStaticBattle();
	int seat = (int)COOP_SEAT_NONE;
	if (gamemode == 4 || CoopSide::isPvpMode(gamemode))
	{
		seat = coopSeatOfMaker(save, faction, from);
		// Several players on the alien side share what appears by itself. Two players of an all-alien battle keep
		// their rule: the host's.
		const bool aliens = gamemode == 4 ? faction == (int)FACTION_PLAYER : faction == (int)FACTION_HOSTILE;
		if (seat == (int)COOP_SEAT_NONE && save && aliens && (gamemode != 4 || coopSeatsOfFaction(faction).size() > 2))
			seat = coopSeatWithFewestUnits(save, faction);
	}
	if (seat == (int)COOP_SEAT_NONE)
		seat = coopSeatForUnownedUnit(faction);
	if (seat == (int)COOP_SEAT_NONE)
		return; // an AI side (co-op aliens / civilians, PvP civilians): unseated, its AI module kept (vanilla)
	unit->setCoopSeat((CoopSeat)seat);
	if (unit->getOriginalFaction() != FACTION_PLAYER)
		unit->setAIModule(nullptr); // a PvP side a seat commands: no AI module, as at generation
}

// See CoopBattleSetup.h.
UnitFaction coopSpawnFaction(UnitFaction ruleFaction)
{
	if (!isCoopBattle() || CoopSide::gamemode(connectionTCP::getStaticSave()) != 4)
		return ruleFaction;
	if (ruleFaction == FACTION_HOSTILE)
		return FACTION_PLAYER;
	return ruleFaction == FACTION_PLAYER ? FACTION_HOSTILE : ruleFaction;
}

// See CoopBattleSetup.h.
std::vector<int> coopDealUnits(const std::vector<int>& ranks, const std::vector<int>& seats)
{
	std::vector<int> dealt(ranks.size(), (int)COOP_SEAT_NONE);
	if (seats.empty())
		return dealt;
	std::vector<size_t> order(ranks.size());
	for (size_t i = 0; i < order.size(); ++i)
		order[i] = i;
	std::stable_sort(order.begin(), order.end(), [&ranks](size_t a, size_t b) { return ranks[a] > ranks[b]; });
	for (size_t i = 0; i < order.size(); ++i)
		dealt[order[i]] = seats[i % seats.size()];
	return dealt;
}

// Deals @a units over @a seats (coopDealUnits()).
static void coopDealSeats(const std::vector<BattleUnit*>& units, const std::vector<int>& seats)
{
	std::vector<int> ranks;
	for (const BattleUnit* unit : units)
		ranks.push_back(unit->getRankIntUnified());
	const std::vector<int> dealt = coopDealUnits(ranks, seats);
	for (size_t i = 0; i < units.size(); ++i)
		units[i]->setCoopSeat((CoopSeat)dealt[i]);
}

// How many units each seat commands, for the log.
static std::string coopSeatCounts(SavedBattleGame* save, const std::vector<int>& seats)
{
	std::string text;
	for (int seat : seats)
	{
		int units = 0;
		for (const auto* unit : *save->getUnits())
			units += unit && (int)unit->getCoopSeat() == seat ? 1 : 0;
		text += (text.empty() ? "seat " : ", seat ") + std::to_string(seat) + ": " + std::to_string(units);
	}
	return text;
}

// See CoopBattleSetup.h for the full
// gamemode-by-gamemode contract this implements. HOST-ONLY, called once by
// CoopHandshake::offerBattle() (connectionTCP.cpp) right after
// BattlescapeGenerator::run() has produced @a save, before it is snapshotted
// into the battle_offer blob - every write here streams to the client inside
// that blob, so the client never needs to (and never does) call this itself.
void assignSeatsAndFactions(SavedBattleGame* save, int gamemode, const std::vector<int>& seats)
{
	if (!save)
		return;

	if (gamemode == 4)
	{
		// PvE2 - both
		// seats command the generated ALIENS against an AI-run X-COM squad, as older versions play it
		// (their BriefingState::setupCoop's gm4 block), done ONCE here, host-side, before the blob snapshot
		// (one canonical assignment, identical on both machines). Every generated hostile
		// unit becomes FACTION_PLAYER with no AI module, seated in v2.0.6's order: the first
		// floor(N/2) aliens in unit-list order to the client seat, the rest to
		// the host's seat 0. Three and four players get them dealt rank by rank instead (coopDealUnits()).
		// Every generated player-side unit (soldiers, tanks) becomes FACTION_HOSTILE and
		// unseated: the host's alien-turn AI runs it (handleAI() gives it an AI module on its first move).
		// Civilians stay as generated. Both seats map to FACTION_PLAYER (coopSeatCanonicalFaction()'s
		// default arm, which the disk-resume seat rebuild reuses).
		coopBattleAuthority().resetSeatFactions();
		int clientSeat = (int)COOP_SEAT_NONE;
		for (int seat : seats)
		{
			coopBattleAuthority().setSeatFaction(seat, (int)coopSeatCanonicalFaction(gamemode, seat));
			if (seat != (int)COOP_SEAT_0 && (clientSeat == (int)COOP_SEAT_NONE || seat < clientSeat))
				clientSeat = seat;
		}
		int aliens = 0;
		for (auto* unit : *save->getUnits())
		{
			if (unit && unit->getOriginalFaction() == FACTION_HOSTILE)
				++aliens;
		}
		const int clientAliens = (clientSeat == (int)COOP_SEAT_NONE) ? 0 : aliens / 2;
		int toClient = clientAliens;
		std::vector<BattleUnit*> alienUnits;
		for (auto* unit : *save->getUnits())
		{
			if (!unit)
				continue;
			const UnitFaction orig = unit->getOriginalFaction();
			if (orig == FACTION_HOSTILE)
			{
				unit->setOriginalFaction(FACTION_PLAYER); // funnel
				unit->convertToFaction(FACTION_PLAYER);
				unit->setAIModule(nullptr);
				if (unit->getSpawnUnitFaction() == FACTION_HOSTILE)
					unit->setSpawnUnitFaction(FACTION_PLAYER); // what comes out of a zombie stays on its side
				alienUnits.push_back(unit);
				if (toClient > 0)
				{
					unit->setCoopSeat((CoopSeat)clientSeat);
					--toClient;
				}
				else
				{
					unit->setCoopSeat(COOP_SEAT_0);
				}
			}
			else if (orig == FACTION_PLAYER)
			{
				unit->setOriginalFaction(FACTION_HOSTILE); // funnel
				unit->convertToFaction(FACTION_HOSTILE);
				// The re-skin of older versions (their BattlescapeGenerator): an
				// AI-side X-COM soldier is re-typed MALE_CIVILIAN / FEMALE_CIVILIAN by its gender - no rank on the
				// unit-info screen, a blank name where an enemy's name shows (a soldier unit has no race), no fatal
				// wounds unless the Alien Bleeding option is on (BattleUnit::isWoundable). Sprites (the armor) and
				// the id are unchanged; HWPs keep their type. coopLoadSoldierUnitRecord()
				// carries the type through every document load.
				if (Soldier* soldier = unit->getGeoscapeSoldier())
					unit->setCoopType(soldier->getGender() == GENDER_FEMALE ? "FEMALE_CIVILIAN" : "MALE_CIVILIAN");
				unit->setCoopSeat(COOP_SEAT_NONE);
			}
			else
			{
				unit->setCoopSeat(COOP_SEAT_NONE); // civilians never seated
			}
		}
		if (seats.size() > 2)
			coopDealSeats(alienUnits, seats);
		Log(LOG_INFO) << "[coop-battle-setup] PvE2 split: " << aliens << " alien(s) to the players ("
			<< coopSeatCounts(save, seats) << "); the X-COM side to the host's AI";
		return;
	}

	// Populate the BattleAuthority seat->faction store for every active seat.
	coopBattleAuthority().resetSeatFactions();
	for (int seat : seats)
	{
		coopBattleAuthority().setSeatFaction(seat, (int)coopSeatCanonicalFaction(gamemode, seat));
	}

	std::vector<BattleUnit*> alienUnits; // PvP
	for (auto* unit : *save->getUnits())
	{
		if (!unit)
			continue;

		if (gamemode == 0 || gamemode == 1) // classic / SHARED
		{
			if (unit->getOriginalFaction() != FACTION_PLAYER)
			{
				// Real mission aliens / civilians were never generated as
				// PLAYER - nobody commands them.
				unit->setCoopSeat(COOP_SEAT_NONE);
				continue;
			}

			// Funnel - reasserts FACTION_PLAYER; a no-op value-wise
			// for every classic/SHARED unit (vanilla generation already set
			// it), but every real-faction write goes through the funnel.
			unit->setOriginalFaction(FACTION_PLAYER);
			unit->convertToFaction(FACTION_PLAYER);

			Soldier* soldier = unit->getGeoscapeSoldier();
			// A Separate campaign's tank keeps the seat of the player who owns it
			// (the generator stamps it from the vehicle).
			const int owner = soldier ? soldier->getCoop()
				: (connectionTCP::isSeparateCampaignStatic() ? (int)unit->getCoopSeat() : -1);
			bool ownerValid = false;
			for (int s : seats)
			{
				if (s == owner) { ownerValid = true; break; }
			}
			// A player-side unit no seat of
			// this battle owns - an HWP (no Soldier owner to read), a soldier
			// with stale / out-of-roster ownership - is the host's
			// (coopSeatForUnownedUnit(FACTION_PLAYER) = seat 0);
			// civilians and aliens were continued above and stay unseated.
			unit->setCoopSeat(ownerValid ? (CoopSeat)owner : (CoopSeat)coopSeatForUnownedUnit((int)FACTION_PLAYER));
		}
		else // gamemode 2/3 (PvP)
		{
			const UnitFaction orig = unit->getOriginalFaction();
			if (orig != FACTION_PLAYER && orig != FACTION_HOSTILE)
			{
				unit->setCoopSeat(COOP_SEAT_NONE); // civilians never seated
				continue;
			}

			unit->setOriginalFaction(orig); // funnel
			unit->convertToFaction(orig);

			if (orig == FACTION_PLAYER)
			{
				// Several X-COM players: a soldier obeys its owner, a Separate campaign's tank the player who owns it.
				// Everything else is the first X-COM player's.
				const Soldier* soldier = unit->getGeoscapeSoldier();
				const int owner = soldier ? soldier->getCoop()
					: (connectionTCP::isSeparateCampaignStatic() ? (int)unit->getCoopSeat() : -1);
				const bool ownerHere = std::find(seats.begin(), seats.end(), owner) != seats.end()
					&& coopBattleAuthority().factionOf(owner) == (int)FACTION_PLAYER;
				unit->setCoopSeat(ownerHere ? (CoopSeat)owner : (CoopSeat)coopSeatForUnownedUnit((int)orig));
			}
			else
			{
				alienUnits.push_back(unit); // dealt below
				// The human-commanded hostile side: stop vanilla's alien-turn
				// AI from double-driving these units now that a seat commands
				// them directly.
				unit->setAIModule(nullptr);
			}
		}
	}
	if (CoopSide::isPvpMode(gamemode))
	{
		coopDealSeats(alienUnits, coopSeatsOfFaction((int)FACTION_HOSTILE));
		Log(LOG_INFO) << "[coop-battle-setup] PvP split: " << coopSeatCounts(save, seats);
	}
}

// Deserialize a guest Soldier off the wire (the
// same Soldier::save()/YAML form connectionTCP.cpp's coopSerializeGuestSoldier()
// produces). Returns nullptr on a malformed/unknown-type entry (never throws
// into the caller's merge loop - a bad entry is skipped, not fatal to the
// rest of the roster).
static Soldier* coopDeserializeGuestSoldier(Game* game, const std::string& yaml)
{
	YAML::YamlRootNodeReader reader(YAML::YamlString{ yaml }, "battleRosterContrib");
	auto soldierReader = reader["soldier"];
	std::string type = soldierReader["type"].readVal(game->getMod()->getSoldiersList().front());
	RuleSoldier* rule = game->getMod()->getSoldier(type, false);
	if (!rule)
		return nullptr;

	Soldier* soldier = new Soldier(rule, nullptr, 0 /*nationality; overwritten by load*/);
	soldier->load(soldierReader, game->getMod(), game->getSavedGame(), game->getMod()->getScriptGlobal());
	soldier->setCraft(0);
	return soldier;
}

// See the doc comment in CoopBattleSetup.h.
void coopMergeGuestContributions(Game* game, Craft* craft)
{
	if (!game || !craft || !game->getSavedGame())
		return;

	Base* base = craft->getBase();
	if (!base)
		return;

	const std::string craftType = craft->getRules()->getType();
	int spaceAvailable = craft->getSpaceAvailable();

	for (int seat = 0; seat < 4; ++seat) // kMaxSeats (private, stays 4)
	{
		if (!coopGuestContribCraftMatches(seat, craft->getId(), craftType))
			continue;

		const int count = coopGuestContribCraftCount(seat, craft->getId(), craftType); // this craft's guests only
		for (int i = 0; i < count; ++i)
		{
			const std::string& yaml = coopGuestContribSoldierYaml(seat, craft->getId(), craftType, i);
			if (yaml.empty())
				continue;

			Soldier* soldier = nullptr;
			try
			{
				soldier = coopDeserializeGuestSoldier(game, yaml);
			}
			catch (const std::exception& e)
			{
				Log(LOG_WARNING) << "[coop] a guest soldier that cannot be read is left out: " << e.what();
			}
			if (!soldier)
				continue;

			// No coopOriginId field exists on Soldier, so a
			// copy already merged by a prior call into this same battle
			// entry is recognised by name + ownerPlayerId, not an id.
			bool already = false;
			for (auto* existing : *base->getSoldiers())
			{
				if (existing && existing->getName() == soldier->getName()
					&& existing->getOwnerPlayerId() == soldier->getOwnerPlayerId())
				{
					already = true;
					break;
				}
			}

			if (already || spaceAvailable <= 0)
			{
				delete soldier;
				continue;
			}

			int lastId = 0;
			for (auto* existing : *base->getSoldiers())
			{
				if (existing && existing->getId() > lastId)
					lastId = existing->getId();
			}

			// Tag the merged copy's coopName with the owner's SEAT and its OWN soldier id (soldier->getId() is still the
			// contributed id here, before setId below). coopRemoveGuestMemorialCopies()
			// finds a dead copy by this tag; the tag survives a disk resume (coopname is saved).
			const int originId = soldier->getId();
			soldier->setCoopNameTag("coop-origin:" + std::to_string(seat) + ":" + std::to_string(originId));
			soldier->setId(lastId + 1);
			soldier->setCoop(seat);
			soldier->setOwnerPlayerId(seat);
			soldier->setCoopBase(-1); // merged COPY - deleted post-battle
			soldier->calcStatString(game->getMod()->getStatStrings(), false);
			base->getSoldiers()->push_back(soldier);
			soldier->setCraftAndMoveEquipment(craft, base, game->getSavedGame()->getMonthsPassed() == -1);

			spaceAvailable--;
		}
	}
	// then the partner's parked tanks for this craft (connectionTCP.cpp; CoopBattleSetup.h)
	coopMergeGuestVehicles(game, craft);
}

// See the doc comment in CoopBattleSetup.h.
void coopMergeCustomBattleSquads(Game* game, Craft* craft, Base* base)
{
	if (!game || !base)
		return;
	const std::vector<std::pair<int, std::string>> squads = coopCustomBattleSquadSoldiers();
	coopNoteHostCrewLeftOut(0);
	if (squads.empty())
		return;
	int merged = 0, full = 0, aliens = 0, hostLeftOut = 0;
	// The places of the craft are dealt to the players in turn, the host first, and every player's own EQUIP CRAFT
	// offers that share. Without shares (the option for an uneven crew) the squads fill what the host's crew leaves.
	const int capacity = craft ? craft->getMaxUnitsClamped() : 0;
	const std::vector<int> sharers = CraftSeats::sharers();
	const bool shares = !connectionTCP::_unbalanced_craft_soldiers_limit;
	const int hostShare = CraftSeats::share(capacity, sharers, 0, 0);
	int hostUsed = craft ? craft->getSpaceUsed() : 0;
	std::map<int, int> squadUsed; // per seat
	const size_t hostRoster = base->getSoldiers()->size(); // the soldiers of the squads are added behind them
	for (const auto& entry : squads)
	{
		// A squad chosen before its player changed to the aliens stays at home.
		if (CoopSide::sideOf(game->getSavedGame(), entry.first) != CoopSide::Side::Xcom)
		{
			++aliens;
			continue;
		}
		Soldier* soldier = coopDeserializeGuestSoldier(game, entry.second);
		if (!soldier)
			continue;
		// The craft's free places, not Craft::getSpaceAvailable(): in a co-op battle that is the host's own share of
		// the craft, which the host's crew fills by default. validateAddingSoldier() then applies the soldier's armor
		// size and the craft's own limits, as the craft screen does.
		const int size = soldier->getArmor()->getTotalSize();
		int room = craft ? capacity - craft->getSpaceUsed() : 0;
		if (craft && shares)
		{
			const int left = CraftSeats::share(capacity, sharers, 0, entry.first) - squadUsed[entry.first];
			// The host chose more than its share, before all players were there: its last soldiers make room.
			for (size_t i = hostRoster; i-- > 0 && size <= left && room < size && hostUsed > hostShare;)
			{
				Soldier* last = base->getSoldiers()->at(i);
				if (last->getCraft() != craft)
					continue;
				last->setCraft(nullptr);
				++hostLeftOut;
				hostUsed -= last->getArmor()->getTotalSize();
				room = capacity - craft->getSpaceUsed();
			}
			room = std::min(room, left);
		}
		if (craft && craft->validateAddingSoldier(room, soldier) != CPE_None)
		{
			delete soldier; // no room left for this player on the craft
			++full;
			continue;
		}
		int lastId = 0;
		for (auto* existing : *base->getSoldiers())
		{
			if (existing && existing->getId() > lastId)
				lastId = existing->getId();
		}
		soldier->setId(lastId + 1);
		soldier->setCoop(entry.first);          // the seat assignSeatsAndFactions() gives the unit
		soldier->setOwnerPlayerId(entry.first);
		soldier->calcStatString(game->getMod()->getStatStrings(), false);
		base->getSoldiers()->push_back(soldier);
		if (craft)
			soldier->setCraftAndMoveEquipment(craft, base, true); // a Custom Battle (monthsPassed -1)
		squadUsed[entry.first] += size;
		++merged;
	}
	coopNoteHostCrewLeftOut(hostLeftOut);
	Log(LOG_INFO) << "[coop-skirmish] host: " << merged << " soldier(s) of the clients' squads on the "
		<< (craft ? "craft" : "base") << (full ? ", " + std::to_string(full) + " left out (no room)" : std::string())
		<< (aliens ? ", " + std::to_string(aliens) + " left out (their player is on the aliens)" : std::string());
}

// See the doc comment in CoopBattleSetup.h.
int coopSeatOfOwner(int ownerPlayerId)
{
	return (ownerPlayerId >= COOP_SEAT_0 && ownerPlayerId <= COOP_SEAT_3) ? ownerPlayerId : COOP_SEAT_0;
}

// See the doc comment in CoopBattleSetup.h.
void coopStampCraftSeats(Craft* craft)
{
	if (!craft)
		return;

	Base* base = craft->getBase();
	if (!base)
		return;

	for (auto* soldier : *base->getSoldiers())
	{
		if (!soldier || soldier->getCraft() != craft)
			continue;

		soldier->setCoop(coopSeatOfOwner(soldier->getOwnerPlayerId()));
	}

	// A Separate campaign's vehicles keep their owners' seats.
	if (connectionTCP::isSeparateCampaignStatic())
		return;
	for (auto* vehicle : *craft->getVehicles())
	{
		if (vehicle)
			vehicle->setCoop(0);
	}
}

}
