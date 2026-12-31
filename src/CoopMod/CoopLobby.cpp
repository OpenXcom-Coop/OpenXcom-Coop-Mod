/*
 * Copyright 2010-2026 OpenXcom Developers.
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
#include "CoopLobby.h"
#include "connectionTCP.h"
#include "LobbyMenu.h"
#include "../Engine/Game.h"
#include "../Engine/Logger.h"
#include "../Engine/State.h"
#include "../Menu/NewBattleState.h"
#include "../Savegame/SavedGame.h"

namespace OpenXcom
{

namespace CoopLobby
{

namespace
{

bool g_ready[MAX_SEATS] = {};
/// Goes up whenever a changed setting takes READY back.
int g_round = 0;
bool g_settingsChanged = false;
/// HOST: the settings READY was pressed for.
std::string g_settings;
/// HOST: the last table that went out, empty = the next tick sends one.
std::string g_sent;
/// HOST: how many clients had come when the table was last looked at (CoopSession::clientsAttached).
unsigned g_clientsSeen = 0;
/// TEST-ONLY
bool g_autoReady = false;

/// The host's battle settings under the lobby, or on top while the host is in them.
NewBattleState *battleSettings(Game *game)
{
	for (State *state : game->getStates())
		if (NewBattleState *settings = dynamic_cast<NewBattleState*>(state))
			return settings;
	return nullptr;
}

/// Everything the host can still change before the start.
std::string settingsNow(Game *game)
{
	const CoopSession &session = connectionTCP::session;
	std::string now = std::to_string(connectionTCP::_coopGamemode)
		+ " " + (session.customBattleCraftLocked ? std::to_string(session.customBattleCraftId) : "-");
	if (session.lobbyMode == 0 && !session.customBattleResumePending)
	{
		if (const NewBattleState *settings = battleSettings(game))
			now += " " + settings->settingsKey();
	}
	return now;
}

void takeReadyBack()
{
	for (bool &mark : g_ready)
		mark = false;
}

/// HOST: a changed setting takes READY back for everybody.
void lookForChangedSettings(Game *game)
{
	const std::string now = settingsNow(game);
	if (now == g_settings)
		return;
	const bool somebodyWasReady = !g_settings.empty() && notReady().size() < players().size();
	g_settings = now;
	if (!somebodyWasReady)
		return;
	takeReadyBack();
	++g_round;
	g_settingsChanged = true;
	Log(LOG_INFO) << "[coop-lobby] a setting changed: everybody has to press READY again (round " << g_round << ")";
}

Json::Value table()
{
	Json::Value root;
	root["state"] = "lobby_table";
	root["round"] = g_round;
	root["changed"] = g_settingsChanged;
	for (int seat = 0; seat < MAX_SEATS; ++seat)
		root["ready"][seat] = g_ready[seat];
	return root;
}

/// The other side of the connection is past the join: a campaign's lobby opens then, a custom battle's a little earlier.
bool joinDone(Game *game)
{
	return connectionTCP::session.lobbyMode != 0 || game->getCoopMod()->isCoopSession();
}

/// Is a window open in which this player can press READY?
bool buttonThere(Game *game)
{
	for (State *state : game->getStates())
		if (dynamic_cast<LobbyMenu*>(state) || (connectionTCP::getServerOwner() && dynamic_cast<NewBattleState*>(state)))
			return true;
	return false;
}

}

bool beforeStart(Game *game)
{
	const CoopSession &session = connectionTCP::session;
	if (!connectionTCP::getCoopStatic() || session.sessionLocked)
		return false;
	if (session.lobbyMode != 0 || session.customBattleResumePending)
		return true;
	// a custom battle has started once there is a battle
	return !game->getSavedGame() || !game->getSavedGame()->getSavedBattle();
}

int mySeat()
{
	return connectionTCP::getServerOwner() ? 0 : 1;
}

std::vector<int> players()
{
	std::vector<int> seats(1, 0);
	if (!connectionTCP::getServerOwner() || connectionTCP::session.clientInLobby)
		seats.push_back(1);
	return seats;
}

std::string name(Game *game, int seat)
{
	if (game->getSavedGame() && game->getSavedGame()->isCoopSave())
	{
		const std::vector<std::string> &roster = game->getSavedGame()->getCoopPlayers();
		if (seat >= 0 && static_cast<size_t>(seat) < roster.size() && !roster[seat].empty())
			return roster[seat];
	}

	// Before a new campaign locks its player list these two are machine-relative on purpose:
	// getHostName() is this machine's player and getCurrentClientName() the other one.
	return seat == mySeat() ? game->getCoopMod()->getHostName() : game->getCoopMod()->getCurrentClientName();
}

bool ready(int seat)
{
	return seat >= 0 && seat < MAX_SEATS && g_ready[seat];
}

std::vector<int> notReady()
{
	std::vector<int> seats;
	for (int seat : players())
		if (!ready(seat))
			seats.push_back(seat);
	return seats;
}

bool nameMissing(Game *game)
{
	return game->getCoopMod()->getHostName().find_first_not_of(" \t") == std::string::npos;
}

std::string notReadyNames(Game *game)
{
	std::string names;
	for (int seat : notReady())
		names += (names.empty() ? "" : ", ") + name(game, seat);
	return names;
}

bool everybodyReady(Game *game)
{
	if (connectionTCP::getServerOwner() && beforeStart(game))
		lookForChangedSettings(game);
	return notReady().empty();
}

bool settingsChanged()
{
	return g_settingsChanged && !ready(mySeat());
}

void press(Game *game, bool on)
{
	if (!beforeStart(game) || ready(mySeat()) == on)
		return;
	g_ready[mySeat()] = on; // shown at once, the host's next table confirms it
	Log(LOG_INFO) << "[coop-lobby] " << (on ? "READY" : "not READY") << " (round " << g_round << ")";
	if (connectionTCP::getServerOwner())
		return;
	Json::Value root;
	root["state"] = "lobby_press";
	root["ready"] = on;
	root["round"] = g_round;
	game->getCoopMod()->sendTCPPacketData(root.toStyledString());
}

void tick(Game *game)
{
	if (!beforeStart(game))
	{
		// started, or over: the next lobby begins without marks
		takeReadyBack();
		g_settingsChanged = false;
		g_settings.clear();
		g_sent.clear();
		return;
	}
	if (g_autoReady && !ready(mySeat()) && buttonThere(game) && joinDone(game))
		press(game, true);
	if (!connectionTCP::getServerOwner())
		return;

	const CoopSession &session = connectionTCP::session;
	if (g_clientsSeen != session.clientsAttached)
	{
		// another player: no mark is left from the one before, and the table goes out again
		g_clientsSeen = session.clientsAttached;
		g_ready[1] = false;
		g_settingsChanged = false;
		g_sent.clear();
	}
	if (!session.clientInLobby)
		g_ready[1] = false;
	lookForChangedSettings(game);
	if (notReady().empty())
		g_settingsChanged = false; // the reason for the last loss of READY is over

	if (!session.clientInLobby || !joinDone(game))
		return;
	const std::string now = table().toStyledString();
	if (now != g_sent)
	{
		g_sent = now;
		game->getCoopMod()->sendTCPPacketData(now);
	}
}

bool onMessage(Game *game, const std::string &kind, const Json::Value &message)
{
	if (kind == "lobby_press")
	{
		const int seat = connectionTCP::partnerSeat();
		if (!connectionTCP::getServerOwner() || !beforeStart(game) || !connectionTCP::session.clientInLobby)
			return true;
		lookForChangedSettings(game);
		if (message.get("round", -1).asInt() == g_round)
			g_ready[seat] = message.get("ready", false).asBool();
		else
			Log(LOG_INFO) << "[coop-lobby] READY of " << name(game, seat) << " was for settings that have changed since";
		g_sent.clear(); // answered in any case: the player's own window showed the press at once
		return true;
	}
	if (kind == "lobby_table")
	{
		if (connectionTCP::getServerOwner() || !beforeStart(game))
			return true;
		g_round = message.get("round", 0).asInt();
		g_settingsChanged = message.get("changed", false).asBool();
		for (int seat = 0; seat < MAX_SEATS; ++seat)
			g_ready[seat] = message["ready"].get(seat, false).asBool();
		return true;
	}
	return false;
}

void reset()
{
	takeReadyBack();
	g_round = 0;
	g_settingsChanged = false;
	g_settings.clear();
	g_sent.clear();
	g_clientsSeen = 0;
}

void testAutoReady(bool on)
{
	g_autoReady = on;
}

bool testAutoReadyPending(Game *game)
{
	return g_autoReady && beforeStart(game) && joinDone(game)
		&& connectionTCP::session.clientInLobby && !everybodyReady(game);
}

}

}
