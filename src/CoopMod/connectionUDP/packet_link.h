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
#include <cstddef>
#include <string>

namespace OpenXcom
{

/// Carries packets to and from the other player over a path that is already connected. Unless it is
/// reliable, packets may get lost, arrive twice or in another order. Safe to use from any thread.
class PacketLink
{
public:
	virtual ~PacketLink() {}
	virtual void send(const char* data, size_t size) = 0;
	/// Takes the oldest waiting packet. False when there is none.
	virtual bool receive(std::string& packet) = 0;
	/// Packets arrive once and in order, or the path has ended. So nothing has to be sent again.
	virtual bool isReliable() const { return false; }
	/// The path can carry nothing more, and why. A path that cannot tell never ends.
	virtual bool hasEnded(std::string* why) const { (void)why; return false; }
	/// The kind of path, for the log. Holds no address.
	virtual std::string describe() const = 0;
};

}
