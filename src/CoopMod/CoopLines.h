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
#include <cstddef>
#include <string>
#include <vector>
#include <vector>
#include <json/json.h>

namespace OpenXcom
{

/// A message that waits for the game thread, and where it came from.
struct CoopReceived
{
	std::string text;
	unsigned line = 0; // the connection
	int seat = -1;     // its player. -1 = the host has not let that player in yet
	bool leave = false; // that player says goodbye
	bool ended = false; // no message: the connection has ended, and nothing more comes from that player
};

/**
 * The connections of this game: a client has one, to the host, and a host has one per client. Each has a queue of its own for what waits to be
 * sent, so no player waits for the connection of another, and what the game thread hands over never waits. A connection is a number here. The
 * network threads own the sockets. All functions are for any thread, except where a comment names one.
 */
namespace CoopLines
{

/// A connection counts as lost when nothing has come from the other side, or nothing could be sent to it, for so long.
constexpr unsigned SILENCE_MS = 15000;
/// It counts as lost after this time already when somebody joins under its player's name. Something comes every second, over a relay every four.
constexpr unsigned REPLACED_MS = 6000;

/// Why a connection has ended. The numbers are those of onConnect.
enum End { END_LOST = -2, END_DROPPED = -3 };

// ---- network threads

/// A new connection. A client's own is ready at once. On a host it stays without a seat until the game thread lets the player in: until then
/// the game gets nothing but its greeting, and it gets nothing but an answer to that.
/// @a proven: the other side has shown the password already, so it may take its time.
unsigned open(bool toHost, bool proven = false);
/// The connection has ended, and nothing more is sent over it. Returns the seat of its player, -1 when nobody had one.
int close(unsigned line);
/// What the end of a connection means for a host.
enum class Ended
{
	Stranger,  ///< nobody had a seat on it
	OneOfMore, ///< other players stay. The game thread reads it behind that player's last message
	Last       ///< it was the only player
};
/// The same as close(), for a host.
Ended end(unsigned line);
/// Takes the oldest message that waits to be sent. False when there is none.
bool next(unsigned line, std::string& message);
/// A message has arrived that is not for the network thread itself. False when it was not taken.
bool receive(unsigned line, std::string&& message, const Json::Value& parsed);
/// Over this connection only. Nothing goes to one that has not greeted or that was refused.
bool reply(unsigned line, std::string&& message);
/// Whether the other side may send large messages.
bool isTrusted(unsigned line);
/// Whether this side wants the connection closed: its messages cannot be handled, it takes nothing any more, or it had its time without a seat.
bool mustEnd(unsigned line);
/// The time that a message takes to the other side and back.
void setPing(unsigned line, unsigned ms);
/// How long nothing has come from the other side.
void setSilence(unsigned line, unsigned ms);
/// Whether the connection ends because its player is lost: lose(), not drop().
bool isLost(unsigned line);
/// Whether one more connection without a seat may stay.
bool hasRoom();

// ---- game thread

/// Whether the other side has shown the password before its greeting.
bool hasPassword(unsigned line);
/// Whether the connection with this greeting is still there and has no answer.
bool waitsForAnswer(unsigned line);
/// How long the greeting of this connection waits for its answer, in milliseconds.
unsigned greetingAge(unsigned line);
/// Answers a greeting. The connection stays without a seat.
void refuse(unsigned line, std::string&& answer);
/// Gives the connection its seat. What the running battle has sent since the last player left goes to it first. False when it has ended.
bool admit(unsigned line, int seat);
/// Ends the connection, because a message from it cannot be handled.
void drop(unsigned line);
/// Ends the connection of a player who is not there any more. False when it ends already.
bool lose(unsigned line);
/// The connection of a player, 0 when that player has none.
unsigned ofSeat(int seat);
/// How long nothing has come from that player, in milliseconds. 0 when that player has no connection.
unsigned silence(int seat);
/// The next message for the game.
bool nextReceived(CoopReceived& received);
/// The players whose goodbye waits for the game thread.
std::vector<int> leavesWaiting();
/// A player moves to another seat, which nobody has.
void moveSeat(int from, int to);
/// Throws away what waits, in both directions. The connections stay, and so do the greetings of new players.
void clearQueues();

// ---- both

/// To one player, or to the host when this game is a client. False when nobody is there.
bool send(int seat, std::string&& message);
/// To every player, or to the host when this game is a client. While a battle has no other player its events wait for the one who comes back.
bool sendToAll(std::string&& message);
/// A state of which only the newest matters: it replaces the one with the same number that still waits, and goes out after all messages.
void sendNewest(int number, const std::string& message);
/// The same to one player.
void sendNewestTo(int seat, int number, const std::string& message);
/// Milliseconds to that player and back, -1 when not known.
int ping(int seat);
/// The slowest of all connections, -1 when not known.
int slowestPing();

/// How much waits to be sent to that player.
struct Waiting
{
	size_t messages = 0, bytes = 0;
	unsigned oldestMs = 0; // the age of the oldest one
};
Waiting waiting(int seat);
/// How many messages were thrown away because a connection took nothing any more.
unsigned long long dropped();

}

}
