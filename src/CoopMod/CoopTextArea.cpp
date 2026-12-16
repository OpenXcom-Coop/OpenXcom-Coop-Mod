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
#include "CoopTextArea.h"
#include <algorithm>
#include <cmath>
#include <set>
#include <typeinfo>
#include "../Engine/Action.h"
#include "../Engine/Font.h"
#include "../Engine/Game.h"
#include "../Engine/Screen.h"
#include "../Engine/ShaderDraw.h"
#include "../Engine/ShaderMove.h"
#include "../Engine/State.h"
#include "../Engine/Surface.h"
#include "../Engine/Timer.h"
#include "../Interface/Window.h"
#include "clipboard/Clipboard.h"

namespace OpenXcom
{

namespace
{

/// Space between the frame and the text, in pixels (the frame plus one blank column or row).
const int PAD = 2;
/// Room right of the text of a multi-line box for the marks that say there is more text above or below.
const int MARK_ROOM = 7;
/// Display lines one step of the mouse wheel scrolls.
const int WHEEL_LINES = 3;
/// Caret blink interval in milliseconds.
const Uint32 BLINK_MS = 400;

/// Boxes that have the keyboard right now, and the key repeat setting from before the first of them took it.
int g_focusedBoxes = 0;
int g_savedRepeatDelay = 0;
int g_savedRepeatInterval = 0;

/// Text's glyph colouring: the font's shade indices shifted to the text color.
struct PaletteShift
{
	static inline void func(Uint8& dest, const Uint8& src, int off, int mul, int mid)
	{
		if (src)
		{
			int inverseOffset = mid ? 2 * (mid - src) : 0;
			dest = off + src * mul + inverseOffset;
		}
	}
};

} // namespace

/**
 * Sets up an empty, unfocused text box.
 * @param width Width in pixels, frame included.
 * @param height Height in pixels, frame included.
 * @param x X position in pixels.
 * @param y Y position in pixels.
 * @param multiLine False for a one-line box.
 */
CoopTextArea::CoopTextArea(int width, int height, int x, int y, bool multiLine) : InteractiveSurface(width, height, x, y),
	_big(nullptr), _small(nullptr), _font(nullptr), _canvas(nullptr), _timer(nullptr), _caret(0), _maxLength(0),
	_firstLine(0), _scrollX(0), _goalX(-1), _color(0), _borderColor(0), _multiLine(multiLine), _blink(false),
	_contrast(false), _readOnly(false), _change(0)
{
	_isFocused = false;
	const SDL_Rect r = getTextRect();
	_canvas = new Surface(std::max(1, (int)r.w), std::max(1, (int)r.h), r.x, r.y);
	_timer = new Timer(BLINK_MS);
	_timer->onTimer((SurfaceHandler)&CoopTextArea::blink);
	_lineStarts.push_back(0);
}

/**
 * Deletes the canvas and the timer. A focused box gives the keyboard back first.
 */
CoopTextArea::~CoopTextArea()
{
	if (_isFocused)
	{
		setFocus(false);
	}
	delete _canvas;
	delete _timer;
}

void CoopTextArea::initText(Font *big, Font *small, Language *)
{
	_big = big;
	_small = small;
	_font = small;
	layout();
	followCaret();
	_redraw = true;
}

void CoopTextArea::setBig()
{
	_font = _big;
	layout();
	followCaret();
	_redraw = true;
}

void CoopTextArea::setSmall()
{
	_font = _small;
	layout();
	followCaret();
	_redraw = true;
}

void CoopTextArea::setColor(Uint8 color)
{
	_color = color;
	_redraw = true;
}

Uint8 CoopTextArea::getColor() const
{
	return _color;
}

void CoopTextArea::setBorderColor(Uint8 color)
{
	_borderColor = color;
	_redraw = true;
}

void CoopTextArea::setHighContrast(bool contrast)
{
	_contrast = contrast;
	_redraw = true;
}

void CoopTextArea::setPalette(const SDL_Color *colors, int firstcolor, int ncolors)
{
	Surface::setPalette(colors, firstcolor, ncolors);
	_canvas->setPalette(colors, firstcolor, ncolors);
}

/**
 * Can this character go in the box? The same characters TextEdit takes (no control characters), plus a line
 * break in a multi-line box. Characters outside the Basic Multilingual Plane are refused: the font has none.
 */
bool CoopTextArea::isAccepted(UCode c) const
{
	if (c == '\n')
	{
		return _multiLine;
	}
	return (c >= ' ' && c <= '~') || (c >= 160 && c <= 0xFFFF);
}

int CoopTextArea::charWidth(UCode c) const
{
	return _font ? _font->getCharSize(c).w : 0;
}

void CoopTextArea::setText(const std::string &text)
{
	const UString in = Unicode::convUtf8ToUtf32(text);
	_value.clear();
	for (UCode c : in)
	{
		if (c == '\r')
		{
			continue;
		}
		if (c == '\t')
		{
			c = ' ';
		}
		if (!isAccepted(c))
		{
			continue;
		}
		if (_maxLength != 0 && _value.size() >= _maxLength)
		{
			break;
		}
		_value.push_back(c);
	}
	_caret = _value.size();
	_goalX = -1;
	layout();
	followCaret();
	_redraw = true;
}

std::string CoopTextArea::getText() const
{
	return Unicode::convUtf32ToUtf8(_value);
}

size_t CoopTextArea::getLength() const
{
	return _value.size();
}

void CoopTextArea::setMaxLength(size_t codePoints)
{
	_maxLength = codePoints;
	if (_maxLength != 0 && _value.size() > _maxLength)
	{
		_value.resize(_maxLength);
		_caret = std::min(_caret, _value.size());
		layout();
		followCaret();
		_redraw = true;
	}
}

size_t CoopTextArea::getMaxLength() const
{
	return _maxLength;
}

bool CoopTextArea::isMultiLine() const
{
	return _multiLine;
}

void CoopTextArea::onChange(ActionHandler handler)
{
	_change = handler;
}

void CoopTextArea::setReadOnly(bool readOnly)
{
	_readOnly = readOnly;
}

bool CoopTextArea::isReadOnly() const
{
	return _readOnly;
}

/**
 * Gives or takes the keyboard. The first box to take it turns key repeat on and remembers the setting it
 * found; the last box to let go restores that setting.
 */
void CoopTextArea::setFocus(bool focus, bool)
{
	if (focus == _isFocused)
	{
		return;
	}
	InteractiveSurface::setFocus(focus);
	_redraw = true;
	if (focus)
	{
		if (g_focusedBoxes++ == 0)
		{
			SDL_GetKeyRepeat(&g_savedRepeatDelay, &g_savedRepeatInterval);
		}
		SDL_EnableKeyRepeat(SDL_DEFAULT_REPEAT_DELAY, SDL_DEFAULT_REPEAT_INTERVAL);
		_blink = true;
		_timer->start();
	}
	else
	{
		if (g_focusedBoxes > 0 && --g_focusedBoxes == 0)
		{
			SDL_EnableKeyRepeat(g_savedRepeatDelay, g_savedRepeatInterval);
		}
		_blink = false;
		_timer->stop();
	}
}

size_t CoopTextArea::getCaret() const
{
	return _caret;
}

void CoopTextArea::setCaret(size_t caret)
{
	_caret = std::min(caret, _value.size());
	_goalX = -1;
	followCaret();
	_redraw = true;
}

int CoopTextArea::getLineCount() const
{
	return (int)_lineStarts.size();
}

size_t CoopTextArea::getLineStart(int line) const
{
	if (line < 0 || line >= (int)_lineStarts.size())
	{
		return _value.size();
	}
	return _lineStarts[line];
}

int CoopTextArea::getFirstLine() const
{
	return _firstLine;
}

int CoopTextArea::getVisibleLines() const
{
	if (!_multiLine)
	{
		return 1;
	}
	const int h = getLineHeight();
	return h > 0 ? std::max(1, (int)getTextRect().h / h) : 1;
}

int CoopTextArea::getLineHeight() const
{
	return _font ? _font->getCharSize('\n').h : 0;
}

SDL_Rect CoopTextArea::getTextRect() const
{
	SDL_Rect r;
	r.x = PAD;
	r.y = PAD;
	r.w = (Uint16)std::max(1, getWidth() - PAD - (_multiLine ? MARK_ROOM : PAD));
	r.h = (Uint16)std::max(1, getHeight() - 2 * PAD);
	return r;
}

int CoopTextArea::getScrollX() const
{
	return _scrollX;
}

bool CoopTextArea::hasTextAbove() const
{
	return _multiLine && _firstLine > 0;
}

bool CoopTextArea::hasTextBelow() const
{
	return _multiLine && _firstLine + getVisibleLines() < getLineCount();
}

Font *CoopTextArea::getFont() const
{
	return _font;
}

/**
 * Splits the text into display lines. A line break starts a new line. In a multi-line box a character that
 * would pass the right edge moves its word to the next line, breaking after the last space before it, or before
 * the character when the line has no space to break at. Spaces never start a new line: they stay at the end of
 * the line they follow.
 */
void CoopTextArea::layout()
{
	_lineStarts.assign(1, 0);
	if (!_multiLine || !_font)
	{
		return;
	}
	const int avail = getTextRect().w;
	const size_t npos = (size_t)-1;
	size_t lineStart = 0;
	size_t breakAt = npos;
	int width = 0;
	for (size_t i = 0; i < _value.size(); ++i)
	{
		const UCode c = _value[i];
		if (c == '\n')
		{
			_lineStarts.push_back(i + 1);
			lineStart = i + 1;
			breakAt = npos;
			width = 0;
			continue;
		}
		const int w = charWidth(c);
		if (c == ' ')
		{
			width += w;
			breakAt = i + 1;
			continue;
		}
		while (width + w > avail && i > lineStart)
		{
			const size_t next = (breakAt != npos && breakAt > lineStart && breakAt <= i) ? breakAt : i;
			_lineStarts.push_back(next);
			lineStart = next;
			breakAt = npos;
			width = 0;
			for (size_t j = next; j < i; ++j)
			{
				width += charWidth(_value[j]);
			}
		}
		width += w;
	}
}

int CoopTextArea::lineOf(size_t pos) const
{
	const auto it = std::upper_bound(_lineStarts.begin(), _lineStarts.end(), pos);
	return std::max(0, (int)(it - _lineStarts.begin()) - 1);
}

/**
 * The last caret position on a display line: before the line break or the space the line ends with (or before
 * the character a long word was broken after), or the end of the text on the last line.
 */
size_t CoopTextArea::lineEnd(int line) const
{
	if (line + 1 < (int)_lineStarts.size())
	{
		return _lineStarts[line + 1] - 1;
	}
	return _value.size();
}

int CoopTextArea::xOf(size_t pos) const
{
	int x = 0;
	for (size_t i = _lineStarts[lineOf(pos)]; i < pos && i < _value.size(); ++i)
	{
		x += charWidth(_value[i]);
	}
	return x;
}

/**
 * The caret position on a display line whose x is nearest to `x`; of two equally near, the first.
 */
size_t CoopTextArea::nearestOnLine(int line, double x) const
{
	line = std::max(0, std::min(line, getLineCount() - 1));
	const size_t end = lineEnd(line);
	size_t best = _lineStarts[line];
	double bestDist = std::fabs(x);
	int px = 0;
	for (size_t p = _lineStarts[line]; p < end; ++p)
	{
		px += charWidth(_value[p]);
		const double dist = std::fabs(px - x);
		if (dist < bestDist)
		{
			best = p + 1;
			bestDist = dist;
		}
	}
	return best;
}

void CoopTextArea::clampView()
{
	const int maxFirst = std::max(0, getLineCount() - getVisibleLines());
	_firstLine = std::max(0, std::min(_firstLine, maxFirst));
}

/**
 * Scrolls so the caret is in view: whole lines in a multi-line box, pixels sideways in a one-line box.
 */
void CoopTextArea::followCaret()
{
	if (_multiLine)
	{
		const int line = lineOf(_caret);
		const int visible = getVisibleLines();
		if (line < _firstLine)
		{
			_firstLine = line;
		}
		else if (line >= _firstLine + visible)
		{
			_firstLine = line - visible + 1;
		}
		clampView();
		return;
	}
	const int textW = getTextRect().w;
	const int caretX = xOf(_caret);
	const int totalW = xOf(_value.size());
	if (caretX - _scrollX > textW - 1)
	{
		_scrollX = caretX - (textW - 1);
	}
	if (caretX < _scrollX)
	{
		_scrollX = caretX;
	}
	_scrollX = std::max(0, std::min(_scrollX, std::max(0, totalW - (textW - 1))));
}

/**
 * Inserts characters at the caret. A character the box cannot take is skipped; the rest stop at the maximum
 * length.
 */
bool CoopTextArea::insert(const UString &chars)
{
	size_t inserted = 0;
	for (UCode c : chars)
	{
		if (!isAccepted(c))
		{
			continue;
		}
		if (_maxLength != 0 && _value.size() >= _maxLength)
		{
			break;
		}
		_value.insert(_caret, 1, c);
		++_caret;
		++inserted;
	}
	return inserted != 0;
}

/**
 * Pastes the clipboard's text: carriage returns are dropped, tabs become spaces, and line breaks stay in a
 * multi-line box and are dropped in a one-line box.
 */
bool CoopTextArea::paste()
{
	const UString pasted = Unicode::convUtf8ToUtf32(Clipboard::getText());
	UString chars;
	for (UCode c : pasted)
	{
		if (c == '\r' || (c == '\n' && !_multiLine))
		{
			continue;
		}
		chars.push_back(c == '\t' ? ' ' : c);
	}
	return insert(chars);
}

/**
 * Moves the caret by display lines. The column comes from where the first of a run of vertical moves started,
 * so passing a short line does not pull the caret to the left for good.
 */
void CoopTextArea::moveLines(int delta)
{
	if (_goalX < 0)
	{
		_goalX = xOf(_caret);
	}
	const int line = lineOf(_caret);
	const int target = std::max(0, std::min(line + delta, getLineCount() - 1));
	if (target != line)
	{
		_caret = nearestOnLine(target, _goalX);
	}
}

void CoopTextArea::think()
{
	_timer->think(0, this);
}

void CoopTextArea::blink()
{
	_blink = !_blink;
	_redraw = true;
}

/**
 * Draws the frame, the display lines in view (clipped to the text area), the caret when focused, and in a
 * multi-line box a small arrow at the top or bottom of the right edge when there is text above or below.
 */
void CoopTextArea::draw()
{
	Surface::draw();
	// the base colour itself is not one of the widget shades (a game widget draws from base + 1), so the frame
	// takes the caret's shade unless a border colour is set
	const Uint8 frame = _borderColor ? _borderColor : (Uint8)(_color + (_contrast ? 3 : 1));
	const int w = getWidth();
	const int h = getHeight();
	drawRect(0, 0, w, 1, frame);
	drawRect(0, h - 1, w, 1, frame);
	drawRect(0, 0, 1, h, frame);
	drawRect(w - 1, 0, 1, h, frame);
	if (!_font)
	{
		return;
	}

	_canvas->clear();
	const int mul = _contrast ? 3 : 1;
	const int lineH = getLineHeight();
	const int visible = getVisibleLines();
	const int textW = getTextRect().w;
	const int last = std::min(getLineCount(), _firstLine + visible);
	for (int line = _firstLine; line < last; ++line)
	{
		const size_t end = (line + 1 < getLineCount()) ? _lineStarts[line + 1] : _value.size();
		const int y = (line - _firstLine) * lineH;
		int x = -_scrollX;
		for (size_t i = _lineStarts[line]; i < end; ++i)
		{
			const UCode c = _value[i];
			const int cw = charWidth(c);
			if (c != '\n' && Unicode::isPrintable(c) && x + cw > 0 && x < textW)
			{
				auto chr = _font->getChar(c);
				chr.setX(x);
				chr.setY(y);
				ShaderDraw<PaletteShift>(ShaderSurface(_canvas, 0, 0), ShaderCrop(chr), ShaderScalar((int)_color),
					ShaderScalar(mul), ShaderScalar(0));
			}
			x += cw;
		}
	}
	if (_isFocused && _blink)
	{
		const int line = lineOf(_caret);
		if (line >= _firstLine && line < _firstLine + visible)
		{
			const int cx = std::max(0, std::min(xOf(_caret) - _scrollX - 1, textW - 1));
			const int cy = (line - _firstLine) * lineH;
			_canvas->drawRect(cx, cy, 1, std::max(1, lineH - 1), (Uint8)(_color + mul));
		}
	}
	const SDL_Rect r = getTextRect();
	SDL_Rect target = { r.x, r.y, 0, 0 };
	SDL_BlitSurface(_canvas->getSurface(), nullptr, getSurface(), &target);

	if (_multiLine)
	{
		const int cx = w - 1 - PAD - 2;
		if (hasTextAbove())
		{
			for (int row = 0; row < 3; ++row)
				drawRect(cx - row, PAD + row, 1 + 2 * row, 1, frame);
		}
		if (hasTextBelow())
		{
			for (int row = 0; row < 3; ++row)
				drawRect(cx - row, h - 1 - PAD - row, 1 + 2 * row, 1, frame);
		}
	}
}

/**
 * A left click focuses the box and puts the caret at the nearest position to the click; the wheel scrolls a
 * multi-line box without moving the caret.
 */
void CoopTextArea::mousePress(Action *action, State *state)
{
	const Uint8 button = action->getDetails()->button.button;
	if (button == SDL_BUTTON_LEFT)
	{
		if (!_isFocused)
		{
			setFocus(true);
		}
		const SDL_Rect r = getTextRect();
		const double x = action->getAbsoluteXMouse() - getX() - r.x + _scrollX;
		const double y = action->getAbsoluteYMouse() - getY() - r.y;
		int line = 0;
		if (_multiLine && getLineHeight() > 0)
		{
			line = _firstLine + (int)std::floor(std::max(0.0, y) / getLineHeight());
			line = std::min(line, std::min(getLineCount() - 1, _firstLine + getVisibleLines() - 1));
		}
		_caret = nearestOnLine(line, x);
		_goalX = -1;
		followCaret();
		_blink = true;
		_redraw = true;
	}
	else if (_multiLine && (button == SDL_BUTTON_WHEELUP || button == SDL_BUTTON_WHEELDOWN))
	{
		_firstLine += (button == SDL_BUTTON_WHEELUP) ? -WHEEL_LINES : WHEEL_LINES;
		clampView();
		_redraw = true;
	}
	InteractiveSurface::mousePress(action, state);
}

/**
 * Typing inserts the key's character; the caret keys move; Backspace and Delete remove; Enter adds a line
 * break in a multi-line box; Ctrl+V (Cmd+V) pastes. Escape and Tab do nothing here: they belong to the screen.
 * A read-only box takes only the caret keys.
 */
void CoopTextArea::keyboardPress(Action *action, State *state)
{
	const SDL_keysym &key = action->getDetails()->key.keysym;
	const bool command = (key.mod & (KMOD_CTRL | KMOD_META)) != 0;
	const int visible = getVisibleLines();
	bool changed = false;
	if (key.sym == SDLK_v && command)
	{
		changed = !_readOnly && paste();
		_goalX = -1;
	}
	else
	{
		switch (key.sym)
		{
		case SDLK_LEFT:
			if (_caret > 0)
				--_caret;
			_goalX = -1;
			break;
		case SDLK_RIGHT:
			if (_caret < _value.size())
				++_caret;
			_goalX = -1;
			break;
		case SDLK_UP:
			if (_multiLine)
				moveLines(-1);
			break;
		case SDLK_DOWN:
			if (_multiLine)
				moveLines(1);
			break;
		case SDLK_PAGEUP:
			if (_multiLine)
			{
				_firstLine = std::max(0, _firstLine - visible);
				moveLines(-visible);
			}
			break;
		case SDLK_PAGEDOWN:
			if (_multiLine)
			{
				_firstLine += visible;
				clampView();
				moveLines(visible);
			}
			break;
		case SDLK_HOME:
			_caret = _lineStarts[lineOf(_caret)];
			_goalX = -1;
			break;
		case SDLK_END:
			_caret = lineEnd(lineOf(_caret));
			_goalX = -1;
			break;
		case SDLK_BACKSPACE:
			if (_caret > 0 && !_readOnly)
			{
				_value.erase(_caret - 1, 1);
				--_caret;
				changed = true;
			}
			_goalX = -1;
			break;
		case SDLK_DELETE:
			if (_caret < _value.size() && !_readOnly)
			{
				_value.erase(_caret, 1);
				changed = true;
			}
			_goalX = -1;
			break;
		case SDLK_RETURN:
		case SDLK_KP_ENTER:
			if (_multiLine && !_readOnly)
			{
				changed = insert(UString(1, (UCode)'\n'));
				_goalX = -1;
			}
			break;
		default:
			if (key.unicode != 0 && !_readOnly)
			{
				changed = insert(UString(1, (UCode)key.unicode));
				_goalX = -1;
			}
			break;
		}
	}
	if (changed)
	{
		layout();
	}
	followCaret();
	_blink = true;
	_redraw = true;
	if (changed && _change)
	{
		(state->*_change)(action);
	}
	InteractiveSurface::keyboardPress(action, state);
}

namespace CoopTextAreaTest
{

namespace
{

/**
 * The screen textarea_open shows: one multi-line box (4000 code points, focused first) and one one-line box
 * (100 code points). Tab moves the keyboard between them, a click on a box takes it, and at most one has it.
 * Nothing handles Escape, so a test can see that the boxes ignore it.
 */
class TextAreaTestState : public State
{
public:
	Window *_window;
	CoopTextArea *_multi, *_line;

	TextAreaTestState()
	{
		_window = new Window(this, 320, 200, 0, 0);
		_multi = new CoopTextArea(288, 58, 16, 40, true);
		_line = new CoopTextArea(288, 13, 16, 120, false);
		setInterface("mainMenu");
		add(_window, "window", "mainMenu");
		add(_multi, "text", "mainMenu");
		add(_line, "text", "mainMenu");
		centerAllSurfaces();
		setWindowBackground(_window, "mainMenu");
		_multi->setMaxLength(4000);
		_line->setMaxLength(100);
		_multi->setFocus(true);
	}

	void handle(Action *action) override
	{
		const SDL_Event *ev = action->getDetails();
		if (ev->type == SDL_KEYDOWN && ev->key.keysym.sym == SDLK_TAB && (ev->key.keysym.mod & (KMOD_CTRL | KMOD_ALT)) == 0)
		{
			CoopTextArea *next = _multi->isFocused() ? _line : _multi;
			_multi->setFocus(false);
			_line->setFocus(false);
			next->setFocus(true);
			return;
		}
		CoopTextArea *before = _multi->isFocused() ? _multi : (_line->isFocused() ? _line : nullptr);
		State::handle(action);
		if (before && _multi->isFocused() && _line->isFocused())
		{
			before->setFocus(false);
		}
	}
};

TextAreaTestState *findTestState(Game *game, bool *onTop)
{
	const std::list<State*> &states = game->getStates();
	for (auto it = states.rbegin(); it != states.rend(); ++it)
	{
		if (auto *s = dynamic_cast<TextAreaTestState*>(*it))
		{
			if (onTop)
				*onTop = (it == states.rbegin());
			return s;
		}
	}
	if (onTop)
		*onTop = false;
	return nullptr;
}

Json::Value describeBox(const CoopTextArea *box, std::set<UCode> &chars)
{
	Json::Value b;
	b["text"] = box->getText();
	b["length"] = (Json::UInt64)box->getLength();
	b["maxLength"] = (Json::UInt64)box->getMaxLength();
	b["caret"] = (Json::UInt64)box->getCaret();
	b["firstLine"] = box->getFirstLine();
	b["visibleLines"] = box->getVisibleLines();
	b["lineCount"] = box->getLineCount();
	b["lineHeight"] = box->getLineHeight();
	b["focused"] = box->isFocused();
	b["visible"] = box->getVisible();
	b["multiLine"] = box->isMultiLine();
	b["scrollX"] = box->getScrollX();
	b["markAbove"] = box->hasTextAbove();
	b["markBelow"] = box->hasTextBelow();
	b["rect"]["x"] = box->getX();
	b["rect"]["y"] = box->getY();
	b["rect"]["w"] = box->getWidth();
	b["rect"]["h"] = box->getHeight();
	const SDL_Rect r = box->getTextRect();
	b["textRect"]["x"] = box->getX() + r.x;
	b["textRect"]["y"] = box->getY() + r.y;
	b["textRect"]["w"] = (int)r.w;
	b["textRect"]["h"] = (int)r.h;
	const UString value = Unicode::convUtf8ToUtf32(box->getText());
	Json::Value lines(Json::arrayValue);
	for (int i = 0; i < box->getLineCount(); ++i)
	{
		const size_t start = box->getLineStart(i);
		const size_t end = (i + 1 < box->getLineCount()) ? box->getLineStart(i + 1) : value.size();
		Json::Value l;
		l["start"] = (Json::UInt64)start;
		l["text"] = Unicode::convUtf32ToUtf8(value.substr(start, end - start));
		lines.append(l);
	}
	b["lines"] = lines;
	chars.insert(value.begin(), value.end());
	return b;
}

} // namespace

bool executeTestCommand(Game *game, const std::string &cmd, const Json::Value &req, Json::Value &resp)
{
	if (cmd == "textarea_open")
	{
		if (findTestState(game, nullptr))
		{
			resp["error"] = "textarea_open: the text box screen is already open";
			return true;
		}
		game->pushState(new TextAreaTestState());
		resp["ok"] = true;
		return true;
	}
	if (cmd == "textarea_close")
	{
		bool onTop = false;
		if (!findTestState(game, &onTop) || !onTop)
		{
			resp["error"] = "textarea_close: the text box screen is not on top";
			return true;
		}
		game->popState();
		resp["ok"] = true;
		return true;
	}
	if (cmd == "textarea_set")
	{
		// The box's text (as a screen that loads a saved text does), with the caret at the end or at "caret".
		TextAreaTestState *s = findTestState(game, nullptr);
		if (!s)
		{
			resp["error"] = "textarea_set: the text box screen is not open";
			return true;
		}
		CoopTextArea *box = req.get("box", "multi").asString() == "line" ? s->_line : s->_multi;
		box->setText(req.get("text", "").asString());
		if (req.isMember("caret"))
			box->setCaret((size_t)req["caret"].asUInt64());
		resp["length"] = (Json::UInt64)box->getLength();
		resp["ok"] = true;
		return true;
	}
	if (cmd == "textarea_state")
	{
		bool onTop = false;
		TextAreaTestState *s = findTestState(game, &onTop);
		resp["open"] = s != nullptr;
		resp["top"] = onTop;
		const std::list<State*> &states = game->getStates();
		resp["topState"] = states.empty() ? "none" : typeid(*states.back()).name();
		int delay = 0, interval = 0;
		SDL_GetKeyRepeat(&delay, &interval);
		resp["keyRepeat"]["delay"] = delay;
		resp["keyRepeat"]["interval"] = interval;
		Screen *screen = game->getScreen();
		resp["screen"]["xScale"] = screen->getXScale();
		resp["screen"]["yScale"] = screen->getYScale();
		resp["screen"]["left"] = screen->getCursorLeftBlackBand();
		resp["screen"]["top"] = screen->getCursorTopBlackBand();
		if (s)
		{
			std::set<UCode> chars;
			chars.insert(' ');
			resp["boxes"]["multi"] = describeBox(s->_multi, chars);
			resp["boxes"]["line"] = describeBox(s->_line, chars);
			Font *font = s->_multi->getFont();
			Json::Value widths(Json::objectValue);
			for (UCode c : chars)
			{
				if (c != '\n' && font)
					widths[Unicode::convUtf32ToUtf8(UString(1, c))] = font->getCharSize(c).w;
			}
			resp["charWidths"] = widths;
		}
		resp["ok"] = true;
		return true;
	}
	return false;
}

} // namespace CoopTextAreaTest

}
