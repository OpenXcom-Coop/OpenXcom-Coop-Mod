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
#include <string>
#include <vector>

namespace OpenXcom
{

class TextButton;
class Window;
class Text;
class Base;
class Ufo;
class TextList;
class GeoscapeState;
class Timer;
class RuleBaseFacility;

enum BaseDefenseActionType { BDA_NONE, BDA_FIRE, BDA_RESOLVE, BDA_DESTROY, BDA_END };

/// coop: one shot of a base defence the host rolled; both machines play it.
struct BaseDefenseShot
{
	/// 0 no ammo, 1 missed, 2 hit.
	int result;
	/// The hit took the UFO's shield down.
	bool shieldDown;
};

/// coop: what both machines need to draw one base defence and to play the host's result.
struct BaseDefenseView
{
	/// The attacking UFO's co-op id: names this attack on both machines.
	int attack = 0;
	/// The title's base name, and the UFO's type, race and mission for the preview and its extra rows.
	std::string baseName, ufoType, race, mission;
	/// The extra rows (craft type, race, mission) show with the preview.
	bool extraInfo = false;
	/// The base's defence facility types, in firing order.
	std::vector<std::string> defenseTypes;
	/// The base's grav shields: each one adds a round of fire.
	int gravShields = 0;
	/// The X-COM player's machine, the only one that chooses Fire! or Let them in...: 0 the host, 1 the partner.
	int xcomSeat = 0;
	/// The host rolled the shots; the X-COM player let them in; the shots destroyed the UFO.
	bool rolled = false, skipped = false, destroyed = false;
	/// The host's shots, in firing order.
	std::vector<BaseDefenseShot> shots;
	/// The UFO's damage, shield and status after the shots.
	int ufoDamage = 0, ufoShield = 0, ufoStatus = 0;
};

/**
 * Base Defense Screen for when ufos try to attack.
 */
class BaseDefenseState : public State
{
private:
	TextButton *_btnOk;
	TextButton *_btnStart, *_btnAbort;
	Window *_window;
	InteractiveSurface *_preview;
	Text *_txtTitle, *_txtInit;
	TextList *_lstDefenses;
	Base *_base;
	Ufo *_ufo;
	int _thinkcycles, _row, _passes, _gravShields, _defenses, _attacks, _explosionCount;
	BaseDefenseActionType _action;
	Timer *_timer;
	GeoscapeState *_state;
	bool applyDamage(const RuleBaseFacility* rule);
	BaseDefenseView _view;
	bool _shared = false, _chooser = true;
	size_t _shot = 0;
	/// Creates the window's widgets from _view.
	void buildWindow();
	/// coop host: rolls every shot of the defence at once, in the order the timer fires them.
	void rollShots();
	/// coop: the next row of the shots in _view.
	void replayStep();
	/// Starts showing the rows.
	void play();
public:
	/// Creates the Base Defense state.
	BaseDefenseState(Base *base, Ufo *ufo, GeoscapeState *state, bool instaHyper, bool shared = false);
	/// coop: the partner's copy of a base defence the host runs (draws the view, plays the host's shots).
	BaseDefenseState(GeoscapeState *state, const BaseDefenseView &view);
	/// Cleans up the Base Defense state.
	~BaseDefenseState();
	/// Handle the Timer.
	void think() override;
	/// do the next step.
	void nextStep();
	/// Handler for clicking the OK button.
	void btnOkClick(Action *action);
	/// Handler for clicking the [Start] button.
	void btnStartClick(Action *action);
	/// coop host: rolls the shots, sends them to the partner and shows them.
	void coopRoll();
	/// coop partner: the host's result arrived.
	void coopShots(const BaseDefenseView &view);
	/// coop host: the X-COM partner let them in.
	void coopSkipped();
	/// coop: both players see this window.
	bool coopShared() const { return _shared; }
	/// coop: this machine chooses Fire! or Let them in...
	bool coopChooser() const { return _chooser; }
	/// coop: the window's view and the host's result.
	const BaseDefenseView &coopView() const { return _view; }
};

}
