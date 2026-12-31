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
#include "CoopClockRule.h"
#include <algorithm>

namespace OpenXcom
{

namespace CoopClockRule
{

int speedIndex(const std::string& button)
{
	static const char* const NAMES[] = { "_btn5Secs", "_btn1Min", "_btn5Mins", "_btn30Mins", "_btn1Hour", "_btn1Day" };
	for (int i = 0; i < 6; ++i)
	{
		if (button == NAMES[i])
			return i;
	}
	return -1;
}

int ticks(int speed)
{
	static const int TICKS[] = { 1, 12, 12 * 5, 12 * 5 * 6, 12 * 5 * 6 * 2, 12 * 5 * 6 * 2 * 24 };
	return speed >= 0 && speed < 6 ? TICKS[speed] : 1;
}

int step(int hostSpeed, const std::vector<Player>& others)
{
	int slowest = hostSpeed;
	for (const Player& player : others)
	{
		if (player.ageMs > STOP_AGE_MS || player.hold || player.away || player.screen > 0
			|| (player.screen == 0 && player.dogfightStops))
			return 0;
		slowest = std::min(slowest, player.ageMs > SPEED_AGE_MS ? 0 : player.speed);
	}
	return ticks(slowest);
}

}

}
