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
#include <algorithm>
#include <functional>
#include  "LobbyMenu.h"
#include "../Engine/Logger.h"
#include "../Savegame/SavedGame.h"
#include "../Savegame/SavedBattleGame.h"
#include "../Engine/Game.h"
#include "../Engine/Action.h"
#include "../Engine/Exception.h"
#include "../Engine/Options.h"
#include "../Engine/Unicode.h"
#include "../Mod/Mod.h"
#include "../Engine/LocalizedText.h"
#include "../Interface/TextButton.h"
#include "../Interface/Window.h"
#include "../Interface/Text.h"
#include "../Interface/TextList.h"
#include "../Interface/ToggleTextButton.h"
#include "../Interface/ArrowButton.h"

#include "HostMenu.h"
#include "CoopLobby.h"
#include "BattleAuthority.h"
#include "SeparateEcon.h"
#include "CoopSide.h"
#include "CoopSharedStart.h"
#include "../Geoscape/GeoscapeState.h"
#include "../Battlescape/BattlescapeState.h"
#include "../Geoscape/Globe.h"
#include "../Geoscape/BaseNameState.h"
#include "../Geoscape/BuildNewBaseState.h"
#include "../Basescape/PlaceLiftState.h"
#include "../Menu/MainMenuState.h"
#include "../Menu/NewBattleState.h"
#include "../Menu/NewGameState.h"
#include "../Savegame/Base.h"

namespace OpenXcom
{

struct comparePlayerName
{
	bool _reverse;

	comparePlayerName(bool reverse) : _reverse(reverse) {}

	bool operator()(const playerInfo& a, const playerInfo& b) const
	{
		if (a.reserved == b.reserved)
		{
			return Unicode::naturalCompare(a.name, b.name);
		}
		else
		{
			return _reverse ? b.reserved : a.reserved;
		}
	}
};

struct comparePlayerTeam
{
	bool _reverse;

	comparePlayerTeam(bool reverse) : _reverse(reverse) {}

	bool operator()(const playerInfo& a, const playerInfo& b) const
	{
		if (a.reserved == b.reserved)
		{
			return Unicode::naturalCompare(a.team, b.team);
		}
		else
		{
			return _reverse ? b.reserved : a.reserved;
		}
	}
};

struct comparePlayerLatency
{
	bool _reverse;

	comparePlayerLatency(bool reverse) : _reverse(reverse) {}

	bool operator()(const playerInfo& a, const playerInfo& b) const
	{
		if (a.reserved == b.reserved)
		{
			return a.latency < b.latency;
		}
		else
		{
			return _reverse ? b.reserved : a.reserved;
		}
	}
};


/**
 * Initializes all the elements in the Saved Game screen.
 * @param game Pointer to the core game.
 * @param origin Game section that originated this state.
 * @param firstValidRow First row containing saves.
 * @param autoquick Show auto/quick saved games?
 */
LobbyMenu::LobbyMenu() : _sortable(true)
{

	// Detect the "opened mid-game" case: there has to be a running game underneath
	// to return to.
	//
	// A tactical map alone is proof enough: a battle cannot exist before a session
	// starts, and issue #93's drop teardown clears sessionLocked, so demanding it
	// would leave a coop menu opened over a live battle with no way back into it.
	// A geoscape on its own is NOT proof: the pre-game campaign lobby also has one
	// underneath (paused, created by NewGameState before the lobby), so that case
	// still needs the campaign to have actually started (sessionLocked).
	bool battleRunning = false;
	bool geoRunning = false;
	for (auto* s : _game->getStates())
	{
		if (dynamic_cast<BattlescapeState*>(s)) { battleRunning = true; }
		else if (dynamic_cast<GeoscapeState*>(s)) { geoRunning = true; }
	}
	// ...but a mode-2 lobby is a RESUME-FROM-SAVE lobby: loading a mid-battle save
	// leaves a BattlescapeState on the stack (the host's own battle) BEFORE the
	// session is live and BEFORE any client has been served its world. Treating
	// that as "return to the running game" makes RESUME pop the host straight into
	// its battle and never serve the client - the client is stranded on the lobby.
	// Such a lobby must always go through resumeCampaign(); it is never a
	// resume-to-running-game. lobbyMode stays 2 after a resumed campaign, though,
	// so once that campaign is live again (sessionLocked) its in-battle coop menu
	// still offers RESUME GAME.
	_resumeToGame = (battleRunning || (geoRunning && connectionTCP::session.sessionLocked))
		&& (connectionTCP::session.lobbyMode != 2 || connectionTCP::session.sessionLocked)
		&& !connectionTCP::session.customBattleResumePending;

	// Over a game that the partner is in, this lobby is a menu like any other: the session stays past its lobby, so a
	// partner who leaves gets the waiting window and a paused battle, and one who comes back gets the running game.
	if (!_resumeToGame || !_game->getCoopMod()->isCoopSession())
	{
		connectionTCP::session.markLobbyOpen();
	}

	// coop chat menu
	if (!_game->getCoopMod()->getChatMenu())
	{
		Font* smallFont = _game->getMod()->getFont("FONT_SMALL");
		_game->getCoopMod()->setChatMenu(new ChatMenu(smallFont, _game));
	}

	_screen = false;

	bool isMobile = false;
#ifdef __MOBILE__
	isMobile = true;
#endif

	// Create objects
	_window = new Window(this, 320, 200, 0, 0, POPUP_BOTH);

	int y = 172;
	int h = 16;

	// READY is for a game that has not started: over a running one its place goes to the other three
	int wHost = _resumeToGame ? 101 : 68;
	int wDirect = _resumeToGame ? 101 : 84;
	int wReady = _resumeToGame ? 0 : 54;
	int wAdd = _resumeToGame ? 101 : 97;

	int x = 8;
	_btnDisconnect = new TextButton(wHost, h, x, y);
	x += wHost;
	_btnChat = new TextButton(wDirect, h, x, y);
	x += wDirect;
	_btnReady = new ToggleTextButton(std::max(wReady, 1), h, x, y);
	x += wReady;
	_btnCancel = new TextButton(wAdd, h, x, y);

	_txtTitle = new Text(310, 17, 5, 7);
	_txtChangeTeam = new Text(310, 9, 5, 23);
	_txtName = new Text(150, 9, 16, isMobile ? 40 : 32);
	_txtStatus = new Text(68, 9, 134, isMobile ? 40 : 32);
	_txtTeam = new Text(110, 9, 204, isMobile ? 40 : 32);
	_txtLatency = new Text(110, 9, 263, isMobile ? 40 : 32);
	_lstPlayers = new TextList(288, isMobile ? 104 : 112, 8, isMobile ? 50 : 42);
	_txtDetails = new Text(288, 16, 16, 156);
	_sortName = new ArrowButton(ARROW_NONE, 11, 8, 16, isMobile ? 40 : 32);
	_sortTeam = new ArrowButton(ARROW_NONE, 11, 8, 204, isMobile ? 40 : 32);
	_sortLatency = new ArrowButton(ARROW_NONE, 11, 8, 263, isMobile ? 40 : 32);

	// Set palette
	setInterface("geoscape", true, _game->getSavedGame() ? _game->getSavedGame()->getSavedBattle() : 0);

	add(_window, "window", "saveMenus");
	add(_btnDisconnect, "button", "saveMenus");
	add(_btnChat, "button", "saveMenus");
	add(_btnReady, "button", "saveMenus");
	add(_btnCancel, "button", "saveMenus");
	add(_txtTitle, "text", "saveMenus");
	add(_txtChangeTeam, "text", "saveMenus");
	add(_txtName, "text", "saveMenus");
	add(_txtStatus, "text", "saveMenus");
	add(_txtTeam, "text", "saveMenus");
	add(_txtLatency, "text", "saveMenus");
	add(_lstPlayers, "list", "saveMenus");
	add(_txtDetails, "text", "saveMenus");
	add(_sortName, "text", "saveMenus");
	add(_sortTeam, "text", "saveMenus");
	add(_sortLatency, "text", "saveMenus");

	// Set up objects
	setWindowBackground(_window, "saveMenus");

	_btnDisconnect->setText("DISCONNECT");
	_btnDisconnect->onMouseClick((ActionHandler)&LobbyMenu::btnDisconnectClick);

	std::string n = SDL_GetKeyName(Options::keyChat);
	if (n.size() >= 3 && n.front() == '[' && n.back() == ']')
		n = n.substr(1, n.size() - 2); // SDL names the keypad keys "[1]"
	if (n.size() == 1)
		n[0] = (char)std::toupper((unsigned char)n[0]);

	std::string label = std::string(tr("CHAT").c_str()) + " (Press " + n + ")";
	_btnChat->setText(label.c_str());
	_btnChat->onMouseClick((ActionHandler)&LobbyMenu::btnChatClick);

	_btnReady->setText(tr("STR_COOP_LOBBY_READY"));
	_btnReady->onMousePress((ActionHandler)&LobbyMenu::btnReadyPress);

	_btnCancel->setText("CANCEL");
	_btnCancel->onMouseClick((ActionHandler)&LobbyMenu::btnCancelClick);
	_btnCancel->onKeyboardPress((ActionHandler)&LobbyMenu::btnCancelClick, Options::keyCancel);

	// Every lobby is host-driven: only the host gets an action button.
	// Campaign lobbies start/resume a campaign; the
	// skirmish lobby (mode 0, NEW BATTLE > COOP) starts the battle.
	if (connectionTCP::session.lobbyMode != 0)
	{
		if (_game->getCoopMod()->getServerOwner() == true)
		{
			_btnCancel->setText(connectionTCP::session.lobbyMode == 1 ? "START CAMPAIGN" : "RESUME CAMPAIGN");
			_btnCancel->setVisible(false); // shown once eligible (think())
		}
		else
		{
			_btnCancel->setVisible(false);
		}
	}
	else
	{
		if (_game->getCoopMod()->getServerOwner() == true)
		{
			_btnCancel->setText(connectionTCP::session.customBattleResumePending
				? "CONTINUE BATTLE" : "BATTLE SETTINGS");
			_btnCancel->setVisible(false); // shown once the peer is in (think())
		}
		else
		{
			// A custom-battle client cannot change the shared battle settings. EQUIP
			// CRAFT appears only after the host confirms and locks the craft type.
			_btnCancel->setText(tr("STR_EQUIP_CRAFT"));
			_btnCancel->setVisible(canOpenEquipCraft());
		}
	}

	// Opened mid-game -> RESUME GAME for every player (host and client),
	// overriding the lobby gating above. think() re-asserts this each tick.
	if (_resumeToGame)
	{
		_btnCancel->setText("RESUME GAME");
		_btnCancel->setVisible(true);
	}

	_txtTitle->setBig();
	_txtTitle->setAlign(ALIGN_CENTER);

	std::string lobby_title = _game->getCoopMod()->getCurrentClientServer();

	if (_game->getCoopMod()->getServerOwner() == true)
	{
		lobby_title = _game->getCoopMod()->getHostServer();
	}

	// Read-only campaign economy model so a client sees what it is
	// joining before the roster locks. Host reads its own save; a client (no
	// save yet) uses the type carried in the join handshake.
	if (connectionTCP::session.lobbyMode != 0)
	{
		int ct = connectionTCP::_lobbyCampaignType;
		if (_game->getCoopMod()->getServerOwner() == true && _game->getSavedGame())
		{
			ct = static_cast<int>(_game->getSavedGame()->getCampaignType());
		}
		lobby_title += (ct == static_cast<int>(CoopCampaignType::Shared)) ? "  [SHARED]" : "  [SEPARATE]";
	}

	_txtTitle->setText(lobby_title);

	if (isMobile)
	{
		_txtChangeTeam->setText("Left click to switch player to the other team.");
	}
	else
	{
		_txtChangeTeam->setAlign(ALIGN_CENTER);
		_txtChangeTeam->setText("Left click to switch player to the other team.");
	}

	_txtChangeTeam->setVisible(teamsCanSwitch());

	connectionTCP::forceCloseCoopStateMenu = false;
	connectionTCP::forceClosePasswordCheckMenu = false;

	_txtName->setText("Player");
	_txtTeam->setText("Team");
	_txtLatency->setText("Latency");

	_txtStatus->setText(tr("STR_COOP_LOBBY_STATUS"));
	_txtStatus->setVisible(!_resumeToGame);

	if (_resumeToGame)
		_lstPlayers->setColumns(3, 188, 59, 41);
	else
		_lstPlayers->setColumns(4, 118, 70, 59, 41);
	_lstPlayers->setSelectable(true);
	_lstPlayers->setBackground(_window);
	_lstPlayers->setMargin(8);
	_lstPlayers->onMouseOver((ActionHandler)&LobbyMenu::lstSavesMouseOver);
	_lstPlayers->onMouseOut((ActionHandler)&LobbyMenu::lstSavesMouseOut);
	_lstPlayers->onMousePress((ActionHandler)&LobbyMenu::lstSavesPress);

	Uint8 color = 239; // 239 or 255

	if (_game->getSavedGame())
	{
		if (_game->getSavedGame()->getSavedBattle())
		{
			color = 255;
		}
	}

	_txtDetails->setWordWrap(true);
	_waitingShown = waitingText();
	_txtDetails->setText(tr("STR_DETAILS").arg(_waitingShown));

	_sortName->setX(_sortName->getX() + _txtName->getTextWidth() + 5);
	_sortName->onMouseClick((ActionHandler)&LobbyMenu::sortNameClick);

	_sortLatency->setX(_sortLatency->getX() + _txtLatency->getTextWidth() + 5);
	_sortLatency->onMouseClick((ActionHandler)&LobbyMenu::sortLatencyClick);

	_sortTeam->setX(_sortTeam->getX() + _txtTeam->getTextWidth() + 5);
	_sortTeam->onMouseClick((ActionHandler)&LobbyMenu::sortTeamClick);

	updateArrows();
	updateReady();

}

/**
 *
 */
LobbyMenu::~LobbyMenu()
{

}

/**
 * Refreshes the saves list.
 */
void LobbyMenu::init()
{
	State::init();

	// coop chat menu
	if (!_game->getCoopMod()->getChatMenu())
	{
		Font* smallFont = _game->getMod()->getFont("FONT_SMALL");
		_game->getCoopMod()->setChatMenu(new ChatMenu(smallFont, _game));
	}

	_origin = OPT_MENU;

	if (_game->getSavedGame())
	{
		if (_game->getSavedGame()->getSavedBattle())
		{
			_origin = OPT_BATTLESCAPE;
		}
	}

	if (_origin == OPT_BATTLESCAPE)
	{
		applyBattlescapeTheme("saveMenus");
	}

	_lstPlayers->clearList();
	sortList(Options::playerOrder);

}

void LobbyMenu::sortList(playerSort sort)
{
	switch (sort)
	{
	case SORT_NAME_LOBBY_ASC:
		std::sort(_connectedPlayers.begin(), _connectedPlayers.end(), comparePlayerName(false));
		break;
	case SORT_NAME_LOBBY_DESC:
		std::sort(_connectedPlayers.rbegin(), _connectedPlayers.rend(), comparePlayerName(true));
		break;
	case SORT_TEAM_LOBBY_ASC:
		std::sort(_connectedPlayers.begin(), _connectedPlayers.end(), comparePlayerTeam(false));
		break;
	case SORT_TEAM_LOBBY_DESC:
		std::sort(_connectedPlayers.rbegin(), _connectedPlayers.rend(), comparePlayerTeam(true));
		break;
	case SORT_LATENCY_LOBBY_ASC:
		std::sort(_connectedPlayers.begin(), _connectedPlayers.end(), comparePlayerLatency(false));
			break;
	case SORT_LATENCY_LOBBY_DESC:
		std::sort(_connectedPlayers.rbegin(), _connectedPlayers.rend(), comparePlayerLatency(true));
		break;
	}
	updateList();
}

void LobbyMenu::updateList()
{
	int row = 0;
	int color = _lstPlayers->getSecondaryColor();
	for (auto &playerInfo : _connectedPlayers)
	{
		std::string latencyText = playerInfo.latency + " ms";
		if (_resumeToGame)
			_lstPlayers->addRow(3, playerInfo.name.c_str(), playerInfo.team.c_str(), latencyText.c_str());
		else
			_lstPlayers->addRow(4, playerInfo.name.c_str(), readyText(playerInfo.id - 1).c_str(), playerInfo.team.c_str(), latencyText.c_str());
		if (playerInfo.reserved && _origin != OPT_BATTLESCAPE)
		{
			_lstPlayers->setRowColor(row, color);
		}
		row++;
	}
}

/**
 * Updates the sorting arrows based
 * on the current setting.
 */
void LobbyMenu::updateArrows()
{
	_sortName->setShape(ARROW_NONE);
	_sortLatency->setShape(ARROW_NONE);
	switch (Options::playerOrder)
	{
	case SORT_NAME_LOBBY_ASC:
		_sortName->setShape(ARROW_SMALL_UP);
		break;
	case SORT_NAME_LOBBY_DESC:
		_sortName->setShape(ARROW_SMALL_DOWN);
		break;
	case SORT_LATENCY_LOBBY_ASC:
		_sortLatency->setShape(ARROW_SMALL_UP);
		break;
	case SORT_LATENCY_LOBBY_DESC:
		_sortLatency->setShape(ARROW_SMALL_DOWN);
		break;
	}

}

/**
 * Returns to the previous screen.
 * @param action Pointer to an action.
 */
/**
 * Confirmation dialog for START CAMPAIGN: the player set and teams are
 * locked once the campaign begins. File-local.
 */
class ConfirmStartCampaignState : public State
{
private:
	LobbyMenu *_lobby;
	Window *_window;
	Text *_txtMessage;
	TextButton *_btnOk, *_btnCancel;
public:
	ConfirmStartCampaignState(LobbyMenu *lobby) : _lobby(lobby)
	{
		_screen = false;

		_window = new Window(this, 256, 100, 32, 50, POPUP_BOTH);
		_txtMessage = new Text(240, 48, 40, 60);
		_btnOk = new TextButton(100, 16, 44, 124);
		_btnCancel = new TextButton(100, 16, 176, 124);

		setInterface("geoscape", true, _game->getSavedGame() ? _game->getSavedGame()->getSavedBattle() : 0);

		add(_window, "window", "saveMenus");
		add(_txtMessage, "text", "saveMenus");
		add(_btnOk, "button", "saveMenus");
		add(_btnCancel, "button", "saveMenus");

		centerAllSurfaces();

		setWindowBackground(_window, "saveMenus");

		_txtMessage->setAlign(ALIGN_CENTER);
		_txtMessage->setWordWrap(true);
		_txtMessage->setText("Once the campaign starts, the number and names of the players cannot be changed. Are you sure you want to start?");

		_btnOk->setText("OK");
		_btnOk->onMouseClick((ActionHandler)&ConfirmStartCampaignState::btnOkClick);
		_btnCancel->setText("CANCEL");
		_btnCancel->onMouseClick((ActionHandler)&ConfirmStartCampaignState::btnCancelClick);
		_btnCancel->onKeyboardPress((ActionHandler)&ConfirmStartCampaignState::btnCancelClick, Options::keyCancel);
	}

	void btnOkClick(Action *)
	{
		LobbyMenu *lobby = _lobby;
		_game->popState(); // this dialog
		// Re-check at the commit point - a client may have dropped
		// while this dialog was open. If so, do NOT start; the lobby underneath
		// already shows the not-eligible state (START button hidden, the ctor's
		// "Waiting for players on port X" details). startCampaign() also guards
		// defensively, but bail here so no side effect is even attempted.
		if (!lobby->startEligible())
		{
			Log(LOG_INFO) << "[coop] START CAMPAIGN aborted: lobby no longer eligible at confirm time";
			return;
		}
		lobby->startCampaign();
	}

	void btnCancelClick(Action *)
	{
		_game->popState(); // back to the lobby
	}

	// Nothing else pops this dialog when a client drops or takes READY back
	// (only the top state's think() runs, so the lobby underneath is dormant).
	// Watch eligibility here and dismiss ourselves the moment it is gone,
	// so the host never confirms a start into a departed roster. btnOkClick
	// re-checks too, covering the click-before-this-fires race.
	void think() override
	{
		State::think();
		if (!_lobby->startEligible())
		{
			Log(LOG_INFO) << "[coop] START CAMPAIGN confirm dialog dismissed: a player left or took READY back";
			_game->popState();
		}
	}
};

/**
 * coop: the small dialog a NEW co-op
 * campaign lobby opens when a team pick would put both players on the Alien team - there are no PvE2 (game mode 4) campaigns; PvE2
 * stays a Custom Battle mode. One OK button closes it; the pick itself was refused (LobbyMenu::setPlayerTeam). File-local, as
 * ConfirmStartCampaignState.
 * coop: RESUME of a co-op campaign save played in PvE2 opens it too (LobbyMenu::resumeCampaign); OK returns to that lobby.
 * coop: a NEW Shared campaign lobby opens it with its own message when a pick would put either player on the Alien team.
 * @param messageId The language string the dialog shows.
 */
class CampaignTeamRefusedState : public State
{
private:
	Window *_window;
	Text *_txtMessage;
	TextButton *_btnOk;
public:
	explicit CampaignTeamRefusedState(const std::string &messageId)
	{
		_screen = false;

		_window = new Window(this, 256, 100, 32, 50, POPUP_BOTH);
		_txtMessage = new Text(240, 48, 40, 60);
		_btnOk = new TextButton(100, 16, 110, 124);

		setInterface("geoscape", true, _game->getSavedGame() ? _game->getSavedGame()->getSavedBattle() : 0);

		add(_window, "window", "saveMenus");
		add(_txtMessage, "text", "saveMenus");
		add(_btnOk, "button", "saveMenus");

		centerAllSurfaces();

		setWindowBackground(_window, "saveMenus");

		_txtMessage->setAlign(ALIGN_CENTER);
		_txtMessage->setWordWrap(true);
		_txtMessage->setText(tr(messageId));

		_btnOk->setText("OK");
		_btnOk->onMouseClick((ActionHandler)&CampaignTeamRefusedState::btnOkClick);
		_btnOk->onKeyboardPress((ActionHandler)&CampaignTeamRefusedState::btnOkClick, Options::keyOk);
		_btnOk->onKeyboardPress((ActionHandler)&CampaignTeamRefusedState::btnOkClick, Options::keyCancel);
	}

	void btnOkClick(Action *)
	{
		_game->popState(); // back to the lobby
	}
};

bool LobbyMenu::playersHere() const
{
	// >= 1 non-host client attached; N=1 transport today. NOT
	// getCoopStatic(): onConnect==1 merely means the host is listening.
	return connectionTCP::session.clientInLobby;
}

bool LobbyMenu::startEligible() const
{
	return playersHere() && CoopLobby::everybodyReady(_game);
}

/**
 * Tells the others that this player wants to start, or not yet.
 */
void LobbyMenu::btnReadyPress(Action*)
{
	CoopLobby::press(_game, _btnReady->getPressed());
	updateReady();
}

std::string LobbyMenu::readyText(int seat) const
{
	return tr(CoopLobby::ready(seat) ? "STR_COOP_LOBBY_READY" : "STR_COOP_LOBBY_NOT_READY");
}

void LobbyMenu::updateReady()
{
	_btnReady->setVisible(!_resumeToGame && CoopLobby::beforeStart(_game));
	const bool mine = CoopLobby::ready(CoopLobby::mySeat());
	if (_btnReady->getPressed() != mine)
		_btnReady->setPressed(mine);

	std::string shown(CoopLobby::settingsChanged() ? "*" : "");
	for (int seat = 0; seat < CoopLobby::MAX_SEATS; ++seat)
		shown += CoopLobby::ready(seat) ? "1" : "0";
	if (shown != _readyShown)
	{
		_readyShown = shown;
		_rosterRefreshed = false; // the list and the start button follow in this frame
	}
}

std::string LobbyMenu::actionButtonText() const
{
	return _btnCancel->getText();
}

bool LobbyMenu::actionButtonVisible() const
{
	return _btnCancel->getVisible();
}

std::string LobbyMenu::detailsText() const
{
	return _txtDetails->getText();
}

std::vector<std::string> LobbyMenu::rosterNames() const
{
	std::vector<std::string> names;
	for (const auto &p : _connectedPlayers)
	{
		names.push_back(p.name);
	}
	return names;
}

std::vector<std::string> LobbyMenu::rosterTeams() const
{
	std::vector<std::string> teams;
	for (const auto &p : _connectedPlayers)
	{
		teams.push_back(p.team);
	}
	return teams;
}

std::string LobbyMenu::rowStatusById(int id) const
{
	for (size_t row = 0; !_resumeToGame && row < _connectedPlayers.size(); ++row)
	{
		if (_connectedPlayers[row].id == id && row < _lstPlayers->getTexts())
		{
			return _lstPlayers->getCellText(row, 1);
		}
	}
	return "";
}

/// Test automation: the name in a specific roster ROW by player id (unsorted),
/// since the displayed roster is sorted so row order is not id order. id 1 = the
/// host row, id 2 = the client row.
std::string LobbyMenu::rowNameById(int id) const
{
	for (const auto &p : _connectedPlayers)
	{
		if (p.id == id)
		{
			return p.name;
		}
	}
	return "";
}

std::string LobbyMenu::campaignSeatName(int seat) const
{
	return CoopLobby::name(_game, seat);
}

std::string LobbyMenu::campaignSeatDisplayName(int seat) const
{
	const std::string playerName = campaignSeatName(seat);
	SavedGame* save = _game->getSavedGame();
	if (!save || !save->isSeparateCoopCampaign()
		|| !save->getSeparateCampaign().haveDifferentFactions())
		return playerName;

	const std::string factionName = SeparateEcon::factionDisplayName(_game, playerName);
	return factionName.empty() ? playerName
		: playerName + " (" + factionName + ")";
}

std::vector<std::string> LobbyMenu::missingPlayers() const
{
	// registered players (minus the host) not currently connected
	std::vector<std::string> missing;
	if (!_game->getSavedGame())
	{
		return missing;
	}
	std::string hostName = campaignSeatName(0);
	std::string connectedClient = connectionTCP::session.clientInLobby
									  ? campaignSeatName(1)
									  : "";
	for (const auto &p : _game->getSavedGame()->getCoopPlayers())
	{
		if (p != hostName && p != connectedClient)
		{
			missing.push_back(p);
		}
	}
	return missing;
}

void LobbyMenu::resumeCampaign()
{

	// coop: there are no PvE2 (game mode 4) campaigns, so a co-op campaign save
	// played in PvE2 - only older versions could write one - is not resumed: the team-refused dialog, nothing sent, the session and both
	// lobbies as they were. The mode is the save's own (SavedGame::getCoopLoadedGamemode): the host window set the live one to 1. A
	// Custom Battle save has no countries, so it is never a campaign context and PvE2 stays legal there.
	if (_game->getCoopMod()->inCoopCampaignContext() && _game->getSavedGame()->getCoopLoadedGamemode() == 4)
	{
		Log(LOG_INFO) << "[coop] campaign RESUME refused: the save was played in PvE2 (game mode 4)";
		_game->pushState(new CampaignTeamRefusedState("STR_COOP_CAMPAIGN_NEEDS_XCOM_PLAYER"));
		return;
	}

	connectionTCP::session.campaignStarted();
	_game->getSavedGame()->setCoopPlayedHere();

	// battle save: after the geoscape world ack, stream the battle (2c)
	connectionTCP::session.armResumeHandshake(_game->getSavedGame()->getSavedBattle() != nullptr);

	// Campaign modes always serve the host's one authoritative world. Always take campaign_resume
	// for Shared/Separate: the client's
	// request_load_progress makes the host serialize the CURRENT world fresh and
	// stream it (streamSharedWorldToClient). Never build a fresh client world.

	// coop: the host plays the aliens on one world and this save was made before the X-COM player's first base reached it
	// (the START autosave, or SAVE & QUIT while waiting for that base). Resume it as a new start: the X-COM player places
	// its base again and month zero runs here after RESUME.
	if (CoopSide::waitingForFirstXcomBase(_game->getSavedGame()))
	{
		connectionTCP::session.lobbyMode = 1;
		Json::Value start = connectionTCP::buildCampaignStartPacket(_game->getSavedGame());
		_game->getCoopMod()->sendTCPPacketData(start.toStyledString());
		returnToRunningGame();
		_game->pushState(new CoopState(COOP_DLG_WAIT_BASES));
		return;
	}
	// coop: the X-COM player's first base is here but month zero has not run (a drop before RESUME, then SAVE & QUIT):
	// the world is served as usual and month zero runs and streams after RESUME, as at a new start.
	if (CoopSide::pvpOneWorld(_game->getSavedGame()) && CoopSide::hostPlaysAliens(CoopSide::gamemode(_game->getSavedGame()))
		&& _game->getSavedGame()->getMonthsPassed() == -1)
		connectionTCP::session.lobbyMode = 1;

	if ((_game->getCoopMod()->isSharedCampaign() || _game->getCoopMod()->isSeparateCampaign()))
	{
		Json::Value root;
		root["state"] = "campaign_resume";
		_game->getCoopMod()->sendTCPPacketData(root.toStyledString());
	}
	else
	{
		Json::Value root = connectionTCP::buildCampaignStartPacket(_game->getSavedGame());
		_game->getCoopMod()->sendTCPPacketData(root.toStyledString());
	}

	// close the lobby (popping anything stacked above it) and hold until
	// every player reports its world loaded. A host that disconnected in its running campaign and hosted it again has
	// the pause menu under the lobby: that closes too, so RESUME leads back to the globe or the battle.
	returnToRunningGame();

	// coop: a Shared campaign saved at START CAMPAIGN, before its first base was named: the host places the base again,
	// under the wait dialog, and the second player watches it as at START CAMPAIGN
	if (CoopSharedStart::resumesPlacement(_game))
	{
		GeoscapeState *gs = nullptr;
		for (auto *s : _game->getStates())
		{
			if (auto *g = dynamic_cast<GeoscapeState *>(s))
				gs = g;
		}
		beginInitialBasePlacement(_game, gs, _game->getSavedGame()->getBases()->front());
		Log(LOG_INFO) << "[coop-shared] the resumed campaign's first base is not placed: the host places it again";
	}

	_game->pushState(new CoopState(COOP_DLG_WAIT_PLAYERS));

}

void LobbyMenu::openStartConfirmDialog()
{
	_game->pushState(new ConfirmStartCampaignState(this));
}

/**
 * Return from the mid-game coop menu to the running game. The lobby was
 * opened over a live session; the connection and shared world stay up, so just pop the
 * coop-menu states (this lobby + the pause menu it came from) back down to it.
 * Restores the lobby-closed flag in case this menu's ctor cleared it.
 *
 * Issue #93: "the running game" is whatever the menu was opened OVER, which mid-mission
 * is the BATTLE, not the geoscape. Every co-op battle has a geoscape at the bottom of
 * the stack (a campaign's own world; in a skirmish the one LoadGameState creates before
 * pushing the streamed battle), so stopping only at a GeoscapeState popped the live
 * BattlescapeState and dropped the player on a globe with an orphaned battle in its
 * world. A battlescape always sits ABOVE its geoscape, so stopping at either one lands
 * on the battle when a mission is running and on the globe when one is not.
 */
void LobbyMenu::returnToRunningGame()
{
	connectionTCP::session.markLobbyClosed();
	// Pop every state above the running game (bounded by the stack depth).
	int guard = 0;
	while (guard++ < 32 && _game->getStates().size() > 1
		&& !dynamic_cast<GeoscapeState*>(_game->getStates().back())
		&& !dynamic_cast<BattlescapeState*>(_game->getStates().back()))
	{
		_game->popState();
	}
}

bool LobbyMenu::clickStartConfirmOk()
{
	if (_game->getStates().empty())
	{
		return false;
	}
	ConfirmStartCampaignState *dlg = dynamic_cast<ConfirmStartCampaignState *>(_game->getStates().back());
	if (!dlg)
	{
		return false;
	}
	dlg->btnOkClick(nullptr); // the real click path: pop + re-check + maybe start
	return true;
}

void LobbyMenu::startCampaign()
{

	// Never start with a departed roster. Every UI path re-checks
	// before reaching here, but guard defensively for any direct caller (the
	// harness lobby_start_campaign command calls this). No side effects on refusal.
	if (!startEligible())
	{
		Log(LOG_INFO) << "[coop] startCampaign refused: lobby no longer start-eligible (client left)";
		return;
	}

	// lock players and teams (change_team refuses while locked)
	connectionTCP::session.campaignStarted();
	_game->getSavedGame()->setCoopPlayedHere();

	// A NEW campaign always mints a fresh saveID and starts with no stale transfers
	// (a second campaign in the same process must not reuse the first
	// campaign's ID or its stored world blobs). resumeCampaign keeps the
	// loaded ID. The campaign_start packet built below carries this fresh ID and
	// the client adopts it (connectionTCP campaign_start handler); the join-time
	// mint (connectionTCP ~7149) remains only as a handshake fallback.
	connectionTCP::saveID = _game->getCoopMod()->getDateTimeCoop();
	{
		std::lock_guard<std::mutex> lock(connectionTCP::coopFilesMutex);
		connectionTCP::coopFilesHost.clear();
		connectionTCP::coopFilesClient.clear();
	}

	// the locked player list, host first
	std::vector<std::string> players;
	players.push_back(_game->getCoopMod()->getHostName());
	players.push_back(_game->getCoopMod()->getCurrentClientName());
	_game->getSavedGame()->setCoopPlayers(players);
	_game->getSavedGame()->setCoopSave(true);
	_game->getSavedGame()->setWorldGamemode(connectionTCP::_coopGamemode);
	// coop: when the host plays the aliens on one world it owns no base. The new game's unplaced starting base leaves
	// the world before the first save; the X-COM player's first base arrives from the client and month zero waits for it.
	if (_game->getSavedGame()->pvpOneWorldAlienHere())
	{
		std::vector<Base*>* bases = _game->getSavedGame()->getBases();
		for (Base* base : *bases)
			delete base;
		bases->clear();
		_game->getSavedGame()->setSelectedBase(0);
	}

	// initial save right at START so a crash during base building resumes
	// into base placement. Direct write: the funnel's client-progress
	// pull has nothing to pull yet.
	try
	{
		_game->getSavedGame()->save("_autogeo_.asav", _game->getMod());
	}
	catch (const std::exception &e)
	{
		Log(LOG_ERROR) << "[coop] initial campaign save failed: " << e.what();
	}

	// clients: create their worlds and start base building
	Json::Value root = connectionTCP::buildCampaignStartPacket(_game->getSavedGame());
	_game->getCoopMod()->sendTCPPacketData(root.toStyledString());

	// host: close the lobby (popping whatever sits above it, e.g. the
	// Profile pushed by the join handshake) and place the first base
	closeLobby();

	GeoscapeState *gs = nullptr;
	for (auto *s : _game->getStates())
	{
		if (auto *g = dynamic_cast<GeoscapeState *>(s))
		{
			gs = g;
		}
	}

	if (!CoopSide::thisMachinePlaysAliens(_game->getSavedGame()))
	{
		const int gamemode = _game->getCoopMod()->getCoopGamemode();
		// A PvP campaign names the X-COM player on every base; here the host plays X-COM.
		if (!CoopSide::hostPlaysAliens(gamemode))
			_game->getSavedGame()->getBases()->back()->setOwnerPlayerName(_game->getCoopMod()->getHostName());
		_game->getCoopMod()->refreshSeparateBaseOwnership();
		beginInitialBasePlacement(_game, gs, _game->getSavedGame()->getBases()->back());
		// coop: a Shared partner gets this world now and watches the site pick on its own globe
		CoopSharedStart::streamEarlyWorld(_game);
	}
	else
	{
		// coop: the host plays the aliens on one world. It places no base and waits for the X-COM player's first base;
		// once it is in this world the wait turns ready, and the host's RESUME runs month zero here and streams the world.
		_game->pushState(new CoopState(COOP_DLG_WAIT_BASES));
	}

}

void LobbyMenu::btnCancelClick(Action*)
{

	// Opened mid-game -> the button is RESUME GAME. The shared world is
	// already live on every machine, so just return to it (no re-handshake), for the
	// host and the client alike. Handled before any lobby-start logic.
	if (_resumeToGame)
	{
		returnToRunningGame();
		return;
	}

	// campaign lobby: the button is START/RESUME CAMPAIGN, host only
	if (connectionTCP::session.lobbyMode != 0)
	{
		if (connectionTCP::session.lobbyMode == 1
			&& _game->getCoopMod()->getServerOwner() == true
			&& connectionTCP::session.sessionLocked == false
			&& startEligible())
		{
			_game->pushState(new ConfirmStartCampaignState(this));
		}
		else if (connectionTCP::session.lobbyMode == 2
			&& _game->getCoopMod()->getServerOwner() == true
			&& missingPlayers().empty()
			&& startEligible())
		{
			resumeCampaign();
		}
		return;
	}

	// Skirmish lobby (NEW BATTLE > COOP): the host returns to BATTLE SETTINGS,
	// while a client opens the local craft-equipment screen without leaving the
	// lobby. CraftInfoState is pushed above LobbyMenu, so closing it returns here.
	if (_game->getCoopMod()->getServerOwner() == false)
	{
		openEquipCraft();
		return;
	}

	if (connectionTCP::session.sessionLocked == false)
	{
		if (connectionTCP::session.customBattleResumePending)
		{
			continueCustomBattle(); // only when everybody is READY
		}
		else if (playersHere())
		{
			openBattleSettings();
		}
		return;
	}

	if (_game->getCoopMod()->getCoopStatic() == true && _game->getCoopMod()->isCoopSession() == true)
	{
		connectionTCP::session.markLobbyClosed();
		_game->popState();

		if (connectionTCP::LobbyFileStatus == 1 && _game->getCoopMod()->getCoopStatic() == true)
		{
			Json::Value root;

			root["state"] = "SEND_FILE_HOST_SAVE";

			_game->getCoopMod()->sendTCPPacketData(root.toStyledString());

			// fix
			connectionTCP::LobbyFileStatus = -1;

		}
		else if (connectionTCP::LobbyFileStatus == 2 && _game->getCoopMod()->getCoopStatic() == true)
		{
			Json::Value root;

			root["state"] = "SEND_FILE_CLIENT_SAVE";

			_game->getCoopMod()->inventory_battle_window = false;

			_game->getCoopMod()->sendTCPPacketData(root.toStyledString());

			_game->pushState(new CoopState(1));

			// fix
			connectionTCP::LobbyFileStatus = -1;

		}

	}
	// If the session is locked and there is no connection, exit the lobby menu and disconnect
	else
	{

		if (_game->getCoopMod()->getServerOwner() == false)
		{
			connectionTCP::session.markLobbyClosed();
			_game->popState();
			_game->getCoopMod()->disconnectTCP(true);
		}

	}

}

void LobbyMenu::pushServerListUnlessPresent()
{
	// ServerList's ctor dereferences the SavedGame (getCountries()); a fresh
	// client that never received a world (new-campaign lobby, mid-join rejoin) has none,
	// so pushing the browser would crash - land back on the state underneath.
	if (!_game->getSavedGame())
	{
		return;
	}
	for (auto* s : _game->getStates())
	{
		if (dynamic_cast<ServerList*>(s) != nullptr)
		{
			return; // the browser we came from is already underneath
		}
	}
	_game->pushState(new ServerList());
}

/**
 * Host pressed BATTLE SETTINGS in the skirmish lobby (mode 0).
 *
 * Steps back to the NEW BATTLE setup screen sitting underneath so the host can
 * finalise craft, equipment, enemy types and so on. The CLIENT deliberately
 * stays in the lobby: the session is live but nothing has started yet. The host
 * can bounce between the two freely - the setup screen's COOP button re-opens
 * this lobby - and the battle only begins when the host presses OK there, which
 * is what releases the client from the lobby (NewBattleState::btnOkClick).
 *
 * Deliberately does NOT lock the session: locking happens when the battle
 * actually starts, so a return trip to the lobby still offers BATTLE SETTINGS.
 */
void LobbyMenu::openBattleSettings()
{
	closeLobby();
}

void LobbyMenu::continueCustomBattle()
{
	if (!_game->getCoopMod()->getServerOwner()
		|| !connectionTCP::session.customBattleResumePending
		|| !startEligible()
		|| !_game->getSavedGame()
		|| !_game->getSavedGame()->getSavedBattle())
	{
		return;
	}

	connectionTCP::session.campaignStarted();

	// coop: no `custom_battle_continue` send - the client has no receiver for it; the
	// client leaves its lobby when the battle offer that follows loads (coopUnwindToSafeState), as at a fresh battle start.

	closeLobby();
	connectionTCP::session.finishCustomBattleResume();
	connectionTCP::session.beginCustomBattleResumeLoad();
	_game->getCoopMod()->inventory_battle_window = false;

	// HostMenu was opened over the loaded battle's PauseState. Return the host
	// to that BattlescapeState before the peer begins loading its snapshot.
	int guard = 0;
	while (guard++ < 32 && _game->getStates().size() > 1
		&& dynamic_cast<BattlescapeState*>(_game->getStates().back()) == nullptr)
	{
		_game->popState();
	}
	_game->getCoopMod()->_battleInit = false;
	_game->pushState(new CoopState(COOP_DLG_WAIT_PLAYERS));

	_game->getCoopMod()->streamSkirmishBattleToClient();
}

/**
 * Can the custom-battle client open the local EQUIP CRAFT screen safely?
 *
 * A client can briefly enter the lobby before its local New Battle save has a
 * base/craft. Keep the action button hidden until all required objects exist.
 */
bool LobbyMenu::canOpenEquipCraft() const
{
	// The client must not enter equipment preparation until the host has
	// confirmed and locked the shared craft type in NewBattleState.
	if (!_game->getCoopMod()->isCustomBattleCraftLocked())
	{
		return false;
	}

	SavedGame *save = _game->getSavedGame();
	if (!save || save->getBases()->empty()
		|| !save->getBases()->front()
		|| save->getBases()->front()->getCrafts()->empty())
	{
		return false;
	}

	// The custom-battle NewBattleState remains underneath LobbyMenu on both
	// machines. Reuse its existing EQUIP CRAFT handler instead of duplicating
	// the craft-rule and soldier-capacity synchronization here.
	for (State *state : _game->getStates())
	{
		if (dynamic_cast<NewBattleState*>(state) != nullptr)
		{
			return true;
		}
	}

	return false;
}

/**
 * Client-side custom-battle action: invoke the EQUIP CRAFT handler of the
 * NewBattleState underneath this lobby. That handler first applies the craft
 * type selected by the host and then pushes CraftInfoState. LobbyMenu remains
 * underneath, so closing the craft screen returns the client to the lobby.
 */
void LobbyMenu::openEquipCraft()
{
	if (!canOpenEquipCraft())
	{
		return;
	}

	for (State *state : _game->getStates())
	{
		if (NewBattleState *newBattle = dynamic_cast<NewBattleState*>(state))
		{
			newBattle->btnEquipClick(nullptr);
			return;
		}
	}
}

void LobbyMenu::closeLobby()
{
	// pop everything above the lobby, then the lobby itself; the world/geoscape
	// beneath survives and the session records that the lobby is gone.
	connectionTCP::session.markLobbyClosed();
	while (!_game->getStates().empty())
	{
		bool isLobby = dynamic_cast<LobbyMenu*>(_game->getStates().back()) != nullptr;
		_game->popState();
		if (isLobby)
		{
			break;
		}
	}
}

void LobbyMenu::btnDisconnectClick(Action* action)
{

	connectionTCP::session.markLobbyClosed();
	Options::clearSessionOverrides(); // the host can host again from the next window, with its own values

	_game->popState();

	// Disconnect BEFORE dropping the role: the teardown classifies the
	// machine from session.role, and falsifying it first made the cleanup run
	// the client path on a host (the disconnect->cancel bug family).
	// If the host presses the disconnect button, disconnect and return to the Host menu
	if (_game->getCoopMod()->getCoopCampaign() == true && _game->getCoopMod()->getServerOwner() == true)
	{
		_game->getCoopMod()->disconnectTCP(true);
		_game->getCoopMod()->setServerOwner(false);
		_game->pushState(new HostMenu());
	}
	// If the client presses Disconnect, disconnect and return to the main menu
	else if (_game->getCoopMod()->getCoopCampaign() == true && _game->getCoopMod()->getServerOwner() == false)
	{
		_game->getCoopMod()->tellHostOfLeave();
		_game->getCoopMod()->disconnectTCP();
		_game->getCoopMod()->setServerOwner(false);
		pushServerListUnlessPresent();
	}
	// The second player leaves the host's running custom battle: that battle is the host's, so it goes, as with ABANDON
	// GAME. The server list opens over a new NEW BATTLE window, where joining and hosting work as from the main menu.
	// The phase tells the session's battle from one that was loaded here before this player joined.
	else if (_game->getCoopMod()->getServerOwner() == false
		&& _game->getSavedGame() && _game->getSavedGame()->getSavedBattle()
		&& coopBattleAuthority().phase != CoopBattlePhase::Idle)
	{
		_game->getCoopMod()->disconnectTCP(true);
		_game->getCoopMod()->setServerOwner(false);
		_game->resetTouchButtonFlags();
		_game->setState(new GoToMainMenuState(false, false, true));
	}
	// Otherwise, do nothing and just return to the server list
	else
	{
		// Prevent returning to the main menu
		_game->getCoopMod()->disconnectTCP(true);
		_game->getCoopMod()->setServerOwner(false);
		pushServerListUnlessPresent();
	}

}

void LobbyMenu::btnChatClick(Action* action)
{

	// coop chat menu
	if (!_game->getCoopMod()->getChatMenu())
	{
		Font* smallFont = _game->getMod()->getFont("FONT_SMALL");
		_game->getCoopMod()->setChatMenu(new ChatMenu(smallFont, _game));
	}

	if (_game->getCoopMod()->getChatMenu())
	{
		_game->getCoopMod()->getChatMenu()->setActive(!_game->getCoopMod()->getChatMenu()->isActive());
	}
	
}

/**
 * The details line: who is missing, or that all are here and who acts next. Resuming a saved co-op campaign
 * (lobbyMode 2) knows its roster, so it names who is still missing; a NEW game has no
 * roster yet and stays generic. Centralised so the mouse-over/out handlers below cannot
 * overwrite the named form with the generic one.
 */
std::string LobbyMenu::waitingText() const
{
	const bool host = _game->getCoopMod()->getServerOwner();
	const std::vector<std::string> missing = host && connectionTCP::session.lobbyMode == 2 ? missingPlayers() : std::vector<std::string>();
	if (!missing.empty())
	{
		std::string wait = "Waiting for ";
		for (size_t i = 0; i < missing.size(); ++i)
		{
			if (i > 0) wait += ", ";
			wait += missing[i];
		}
		wait += " on port " + std::to_string(tcp_port);
		return wait;
	}
	if (host && !playersHere())
	{
		return "Waiting for players on port " + std::to_string(tcp_port);
	}

	// the second player sees this lobby only while it is connected
	std::string text = "All players connected";
	if (_resumeToGame || connectionTCP::session.sessionLocked)
	{
		return text;
	}
	if (!CoopLobby::notReady().empty())
	{
		if (CoopLobby::settingsChanged())
			return tr("STR_COOP_LOBBY_SETTINGS_CHANGED");
		if (CoopLobby::ready(CoopLobby::mySeat()))
			return tr("STR_COOP_LOBBY_WAITING_FOR_READY").arg(CoopLobby::notReadyNames(_game));
		const bool choosesBattle = host && connectionTCP::session.lobbyMode == 0 && !connectionTCP::session.customBattleResumePending;
		return tr(choosesBattle ? "STR_COOP_LOBBY_CHOOSE_THEN_READY" : "STR_COOP_LOBBY_PRESS_READY");
	}
	if (host)
	{
		return text + ". Press " + _btnCancel->getText() + ".";
	}
	return text + ". Waiting for " + campaignSeatName(0)
		+ (connectionTCP::session.lobbyMode == 0 ? " to start the battle."
			: connectionTCP::session.lobbyMode == 1 ? " to start the campaign." : " to resume the campaign.");
}

bool LobbyMenu::teamsCanSwitch() const
{
	return _game->getCoopMod()->getServerOwner() == true && connectionTCP::session.sessionLocked == false
		&& connectionTCP::session.lobbyMode != 2 && !connectionTCP::session.customBattleResumePending;
}

/**
 * Shows the details of the currently hovered save.
 * @param action Pointer to an action.
 */
void LobbyMenu::lstSavesMouseOver(Action*)
{
	int sel = _lstPlayers->getSelectedRow() - _firstValidRow;
	std::string wstr;
	if (sel >= 0 && sel < (int)_connectedPlayers.size())
	{
		wstr = _connectedPlayers[sel].details;
	}
	if (wstr.empty())
		wstr = waitingText();
	_txtDetails->setText(tr("STR_DETAILS").arg(wstr));
}

/**
 * Clears the details.
 * @param action Pointer to an action.
 */
void LobbyMenu::lstSavesMouseOut(Action*)
{
	_txtDetails->setText(tr("STR_DETAILS").arg(waitingText()));
}

/**
 * Deletes the selected save.
 * @param action Pointer to an action.
 */
void LobbyMenu::lstSavesPress(Action* action)
{

	// The host switches a player to another team.
	if (_game->getCoopMod()->getServerOwner() == true && action->getDetails()->button.button == SDL_BUTTON_LEFT && connectionTCP::session.sessionLocked == false)
	{
		setPlayerTeam(_lstPlayers->getSelectedRow() - _firstValidRow, "");
	}
	else if (_game->getCoopMod()->getServerOwner() == true && action->getDetails()->button.button == SDL_BUTTON_RIGHT)
	{

		int sel = _lstPlayers->getSelectedRow() - _firstValidRow;
		if (sel >= 0 && sel < (int)_connectedPlayers.size())
		{

			if (_connectedPlayers[sel].id != 1)
			{

				_game->pushState(new CoopState(12345));

			}

		}

	}
}

/**
 * Puts one lobby row on a team and re-derives the co-op game mode from the
 * resulting XCOM/Alien split. @a team empty = toggle (what a click does).
 * @return true if @a row addressed a real player.
 */
bool LobbyMenu::setPlayerTeam(int row, const std::string& team)
{
	{
		auto connectedPlayer = _connectedPlayers;
		int sel = row;
		if (sel >= 0 && sel < (int)connectedPlayer.size())
		{

			if (!team.empty())
			{
				connectedPlayer[sel].team = team;
			}
			else if (connectedPlayer[sel].team == "XCOM")
			{
				connectedPlayer[sel].team = "Alien"; 
			}
			else
			{
				connectedPlayer[sel].team = "XCOM"; 
			}

		}
		else
		{
			return false;
		}

		bool isHostAlien = false;
		bool isClientAlien = false;

		for (const auto& player : connectedPlayer)
		{
			if (player.team == "XCOM")
			{

				if (player.id == 1)
				{
					isHostAlien = false; 
				}
				else
				{
					isClientAlien = false;
				}

			}
			else
			{

				if (player.id == 1)
				{
					isHostAlien = true;
				}
				else
				{
					isClientAlien = true;
				}

			}
		}

		// no mode = 0, PVE = 1, PVP = 2, PVP2 = 3, PVE2 = 4,
		int current_gamemode = 0;

		// PVE
		if (isHostAlien == false && isClientAlien == false)
		{
			current_gamemode = 1;
		}
		// PVE2
		else if (isHostAlien == true && isClientAlien == true)
		{
			current_gamemode = 4;
		}
		// PVP
		else if (isHostAlien == false && isClientAlien == true)
		{
			current_gamemode = 2;
		}
		// PVP2
		else if (isHostAlien == true && isClientAlien == false)
		{
			current_gamemode = 3;
		}

		// coop: a Shared campaign is one X-COM world for both players, so a NEW Shared campaign lobby refuses every pick that
		// would put a player on the Alien team: the row keeps its team, the game mode stays, nothing is sent, and a small
		// dialog points to a Separate campaign. The campaign type is read as the lobby title reads it.
		if (connectionTCP::session.lobbyMode == 1 && (isHostAlien || isClientAlien))
		{
			int campaignType = connectionTCP::_lobbyCampaignType;
			if (_game->getCoopMod()->getServerOwner() == true && _game->getSavedGame())
			{
				campaignType = static_cast<int>(_game->getSavedGame()->getCampaignType());
			}
			if (campaignType == static_cast<int>(CoopCampaignType::Shared))
			{
				Log(LOG_INFO) << "[coop] Shared campaign lobby: an Alien team pick is refused";
				_game->pushState(new CampaignTeamRefusedState("STR_COOP_SHARED_CAMPAIGN_NO_ALIEN_TEAM"));
				return true;
			}
		}

		// coop: no PvE2 (game mode 4) campaigns - a NEW campaign lobby refuses the pick that would put
		// both players on the Alien team: the row keeps its team, nothing is sent, and a small dialog says why. A Custom Battle lobby
		// (lobbyMode 0) keeps PvE2; a resume lobby never re-derives the mode from the teams (below).
		if (connectionTCP::session.lobbyMode == 1 && current_gamemode == 4)
		{
			Log(LOG_INFO) << "[coop] campaign lobby: the second Alien pick is refused";
			_game->pushState(new CampaignTeamRefusedState("STR_COOP_CAMPAIGN_NEEDS_XCOM_PLAYER"));
			return true;
		}

		// Resume lobbies: the gamemode was read from the loaded save
		// and must not be recalculated from team flags (which both
		// default to false → PVE=1).  Preserve it for mode-2 lobbies.
		// coop: a CONTINUE BATTLE lobby (main #181) keeps the saved battle's mode too; seat 1's side comes from it.
		if ((connectionTCP::session.lobbyMode == 2
			&& _game->getSavedGame()
			&& _game->getSavedGame()->isCoopSave())
			|| connectionTCP::session.customBattleResumePending)
		{
			// _coopGamemode was already set from the save file.
		}
		else
		{
			connectionTCP::_coopGamemode = current_gamemode;
		}

		Json::Value root;
		root["state"] = "change_team";
		root["gamemode"] = connectionTCP::_coopGamemode;

		_game->getCoopMod()->sendTCPPacketData(root.toStyledString());

	}

	return true;
}

void LobbyMenu::disableSort()
{
	_sortable = false;
}

void LobbyMenu::think()
{

	State::think();

	if (_game->getCoopMod()->getServerOwner() == false && _game->getCoopMod()->getCoopStatic() == false)
	{

		// Connection gone: leave the lobby ONCE, and reuse a server browser
		// already underneath instead of stacking a fresh one on top of it
		// (repeated pushes made CANCEL act on a stale browser).
		if (!_redirected && !_game->getStates().empty() && _game->getStates().back() == this)
		{
			_redirected = true;

			_game->popState();

			pushServerListUnlessPresent();
		}

		return;

	}

	updateReady();

	static Uint32 pingSentTime = 0;
	Uint32 now = SDL_GetTicks();

	if (!_rosterRefreshed || now - _lastRosterRefresh >= 1000)
	{

		_rosterRefreshed = true;
		_lastRosterRefresh = now;

		// own player
		std::string txtTeam = "XCOM";
		const int hostId = 1;

		auto itHost = std::find_if(_connectedPlayers.begin(), _connectedPlayers.end(),
							   [hostId](const playerInfo& p)
							   {
								   return p.id == hostId;
							   });

		if (itHost == _connectedPlayers.end())
		{

			// Playtest: the host row must show the HOST's name on BOTH machines.
			// getHostName() is machine-relative (the LOCAL player's name), so read it
			// role-relative like the server-name title does - on a client machine the
			// host's name is the peer, getCurrentClientName().
			std::string hostRowName = campaignSeatDisplayName(0);
			_connectedPlayers.push_back(playerInfo({hostId, hostRowName, "0", false, "XCOM", "Funds: 0 Bases: 0, Crafts: 0"}));
			itHost = std::prev(_connectedPlayers.end());

		}

		if (_game->getCoopMod()->getCoopGamemode() == 3 || _game->getCoopMod()->getCoopGamemode() == 4)
		{
			txtTeam = "Alien";
		}
	

		int base_count = 0;
		int craft_count = 0;
		if (_game->getSavedGame() && _game->getSavedGame()->getBases())
		{
			for (auto& base : *_game->getSavedGame()->getBases())
			{
				if (base->_isForeignBase == false)
				{

					for (auto& craft : *base->getCrafts())
					{
						craft_count++;
					}

					base_count++;
				}
			}
		}

		// status
		std::string txtStatus = " ";

		if (connectionTCP::session.lobbyMode != 0)
		{
			// Campaign lobby: the host starts. Its button appears once
			// everybody is here and has pressed READY.
			if (_game->getCoopMod()->getServerOwner() == true && connectionTCP::session.sessionLocked == false)
			{
				if (connectionTCP::session.lobbyMode == 1)
				{
					_btnCancel->setText("START CAMPAIGN");
					_btnCancel->setVisible(startEligible());
				}
				else if (connectionTCP::session.lobbyMode == 2)
				{
					// resume gate: all registered players must be present
					std::vector<std::string> missing = missingPlayers();
					if (missing.empty())
					{
						_btnCancel->setText("RESUME CAMPAIGN");
						_btnCancel->setVisible(startEligible());
					}
					else
					{
						_btnCancel->setVisible(false);
					}
				}
			}
		}
		else if (connectionTCP::session.sessionLocked == false)
		{
			// Skirmish lobby (NEW BATTLE > COOP): the host edits the shared battle
			// settings. The client gets EQUIP CRAFT only after the host has locked
			// the selected craft and entered equipment preparation.
			if (_game->getCoopMod()->getServerOwner() == true)
			{
				_btnCancel->setText(connectionTCP::session.customBattleResumePending
					? "CONTINUE BATTLE" : "BATTLE SETTINGS");
				_btnCancel->setVisible(connectionTCP::session.customBattleResumePending ? startEligible() : playersHere());
			}
			else
			{
				_btnCancel->setText(tr("STR_EQUIP_CRAFT"));
				_btnCancel->setVisible(canOpenEquipCraft());
			}
		}
		else if (_game->getCoopMod()->getServerOwner() == true)
		{
			_btnCancel->setText("CANCEL");
		}
		else
		{
			// Keep EQUIP CRAFT available to the client even if the custom-battle
			// session has already been marked locked while the lobby is still open.
			_btnCancel->setText(tr("STR_EQUIP_CRAFT"));
			_btnCancel->setVisible(canOpenEquipCraft());
		}

		// Mid-game coop menu -> keep RESUME GAME asserted over whatever
		// the lobby button logic above chose.
		if (_resumeToGame)
		{
			_btnCancel->setText("RESUME GAME");
			_btnCancel->setVisible(true);
		}

		// a player came or left (waitingText() owns the wording, as for a mouse-over/out)
		const std::string waiting = waitingText();
		if (waiting != _waitingShown)
		{
			_waitingShown = waiting;
			_txtDetails->setText(tr("STR_DETAILS").arg(waiting));
		}

		// funds
		int64_t funds = 0;
		if (_game->getSavedGame() && _game->getSavedGame()->getFunds())
		{
			funds = _game->getSavedGame()->getFunds();
		}

		std::string txtDetails = "Funds: " + std::to_string(funds) + " Bases: " + std::to_string(base_count) + " Crafts: " + std::to_string(craft_count);

		// role-relative host name (see the host-row insert above): correct on both machines.
		std::string hostRowName = campaignSeatDisplayName(0);
		itHost->name = hostRowName + txtStatus;
		itHost->team = txtTeam;
		itHost->details = txtDetails;
		
		// other players. Machine-aware presence: the HOST shows a peer only
		// once it passed every join gate (clientInLobby - a refused wrong-name
		// attempt must never flash into the roster); the CLIENT shows its
		// host as soon as it is attached (coopStatic).
		bool peerPresent = _game->getCoopMod()->getServerOwner()
							   ? connectionTCP::session.clientInLobby
							   : _game->getCoopMod()->getCoopStatic() == true;
		if (peerPresent
			&& (connectionTCP::session.lobbyMode != 0
				|| _game->getCoopMod()->isCoopSession() == true))
		{
			const int playerId = 2; // fix later...

			// role-relative client name: the CLIENT player's name on both machines.
			// On a client machine the local player IS the client, so read getHostName().
			std::string clientName = campaignSeatDisplayName(1);
			std::string ping = _game->getCoopMod()->getPing();

			auto itClient = std::find_if(_connectedPlayers.begin(), _connectedPlayers.end(),
										 [playerId](const playerInfo& p)
										 {
											 return p.id == playerId;
										 });

			if (itClient == _connectedPlayers.end())
			{
				_connectedPlayers.push_back(playerInfo{playerId, clientName, "-999", false, "XCOM", "Funds: 0 Bases: 0, Crafts: 0"});
				itClient = std::prev(_connectedPlayers.end());
			}

			std::string txtStatus2 = ""; // READY has its own column

			if (_game->getCoopMod()->getCoopGamemode() == 4)
			{
				txtTeam = "Alien";
			}
			else if (_game->getCoopMod()->getCoopGamemode() == 2 || _game->getCoopMod()->getCoopGamemode() == 3)
			{
				if (txtTeam == "XCOM")
				{
					txtTeam = "Alien";
				}
				else
				{
					txtTeam = "XCOM";
				}
			}
			else
			{
				txtTeam = "XCOM";
			}
	
			txtDetails = "Funds: " + std::to_string(_game->getCoopMod()->playersFunds) + " Bases: " + std::to_string(_game->getCoopMod()->playersBases) + " Crafts: " + std::to_string(_game->getCoopMod()->playersCrafts);

			itClient->name = clientName + txtStatus2;
			itClient->team = txtTeam;
			itClient->latency = ping;
			itClient->details = txtDetails;
	
		}
		else
		{
	
			const int clientId = 2;

			auto itClient = std::find_if(_connectedPlayers.begin(), _connectedPlayers.end(),
										 [clientId](const playerInfo& p)
										 {
											 return p.id == clientId;
										 });

			if (itClient != _connectedPlayers.end())
			{
				_connectedPlayers.erase(itClient);
			}

		}

		_lstPlayers->clearList();
		sortList(Options::playerOrder);

	}

}

void LobbyMenu::sortNameClick(Action* action)
{
	if (_sortable)
	{
		if (Options::playerOrder == SORT_NAME_LOBBY_ASC)
		{
			Options::playerOrder = SORT_NAME_LOBBY_DESC;
		}
		else
		{
			Options::playerOrder = SORT_NAME_LOBBY_ASC;
		}
		updateArrows();
		_lstPlayers->clearList();
		sortList(Options::playerOrder);
	}
}

void LobbyMenu::sortLatencyClick(Action* action)
{
	if (_sortable)
	{
		if (Options::playerOrder == SORT_LATENCY_LOBBY_ASC)
		{
			Options::playerOrder = SORT_LATENCY_LOBBY_DESC;
		}
		else
		{
			Options::playerOrder = SORT_LATENCY_LOBBY_ASC;
		}
		updateArrows();
		_lstPlayers->clearList();
		sortList(Options::playerOrder);
	}
}

void LobbyMenu::sortTeamClick(Action* action)
{
	if (_sortable)
	{
		if (Options::playerOrder == SORT_TEAM_LOBBY_ASC)
		{
			Options::playerOrder = SORT_TEAM_LOBBY_DESC;
		}
		else
		{
			Options::playerOrder = SORT_TEAM_LOBBY_ASC;
		}
		updateArrows();
		_lstPlayers->clearList();
		sortList(Options::playerOrder);
	}
}

}
