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
#include <sstream>
#include "BattlescapeGame.h"
#include "BattlescapeState.h"
#include "Map.h"
#include "Camera.h"
#include "NextTurnState.h"
#include "BattleState.h"
#include "UnitTurnBState.h"
#include "UnitWalkBState.h"
#include "ProjectileFlyBState.h"
#include "MeleeAttackBState.h"
#include "PsiAttackBState.h"
#include "ExplosionBState.h"
#include "TileEngine.h"
#include "UnitInfoState.h"
#include "UnitDieBState.h"
#include "UnitPanicBState.h"
#include "AIModule.h"
#include "Pathfinding.h"
#include "../Mod/AlienDeployment.h"
#include "../Engine/Game.h"
#include "../Engine/Language.h"
#include "../Engine/Sound.h"
#include "../Mod/Mod.h"
#include "../Interface/Cursor.h"
#include "../Savegame/SavedGame.h"
#include "../Savegame/SavedBattleGame.h"
#include "../Savegame/Tile.h"
#include "../Savegame/BattleUnit.h"
#include "../Savegame/BattleItem.h"
#include "../Mod/RuleItem.h"
#include "../Mod/RuleInventory.h"
#include "../Mod/RuleSoldier.h"
#include "../Mod/Armor.h"
#include "../Engine/Options.h"
#include "../Engine/RNG.h"
#include "InfoboxState.h"
#include "InfoboxOKState.h"
#include "UnitFallBState.h"
#include "../Engine/Logger.h"
#include "../Savegame/BattleUnitStatistics.h"
#include "ConfirmEndMissionState.h"
#include "../fmath.h"
#include "../CoopMod/CoopArbiter.h"
#include "../CoopMod/BattleAuthority.h"
#include "../CoopMod/CoopBattleSetup.h"
#include "../CoopMod/CoopBattleUi.h"
#include "../CoopMod/CoopFog.h"
#include "../CoopMod/CoopSideTransition.h"
#include "../CoopMod/CoopDoor.h"
#include "../CoopMod/CoopHotseat.h" // the battle half of the local hotseat mode
#include "../CoopMod/CoopDelta.h"

namespace OpenXcom
{

bool BattlescapeGame::_debugPlay = false;

/**
 * Update value of TU and Energy
 */
void BattleActionCost::updateTU()
{
	if (actor && skillRules)
	{
		*(RuleItemUseCost*)this = actor->getActionTUs(type, skillRules);
	}
	else if (actor && weapon)
	{
		*(RuleItemUseCost*)this = actor->getActionTUs(type, weapon);
	}
	else
	{
		clearTU();
	}
}

/**
 * Clean up action cost.
 */
void BattleActionCost::clearTU()
{
	*(RuleItemUseCost*)this = RuleItemUseCost();
}

/**
 * Test if action can be performed.
 * @param message optional message with error condition.
 * @return Unit have enough stats to perform action.
 */
bool BattleActionCost::haveTU(std::string *message)
{
	if (!skillRules && Time <= 0)
	{
		//no action, no message
		return false;
	}
	if (actor->getTimeUnits() < Time)
	{
		if (message)
		{
			*message = "STR_NOT_ENOUGH_TIME_UNITS";
		}
		return false;
	}
	if (actor->getEnergy() < Energy)
	{
		if (message)
		{
			*message = "STR_NOT_ENOUGH_ENERGY";
		}
		return false;
	}
	if (actor->getMorale() < Morale)
	{
		if (message)
		{
			*message = "STR_NOT_ENOUGH_MORALE";
		}
		return false;
	}
	if (actor->getHealth() <= Health)
	{
		if (message)
		{
			*message = "STR_NOT_ENOUGH_HEALTH";
		}
		return false;
	}
	if (actor->getMana() < Mana)
	{
		if (message)
		{
			*message = "STR_NOT_ENOUGH_MANA";
		}
		return false;
	}
	if (actor->getHealth() - actor->getStunlevel() <= Stun + Health)
	{
		if (message)
		{
			*message = "STR_NOT_ENOUGH_STUN";
		}
		return false;
	}
	return true;
}

/**
 * Spend cost of action if unit have enough stats.
 * @param message optional message with error condition.
 * @return Action was performed.
 */
bool BattleActionCost::spendTU(std::string *message)
{
	if (haveTU(message))
	{
		actor->spendCost(*this);
		return true;
	}
	return false;
}

/**
 * Initializes all the elements in the Battlescape screen.
 * @param save Pointer to the save game.
 * @param parentState Pointer to the parent battlescape state.
 */
BattlescapeGame::BattlescapeGame(SavedBattleGame *save, BattlescapeState *parentState) :
	_save(save), _parentState(parentState),
	_playerPanicHandled(true), _AIActionCounter(0), _AISecondMove(false), _playedAggroSound(false),
	_endTurnRequested(false), _endConfirmationHandled(false), _allEnemiesNeutralized(false)
{
	if (_save->isPreview())
	{
		_allEnemiesNeutralized = true; // just in case
	}

	_currentAction.actor = 0;
	_currentAction.targeting = false;
	_currentAction.type = BA_NONE;
	_currentAction.skillRules = nullptr;

	_debugPlay = false;

	// generation casualties (killed AND stunned) settle synchronously inside UnitDieBState's ctor while isBeforeGame() - see UnitDieBState.cpp.
	// coop: a co-op second player never settles a casualty itself - the host settles it and its
	// `death` ev's delta carries the result. Self-guarded: false on the host, in single player and in any non-co-op battle.
	if (!coopSkipClientBattleStartCasualties())
		checkForCasualties(nullptr, BattleActionAttack{ }, true);
	cancelCurrentAction();
}


/**
 * Delete BattlescapeGame.
 */
BattlescapeGame::~BattlescapeGame()
{
	for (auto* bs : _states)
	{
		delete bs;
	}
	cleanupDeleted();
}

/**
 * Checks for units panicking or falling and so on.
 */
int BattlescapeGame::think()
{
	int ret = -1;
	// nothing is happening - see if we need some alien AI or units panicking or what have you
	if (_states.empty())
	{
		if (_save->getUnitsFalling())
		{
			statePushFront(new UnitFallBState(this));
			_save->setUnitsFalling(false);
			return ret;
		}
		// it's a non player side (ALIENS or CIVILIANS)
		if (_save->getSide() != FACTION_PLAYER)
		{
			// without this, the FIRST
			// side_transition that lets a coop client's side actually change
			// would immediately fall into the "no selectable unit" arm below
			// and mint a client-LOCAL end turn (selectNextPlayerUnit() == 0 ->
			// _endTurnRequested = true), or - with a selectable unit - run
			// handleAI() locally with no coop gate at all. See
			// coopSuppressNonPlayerThink()'s own comment (BattleAuthority.h)
			// for the exact predicate; self-guarded, so SP and non-coop stay
			// byte-identical.
			if (coopSuppressNonPlayerThink(_save))
			{
				// coop: a side a human seat commands runs vanilla's
				// start-of-side panic check exactly as the player side does (the
				// player branch below): only the HOST arms it (init(),
				// coopHostArmsHumanSidePanic()), and a client never runs it.
				if (!_playerPanicHandled)
				{
					_playerPanicHandled = coopSkipClientPanic() ? true : coopHandlePanickingSide(_save->getSide());
					_save->getBattleState()->updateSoldierInfo();
					coopHostDropOffSideSelection(_save); // coop: a host never keeps an off-side unit the panic check selected
				}
				return ret;
			}
			if (coopHotseatAwaitsPlayer2(_save))
			{
				return ret; // coop: hotseat - the aliens' side waits for the hand-over to player 2, no AI
			}
			auto sideBackup = _save->getSide();
			_save->resetUnitHitStates();
			if (!_debugPlay)
			{
				if (_save->getSelectedUnit())
				{
					if (!handlePanickingUnit(_save->getSelectedUnit()))
					{
						handleAI(_save->getSelectedUnit());

						// calculate AI progress
						int units = 0;
						int total = 0;
						for (auto* bu : *_save->getUnits())
						{
							if (bu->getFaction() == sideBackup && !bu->isOut())
							{
								units++;
								total += (bu->reselectAllowed() && (bu->getBaseStats()->tu > 0)) ? bu->getTimeUnits() * 100 / bu->getBaseStats()->tu : 0;
							}
						}
						ret = units > 0 ? total / units : 0;
						//Log(LOG_INFO) << "units: " << units << " total: " << total << " ret: " << ret;
					}
				}
				else
				{
					if (_save->selectNextPlayerUnit(true, _AISecondMove) == 0)
					{
						if (!_save->getDebugMode())
						{
							_endTurnRequested = true;
							statePushBack(0); // end AI turn
						}
						else
						{
							_save->selectNextPlayerUnit();
							_debugPlay = true;
						}
					}
				}
			}
		}
		else
		{
			// it's a player side && we have not handled all panicking units
			if (!_playerPanicHandled)
			{
				_playerPanicHandled = coopSkipClientPanic() ? true
					: (coopHotseatAlienTurn() ? coopHandlePanickingHotseat() : handlePanickingPlayer()); // coop: player 2's aliens too
				_save->getBattleState()->updateSoldierInfo();
				coopHostDropOffSideSelection(_save); // coop: a host never keeps an off-side unit the panic check selected
			}
		}
	}

	return ret;
}

/**
 * Initializes the Battlescape game.
 */
void BattlescapeGame::init()
{
	if ((_save->getSide() == FACTION_PLAYER && _save->getTurn() > 1)
		|| coopHostArmsHumanSidePanic(_save)) // coop: a human seat's hostile side, from turn 1
	{
		_playerPanicHandled = false;
	}
	if (coopHotseatArmsPanic(_save)) // coop: hotseat - player 2's side panics with its aliens included, from turn 1
	{
		_playerPanicHandled = false;
	}
}


/**
 * Handles the processing of the AI states of a unit.
 * @param unit Pointer to a unit.
 */
void BattlescapeGame::handleAI(BattleUnit *unit)
{
	std::ostringstream ss;

	if (unit->getTimeUnits() <= 5)
	{
		unit->dontReselect();
	}
	if (_AIActionCounter >= 2 || !unit->reselectAllowed() || unit->getTurnsSinceStunned() == 0) //stun check for restoring OXC behavior that AI does not attack after waking up even having full TU
	{
		if (_save->selectNextPlayerUnit(true, _AISecondMove) == 0)
		{
			if (!_save->getDebugMode())
			{
				_endTurnRequested = true;
				statePushBack(0); // end AI turn
			}
			else
			{
				_save->selectNextPlayerUnit();
				_debugPlay = true;
			}
		}
		if (_save->getSelectedUnit())
		{
			_parentState->updateSoldierInfo();
			if (!coopPvpOffTurnHidesUnit(_save->getSelectedUnit())) // coop: the map is shown, an unseen unit stays unseen
				getMap()->getCamera()->centerOnPosition(_save->getSelectedUnit()->getPosition());
			if (_save->getSelectedUnit()->getId() <= unit->getId())
			{
				_AISecondMove = true;
			}
		}
		_AIActionCounter = 0;
		return;
	}

	unit->setVisible(false); //Possible TODO: check number of player unit observers, then hide the unit if no one can see it. Should then be able to skip the next FOV call.

	_save->getTileEngine()->calculateFOV(unit->getPosition(), 1, false); // might need this populate _visibleUnit for a newly-created alien.
		// it might also help chryssalids realize they've zombified someone and need to move on
		// it should also hide units when they've killed the guy spotting them
		// it's also for good luck

	AIModule *ai = unit->getAIModule();
	if (!ai)
	{
		// for some reason the unit had no AI routine assigned..
		unit->setAIModule(new AIModule(_save, unit, 0));
		ai = unit->getAIModule();
	}
	_AIActionCounter++;
	if (_AIActionCounter == 1)
	{
		_playedAggroSound = false;
		unit->setHiding(false);
		if (Options::traceAI) { Log(LOG_INFO) << "#" << unit->getId() << "--" << unit->getType(); }
	}

	BattleAction action;
	action.actor = unit;
	action.number = _AIActionCounter;
	unit->think(&action);

	if (action.type == BA_RETHINK)
	{
		_parentState->debug("Rethink");
		unit->think(&action);
	}

	_AIActionCounter = action.number;
	BattleItem *weapon = unit->getMainHandWeapon();
	bool pickUpWeaponsMoreActively = unit->getPickUpWeaponsMoreActively();
	bool weaponPickedUp = false;
	bool walkToItem = false;
	if (!weapon || !weapon->haveAnyAmmo())
	{
		if (unit->getOriginalFaction() != FACTION_PLAYER)
		{
			if ((unit->getOriginalFaction() == FACTION_HOSTILE && unit->getVisibleUnits()->empty()) || pickUpWeaponsMoreActively)
			{
				weaponPickedUp = findItem(&action, pickUpWeaponsMoreActively, walkToItem);
			}
		}
	}
	if (pickUpWeaponsMoreActively && weaponPickedUp)
	{
		// you have just picked up a weapon... use it if you can!
		_parentState->debug("Re-Rethink");
		unit->getAIModule()->setWeaponPickedUp();
		unit->think(&action);
	}

	if (unit->getCharging() != 0)
	{
		if (unit->hasAggroSound() && !_playedAggroSound)
		{
			getMod()->getSoundByDepth(_save->getDepth(), unit->getRandomAggroSound())->play(-1, getMap()->getSoundAngle(unit->getPosition()));
			_playedAggroSound = true;
		}
	}
	if (action.type == BA_WALK)
	{
		ss << "Walking to " << action.target;
		_parentState->debug(ss.str());

		auto* targetTile = _save->getTile(action.target);
		if (targetTile)
		{
			_save->getPathfinding()->calculate(action.actor, action.target, BAM_NORMAL);
		}
		if (_save->getPathfinding()->getStartDirection() != -1)
		{
			// ONE guarded
			// coop call. On the co-op HOST it stamps this AI walk's action
			// context with origin "ai" so the EXISTING per-step emit hook and
			// the completion restate stream it, exactly as they do for a
			// host-local walk. No-op in single player and on a client.
			CoopArbiter::beginAiWalk(action.actor, _save);
			statePushBack(new UnitWalkBState(this, action));
		}
		else if (walkToItem)
		{
			// impossible to walk to this tile, don't try to pick up an item from there for the rest of the turn
			targetTile->setDangerous(true);
		}
	}

	if (action.type == BA_SNAPSHOT || action.type == BA_AUTOSHOT || action.type == BA_AIMEDSHOT || action.type == BA_THROW || action.type == BA_HIT || action.type == BA_MINDCONTROL || action.type == BA_USE || action.type == BA_PANIC || action.type == BA_LAUNCH)
	{
		ss.clear();
		ss << "Attack type=" << action.type << " target="<< action.target << " weapon=" << action.weapon->getRules()->getType();
		_parentState->debug(ss.str());
		action.updateTU();
		// ONE guarded coop call - on the co-op
		// HOST the attack runs in its own `ai` action context (armed across the
		// pushes below). No-op in single player and on a client.
		coopBeginAiAttack(action.actor, action.type);
		if (action.type == BA_MINDCONTROL || action.type == BA_PANIC || action.type == BA_USE)
		{
			statePushBack(new PsiAttackBState(this, action));
		}
		else
		{
			statePushBack(new UnitTurnBState(this, action));
			if (action.type == BA_HIT)
			{
				statePushBack(new MeleeAttackBState(this, action));
			}
			else
			{
				statePushBack(new ProjectileFlyBState(this, action));
			}
		}
		// ONE guarded coop call - the pushes are done.
		coopAiAttackPushed(_states.empty());
	}

	if (action.type == BA_NONE)
	{
		_parentState->debug("Idle");
		_AIActionCounter = 0;
		if (_save->selectNextPlayerUnit(true, _AISecondMove) == 0)
		{
			if (!_save->getDebugMode())
			{
				_endTurnRequested = true;
				statePushBack(0); // end AI turn
			}
			else
			{
				_save->selectNextPlayerUnit();
				_debugPlay = true;
			}
		}
		if (_save->getSelectedUnit())
		{
			_parentState->updateSoldierInfo();
			if (!coopPvpOffTurnHidesUnit(_save->getSelectedUnit())) // coop: the map is shown, an unseen unit stays unseen
				getMap()->getCamera()->centerOnPosition(_save->getSelectedUnit()->getPosition());
			if (_save->getSelectedUnit()->getId() <= unit->getId())
			{
				_AISecondMove = true;
			}
		}
	}
}

/**
 * Toggles the Kneel/Standup status of the unit.
 * @param bu Pointer to a unit.
 * @return If the action succeeded.
 */
bool BattlescapeGame::kneel(BattleUnit *bu)
{
	int tu = bu->getKneelChangeCost();
	// coop: ONE guarded coop call REPLACING `checkReservedTU(bu, tu, 0)`: the vanilla predicate, except that the co-op
	// host does not apply its own reserve to a client's order (see CoopArbiter.h).
	if (bu->getArmor()->allowsKneeling(bu->getType() == "SOLDIER") && !bu->isFloating() && ((!bu->isKneeled() && _save->getKneelReserved()) || !coopOrderReserveRefuses(this, bu, tu)))
	{
		BattleAction kneel;
		kneel.type = BA_KNEEL;
		kneel.actor = bu;
		kneel.Time = tu;
		if (kneel.spendTU())
		{
			bu->kneel(!bu->isKneeled());
			// kneeling or standing up can reveal new terrain or units. I guess.
			getTileEngine()->calculateFOV(bu->getPosition(), 1, false); //Update unit FOV for everyone through this position, skip tiles.
			_parentState->updateSoldierInfo(); //This also updates the tile FOV of the unit, hence why it's skipped above.
			// ONE guarded coop call.
			// In a co-op battle the line above no longer authors tile FOV (a
			// selection change must not author shared fog), so the ACTING unit's
			// own tiles are recalculated here - explicitly, and relative to the
			// ACTOR rather than to whatever the host has selected. That also
			// closes a pre-existing gap: an admitted REMOTE kneel intent runs on
			// a unit the host has NOT selected, so vanilla's selected-unit recalc
			// was authoring for the wrong unit entirely. No-op outside an active
			// co-op battle and off the host sim, so SP is bit-identical.
			coopAuthorActingUnitFov(bu);
			getTileEngine()->checkReactionFire(bu, kneel);
			// THIN hook - see CoopArbiter.h's
			// coopOnKneelFinished() doc comment for the full contract. Fires
			// for BOTH a coop HOST's own local kneel click and an admitted
			// remote kneel intent (same call site, either origin) - no-op
			// outside an active coop battle / a foreign unit's kneel.
			coopOnKneelFinished(bu, true);
			return true;
		}
		else
		{
			_parentState->warning("STR_NOT_ENOUGH_TIME_UNITS");
		}
	}
	// See the hook above - this exit covers
	// both the outer precondition failing and kneel.spendTU() failing above;
	// see coopOnKneelFinished()'s own doc comment for why a coop-admitted
	// kneel can rarely still take this branch.
	coopOnKneelFinished(bu, false);
	return false;
}

/**
 * Ends the turn.
 */
void BattlescapeGame::endTurn()
{
	coopHotseatOnEndTurn(_save); // coop: player 2 ended the turn - hand the battle back first
	// ONE guarded coop call - on the co-op HOST, with the
	// BState queue empty, every action context still open is closed here. No-op
	// in single player and on a client.
	coopOnEndTurnEntry(_states.empty());
	_debugPlay = _save->getDebugMode() && _parentState->getGame()->isCtrlPressed() && (_save->getSide() != FACTION_NEUTRAL);
	_currentAction.type = BA_NONE;
	_currentAction.skillRules = nullptr;
	getMap()->getWaypoints()->clear();
	_currentAction.waypoints.clear();
	_parentState->showLaunchButton(false);
	_currentAction.targeting = false;
	_AISecondMove = false;

	if (_triggerProcessed.tryRun())
	{
		// the SAME sub-expression-replacement shape
		// UnitWalkBState.cpp and UnitTurnBState.cpp use. On
		// the co-op HOST this emits ONE `door` ev per door it actually closes,
		// through the door applier, on actionId 0 with no `unit` - in the seq
		// stream immediately BEFORE side_transition, which endTurn() emits
		// further down the same function. Byte-identical vanilla count in
		// single player.
		if (coopCloseUfoDoors(_save->getTileEngine()) && Mod::SLIDING_DOOR_CLOSE != -1)
		{
			getMod()->getSoundByDepth(_save->getDepth(), Mod::SLIDING_DOOR_CLOSE)->play(); // ufo door closed
		}

		// if all grenades explode we remove items that expire on that turn too.
		std::vector<std::tuple<BattleItem*, ExplosionBState*>> forRemoval;
		bool exploded = false;

		// check for hot grenades on the ground
		if (_save->getSide() != FACTION_NEUTRAL && !_save->isPreview())
		{
			for (BattleItem *item : *_save->getItems())
			{
				if (item->isOwnerIgnored())
				{
					continue;
				}

				const RuleItem *rule = item->getRules();
				const Tile *tile = item->getTile();
				BattleUnit *unit = item->getOwner();
				if (!tile && unit && item->getFuseTimer() != -1 && !_allEnemiesNeutralized)
				{
					int explodeAnyway = rule->getExplodeInventory(getMod());
					if (explodeAnyway >= 2 || (explodeAnyway == 1 && item->getSlot() && item->getSlot()->getType() != INV_HAND))
					{
						tile = unit->getTile();
					}
				}
				if (tile)
				{
					if (item->fuseTimeEvent())
					{
						if (rule->getBattleType() == BT_GRENADE) // it's a grenade to explode now
						{
							Position p = tile->getPosition().toVoxel() + Position(8, 8, -tile->getTerrainLevel() + (unit ? unit->getHeight() / 2 : 0));
							forRemoval.push_back(std::tuple(nullptr, new ExplosionBState(this, p, BattleActionAttack::GetBeforeShoot(BA_TRIGGER_TIMED_GRENADE, unit, item))));
							exploded = true;
						}
						else
						{
							forRemoval.push_back(std::tuple(item, nullptr));
						}
					}
				}
			}
			// ONE guarded coop call - the hot grenades run
			// in one actor-less `endturn` action context. No-op in single player.
			coopBeginEndTurnChain(exploded);
			for (auto& p : forRemoval)
			{
				BattleItem* item = std::get<BattleItem*>(p);
				ExplosionBState* expl = std::get<ExplosionBState*>(p);
				if (expl)
				{
					statePushNext(expl);
				}
				else if (item->isSpecialWeapon())
				{
					// we can't remove special weapons, disable the fuse at least
					item->setFuseTimer(-1);
				}
				else
				{
					_save->removeItem(item);
				}
			}
			if (exploded)
			{
				statePushBack(0);
				return;
			}
		}
	}

	// check for terrain explosions
	Tile *t = _save->getTileEngine()->checkForTerrainExplosions();
	if (t)
	{
		Position p = t->getPosition().toVoxel();
		// ONE guarded coop call - an `endturn` context.
		coopBeginEndTurnChain(true);
		statePushNext(new ExplosionBState(this, p, BattleActionAttack{ }, t));
		statePushBack(0);
		return;
	}

	if (_endTurnProcessed.tryRun())
	{
		if (_save->getSide() != FACTION_NEUTRAL)
		{
			for (BattleItem *item : *_save->getItems())
			{
				if (item->isOwnerIgnored())
				{
					continue;
				}
				item->fuseEndTurnUpdate();
			}
		}


		_save->endTurn();
		t = _save->getTileEngine()->checkForTerrainExplosions();
		if (t)
		{
			Position p = t->getPosition().toVoxel();
			// ONE guarded coop call - an `endturn` context.
			coopBeginEndTurnChain(true);
			statePushNext(new ExplosionBState(this, p, BattleActionAttack{ }, t));
			statePushBack(0);
			return;
		}
	}

	_triggerProcessed.reset();
	_endTurnProcessed.reset();

	// The side transition is emitted AFTER SavedBattleGame::endTurn
	// returns, i.e. at the point BattlescapeGame::endTurn regains control.
	// This is that point for BOTH paths through the function above: the
	// direct one (_save->endTurn() returned, no terrain explosion followed)
	// and the terrain-explosion detour (that path returns EARLY, before
	// reaching the two resets just above, so it lands here on the re-entry
	// that finds _endTurnProcessed already consumed). Either way this runs
	// EXACTLY ONCE per completed side transition. Self-guarded (isCoopBattle()
	// && hostSim) - a no-op on SP, on any non-coop battle, and on a client
	// (which never reaches this function's _save->endTurn() call at all).
	coopEmitSideTransition(_save);

	if (_save->getSide() == FACTION_PLAYER)
	{
		setupCursor();
	}
	else
	{
		getMap()->setCursorType(CT_NONE);
	}

	checkForCasualties(nullptr, BattleActionAttack{ }, false, false);

	// fires could have been started, stopped or smoke could reveal/conceal units.
	_save->getTileEngine()->calculateLighting(LL_FIRE, TileEngine::invalid, 0, true);
	_save->getTileEngine()->recalculateFOV();

	// Calculate values
	BattlescapeTally tally = _save->getBattleGame()->tallyUnits();

	// if all units from either faction are killed - the mission is over.
	if (_save->allObjectivesDestroyed() && _save->getObjectiveType() == MUST_DESTROY)
	{
		_parentState->finishBattle(false, tally.liveSoldiers);
		return;
	}
	if (_save->getTurnLimit() > 0 && _save->getTurn() > _save->getTurnLimit())
	{
		switch (_save->getChronoTrigger())
		{
		case FORCE_ABORT:
			_save->setAborted(true);
			_parentState->finishBattle(true, tally.inExit);
			return;
		case FORCE_WIN:
		case FORCE_WIN_SURRENDER:
			_parentState->finishBattle(false, tally.liveSoldiers);
			return;
		case FORCE_LOSE:
		default:
			// force mission failure
			_save->setAborted(true);
			_parentState->finishBattle(false, 0);
			return;
		}
	}

	if (tally.liveAliens > 0 && tally.liveSoldiers > 0)
	{
		showInfoBoxQueue();

		_parentState->updateSoldierInfo();

		if (playableUnitSelected())
		{
			getMap()->getCamera()->centerOnPosition(_save->getSelectedUnit()->getPosition());
			setupCursor();
		}
	}

	// "escort the VIPs" missions don't end when all aliens are neutralized
	// objective type MUST_DESTROY was already handled above
	bool killingAllAliensIsNotEnough = (_save->getVIPSurvivalPercentage() > 0 && _save->getVIPEscapeType() != ESCAPE_NONE);

	bool battleComplete = (!killingAllAliensIsNotEnough && tally.liveAliens == 0) || tally.liveSoldiers == 0;

	if ((_save->getSide() != FACTION_NEUTRAL || battleComplete)
		&& _endTurnRequested)
	{
		_parentState->getGame()->pushState(new NextTurnState(_save, _parentState));
	}
	_endTurnRequested = false;
}


/**
 * Checks for casualties and adjusts morale accordingly.
 * @param damageType Need to know this, for a HE explosion there is an instant death.
 * @param attack This is needed for credits for the kill.
 * @param hiddenExplosion Set to true for the explosions of UFO Power sources at start of battlescape.
 * @param terrainExplosion Set to true for the explosions of terrain.
 */
void BattlescapeGame::checkForCasualties(const RuleDamageType *damageType, BattleActionAttack attack, bool hiddenExplosion, bool terrainExplosion)
{
	CoopHotseatRealFactions coopHotseatFactions(_save); // coop: vanilla's kill accounting on player 2's turn
	BattleUnit* origMurderer = attack.attacker;
	// If the victim was killed by the murderer's death explosion, fetch who killed the murderer and make HIM the murderer!
	if (origMurderer && (origMurderer->getSpecialAbility() == SPECAB_EXPLODEONDEATH || origMurderer->getSpecialAbility() == SPECAB_BURN_AND_EXPLODE)
		&& origMurderer->getStatus() == STATUS_DEAD && origMurderer->getMurdererId() != 0)
	{
		for (auto* bu : *_save->getUnits())
		{
			if (bu->getId() == origMurderer->getMurdererId())
			{
				origMurderer = bu;
				break;
			}
		}
	}

	// Fetch the murder weapon
	std::string tempWeapon = "STR_WEAPON_UNKNOWN", tempAmmo = "STR_WEAPON_UNKNOWN";
	if (origMurderer)
	{
		if (attack.weapon_item)
		{
			tempWeapon = attack.weapon_item->getRules()->getName();
		}
		if (attack.damage_item)
		{
			// If the secondary melee data is used, represent this by setting the ammo to "__GUNBUTT".
			// Note: BT_MELEE items use their normal attack data rather than 'melee' data. So their 'ammo' should be the weapon itself.
			// (The following condition should match what is used in ExplosionBState::init to choose the damage power and type.)
			if (attack.type == BA_HIT && attack.damage_item->getRules()->getBattleType() != BT_MELEE)
			{
				tempAmmo = "__GUNBUTT";
			}
			else
			{
				tempAmmo = attack.damage_item->getRules()->getName();
			}
		}
	}

	for (auto* victim : *_save->getUnits())
	{
		if (victim->isIgnored()) continue;
		BattleUnit *murderer = origMurderer;

		BattleUnitKills killStat;
		killStat.mission = _parentState->getGame()->getSavedGame()->getMissionStatistics()->size();
		killStat.setTurn(_save->getTurn(), _save->getSide());
		killStat.setUnitStats(victim);
		killStat.faction = victim->getOriginalFaction();
		killStat.side = victim->getFatalShotSide();
		killStat.bodypart = victim->getFatalShotBodyPart();
		killStat.id = victim->getId();
		killStat.weapon = tempWeapon;
		killStat.weaponAmmo = tempAmmo;

		// Determine murder type
		if (victim->getStatus() != STATUS_DEAD)
		{
			if (victim->getHealth() <= 0)
			{
				killStat.status = STATUS_DEAD;
			}
			else if (victim->getStunlevel() >= victim->getHealth() && victim->getStatus() != STATUS_UNCONSCIOUS)
			{
				killStat.status = STATUS_UNCONSCIOUS;
			}
		}

		// Assume that, in absence of a murderer and an explosion, the laster unit to hit the victim is the murderer.
		// Possible causes of death: bleed out, fire.
		// Possible causes of unconsciousness: wounds, smoke.
		// Assumption : The last person to hit the victim is the murderer.
		if (!murderer && !terrainExplosion)
		{
			for (auto* bu : *_save->getUnits())
			{
				if (bu->getId() == victim->getMurdererId())
				{
					murderer = bu;
					killStat.weapon = victim->getMurdererWeapon();
					killStat.weaponAmmo = victim->getMurdererWeaponAmmo();
					break;
				}
			}
		}

		if (murderer && killStat.status != STATUS_IGNORE_ME)
		{
			if (murderer->getFaction() == FACTION_PLAYER && murderer->getOriginalFaction() != FACTION_PLAYER)
			{
				// This must be a mind controlled unit. Find out who mind controlled him and award the kill to that unit.
				for (auto* bu : *_save->getUnits())
				{
					if (bu->getId() == murderer->getMindControllerId() && bu->getGeoscapeSoldier())
					{
						if (!victim->isCosmetic())
						{
							bu->getStatistics()->kills.push_back(new BattleUnitKills(killStat));
							if (killStat.status == STATUS_DEAD)
							{
								bu->addKillCount();
							}
							if (victim->getFaction() == FACTION_HOSTILE)
							{
								bu->getStatistics()->slaveKills++;
							}
						}
						victim->setMurdererId(bu->getId());
						break;
					}
				}
			}
			else if (!murderer->getStatistics()->duplicateEntry(killStat.status, victim->getId()))
			{
				if (!victim->isCosmetic())
				{
					murderer->getStatistics()->kills.push_back(new BattleUnitKills(killStat));
				}
				victim->setMurdererId(murderer->getId());
			}
		}

		bool noSound = false;
		if (victim->getStatus() != STATUS_DEAD)
		{
			if (victim->getHealth() <= 0)
			{
				int moraleLossModifierWhenKilled = _save->getMoraleLossModifierWhenKilled(victim);

				if (murderer)
				{
					murderer->addKillCount();
					victim->killedBy(murderer->getFaction());
					int modifier = murderer->getFaction() == FACTION_PLAYER ? _save->getFactionMoraleModifier(true) : 100;

					// if there is a known murderer, he will get a morale bonus if he is of a different faction (what with neutral?)
					if ((victim->getOriginalFaction() == FACTION_PLAYER && murderer->getFaction() == FACTION_HOSTILE) ||
						(victim->getOriginalFaction() == FACTION_HOSTILE && murderer->getFaction() == FACTION_PLAYER))
					{
						murderer->moraleChange(20 * modifier / 100);
					}
					// murderer will get a penalty with friendly fire
					if (victim->getOriginalFaction() == murderer->getOriginalFaction())
					{
						// morale loss by friendly fire
						murderer->moraleChange(-(2000 * moraleLossModifierWhenKilled / modifier / 100));
					}
					if (victim->getOriginalFaction() == FACTION_NEUTRAL)
					{
						if (murderer->getOriginalFaction() == FACTION_PLAYER)
						{
							// morale loss by xcom killing civilians
							murderer->moraleChange(-(1000 * moraleLossModifierWhenKilled / modifier / 100));
						}
						else
						{
							murderer->moraleChange(10);
						}
					}
				}

				if (victim->getFaction() != FACTION_NEUTRAL)
				{
					int modifier = _save->getUnitMoraleModifier(victim);
					int loserMod =  _save->getFactionMoraleModifier(victim->getOriginalFaction() != FACTION_HOSTILE);
					int winnerMod = _save->getFactionMoraleModifier(victim->getOriginalFaction() == FACTION_HOSTILE);
					for (auto* bu : *_save->getUnits())
					{
						if (!bu->isOut())
						{
							// the losing squad all get a morale loss
							if (bu->getOriginalFaction() == victim->getOriginalFaction())
							{
								// morale loss by losing a team member (not counting mind-controlled units)
								int bravery = bu->reduceByBravery(10);
								bu->moraleChange(-(modifier * moraleLossModifierWhenKilled * 200 * bravery / loserMod / 100 / 100));

								if (victim->getFaction() == FACTION_HOSTILE && murderer)
								{
									murderer->setTurnsSinceSpotted(0);
								}
							}
							// the winning squad all get a morale increase
							else
							{
								bu->moraleChange(10 * winnerMod / 100);
							}
						}
					}
				}
				if (damageType)
				{
					statePushNext(new UnitDieBState(this, victim, damageType, noSound));
				}
				else
				{
					if (hiddenExplosion)
					{
						// this is instant death from UFO power sources, without screaming sounds
						noSound = true;
						statePushNext(new UnitDieBState(this, victim, getMod()->getDamageType(DT_HE), noSound));
					}
					else
					{
						if (terrainExplosion)
						{
							// terrain explosion
							statePushNext(new UnitDieBState(this, victim, getMod()->getDamageType(DT_HE), noSound));
						}
						else
						{
							// no murderer, and no terrain explosion, must be fatal wounds
							statePushNext(new UnitDieBState(this, victim, getMod()->getDamageType(DT_NONE), noSound));  // DT_NONE = STR_HAS_DIED_FROM_A_FATAL_WOUND
						}
					}
				}
				// one of our own died, record the murderer instead of the victim
				if (victim->getGeoscapeSoldier())
				{
					victim->getStatistics()->KIA = true;
					BattleUnitKills *deathStat = new BattleUnitKills(killStat);
					if (murderer)
					{
						deathStat->setUnitStats(murderer);
						deathStat->faction = murderer->getOriginalFaction();
					}
					_parentState->getGame()->getSavedGame()->killSoldier(false, victim->getGeoscapeSoldier(), deathStat);
				}
			}
			else if (victim->getStunlevel() >= victim->getHealth() && victim->getStatus() != STATUS_UNCONSCIOUS)
			{
				// morale change when an enemy is stunned (only for the first time!)
				if (getMod()->getStunningImprovesMorale() && murderer && !victim->getStatistics()->wasUnconcious)
				{
					if ((victim->getOriginalFaction() == FACTION_PLAYER && murderer->getFaction() == FACTION_HOSTILE) ||
						(victim->getOriginalFaction() == FACTION_HOSTILE && murderer->getFaction() == FACTION_PLAYER))
					{
						// the murderer gets a morale bonus if he is of a different faction (excluding neutrals)
						murderer->moraleChange(20);

						for (auto* winner : *_save->getUnits())
						{
							if (!winner->isOut() && winner->getOriginalFaction() == murderer->getOriginalFaction())
							{
								// the winning squad gets a morale increase (the losing squad is NOT affected)
								winner->moraleChange(10);
							}
						}
					}
				}

				victim->getStatistics()->wasUnconcious = true;
				noSound = true;
				statePushNext(new UnitDieBState(this, victim, getMod()->getDamageType(DT_NONE), noSound)); // no damage type used there
			}
			else
			{
				// piggyback of cleanup after script that change move type
				if (victim->haveNoFloorBelow() && victim->getMovementType() != MT_FLY)
				{
					_save->addFallingUnit(victim);
				}
			}
		}
	}

	BattleUnit *bu = _save->getSelectedUnit();
	if (coopSideIsMine(_save)) // coop: the side this machine plays
	{
		_parentState->resetUiButton();

		if (bu && !bu->isOut())
		{
			_parentState->updateUiButton(bu);
		}
	}
}

/**
 * Shows the infoboxes in the queue (if any).
 */
void BattlescapeGame::showInfoBoxQueue()
{
	for (auto* infoboxOKState : _infoboxQueue)
	{
		_parentState->getGame()->pushState(infoboxOKState);
	}

	_infoboxQueue.clear();
}

/**
 * Sets up a mission complete notification.
 */
void BattlescapeGame::missionComplete()
{
	Game *game = _parentState->getGame();
	if (game->getMod()->getDeployment(_save->getMissionType()))
	{
		std::string missionComplete = game->getMod()->getDeployment(_save->getMissionType())->getObjectivePopup();
		if (!missionComplete.empty())
		{
			_infoboxQueue.push_back(new InfoboxOKState(game->getLanguage()->getString(missionComplete)));
		}
	}
}

/**
 * Handles the result of non target actions, like priming a grenade.
 */
void BattlescapeGame::handleNonTargetAction()
{
	if (!_currentAction.targeting)
	{
		std::string error;
		_currentAction.cameraPosition = Position(0,0,-1);
		if (!_currentAction.result.empty())
		{
			_parentState->warning(_currentAction.result);
			_currentAction.result = "";
		}
		// ONE guarded coop call at the non-targeting
		// EXECUTION point - the baton check on both machines, and on a co-op
		// CLIENT the completed prime / unprime ships as a `prime` intent (a
		// melee as a `melee` intent) and
		// TRUE comes back, so none of the branches below runs there. FALSE on
		// the host (vanilla executes) and in single player.
		else if (coopInterceptNonTargetAction(&_currentAction, _save))
		{
		}
		else if (_currentAction.type == BA_PRIME && _currentAction.value > -1)
		{
			if (_currentAction.spendTU(&error))
			{
				_parentState->warning(_currentAction.weapon->getRules()->getPrimeActionMessage());
				_currentAction.weapon->setFuseTimer(_currentAction.value);
				playSound(_currentAction.weapon->getRules()->getPrimeSound()); // prime sound
				_save->getTileEngine()->calculateLighting(LL_UNITS, _currentAction.actor->getPosition());
				_save->getTileEngine()->calculateFOV(_currentAction.actor->getPosition(), _currentAction.weapon->getVisibilityUpdateRange(), false);
				coopHostPrime(_currentAction.actor, _currentAction.weapon, false);
			}
			else
			{
				_parentState->warning(error);
			}
		}
		else if (_currentAction.type == BA_UNPRIME)
		{
			if (_currentAction.spendTU(&error))
			{
				_parentState->warning(_currentAction.weapon->getRules()->getUnprimeActionMessage());
				_currentAction.weapon->setFuseTimer(-1);
				playSound(_currentAction.weapon->getRules()->getUnprimeSound()); // unprime sound
				_save->getTileEngine()->calculateLighting(LL_UNITS, _currentAction.actor->getPosition());
				_save->getTileEngine()->calculateFOV(_currentAction.actor->getPosition(), _currentAction.weapon->getVisibilityUpdateRange(), false);
				coopHostPrime(_currentAction.actor, _currentAction.weapon, true);
			}
			else
			{
				_parentState->warning(error);
			}
		}
		else if (_currentAction.type == BA_USE)
		{
			getTileEngine()->updateGameStateAfterScript(BattleActionAttack::GetBeforeShoot(_currentAction), TileEngine::invalid);
		}
		else if (_currentAction.type == BA_HIT)
		{
			if (_currentAction.haveTU(&error))
			{
				CoopArbiter::beginHostLocalCombat(_currentAction.actor, _currentAction.type);
				statePushBack(new MeleeAttackBState(this, _currentAction));
			}
			else
			{
				_parentState->warning(error);
			}
		}
		if (_currentAction.type != BA_HIT) // don't clear the action type if we're meleeing, let the melee action state take care of that
		{
			_currentAction.type = BA_NONE;
		}
		_parentState->updateSoldierInfo();
	}

	setupCursor();
}

/**
 * Sets the cursor according to the selected action.
 */
void BattlescapeGame::setupCursor()
{
	if (_currentAction.targeting)
	{
		if (_currentAction.type == BA_THROW)
		{
			getMap()->setCursorType(CT_THROW);
		}
		else if (_currentAction.type == BA_MINDCONTROL || _currentAction.type == BA_PANIC || _currentAction.type == BA_USE)
		{
			getMap()->setCursorType(CT_PSI);
		}
		else if (_currentAction.type == BA_LAUNCH)
		{
			getMap()->setCursorType(CT_WAYPOINT);
		}
		else
		{
			getMap()->setCursorType(CT_AIM);
		}
	}
	else if (_currentAction.type != BA_HIT)
	{
		_currentAction.actor = _save->getSelectedUnit();
		if (_currentAction.actor)
		{
			getMap()->setCursorType(CT_NORMAL, _currentAction.actor->getArmor()->getSize());
		}
		else
		{
			getMap()->setCursorType(CT_NORMAL);
		}
	}
}

/**
 * Determines whether a playable unit is selected. Normally only player side units can be selected, but in debug mode one can play with aliens too :)
 * Is used to see if stats can be displayed.
 * @return Whether a playable unit is selected.
 */
bool BattlescapeGame::playableUnitSelected() const
{
	return _save->getSelectedUnit() != 0 && (coopSideIsMine(_save) || _save->getDebugMode());
}

/**
 * Gives time slice to the front state.
 */
void BattlescapeGame::handleState()
{
	if (!_states.empty())
	{
		// end turn request?
		if (_states.front() == 0)
		{
			_states.pop_front();
			endTurn();
			return;
		}
		else
		{
			_states.front()->think();
		}
		getMap()->invalidate(); // redraw map
	}
}

/**
 * Pushes a state to the front of the queue and starts it.
 * @param bs Battlestate.
 */
void BattlescapeGame::statePushFront(BattleState *bs)
{
	if (coopClientBStateTripwire("statePushFront", bs)) return;
	_states.push_front(bs);
	bs->init();
}

/**
 * Pushes a state as the next state after the current one.
 * @param bs Battlestate.
 */
void BattlescapeGame::statePushNext(BattleState *bs)
{
	if (coopClientBStateTripwire("statePushNext", bs)) return;
	if (_states.empty())
	{
		_states.push_front(bs);
		bs->init();
	}
	else
	{
		_states.insert(++_states.begin(), bs);
	}

}

/**
 * Pushes a state to the back.
 * @param bs Battlestate.
 */
void BattlescapeGame::statePushBack(BattleState *bs)
{
	if (coopClientBStateTripwire("statePushBack", bs)) return;
	if (_states.empty())
	{
		_states.push_front(bs);
		// end turn request?
		if (_states.front() == 0)
		{
			_states.pop_front();
			endTurn();
			return;
		}
		else
		{
			bs->init();
		}
	}
	else
	{
		_states.push_back(bs);
	}
}

/**
 * Removes the current state.
 *
 * This is a very important function. It is called by a BattleState (walking, projectile is flying, explosions,...) at the moment this state has finished its action.
 * Here we check the result of that action and do all the aftermath.
 * The state is popped off the list.
 */
void BattlescapeGame::popState()
{
	if (Options::traceAI)
	{
		Log(LOG_INFO) << "BattlescapeGame::popState() #" << _AIActionCounter << " with " << (_save->getSelectedUnit() ? _save->getSelectedUnit()->getTimeUnits() : -9999) << " TU";
	}
	bool actionFailed = false;

	if (_states.empty()) return;

	auto* first = _states.front();
	BattleAction action = first->getAction();

	// ONE guarded coop call - on the
	// co-op HOST it latches a partner's (intent) action result for its
	// bt_action_end and reports the state as REMOTE, so the two host-screen side
	// effects below (the warning, the throw/launch cancel) skip it. False in SP.
	const bool coopRemoteAction = coopLatchActionResult(action);
	// coop (side-relative UI):
	// an actor of the non-player side THIS machine's seat commands, during that side (gm3's host and its aliens),
	// gets vanilla's PLAYER-side aftermath below: the failed-action warning, the throw / launch targeting cancel,
	// the visible pointer and setupCursor. False in single player, in classic / SHARED co-op and on a gm2 host
	// (there coopSideIsMine is the side == FACTION_PLAYER test); a client pushes no battle state at all.
	const bool coopOwnSideActor = action.actor && action.actor->getFaction() != FACTION_PLAYER
		&& action.actor->getFaction() == _save->getSide() && coopSideIsMine(_save);
	if (!coopRemoteAction && action.actor && !action.result.empty() && (action.actor->getFaction() == FACTION_PLAYER || coopOwnSideActor)
		&& _playerPanicHandled && (_save->getSide() == FACTION_PLAYER || _debugPlay || coopOwnSideActor))
	{
		_parentState->warning(action.result);
		actionFailed = true;
	}
	_deleted.push_back(first);
	_states.pop_front();
	first->deinit();

	// handle the end of this unit's actions
	if (action.actor && noActionsPending(action.actor))
	{
		if (action.actor->getFaction() == FACTION_PLAYER || coopOwnSideActor) // coop: + this seat's own non-player side
		{
			if (_save->getSide() == FACTION_PLAYER || coopOwnSideActor)
			{
				// after throwing the cursor returns to default cursor, after shooting it stays in targeting mode and the player can shoot again in the same mode (autoshot,snap,aimed)
				if (!coopRemoteAction && (action.type == BA_THROW || action.type == BA_LAUNCH) && !actionFailed)
				{
					// clean up the waypoints
					if (action.type == BA_LAUNCH)
					{
						_currentAction.waypoints.clear();
					}

					cancelCurrentAction(true);
				}
				_parentState->getGame()->getCursor()->setVisible(true);
				setupCursor();
			}
		}
		else
		{
			// ONE guarded term - a side a human
			// seat commands (gm2's alien seat) runs no AI, so an action that seat
			// ordered does not end the side here. False in SP.
			if (_save->getSide() != FACTION_PLAYER && !_debugPlay && !coopSuppressNonPlayerThink(_save))
			{
				// AI does three things per unit, before switching to the next, or it got killed before doing the second thing
				if (_AIActionCounter > 2 || _save->getSelectedUnit() == 0 || _save->getSelectedUnit()->isOut())
				{
					_AIActionCounter = 0;
					if (_states.empty() && _save->selectNextPlayerUnit(true) == 0)
					{
						if (!_save->getDebugMode())
						{
							_endTurnRequested = true;
							statePushBack(0); // end AI turn
						}
						else
						{
							_save->selectNextPlayerUnit();
							_debugPlay = true;
						}
					}
					if (_save->getSelectedUnit() && !coopPvpOffTurnHidesUnit(_save->getSelectedUnit())) // coop: the map is shown, an unseen unit stays unseen
					{
						getMap()->getCamera()->centerOnPosition(_save->getSelectedUnit()->getPosition());
					}
				}
			}
			else if (_debugPlay)
			{
				_parentState->getGame()->getCursor()->setVisible(true);
				setupCursor();
			}
		}
	}

	if (!_states.empty())
	{
		// end turn request?
		if (_states.front() == 0)
		{
			while (!_states.empty())
			{
				if (_states.front() == 0)
					_states.pop_front();
				else
					break;
			}
			if (_states.empty())
			{
				endTurn();
				return;
			}
			else
			{
				_states.push_back(0);
			}
		}
		// init the next state in queue
		_states.front()->init();
	}

	// the currently selected unit died or became unconscious or disappeared inexplicably
	if (_save->getSelectedUnit() == 0 || _save->getSelectedUnit()->isOut())
	{
		// coop: a partner's or opponent's running order - its own states and the reactions it draws - is not this machine's selection:
		// an empty selection (a PvP host off its own side) never cancels its front state. coopRemoteOrderRunning() is false in SP.
		if (_states.empty() || !_states.front() || !coopRemoteOrderRunning())
			cancelCurrentAction();
		// coop: in co-op the soldier can go down by the partner's order while this player aims with it. The cancel above
		// takes back only the last waypoint of a guided missile, so all of the aiming ends here.
		if (isCoopBattle() && _currentAction.targeting)
			cancelAllActions();
		getMap()->setCursorType(CT_NORMAL, 1);
		_parentState->getGame()->getCursor()->setVisible(true);
		if (_save->getSide() == FACTION_PLAYER)
			_save->setSelectedUnit(0);
		else
			_save->selectNextPlayerUnit(true, true);
	}
	_parentState->updateSoldierInfo();

	// Thin coop admission hook, at the exact point the just-popped chain leaves
	// _states empty. Guarded internally (coopOnChainQuiesced() no-ops outside an
	// active coop battle).
	if (_states.empty())
	{
		coopOnChainQuiesced();
	}
}

/**
 * Determines whether there are any actions pending for the given unit.
 * @param bu BattleUnit.
 * @return True if there are no actions pending.
 */
bool BattlescapeGame::noActionsPending(BattleUnit *bu)
{
	if (_states.empty()) return true;

	for (auto* battleState : _states)
	{
		if (battleState != 0 && battleState->getAction().actor == bu)
			return false;
	}

	return true;
}

/**
 * Sets the timer interval for think() calls of the state.
 * @param interval An interval in ms.
 */
void BattlescapeGame::setStateInterval(Uint32 interval)
{
	_parentState->setStateInterval(interval);
}


/**
 * Checks against reserved time units and energy units.
 * @param bu Pointer to the unit.
 * @param tu Number of time units to check.
 * @param energy Number of energy units to check.
 * @param justChecking True to suppress error messages, false otherwise.
 * @return bool Whether or not we got enough time units.
 */
bool BattlescapeGame::checkReservedTU(BattleUnit *bu, int tu, int energy, bool justChecking)
{
	BattleActionCost cost;
	cost.actor = bu;
	cost.type = _save->getTUReserved(); // avoid changing _tuReserved in this method
	cost.weapon = bu->getMainHandWeapon(false); // check TUs against slowest weapon if we have two weapons

	if (_save->getSide() != bu->getFaction() || _save->getSide() == FACTION_NEUTRAL)
	{
		return tu <= bu->getTimeUnits();
	}

	if (_save->getSide() == FACTION_HOSTILE && !_debugPlay) // aliens reserve TUs as a percentage rather than just enough for a single action.
	{
		AIModule *ai = bu->getAIModule();
		if (ai)
		{
			cost.type = ai->getReserveMode();
		}
		cost.updateTU();
		cost.Energy += energy;
		cost.Time = tu; //override original
		switch (cost.type)
		{
		case BA_SNAPSHOT: cost.Time += (bu->getBaseStats()->tu / 3); break; // 33%
		case BA_AUTOSHOT: cost.Time += ((bu->getBaseStats()->tu / 5)*2); break; // 40%
		case BA_AIMEDSHOT: cost.Time += (bu->getBaseStats()->tu / 2); break; // 50%
		default: break;
		}
		return cost.Time <= 0 || cost.haveTU();
	}

	cost.updateTU();
	// if the weapon has no autoshot, reserve TUs for snapshot
	if (cost.Time == 0 && cost.type == BA_AUTOSHOT)
	{
		cost.type = BA_SNAPSHOT;
		cost.updateTU();
	}
	// likewise, if we don't have a snap shot available, try aimed.
	if (cost.Time == 0 && cost.type == BA_SNAPSHOT)
	{
		cost.type = BA_AIMEDSHOT;
		cost.updateTU();
	}
	const int tuKneel = (_save->getKneelReserved() && !bu->isKneeled()  && bu->getArmor()->allowsKneeling(bu->getType() == "SOLDIER")) ? bu->getKneelDownCost() : 0;
	// no aimed shot available? revert to none.
	if (cost.Time == 0 && cost.type == BA_AIMEDSHOT)
	{
		if (tuKneel > 0)
		{
			cost.type = BA_KNEEL;
		}
		else
		{
			return true;
		}
	}

	cost.Time += tuKneel;

	//current TU is less that required for reserved shoot, we can't reserved anything.
	if (!cost.haveTU() && !justChecking)
	{
		return true;
	}

	cost.Time += tu;
	cost.Energy += energy;

	if ((cost.type != BA_NONE || _save->getKneelReserved()) && !cost.haveTU())
	{
		if (!justChecking)
		{
			if (tuKneel)
			{
				switch (cost.type)
				{
				case BA_KNEEL: _parentState->warning("STR_TIME_UNITS_RESERVED_FOR_KNEELING"); break;
				default: _parentState->warning("STR_TIME_UNITS_RESERVED_FOR_KNEELING_AND_FIRING");
				}
			}
			else
			{
				switch (_save->getTUReserved())
				{
				case BA_SNAPSHOT: _parentState->warning("STR_TIME_UNITS_RESERVED_FOR_SNAP_SHOT"); break;
				case BA_AUTOSHOT: _parentState->warning("STR_TIME_UNITS_RESERVED_FOR_AUTO_SHOT"); break;
				case BA_AIMEDSHOT: _parentState->warning("STR_TIME_UNITS_RESERVED_FOR_AIMED_SHOT"); break;
				default: ;
				}
			}
		}
		return false;
	}

	return true;
}



/**
 * Picks the first soldier that is panicking.
 * @return True when all panicking is over.
 */
bool BattlescapeGame::handlePanickingPlayer()
{
	for (auto* bu : *_save->getUnits())
	{
		if (bu->getFaction() == FACTION_PLAYER &&
			bu->getOriginalFaction() == FACTION_PLAYER &&
			handlePanickingUnit(bu))
		{
			return false;
		}
	}
	return true;
}

/**
 * coop: handlePanickingPlayer() for a side a human seat commands
 * (gm2 / gm3's hostile side) - the same loop with that side's faction.
 * @return True when all panicking is over.
 */
bool BattlescapeGame::coopHandlePanickingSide(UnitFaction side)
{
	for (auto* bu : *_save->getUnits())
	{
		if (bu->getFaction() == side &&
			bu->getOriginalFaction() == side &&
			handlePanickingUnit(bu))
		{
			return false;
		}
	}
	return true;
}

/**
 * coop (a human alien side): handlePanickingPlayer() for player 2's turn in a
 * hotseat battle - every unit of the active (swapped) player side, the aliens included (vanilla's loop
 * skips units whose original faction is not FACTION_PLAYER).
 * @return True when all panicking is over.
 */
bool BattlescapeGame::coopHandlePanickingHotseat()
{
	for (auto* bu : *_save->getUnits())
	{
		if (bu->getFaction() == FACTION_PLAYER && handlePanickingUnit(bu))
		{
			return false;
		}
	}
	return true;
}

/**
 * Common function for handling panicking units.
 * @return False when unit not in panicking mode.
 */
bool BattlescapeGame::handlePanickingUnit(BattleUnit *unit)
{
	UnitStatus status = unit->getStatus();
	if (status != STATUS_PANICKING && status != STATUS_BERSERK) return false;
	_save->setSelectedUnit(unit);
	_parentState->getMap()->setCursorType(CT_NONE);

	// play panic/berserk sounds first
	bool soundPlayed = false;
	{
		std::vector<int> sounds;
		if (unit->getUnitRules())
		{
			// aliens, civilians, xcom HWPs
			if (status == STATUS_PANICKING)
				sounds = unit->getUnitRules()->getPanicSounds();
			else
				sounds = unit->getUnitRules()->getBerserkSounds();
		}
		else if (unit->getGeoscapeSoldier())
		{
			// xcom soldiers (male/female)
			if (unit->getGeoscapeSoldier()->getGender() == GENDER_MALE)
			{
				if (status == STATUS_PANICKING)
					sounds = unit->getGeoscapeSoldier()->getRules()->getMalePanicSounds();
				else
					sounds = unit->getGeoscapeSoldier()->getRules()->getMaleBerserkSounds();
			}
			else
			{
				if (status == STATUS_PANICKING)
					sounds = unit->getGeoscapeSoldier()->getRules()->getFemalePanicSounds();
				else
					sounds = unit->getGeoscapeSoldier()->getRules()->getFemaleBerserkSounds();
			}
		}
		if (!sounds.empty())
		{
			soundPlayed = true;
			if (sounds.size() > 1)
				playSound(sounds[RNG::generate(0, sounds.size() - 1)]);
			else
				playSound(sounds.front());
		}
	}

	// show a little infobox with the name of the unit and "... is panicking"
	Game *game = _parentState->getGame();
	if (coopUnitVisibleHere(unit) || !Options::noAlienPanicMessages) // coop: seen by the side this machine plays
	{
		if (coopHostPartnerCamera(unit, "panic")) {} else
		getMap()->getCamera()->centerOnPosition(unit->getPosition());
		if (status == STATUS_PANICKING)
		{
			if (coopHostDivertUnitMessage(unit, "STR_HAS_PANICKED", unit)) {} else
			game->pushState(new InfoboxState(game->getLanguage()->getString("STR_HAS_PANICKED", unit->getGender()).arg(unit->getName(game->getLanguage()))));
		}
		else
		{
			if (coopHostDivertUnitMessage(unit, "STR_HAS_GONE_BERSERK", unit)) {} else
			game->pushState(new InfoboxState(game->getLanguage()->getString("STR_HAS_GONE_BERSERK", unit->getGender()).arg(unit->getName(game->getLanguage()))));
		}
	}
	else if (soundPlayed)
	{
		// simulate a small pause by using an invisible infobox
		if (coopHostDivertUnitMessage(unit, "", nullptr)) {} else
		game->pushState(new InfoboxState(""));
	}


	bool flee = RNG::percent(50);
	BattleAction ba;
	ba.actor = unit;
	if (status == STATUS_PANICKING && flee) // 1/2 chance to freeze and 1/2 chance try to flee, STATUS_BERSERK is handled in the panic state.
	{
		BattleItem *item = unit->getRightHandWeapon();
		if (item)
		{
			dropItem(unit->getPosition(), item, true);
		}
		item = unit->getLeftHandWeapon();
		if (item)
		{
			dropItem(unit->getPosition(), item, true);
		}
		// let's try a few times to get a tile to run to.
		for (int i= 0; i < 20; i++)
		{
			ba.target = Position(unit->getPosition().x + RNG::generate(-5,5), unit->getPosition().y + RNG::generate(-5,5), unit->getPosition().z);

			if (i >= 10 && ba.target.z > 0) // if we've had more than our fair share of failures, try going down.
			{
				ba.target.z--;
				if (i >= 15 && ba.target.z > 0) // still failing? try further down.
				{
					ba.target.z--;
				}
			}
			if (_save->getTile(ba.target)) // sanity check the tile.
			{
				_save->getPathfinding()->calculate(ba.actor, ba.target, ba.getMoveType());
				if (_save->getPathfinding()->getStartDirection() != -1) // sanity check the path.
				{
					// ONE guarded coop call - on the co-op HOST
					// the panic runs in its own `panic` context and this flee walk
					// streams under it. No-op in single player and on a client.
					coopNotePanicFleeWalk(ba.actor, _save);
					statePushBack(new UnitWalkBState(this, ba));
					break;
				}
			}
		}
	}
	// ONE guarded coop call - on the co-op HOST the
	// `panic` cue {unit, mode} opens the action (in the context opened for a
	// flee). No-op in single player and on a client.
	coopCuePanic(unit, flee);
	// Time units can only be reset after everything else occurs
	statePushBack(new UnitPanicBState(this, ba.actor));

	return true;
}

/**
  * Cancels the current action the user had selected (firing, throwing,..)
  * @param bForce Force the action to be cancelled.
  * @return Whether an action was cancelled or not.
  */
bool BattlescapeGame::cancelCurrentAction(bool bForce)
{
	bool bPreviewed = Options::battleNewPreviewPath != PATH_NONE;

	if (_save->getPathfinding()->removePreview() && bPreviewed) return true;

	if (_states.empty() || bForce)
	{
		if (_currentAction.targeting)
		{
			if (_currentAction.type == BA_LAUNCH && !_currentAction.waypoints.empty())
			{
				_currentAction.waypoints.pop_back();
				if (!getMap()->getWaypoints()->empty())
				{
					getMap()->getWaypoints()->pop_back();
				}
				if (_currentAction.waypoints.empty())
				{
					_parentState->showLaunchButton(false);
				}
				return true;
			}
			else if (_currentAction.type == BA_AUTOSHOT && _currentAction.sprayTargeting && !_currentAction.waypoints.empty())
			{
				_currentAction.waypoints.pop_back();
				if (!getMap()->getWaypoints()->empty())
				{
					getMap()->getWaypoints()->pop_back();
				}

				if (_currentAction.waypoints.empty())
				{
					_currentAction.sprayTargeting = false;
					getMap()->getWaypoints()->clear();
				}
				return true;
			}
			else
			{
				if (Options::battleConfirmFireMode && !_currentAction.waypoints.empty())
				{
					_currentAction.waypoints.pop_back();
					getMap()->getWaypoints()->pop_back();
					return true;
				}
				_currentAction.targeting = false;
				_currentAction.type = BA_NONE;
				_currentAction.skillRules = nullptr;
				_currentAction.result = ""; // TODO
				setupCursor();
				_parentState->getGame()->getCursor()->setVisible(true);
				return true;
			}
		}
	}
	else if (!_states.empty() && _states.front() != 0)
	{
		_states.front()->cancel();
		return true;
	}

	return false;
}

/**
  * Cancels all selected user actions.
  */
void BattlescapeGame::cancelAllActions()
{
	_save->getPathfinding()->removePreview();

	_currentAction.waypoints.clear();
	getMap()->getWaypoints()->clear();
	_parentState->showLaunchButton(false);

	_currentAction.targeting = false;
	_currentAction.type = BA_NONE;
	_currentAction.skillRules = nullptr;
	_currentAction.result = ""; // TODO
	setupCursor();
	_parentState->getGame()->getCursor()->setVisible(true);
}

/**
 * Gets a pointer to access action members directly.
 * @return Pointer to action.
 */
BattleAction *BattlescapeGame::getCurrentAction()
{
	return &_currentAction;
}

/**
 * Determines whether an action is currently going on?
 * @return true or false.
 */
bool BattlescapeGame::isBusy() const
{
	return !_states.empty();
}

/**
 * coop: the OWNER unit of the
 * action chain currently running, ignoring the consequence states
 * (UnitDieBState / UnitFallBState / ExplosionBState) that get pushed to the
 * FRONT of the queue mid-chain - their actor is the victim, not the unit whose
 * action this is. Scans front-to-back for the first non-consequence state with a
 * player actor.
 *
 * The same accessor as in older versions, byte for byte. It is a
 * read-only accessor, not a hook: it mints nothing, changes no state and is never
 * called outside a co-op battle. The one caller is the seat-attributed
 * "Please wait for {0}'s action to finish" driver, whose logic lives in
 * src/CoopMod (CoopBattleUi / CoopArbiter) exactly as the vanilla-file rule
 * requires - only the _states scan, which needs the private member, is here.
 * @return the acting player unit, or 0 when idle / only consequence states remain.
 */
BattleUnit *BattlescapeGame::getPrimaryBusyActor() const
{
	for (BattleState *bs : _states)
	{
		if (!bs) continue; // the end-turn marker (statePushBack(0)) is a null entry
		if (dynamic_cast<UnitDieBState*>(bs) || dynamic_cast<UnitFallBState*>(bs)
			|| dynamic_cast<ExplosionBState*>(bs))
		{
			continue;
		}
		BattleUnit *actor = bs->getAction().actor;
		if (actor && actor->getFaction() == FACTION_PLAYER)
		{
			return actor;
		}
	}
	return 0;
}

/**
 * Activates primary action (left click).
 * @param pos Position on the map.
 */
void BattlescapeGame::primaryAction(Position pos)
{
	// The co-op seat guard sits on the COMMANDING ARMS, not on this whole
	// function: the select-unit branch below is reached through this same
	// function, so gating the whole function would make click-to-select dead
	// on a co-op client, and a seat CAN select what it commands. The guarded
	// arms are the targeting/BA_LAUNCH/spray block immediately below and the
	// walk-confirm arm further down. Exactly ONE branch is exempt - the
	// select-unit branch - and that branch carries its OWN seat filter
	// (CoopBattleUi::refuseSelectUnitClick), because vanilla gates it on
	// `unit->getFaction() == _save->getSide()` and nothing else.
	//
	// WHY THE WALK ARM KEEPS ITS GUARD (the trap this comment exists to keep shut):
	// the walk arm is `else if (playableUnitSelected())`, and
	// playableUnitSelected() is `getSelectedUnit() != 0 && (side ==
	// FACTION_PLAYER || debug)` (:1146) - TRUE on a co-op client during the
	// player side - and that arm ends in `statePushBack(new
	// UnitWalkBState(...))`, a local state mint on a client. Its guard keeps
	// ownership + active side, and coopInterceptWalkConfirm() turns a client's
	// walk into an intent before that push (see the walk-confirm arm).
	// Nothing above this point mints state: bPreviewed is a local,
	// Map::resetObstacles() clears the display-only Tile::_obstacle bits (not
	// serialized, not hashed), and _currentAction is machine-local scratch.
	bool bPreviewed = Options::battleNewPreviewPath != PATH_NONE;

	getMap()->resetObstacles();

	if (_currentAction.targeting && _save->getSelectedUnit())
	{
		// COMMANDING ARM (targeting confirm / BA_LAUNCH + spray waypoints):
		// stays gated, as the entry guard had it. ONE guarded call, permissive
		// outside coop. the gate SPLITS like the walk arm below - a
		// kind whose intercept exists keeps ownership + active side here and
		// its hostSim/baton terms move down to its execution point; every
		// other kind keeps the old hostSim AND coopMayCommand gate - see
		// BattleAuthority.h (coopBlockTargetingArm).
		if (coopBlockTargetingArm(_save->getSelectedUnit(), _save))
		{
			return;
		}

		if (_currentAction.type != BA_THROW && _currentAction.weapon && _currentAction.weapon->getRules()->isOutOfRange(_currentAction.actor->distance3dToPositionSq(pos)))
		{
			_parentState->warning("STR_OUT_OF_RANGE");
			return;
		}
		if (_currentAction.type == BA_LAUNCH)
		{
			int maxWaypoints = _currentAction.weapon->getCurrentWaypoints();
			if ((int)_currentAction.waypoints.size() < maxWaypoints || maxWaypoints == -1)
			{
				_parentState->showLaunchButton(true);
				_currentAction.waypoints.push_back(pos);
				getMap()->getWaypoints()->push_back(pos);
			}
		}
		else if (_currentAction.sprayTargeting) // Special "spray" autoshot that allows placing shots between waypoints
		{
			int maxWaypoints = _currentAction.weapon->getRules()->getSprayWaypoints();
			if ((int)_currentAction.waypoints.size() >= maxWaypoints ||
				(_save->isCtrlPressed(true) && _save->isShiftPressed(true)) ||
				(!Options::battleConfirmFireMode && (int)_currentAction.waypoints.size() == maxWaypoints - 1))
			{
				// If we're firing early, pick one last waypoint.
				if ((int)_currentAction.waypoints.size() < maxWaypoints)
				{
					_currentAction.waypoints.push_back(pos);
					getMap()->getWaypoints()->push_back(pos);
				}

				getMap()->setCursorType(CT_NONE);

				// Populate the action's waypoints with the positions we want to fire at
				// Start from the last shot and move to the first, since we'll be using the last element first and then pop_back()
				int numberOfShots = _currentAction.weapon->getRules()->getConfigAuto()->shots;
				int numberOfWaypoints = _currentAction.waypoints.size();
				_currentAction.waypoints.clear();
				for (int i = numberOfShots - 1; i > 0; --i)
				{
					// Evenly space shots along the waypoints according to number of waypoints and the number of shots
					// Use voxel positions to get more uniform spacing
					// We add Position(8, 8, 12) to target middle of tile
					int waypointIndex = std::max(0, std::min(numberOfWaypoints - 1, i * (numberOfWaypoints - 1) / (numberOfShots - 1)));
					Position previousWaypoint = getMap()->getWaypoints()->at(waypointIndex).toVoxel() + TileEngine::voxelTileCenter;
					Position nextWaypoint = getMap()->getWaypoints()->at(std::min((int)getMap()->getWaypoints()->size() - 1, waypointIndex + 1)).toVoxel() + TileEngine::voxelTileCenter;
					Position targetPos;
					targetPos.x = previousWaypoint.x + (nextWaypoint.x - previousWaypoint.x) * (i * (numberOfWaypoints - 1) % (numberOfShots - 1)) / (numberOfShots - 1);
					targetPos.y = previousWaypoint.y + (nextWaypoint.y - previousWaypoint.y) * (i * (numberOfWaypoints - 1) % (numberOfShots - 1)) / (numberOfShots - 1);
					targetPos.z = previousWaypoint.z + (nextWaypoint.z - previousWaypoint.z) * (i * (numberOfWaypoints - 1) % (numberOfShots - 1)) / (numberOfShots - 1);

					_currentAction.waypoints.push_back(targetPos);
				}
				_currentAction.waypoints.push_back(getMap()->getWaypoints()->front().toVoxel() + TileEngine::voxelTileCenter);
				_currentAction.target = _currentAction.waypoints.back().toTile();

				getMap()->getWaypoints()->clear();
				_parentState->getGame()->getCursor()->setVisible(false);
				_currentAction.cameraPosition = getMap()->getCamera()->getMapOffset();
				// ONE guarded coop call at the spray's
				// EXECUTION point, after vanilla's own spread - the baton check on
				// both machines, and on a co-op CLIENT the spray ships as a `shoot`
				// intent with its shot voxels and TRUE comes back, so nothing below
				// runs there. FALSE on the host (vanilla executes) and in single player.
				if (coopInterceptFireConfirm(&_currentAction, _save)) return;
				if (coopClientBStateTripwire("primaryAction.spray")) return;
				CoopArbiter::beginHostLocalCombat(_currentAction.actor, _currentAction.type);
				_states.push_back(new ProjectileFlyBState(this, _currentAction));
				statePushFront(new UnitTurnBState(this, _currentAction));
				_currentAction.sprayTargeting = false;
				_currentAction.waypoints.clear();
			}
			else if ((int)_currentAction.waypoints.size() < maxWaypoints)
			{
				_currentAction.waypoints.push_back(pos);
				getMap()->getWaypoints()->push_back(pos);
			}
		}
		else if (_currentAction.type == BA_AUTOSHOT &&
			_currentAction.weapon->getRules()->getSprayWaypoints() > 0 &&
			_save->isCtrlPressed(true) &&
			_save->isShiftPressed(true) &&
			_currentAction.waypoints.empty()) // Starts the spray autoshot targeting
		{
			_currentAction.sprayTargeting = true;
			_currentAction.waypoints.push_back(pos);
			getMap()->getWaypoints()->push_back(pos);
		}
		else if (_currentAction.type == BA_USE && _currentAction.weapon->getRules()->getBattleType() == BT_MINDPROBE)
		{
			auto* targetUnit = _save->selectUnit(pos);
			if (targetUnit && targetUnit->getFaction() != _save->getSelectedUnit()->getFaction() && targetUnit->getVisible())
			{
				if (!_currentAction.weapon->getRules()->isLOSRequired() ||
					(_currentAction.actor->getFaction() == FACTION_PLAYER && targetUnit->getFaction() != FACTION_HOSTILE) ||
					std::find(_currentAction.actor->getVisibleUnits()->begin(), _currentAction.actor->getVisibleUnits()->end(), targetUnit) != _currentAction.actor->getVisibleUnits()->end())
				{
					// ONE guarded coop call at the mind
					// probe's EXECUTION point, after vanilla's own target checks -
					// the baton check on both machines, and on a co-op CLIENT the
					// probe ships as a `use_item` intent and TRUE comes back (the
					// client opens UnitInfoState at its own order's end).
					// FALSE on the host (vanilla executes) and in single player.
					if (coopInterceptPsiConfirm(&_currentAction, targetUnit, _save)) return;
					std::string error;
					if (_currentAction.spendTU(&error))
					{
						coopHostMindProbe(&_currentAction, targetUnit); // coop: the host's own probe rides a `host` context's ev
						_parentState->getGame()->getMod()->getSoundByDepth(_save->getDepth(), _currentAction.weapon->getRules()->getHitSound())->play(-1, getMap()->getSoundAngle(pos));
						_parentState->getGame()->pushState (new UnitInfoState(targetUnit, _parentState, false, true));
						cancelCurrentAction();
					}
					else
					{
						_parentState->warning(error);
					}
				}
				else
				{
					_parentState->warning("STR_LINE_OF_SIGHT_REQUIRED");
				}
			}
		}
		else if ((_currentAction.type == BA_PANIC || _currentAction.type == BA_MINDCONTROL || _currentAction.type == BA_USE) && _currentAction.weapon->getRules()->getBattleType() == BT_PSIAMP)
		{
			auto* targetUnit = _save->selectUnit(pos);
			if (targetUnit)
			{
				const UnitFaction targetFaction = targetUnit->getFaction();
				const UnitFaction attackerFaction = _currentAction.actor->getFaction();

				bool knowTarget = true;
				if (attackerFaction == FACTION_PLAYER || attackerFaction == FACTION_NEUTRAL)
				{
					knowTarget = targetUnit->getVisible();
				}
				else if (attackerFaction == FACTION_HOSTILE) // for debugging
				{
					if (targetFaction != FACTION_HOSTILE)
					{
						const int coopKnow = coopHumanKnowsTarget(_currentAction.actor, targetUnit, _save); // coop
						knowTarget = coopKnow >= 0 ? coopKnow == 1 : (_currentAction.actor->getAIModule()
							? _currentAction.actor->getAIModule()->validTarget(targetUnit, false, true) // different flags than AI used because AI consider strategy
							: false);
					}
					else
					{
						knowTarget = true;
					}
				}

				bool psiTargetAllowed = knowTarget && _currentAction.weapon->getRules()->isTargetAllowed(targetFaction, attackerFaction);
				if (_currentAction.type == BA_MINDCONTROL && attackerFaction == targetFaction)
				{
					// no mind controlling allies, unwanted side effects
					psiTargetAllowed = false;
				}
				else if (_currentAction.type == BA_PANIC && targetUnit->getUnitRules() && !targetUnit->getUnitRules()->canPanic())
				{
					psiTargetAllowed = false;
				}
				else if (_currentAction.type == BA_MINDCONTROL && targetUnit->getUnitRules() && !targetUnit->getUnitRules()->canBeMindControlled())
				{
					psiTargetAllowed = false;
				}

				if (psiTargetAllowed)
				{
					_currentAction.updateTU();
					_currentAction.target = pos;
					if (!_currentAction.weapon->getRules()->isLOSRequired() ||
						(attackerFaction == FACTION_PLAYER && targetFaction != FACTION_HOSTILE) ||
						std::find(_currentAction.actor->getVisibleUnits()->begin(), _currentAction.actor->getVisibleUnits()->end(), targetUnit) != _currentAction.actor->getVisibleUnits()->end())
					{
						// get the sound/animation started
						getMap()->setCursorType(CT_NONE);
						_parentState->getGame()->getCursor()->setVisible(false);
						_currentAction.cameraPosition = getMap()->getCamera()->getMapOffset();
						// ONE guarded coop call at the psi
						// attack's EXECUTION point, after vanilla's own target checks
						// and pre-execution display - the baton check on both
						// machines, and on a co-op CLIENT the attack ships as a `psi`
						// intent and TRUE comes back, so nothing below runs there.
						// FALSE on the host (vanilla executes) and in single player.
						if (coopInterceptPsiConfirm(&_currentAction, targetUnit, _save)) return;
						CoopArbiter::beginHostLocalCombat(_currentAction.actor, _currentAction.type);
						statePushBack(new PsiAttackBState(this, _currentAction));
					}
					else
					{
						_parentState->warning("STR_LINE_OF_SIGHT_REQUIRED");
					}
				}
				else if (knowTarget)
				{
					//TODO: add `warning` that we can't target given unit
				}
			}
		}
		else if (Options::battleConfirmFireMode && (_currentAction.waypoints.empty() || pos != _currentAction.waypoints.front()))
		{
			_currentAction.waypoints.clear();
			_currentAction.waypoints.push_back(pos);
			getMap()->getWaypoints()->clear();
			getMap()->getWaypoints()->push_back(pos);
		}
		else
		{
			_currentAction.target = pos;
			getMap()->setCursorType(CT_NONE);

			if (Options::battleConfirmFireMode)
			{
				_currentAction.waypoints.clear();
				getMap()->getWaypoints()->clear();
			}

			_parentState->getGame()->getCursor()->setVisible(false);
			_currentAction.cameraPosition = getMap()->getCamera()->getMapOffset();
			// ONE guarded coop call at the shot's
			// EXECUTION point - the baton check on both machines, and on a
			// co-op CLIENT the completed action ships as a `shoot` intent (a
			// throw as a `throw` intent) and
			// TRUE comes back, so nothing below runs there. FALSE on the host
			// (vanilla executes) and in single player.
			if (coopInterceptFireConfirm(&_currentAction, _save)) return;
			if (coopClientBStateTripwire("primaryAction.fire")) return;
			CoopArbiter::beginHostLocalCombat(_currentAction.actor, _currentAction.type);
			_states.push_back(new ProjectileFlyBState(this, _currentAction));
			statePushFront(new UnitTurnBState(this, _currentAction)); // first of all turn towards the target
		}
	}
	else
	{
		_currentAction.actor = _save->getSelectedUnit();
		BattleUnit *unit = _save->selectUnit(pos);
		if (unit && unit == _save->getSelectedUnit() && (coopUnitVisibleHere(unit) || _debugPlay))
		{
			playUnitResponseSound(unit, 3); // "annoyed" sound
		}
		if (unit && unit != _save->getSelectedUnit() && (coopUnitVisibleHere(unit) || _debugPlay))
		{
		//  -= select unit =-
			if (unit->getFaction() == _save->getSide())
			{
				// THE seat filter for click-to-select.
				// Vanilla's condition above is faction-only, so without this a
				// co-op seat could select a soldier it does not command. One
				// guarded call; it also puts "Not one of your soldiers"
				// on the _txtCoopWait banner. Permissive outside coop, so SP
				// click-to-select is byte-identical.
				if (CoopBattleUi::refuseSelectUnitClick(unit))
				{
					return;
				}
				_save->setSelectedUnit(unit);
				_parentState->updateSoldierInfo();
				cancelCurrentAction();
				setupCursor();
				_currentAction.actor = unit;
				playUnitResponseSound(unit, 0); // "select unit" sound
			}
		}
		else if (playableUnitSelected())
		{
			// COMMANDING ARM (walk confirm). A client ground-click mints nothing:
			// it becomes a walk INTENT, so the gate SPLITS - it is not weakened. ONE
			// guarded call here keeps the OWNERSHIP + active-side term, ahead of any
			// preview, because the ownership wall forbids a seat even PREVIEWING
			// a unit it does not command; refusals still bump the same
			// coopLocalExecBlocked counter. The hostSim ("only the simulating
			// machine may EXECUTE") term moves DOWN to coopInterceptWalkConfirm()
			// immediately before the statePushBack below, where a co-op CLIENT
			// now ships the previewed plan as a bt_intent instead of refusing -
			// and still never reaches that push.
			// Everything between here and there is machine-local display scratch:
			// Pathfinding's `_path`/`_totalTUCost` and the preview's
			// Tile::_preview/_markerColor/_tuMarker are not serialized and not
			// hashed, and `_tuReserved` (which previewPath toggles and restores)
			// is saveBlob-EXCLUDED. Permissive outside co-op, so SP is
			// byte-identical.
			if (coopBlockWalkArm(_save->getSelectedUnit(), _save))
			{
				return;
			}

			bool isCtrlPressed = Options::strafe && _save->isCtrlPressed(true);
			bool isAltPressed = Options::strafe && _save->isAltPressed(true);
			bool isShiftPressed = _save->isShiftPressed(true);
			if (bPreviewed && (
				_currentAction.target != pos ||
				_save->getPathfinding()->isModifierCtrlUsed() != isCtrlPressed ||
				_save->getPathfinding()->isModifierAltUsed() != isAltPressed))
			{
				_save->getPathfinding()->removePreview();
			}
			_currentAction.target = pos;
			_save->getPathfinding()->calculate(_currentAction.actor, _currentAction.target, BAM_NORMAL); // precalculate move

			_currentAction.strafe = false;
			_currentAction.run = false;
			_currentAction.sneak = false;

			if (isCtrlPressed)
			{
				if (_save->getPathfinding()->getPath().size() > 1 || isAltPressed)
				{
					_currentAction.run = _save->getSelectedUnit()->getArmor()->allowsRunning(_save->getSelectedUnit()->isSmallUnit());
				}
				else
				{
					_currentAction.strafe = _save->getSelectedUnit()->getArmor()->allowsStrafing(_save->getSelectedUnit()->isSmallUnit());
				}
			}
			else if (isAltPressed)
			{
				_currentAction.sneak = _save->getSelectedUnit()->getArmor()->allowsSneaking(_save->getSelectedUnit()->isSmallUnit());
			}

			// recalculate path after setting new move types
			if (BAM_NORMAL != _currentAction.getMoveType())
			{
				_save->getPathfinding()->calculate(_currentAction.actor, _currentAction.target, _currentAction.getMoveType());
			}

			// if running or shifting, ignore spotted enemies (i.e. don't stop)
			_currentAction.ignoreSpottedEnemies = (_currentAction.run && Mod::EXTENDED_RUNNING_COST) || isShiftPressed;

			if (bPreviewed && !_save->getPathfinding()->previewPath() && _save->getPathfinding()->getStartDirection() != -1)
			{
				_save->getPathfinding()->removePreview();
				bPreviewed = false;
			}

			if (!bPreviewed && _save->getPathfinding()->getStartDirection() != -1)
			{
				//  -= start walking =-
				// ONE guarded coop call at the
				// EXECUTION point. On a co-op CLIENT it ships the plan
				// Pathfinding is holding as a `bt_intent walk` (through the
				// one intent builder) and returns true, so the push below never
				// runs on a thin client. On the co-op HOST it stamps this walk's
				// action context and returns false so vanilla executes
				// exactly as before. False in single player.
				if (coopInterceptWalkConfirm(_currentAction.actor, _currentAction.target,
					_currentAction.run, _currentAction.strafe, _currentAction.sneak,
					_currentAction.ignoreSpottedEnemies, _save))
				{
					return;
				}
				getMap()->setCursorType(CT_NONE);
				_parentState->getGame()->getCursor()->setVisible(false);
				statePushBack(new UnitWalkBState(this, _currentAction));
				playUnitResponseSound(_currentAction.actor, 1); // "start moving" sound
			}
		}
	}
}

/**
 * Activates secondary action (right click).
 * @param pos Position on the map.
 */
void BattlescapeGame::secondaryAction(Position pos)
{
	// The full commandsUnit/mySideActive gate: suppress a coop client's
	// secondary-click (turn/door) on a unit this machine's seat does not
	// command, or when this machine's side isn't currently active. One guarded
	// call, permissive outside coop.
	BattleUnit* selected = _save->getSelectedUnit();
	if (!coopMayCommand(selected, _save))
	{
		coopRefuseIfReadied(selected, _save); // coop: the "press END TURN again" text while readied
		return;
	}

	// A coop CLIENT commanding its own unit SENDS an intent instead of running
	// vanilla locally - host-local player input never enters the intent path,
	// so only the HOST ever runs vanilla directly. coopMayCommand() above already
	// proved this machine commands `selected` and its side is active; the only
	// question left is which role this machine has.
	if (isCoopBattle() && !coopBattleAuthority().hostSim)
	{
		// The right-click half of the
		// pending-intent CANCEL CONTROL. One guarded call - returns false (and
		// does nothing) unless a busy-denied intent is actually being held, in
		// which case this right-click CLEARS it instead of stacking a second
		// order behind it.
		if (CoopArbiter::cancelPendingIntent())
		{
			return;
		}

		const bool turretTurn = Options::strafe && _save->isCtrlPressed(true) && selected->getTurretType() > -1;
		const int toDir = selected->directionTo(pos);
		CoopArbiter::sendClientIntent("turn", selected->getId(), toDir, turretTurn);
		return;
	}

	// The host's own local turn in a coop battle: mint+push this
	// chain's coop action context BEFORE the vanilla push below, so
	// UnitTurnBState::think()'s completion hook and the popState quiescence
	// hook's bt_action_end emit both fire for it exactly as they already do
	// for an admitted remote intent. No-op (and therefore free) outside an
	// active coop battle - true on every SP click.
	if (isCoopBattle())
	{
		const bool turretTurn = Options::strafe && _save->isCtrlPressed(true) && selected->getTurretType() > -1;
		CoopArbiter::beginHostLocalTurn(selected, turretTurn);
	}

	//  -= turn to or open door =-
	_currentAction.target = pos;
	_currentAction.actor = selected;
	_currentAction.strafe = Options::strafe && _save->isCtrlPressed(true) && selected->getTurretType() > -1;
	statePushBack(new UnitTurnBState(this, _currentAction));
}

/**
 * Handler for the blaster launcher button.
 */
void BattlescapeGame::launchAction()
{
	_parentState->showLaunchButton(false);
	getMap()->getWaypoints()->clear();
	_currentAction.target = _currentAction.waypoints.front();
	getMap()->setCursorType(CT_NONE);
	_parentState->getGame()->getCursor()->setVisible(false);
	_currentAction.cameraPosition = getMap()->getCamera()->getMapOffset();
	// ONE guarded coop call at the launch's
	// EXECUTION point - the baton check on both machines, and on a co-op
	// CLIENT the completed launch ships as a `shoot` intent (action "launch")
	// and TRUE comes back. FALSE on the host (vanilla executes) and in SP.
	if (coopInterceptFireConfirm(&_currentAction, _save)) return;
	if (coopClientBStateTripwire("launchAction")) return;
	CoopArbiter::beginHostLocalCombat(_currentAction.actor, _currentAction.type);
	_states.push_back(new ProjectileFlyBState(this, _currentAction));
	statePushFront(new UnitTurnBState(this, _currentAction)); // first of all turn towards the target
}

/**
 * Handler for the psi button.
 */
void BattlescapeGame::psiButtonAction()
{
	if (!_currentAction.waypoints.empty()) // in case waypoints were set with a blaster launcher, avoid accidental misclick
		return;
	BattleItem *item = _save->getSelectedUnit()->getSpecialWeapon(BT_PSIAMP);
	_currentAction.type = BA_NONE;
	if (item->getRules()->getCostPanic().Time > 0)
	{
		_currentAction.type = BA_PANIC;
	}
	else if (item->getRules()->getCostUse().Time > 0)
	{
		_currentAction.type = BA_USE;
	}
	if (_currentAction.type != BA_NONE)
	{
		_currentAction.targeting = true;
		_currentAction.weapon = item;
		_currentAction.updateTU();
		setupCursor();
	}
}

/**
 * Handler for the psi attack result message.
 */
void BattlescapeGame::psiAttackMessage(BattleActionAttack attack, BattleUnit *victim)
{
	if (victim)
	{
		Game *game = getSave()->getBattleState()->getGame();
		if (attack.attacker->getFaction() != FACTION_NEUTRAL && !coopFactionIsMine((int)attack.attacker->getFaction())) // coop: an opponent's attack (vanilla: FACTION_HOSTILE)
		{
			// show a little infobox with the name of the unit and "... is under alien control"
			if (attack.type == BA_MINDCONTROL)
				if (coopHostDivertUnitMessage(victim, "STR_IS_UNDER_ALIEN_CONTROL", victim)) {} else
				game->pushState(new InfoboxState(game->getLanguage()->getString("STR_IS_UNDER_ALIEN_CONTROL", victim->getGender()).arg(victim->getName(game->getLanguage()))));
		}
		else
		{
			// show a little infobox if it's successful
			if (attack.type == BA_PANIC)
				if (coopHostDivertUnitMessage(attack.attacker, "STR_MORALE_ATTACK_SUCCESSFUL", nullptr)) {} else
				game->pushState(new InfoboxState(game->getLanguage()->getString("STR_MORALE_ATTACK_SUCCESSFUL")));
			else if (attack.type == BA_MINDCONTROL)
			{
				if (attack.weapon_item->getRules()->convertToCivilian() && victim->getOriginalFaction() == FACTION_HOSTILE)
					if (coopHostDivertUnitMessage(attack.attacker, "STR_MIND_CONTROL_SUCCESSFUL_ALT", nullptr)) {} else
					game->pushState(new InfoboxState(game->getLanguage()->getString("STR_MIND_CONTROL_SUCCESSFUL_ALT")));
				else
					if (coopHostDivertUnitMessage(attack.attacker, "STR_MIND_CONTROL_SUCCESSFUL", nullptr)) {} else
					game->pushState(new InfoboxState(game->getLanguage()->getString("STR_MIND_CONTROL_SUCCESSFUL")));
			}
			getSave()->getBattleState()->updateSoldierInfo();
		}
	}
}


/**
 * Moves a unit up or down.
 * @param unit The unit.
 * @param dir Direction DIR_UP or DIR_DOWN.
 */
void BattlescapeGame::moveUpDown(BattleUnit *unit, int dir)
{
	_currentAction.target = unit->getPosition();
	if (dir == Pathfinding::DIR_UP)
	{
		_currentAction.target.z++;
	}
	else
	{
		_currentAction.target.z--;
	}
	// A co-op CLIENT sends the level change as a walk order to the tile above or
	// below, the order a map click on that tile sends, and changes nothing
	// locally: the order builder plans its own route, and the host's walk stands
	// a kneeling unit up first, as it does for any walk. coopInterceptWalkConfirm()
	// returns true on a client whether or not the order went out, so a client
	// never reaches the local kneel or walk below.
	if (isCoopBattle() && !coopBattleAuthority().hostSim)
	{
		coopInterceptWalkConfirm(unit, _currentAction.target, false, false, false, false, _save);
		return;
	}
	getMap()->setCursorType(CT_NONE);
	_parentState->getGame()->getCursor()->setVisible(false);
	// coop: a co-op host leaves the stand-up to the walk, as for a map click. Done here it comes before the walk's action
	// context opens, and a reaction shot to it then leaves its own context open under the walk's for good.
	if (_save->getSelectedUnit()->isKneeled() && !isCoopBattle())
	{
		kneel(_save->getSelectedUnit());
	}
	_save->getPathfinding()->calculate(_currentAction.actor, _currentAction.target, _currentAction.getMoveType());
	// Host-origin level changes stream like any other walk. Same 7-parameter
	// call as the walk-confirm arm above (CoopArbiter.h), with the movement
	// modifiers false: a level change is a plain walk.
	if (coopInterceptWalkConfirm(_currentAction.actor, _currentAction.target,
		false, false, false, false, _save))
	{
		return;
	}
	statePushBack(new UnitWalkBState(this, _currentAction));
}

/**
 * Requests the end of the turn (waits for explosions etc to really end the turn).
 */
void BattlescapeGame::requestEndTurn(bool askForConfirmation)
{
	cancelCurrentAction();

	if (askForConfirmation)
	{
		if (_endConfirmationHandled)
			return;

		// check for fatal wounds
		int soldiersWithFatalWounds = 0;
		for (const auto* bu : *_save->getUnits())
		{
			if (bu->getOriginalFaction() == FACTION_PLAYER && bu->getStatus() != STATUS_DEAD && bu->getFatalWounds() > 0)
				soldiersWithFatalWounds++;
		}

		if (soldiersWithFatalWounds > 0)
		{
			// confirm end of turn/mission
			if (!coopFatalVoteArm(_save, soldiersWithFatalWounds, _endTurnRequested)) _parentState->getGame()->pushState(new ConfirmEndMissionState(_save, soldiersWithFatalWounds, this)); // coop: a co-op host votes instead
			_endConfirmationHandled = true;
		}
		else
		{
			if (!_endTurnRequested)
			{
				_endTurnRequested = true;
				statePushBack(0);
			}
		}
	}
	else
	{
		if (!_endTurnRequested)
		{
			_endTurnRequested = true;
			statePushBack(0);
		}
	}
}

/**
 * Sets the TU reserved type.
 * @param tur A BattleActionType.
 * @param player is this requested by the player?
 */
void BattlescapeGame::setTUReserved(BattleActionType tur)
{
	_save->setTUReserved(tur);
}

/**
 * Drops an item to the floor and affects it with gravity.
 * @param position Position to spawn the item.
 * @param item Pointer to the item.
 * @param newItem Bool whether this is a new item.
 * @param removeItem Bool whether to remove the item from the owner.
 */
void BattlescapeGame::dropItem(Position position, BattleItem *item, bool removeItem, bool updateLight)
{
	_save->getTileEngine()->itemDrop(_save->getTile(position), item, updateLight);
}

/**
 * Converts a unit into a unit of another type.
 * @param unit The unit to convert.
 * @return Pointer to the new unit.
 */
BattleUnit *BattlescapeGame::convertUnit(BattleUnit *unit)
{
	_parentState->resetUiButton();

	return getSave()->convertUnit(unit);
}

/**
 * Spawns a new unit mid-battle
 * @param attack BattleActionAttack that calls to spawn the unit
 * @param position Tile position to try and spawn unit on
 */
void BattlescapeGame::spawnNewUnit(BattleItem *item)
{
	spawnNewUnit(BattleActionAttack{ BA_NONE, nullptr, item, item, }, item->getTile()->getPosition());
}

void BattlescapeGame::spawnNewUnit(BattleActionAttack attack, Position position)
{
	if (!attack.damage_item) // no idea how this happened, but make sure we have an item
		return;

	const RuleItem *item = attack.damage_item->getRules();
	const Unit *type = item->getSpawnUnit();

	if (!type)
		return;

	int chance = item->getSpawnUnitChance();
	if (auto* conf = attack.weapon_item ? attack.weapon_item->getActionConf(attack.type) : nullptr)
	{
		chance = useIntNullable(conf->ammoSpawnUnitChanceOverride, chance);
	}

	if (!RNG::percent(chance))
	{
		return;
	}


	BattleUnit* owner = attack.attacker;
	if (owner == nullptr)
	{
		owner = attack.damage_item->getOwner();
		if (owner == nullptr)
		{
			owner = attack.damage_item->getPreviousOwner();
		}
	}

	// Check which faction the new unit will be
	UnitFaction faction;
	if (item->getSpawnUnitFaction() == FACTION_NONE && owner)
	{
		faction = owner->getFaction();
	}
	else
	{
		switch (item->getSpawnUnitFaction())
		{
			case 0:
				faction = FACTION_PLAYER;
				break;
			case 1:
				faction = FACTION_HOSTILE;
				break;
			case 2:
				faction = FACTION_NEUTRAL;
				break;
			default:
				faction = FACTION_HOSTILE;
				break;
		}
		faction = coopSpawnFaction(faction); // coop: the factions change places when every player plays the aliens
	}

	if (_save->isPreview() && faction != FACTION_PLAYER)
	{
		return;
	}

	// Create the unit
	BattleUnit *newUnit = _save->createTempUnit(type, faction);
	// coop: a player unit spawned by a unit's item serves that unit's seat.
	// Some mods spawn a craft's fixed gun from an ownerless map item; in a
	// Separate campaign that gun belongs to the player who owns the mission.
	if (faction == FACTION_PLAYER && connectionTCP::getCoopStatic())
	{
		if (owner && owner->getCoopSeat() != COOP_SEAT_NONE)
		{
			newUnit->setCoopSeat(owner->getCoopSeat());
		}
		else if (!owner && connectionTCP::isSeparateCampaignStatic())
		{
			const std::string& battleOwner = _save->getBattleOwnerPlayerName();
			for (int seat = 0; seat < connectionTCP::seatCount(); ++seat)
				if (connectionTCP::seatName(seat) == battleOwner)
				{
					newUnit->setCoopSeat((CoopSeat)seat);
					break;
				}
		}
	}

	// Validate the position for the unit, checking if there's a surrounding tile if necessary
	int checkDirection = attack.attacker ? (attack.attacker->getDirection() + 4) % 8 : 0;
	bool positionValid = getTileEngine()->isPositionValidForUnit(position, newUnit, true, checkDirection);
	if (positionValid) // Place the unit and initialize it in the battlescape
	{
		int unitDirection = attack.attacker ? attack.attacker->getDirection() : RNG::generate(0, 7);
		// If this is a tank, arm it with its weapon
		if (getMod()->getItem(newUnit->getType()) && getMod()->getItem(newUnit->getType())->isFixed())
		{
			const RuleItem *newUnitWeapon = getMod()->getItem(newUnit->getType());
			if (!_save->isPreview())
			{
				_save->createItemForUnit(newUnitWeapon, newUnit, true);
				if (newUnitWeapon->getVehicleClipAmmo())
				{
					const RuleItem *ammo = newUnitWeapon->getVehicleClipAmmo();
					BattleItem *ammoItem = _save->createItemForUnit(ammo, newUnit);
					if (ammoItem)
					{
						ammoItem->setAmmoQuantity(newUnitWeapon->getVehicleClipSize());
					}
				}
			}
			newUnit->setTurretType(newUnitWeapon->getTurretType());
		}

		// Pick the item sets if the unit has builtInWeaponSets
		size_t itemLevel = (size_t)(getMod()->getAlienItemLevels().at(_save->getAlienItemLevel()).at(RNG::generate(0,9)));

		// Initialize the unit and its position
		newUnit->setTile(_save->getTile(position), _save);
		newUnit->setPosition(position);
		newUnit->setDirection(unitDirection);
		newUnit->clearTimeUnits();
		newUnit->setPreviousOwner(owner);
		newUnit->setVisible(faction == FACTION_PLAYER);
		_save->getUnits()->push_back(newUnit);
		_save->initUnit(newUnit, itemLevel);

		getTileEngine()->applyGravity(newUnit->getTile());
		getTileEngine()->calculateFOV(newUnit->getPosition());  //happens fairly rarely, so do a full recalc for units in range to handle the potential unit visible cache issues.
		if (isCoopBattle() && coopBattleAuthority().hostSim)
			coopStampSpawnedUnitSeat(newUnit, owner); // coop: the player whose unit used the item
		coopCueSpawn(newUnit, "item", nullptr);
	}
	else
	{
		delete newUnit;
	}
}

/**
 * Spawns a new item mid-battle
 * @param attack BattleActionAttack that calls to spawn the item
 * @param position Tile position to try and spawn item on
 */
void BattlescapeGame::spawnNewItem(BattleItem *item)
{
	spawnNewItem(BattleActionAttack{ BA_NONE, nullptr, item, item, }, item->getTile()->getPosition());
}

void BattlescapeGame::spawnNewItem(BattleActionAttack attack, Position position)
{
	if (!attack.damage_item) // no idea how this happened, but make sure we have an item
		return;

	const RuleItem *item = attack.damage_item->getRules();
	const RuleItem *type = item->getSpawnItem();

	if (!type)
		return;

	int chance = item->getSpawnItemChance();
	if (auto* conf = attack.weapon_item ? attack.weapon_item->getActionConf(attack.type) : nullptr)
	{
		chance = useIntNullable(conf->ammoSpawnItemChanceOverride, chance);
	}

	if (!RNG::percent(chance))
	{
		return;
	}

	BattleUnit* owner = attack.attacker;
	if (owner == nullptr)
	{
		owner = attack.damage_item->getOwner();
		if (owner == nullptr)
		{
			owner = attack.damage_item->getPreviousOwner();
		}
	}

	// Create the item
	auto* newItem = _save->createTempItem(type);

	auto* tile  = _save->getTile(position);

	if (tile) // Place the item and initialize it in the battlescape
	{
		tile->addItem(newItem, getMod()->getInventoryGround());
		newItem->setPreviousOwner(owner);
		_save->getItems()->push_back(newItem);
		_save->initItem(newItem, owner);

		getTileEngine()->applyGravity(newItem->getTile());
		if (newItem->getGlow())
		{
			tile = newItem->getTile(); //item could drop down
			getTileEngine()->calculateLighting(LL_ITEMS, tile->getPosition());
			getTileEngine()->calculateFOV(tile->getPosition(), newItem->getVisibilityUpdateRange(), false);
		}
	}
	else
	{
		delete newItem;
	}
}

/**
 * Spawns units from items primed before battle
 */
void BattlescapeGame::spawnFromPrimedItems()
{
	std::vector<BattleItem*> itemsSpawningUnits;

	for (auto* bi : *_save->getItems())
	{
		if (bi->isOwnerIgnored() || !bi->getTile())
		{
			continue;
		}
		if ((bi->getRules()->getSpawnUnit() || bi->getRules()->getSpawnItem()) && !bi->getXCOMProperty() && !bi->isSpecialWeapon())
		{
			if (bi->getRules()->getBattleType() == BT_GRENADE && bi->getFuseTimer() == 0 && bi->isFuseEnabled())
			{
				itemsSpawningUnits.push_back(bi);
			}
		}
	}

	for (auto* item : itemsSpawningUnits)
	{
		spawnNewUnit(item);
		spawnNewItem(item);
		_save->removeItem(item);
	}
}

/**
 * Removes spawned units that belong to the player to avoid dealing with recovery
 */
void BattlescapeGame::removeSummonedPlayerUnits()
{
	std::vector<const Unit*> resummonAsCivilians;

	auto buIt = _save->getUnits()->begin();
	while (buIt != _save->getUnits()->end())
	{
		auto* bu = (*buIt);
		if (!bu->isSummonedPlayerUnit())
		{
			++buIt;
		}
		else
		{
			if (bu->getStatus() != STATUS_DEAD && bu->getUnitRules())
			{
				if (bu->getUnitRules()->isRecoverableAsCivilian())
				{
					resummonAsCivilians.push_back(bu->getUnitRules());
				}
			}

			if (bu->getStatus() == STATUS_UNCONSCIOUS || bu->getStatus() == STATUS_DEAD)
				_save->removeUnconsciousBodyItem(bu);

			//remove all items from unit
			bu->removeSpecialWeapons(_save);
			auto invCopy = *bu->getInventory();
			for (auto* bi : invCopy)
			{
				_save->removeItem(bi);
			}

			bu->setTile(nullptr, _save);
			_save->clearUnitSelection(bu);
			delete bu;
			buIt = _save->getUnits()->erase(buIt);
		}
	}

	for (auto* unitType : resummonAsCivilians)
	{
		BattleUnit *newUnit = new BattleUnit(getMod(),
			unitType,
			FACTION_NEUTRAL,
			_save->getUnits()->back()->getId() + 1,
			_save->getEnviroEffects(),
			unitType->getArmor(),
			nullptr,
			getDepth(),
			_save->getStartingCondition());

		// just bare minimum, this unit will never be used for anything except recovery (not even for scoring)
		newUnit->setTile(nullptr, _save);
		newUnit->setPosition(TileEngine::invalid);
		newUnit->markAsResummonedFakeCivilian();
		_save->getUnits()->push_back(newUnit);
	}
}

/**
 * Tally summoned player-controlled VIPs. We may still need to correct this in the Debriefing.
 */
void BattlescapeGame::tallySummonedVIPs()
{
	EscapeType escapeType = _save->getVIPEscapeType();
	for (const auto* unit : *_save->getUnits())
	{
		if (unit->isVIP() && unit->isSummonedPlayerUnit())
		{
			if (unit->getStatus() == STATUS_DEAD)
			{
				_save->addLostVIP(unit->getValueVIP());
			}
			else if (escapeType == ESCAPE_EXIT)
			{
				if (unit->isInExitArea(END_POINT))
					_save->addSavedVIP(unit->getValueVIP());
				else
					_save->addLostVIP(unit->getValueVIP());
			}
			else if (escapeType == ESCAPE_ENTRY)
			{
				if (unit->isInExitArea(START_POINT))
					_save->addSavedVIP(unit->getValueVIP());
				else
					_save->addLostVIP(unit->getValueVIP());
			}
			else if (escapeType == ESCAPE_EITHER)
			{
				if (unit->isInExitArea(START_POINT) || unit->isInExitArea(END_POINT))
					_save->addSavedVIP(unit->getValueVIP());
				else
					_save->addLostVIP(unit->getValueVIP());
			}
			else //if (escapeType == ESCAPE_NONE)
			{
				if (unit->isInExitArea(START_POINT))
					_save->addSavedVIP(unit->getValueVIP()); // waiting in craft, saved even if aborted
				else
					_save->addWaitingOutsideVIP(unit->getValueVIP()); // waiting outside, lost if aborted
			}
		}
	}
}

/**
 * Gets the map.
 * @return map.
 */
Map *BattlescapeGame::getMap()
{
	return _parentState->getMap();
}

/**
 * Gets the save.
 * @return save.
 */
SavedBattleGame *BattlescapeGame::getSave()
{
	return _save;
}

/**
 * Gets the tile engine.
 * @return tile engine.
 */
TileEngine *BattlescapeGame::getTileEngine()
{
	return _save->getTileEngine();
}

/**
 * Gets the pathfinding.
 * @return pathfinding.
 */
Pathfinding *BattlescapeGame::getPathfinding()
{
	return _save->getPathfinding();
}

/**
 * Gets the mod.
 * @return mod.
 */
Mod *BattlescapeGame::getMod()
{
	return _parentState->getGame()->getMod();
}


/**
 * Tries to find an item and pick it up if possible.
 * @return True if an item was picked up, false otherwise.
 */
bool BattlescapeGame::findItem(BattleAction *action, bool pickUpWeaponsMoreActively, bool& walkToItem)
{
	// terrorists don't have hands.
	if (action->actor->getRankString() != "STR_LIVE_TERRORIST" || pickUpWeaponsMoreActively)
	{
		// pick the best available item
		BattleItem *targetItem = surveyItems(action, pickUpWeaponsMoreActively);
		// make sure it's worth taking
		if (targetItem && worthTaking(targetItem, action, pickUpWeaponsMoreActively))
		{
			// if we're already standing on it...
			if (targetItem->getTile()->getPosition() == action->actor->getPosition())
			{
				// try to pick it up
				if (takeItemFromGround(targetItem, action) == 0)
				{
					// if it isn't loaded or it is ammo
					if (!targetItem->haveAnyAmmo())
					{
						// try to load our weapon
						action->actor->reloadAmmo();
					}
					if (targetItem->getGlow())
					{
						_save->getTileEngine()->calculateLighting(LL_ITEMS, action->actor->getPosition());
						_save->getTileEngine()->calculateFOV(action->actor->getPosition(), targetItem->getVisibilityUpdateRange(), false);
					}
					return true;
				}
			}
			else if (!targetItem->getTile()->getUnit() || targetItem->getTile()->getUnit()->isOut())
			{
				// if we're not standing on it, we should try to get to it.
				action->target = targetItem->getTile()->getPosition();
				action->type = BA_WALK;
				walkToItem = true;
				if (pickUpWeaponsMoreActively)
				{
					// don't end the turn after walking 1-2 tiles... pick up a weapon and shoot!
					action->finalAction = false;
					action->desperate = false;
					action->actor->setHiding(false);
				}
			}
		}
	}
	return false;
}


/**
 * Searches through items on the map that were dropped on an alien turn, then picks the most "attractive" one.
 * @param action A pointer to the action being performed.
 * @return The item to attempt to take.
 */
BattleItem *BattlescapeGame::surveyItems(BattleAction *action, bool pickUpWeaponsMoreActively)
{
	std::vector<BattleItem*> droppedItems;

	// first fill a vector with items on the ground that were dropped on the alien turn, and have an attraction value.
	for (auto* bi : *_save->getItems())
	{
		if (bi->isOwnerIgnored())
		{
			continue;
		}

		if (bi->getRules()->getAttraction())
		{
			if (bi->getTurnFlag() || pickUpWeaponsMoreActively)
			{

				if (bi->getSlot() && bi->getSlot()->getType() == INV_GROUND && bi->getTile() && !bi->getTile()->getDangerous())
				{
					droppedItems.push_back(bi);
				}
			}
		}
	}

	BattleItem *targetItem = 0;
	int maxWorth = 0;

	// now select the most suitable candidate depending on attractiveness and distance
	// (are we still talking about items?)
	for (auto* bi : droppedItems)
	{
		if (bi->getTile()->getDangerous())
		{
			continue;
		}
		int currentWorth = bi->getRules()->getAttraction() / ((Position::distance2d(action->actor->getPosition(), bi->getTile()->getPosition()) * 2)+1);
		if (currentWorth > maxWorth)
		{
			if (bi->getTile()->getTUCost(O_OBJECT, action->actor->getMovementType()) == 255)
			{
				// Note: full pathfinding check will be done later, this is just a small optimisation
				bi->getTile()->setDangerous(true);
				continue;
			}
			maxWorth = currentWorth;
			targetItem = bi;
		}
	}

	return targetItem;
}


/**
 * Assesses whether this item is worth trying to pick up, taking into account how many units we see,
 * whether or not the Weapon has ammo, and if we have ammo FOR it,
 * or, if it's ammo, checks if we have the weapon to go with it,
 * assesses the attraction value of the item and compares it with the distance to the object,
 * then returns false anyway.
 * @param item The item to attempt to take.
 * @param action A pointer to the action being performed.
 * @return false.
 */
bool BattlescapeGame::worthTaking(BattleItem* item, BattleAction *action, bool pickUpWeaponsMoreActively)
{
	int worthToTake = 0;

	// don't even think about making a move for that gun if you can see a target, for some reason
	// (maybe this should check for enemies spotting the tile the item is on?)
	if (action->actor->getVisibleUnits()->empty() || pickUpWeaponsMoreActively)
	{
		// retrieve an insignificantly low value from the ruleset.
		worthToTake = item->getRules()->getAttraction();

		// it's always going to be worth while to try and take a blaster launcher, apparently
		if (item->getRules()->getBattleType() == BT_FIREARM && item->getCurrentWaypoints() == 0)
		{
			// we only want weapons that HAVE ammo, or weapons that we have ammo FOR
			bool ammoFound = true;
			if (!item->haveAnyAmmo())
			{
				ammoFound = false;
				for (const auto* bi : *action->actor->getInventory())
				{
					if (bi->getRules()->getBattleType() == BT_AMMO)
					{
						if (item->getRules()->getSlotForAmmo(bi->getRules()) != -1)
						{
							ammoFound = true;
							break;
						}
					}
				}
			}
			if (!ammoFound)
			{
				return false;
			}
		}

		if (item->getRules()->getBattleType() == BT_AMMO)
		{
			// similar to the above, but this time we're checking if the ammo is suitable for a weapon we have.
			bool weaponFound = false;
			for (const auto* bi : *action->actor->getInventory())
			{
				if (bi->getRules()->getBattleType() == BT_FIREARM)
				{
					if (bi->getRules()->getSlotForAmmo(item->getRules()) != -1)
					{
						weaponFound = true;
						break;
					}
				}
			}
			if (!weaponFound)
			{
				return false;
			}
		}
	}

	if (worthToTake)
	{
		// use bad logic to determine if we'll have room for the item
		int freeSlots = 25;
		for (const auto* bi : *action->actor->getInventory())
		{
			freeSlots -= bi->getRules()->getInventoryHeight() * bi->getRules()->getInventoryWidth();
		}
		int size = item->getRules()->getInventoryHeight() * item->getRules()->getInventoryWidth();
		if (freeSlots < size)
		{
			return false;
		}
	}

	if (pickUpWeaponsMoreActively)
	{
		// Note: always true, the item must have passed this test already in surveyItems()
		return worthToTake > 0;
	}

	// return false for any item that we aren't standing directly on top of with an attraction value less than 6 (aka always)
	return (worthToTake - (Position::distance2d(action->actor->getPosition(), item->getTile()->getPosition())*2)) > 5;
}


/**
 * Picks the item up from the ground.
 *
 * At this point we've decided it's worth our while to grab this item, so we try to do just that.
 * First we check to make sure we have time units, then that we have space (using horrifying logic)
 * then we attempt to actually recover the item.
 * @param item The item to attempt to take.
 * @param action A pointer to the action being performed.
 * @return 0 if successful, 1 for no TUs, 2 for not enough room, 3 for "won't fit" and -1 for "something went horribly wrong".
 */
int BattlescapeGame::takeItemFromGround(BattleItem* item, BattleAction *action)
{
	const int success = 0;
	const int notEnoughTimeUnits = 1;
	const int notEnoughSpace = 2;
	const int couldNotFit = 3;
	int freeSlots = 25;

	// make sure we have time units
	if (action->actor->getTimeUnits() < 6)
	{
		return notEnoughTimeUnits;
	}
	else
	{
		// check to make sure we have enough space by checking all the sizes of items in our inventory
		for (const auto* bi : *action->actor->getInventory())
		{
			freeSlots -= bi->getRules()->getInventoryHeight() * bi->getRules()->getInventoryWidth();
		}
		if (freeSlots < item->getRules()->getInventoryHeight() * item->getRules()->getInventoryWidth())
		{
			return notEnoughSpace;
		}
		else
		{
			// check that the item will fit in our inventory, and if so, take it
			if (takeItem(item, action))
			{
				return success;
			}
			else
			{
				return couldNotFit;
			}
		}
	}
}


/**
 * Tries to fit an item into the unit's inventory, return false if you can't.
 * @param item The item to attempt to take.
 * @param action A pointer to the action being performed.
 * @return Whether or not the item was successfully retrieved.
 */
bool BattlescapeGame::takeItem(BattleItem* item, BattleAction *action)
{
	bool placed = false;
	Mod *mod = _parentState->getGame()->getMod();
	auto* rightWeapon = action->actor->getRightHandWeapon();
	auto* leftWeapon = action->actor->getLeftHandWeapon();
	auto* unit = action->actor;

	auto reloadWeapon = [&unit](BattleItem* weapon, BattleItem* i)
	{
		if (weapon && weapon->isWeaponWithAmmo() && !weapon->haveAllAmmo())
		{
			int slot = weapon->getRules()->getSlotForAmmo(i->getRules());
			if (slot != -1)
			{
				BattleActionCost cost{ unit };
				cost.Time += Mod::EXTENDED_ITEM_RELOAD_COST ? i->getMoveToCost(weapon->getSlot()) : 0;
				cost.Time += weapon->getRules()->getTULoad(slot);
				if (cost.haveTU() && !weapon->getAmmoForSlot(slot))
				{
					weapon->setAmmoForSlot(slot, i);
					cost.spendTU();
					return true;
				}
			}
		}
		return false;
	};

	auto equipItem = [&unit](RuleInventory *slot, BattleItem* i)
	{
		BattleActionCost cost{ unit };
		cost.Time += i->getMoveToCost(slot);
		if (cost.haveTU() && unit->fitItemToInventory(slot, i))
		{
			cost.spendTU();
			return true;
		}
		return false;
	};

	switch (item->getRules()->getBattleType())
	{
	case BT_AMMO:
		// find equipped weapons that can be loaded with this ammo
		if (reloadWeapon(rightWeapon, item))
		{
			placed = true;
		}
		else if (reloadWeapon(leftWeapon, item))
		{
			placed = true;
		}
		else
		{
			placed = equipItem(mod->getInventoryBelt(), item);
		}
		break;
	case BT_GRENADE:
	case BT_PROXIMITYGRENADE:
		placed = equipItem(mod->getInventoryBelt(), item);
		break;
	case BT_FIREARM:
	case BT_MELEE:
		if (!rightWeapon)
		{
			placed = equipItem(mod->getInventoryRightHand(), item);
		}
		break;
	case BT_MEDIKIT:
	case BT_SCANNER:
		placed = equipItem(mod->getInventoryBackpack(), item);
		break;
	case BT_MINDPROBE:
		if (!leftWeapon)
		{
			placed = equipItem(mod->getInventoryLeftHand(), item);
		}
		break;
	default: break;
	}
	return placed;
}

/**
 * Returns the action type that is reserved.
 * @return The type of action that is reserved.
 */
BattleActionType BattlescapeGame::getReservedAction()
{
	return _save->getTUReserved();
}

bool BattlescapeGame::isSurrendering(BattleUnit* bu)
{
	// if we already decided to surrender this turn, don't change our decision (until next turn)
	if (bu->isSurrendering())
	{
		return true;
	}

	int surrenderMode = getMod()->getSurrenderMode();

	// auto-surrender (e.g. units, which won't fight without their masters/controllers)
	if (surrenderMode > 0 && bu->getUnitRules()->autoSurrender())
	{
		bu->setSurrendering(true);
		return true;
	}

	// surrender under certain conditions
	if (surrenderMode == 0)
	{
		// turned off, no surrender
	}
	else if (surrenderMode == 1)
	{
		// all remaining enemy units can surrender and want to surrender now
		if (bu->getUnitRules()->canSurrender() && (bu->getStatus() == STATUS_PANICKING || bu->getStatus() == STATUS_BERSERK))
		{
			bu->setSurrendering(true);
		}
	}
	else if (surrenderMode == 2)
	{
		// all remaining enemy units can surrender and want to surrender now or wanted to surrender in the past
		if (bu->getUnitRules()->canSurrender() && bu->wantsToSurrender())
		{
			bu->setSurrendering(true);
		}
	}
	else if (surrenderMode == 3)
	{
		// all remaining enemy units have empty hands and want to surrender now or wanted to surrender in the past
		if (!bu->getLeftHandWeapon() && !bu->getRightHandWeapon() && bu->wantsToSurrender())
		{
			bu->setSurrendering(true);
		}
	}

	return bu->isSurrendering();
}

/**
 * Tallies the living units in the game and, if required, converts units into their spawn unit.
 */
BattlescapeTally BattlescapeGame::tallyUnits()
{
	BattlescapeTally tally = { };

	for (auto* bu : *_save->getUnits())
	{
		//TODO: add handling of stunned units for display purposes in AbortMissionState
		if (!bu->isOut() && (!bu->isOutThresholdExceed() || (bu->getUnitRules() && bu->getUnitRules()->getSpawnUnit())))
		{
			if (bu->getOriginalFaction() == FACTION_HOSTILE)
			{
				if (Options::allowPsionicCapture && bu->getFaction() == FACTION_PLAYER && bu->getCapturable())
				{
					// don't count psi-captured units
				}
				else if (isSurrendering(bu) && bu->getCapturable())
				{
					// don't count surrendered units
				}
				else
				{
					tally.liveAliens++;
				}
			}
			else if (bu->getOriginalFaction() == FACTION_PLAYER)
			{
				if (bu->isSummonedPlayerUnit())
				{
					if (bu->isVIP())
					{
						// used only for display purposes in AbortMissionState
						// count only player-controlled VIPs, not civilian VIPs!
						if (bu->isInExitArea(START_POINT))
						{
							tally.vipInEntrance++;
						}
						else if (bu->isInExitArea(END_POINT))
						{
							if (bu->isBannedInNextStage())
							{
								// this guy would (theoretically) go into timeout
								tally.vipInField++;
							}
							else
							{
								tally.vipInExit++;
							}
						}
						else
						{
							tally.vipInField++;
						}
					}
					continue;
				}

				if (bu->isInExitArea(START_POINT))
				{
					tally.inEntrance++;
				}
				else if (bu->isInExitArea(END_POINT))
				{
					if (bu->isBannedInNextStage())
					{
						// this guy will go into timeout
						tally.inField++;
					}
					else
					{
						tally.inExit++;
					}
				}
				else
				{
					tally.inField++;
				}

				if (bu->getFaction() == FACTION_PLAYER)
				{
					tally.liveSoldiers++;
				}
				else
				{
					tally.liveAliens++;
				}
			}
		}
	}

	return tally;
}

bool BattlescapeGame::convertInfected()
{
	bool retVal = false;
	std::vector<BattleUnit*> forTransform;
	for (auto* bu : *_save->getUnits())
	{
		if (!bu->isOutThresholdExceed() && bu->getRespawn())
		{
			retVal = true;
			bu->setRespawn(false);
			if (Options::battleNotifyDeath && coopFactionIsMine((int)bu->getFaction())) // coop: a unit of this machine's side
			{
				Game *game = _parentState->getGame();
				if (coopHostDivertUnitMessage(bu, "STR_HAS_BEEN_KILLED", bu)) {} else
				game->pushState(new InfoboxState(game->getLanguage()->getString("STR_HAS_BEEN_KILLED", bu->getGender()).arg(bu->getName(game->getLanguage()))));
			}

			forTransform.push_back(bu);
		}
	}

	for (auto* bu : forTransform)
	{
		convertUnit(bu);
	}
	return retVal;
}

/**
 * Sets the kneel reservation setting.
 * @param reserved Should we reserve an extra 4 TUs to kneel?
 */
void BattlescapeGame::setKneelReserved(bool reserved)
{
	_save->setKneelReserved(reserved);
}

/**
 * Gets the kneel reservation setting.
 * @return Kneel reservation setting.
 */
bool BattlescapeGame::getKneelReserved() const
{
	return _save->getKneelReserved();
}

/**
 * Checks if a unit has moved next to a proximity grenade.
 * Checks one tile around the unit in every direction.
 * For a large unit we check every tile it occupies.
 * @param unit Pointer to a unit.
 * @return 2 if a proximity grenade was triggered, 1 if light was changed.
 */
int BattlescapeGame::checkForProximityGrenades(BattleUnit *unit)
{
	if (_save->isPreview())
	{
		return 0;
	}

	// death trap?
	Tile* deathTrapTile = nullptr;
	for (int sx = 0; sx < unit->getArmor()->getSize(); sx++)
	{
		for (int sy = 0; sy < unit->getArmor()->getSize(); sy++)
		{
			Tile* t = _save->getTile(unit->getPosition() + Position(sx, sy, 0));
			if (!deathTrapTile && t && t->getFloorSpecialTileType() >= DEATH_TRAPS)
			{
				deathTrapTile = t;
			}
		}
	}
	if (deathTrapTile)
	{
		std::ostringstream ss;
		ss << "STR_DEATH_TRAP_" << deathTrapTile->getFloorSpecialTileType();
		auto* deathTrapRule = getMod()->getItem(ss.str());
		if (deathTrapRule &&
			deathTrapRule->isTargetAllowed(unit->getOriginalFaction(), FACTION_PLAYER) && // FACTION_PLAYER for backward compatibility reasons
			(deathTrapRule->getBattleType() == BT_PROXIMITYGRENADE || deathTrapRule->getBattleType() == BT_MELEE))
		{
			BattleItem* deathTrapItem = nullptr;
			for (auto* item : *deathTrapTile->getInventory())
			{
				if (item->getRules() == deathTrapRule)
				{
					deathTrapItem = item;
					break;
				}
			}
			if (!deathTrapItem)
			{
				deathTrapItem = _save->createItemForTile(deathTrapRule, deathTrapTile);
			}
			if (deathTrapRule->getBattleType() == BT_PROXIMITYGRENADE)
			{
				deathTrapItem->setFuseTimer(0);
				Position p = deathTrapTile->getPosition().toVoxel() + Position(8, 8, deathTrapTile->getTerrainLevel());
				statePushNext(new ExplosionBState(this, p, BattleActionAttack::GetBeforeShoot(BA_TRIGGER_PROXY_GRENADE, nullptr, deathTrapItem)));
				return 2;
			}
			else if (deathTrapRule->getBattleType() == BT_MELEE)
			{
				Position p = deathTrapTile->getPosition().toVoxel() + Position(8, 8, 12);
				// EXPERIMENTAL: terrainMeleeTilePart = 4 (V_UNIT); no attacker
				statePushNext(new ExplosionBState(this, p, BattleActionAttack::GetBeforeShoot(BA_HIT, nullptr, deathTrapItem), nullptr, false, 0, 0, 4));
				return 2;
			}
		}
	}

	bool exploded = false;
	bool glow = false;
	int size = unit->getArmor()->getSize() + 1;
	for (int tx = -1; tx < size; tx++)
	{
		for (int ty = -1; ty < size; ty++)
		{
			Tile *t = _save->getTile(unit->getPosition() + Position(tx,ty,0));
			if (t)
			{
				std::vector<BattleItem*> forRemoval;
				for (BattleItem *item : *t->getInventory())
				{
					const RuleItem *ruleItem = item->getRules();
					bool g = item->getGlow();
					if (item->fuseProximityEvent())
					{
						if (ruleItem->getBattleType() == BT_GRENADE || ruleItem->getBattleType() == BT_PROXIMITYGRENADE)
						{
							Position p = t->getPosition().toVoxel() + Position(8, 8, t->getTerrainLevel());
							// ONE guarded coop call - on the
							// co-op HOST the detonation runs in its own nested `prox` context,
							// announced by the `prox_trigger` cue. No-op in single player and
							// on a client.
							coopCueProxTrigger(unit, item, t->getPosition());
							statePushNext(new ExplosionBState(this, p, BattleActionAttack::GetBeforeShoot(BA_TRIGGER_PROXY_GRENADE, nullptr, item)));
							exploded = true;
						}
						else
						{
							forRemoval.push_back(item);
							if (g)
							{
								glow = true;
							}
						}
					}
					else
					{
						if (g != item->getGlow())
						{
							glow = true;
						}
					}
				}
				for (BattleItem *item : forRemoval)
				{
					_save->removeItem(item);
				}
			}
		}
	}
	return exploded ? 2 : glow ? 1 : 0;
}

/**
 * Cleans up all the deleted states.
 */
void BattlescapeGame::cleanupDeleted()
{
	for (auto* bs : _deleted)
	{
		delete bs;
	}
	_deleted.clear();
}

/**
 * Gets the depth of the battlescape.
 * @return the depth of the battlescape.
 */
int BattlescapeGame::getDepth() const
{
	return _save->getDepth();
}

/**
 * Play sound on battlefield (with direction).
 */
void BattlescapeGame::playSound(int sound, const Position &pos)
{
	if (sound != Mod::NO_SOUND)
	{
		_parentState->getGame()->getMod()->getSoundByDepth(_save->getDepth(), sound)->play(-1, _parentState->getMap()->getSoundAngle(pos));
	}
}

/**
 * Play sound on battlefield.
 */
void BattlescapeGame::playSound(int sound)
{
	if (sound != Mod::NO_SOUND)
	{
		_parentState->getGame()->getMod()->getSoundByDepth(_save->getDepth(), sound)->play();
	}
}

/**
 * Play unit response sound on battlefield.
 */
void BattlescapeGame::playUnitResponseSound(BattleUnit *unit, int type)
{
	if (!getMod()->getEnableUnitResponseSounds())
		return;

	if (!Options::oxceEnableUnitResponseSounds)
		return;

	if (!unit)
		return;

	int chance = Mod::UNIT_RESPONSE_SOUNDS_FREQUENCY[type];
	if (chance < 100 && RNG::seedless(0, 99) >= chance)
	{
		return;
	}

	std::vector<int> sounds;
	if (type == 0)
		sounds = unit->getSelectUnitSounds();
	else if (type == 1)
		sounds = unit->getStartMovingSounds();
	else if (type == 2)
		sounds = unit->getSelectWeaponSounds();
	else if (type == 3)
		sounds = unit->getAnnoyedSounds();

	int sound = -1;
	if (!sounds.empty())
	{
		if (sounds.size() > 1)
			sound = sounds[RNG::seedless(0, sounds.size() - 1)];
		else
			sound = sounds.front();
	}

	if (sound != Mod::NO_SOUND)
	{
		if (!Mix_Playing(4))
		{
			// use fixed channel, so that we can check if the unit isn't already/still talking
			getMod()->getSoundByDepth(_save->getDepth(), sound)->play(4);
		}
	}
}


std::list<BattleState*> BattlescapeGame::getStates()
{
	return _states;
}

/**
 * Ends the turn if auto-end battle is enabled
 * and all mission objectives are completed.
 */
void BattlescapeGame::autoEndBattle()
{
	if (_save->isPreview())
	{
		return;
	}
	if (Options::battleAutoEnd)
	{
		if (_save->getVIPSurvivalPercentage() > 0 && _save->getVIPEscapeType() != ESCAPE_NONE)
		{
			return; // "escort the VIPs" missions don't end when all aliens are neutralized
		}
		bool end = false;
		bool askForConfirmation = false;
		if (_save->getObjectiveType() == MUST_DESTROY)
		{
			end = _save->allObjectivesDestroyed();
		}
		else
		{
			BattlescapeTally tally = tallyUnits();
			end = (tally.liveAliens == 0 || tally.liveSoldiers == 0);
			if (tally.liveAliens == 0)
			{
				_allEnemiesNeutralized = true; // remember that all aliens were neutralized (and the battle should end no matter what)
				askForConfirmation = true;
			}
		}
		if (end)
		{
			_save->setSelectedUnit(0);
			cancelAllActions();
			requestEndTurn(askForConfirmation);
		}
	}
}

}
