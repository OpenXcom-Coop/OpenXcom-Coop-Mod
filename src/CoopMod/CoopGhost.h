#pragma once
/*
 * Copyright 2010-2016 OpenXcom Developers.
 * Copyright 2023-2026 XComCoopTeam (https://www.moddb.com/mods/openxcom-coop-mod)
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

#include <cstdint>
#include <string>

#include <json/json.h>

#include "../Battlescape/Position.h"

namespace OpenXcom
{

class BattleUnit;
class Map;
class SavedBattleGame;
class Tile;

/**
 * The GHOST STEPPER - a DISPLAY-ONLY replay of a partner's
 * turn/kneel/walk on the OBSERVING machine, so the action ANIMATES instead of
 * SNAPPING, without moving a single hash bucket.
 *
 * DISPLAY-ONLY IS ABSOLUTE: this mechanism writes animation/camera/sound/UI ONLY. It
 * never touches SavedBattleGame/BattleUnit/Tile (no setPosition/setDirection/
 * spendTimeUnits/startWalking/keepWalking - lint_no_replay_mutation.py is the
 * static guard). The apply/hash-verify clock is NEVER gated,
 * delayed or reordered by this: CoopDisplayQueue::onApplied() (BattlePump.h)
 * already applies each ev/action_end AT DRAIN, atomically, in strict seq
 * order, immediately followed by CoopHashCheck::verify() - the stepper only
 * adds ONE extra call inside that same function (onEvApplied() below),
 * BEFORE CoopApply::applyEvPayload() mutates the canonical unit, so a KNEEL
 * ghost can read the unit's PRE-apply kneeled bit (the `kneel` ev payload
 * carries only the NEW value - the OLD one has to come from canonical state
 * while it is still true). `turn` and `walk_step` need no such read: their
 * payloads already carry both endpoints (fromDir/toDir; from/to).
 *
 * THE GHOST RENDERS FROM ITS OWN INTERPOLATION STATE, NEVER FROM BattleUnit
 * - canonical positions/status are already
 * FINAL the instant apply runs (CoopApply's walk_step applier drives two
 * short-cycle `keepWalking(save, false)` calls, so the unit is back to
 * STATUS_STANDING before the ghost's enqueue even sees it). So the DRAW
 * path cannot read canonical state for a unit with a live ghost - it has to
 * read a substitute. That substitute is `CoopUnitDrawView`: a read-only
 * mirror of everything Map::drawUnit / UnitSprite::draw read about a unit's
 * motion, built once from the canonical unit (`fromUnit()`) and then
 * OVERWRITTEN, field by field, ONLY for whatever a live ghost is animating
 * (`view()` below). With no live ghost (SP always; MP with nothing running
 * for this unit) `view()` is a no-op and every field stays exactly what
 * `fromUnit()` copied - so the substituted reads at the Map.cpp/UnitSprite.cpp
 * call sites are VALUE-IDENTICAL to the vanilla expressions they replaced.
 *
 * STORAGE lives in connectionTCP.cpp, inside the replay-region markers
 * lint_no_replay_mutation.py enforces - this header
 * only DECLARES the API + the CoopUnitDrawView data the DRAW path reads.
 * Nothing here has a body (all struct fields and pure declarations), so this
 * file needs no marker pair of its own - there is nothing in it the lint
 * could ever have anything to say about.
 */

/// Everything the DRAW path reads about a unit's motion. Built
/// from the canonical BattleUnit (`fromUnit()`); a live ghost overwrites ONLY
/// what it animates. Read-only mirror - constructing one never touches the
/// unit, and nothing in this struct is ever written back to one.
struct CoopUnitDrawView
{
	Position pos;               // the tile the sprite is drawn FROM
	Position lastPos;           // vanilla _lastPos, for the mask/terrain lerp
	Position destination;       // vanilla _destination, for the mask/terrain lerp
	int  direction         = 0; // body facing 0-7
	int  turretDirection   = 0; // a death or turn ghost turns it; copied straight through otherwise
	int  walkPhase         = 0; // raw, same domain as BattleUnit::_walkPhase
	int  verticalDirection = 0; // copied straight through; a fall ghost draws DIR_DOWN (9), a walk step straight up / down its own
	int  status            = 0; // UnitStatus as int
	int  fallPhase         = 0; // the collapse frame (a death ghost's, else the unit's own)
	bool kneeled           = false;
	bool ghostTrailing     = false; // see CoopGhost::view()'s walk branch and its fall ghost's trailing anchor
	bool ghostLeading      = false; // a larger unit's `walk_start` ghost: drawn from its start tile for the whole step

	/// Copies every field straight off @a u (0/false/default Position when
	/// @a u is null). Never mutates @a u - a plain read.
	static CoopUnitDrawView fromUnit(const BattleUnit* u);
};

namespace CoopGhost
{

/// TRUE and OVERWRITES the fields it animates in @a io when a ghost is
/// sweeping @a u on THIS machine right now (option on, a live coop battle,
/// @a u has an active replay record). FALSE (and @a io left exactly as the
/// caller's own CoopUnitDrawView::fromUnit(u) built it) in SP, with the
/// option off, outside a coop battle, or for any unit with no active ghost.
/// READS ONLY - never touches @a u.
/// Precedence is the death ghost, then the fall ghost, then the turn/kneel/walk ghost. A started fall ghost
/// draws @a u falling one level on two anchors
/// on one clock (status FLYING, verticalDirection DIR_DOWN): the source anchor (pos = lastPos = `from`,
/// destination one level below, walk phases 0-3 then a hold) while @a u is not canonically below `from`, the
/// trailing anchor (pos = destination = the canonical landing position, lastPos = `from`, ghostTrailing) after.
bool view(const BattleUnit* u, CoopUnitDrawView* io);

/// The unit whose ghost is still sweeping OUT of @a tile even though the
/// canonical unit has already left it (a WALK ghost's "trailing" half - see
/// (6c)), or nullptr. Lets Map::drawUnit's from-tile pass keep showing the
/// sprite mid-stride instead of losing it the instant apply lands. Also the
/// unit a `walk_start` ghost draws from @a tile, its step's destination, past
/// the step's middle while the unit still stands on the start tile
/// (drawnOffTile()). READS ONLY - never touches @a save or @a tile.
BattleUnit* trailingUnitOverTile(const SavedBattleGame* save, const Tile* tile);

/// TRUE when @a u stands on @a tile but its walk ghost draws it from another tile: a one-tile unit's `walk_start`
/// ghost past its step's middle draws it from the step's destination (vanilla's walker stands there by then) while
/// the unit itself still stands on the start tile until its `walk_step` applies. Map::drawUnit then leaves @a u to
/// the destination tile's passes (trailingUnitOverTile() names it there). READS ONLY.
bool drawnOffTile(const BattleUnit* u, const Tile* tile);

/// The unit of the walk ghost started last, when it stands on that step's destination (where the apply put it), or
/// nullptr. Map::drawTerrain draws it with vanilla's moving-unit passes (the ones UnitWalkBState's
/// TileEngine::addMovingUnit drives on the host): from the tile it stands on into the pass of every tile its sprite
/// overlaps, a diagonal step's side tile included. trailingUnitOverTile() leaves this unit to them. READS ONLY.
BattleUnit* walkingUnit(const SavedBattleGame* save);

/// Map::drawTerrain, once per frame before any unit is drawn: @a nowMs (SDL ticks) is the clock every view() of this
/// frame reads, so the passes that draw one unit onto the tiles of its step all draw the same pose (vanilla's walk phase
/// is unit state that changes between frames, never inside one). Display only.
void beginDraw(std::uint32_t nowMs);

/// Enqueues the ghost for one applied `bt_ev` - called from
/// CoopDisplayQueue::onApplied() (connectionTCP.cpp) for `ev.kind` in
/// {"turn","kneel","walk_step"}, BEFORE CoopApply::applyEvPayload() mutates
/// the named unit (see this header's own file comment for why: the `kneel`
/// case needs the PRE-apply kneeled bit). A ghost already running for the
/// SAME unit is completed INSTANTLY (dropped to its end state) and replaced -
/// a turn/kneel/walk ghost's clock never gates apply (only a shot's flight does,
/// see holdsApply()). No-op when
/// Options::coopGhostStepper is false, outside a coop battle, for any other
/// `kind`, or when @a save/the payload's unit does not resolve.
///
/// On a coop CLIENT this is also the COMBAT ghost's single bt_ev entry. Every applied ev except a
/// `reveal` first ends every running combat ghost (cut when its fixed duration has not elapsed; a shot ghost
/// is never early here in normal play, because the apply pump holds the next envelope until the flight has
/// been drawn whole - holdsApply()), and a `shot`
/// also completes the shooter's own running turn/kneel/walk ghost; that completion rule is never gated by
/// Options::coopGhostStepper, only STARTING a ghost is. An applied `shot` then starts one display-only
/// projectile ghost: a vanilla Projectile on the live Map flying the path re-derived with vanilla's own path
/// function (straight: TileEngine::calculateLineVoxel toward the payload's farVoxel; arc:
/// calculateParabolaVoxel from the payload's `arc`), paced by the shooter's seat fire dial and
/// fixed at enqueue, with the fire / throw sound. No battle-state write, no sim RNG, no BState, no camera
/// move (follow is switched off while the ghost's projectile is on the Map and restored after).
///
/// An applied
/// `hit` / `explosion` starts one display-only impact ghost the same way - vanilla Explosion sprites on the
/// live Map built as ExplosionBState::init builds them from the payload and the damage item's LOADED rules
/// (the payload's `itemType`), the explosion scatter from RNG::seedless, the frame timing fixed at enqueue,
/// the hit / miss / explosion sound - and a pellet `hit` joins the running impact ghost of its action (one
/// more sprite, no sound; with none running it draws nothing).
///
/// With the option on, the camera policy rides these displays - a
/// shot ghost's projectile is followed for an alien acting on its own side's turn, an alien reaction shot while this
/// machine's own order runs and this seat's own shot (never a partner's); an explosion centres, a hit / melee / psi
/// sets the view level (and centres on a player-faction unit hit on the hostile side), an enemy-turn walker sets the
/// view level (centred first when visible here and off screen), an own walker sets the view level, a panic of an own
/// or other unit centres. Every move is a camera write on the live Map recorded in `camera.moves`; no state write.
/// A walker's moves wait for afterEvApplied().
void onEvApplied(SavedBattleGame* save, const Json::Value& ev);

/// The camera moves of a walker whose `walk_step` ev onEvApplied() started or took over a walk ghost for, made once
/// that ev has applied: both moves draw the map at once, and the unit only stands where its ghost draws it after
/// CoopApply has moved it. Called from CoopDisplayQueue::onApplied() right after the ev's CoopApply::applyDelta().
/// A no-op for any other ev.
void afterEvApplied(SavedBattleGame* save, const Json::Value& ev);

/// the combat completion rule for an applied `bt_action_end` - every running
/// combat ghost ends (cut when early) before the end's delta applies. Called from
/// CoopDisplayQueue::onApplied()'s bt_action_end branch on the line before its CoopApply::applyDelta(). Never
/// gated by the option; a no-op on the host and outside a coop battle.
/// Then, at the end of a reaction context whose shot at this
/// machine's running order was followed, the camera returns to the offset kept at that context's first followed
/// shot and records {restore} (option-gated).
void onActionEndApplied(SavedBattleGame* save, const Json::Value& ev);

/// TRUE when @a map's projectile is a combat ghost's own display object on this
/// machine, so BattlescapeState::allowButtons() does not lock the watching player's input during a
/// partner's or an alien's shot. FALSE in single player, on the host and whenever the Map shows no ghost
/// projectile. Reads only (a pointer compare).
bool ownsProjectile(const Map* map);

/// TRUE while CoopPump::drainApplyQueue() must keep @a head, the next in-order envelope, queued because a
/// shot ghost is still drawing its flight: the hit (and everything behind it, in order) applies only once the
/// flight has been drawn whole, so the watching player sees every shot's full flight and its damage, deaths
/// and explosions when the bullet lands, as on the host. A shot held behind its shooter's turn ghost holds
/// too, until one flight after that turn's end. The wait is bounded by the flight's own clock (never by the
/// pump, a screen or the network): it ends when the flight's time is up whether or not advance() ran. Holds
/// nothing for a `turn_start` / `death_step` cue or a nested `reveal` (they leave combat ghosts running),
/// for a ghost whose Map is not the live one (a teardown or a new BattlescapeState), with no live
/// BattlescapeState, with the option off, on the host and outside a coop battle. Main thread only (the pump
/// thread); takes no lock (it runs under the apply queue's).
/// Counts each held envelope once in combatProbe()'s `applyHold` and, when it is released, writes `heldSeq` /
/// `holdMs` into the shot's ring record.
bool holdsApply(const Json::Value& head, std::uint32_t nowMs);

/// Advances every running ghost by one frame of wall-clock time - called
/// once per frame from BattlescapeState::think()'s existing per-frame path
/// (SDL-tick clock). A ghost whose interpolation has finished
/// (walk: progress>=1; turn: every octant stepped; kneel: the 100ms hold
/// elapsed) is popped here, handing the unit's rendering back to canonical
/// state on the very next draw. No-op outside a coop battle; still drains
/// (never strands) whatever is already queued even with the option off, so a
/// mid-flight toggle cannot leave a ghost stuck forever.
///
/// also steps every combat ghost's projectile to its index at
/// @a nowMs (vanilla's 16 ms tick, `speed` points a tick) and ends it when its
/// fixed duration elapsed, the Map it was drawn on is no longer the live one,
/// or a thrown item no longer resolves to the pointer captured at enqueue.
/// It invalidates the live Map every frame while ANY ghost (turn/kneel/walk or
/// combat) is live, so ghosts draw at the frame rate.
///
/// It also starts
/// each enqueued fall ghost at its first advance() (it runs only with the live
/// BattlescapeState on top, so a fall applied under the next-turn screen or
/// any other screen waits for it to close), steps it on its pace and ends it:
/// "natural" (walk phase past 7 on the trailing anchor), "out" (the unit out,
/// dead or off its tile), "moved" (its x,y left `from`). A fall ghost keeps
/// the Map redrawing every frame too.
void advance(SavedBattleGame* save, std::uint32_t nowMs);

/// Drops every ghost record and resets the enqueued/completed counters.
/// Called from CoopPump::reset()'s battle-teardown chokepoint, alongside
/// CoopReveal::reset() - the ghost queue is battle-scoped exactly like that
/// storage.
void reset();

// ----- event_state introspection (TestServer.cpp) - never read by game
// logic, only by tests proving delivery instead of inferring it from an
// absence (the coopWalkArmEntered/coopDoorEvsEmitted precedent). -----------

/// How many ghosts have been enqueued this battle (one per applied
/// turn/kneel/walk_step ev, per onEvApplied()'s own doc comment).
unsigned int enqueuedCount();

/// How many ghosts have run their interpolation to completion (popped by
/// advance()) this battle - INCLUDES a ghost that was completed instantly
/// because a later ev for the same unit arrived first.
unsigned int completedCount();

/// How many ghosts are mid-sweep RIGHT NOW (one slot per unit with a live
/// ghost).
unsigned int queueDepth();

/// The last ghost THIS machine enqueued this battle -
/// kind/frame-count/fixed-duration/owning-seat, proving the per-seat pacing
/// derivation delivered rather than merely
/// that a ghost ran. Empty kind ("") before the first ghost this battle.
struct GhostLastView
{
	std::string kind;
	int frames = 0;
	unsigned ms = 0;
	int seat = -1;
};

/// The last ghost enqueued this battle (the probe above) - default/
/// empty before the first one. Read-only test introspection, same rule as
/// enqueuedCount()/completedCount()/queueDepth() above.
GhostLastView lastGhost();

/// The combat-ghost
/// probe of THIS machine this battle - {enqueued:{shot,hit,explosion}, completed:{...}, cut:{...},
/// joined, live, unresolved, noMap, ring:[the last 32 ghost records]}. Kept apart from the stepper
/// counters above. Main thread only: reset() bumps a generation, this storage is
/// cleared on its next main-thread use (after every stale ghost has left the live Map and been
/// deleted). Written by the combat ghosts: one ring record and one `enqueued` count per started
/// ghost; a record with no display object (unresolved / noMap / 0 ms) counts `completed` at enqueue.
/// The three counter sets also count `melee` and `psi` (never counted as `shot`). A melee / psi record is an
/// impact record
/// {seq, actionId, kind "melee" | "psi", unit (the actor), frame, frames, sprites, intervalMs, ticks, ms,
/// sound, soundEnd (melee: the melee hit sound when the payload power > 0, else -1), cut, unresolved,
/// noMap, ...} plus `voxel` (the payload's voxel the sprite sits at).
Json::Value combatProbe();

/// The `turn` ghost probe of THIS machine this
/// battle - {counts:{enqueued, natural, replaced, cut}, ring:[the last 32 turn-end records]}. One record per
/// `turn` ghost end: {seq, actionId, unit, fromDir, toDir, octants, durationMs, seat, shownMs, endedBy
/// ("natural" | "replaced" | "cut"), dirsShown (the directions its view drew as advance() stepped it, the
/// final facing never appended), poseShown (the view's status at the first advance, -1 before one),
/// maxGapMs (the largest advance() gap while it ran), endStamp (the battle-scoped order stamp a shot
/// record's startStamp shares)}. Written on a coop client only; kept apart from the stepper counters above
/// (which keep their exact semantics). Main thread only, cleared with the combat probe storage.
Json::Value turnGhostProbe();

/// The display-II
/// probe of THIS machine this battle - {death:{counts:{enqueued, started, completed, cut, instant}, queued (the
/// death ghosts queued, started or holding now), ring:[the last 32 death records]}}. A death record: {seq,
/// actionId, unit, instant, outcome, front, fromDir, octants, frames, respawn, Is, Ic, tc, isOutMs, popMs, sound,
/// startedAfterSeq, dirsShown, turretsShown (the turret facings drawn, a unit with a turret only), phasesShown,
/// unitDyingSet, unitDyingCleared, overKill, holdMs, endedBy,
/// headStartedAtEnqueue (the queue head had started at this record's enqueue)}. The death ghosts write it, on a
/// coop client only. Kept apart from the stepper counters and the combat ghosts; main thread only, cleared with
/// the combat probe storage.
/// the probe gains effects:{medikit:{count, ring}, prime:{count, ring},
/// panic:{count, ring}, fall:{enqueued, completed, cut, ring, seen}} - the effect records, one per applied cue
/// (a coop client only; the host plays vanilla's and records none): medikit {seq, actionId, actor, unit, item,
/// itemType, sound}; prime (the ordering client's own aftermath, no seq) {itemType, unprime, sound};
/// panic {seq, actionId, unit, mode, sound}; fall {seq, unit, from, to, paceMs, phasesShown, endedBy ("next" |
/// "moved" | ...), cut}. `sound` = the id picked from the rule's raw list (-1 = none). `fall.seen`:
/// {seq, kind, fallSeq, top, ms, msSinceFall, advances, delta} for an applied `fall` and every
/// applied ev after it up to and including the first that carries a delta.
/// the fall record also carries
/// landedAtStart (the unit was canonically below `from` at the ghost's start), waitMs (enqueue -> start),
/// startedTop (the top state at the start), anchors (the anchors drawn, in order: "source", "trailing"), levels
/// (`from`.z - the canonical z when landed) and maxGapMs (the largest advance() gap while it was live); endedBy is
/// "natural" | "out" | "moved" | "replaced" | "side_transition" | "reset" (cut = any but "natural"). `fall.seen`'s
/// record of the `fall` ev itself adds unitAtFrom, fromNoFloor and belowExists (the fall ghost's preconditions at
/// that apply, each true iff it holds for every payload unit).
Json::Value displayTwoProbe();

/// The camera probe of THIS machine - {offset: {x, y, z} (the live Map's
/// Camera::getMapOffset, z = the view level; null with no live BattlescapeState), viewLevel (-1 with none), follow
/// (Map::getFollowProjectile), moves: [the last 32 CLIENT camera-move records {seq, reason, unit, visible, onScreen,
/// before, after}], suppressed: {follow, explosion, hitLevel, walkLevel, panic} (the HOST's camera-guard
/// counters)}. offset / viewLevel / follow are read-only reads of the live Map; the client camera policy writes
/// `moves` and the host guards write `suppressed`. Main
/// thread only, cleared with the combat probe storage.
Json::Value cameraProbe();

/// The
/// HOST's camera guard (coopHostPartnerCamera, CoopDelta.h) counts one suppressed write @a what ("follow",
/// "explosion", "hitLevel", "walkLevel", "panic") in the probe's `camera.suppressed`. Probe storage only; main thread.
void noteCameraSuppressed(const char* what);

/// A coop CLIENT's own player side begins (the applied
/// `side_begin` inside mySideActive, right after the new selection is paired): the camera centres on this seat's
/// selected unit, as vanilla's own side start does (BattlescapeGame::endTurn). Display only (a camera write and its
/// `camera.moves` record {side_start}); option-gated; a no-op on the host and with no selected unit.
void onSideStart(SavedBattleGame* save, const Json::Value& ev);

/// The ordering CLIENT's own fire confirm
/// (coopInterceptFireConfirm, after its order went out) keeps vanilla's captured camera offset @a cameraPosition
/// for the order's unit @a actorId and wire kind @a kind - this machine only, never on the wire. Main thread.
void noteOwnCamera(int actorId, const std::string& kind, const Position& cameraPosition);

/// At the applied `bt_action_end` of this
/// client's own combat order (CoopDisplayQueue::onApplied's ownCombatEnd block) the camera returns to the offset
/// noteOwnCamera() kept for that unit and kind - iff it is not (0,0,-1) and @a multiWaypointLaunch is false - and
/// records {own_restore}. Option-gated; the kept offset is consumed either way. Display only.
void onOwnCombatEnd(SavedBattleGame* save, const Json::Value& ev, int actorId, const std::string& kind,
	bool multiWaypointLaunch);

/// TRUE while a death
/// ghost for @a unitId is queued, started or holding its last frame on THIS machine (a coop client; always FALSE
/// on the host and in single player) - the predicate the client message queue (CoopBattleUi) reads so a death message
/// waits until the unit's collapse has ended. Main thread only; reads only.
bool deathGhostActive(int unitId);

/// TEST-ONLY - the `death_apply_hold` hook (TestServer battle_action,
/// sent to the coop client). While on, an applied `death` first runs ONE death-queue advance when the queue head is
/// enqueued but not started (the head starts before the later death is enqueued; never a deferred apply). Off in
/// every game; battle-scoped (cleared with the combat probe storage). Returns the value now held. Main thread only.
bool setDeathApplyHold(bool on);

/// The ORDERING
/// client's own prime / unprime aftermath (coopClientCombatAftermath, right after vanilla's message) plays vanilla's
/// prime / unprime sound (BattlescapeGame :1132 / :1148, playSound(int): no angle) - picked from the item type's
/// raw primeSound / unprimeSound list without the sim RNG - and writes one displayTwo.effects.prime
/// record {itemType, unprime, sound, unresolved}. Not option-gated (own-order feedback beside the ungated
/// message). A coop client only; main thread only.
void onPrimeAftermath(const SavedBattleGame* save, const std::string& itemType, bool unprime);

/// CLIENT, probe only, called from
/// CoopApply::applyEvPayload()'s cue branch for an applied `shot` (before applyDelta): re-derive the
/// shot's path the way the ghost does - straight: TileEngine::calculateLineVoxel from originVoxel toward
/// the payload's farVoxel; arc: calculateParabolaVoxel from its `arc` - the shooter excluded, into a
/// local vector, and record {seq, arc, derivedLen, derivedEnd} (derivedLen -1 and derivedEnd null when the
/// payload lacks the voxels). No display object, no battle-state write, no RNG.
void probeDeriveShotPath(SavedBattleGame* save, const Json::Value& ev);

/// The last 32 probeDeriveShotPath() records this battle, oldest first (an empty array on the host).
Json::Value derivedPaths();

} // namespace CoopGhost

} // namespace OpenXcom
