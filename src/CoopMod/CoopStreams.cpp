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
#include "CoopStreams.h"
#include "CoopDelta.h"
#include "CoopNet.h"
#include "CoopPlayers.h"
#include "connectionTCP.h"
#include "../Engine/CrossPlatform.h"
#include "../Engine/Logger.h"
#include <algorithm>
#include <array>
#include <condition_variable>
#include <cstdint>
#include <map>
#include <mutex>

namespace OpenXcom
{

namespace CoopStreams
{

namespace
{

/// A piece costs a round trip, and a campaign has megabytes.
const size_t PIECE_BYTES = 48 * 1024;

struct Outgoing
{
	Kind kind = Kind::World;
	std::function<std::string()> source;
	std::string text;
	size_t size = 0; // without the last newline, which the receivers put back
	size_t sent = 0;
	bool begun = false;    // the text is here
	bool anySent = false;  // an empty copy has one empty piece
	bool unanswered = false;
	bool ended = false;    // the message after the last piece is out
	std::string trouble;   // the last failure, logged once
};

struct Incoming
{
	std::string text;
	std::uint64_t total = 0; // the size of the whole copy, 0 = not known
};

std::mutex g_mutex;
std::condition_variable g_wake;
std::map<int, Outgoing> g_out;
std::array<Incoming, COOP_MAX_SEATS> g_in; // game thread

Incoming& incoming(int seat)
{
	return g_in[seat > 0 && seat < COOP_MAX_SEATS ? seat : 0];
}

bool send(int seat, const Json::Value& message)
{
	if (connectionTCP::getServerOwner())
		return CoopNet::sendTo(seat, message);
	CoopNet::sendToHost(message);
	return true;
}

void sendPiece(int seat, Outgoing& out)
{
	size_t count = std::min(PIECE_BYTES, out.size - out.sent);
	// A piece never ends inside a letter of two to four bytes: the JSON writer reads the text letter by letter and
	// would damage it. At most three steps back, so text with broken letters still moves on.
	for (int back = 0; back < 3 && out.sent + count < out.size && ((unsigned char)out.text[out.sent + count] & 0xC0) == 0x80; ++back)
		--count;
	Json::Value piece;
	piece["state"] = "map_result_data";
	piece["total"] = (Json::UInt64)out.text.size();
	piece["at"] = (Json::UInt64)out.sent;
	piece["data"] = out.text.substr(out.sent, count);
	out.unanswered = send(seat, piece);
	out.sent += count;
	out.anySent = true;
}

/// Does what can be done for one copy now. True when it is over.
bool step(int seat, Outgoing& out)
{
	if (!out.begun)
	{
		out.text = out.source();
		out.size = out.text.size() - (!out.text.empty() && out.text.back() == '\n' ? 1 : 0);
		out.begun = true;
	}
	if (out.unanswered)
		return false;
	if (!out.anySent || out.sent < out.size)
	{
		sendPiece(seat, out);
		return false;
	}
	if (!out.ended)
	{
		if (out.kind == Kind::World && coopTestWorldStreamIsHeld(seat)) // TEST-ONLY hold_world_stream, inert unless armed
			return false;
		Json::Value end;
		end["state"] = out.kind == Kind::World ? "MAP_RESULT_LOAD_PROGRESS" : "MAP_RESULT_SAVE_PROGRESS";
		if (out.kind != Kind::Battle)
			send(seat, end);
		out.ended = true;
	}
	return !coopTestStreamEndIsHeld(); // TEST-ONLY hold_stream_end, inert unless armed
}

}

void start(int seat, Kind kind, std::function<std::string()> text)
{
	std::lock_guard<std::mutex> lock(g_mutex);
	Outgoing& out = g_out[seat];
	out = Outgoing();
	out.kind = kind;
	out.source = std::move(text);
	g_wake.notify_one();
}

void answered(int seat)
{
	std::lock_guard<std::mutex> lock(g_mutex);
	const auto it = g_out.find(seat);
	if (it == g_out.end())
		return;
	it->second.unanswered = false;
	g_wake.notify_one();
}

void stop(int seat)
{
	std::lock_guard<std::mutex> lock(g_mutex);
	if (g_out.erase(seat))
		Log(LOG_INFO) << "[coop] streamer: connection torn down mid-transfer, abandoning stream";
	incoming(seat) = Incoming();
}

void stopAll()
{
	std::lock_guard<std::mutex> lock(g_mutex);
	if (!g_out.empty())
		Log(LOG_INFO) << "[coop] streamer: connection torn down mid-transfer, abandoning stream";
	g_out.clear();
	g_in.fill(Incoming());
}

void receive(int seat, const Json::Value& piece)
{
	Incoming& in = incoming(seat);
	if (piece.isMember("at") && piece["at"].asUInt64() == 0)
		in = Incoming(); // the first piece: what an earlier copy left goes
	in.text += piece["data"].asString();
	if (piece.isMember("total"))
		in.total = piece["total"].asUInt64();
}

std::string& received(int seat)
{
	return incoming(seat).text;
}

void receivedAll(int seat)
{
	incoming(seat).total = 0;
}

int percent()
{
	const Incoming& in = incoming(0);
	if (in.total == 0)
		return -1;
	return static_cast<int>(std::min<std::uint64_t>(100, in.text.size() * static_cast<std::uint64_t>(100) / in.total));
}

size_t receivedBytes()
{
	size_t bytes = 0;
	for (const Incoming& in : g_in)
		bytes += in.text.size();
	return bytes;
}

bool busy(int seat)
{
	std::lock_guard<std::mutex> lock(g_mutex);
	return g_out.count(seat) != 0;
}

bool anyBusy()
{
	std::lock_guard<std::mutex> lock(g_mutex);
	return !g_out.empty();
}

void run(const std::atomic<bool>& over)
{
	std::unique_lock<std::mutex> lock(g_mutex);
	while (!over)
	{
		for (auto it = g_out.begin(); it != g_out.end();)
		{
			std::string trouble;
			try
			{
				if (step(it->first, it->second))
				{
					it = g_out.erase(it);
					continue;
				}
			}
			catch (const std::exception& e)
			{
				trouble = "Error in loopData: " + std::string(e.what());
			}
			catch (...)
			{
				trouble = "Unknown error in loopData!";
			}
			// A copy that is not there yet is asked for again, and its failure is logged once, not once per try.
			if (!trouble.empty() && trouble != it->second.trouble)
			{
				it->second.trouble = trouble;
				coopLogStreamTrouble(trouble);
			}
			++it;
		}
		g_wake.wait_for(lock, std::chrono::milliseconds(10));
	}
}

}

}
