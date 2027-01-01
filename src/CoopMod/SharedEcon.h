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
#include <functional>
#include <initializer_list>
#include <map>
#include <string>
#include <vector>

#include <json/json.h>

namespace OpenXcom
{

class Game;
class Base;
class Craft;
class Ufo;
class Target;
class Soldier;
class Transfer;
class GameTime;
class AlienBase;
class SavedBattleGame;
class SavedGame;
class RuleEvent;
class RuleResearch;
class State;
class GeoscapeState;
class SellState; // the SelectionBinder's screen
class TransferItemsState; class ManageAlienContainmentState; class Text; class CoopPlayerText; class TextList; class Surface;
class PurchaseState; // the binder on the Purchase/Hire screen
class BattleItem;
class EquipmentLayoutItem;
class ItemContainer;

/**
 * The generic SHARED economy command protocol.
 *
 * In a SHARED campaign there is a single host-authoritative world; clients hold
 * replicas. Every economy mutation (buy/sell/transfer/research/... - "buy"
 * is the reference command, the rest follow its shape) rides this protocol:
 *
 *   shared_cmd   client -> host   "please apply this mutation" (client mutates
 *                                 nothing locally)
 *   shared_ok    host   -> client "accepted" (correlated by seq; `for` = the seat that gave the order)
 *   shared_fail  host   -> client "rejected: reason" (seq and `for` as above)
 *   shared_apply host   -> ALL    "validated + applied; here is the mutation and
 *                                 the new authoritative funds" (replicas apply
 *                                 from this ONLY)
 *
 * Flow (client-originated): client submitLocalCmd() -> shared_cmd -> host
 *   validates on the MAIN thread, debits funds, applies, broadcasts shared_apply
 *   to all + shared_ok to the initiator. The client applies from shared_apply.
 * Flow (host-originated): host submitLocalCmd() -> validate+apply locally +
 *   broadcast shared_apply.
 *
 * Every shared_apply carries the post-mutation authoritative getFunds(); replicas
 * setFunds(funds) on apply, so funds self-heal per mutation.
 *
 * Anti-if-chain: shared_* messages are NOT appended to the onTCPMessage if-chain.
 * A single early hook (onMessage) routes them here; per-command behavior lives in
 * this dispatch table. A new command adds a registerCmd() entry only.
 *
 * Threading: onMessage()/update()/submitLocalCmd() all run on the MAIN thread
 * (onTCPMessage is drained from updateCoopTask, which Game::run calls). The queues
 * below are still mutex-guarded, matching the "network thread queues, main thread
 * applies" idiom, so nothing breaks if a future transport calls onMessage
 * off-thread.
 */
namespace SharedEcon
{

/**
 * Host-only pre-flight for a command. Recompute the authoritative cost/space
 * from the mod rules against the live world - never trust client-sent totals.
 * Set @a cost to the funds delta to DEBIT (negative = credit, e.g. a future
 * sale). Return false and fill @a failReason to REJECT (the world stays
 * untouched; the initiator gets shared_fail). @a base is the resolved target, or
 * null if @a baseId did not resolve (reject in that case). Runs on the host,
 * main thread.
 */
using CmdValidator = std::function<bool(Game* game, const Json::Value& payload,
                                        Base* base, int seat,
                                        int64_t& cost, std::string& failReason)>;

/**
 * Mutation applier: create transfers / mutate the shared world. Runs on the HOST
 * (after a passing validate) AND on every REPLICA (from shared_apply). MUST be
 * deterministic and funds-free: the protocol debits the host and setFunds() on
 * replicas from the packet's authoritative funds, so the applier must never
 * touch funds. @a base is the resolved target (never null here).
 *
 * @a payload is passed by mutable reference so the HOST applier may RESOLVE any
 * host-only RNG into it before it is broadcast (e.g. "buy" serializes each hired
 * soldier's generated YAML into the payload; replicas reconstruct from that YAML
 * rather than re-rolling and diverging). The applier must remain deterministic
 * GIVEN the (post-resolution) payload, so host and replica produce identical
 * worlds. Replicas receive the resolved payload and must never re-resolve.
 */
using CmdApplier = std::function<void(Game* game, Json::Value& payload,
                                      Base* base, int seat)>;

/// Register (or overwrite) a command's validate + apply callbacks.
void registerCmd(const std::string& cmd, CmdValidator validate, CmdApplier apply);

// ---- Apply notification (live screen refresh) -----------------------
// OXCE Basescape/Geoscape states snapshot the world in their constructors, so a
// shared_apply landing while such a screen is open leaves it stale. There is ONE
// listener (last-registered-wins, matching the "only the top State cares" rule);
// it fires on the MAIN thread right after an apply mutated the world, on the host
// (post-validate) AND on every replica (from shared_apply).
//
// @a baseId is the apply's target base INDEX, or < 0 for a world-scoped mutation
// (funds-only, base creation, dogfights, ...). @a cmd is the protocol command name.
using ApplyListener = std::function<void(const std::string& cmd, int baseId)>;

/// Register the single apply listener. @a owner is an opaque identity token (pass
/// `this`) so a LATE destructor cannot clear a listener the next screen already
/// installed - OXCE deletes popped states one frame after the push that replaced
/// them, so the dtor of the old screen runs AFTER the new screen registered.
void setApplyListener(const void* owner, ApplyListener listener);
/// Drop the apply listener, but ONLY if @a owner still owns it (no-op otherwise).
void clearApplyListener(const void* owner);
/// Seat that originated the most recent apply (for "updated by <seatName>" text).
int lastApplySeat();

/// Index of @a base in SavedGame::getBases() - the SHARED shared base key - or -1.
int baseIndex(Game* game, const Base* base);
/// The base a reference (@a baseId = index in the sender's list, @a baseKey = that
/// base's _coop_base_id) names on this machine: the index while it still names the
/// keyed base, else the one base holding the key; key 0 = the index alone. A
/// base_move can reorder the list while a reference is on its way.
Base* resolveBaseReference(Game* game, int baseId, int baseKey);
/// Index of the base @a base swaps places with when the mini base strip moves it
/// one place left (base_move), or -1 when it cannot move. Separate moves it past
/// the previous base of the same owner; SHARED past the base before it.
int baseMoveTarget(Game* game, const Base* base);

/**
 * Screen-refresh binding. A SHARED screen owns one of these, binds it in
 * init() and polls consume() from think(): the listener only raises a flag, so the
 * screen rebuilds itself at a safe point in its own lifecycle rather than from
 * inside the protocol drain (where a pop+push would fight the deferred deletion of
 * popped states, and a second apply in the same drain would pop the replacement).
 *
 * A screen that is not on top never gets think(), so a screen covered by a dialog
 * simply defers its rebuild until the dialog closes and init() runs again - that is
 * the "dialogs mid-command are exempt" rule, for free.
 */
class ScreenRefresh
{
public:
	/// Bind to the apply stream. No-op unless this is a SHARED campaign, so callers
	/// need no gate. @a base = the screen's base (null = interested in every base).
	/// @a wantProgress = also refresh on day_tick (progress columns); command
	/// screens leave it false so a daily tick cannot wipe an in-progress order.
	void bind(Game* game, const void* owner, Base* base, bool wantProgress = false);
	/// Release the listener (call from the screen's destructor).
	void unbind(const void* owner);
	/// True at most once per apply burst: "an apply for my base landed; rebuild".
	bool consume();
	/// Is this screen bound (i.e. a live SHARED refresh)?
	bool bound() const { return _bound; }
private:
	Game* _game = nullptr;
	Base* _base = nullptr;
	bool _dirty = false;
	bool _bound = false;
	bool _wantProgress = false;
};

// ---- the shared selection -------------
// In a SHARED campaign the players on the same Sell screen (and the Transfer and Alien Containment screens) edit ONE list of pending
// amounts per screen key (sellKey / xferKey / contKey). The host holds the list - sel_open / sel_set / sel_close /
// sel_sync on the shared_cmd lane, each broadcast carrying the list's full state - and a replica mirrors it. The host
// re-checks every confirm: a duplicate counts as done, otherwise it applies its current, clamped list.
// Each screen owns a binder (a friend of the screen; no public API sets an amount without side effects).
class SelectionBinder
{
public:
	SelectionBinder() = default;
	SelectionBinder(const SelectionBinder&) = delete;
	SelectionBinder& operator=(const SelectionBinder&) = delete;
	/// Leaves the list (sel_close) unless carried over; never once the transport is down.
	~SelectionBinder();
	/// init(), every call (acts once per instance). Unbound (the harness test commands never run init()) or not
	/// SHARED: inert for life. Else sel_open {key, seed} - seed = the non-zero local rows, i.e. page 3's autosell
	/// pre-fill, which seeds a lone opener's list - or nothing for a carried-over key.
	void open(Game* game, SellState* screen, bool bound);
	/// think(), after the screen's refresh block: re-key on a base index shift; when the list changed, write
	/// min(list amount, the row's maximum) into each row - except a row whose own last edit is unanswered
	/// - recompute the totals (the list's rows this screen does not show count too) and redraw.
	void think(SellState* screen);
	/// First statement of the screen's amount redraw: a local edit -> sel_set {key, row, amount, eseq}.
	void localEdit(SellState* screen);
	/// Right before a refresh push: the replacement adopts the list and nobody leaves it.
	void carryOver();
	/// Confirm: selKey, selRev (the list's rev), selRows (the local rows), on page 3 selCaps (each row's maximum).
	void stamp(Json::Value& payload);
	// Transfer and Alien Containment on the same binder (containment rebuilds in place).
	void open(Game* game, TransferItemsState* screen, bool bound);
	void open(Game* game, ManageAlienContainmentState* screen, bool bound);
	void think(TransferItemsState* screen);
	void think(ManageAlienContainmentState* screen);
	void localEdit(TransferItemsState* screen);
	void localEdit(ManageAlienContainmentState* screen);
	/// The shared list holds a row - a confirm that sees none of them still submits the list.
	bool listed() const;
	// Purchase/Hire (key buy|n| or, opened from "not enough equipment", buy|r|).
	void open(Game* game, PurchaseState* screen, bool bound);
	void think(PurchaseState* screen);
	void localEdit(PurchaseState* screen);
	/// Opened through init() on a SHARED screen (false for the harness test commands: an immediate pop).
	bool opened() const { return _opened; }
private:
	void layout(State* screen, TextList* list, Surface* buttons, const char* cat, bool shrink, const std::function<std::string(size_t)>& rowKey);
	void present(State* screen, TextList* list, uint64_t rowsSig);
	static std::string keyOf(Game* game, SellState* screen);
	static Json::Value rowsOf(SellState* screen);
	static std::string keyOf(Game* game, TransferItemsState* screen);
	static Json::Value rowsOf(TransferItemsState* screen);
	static std::string keyOf(Game* game, ManageAlienContainmentState* screen);
	static Json::Value rowsOf(ManageAlienContainmentState* screen);
	static std::string keyOf(Game* game, PurchaseState* screen); static Json::Value rowsOf(PurchaseState* screen);
	void sendOpen(const Json::Value& seed);
	/// Sends this player's new number in a row, with the list's rev it was counted from.
	void sendEdit(const std::string& row, int amount);
	/// The rows are about to adopt the list as it is at @a rev. A row with an unanswered own edit keeps its number.
	void adoptRev(uint32_t rev);
	Game* _game = nullptr;
	SellState* _sell = nullptr;
	std::string _key;
	int _baseIdx = -1, _openWant = 0;
	uint32_t _seenRev = 0;
	bool _opened = false, _inert = false, _acked = false, _seen = false, _carried = false, _applying = false;
	std::map<std::string, int> _lastSent; // row -> this instance's latest own eseq
	std::map<std::string, uint32_t> _countedFrom; // a row with an unanswered own edit -> the rev its number comes from
	TransferItemsState* _xfer = nullptr; ManageAlienContainmentState* _cont = nullptr; Text* _label = nullptr;
	std::string _labelShown; uint64_t _contSig = 0; // the players the label names; containment's amounts as last seen
	uint64_t _signSig = 0;                          // what the signs were last drawn for
	CoopPlayerText* _names[4] = {};                 // by seat: the player's name on the label (the screen's)
	CoopPlayerText* _signs[4] = {};                 // by seat: the plus sign on a row that player changed (the binder's)
	PurchaseState* _buy = nullptr;
};

/// One-time registration of the built-in commands (currently "buy"). Idempotent;
/// safe to call from every connectionTCP ctor.
void init();

/// Single early hook for connectionTCP::onTCPMessage. Returns true if @a state
/// was a shared_* protocol message (and was consumed). Main thread.
bool onMessage(Game* game, const std::string& state, const Json::Value& obj);

/// Main-thread pump: drains queued commands (host) / applies (replica) / failures
/// (initiator) at a controlled point. Single call from updateCoopTask, next to
/// the waitedTrades drain.
void update(Game* game);

/// The second player's machine, in every campaign: an ending cutscene that arrives while this machine's base-loss notice
/// is open or queued waits and plays when the notice closes (update), as in single player. Applies the queued results
/// first. True when the ending waits.
bool holdEndingForBaseLossNotice(Game* game, const std::string& cutsceneId);

/// The string id of this machine's message for an X-COM base that alien missiles (or an attack on an undefended base)
/// destroyed. X-COM's missile text says "our base", so the alien player of a PvP campaign gets one of its own.
std::string baseDestroyedText(Game* game, bool missiles);

/// UI entry point (main thread). On the HOST: queues the command for local
/// validate+apply+broadcast. On a REPLICA: emits a shared_cmd to the host and
/// mutates nothing locally. returns the command's seq.
int submitLocalCmd(Game* game, const std::string& cmd, int baseId,
                    const Json::Value& payload);

/// Why this player gets no further base now, as a text's key, or empty when there is a place. A campaign holds eight
/// bases, for whoever builds first. In Separate one place stays free for each other player who has no base; a player
/// without a base may always take one that is free.
std::string newBaseRefusal(SavedGame* save, const std::string& player);

// ---- confirms wait for the host's answer ----
// Screen keys "<screen>|<variant>|<baseIdx>|<extra>": screen sell / xfer / cont; variant n normal, f forced (the
// post-battle origin, no debriefing), d page 3; extra = the destination base index (xfer) or p<prisonType> (cont).
std::string sellKey(Game* game, Base* base, bool debrief, bool battlescapeOrigin);
std::string xferKey(Game* game, Base* from, Base* to, bool debrief);
std::string contKey(Game* game, Base* base, int prisonType, bool battlescapeOrigin);
std::string buyKey(Game* game, Base* base, bool reequip); // buy|n|<base>| / buy|r|<base>|
/// The initiator's answer for an awaited confirm: awaitResult registers @a seq under @a key; awaiting() holds until
/// the answer lands; takeResult() consumes it (1 ok, -1 failed, 0 none yet); forgetResult() drops both (Cancel).
void awaitResult(const std::string& key, int seq);
bool awaiting(const std::string& key);
int takeResult(const std::string& key);
void forgetResult(const std::string& key);
/// After a SHARED confirm's submit: true = the screen stays. Unbound (a harness test command) -> false, an
/// immediate pop; a forced screen -> true (it closes when solved); a submitted command -> await its answer.
bool keepAfterSubmit(Game* game, const std::string& key, int seq, bool bound);
/// think(), before the refresh consume(): true = close (Transfer pops itself and the TransferBaseState under it). A
/// normal / page-3 screen closes on its OK answer; a forced one once its base is back under the limit (SHARED only).
bool sellScreenShouldClose(Game* game, Base* base, bool debrief, bool battlescapeOrigin);
bool xferScreenShouldClose(Game* game, Base* from, Base* to, bool debrief);
bool contScreenShouldClose(Game* game, Base* base, int prisonType, bool battlescapeOrigin);
bool buyScreenShouldClose(Game* game, Base* base, bool reequip); // answered
/// A session reset drops the queued commands / applies / failures, answers and apply hold.
void resetSessionQueues();
Json::Value selectionSnapshot(); // the shared selection store {key: {rows, editors, edits, rev, viewers}} for TestServer sel_state
void onPeerLeft(int seat); // host - the seat (< 0: every other seat) leaves every shared list
/// Low-level validated command engine shared by the two one-world protocols.
/// Public UI code must call SharedEcon or SeparateEcon, never this directly.
/// @a seat < 0 = this machine's seat; the host may name another seat for a
/// player's own action that reached it outside the command protocol.
int submitCommandEngine(Game* game, const std::string& cmd, int baseId,
	const Json::Value& payload, bool separateProtocol, int seat = -1);

/// THE single "the host rejected your command" dialog. Every command
/// failure path funnels here (the screens never pop their own): the host's
/// machine-readable @a reason - an STR_ id where the vanilla rule had one, a bare
/// sentence otherwise - is shown to the initiator, translated when the language
/// knows the key and verbatim when it does not. Main thread.
void showFail(Game* game, const std::string& reason);

/// Send a built protocol message to every connected peer. Transport is 1:1 today
/// so this degenerates to the single-peer send; N-player only
/// changes this body.
void broadcast(Game* game, const Json::Value& msg);

// ---- Host simulation-result broadcasts ------------------------------
// In SHARED only the host runs world simulation; replicas are frozen (their
// timeXxx handlers early-return). Each host-only completion event is therefore
// mirrored to replicas over the SAME registerCmd/shared_apply channel: the host
// has ALREADY applied the mutation via vanilla code, so it submits a command
// whose validator is always-accept (cost 0, funds carried authoritatively) and
// whose applier runs on REPLICAS ONLY (it early-returns on the host to avoid a
// double-apply). Each helper is a no-op unless isSharedCampaign() && the caller is
// the host; call them right where the vanilla sim applied the change.

/// Research finished on the host (time1Day): replica removes the base's matching
/// ResearchProject (freeing its scientists), adds the discovered topic + bonus +
/// lookups deterministically (no RNG re-roll), and pops ResearchCompleteState.
/// @a corpse is the item a finished interrogation put back in the host's stores
/// ("" = none); the replica stores the same item.
void hostResearchDone(Game* game, int baseId, const std::string& research,
                      const std::string& bonus, const std::string& newResearch,
                      const std::string& corpse = std::string());
/// host side of research_fx; null mark unless the SHARED host and armed. HOST, time1Day, right before a
/// base's research completion block: every base's stores and project names, its transfer count, the custom counters.
Json::Value researchFxMark(Game* game, bool armed);
/// host side of research_fx; HOST, right after handlePrimaryResearchSideEffects - diffs the world against
/// @a mark and sends the host-origin research_fx command for the base @a baseId (obsolete projects, changed stores, new
/// item transfers, changed counters; absolute). No-op on a null mark.
void hostResearchFx(Game* game, int baseId, const Json::Value& mark);

/// Runs SavedGame::handlePrimaryResearchSideEffects for the topics one base
/// completed (time1Day). On a SHARED or SEPARATE host it then mirrors what that
/// call changed, as research_effects: the obsolete projects it removed from any
/// base (with the item refund the host made) and the item transfers the research
/// spawned at @a base. The replica applies exactly those results; it never re-runs
/// the side effects on its own state.
void hostResearchSideEffects(Game* game, const std::vector<const RuleResearch*>& topics,
                             Base* base);
/// HOST, right before the day's check for projects that a finished topic ruled out - every base's running projects;
/// Json::nullValue unless this machine is a single-world host.
Json::Value projectsMark(Game* game);
/// HOST, right after that check - sends the projects it removed, with the item refunds, as research_effects; no-op on a
/// null mark or when none was removed.
void hostProjectsRemoved(Game* game, const Json::Value& mark);

/// Host, every geoscape heartbeat: when the pending geoscape events (name, owner,
/// shared flag) or the custom counters changed since the last call, sends the
/// whole set as world_extras. The replica replaces its events and counters with
/// it. This one hook covers every writer: event scripts at the month roll, an
/// event that fired, research side effects, mission-site and battle counters.
void hostWorldExtras(Game* game);

/// Host, at the end of every geoscape pass and before its month ends: when score points of the running month changed since the last call (the
/// research score, a region's or country's X-COM or alien activity, a Separate player's faction score), sends their new
/// values as month_scores. The replica takes them over. This one hook covers every writer: UFOs, mission sites, alien
/// bases, shot down and lost craft, events, productions and research.
void hostMonthScores(Game* game);
/// Replica, after it rolled its own month: the month_scores that came while the host's month end waited for that roll.
void applyHeldMonthScores(Game* game);
/// Either machine, when its player closed a monthly report and the month's medals are given. A UFO that the host's craft
/// shoots down after the host closed its report belongs to the next month's medals. A replica whose report was still
/// open kept that count back (soldier_fx) and takes it over now.
void monthReportClosed(Game* game);

/// What an event's eventLogic changed at its owner's bases, captured on a
/// Separate host so the replica can apply the same result (separate_geoscape_event
/// "rewards"): store and craft-item deltas, the transfers and crafts it added at
/// the owner's base. Inactive (no capture) anywhere else.
struct EventRewardSnapshot
{
	bool active = false;
	std::vector<std::map<std::string, int> > stores;
	std::vector<std::vector<std::map<std::string, int> > > craftItems;
	size_t hqTransfers = 0;
	size_t hqCrafts = 0;
};
EventRewardSnapshot snapshotEventRewards(Game* game, Base* hq);
/// The rewards since @a before as JSON text ("" when nothing changed).
std::string describeEventRewards(Game* game, Base* hq, const EventRewardSnapshot& before);
/// Replica: applies a describeEventRewards result.
void applyEventRewards(Game* game, const Json::Value& rewards);
/// Separate host: the last @a count entries of the research diary.
Json::Value lastDiaryEntries(Game* game, int count);
/// Replica: the host's @a entries (lastDiaryEntries) in place of those that this machine wrote after its first @a kept ones.
/// An older host sends none: null changes nothing.
void adoptDiaryEntries(Game* game, size_t kept, const Json::Value& entries);

/// Facility construction finished on the host (time1Day): replica sets the
/// facility at (x,y) buildTime 0 and mirrors the completion popup.
void hostFacilityDone(Game* game, int baseId, int x, int y,
                      const std::string& facilityType);

/// HOST, right before one production's hourly step - the base's stores, transfer count, crafts, engineers,
/// id counters, research score and funds; Json::nullValue unless this machine is a single-world host.
Json::Value productionFxMark(Game* game, Base* base);
/// HOST, right after that step - sends prod_fx with everything the step changed at the base (new transfers
/// and crafts as their own YAML); no-op on a null mark or when nothing changed.
void hostProductionFx(Game* game, Base* base, const std::string& manufacture, const Json::Value& mark);
/// HOST, right before the clock's craft and base defense upkeep (craft rearm and refuel, base defense rearm) - every
/// base's stores; Json::nullValue unless this machine is a single-world host.
Json::Value upkeepMark(Game* game);
/// HOST, right after that upkeep - sends base_upkeep per base with the store change it made; no-op on a null mark.
void hostUpkeep(Game* game, const Json::Value& mark);
/// A production ended on the host (time1Hour): the replica removes it, which frees its engineers, and mirrors the
/// completion popup. Its units already arrived by prod_fx.
void hostProductionDone(Game* game, int baseId, const std::string& manufacture, int progress);

/// One transfer the host delivered, as the replica matches it: kind, rule, quantity
/// and, for a soldier or a craft, its id.
Json::Value arrivedTransfer(Transfer* transfer);

/// Host: its transfers' hours are counted down to the current hour of its clock
/// (time1Hour, after the transfer loop; update() keeps it current between steps).
/// Commands and event rewards carry that hour, because a replica applies them when
/// its own clock already shows another one.
void hostTransfersCounted(Game* game);

/// Replica: called with the host's new time before the replica's clock takes it.
/// The hours left of every transfer follow it, at least 1: the delivery stays with
/// the host's transfer_arrived.
void followTransferHours(Game* game, const GameTime& hostTime);

/// Transfers delivered on the host (time1Hour): replica delivers the matching
/// pending transfers and removes them. @a arrived holds arrivedTransfer entries.
void hostTransferArrived(Game* game, int baseId, const Json::Value& arrived);

/// End-of-day progress on the host (time1Day): production / research progress columns (soldier recovery rides soldier_fx).
/// Host: snapshot every base soldier's step state (wounds, stats, training
/// flags, psi improvement, daily dogfight XP) before the day or month step.
/// @a keepArmed keeps a snapshot this world already armed (time1Day after
/// time1Month in the same clock advance).
void hostSoldierStepBegin(Game* game, bool keepArmed);
/// End-of-day changes on the host (time1Day): day_tick carries every soldier
/// whose step state changed since hostSoldierStepBegin (the replica adopts it
/// exactly) plus the production and research progress and the days left of
/// facilities under construction.
void hostDayTick(Game* game);
/// HOST, right before the month's psi training or a dogfight's pilot award - every soldier's training/recovery
/// record keyed by id; Json::nullValue unless this machine is the host of a SHARED or Separate campaign.
Json::Value soldierFxMark(Game* game);
/// HOST, right after the loop - sends soldier_fx per base with the absolute record of every soldier
/// whose record changed since @a mark; no-op on a null mark.
void hostSoldierFx(Game* game, const Json::Value& mark);
/// HOST, right before vanilla evacuates a destroyed craft - the crew aboard and the base's transfer count;
/// Json::nullValue unless this machine is the host of a SHARED or Separate campaign.
Json::Value craftLostMark(Game* game, Base* base, Craft* craft);
/// HOST, right before the destroyed craft is removed - sends craft_lost (the evacuated crew with their transfer
/// hours and flags, the killed crew); no-op on a null mark.
void hostCraftLost(Game* game, Base* base, Craft* craft, const Json::Value& mark);
/// REPLICA, from its geoscape think - applies every queued craft_lost whose craft no dogfight window holds.
void flushLostCrafts(Game* game, GeoscapeState* gs);

/// A base was destroyed by retaliation on the host (it already removed
/// the base in BaseDestroyedState). Mirror the removal to replicas (they erase the
/// same base index + pop a popup). @a baseId = the destroyed base's index.
void hostBaseDestroyed(Game* game, int baseId, const std::string& name, bool missiles = false);

// ---- Shared craft command --------------------------------------------
// Any player commands any craft; orders ride shared_cmd (craft_launch /
// craft_retarget / craft_return / craft_patrol), the host validates the vanilla
// fuel/crew/status rules against the authoritative world and applies in ARRIVAL
// order (last-command-wins - a later order for the same craft simply overrides).
// Dogfights are shared and replicated: the old initiator model is gone -
// the HOST simulates EVERY dogfight in its own DogfightState and both players open
// a render-only replica fed by df_open (membership) + df_state (per-tick render;
// the SNAP_DOGFIGHT conflation slot). The outcome the host mutates into its world
// reaches replicas via the existing shared:true position snapshot; there is no
// per-fight result message and no snapshot exemption.

/// UI entry points (initiator side; SHARED only - caller gates). Each builds the
/// payload and submits the matching shared_cmd; nothing is mutated locally.
void submitCraftTarget(Game* game, Craft* craft, Target* target); // launch/retarget
void submitCraftPoint(Game* game, Craft* craft, double lon, double lat); // waypoint
void submitCraftReturn(Game* game, Craft* craft);
void submitCraftPatrol(Game* game, Craft* craft, bool autoPatrol);
/// HOST - the craft's destination for the heartbeat craft snapshot; Json::nullValue when it has none.
Json::Value craftDestJson(Game* game, const Craft* craft);
/// REPLICA - sets the craft's destination to the host's (from craftDestJson): a dogfight's return to base, an arrival
/// and an order all land here. A target not on this machine yet leaves the destination as it is, and so does a
/// waypoint arrival, which patrol_prompt clears.
void applyCraftDest(Game* game, Craft* craft, const Json::Value& dest);
/// SHARED, and SEPARATE (this player's own craft; the host refuses another player's) - no-op otherwise; called AFTER
/// vanilla's local addPilot (CraftPilotSelectState); the host re-checks the seat and broadcasts the craft's pilot list
/// (craft_pilots).
void submitCraftPilotAdd(Game* game, Craft* craft, int soldierId);
/// SHARED, and SEPARATE as submitCraftPilotAdd - returns false otherwise (vanilla's removeAllPilots runs); removes THIS
/// player's own pilots locally, keeps the partner's, submits craft_pilots clear; returns true.
bool removeOwnCraftPilots(Game* game, Craft* craft);

/// Seat of the last order applied for @a craft, or -1 if it was never commanded
/// through the protocol (treat as host-owned -> vanilla local dogfight).
int lastCraftOrderSeat(const Craft* craft);

/// Assign/remove @a soldier to/from @a craft in the shared world (SHARED
/// only - caller gates). @a onOff = desired final state (true = aboard). Submits
/// craft_assign; mutates nothing locally (replica applies from shared_apply).
/// @a seat: as in submitCommandEngine.
void submitCraftAssign(Game* game, Craft* craft, Soldier* soldier, bool onOff, int seat = -1);

/// Set the ABSOLUTE quantity of @a itemType loaded on @a craft in
/// the shared world (SHARED only - caller gates). Submits craft_equip; mutates
/// nothing locally (host validates/clamps + broadcasts, replica applies). Items
/// only here; an HWP's count goes through craftVehiclesMoved.
void submitCraftEquip(Game* game, Craft* craft, const std::string& itemType, int desiredOnCraft);

/// SHARED, a live campaign and a real base only - no-op otherwise; called right AFTER vanilla's own move in
/// CraftEquipmentState::moveLeftByValue / moveRightByValue: when @a craft's count of vehicle type @a itemType differs from @a before,
/// that absolute count goes to the host as craft_equip (its HWP branch); a non-vehicle type is a no-op (items route before vanilla).
void craftVehiclesMoved(Game* game, Base* base, Craft* craft, const std::string& itemType, int before);

/// SHARED or SEPARATE, and this machine's own base only - no-op otherwise; called AFTER vanilla's local toggle
/// (BasescapeState, mind shield); submits the facility's flag as an absolute end-state; the host re-checks
/// vanilla's gate and broadcasts the flag both worlds hold (fac_disable).
void submitFacilityDisabled(Game* game, Base* base, int x, int y, bool disabled);

/// SHARED, and SEPARATE as submitCraftPilotAdd - no-op otherwise; called AFTER vanilla's local toggle (CraftInfoState's weapon
/// icon; the host's DogfightState with 'remember disabled craft weapons'); submits the weapon's flag as an
/// absolute end-state; the host decides the craft re-check (craft_weapon_disable).
void submitCraftWeaponDisabled(Game* game, Craft* craft, int slot);
/// The host's dogfight with 'remember disabled craft weapons' after it switched @a craft's weapon @a slot: as
/// submitCraftWeaponDisabled; in SEPARATE a craft of another player is that player's own switch, sent from its own
/// dogfight window, so the host submits it as that player's and every machine remembers it.
void submitDogfightWeaponDisabled(Game* game, Craft* craft, int slot);
/// One-world campaigns (SHARED and Separate): load a craft equipment template on
/// @a craft. @a listed = the item types the craft equipment screen shows (the
/// load considers only those), @a tmpl = the template's contents, @a onlyAdd =
/// add on top instead of replacing. Submits craft_loadout; mutates nothing
/// locally (the host moves the items and reports what was missing).
void submitCraftLoadout(Game* game, Craft* craft, const std::vector<std::string>& listed,
                        const ItemContainer& tmpl, bool onlyAdd);

/// Mount @a weaponType (empty = dismount) in weapon @a slot of
/// @a craft in the shared world (SHARED only - caller gates). The launcher + loaded
/// clips move against the host-authoritative base stores, so a replica must route
/// this instead of doing it locally. Absolute end-state (which weapon in the slot),
/// last-write-wins. Submits craft_rearm; mutates nothing locally.
void submitCraftRearm(Game* game, Craft* craft, int slot, const std::string& weaponType);

/// Set @a soldier's armor to @a armorType in the shared world
/// (SHARED only - caller gates). The old armor's store item is returned + the new
/// one consumed against the host-authoritative base stores, so a replica must
/// route this instead of doing it locally. Absolute end-state (which armor the
/// soldier wears), last-write-wins. Submits soldier_armor; mutates nothing locally.
void submitSoldierArmor(Game* game, Base* base, Soldier* soldier, const std::string& armorType);

/// SHARED and a real base only - no-op otherwise. A base equipment screen (soldier or craft inventory) is about to
/// open: records every soldier of @a base (equipment layout, personal layout and its armor) BEFORE vanilla's open may clear a layout.
void baseEquipOpen(Game* game, Base* base);
/// the screen's OK, right after vanilla's saveEquipmentLayout: a changed record of a partner's soldier is put back
/// and the changed records of this player's own soldiers go to the host as one soldier_equip. No-op unless @a base is marked.
void baseEquipOk(Game* game, Base* base);

/// SHARED and a real base only - no-op otherwise; called right AFTER vanilla's local save of global equipment
/// layout template @a index on a base screen (InventoryState::saveGlobalLayout): the whole slot (layout, armor, name) goes to the host as
/// equip_template, so both machines hold the same slot (one shared template set, the last save wins).
void submitLayoutTemplate(Game* game, Base* base, int index);
/// the same for craft loadout template @a index, right after CraftEquipmentState::saveGlobalLoadout.
void submitLoadoutTemplate(Game* game, Base* base, int index);
/// SHARED or Separate and a live campaign only - no-op otherwise; called right AFTER vanilla's local save or delete of craft type
/// @a craftType's generic deployment (AbortMissionState::btnOkClick -> SavedBattleGame::saveDummyCraftDeployment, the Ufopaedia's craft
/// preview): the type's end-state (its positions, or none) goes to the host as craft_deployment, so both machines hold the same entry and
/// reset the same crafts' own deployments (vanilla's invalidation). SHARED: either player, last save wins (shared templates). Separate:
/// the entry is the saving player's own; the host keeps a client's in that player's profile and resets only that player's crafts.
void craftDeploymentSaved(Game* game, const std::string& craftType);
/// SHARED and SEPARATE only, a real base (SEPARATE: also another player's base) - no-op otherwise; called right AFTER
/// vanilla's template armor change (InventoryState::tryArmorChange) set @a soldier's armor (it wore armor type @a prevArmorType):
/// an own soldier's change goes to the host as soldier_armor (both machines then wear and stock the same); a partner's
/// soldier's change is put back at once (stores and armor).
void baseArmorChanged(Game* game, Base* base, Soldier* soldier, const std::string& prevArmorType);

/// SHARED and SEPARATE, a real base of a live campaign only - null otherwise: the {type: count} of @a craft's items,
/// taken right BEFORE a vanilla local batch that moves items between @a craft and @a base's stores (a template load, move-ground-to-base).
Json::Value craftItemsMark(Game* game, Base* base, Craft* craft);
/// right AFTER that batch: each item type whose count on @a craft differs from @a mark (@a every: each type of
/// either) goes to the host as craft_equip with its absolute count, decreases first; the host clamps, both machines apply, the stores
/// follow. No-op for a null mark, or while @a base's staging window is open (its close commits).
void craftItemsCommit(Game* game, Base* base, Craft* craft, const Json::Value& mark, bool every = false);
/// SHARED, a live campaign, alternate craft equipment ON and a real base only - no-op otherwise or while
/// @a base's window is open: opens the staging window before vanilla's option-ON inventory staging (the soldier screen's de-assign, the
/// craft screen's load-all), recording each craft's items and each soldier's craft; this machine's checksum check pauses while it is open.
void craftStageOpen(Game* game, Base* base);
/// no-op unless @a base's window is open: closes it after vanilla's re-assign (soldier screen OK) or
/// excess removal (craft screen return); a soldier vanilla could not seat again leaves its craft on both machines (craft_assign off, the
/// partner's soldier too), then each recorded craft's item end-state goes to the host (craftItemsCommit; every type for a craft that lost a seat).
void craftStageClose(Game* game, Base* base);

/// SHARED (a real base only) and Separate: sends the transformation @a rule of @a soldier (alive, or dead in the
/// memorial) with the name box's @a name to the host (soldier_transform) and returns true; nothing changes locally
/// until the host's result lands. False otherwise, where the screen runs vanilla's transformation.
bool submitSoldierTransform(Game* game, Base* base, const std::string& rule, Soldier* soldier, const std::string& name);

/// SHARED and a real base only - returns false otherwise (vanilla's local sale runs). Called by the random-production
/// window's right-click with the count vanilla would sell; submits it to the host's "sell" (capped there at the stores the host still
/// holds) and writes nothing locally; a count <= 0 submits nothing.
bool submitRandomProductionSale(Game* game, Base* base, const std::string& itemType, int qty);

/// SHARED, and SEPARATE (this player's own soldier, also at another player's base; the host refuses another player's)
/// - no-op otherwise; called AFTER vanilla's local write (SoldierRankState); submits the soldier's current rank as an
/// absolute end-state. The host re-checks the promotion openings against its own world and broadcasts
/// the rank both worlds hold (soldier_rank).
void submitSoldierRank(Game* game, Base* base, Soldier* soldier);
/// The soldiers whose ranks set @a soldier's manual promotion openings (PromotionOpenings): every active soldier; in
/// SEPARATE only those of @a soldier's player (each player's army is its own).
std::vector<Soldier*> promotionSoldiers(Game* game, const Soldier* soldier);

/// SHARED, and SEPARATE as submitSoldierRank - no-op otherwise; called AFTER vanilla's local write
/// (SoldierInfoState's flag); submits the soldier's current nationality as an
/// absolute end-state, last-write-wins (soldier_nationality).
void submitSoldierNationality(Game* game, Base* base, Soldier* soldier);

/// As submitSoldierNationality, for the base that holds @a soldier - no-op outside a co-op campaign; called AFTER
/// SoldierVoiceState's local write; submits the soldier's current voice set as an absolute end-state,
/// last-write-wins (soldier_voice).
void submitSoldierVoice(Game* game, Soldier* soldier);
/// As submitSoldierVoice, for the look SoldierAvatarState's OK keeps (soldier_look).
void submitSoldierLook(Game* game, Soldier* soldier);

/// The name field of the BASES screen and of BASE INFORMATION: names @a base here at once and for the partner. SHARED and
/// SEPARATE: the order base_rename, last-write-wins. Any other co-op game: the changeBaseName message. The partner's base
/// keeps its name.
void renameBase(Game* game, Base* base, const std::string& name);

/// SHARED, and SEPARATE (this player's own craft) - no-op otherwise; called AFTER CraftInfoState's local write; submits the
/// craft's name (craft_rename) or skin (craft_skin) as an absolute end-state, last-write-wins.
void submitCraftName(Game* game, Craft* craft);
void submitCraftSkin(Game* game, Craft* craft);
/// SHARED and SEPARATE - no-op otherwise and for the alien player of a PvP campaign; called AFTER TargetInfoState's local
/// write; submits the name of a mission site, an alien base or a waypoint (target_rename), last-write-wins.
void submitTargetName(Game* game, Target* target);

/// SHARED and a real base only - no-op otherwise; called AFTER vanilla's local write
/// (AllocatePsiTrainingState); submits the soldier's psi training as an absolute end-state. The host
/// re-checks the psi-lab rules and broadcasts the flag both worlds hold (soldier_psi_training).
void submitSoldierPsiTraining(Game* game, Base* base, Soldier* soldier);

/// SHARED and a real base only - returns false otherwise; submits craft_assign off
/// for every soldier of @a base that this machine's player owns (ownsSoldier) on a craft that is not
/// OUT (only @a onlyCraft when non-null); returns true.
bool submitCraftDeassign(Game* game, Base* base, Craft* onlyCraft);
/// A training screen's change to one soldier: whether it is in training, and
/// (martial training only) whether it returns to training once healed.
struct TrainingChange
{
	Soldier* soldier;
	bool training;
	bool queued;
};
/// SHARED and Separate: sends the training flags @a changes set at @a base (psi
/// lab when @a psi, else martial training) to the host (soldier_training), which
/// runs the training. Mutates nothing locally; the flags change when it lands.
void submitSoldierTraining(Game* game, Base* base, bool psi,
	const std::vector<TrainingChange>& changes);
/// One-world campaigns (SHARED and Separate): the equipment layouts an inventory
/// screen at @a base produced. @a soldiers = [{ soldierId, soldierOwner, layout,
/// personal, personalArmor }], layout/personal being serializeLayout() texts, each
/// the ABSOLUTE end state (last-write-wins). Submits soldier_layout; the host
/// validates the owner (Separate) and every machine adopts the same layouts.
void submitSoldierLayouts(Game* game, Base* base, const Json::Value& soldiers);
/// The wire form of a soldier's equipment-layout entries (EquipmentLayoutItem::save).
std::string serializeLayout(const std::vector<EquipmentLayoutItem*>& layout);
/// Rebuilds layout entries from serializeLayout() text; unknown items are skipped.
std::vector<EquipmentLayoutItem*> deserializeLayout(Game* game, const std::string& text);

// ---- Shared/replicated dogfights -----------------------------------
/// REPLICA: route a df_state frame set here (SNAP_DOGFIGHT conflation slot, a raw
/// top-level message, not the shared_apply lane). Epoch-guarded + fanned to the
/// matching render-only DogfightState windows. No-op on the host. (df_open rides
/// the shared_apply lane via registerCmd and needs no public entry point.)
void applyDogfightState(Game* game, const Json::Value& obj);
/// Replica: this globe is new and shows no dogfight yet - ask the host for the set of live
/// ones ("df_request", a raw top-level message). Host: answer with df_open.
void requestDogfightSet(Game* game);
void resendDogfightSet(Game* game);

// ---- The landing broker -------------------------------------------
// The host runs the only geoscape simulation, so ConfirmLandingState pops on the
// HOST even for a craft the CLIENT commanded.
// The broker is pure UX routing: battle authority does NOT move (the coop
// battle is a lockstep parallel sim - both machines load the same "battlehost"
// blob), only the question "do you want to land?" is re-addressed to the seat
// that gave the order. Same shape as dogfight_start: host-origin broadcast, a
// seat-gated replica applier, and a reply command the host acts on.

/// HOST: a craft commanded by @a seat (> 0) reached a landable target. Broadcast
/// shared_apply{land_prompt} so THAT seat gets the confirm dialog. @a shade is the
/// host's day/night value (the replica's clock may differ by a tick).
/// Playtest (soldier ownership parity): the soldiers THIS machine's player may see /
/// manage at @a base. Both one-world co-op campaign types expose only
/// getOwnerPlayerId() == localSeat(); a transferred Separate soldier remains visible
/// to its owner at the foreign base, not to that base's owner. Solo returns the full
/// roster. A COPY - callers must never mutate base->getSoldiers() through this view.
std::vector<Soldier*> visibleSoldiers(Game* game, Base* base);
/// True if this machine's player owns @a soldier (co-op campaign owner==localSeat;
/// solo always true).
bool ownsSoldier(Game* game, const Soldier* soldier);

/// Why this machine's player may not transfer @a craft of @a base, as the text to show, or empty. A craft takes its crew
/// along, and nobody moves another player's soldier: with one aboard the craft stays, and the text names the owners.
std::string craftTransferRefusal(Game* game, const Base* base, const Craft* craft);
/// The place in @a list of the soldier after (@a forward) or before @a place that this machine's player owns; the list
/// wraps around. Every soldier counts outside SHARED and SEPARATE.
size_t nextOwnSoldier(Game* game, const std::vector<Soldier*>& list, size_t place, bool forward);
/// coop: the base-roster index of display row @a row of visibleSoldiers(@a game, @a base);
/// @a row unchanged outside SHARED or when it is out of range.
size_t visibleRowToRosterIndex(Game* game, Base* base, size_t row);
/// Moves the soldier at @a row of @a visible (the list a roster screen shows)
/// one place up or down, or to the top / bottom with @a max, by sending the new
/// order of the soldiers it passes at @a base to the host (soldier_order).
/// False when the row cannot move that way; nothing is sent then.
bool submitSoldierMove(Game* game, Base* base, const std::vector<Soldier*>& visible,
	unsigned int row, bool up, bool max);
/// Sends a new order of the soldiers @a shown at @a base to the host (soldier_order);
/// the roster changes when it lands. Only the part of the list that changes is sent,
/// so two players can move soldiers in one list at once. Sends nothing without a change.
void submitSoldierOrder(Game* game, Base* base, const std::vector<Soldier*>& order, const std::vector<Soldier*>& shown);
/// Host: send @a text (a text node, see textKey) as a CraftErrorState "alert" that only
/// @a playerName's machine shows, in its own language (a replica of another player ignores it).
void hostPlayerNotice(Game* game, const std::string& playerName, const Json::Value& text);

/// Host: asks the other machines whether @a craft lands. @a number names this question, @a answered are the seats that
/// have said NO to it already.
void hostLandingPrompt(Game* game, Craft* craft, int seat, int shade, int number, const std::vector<int>& answered);
/// Playtest (Bug: waypoint arrival never reached clients): host broadcasts that a craft
/// reached its patrol waypoint so every replica pops the "reached destination" alert and
/// clears the now-stale destination + orphan waypoint marker (its frozen sim never would).
void hostPatrolPrompt(Game* game, Craft* craft);

/// Generic informational-alert replication (HOST -> all seats). In SHARED only the host
/// runs the geoscape sim, so every popup it raises is invisible to the frozen replicas.
/// Instead of a bespoke shared_cmd per dialog, name the dialog class plus whatever ids /
/// rule names rebuild it; the replica-side factory (alertApply) pops the real dialog.
/// Informational dialogs only - anything that also mutates the shared world needs real
/// state mirroring. @a msg doubles as the text / rule name depending on @a cls.
/// Host-authoritative alien-base discovery (HOST -> all seats). Discovering a base is a
/// shared-world mutation (setDiscovered), not just an alert, so only the host may roll for
/// it; replicas apply the host's result and pop the same dialog.
/// HOST of a SHARED or Separate campaign (else Json::nullValue), right before the daily or monthly step can remove, upgrade
/// or change an alien base - every alien base with its deployment, race and start month.
Json::Value alienBaseMark(Game* game);
/// HOST, right after that step - sends alien_bases with the bases that changed since @a mark and those that are gone;
/// no-op on a null mark.
void hostAlienBasesChanged(Game* game, const Json::Value& mark);
/// REPLICA, from GeoscapeState::think - removes the alien bases alien_bases reported gone, once no window can hold one.
void flushGoneAlienBases(Game* game);
/// HOST of a Separate campaign, after the arc scripts of a monthly pass - sends arc_research with the granted @a topics.
/// @a base = the base they were filed for, @a owner = the player whose pass it was.
void hostArcResearch(Game* game, Base* base, const std::string& owner, const std::vector<std::string>& topics);
/// HOST, right before a missile-armed UFO damages @a base - what a destroyed facility can take along: crafts, stores,
/// staff, projects, training and transfers. Json::nullValue unless this machine is the host of a SHARED or Separate campaign.
Json::Value baseDamageMark(Game* game, Base* base);
/// A missile-armed UFO bombarded @a base (facilities destroyed/replaced, base survives).
/// Only the host reaches that code and the roll is RNG-driven, so it broadcasts the
/// resulting facility layout as an absolute end-state for replicas to adopt, what else changed since
/// @a mark (null: only the layout), plus the "damaged but survived" dialog. No battle is involved in this path.
void hostBaseDamaged(Game* game, Base* base, const Ufo* ufo, const Json::Value& mark);

void hostAlienBaseFound(Game* game, AlienBase* alienBase);

void hostAlert(Game* game, const std::string& cls, const std::string& msg = "",
               Base* base = nullptr, int craftId = -1,
               const std::vector<std::string>& names = {},
               const std::vector<int>& ids = {}, bool flag = false,
               const Json::Value& rows = Json::Value(), const Json::Value& text = Json::Value(),
               const std::string& craftType = "");
/// HOST, Separate: the UFO this craft of another player followed is lost. Its owner gets the window that asks where it
/// flies now. @a lastPlace is where the UFO was last seen, with the UFO's number.
void hostAskLostUfoCraft(Game* game, const Craft* craft, const Target* lastPlace);
/// Co-op text a peer renders in ITS OWN language - a node {t: literal} (a
/// player-typed or language-neutral string) or {k: key, a: [args]} = tr(k) with each arg (a node, or an integer)
/// applied in order (vanilla's tr(...).arg(...) chain). hostAlert's @a text, when given, replaces @a msg on the replica.
/// @a craftType goes with @a craftId: craft ids count per type, so the replica needs both to find the craft.
void hostAlertText(Game* game, const std::string& cls, const Json::Value& text, Base* base = nullptr, int craftId = -1,
                   const std::string& craftType = "");
Json::Value textKey(const std::string& key, std::initializer_list<Json::Value> args = {});
Json::Value textLiteral(const std::string& text);
/// A target's name: a base or a custom name as a literal, else its default name's parts (a craft: STR_CRAFTNAME with its
/// type's key and its id; any other target: its marker key with its marker id).
Json::Value textName(Game* game, const Target* target);
/// The parts of Craft::getGeoscapeStatusString (the owner's airborne status) as a node.
Json::Value craftStatusText(Game* game, const Craft* craft);
/// Renders @a node in this machine's language ("" for anything that is not a node).
std::string textRender(Game* game, const Json::Value& node);
/// HOST, before a GeoscapeEventState is built - a snapshot of every world part its eventLogic
/// may touch (hq transfers / crafts, stores, craft items, research, diary, score, region activity, id counters).
/// Json::nullValue unless this machine is the host of a campaign with one research list (SHARED, or PvP on one world)
/// and has a base.
Json::Value eventMark(Game* game);
/// HOST, right after @a eventState (the window of @a rule) was built from @a mark - diffs the
/// world against the mark and sends the host-origin `geo_event` command: the exact result (absolute) plus the
/// window's picks as ids, never rendered text. No-op on a null mark or a state that is not a GeoscapeEventState.
void hostGeoEvent(Game* game, const RuleEvent& rule, const Json::Value& mark, State* eventState);
/// HOST, in the arc loop when vanilla grants an arc topic - remembers the Ufopaedia article vanilla opens for it (the
/// lookup, else the topic) for the next research_grant, and whose it is (@a players, none named: everybody's). No-op
/// unless this machine is the SHARED host, the host of a PvP campaign on one world where the host plays the aliens, or
/// any host in the campaign's first month.
void noteGrantArticle(Game* game, const RuleResearch* research, const std::vector<std::string>& players);
/// HOST, after a research grant outside the lab (mission-site despawn, arc scripts, in PvP a geoscape event) that started at @a mark (eventMark):
/// sends research_grant (research, diary, statuses, popped, lab lists, id counters, noted articles; score if @a withScore). No-op on a null mark or no change.
/// SHARED and PvP on one world. Where the host plays the aliens the noted articles are the X-COM player's: they go along
/// once it holds the host's world (at once, else sendHeldArticles). The same wait holds for everybody's articles of
/// the campaign's first day: the first world carries its research, but no window.
void hostResearchGrant(Game* game, const Json::Value& mark, const char* source, bool withScore);
/// HOST, when a client's load of a streamed world closes: sends the arc articles that wait until everybody holds the
/// world, each to its own players. No-op when none waits.
void sendHeldArticles(Game* game);
/// REPLICA - shows the event windows that arrived while this machine was off the geoscape (or on its
/// debriefing); called from GeoscapeState::init. No-op on the host and when nothing is queued.
void flushEventWindows(Game* game, GeoscapeState* gs);
/// REPLICA, read-only - how many craft_lost results wait for the geoscape (flushLostCrafts).
int pendingLostCrafts();
/// REPLICA, read-only - how many geo_event windows wait in the queue (geo_event_probe pendingWindows).
int pendingEventWindows();
/// drops every queued event window; called from the session teardown (CoopSession::resetSession), so
/// a window queued in one session can never show in a later game.
void clearEventWindows();
/// Host broadcasts that a craft's landing decision is resolved, so the brokered
/// ConfirmLandingState of every player who has not answered closes itself.
void broadcastLandClose(Game* game, Craft* craft);

/// This player answered the brokered landing dialog. Reports the
/// decision to the host (shared_cmd{land_reply}); the host owns the consequence.
/// @a yes = land; otherwise @a patrol picks "patrol here" over "return to base".
void submitLandReply(Game* game, Craft* craft, bool yes, bool patrol);

// ---- Detect + repair: world checksum ---------------------------------
// The host stamps a lightweight world checksum onto the periodic geoscape `time`
// heartbeat; the replica compares it against its own world. Fields: funds (exact
// value) + base / discovered-tech / total-item / soldier / transfer / production
// counts (wider than the original funds+bases+research triple so store, roster,
// transfer and production drift can no longer hide). All are cheap O(bases)
// aggregates, identical host/replica by construction.
// Detection used to be log-only; a mismatch now triggers an AUTOMATIC repair:
// the replica asks for a fresh world (shared_resync_request), the host re-streams
// the authoritative world down the bootstrap lane AND releases the client's
// resume hold, and the replica adopts it whole behind the existing wait dialog.
//
// Throttled: at most one auto-resync per RESYNC_COOLDOWN_MINUTES of GAME time. A
// second mismatch inside that window means the repair did not take, so the replica
// stops trying, logs everything and tells the player to save/reload.
void attachWorldChecksum(Game* game, Json::Value& msg);
void verifyWorldChecksum(Game* game, const Json::Value& msg);

/// Game-minute cooldown between automatic resyncs (see verifyWorldChecksum).
extern const int RESYNC_COOLDOWN_MINUTES;
/// Wall-clock ms a checksum mismatch must SURVIVE before it counts as a desync.
/// The checksum and the shared_apply that moves it are separate packets, so an
/// in-flight mutation is briefly visible here as a skew that heals itself.
extern const int RESYNC_DEBOUNCE_MS;

/// REPLICA: ask the host for a fresh authoritative world. @a why is logged.
/// @a force bypasses the throttle + the in-flight guard (the harness/debug hook).
/// Returns false if the request was throttled or this machine is not a replica.
bool requestResync(Game* game, const std::string& why, bool force = false);

/// A streamed SHARED world was adopted (LoadGameState): clear the in-flight resync
/// guard so a later drift can be repaired again. For a restream's world, drop the
/// results queued before its mark and release the ones held after it.
void notifyWorldAdopted();
/// CLIENT - hold update()'s shared_apply drain (step 2) from a streamed
/// world's arrival (MAP_RESULT_LOAD_PROGRESS) until notifyWorldAdopted() clears it, so no apply lands on the world
/// about to be discarded.
void setApplyHold(bool on);
bool applyHoldOn(); // read-only, TestServer shared_stats.applyHold

/// REPLICA: a chunk of a world stream arrived (connectionTCP map_result_data). The
/// in-flight resync guard and the result hold are real time since the request, the
/// restream mark or the last chunk, so a large world that streams for many seconds
/// keeps them.
void noteWorldStreamProgress();

/// REPLICA: its battle's result arrived, so the host's post-battle world is on its way. Until that world is adopted,
/// verifyWorldChecksum does not compare this machine's world, which is still the one from before the result. The wait
/// ends by itself when the stream shows no progress, so the check still repairs a world that never came.
void awaitPostBattleWorld();

/// HOST: send the restream mark right after a resync restream (connectionTCP::sharedResyncStream) or a Separate
/// campaign's post-battle world push took its snapshot. It rides the same message order as the
/// host's results, so the replica can tell which results the snapshot holds.
void sendRestreamMark(Game* game, int seat = -1);

/// REPLICA: called first for every received message (connectionTCP::onTCPMessage).
/// Between a restream mark and the adoption of that world, a host world result
/// (shared_apply, separate_apply, separate_geoscape_event,
/// separate_mission_research) is held and returns true; it is re-dispatched once,
/// to the adopted world, on the next update. Results from before the mark are in
/// the snapshot: notifyWorldAdopted drops any still queued.
bool holdResultDuringRestream(const std::string& state, const Json::Value& obj);

/// The connection is gone: drop any held results and pending marks (the next
/// join streams a fresh world).
void resetRestreamHold();

/// Harness/diagnostics: auto-resync bookkeeping on this machine.
struct ResyncStats
{
	uint64_t mismatches;  // checksum mismatches observed (replica)
	uint64_t requests;    // shared_resync_request sent (replica) / served (host)
	bool pending;         // a resync is in flight, until adoption or timeout (replica)
	bool gaveUp;          // throttled out: the "save and reload" popup was shown
	int64_t lastGameMin;  // game-minute stamp of the last auto-resync, -1 = never
	int heldResults;      // host results waiting for a streamed world's adoption (replica)
};
ResyncStats resyncStats();
void resetResyncStats();

/// Harness / diagnostics: monotonic counters for the protocol traffic this
/// process has processed, plus the most recent shared_fail reason surfaced here.
struct Stats
{
	uint64_t cmd;     // shared_cmd validated by this host
	uint64_t ok;      // shared_ok received (initiator) or sent (host)
	uint64_t fail;    // shared_fail surfaced (initiator) or sent (host)
	uint64_t apply;   // shared_apply applied by this replica / host
	uint64_t unknown; // shared_cmd with an unregistered cmd string
};
Stats stats();
std::string lastFailReason();
/// The number of the last order this machine gave (every machine counts its own from 1). Read-only.
int lastOrderNumber();
void resetStats();
/// the replica's queued shared_apply count (update() step 2's queue). Read-only.
int applyQueueDepth();
/// HOST, read-only: how many arc articles wait until everybody holds the world (sendHeldArticles).
int heldArticleCount();

/**
 * The battle hash buckets (BattleHashSet / battleHashBucketValue /
 * computeBattleHashes + the sweep / saveBlob-hash-tree bodies in the .cpp) -
 * DEFINITIONS ONLY: no ring / compare / side-gate / promotion-table /
 * boundary-persistence machinery (the host never compares; the CLIENT hashes
 * post-apply and compares - there is no host-side ring to compare against).
 *
 * unitsStats is ONE bucket (combat and regen stats together), which also
 * gains motionPoints (OFF the saveBlob exclusion list), and `synced` covers
 * the remaining delta fields. saveBlob is its OWN function
 * (computeSaveBlobHash) - a whole-battle-document hash, not a BattleHashSet
 * member.
 */
struct BattleHashSet
{
	std::uint64_t terrain;    ///< per tile: the four TilePart map-data ids + explosive
	std::uint64_t fire;       ///< per tile: turns of fire remaining
	std::uint64_t smoke;      ///< per tile: turns of smoke remaining
	std::uint64_t items;      ///< id, type, owner, slot, tile pos, fuse, ammoQty
	std::uint64_t unitsCore;  ///< id, faction, liveness, position
	std::uint64_t unitsStats; ///< tu, energy, health, stun, morale, mana, fire,
	                          ///< kneeling, mcId, wounds, motionPoints
	std::uint64_t itemIdCtr;  ///< SavedBattleGame::getCurrentItemId()
	/// Every delta field no
	/// other bucket covers - unit onTile, dir, turretDir, raw status, floating,
	/// armor, surrender flags, moraleRestored, spawn fields, reaction hands,
	/// tags; tile doorBits; node type; item previousOwner, unit link, ammo
	/// links, fuseEnabled, medikit, droppedOnAlienTurn, xcomProperty, tags;
	/// battle objectivesDestroyed, moduleMap, bughuntMode, turn, side, tags.
	std::uint64_t synced;
	/// Unit sight, which the host alone computes in a co-op battle: per unit its
	/// id, the `visible` flag, the ids of the units it sees and of the units it
	/// spotted this turn, both lists in the unit's own order (the second player
	/// copies the host's order).
	std::uint64_t sight;
};

/// How many buckets a BattleHashSet holds.
const int BATTLE_HASH_BUCKETS = 9;
/// Wire/introspection name of bucket @a i (0..BATTLE_HASH_BUCKETS-1) - the
/// same strings as the field names (terrain/fire/smoke/items/unitsCore/unitsStats/
/// itemIdCtr/synced/sight), used verbatim as the `h` JSON
/// object's keys.
const char* battleHashBucketName(int i);
/// Value of bucket @a i.
std::uint64_t battleHashBucketValue(const BattleHashSet& h, int i);

/// ONE sweep of @a battle filling every bucket. Returns false (and zeroes
/// @a out) when @a battle is null.
bool computeBattleHashes(SavedBattleGame* battle, BattleHashSet& out);

/// The canonical, exclusion-stripped
/// whole-battle-document hash (the saveBlob bucket/field). Serializes
/// @a battle exactly as a save would (SavedBattleGame::save, in memory,
/// never disk), re-parses the emitted YAML and FNV-1a hashes the node tree
/// with a short exclusion list applied by node path (legacy kills/exp*/
/// tempUnitStatistics, the per-unit FOV fields visible/turnsSinceSpotted*,
/// and 23 more excluded fields). The per-tile FOW "discovered" bits inside the
/// packed binTiles blob are NOT excluded: revealed tiles are host-authored,
/// wire-synced game state (CoopReveal.h), so this hash VERIFIES them. Returns false
/// (and zeroes @a out) when @a battle is null. When
/// @a yamlOut is given it receives the emitted battle document the hash was
/// taken over (the desync diagnostics' text; unchanged hash).
bool computeSaveBlobHash(SavedBattleGame* battle, std::uint64_t& out, std::string* yamlOut = nullptr);

/// coop: the SHARED pre-battle equip end's soldier gear
/// records. HOST: one {id, layout, personal, personalArmor} per battle soldier (the vanilla-YAML soldier record without its name).
/// CLIENT: adopts each into the soldier of its battle unit with that id and returns the count. Both called from connectionTCP.cpp.
Json::Value equipEndGearRecords(SavedBattleGame* save);
int equipEndGearAdopt(Game* game, SavedBattleGame* save, const Json::Value& records);

/// Logs the running game's report header (build, mods, options) and session (co-op role, mode, top
/// screen, battle mission and turn) as one line each, whenever either changed since the last call.
/// A crash report, written on the next launch, reads the crashed session's last lines from its
/// log. Called on every screen push and pop (Game). Never throws.
void noteReportContext(Game* game);

/// Minimal desync diagnostic bundle - a zip with
/// desync-info.json (the header every report shares: schema, report, generated,
/// build, active mods, option values and session, read from the running game; plus a
/// `desync` object: bucket/expect/got/seq/kind/role) and a best-effort tail of
/// openxcom.log, home folders and IP addresses scrubbed from every text member, written to
/// <user folder>/desync-reports/desync-<timestamp>.zip. Small by design: this
/// writer holds no GitHub-issue-prefill UI, crash-marker handling or forced-save
/// capture. Best-effort:
/// never throws, returns an empty string on any failure (a full disk, a
/// read-only user folder) rather than compounding the desync with a second
/// failure. A non-empty @a saveBlobYaml (the reporting
/// machine's own battle document, on a `saveBlob` mismatch) is added to the
/// zip as saveBlob-client.yaml.
/// coop: @a role ("client" | "host") names the machine in desync-info.json and the document member
/// (`saveBlob-<role>.yaml`); a non-empty @a peerBundlePath (the host's copy of the second player's report path) rides
/// desync-info.json as `desync.peerBundlePath`. The defaults keep the second player's existing call unchanged.
/// coop: a non-empty @a reportId (the desync's id, the same in both players' reports) rides desync-info.json as
/// `desync.reportId`. @a seat is the player whose copy was wrong (`desync.seat`, -1 = not known).
std::string writeDesyncBundle(const std::string& bucket, const std::string& expect,
	const std::string& got, std::uint32_t seq, const std::string& kind,
	const std::string* saveBlobYaml = nullptr, const char* role = "client", const std::string& peerBundlePath = std::string(),
	const std::string& reportId = std::string(), int seat = -1);

/// coop: this machine's report of a campaign desync (issue #253): writes <user folder>/desync-reports/
/// campaign-desync-<timestamp>.zip (desync-info.json with the battle report's header plus `desync.kind` "campaign",
/// @a role, @a reportId and @a checksums; the log tail; this machine's campaign save as campaign-<role>.sav) and hands
/// it to CoopReport: pending until the host's world is adopted (@a now < 0), raised at once as not repaired (0), or
/// settled as repaired and raised once the geoscape is on top (> 0). On the host @a seat is the player whose world
/// differed, the window names this player. False when no zip was written.
bool reportWorldDesync(Game* game, const Json::Value& checksums, const char* role, const std::string& reportId, int now,
	int seat = -1);

/// coop: a screen's class name without its namespace ("GeoscapeState"), as reports name screens; empty for null.
std::string reportScreenName(const State* state);

/// coop: one screenshot of a bug report or feature request.
struct FeedbackShot
{
	std::string screen; ///< the screen it shows
	std::string taken;  ///< when it was taken, "YYYY-MM-DD HH:MM:SS" local time
	std::string png;    ///< the PNG file's bytes
};

/// coop: the bundle of a bug report (@a kind "bug") or feature request ("feature"): a zip of feedback-info.json
/// (the header every report shares, with `report` = @a kind and `session.screen` = @a screen, plus a `feedback`
/// object listing each screenshot by the name the report's post gives it, screen-NN.png, with its screen and time),
/// description.txt (the kind, @a contact, @a description and the screenshot list, as typed: not scrubbed) and the
/// scrubbed openxcom.log tail. The screenshots themselves are not in the zip: the report sends them as images beside
/// it. Returns the zip's bytes, empty on failure. Also writes it to
/// <user folder>/feedback-reports/<kind>-<timestamp>.zip and deletes that kind's older zips there (best-effort: a
/// failed write still returns the bytes). Never throws.
std::string writeFeedbackBundle(const char* kind, const std::string& description, const std::string& contact,
	const std::vector<FeedbackShot>& shots, const std::string& screen);

/// writes @a text as <user folder>/desync-reports/
/// desync-<timestamp>-<suffix> (the host's own `saveBlob` document for a
/// peer's `saveBlob` desync report). Best-effort like writeDesyncBundle():
/// never throws, returns the path or an empty string.
std::string writeDesyncText(const std::string& suffix, const std::string& text);

/// coop: next-launch crash reporter. The dying process only writes a
/// marker (CrossPlatform::crashDump drops crash-pending.json next to the dump);
/// these run at the NEXT launch, from the main-menu altitude. All best-effort: a
/// broken reporter must never block startup, so every failure logs and continues.
/// Reuses the desync report's bundle plumbing (miniz heap zip writer, log tail reader).
///
/// Reads <user folder>/crash-pending.json and, if it names a dump + log that both
/// still exist, writes the crash report zip and hands it to CoopReport::raise (the
/// report window, an upload or a corner notice, by the player's setting; issue #253).
/// A missing, corrupt, or stale marker (its files gone) is deleted and ignored. Never throws.
void maybeReportPreviousCrash(Game* game);
/// Re-reads + validates the marker at @a markerPath, zips the dump, the openxcom.log
/// tail and a system-info json into <user folder>/crash-reports/crash-<ts>.zip (in a run that survived an error before
/// the one that ended it, that error's dump and log too, as first-error.dmp and first-error-log.txt),
/// deletes the marker, and raises the report. Returns false and KEEPS the marker on any failure.
bool bundleCrashReportFromMarker(Game* game, const std::string& markerPath);
/// Deletes the marker so this crash is never raised again.
void deleteCrashMarkerFile(const std::string& markerPath);
/// Dual-source discovery: the crashed process already writes
/// crash_<ts>_<seq>.{dmp,log} to <exe>/crashlogs (issue #124 VEH, the robust
/// catch-all crashDump misses). maybeReportPreviousCrash also scans that dir for
/// an unseen entry (per-user crash-seen.json ledger dedups) and bundles it with this.
/// The two pairs of a run with two errors go into one report, as above.
bool bundleCrashReportFromCrashlog(Game* game, const std::string& dmpPath, const std::string& logPath);
/// Records a crashlog's .dmp basename in the seen ledger.
void markCrashlogSeenPath(const std::string& dmpPath);
/// Called once at startup, before the new session's log replaces openxcom.log (Options::init).
/// When a crash is waiting to be reported, moves openxcom.log (the crashed session's own log, on
/// the first launch after the crash) to <user folder>/crash-session-<dump name>.log, where the
/// crash report reads it, and deletes any other kept log. Never throws.
void keepCrashedSessionLog();

} // namespace SharedEcon

} // namespace OpenXcom
