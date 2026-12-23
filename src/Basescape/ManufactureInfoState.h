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
#include "../Engine/TouchState.h"

namespace OpenXcom
{

class Base;
class Window;
class Text;
class ArrowButton;
class TextButton;
class ToggleTextButton;
class RuleManufacture;
class Production;
class Timer;
class InteractiveSurface;

/**
 * Screen that allows changing of Production settings (assigned engineer, units to build).
 */
class ManufactureInfoState : public TouchState
{
private:
	Base * _base;
	bool coopHoldsGoneBase() const override { return coopBaseGone(_base) || (_shared && !_item && !coopRunning()); } // coop
	RuleManufacture * _item;
	Production * _production;
	Window * _window;
	ArrowButton * _btnUnitInfinity, * _btnUnitMinimum;
	ArrowButton * _btnUnitUp, * _btnUnitDown, * _btnEngineerUp, * _btnEngineerDown;
	TextButton * _btnStop, * _btnOk;
	Text * _txtTitle, * _txtAvailableEngineer, * _txtAvailableSpace, * _txtHoursPerUnit, * _txtMonthlyProfit;
	Text * _txtAllocatedEngineer, * _txtUnitToProduce, * _txtUnitUp, * _txtUnitDown, * _txtEngineerUp, * _txtEngineerDown, * _txtAllocated, * _txtTodo;
	ToggleTextButton *_btnSell;
	ToggleTextButton *_btnFallback;
	Timer * _timerMoreEngineer, * _timerMoreUnit, * _timerLessEngineer, * _timerLessUnit;
	InteractiveSurface *_surfaceEngineers, *_surfaceUnits;
	int _producedItemsValue;
	/// Caches static data for monthly profit calculations
	void initProfitInfo ();
	/// Calculates the monthly change in funds due to the job
	int getMonthlyNetFunds () const;
	/// Handler for the Sell button.
	void btnSellClick (Action * action);
	/// Handler for the Stop button.
	void btnStopClick (Action * action);
	/// Handler for the OK button.
	void btnOkClick (Action * action);
	/// Adds given number of engineers to the project if possible.
	void moreEngineer(int change);
	/// Handler for pressing the more engineer button.
	void moreEngineerPress(Action * action);
	/// Handler for releasing the more engineer button.
	void moreEngineerRelease(Action * action);
	/// Handler for clicking the more engineer button.
	void moreEngineerClick(Action * action);
	/// Adds given number of units to produce to the project if possible.
	void moreUnit(int change);
	/// Handler for pressing the more unit button.
	void moreUnitPress(Action * action);
	/// Handler for releasing the more unit button.
	void moreUnitRelease(Action * action);
	/// Handler for clicking the more unit button.
	void moreUnitClick(Action * action);
	void infinityUnitClick(Action* action);
	/// Removes the given number of engineers from the project if possible.
	void lessEngineer(int change);
	/// Handler for pressing the less engineer button.
	void lessEngineerPress(Action * action);
	/// Handler for releasing the less engineer button.
	void lessEngineerRelease(Action * action);
	/// Handler for clicking the less engineer button.
	void lessEngineerClick(Action * action);
	/// Removes the given number of units to produce from the project if possible.
	void lessUnit(int change);
	/// Handler for pressing the less unit button.
	void lessUnitPress(Action * action);
	/// Handler for releasing the less unit button.
	void lessUnitRelease(Action * action);
	/// Handler for clicking the less unit button.
	void lessUnitClick(Action * action);
	void minimumUnitClick(Action* action);
	/// Adds one engineer to the production (if possible).
	void onMoreEngineer();
	/// Removes one engineer from the production (if possible).
	void onLessEngineer();
	/// Handler for using the mouse wheel on the Engineer-part of the screen.
	void handleWheelEngineer(Action *action);
	/// Increases count of number of units to make.
	void onMoreUnit();
	/// Decreases count of number of units to make (if possible).
	void onLessUnit();
	/// Handler for using the mouse wheel on the Unit-part of the screen.
	void handleWheelUnit(Action *action);
	/// Updates display of assigned/available engineers and workshop space.
	void setAssignedEngineer();
	/// Runs state functionality every cycle.
	void think() override;
	/// Builds the User Interface.
	void buildUi();
	/// Helper to exit the State.
	void exitState();
	// coop: true in a one-world campaign. The screen then edits its own copy of the
	// production, which is not in the base: what nobody has confirmed is not part of the
	// world. OK/Stop submit a man_start/man_alloc/man_cancel command.
	bool _shared;
	/// coop: the numbers of the running production that this screen last took over.
	int _sharedOrigEngineers, _sharedOrigAmount;
	bool _sharedOrigInfinite, _sharedOrigSell, _sharedOrigFallback;
	void coopSee(const Production *running);
	/// coop: the running production this screen edits, as the base has it; null for a new or a stopped one.
	const Production *coopRunning() const;
	/// coop: takes over what the running production became while this screen is open.
	void coopFollowRunning();
	/// The numbers of the base with this screen's production counted in, whether the base holds it or not.
	int availableEngineers() const;
	int freeWorkshops() const;
	int freeHangars() const;
public:
	/// Creates the State (new production).
	ManufactureInfoState(Base * base, RuleManufacture * _item);
	/// Creates the State (modify production).
	ManufactureInfoState(Base * base, Production * production);
	/// Cleans up the state
	~ManufactureInfoState();
	/// Test harness (SHARED): set engineers (vanilla-capped) + qty and confirm
	/// (btnOkClick) - exercises the real "start production" submit path.
	bool harnessStart(int engineers, int qty);
	/// Test harness: put this many more engineers on the project, as the arrow does, without OK.
	void harnessAssign(int engineers) { moreEngineer(engineers); }
	/// Resets state.
	void init() override;
};

}
