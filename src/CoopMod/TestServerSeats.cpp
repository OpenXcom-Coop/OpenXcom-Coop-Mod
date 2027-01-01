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
// Test commands about the players of a session, one seat at a time. TEST-ONLY, reached through TestServer.
#include "TestServer.h"

#include <list>
#include <string>
#include <vector>

#include <json/json.h>
#include <SDL.h>

#include "../Engine/Game.h"
#include "../Engine/Options.h"
#include "../Engine/State.h"
#include "../Geoscape/GeoscapeState.h"
#include "../Mod/Mod.h"
#include "../Savegame/BattleUnit.h"
#include "../Savegame/SavedBattleGame.h"
#include "../Savegame/SavedGame.h"
#include "../Savegame/Soldier.h"
#include "ChatMenu.h"
#include "CoopArbiter.h"
#include "CoopBattleSetup.h"
#include "CoopLines.h"
#include "CoopPlayers.h"
#include "CoopSide.h"
#include "connectionTCP.h"
#include "connectionUDP/connection_rendezvous_glue.h"
#include "connectionUDP/connection_udp_glue.h"

namespace OpenXcom
{

namespace
{

GeoscapeState* findGeoscape(Game* game)
{
	for (State* s : game->getStates())
		if (GeoscapeState* geo = dynamic_cast<GeoscapeState*>(s))
			return geo;
	return nullptr;
}

/**
 * clock_rule {speed: 0..5, partner: {speed: 0..5, ageMs = 0, away = false, hold = false, screen = -1}, hostOnly = false}
 *
 * How many 5-second steps this machine's clock runs in one tick when this player has chosen `speed` and the other player
 * is in the given state: its speed button, the age of its last heartbeat, whether that one said "away" or "hold", and the
 * screen it has open (-1 = the globe). `hostOnly` is the option that lets the host alone choose the speed.
 * No step runs, and everything that was set is put back, so many calls in a row do not disturb the game.
 * Reply {ok, steps, speed (the button that is pressed afterwards)}.
 */
void clockRule(Game* game, const Json::Value& req, Json::Value& resp)
{
	static const char* const speedNames[6] = { "_btn5Secs", "_btn1Min", "_btn5Mins", "_btn30Mins", "_btn1Hour", "_btn1Day" };
	GeoscapeState* geo = findGeoscape(game);
	connectionTCP* coop = game->getCoopMod();
	const Json::Value& partner = req["partner"];
	const int speed = req.get("speed", -1).asInt();
	const int partnerSpeed = partner.isObject() ? partner.get("speed", -1).asInt() : -1;
	if (!geo || !coop || !game->getSavedGame())
	{
		resp["error"] = "clock_rule: no globe on the stack";
		return;
	}
	if (speed < 0 || speed > 5 || partnerSpeed < 0 || partnerSpeed > 5)
	{
		resp["error"] = "clock_rule: speed and partner.speed must be 0..5";
		return;
	}

	const int speedBefore = geo->getTimeSpeedIndex();
	const std::string nameBefore = coop->peerTimeSpeedId;
	const Uint32 heardBefore = coop->lastPeerTimePacketMs.load();
	const bool awayBefore = coop->peerGeoAway, holdBefore = coop->peerGeoHold.load();
	const int screenBefore = coop->peerFocusScreen.load();
	const bool hostOnlyBefore = connectionTCP::_enable_host_only_time_speed;

	geo->setTimeSpeedIndex(speed);
	coop->peerTimeSpeedId = speedNames[partnerSpeed];
	coop->lastPeerTimePacketMs = SDL_GetTicks() - (Uint32)partner.get("ageMs", 0).asUInt();
	coop->peerGeoAway = partner.get("away", false).asBool();
	coop->peerGeoHold = partner.get("hold", false).asBool();
	coop->peerFocusScreen = partner.get("screen", -1).asInt();
	connectionTCP::_enable_host_only_time_speed = req.get("hostOnly", false).asBool();

	resp["steps"] = geo->harnessClockSteps();
	resp["speed"] = geo->getTimeSpeedIndex();

	connectionTCP::_enable_host_only_time_speed = hostOnlyBefore;
	coop->peerFocusScreen = screenBefore;
	coop->peerGeoHold = holdBefore;
	coop->peerGeoAway = awayBefore;
	coop->lastPeerTimePacketMs = heardBefore;
	coop->peerTimeSpeedId = nameBefore;
	geo->setTimeSpeedIndex(speedBefore);
	resp["ok"] = true;
}

std::vector<int> intList(const Json::Value& list)
{
	std::vector<int> out;
	if (list.isArray())
		for (const Json::Value& one : list)
			out.push_back(one.asInt());
	return out;
}

/**
 * deal_units {ranks: [n], seats: [n]}: the seat of every unit when units of these ranks are dealt over these seats.
 * Reply {ok, dealt: [n]}.
 */
void dealUnits(const Json::Value& req, Json::Value& resp)
{
	Json::Value dealt(Json::arrayValue);
	for (int seat : coopDealUnits(intList(req["ranks"]), intList(req["seats"])))
		dealt.append(seat);
	resp["dealt"] = dealt;
	resp["ok"] = true;
}

/**
 * split_battle {gamemode, sides: ["xcom" | "alien"], owners: [seat], seats: [n]}: splits the loaded battle over players of
 * these sides, as the host does at a battle's start. `owners` = the seats that own the soldiers, in turn. For a battle of one
 * game without a session, which can not go on as it was afterwards.
 * Reply {ok, units: [{id, type, rank, faction, seat, owner (-1 = no soldier), ai}]}.
 */
void splitBattle(Game* game, const Json::Value& req, Json::Value& resp)
{
	SavedBattleGame* battle = game->getSavedGame() ? game->getSavedGame()->getSavedBattle() : nullptr;
	if (!battle || connectionTCP::getCoopStatic())
	{
		resp["error"] = "split_battle: needs a battle and no session";
		return;
	}
	Json::Value message;
	message["gamemode"] = req["gamemode"];
	message["sides"] = req["sides"];
	CoopSide::readMessage(message);
	const std::vector<int> owners = intList(req["owners"]);
	size_t soldiers = 0;
	for (auto* unit : *battle->getUnits())
	{
		unit->setCoopSeat(COOP_SEAT_NONE);
		if (unit->getGeoscapeSoldier() && !owners.empty())
			unit->getGeoscapeSoldier()->setCoop(owners[soldiers++ % owners.size()]);
	}
	assignSeatsAndFactions(battle, req["gamemode"].asInt(), intList(req["seats"]));
	Json::Value units(Json::arrayValue);
	for (auto* unit : *battle->getUnits())
	{
		Json::Value one;
		one["id"] = unit->getId();
		one["type"] = unit->getType();
		one["rank"] = unit->getRankIntUnified();
		one["faction"] = (int)unit->getOriginalFaction();
		one["seat"] = (int)unit->getCoopSeat();
		one["owner"] = unit->getGeoscapeSoldier() ? unit->getGeoscapeSoldier()->getCoop() : -1;
		one["ai"] = unit->getAIModule() != nullptr;
		units.append(one);
	}
	resp["units"] = units;
	resp["ok"] = true;
}

/**
 * new_unit_seat {type, faction, from = -1, killer = -1}: the seat that a unit gets which appears in the battle that
 * split_battle has split: by itself, made by the unit `from`, or out of `from` after the unit `killer` has struck it down
 * (this one stays dead). No unit is added.
 * Reply {ok, seat, ai}.
 */
void newUnitSeat(Game* game, const Json::Value& req, Json::Value& resp)
{
	SavedBattleGame* battle = game->getSavedGame() ? game->getSavedGame()->getSavedBattle() : nullptr;
	const Unit* rule = battle ? game->getMod()->getUnit(req.get("type", "").asString(), false) : nullptr;
	if (!rule)
	{
		resp["error"] = "new_unit_seat: no battle or no such unit type";
		return;
	}
	BattleUnit* from = nullptr;
	for (auto* unit : *battle->getUnits())
		if (unit->getId() == req.get("from", -1).asInt())
			from = unit;
	if (from && req.isMember("killer"))
	{
		from->setMurdererId(req["killer"].asInt());
		from->coopSetStatus(STATUS_DEAD);
	}
	BattleUnit* unit = battle->createTempUnit(rule, (UnitFaction)req["faction"].asInt());
	coopStampSpawnedUnitSeat(unit, from);
	resp["seat"] = (int)unit->getCoopSeat();
	resp["ai"] = unit->getAIModule() != nullptr;
	delete unit;
	resp["ok"] = true;
}

/**
 * chat_say {text, to: "side" | "all" = as the switch stands}: writes a chat line as the input box does. `to` presses the
 * switch first when it stands the other way. Reply {ok, sides, toSide}.
 * chat_log: Reply {ok, sides, toSide, messages: [{player, text, side}]}.
 */
void chat(Game* game, const std::string& cmd, const Json::Value& req, Json::Value& resp)
{
	ChatMenu* menu = game->getCoopMod() ? game->getCoopMod()->getChatMenu() : nullptr;
	if (!menu)
	{
		resp["error"] = cmd + ": no chat";
		return;
	}
	resp["sides"] = menu->hasSides();
	if (cmd == "chat_say")
	{
		if (req.isMember("to") && menu->hasSides() && menu->writesToSide() != (req["to"].asString() == "side"))
		{
			SDL_Event tab = {};
			tab.type = SDL_KEYDOWN;
			tab.key.keysym.sym = SDLK_TAB;
			const bool open = menu->isActive();
			menu->setActive(true);
			menu->handleEvent(tab);
			menu->setActive(open);
		}
		resp["toSide"] = menu->writesToSide();
		menu->say(req.get("text", "").asString());
	}
	else
	{
		resp["toSide"] = menu->writesToSide();
		Json::Value lines(Json::arrayValue);
		for (const ChatMessage& line : menu->getMessages())
		{
			Json::Value one;
			one["player"] = line.player;
			one["text"] = line.text;
			one["side"] = line.toSide;
			lines.append(one);
		}
		resp["messages"] = lines;
	}
	resp["ok"] = true;
}

/**
 * battle_scan_mark {unit}: this player's motion scanner finds the unit now. Reply {ok}.
 */
void scanMark(Game* game, const Json::Value& req, Json::Value& resp)
{
	SavedBattleGame* battle = game->getSavedGame() ? game->getSavedGame()->getSavedBattle() : nullptr;
	if (battle)
	{
		for (auto* unit : *battle->getUnits())
		{
			if (unit->getId() == req.get("unit", -1).asInt())
			{
				coopNoteScannedUnit(unit, battle->getTurn());
				resp["ok"] = true;
				return;
			}
		}
	}
	resp["error"] = "battle_scan_mark: no battle or no such unit";
}

const char* stateName(CoopPlayerState state)
{
	switch (state)
	{
	case CoopPlayerState::Joining: return "joining";
	case CoopPlayerState::Lobby: return "lobby";
	case CoopPlayerState::Loading: return "loading";
	case CoopPlayerState::Playing: return "playing";
	case CoopPlayerState::Gone: return "gone";
	default: return "free";
	}
}

/**
 * session_seats: who plays, as this machine knows it, one row for every place. A client knows less than the host, and
 * a value that this machine does not know is left out of the row.
 * Reply {ok, localSeat, maxPlayers, players, sessionNumber (0 = no session), seats: [{seat, name, state, local, host,
 * side: "xcom" | "alien", connected, leftByChoice, repairing, queue: {messages, bytes, oldestMs} (what waits to be sent
 * to that player), pingMs, vote: "none" | "open" | "yes" | "no",
 * transport, speed, screen (-1 = the globe), away, ageMs}]}.
 */
void sessionSeats(Game* game, Json::Value& resp)
{
	connectionTCP* coop = game->getCoopMod();
	const int mySeat = CoopPlayers::mySeat();
	resp["localSeat"] = mySeat;
	resp["maxPlayers"] = COOP_MAX_SEATS;
	resp["players"] = CoopPlayers::count();
	resp["sessionNumber"] = CoopPlayers::sessionNumber();
	resp["seats"] = Json::arrayValue;
	const VoteSession& vote = coop->getActiveVoteForTest();
	for (int seat = 0; seat < COOP_MAX_SEATS; ++seat)
	{
		const CoopPlayer player = CoopPlayers::player(seat);
		Json::Value row;
		row["seat"] = seat;
		row["name"] = player.name;
		row["state"] = stateName(player.state);
		if (player.state != CoopPlayerState::Free)
		{
			row["local"] = seat == mySeat;
			row["host"] = seat == 0;
			row["side"] = player.side == 0 ? "xcom" : "alien";
			row["connected"] = player.connected();
			row["leftByChoice"] = player.leftByChoice;
			row["repairing"] = player.repairing;
			if (seat != mySeat && (seat == 0 || mySeat == 0))
			{
				const CoopLines::Waiting waiting = CoopLines::waiting(seat);
				row["queue"]["messages"] = (Json::UInt)waiting.messages;
				row["queue"]["bytes"] = (Json::UInt)waiting.bytes;
				row["queue"]["oldestMs"] = waiting.oldestMs;
			}
			if (player.pingMs >= 0)
				row["pingMs"] = player.pingMs;
			const int cast = vote.active && seat < (int)vote.votes.size() ? vote.votes[seat] : -2;
			row["vote"] = cast == VoteSession::VOTED_YES ? "yes" : cast == VoteSession::VOTED_NO ? "no"
				: cast == VoteSession::NOT_VOTED ? "open" : "none";
			// the one connection of this machine
			if (seat != mySeat && player.connected() && (seat == 0 || mySeat == 0))
			{
				row["transport"] = isRendezvousConnectionActive() ? "relay" : isConnectionUDPActive() ? "udp" : "tcp";
				row["speed"] = coop->peerTimeSpeedId;
				row["screen"] = coop->peerFocusScreen.load();
				row["away"] = coop->peerGeoAway;
				row["ageMs"] = (Json::UInt)(SDL_GetTicks() - coop->lastPeerTimePacketMs.load());
			}
		}
		resp["seats"].append(row);
	}
	resp["ok"] = true;
}

} // namespace

/**
 * Whose connection a fault command is about. On the host: req["seat"], or the only client when just one is connected.
 * On a client: 0, the host. -1 when no player can be named, and then @a resp says why.
 */
int TestServer::faultSeat(const std::string& cmd, const Json::Value& req, Json::Value& resp)
{
	if (CoopPlayers::mySeat() > 0)
		return 0;
	std::vector<int> connected;
	for (int seat : CoopPlayers::clients())
		if (CoopPlayers::isConnected(seat))
			connected.push_back(seat);
	const int seat = req.get("seat", connected.size() == 1 ? connected[0] : -1).asInt();
	if (seat > 0 && CoopPlayers::isConnected(seat))
		return seat;
	resp["error"] = req.isMember("seat") ? cmd + ": nobody is connected at seat " + std::to_string(seat)
		: cmd + ": " + std::to_string(connected.size()) + " players are connected, name a seat";
	return -1;
}

/**
 * Returns true if @a cmd was one of ours (and @a resp was filled).
 */
bool TestServer::executeSeats(const std::string& cmd, const Json::Value& req, Json::Value& resp)
{
	if (cmd == "clock_rule")
	{
		clockRule(_game, req, resp);
		return true;
	}
	if (cmd == "deal_units")
	{
		dealUnits(req, resp);
		return true;
	}
	if (cmd == "split_battle")
	{
		splitBattle(_game, req, resp);
		return true;
	}
	if (cmd == "chat_say" || cmd == "chat_log")
	{
		chat(_game, cmd, req, resp);
		return true;
	}
	if (cmd == "battle_scan_mark")
	{
		scanMark(_game, req, resp);
		return true;
	}
	if (cmd == "new_unit_seat")
	{
		newUnitSeat(_game, req, resp);
		return true;
	}
	if (cmd == "session_seats")
	{
		sessionSeats(_game, resp);
		return true;
	}
	return false;
}

}
