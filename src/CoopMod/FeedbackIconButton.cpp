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
#include "FeedbackIconButton.h"

namespace OpenXcom
{

namespace
{

// The icons, one string per row, 'X' = an icon pixel.
const char *const BUG_ICON[FeedbackIconButton::ICON_SIZE] = {
	"..X...X..",
	"...X.X...",
	"..XXXXX..",
	"X.X.X.X.X",
	".XXX.XXX.",
	"X.XX.XX.X",
	".XXX.XXX.",
	"X.XXXXX.X",
	"...XXX...",
};

const char *const LIGHTBULB_ICON[FeedbackIconButton::ICON_SIZE] = {
	"...XXX...",
	"..X...X..",
	".X..X..X.",
	".X.X.X.X.",
	".X..X..X.",
	"..X.X.X..",
	"...XXX...",
	"...XXX...",
	"....X....",
};

} // namespace

FeedbackIconButton::FeedbackIconButton(CoopFeedback::Kind kind, int width, int height, int x, int y)
	: TextButton(width, height, x, y), _kind(kind), _labelColor(0), _iconColor(0), _contrast(false), _drawnPressed(false)
{
}

void FeedbackIconButton::setColor(Uint8 color)
{
	TextButton::setColor(color);
	_labelColor = color;
}

void FeedbackIconButton::setSecondaryColor(Uint8 color)
{
	setTextColor(color);
	_labelColor = color;
}

void FeedbackIconButton::setHighContrast(bool contrast)
{
	TextButton::setHighContrast(contrast);
	_contrast = contrast;
}

const char *FeedbackIconButton::getIconName() const
{
	return _kind == CoopFeedback::Kind::Feature ? "lightbulb" : "bug";
}

/**
 * Draws the button as a TextButton does, then the icon. The icon's colour is the one the label's main strokes get
 * (Text::draw: the label's colour plus one shade step, three steps in high contrast), and while the button is pressed
 * the one they get inverted (Text inverts its font palette around index 3, which moves that colour four indices up).
 */
void FeedbackIconButton::draw()
{
	TextButton::draw();
	_drawnPressed = isButtonPressed();
	const int step = _contrast ? 3 : 1;
	_iconColor = (Uint8)(_labelColor + step + (_drawnPressed ? 4 : 0));
	const char *const *icon = _kind == CoopFeedback::Kind::Feature ? LIGHTBULB_ICON : BUG_ICON;
	const int x0 = getIconX(), y0 = getIconY();
	for (int row = 0; row < ICON_SIZE; ++row)
	{
		for (int col = 0; col < ICON_SIZE; ++col)
		{
			if (icon[row][col] == 'X')
			{
				setPixel(x0 + col, y0 + row, _iconColor);
			}
		}
	}
}

}
