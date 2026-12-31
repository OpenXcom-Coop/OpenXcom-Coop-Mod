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
#include <SDL.h>

namespace OpenXcom
{

class Game;
class Mod;

/**
 * Each co-op player's colour, one per seat (connectionTCP::localSeat(): the host is seat 0), and the player's own
 * mouse cursor drawn in it while a partner is connected.
 *
 * A colour is a palette position on each standard palette. It has five shades, 0 (lightest) to 4: a run is the
 * position and the four after it (a shade past 255 is 255), a two-tone colour is the position for shades 0 and 1 and
 * the next position for shades 2 to 4. The cursor draws its four outlines in shades 0 to 3; a player's name or mark
 * (CoopPlayerText) draws its glyphs in shades 0 to 4.
 */
namespace CoopPlayerColours
{

/// Seats with a colour.
const int SEATS = 4;
/// Shades of a colour.
const int SHADES = 5;

/// Gets shades 0 to 4 of a seat's colour on a standard palette. False when the seat or the palette has none.
bool seatShades(int seat, const std::string &palette, Uint8 shades[SHADES]);
/// Gets each seat's shades on a screen's palette: the table's own for a standard palette with a colour, else per
/// shade the position of @a colors (position 0 excluded) nearest to that shade on @a standardPalette.
void playerShades(const Mod *mod, const std::string &palette, const SDL_Color *colors, const std::string &standardPalette,
	Uint8 shades[SEATS][SHADES]);
/// Gets the shades that draw a text in a seat's colour with a dark outline, as the base screens draw their own texts:
/// the clear stroke, then darker and darker. On a palette that is not the base screens' the nearest colours.
void outlinedShades(const Mod *mod, const SDL_Color *colors, int seat, Uint8 shades[SHADES]);
/// True while this machine has a partner connected: the host has an attached client, a client is connected to its host.
bool sessionLive();
/// Draws the game's cursor for the screen being shown: its own colour run, or this player's shades while a session
/// is live. Kept, so a session that starts or ends later changes the cursor without a screen change.
void setOwnCursor(Game *game, Uint8 color, const Uint8 shades[SEATS][SHADES]);
/// The shades the cursor was last given, for a screen that sets no palette of its own.
void getOwnCursorShades(Uint8 shades[SEATS][SHADES]);
/// Redraws the cursor when a session starts or ends or this player's seat changes. Called every frame.
void think(Game *game);

}

}
