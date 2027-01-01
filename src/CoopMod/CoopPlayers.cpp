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
#include "CoopPlayers.h"
#include "CoopLines.h"
#include "CoopNet.h"
#include "CoopSide.h"
#include "connectionTCP.h"
#include "../Engine/Logger.h"
#include "../Savegame/SavedGame.h"
#include <SDL.h>
#include <algorithm>
#include <array>
#include <mutex>
#include <random>

namespace OpenXcom
{

namespace
{

struct Table
{
	std::array<CoopPlayer, COOP_MAX_SEATS> rows;
	int mySeat = -1;
	std::uint32_t number = 0; // the session's
	bool host = false;
	bool started = false;     // host: a player who leaves keeps the place, and nobody new gets in
	bool campaign = false;    // host: what has started is a campaign
};

std::mutex g_tableMutex; // the network threads read the table too
Table g_table;
std::array<CoopClock, COOP_MAX_SEATS> g_clocks; // game thread

/// Three missed messages. A player whose game hangs must not let the clock run on.
const unsigned CLOCK_LATE_MS = 300;

const char* const STATE_NAMES[] = { "free", "joining", "lobby", "loading", "playing", "gone" };

CoopPlayerState stateFromName(const std::string& name)
{
	for (int i = 0; i < 6; ++i)
		if (name == STATE_NAMES[i])
			return static_cast<CoopPlayerState>(i);
	return CoopPlayerState::Free;
}

const char* stateName(CoopPlayerState state)
{
	return STATE_NAMES[static_cast<int>(state)];
}

bool validSeat(int seat)
{
	return seat >= 0 && seat < COOP_MAX_SEATS;
}

Table tableCopy()
{
	std::lock_guard<std::mutex> lock(g_tableMutex);
	return g_table;
}

std::vector<std::function<void(const CoopPlayerEvent&)>>& listeners()
{
	static std::vector<std::function<void(const CoopPlayerEvent&)>> list;
	return list;
}

void tell(CoopPlayerEvent::Kind kind, int seat, const std::string& name, bool ok = true, int from = -1)
{
	CoopPlayerEvent event;
	event.kind = kind;
	event.seat = seat;
	event.name = name;
	event.ok = ok;
	event.from = from;
	// by number: a listener may register another one
	for (size_t i = 0; i < listeners().size(); ++i)
		listeners()[i](event);
}

template <typename Wanted>
std::vector<int> pick(const Wanted& wanted)
{
	const Table table = tableCopy();
	std::vector<int> seats;
	for (int seat = 0; seat < COOP_MAX_SEATS; ++seat)
		if (table.rows[seat].state != CoopPlayerState::Free && wanted(table.rows[seat], table))
			seats.push_back(seat);
	return seats;
}

Json::Value rowsToJson(const Table& table)
{
	Json::Value rows(Json::arrayValue);
	for (int seat = 0; seat < COOP_MAX_SEATS; ++seat)
	{
		const CoopPlayer& row = table.rows[seat];
		if (row.state == CoopPlayerState::Free)
			continue;
		Json::Value out;
		out["seat"] = seat;
		out["name"] = row.name;
		out["state"] = stateName(row.state);
		if (CoopLines::ping(seat) >= 0)
			out["ping"] = CoopLines::ping(seat);
		if (row.leftByChoice)
			out["byChoice"] = true;
		if (row.repairing)
			out["repair"] = true;
		rows.append(out);
	}
	return rows;
}

void rowsFromJson(const Json::Value& rows, Table& table)
{
	table.rows = std::array<CoopPlayer, COOP_MAX_SEATS>();
	if (!rows.isArray())
		return;
	for (const Json::Value& in : rows)
	{
		const int seat = in.get("seat", -1).asInt();
		if (!validSeat(seat))
			continue;
		CoopPlayer& row = table.rows[seat];
		row.name = in.get("name", "").asString();
		row.state = stateFromName(in.get("state", "").asString());
		row.pingMs = in.get("ping", -1).asInt();
		row.leftByChoice = in.get("byChoice", false).asBool();
		row.repairing = in.get("repair", false).asBool();
	}
}

bool sameRow(const CoopPlayer& a, const CoopPlayer& b)
{
	return a.name == b.name && a.state == b.state && a.leftByChoice == b.leftByChoice && a.repairing == b.repairing;
}

/// Puts @a next in place, sends it to the clients when this machine is the host, and tells the listeners what changed.
void commit(const Table& next)
{
	Table before;
	{
		std::lock_guard<std::mutex> lock(g_tableMutex);
		before = g_table;
		g_table = next;
	}
	bool changed = false;
	std::string text;
	for (int seat = 0; seat < COOP_MAX_SEATS; ++seat)
	{
		const CoopPlayer& row = next.rows[seat];
		changed = changed || !sameRow(before.rows[seat], row);
		if (row.state != CoopPlayerState::Free)
			text += std::string(" ") + std::to_string(seat) + "=" + stateName(row.state) + (row.repairing ? "(repair)" : "");
	}
	if (!changed)
		return;
	Log(LOG_INFO) << "[coop-players] seats:" << (text.empty() ? " none" : text);
	if (next.host)
	{
		Json::Value message;
		message["state"] = "players";
		message["players"] = rowsToJson(next);
		// a player who joins right now gets the table with the answer, and what has changed since then once it is in the lobby
		for (int seat = 1; seat < COOP_MAX_SEATS; ++seat)
			if (before.rows[seat].connected() && next.rows[seat].connected()
				&& (before.rows[seat].state != CoopPlayerState::Joining || next.rows[seat].state == CoopPlayerState::Lobby))
				CoopNet::sendTo(seat, message);
	}
	for (int seat = 0; seat < COOP_MAX_SEATS; ++seat)
	{
		const CoopPlayer& was = before.rows[seat];
		const CoopPlayer& now = next.rows[seat];
		if (was.connected() && !now.connected())
			tell(CoopPlayerEvent::Left, seat, was.name);
		else if (!was.connected() && now.connected())
			tell(CoopPlayerEvent::Joined, seat, now.name);
		else if (was.state == CoopPlayerState::Loading && now.playing() && !was.repairing)
			tell(CoopPlayerEvent::Loaded, seat, now.name);
		if (now.connected() && !was.repairing && now.repairing)
			tell(CoopPlayerEvent::RepairStarted, seat, now.name);
		if (was.repairing && !now.repairing)
			tell(CoopPlayerEvent::RepairEnded, seat, now.name, now.playing());
	}
}

/// A player has left the lobby at @a seat, and @a next has the others one place further up. The same on every machine.
void commitMoved(const Table& next, int seat)
{
	Table before;
	{
		std::lock_guard<std::mutex> lock(g_tableMutex);
		before = g_table;
		g_table = next;
	}
	for (int to = seat; to + 1 < COOP_MAX_SEATS; ++to)
		g_clocks[to] = g_clocks[to + 1];
	g_clocks[COOP_MAX_SEATS - 1] = CoopClock();
	Log(LOG_INFO) << "[coop-players] seat " << seat << " has left the lobby, " << CoopPlayers::count() << " players, this machine has seat "
		<< next.mySeat;
	tell(CoopPlayerEvent::Left, seat, before.rows[seat].name);
	for (int from = seat + 1; from < COOP_MAX_SEATS; ++from)
		if (before.rows[from].state != CoopPlayerState::Free)
			tell(CoopPlayerEvent::Moved, from - 1, before.rows[from].name, true, from);
}

/// The place that @a name gets in @a table, -1 = none.
int findPlace(const Table& table, const std::string& name)
{
	for (int seat = 1; seat < COOP_MAX_SEATS; ++seat)
		if (table.rows[seat].state != CoopPlayerState::Free && table.rows[seat].name == name)
			return table.rows[seat].state == CoopPlayerState::Gone ? seat : -1;
	if (table.started)
		return -1; // nobody new joins a running game
	for (int seat = 1; seat < COOP_MAX_SEATS; ++seat)
		if (table.rows[seat].state == CoopPlayerState::Free)
			return seat;
	return -1;
}

std::uint32_t newSessionNumber()
{
	std::random_device source;
	std::uint32_t number = 0;
	while (number == 0)
		number = static_cast<std::uint32_t>(source());
	return number;
}

}

namespace CoopPlayers
{

int mySeat()
{
	std::lock_guard<std::mutex> lock(g_tableMutex);
	return g_table.mySeat;
}

CoopPlayer player(int seat)
{
	CoopPlayer row;
	if (validSeat(seat))
	{
		std::lock_guard<std::mutex> lock(g_tableMutex);
		row = g_table.rows[seat];
	}
	row.seat = seat;
	const int ping = CoopLines::ping(seat); // a client has a connection to the host only, and the other times from there
	if (ping >= 0)
		row.pingMs = ping;
	if (row.state != CoopPlayerState::Free)
	{
		const SavedGame* save = connectionTCP::getStaticSave();
		const int mode = CoopSide::gamemode(save);
		// in mode 4 both players play the aliens against the game's X-COM
		row.side = mode == 4 || CoopSide::seatPlaysAliens(mode, seat) ? 1 : 0;
	}
	return row;
}

std::string name(int seat)
{
	if (!validSeat(seat))
		return std::string();
	std::lock_guard<std::mutex> lock(g_tableMutex);
	return g_table.rows[seat].name;
}

int seatOf(const std::string& name)
{
	if (name.empty())
		return -1;
	const std::vector<int> found = pick([&name](const CoopPlayer& row, const Table&) { return row.name == name; });
	return found.empty() ? -1 : found.front();
}

int count()
{
	return static_cast<int>(seats().size());
}

std::vector<int> seats()
{
	return pick([](const CoopPlayer&, const Table&) { return true; });
}

std::vector<int> others()
{
	std::vector<int> list = seats();
	const int me = mySeat();
	for (size_t i = 0; i < list.size(); ++i)
	{
		if (list[i] == me)
		{
			list.erase(list.begin() + i);
			break;
		}
	}
	return list;
}

std::vector<int> clients()
{
	std::vector<int> list = seats();
	if (!list.empty() && list.front() == 0)
		list.erase(list.begin());
	return list;
}

std::vector<int> connected()
{
	return pick([](const CoopPlayer& row, const Table&) { return row.connected(); });
}

std::vector<int> missing()
{
	return pick([](const CoopPlayer& row, const Table&) { return row.state == CoopPlayerState::Gone; });
}

std::vector<int> loading()
{
	return pick([](const CoopPlayer& row, const Table&) { return row.state == CoopPlayerState::Loading; });
}

std::vector<int> onSide(int side)
{
	std::vector<int> list;
	for (int seat : seats())
		if (player(seat).side == side)
			list.push_back(seat);
	return list;
}

bool isConnected(int seat)
{
	if (!validSeat(seat))
		return false;
	std::lock_guard<std::mutex> lock(g_tableMutex);
	return g_table.rows[seat].connected();
}

bool allPlaying()
{
	const std::vector<int> open = pick([](const CoopPlayer& row, const Table&) { return !row.playing(); });
	return open.empty();
}

CoopClock clock(int seat)
{
	return validSeat(seat) ? g_clocks[seat] : CoopClock();
}

std::string clockSpeed(int seat)
{
	const CoopClock heard = clock(seat);
	return heard.away || SDL_GetTicks() - heard.heardAt > CLOCK_LATE_MS ? std::string() : heard.speed;
}

std::uint32_t sessionNumber()
{
	std::lock_guard<std::mutex> lock(g_tableMutex);
	return g_table.number;
}

void listen(std::function<void(const CoopPlayerEvent&)> what)
{
	listeners().push_back(std::move(what));
}

}

namespace CoopPlayersKeeper
{

void heardTime(int seat, const Json::Value& message)
{
	if (!validSeat(seat))
		return;
	CoopClock& clock = g_clocks[seat];
	clock.speed = message.get("time_speed", "").asString();
	clock.hold = message.get("hold", false).asBool();
	// the last message before another screen covers the globe says so, and nothing about where the player is
	clock.away = message.get("away", false).asBool();
	if (!clock.away)
	{
		clock.screen = message.get("geo_focus", -1).asInt();
		clock.heardAt = SDL_GetTicks();
	}
}

void heardScreen(int seat, int screen)
{
	if (validSeat(seat))
		g_clocks[seat].screen = screen;
}

void setClock(int seat, const CoopClock& clock)
{
	if (validSeat(seat))
		g_clocks[seat] = clock;
}

void writeClocks(Json::Value& message)
{
	const std::vector<int> clients = CoopPlayers::clients();
	if (clients.size() < 2)
		return;
	Json::Value list(Json::arrayValue);
	for (int seat : clients)
	{
		const CoopClock& clock = g_clocks[seat];
		Json::Value out;
		out["seat"] = seat;
		out["speed"] = clock.speed;
		out["away"] = clock.away;
		out["hold"] = clock.hold;
		out["screen"] = clock.screen;
		out["ageMs"] = SDL_GetTicks() - clock.heardAt;
		list.append(out);
	}
	message["clocks"] = list;
}

void adoptClocks(const Json::Value& message)
{
	const Json::Value& list = message["clocks"];
	if (!list.isArray())
		return;
	for (const Json::Value& in : list)
	{
		const int seat = in.get("seat", -1).asInt();
		if (!validSeat(seat) || seat == 0 || seat == CoopPlayers::mySeat())
			continue;
		CoopClock& clock = g_clocks[seat];
		clock.speed = in.get("speed", "").asString();
		clock.away = in.get("away", false).asBool();
		clock.hold = in.get("hold", false).asBool();
		clock.screen = in.get("screen", -1).asInt();
		clock.heardAt = SDL_GetTicks() - in.get("ageMs", 0u).asUInt();
	}
}

void startHost(const std::string& hostName, const std::vector<std::string>& savedNames, bool campaign)
{
	Table next;
	next.host = true;
	next.mySeat = 0;
	next.number = newSessionNumber();
	next.rows[0].name = hostName;
	next.rows[0].state = CoopPlayerState::Lobby;
	for (size_t i = 1; i < savedNames.size() && i < static_cast<size_t>(COOP_MAX_SEATS); ++i)
	{
		next.rows[i].name = savedNames[i];
		next.rows[i].state = CoopPlayerState::Gone;
	}
	next.started = !savedNames.empty();
	next.campaign = next.started && campaign;
	{
		// a new table, not a change of the old one: nobody joined and nobody left
		std::lock_guard<std::mutex> lock(g_tableMutex);
		g_table = next;
	}
	Log(LOG_INFO) << "[coop-players] this machine is the host, " << CoopPlayers::count() << " players, session " << next.number;
}

int admit(const std::string& name)
{
	Table next = tableCopy();
	const int seat = findPlace(next, name);
	if (seat < 0)
		return -1;
	next.rows[seat].name = name;
	next.rows[seat].state = CoopPlayerState::Joining;
	next.rows[seat].pingMs = -1;
	next.rows[seat].leftByChoice = false;
	next.rows[seat].repairing = false;
	g_clocks[seat] = CoopClock();
	commit(next);
	return seat;
}

int placeFor(const std::string& name)
{
	return findPlace(tableCopy(), name);
}

CoopRefusal refusalFor(const std::string& name)
{
	if (name.find_first_not_of(" \t") == std::string::npos)
		return CoopRefusal::NoName;
	const Table table = tableCopy();
	for (const CoopPlayer& row : table.rows)
		if (row.connected() && row.name == name)
			return CoopRefusal::NameInUse;
	if (findPlace(table, name) >= 0)
		return CoopRefusal::None;
	if (table.started && table.campaign)
		return CoopRefusal::NotInCampaign;
	const bool full = std::all_of(table.rows.begin(), table.rows.end(), [](const CoopPlayer& row) { return row.connected(); });
	return full ? CoopRefusal::Full : CoopRefusal::Started;
}

std::string refusalText(CoopRefusal why)
{
	switch (why)
	{
	case CoopRefusal::NoName: return "Your player name is missing.";
	case CoopRefusal::NameInUse: return "That player name is already in use.";
	case CoopRefusal::NotInCampaign: return "You are not a player in this campaign.";
	case CoopRefusal::Started: return "The battle has already started.";
	case CoopRefusal::Full: return "The game is full.";
	default: return std::string();
	}
}

void setStarted(bool started, bool campaign)
{
	std::lock_guard<std::mutex> lock(g_tableMutex);
	if (!g_table.host)
		return;
	g_table.started = started;
	g_table.campaign = started && (campaign || g_table.campaign);
}

bool hasStarted()
{
	return tableCopy().started;
}

void setState(const std::vector<int>& seats, CoopPlayerState state)
{
	Table next = tableCopy();
	if (!next.host)
		return;
	for (int seat : seats)
		if (validSeat(seat) && next.rows[seat].connected())
			next.rows[seat].state = state;
	commit(next);
}

void beginRepair(int seat)
{
	Table next = tableCopy();
	if (!next.host || !validSeat(seat) || !next.rows[seat].connected())
		return;
	next.rows[seat].repairing = true;
	next.rows[seat].state = CoopPlayerState::Loading;
	commit(next);
}

void endRepair(int seat, bool ok)
{
	Table next = tableCopy();
	if (!next.host || !validSeat(seat) || !next.rows[seat].repairing)
		return;
	next.rows[seat].repairing = false;
	next.rows[seat].state = ok ? CoopPlayerState::Playing : CoopPlayerState::Loading;
	commit(next);
}

void left(int seat, bool byChoice)
{
	Table next = tableCopy();
	if (!next.host || !validSeat(seat) || seat == 0 || !next.rows[seat].connected())
		return;
	if (next.started)
	{
		next.rows[seat].state = CoopPlayerState::Gone;
		next.rows[seat].leftByChoice = byChoice;
		next.rows[seat].pingMs = -1;
		next.rows[seat].repairing = false;
	}
	else
	{
		for (int to = seat; to + 1 < COOP_MAX_SEATS; ++to)
		{
			next.rows[to] = next.rows[to + 1];
			CoopLines::moveSeat(to + 1, to);
		}
		next.rows[COOP_MAX_SEATS - 1] = CoopPlayer();
		Json::Value message;
		message["state"] = "players";
		message["players"] = rowsToJson(next);
		message["left"] = seat;
		for (int to = 1; to < COOP_MAX_SEATS; ++to)
		{
			if (!next.rows[to].connected())
				continue;
			message["seat"] = to;
			CoopNet::sendTo(to, message);
		}
		commitMoved(next, seat);
		return;
	}
	commit(next);
}

void refresh()
{
	const Table table = tableCopy();
	if (!table.host)
		return;
	Json::Value message;
	message["state"] = "players";
	message["players"] = rowsToJson(table);
	for (int seat = 1; seat < COOP_MAX_SEATS; ++seat)
		if (table.rows[seat].connected() && table.rows[seat].state != CoopPlayerState::Joining)
			CoopNet::sendTo(seat, message);
}

void end()
{
	{
		std::lock_guard<std::mutex> lock(g_tableMutex);
		if (g_table.mySeat < 0)
			return;
		g_table = Table();
	}
	g_clocks = std::array<CoopClock, COOP_MAX_SEATS>();
	Log(LOG_INFO) << "[coop-players] the session has ended on this machine";
	tell(CoopPlayerEvent::SessionEnded, -1, std::string());
}

bool startClient(const Json::Value& answer)
{
	const int seat = answer.get("seat", -1).asInt();
	if (seat <= 0 || seat >= COOP_MAX_SEATS)
		return false;
	Table next;
	next.mySeat = seat;
	next.number = answer.get("session", 0u).asUInt();
	rowsFromJson(answer["players"], next);
	{
		std::lock_guard<std::mutex> lock(g_tableMutex);
		g_table = next;
	}
	Log(LOG_INFO) << "[coop-players] this machine has seat " << seat << ", session " << next.number;
	return true;
}

void adopt(const Json::Value& message)
{
	Table next = tableCopy();
	if (next.host || next.mySeat < 0)
		return;
	rowsFromJson(message["players"], next);
	if (message.isMember("left"))
	{
		next.mySeat = message.get("seat", next.mySeat).asInt();
		commitMoved(next, message["left"].asInt());
	}
	else
		commit(next);
}

void writeAnswer(Json::Value& answer, int seat)
{
	const Table table = tableCopy();
	answer["seat"] = seat;
	answer["session"] = table.number;
	answer["players"] = rowsToJson(table);
}

}

}
