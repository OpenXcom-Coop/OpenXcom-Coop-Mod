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
#include "../Interface/Text.h"
#include "../Interface/TextButton.h"
#include "../Interface/Window.h"
#include "../Menu/PauseState.h"
#include "../Savegame/SavedBattleGame.h"
#include "../Savegame/SavedGame.h"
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
const int DESC_Y = 34;          ///< the description box: 8 lines of 8 pixels, a frame and a pixel of padding
const int DESC_W = 220;
const int DESC_H = 68;
const int COLUMN_X = 232;       ///< the buttons, beside the description
const int BUTTON_W = 80;
const int BUTTON_H = 16;
const int BUTTON_Y = 26;
const int BUTTON_PITCH = 20;
const int CONTACT_LABEL_Y = 105;
const int CONTACT_Y = 114;      ///< the contact box: one line
const int CONTACT_H = 13;
const int SHOTS_Y = 130;        ///< "SCREENSHOTS n/10"
const int SLOT_Y = 139;         ///< the ten screenshot slots
const int SLOT_PITCH = 30;
const int STATUS_Y = 160;       ///< two lines
const int HINT_Y = 177;         ///< two lines, at the bottom
const int LINES_H = 16;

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

} // namespace

/**
 * coop: one screenshot slot of the form: a frame, and the screenshot's thumbnail when the slot is filled.
 */
class FeedbackShotSlot : public InteractiveSurface
{
public:
	static const int W = 28, H = 18;
	FeedbackShotSlot(int x, int y) : InteractiveSurface(W, H, x, y), _frame(0), _filled(false), _contrast(false)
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
	/// Shows a thumbnail ((W - 2) x (H - 2) palette indices), or an empty slot for null.
	void setImage(const std::vector<Uint8> *pixels)
	{
		_filled = pixels != nullptr;
		_pixels = pixels ? *pixels : std::vector<Uint8>();
		_redraw = true;
	}
	bool isFilled() const { return _filled; }
	/// The palette index at the thumbnail's middle (slot pixel W / 2, H / 2); 0 for an empty slot.
	Uint8 centreIndex() const
	{
		return _filled && _pixels.size() == (size_t)((W - 2) * (H - 2)) ? _pixels[(H / 2 - 1) * (W - 2) + W / 2 - 1] : 0;
	}
	void draw() override
	{
		Surface::draw();
		const Uint8 frame = _frame + (_contrast ? 3 : 1);
		drawRect(0, 0, W, 1, frame);
		drawRect(0, H - 1, W, 1, frame);
		drawRect(0, 0, 1, H, frame);
		drawRect(W - 1, 0, 1, H, frame);
		if (_filled && _pixels.size() == (size_t)((W - 2) * (H - 2)))
		{
			for (int y = 0; y < H - 2; ++y)
			{
				for (int x = 0; x < W - 2; ++x)
					setPixel(1 + x, 1 + y, _pixels[y * (W - 2) + x]);
			}
		}
	}
private:
	Uint8 _frame;
	bool _filled, _contrast;
	std::vector<Uint8> _pixels;
};

namespace
{

/**
 * The question CLEAR asks: YES empties the draft, NO keeps it. Same colours as the form.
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
		_window = new Window(this, 288, 100, 16, 50, POPUP_BOTH);
		_txtQuestion = new Text(272, 48, 24, 62);
		_btnYes = new TextButton(70, 18, 64, 122);
		_btnNo = new TextButton(70, 18, 186, 122);
		SavedGame *save = _game->getSavedGame();
		if (_battle && save && save->getSavedBattle())
			setInterface("optionsMenu", false, save->getSavedBattle());
		else if (paletteSource == "menu")
			setInterface("mainMenu");
		else
			setInterface("optionsMenu");
		add(_window, "confirmDefaults", "optionsMenu");
		add(_txtQuestion, "confirmDefaults", "optionsMenu");
		add(_btnYes, "confirmDefaults", "optionsMenu");
		add(_btnNo, "confirmDefaults", "optionsMenu");
		centerAllSurfaces();
		setWindowBackground(_window, "optionsMenu");

		_txtQuestion->setAlign(ALIGN_CENTER);
		_txtQuestion->setBig();
		_txtQuestion->setWordWrap(true);
		_txtQuestion->setText(tr("STR_COOP_FEEDBACK_CLEAR_QUESTION"));

		_btnYes->setText(tr("STR_YES"));
		_btnYes->onMouseClick((ActionHandler)&FeedbackClearState::btnYesClick);
		_btnYes->onKeyboardPress((ActionHandler)&FeedbackClearState::btnYesClick, Options::keyOk);
		_btnNo->setText(tr("STR_NO"));
		_btnNo->onMouseClick((ActionHandler)&FeedbackClearState::btnNoClick);
		_btnNo->onKeyboardPress((ActionHandler)&FeedbackClearState::btnNoClick, Options::keyCancel);
		if (_battle)
			applyBattlescapeTheme("optionsMenu");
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

} // namespace

/**
 * Builds the form and fills it from the kind's draft.
 * @param kind A bug report or a feature request.
 */
FeedbackState::FeedbackState(CoopFeedback::Kind kind) : _kind(kind), _battle(false), _inited(false), _closing(false),
	_hover(nullptr)
{
	CoopFeedback::endShotMode(); // the form is back, however it was opened
	const bool bug = kind == CoopFeedback::Kind::Bug;
	_window = new Window(this, 320, 200, 0, 0);
	_txtTitle = new Text(FULL_W, 16, LEFT, TITLE_Y);
	_txtDescription = new Text(DESC_W, 9, LEFT, DESC_LABEL_Y);
	_boxDescription = new CoopTextArea(DESC_W, DESC_H, LEFT, DESC_Y, true);
	_btnAdd = new TextButton(BUTTON_W, BUTTON_H, COLUMN_X, BUTTON_Y);
	_btnClear = new TextButton(BUTTON_W, BUTTON_H, COLUMN_X, BUTTON_Y + BUTTON_PITCH);
	_btnClose = new TextButton(BUTTON_W, BUTTON_H, COLUMN_X, BUTTON_Y + 2 * BUTTON_PITCH);
	_btnSend = new TextButton(BUTTON_W, BUTTON_H, COLUMN_X, BUTTON_Y + 3 * BUTTON_PITCH);
	_txtContact = new Text(FULL_W, 9, LEFT, CONTACT_LABEL_Y);
	_boxContact = new CoopTextArea(FULL_W, CONTACT_H, LEFT, CONTACT_Y, false);
	_txtShots = new Text(FULL_W, 9, LEFT, SHOTS_Y);
	for (size_t i = 0; i < CoopFeedback::MAX_SHOTS; ++i)
		_slots.push_back(new FeedbackShotSlot(LEFT + (int)i * SLOT_PITCH, SLOT_Y));
	_txtStatus = new Text(FULL_W, LINES_H, LEFT, STATUS_Y);
	_txtHint = new Text(FULL_W, LINES_H, LEFT, HINT_Y);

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
	add(_txtContact, "text", "videoMenu");
	add(_boxContact, "button", "optionsMenu");
	add(_txtShots, "text", "videoMenu");
	for (FeedbackShotSlot *slot : _slots)
		add(slot, "button", "optionsMenu");
	add(_btnAdd, "button", "optionsMenu");
	add(_btnClear, "button", "optionsMenu");
	add(_btnClose, "button", "optionsMenu");
	add(_btnSend, "button", "optionsMenu");
	add(_txtStatus, "text", "videoMenu");
	add(_txtHint, "tooltip", "optionsMenu");
	centerAllSurfaces();
	setWindowBackground(_window, "optionsMenu");

	_txtTitle->setBig();
	_txtTitle->setAlign(ALIGN_CENTER);
	_txtTitle->setText(tr(bug ? "STR_COOP_FEEDBACK_TITLE_BUG" : "STR_COOP_FEEDBACK_TITLE_FEATURE"));
	_txtDescription->setText(tr(bug ? "STR_COOP_FEEDBACK_DESCRIPTION_BUG" : "STR_COOP_FEEDBACK_DESCRIPTION_FEATURE"));
	_txtContact->setText(tr(bug ? "STR_COOP_FEEDBACK_CONTACT_BUG" : "STR_COOP_FEEDBACK_CONTACT_FEATURE"));
	_txtStatus->setWordWrap(true);
	_txtHint->setWordWrap(true);

	const CoopFeedback::Draft &d = CoopFeedback::draft(kind);
	_boxDescription->setMaxLength(CoopFeedback::MAX_DESCRIPTION);
	_boxDescription->setText(d.description);
	_boxDescription->onChange((ActionHandler)&FeedbackState::textChange);
	_boxContact->setMaxLength(CoopFeedback::MAX_CONTACT);
	_boxContact->setText(d.contact);
	_boxContact->onChange((ActionHandler)&FeedbackState::textChange);
	_seenDescription = d.description;
	_seenContact = d.contact;

	_btnAdd->setText(tr("STR_COOP_FEEDBACK_ADD_SCREENSHOT"));
	_btnAdd->onMouseClick((ActionHandler)&FeedbackState::btnAddClick);
	_btnClear->setText(tr("STR_COOP_FEEDBACK_CLEAR"));
	_btnClear->onMouseClick((ActionHandler)&FeedbackState::btnClearClick);
	_btnClose->setText(tr("STR_COOP_FEEDBACK_CLOSE"));
	_btnClose->onMouseClick((ActionHandler)&FeedbackState::btnCloseClick);
	_btnClose->onKeyboardPress((ActionHandler)&FeedbackState::btnCloseClick, Options::keyCancel);
	_btnSend->setText(tr("STR_COOP_FEEDBACK_SEND"));
	_btnSend->onMouseClick((ActionHandler)&FeedbackState::btnSendClick);
	for (FeedbackShotSlot *slot : _slots)
	{
		slot->onMouseClick((ActionHandler)&FeedbackState::slotClick);
		slot->onMouseIn((ActionHandler)&FeedbackState::controlIn);
		slot->onMouseOut((ActionHandler)&FeedbackState::controlOut);
	}
	for (InteractiveSurface *control : std::vector<InteractiveSurface *>{_boxDescription, _boxContact, _btnAdd, _btnClear, _btnClose, _btnSend})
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
	syncFromDraft();
	refreshLines();
	_inited = true;
}

void FeedbackState::think()
{
	State::think();
	syncFromDraft();
	refreshLines();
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
 * Takes what changed in the draft since the form last looked: the texts (a send that succeeded empties them), the
 * screenshots, and whether the draft is being sent (the boxes are read-only then).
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
		_shownShots = files;
		for (auto it = _thumbs.begin(); it != _thumbs.end();)
		{
			if (std::find(files.begin(), files.end(), it->first) == files.end())
				it = _thumbs.erase(it);
			else
				++it;
		}
		for (size_t i = 0; i < _slots.size(); ++i)
			_slots[i]->setImage(i < files.size() ? &thumbnail(files[i]) : nullptr);
	}
	const bool sending = CoopFeedback::isSending(_kind);
	if (_boxDescription->isReadOnly() != sending)
		_boxDescription->setReadOnly(sending);
	if (_boxContact->isReadOnly() != sending)
		_boxContact->setReadOnly(sending);
}

/**
 * The thumbnail of a screenshot: the picture shrunk to the slot (each pixel taken from the middle of its part of the
 * picture) in the form's palette. A palette PNG maps its colours through a table; any other PNG takes the nearest
 * palette colour of each pixel. Colour 0 is left out, because it is transparent. A file that cannot be read gives
 * an empty picture.
 */
const std::vector<Uint8> &FeedbackState::thumbnail(const std::string &file)
{
	auto found = _thumbs.find(file);
	if (found != _thumbs.end())
		return found->second;
	const int tw = FeedbackShotSlot::W - 2, th = FeedbackShotSlot::H - 2;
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
		return tr("STR_COOP_FEEDBACK_HINT_DESCRIPTION");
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
	for (size_t i = 0; i < _slots.size(); ++i)
	{
		if (control == _slots[i])
		{
			if (i < _shownShots.size())
				return tr("STR_COOP_FEEDBACK_HINT_THUMBNAIL");
			return std::string();
		}
	}
	return std::string();
}

/**
 * The hint line: help for the control under the mouse, or for the focused box when the mouse is over nothing with
 * help. The status line: "Sending..." while the draft is being sent, else the form's own line (a missing
 * description, a full report), else the draft's status (sent, failed and why, screenshots too large).
 */
void FeedbackState::refreshLines()
{
	std::string hint = hintFor(_hover);
	if (hint.empty())
		hint = hintFor(focusedBox());
	if (hint != _txtHint->getText())
		_txtHint->setText(hint);

	std::string status;
	if (CoopFeedback::isSending(_kind))
		status = tr("STR_COOP_FEEDBACK_SENDING");
	else if (!_message.empty())
		status = _message;
	else
		status = CoopFeedback::statusText(_kind, _game->getLanguage());
	if (status != _txtStatus->getText())
		_txtStatus->setText(status);

	const std::string shots = tr("STR_COOP_FEEDBACK_SCREENSHOTS").arg((int)_shownShots.size());
	if (shots != _txtShots->getText())
		_txtShots->setText(shots);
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
	_message.clear();
	refreshLines();
}

/**
 * ADD SCREENSHOT: refused with a line on the status line when the report is full or no screenshot key is bound.
 * Otherwise the draft is saved, screenshot mode starts and the form closes, with the pause menu under it when there is
 * one, so the player can go to the screen to attach.
 */
void FeedbackState::btnAddClick(Action *)
{
	if (_closing || CoopFeedback::isSending(_kind))
		return;
	_message.clear();
	if (CoopFeedback::draft(_kind).shots.size() >= CoopFeedback::MAX_SHOTS)
	{
		_message = tr("STR_COOP_FEEDBACK_FULL");
		refreshLines();
		return;
	}
	if (Options::keyScreenshot == SDLK_UNKNOWN)
	{
		_message = tr("STR_COOP_FEEDBACK_NO_SCREENSHOT_KEY");
		refreshLines();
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
	_message.clear();
	syncFromDraft();
	refreshLines();
}

void FeedbackState::btnCloseClick(Action *)
{
	if (_closing)
		return;
	_closing = true;
	CoopFeedback::saveDraft(_kind);
	_game->popState();
}

/**
 * SEND: a blank description sends nothing and asks for one; otherwise the draft goes to the report relay and the
 * form is read-only until the answer.
 */
void FeedbackState::btnSendClick(Action *)
{
	if (_closing || CoopFeedback::isSending(_kind))
		return;
	CoopFeedback::setText(_kind, _boxDescription->getText(), _boxContact->getText());
	_message.clear();
	const CoopFeedback::SendResult r = CoopFeedback::send(_game, _kind);
	if (r == CoopFeedback::SendResult::Blank)
	{
		_message = tr(_kind == CoopFeedback::Kind::Bug ? "STR_COOP_FEEDBACK_NEED_DESCRIPTION_BUG"
			: "STR_COOP_FEEDBACK_NEED_DESCRIPTION_FEATURE");
	}
	syncFromDraft();
	refreshLines();
}

void FeedbackState::slotClick(Action *action)
{
	if (_closing || CoopFeedback::isSending(_kind))
		return;
	for (size_t i = 0; i < _slots.size(); ++i)
	{
		if (action->getSender() == _slots[i] && i < _shownShots.size())
		{
			if (CoopFeedback::removeShot(_kind, i))
				_message.clear();
			syncFromDraft();
			refreshLines();
			return;
		}
	}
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

FeedbackLift::FeedbackLift(Game *game, const std::function<bool(State *)> &under) : _game(game), _lifted(false),
	_kind(CoopFeedback::Kind::Bug)
{
	if (!game || game->getStates().size() < 2)
		return;
	FeedbackState *form = dynamic_cast<FeedbackState *>(game->getStates().back());
	if (!form || form->_closing)
		return;
	State *below = *std::next(game->getStates().rbegin());
	if (under && !under(below))
		return;
	_kind = form->getKind();
	form->_closing = true;
	CoopFeedback::saveDraft(_kind);
	game->popState();
	_lifted = true;
	Log(LOG_INFO) << "[coop-feedback] form closed while " << bareName(below) << " under it closes";
}

FeedbackLift::~FeedbackLift()
{
	if (!_lifted)
		return;
	_game->pushState(new FeedbackState(_kind));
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
	r["title"] = _txtTitle->getText();
	r["descriptionLabel"] = _txtDescription->getText();
	r["contactLabel"] = _txtContact->getText();
	r["shotsText"] = _txtShots->getText();
	r["hint"] = _txtHint->getText();
	r["status"] = _txtStatus->getText();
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
	Json::Value slots(Json::arrayValue);
	int filled = 0;
	for (size_t i = 0; i < _slots.size(); ++i)
	{
		const FeedbackShotSlot *slot = _slots[i];
		Json::Value s(Json::objectValue);
		s["index"] = (int)i;
		s["filled"] = slot->isFilled();
		s["file"] = i < _shownShots.size() ? _shownShots[i] : std::string();
		s["rect"] = rectOf(slot);
		if (slot->isFilled())
		{
			// the thumbnail's middle pixel, as the palette shows it (read from the image the slot draws, so a
			// probe before the next frame sees it too)
			const SDL_Color &c = getPalette()[slot->centreIndex()];
			s["centre"].append(c.r);
			s["centre"].append(c.g);
			s["centre"].append(c.b);
		}
		filled += slot->isFilled() ? 1 : 0;
		slots.append(s);
	}
	r["slots"] = slots;
	r["filled"] = filled;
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
	const std::pair<const char *, Text *> texts[] = {{"title", _txtTitle}, {"descriptionLabel", _txtDescription},
		{"contactLabel", _txtContact}, {"shotsText", _txtShots}, {"status", _txtStatus}, {"hint", _txtHint}};
	for (const auto &t : texts)
		labels[t.first] = rectOf(t.second);
	r["textRects"] = labels;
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
		// The topmost form (of `kind`, when given): its texts, boxes, slots, buttons, hint and status lines.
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
		}
		resp["ok"] = true;
		return true;
	}
	return false;
}

}
