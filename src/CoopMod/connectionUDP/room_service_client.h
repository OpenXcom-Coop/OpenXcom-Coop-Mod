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
#include "rendezvous_client.h"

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

/// How the error of a host starts that had a room, of either kind of server, and could not get it back. The cause follows.
const std::string ROOM_LOST = "the room was lost: ";

/// Whether a server's host names a room service: "http://..." or "https://...".
bool isAddress(const std::string& host);

bool listRooms(const RendezvousClient::ListConfig& cfg, std::vector<RendezvousClient::RoomInfo>& outRooms, std::string* error);
bool createRoomAndWait(const RendezvousClient::CreateRoomConfig& cfg, RendezvousClient::Result& out, std::string* error);
bool joinRoomAndWait(const RendezvousClient::JoinRoomConfig& cfg, RendezvousClient::Result& out, std::string* error);
bool closeRoom(const RendezvousClient::RoomControlConfig& cfg, std::string* error);

/// How long a waiting host goes on without its server, of either kind, before it gives up.
uint32_t hostOfflineMs();
void setHostOfflineMsForTest(uint32_t ms); ///< 0 = the real value again
/// The game goes on with the next room that the service opens only once that operation is cancelled, or after `ms`.
void holdOpenedRoomForTest(uint32_t ms);
/// The same for the next player who arrives, on a host, and for this player's own next arrival, on a client.
void holdArrivedPlayerForTest(uint32_t ms);

}

}
