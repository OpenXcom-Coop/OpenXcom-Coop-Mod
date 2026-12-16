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
#include "CoopGeoCursorLayer.h"
#include <algorithm>
#include <cmath>
#include "connectionTCP.h"
#include "CoopPlayerText.h"
#include "../fmath.h"
#include "../Engine/Game.h"
#include "../Engine/Options.h"
#include "../Engine/State.h"
#include "../Geoscape/Globe.h"
#include "../Mod/Mod.h"
#include "../Mod/RuleBaseFacility.h"

namespace OpenXcom
{

namespace
{

/// The circle's radius when no base facility has a radar.
const double DEFAULT_CIRCLE_NM = 565.0;

/// One third of the smallest radar range of any base facility in the loaded rules, in nautical miles.
double circleRadius(const Mod *mod)
{
	int smallest = 0;
	for (const std::string &type : mod->getBaseFacilitiesList())
	{
		const int range = mod->getBaseFacility(type)->getRadarRange();
		if (range > 0 && (smallest == 0 || range < smallest))
			smallest = range;
	}
	return smallest > 0 ? smallest / 3.0 : DEFAULT_CIRCLE_NM;
}

/// True in a session whose partners see the cursor: Shared and Separate, never PvP.
bool sharedSession()
{
	return connectionTCP::_coopGamemode != 2 && connectionTCP::_coopGamemode != 3;
}

int roundToPixel(double v)
{
	return (int)std::floor(v + 0.5);
}

}

/**
 * Creates the partners' cursors over a geoscape.
 * @param game The game.
 * @param state The geoscape: it gives each seat's shades on its palette.
 * @param globe The geoscape's globe.
 * @param panel The geoscape's side panel.
 * @param width Width in pixels, the whole geoscape.
 * @param height Height in pixels, the whole geoscape.
 */
CoopGeoCursorLayer::CoopGeoCursorLayer(Game *game, State *state, Globe *globe, Surface *panel, int width, int height) :
	Surface(width, height, 0, 0), _game(game), _state(state), _globe(globe), _panel(panel),
	_circleNm(circleRadius(game->getMod())), _nameShades{}, _anyDrawn(false)
{
	for (int seat = 0; seat < CoopPlayerColours::SEATS; ++seat)
	{
		_names[seat] = new CoopPlayerText(160, 12, 0, 0);
	}
}

/**
 * Cleans up the names.
 */
CoopGeoCursorLayer::~CoopGeoCursorLayer()
{
	for (CoopPlayerText *name : _names)
	{
		delete name;
	}
}

/**
 * Gives the names the small font.
 * @param big The big font.
 * @param small The small font.
 * @param lang The language.
 */
void CoopGeoCursorLayer::initText(Font *big, Font *small, Language *lang)
{
	for (CoopPlayerText *name : _names)
	{
		name->initText(big, small, lang);
		name->setSmall();
	}
}

/**
 * The globe area on this surface.
 */
SDL_Rect CoopGeoCursorLayer::globeRect() const
{
	SDL_Rect r;
	r.x = (Sint16)(_globe->getX() - getX());
	r.y = (Sint16)(_globe->getY() - getY());
	r.w = (Uint16)_globe->getWidth();
	r.h = (Uint16)_globe->getHeight();
	return r;
}

/**
 * Draws one pixel when it is inside @a clip.
 * @param x X on this surface.
 * @param y Y on this surface.
 * @param color The colour.
 * @param clip The rectangle to stay inside.
 * @param colours Gets the colour when the pixel is drawn.
 */
void CoopGeoCursorLayer::put(int x, int y, Uint8 color, const SDL_Rect &clip, CoopGeoCursor::Colours &colours)
{
	if (x < clip.x || y < clip.y || x >= clip.x + clip.w || y >= clip.y + clip.h
		|| x < 0 || y < 0 || x >= getWidth() || y >= getHeight())
	{
		return;
	}
	setPixel(x, y, color);
	colours.set(color);
}

/**
 * Draws a line between two points rounded to pixels (Bresenham), each pixel inside @a clip.
 */
void CoopGeoCursorLayer::line(double fx0, double fy0, double fx1, double fy1, Uint8 color, const SDL_Rect &clip, CoopGeoCursor::Colours &colours)
{
	int x0 = roundToPixel(fx0), y0 = roundToPixel(fy0);
	const int x1 = roundToPixel(fx1), y1 = roundToPixel(fy1);
	const int dx = std::abs(x1 - x0), dy = std::abs(y1 - y0);
	const int sx = x0 < x1 ? 1 : -1, sy = y0 < y1 ? 1 : -1;
	int err = dx - dy;
	for (;;)
	{
		put(x0, y0, color, clip, colours);
		if (x0 == x1 && y0 == y1)
			break;
		const int e2 = 2 * err;
		if (e2 > -dy)
		{
			err -= dy;
			x0 += sx;
		}
		if (e2 < dx)
		{
			err += dx;
			y0 += sy;
		}
	}
}

/**
 * Gives a seat's name its text and shades, redrawing it when either changed.
 * @param seat The seat.
 * @param name The player's name.
 * @param shades The seat's shades.
 * @param width Gets the name's width in pixels.
 * @param height Gets the name's height in pixels.
 */
void CoopGeoCursorLayer::prepareName(int seat, const std::string &name, const Uint8 shades[CoopPlayerColours::SHADES], int *width, int *height)
{
	CoopPlayerText *text = _names[seat];
	if (name != _nameText[seat] || !std::equal(shades, shades + CoopPlayerColours::SHADES, _nameShades[seat]))
	{
		_nameText[seat] = name;
		std::copy(shades, shades + CoopPlayerColours::SHADES, _nameShades[seat]);
		text->setPlayerShades(shades);
		text->setText(name);
		text->draw();
	}
	*width = text->getTextWidth();
	*height = text->getTextHeight();
}

/**
 * Copies a seat's name onto this surface with its top-left at (x, y), each pixel inside @a clip.
 */
void CoopGeoCursorLayer::drawName(int seat, int x, int y, const SDL_Rect &clip, CoopGeoCursor::Drawn &drawn)
{
	if (_nameText[seat].empty())
		return;
	CoopPlayerText *text = _names[seat];
	const int w = std::min(text->getTextWidth(), text->getWidth());
	const int h = std::min(text->getTextHeight(), text->getHeight());
	for (int j = 0; j < h; ++j)
	{
		for (int i = 0; i < w; ++i)
		{
			const Uint8 value = text->getPixel(i, j);
			if (value != 0)
				put(x + i, y + j, value, clip, drawn.nameColours);
		}
	}
	drawn.name = _nameText[seat];
	drawn.nameX = x;
	drawn.nameY = y;
	drawn.nameW = text->getTextWidth();
	drawn.nameH = text->getTextHeight();
}

/**
 * Draws a partner's point over the planet on this machine's visible side: the circle around it on the planet (shade
 * 1), the point (shade 0) and the name at the spot + (5, -4), all inside the globe area.
 */
void CoopGeoCursorLayer::drawPoint(int seat, const CoopGeoCursor::Snapshot &cursor, const Uint8 shades[CoopPlayerColours::SHADES], CoopGeoCursor::Drawn &drawn)
{
	const SDL_Rect clip = globeRect();
	Sint16 sx, sy;
	_globe->polarToCart(cursor.lon, cursor.lat, &sx, &sy);
	const int x = clip.x + sx, y = clip.y + sy;
	drawn.kind = CoopGeoCursor::Drawn::DRAWN_POINT;
	drawn.x = x;
	drawn.y = y;
	drawn.circleNm = _circleNm;
	drawn.circlePixels = _globe->drawColourCircle(this, cursor.lon, cursor.lat, Nautical(_circleNm), CIRCLE_SEGMENTS, shades[1]);
	if (drawn.circlePixels > 0)
		drawn.circleColours.set(shades[1]);
	put(x, y - 1, shades[0], clip, drawn.pointColours);
	put(x - 1, y, shades[0], clip, drawn.pointColours);
	put(x + 1, y, shades[0], clip, drawn.pointColours);
	put(x, y + 1, shades[0], clip, drawn.pointColours);
	int w, h;
	prepareName(seat, connectionTCP::seatName(seat), shades, &w, &h);
	drawName(seat, x + POINT_NAME_DX, y + POINT_NAME_DY, clip, drawn);
}

/**
 * Draws a partner's point that is on the far side of the planet: a filled triangle in the space beside the globe that
 * points at the globe's centre, along the line from the centre toward the point's projection (straight up when the
 * projection is the centre). Its tip is FAR_GAP outside the globe's edge, it is FAR_LENGTH long and twice
 * FAR_HALF_WIDTH wide at its base, filled in shade 0 with the base edge in shade 2. The name sits FAR_NAME_GAP beyond
 * the base, beside the arrow when the direction is mostly sideways and above or below it otherwise. Where that is not
 * inside the globe area it sits FAR_NAME_GAP past the tip on the globe's side instead, so it never covers the arrow.
 * An arrow that is not wholly inside the globe area keeps its name centred FAR_NAME_INSIDE inside the globe's edge.
 */
void CoopGeoCursorLayer::drawFarSide(int seat, const CoopGeoCursor::Snapshot &cursor, const Uint8 shades[CoopPlayerColours::SHADES], CoopGeoCursor::Drawn &drawn)
{
	const SDL_Rect clip = globeRect();
	Sint16 cenX, cenY;
	double radius, lon, lat;
	_globe->getView(&cenX, &cenY, &radius, &lon, &lat);
	double px, py;
	_globe->polarToCart(cursor.lon, cursor.lat, &px, &py);
	const double cx = clip.x + cenX, cy = clip.y + cenY;
	double ux = px - cenX, uy = py - cenY;
	const double length = std::sqrt(ux * ux + uy * uy);
	if (length > 1e-9)
	{
		ux /= length;
		uy /= length;
	}
	else
	{
		ux = 0.0;
		uy = -1.0;
	}
	const double tipX = cx + (radius + FAR_GAP) * ux, tipY = cy + (radius + FAR_GAP) * uy;
	const double baseX = cx + (radius + FAR_GAP + FAR_LENGTH) * ux, baseY = cy + (radius + FAR_GAP + FAR_LENGTH) * uy;
	const double ax = baseX - FAR_HALF_WIDTH * uy, ay = baseY + FAR_HALF_WIDTH * ux;
	const double bx = baseX + FAR_HALF_WIDTH * uy, by = baseY - FAR_HALF_WIDTH * ux;
	drawn.kind = CoopGeoCursor::Drawn::DRAWN_FAR_SIDE;
	drawn.tipX = tipX;
	drawn.tipY = tipY;
	drawn.baseAX = ax;
	drawn.baseAY = ay;
	drawn.baseBX = bx;
	drawn.baseBY = by;
	drawn.x = roundToPixel(tipX);
	drawn.y = roundToPixel(tipY);
	drawn.direction = std::atan2(uy, ux) * 180.0 / M_PI;

	// every pixel on the triangle's side of all three edges
	auto edge = [](double x0, double y0, double x1, double y1, double qx, double qy)
	{
		return (x1 - x0) * (qy - y0) - (y1 - y0) * (qx - x0);
	};
	const int minX = (int)std::floor(std::min({ tipX, ax, bx })), maxX = (int)std::ceil(std::max({ tipX, ax, bx }));
	const int minY = (int)std::floor(std::min({ tipY, ay, by })), maxY = (int)std::ceil(std::max({ tipY, ay, by }));
	for (int y = minY; y <= maxY; ++y)
	{
		for (int x = minX; x <= maxX; ++x)
		{
			const double e0 = edge(tipX, tipY, ax, ay, x, y), e1 = edge(ax, ay, bx, by, x, y), e2 = edge(bx, by, tipX, tipY, x, y);
			if ((e0 >= 0 && e1 >= 0 && e2 >= 0) || (e0 <= 0 && e1 <= 0 && e2 <= 0))
				put(x, y, shades[0], clip, drawn.arrowColours);
		}
	}
	line(ax, ay, bx, by, shades[2], clip, drawn.rimColours);

	int w, h;
	prepareName(seat, connectionTCP::seatName(seat), shades, &w, &h);
	const bool sideways = std::fabs(ux) >= std::fabs(uy);
	// the name's near end (sideways) or near edge at `dist` from the centre on the arrow's line, on the side away from
	// the centre (outward) or toward it, centred on the line
	auto place = [&](double dist, bool outward, int *nx, int *ny)
	{
		const double lx = cx + dist * ux, ly = cy + dist * uy;
		double tx, ty;
		if (sideways)
		{
			tx = (ux > 0) == outward ? lx : lx - w;
			ty = ly - h / 2.0;
		}
		else
		{
			tx = lx - w / 2.0;
			ty = (uy > 0) == outward ? ly : ly - h;
		}
		*nx = roundToPixel(tx);
		*ny = roundToPixel(ty);
	};
	int nx, ny;
	place(radius + FAR_GAP + FAR_LENGTH + FAR_NAME_GAP, true, &nx, &ny);
	if (nx < clip.x || ny < clip.y || nx + w > clip.x + clip.w || ny + h > clip.y + clip.h)
	{
		const bool arrowInside = std::min({ tipX, ax, bx }) >= clip.x && std::max({ tipX, ax, bx }) <= clip.x + clip.w
			&& std::min({ tipY, ay, by }) >= clip.y && std::max({ tipY, ay, by }) <= clip.y + clip.h;
		if (arrowInside)
		{
			place(radius + FAR_GAP - FAR_NAME_GAP, false, &nx, &ny);
		}
		else
		{
			nx = roundToPixel(cx + (radius - FAR_NAME_INSIDE) * ux - w / 2.0);
			ny = roundToPixel(cy + (radius - FAR_NAME_INSIDE) * uy - h / 2.0);
		}
	}
	drawName(seat, nx, ny, clip, drawn);
}

/**
 * Draws a partner's cursor off the planet: the game's cursor arrow in shades 0 to 3 with its top-left at the partner's
 * place in the same region on this machine (the side panel, else the globe area), and the name at its top-left
 * + (10, 4).
 */
void CoopGeoCursorLayer::drawOffPlanet(int seat, const CoopGeoCursor::Snapshot &cursor, const Uint8 shades[CoopPlayerColours::SHADES], CoopGeoCursor::Drawn &drawn)
{
	SDL_Rect clip;
	clip.x = 0;
	clip.y = 0;
	clip.w = (Uint16)getWidth();
	clip.h = (Uint16)getHeight();
	const Surface *area = cursor.region == CoopGeoCursor::REGION_PANEL ? _panel : _globe;
	const int x = area->getX() - getX() + roundToPixel(cursor.fx * area->getWidth());
	const int y = area->getY() - getY() + roundToPixel(cursor.fy * area->getHeight());
	drawn.kind = CoopGeoCursor::Drawn::DRAWN_OFF_PLANET;
	drawn.x = x;
	drawn.y = y;
	// Cursor::draw's arrow on its 9 x 13 surface: four nested outlines, one shade darker each, then one pixel
	int x1 = 0, y1 = 0, x2 = 8, y2 = 12;
	for (int i = 0; i < 4; ++i)
	{
		line(x + x1, y + y1, x + x1, y + y2, shades[i], clip, drawn.arrowColours);
		line(x + x1, y + y1, x + x2, y + 8, shades[i], clip, drawn.arrowColours);
		x1++;
		y1 += 2;
		y2--;
		x2--;
	}
	put(x + 4, y + 8, shades[3], clip, drawn.arrowColours);
	int w, h;
	prepareName(seat, connectionTCP::seatName(seat), shades, &w, &h);
	drawName(seat, x + ARROW_NAME_DX, y + ARROW_NAME_DY, clip, drawn);
}

/**
 * Draws every partner seat whose cursor is on a globe screen, from the globe's view now, and keeps what was drawn for
 * each partner seat (CoopGeoCursor::setDrawn). Nothing for this machine's own seat, nothing outside a live Shared or
 * Separate session, nothing while this player hides the other players' cursors (Options::coopShowPartnerCursors off).
 */
void CoopGeoCursorLayer::draw()
{
	_redraw = false;
	const int local = connectionTCP::localSeat();
	const bool show = CoopPlayerColours::sessionLive() && sharedSession() && Options::coopShowPartnerCursors;
	CoopGeoCursor::Snapshot cursors[CoopPlayerColours::SEATS];
	bool on[CoopPlayerColours::SEATS] = {};
	bool any = false;
	for (int seat = 0; seat < CoopPlayerColours::SEATS; ++seat)
	{
		on[seat] = show && seat != local && CoopGeoCursor::partnerOn(seat, cursors[seat]);
		any = any || on[seat];
	}
	if (any || _anyDrawn)
	{
		clear();
	}
	_anyDrawn = false;
	lock();
	for (int seat = 0; seat < CoopPlayerColours::SEATS; ++seat)
	{
		if (seat == local)
			continue;
		CoopGeoCursor::Drawn drawn;
		Uint8 shades[CoopPlayerColours::SHADES];
		if (on[seat] && _state->getPlayerShades(seat, shades))
		{
			drawn.screen = cursors[seat].screen;
			if (!cursors[seat].planet)
				drawOffPlanet(seat, cursors[seat], shades, drawn);
			else if (_globe->pointBack(cursors[seat].lon, cursors[seat].lat))
				drawFarSide(seat, cursors[seat], shades, drawn);
			else
				drawPoint(seat, cursors[seat], shades, drawn);
		}
		_anyDrawn = _anyDrawn || drawn.kind != CoopGeoCursor::Drawn::DRAWN_NONE;
		CoopGeoCursor::setDrawn(seat, drawn);
	}
	unlock();
}

/**
 * Redraws the partners' cursors every frame, from the globe's view of this frame, then blits them when there are any.
 * @param surface The surface to blit onto.
 */
void CoopGeoCursorLayer::blit(SDL_Surface *surface)
{
	draw();
	if (_anyDrawn)
	{
		Surface::blit(surface);
	}
}

}
