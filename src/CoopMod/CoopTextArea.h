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
#include <cstddef>
#include <string>
#include <vector>
#include <json/json.h>
#include "../Engine/InteractiveSurface.h"
#include "../Engine/Unicode.h"

namespace OpenXcom
{

class Font;
class Game;
class Language;
class Surface;
class Timer;

/**
 * coop: a text box for longer text, such as a bug report.
 *
 * Unlike TextEdit it holds several lines: the text wraps at word boundaries with the font's own character
 * widths (a word longer than the box breaks between letters), Enter adds a line break, and the box scrolls to
 * keep the caret in view. A one-line box (for a short field such as a contact name) does not wrap; it scrolls
 * sideways and ignores Enter.
 *
 * Focus is never modal: the screen that holds the box decides which box has the keyboard (a click on a box
 * focuses it; the screen moves focus with Tab and unfocuses the others). Escape is left to the screen. While
 * any box is focused the keyboard repeats held keys; the previous repeat setting comes back when the last box
 * loses focus.
 *
 * Text goes in and out as UTF-8. Characters TextEdit refuses (control characters) and characters outside the
 * Basic Multilingual Plane are skipped. Ctrl+V (Cmd+V on a Mac) pastes clipboard text: tabs become spaces,
 * carriage returns are dropped, and line breaks are kept in a multi-line box and dropped in a one-line box.
 */
class CoopTextArea : public InteractiveSurface
{
public:
	/// Creates a text box. A one-line box does not wrap and ignores Enter.
	CoopTextArea(int width, int height, int x = 0, int y = 0, bool multiLine = true);
	/// Cleans up the text box; a focused box gives back the key repeat setting.
	~CoopTextArea();

	/// Takes the fonts; the box draws with the small font unless setBig() is called.
	void initText(Font *big, Font *small, Language *lang) override;
	/// Draws with the big font.
	void setBig();
	/// Draws with the small font.
	void setSmall();
	/// Sets the text color (the font's palette shift, as Text uses it).
	void setColor(Uint8 color) override;
	/// Gets the text color.
	Uint8 getColor() const;
	/// Sets the color of the frame and of the scroll marks (0 = the text color).
	void setBorderColor(Uint8 color) override;
	/// Sets the high contrast setting (as Text uses it in battle).
	void setHighContrast(bool contrast) override;
	/// Sets the palette of the box and its drawing canvas.
	void setPalette(const SDL_Color *colors, int firstcolor = 0, int ncolors = 256) override;

	/// Sets the text (UTF-8). Skipped characters are dropped and the text is cut to the maximum length;
	/// the caret goes to the end.
	void setText(const std::string &text);
	/// Gets the text as UTF-8.
	std::string getText() const;
	/// Gets the length of the text in code points.
	size_t getLength() const;
	/// Sets the maximum length in code points (0 = no limit). A longer text is cut.
	void setMaxLength(size_t codePoints);
	/// Gets the maximum length in code points (0 = no limit).
	size_t getMaxLength() const;
	/// Is this a multi-line box?
	bool isMultiLine() const;
	/// Calls the handler after every change of the text made by the player (typing, deleting, pasting).
	void onChange(ActionHandler handler);
	/// A read-only box ignores typing, deleting and pasting; the caret still moves.
	void setReadOnly(bool readOnly);
	/// Is the box read-only?
	bool isReadOnly() const;

	/// Gives or takes the keyboard. The box is never modal, so `modal` is ignored.
	void setFocus(bool focus, bool modal = false) override;
	/// Gets the caret position, in code points from the start of the text.
	size_t getCaret() const;
	/// Moves the caret (clamped to the text) and scrolls it into view.
	void setCaret(size_t caret);

	/// Gets the number of display lines (wrapped lines plus line breaks); a one-line box has one.
	int getLineCount() const;
	/// Gets the index of the first code point of a display line.
	size_t getLineStart(int line) const;
	/// Gets the first display line in view.
	int getFirstLine() const;
	/// Gets how many display lines the box shows at once.
	int getVisibleLines() const;
	/// Gets the height of a display line in pixels.
	int getLineHeight() const;
	/// Gets the area the text is drawn in, relative to the box: left, top, width, height.
	SDL_Rect getTextRect() const;
	/// Gets how far a one-line box is scrolled sideways, in pixels.
	int getScrollX() const;
	/// Is there text above the lines in view?
	bool hasTextAbove() const;
	/// Is there text below the lines in view?
	bool hasTextBelow() const;
	/// Gets the font the box draws with.
	Font *getFont() const;

	/// Keeps the caret blinking.
	void think() override;
	/// Toggles the caret.
	void blink();
	/// Draws the frame, the text in view, the caret and the scroll marks.
	void draw() override;
	/// A left click places the caret and focuses the box; the wheel scrolls.
	void mousePress(Action *action, State *state) override;
	/// Typing, the caret keys, Backspace, Delete, Enter and Ctrl+V.
	void keyboardPress(Action *action, State *state) override;

private:
	Font *_big, *_small, *_font;
	Surface *_canvas;
	Timer *_timer;
	UString _value;
	std::vector<size_t> _lineStarts;
	size_t _caret, _maxLength;
	int _firstLine, _scrollX, _goalX;
	Uint8 _color, _borderColor;
	bool _multiLine, _blink, _contrast, _readOnly;
	ActionHandler _change;

	/// Can this character go in the box?
	bool isAccepted(UCode c) const;
	/// Gets the width of one character in pixels.
	int charWidth(UCode c) const;
	/// Recomputes the display lines after the text or the font changed.
	void layout();
	/// Gets the display line the caret position is on.
	int lineOf(size_t pos) const;
	/// Gets the last caret position on a display line.
	size_t lineEnd(int line) const;
	/// Gets the x of a caret position, from the start of its display line.
	int xOf(size_t pos) const;
	/// Gets the caret position on a display line that is nearest to an x.
	size_t nearestOnLine(int line, double x) const;
	/// Scrolls the view so the caret is in it.
	void followCaret();
	/// Keeps the first line in view inside the text.
	void clampView();
	/// Inserts characters at the caret, up to the maximum length; true if any went in.
	bool insert(const UString &chars);
	/// Pastes the clipboard's text at the caret; true if any went in.
	bool paste();
	/// Moves the caret up or down by display lines, keeping the column it started from.
	void moveLines(int delta);
};

namespace CoopTextAreaTest
{
/// Test hooks: textarea_open (a screen with one multi-line and one one-line box), textarea_state, textarea_set,
/// textarea_close. Answers false for any other command.
bool executeTestCommand(Game *game, const std::string &cmd, const Json::Value &req, Json::Value &resp);
}

}
