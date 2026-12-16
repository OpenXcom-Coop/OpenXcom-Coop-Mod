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
#include <string>
#include "../Engine/Surface.h"
#include "CoopGeoCursor.h"
#include "CoopPlayerColours.h"

namespace OpenXcom
{

class Game;
class Globe;
class State;
class CoopPlayerText;

/**
 * The co-op partners' geoscape cursors, drawn over the geoscape's globe and side panel. The base-site pick and the
 * craft destination pick show the geoscape under them, so it shows there too, and like the rest of the geoscape it is
 * under any pop-up on top.
 *
 * Each partner seat whose cursor is on a globe screen (CoopGeoCursor::partnerOn) is drawn in that seat's colour on the
 * geoscape palette, placed from this machine's own rotation and zoom:
 * - over the planet on this machine's visible side: the point (the craft marker's four pixels around the spot, shade
 *   0), a circle around it on the planet (shade 1, along the path of a base's radar circle) and the name at the spot
 *   + (5, -4);
 * - over the planet on the far side: a filled triangle in the space beside the globe that points at the globe's centre
 *   from the direction of the point (shade 0, its base edge shade 2), the name beyond its base, else past its tip;
 * - over the planet but out of view (on the far side with no room for that triangle beside the globe, zoomed in, or on
 *   this side outside the globe area): the same triangle just inside the globe area's border on the line from the
 *   globe's centre toward the point, pointing out at the screen's edge, the name past its base on the centre's side;
 *   a point on this side keeps the part of its circle that is in view;
 * - off the planet: the game's cursor arrow (shades 0 to 3) at the same place in the same region, the side panel or
 *   the globe area, and the name at its top-left + (10, 4); a place over this machine's globe moves out to just past
 *   the globe's edge, and where the arrow does not fit there the edge arrow on that line is drawn instead.
 * Names are the player's name in the small font, glyph value v in shade v - 1. The marks on the planet stay inside the
 * globe area, as the globe's own markers do.
 *
 * It redraws every frame from the globe's view of that frame, so a mark never trails a rotation or a zoom.
 */
class CoopGeoCursorLayer : public Surface
{
private:
	/// The base radar circles' segments.
	static const int CIRCLE_SEGMENTS = 48;
	/// The far-side arrow: its tip this far outside the globe's edge, its length and half its base's width.
	static constexpr double FAR_GAP = 2.5, FAR_LENGTH = 7.0, FAR_HALF_WIDTH = 4.0;
	/// The far-side arrow's name: this far beyond the arrow's base, else this far past its tip on the globe's side. The
	/// edge arrow's name: this far past its base on the centre's side.
	static constexpr double FAR_NAME_GAP = 3.0;
	/// The edge arrow keeps this many pixels clear of the globe area's border on every side.
	static constexpr double EDGE_SPARE = 2.0;
	/// The off-planet arrow's width and height in pixels, from its top-left (the game's cursor arrow).
	static const int ARROW_W = 9, ARROW_H = 13;
	/// The name's offset from the point's spot, and from the off-planet arrow's top-left.
	static const int POINT_NAME_DX = 5, POINT_NAME_DY = -4, ARROW_NAME_DX = 10, ARROW_NAME_DY = 4;

	Game *_game;
	State *_state;
	Globe *_globe;
	Surface *_panel;
	double _circleNm;
	CoopPlayerText *_names[CoopPlayerColours::SEATS];
	std::string _nameText[CoopPlayerColours::SEATS];
	Uint8 _nameShades[CoopPlayerColours::SEATS][CoopPlayerColours::SHADES];
	bool _anyDrawn;

	/// Draws one pixel inside a rectangle of this surface.
	void put(int x, int y, Uint8 color, const SDL_Rect &clip, CoopGeoCursor::Colours &colours);
	/// Draws a line between two points, rounded to pixels, inside a rectangle of this surface.
	void line(double x0, double y0, double x1, double y1, Uint8 color, const SDL_Rect &clip, CoopGeoCursor::Colours &colours);
	/// Draws a seat's name with its top-left at a point, inside a rectangle of this surface.
	void drawName(int seat, int x, int y, const SDL_Rect &clip, CoopGeoCursor::Drawn &drawn);
	/// Sets a seat's name text and shades, and gets its size.
	void prepareName(int seat, const std::string &name, const Uint8 shades[CoopPlayerColours::SHADES], int *width, int *height);
	/// Draws a partner's point over the planet on this side: the circle, the point and the name.
	void drawPoint(int seat, const CoopGeoCursor::Snapshot &cursor, const Uint8 shades[CoopPlayerColours::SHADES], CoopGeoCursor::Drawn &drawn);
	/// Draws a partner's point on the far side of the planet: the arrow beside the globe and the name.
	void drawFarSide(int seat, const CoopGeoCursor::Snapshot &cursor, const Uint8 shades[CoopPlayerColours::SHADES], CoopGeoCursor::Drawn &drawn);
	/// Draws a partner's point out of view: the arrow at the globe area's edge, pointing out, and the name.
	void drawEdge(int seat, double cx, double cy, double ux, double uy, const Uint8 shades[CoopPlayerColours::SHADES], CoopGeoCursor::Drawn &drawn);
	/// Draws a filled triangle and its base edge, and keeps its corners.
	void drawTriangle(double tipX, double tipY, double ax, double ay, double bx, double by, const Uint8 shades[CoopPlayerColours::SHADES], const SDL_Rect &clip, CoopGeoCursor::Drawn &drawn);
	/// The top-left of a partner's off-planet arrow in the globe area, moved out past the globe's edge when over the globe.
	/// False when it moved and the whole arrow is not inside the globe area there.
	bool globeAreaSpot(const CoopGeoCursor::Snapshot &cursor, int *x, int *y, double *ux, double *uy) const;
	/// Draws a partner's cursor off the planet: the arrow and the name.
	void drawOffPlanet(int seat, const CoopGeoCursor::Snapshot &cursor, const Uint8 shades[CoopPlayerColours::SHADES], CoopGeoCursor::Drawn &drawn);
	/// The globe area on this surface.
	SDL_Rect globeRect() const;
public:
	/// Creates the partners' cursors over a geoscape.
	CoopGeoCursorLayer(Game *game, State *state, Globe *globe, Surface *panel, int width, int height);
	/// Cleans up the names.
	~CoopGeoCursorLayer();
	/// Gives the names their font.
	void initText(Font *big, Font *small, Language *lang) override;
	/// Draws the partners' cursors from the globe's view now.
	void draw() override;
	/// Redraws the partners' cursors, then blits them when there are any.
	void blit(SDL_Surface *surface) override;
};

}
