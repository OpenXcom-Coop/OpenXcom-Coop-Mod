#pragma once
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
#include "packet_link.h"
#include "rendezvous_client.h"

#include <cstdint>
#include <functional>
#include <memory>
#include <mutex>
#include <string>
#include <vector>

namespace OpenXcom
{

/// The public rooms' other kind of server: the room service in tools/room_service. It offers the
/// same calls as RendezvousClient, which passes a call on when the server is given as a web address.
///
/// The service only introduces the players. They agree on a session key that is never sent to it, and
/// Result::link is the path between them that they have already used to greet each other.
namespace RoomService
{

/// The errors of a join that the service passed on to the host.
const char* const NO_ANSWER = "the host did not answer";
const char* const NO_PATH = "no direct connection to the host";
const char* const RELAY_FULL = "no direct connection to the host, and the relay is used up for today";

/// Why a host lets a joiner not in, as the service passes it on. refusalText() is what the joiner reads.
const char* const NAME_IN_USE = "name_in_use";
const char* const NOT_IN_CAMPAIGN = "not_in_campaign";
const char* const HAS_STARTED = "started";
const char* const NO_NAME = "no_name";
const char* const IS_FULL = "full";
const char* const GAME_FULL = "The game is full."; ///< the error when no place is free, from the service

/// How the error of a host starts that had a room, of either kind of server, and could not get it back. The cause follows.
const std::string ROOM_LOST = "the room was lost: ";

/// Whether a server's host names a room service: "http://..." or "https://...".
bool isAddress(const std::string& host);

bool listRooms(const RendezvousClient::ListConfig& cfg, std::vector<RendezvousClient::RoomInfo>& outRooms, std::string* error);
bool createRoomAndWait(const RendezvousClient::CreateRoomConfig& cfg, RendezvousClient::Result& out, std::string* error);

/// The players that a host's rooms have brought into its game. One counts for as long as somebody holds the link to it.
class Guests
{
public:
	void add(const std::shared_ptr<PacketLink>& link);
	uint32_t count() const;

private:
	mutable std::mutex _mutex;
	mutable std::vector<std::weak_ptr<PacketLink>> _links;
};

/// A room that stays open while its players play. All functions are called on the thread of keepRoom().
struct KeepRoomConfig : RendezvousClient::CreateRoomConfig
{
	std::shared_ptr<Guests> guests; ///< of this game, also of its earlier rooms. Always needed
	bool running = false;           ///< the game has started and waits for a player who is missing
	/// Asked before a joiner gets an answer. One of the reasons above, or "" to let the joiner in.
	std::function<std::string(const std::string& name)> refusal;
	/// Called for each player who is here.
	std::function<void(const RendezvousClient::Result& player)> onArrived;
};

/// Opens a room and brings one joiner after another into the game, several at the same time, until it is cancelled.
/// While the game has guests, the room is kept like that of a running game, see CreateRoomConfig::gameGoesOn. Always
/// returns false, with the reason in `error`.
bool keepRoom(const KeepRoomConfig& cfg, std::string* error);

bool joinRoomAndWait(const RendezvousClient::JoinRoomConfig& cfg, RendezvousClient::Result& out, std::string* error);
bool closeRoom(const RendezvousClient::RoomControlConfig& cfg, std::string* error);

/// What a joiner reads for a host's reason above.
std::string refusalText(const std::string& reason);

/// How long a waiting host goes on without its server, of either kind, before it gives up.
uint32_t hostOfflineMs();
void setHostOfflineMsForTest(uint32_t ms); ///< 0 = the real value again
/// The game goes on with the next room that the service opens only once that operation is cancelled, or after `ms`.
void holdOpenedRoomForTest(uint32_t ms);
/// The same for the next player who arrives, on a host, and for this player's own next arrival, on a client.
void holdArrivedPlayerForTest(uint32_t ms);

}

}
