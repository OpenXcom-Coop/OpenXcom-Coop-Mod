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
#include <deque>
#include <map>
#include <memory>
#include <mutex>
#include <chrono>
#include "CoopLines.h"
#include "BattleWire.h"
#include "../Engine/Logger.h"

namespace OpenXcom
{

namespace CoopLines
{

namespace
{

typedef std::chrono::steady_clock Clock;

/// More than this waits for no player who still plays. Worlds and battles are sent in pieces, and the next piece waits for an answer.
const size_t MAX_WAITING_BYTES = 64 * 1024 * 1024;
/// A connection that does not greet has this time, and one that was refused, when new ones need its place.
const unsigned PATIENCE_MS = 5000;
const size_t MAX_STRANGERS = 8;

enum class Stage { Silent, Greeted, Refused, Joined };

struct Message
{
	std::string text;
	Clock::time_point since;
};

struct Line
{
	bool proven = false;
	Stage stage = Stage::Silent;
	Clock::time_point stageSince;
	int seat = -1;
	int pingMs = -1;
	Clock::time_point heardAt;
	bool end = false;
	bool lost = false;
	std::deque<Message> messages;
	size_t bytes = 0;
	std::map<int, std::string> newest;
};

std::mutex g_mutex; // guards everything below
unsigned g_lastLine = 0;
std::map<unsigned, Line> g_lines; // the oldest first
std::deque<CoopReceived> g_received;
std::deque<std::string> g_battleEvents; // sent while nobody was there
unsigned long long g_dropped = 0;

Line* find(unsigned line)
{
	const auto it = g_lines.find(line);
	return it == g_lines.end() ? nullptr : &it->second;
}

unsigned ageMs(Clock::time_point since)
{
	return (unsigned)std::chrono::duration_cast<std::chrono::milliseconds>(Clock::now() - since).count();
}

void setStage(Line& line, Stage stage)
{
	line.stage = stage;
	line.stageSince = Clock::now();
}

bool push(unsigned number, Line& line, std::string&& text)
{
	if (line.end)
		return false;
	if (line.bytes + text.size() > MAX_WAITING_BYTES)
	{
		++g_dropped;
		line.end = true;
		Log(LOG_WARNING) << "[coop-net] connection " << number << " takes no messages any more: " << line.messages.size() << " wait, "
			<< line.bytes << " bytes, the oldest for " << ageMs(line.messages.front().since) << " ms. It is closed.";
		return false;
	}
	line.bytes += text.size();
	Message message;
	message.text = std::move(text);
	message.since = Clock::now();
	line.messages.push_back(std::move(message));
	return true;
}

size_t countStrangers()
{
	size_t count = 0;
	for (const auto& entry : g_lines)
		if (entry.second.stage != Stage::Joined && !entry.second.proven)
			++count;
	return count;
}

}

unsigned open(bool toHost, bool proven)
{
	std::lock_guard<std::mutex> lock(g_mutex);
	Line& line = g_lines[++g_lastLine];
	line.proven = proven;
	line.seat = toHost ? 0 : -1;
	line.heardAt = Clock::now();
	setStage(line, toHost ? Stage::Joined : Stage::Silent);
	return g_lastLine;
}

int close(unsigned number)
{
	std::lock_guard<std::mutex> lock(g_mutex);
	const Line* line = find(number);
	const int seat = line ? line->seat : -1;
	g_lines.erase(number);
	return seat;
}

Ended end(unsigned number)
{
	std::lock_guard<std::mutex> lock(g_mutex);
	const Line* line = find(number);
	const int seat = line && line->stage == Stage::Joined ? line->seat : -1;
	g_lines.erase(number);
	if (seat < 0)
		return Ended::Stranger;
	for (const auto& entry : g_lines)
	{
		if (entry.second.stage != Stage::Joined)
			continue;
		CoopReceived received;
		received.line = number;
		received.seat = seat;
		received.ended = true;
		g_received.push_back(std::move(received));
		return Ended::OneOfMore;
	}
	return Ended::Last;
}

bool next(unsigned number, std::string& message)
{
	std::lock_guard<std::mutex> lock(g_mutex);
	Line* line = find(number);
	if (!line)
		return false;
	if (!line->messages.empty())
	{
		message = std::move(line->messages.front().text);
		line->messages.pop_front();
		line->bytes -= message.size();
		return true;
	}
	if (line->newest.empty())
		return false;
	message = std::move(line->newest.begin()->second);
	line->newest.erase(line->newest.begin());
	return true;
}

bool receive(unsigned number, std::string&& message, const Json::Value& parsed)
{
	const std::string state = parsed["state"].asString();
	std::lock_guard<std::mutex> lock(g_mutex);
	Line* line = find(number);
	if (!line)
		return false;
	if (line->stage != Stage::Joined)
	{
		if (line->stage != Stage::Silent || state != "INIT_SERVER")
			return false;
		setStage(*line, Stage::Greeted);
	}
	CoopReceived received;
	received.text = std::move(message);
	received.line = number;
	received.seat = line->seat;
	received.leave = state == "battle_leave";
	g_received.push_back(std::move(received));
	return true;
}

bool reply(unsigned number, std::string&& message)
{
	std::lock_guard<std::mutex> lock(g_mutex);
	Line* line = find(number);
	return line && (line->stage == Stage::Greeted || line->stage == Stage::Joined) && push(number, *line, std::move(message));
}

bool isTrusted(unsigned number)
{
	std::lock_guard<std::mutex> lock(g_mutex);
	const Line* line = find(number);
	return line && line->stage == Stage::Joined;
}

bool mustEnd(unsigned number)
{
	std::lock_guard<std::mutex> lock(g_mutex);
	const Line* line = find(number);
	if (!line || line->end)
		return true;
	// One that was refused, such as a player who types the password, stays until its place is needed. Who has shown the password reads the
	// answer and has nothing else to say.
	if (line->proven)
		return line->stage == Stage::Refused && ageMs(line->stageSince) > PATIENCE_MS;
	return (line->stage == Stage::Silent || (line->stage == Stage::Refused && countStrangers() >= MAX_STRANGERS / 2))
		&& ageMs(line->stageSince) > PATIENCE_MS;
}

void setPing(unsigned number, unsigned ms)
{
	std::lock_guard<std::mutex> lock(g_mutex);
	if (Line* line = find(number))
		line->pingMs = (int)ms;
}

void setSilence(unsigned number, unsigned ms)
{
	std::lock_guard<std::mutex> lock(g_mutex);
	if (Line* line = find(number))
		line->heardAt = Clock::now() - std::chrono::milliseconds(ms);
}

bool isLost(unsigned number)
{
	std::lock_guard<std::mutex> lock(g_mutex);
	const Line* line = find(number);
	return line && line->lost;
}

bool hasRoom()
{
	std::lock_guard<std::mutex> lock(g_mutex);
	return countStrangers() < MAX_STRANGERS;
}

bool hasPassword(unsigned number)
{
	std::lock_guard<std::mutex> lock(g_mutex);
	const Line* line = find(number);
	return line && line->proven;
}

bool waitsForAnswer(unsigned number)
{
	std::lock_guard<std::mutex> lock(g_mutex);
	const Line* line = find(number);
	return line && line->stage == Stage::Greeted;
}

unsigned greetingAge(unsigned number)
{
	std::lock_guard<std::mutex> lock(g_mutex);
	const Line* line = find(number);
	return line && line->stage == Stage::Greeted ? ageMs(line->stageSince) : 0;
}

void refuse(unsigned number, std::string&& answer)
{
	std::lock_guard<std::mutex> lock(g_mutex);
	Line* line = find(number);
	if (!line || line->stage != Stage::Greeted)
		return;
	setStage(*line, Stage::Refused);
	push(number, *line, std::move(answer));
}

bool admit(unsigned number, int seat)
{
	std::lock_guard<std::mutex> lock(g_mutex);
	Line* line = find(number);
	if (!line || line->stage != Stage::Greeted)
		return false;
	setStage(*line, Stage::Joined);
	line->seat = seat;
	// They are numbered from the leave on, and the player who comes back needs each of them.
	for (std::string& event : g_battleEvents)
		push(number, *line, std::move(event));
	g_battleEvents.clear();
	return true;
}

void drop(unsigned number)
{
	std::lock_guard<std::mutex> lock(g_mutex);
	if (Line* line = find(number))
		line->end = true;
}

bool lose(unsigned number)
{
	std::lock_guard<std::mutex> lock(g_mutex);
	Line* line = find(number);
	if (!line || line->lost)
		return false;
	line->end = line->lost = true;
	return true;
}

unsigned silence(int seat)
{
	std::lock_guard<std::mutex> lock(g_mutex);
	for (const auto& entry : g_lines)
		if (entry.second.stage == Stage::Joined && entry.second.seat == seat)
			return ageMs(entry.second.heardAt);
	return 0;
}

unsigned ofSeat(int seat)
{
	std::lock_guard<std::mutex> lock(g_mutex);
	for (const auto& entry : g_lines)
		if (entry.second.stage == Stage::Joined && entry.second.seat == seat)
			return entry.first;
	return 0;
}

bool nextReceived(CoopReceived& received)
{
	std::lock_guard<std::mutex> lock(g_mutex);
	if (g_received.empty())
		return false;
	received = std::move(g_received.front());
	g_received.pop_front();
	return true;
}

std::vector<int> leavesWaiting()
{
	std::lock_guard<std::mutex> lock(g_mutex);
	std::vector<int> seats;
	for (const CoopReceived& received : g_received)
		if (received.leave)
			seats.push_back(received.seat);
	return seats;
}

void moveSeat(int from, int to)
{
	std::lock_guard<std::mutex> lock(g_mutex);
	for (auto& entry : g_lines)
		if (entry.second.seat == from)
			entry.second.seat = to;
	for (CoopReceived& received : g_received)
		if (received.seat == from)
			received.seat = to;
}

void clearQueues()
{
	std::lock_guard<std::mutex> lock(g_mutex);
	for (auto& entry : g_lines)
	{
		if (entry.second.stage != Stage::Joined)
			continue;
		entry.second.messages.clear();
		entry.second.bytes = 0;
		entry.second.newest.clear();
	}
	g_battleEvents.clear();
	std::deque<CoopReceived> greetings;
	for (CoopReceived& received : g_received)
	{
		const Line* line = find(received.line);
		if (line && line->stage == Stage::Greeted)
			greetings.push_back(std::move(received));
	}
	g_received.swap(greetings);
}

bool send(int seat, std::string&& message)
{
	if (message.empty())
		return false;
	std::lock_guard<std::mutex> lock(g_mutex);
	for (auto& entry : g_lines)
		if (entry.second.stage == Stage::Joined && entry.second.seat == seat)
			return push(entry.first, entry.second, std::move(message));
	return false;
}

bool sendToAll(std::string&& message)
{
	if (message.empty())
		return false;
	bool sent = false, somebody = false;
	{
		std::lock_guard<std::mutex> lock(g_mutex);
		for (auto& entry : g_lines)
			if (entry.second.stage == Stage::Joined)
			{
				somebody = true;
				sent = push(entry.first, entry.second, std::string(message)) || sent;
			}
	}
	if (somebody)
		return sent;
	std::string why;
	Json::Value parsed;
	Json::CharReaderBuilder builder;
	const std::unique_ptr<Json::CharReader> reader(builder.newCharReader());
	if (!reader->parse(message.data(), message.data() + message.size(), &parsed, &why) || !parsed.isObject()
		|| !CoopWire::isBattleKind(parsed["state"].asString()))
		return false;
	std::lock_guard<std::mutex> lock(g_mutex);
	g_battleEvents.push_back(std::move(message));
	return true;
}

void sendNewest(int number, const std::string& message)
{
	std::lock_guard<std::mutex> lock(g_mutex);
	for (auto& entry : g_lines)
		if (entry.second.stage == Stage::Joined)
			entry.second.newest[number] = message;
}

void sendNewestTo(int seat, int number, const std::string& message)
{
	std::lock_guard<std::mutex> lock(g_mutex);
	for (auto& entry : g_lines)
		if (entry.second.stage == Stage::Joined && entry.second.seat == seat)
			entry.second.newest[number] = message;
}

int ping(int seat)
{
	std::lock_guard<std::mutex> lock(g_mutex);
	for (const auto& entry : g_lines)
		if (entry.second.stage == Stage::Joined && entry.second.seat == seat)
			return entry.second.pingMs;
	return -1;
}

int slowestPing()
{
	std::lock_guard<std::mutex> lock(g_mutex);
	int slowest = -1;
	for (const auto& entry : g_lines)
		if (entry.second.stage == Stage::Joined && entry.second.pingMs > slowest)
			slowest = entry.second.pingMs;
	return slowest;
}

Waiting waiting(int seat)
{
	std::lock_guard<std::mutex> lock(g_mutex);
	Waiting result;
	for (const auto& entry : g_lines)
		if (entry.second.stage == Stage::Joined && entry.second.seat == seat && !entry.second.messages.empty())
		{
			result.messages = entry.second.messages.size();
			result.bytes = entry.second.bytes;
			result.oldestMs = ageMs(entry.second.messages.front().since);
		}
	return result;
}

unsigned long long dropped()
{
	std::lock_guard<std::mutex> lock(g_mutex);
	return g_dropped;
}

}

}
