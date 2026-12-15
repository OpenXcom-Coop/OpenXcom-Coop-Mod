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

class CoopTextArea;
class FeedbackShotSlot;
class Game;
class Surface;
class Text;
class TextButton;
class Window;

/**
 * coop: the bug report or feature request form, one full screen per kind.
 *
 * It shows the kind's draft (CoopFeedback): a description box (focused when the form opens), a one-line contact
 * box, the screenshots as ten slots, the buttons ADD SCREENSHOT, CLEAR, CLOSE and SEND, a status line and, at the
 * bottom, a hint for the control under the mouse (or, with none, for the focused box). Every change of the text
 * goes to the draft at once, which writes it to disk within a second; closing the form keeps the draft.
 *
 * Keys: Tab moves the keyboard between the two boxes, Escape closes the form from anywhere, Enter adds a line break
 * in the description and does nothing in the contact box. A click on a filled slot removes that screenshot. CLEAR
 * asks first. While the kind's draft is being sent the form is read-only and says so; when the send ends a sent
 * draft empties the form and a failed one stays with the reason.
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
	/// Handler for CLOSE and Escape.
	void btnCloseClick(Action *action);
	/// Handler for SEND.
	void btnSendClick(Action *action);
	/// Handler for a click on a screenshot slot: removes that screenshot.
	void slotClick(Action *action);
	/// Handler for a change of either box's text.
	void textChange(Action *action);
	/// Handlers for the mouse entering and leaving a control with a hint.
	void controlIn(Action *action);
	void controlOut(Action *action);
	/// The answer YES to the CLEAR question: empties the draft and the form.
	void clearConfirmed();

	/// The form of @a kind on the screen stack, the topmost one; null when there is none.
	static FeedbackState *find(Game *game, CoopFeedback::Kind kind);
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
	Text *_txtTitle, *_txtDescription, *_txtContact, *_txtShots, *_txtStatus, *_txtHint;
	CoopTextArea *_boxDescription, *_boxContact;
	std::vector<FeedbackShotSlot *> _slots;
	TextButton *_btnAdd, *_btnClear, *_btnClose, *_btnSend;
	Surface *_hover;
	std::string _message;          ///< a line the form itself shows on the status line (e.g. a missing description)
	std::string _seenDescription;  ///< the draft's texts as the form last took them
	std::string _seenContact;
	std::vector<std::string> _shownShots;            ///< the screenshot files the slots show, in order
	std::map<std::string, std::vector<Uint8> > _thumbs; ///< a slot's pixels per screenshot file

	/// Takes the draft's texts and screenshots when they changed, and the send status.
	void syncFromDraft();
	/// Builds the thumbnail of a screenshot file in the form's palette.
	const std::vector<Uint8> &thumbnail(const std::string &file);
	/// The hint for a control; empty when it has none.
	std::string hintFor(Surface *control) const;
	/// Updates the hint line and the status line.
	void refreshLines();
	/// The box that has the keyboard, or null.
	CoopTextArea *focusedBox() const;
	/// The form's state for the test probe.
	Json::Value describe();
};

/**
 * coop: keeps the player's report form on top while co-op code closes the window under it.
 *
 * The player can open the form over any screen, a co-op dialog included. Some co-op messages close a dialog only when
 * it is the top screen ("Saving...", "Connecting...", a hold, the wait for the second player), some close the popups
 * that hold a deleted base or craft, and some dialogs close the screen under them as they are built. With the form on
 * top, those would leave the dialog up or close the form in its place. A lift closes a form that is on top when the
 * screen right under it is one @a under accepts (any screen when @a under is empty), so the code that follows sees the
 * screens as they would be without the form; when the lift ends, the form opens again on top with its draft (the
 * description has the keyboard, the caret at the end of the text). A dialog pushed after that goes over the form.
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
private:
	Game *_game;
	bool _lifted;
	CoopFeedback::Kind _kind;
};

}
