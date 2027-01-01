#pragma once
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
#include <atomic>
#include <cstddef>
#include <functional>
#include <string>
#include <json/json.h>

namespace OpenXcom
{

/**
 * Large copies on their way from one game to another: the campaign's world, a battle, the first base of a new Separate campaign. A copy goes
 * in pieces, and the next one leaves when the other game has confirmed the last, so a slow connection never has more than one waiting. Each
 * player can get a copy at the same time as the others, one after another for the same player. A client's own copies go to the host, seat 0.
 */
namespace CoopStreams
{

enum class Kind
{
	World,    ///< the receiver loads it after the last piece
	Battle,   ///< the receiver knows its size from the offer
	FirstBase ///< a client's base for the host's world
};

// ---- game thread

/// Starts a copy. @a text gives it, on the streaming thread. It throws while the copy is not there, and is asked again then.
void start(int seat, Kind kind, std::function<std::string()> text);
/// The player has confirmed the last piece.
void answered(int seat);
/// Gives up a copy: that player is gone.
void stop(int seat);
/// Gives up all copies, in both directions.
void stopAll();

/// Takes a piece that has arrived from a player.
void receive(int seat, const Json::Value& piece);
/// What has arrived from a player. The reader empties it.
std::string& received(int seat);
/// The copy from that player is complete.
void receivedAll(int seat);
/// How much of the copy from the host is here, in percent, -1 when none is on its way.
int percent();
/// The bytes that wait from all players.
size_t receivedBytes();

// ---- any thread

bool busy(int seat);
bool anyBusy();

// ---- streaming thread

/// Sends the pieces until @a over.
void run(const std::atomic<bool>& over);

}

/// Writes a failure of the streaming thread to the logs (connectionTCP.cpp).
void coopLogStreamTrouble(const std::string& message);

}
