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
#include "FeedbackState.h"
#include <algorithm>
#include <cctype>
#include <iterator>
#include <typeinfo>
#include <SDL.h>
#include "../lodepng.h"
#include "../Battlescape/BattlescapeState.h"
#include "../Engine/Action.h"
#include "../Engine/CrossPlatform.h"
#include "../Engine/Game.h"
#include "../Engine/Language.h"
#include "../Engine/Logger.h"
#include "../Engine/Options.h"
#include "../Engine/Screen.h"
#include "../Interface/ArrowButton.h"
#include "../Interface/Text.h"
#include "../Interface/TextButton.h"
#include "../Interface/Window.h"
#include "../Menu/PauseState.h"
#include "../Mod/Mod.h"
#include "../Savegame/SavedBattleGame.h"
#include "../Savegame/SavedGame.h"
#include "CoopReport.h"
#include "CoopTextArea.h"

namespace OpenXcom
{

namespace
{

// The layout, on the 320x200 screen inside the window's 5-pixel frame. Text lines of the small font are 8 pixels.
const int LEFT = 8;             ///< left edge of the contents
const int FULL_W = 304;         ///< width of a full-width line
const int TITLE_Y = 8;          ///< the title, big font
const int DESC_LABEL_Y = 25;
const int DESC_LABEL_W = 236;   ///< up to the screenshot count
const int DESC_Y = 34;          ///< the description box: 8 lines of 8 pixels, a frame and a pixel of padding
const int DESC_W = 204;
const int DESC_H = 68;
const int PREVIEW_X = 227;      ///< the screenshot, right of the description box and the left arrow
const int PREVIEW_Y = 35;
const int ARROW_W = 11;         ///< the small arrows lists use
const int ARROW_H = 8;
const int ARROW_GAP = 2;        ///< between the left arrow and the screenshot
const int FRAME_RIGHT = 315;    ///< the window's frame starts at this column
const int COUNT_Y = 25;         ///< "n/10", centred over the screenshot
const int COUNT_W = 40;
const int ADD_Y = 86;           ///< ADD SCREENSHOT, centred under the screenshot
const int ADD_W = 80;
const int BUTTON_H = 16;
const int CONTACT_LABEL_Y = 105;
const int CONTACT_Y = 114;      ///< the contact box: one line
const int CONTACT_H = 13;
const int HINT_Y = 130;         ///< four lines: the ADD SCREENSHOT hint takes three, more with a long key name
const int HINT_H = 32;
const int ROW_Y = 170;          ///< CLEAR, SAVE AND CLOSE and SEND, in one row at the bottom
const int ROW_W = 88;
const int ROW_PITCH = 108;

// The small dialog (a message, or a send's progress), sized to the longest text it can show.
const int DIALOG_TEXT_MAX_W = 256;  ///< wider texts wrap
const int DIALOG_MARGIN = 12;       ///< inside the window, round the text and the button
const int DIALOG_GAP = 6;           ///< between the text and the button
const int DIALOG_BUTTON_MIN_W = 64;

std::string bareName(const State *s)
{
	std::string n = s ? typeid(*s).name() : "none";
	const std::string prefix = "class OpenXcom::";
	if (n.compare(0, prefix.size(), prefix) == 0)
		n = n.substr(prefix.size());
	return n;
}

/// Is a battle on the screen stack?
bool battleOnStack(Game *game)
{
	for (State *s : game->getStates())
	{
		if (dynamic_cast<BattlescapeState *>(s))
			return true;
	}
	return false;
}

Json::Value rectOf(const Surface *s)
{
	Json::Value r;
	r["x"] = s->getX();
	r["y"] = s->getY();
	r["w"] = s->getWidth();
	r["h"] = s->getHeight();
	return r;
}

/// The size of @a text as a Text draws it in the small (or big) font: on one line, or wrapped at @a wrapWidth.
struct TextSize
{
	int w, h;
};

TextSize measureText(Game *game, const std::string &text, int wrapWidth, bool big = false)
{
	Text t(wrapWidth > 0 ? wrapWidth : 1000, 16, 0, 0);
	t.initText(game->getMod()->getFont("FONT_BIG"), game->getMod()->getFont("FONT_SMALL"), game->getLanguage());
	if (big)
		t.setBig();
	t.setWordWrap(wrapWidth > 0);
	t.setText(text);
	return TextSize{t.getTextWidth(), t.getTextHeight()};
}

/// The darkest colour of a palette (colour 0 is transparent and left out).
Uint8 darkestColor(const SDL_Color *pal)
{
	int best = 1;
	long bestLight = -1;
	for (int i = 1; i < 256; ++i)
	{
		const long light = 299L * pal[i].r + 587L * pal[i].g + 114L * pal[i].b;
		if (bestLight < 0 || light < bestLight)
		{
			best = i;
			bestLight = light;
		}
	}
	return (Uint8)best;
}

/// The width a small dialog gives @a text: its width on one line, at least @a minWidth; a text wider than
/// DIALOG_TEXT_MAX_W wraps, and gets the width of its widest wrapped line.
int dialogTextWidth(Game *game, const std::string &text, int minWidth)
{
	// a wrapped Text breaks a line that reaches its width, so one more pixel keeps each line as measured
	int w = measureText(game, text, 0).w + 1;
	if (w > DIALOG_TEXT_MAX_W)
		w = std::min(DIALOG_TEXT_MAX_W, measureText(game, text, DIALOG_TEXT_MAX_W).w + 1);
	return std::max(minWidth, w);
}

Json::Value textInfo(const Text *t)
{
	Json::Value r(Json::objectValue);
	r["rect"] = rectOf(t);
	r["textWidth"] = t->getTextWidth();
	r["textHeight"] = t->getTextHeight();
	r["lines"] = t->getNumLines();
	return r;
}

} // namespace

/**
 * coop: the form's screenshot: a frame, and the shown screenshot shrunk into it.
 */
class FeedbackShotPreview : public InteractiveSurface
{
public:
	static const int IMAGE_W = 72, IMAGE_H = 45; ///< a 320x200 screen's shape
	static const int W = IMAGE_W + 2, H = IMAGE_H + 2;
	FeedbackShotPreview(int x, int y) : InteractiveSurface(W, H, x, y), _frame(0), _filled(false), _contrast(false)
	{
	}
	/// The frame takes the text boxes' frame shade: the base colour plus one step (three in high contrast).
	void setColor(Uint8 color) override
	{
		_frame = color;
		_redraw = true;
	}
	void setHighContrast(bool contrast) override
	{
		_contrast = contrast;
		_redraw = true;
	}
	/// Shows a picture (IMAGE_W x IMAGE_H palette indices), or an empty frame for null.
	void setImage(const std::vector<Uint8> *pixels)
	{
		_filled = pixels != nullptr;
		_pixels = pixels ? *pixels : std::vector<Uint8>();
		_redraw = true;
	}
	bool isFilled() const { return _filled; }
	/// The palette index at the picture's middle; 0 with no picture.
	Uint8 centreIndex() const
	{
		return _filled && _pixels.size() == (size_t)(IMAGE_W * IMAGE_H) ? _pixels[(IMAGE_H / 2) * IMAGE_W + IMAGE_W / 2] : 0;
	}
	void draw() override
	{
		Surface::draw();
		const Uint8 frame = _frame + (_contrast ? 3 : 1);
		drawRect(0, 0, W, 1, frame);
		drawRect(0, H - 1, W, 1, frame);
		drawRect(0, 0, 1, H, frame);
		drawRect(W - 1, 0, 1, H, frame);
		if (_filled && _pixels.size() == (size_t)(IMAGE_W * IMAGE_H))
		{
			for (int y = 0; y < IMAGE_H; ++y)
			{
				for (int x = 0; x < IMAGE_W; ++x)
					setPixel(1 + x, 1 + y, _pixels[y * IMAGE_W + x]);
			}
		}
	}
private:
	Uint8 _frame;
	bool _filled, _contrast;
	std::vector<Uint8> _pixels;
};

/**
 * coop: the band behind "Click to delete" across the screenshot, in one colour.
 */
class FeedbackStrip : public Surface
{
public:
	FeedbackStrip(int width, int height, int x, int y) : Surface(width, height, x, y), _fill(0)
	{
	}
	void setFill(Uint8 color)
	{
		_fill = color;
		_redraw = true;
	}
	Uint8 getFill() const { return _fill; }
	void draw() override
	{
		Surface::draw();
		drawRect(0, 0, getWidth(), getHeight(), _fill);
	}
private:
	Uint8 _fill;
};

/**
 * coop: the shown screenshot's number, with a 1-pixel outline in one colour round its letters (drawn on the clear
 * pixels next to them, so it lies under the letters), so it reads on a picture of any colour.
 */
class FeedbackShotNumber : public Text
{
public:
	FeedbackShotNumber(int width, int height, int x, int y) : Text(width, height, x, y), _outline(0)
	{
	}
	void setOutline(Uint8 color)
	{
		_outline = color;
		_redraw = true;
	}
	Uint8 getOutline() const { return _outline; }
	void draw() override
	{
		Text::draw();
		if (_outline == 0)
			return;
		const int w = getWidth(), h = getHeight();
		std::vector<Uint8> letter(w * h);
		lock();
		for (int y = 0; y < h; ++y)
		{
			for (int x = 0; x < w; ++x)
				letter[y * w + x] = getPixel(x, y) != 0;
		}
		for (int y = 0; y < h; ++y)
		{
			for (int x = 0; x < w; ++x)
			{
				if (!letter[y * w + x] && nextToLetter(letter, x, y))
					setPixel(x, y, _outline);
			}
		}
		unlock();
	}
	/// For the test probe: the letters' pixels, the outline's, and the clear pixels next to a letter (none once drawn).
	void countPixels(int &letters, int &outline, int &bare) const
	{
		const int w = getWidth(), h = getHeight();
		std::vector<Uint8> letter(w * h);
		letters = outline = bare = 0;
		for (int y = 0; y < h; ++y)
		{
			for (int x = 0; x < w; ++x)
			{
				const Uint8 v = getPixel(x, y);
				letter[y * w + x] = v != 0 && v != _outline;
				letters += letter[y * w + x];
				outline += v != 0 && v == _outline;
			}
		}
		for (int y = 0; y < h; ++y)
		{
			for (int x = 0; x < w; ++x)
				bare += getPixel(x, y) == 0 && nextToLetter(letter, x, y);
		}
	}
private:
	Uint8 _outline;
	bool nextToLetter(const std::vector<Uint8> &letter, int x, int y) const
	{
		const int w = getWidth(), h = getHeight();
		for (int dy = -1; dy <= 1; ++dy)
		{
			for (int dx = -1; dx <= 1; ++dx)
			{
				const int nx = x + dx, ny = y + dy;
				if ((dx != 0 || dy != 0) && nx >= 0 && ny >= 0 && nx < w && ny < h && letter[ny * w + nx])
					return true;
			}
		}
		return false;
	}
};

namespace
{

/// The interface and colours of the form's own small windows, from where the form takes its colours.
void setDialogInterface(State *state, Game *game, const std::string &paletteSource)
{
	SavedGame *save = game->getSavedGame();
	if (paletteSource == "battle" && save && save->getSavedBattle())
		state->setInterface("optionsMenu", false, save->getSavedBattle());
	else if (paletteSource == "menu")
		state->setInterface("mainMenu");
	else
		state->setInterface("optionsMenu");
}

/**
 * The question CLEAR asks, in the small font in a window sized as the form's message dialogs are: YES empties the
 * draft, NO keeps it. Same colours as the form.
 */
class FeedbackClearState : public State
{
public:
	FeedbackState *_form;
	Window *_window;
	Text *_txtQuestion;
	TextButton *_btnYes, *_btnNo;
	bool _battle;

	FeedbackClearState(FeedbackState *form, const std::string &paletteSource) : _form(form), _battle(paletteSource == "battle")
	{
		_screen = false;
		const std::string question = tr("STR_COOP_FEEDBACK_CLEAR_QUESTION");
		const int buttonW = std::max(DIALOG_BUTTON_MIN_W, std::max(measureText(_game, tr("STR_YES"), 0).w,
			measureText(_game, tr("STR_NO"), 0).w) + 20);
		const int textW = dialogTextWidth(_game, question, 2 * buttonW + DIALOG_MARGIN);
		const int textH = measureText(_game, question, textW).h;
		const int winW = textW + 2 * DIALOG_MARGIN, winH = DIALOG_MARGIN + textH + DIALOG_GAP + BUTTON_H + DIALOG_MARGIN;
		const int x = (320 - winW) / 2, y = (200 - winH) / 2;
		const int buttonY = y + DIALOG_MARGIN + textH + DIALOG_GAP;
		_window = new Window(this, winW, winH, x, y, POPUP_BOTH);
		_txtQuestion = new Text(textW, textH, x + DIALOG_MARGIN, y + DIALOG_MARGIN);
		_btnYes = new TextButton(buttonW, BUTTON_H, x + winW / 2 - DIALOG_MARGIN / 2 - buttonW, buttonY);
		_btnNo = new TextButton(buttonW, BUTTON_H, x + winW / 2 + DIALOG_MARGIN / 2, buttonY);
		setDialogInterface(this, _game, paletteSource);
		add(_window, "confirmDefaults", "optionsMenu");
		add(_txtQuestion, "confirmDefaults", "optionsMenu");
		add(_btnYes, "confirmDefaults", "optionsMenu");
		add(_btnNo, "confirmDefaults", "optionsMenu");
		centerAllSurfaces();
		setWindowBackground(_window, "optionsMenu");

		_txtQuestion->setAlign(ALIGN_CENTER);
		_txtQuestion->setVerticalAlign(ALIGN_MIDDLE);
		_txtQuestion->setWordWrap(true);
		_txtQuestion->setText(question);

		_btnYes->setText(tr("STR_YES"));
		_btnYes->onMouseClick((ActionHandler)&FeedbackClearState::btnYesClick);
		_btnYes->onKeyboardPress((ActionHandler)&FeedbackClearState::btnYesClick, Options::keyOk);
		_btnNo->setText(tr("STR_NO"));
		_btnNo->onMouseClick((ActionHandler)&FeedbackClearState::btnNoClick);
		_btnNo->onKeyboardPress((ActionHandler)&FeedbackClearState::btnNoClick, Options::keyCancel);
		if (_battle)
			applyBattlescapeTheme("optionsMenu");
	}

	void init() override
	{
		State::init();
		_form->dialogOpened();
	}

	void btnYesClick(Action *)
	{
		_form->clearConfirmed();
		_game->popState();
	}

	void btnNoClick(Action *)
	{
		_game->popState();
	}
};

/**
 * The form's small dialog, centred on the screen, in the form's colours (a long text wraps). Either a message (why an
 * action was refused) as small as its text and OK allow, which Enter and Escape also press and which closes only the
 * dialog; or a send's progress: "Preparing..." (drawn at least once before the report is put together and the send
 * starts), "Sending...", then thanks or why it failed, with RETURN TO GAME (also Escape) at every step, which closes
 * the dialog, the form and the pause menu under it. A send's dialog keeps one size through its steps: the smallest
 * that holds every text a send can show. The send never waits for the dialog: closed early, the send goes on and its
 * result shows as a corner notice.
 */
class FeedbackDialogState : public State
{
public:
	enum class Phase { Message, Preparing, Sending, Done };
	FeedbackState *_form;
	CoopFeedback::Kind _kind;
	Phase _phase;
	Window *_window;
	Text *_txtMessage;
	TextButton *_btnAction;
	bool _battle, _closing;
	int _preparingFrames;  ///< frames drawn with "Preparing..." showing
	std::vector<std::string> _sizeTexts;  ///< the texts the window is sized for

	FeedbackDialogState(FeedbackState *form, const std::string &paletteSource, CoopFeedback::Kind kind, Phase phase,
		const std::string &message) : _form(form), _kind(kind), _phase(phase), _battle(paletteSource == "battle"),
		_closing(false), _preparingFrames(0)
	{
		_screen = false;
		// sized and placed by layout()
		_window = new Window(this, 2 * DIALOG_MARGIN + DIALOG_BUTTON_MIN_W, 2 * DIALOG_MARGIN + BUTTON_H, 0, 0, POPUP_BOTH);
		_txtMessage = new Text(DIALOG_BUTTON_MIN_W, 8, 0, 0);
		_btnAction = new TextButton(DIALOG_BUTTON_MIN_W, BUTTON_H, 0, 0);
		setDialogInterface(this, _game, paletteSource);
		add(_window, "confirmDefaults", "optionsMenu");
		add(_txtMessage, "confirmDefaults", "optionsMenu");
		add(_btnAction, "confirmDefaults", "optionsMenu");
		centerAllSurfaces();
		setWindowBackground(_window, "optionsMenu");

		_txtMessage->setAlign(ALIGN_CENTER);
		_txtMessage->setVerticalAlign(ALIGN_MIDDLE);
		_txtMessage->setWordWrap(true);
		std::string text;
		if (phase == Phase::Message)
			text = message;
		else if (phase == Phase::Done)
			text = CoopFeedback::statusText(kind, _game->getLanguage());
		else
			text = tr(phase == Phase::Preparing ? "STR_COOP_FEEDBACK_PREPARING" : "STR_COOP_FEEDBACK_SENDING");
		if (phase == Phase::Message)
			layout({message}, {tr("STR_OK")});
		else
			layout(sendTexts(), {tr("STR_COOP_FEEDBACK_RETURN_TO_GAME"), tr("STR_OK")});
		show(text, phase == Phase::Message ? tr("STR_OK") : tr("STR_COOP_FEEDBACK_RETURN_TO_GAME"));
		_btnAction->onMouseClick((ActionHandler)&FeedbackDialogState::btnActionClick);
		_btnAction->onKeyboardPress((ActionHandler)&FeedbackDialogState::btnActionClick, Options::keyCancel);
		_btnAction->onKeyboardPress((ActionHandler)&FeedbackDialogState::keyOkPress, Options::keyOk);
		if (_battle)
			applyBattlescapeTheme("optionsMenu");
	}

	void init() override
	{
		State::init();
		if (_form)
			_form->dialogOpened();
	}

	/// Every text a send's dialog can show: its steps, the kind's thanks, the too-large message and the failure text
	/// for each reason (a refusal with the widest 3-digit code the font draws).
	std::vector<std::string> sendTexts() const
	{
		std::string digit = "0";
		for (char c = '1'; c <= '9'; ++c)
			if (measureText(_game, std::string(1, c), 0).w > measureText(_game, digit, 0).w)
				digit = std::string(1, c);
		return {tr("STR_COOP_FEEDBACK_PREPARING"), tr("STR_COOP_FEEDBACK_SENDING"),
			tr(_kind == CoopFeedback::Kind::Feature ? "STR_COOP_FEEDBACK_THANKS_FEATURE" : "STR_COOP_FEEDBACK_THANKS_BUG"),
			tr("STR_COOP_FEEDBACK_TOO_LARGE"),
			tr("STR_COOP_FEEDBACK_FAILED").arg(tr("STR_COOP_FEEDBACK_REASON_OFFLINE")),
			tr("STR_COOP_FEEDBACK_FAILED").arg(tr("STR_COOP_FEEDBACK_REASON_BUSY")),
			tr("STR_COOP_FEEDBACK_FAILED").arg(tr("STR_COOP_FEEDBACK_REASON_REFUSED").arg(digit + digit + digit))};
	}

	/// Sizes the window for the widest and the tallest of @a texts over a button that holds each of @a captions, and
	/// centres it on the screen.
	void layout(const std::vector<std::string> &texts, const std::vector<std::string> &captions)
	{
		_sizeTexts = texts;
		int buttonW = DIALOG_BUTTON_MIN_W;
		for (const std::string &c : captions)
			buttonW = std::max(buttonW, measureText(_game, c, 0).w + 20);
		int textW = buttonW;
		for (const std::string &t : texts)
			textW = std::max(textW, dialogTextWidth(_game, t, buttonW));
		int textH = 0;
		for (const std::string &t : texts)
			textH = std::max(textH, measureText(_game, t, textW).h);
		const int winW = textW + 2 * DIALOG_MARGIN, winH = DIALOG_MARGIN + textH + DIALOG_GAP + BUTTON_H + DIALOG_MARGIN;
		const int x = (320 - winW) / 2, y = (200 - winH) / 2;
		const int dx = _game->getScreen()->getDX(), dy = _game->getScreen()->getDY();
		if (_window->getWidth() != winW || _window->getHeight() != winH)
		{
			_window->setWidth(winW);
			_window->setHeight(winH);
		}
		_window->setX(x + dx);
		_window->setY(y + dy);
		_window->setDX(-x); // the background picture stays where the screen has it
		_window->setDY(-y);
		if (_txtMessage->getWidth() != textW || _txtMessage->getHeight() != textH)
		{
			_txtMessage->setWidth(textW);
			_txtMessage->setHeight(textH);
		}
		_txtMessage->setX(x + dx + DIALOG_MARGIN);
		_txtMessage->setY(y + dy + DIALOG_MARGIN);
		if (_btnAction->getWidth() != buttonW)
			_btnAction->setWidth(buttonW);
		_btnAction->setX(x + dx + (winW - buttonW) / 2);
		_btnAction->setY(y + dy + DIALOG_MARGIN + textH + DIALOG_GAP);
	}

	/// Shows @a text, centred in the window, over the button with @a caption.
	void show(const std::string &text, const std::string &caption)
	{
		_txtMessage->setText(text);
		_btnAction->setText(caption);
	}

	/// The send starts once "Preparing..." has been on the screen; then the dialog follows it.
	void think() override
	{
		State::think();
		if (_closing)
			return;
		if (_phase == Phase::Preparing && _preparingFrames > 0)
			startSend();
		else if (_phase == Phase::Sending && !CoopFeedback::isSending(_kind))
			sendEnded();
	}

	void blit() override
	{
		State::blit();
		if (_phase == Phase::Preparing && _txtMessage->getVisible() && !_txtMessage->getHidden())
			++_preparingFrames;
	}

	void startSend()
	{
		const CoopFeedback::SendResult r = CoopFeedback::send(_game, _kind);
		if (r == CoopFeedback::SendResult::Started || r == CoopFeedback::SendResult::Sending)
		{
			_phase = Phase::Sending;
			show(tr("STR_COOP_FEEDBACK_SENDING"), tr("STR_COOP_FEEDBACK_RETURN_TO_GAME"));
		}
		else if (r == CoopFeedback::SendResult::TooLarge)
		{
			// nothing was sent: the player can remove a screenshot and send again
			_phase = Phase::Message;
			show(tr("STR_COOP_FEEDBACK_TOO_LARGE"), tr("STR_OK"));
		}
		else
		{
			Log(LOG_WARNING) << "[coop-feedback] the report was not sent: "
							 << (r == CoopFeedback::SendResult::Blank ? "no description" : "the report file could not be written");
			_closing = true;
			_game->popState();
		}
	}

	void sendEnded()
	{
		_phase = Phase::Done;
		show(CoopFeedback::statusText(_kind, _game->getLanguage()), tr("STR_COOP_FEEDBACK_RETURN_TO_GAME"));
	}

	/// OK closes the dialog; RETURN TO GAME closes the dialog, the form and the pause menu under it.
	void btnActionClick(Action *)
	{
		if (_closing)
			return;
		_closing = true;
		FeedbackState *form = _form;
		const bool message = _phase == Phase::Message;
		_game->popState();
		if (!message && form)
			form->returnToGame();
	}

	/// Enter presses OK on a message only.
	void keyOkPress(Action *action)
	{
		if (_phase == Phase::Message)
			btnActionClick(action);
	}

	const char *phaseName() const
	{
		switch (_phase)
		{
		case Phase::Message: return "message";
		case Phase::Preparing: return "preparing";
		case Phase::Sending: return "sending";
		default: return "done";
		}
	}
};

} // namespace

/**
 * Builds the form and fills it from the kind's draft.
 * @param kind A bug report or a feature request.
 */
FeedbackState::FeedbackState(CoopFeedback::Kind kind) : _kind(kind), _battle(false), _inited(false), _closing(false),
	_hover(nullptr), _shown(-1)
{
	CoopFeedback::endShotMode(); // the form is back, however it was opened
	const bool bug = kind == CoopFeedback::Kind::Bug;
	const int previewCentre = PREVIEW_X + FeedbackShotPreview::W / 2;
	const int arrowY = PREVIEW_Y + (FeedbackShotPreview::H - ARROW_H) / 2;
	const int stripH = measureText(_game, tr("STR_COOP_FEEDBACK_DELETE_SHOT"), 0).h + 2;
	_window = new Window(this, 320, 200, 0, 0);
	_txtTitle = new Text(FULL_W, 16, LEFT, TITLE_Y);
	_txtDescription = new Text(DESC_LABEL_W, 9, LEFT, DESC_LABEL_Y);
	_boxDescription = new CoopTextArea(DESC_W, DESC_H, LEFT, DESC_Y, true);
	_txtShots = new Text(COUNT_W, 9, previewCentre - COUNT_W / 2, COUNT_Y);
	_btnPrevious = new ArrowButton(ARROW_SMALL_LEFT, ARROW_W, ARROW_H, PREVIEW_X - ARROW_GAP - ARROW_W, arrowY);
	_preview = new FeedbackShotPreview(PREVIEW_X, PREVIEW_Y);
	// the right arrow as far from the window's frame as the left arrow is from the description box
	const int arrowClear = PREVIEW_X - ARROW_GAP - ARROW_W - (LEFT + DESC_W);
	_btnNext = new ArrowButton(ARROW_SMALL_RIGHT, ARROW_W, ARROW_H, FRAME_RIGHT - arrowClear - ARROW_W, arrowY);
	_txtNumber = new FeedbackShotNumber(FeedbackShotPreview::IMAGE_W, FeedbackShotPreview::IMAGE_H, PREVIEW_X + 1,
		PREVIEW_Y + 1);
	_strip = new FeedbackStrip(FeedbackShotPreview::IMAGE_W, stripH, PREVIEW_X + 1,
		PREVIEW_Y + 1 + (FeedbackShotPreview::IMAGE_H - stripH) / 2);
	_txtStrip = new Text(FeedbackShotPreview::IMAGE_W, stripH, PREVIEW_X + 1, _strip->getY());
	_btnAdd = new TextButton(ADD_W, BUTTON_H, previewCentre - ADD_W / 2, ADD_Y);
	_txtContact = new Text(FULL_W, 9, LEFT, CONTACT_LABEL_Y);
	_boxContact = new CoopTextArea(FULL_W, CONTACT_H, LEFT, CONTACT_Y, false);
	_txtHint = new Text(FULL_W, HINT_H, LEFT, HINT_Y);
	_btnClear = new TextButton(ROW_W, BUTTON_H, LEFT, ROW_Y);
	_btnClose = new TextButton(ROW_W, BUTTON_H, LEFT + ROW_PITCH, ROW_Y);
	_btnSend = new TextButton(ROW_W, BUTTON_H, LEFT + 2 * ROW_PITCH, ROW_Y);

	// The colours: a battle's when one is on the screen stack, the geoscape's with a game loaded, else the main menu's.
	SavedGame *save = _game->getSavedGame();
	if (save && save->getSavedBattle() && battleOnStack(_game))
	{
		_battle = true;
		_paletteSource = "battle";
		setInterface("optionsMenu", false, save->getSavedBattle());
	}
	else if (save)
	{
		_paletteSource = "game";
		setInterface("optionsMenu");
	}
	else
	{
		_paletteSource = "menu";
		setInterface("mainMenu");
	}

	add(_window, "window", "optionsMenu");
	add(_txtTitle, "text", "videoMenu");
	add(_txtDescription, "text", "videoMenu");
	add(_boxDescription, "button", "optionsMenu");
	add(_txtShots, "text", "videoMenu");
	add(_btnPrevious, "button", "optionsMenu");
	add(_preview, "button", "optionsMenu");
	add(_btnNext, "button", "optionsMenu");
	add(_txtNumber, "text", "videoMenu");
	add(_strip);
	add(_txtStrip, "tooltip", "optionsMenu");
	add(_btnAdd, "button", "optionsMenu");
	add(_txtContact, "text", "videoMenu");
	add(_boxContact, "button", "optionsMenu");
	add(_txtHint, "tooltip", "optionsMenu");
	add(_btnClear, "button", "optionsMenu");
	add(_btnClose, "button", "optionsMenu");
	add(_btnSend, "button", "optionsMenu");
	centerAllSurfaces();
	setWindowBackground(_window, "optionsMenu");

	_txtTitle->setBig();
	_txtTitle->setAlign(ALIGN_CENTER);
	_txtTitle->setText(tr(bug ? "STR_COOP_FEEDBACK_TITLE_BUG" : "STR_COOP_FEEDBACK_TITLE_FEATURE"));
	_txtDescription->setText(tr(bug ? "STR_COOP_FEEDBACK_DESCRIPTION_BUG" : "STR_COOP_FEEDBACK_DESCRIPTION_FEATURE"));
	_txtContact->setText(tr(bug ? "STR_COOP_FEEDBACK_CONTACT_BUG" : "STR_COOP_FEEDBACK_CONTACT_FEATURE"));
	_txtShots->setAlign(ALIGN_CENTER);
	_txtNumber->setBig();
	_txtNumber->setAlign(ALIGN_CENTER);
	_txtNumber->setVerticalAlign(ALIGN_MIDDLE);
	_txtStrip->setAlign(ALIGN_CENTER);
	_txtStrip->setVerticalAlign(ALIGN_MIDDLE);
	_txtStrip->setText(tr("STR_COOP_FEEDBACK_DELETE_SHOT"));
	_strip->setFill(darkestColor(getPalette()));
	_txtHint->setWordWrap(true);
	refreshColors();

	const CoopFeedback::Draft &d = CoopFeedback::draft(kind);
	_boxDescription->setMaxLength(CoopFeedback::MAX_DESCRIPTION);
	_boxDescription->setText(d.description);
	_boxDescription->onChange((ActionHandler)&FeedbackState::textChange);
	_boxContact->setMaxLength(CoopFeedback::MAX_CONTACT);
	_boxContact->setText(d.contact);
	_boxContact->onChange((ActionHandler)&FeedbackState::textChange);
	_seenDescription = d.description;
	_seenContact = d.contact;

	_btnPrevious->onMouseClick((ActionHandler)&FeedbackState::btnPreviousClick);
	_btnNext->onMouseClick((ActionHandler)&FeedbackState::btnNextClick);
	_preview->onMouseClick((ActionHandler)&FeedbackState::previewClick);
	_btnAdd->setText(tr("STR_COOP_FEEDBACK_ADD_SCREENSHOT"));
	_btnAdd->onMouseClick((ActionHandler)&FeedbackState::btnAddClick);
	_btnClear->setText(tr("STR_COOP_FEEDBACK_CLEAR"));
	_btnClear->onMouseClick((ActionHandler)&FeedbackState::btnClearClick);
	_btnClose->setText(tr("STR_COOP_FEEDBACK_CLOSE"));
	_btnClose->onMouseClick((ActionHandler)&FeedbackState::btnCloseClick);
	_btnClose->onKeyboardPress((ActionHandler)&FeedbackState::btnCloseClick, Options::keyCancel);
	_btnSend->setText(tr("STR_COOP_FEEDBACK_SEND"));
	_btnSend->onMouseClick((ActionHandler)&FeedbackState::btnSendClick);
	for (InteractiveSurface *control : std::vector<InteractiveSurface *>{_boxDescription, _boxContact, _preview, _btnAdd,
		_btnClear, _btnClose, _btnSend})
	{
		control->onMouseIn((ActionHandler)&FeedbackState::controlIn);
		control->onMouseOut((ActionHandler)&FeedbackState::controlOut);
	}

	_boxDescription->setFocus(true);
	syncFromDraft();
	Log(LOG_INFO) << "[coop-feedback] " << (bug ? "bug" : "feature") << " form opened (" << _paletteSource << " colours)";
}

/**
 * Saves the draft (nothing is written while it is being sent).
 */
FeedbackState::~FeedbackState()
{
	CoopFeedback::saveDraft(_kind);
}

void FeedbackState::init()
{
	State::init();
	if (_battle)
	{
		applyBattlescapeTheme("optionsMenu");
	}
	refreshColors();
	syncFromDraft();
	refreshLines();
	_inited = true;
}

/**
 * Follows the draft. On top of the screens, a form whose draft is being sent goes under the send's dialog, and a
 * screenshot just refused for the image limit is explained.
 */
void FeedbackState::think()
{
	State::think();
	syncFromDraft();
	refreshLines();
	if (!_inited || _closing || _game->getStates().empty() || _game->getStates().back() != this)
		return;
	if (CoopFeedback::isSending(_kind))
		_game->pushState(new FeedbackDialogState(this, _paletteSource, _kind, FeedbackDialogState::Phase::Sending, ""));
	else if (CoopFeedback::takeShotTooLarge(_kind))
		showMessage(tr("STR_COOP_FEEDBACK_TOO_LARGE"));
}

/**
 * Tab moves the keyboard to the other box. Any other event goes to the controls; a click that focused one box
 * takes the keyboard from the other.
 */
void FeedbackState::handle(Action *action)
{
	const SDL_Event *ev = action->getDetails();
	if (ev->type == SDL_KEYDOWN && ev->key.keysym.sym == SDLK_TAB && (ev->key.keysym.mod & (KMOD_CTRL | KMOD_ALT)) == 0)
	{
		CoopTextArea *next = _boxDescription->isFocused() ? _boxContact : _boxDescription;
		_boxDescription->setFocus(false);
		_boxContact->setFocus(false);
		next->setFocus(true);
		refreshLines();
		return;
	}
	CoopTextArea *before = focusedBox();
	State::handle(action);
	if (before && _boxDescription->isFocused() && _boxContact->isFocused())
	{
		before->setFocus(false);
	}
	refreshLines();
}

CoopTextArea *FeedbackState::focusedBox() const
{
	if (_boxDescription->isFocused())
		return _boxDescription;
	if (_boxContact->isFocused())
		return _boxContact;
	return nullptr;
}

/**
 * The shot number takes the count's colour, outlined in the palette's darkest, and "Click to delete" the hint's.
 */
void FeedbackState::refreshColors()
{
	_txtNumber->setColor(_txtShots->getColor());
	_txtNumber->setOutline(darkestColor(getPalette()));
	_txtStrip->setColor(_txtHint->getColor());
}

/**
 * Takes what changed in the draft since the form last looked: the texts (a send that succeeded empties them), the
 * screenshots, and whether the draft is being sent (the boxes are read-only then). A new screenshot is shown; when the
 * shown one goes, the one that took its place is shown, or the new last one.
 */
void FeedbackState::syncFromDraft()
{
	const CoopFeedback::Draft &d = CoopFeedback::draft(_kind);
	if (d.description != _seenDescription)
	{
		_seenDescription = d.description;
		if (_boxDescription->getText() != d.description)
			_boxDescription->setText(d.description);
	}
	if (d.contact != _seenContact)
	{
		_seenContact = d.contact;
		if (_boxContact->getText() != d.contact)
			_boxContact->setText(d.contact);
	}
	std::vector<std::string> files;
	for (const CoopFeedback::Shot &s : d.shots)
		files.push_back(s.file);
	if (files != _shownShots || !_inited)
	{
		const std::vector<std::string> before = _shownShots;
		const std::string was = _shown >= 0 && _shown < (int)before.size() ? before[_shown] : std::string();
		_shownShots = files;
		for (auto it = _thumbs.begin(); it != _thumbs.end();)
		{
			if (std::find(files.begin(), files.end(), it->first) == files.end())
				it = _thumbs.erase(it);
			else
				++it;
		}
		int next = -1;
		if (!files.empty())
		{
			const bool added = files.size() > before.size() && std::equal(before.begin(), before.end(), files.begin());
			const auto still = std::find(files.begin(), files.end(), was);
			if (added || was.empty())
				next = (int)files.size() - 1;
			else if (still != files.end())
				next = (int)(still - files.begin());
			else
				next = std::min(_shown, (int)files.size() - 1);
		}
		showShot(next);
	}
	const bool sending = CoopFeedback::isSending(_kind);
	if (_boxDescription->isReadOnly() != sending)
		_boxDescription->setReadOnly(sending);
	if (_boxContact->isReadOnly() != sending)
		_boxContact->setReadOnly(sending);
}

void FeedbackState::showShot(int index)
{
	if (index < 0 || index >= (int)_shownShots.size())
		index = -1;
	_shown = index;
	_preview->setImage(index >= 0 ? &thumbnail(_shownShots[index]) : nullptr);
	_txtNumber->setText(index >= 0 ? std::to_string(index + 1) : std::string());
	_txtNumber->setVisible(index >= 0);
	const bool several = _shownShots.size() > 1;
	_btnPrevious->setVisible(several);
	_btnNext->setVisible(several);
}

/**
 * The preview of a screenshot: the picture shrunk to the preview (each pixel taken from the middle of its part of the
 * picture) in the form's palette. A palette PNG maps its colours through a table; any other PNG takes the nearest
 * palette colour of each pixel. Colour 0 is left out, because it is transparent. A file that cannot be read gives
 * an empty picture.
 */
const std::vector<Uint8> &FeedbackState::thumbnail(const std::string &file)
{
	auto found = _thumbs.find(file);
	if (found != _thumbs.end())
		return found->second;
	const int tw = FeedbackShotPreview::IMAGE_W, th = FeedbackShotPreview::IMAGE_H;
	std::vector<Uint8> &px = _thumbs[file];
	px.assign(tw * th, 0);

	const SDL_Color *pal = getPalette();
	auto nearest = [pal](int r, int g, int b) -> Uint8 {
		int best = 1;
		long bestDist = -1;
		for (int i = 1; i < 256; ++i)
		{
			const long dr = r - pal[i].r, dg = g - pal[i].g, db = b - pal[i].b;
			const long dist = dr * dr + dg * dg + db * db;
			if (bestDist < 0 || dist < bestDist)
			{
				best = i;
				bestDist = dist;
			}
		}
		return (Uint8)best;
	};

	std::vector<unsigned char> png;
	try
	{
		RawData raw = CrossPlatform::readFileRaw(CoopFeedback::folder(_kind) + file);
		png.assign((const unsigned char *)raw.data(), (const unsigned char *)raw.data() + raw.size());
	}
	catch (...)
	{
		Log(LOG_WARNING) << "[coop-feedback] cannot read screenshot " << file;
		return px;
	}
	unsigned w = 0, h = 0;
	lodepng::State info;
	if (png.empty() || lodepng_inspect(&w, &h, &info, png.data(), png.size()) != 0 || w == 0 || h == 0)
		return px;

	std::vector<unsigned char> image;
	if (info.info_png.color.colortype == LCT_PALETTE && info.info_png.color.bitdepth == 8)
	{
		lodepng::State st;
		st.decoder.color_convert = 0; // the palette indices as the file has them
		if (lodepng::decode(image, w, h, st, png) != 0 || image.size() < (size_t)w * h)
			return px;
		Uint8 table[256];
		const LodePNGColorMode &mode = st.info_png.color;
		for (int i = 0; i < 256; ++i)
		{
			if ((size_t)i < mode.palettesize)
				table[i] = nearest(mode.palette[i * 4], mode.palette[i * 4 + 1], mode.palette[i * 4 + 2]);
			else
				table[i] = nearest(0, 0, 0);
		}
		for (int y = 0; y < th; ++y)
		{
			const unsigned sy = (unsigned)(((2 * y + 1) * (long long)h) / (2 * th));
			for (int x = 0; x < tw; ++x)
			{
				const unsigned sx = (unsigned)(((2 * x + 1) * (long long)w) / (2 * tw));
				px[y * tw + x] = table[image[(size_t)sy * w + sx]];
			}
		}
	}
	else
	{
		if (lodepng::decode(image, w, h, png, LCT_RGB, 8) != 0 || image.size() < (size_t)w * h * 3)
			return px;
		std::map<Uint32, Uint8> cache;
		for (int y = 0; y < th; ++y)
		{
			const unsigned sy = (unsigned)(((2 * y + 1) * (long long)h) / (2 * th));
			for (int x = 0; x < tw; ++x)
			{
				const unsigned sx = (unsigned)(((2 * x + 1) * (long long)w) / (2 * tw));
				const unsigned char *p = &image[((size_t)sy * w + sx) * 3];
				const Uint32 key = ((Uint32)p[0] << 16) | ((Uint32)p[1] << 8) | p[2];
				auto c = cache.find(key);
				if (c == cache.end())
					c = cache.insert(std::make_pair(key, nearest(p[0], p[1], p[2]))).first;
				px[y * tw + x] = c->second;
			}
		}
	}
	return px;
}

std::string FeedbackState::hintFor(Surface *control) const
{
	if (!control)
		return std::string();
	if (control == _boxDescription)
		return tr(_kind == CoopFeedback::Kind::Feature ? "STR_COOP_FEEDBACK_HINT_DESCRIPTION_FEATURE" : "STR_COOP_FEEDBACK_HINT_DESCRIPTION");
	if (control == _boxContact)
		return tr("STR_COOP_FEEDBACK_HINT_CONTACT");
	if (control == _btnAdd)
	{
		if (Options::keyScreenshot == SDLK_UNKNOWN)
			return tr("STR_COOP_FEEDBACK_NO_SCREENSHOT_KEY");
		const std::string key = CoopFeedback::keyName(Options::keyScreenshot);
		return tr("STR_COOP_FEEDBACK_HINT_ADD_SCREENSHOT").arg(key).arg("Shift+" + key);
	}
	if (control == _btnClear)
		return tr("STR_COOP_FEEDBACK_HINT_CLEAR");
	if (control == _btnSend)
		return tr("STR_COOP_FEEDBACK_HINT_SEND");
	return std::string();
}

/**
 * The hint line: help for the control under the mouse, or for the focused box when the mouse is over nothing with
 * help; blank while one of the form's own dialogs is over it. The count of screenshots. The delete strip while the
 * mouse is on a shown screenshot.
 */
void FeedbackState::refreshLines()
{
	const std::list<State *> &states = _game->getStates();
	const bool covered = !states.empty() && states.back() != this && isFormScreen(states.back());
	std::string hint;
	if (!covered)
	{
		hint = hintFor(_hover);
		if (hint.empty())
			hint = hintFor(focusedBox());
	}
	if (hint != _txtHint->getText())
		_txtHint->setText(hint);

	const std::string shots = tr("STR_COOP_FEEDBACK_SCREENSHOTS").arg((int)_shownShots.size());
	if (shots != _txtShots->getText())
		_txtShots->setText(shots);

	const bool strip = _hover == _preview && _shown >= 0 && !CoopFeedback::isSending(_kind);
	if (_strip->getVisible() != strip)
	{
		_strip->setVisible(strip);
		_txtStrip->setVisible(strip);
	}
}

void FeedbackState::dialogOpened()
{
	refreshLines();
}

void FeedbackState::controlIn(Action *action)
{
	_hover = action->getSender();
	refreshLines();
}

void FeedbackState::controlOut(Action *action)
{
	if (_hover == action->getSender())
		_hover = nullptr;
	refreshLines();
}

/**
 * The player changed a box's text: it goes to the draft, which writes it to disk within a second.
 */
void FeedbackState::textChange(Action *)
{
	if (CoopFeedback::setText(_kind, _boxDescription->getText(), _boxContact->getText()))
	{
		const CoopFeedback::Draft &d = CoopFeedback::draft(_kind);
		_seenDescription = d.description;
		_seenContact = d.contact;
	}
	refreshLines();
}

void FeedbackState::showMessage(const std::string &text)
{
	_game->pushState(new FeedbackDialogState(this, _paletteSource, _kind, FeedbackDialogState::Phase::Message, text));
}

/**
 * ADD SCREENSHOT: refused in a dialog when the report is full or no screenshot key is bound. Otherwise the draft is
 * saved, screenshot mode starts and the form closes, with the pause menu under it when there is one, so the player can
 * go to the screen to attach.
 */
void FeedbackState::btnAddClick(Action *)
{
	if (_closing || CoopFeedback::isSending(_kind))
		return;
	if (CoopFeedback::draft(_kind).shots.size() >= CoopFeedback::MAX_SHOTS)
	{
		showMessage(tr("STR_COOP_FEEDBACK_FULL"));
		return;
	}
	if (Options::keyScreenshot == SDLK_UNKNOWN)
	{
		showMessage(tr("STR_COOP_FEEDBACK_NO_SCREENSHOT_KEY"));
		return;
	}
	CoopFeedback::saveDraft(_kind);
	CoopFeedback::beginShotMode(_kind);
	_closing = true;
	_game->popState();
	if (!_game->getStates().empty() && dynamic_cast<PauseState *>(_game->getStates().back()) != nullptr)
		_game->popState();
}

void FeedbackState::btnClearClick(Action *)
{
	if (_closing || CoopFeedback::isSending(_kind))
		return;
	_game->pushState(new FeedbackClearState(this, _paletteSource));
}

void FeedbackState::clearConfirmed()
{
	CoopFeedback::clear(_kind);
	syncFromDraft();
	refreshLines();
}

/**
 * Saves the draft as the form closes. A draft that cannot be written stays in memory until the game closes, and the
 * corner notice tells the player. While a send runs nothing is written and nothing is wrong.
 */
void FeedbackState::saveOnClose()
{
	if (CoopFeedback::saveDraft(_kind) || CoopFeedback::isSending(_kind))
		return;
	CoopReport::showFeedbackNotice(_game, _kind == CoopFeedback::Kind::Bug ? 0 : 1, tr("STR_COOP_FEEDBACK_NOT_SAVED"), true);
}

void FeedbackState::btnCloseClick(Action *)
{
	if (_closing)
		return;
	_closing = true;
	saveOnClose();
	_game->popState();
}

/**
 * The send dialog's RETURN TO GAME closed it; the form closes too, with a pause menu right under it, as ADD SCREENSHOT
 * does. The draft is saved as the store holds it, never from the boxes: a sent draft is already empty.
 */
void FeedbackState::returnToGame()
{
	if (_closing || _game->getStates().empty() || _game->getStates().back() != this)
		return;
	_closing = true;
	saveOnClose();
	_game->popState();
	if (!_game->getStates().empty() && dynamic_cast<PauseState *>(_game->getStates().back()) != nullptr)
		_game->popState();
	Log(LOG_INFO) << "[coop-feedback] form closed to the game" << (CoopFeedback::isSending(_kind) ? " while sending" : "");
}

/**
 * SEND: a blank description sends nothing and says so in a dialog; otherwise the send's dialog opens, and the report
 * is put together and sent once it shows.
 */
void FeedbackState::btnSendClick(Action *)
{
	if (_closing || CoopFeedback::isSending(_kind))
		return;
	CoopFeedback::setText(_kind, _boxDescription->getText(), _boxContact->getText());
	if (!CoopFeedback::hasDescription(_kind))
	{
		showMessage(tr(_kind == CoopFeedback::Kind::Bug ? "STR_COOP_FEEDBACK_NEED_DESCRIPTION_BUG"
			: "STR_COOP_FEEDBACK_NEED_DESCRIPTION_FEATURE"));
		return;
	}
	_game->pushState(new FeedbackDialogState(this, _paletteSource, _kind, FeedbackDialogState::Phase::Preparing, ""));
}

void FeedbackState::btnPreviousClick(Action *)
{
	if (_closing || _shownShots.size() < 2)
		return;
	showShot(_shown <= 0 ? (int)_shownShots.size() - 1 : _shown - 1);
	refreshLines();
}

void FeedbackState::btnNextClick(Action *)
{
	if (_closing || _shownShots.size() < 2)
		return;
	showShot(_shown + 1 >= (int)_shownShots.size() ? 0 : _shown + 1);
	refreshLines();
}

void FeedbackState::previewClick(Action *)
{
	if (_closing || CoopFeedback::isSending(_kind) || _shown < 0 || _shown >= (int)_shownShots.size())
		return;
	CoopFeedback::removeShot(_kind, (std::size_t)_shown);
	syncFromDraft();
	refreshLines();
}

FeedbackState *FeedbackState::find(Game *game, CoopFeedback::Kind kind)
{
	if (!game)
		return nullptr;
	const std::list<State *> &states = game->getStates();
	for (auto it = states.rbegin(); it != states.rend(); ++it)
	{
		FeedbackState *form = dynamic_cast<FeedbackState *>(*it);
		if (form && form->getKind() == kind)
			return form;
	}
	return nullptr;
}

bool FeedbackState::isFormScreen(const State *state)
{
	return dynamic_cast<const FeedbackState *>(state) != nullptr || dynamic_cast<const FeedbackClearState *>(state) != nullptr
		|| dynamic_cast<const FeedbackDialogState *>(state) != nullptr;
}

void FeedbackState::open(Game *game, CoopFeedback::Kind kind)
{
	if (!game)
		return;
	if (!game->getStates().empty())
	{
		FeedbackState *top = dynamic_cast<FeedbackState *>(game->getStates().back());
		if (top && top->getKind() == kind && !top->_closing)
			return;
		if (top && !top->_closing)
		{
			top->_closing = true;
			game->popState();
		}
	}
	game->pushState(new FeedbackState(kind));
}

// ---- lifting the form over a window that closes under it ---------------------------------------------------------

size_t FeedbackLift::blockSize(Game *game)
{
	if (!game)
		return 0;
	// the form screens from the top down; the block ends at the lowest form among them
	const std::list<State *> &states = game->getStates();
	size_t run = 0, block = 0;
	for (auto it = states.rbegin(); it != states.rend() && FeedbackState::isFormScreen(*it); ++it)
	{
		++run;
		if (dynamic_cast<FeedbackState *>(*it) != nullptr)
			block = run;
	}
	return block;
}

FeedbackLift::FeedbackLift(Game *game, const std::function<bool(State *)> &under) : _game(game), _lifted(false)
{
	const size_t block = blockSize(game);
	if (block == 0 || game->getStates().size() <= block)
		return;
	const std::list<State *> &states = game->getStates();
	auto first = std::prev(states.end(), (std::ptrdiff_t)block);
	for (auto it = first; it != states.end(); ++it)
	{
		FeedbackState *form = dynamic_cast<FeedbackState *>(*it);
		if (form && form->_closing)
			return;
	}
	State *below = *std::prev(first);
	if (under && !under(below))
		return;
	for (auto it = first; it != states.end(); ++it)
	{
		if (FeedbackState *form = dynamic_cast<FeedbackState *>(*it))
		{
			_reopen.push_back({true, form->getKind(), 0});
			form->_closing = true;
			CoopFeedback::saveDraft(form->getKind());
		}
		else if (FeedbackDialogState *dialog = dynamic_cast<FeedbackDialogState *>(*it))
		{
			if (dialog->_phase != FeedbackDialogState::Phase::Message)
				_reopen.push_back({false, dialog->_kind, (int)dialog->_phase});
			dialog->_closing = true;
		}
	}
	for (size_t i = 0; i < block; ++i)
		game->popState();
	_lifted = true;
	Log(LOG_INFO) << "[coop-feedback] form closed while " << bareName(below) << " under it closes";
}

FeedbackLift::~FeedbackLift()
{
	if (!_lifted)
		return;
	FeedbackState *form = nullptr;
	for (const Reopen &r : _reopen)
	{
		if (r.form)
		{
			form = new FeedbackState(r.kind);
			_game->pushState(form);
		}
		else if (form)
		{
			// the send goes on under the lift: the dialog shows where it is now
			FeedbackDialogState::Phase phase = (FeedbackDialogState::Phase)r.phase;
			if (phase != FeedbackDialogState::Phase::Preparing)
				phase = CoopFeedback::isSending(r.kind) ? FeedbackDialogState::Phase::Sending : FeedbackDialogState::Phase::Done;
			_game->pushState(new FeedbackDialogState(form, form->_paletteSource, r.kind, phase, ""));
		}
	}
	Log(LOG_INFO) << "[coop-feedback] form opened again on top";
}

void FeedbackLift::popUnderForm(Game *game)
{
	FeedbackLift lift(game, nullptr);
	if (game && !game->getStates().empty())
		game->popState();
}

// ---- test hooks ----------------------------------------------------------------------------------------------------

Json::Value FeedbackState::describe()
{
	Json::Value r(Json::objectValue);
	r["kind"] = _kind == CoopFeedback::Kind::Feature ? "feature" : "bug";
	r["inited"] = _inited;
	r["closing"] = _closing;
	r["paletteSource"] = _paletteSource;
	r["screenOrigin"]["x"] = _window->getX();
	r["screenOrigin"]["y"] = _window->getY();
	r["title"] = _txtTitle->getText();
	r["descriptionLabel"] = _txtDescription->getText();
	r["contactLabel"] = _txtContact->getText();
	r["shotsText"] = _txtShots->getText();
	r["hint"] = _txtHint->getText();
	r["readOnly"] = _boxDescription->isReadOnly() && _boxContact->isReadOnly();
	CoopTextArea *focused = focusedBox();
	r["focused"] = focused == _boxDescription ? "description" : (focused == _boxContact ? "contact" : "none");
	for (int i = 0; i < 2; ++i)
	{
		const CoopTextArea *box = i == 0 ? _boxDescription : _boxContact;
		Json::Value b(Json::objectValue);
		b["text"] = box->getText();
		b["length"] = (Json::UInt64)box->getLength();
		b["caret"] = (Json::UInt64)box->getCaret();
		b["firstLine"] = box->getFirstLine();
		b["visibleLines"] = box->getVisibleLines();
		b["lineCount"] = box->getLineCount();
		b["focused"] = box->isFocused();
		b["readOnly"] = box->isReadOnly();
		b["scrollX"] = box->getScrollX();
		b["rect"] = rectOf(box);
		const SDL_Rect t = box->getTextRect();
		b["textRect"]["x"] = box->getX() + t.x;
		b["textRect"]["y"] = box->getY() + t.y;
		b["textRect"]["w"] = (int)t.w;
		b["textRect"]["h"] = (int)t.h;
		r[i == 0 ? "description" : "contact"] = b;
	}
	// the screenshot: its 1-based number (0 with none), the number drawn on it, the delete strip
	Json::Value p(Json::objectValue);
	p["rect"] = rectOf(_preview);
	p["shown"] = _shown + 1;
	p["file"] = _shown >= 0 ? _shownShots[_shown] : std::string();
	p["hovered"] = _hover == _preview;
	if (_preview->isFilled())
	{
		// the picture's middle pixel, as the palette shows it (read from the image the preview draws, so a probe
		// before the next frame sees it too)
		const SDL_Color &c = getPalette()[_preview->centreIndex()];
		p["centre"].append(c.r);
		p["centre"].append(c.g);
		p["centre"].append(c.b);
	}
	p["number"]["text"] = _txtNumber->getText();
	p["number"]["visible"] = _txtNumber->getVisible();
	p["number"]["big"] = _txtNumber->getFont() == _game->getMod()->getFont("FONT_BIG");
	p["number"]["color"] = _txtNumber->getColor();
	p["number"]["countColor"] = _txtShots->getColor();
	p["number"]["rect"] = rectOf(_txtNumber);
	int letters = 0, outline = 0, bare = 0;
	_txtNumber->countPixels(letters, outline, bare);
	p["number"]["outline"]["color"] = _txtNumber->getOutline();
	p["number"]["outline"]["darkest"] = darkestColor(getPalette());
	p["number"]["outline"]["letters"] = letters;
	p["number"]["outline"]["pixels"] = outline;
	p["number"]["outline"]["bare"] = bare;
	p["strip"]["visible"] = _strip->getVisible() && _txtStrip->getVisible();
	p["strip"]["text"] = _txtStrip->getText();
	p["strip"]["rect"] = rectOf(_strip);
	p["strip"]["textWidth"] = _txtStrip->getTextWidth();
	p["strip"]["textColor"] = _txtStrip->getColor();
	p["strip"]["hintColor"] = _txtHint->getColor();
	const SDL_Color &fill = getPalette()[_strip->getFill()];
	p["strip"]["fill"].append(fill.r);
	p["strip"]["fill"].append(fill.g);
	p["strip"]["fill"].append(fill.b);
	r["preview"] = p;
	r["arrows"]["left"]["rect"] = rectOf(_btnPrevious);
	r["arrows"]["left"]["visible"] = _btnPrevious->getVisible();
	r["arrows"]["right"]["rect"] = rectOf(_btnNext);
	r["arrows"]["right"]["visible"] = _btnNext->getVisible();
	Json::Value buttons(Json::objectValue);
	const std::pair<const char *, TextButton *> named[] = {{"add", _btnAdd}, {"clear", _btnClear}, {"close", _btnClose}, {"send", _btnSend}};
	for (const auto &n : named)
	{
		Json::Value b(Json::objectValue);
		b["text"] = n.second->getText();
		b["rect"] = rectOf(n.second);
		buttons[n.first] = b;
	}
	r["buttons"] = buttons;
	Json::Value labels(Json::objectValue);
	Json::Value texts(Json::objectValue);
	const std::pair<const char *, Text *> named_texts[] = {{"title", _txtTitle}, {"descriptionLabel", _txtDescription},
		{"contactLabel", _txtContact}, {"shotsText", _txtShots}, {"hint", _txtHint}};
	for (const auto &t : named_texts)
	{
		labels[t.first] = rectOf(t.second);
		texts[t.first] = textInfo(t.second);
	}
	r["textRects"] = labels;
	r["texts"] = texts;
	return r;
}

bool FeedbackState::executeTestCommand(Game *game, const std::string &cmd, const Json::Value &req, Json::Value &resp)
{
	if (cmd == "feedback_open")
	{
		// Opens the form of `kind` as the pause menu's buttons do.
		const std::string k = req.get("kind", "").asString();
		if (k != "bug" && k != "feature")
		{
			resp["error"] = "kind must be bug or feature";
			return true;
		}
		open(game, k == "feature" ? CoopFeedback::Kind::Feature : CoopFeedback::Kind::Bug);
		resp["ok"] = true;
		return true;
	}
	if (cmd == "feedback_form_state")
	{
		// The topmost form (of `kind`, when given): its texts, boxes, screenshot, buttons and hint line; the CLEAR
		// question and the form's dialog when one is on top.
		const std::list<State *> &states = game->getStates();
		FeedbackState *form = nullptr;
		const std::string k = req.get("kind", "").asString();
		for (auto it = states.rbegin(); it != states.rend() && !form; ++it)
		{
			FeedbackState *f = dynamic_cast<FeedbackState *>(*it);
			if (f && (k.empty() || (k == "feature") == (f->getKind() == CoopFeedback::Kind::Feature)))
				form = f;
		}
		State *top = states.empty() ? nullptr : states.back();
		resp["open"] = form != nullptr;
		resp["top"] = form != nullptr && form == top;
		resp["topState"] = bareName(top);
		Json::Value names(Json::arrayValue);
		for (State *s : states)
			names.append(bareName(s));
		resp["states"] = names;
		resp["save"] = game->getSavedGame() != nullptr;
		Screen *screen = game->getScreen();
		resp["screen"]["xScale"] = screen->getXScale();
		resp["screen"]["yScale"] = screen->getYScale();
		resp["screen"]["left"] = screen->getCursorLeftBlackBand();
		resp["screen"]["top"] = screen->getCursorTopBlackBand();
		if (form)
			resp["form"] = form->describe();
		FeedbackClearState *question = dynamic_cast<FeedbackClearState *>(top);
		resp["question"]["open"] = question != nullptr;
		if (question)
		{
			resp["question"]["text"] = question->_txtQuestion->getText();
			resp["question"]["ready"] = !question->_btnYes->getHidden() && !question->_btnNo->getHidden();
			resp["question"]["yes"]["text"] = question->_btnYes->getText();
			resp["question"]["yes"]["rect"] = rectOf(question->_btnYes);
			resp["question"]["no"]["text"] = question->_btnNo->getText();
			resp["question"]["no"]["rect"] = rectOf(question->_btnNo);
			resp["question"]["window"] = rectOf(question->_window);
			resp["question"]["textInfo"] = textInfo(question->_txtQuestion);
			resp["question"]["big"] = question->_txtQuestion->getFont() == game->getMod()->getFont("FONT_BIG");
		}
		FeedbackDialogState *dialog = dynamic_cast<FeedbackDialogState *>(top);
		resp["dialog"]["open"] = dialog != nullptr;
		if (dialog)
		{
			Json::Value &dl = resp["dialog"];
			dl["kind"] = dialog->_kind == CoopFeedback::Kind::Feature ? "feature" : "bug";
			dl["type"] = dialog->_phase == FeedbackDialogState::Phase::Message ? "message" : "send";
			dl["phase"] = dialog->phaseName();
			dl["text"] = dialog->_txtMessage->getText();
			dl["ready"] = !dialog->_btnAction->getHidden();
			dl["button"]["text"] = dialog->_btnAction->getText();
			dl["button"]["rect"] = rectOf(dialog->_btnAction);
			dl["window"] = rectOf(dialog->_window);
			dl["textInfo"] = textInfo(dialog->_txtMessage);
			// every text the window is sized for, each measured at the dialog's text width
			dl["sizeTexts"] = Json::Value(Json::arrayValue);
			for (const std::string &t : dialog->_sizeTexts)
			{
				const TextSize size = measureText(game, t, dialog->_txtMessage->getWidth());
				Json::Value e(Json::objectValue);
				e["text"] = t;
				e["w"] = size.w;
				e["h"] = size.h;
				dl["sizeTexts"].append(e);
			}
			dl["preparingFrames"] = dialog->_preparingFrames;
		}
		resp["ok"] = true;
		return true;
	}
	return false;
}

}
