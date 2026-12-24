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

namespace OpenXcom
{

class TextButton;
class Window;
class Text;
class TextList;
class TextEdit;
class ArrowButton;
class ToggleTextButton;
class DisableableComboBox;

/**
 * Base class for saved game screens which
 * provides the common layout and listing.
 */
class ServerList : public State
{
protected:
	TextButton *_btnHost, *_btnDirectConnect, *_btnAddServer, *_btnRefresh, *_btnCancel, *_btnFilter;
	TextEdit *_search, *_playername;
	Text *_lblPlayerName;
	Window *_window;
	Text *_txtTitle, *_txtName, *_txtPlayers, *_txtRegion, *_txtJoin, *_txtPasswordRequired;
	TextList *_lstServers;
	ArrowButton *_sortName, *_sortPlayers, *_sortRegion, *_sortPassword;
	DisableableComboBox *_cbxServer;
	Text *_txtOfflineWarning;
	// Per-configured-server probe status: 0 = waiting, 1 = online, 2 = offline.
	std::vector<int> _serverStatus;
	bool _probesStarted;
	Uint8 _serverComboColor, _serverComboDisabledColor;
	OptionsOrigin _origin;
	std::vector<ServerInfo> _servers;
	int _askedRow = 0; // the row whose join asked whether the player's own battle may go
	// selected
	std::string selectedNetworkProtocol = "NETWORK: ANY";
	std::string selectedRegion = "ANY REGION";
	std::string selectedCampaign = "Any game mode";
	std::string selectedPassword = "With or without password";
	std::string selectedModCompatibility = "All mods";
	std::string selectedManualServers = "ANY SERVER";
	unsigned int _firstValidRow = 0;
	// what the filters keep out of the list: servers the player added, and rooms
	int _hiddenAdded = 0, _hiddenRooms = 0;
	bool _sortable;
	void updateArrows();
	/// Reads the saved servers again and asks for the rooms. While a request runs, only with askAgain: for another server,
	/// a list that was opened again, or REFRESH.
	void updateServerList(bool askAgain = false);
	/// Forgets the rooms, which come from the picked server, and keeps the servers that the player added.
	void removeRooms();
	void loadServersFromJson();
	void loadFilters();
	bool removeManuallyAddedServerFromFile();
	void savePlayerNameToIpAddressFile(std::string playerName);
	bool isAllowedBySearch(std::string serverName);
	bool isAllowedByFilters(std::string region, bool passwordRequired, bool isUDP, std::string modHash, bool added, bool isCampaign);
	// Rendezvous-server selector helpers.
	void startServerProbes();
	void rebuildServerCombo();
	void updateOfflineWarning();
	void updateFetchingAnimation();
	std::string selectionFilePath();
	std::string loadSavedServerName();
	void saveSelectedServerName(const std::string& name);
  public:
	/// Creates the Saved Game state.
	ServerList();
	/// Cleans up the Saved Game state.
	virtual ~ServerList();
	/// Sets up the servers list.
	void init() override;
	/// Sorts the server list.
	void sortList(serverSort sort);
	/// Updates the server list.
	virtual void updateList();
	/// Handler for clicking the Cancel button.
	void btnCancelClick(Action *action);
	void btnFilterClick(Action* action);
	void btnSearchClick(Action* action);
	void btnRefreshClick(Action* action);
	void btnHostClick(Action* action);
	void btnDirectConnectClick(Action* action);
	void btnAddServerClick(Action* action);
	/// Handler for changing the rendezvous-server combobox.
	void cbxServerChange(Action* action);
	/// Handler for moving the mouse over a list item.
	void lstServerMouseOver(Action *action);
	/// Handler for moving the mouse outside the list borders.
	void lstServerMouseOut(Action *action);
	/// Handler for clicking the Server list.
	virtual void lstServerPress(Action *action);
	/// Joins the server in row `sel` of the server list (a left click on it). Over a custom battle of its own the player
	/// is asked first, unless `asked`.
	void joinServer(int sel, bool asked = false);
	/// The player said yes: goes on with the join that asked.
	void joinAfterQuestion() { joinServer(_askedRow, true); }
	/// Handler for clicking the Name arrow.
	void sortNameClick(Action *action);
	/// Handler for clicking the Date arrow.
	void sortPlayersClick(Action *action);
	void sortRegionClick(Action* action);
	void sortPasswordClick(Action* action);
	void edtPlayerNameChange(Action* action);
	void edtSearchChange(Action* action);
	/// disables the sort buttons.
	void disableSort();
	/// Runs the timers and handles popups.
	void think() override;
	/// Read-only access to the rendezvous-server combobox (test harness).
	DisableableComboBox* getServerCombo() const { return _cbxServer; }
	/// Read-only access to the listed servers, in row order (test harness).
	const std::vector<ServerInfo>& getServers() const { return _servers; }
	/// The line about the selected server that is shown above the list, or "" (test harness).
	std::string getNotice() const;
};

}
