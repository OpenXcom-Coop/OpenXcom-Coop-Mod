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
#include <cstdint>
#include <string>

namespace OpenXcom
{

/**
 * A TCP socket that never blocks: a machine at the other end that reads nothing holds up neither the thread that sends to it nor the end of
 * the game. For one thread at a time.
 */
class CoopSocket
{
private:
	std::intptr_t _handle;

	bool take(std::intptr_t handle);

public:
	CoopSocket();
	~CoopSocket();
	CoopSocket(CoopSocket&& other);
	CoopSocket& operator=(CoopSocket&& other);
	CoopSocket(const CoopSocket&) = delete;
	CoopSocket& operator=(const CoopSocket&) = delete;

	bool isOpen() const;
	void close();
	/// Listens on every address of this machine. Returns 0, or the code of the system's error.
	int listenOn(uint16_t port);
	/// Takes the next connection that waits. False when there is none.
	bool accept(CoopSocket& connection);
	/// Connects, and waits for it as long as timeoutMs. Returns 0, or the code of the system's error.
	int connectTo(uint32_t addrNetworkOrder, uint16_t port, int timeoutMs);
	/// Returns how much was sent, 0 when the other side takes nothing more for now, -1 when the connection has ended.
	int send(const char* data, size_t size);
	/// Returns how much was read, 0 when nothing waits, -1 when the connection has ended.
	int receive(char* data, size_t size);
	/// Waits until something can be read (or accepted), at most ms. Returns whether it can.
	bool wait(int ms);
};

/// The IPv4 address (network order) of a name or of an address in digits. False when it is not found. Can take seconds.
bool coopResolveHost(const std::string& host, uint32_t& addrNetworkOrder);

}
