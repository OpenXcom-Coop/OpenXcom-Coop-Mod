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
 * along with OpenXcom.  If not, see <http://www.gnu.org/licenses/>.
 */
#include "../Engine/State.h"
#include "../CoopMod/SharedEcon.h"
#include <cstdint>

namespace OpenXcom
{

class BaseView;
class MiniBaseView;
class Text;
class TextButton;
class TextEdit;
class Base;
class Globe;

/**
 * Basescape screen that shows a base's layout
 * and lets the player manage their bases.
 */
class BasescapeState : public State
{
private:
	BaseView *_view;
	MiniBaseView *_mini;
	Text *_txtFacility, *_txtLocation, *_txtFunds, *_txtBaseOwner;
	TextEdit *_edtBase;
	bool _typingName = false;       // coop: the name field has the keyboard
	std::string _nameBeforeTyping;  // coop: the base's name when it got it
	TextButton *_btnNewBase, *_btnBaseInfo, *_btnSoldiers, *_btnCrafts, *_btnFacilities, *_btnResearch, *_btnManufacture, *_btnTransfer, *_btnPurchase, *_btnSell, *_btnGeoscape;
	Base *_base;
	// issue #124: true only when THIS state created _base as a temporary blank base
	// (the "no bases" edge case in setBase). The destructor deletes _base iff this is
	// set - never via a "is _base in getBases()" heuristic, which a SHARED world
	// restream defeats (it replaces the whole base list, so a borrowed real _base is
	// no longer found and would be wrongly deleted -> double free).
	bool _ownsBase = false;
	Globe *_globe;
	/// Live refresh. This screen is the funds header + the facility grid,
	/// and both move under a peer's shared_apply.
	SharedEcon::ScreenRefresh _sharedRefresh;
	/// Re-reads the shared world into the funds label / base view.
	void sharedRefresh();
	/// Recalculate menu permissions whenever the displayed base changes.
	void updateBaseAccessButtons();
	/// Is this the partner's base, shown to a Separate player who has no own base left?
	bool isPartnerBaseWithoutOwnBase() const;
	/// Show the wallet belonging to the displayed base owner in Separate, or the player's own without an own base.
	void updateFundsLabel();
public:
	/// Creates the Basescape state.
	BasescapeState(Base *base, Globe *globe);
	/// Cleans up the Basescape state.
	~BasescapeState();
	/// Updates the base stats.
	void init() override;
	/// Runs the timers and handles popups.
	void think() override;
	/// Sets a new base to display.
	void setBase(Base *base);
	/// Handler for clicking the Build New Base button.
	void btnNewBaseClick(Action *action);
	/// Handler for clicking the Base Information button.
	void btnBaseInfoClick(Action *action);
	/// Handler for clicking the Soldiers button.
	void btnSoldiersClick(Action *action);
	/// Handler for clicking the Equip Craft button.
	void btnCraftsClick(Action *action);
	/// Handler for clicking the Build Facilities button.
	void btnFacilitiesClick(Action *action);
	/// Handler for clicking the Research button.
	void btnResearchClick(Action *action);
	/// Handler for clicking the Manufacture button.
	void btnManufactureClick(Action *action);
	/// Handler for clicking the Purchase/Hire button.
	void btnPurchaseClick(Action *action);
	/// Handler for clicking the Sell/Sack button.
	void btnSellClick(Action *action);
	/// Handler for clicking the Transfer button.
	void btnTransferClick(Action *action);
	/// Handler for clicking the Geoscape button.
	void btnGeoscapeClick(Action *action);
	/// Handler for clicking the base view.
	void viewLeftClick(Action *action);
	/// Handler for right clicking the base view.
	void viewRightClick(Action *action);
	/// Handler for middle clicking the base view.
	void viewMiddleClick(Action *action);
	/// Handler for hovering the base view.
	void viewMouseOver(Action *action);
	/// Handler for hovering out of the base view.
	void viewMouseOut(Action *action);
	/// Handler for clicking the mini base view (left button).
	void miniLeftClick(Action *action);
	/// Handler for clicking the mini base view (right button).
	void miniRightClick(Action *action);
	/// Moves the base at <baseIndex> one place left in the base list (the
	/// mini-base strip's right-click action).
	void moveBaseLeft(size_t baseIndex);
	/// Handler for changing the text on the Name edit.
	void edtBaseChange(Action *action);
	/// Handler for pressing a base selection hotkey.
	void handleKeyPress(Action *action);
	/// Test automation: rename the displayed base via the real edtBaseChange path.
	void harnessRename(const std::string &name);
	/// Test automation: the funds header text (a constructor/init-time cache; only
	/// changes when the screen is rebuilt, so it proves a live SHARED refresh landed).
	std::string harnessFundsText() const;
	int64_t harnessDisplayedFunds() const;
	/// Test automation: inspect the real Basescape menu after selecting a base.
	bool harnessButtonVisible(const std::string &button) const;
	bool harnessBaseOwnerVisible() const;
	std::string harnessBaseOwnerText() const;
	std::string harnessBaseName() const;
	bool harnessForeignBase() const;
	int harnessMiniBorderColor(const std::string &baseName) const;
	int harnessMiniDisplaySlot(const std::string &baseName) const;
};

}
