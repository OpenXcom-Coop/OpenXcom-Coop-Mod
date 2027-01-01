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
#include <string>
#include <json/json.h>

namespace OpenXcom
{

/**
 * Messages between the host and its clients. Every client is connected to the host only. All functions are for the game
 * thread. None of them waits, and messages to one player arrive in the order of the calls.
 */
namespace CoopNet
{

/// On the host: to the client at @a seat. False when that seat is empty or not connected: nothing was sent.
bool sendTo(int seat, const Json::Value& message);
/// On the host: to the connected clients of one side, FACTION_PLAYER (0) or FACTION_HOSTILE (1).
void sendToSide(int side, const Json::Value& message);
/// On the host: to all connected clients.
void sendAll(const Json::Value& message);
/// On the host: to all connected clients but @a seat.
void sendAllExcept(int seat, const Json::Value& message);
/// On a client: to the host.
void sendToHost(const Json::Value& message);
/// To the player whose message is being handled. False outside of a handler, or when that player has gone.
bool answer(const Json::Value& message);

/// The seat of the player whose message is being handled: a client's on the host, 0 on a client, -1 outside of a
/// handler. It is the seat of the connection, never a number from the text.
int sender();

/// For the connection code: names the sender while one message is handled.
class SenderScope
{
public:
	explicit SenderScope(int seat);
	~SenderScope();
	SenderScope(const SenderScope&) = delete;
	SenderScope& operator=(const SenderScope&) = delete;
private:
	int _before;
};

}

/**
 * The kinds of message, one line each in CoopMessages.cpp. A message of a kind without a line is dropped.
 */
namespace CoopMessages
{

enum class From { Host, Client, Anybody };
enum class Pass { No, Others, Side };

struct Kind
{
	const char* name;
	From from; // who may send it. The same kind from the other side is dropped
	Pass pass; // what the host does with a client's message after its own handler: nothing, or on to the other clients
	int newest = -1; // only the newest one of each player matters: the slot (CoopSnapSlot) it waits in. -1 = every one arrives
};

/// The line of @a name, nullptr when there is none.
const Kind* find(const std::string& name);
/// True when this machine takes a message @a name. Otherwise it is logged, once per kind and reason.
bool allowed(const std::string& name, bool thisIsTheHost);
/// Whether @a message is only for the side of the player who wrote it: a chat line with "to": "side".
bool onlyForSide(const Json::Value& message);
/// The host passes a client's message on, as its kind says, and never to the other side when onlyForSide(). @a message carries the sender's seat.
void passOn(const std::string& name, int senderSeat, const Json::Value& message);

}

}
