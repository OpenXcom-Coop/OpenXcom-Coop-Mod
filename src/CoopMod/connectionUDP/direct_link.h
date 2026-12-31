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

#include <atomic>
#include <cstdint>
#include <deque>
#include <functional>
#include <memory>
#include <mutex>
#include <string>

struct juice_agent;

namespace OpenXcom
{

/// A direct path between two players, found by libjuice: it collects this machine's addresses, the
/// players exchange them as text, and both sides try all pairs of addresses at the same time.
class DirectLink : public PacketLink
{
public:
	struct Config
	{
		std::string stunHost; ///< tells this machine its public address, empty = do not ask
		uint16_t stunPort = 0;
		std::string bindAddress; ///< empty = all of this machine's addresses
		uint16_t localPort = 0;  ///< 0 = any
		/// The other links with the same localPort use one socket with this one. Needs a localPort. For a host, whose
		/// players then all arrive on the port that it may have forwarded.
		bool sharesPort = false;
	};

	/// Whether a link that shares its port has this one, so that another one can have it too.
	static bool isShared(uint16_t port);

	/// Null when there is no agent to be had, which only a lack of memory causes.
	static std::shared_ptr<DirectLink> create(const Config& config);
	~DirectLink();
	DirectLink(const DirectLink&) = delete;
	DirectLink& operator=(const DirectLink&) = delete;

	/// Starts to collect addresses. The player who does this before it has the other one's
	/// description decides between the paths that work.
	bool gather();
	bool gathered() const { return _gathered.load(); }
	/// The addresses collected so far, as text for the other player. Empty when there are none.
	std::string description() const;
	/// Takes the other player's description and starts to try the addresses.
	bool setRemote(const std::string& description);
	bool connected() const;
	/// No pair of addresses works.
	bool failed() const;

	void send(const char* data, size_t size) override;
	bool receive(std::string& packet) override;
	std::string describe() const override;

private:
	DirectLink() {}

	juice_agent* _agent = nullptr;
	uint16_t _sharedPort = 0;
	std::atomic<bool> _gathered{false};
	std::mutex _mutex;
	std::deque<std::string> _received;
};

}
