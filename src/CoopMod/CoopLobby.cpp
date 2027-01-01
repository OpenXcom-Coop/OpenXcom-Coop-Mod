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
#include <algorithm>
#include <fstream>
#include <json/json.h>
#include "connectionTCP.h"
#include "BattleAuthority.h"
#include "ChatMenu.h"
#include "CoopNames.h"
#include "CoopNet.h"
#include "CoopPlayers.h"
#include "CoopSide.h"
#include "CoopState.h"
#include "LobbyMenu.h"
#include "../Engine/CrossPlatform.h"
#include "../Engine/Game.h"
#include "../Engine/Language.h"
#include "../Engine/Logger.h"
#include "../Engine/Options.h"
#include "../Engine/State.h"
#include "../Menu/NewBattleState.h"
#include "../Savegame/Base.h"
#include "../Savegame/BattleUnit.h"
#include "../Savegame/SavedBattleGame.h"
#include "../Savegame/SavedGame.h"
#include "../Savegame/Soldier.h"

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

CoopSeatSet g_ready;
Worth g_worth[COOP_MAX_SEATS];
/// The name on every seat. Who leaves the lobby is out of the table of players before this module hears of it.
std::string g_names[COOP_MAX_SEATS];
/// HOST: who the window about players who left the lobby names.
std::vector<std::string> g_left;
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
/// TEST-ONLY
bool g_autoReady = false;
int g_teamPicks = 0; // counts the host's clicks that gave a player another team. The game mode can stay the same with them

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
	// 0 and 1 are the same game, everybody is X-COM: the host's game has 0 once its last guest has left.
	const int mode = connectionTCP::_coopGamemode == 0 ? 1 : connectionTCP::_coopGamemode;
	std::string now = std::to_string(mode) + " " + std::to_string(g_teamPicks)
		+ " " + (session.customBattleCraftLocked ? std::to_string(session.customBattleCraftId) : "-");
	if (session.lobbyMode == 0 && !session.customBattleResumePending)
	{
		if (const NewBattleState *settings = battleSettings(game))
			now += " " + settings->settingsKey();
	}
	return now;
}

/// HOST: a changed setting takes READY back for everybody.
void lookForChangedSettings(Game *game)
{
	const std::string now = settingsNow(game);
	if (now == g_settings)
		return;
	const bool somebodyWasReady = !g_settings.empty() && !g_ready.empty();
	g_settings = now;
	if (!somebodyWasReady)
		return;
	g_ready.clear();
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
	const std::string player = CoopPlayers::name(seat);
	Worth worth = count(save, &player);
	// before START the first base has no owner yet: it is the X-COM player's who hosts
	if (seat == 0 && !CoopSide::seatPlaysAliens(mode, seat))
	{
		const std::string nobody;
		const Worth unowned = count(save, &nobody);
		worth.bases += unowned.bases;
		worth.crafts += unowned.crafts;
	}
	if (CoopSide::seatPlaysAliens(mode, seat))
		worth.funds = 0;
	else if (const std::vector<int64_t> *funds = save->getSeparateCampaign().getPlayerFunds(player))
		worth.funds = funds->empty() ? 0 : funds->back();
	else if (seat == 0 || CoopSide::isPvpMode(mode)) // one X-COM player against the aliens has the campaign's one treasury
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
	for (int seat : CoopPlayers::connected())
	{
		if (campaign)
			g_worth[seat] = campaignWorth(game, seat);
		else if (seat == 0)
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
	root["ready"] = ready(CoopPlayers::mySeat());
	root["round"] = g_round;
	if (connectionTCP::session.lobbyMode == 0)
	{
		const Worth own = ownWorld(game);
		if (own.known)
			root["owns"] = worthJson(own);
	}
	g_worthSent = root["owns"].toStyledString();
	CoopNet::sendToHost(root);
}

Json::Value table()
{
	Json::Value root;
	root["state"] = "lobby_table";
	root["round"] = g_round;
	root["changed"] = g_settingsChanged;
	for (int seat = 0; seat < COOP_MAX_SEATS; ++seat)
	{
		root["ready"][seat] = g_ready.has(seat);
		root["owns"][seat] = g_worth[seat].known ? worthJson(g_worth[seat]) : Json::Value();
	}
	return root;
}

/// The other side of the connection is past the join: a campaign's lobby opens then, a custom battle's a little earlier.
bool joinDone(Game *game)
{
	return connectionTCP::session.lobbyMode != 0 || game->getCoopMod()->isCoopSession();
}

/// CLIENT: a line in the chat about another player.
void tellInChat(Game *game, const char *text, const std::string &name)
{
	if (ChatMenu *chat = game->getCoopMod()->getChatMenu())
		chat->addSystemMessage(game->getLanguage()->getString("STR_COOP_CHAT_SYSTEM"), game->getLanguage()->getString(text).arg(name));
}

/// HOST: the window about a player who has left the lobby while others stay. One that is still open gets the name too.
void openLeftWindow(Game *game, const std::string &name)
{
	for (State *state : game->getStates())
	{
		const CoopState *window = dynamic_cast<CoopState*>(state);
		if (window && window->getStateCode() == COOP_DLG_PLAYER_HAS_LEFT)
		{
			if (std::find(g_left.begin(), g_left.end(), name) == g_left.end()) // once, also after coming back and leaving again
				g_left.push_back(name);
			return;
		}
	}
	g_left.assign(1, name);
	game->pushState(new CoopState(COOP_DLG_PLAYER_HAS_LEFT));
}

/// Is a window open in which this player can press READY?
bool buttonThere(Game *game)
{
	for (State *state : game->getStates())
		if (dynamic_cast<LobbyMenu*>(state) || (connectionTCP::getServerOwner() && dynamic_cast<NewBattleState*>(state)))
			return true;
	return false;
}

/// A player came, left or moved to another seat: the marks and the details stay with the player they belong to, and the
/// table goes out again.
void onPlayer(Game *game, const CoopPlayerEvent &event)
{
	if (event.kind == CoopPlayerEvent::SessionEnded)
	{
		for (std::string &name : g_names)
			name.clear();
		return;
	}
	if (event.seat < 0 || event.seat >= COOP_MAX_SEATS)
		return;
	const bool host = connectionTCP::getServerOwner();
	ChatMenu *chat = game->getCoopMod()->getChatMenu();
	if (event.kind == CoopPlayerEvent::Moved)
	{
		if (chat)
			chat->changeSeat(event.from, event.seat);
		if (g_ready.has(event.from))
			g_ready.add(event.seat);
		else
			g_ready.remove(event.seat);
		g_ready.remove(event.from);
		g_worth[event.seat] = g_worth[event.from];
		g_worth[event.from] = Worth();
		g_names[event.seat] = g_names[event.from];
		g_names[event.from].clear();
	}
	else if (event.kind == CoopPlayerEvent::Joined || event.kind == CoopPlayerEvent::Left)
	{
		g_ready.remove(event.seat);
		if (event.seat > 0)
			g_worth[event.seat] = Worth();
		if (chat && event.kind == CoopPlayerEvent::Left && CoopPlayers::name(event.seat) != g_names[event.seat])
			chat->changeSeat(event.seat, -1); // the place is not kept for that player
		if (event.kind == CoopPlayerEvent::Joined)
		{
			g_names[event.seat] = CoopPlayers::name(event.seat);
			if (CoopPlayers::connected().size() == 2)
				g_settingsChanged = false; // the first guest of this lobby has lost nothing
			if (!host || CoopPlayersKeeper::hasStarted()) // before the start the host has a window about it
				tellInChat(game, "STR_COOP_PLAYER_HAS_JOINED", g_names[event.seat]);
		}
		else if (!host)
			tellInChat(game, "STR_COOP_PLAYER_HAS_LEFT", g_names[event.seat]);
		else if (beforeStart(game) && buttonThere(game) && CoopPlayers::connected().size() > 1)
			openLeftWindow(game, g_names[event.seat]);
	}
	else
		return;
	g_sent.clear();
}

}

bool beforeStart(Game *game)
{
	const CoopSession &session = connectionTCP::session;
	if (!connectionTCP::getCoopStatic() || session.sessionLocked)
		return false;
	if (session.lobbyMode != 0 || session.customBattleResumePending)
		return true;
	// a custom battle has started once there is a battle. After it there is none again, but the host has no lobby open then
	if (connectionTCP::getServerOwner() && !buttonThere(game))
		return false;
	return !game->getSavedGame() || !game->getSavedGame()->getSavedBattle();
}

std::string worthText(int seat)
{
	if (seat < 0 || seat >= COOP_MAX_SEATS || !g_worth[seat].known)
		return "";
	const Worth &worth = g_worth[seat];
	const SavedGame *save = connectionTCP::getStaticSave();
	const bool campaign = connectionTCP::session.lobbyMode != 0 || (save && save->isCoopSave());
	if (campaign && CoopSide::thisMachinePlaysAliens(nullptr)) // what X-COM owns is not for the alien players
		return "Funds: " + std::to_string(CoopSide::FUNDS_SHOWN_TO_ALIENS);
	return "Funds: " + std::to_string(worth.funds) + " Bases: " + std::to_string(worth.bases)
		+ " Crafts: " + std::to_string(worth.crafts);
}

bool ready(int seat)
{
	return g_ready.has(seat);
}

std::vector<int> notReady()
{
	return g_ready.without(CoopPlayers::connected());
}

bool nameMissing(Game *game)
{
	return game->getCoopMod()->getHostName().find_first_not_of(" \t") == std::string::npos;
}

std::string savedName()
{
	const std::string path = Options::getMasterUserFolder() + "player_name.json";
	if (!CrossPlatform::fileExists(path))
		return "";
	std::ifstream file = CrossPlatform::openInput(path);
	Json::Value root;
	Json::CharReaderBuilder builder;
	std::string errors;
	if (!file.is_open() || !Json::parseFromStream(builder, file, &root, &errors) || !root.isObject())
		return "";
	return root.get("name", "").asString();
}

std::string notReadyNames(Game *game)
{
	return CoopNames::ofSeats(game->getLanguage(), notReady());
}

std::string leftText(Game *game)
{
	const Language *lang = game->getLanguage();
	return lang->getString(g_left.size() > 1 ? "STR_COOP_PLAYERS_HAVE_LEFT" : "STR_COOP_PLAYER_HAS_LEFT").arg(CoopNames::list(lang, g_left));
}

std::string hostName(Game *game)
{
	SavedGame *save = game->getSavedGame();
	if (save && !save->isCoopSave() && save->getSavedBattle() && !save->getSavedBattle()->coopResume.players.empty())
		return save->getSavedBattle()->coopResume.players.front();
	return savedName();
}

/// A Custom Battle of more than two players knows their names, so that its save goes on with these players, each with the
/// own soldiers. Kept in the battle, because the table of players is empty once the connection has ended.
static void nameBattlePlayers(Game *game)
{
	SavedGame *save = game->getSavedGame();
	if (!save || save->isCoopSave() || !save->getSavedBattle() || game->getCoopMod()->getCoopCampaign()
		|| coopBattleAuthority().phase.load() != CoopBattlePhase::Active)
		return;
	std::vector<std::string> names;
	for (int seat : CoopPlayers::seats())
		names.push_back(CoopPlayers::name(seat));
	if (names.size() > 2)
		save->getSavedBattle()->coopResume.players = names;
}

bool soloBattle(Game *game)
{
	// only a Custom Battle hosted from its pause menu, and only when no unit belongs to another player yet: a campaign never
	// changes hands, and every other host keeps the battle as it is
	SavedBattleGame *battle = game->getSavedGame() ? game->getSavedGame()->getSavedBattle() : nullptr;
	if (!battle || game->getCoopMod()->getCoopCampaign() || !connectionTCP::session.customBattleResumePending
		|| !battle->coopResume.players.empty())
		return false;
	for (BattleUnit *unit : *battle->getUnits())
		if (unit && (int)unit->getCoopSeat() > 0)
			return false;
	return true;
}

/**
 * The battle becomes a co-op battle. The soldiers are dealt evenly in unit-list order: the first ones to the second player,
 * the next ones to the third and the fourth, the rest to the host. Who is left over goes to the host first, a squad of one
 * soldier included, then to the second player. Every other original-PLAYER unit (a tank) is the host's, every other unit has
 * no seat. Each soldier's owner follows its seat (as NewBattleState seats a fresh co-op battle). The battle plays in the host
 * window's TURNS mode and the traditional baton opens at the first live seat; offerResumedBattle() rebuilds the
 * seat->faction store from these tags.
 */
void dealSoloBattle(Game *game)
{
	if (!soloBattle(game))
		return;
	SavedBattleGame *battle = game->getSavedGame()->getSavedBattle();
	const std::vector<int> seats = CoopPlayers::seats();
	int soldiers = 0;
	for (BattleUnit *unit : *battle->getUnits())
		if (unit && unit->getOriginalFaction() == FACTION_PLAYER && unit->getGeoscapeSoldier())
			++soldiers;

	std::vector<CoopSeat> owners; // of the soldiers, in unit-list order, without the host's at the end
	std::string dealt;
	const int players = std::max<int>(1, (int)seats.size());
	int place = 0;
	for (int seat : seats)
	{
		if (seat > 0)
		{
			const int share = soldiers / players + (place < soldiers % players ? 1 : 0);
			owners.insert(owners.end(), share, (CoopSeat)seat);
			dealt += "seat " + std::to_string(seat) + ": " + std::to_string(share) + ", ";
		}
		++place;
	}

	size_t next = 0;
	int others = 0, unseated = 0;
	for (BattleUnit *unit : *battle->getUnits())
	{
		if (!unit)
			continue;
		if (unit->getOriginalFaction() != FACTION_PLAYER)
		{
			unit->setCoopSeat(COOP_SEAT_NONE);
			++unseated;
			continue;
		}
		Soldier *soldier = unit->getGeoscapeSoldier();
		CoopSeat seat = COOP_SEAT_0;
		if (!soldier)
			++others;
		else if (next < owners.size())
			seat = owners[next++];
		unit->setCoopSeat(seat);
		if (soldier)
			soldier->setCoop((int)seat);
	}
	coopBattleAuthority().turnMode = coopSessionTurnModeFromOptions();
	coopBattleAuthority().activeSeat = -1;
	battle->coopResume.coop = true;
	battle->coopResume.traditional = coopBattleAuthority().turnMode == CoopTurnMode::Traditional;
	battle->coopResume.activeSeat = -1;
	Log(LOG_INFO) << "[coop] the single-player Custom Battle is now co-op: " << soldiers << " soldier(s), " << dealt
		<< "seat 0: " << (soldiers - (int)owners.size()) << " + " << others << " other unit(s), " << unseated
		<< " unit(s) unseated, turn mode " << coopTurnModeName(coopBattleAuthority().turnMode.load());
}

bool everybodyReady(Game *game)
{
	if (connectionTCP::getServerOwner() && beforeStart(game))
		lookForChangedSettings(game);
	return notReady().empty();
}

void teamPicked()
{
	++g_teamPicks;
}

bool settingsChanged()
{
	return g_settingsChanged && !ready(CoopPlayers::mySeat());
}

void press(Game *game, bool on)
{
	const int seat = CoopPlayers::mySeat();
	if (seat < 0 || !beforeStart(game) || ready(seat) == on)
		return;
	if (on) // shown at once, the host's next table confirms it
		g_ready.add(seat);
	else
		g_ready.remove(seat);
	Log(LOG_INFO) << "[coop-lobby] " << (on ? "READY" : "not READY") << " (round " << g_round << ")";
	if (!connectionTCP::getServerOwner())
		sendPress(game);
}

void tick(Game *game)
{
	static bool listening = false;
	if (!listening)
	{
		listening = true;
		CoopPlayers::listen([game](const CoopPlayerEvent &event) { onPlayer(game, event); });
	}
	for (int seat : CoopPlayers::seats())
		g_names[seat] = CoopPlayers::name(seat);
	if (!game->getStates().empty() && connectionTCP::getCoopStatic())
		for (State *state : game->getStates())
			if (LobbyMenu *lobby = dynamic_cast<LobbyMenu*>(state))
				if (lobby != game->getStates().back()) // the top one does it by itself
					lobby->refresh();
	nameBattlePlayers(game);
	const bool before = beforeStart(game);
	// The last guest has left, and the host's door opens again for the next one. For that moment nobody counts as connected,
	// but the lobby is the same one: the host stays READY, as when one of several guests leaves.
	if (!before && connectionTCP::getServerOwner() && !connectionTCP::getCoopStatic() && buttonThere(game))
		return;
	if (!before)
	{
		// started, or over: the next lobby begins without marks
		g_ready.clear();
		g_settingsChanged = false;
		g_settings.clear();
		if (!connectionTCP::getCoopStatic())
		{
			g_sent.clear();
			return;
		}
	}
	if (g_autoReady && !ready(CoopPlayers::mySeat()) && buttonThere(game) && joinDone(game))
		press(game, true);
	if (!connectionTCP::getServerOwner())
	{
		if (before && connectionTCP::session.lobbyMode == 0 && joinDone(game)
			&& game->getSavedGame() && worthJson(ownWorld(game)).toStyledString() != g_worthSent)
		{
			sendPress(game);
		}
		return;
	}

	if (before)
		lookForChangedSettings(game);
	else if (SDL_GetTicks() - g_lastLook < RUNNING_GAME_INTERVAL_MS)
		return;
	g_lastLook = SDL_GetTicks();
	lookAtWorth(game);
	if (notReady().empty())
		g_settingsChanged = false; // the reason for the last loss of READY is over

	if (CoopPlayers::connected().size() < 2 || !joinDone(game))
		return;
	const Json::Value now = table();
	if (now.toStyledString() != g_sent)
	{
		g_sent = now.toStyledString();
		CoopNet::sendAll(now);
	}
}

bool onMessage(Game *game, const std::string &kind, const Json::Value &message)
{
	if (kind == "lobby_press")
	{
		const int seat = CoopNet::sender();
		if (!beforeStart(game) || !CoopPlayers::isConnected(seat))
			return true;
		lookForChangedSettings(game);
		if (message.isMember("owns"))
			g_worth[seat] = readWorth(message["owns"]);
		if (message.get("round", -1).asInt() == g_round)
		{
			if (message.get("ready", false).asBool())
				g_ready.add(seat);
			else
				g_ready.remove(seat);
		}
		else
			Log(LOG_INFO) << "[coop-lobby] READY of seat " << seat << " was for settings that have changed since";
		g_sent.clear(); // answered in any case: the player's own window showed the press at once
		return true;
	}
	if (kind == "lobby_table")
	{
		for (int seat = 0; seat < COOP_MAX_SEATS; ++seat)
			g_worth[seat] = readWorth(message["owns"].get(seat, Json::Value()));
		if (!beforeStart(game))
			return true;
		g_round = message.get("round", 0).asInt();
		g_settingsChanged = message.get("changed", false).asBool();
		g_ready.clear();
		for (int seat = 0; seat < COOP_MAX_SEATS; ++seat)
			if (message["ready"].get(seat, false).asBool())
				g_ready.add(seat);
		return true;
	}
	return false;
}

void reset()
{
	g_ready.clear();
	g_round = 0;
	g_settingsChanged = false;
	g_settings.clear();
	g_sent.clear();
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
	// a player whose join is not done yet presses READY in a moment too
	return g_autoReady && beforeStart(game) && CoopPlayers::connected().size() > 1 && !everybodyReady(game);
}

}

}
