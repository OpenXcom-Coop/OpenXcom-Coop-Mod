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
#include "../Menu/OptionsBaseState.h"
#include "../Engine/Screen.h"
#include "../Geoscape/Globe.h"

namespace OpenXcom
{

class TextButton;
class Window;
class Text;
class GeoscapeState;

/**
 * Named dialog codes for CoopState. CoopState is a multi-purpose wait/prompt
 * dialog selected by a raw int passed to its constructor. Explicit values so
 * nothing renumbers (the ints appear in logs and harness tests).
 *
 * Only the codes that participate in the campaign-wait lifecycle (and the
 * load wait dialog) are named here so far; the remaining placeholder
 * codes scattered through the coop states are still raw literals pending a
 * future documentation pass.
 */
enum CoopDialogCode {
	COOP_DLG_CLIENT_LOAD_WAIT = 52, // client "loading" wait
	COOP_DLG_WAIT_BASES       = 60, // host waits for every client to place a base
	// Host waits on a peer to be ready: either loading a streamed world or gone
	// and expected back. These used to be two codes (62 resume-ack, 64 freeze)
	// that rendered the same dialog and needed a suppression rule to stop them
	// stacking two RESUME buttons. One code, and the wording follows the peer's
	// actual presence (CoopState::waitingTitle) instead of the push site's guess
	// - so a client that drops mid-wait re-words the dialog it is already in.
	COOP_DLG_WAIT_PLAYERS     = 62,
	COOP_DLG_CLIENT_HOLD      = 65, // client placed base, holds until host resumes
	COOP_DLG_CLIENT_RESUME_HOLD = 68, // rejoined client holds until host resumes
	// 69-71: unused.
	COOP_DLG_WORLD_DOWNLOAD     = 72, // blocks while requesting a campaign world
	// client: an accepted battle_offer's battle is streaming in (CoopHandshake::onOffer).
	// Shows the received share; closes itself once the battle no longer arrives.
	COOP_DLG_BATTLE_DOWNLOAD    = 73,
	// client: the campaign debriefing's OK waits for the host's post-battle world
	// (connectionTCP::coopDebriefOk). Closes once the client leaves for its geoscape.
	COOP_DLG_CAMPAIGN_RETURN    = 74,
	COOP_DLG_SHARED_FAIL       = 556, // The host rejected a SHARED command
	COOP_DLG_CONFIRM_EQUIP_CRAFT = 557, // lock the Custom Battle craft before equipment
	COOP_DLG_VOTE_COOLDOWN = 558, // a seat tried to start another vote too soon
	COOP_DLG_XCOM_RETREATED = 562, // the alien player of a PvP battle, over its debriefing: X-COM has left the battle
	COOP_DLG_ALIENS_SURRENDERED = 570, // X-COM's players of a PvP battle, over the debriefing: the aliens gave up
	// A quarantined coop battle-entry/battle-resume path: every stubbed site pushes
	// this instead of starting/resuming a coop battle; OK just pops back to geoscape/lobby.
	COOP_DLG_BATTLE_UNAVAILABLE = 559,
	// This machine could not start hosting (onConnect -6): the reason, over the host window, with the world kept.
	COOP_DLG_HOST_FAILED = 560,
	// START HOST under another player name than the campaign's: the window names the player who can host it.
	COOP_DLG_HOST_NOT_OWNER = 561,
	// The host leaves a campaign that ran here through the host window: SAVE & QUIT, ABANDON GAME or back.
	COOP_DLG_LEAVE_CAMPAIGN = 563,
	// The port in a window, or of a saved server, is not a whole number from 1 to 65535.
	COOP_DLG_INVALID_PORT = 564,
	// The second player pressed the cancel key on its resume hold (68): disconnect, yes or no.
	COOP_DLG_CONFIRM_DISCONNECT = 565,
	// No address in a window, or in a saved server.
	COOP_DLG_NO_ADDRESS = 566,
	// A player with a custom battle of its own joins another player's game, which ends that battle: yes or no.
	COOP_DLG_JOIN_LEAVES_BATTLE = 567,
	COOP_DLG_MAP_FILE_MISSING = 568, // a player's game cannot load the battle; value 1: its button leaves the game
	// HOST or JOIN without a player name
	COOP_DLG_NO_PLAYER_NAME = 569,
	// OK in the battle settings while a player in the lobby has not pressed READY
	COOP_DLG_NOT_READY = 571,
	// coop: HOST - one of several players has left the lobby: "<names> has left the server" + OK. The others are still there.
	COOP_DLG_PLAYER_HAS_LEFT = 572,
	// A client that plays, while another player is gone, loads again or gets a fresh copy of the battle (CoopAbsence).
	COOP_DLG_WAIT_OTHERS = 573,
};

/**
 * Options window shown for loading/saving/quitting the game.
 * Not to be confused with the Game Options window
 * for changing game settings during runtime.
 */
class CoopState : public State
{
  private:
	OptionsOrigin _origin = OPT_GEOSCAPE;
	Window *_window;
	Text *_txtTitle;
	TextButton *_btnBack, *_btnYes;
	// issues #79/#81: the host's escape hatch out of a campaign wait that a
	// missing peer may never end. Only ever built/shown for isHostWaitDialog().
	TextButton *_btnSaveQuit, *_btnAbandon;
	static const unsigned ABANDON_AFTER_MS = 700; // the host's ABANDON GAME takes a click after this time on the screen
	unsigned _onTopSince = 0;
	int global_state = 0;
	// The world download dialog state whose request this dialog already sent. init()
	// runs again whenever the dialog returns to the top (an error popup over it),
	// and must not ask the host for the same transfer again.
	int _downloadRequestedState = -1;
	int state_counter = 0;
	int _value = 0; // optional dialog-specific numeric value
	// Retry bookkeeping for the client load-wait dialog (52). When
	// the host replies "busy", wait ~2s (_loadWaitTicks at the 500ms gate) then
	// re-send request_load_progress, up to a bounded number of retries.
	int _loadRetries = 0;
	bool _waitsForBases = false; // the host has no world to send yet: a first base is missing
	int _loadWaitTicks = 0;
	// issue #91: the client's resume hold (68) has no button and no timeout, so a
	// release that never arrives is a permanent freeze. Counts consecutive think
	// gates spent held WHILE the host is demonstrably back on its geoscape (see
	// CoopState::think); _holdGaveUp latches the disconnect offer (that one, or a failed repair's) so it is built
	// once.
	int _holdWatchTicks = 0;
	bool _holdGaveUp = false;
	bool _leavesHostsBattle = false; // 440 over the host's custom battle: OK leads to the main menu, as 21's does
	bool _ownBattleStays = false; // 21 for a join that failed over the player's own custom battle: OK only closes the dialog
  public:
	/// Creates the Pause state.
	CoopState(int state, int value = 0, const std::string& text = "");
	/// Cleans up the Pause state.
	~CoopState();
	void init() override;
	void previous(Action *);
	void btnYesClick(Action *);
	/// issue #81: SAVE & QUIT - write a save, then leave for the main menu.
	void btnSaveQuitClick(Action *);
	/// issue #81: ABANDON GAME - leave for the main menu, writing nothing.
	void btnAbandonClick(Action *);
	/// Turn the lobby's existing client load wait into the active campaign-world
	/// download instead of stacking a second dialog on top of it.
	void requestCampaignWorld();
	/// Issues #79/#81: place a host-wait dialog's title + button row, measured
	/// from the window. `withAction` puts RESUME/BEGIN in the row instead of
	/// the escape hatch.
	void layoutWaitRows(bool withAction);
	/// Issues #79/#81: flip a host-wait dialog between WAITING (escape hatch)
	/// and READY (RESUME/BEGIN). The two are mutually exclusive.
	void setWaitAction(bool ready);
	/// What this host-wait dialog is waiting on, worded from the peer's CURRENT
	/// presence rather than from whatever the push site assumed.
	std::string waitingTitle() const;
	/// The text of a client whose first base is placed and who waits for the others and for the host.
	std::string basesHoldTitle() const;
	bool liesOverBasesWait() const;
	/// A title that is wider than its one line gets the small font and more lines.
	void fitTitle();
	/// The names of the players this window waits for, by seat. Empty while no name is known.
	std::vector<std::string> waitedPlayers() const;
	/// TEST-ONLY: the names every window takes instead, to check that a longer list fits. Empty in a game.
	static std::vector<std::string> harnessWaitedPlayers;
	/// TEST-ONLY: the host's wait for the players has ended by itself. The next one clears it, and a test that has read it.
	static bool wentOnByItself;
	/// TEST-ONLY: the host's wait for the players does not end yet, so that a test can look at the machines that wait.
	static bool harnessKeepsWaiting;
	/// The base-wait dialog of a host that plays the aliens on one world: it places no base of its own, so it uses
	/// the words of the player wait.
	bool alienHostBaseWait() const;
	/// The same dialog's wording once the wait is over.
	std::string readyTitle() const;
	/// The second player's hold after a repair of the battle that failed: it says so and gets a Disconnect button.
	void showRepairFailed();
	/// The cancel key on the second player's resume hold: asks whether to disconnect.
	void resumeHoldCancelPress(Action *);
	/// The window under this disconnect question that asked it (the resume hold, or the wait for other players), or null.
	CoopState *resumeHoldBelow() const;
	/// A client leaves the game for the main menu and tells the host.
	void leaveTheHost();
	/// HOST: releases every other player from the hold.
	void letTheGameGoOn();
	/// The text of the resume hold, in a window that is high enough for it.
	void setHoldTitle(const std::string &title);
	/// Is the thing this host-wait dialog waits for satisfied right now?
	bool waitSatisfied() const;
	void setGlobe(Globe *globe);
	void setBaseName(std::string name);
	/// Which dialog this is (see the state-code blocks in the constructor).
	int getStateCode() const { return global_state; }
	/// Introspection for the test harness: the current title / back-button text
	/// and whether the back button is visible.
	std::string getTitleText() const;
	/// The battle-download dialog's two lines: who starts the mission, and @a percent of the battle received.
	std::string battleDownloadTitle(int percent, const char* dots) const;
	std::string getBackText() const;
	bool isBackVisible() const;
	int getWindowHeight() const;
	/// Same introspection for the host's SAVE & QUIT / ABANDON GAME buttons.
	std::string getSaveQuitText() const;
	bool isSaveQuitVisible() const;
	std::string getAbandonText() const;
	bool isAbandonVisible() const;
	/// True for the HOST-side campaign waits that block on a peer who may never
	/// come back (60/62). Issues #79/#81: these - and only these - carry the
	/// SAVE & QUIT / ABANDON GAME escape hatch, so the host is never trapped.
	static bool isHostWaitDialog(int code)
	{
		return code == COOP_DLG_WAIT_BASES
			|| code == COOP_DLG_WAIT_PLAYERS;
	}
	/// True for the campaign-wait family (60/62/65/68/573): dialogs that manage
	/// their own lifetime and must never be popped by save/load-progress handlers.
	bool isCampaignWaitDialog() const
	{
		return global_state == COOP_DLG_WAIT_BASES
			|| global_state == COOP_DLG_WAIT_PLAYERS
			|| global_state == COOP_DLG_CLIENT_HOLD
			|| global_state == COOP_DLG_CLIENT_RESUME_HOLD
			|| global_state == COOP_DLG_WAIT_OTHERS;
	}
	static bool isWorldDownloadDialog(int code)
	{
		return code == COOP_DLG_CLIENT_LOAD_WAIT
			|| code == COOP_DLG_WORLD_DOWNLOAD;
	}
	/// Runs the timers and handles popups.
	void think() override;
};

}
