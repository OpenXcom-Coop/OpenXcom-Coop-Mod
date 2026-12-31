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
#include "CoopSide.h"
#include "LobbyMenu.h"
#include "../Engine/Game.h"
#include "../Engine/Logger.h"
#include "../Engine/State.h"
#include "../Menu/NewBattleState.h"
#include "../Savegame/Base.h"
#include "../Savegame/SavedGame.h"

namespace OpenXcom
{

namespace CoopLobby
{

namespace
{

/// What a player owns.
struct Worth
{
	bool known = false;
	int64_t funds = 0;
	int bases = 0, crafts = 0;
};

const unsigned RUNNING_GAME_INTERVAL_MS = 1000; // how often the table is looked at once the game runs

bool g_ready[MAX_SEATS] = {};
Worth g_worth[MAX_SEATS];
/// CLIENT: the own world's worth that the host was told last.
std::string g_worthSent;
/// HOST: SDL_GetTicks() of the last look at the table of a running game.
Uint32 g_lastLook = 0;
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

/// The bases of @a save that belong to @a owner, with their crafts. nullptr = all of them.
Worth count(const SavedGame *save, const std::string *owner)
{
	Worth worth;
	worth.known = true;
	for (const Base *base : *save->getBases())
	{
		// In a Separate campaign the other player's base is marked foreign, and is as real as this player's. In a custom
		// battle a foreign base is only a picture of the other player's.
		if (base->_coopIcon || (base->_isForeignBase && !save->isCoopSave()))
			continue;
		if (owner && base->getOwnerPlayerName() != *owner)
			continue;
		++worth.bases;
		worth.crafts += static_cast<int>(base->getCrafts()->size());
	}
	return worth;
}

/// What this machine's own world holds, where every machine has one: before a custom battle.
Worth ownWorld(Game *game)
{
	const SavedGame *save = game->getSavedGame();
	if (!save)
		return Worth();
	Worth worth = count(save, nullptr);
	worth.funds = save->getFunds();
	return worth;
}

/// HOST: what the player in @a seat owns in the campaign's one world.
Worth campaignWorth(Game *game, int seat)
{
	SavedGame *save = game->getSavedGame();
	if (save->getCampaignType() == CoopCampaignType::Shared)
		return ownWorld(game); // one team, one treasury

	const int mode = connectionTCP::_coopGamemode;
	const std::string player = name(game, seat);
	Worth worth = count(save, &player);
	// before START the first base has no owner yet: it is the X-COM player's who hosts
	if (seat == 0 && !CoopSide::seatPlaysAliens(mode, seat))
	{
		const std::string nobody;
		const Worth unowned = count(save, &nobody);
		worth.bases += unowned.bases;
		worth.crafts += unowned.crafts;
	}
	if (CoopSide::isPvpMode(mode)) // X-COM's one treasury
		worth.funds = CoopSide::seatPlaysAliens(mode, seat) ? 0 : save->getFunds();
	else if (const std::vector<int64_t> *funds = save->getSeparateCampaign().getPlayerFunds(player))
		worth.funds = funds->empty() ? 0 : funds->back();
	else if (seat == 0)
		worth.funds = save->getFunds();
	return worth;
}

/// HOST: the worth of every player here. A client of a custom battle has said its own.
void lookAtWorth(Game *game)
{
	const SavedGame *save = game->getSavedGame();
	if (!save)
		return;
	const bool campaign = save->isCoopSave();
	for (int seat : players())
	{
		if (campaign)
			g_worth[seat] = campaignWorth(game, seat);
		else if (seat == mySeat())
			g_worth[seat] = ownWorld(game);
	}
}

Json::Value worthJson(const Worth &worth)
{
	Json::Value value;
	value["funds"] = Json::Int64(worth.funds);
	value["bases"] = worth.bases;
	value["crafts"] = worth.crafts;
	return value;
}

/// Reads worthJson(). A missing one is not known.
Worth readWorth(const Json::Value &value)
{
	Worth worth;
	if (!value.isObject())
		return worth;
	worth.known = true;
	worth.funds = value.get("funds", 0).asInt64();
	worth.bases = value.get("bases", 0).asInt();
	worth.crafts = value.get("crafts", 0).asInt();
	return worth;
}

/// CLIENT: this player's button, and what it owns in a world of its own.
void sendPress(Game *game)
{
	Json::Value root;
	root["state"] = "lobby_press";
	root["ready"] = g_ready[mySeat()];
	root["round"] = g_round;
	if (connectionTCP::session.lobbyMode == 0)
	{
		const Worth own = ownWorld(game);
		if (own.known)
			root["owns"] = worthJson(own);
	}
	g_worthSent = root["owns"].toStyledString();
	game->getCoopMod()->sendTCPPacketData(root.toStyledString());
}

Json::Value table()
{
	Json::Value root;
	root["state"] = "lobby_table";
	root["round"] = g_round;
	root["changed"] = g_settingsChanged;
	for (int seat = 0; seat < MAX_SEATS; ++seat)
	{
		root["ready"][seat] = g_ready[seat];
		root["owns"][seat] = g_worth[seat].known ? worthJson(g_worth[seat]) : Json::Value();
	}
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

std::string worthText(int seat)
{
	if (seat < 0 || seat >= MAX_SEATS || !g_worth[seat].known)
		return "";
	const Worth &worth = g_worth[seat];
	return "Funds: " + std::to_string(worth.funds) + " Bases: " + std::to_string(worth.bases)
		+ " Crafts: " + std::to_string(worth.crafts);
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
	if (!connectionTCP::getServerOwner())
		sendPress(game);
}

void tick(Game *game)
{
	const CoopSession &session = connectionTCP::session;
	const bool before = beforeStart(game);
	if (!before)
	{
		// started, or over: the next lobby begins without marks
		takeReadyBack();
		g_settingsChanged = false;
		g_settings.clear();
		if (!connectionTCP::getCoopStatic())
		{
			g_sent.clear();
			return;
		}
	}
	if (g_autoReady && !ready(mySeat()) && buttonThere(game) && joinDone(game))
		press(game, true);
	if (!connectionTCP::getServerOwner())
	{
		if (before && session.lobbyMode == 0 && joinDone(game)
			&& game->getSavedGame() && worthJson(ownWorld(game)).toStyledString() != g_worthSent)
		{
			sendPress(game);
		}
		return;
	}

	if (g_clientsSeen != session.clientsAttached)
	{
		// another player: no mark is left from the one before, and the table goes out again
		g_clientsSeen = session.clientsAttached;
		g_ready[1] = false;
		g_worth[1] = Worth();
		g_settingsChanged = false;
		g_sent.clear();
	}
	if (!session.clientInLobby)
		g_ready[1] = false;
	if (before)
		lookForChangedSettings(game);
	else if (SDL_GetTicks() - g_lastLook < RUNNING_GAME_INTERVAL_MS)
		return;
	g_lastLook = SDL_GetTicks();
	lookAtWorth(game);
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
		if (message.isMember("owns"))
			g_worth[seat] = readWorth(message["owns"]);
		if (message.get("round", -1).asInt() == g_round)
			g_ready[seat] = message.get("ready", false).asBool();
		else
			Log(LOG_INFO) << "[coop-lobby] READY of " << name(game, seat) << " was for settings that have changed since";
		g_sent.clear(); // answered in any case: the player's own window showed the press at once
		return true;
	}
	if (kind == "lobby_table")
	{
		if (connectionTCP::getServerOwner())
			return true;
		for (int seat = 0; seat < MAX_SEATS; ++seat)
			g_worth[seat] = readWorth(message["owns"].get(seat, Json::Value()));
		if (!beforeStart(game))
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
	g_worthSent.clear();
	for (Worth &worth : g_worth)
		worth = Worth();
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
