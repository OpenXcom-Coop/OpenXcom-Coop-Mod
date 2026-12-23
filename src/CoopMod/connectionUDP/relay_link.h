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

#include <cstdint>
#include <memory>
#include <string>

namespace OpenXcom
{

/// A path to the other player through the room service's relay (tools/room_service), for players whose
/// machines cannot reach each other. It is a WebSocket over plain TCP: the players' packets are already
/// encrypted, and the relay passes them on without looking into them.
///
/// The free plan counts messages, so the packets of a moment travel as one message.
class RelayLink : public PacketLink
{
public:
	/// Starts to connect, on a thread of its own. `service` is the room service's address, `ticket` what
	/// it gave this player for this join.
	static std::shared_ptr<RelayLink> open(const std::string& service, const std::string& ticket);
	/// What was sent before still goes out.
	~RelayLink();
	RelayLink(const RelayLink&) = delete;
	RelayLink& operator=(const RelayLink&) = delete;

	/// Both players are connected to the relay.
	bool partnerIsHere() const;

	void send(const char* data, size_t size) override;
	bool receive(std::string& packet) override;
	bool isReliable() const override { return true; }
	bool hasEnded(std::string* why) const override;
	std::string describe() const override { return "relay"; }

	struct State;

private:
	explicit RelayLink(const std::shared_ptr<State>& state) : _state(state) {}

	const std::shared_ptr<State> _state; ///< shared with the thread, which may outlive this object for a moment
};

}
