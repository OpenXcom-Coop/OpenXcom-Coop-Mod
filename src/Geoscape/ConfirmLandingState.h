#pragma once
/*
 * Copyright 2010-2016 OpenXcom Developers.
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
 * along with OpenXcom.  If not, see <http:///www.gnu.org/licenses/>.
 */
#include "../Engine/State.h"

namespace OpenXcom
{

class Window;
class Text;
class TextButton;
class Craft;
class Texture;
class Surface;

/**
 * Window that allows the player
 * to confirm a craft landing at its destination.
 */
class ConfirmLandingState : public State
{
private:
	Craft *_craft;
	Window *_window;
	Texture *_missionTexture, *_globeTexture;
	int _shade;
	// Landing broker: this dialog is the BROKERED copy, shown on the seat
	// that commanded the craft rather than on the host. It only ASKS - both
	// buttons report the answer home (land_reply) and mutate nothing locally; the
	// host still owns the world and generates the battle.
	bool _sharedBroker;
	int _question = 0;    // the number of the brokered question
	bool _closed = false; // the brokered question was decided without this player
	Text *_txtMessage, *_txtBegin;
	TextButton *_btnYes, *_btnNo, *_btnStartCoop;
	Surface *_sprite;
	// Reports this player's answer to the brokered question and closes the window.
	void answerBrokered(bool yes, bool patrol);
	// Checks the starting condition
	std::string checkStartingCondition();
public:
	/// The craft this dialog asks about.
	Craft* getCraft() const { return _craft; }
	/// Creates the Confirm Landing state.
	ConfirmLandingState(Craft *craft, Texture *missionTexture, Texture *globeTexture, int shade, bool sharedBroker = false);
	Craft* coopHeldCraft() const { return _craft; } // coop: for GeoscapeState::coopHeldCrafts
	/// Cleans up the Confirm Landing state.
	~ConfirmLandingState();
	/// initialize the state, make a sanity check.
	void init() override;
	/// A brokered copy closes itself once the question is decided.
	void think() override;
	/// Is this a brokered copy: a question that several players may be asked?
	bool isBrokered() const { return _sharedBroker; }
	/// Sets the number of the brokered question that this window asks.
	void setQuestion(int number) { _question = number; }
	/// Closes this window as soon as it is on top.
	void closeBrokered() { _closed = true; }
	/// Handler for clicking the Yes button.
	void btnYesClick(Action *action);
	/// Handler for clicking the No button.
	void btnNoClick(Action *action);
	void btnStartCoop(Action *action);
	/// Handler for pressing/releasing CTRL.
	void togglePatrolButton(Action *action);
	void startCoopMission();
};

}
