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
#include "CoopPlayerColours.h"
#include <algorithm>
#include <climits>
#include "connectionTCP.h"
#include "../Engine/Game.h"
#include "../Engine/Palette.h"
#include "../Interface/Cursor.h"
#include "../Mod/Mod.h"

namespace OpenXcom
{

namespace CoopPlayerColours
{

namespace
{

/// A seat's colour on one palette.
struct Colour
{
	int position;
	bool twoTone;
};

/// Every seat's colour on one standard palette, seats 0 to 3: green, blue, red, yellow.
struct PaletteColours
{
	const char *palette;
	Colour seats[SEATS];
};

const PaletteColours TABLE[] =
{
	{ "PAL_GEOSCAPE",    { { 7, true },    { 245, false }, { 13, true },   { 252, false } } },
	{ "PAL_BASESCAPE",   { { 48, false },  { 128, false }, { 32, false },  { 252, false } } },
	{ "PAL_BATTLESCAPE", { { 48, false },  { 208, false }, { 32, false },  { 144, false } } },
	// the Graphs and Ufopaedia colours are the runs nearest to the base screen colours,
	// the battle Ufopaedia colours the runs nearest to the battle colours
	{ "PAL_GRAPHS",      { { 254, true },  { 88, true },   { 112, true },  { 253, true } } },
	{ "PAL_UFOPAEDIA",   { { 66, false },  { 132, false }, { 184, false }, { 253, true } } },
	{ "PAL_BATTLEPEDIA", { { 48, false },  { 208, false }, { 32, false },  { 144, false } } },
};

/// Every seat's outlined text on the base screens' palette: in the green, blue and red runs three positions from shade
/// to shade (as Text::setHighContrast); the yellow run is too short for that, so its dark shades come from other runs.
const Uint8 OUTLINED[SEATS][SHADES] =
{
	{ 51, 54, 57, 60, 63 },
	{ 131, 134, 137, 140, 143 },
	{ 35, 38, 41, 44, 47 },
	{ 252, 254, 216, 167, 95 },
};

/// Gets the position (0 excluded) of the color of a palette that is nearest to a color; @a same when that one is equal.
Uint8 nearest(const SDL_Color *colors, const SDL_Color &target, Uint8 same)
{
	int best = same, bestDistance = INT_MAX;
	for (int i = 0; i < 256 && bestDistance > 0; ++i)
	{
		const int position = i == 0 ? same : i;
		const int dr = colors[position].r - target.r, dg = colors[position].g - target.g, db = colors[position].b - target.b;
		const int distance = dr * dr + dg * dg + db * db;
		if (distance < bestDistance)
		{
			best = position;
			bestDistance = distance;
		}
	}
	return (Uint8)best;
}

/// What the cursor was last given: the screen's own colour and each seat's shades on the screen's palette.
Uint8 g_color = 0;
Uint8 g_shades[SEATS][SHADES];
bool g_set = false;
/// The session and seat the cursor was last drawn for.
bool g_drawnLive = false;
int g_drawnSeat = -1;

/// Draws the cursor in the screen's own colour run, or in this player's shades while a session is live.
void draw(Cursor *cursor)
{
	g_drawnLive = sessionLive();
	g_drawnSeat = connectionTCP::localSeat();
	cursor->setColor(g_color);
	if (g_drawnLive && g_drawnSeat >= 0 && g_drawnSeat < SEATS)
	{
		cursor->setShades(g_shades[g_drawnSeat]);
	}
	cursor->draw();
}

}

/**
 * Gets the shades of a seat's colour on a standard palette.
 * @param seat The seat.
 * @param palette Name of the standard palette.
 * @param shades Shades 0 (lightest) to 4.
 * @return False when the seat or the palette has no colour.
 */
bool seatShades(int seat, const std::string &palette, Uint8 shades[SHADES])
{
	if (seat < 0 || seat >= SEATS)
	{
		return false;
	}
	for (const auto &entry : TABLE)
	{
		if (palette == entry.palette)
		{
			const Colour &c = entry.seats[seat];
			for (int k = 0; k < SHADES; ++k)
			{
				shades[k] = (Uint8)std::min(255, c.twoTone ? c.position + (k >= 2 ? 1 : 0) : c.position + k);
			}
			return true;
		}
	}
	return false;
}

/**
 * Gets each seat's shades on a screen's palette.
 * @param mod The mod, for the standard palettes.
 * @param palette Name of the screen's standard palette; empty for an image's own palette.
 * @param colors The screen's palette.
 * @param standardPalette The standard palette whose cursor colour the screen uses.
 * @param shades The five shades per seat.
 */
void playerShades(const Mod *mod, const std::string &palette, const SDL_Color *colors, const std::string &standardPalette,
	Uint8 shades[SEATS][SHADES])
{
	const Palette *standard = mod->getPalette(standardPalette, false);
	for (int seat = 0; seat < SEATS; ++seat)
	{
		if (seatShades(seat, palette, shades[seat]))
		{
			continue;
		}
		// a palette without a colour of its own: per shade, its nearest colour to that shade on the standard palette
		Uint8 reference[SHADES];
		if (!seatShades(seat, standardPalette, reference))
		{
			seatShades(seat, "PAL_BATTLESCAPE", reference);
		}
		for (int k = 0; k < SHADES; ++k)
		{
			if (!standard)
			{
				shades[seat][k] = reference[k];
				continue;
			}
			const SDL_Color *target = standard->getColors(reference[k]);
			int best = 1, bestDistance = INT_MAX;
			for (int i = 1; i < 256; ++i)
			{
				const int dr = colors[i].r - target->r, dg = colors[i].g - target->g, db = colors[i].b - target->b;
				const int distance = dr * dr + dg * dg + db * db;
				if (distance < bestDistance)
				{
					best = i;
					bestDistance = distance;
				}
			}
			shades[seat][k] = (Uint8)best;
		}
	}
}

/**
 * Gets the shades that draw a text in a seat's colour with a dark outline.
 * @param mod The mod, for the base screens' palette.
 * @param colors The screen's palette.
 * @param seat The seat, 0 to SEATS - 1.
 * @param shades The shades of the stroke, then of the outline.
 */
void outlinedShades(const Mod *mod, const SDL_Color *colors, int seat, Uint8 shades[SHADES])
{
	const Palette *standard = mod->getPalette("PAL_BASESCAPE", false);
	for (int k = 0; k < SHADES; ++k)
	{
		const Uint8 position = OUTLINED[seat][k];
		shades[k] = standard ? nearest(colors, *standard->getColors(position), position) : position;
	}
}

/**
 * True while this machine has a partner connected: the host has an attached client, a client is connected to its
 * host. From the lobby on, in every co-op mode.
 */
bool sessionLive()
{
	if (connectionTCP::session.role == CoopRole::Host)
	{
		return connectionTCP::session.clientInLobby;
	}
	if (connectionTCP::session.role == CoopRole::Client)
	{
		return connectionTCP::getCoopStatic();
	}
	return false;
}

/**
 * Draws the game's cursor for the screen being shown.
 * @param game The game.
 * @param color The screen's own cursor colour: the cursor draws it and the next three positions outside a session.
 * @param shades The five shades per seat on the screen's palette; the cursor draws the first four.
 */
void setOwnCursor(Game *game, Uint8 color, const Uint8 shades[SEATS][SHADES])
{
	g_color = color;
	for (int seat = 0; seat < SEATS; ++seat)
	{
		std::copy(shades[seat], shades[seat] + SHADES, g_shades[seat]);
	}
	g_set = true;
	draw(game->getCursor());
}

/**
 * Gets the shades the cursor was last given (the geoscape's before any screen set them).
 * @param shades The five shades per seat.
 */
void getOwnCursorShades(Uint8 shades[SEATS][SHADES])
{
	for (int seat = 0; seat < SEATS; ++seat)
	{
		if (g_set)
		{
			std::copy(g_shades[seat], g_shades[seat] + SHADES, shades[seat]);
		}
		else
		{
			seatShades(seat, "PAL_GEOSCAPE", shades[seat]);
		}
	}
}

/**
 * Redraws the cursor when a session starts or ends (the host's partner joins or leaves, a client connects or drops)
 * or this player's seat changes, so the screen being shown need not change first.
 * @param game The game.
 */
void think(Game *game)
{
	if (!g_set)
	{
		return;
	}
	const bool live = sessionLive();
	if (live != g_drawnLive || (live && connectionTCP::localSeat() != g_drawnSeat))
	{
		draw(game->getCursor());
	}
}

}

}
