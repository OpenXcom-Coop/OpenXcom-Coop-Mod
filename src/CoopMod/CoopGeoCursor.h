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
#include <SDL.h>

namespace Json { class Value; }

namespace OpenXcom
{

class Game;

/**
 * Each co-op player's mouse on a globe screen: the geoscape, the base-site pick and the craft destination pick.
 *
 * Over the planet the mouse is a planet position (longitude and latitude in radians), so the partner can place it on
 * its own globe whatever its rotation and zoom. Off the planet it is a region, the side panel or else the globe area,
 * and the fraction of that region's width and height to the left of and above the mouse, clamped to 0..1, so it lands
 * on the same relative spot of a partner's screen of another size. Positions are in the game's own picture
 * coordinates, not window pixels.
 */
namespace CoopGeoCursor
{

/// The globe screens.
enum Screen { SCREEN_NONE = 0, SCREEN_GEOSCAPE, SCREEN_SITE, SCREEN_DESTINATION };
/// Where a mouse off the planet is.
enum Region { REGION_GLOBE = 0, REGION_PANEL };

/// A player's mouse on a globe screen.
struct Snapshot
{
	int seat = -1;
	bool on = false;               ///< the player's top screen is a globe screen
	Screen screen = SCREEN_NONE;
	bool planet = false;           ///< the mouse is over the planet
	double lon = 0.0;              ///< over the planet: longitude, radians
	double lat = 0.0;              ///< over the planet: latitude, radians
	Region region = REGION_GLOBE;  ///< off the planet: the region the mouse is in
	double fx = 0.0;               ///< off the planet: the fraction of the region's width left of the mouse, 0..1
	double fy = 0.0;               ///< off the planet: the fraction of the region's height above the mouse, 0..1
};

/// Maps this machine's mouse on its top screen. on is false unless that screen is a globe screen.
Snapshot sample(Game *game);
/// The snapshot as it travels: {seat, on, screen, planet, lon, lat, region, fx, fy}.
Json::Value toJson(const Snapshot &snapshot);
/// TEST-ONLY: the snapshot counts, the last snapshot sent, each partner seat's newest snapshot and its age in ms, and
/// what this machine's own mouse maps to now with the geometry it was measured in.
Json::Value probe(Game *game);

}

}
