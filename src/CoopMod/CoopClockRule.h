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
#include <cstdint>
#include <string>
#include <vector>

namespace OpenXcom
{

/**
 * How far the geoscape clock of a co-op campaign moves in one step. The slowest speed that a player has chosen counts,
 * and the clock stands still while any player has a screen or a window open. The host asks before each step. No game
 * state is read here: everything the answer depends on is in the arguments.
 */
namespace CoopClockRule
{

/// What the host knows about one other player.
struct Player
{
	/// The speed button this player has pressed: 0 (5 Secs) to 5 (1 Day), -1 = not known.
	int speed = -1;
	/// Where this player is: -1 = on the geoscape, 0 = an open dogfight window or INTERCEPT, 1 to 5 = the screen of
	/// another button.
	int screen = -1;
	/// This player's last message said that a screen covers the geoscape. It stops the clock.
	bool away = false;
	/// This player has a window open or queued on the geoscape. It stops the clock.
	bool hold = false;
	/// An open dogfight window of this player stops the clock. In Shared time runs on through it.
	bool dogfightStops = false;
	/// Milliseconds since the last message from this player's geoscape.
	std::uint32_t ageMs = 0;
};

/// A player who has not been heard from for longer than this counts as 5 Secs.
const std::uint32_t SPEED_AGE_MS = 300;
/// A player who has not been heard from for longer than this stops the clock.
const std::uint32_t STOP_AGE_MS = 1000;

/// The number of a speed button by its name ("_btn5Secs" to "_btn1Day"), -1 for any other text.
int speedIndex(const std::string& button);
/// The number of 5 second steps one step of a speed button is.
int ticks(int speed);
/// The number of 5 second steps the clock moves now, 0 = it stands still. @a hostSpeed is the host's own button.
int step(int hostSpeed, const std::vector<Player>& others);

}

}
