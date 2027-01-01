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
#include <vector>
#include "../Savegame/SavedGame.h"
#include "../Engine/Options.h"
#include "../Menu/OptionsBaseState.h"
#include "CoopPlayers.h"

namespace OpenXcom
{

class TextButton;
class Window;
class Text;
class TextList;
class TextEdit;
class ArrowButton;
class ToggleTextButton;
class CoopPlayerText;

/**
 * Base class for saved game screens which
 * provides the common layout and listing.
 */
class LobbyMenu : public State
{
protected:
	TextButton *_btnDisconnect, *_btnChat, *_btnCancel;
	ToggleTextButton *_btnReady;
	Window *_window;
	Text *_txtTitle, *_txtName, *_txtLatency, *_txtDetails, *_txtTeam, *_txtStatus, *_txtChangeTeam;
	TextList *_lstPlayers;
	CoopPlayerText *_names[COOP_MAX_SEATS]; // the names of the rows, each in its player's colour
	ArrowButton *_sortName, *_sortLatency, *_sortTeam;
	OptionsOrigin _origin;
	std::vector<playerInfo> _connectedPlayers;
	unsigned int _firstValidRow = 0;
	bool _sortable;
	bool _timerStarted = false;
	bool _redirected = false; // think() left the lobby after a lost connection
	// think() refreshes the player rows once a second, and once on this lobby's
	// first frame, so a lobby opened right after another one is never empty.
	bool _rosterRefreshed = false;
	Uint32 _lastRosterRefresh = 0;
	/// This coop menu was opened MID-GAME (a running campaign geoscape
	/// sits on the stack underneath). The action button becomes RESUME GAME and just
	/// returns to the live game instead of leaving disconnect as the only option.
	bool _resumeToGame = false;
	/// The last waitingText() put into the details line, so that a new one replaces a row's details but an old one does not.
	std::string _waitingShown;
	/// The READY marks the list shows, so that a new one does not wait for the next refresh.
	std::string _readyShown;
	/// Campaign seat names come from the locked save roster. The connection
	/// name fields are machine-relative and are only a pre-roster fallback.
	std::string campaignSeatName(int seat) const;
	/// Roster label shown in the lobby. Different-faction Separate campaigns
	/// append the player's faction while same-faction games stay uncluttered.
	std::string campaignSeatDisplayName(int seat) const;
	/// Pop the coop-menu states back down to the running game: the battle, or else the geoscape.
	void returnToRunningGame();
	int _countdown = 30; // seconds
	void updateArrows();
	/// Reads the rows from the table of players.
	void readPlayers();
	/// Shows who has pressed READY, on this player's button and in the list.
	void updateReady();
	/// The text of the READY column for the player in @a seat.
	std::string readyText(int seat) const;
  public:
	/// Creates the Game state.
	LobbyMenu();
	/// Cleans up the Game state.
	virtual ~LobbyMenu();
	/// Sets up the list.
	void init() override;
	/// Sorts the server list.
	void sortList(playerSort sort);
	/// Puts the player in row @a row on @a team ("XCOM" / "Alien") and re-derives
	/// the game mode, exactly as the host clicking that row does. Exposed so the
	/// test harness can set up a PvP session without faking SDL clicks.
	bool setPlayerTeam(int row, const std::string& team);
	/// Updates the server list.
	virtual void updateList();
	/// Handler for clicking the Cancel button.
	void btnCancelClick(Action *action);
	void btnDisconnectClick(Action* action);
	/// Returns to the server browser, reusing one already in the stack.
	void pushServerListUnlessPresent();
	// Pop everything stacked above the LobbyMenu (inclusive) and mark the
	// session's lobby closed. What the lobby was opened from stays open.
	void closeLobby();
	/// Host pressed BATTLE SETTINGS in the skirmish lobby (mode 0).
	void openBattleSettings();
	/// Host continues a loaded Custom Battle after both players reached the lobby.
	void continueCustomBattle();
	/// Is the client's local custom-battle craft ready to be opened safely?
	bool canOpenEquipCraft() const;
	/// Client pressed EQUIP CRAFT in the skirmish lobby (mode 0).
	void openEquipCraft();
	void btnChatClick(Action* action);
	/// Handler for moving the mouse over a list item.
	void lstSavesMouseOver(Action *action);
	/// Handler for moving the mouse outside the list borders.
	void lstSavesMouseOut(Action *action);
	/// Handler for clicking the list.
	virtual void lstSavesPress(Action *action);
	/// disables the sort buttons.
	void disableSort();
	/// Runs the timers and handles popups.
	void think() override;
	/// Brings the list, the line under it and the start button up to date.
	void refresh();
	/// Is the other player in the lobby, past every check of its join?
	bool playersHere() const;
	/// May the campaign start or resume: everybody of the save is here, and everybody here has pressed READY?
	bool startEligible() const;
	/// Handler for pressing READY.
	void btnReadyPress(Action *action);
	/// Locks players/teams, writes the initial save and begins base building
	/// on every machine.
	void startCampaign();
	/// Push the real START CAMPAIGN confirm dialog (harness hook so a
	/// test can exercise the true confirm->OK path, not a startCampaign bypass).
	void openStartConfirmDialog();
	/// If a confirm dialog is on top, invoke its OK exactly as a click
	/// would (pops it, re-checks eligibility, starts only if still eligible).
	/// Returns true if a confirm dialog was found and clicked.
	bool clickStartConfirmOk();
	/// The players of a saved campaign who are not in the lobby. Nobody in a new one.
	std::vector<std::string> missingPlayers() const;
	/// The "waiting" details line for the CURRENT lobby mode. Resuming a saved co-op
	/// campaign names the players still missing ("Waiting for A, B on port N") because the
	/// roster is known; starting a NEW game has no roster yet, so it is the generic
	/// "Waiting for players on port N". Used everywhere the line is (re)written, so a
	/// mouse-over/out no longer overwrites the named form with the generic one.
	std::string waitingText() const;
	/// Is this the lobby of a Shared campaign? The host knows it from its world, a client from the host.
	bool sharedCampaign() const;
	/// Does a click on a player's row switch its team here? Not in a resumed or running game, and not in a Shared campaign.
	bool teamsCanSwitch() const;
	/// Serves every resuming player its world and waits for acks.
	void resumeCampaign();
	/// Introspection for the test harness.
	std::string actionButtonText() const;
	bool actionButtonVisible() const;
	std::string detailsText() const;
	std::vector<std::string> rosterNames() const;
	std::vector<std::string> rosterTeams() const;
	/// What the list shows about READY in the row of player @a id, "" without that column.
	std::string rowStatusById(int id) const;
	/// Test automation: roster row name by player id (1=host row, 2=client row),
	/// unsorted (the displayed roster is name-sorted).
	std::string rowNameById(int id) const;
	/// Test introspection: the cells of the player list as shown, top to bottom.
	std::vector<std::vector<std::string>> shownRows() const;
	/// Handler for clicking the Name arrow.
	void sortNameClick(Action* action);
	void sortLatencyClick(Action* action);
	void sortTeamClick(Action* action);

};

}
