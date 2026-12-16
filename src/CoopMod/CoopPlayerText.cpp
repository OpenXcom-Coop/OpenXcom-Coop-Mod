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
#include "CoopPlayerText.h"
#include <algorithm>

namespace OpenXcom
{

/**
 * Creates a text in its own colour.
 * @param width Width in pixels.
 * @param height Height in pixels.
 * @param x X position in pixels.
 * @param y Y position in pixels.
 */
CoopPlayerText::CoopPlayerText(int width, int height, int x, int y) : Text(width, height, x, y), _shades{}, _shaded(false)
{
}

/**
 * Draws the text in a player's colour from now on. The text itself is drawn in colour 0 with normal contrast, so a
 * glyph pixel holds its font value, and draw() turns that value into the shade.
 * @param shades The player's colour on the screen's palette, shades 0 (lightest) to 4.
 */
void CoopPlayerText::setPlayerShades(const Uint8 shades[CoopPlayerColours::SHADES])
{
	if (_shaded && std::equal(shades, shades + CoopPlayerColours::SHADES, _shades))
	{
		return;
	}
	std::copy(shades, shades + CoopPlayerColours::SHADES, _shades);
	_shaded = true;
	Text::setColor(0);
	Text::setHighContrast(false);
}

/**
 * Draws the text in its own colour again: the next setColor() decides it.
 */
void CoopPlayerText::clearPlayerShades()
{
	if (_shaded)
	{
		_shaded = false;
		_redraw = true;
	}
}

/**
 * Draws the text; in a player's colour, each glyph pixel of font value v in shade v - 1.
 */
void CoopPlayerText::draw()
{
	Text::draw();
	if (!_shaded)
	{
		return;
	}
	lock();
	for (int y = 0; y < getHeight(); ++y)
	{
		for (int x = 0; x < getWidth(); ++x)
		{
			const Uint8 value = getPixel(x, y);
			if (value != 0)
			{
				setPixel(x, y, _shades[std::min<int>(value, CoopPlayerColours::SHADES) - 1]);
			}
		}
	}
	unlock();
}

}
