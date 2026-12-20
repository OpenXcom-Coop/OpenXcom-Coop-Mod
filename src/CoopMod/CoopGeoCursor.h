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
#include <bitset>
#include <string>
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
 *
 * Each machine sends its own as a `geo_cursor` message on the SNAP_GEO_CURSOR conflation slot (last write wins, never
 * the reliable queue, never hashed) to Shared and Separate partners, never to a PvP opponent: at most one every
 * MIN_INTERVAL_MS while it changes, an unchanged one every KEEPALIVE_MS while on a globe screen, and one with on false
 * when the player leaves the globe screens. The receiver keeps each partner seat's newest.
 */
namespace CoopGeoCursor
{

/// At most one snapshot per this many ms while the mouse moves.
const Uint32 MIN_INTERVAL_MS = 50;
/// An unchanged snapshot is sent again this often while on a globe screen.
const Uint32 KEEPALIVE_MS = 1000;
/// A partner seat not heard for this long is off.
const Uint32 STALE_MS = 3000;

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

/// The palette positions one drawn element used.
typedef std::bitset<256> Colours;

/// What this machine drew for a partner seat's cursor in one frame of its globe screens.
struct Drawn
{
	/// DRAWN_EDGE: the point is out of view (on the far side with no room for the arrow beside the globe, or on this
	/// side outside the globe area), or an off-planet cursor over the globe has no room just past the globe's edge, so an
	/// arrow just inside the globe area's border points out toward it.
	enum Kind { DRAWN_NONE = 0, DRAWN_POINT, DRAWN_FAR_SIDE, DRAWN_OFF_PLANET, DRAWN_EDGE };
	Kind kind = DRAWN_NONE;
	Screen screen = SCREEN_NONE;   ///< the partner's globe screen
	int x = 0;                     ///< the point: the spot; the far side and the edge: the arrow's tip, rounded; off the planet: the arrow's top-left
	int y = 0;
	double tipX = 0.0;             ///< the far side and the edge: the arrow's tip
	double tipY = 0.0;
	double baseAX = 0.0;           ///< the far side and the edge: the two ends of the arrow's base
	double baseAY = 0.0;
	double baseBX = 0.0;
	double baseBY = 0.0;
	double direction = 0.0;        ///< the far side and the edge: from the globe's centre toward the point's projection, degrees clockwise from the screen's right
	double circleNm = 0.0;         ///< the point and the edge on this side: the circle's radius in nautical miles
	int circlePixels = 0;          ///< the point and the edge on this side: the circle's pixels drawn
	std::string name;              ///< the name drawn, empty for none
	int nameX = 0;                 ///< its top-left
	int nameY = 0;
	int nameW = 0;                 ///< its width and height
	int nameH = 0;
	Colours pointColours, circleColours, arrowColours, rimColours, nameColours;
};

/// Maps this machine's mouse on its top screen. on is false unless that screen is a globe screen.
Snapshot sample(Game *game);
/// The snapshot as it travels: {seat, on, screen, planet, lon, lat, region, fx, fy}.
Json::Value toJson(const Snapshot &snapshot);
/// Sends this machine's snapshot when it is due. Every frame.
void pump(Game *game);
/// Keeps a partner's `geo_cursor` snapshot as that seat's newest. Outside a Shared or Separate session, from this
/// machine's own seat or from no seat it is dropped.
void onMessage(const Json::Value &msg);
/// A partner seat's newest snapshot and its age in ms. False when that seat was never heard.
bool partner(int seat, Snapshot &out, Uint32 &ageMs);
/// True while a partner seat's cursor is on a globe screen: its newest snapshot is on and younger than STALE_MS.
bool partnerOn(int seat, Snapshot &out);
/// TEST-ONLY: the snapshot counts, the last snapshot sent, each partner seat's newest snapshot and its age in ms, and
/// what this machine's own mouse maps to now with the geometry it was measured in.
Json::Value probe(Game *game);
/// Keeps what this machine drew for a partner seat in a frame of its globe screens. Every frame, for every partner seat.
void setDrawn(int seat, const Drawn &drawn);
/// TEST-ONLY: what this machine drew for each partner seat in the last frame of its globe screens, with the globe's
/// view it was drawn from.
Json::Value drawProbe(Game *game);

}

}
