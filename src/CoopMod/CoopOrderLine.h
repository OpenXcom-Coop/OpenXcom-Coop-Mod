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
#include <algorithm>
#include <cstdint>
#include <set>
#include <vector>

namespace OpenXcom
{

/**
 * The line of the players whose battle order waits because another one runs. Whoever has waited longest gives the next
 * order. No order is kept here, a player sends it again when it is that player's turn. No game state is read here.
 */
class CoopOrderLine
{
public:
	/// How long the next order is kept for the player it belongs to.
	static const std::uint32_t TURN_MS = 1000;

	void clear() { *this = CoopOrderLine(); }
	bool empty() const { return _seats.empty(); }
	const std::vector<int>& seats() const { return _seats; }

	/// The order of this player was refused because another one runs. A player who waits already keeps the place.
	void wait(int seat)
	{
		if (std::find(_seats.begin(), _seats.end(), seat) == _seats.end())
			_seats.push_back(seat);
	}

	/// The order of this player was answered or given up.
	void leave(int seat)
	{
		const int before = first();
		_seats.erase(std::remove(_seats.begin(), _seats.end(), seat), _seats.end());
		_late.clear();
		if (first() != before)
			_running = false; // the next one gets the whole time
	}

	/// The player whose order is next, -1 = nobody waits.
	int first() const
	{
		for (int seat : _seats)
			if (!_late.count(seat))
				return seat;
		return -1;
	}

	/// May this player give an order while no other one runs?
	bool mayOrder(int seat) const
	{
		const int next = first();
		if (next < 0 || next == seat)
			return true;
		for (int waiting : _seats) // somebody who was late has still waited longer
		{
			if (waiting == next)
				return false;
			if (waiting == seat)
				return true;
		}
		return false;
	}

	/// One look at the line. True when a player's turn begins now. A player who does not use the turn in time lets the others
	/// go first and keeps the place for the order after that.
	bool pass(bool free, std::uint32_t now)
	{
		if (!free)
		{
			_running = false;
			return false;
		}
		if (_running && now - _since >= TURN_MS)
		{
			_late.insert(first());
			_running = false;
		}
		if (_running || first() < 0)
			return false;
		_running = true;
		_since = now;
		return true;
	}

private:
	std::vector<int> _seats; // longest waiting first
	std::set<int> _late;     // did not use its turn since the last answered order
	bool _running = false;   // the turn of first() runs since _since
	std::uint32_t _since = 0;
};

}
