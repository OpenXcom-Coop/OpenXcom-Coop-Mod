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
#include "ResearchInfoState.h"
#include "../Engine/Action.h"
#include "../Engine/Game.h"
#include "../Mod/Mod.h"
#include "../Engine/LocalizedText.h"
#include "../Engine/Options.h"
#include "../Interface/TextButton.h"
#include "../Interface/Window.h"
#include "../Interface/Text.h"
#include "../Savegame/Base.h"
#include "../Mod/RuleResearch.h"
#include "../Savegame/ItemContainer.h"
#include "../Savegame/ResearchProject.h"
#include "../Savegame/SavedGame.h"
#include "../Interface/ArrowButton.h"
#include "../Engine/Timer.h"
#include "../Engine/RNG.h"
#include "../CoopMod/connectionTCP.h"
#include "../CoopMod/SharedEcon.h"
#include "../CoopMod/SeparateEcon.h"
#include <climits>

namespace OpenXcom
{

/**
 * Initializes all the elements in the ResearchProject screen.
 * @param game Pointer to the core game.
 * @param base Pointer to the base to get info from.
 * @param rule A RuleResearch which will be used to create a new ResearchProject
 */
ResearchInfoState::ResearchInfoState(Base *base, RuleResearch *rule) : _base(base), _project(nullptr), _rule(rule)
{
	int rng = RNG::generate(50, 150);
	int randomizedCost = rule->getCost() * rng / 100;
	if (rule->getCost() > 0)
	{
		randomizedCost = std::max(1, randomizedCost);
	}
	_project = new ResearchProject(rule, randomizedCost);

	buildUi();
}

/**
 * Initializes all the elements in the ResearchProject screen.
 * @param game Pointer to the core game.
 * @param base Pointer to the base to get info from.
 * @param project A ResearchProject to modify
 */
ResearchInfoState::ResearchInfoState(Base *base, ResearchProject *project) : _base(base), _project(project), _rule(0)
{
	buildUi();
}

/**
 * Builds dialog.
 */
void ResearchInfoState::buildUi()
{
	_screen = false;

	// A one-world campaign belongs to the host: this screen edits its own copy of the
	// project, and btnOkClick/btnCancelClick submit a command.
	_shared = _game->getCoopMod() && (_game->getCoopMod()->isSharedCampaign() || _game->getCoopMod()->isSeparateCampaign());
	if (_shared && !_rule)
	{
		_project = new ResearchProject(*_project);
	}
	_sharedOrigAssigned = _project->getAssigned();

	_window = new Window(this, 230, 140, 45, 30);
	_txtTitle = new Text(210, 17, 61, 40);

	_txtAvailableScientist = new Text(210, 9, 61, 60);
	_txtAvailableSpace = new Text(210, 9, 61, 70);
	_txtAllocatedScientist = new Text(210, 17, 61, 80);
	_txtMore = new Text(110, 17, 85, 100);
	_txtLess = new Text(110, 17, 85, 120);
	_btnCancel = new TextButton(90, 16, 61, 145);
	_btnOk = new TextButton(90, 16, 169, 145);

	_btnMore = new ArrowButton(ARROW_BIG_UP, 13, 14, 195, 100);
	_btnLess = new ArrowButton(ARROW_BIG_DOWN, 13, 14, 195, 120);

	_surfaceScientists = new InteractiveSurface(230, 140, 45, 30);
	_surfaceScientists->onMouseClick((ActionHandler)&ResearchInfoState::handleWheel, 0);

	touchComponentsCreate(_txtTitle, false, -45, +30, true);

	// Set palette
	setInterface("allocateResearch");

	add(_surfaceScientists);
	add(_window, "window", "allocateResearch");
	add(_btnOk, "button2", "allocateResearch");
	add(_btnCancel, "button2", "allocateResearch");
	add(_txtTitle, "text", "allocateResearch");
	add(_txtAvailableScientist, "text", "allocateResearch");
	add(_txtAvailableSpace, "text", "allocateResearch");
	add(_txtAllocatedScientist, "text", "allocateResearch");
	add(_txtMore, "text", "allocateResearch");
	add(_txtLess, "text", "allocateResearch");
	add(_btnMore, "button1", "allocateResearch");
	add(_btnLess, "button1", "allocateResearch");

	touchComponentsAdd("button3", "allocateResearch", _window);

	centerAllSurfaces();

	// Set up objects
	setWindowBackground(_window, "allocateResearch");

	touchComponentsConfigure();

	_txtTitle->setBig();

	_txtTitle->setText(_rule ? tr(_rule->getName()) : tr(_project->getRules()->getName()));

	_txtAllocatedScientist->setBig();

	_txtMore->setText(tr("STR_INCREASE"));
	_txtLess->setText(tr("STR_DECREASE"));

	_txtMore->setBig();
	_txtLess->setBig();

	if (_rule && !_shared)
	{
		_base->addResearch(_project);
		if (_rule->isHoldingNeededItem())
		{
			_base->getStorageItems()->removeItem(_rule->getNeededItem(), 1);
		}
	}
	setAssignedScientist();
	_btnMore->onMousePress((ActionHandler)&ResearchInfoState::morePress);
	_btnMore->onMouseRelease((ActionHandler)&ResearchInfoState::moreRelease);
	_btnMore->onMouseClick((ActionHandler)&ResearchInfoState::moreClick, 0);
	_btnLess->onMousePress((ActionHandler)&ResearchInfoState::lessPress);
	_btnLess->onMouseRelease((ActionHandler)&ResearchInfoState::lessRelease);
	_btnLess->onMouseClick((ActionHandler)&ResearchInfoState::lessClick, 0);

	_timerMore = new Timer(250);
	_timerMore->onTimer((StateHandler)&ResearchInfoState::more);
	_timerLess = new Timer(250);
	_timerLess->onTimer((StateHandler)&ResearchInfoState::less);

	_btnOk->onMouseClick((ActionHandler)&ResearchInfoState::btnOkClick);
	_btnOk->onKeyboardPress((ActionHandler)&ResearchInfoState::btnOkClick, Options::keyOk);
	if (_rule)
	{
		_btnOk->setText(tr("STR_START_PROJECT"));
		_btnCancel->setText(tr("STR_CANCEL_UC"));
		_btnCancel->onKeyboardPress((ActionHandler)&ResearchInfoState::btnCancelClick, Options::keyCancel);
	}
	else
	{
		_btnOk->setText(tr("STR_OK"));
		_btnCancel->setText(tr("STR_CANCEL_PROJECT"));
		_btnOk->onKeyboardPress((ActionHandler)&ResearchInfoState::btnOkClick, Options::keyCancel);
	}
	_btnCancel->onMouseClick((ActionHandler)&ResearchInfoState::btnCancelClick);

	if (_rule)
	{
		// mark new/hidden as normal
		_game->getSavedGame()->setResearchRuleStatus(_rule->getName(), RuleResearch::RESEARCH_STATUS_NORMAL);
	}
}

/**
 * Frees up memory that's not automatically cleaned on exit
 */
ResearchInfoState::~ResearchInfoState()
{
	delete _timerLess;
	delete _timerMore;
	if (_shared)
	{
		delete _project; // coop: this screen's own copy
	}
}

/**
 * Resets stuff when coming back from other screens.
 */
void ResearchInfoState::init()
{
	State::init();

	touchComponentsRefresh();
}

/**
 * Returns to the previous screen.
 * @param action Pointer to an action.
 */
void ResearchInfoState::btnOkClick(Action *)
{
	// coop: submit res_start (new) and res_alloc with the number this screen shows; the
	// world settles from shared_apply.
	if (_shared)
	{
		const int baseId = std::max(0, SharedEcon::baseIndex(_game, _base));
		auto submit = [&](const std::string& cmd, const Json::Value& p)
		{
			if (_game->getCoopMod()->isSharedCampaign()) SharedEcon::submitLocalCmd(_game, cmd, baseId, p);
			else SeparateEcon::submitLocalCmd(_game, cmd, baseId, p);
		};
		Json::Value p;
		p["project"] = _project->getRules()->getName();
		if (_rule) submit("res_start", p);
		if (!_rule || _project->getAssigned() > 0)
		{
			p["assigned"] = _project->getAssigned();
			submit("res_alloc", p);
		}
	}
	_game->popState();
}

/**
 * Returns to the previous screen, removing the current project from the active
 * research list.
 * @param action Pointer to an action.
 */
void ResearchInfoState::btnCancelClick(Action *)
{
	// coop: cancelling a RUNNING project goes through res_cancel. A NEW one was never in the
	// base, so there is nothing to undo.
	if (_shared)
	{
		if (!_rule)
		{
			const int baseId = std::max(0, SharedEcon::baseIndex(_game, _base));
			Json::Value p; p["project"] = _project->getRules()->getName();
			if (_game->getCoopMod()->isSharedCampaign()) SharedEcon::submitLocalCmd(_game, "res_cancel", baseId, p);
			else SeparateEcon::submitLocalCmd(_game, "res_cancel", baseId, p);
		}
		_game->popState();
		return;
	}
	_base->removeResearch(_project);
	_game->popState();
}

/**
 * Test harness (SHARED): allocate N scientists through the vanilla arrow path and
 * confirm via the real btnOkClick. Only valid for a NEW-project state.
 */
bool ResearchInfoState::harnessStart(int scientists)
{
	if (!_rule) return false;
	if (scientists > 0) moreByValue(scientists);
	btnOkClick(nullptr);
	return true;
}

/**
 * coop: the running project of the base that this screen edits. It is looked up by its rule, because the other player
 * can cancel it, or it can be finished, while this screen is open.
 * @return Null for a new project, and when it no longer runs.
 */
const ResearchProject *ResearchInfoState::coopRunning() const
{
	if (!_rule)
	{
		for (const auto* p : _base->getResearch())
		{
			if (p->getRules() == _project->getRules()) return p;
		}
	}
	return nullptr;
}

/**
 * coop: the other player changed the running project while this screen is open: the screen goes on from there, so
 * that OK does not take the other player's order back.
 */
void ResearchInfoState::coopFollowRunning()
{
	const ResearchProject *running = _shared ? coopRunning() : nullptr;
	if (!running || running->getAssigned() == _sharedOrigAssigned) return;
	_sharedOrigAssigned = running->getAssigned();
	_project->setAssigned(_sharedOrigAssigned);
	setAssignedScientist();
}

/**
 * The scientists that this screen has assigned beyond the ones the base counts for the project. Only in a one-world
 * campaign: elsewhere the base holds the project itself.
 */
int ResearchInfoState::coopUnconfirmed() const
{
	const ResearchProject *running = _shared ? coopRunning() : nullptr;
	return _shared ? _project->getAssigned() - (running ? running->getAssigned() : 0) : 0;
}

/**
 * The scientists and the laboratory space that are left for this project.
 */
int ResearchInfoState::availableScientists() const
{
	return std::max(0, _base->getAvailableScientists() - coopUnconfirmed());
}
int ResearchInfoState::freeLaboratories() const
{
	return _base->getFreeLaboratories() - coopUnconfirmed();
}

/**
 * Updates count of assigned/free scientists and available lab space.
 */
void ResearchInfoState::setAssignedScientist()
{
	_txtAvailableScientist->setText(tr("STR_SCIENTISTS_AVAILABLE_UC").arg(availableScientists()));
	_txtAvailableSpace->setText(tr("STR_LABORATORY_SPACE_AVAILABLE_UC").arg(freeLaboratories()));
	_txtAllocatedScientist->setText(tr("STR_SCIENTISTS_ALLOCATED").arg(_project->getAssigned()));
}

/**
 * Increases or decreases the scientists according the mouse-wheel used.
 * @param action Pointer to an Action.
 */
void ResearchInfoState::handleWheel(Action *action)
{
	if (action->getDetails()->button.button == SDL_BUTTON_WHEELUP) moreByValue(Options::changeValueByMouseWheel);
	else if (action->getDetails()->button.button == SDL_BUTTON_WHEELDOWN) lessByValue(Options::changeValueByMouseWheel);
}

/**
 * Starts the timeMore timer.
 * @param action Pointer to an Action.
 */
void ResearchInfoState::morePress(Action *action)
{
	if (_game->isLeftClick(action, true)) _timerMore->start();
}

/**
 * Stops the timeMore timer.
 * @param action Pointer to an Action.
 */
void ResearchInfoState::moreRelease(Action *action)
{
	if (_game->isLeftClick(action, true))
	{
		_timerMore->setInterval(250);
		_timerMore->stop();
	}
}

/**
 * Allocates scientists to the current project;
 * one scientist on left-click, all scientists on right-click.
 * @param action Pointer to an Action.
 */
void ResearchInfoState::moreClick(Action *action)
{
	if (_game->isRightClick(action, true))
		moreByValue(INT_MAX);
	if (_game->isLeftClick(action, true))
		moreByValue(_game->getScrollStep());
}

/**
 * Starts the timeLess timer.
 * @param action Pointer to an Action.
 */
void ResearchInfoState::lessPress(Action *action)
{
	if (_game->isLeftClick(action, true)) _timerLess->start();
}

/**
 * Stops the timeLess timer.
 * @param action Pointer to an Action.
 */
void ResearchInfoState::lessRelease(Action *action)
{
	if (_game->isLeftClick(action, true))
	{
		_timerLess->setInterval(250);
		_timerLess->stop();
	}
}

/**
 * Removes scientists from the current project;
 * one scientist on left-click, all scientists on right-click.
 * @param action Pointer to an Action.
 */
void ResearchInfoState::lessClick(Action *action)
{
	if (_game->isRightClick(action, true))
		lessByValue(INT_MAX);
	if (_game->isLeftClick(action, true))
		lessByValue(_game->getScrollStep());
}

/**
 * Adds one scientist to the project if possible.
 */
void ResearchInfoState::more()
{
	_timerMore->setInterval(50);
	moreByValue(_game->getScrollStep());
}

/**
 * Adds the given number of scientists to the project if possible.
 * @param change Number of scientists to add.
 */
void ResearchInfoState::moreByValue(int change)
{
	if (0 >= change) return;
	int freeScientist = availableScientists();
	int freeSpaceLab = freeLaboratories();
	if (freeScientist > 0 && freeSpaceLab > 0)
	{
		change = std::min(std::min(freeScientist, freeSpaceLab), change);
		_project->setAssigned(_project->getAssigned()+change);
		if (!_shared) _base->setScientists(_base->getScientists()-change);
		setAssignedScientist();
	}
}

/**
 * Removes one scientist from the project if possible.
 */
void ResearchInfoState::less()
{
	_timerLess->setInterval(50);
	lessByValue(_game->getScrollStep());
}

/**
 * Removes the given number of scientists from the project if possible.
 * @param change Number of scientists to subtract.
 */
void ResearchInfoState::lessByValue(int change)
{
	if (0 >= change) return;
	int assigned = _project->getAssigned();
	if (assigned > 0)
	{
		change = std::min(assigned, change);
		_project->setAssigned(assigned-change);
		if (!_shared) _base->setScientists(_base->getScientists()+change);
		setAssignedScientist();
	}
}

/**
 * Runs state functionality every cycle (used to update the timer).
 */
void ResearchInfoState::think()
{
	State::think();
	coopFollowRunning();

	_timerLess->think (this, 0);
	_timerMore->think (this, 0);
}

}
