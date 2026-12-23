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
#include <functional>
#include <map>
#include <string>
#include <vector>
#include <json/json.h>
#include "../Engine/State.h"
#include "CoopFeedback.h"

namespace OpenXcom
{

class ArrowButton;
class CoopTextArea;
class FeedbackShotNumber;
class FeedbackShotPreview;
class FeedbackStrip;
class Game;
class Surface;
class Text;
class TextButton;
class Window;

/**
 * coop: the bug report or feature request form, one full screen per kind.
 *
 * It shows the kind's draft (CoopFeedback): a description box (focused when the form opens) with, to its right, the
 * screenshot count, one screenshot at a time (its number over it, arrows at its sides that go through the
 * screenshots when there are two or more) and ADD SCREENSHOT; under them a one-line contact box, a hint for the
 * control under the mouse (or, with none, for the focused box), and the buttons CLEAR, SAVE AND CLOSE and SEND in
 * one row. Every change of the text goes to the draft at once, which writes it to disk within a second; closing
 * the form keeps the draft.
 *
 * Keys: Tab moves the keyboard between the two boxes, Escape closes the form from anywhere, Enter adds a line break
 * in the description and does nothing in the contact box. With the mouse on the screenshot a strip says that a click
 * deletes it, and a click does, at once. CLEAR asks first. A refused action (SEND with no description, ADD
 * SCREENSHOT with a full report or no screenshot key, a screenshot too large to add) says why in a small dialog with
 * OK. SEND opens a small dialog that follows the send (preparing, sending, then thanks or why it failed) with one
 * button, RETURN TO GAME, which closes the dialog, the form and the pause menu under it at any time; the send goes
 * on, and when it ends with no form of its kind open a corner notice gives the result. A sent draft is emptied, a
 * failed one kept. A form opened while its draft is being sent is read-only and under the same dialog.
 *
 * Colours: the battle palette and theme when a battle is on the screen stack, the geoscape palette when a game is
 * loaded, otherwise the main menu's. The form never needs a loaded game.
 */
class FeedbackState : public State
{
public:
	/// Creates the form for the kind's draft.
	FeedbackState(CoopFeedback::Kind kind);
	/// Saves the draft.
	~FeedbackState() override;
	/// Sets the battle theme when needed and brings the form up to date with the draft.
	void init() override;
	/// Follows the draft: its texts, screenshots and send status.
	void think() override;
	/// Tab moves the keyboard between the boxes; at most one box has it.
	void handle(Action *action) override;

	/// The kind this form edits.
	CoopFeedback::Kind getKind() const { return _kind; }

	/// Handler for ADD SCREENSHOT.
	void btnAddClick(Action *action);
	/// Handler for CLEAR: asks first.
	void btnClearClick(Action *action);
	/// Handler for SAVE AND CLOSE and Escape.
	void btnCloseClick(Action *action);
	/// Handler for SEND.
	void btnSendClick(Action *action);
	/// Handlers for the arrows: the screenshot before or after the shown one (the first follows the last).
	void btnPreviousClick(Action *action);
	void btnNextClick(Action *action);
	/// Handler for a click on the shown screenshot: removes it.
	void previewClick(Action *action);
	/// Handler for a change of either box's text.
	void textChange(Action *action);
	/// Handlers for the mouse entering and leaving a control with a hint.
	void controlIn(Action *action);
	void controlOut(Action *action);
	/// The answer YES to the CLEAR question: empties the draft and the form.
	void clearConfirmed();
	/// Shows @a text in a small dialog over the form with one OK button.
	void showMessage(const std::string &text);
	/// RETURN TO GAME on the send dialog (already closed): closes the form and a pause menu right under it.
	void returnToGame();
	/// Saves the draft as the form closes; a corner notice says so when it cannot be written.
	void saveOnClose();
	/// One of the form's own dialogs is now over it: the hint line is blank until the form is on top again.
	void dialogOpened();

	/// The form of @a kind on the screen stack, the topmost one; null when there is none.
	static FeedbackState *find(Game *game, CoopFeedback::Kind kind);
	/// Is @a state a report form or one of its own dialogs (the CLEAR question, a message, a send's progress)?
	static bool isFormScreen(const State *state);
	/// Opens the form of @a kind: nothing when it is on top already; it replaces the other kind's form when that
	/// is on top.
	static void open(Game *game, CoopFeedback::Kind kind);

	/// Test hooks: feedback_open {kind} and feedback_form_state. True when @a cmd was one of them.
	static bool executeTestCommand(Game *game, const std::string &cmd, const Json::Value &req, Json::Value &resp);

private:
	friend class FeedbackLift;
	CoopFeedback::Kind _kind;
	bool _battle, _inited, _closing;
	std::string _paletteSource;    ///< "battle", "game" or "menu": where the form's colours come from
	Window *_window;
	Text *_txtTitle, *_txtDescription, *_txtContact, *_txtShots, *_txtHint, *_txtStrip;
	FeedbackShotNumber *_txtNumber;
	CoopTextArea *_boxDescription, *_boxContact;
	FeedbackShotPreview *_preview;
	FeedbackStrip *_strip;
	ArrowButton *_btnPrevious, *_btnNext;
	TextButton *_btnAdd, *_btnClear, *_btnClose, *_btnSend;
	Surface *_hover;
	std::string _seenDescription;  ///< the draft's texts as the form last took them
	std::string _seenContact;
	std::vector<std::string> _shownShots;            ///< the draft's screenshot files as the form last took them
	int _shown;                                      ///< the index of the screenshot shown, -1 with none
	std::map<std::string, std::vector<Uint8> > _thumbs; ///< the preview's pixels per screenshot file

	/// Takes the draft's texts and screenshots when they changed, and the send status.
	void syncFromDraft();
	/// Builds the preview of a screenshot file in the form's palette.
	const std::vector<Uint8> &thumbnail(const std::string &file);
	/// Shows the screenshot at @a index (-1: none) with its number, the arrows and the delete strip.
	void showShot(int index);
	/// The hint for a control; empty when it has none.
	std::string hintFor(Surface *control) const;
	/// Updates the hint line (blank under the form's own dialogs), the count and the delete strip.
	void refreshLines();
	/// The shot number in the count's colour with an outline in the darkest one, "Click to delete" in the hint's.
	void refreshColors();
	/// The box that has the keyboard, or null.
	CoopTextArea *focusedBox() const;
	/// The form's state for the test probe.
	Json::Value describe();
};

/**
 * coop: keeps the player's report form on top while co-op code closes the window under it.
 *
 * The player can open the form over any screen, a co-op dialog included. Some co-op messages close a dialog only when
 * it is the top screen ("Connecting...", a hold, the wait for the second player), some close the popups
 * that hold a deleted base or craft, and some dialogs close the screen under them as they are built. With the form on
 * top, those would leave the dialog up or close the form in its place. The form and the dialogs it opened over itself
 * (the CLEAR question, a message, a send's progress) count as one block. A lift closes that block when it is on top and
 * the screen right under it is one @a under accepts (any screen when @a under is empty), so the code that follows sees
 * the screens as they would be without the form; when the lift ends, the form opens again on top with its draft (the
 * description has the keyboard, the caret at the end of the text), and a send's progress dialog with it, showing where
 * the send is now (the send itself never stops). The CLEAR question and a message do not come back: nothing was done
 * by them yet. A dialog pushed after that goes over the form.
 */
class FeedbackLift
{
public:
	FeedbackLift(Game *game, const std::function<bool(State *)> &under);
	/// Opens the form again on top when it was closed.
	~FeedbackLift();
	FeedbackLift(const FeedbackLift &) = delete;
	FeedbackLift &operator=(const FeedbackLift &) = delete;
	/// Did the lift close a form?
	bool lifted() const { return _lifted; }
	/// Pops the top screen as if no report form were over it: a form on top closes first and opens again after the pop.
	static void popUnderForm(Game *game);
	/// How many screens at the top of the stack are a report form and the dialogs over it; 0 when the top is not.
	static size_t blockSize(Game *game);
private:
	/// A screen the lift closed and opens again: a form, or a send's progress dialog over the form before it.
	struct Reopen
	{
		bool form;
		CoopFeedback::Kind kind;
		int phase;
	};
	Game *_game;
	bool _lifted;
	std::vector<Reopen> _reopen; ///< bottom to top
};

}
