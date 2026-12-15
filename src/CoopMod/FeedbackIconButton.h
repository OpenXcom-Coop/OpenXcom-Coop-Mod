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
#include "../Interface/TextButton.h"
#include "CoopFeedback.h"

namespace OpenXcom
{

/**
 * coop: a text button with a small icon at its left edge, for the pause menu's REPORT BUG (a bug) and REQUEST FEATURE
 * (a lightbulb). The label stays centred as on any TextButton. The 9x9 icon sits ICON_LEFT pixels in from the left
 * edge, vertically centred, drawn in the label's main colour; while the button is pressed the base inverts the button
 * and the icon takes the label's inverted colour. Not for use in a button group.
 */
class FeedbackIconButton : public TextButton
{
public:
	/// The icon's width and height in pixels.
	static const int ICON_SIZE = 9;
	/// Pixels between the button's left edge and the icon.
	static const int ICON_LEFT = 4;
	/// Creates a button showing the icon of @a kind.
	FeedbackIconButton(CoopFeedback::Kind kind, int width, int height, int x = 0, int y = 0);
	/// Sets the button's colour; the label takes it too.
	void setColor(Uint8 color) override;
	/// Sets the label's colour.
	void setSecondaryColor(Uint8 color) override;
	/// Sets the high contrast setting of the button and its label.
	void setHighContrast(bool contrast) override;
	/// Draws the button, then the icon over it.
	void draw() override;
	/// "bug" or "lightbulb".
	const char *getIconName() const;
	/// The icon's top-left corner, relative to the button.
	int getIconX() const { return ICON_LEFT; }
	int getIconY() const { return (getHeight() - ICON_SIZE) / 2; }
	/// The palette index the icon was drawn in last.
	Uint8 getIconColor() const { return _iconColor; }
	/// True when the last draw showed the button pressed.
	bool wasDrawnPressed() const { return _drawnPressed; }
private:
	CoopFeedback::Kind _kind;
	Uint8 _labelColor, _iconColor;
	bool _contrast, _drawnPressed;
};

}
