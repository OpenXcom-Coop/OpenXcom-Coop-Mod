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
#include "../Interface/Text.h"
#include "CoopPlayerColours.h"

namespace OpenXcom
{

/**
 * A text drawn in a co-op player's colour, such as a partner's name or mark: each glyph pixel of font value v (1 to 5)
 * in the colour's shade v - 1, normal contrast, no outline. The glyphs are recoloured every time the text redraws, so
 * a two-tone colour works too. Without a player's colour it draws as a plain Text.
 */
class CoopPlayerText : public Text
{
private:
	Uint8 _shades[CoopPlayerColours::SHADES];
	bool _shaded;
public:
	/// Creates a text in its own colour.
	CoopPlayerText(int width, int height, int x = 0, int y = 0);
	/// Draws the text in a player's colour from now on.
	void setPlayerShades(const Uint8 shades[CoopPlayerColours::SHADES]);
	/// Draws the text in its own colour again.
	void clearPlayerShades();
	/// Draws the text, in the player's colour if it has one.
	void draw() override;
};

}
