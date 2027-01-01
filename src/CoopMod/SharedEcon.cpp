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

#include "SharedEcon.h"
#include "CoopNames.h"
#include "SeparateEcon.h"
#include "CoopSharedStart.h"
#include "CoopSide.h"
#include "CoopPlayerText.h"
#include "GiftNoticeState.h"
#include "../Mod/RuleVideo.h"
#include "../Menu/CutsceneState.h"

#include <algorithm>
#include <atomic>
#include <cctype>
#include <typeinfo>
#if defined(__GNUC__)
#include <cxxabi.h>
#endif
#include <chrono>
#include <cstdio>
#include <cstring>
#include <ctime>
#include <deque>
#include <fstream>
#include <map>
#include <mutex>
#include <set>
#include <unordered_map>
#include <utility>
#include <vector>

#include "../Engine/Game.h"
#include "../Engine/Language.h"
#include "../Engine/LocalizedText.h"
#include "../Engine/Logger.h"
#include "../Engine/Options.h"
#include "../Engine/Screen.h"
#include "../Engine/RNG.h"
#include "../Engine/State.h"
#include "../Engine/Yaml.h"
#include "../Mod/Mod.h"
#include "../Mod/RuleItem.h"
#include "../Mod/RuleCraft.h"
#include "../Mod/RuleSoldier.h"
#include "../Mod/RuleResearch.h"
#include "../Mod/RuleManufacture.h"
#include "../Mod/Unit.h"
#include "../Mod/Armor.h"
#include "../Mod/RuleBaseFacility.h"
#include "../Mod/RuleRegion.h"
#include "../Mod/RuleInterface.h"
#include "../Savegame/SavedGame.h"
#include "../Savegame/GameTime.h"
#include "../Savegame/Base.h"
#include "../Savegame/BaseFacility.h"
#include "../Savegame/Region.h"
#include "../Savegame/SoldierDiary.h"
#include "../Savegame/Craft.h"
#include "../Savegame/ItemContainer.h"
#include "../Savegame/Transfer.h"
#include "../Savegame/Soldier.h"
#include "../Savegame/RankCount.h" // the manual promotion openings rule
#include "../Savegame/ResearchProject.h"
#include "../Savegame/Production.h"
#include "../Savegame/Ufo.h"
#include "../Savegame/MissionSite.h"
#include "../Savegame/AlienBase.h"
#include "../Savegame/Waypoint.h"
#include "../Savegame/Target.h"
#include "../Savegame/AlienMission.h"
#include "../Savegame/CraftWeapon.h"
#include "../Savegame/Vehicle.h"       // the forced storage sale's craft cleanup
#include "../Engine/Collections.h"     // vanilla's vehicle deleteIf
#include <climits>                     // INT_MAX
#include <cstdlib>                     // std::atoi (selection row keys)
#include "../Savegame/Country.h"
#include "../Savegame/WeightedOptions.h"
#include "../Savegame/SavedBattleGame.h"
#include "../Savegame/EquipmentLayoutItem.h"
#include "../Engine/Collections.h"
#include "../Savegame/BattleItem.h"
#include "../Savegame/BattleUnit.h"
// The sync-check sweep reads tiles (terrain/fire/smoke), inventory slot
// ids and the TilePart enum directly.
#include "../Savegame/Tile.h"
#include "../Mod/MapData.h"
#include "../Mod/RuleInventory.h"
#include "../Battlescape/BattlescapeGame.h"
#include "../Battlescape/BattlescapeState.h"
#include "../Mod/RuleUfo.h"
#include "../Mod/RuleCraftWeapon.h"
#include "../Mod/RuleCountry.h"
#include "../Mod/RuleAlienMission.h"
#include "../Mod/AlienRace.h"

// The battle hash region needs the four
// battle serializers plus RuleInventory (item slot-type check) and the
// diagnostic-bundle helpers (CrossPlatform file I/O, miniz zip writer -
// already a project dependency via Engine/FileMap.cpp, no new library).
#include "../Savegame/BattleUnit.h"
#include "../Savegame/BattleItem.h"
#include "../Savegame/Tile.h"
#include "../Savegame/SavedBattleGame.h"
#include "../Savegame/Node.h" // the `synced` bucket's node types
#include "../Mod/RuleInventory.h"
#include "../Engine/CrossPlatform.h"
#include "../../libs/miniz/miniz.h"

#include <cmath>
#include "../Basescape/BaseView.h"
#include "../Basescape/SellState.h"
#include "../Basescape/CraftWeaponsState.h" // issue #121: shared craft-weapon capacity gate
#include "../Basescape/SoldierTransformationState.h" // soldier_transform runs vanilla's transformation
#include "../Mod/RuleSoldierTransformation.h"
#include "../Geoscape/GeoscapeState.h"
#include "../Geoscape/DogfightState.h" // the replica's lost-craft guard
#include "../Geoscape/ConfirmLandingState.h"
#include "../Geoscape/Globe.h"
#include "../Geoscape/ResearchCompleteState.h"
#include "../Geoscape/ProductionCompleteState.h"
// Generic SHARED alert replication (see alertApply): every informational geoscape popup
// the host-only sim raises has to be rebuilt on the replica from ids / rule names.
#include "../Geoscape/GeoscapeCraftState.h"
#include "../Geoscape/UfoLostState.h"
#include "../Geoscape/LowFuelState.h"
#include "../Geoscape/CraftErrorState.h"
#include "../Geoscape/DogfightErrorState.h"
#include "../Geoscape/ItemsArrivingState.h"
#include "../Geoscape/ResearchRequiredState.h"
#include "../Geoscape/NewPossibleResearchState.h"
#include "../Geoscape/NewPossibleManufactureState.h"
#include "../Geoscape/NewPossiblePurchaseState.h"
#include "../Geoscape/NewPossibleCraftState.h"
#include "../Geoscape/NewPossibleFacilityState.h"
#include "../Geoscape/TrainingFinishedState.h"
#include "../Geoscape/GeoscapeEventState.h"
#include "../Ufopaedia/Ufopaedia.h" // the replica opens the arc's article
#include "../Battlescape/DebriefingState.h" // geo_event windows wait out the debriefing
#include "../Savegame/ResearchDiary.h"       // geo_event diary entries
#include "../Geoscape/AlienBaseState.h"
#include "../Geoscape/BaseDestroyedState.h"
#include "../Geoscape/MonthlyReportState.h"
#include "../Savegame/AlienBase.h"
#include "../Mod/RuleEvent.h"
#include "../Mod/AlienDeployment.h"
#include "../Savegame/GeoscapeEvent.h"
#include "../Menu/ErrorMessageState.h"
#include "../Basescape/SellState.h"     // the SelectionBinder is a friend of the screen
#include "../Basescape/PurchaseState.h" // ... and of the Purchase/Hire screen
#include "../Battlescape/CannotReequipState.h" // the reequip decrement rides the apply
#include <iomanip>                      // Purchase's space-used text, as the screen formats it
#include <sstream>
#include "../Interface/Text.h"          // the binder's totals redraw
#include "../Interface/TextButton.h"
#include "../Engine/Unicode.h"
#include "../Basescape/TransferItemsState.h"          // the binder on Transfer and
#include "../Basescape/ManageAlienContainmentState.h" // Alien Containment (a friend of each screen)
#include "../Interface/TextList.h"                    // the highlight and the one-row-shorter list
#include "../Engine/Font.h"
#include "../Savegame/EquipmentLayoutItem.h"          // the soldiers' gear as transfer item rows
#include "../Savegame/Vehicle.h"
#include "../Battlescape/CannotReequipState.h"

#include "CrewOrder.h"
#include "connectionTCP.h"
#include "CoopNet.h"
#include "CoopPlayers.h"
#include "CoopState.h"
#include "CoopReport.h"
#include "CoopNames.h"
#include "CoopDelta.h" // the battleEnd record's fenceDeferredPasses
#include "../version.h" // coop: the crash report's build fields
#include "CoopBattleSale.h"

namespace OpenXcom
{
// coop: the close of the geoscape windows that hold an object about to be deleted (coopCloseMirrorHolders,
// connectionTCP.cpp); SharedEcon's baseDestroyedApply calls it before it deletes a base and its crafts.
bool coopCloseMirrorHolders(Game* game, const std::vector<Target*>& doomed);

namespace SharedEcon
{

namespace {

// ---- Command registry --------------------------------------------------------
struct Handler { CmdValidator validate; CmdApplier apply; };
std::unordered_map<std::string, Handler>& registry()
{
	static std::unordered_map<std::string, Handler> r;
	return r;
}
bool g_inited = false;

// ---- Deferred main-thread work (mirrors the waitedTrades idiom) --------------
// A command queued for host-side validate+apply+broadcast. `remote` = received
// from a client over the wire (reply with shared_ok/shared_fail); !remote = the
// host's own UI (surface a failure locally, no wire reply).
struct PendingCmd
{
	std::string cmd;
	int seq = 0;
	int seat = 0;
	int baseId = -1;
	int baseKey = 0; // the base's coop id when the sender queued it (resolveBaseRef)
	int hour = 0;    // host-origin: g_transferHour when it was queued
	Json::Value payload;
	bool remote = false;
	bool separateProtocol = false;
};

std::mutex g_mx;                     // guards the four queues below
std::deque<PendingCmd>  g_cmdQ;      // host:      to validate+apply+broadcast
std::deque<Json::Value> g_applyQ;    // replica:   shared_apply to apply
std::deque<std::pair<std::string, int>> g_failQ; // initiator: shared_fail {reason, seq} to surface (seq: the awaited confirm's)
std::map<int, std::string> g_repairQ; // host:     who asked for a fresh world (seat -> that player's desync id, "" = none)
bool g_applyHold = false;            // replica:   g_applyQ held until a streamed world's adoption
/// An arc script's Ufopaedia article, and the players who get it (none named: everybody).
struct ArcArticle { std::string article; std::vector<std::string> players; };
std::vector<ArcArticle> g_heldArticles; // host: arc articles that wait until the other players hold this world
State* g_baseLossNotice = nullptr;   // replica: the base-loss notice last shown (compared with the screens, never used)
std::string g_endingAfterNotice;     // replica: the ending cutscene that waits for that notice to close

GeoscapeState* findGeoState(Game* game);

// Is that notice on the screen stack, or queued on the geoscape behind the attack alert?
bool baseLossNoticeOpen(Game* game)
{
	if (!g_baseLossNotice) return false;
	const std::list<State*>& states = game->getStates();
	if (std::find(states.begin(), states.end(), g_baseLossNotice) != states.end()) return true;
	const GeoscapeState* gs = findGeoState(game);
	return gs && std::find(gs->coopQueuedPopups().begin(), gs->coopQueuedPopups().end(), g_baseLossNotice)
		!= gs->coopQueuedPopups().end();
}

// Host: the hour (GameTime::getTotalHours) its transfers' hours are counted down to (hostTransfersCounted).
int g_transferHour = 0;

// Per-machine monotonic command sequence stamp (protocol `seq`).
std::atomic<int> g_seqCounter{0};

// ---- Diagnostics (harness-observable) ----------------------------------------
std::atomic<uint64_t> g_cmdN{0};     // shared_cmd this host validated
std::atomic<uint64_t> g_okN{0};      // shared_ok sent (host) / received (client)
std::atomic<uint64_t> g_failN{0};    // shared_fail surfaced (initiator) / sent (host)
std::atomic<uint64_t> g_applyN{0};   // shared_apply applied by this machine
std::atomic<uint64_t> g_unknownN{0}; // shared_cmd naming an unregistered cmd
std::mutex g_failMx;
std::string g_lastFail;

// ---- Desync repair bookkeeping --------------------------------------
std::atomic<uint64_t> g_mismatchN{0};  // checksum mismatches seen (replica)
std::atomic<uint64_t> g_resyncReqN{0}; // resyncs asked for (replica) / served (host)
bool g_resyncPending = false;          // replica: a world restream is in flight
bool g_resyncGaveUp = false;           // replica: throttled out, popup already shown
std::string g_worldReportId;           // replica: the open campaign desync's id (its report is written and pending)
std::map<int, std::string> g_servedReportIds; // host: seat -> the desync id the host last wrote its own report for
int64_t g_lastResyncGameMin = -1;      // replica: game-minute stamp of the last resync
// Replica: wall-clock ms of the last sign that a world stream is coming - the
// resync request, a restream mark or a stream chunk. The in-flight guard and the
// result hold live while this is recent (RESYNC_PENDING_TIMEOUT_MS), however fast
// the game clock runs.
int64_t g_streamProgressMs = -1;
bool g_postBattleWorldAwaited = false; // replica: its battle is over and the host's post-battle world is not adopted yet
// Replica: host results held while a resync restream is in flight. Right after it
// snapshots its world for a restream, the host sends a restream mark in the same
// message order as its results: every result before the mark is in that snapshot,
// every result after it is not. Results after the mark wait here until that world
// is adopted, then apply once, to it (holdResultDuringRestream). Main thread only.
int g_restreamMarks = 0;    // marks whose world is not adopted yet
bool g_releaseHeld = false; // adopted: re-dispatch g_heldResults on the next update
std::deque<std::pair<std::string, Json::Value>> g_heldResults;
// The checksum rides the geoscape `time` heartbeat, about ten per second. Log a
// mismatch ONCE per episode, not once per heartbeat.
bool g_mismatchLogged = false;
int g_scoresNumber = -1;    // the number of the last month_scores: host, the one it sent; replica, the one it applied (-1: none to its world)
int64_t g_scoresSent = 0;   // host: chkScores right after it sent that one
Json::Value g_scoresHeld;   // replica: month_scores of a month it has not rolled yet
int g_reportClosed = -1;    // host: the month whose report its player closed last
std::map<int, std::pair<int, int>> g_ufoCountsHeld; // replica: soldier id -> UFOs shot down and their damage (monthReportClosed)
// Wall-clock ms at which the CURRENT mismatch streak started, -1 = in agreement.
// See the debounce in verifyWorldChecksum.
int64_t g_mismatchSinceMs = -1;
int64_t g_mismatchHeardMs = -1; // when the last mismatching heartbeat of the streak came

// The streak belongs to one world of one session. Without this, a session that ends (or a world that is replaced)
// before the next heartbeat leaves its start time behind, and a later first mismatch counts as an old one at once.
void endMismatchStreak()
{
	g_mismatchSinceMs = -1;
	g_mismatchLogged = false;
}

void dropMonthScores()
{
	g_scoresNumber = -1;
	g_scoresHeld = Json::Value();
}

bool isHost() { return connectionTCP::getHost(); }

// baseId: of coop_base_id and the index into _bases, we use the
// INDEX into SavedGame::getBases(). The SHARED world is a byte-faithful streamed
// replica, so host and every replica hold the same base list in the same order.
// Base add/remove and base_move also ride shared_apply, keeping the
// ordering in lock-step. A command still in flight across a base_move would
// name the wrong base by index alone, so each reference also carries the
// base's _coop_base_id (resolveBaseRef below).
Base* resolveBase(Game* game, int baseId)
{
	if (!game || !game->getSavedGame()) return nullptr;
	auto* bases = game->getSavedGame()->getBases();
	if (baseId < 0 || baseId >= (int)bases->size()) return nullptr;
	return (*bases)[baseId];
}

// A player may move a base in the list (base_move) while a command that names
// a base by its index is still on its way, so every base reference also
// carries that base's _coop_base_id (the host mints it and the world stream and
// base_new carry it, so both machines hold the same id). The index wins while it
// still names the keyed base; otherwise the key finds the base. A key shared by
// two bases resolves to nothing rather than to a guess. A key that no base holds
// falls back to the index (an id that differs between the machines, the old
// behaviour). Key 0 = the sender gave none.
int baseKeyAt(Game* game, int baseId)
{
	Base* base = resolveBase(game, baseId);
	return base ? base->_coop_base_id : 0;
}

Base* resolveBaseRef(Game* game, int baseId, int baseKey)
{
	Base* atIndex = resolveBase(game, baseId);
	if (baseKey == 0 || !game || !game->getSavedGame()
		|| (atIndex && atIndex->_coop_base_id == baseKey)) return atIndex;
	Base* found = nullptr;
	for (Base* base : *game->getSavedGame()->getBases())
	{
		if (base->_coop_base_id != baseKey) continue;
		if (found) return nullptr;
		found = base;
	}
	return found ? found : atIndex;
}

// Base indexes inside a payload (a transfer's destination, a craft's target
// base, a dogfight command's craft base) get the same key, under "<field>Key".
const char* const kPayloadBaseFields[] = { "toBaseId", "tBaseId", "baseId" };

void keyPayloadBaseRefs(Game* game, Json::Value& payload)
{
	if (!payload.isObject()) return;
	for (const char* field : kPayloadBaseFields)
		if (payload.isMember(field))
			payload[std::string(field) + "Key"] = baseKeyAt(game, payload[field].asInt());
}

// Rewrites each keyed payload index to the base's index in THIS machine's list
// and re-keys it, so the appliers keep resolving plain indexes.
void resolvePayloadBaseRefs(Game* game, Json::Value& payload)
{
	if (!payload.isObject()) return;
	for (const char* field : kPayloadBaseFields)
	{
		const std::string key = std::string(field) + "Key";
		if (!payload.isMember(field) || !payload.isMember(key)) continue;
		Base* base = resolveBaseRef(game, payload[field].asInt(), payload[key].asInt());
		payload[field] = base ? baseIndex(game, base) : -1;
		payload[key] = base ? base->_coop_base_id : 0;
	}
}

void setLastFail(const std::string& reason)
{
	std::lock_guard<std::mutex> lk(g_failMx);
	g_lastFail = reason;
}

// ---- the initiator's awaited confirms, by screen key ----------
// A screen opened through the real UI registers its submitted seq (keepAfterSubmit); the answer is recorded here -
// shared_ok on receipt, shared_fail when update() surfaces it, the host's own command at its apply / rejection - and
// the screen's think() takes it. A seq nobody awaits (a harness test command, a forced screen, a cancelled one) is ignored.
std::mutex g_resMx;
std::map<int, std::string> g_awaitBySeq;  // awaited seq -> screen key
std::map<std::string, int> g_awaitByKey;  // screen key -> awaited seq
std::map<std::string, int> g_resultByKey; // screen key -> 1 ok / -1 failed, until taken

// ---- the shared selection store, by screen key ----------------------
// The host's entry is the truth; a replica's is a mirror written only by the sel_* broadcasts and the confirm appliers
// (selConsume). Main thread only. Row keys: i:<itemType>, s:<soldierId>, c:<craftId>:<craftType>, sci, eng.
// A row has one amount for everybody, and one record per seat of who changed it: edits[row][seat] = that seat's latest
// edit number. The records start again when a row leaves 0. editors is the last seat that touched the row (it owns the
// hires); a list's pre-filled rows have an editor and no record.
struct SharedSel
{
	std::map<std::string, int> rows, editors;
	std::map<std::string, std::map<int, int>> edits;
	uint32_t rev = 0;
	std::set<int> viewers;
	struct Consumed { uint32_t rev; uint64_t hash; std::map<std::string, int> rows; };
	std::deque<Consumed> consumed; // host: the latest applied confirms: the list's rev, the applied rows' hash, the list's rows
};
const size_t SEL_CONSUMED_KEPT = 8;
std::map<std::string, SharedSel> g_sel;
// This machine's bookkeeping beside the store (never on the wire), per key: per row the highest eseq of its own edits
// seen in the list (a consume clears the list's edits, not this) and how many of its sel_open were answered.
struct SelLocal { std::map<std::string, int> ownSeen; int openEchoes = 0; };
std::map<std::string, SelLocal> g_selLocal;
std::map<std::string, std::pair<bool, int>> g_selCarry; // carried-over key -> the old binder's {acked, open echo wanted}
int g_selEseq = 0;                                      // this machine's edit sequence (sel_set eseq)
std::string g_selConfirmKey;                            // host: the stamped confirm being applied (selConfirmRules -> selConsume)
uint64_t g_selConfirmHash = 0;                          // host: the hash of the rows that confirm applies
void selConsume(Json::Value& payload);                  // with the sel_* appliers below

void recordResult(int seq, int result)
{
	std::string key;
	{
		std::lock_guard<std::mutex> lk(g_resMx);
		auto it = g_awaitBySeq.find(seq);
		if (it == g_awaitBySeq.end()) return;
		key = it->second;
		g_awaitBySeq.erase(it);
		auto k = g_awaitByKey.find(key);
		if (k != g_awaitByKey.end() && k->second == seq) g_awaitByKey.erase(k);
		g_resultByKey[key] = result;
	}
	Log(LOG_INFO) << "[SHARED] confirm answered: " << key << " seq=" << seq << (result > 0 ? " ok" : " failed");
}

// A forced screen's "solved" - vanilla's own over-the-limit gates (SellState :92 / :1362,
// ManageAlienContainmentState :299-302).
bool storageSolved(Base* base)
{
	return !(Options::storageLimitsEnforced && base->storesOverfull());
}

bool containmentSolved(Base* base, int prisonType)
{
	const int availableContainment = base->getAvailableContainment(prisonType);
	const int freeContainment = availableContainment - base->getUsedContainment(prisonType);
	return !((availableContainment == 0 || Options::storageLimitsEnforced) && freeContainment < 0);
}

// What a forced storage SellState lists for @a rule (SellState :257-275 at the post-battle
// origin): base stock + item transfers + transfer crafts' and base crafts' items (their weapons and vehicles too when
// the stores are critically over).
int forcedSellAvailable(Base* base, const RuleItem* rule, bool critical)
{
	int qty = base->getStorageItems()->getItem(rule);
	for (auto* transfer : *base->getTransfers())
	{
		if (transfer->getItems() == rule)
			qty += transfer->getQuantity();
		else if (transfer->getCraft())
			qty += critical ? transfer->getCraft()->getTotalItemCount(rule) : transfer->getCraft()->getItems()->getItem(rule);
	}
	for (auto* craft : *base->getCrafts())
		qty += critical ? craft->getTotalItemCount(rule) : craft->getItems()->getItem(rule);
	return qty;
}

// Does the sell screen list the goods aboard craft and in transit too? The same question as SellState::delayedInit:
// the forced screen always does, every other one while those goods alone are over the limit. A debriefing's sell page
// lists what the battle recovered.
bool sellListsAllGoods(const Json::Value& payload, Base* base)
{
	if (payload.get("origin", "").asString() == "forced") return true;
	return Options::storageLimitsEnforced && !payload.get("debrief", false).asBool()
		&& !payload.get("capToStores", false).asBool() && base->storesOverfullCritical();
}

// SellState::btnOkClick's own removal of one sold item (:739-946, ported verbatim): the base stock, then
// each base craft's item container and then its weapons / vehicles (the launcher / clip remainders go to the stores),
// then the transfers in list order (an item transfer shrinks or goes; a transfer craft is cleaned like a base craft).
// Host and replica run it on identical worlds.
void forcedSellRemove(Base* base, const RuleItem* item, int amount)
{
	auto cleanUpContainer = [&](ItemContainer* container, const RuleItem* rule, int toRemove) -> int
	{
		int curr = container->getItem(rule);
		if (curr >= toRemove)
		{
			container->removeItem(rule, toRemove);
			return 0;
		}
		else
		{
			container->removeItem(rule, INT_MAX);
			return toRemove - curr;
		}
	};

	auto cleanUpCraft = [&](Craft* craft2, const RuleItem* rule, int toRemove) -> int
	{
		struct S
		{
			int ToRemove, ToSave;
			const RuleItem* rule;
		};

		auto tryRemove = [&toRemove, rule](int curr, const RuleItem* i) -> S
		{
			if (i == rule)
			{
				int r = std::min(toRemove, curr);
				toRemove -= r;
				curr -= r;
				return S{ r, curr, i };
			}
			else
			{
				return S{ 0, curr, i };
			}
		};
		auto tryStore = [&](S s)
		{
			if (s.ToSave > 0)
			{
				base->getStorageItems()->addItem(s.rule, s.ToSave);
			}
		};

		for (auto*& w : *craft2->getWeapons())
		{
			if (w != nullptr)
			{
				auto* wr = w->getRules();

				auto launcher = tryRemove(1, wr->getLauncherItem());
				auto clip = tryRemove(w->getClipsLoaded(), wr->getClipItem());
				if (launcher.ToRemove || clip.ToRemove)
				{
					tryStore(launcher);
					tryStore(clip);

					delete w;
					w = nullptr;
				}
			}
		}

		Collections::deleteIf(
			*craft2->getVehicles(),
			[&](Vehicle* v)
			{
				auto* clipType = v->getRules()->getVehicleClipAmmo();

				auto launcher = tryRemove(1, v->getRules());
				auto clip = tryRemove(v->getRules()->getVehicleClipsLoaded(), clipType);

				if (launcher.ToRemove || clip.ToRemove)
				{
					tryStore(launcher);
					tryStore(clip);

					return true;
				}
				else
				{
					return false;
				}
			}
		);

		return toRemove;
	};

	// remove all of said items from base
	int toRemove = cleanUpContainer(base->getStorageItems(), item, amount);

	// if we still need to remove any, remove them from the crafts first, and keep a running tally
	for (auto* craft : *base->getCrafts())
	{
		if (toRemove <= 0) break; // loop finished
		toRemove = cleanUpContainer(craft->getItems(), item, toRemove);
		if (toRemove > 0)
		{
			toRemove = cleanUpCraft(craft, item, toRemove);
		}
	}

	// if there are STILL any left to remove, take them from the transfers, and if necessary, delete it.
	for (auto transferIt = base->getTransfers()->begin(); transferIt != base->getTransfers()->end() && toRemove;)
	{
		auto* transfer = (*transferIt);
		if (transfer->getItems() == item)
		{
			if (transfer->getQuantity() <= toRemove)
			{
				toRemove -= transfer->getQuantity();
				delete transfer;
				transferIt = base->getTransfers()->erase(transferIt);
			}
			else
			{
				transfer->setItems(transfer->getItems(), transfer->getQuantity() - toRemove);
				toRemove = 0;
			}
		}
		else
		{
			if (transfer->getCraft())
			{
				toRemove = cleanUpContainer(transfer->getCraft()->getItems(), item, toRemove);
				if (toRemove > 0)
				{
					toRemove = cleanUpCraft(transfer->getCraft(), item, toRemove);
				}
			}
			++transferIt;
		}
	}
}

// ---- Apply notification (live screen refresh) -----------------------
// ONE listener, last-registered-wins. `g_listenerOwner` is the identity token that
// makes the "last-registered-wins" rule safe: OXCE defers deleting a popped state
// to the top of the NEXT frame, i.e. AFTER the replacement screen's init() has
// already registered. Without the token the old screen's destructor would clear
// the new screen's listener and refresh would silently die after one rebuild.
const void* g_listenerOwner = nullptr;
ApplyListener g_listener;
std::atomic<int> g_lastApplySeat{-1};

void fireApplyListener(const std::string& cmd, int baseId, int seat)
{
	g_lastApplySeat = seat;
	if (g_listener) g_listener(cmd, baseId);
}

// ---- Shared economy helpers -------------------------------------------------

// Serialize a soldier to a YAML string (same wire form giftSoldier uses), so a
// host-generated hire can travel INSIDE shared_apply and be reconstructed on the
// replica without re-rolling RNG (names/stats/nationality would diverge).
std::string serializeSoldier(Game* game, Soldier* soldier)
{
	YAML::YamlRootNodeWriter writer;
	writer.setAsMap();
	soldier->save(writer["soldier"], game->getMod()->getScriptGlobal());
	return writer.emit().yaml;
}

// Reconstruct a soldier from a serialized YAML string. The replica NEVER
// regenerates; it adopts the host's exact soldier (incl. ownerplayerid).
Soldier* deserializeSoldier(Game* game, const std::string& yaml)
{
	YAML::YamlRootNodeReader reader(YAML::YamlString{yaml}, "sharedHire");
	auto soldierReader = reader["soldier"];
	std::string type = soldierReader["type"].readVal(game->getMod()->getSoldiersList().front());
	RuleSoldier* rule = game->getMod()->getSoldier(type, false);
	if (!rule) return nullptr;
	Soldier* soldier = new Soldier(rule, nullptr, 0 /*nationality; overwritten by load*/);
	soldier->load(soldierReader, game->getMod(), game->getSavedGame(), game->getMod()->getScriptGlobal());
	soldier->setCraft(0);
	return soldier;
}

// Shortest base-to-base distance, byte-identical to TransferItemsState::getDistance
// (both bases are real shared bases with identical coords on host and replica).
double baseDistance(Base* from, Base* to)
{
	double x[3], y[3], z[3], r = 51.2;
	Base* b = from;
	for (int i = 0; i < 2; ++i)
	{
		x[i] = r * cos(b->getLatitude()) * cos(b->getLongitude());
		y[i] = r * cos(b->getLatitude()) * sin(b->getLongitude());
		z[i] = r * -sin(b->getLatitude());
		b = to;
	}
	x[2] = x[1] - x[0];
	y[2] = y[1] - y[0];
	z[2] = z[1] - z[0];
	return sqrt(x[2] * x[2] + y[2] * y[2] + z[2] * z[2]);
}

// Find a craft at @a base by its per-type id + rule type (Craft::getId() is only
// unique within a type). Matches TransferItemsState / SellState identity.
Craft* findCraft(Base* base, int id, const std::string& type)
{
	for (auto* c : *base->getCrafts())
		if (c->getId() == id && c->getRules()->getType() == type) return c;
	return nullptr;
}

// A replica takes a craft id the host minted. Keep this machine's per-type
// counter past it, so the replica's counter matches the host's after the apply.
void adoptCraftId(SavedGame* save, const std::string& type, int id)
{
	std::map<std::string, int> ids = save->getAllIds();
	if (ids[type] <= id)
	{
		ids[type] = id + 1;
		save->setAllIds(ids);
	}
}

// True when @a base already holds the craft (type, id), docked or in transit.
bool baseHasCraft(Base* base, int id, const std::string& type)
{
	if (findCraft(base, id, type)) return true;
	for (auto* t : *base->getTransfers())
		if (t && t->getCraft() && t->getCraft()->getId() == id
			&& t->getCraft()->getRules()->getType() == type) return true;
	return false;
}

// Applies a {item: delta} map (storesChange) to the stores of @a base.
void applyStoresChange(const Mod* mod, Base* base, const Json::Value& stores)
{
	for (const std::string& k : stores.getMemberNames())
	{
		const RuleItem* rule = mod->getItem(k, false);
		if (!rule) continue;
		const int delta = stores[k].asInt();
		if (delta > 0) base->getStorageItems()->addItem(rule, delta);
		else if (delta < 0) base->getStorageItems()->removeItem(rule, -delta);
	}
}

// Find a soldier at @a base by its vanilla unique id (Soldier::getId(), stable
// across the shared world lineage - the same identity sack/sell match on).
Soldier* findSoldier(Base* base, int id)
{
	if (!base) return nullptr;
	for (auto* s : *base->getSoldiers())
		if (s->getId() == id) return s;
	return nullptr;
}

// True when @a base already holds the soldier, there or in transit.
bool baseHasSoldier(Base* base, int id)
{
	if (findSoldier(base, id)) return true;
	for (auto* t : *base->getTransfers())
		if (t->getSoldier() && t->getSoldier()->getId() == id) return true;
	return false;
}

// a research project / a production is keyed by its ruleset NAME, which
// is UNIQUE per base: SavedGame::getAvailableResearchProjects /
// getAvailableProductions both exclude a rule already running at the base, and
// the res_start / man_start validators re-run that availability check, so a
// second start of the same rule is rejected. No per-entity sequence id needed
// (verified against vanilla).
ResearchProject* findResearchProject(Base* base, const std::string& name)
{
	for (auto* p : base->getResearch())
		if (p->getRules()->getName() == name) return p;
	return nullptr;
}
Production* findProduction(Base* base, const std::string& name)
{
	for (auto* p : base->getProductions())
		if (p->getRules()->getName() == name) return p;
	return nullptr;
}

// ---- Reference command: "buy" ------------------------------------------------
// Payload: { items:[ {type:<TransferType int>, rule:"<typeString>", qty:int}, ...],
//            total:int (client estimate, NOT trusted) }.
//
// ITEM / SCIENTIST / ENGINEER / CRAFT rows are deterministic (identical
// transfers on host and replica). A SOLDIER hire is not: a generated
// soldier carries RNG (nationality/name/stats) that would diverge between host
// and replica, so the host serializes the hired soldier into shared_apply
// (see serializeSoldier above).

// Does the Purchase screen offer this row? PurchaseState's constructor filters, asked on the host. The research is the
// buyer's: in a Separate campaign the command's funds context names that player.
bool purchaseOffered(SavedGame* save, Mod* mod, Base* base, int type, const std::string& ruleName)
{
	const RuleBaseFacilityFunctions provided = base->getProvidedBaseFunc({});
	auto common = [&](const auto* rule)
	{
		if (rule->getBuyCost() == 0 || !save->isResearched(rule->getRequirements())
			|| (~provided & rule->getRequiresBuyBaseFunc()).any())
			return false;
		if (!rule->getRequiresBuyCountry().empty())
			for (const auto* country : *save->getCountries())
				if (country->getPact() && country->getRules()->getType() == rule->getRequiresBuyCountry())
					return false;
		return true;
	};
	switch (type)
	{
	case TRANSFER_ITEM:
	{
		const RuleItem* rule = mod->getItem(ruleName, false);
		return rule && common(rule) && save->isResearched(rule->getBuyRequirements());
	}
	case TRANSFER_CRAFT:
	{
		const RuleCraft* rule = mod->getCraft(ruleName, false);
		return rule && common(rule);
	}
	case TRANSFER_SOLDIER:
	{
		const RuleSoldier* rule = mod->getSoldier(ruleName, false);
		return rule && common(rule);
	}
	case TRANSFER_SCIENTIST:
		return (!mod->getHireScientistsUnlockResearch() || save->isResearched(mod->getHireScientistsUnlockResearch(), true))
			&& (~provided & mod->getHireScientistsRequiresBaseFunc()).none();
	case TRANSFER_ENGINEER:
		return (!mod->getHireEngineersUnlockResearch() || save->isResearched(mod->getHireEngineersUnlockResearch(), true))
			&& (~provided & mod->getHireEngineersRequiresBaseFunc()).none();
	default:
		return false;
	}
}

// True when the list names one of its entries twice. A screen sends each soldier and each craft once.
bool namesTwice(const Json::Value& rows)
{
	if (!rows.isArray()) return false;
	std::set<std::string> seen;
	for (const auto& row : rows)
		if (!seen.insert(row.isObject()
			? row.get("type", "").asString() + "#" + std::to_string(row.get("id", -1).asInt())
			: std::to_string(row.asInt())).second) return true;
	return false;
}

bool buyValidate(Game* game, const Json::Value& payload, Base* base, int /*seat*/,
                 int64_t& cost, std::string& failReason)
{
	if (!base) { failReason = "base not found"; return false; }
	SavedGame* save = game->getSavedGame();
	Mod* mod = game->getMod();
	if (!save || !mod) { failReason = "no world"; return false; }

	const Json::Value& items = payload["items"];
	if (!items.isArray() || items.empty()) { failReason = "empty purchase"; return false; }

	int64_t total = 0;
	double storeAdd = 0.0;
	int64_t quartersAdd = 0;
	int64_t hangarsAdd = 0;
	std::map<int, int64_t> prisonAdd;
	std::map<std::string, int64_t> limited; // pieces of each rule with a monthly limit, over all rows
	const auto& limitLog = save->getMonthlyPurchaseLimitLog();
	auto withinMonthlyLimit = [&](const auto* r, int qty)
	{
		if (r->getMonthlyBuyLimit() <= 0) return true;
		const auto bought = limitLog.find(r->getType());
		return (limited[r->getType()] += qty) + (bought == limitLog.end() ? 0 : bought->second) <= r->getMonthlyBuyLimit();
	};

	for (const auto& it : items)
	{
		int type = it.get("type", -1).asInt();
		std::string rule = it.get("rule", "").asString();
		int qty = it.get("qty", 0).asInt();
		if (qty < 0) { failReason = "bad amount"; return false; }
		if (qty == 0) continue;
		switch (type)
		{
		case TRANSFER_ITEM:
		{
			RuleItem* r = mod->getItem(rule, false);
			if (!r) { failReason = "unknown item: " + rule; return false; }
			total += (int64_t)qty * r->getBuyCostAdjusted(base, save);
			if (!withinMonthlyLimit(r, qty)) { failReason = "STR_COOP_MONTHLY_LIMIT_REACHED"; return false; }
			storeAdd += (double)qty * r->getSize();
			if (r->isAlien()) prisonAdd[r->getPrisonType()] += qty;
			break;
		}
		case TRANSFER_SCIENTIST:
			total += (int64_t)qty * mod->getHireScientistCost();
			quartersAdd += qty;
			break;
		case TRANSFER_ENGINEER:
			total += (int64_t)qty * mod->getHireEngineerCost();
			quartersAdd += qty;
			break;
		case TRANSFER_CRAFT:
		{
			RuleCraft* r = mod->getCraft(rule, false);
			if (!r) { failReason = "unknown craft: " + rule; return false; }
			if (!withinMonthlyLimit(r, qty)) { failReason = "STR_COOP_MONTHLY_LIMIT_REACHED"; return false; }
			total += (int64_t)qty * r->getBuyCost();
			hangarsAdd += qty;
			break;
		}
		case TRANSFER_SOLDIER:
		{
			// Hired soldiers spend the command purchaser's funds; the purchaser owns them
			// (setOwnerPlayerId at apply). The host GENERATES them (RNG) at apply
			// time and serializes each into the shared_apply payload so replicas
			// reconstruct rather than re-roll.
			RuleSoldier* r = mod->getSoldier(rule, false);
			if (!r) { failReason = "unknown soldier: " + rule; return false; }
			if (!withinMonthlyLimit(r, qty)) { failReason = "STR_COOP_MONTHLY_LIMIT_REACHED"; return false; }
			total += (int64_t)qty * r->getBuyCost();
			quartersAdd += qty; // a hired soldier occupies living quarters
			break;
		}
		default:
			failReason = "unknown transfer type";
			return false;
		}
		if (!purchaseOffered(save, mod, base, type, rule)) { failReason = "STR_COOP_NOT_FOR_SALE"; return false; }
	}

	// Funds checked first so an insufficient-funds rejection is unambiguous.
	if (save->getFunds() < total) { failReason = "STR_NOT_ENOUGH_MONEY"; return false; }
	// Only gate on store space when the order actually adds store volume. A
	// personnel-only hire (soldier/scientist/engineer) has storeAdd==0 and needs no
	// stores, so it must never be blocked just because existing stores are already
	// full - storesOverfull(0.0) is true whenever the base is at/over capacity.
	if (storeAdd > 0.0 && base->storesOverfull(storeAdd))
		{ failReason = "STR_NOT_ENOUGH_STORE_SPACE"; return false; }
	// The same for living space and hangars: a base that is over either limit can still buy goods.
	if (quartersAdd > 0 && quartersAdd > base->getAvailableQuarters() - base->getUsedQuarters())
		{ failReason = "STR_NOT_ENOUGH_LIVING_SPACE"; return false; }
	if (hangarsAdd > 0 && hangarsAdd > base->getAvailableHangars() - base->getUsedHangars())
		{ failReason = "STR_NO_FREE_HANGARS_FOR_PURCHASE"; return false; }
	for (const auto& kv : prisonAdd)
		if (kv.second > base->getAvailableContainment(kv.first) - base->getUsedContainment(kv.first))
			{ failReason = "STR_NOT_ENOUGH_PRISON_SPACE"; return false; }

	cost = total;
	return true;
}

void buyApply(Game* game, Json::Value& payload, Base* base, int seat)
{
	if (!base) return;
	SavedGame* save = game->getSavedGame();
	Mod* mod = game->getMod();
	if (!save || !mod) return;
	auto& limitLog = save->getMonthlyPurchaseLimitLog();
	const bool host = connectionTCP::getHost();
	const std::string transferOwner = connectionTCP::seatName(seat);

	Json::Value& items = payload["items"];
	if (!items.isArray()) return;

	// Index-based iteration so the host can WRITE resolved soldier YAML back into
	// each soldier row before the payload is broadcast (see buyApply's soldier case).
	for (Json::ArrayIndex i = 0; i < items.size(); ++i)
	{
		Json::Value& it = items[i];
		int type = it.get("type", -1).asInt();
		std::string rule = it.get("rule", "").asString();
		int qty = it.get("qty", 0).asInt();
		if (qty <= 0) continue;
		switch (type)
		{
		case TRANSFER_ITEM:
		{
			RuleItem* r = mod->getItem(rule, false);
			if (!r) break;
			if (r->getMonthlyBuyLimit() > 0) limitLog[r->getType()] += qty;
			Transfer* t = new Transfer(r->getTransferTime());
			t->setOwnerPlayerName(transferOwner);
			t->setItems(r, qty);
			base->getTransfers()->push_back(t);
			// A purchase from the "not enough equipment" screen lowers the missing
			// counts of every such screen on this machine (screen state, not world state; vanilla PurchaseState :940-:944).
			if (payload.get("reequip", false).asBool())
				for (auto* st : game->getStates())
					if (auto* cannot = dynamic_cast<CannotReequipState*>(st)) cannot->decreaseMissingItemCount(r, qty);
			break;
		}
		case TRANSFER_SCIENTIST:
		{
			Transfer* t = new Transfer(mod->getPersonnelTime());
			t->setOwnerPlayerName(transferOwner);
			t->setScientists(qty);
			base->getTransfers()->push_back(t);
			break;
		}
		case TRANSFER_ENGINEER:
		{
			Transfer* t = new Transfer(mod->getPersonnelTime());
			t->setOwnerPlayerName(transferOwner);
			t->setEngineers(qty);
			base->getTransfers()->push_back(t);
			break;
		}
		case TRANSFER_CRAFT:
		{
			RuleCraft* r = mod->getCraft(rule, false);
			if (!r) break;
			if (r->getMonthlyBuyLimit() > 0) limitLog[r->getType()] += qty;
			// The host mints each craft id and writes it into the payload; the
			// replica takes it from there. Counter lock-step alone is not enough:
			// the host also mints craft ids the replica never sees (an hourly
			// production unit, an event's reward craft).
			const bool mint = host && !it.isMember("craftIds");
			Json::Value minted(Json::arrayValue);
			for (int c = 0; c < qty; ++c)
			{
				Transfer* t = new Transfer(r->getTransferTime());
				t->setOwnerPlayerName(transferOwner);
				int craftId = 0;
				if (mint)
				{
					craftId = save->getId(r->getType());
					minted.append(craftId);
				}
				else if (it.isMember("craftIds") && c < (int)it["craftIds"].size())
				{
					craftId = it["craftIds"][c].asInt();
					adoptCraftId(save, r->getType(), craftId);
				}
				else
				{
					craftId = save->getId(r->getType()); // older host: no ids sent
				}
				Craft* craft = new Craft(r, base, craftId);
				craft->initFixedWeapons(mod);
				craft->setStatus("STR_REFUELLING");
				t->setCraft(craft);
				base->getTransfers()->push_back(t);
			}
			if (mint) it["craftIds"] = minted; // travels in shared_apply to the replicas
			break;
		}
		case TRANSFER_SOLDIER:
		{
			RuleSoldier* r = mod->getSoldier(rule, false);
			if (!r) break;
			if (r->getMonthlyBuyLimit() > 0) limitLog[r->getType()] += qty;
			int time = r->getTransferTime();
			if (time == 0) time = mod->getPersonnelTime();

			if (host && !it.isMember("soldiers"))
			{
				// HOST first-apply: generate each soldier (RNG), stamp the
				// purchaser as owner, create the in-transit Transfer, and serialize
				// the finished soldier INTO the payload so the broadcast carries it.
				Json::Value serialized(Json::arrayValue);
				for (int s = 0; s < qty; ++s)
				{
					int nationality = save->selectSoldierNationalityByLocation(mod, r, base);
					Soldier* soldier = mod->genSoldier(save, r, nationality);
					if (!r->getSpawnedSoldierTemplate().yaml.empty())
					{
						YAML::YamlRootNodeReader tReader(r->getSpawnedSoldierTemplate(), "(spawned soldier template)");
						int nationalityOrig = soldier->getNationality();
						soldier->load(tReader.toBase(), mod, save, mod->getScriptGlobal(), true);
						if (soldier->getNationality() != nationalityOrig) soldier->genName();
					}
					soldier->setOwnerPlayerId(it.get("owner", seat).asInt()); // purchaser owns the hire; a shared list's Soldier-row editor
					Transfer* t = new Transfer(time);
					t->setOwnerPlayerName(transferOwner);
					t->setSoldier(soldier);
					base->getTransfers()->push_back(t);
					serialized.append(serializeSoldier(game, soldier));
				}
				it["soldiers"] = serialized; // travels in shared_apply to the replicas
			}
			else
			{
				// REPLICA (or a re-apply carrying resolved soldiers): reconstruct the
				// host's exact soldiers from the serialized YAML - never re-roll.
				const Json::Value& serialized = it["soldiers"];
				for (Json::ArrayIndex s = 0; s < serialized.size(); ++s)
				{
					Soldier* soldier = deserializeSoldier(game, serialized[s].asString());
					if (!soldier) continue;
					soldier->setOwnerPlayerId(it.get("owner", seat).asInt()); // belt-and-braces (also in YAML)
					Transfer* t = new Transfer(time);
					t->setOwnerPlayerName(transferOwner);
					t->setSoldier(soldier);
					base->getTransfers()->push_back(t);
				}
			}
			break;
		}
		default:
			break;
		}
	}
	if (payload.isMember("selKey")) selConsume(payload); // the shared list is consumed
}

// A player acts only on their own soldiers, wherever they are stationed (a visitor
// may sack or rename their own soldier at another player's base). In SHARED this
// one asks nothing: it stands in front of checks of their own.
static bool separateSoldierOwnerOk(Game* game, const Soldier* s, int seat)
{
	if (!game || !game->getSavedGame()
		|| game->getSavedGame()->getCampaignType() != CoopCampaignType::Separate)
		return true;
	return s->getOwnerPlayerId() == seat;
}

// The orders that dispose of a soldier or change what its owner chose for it (sell,
// sack, transfer, seat, rename, rank, nationality, equipment layout) are for the
// soldier's owner alone, in both campaign types and for the host too. In SHARED a
// soldier that nobody owns stays open to everybody.
static bool soldierOrderOwnerOk(Game* game, const Soldier* s, int seat)
{
	return s->getOwnerPlayerId() == seat
		|| (s->getOwnerPlayerId() == 999 && separateSoldierOwnerOk(game, s, seat));
}

// An order can arrive when the soldier's battle has just begun. It must not dismiss, sell or move the soldier: the unit
// in the battle still points to it. An open equipment screen of a base is such a battle too.
static bool soldierFights(Game* game, const Soldier* s)
{
	SavedGame* save = game ? game->getSavedGame() : nullptr;
	SavedBattleGame* battle = save ? save->getSavedBattle() : nullptr;
	if (battle)
		for (const auto* unit : *battle->getUnits())
			if (unit->getGeoscapeSoldier() == s) return true;
	return false;
}

// Whose order a soldier on a Sell or Transfer order is. The OK of a shared list carries
// out every player's marks: markedBy {soldier id: seat}, which the host writes itself,
// says who marked the soldier. Without it the soldier is the sender's order.
static int soldierMarkSeat(const Json::Value& payload, int id, int seat)
{
	const Json::Value& marks = payload["markedBy"];
	return marks.isObject() ? marks.get(std::to_string(id), seat).asInt() : seat;
}

// ---- "sell" ---------------------------------------------------------
// Payload: { items:[{rule, qty}], soldiers:[id...], crafts:[{id,type}...],
//            scientists:int, engineers:int }. baseId = the base being sold from.
// Vanilla sell is atomic (one OK button, immediate removal + credit). The host
// re-prices against the live world (another player may have sold first); any
// missing quantity rejects the WHOLE command. cost is NEGATIVE (a credit).

bool sellValidate(Game* game, const Json::Value& payload, Base* base, int seat,
                  int64_t& cost, std::string& failReason)
{
	if (!base) { failReason = "base not found"; return false; }
	// A forced storage confirm that arrives after
	// the base is back under its limit is dropped silently (checked FIRST); otherwise it may sell what the forced
	// screen lists - the crafts' and in-transit items too, as vanilla.
	const bool forced = payload.get("origin", "").asString() == "forced";
	if (forced && storageSolved(base)) { failReason = "coop_forced_resolved"; return false; }
	const bool allGoods = sellListsAllGoods(payload, base);
	const bool critical = allGoods && base->storesOverfullCritical();
	SavedGame* save = game->getSavedGame();
	Mod* mod = game->getMod();
	if (!save || !mod) { failReason = "no world"; return false; }

	int64_t credit = 0;
	std::map<const RuleItem*, int64_t> selling; // the pieces of each item, over all rows

	const Json::Value& items = payload["items"];
	if (items.isArray())
		for (const auto& it : items)
		{
			std::string rule = it.get("rule", "").asString();
			int qty = it.get("qty", 0).asInt();
			if (qty < 0) { failReason = "bad amount"; return false; }
			if (qty == 0) continue;
			RuleItem* r = mod->getItem(rule, false);
			if (!r) { failReason = "unknown item: " + rule; return false; }
			if (payload.get("capToStores", false).asBool()) qty = std::min(qty, base->getStorageItems()->getItem(r)); // sell what is left
			if ((allGoods ? forcedSellAvailable(base, r, critical) : base->getStorageItems()->getItem(r)) < (selling[r] += qty))
				{ failReason = "STR_NOT_ENOUGH_ITEMS_TO_SELL"; return false; }
			credit += (int64_t)qty * r->getSellCostAdjusted(base, save);
		}

	if (namesTwice(payload["soldiers"]) || namesTwice(payload["crafts"])) { failReason = "listed twice"; return false; }
	const Json::Value& soldiers = payload["soldiers"];
	if (soldiers.isArray())
		for (const auto& sid : soldiers)
		{
			int id = sid.asInt();
			const Soldier* found = nullptr;
			for (auto* s : *base->getSoldiers())
				if (s->getId() == id && s->getCraft() == 0) { found = s; break; }
			if (!found || soldierFights(game, found)) { failReason = "soldier not sellable"; return false; }
			if (!soldierOrderOwnerOk(game, found, soldierMarkSeat(payload, id, seat)))
				{ failReason = "STR_COOP_NOT_YOUR_SOLDIER"; return false; }
		}

	const Json::Value& crafts = payload["crafts"];
	if (crafts.isArray())
		for (const auto& jc : crafts)
		{
			Craft* c = findCraft(base, jc.get("id", -1).asInt(), jc.get("type", "").asString());
			if (!c || c->getStatus() == "STR_OUT") { failReason = "craft not sellable"; return false; }
			credit += c->getRules()->getSellCost();
		}

	int sci = payload.get("scientists", 0).asInt();
	int eng = payload.get("engineers", 0).asInt();
	if (sci < 0 || eng < 0) { failReason = "bad amount"; return false; }
	if (sci > base->getAvailableScientists()) { failReason = "not enough scientists"; return false; }
	if (eng > base->getAvailableEngineers()) { failReason = "not enough engineers"; return false; }

	cost = -credit; // credit the seller
	return true;
}

void sellApply(Game* game, Json::Value& payload, Base* base, int /*seat*/)
{
	if (!base) return;
	Mod* mod = game->getMod();
	if (!mod) return;

	// A capped sale (the random-production window) sells what the host's stores still hold; the host
	// writes the count it sold into the broadcast payload, so every replica removes the same.
	if (connectionTCP::getHost() && payload.get("capToStores", false).asBool())
		for (Json::ArrayIndex i = 0; i < payload["items"].size(); ++i)
			if (RuleItem* r = mod->getItem(payload["items"][i].get("rule", "").asString(), false))
				payload["items"][i]["qty"] = std::min(payload["items"][i].get("qty", 0).asInt(), base->getStorageItems()->getItem(r));
	// ORDER (items -> soldiers -> crafts -> scientists -> engineers) is fixed and
	// identical on host and replica, so both worlds mutate the same way.
	// A sale from a screen that listed all goods removes in vanilla's order (stock, crafts, transfers). The host decides
	// it before the first row and the replicas follow.
	if (connectionTCP::getHost()) payload["allGoods"] = sellListsAllGoods(payload, base);
	const bool allGoods = payload.get("allGoods", false).asBool();
	const Json::Value& items = payload["items"];
	if (items.isArray())
		for (const auto& it : items)
		{
			int qty = it.get("qty", 0).asInt();
			RuleItem* r = mod->getItem(it.get("rule", "").asString(), false);
			if (r && qty > 0 && allGoods) forcedSellRemove(base, r, qty);
			else if (r && qty > 0) base->getStorageItems()->removeItem(r, qty);
		}

	const Json::Value& soldiers = payload["soldiers"];
	if (soldiers.isArray())
		for (const auto& sid : soldiers)
		{
			int id = sid.asInt();
			for (auto it = base->getSoldiers()->begin(); it != base->getSoldiers()->end(); ++it)
			{
				Soldier* s = *it;
				if (s->getId() == id && s->getCraft() == 0)
				{
					if (s->getArmor()->getStoreItem())
						base->getStorageItems()->addItem(s->getArmor()->getStoreItem());
					base->getSoldiers()->erase(it);
					delete s;
					break;
				}
			}
		}

	const Json::Value& crafts = payload["crafts"];
	if (crafts.isArray())
		for (const auto& jc : crafts)
		{
			Craft* c = findCraft(base, jc.get("id", -1).asInt(), jc.get("type", "").asString());
			if (c) { base->removeCraft(c, true); delete c; }
		}

	int sci = payload.get("scientists", 0).asInt();
	int eng = payload.get("engineers", 0).asInt();
	if (sci > 0) base->setScientists(base->getScientists() - sci);
	if (eng > 0) base->setEngineers(base->getEngineers() - eng);
	// a page-3 sale's bookkeeping (autosell marks, open debriefing counts).
	if (payload.get("debrief", false).asBool()) connectionTCP::coopDebriefRecoveredSold(game, payload, true);
	if (payload.isMember("selKey")) selConsume(payload); // the shared list is consumed
}

// ---- "containment" --------------------------------------------------
// Payload: { prisoners:[{rule, qty}], sell:bool }. Mirrors
// ManageAlienContainmentState::dealWithSelectedAliens: remove live aliens from
// storage; if sell -> credit funds (host-authoritative), else (execute) -> add
// the geoscape corpse. Atomic re-price on the host.

bool containmentValidate(Game* game, const Json::Value& payload, Base* base, int /*seat*/,
                         int64_t& cost, std::string& failReason)
{
	if (!base) { failReason = "base not found"; return false; }
	// a forced containment confirm that arrives after the prison is
	// back under its limit is dropped silently (checked FIRST).
	if (payload.get("origin", "").asString() == "forced" && containmentSolved(base, payload.get("prisonType", 0).asInt()))
		{ failReason = "coop_forced_resolved"; return false; }
	SavedGame* save = game->getSavedGame();
	Mod* mod = game->getMod();
	if (!save || !mod) { failReason = "no world"; return false; }
	bool sell = payload.get("sell", false).asBool();

	int64_t credit = 0;
	std::map<const RuleItem*, int64_t> leaving; // the prisoners of each kind, over all rows
	const Json::Value& prisoners = payload["prisoners"];
	if (!prisoners.isArray() || prisoners.empty()) { failReason = "no prisoners"; return false; }
	for (const auto& p : prisoners)
	{
		std::string rule = p.get("rule", "").asString();
		int qty = p.get("qty", 0).asInt();
		if (qty < 0) { failReason = "bad amount"; return false; }
		if (qty == 0) continue;
		RuleItem* r = mod->getItem(rule, false);
		if (!r) { failReason = "unknown alien: " + rule; return false; }
		if (base->getStorageItems()->getItem(r) < (leaving[r] += qty))
			{ failReason = "STR_NOT_ENOUGH_PRISONERS"; return false; }
		if (sell) credit += (int64_t)qty * r->getSellCostAdjusted(base, save);
	}
	cost = sell ? -credit : 0;
	return true;
}

void containmentApply(Game* game, Json::Value& payload, Base* base, int /*seat*/)
{
	if (!base) return;
	Mod* mod = game->getMod();
	if (!mod) return;
	bool sell = payload.get("sell", false).asBool();

	const Json::Value& prisoners = payload["prisoners"];
	if (!prisoners.isArray()) return;
	for (const auto& p : prisoners)
	{
		std::string rule = p.get("rule", "").asString();
		int qty = p.get("qty", 0).asInt();
		if (qty <= 0) continue;
		RuleItem* r = mod->getItem(rule, false);
		if (!r) continue;
		base->getStorageItems()->removeItem(r, qty);
		if (!sell)
		{
			// Execute: leave the geoscape corpse behind (funds untouched).
			Unit* ruleUnit = mod->getUnit(rule, false);
			if (ruleUnit)
			{
				auto* ruleCorpse = ruleUnit->getArmor()->getCorpseGeoscape();
				if (ruleCorpse && ruleCorpse->isRecoverable() && ruleCorpse->isCorpseRecoverable())
					base->getStorageItems()->addItem(ruleCorpse, qty);
			}
		}
	}
	if (payload.isMember("selKey")) selConsume(payload); // the shared list is consumed
}

// ---- "transfer" (intra-world base -> base) --------------------------
// Payload: { toBaseId:int, items:[{rule, qty}], soldiers:[id...],
//            crafts:[{id,type}...], scientists:int, engineers:int }.
// baseId = SOURCE base. SHARED transfers are vanilla intra-world moves (cost +
// travel time), NOT the SEPARATE cross-player syncTrade flow. The created
// Transfer objects arrive later via the host's transfer_arrived broadcast, so host
// and replica must build them in identical order (they run the same applier).

// The seats, other than @a seat, whose soldiers are aboard this craft of this base.
std::vector<int> othersAboard(const Base* base, const Craft* craft, int seat)
{
	std::set<int> seats;
	for (auto* s : *const_cast<Base*>(base)->getSoldiers())
		if (s->getCraft() == craft && s->getOwnerPlayerId() != seat && s->getOwnerPlayerId() >= 0
			&& s->getOwnerPlayerId() < connectionTCP::seatCount())
			seats.insert(s->getOwnerPlayerId());
	return std::vector<int>(seats.begin(), seats.end());
}

// The refusal's reason: this word and the seats. failSentence makes the names of them.
const char* const OTHERS_ABOARD = "others aboard";

bool transferValidate(Game* game, const Json::Value& payload, Base* fromBase, int seat,
                      int64_t& cost, std::string& failReason)
{
	if (!fromBase) { failReason = "source base not found"; return false; }
	SavedGame* save = game->getSavedGame();
	Mod* mod = game->getMod();
	if (!save || !mod) { failReason = "no world"; return false; }

	Base* toBase = resolveBase(game, payload.get("toBaseId", -1).asInt());
	if (!toBase || toBase == fromBase) { failReason = "bad destination base"; return false; }

	double distance = baseDistance(fromBase, toBase);
	int itemCost = (int)(1 * distance);
	int soldierCost = (int)(5 * distance);
	int craftCost = (int)(25 * distance);
	int sciCost = (int)(5 * distance);
	int engCost = (int)(5 * distance);

	int64_t total = 0;
	double storeAddTo = 0.0;
	double craftCargo = 0.0;
	// Live aliens per prison type: the destination must hold them, exactly as
	// the vanilla TransferItemsState gate does (any containment of that type
	// without storage limits; free containment space with them).
	std::map<int, int> incomingPrisoners;
	std::map<const RuleItem*, int64_t> leaving; // the pieces of each item, over all rows

	const Json::Value& items = payload["items"];
	if (items.isArray())
		for (const auto& it : items)
		{
			std::string rule = it.get("rule", "").asString();
			int qty = it.get("qty", 0).asInt();
			if (qty < 0) { failReason = "bad amount"; return false; }
			if (qty == 0) continue;
			RuleItem* r = mod->getItem(rule, false);
			if (!r) { failReason = "unknown item: " + rule; return false; }
			if (fromBase->getStorageItems()->getItem(r) < (leaving[r] += qty))
				{ failReason = "STR_NOT_ENOUGH_ITEMS_TO_TRANSFER"; return false; }
			total += (int64_t)qty * itemCost;
			storeAddTo += (double)qty * r->getSize();
			if (r->isAlien())
				incomingPrisoners[r->getPrisonType()] += qty;
		}
	for (const auto& prisoners : incomingPrisoners)
	{
		const int available = toBase->getAvailableContainment(prisoners.first);
		const int room = Options::storageLimitsEnforced
			? available - toBase->getUsedContainment(prisoners.first)
			: (available > 0 ? prisoners.second : 0);
		if (prisoners.second > room)
			{ failReason = "STR_NO_ALIEN_CONTAINMENT_FOR_TRANSFER"; return false; }
	}

	// Living quarters: the base that HOUSES a soldier pays for it, and the
	// destination reserves the space the moment the transfer is sent
	// (Base::getTotalSoldiers already counts personnel en route). Refuse a move
	// the destination cannot house, the same way the store limit is enforced.
	int incomingPersonnel = 0;

	if (namesTwice(payload["soldiers"]) || namesTwice(payload["crafts"])) { failReason = "listed twice"; return false; }
	const Json::Value& soldiers = payload["soldiers"];
	if (soldiers.isArray())
		for (const auto& sid : soldiers)
		{
			int id = sid.asInt();
			const Soldier* found = nullptr;
			for (auto* s : *fromBase->getSoldiers())
				if (s->getId() == id && s->getCraft() == 0) { found = s; break; }
			if (!found || soldierFights(game, found)) { failReason = "soldier not transferable"; return false; }
			if (!soldierOrderOwnerOk(game, found, soldierMarkSeat(payload, id, seat)))
				{ failReason = "STR_COOP_NOT_YOUR_SOLDIER"; return false; }
			total += soldierCost;
			incomingPersonnel++;
		}

	int incomingCrafts = 0;
	const Json::Value& crafts = payload["crafts"];
	if (crafts.isArray())
		for (const auto& jc : crafts)
		{
			Craft* c = findCraft(fromBase, jc.get("id", -1).asInt(), jc.get("type", "").asString());
			if (!c) { failReason = "craft not transferable"; return false; }
			// The crew goes with the craft, and nobody moves another player's soldier. On a shared list the player
			// who marked the craft counts, not the one who confirms.
			const Json::Value marked = payload.get("markedBy", Json::Value(Json::objectValue));
			const std::string row = "c:" + std::to_string(c->getId()) + ":" + c->getRules()->getType();
			const std::vector<int> others = othersAboard(fromBase, c, marked.isObject() ? marked.get(row, seat).asInt() : seat);
			if (!others.empty())
			{
				failReason = std::string(OTHERS_ABOARD) + ":";
				for (int other : others) failReason += " " + std::to_string(other);
				return false;
			}
			// A craft in the air only changes its home base and pays no distance price, as on the Transfer screen
			// (TransferItemsState). It must have the fuel to reach that base.
			if (c->getStatus() != "STR_OUT")
				total += craftCost;
			else if (!Options::canTransferCraftsWhileAirborne)
				{ failReason = "craft not transferable"; return false; }
			else if (c->getFuel() < c->getFuelLimit(toBase))
				{ failReason = "STR_NOT_ENOUGH_FUEL_TO_REACH_TARGET"; return false; }
			incomingCrafts++;
			craftCargo += c->getTotalItemStorageSize();
			// the crew rides along (see transferApply) and must be housed too
			for (auto* s : *fromBase->getSoldiers())
				if (s->getCraft() == c) incomingPersonnel++;
		}

	int sci = payload.get("scientists", 0).asInt();
	int eng = payload.get("engineers", 0).asInt();
	if (sci < 0 || eng < 0) { failReason = "bad amount"; return false; }
	if (sci > fromBase->getAvailableScientists()) { failReason = "not enough scientists"; return false; }
	if (eng > fromBase->getAvailableEngineers()) { failReason = "not enough engineers"; return false; }
	total += (int64_t)sci * sciCost;
	total += (int64_t)eng * engCost;

	incomingPersonnel += sci + eng;

	// the mod-wide transfer price factor, as TransferItemsState::getTotal() shows it:
	// multiply, then divide, at least 1, and 0 when nothing is selected
	bool anyRow = sci > 0 || eng > 0 || (soldiers.isArray() && !soldiers.empty())
		|| (crafts.isArray() && !crafts.empty());
	if (!anyRow && items.isArray())
		for (const auto& it : items)
			if (it.get("qty", 0).asInt() > 0) { anyRow = true; break; }
	if (anyRow)
		total = std::max<int64_t>(1, total * mod->getGlobalTransferCostMultiplier() / mod->getGlobalTransferCostDivider());

	if (save->getFunds() < total) { failReason = "STR_NOT_ENOUGH_MONEY"; return false; }
	// The store checks of the Transfer screen (TransferItemsState::increaseByValue, which rounds by up to 0.05): goods must
	// always fit, what is aboard a craft must fit with enforced storage limits. The goods rows also hold the gear of the
	// soldiers in the order, which the screen does not count.
	const bool gearInRows = soldiers.isArray() && !soldiers.empty();
	if (storeAddTo > 0.0 && (Options::storageLimitsEnforced || !gearInRows) && toBase->storesOverfull(storeAddTo - 0.05))
		{ failReason = "STR_NOT_ENOUGH_STORE_SPACE"; return false; }
	if (Options::storageLimitsEnforced && craftCargo > 0.0
		&& toBase->storesOverfull((gearInRows ? 0.0 : storeAddTo) + craftCargo - 0.05))
		{ failReason = "STR_NOT_ENOUGH_STORE_SPACE_FOR_CRAFT"; return false; }
	if (incomingCrafts > 0
		&& toBase->getAvailableHangars() - toBase->getUsedHangars() < incomingCrafts)
		{ failReason = "STR_NO_FREE_HANGARS_FOR_TRANSFER"; return false; }
	if (incomingPersonnel > 0
		&& toBase->getAvailableQuarters() - toBase->getUsedQuarters() < incomingPersonnel)
		{ failReason = "STR_NO_FREE_ACCOMODATION"; return false; }

	cost = total; // positive debit
	return true;
}

void transferApply(Game* game, Json::Value& payload, Base* fromBase, int seat)
{
	if (!fromBase) return;
	Mod* mod = game->getMod();
	if (!mod) return;
	Base* toBase = resolveBase(game, payload.get("toBaseId", -1).asInt());
	if (!toBase) return;
	const std::string transferOwner = connectionTCP::seatName(seat);

	double distance = baseDistance(fromBase, toBase);
	int time = (int)floor(6 + distance / 10.0);

	const Json::Value& items = payload["items"];
	if (items.isArray())
		for (const auto& it : items)
		{
			int qty = it.get("qty", 0).asInt();
			RuleItem* r = mod->getItem(it.get("rule", "").asString(), false);
			if (!r || qty <= 0) continue;
			fromBase->getStorageItems()->removeItem(r, qty);
			Transfer* t = new Transfer(time);
			t->setOwnerPlayerName(transferOwner);
			t->setItems(r, qty);
			toBase->getTransfers()->push_back(t);
		}

	const Json::Value& soldiers = payload["soldiers"];
	// Separate only (TransferItemsState::submitSharedTransfer): the sender's
	// option was OFF and the soldier goes to another player's base.
	const bool stripLayout = payload.get("stripLayout", false).asBool();
	if (soldiers.isArray())
		for (const auto& sid : soldiers)
		{
			int id = sid.asInt();
			for (auto it = fromBase->getSoldiers()->begin(); it != fromBase->getSoldiers()->end(); ++it)
			{
				Soldier* s = *it;
				if (s->getId() == id && s->getCraft() == 0)
				{
					s->setPsiTraining(false);
					if (s->isInTraining()) s->setReturnToTrainingWhenHealed(true);
					s->setTraining(false);
					if (stripLayout) s->clearEquipmentLayout();
					// Ownership unchanged by a transfer.
					Transfer* t = new Transfer(time);
					t->setOwnerPlayerName(connectionTCP::seatName(s->getOwnerPlayerId()));
					t->setSoldier(s);
					toBase->getTransfers()->push_back(t);
					fromBase->getSoldiers()->erase(it);
					break;
				}
			}
		}

	Json::Value& crafts = payload["crafts"];
	if (crafts.isArray())
		for (Json::Value& jc : crafts)
		{
			Craft* craft = findCraft(fromBase, jc.get("id", -1).asInt(), jc.get("type", "").asString());
			if (!craft) continue;
			// A craft in the air keeps flying, only its home base changes (TransferItemsState::completeTransfer). The host
			// decides from its own craft what follows: a replica's fuel and destination lag behind.
			if (connectionTCP::getHost())
			{
				jc["flying"] = craft->getStatus() == "STR_OUT";
				jc["lowFuel"] = craft->getFuel() <= craft->getFuelLimit(toBase);
				jc["returning"] = craft->getDestination() == (Target*)craft->getBase();
			}
			const bool flying = jc.get("flying", false).asBool();
			// Move the craft's assigned soldiers with it.
			for (auto it = fromBase->getSoldiers()->begin(); it != fromBase->getSoldiers()->end();)
			{
				Soldier* s = *it;
				if (s->getCraft() == craft)
				{
					s->setPsiTraining(false);
					if (s->isInTraining()) s->setReturnToTrainingWhenHealed(true);
					s->setTraining(false);
					if (flying)
						toBase->getSoldiers()->push_back(s);
					else
					{
						Transfer* t = new Transfer(time);
						t->setOwnerPlayerName(connectionTCP::seatName(s->getOwnerPlayerId()));
						t->setSoldier(s);
						toBase->getTransfers()->push_back(t);
					}
					it = fromBase->getSoldiers()->erase(it);
				}
				else ++it;
			}
			fromBase->removeCraft(craft, false);
			if (flying)
			{
				const bool lowFuel = jc.get("lowFuel", false).asBool();
				toBase->getCrafts()->push_back(craft);
				craft->setBase(toBase, false);
				if (lowFuel || jc.get("returning", false).asBool())
				{
					craft->setLowFuel(lowFuel);
					craft->returnToBase();
				}
				continue;
			}
			Transfer* t = new Transfer(time);
			t->setOwnerPlayerName(transferOwner);
			t->setCraft(craft);
			toBase->getTransfers()->push_back(t);
		}

	int sci = payload.get("scientists", 0).asInt();
	int eng = payload.get("engineers", 0).asInt();
	if (sci > 0)
	{
		fromBase->setScientists(fromBase->getScientists() - sci);
		Transfer* t = new Transfer(time);
		t->setOwnerPlayerName(transferOwner);
		t->setScientists(sci);
		toBase->getTransfers()->push_back(t);
	}
	if (eng > 0)
	{
		fromBase->setEngineers(fromBase->getEngineers() - eng);
		Transfer* t = new Transfer(time);
		t->setOwnerPlayerName(transferOwner);
		t->setEngineers(eng);
		toBase->getTransfers()->push_back(t);
	}
	// a page-3 transfer's bookkeeping (the open debriefing's counts).
	if (payload.get("debrief", false).asBool()) connectionTCP::coopDebriefRecoveredSold(game, payload, false);
	if (payload.isMember("selKey")) selConsume(payload); // the shared list is consumed
}

// ---- Research start / allocate / cancel -----------------------------
// A SHARED research screen mutates NOTHING locally; the OK/Start/Cancel buttons
// emit one of these commands and the host-authoritative world settles via
// shared_apply. Completion stays host-driven (research_done). Research has no
// funds cost, so every validator here sets cost 0 (the apply still carries the
// authoritative funds per the protocol invariant).

// res_start payload: { project:<ruleName> } (+ host-resolved "cost").
bool resStartValidate(Game* game, const Json::Value& payload, Base* base, int /*seat*/,
                      int64_t& cost, std::string& failReason)
{
	if (!base) { failReason = "base not found"; return false; }
	SavedGame* save = game->getSavedGame();
	Mod* mod = game->getMod();
	if (!save || !mod) { failReason = "no world"; return false; }
	std::string pname = payload.get("project", "").asString();
	RuleResearch* rule = mod->getResearch(pname, false);
	if (!rule) { failReason = "unknown research: " + pname; return false; }
	// Availability = rules + not-already-running-here + needed item + base funcs.
	std::vector<RuleResearch*> avail;
	save->getAvailableResearchProjects(avail, mod, base, false);
	bool ok = false;
	for (auto* r : avail) if (r == rule) { ok = true; break; }
	if (!ok) { failReason = "STR_RESEARCH_NOT_AVAILABLE"; return false; }
	cost = 0;
	return true;
}

void resStartApply(Game* game, Json::Value& payload, Base* base, int /*seat*/)
{
	if (!base) return;
	SavedGame* save = game->getSavedGame();
	Mod* mod = game->getMod();
	if (!save || !mod) return;
	std::string pname = payload.get("project", "").asString();
	RuleResearch* rule = mod->getResearch(pname, false);
	if (!rule) return;
	if (findResearchProject(base, pname)) return; // idempotent guard

	// Randomised cost is HOST-only RNG (vanilla ResearchInfoState ctor). Resolve it
	// once on the host, write it into the payload, and let replicas adopt it - the
	// buy-soldier pattern - so host and replica hold the same _cost.
	int projCost;
	if (connectionTCP::getHost() && !payload.isMember("cost"))
	{
		int rng = RNG::generate(50, 150);
		projCost = rule->getCost() * rng / 100;
		if (rule->getCost() > 0) projCost = std::max(1, projCost);
		payload["cost"] = projCost;
	}
	else
	{
		projCost = payload.get("cost", rule->getCost()).asInt();
	}
	ResearchProject* proj = new ResearchProject(rule, projCost);
	base->addResearch(proj); // 0 scientists (allocation is a separate res_alloc)
	// Consume the needed item exactly as the vanilla start does (deterministic).
	if (rule->isHoldingNeededItem())
	{
		if (!SeparateEcon::consumeSharedResearchItem(game, base, rule))
			base->getStorageItems()->removeItem(rule->getNeededItem(), 1);
	}
}

// res_alloc payload: { project:<ruleName>, assigned:<absolute int> }. ABSOLUTE
// target (last-write-wins) so two players adjusting the same project converge
// instead of compounding deltas.
bool resAllocValidate(Game* game, const Json::Value& payload, Base* base, int /*seat*/,
                      int64_t& cost, std::string& failReason)
{
	if (!base) { failReason = "base not found"; return false; }
	std::string pname = payload.get("project", "").asString();
	ResearchProject* proj = findResearchProject(base, pname);
	if (!proj) { failReason = "research not running: " + pname; return false; }
	int target = payload.get("assigned", -1).asInt();
	if (target < 0) { failReason = "bad allocation"; return false; }
	int delta = target - proj->getAssigned();
	if (delta > base->getAvailableScientists()) { failReason = "STR_NOT_ENOUGH_SCIENTISTS"; return false; }
	if (delta > base->getFreeLaboratories()) { failReason = "STR_NOT_ENOUGH_LABORATORY_SPACE"; return false; }
	cost = 0;
	return true;
}

void resAllocApply(Game* game, Json::Value& payload, Base* base, int /*seat*/)
{
	if (!base) return;
	std::string pname = payload.get("project", "").asString();
	ResearchProject* proj = findResearchProject(base, pname);
	if (!proj) return;
	int target = payload.get("assigned", proj->getAssigned()).asInt();
	int delta = target - proj->getAssigned(); // replica's current matches host (FIFO)
	proj->setAssigned(target);
	base->setScientists(base->getScientists() - delta);
}

// res_cancel payload: { project:<ruleName> }.
bool resCancelValidate(Game* game, const Json::Value& payload, Base* base, int /*seat*/,
                       int64_t& cost, std::string& failReason)
{
	if (!base) { failReason = "base not found"; return false; }
	std::string pname = payload.get("project", "").asString();
	if (!findResearchProject(base, pname)) { failReason = "research not running: " + pname; return false; }
	cost = 0;
	return true;
}

void resCancelApply(Game* game, Json::Value& payload, Base* base, int /*seat*/)
{
	if (!base) return;
	std::string pname = payload.get("project", "").asString();
	ResearchProject* proj = findResearchProject(base, pname);
	if (!proj) return;
	// removeResearch frees the assigned scientists AND (if unfinished + needItem +
	// destroyItem) refunds the needed item - identical on host and replica because
	// the project's assigned is kept in lock-step and a running project is
	// not-finished on both sides.
	base->removeResearch(proj);
}

// ---- Manufacture start / allocate / cancel --------------------------
// man_start/man_cancel change funds (first-unit debit / refund); man_alloc does
// not but carries funds anyway (protocol invariant). The host re-validates funds,
// materials, engineer pool + workshop space against the live world.

// man_start payload: { item:<ruleName>, engineers, qty, infinite, sell, fallback }.
bool manStartValidate(Game* game, const Json::Value& payload, Base* base, int /*seat*/,
                      int64_t& cost, std::string& failReason)
{
	if (!base) { failReason = "base not found"; return false; }
	SavedGame* save = game->getSavedGame();
	Mod* mod = game->getMod();
	if (!save || !mod) { failReason = "no world"; return false; }
	std::string item = payload.get("item", "").asString();
	RuleManufacture* rule = mod->getManufacture(item, false);
	if (!rule) { failReason = "unknown manufacture: " + item; return false; }
	// Availability = requirements researched + not-already-producing-here.
	std::vector<RuleManufacture*> avail;
	save->getAvailableProductions(avail, mod, base, MANU_FILTER_DEFAULT);
	bool ok = false;
	for (auto* m : avail) if (m == rule) { ok = true; break; }
	if (!ok) { failReason = "STR_PRODUCTION_NOT_AVAILABLE"; return false; }

	int engineers = payload.get("engineers", 0).asInt();
	if (engineers < 0) { failReason = "bad allocation"; return false; }
	// First-unit gate (vanilla startItem): funds + materials + crafts.
	if (save->getFunds() < rule->getManufactureCost()) { failReason = "STR_NOT_ENOUGH_MONEY"; return false; }
	for (const auto& i : rule->getRequiredItems())
		if (base->getStorageItems()->getItem(i.first) < i.second)
			{ failReason = "STR_NOT_ENOUGH_SPECIAL_MATERIALS"; return false; }
	for (const auto& i : rule->getRequiredCrafts())
		if (base->getCraftCountForProduction(i.first) < i.second)
			{ failReason = "STR_NOT_ENOUGH_SPECIAL_MATERIALS"; return false; }
	// Engineer pool + workshop (flat requiredSpace on activation + one slot each).
	if (engineers > base->getAvailableEngineers()) { failReason = "STR_NOT_ENOUGH_ENGINEERS"; return false; }
	int wsNeed = engineers + (engineers > 0 ? rule->getRequiredSpace() : 0);
	if (wsNeed > base->getFreeWorkshops()) { failReason = "STR_NOT_ENOUGH_WORK_SPACE"; return false; }
	if (rule->getProducedCraft() && base->getAvailableHangars() - base->getUsedHangars() <= 0)
		{ failReason = "STR_NO_FREE_HANGARS_FOR_CRAFT_PRODUCTION"; return false; }
	if (!rule->getSpawnedPersonType().empty() && base->getAvailableQuarters() <= base->getUsedQuarters())
		{ failReason = "STR_NOT_ENOUGH_LIVING_SPACE"; return false; }

	cost = rule->getManufactureCost(); // debit the first unit; protocol adjusts funds
	return true;
}

void manStartApply(Game* game, Json::Value& payload, Base* base, int seat)
{
	if (!base) return;
	Mod* mod = game->getMod();
	if (!mod) return;
	std::string item = payload.get("item", "").asString();
	RuleManufacture* rule = mod->getManufacture(item, false);
	if (!rule) return;
	if (findProduction(base, item)) return; // idempotent guard

	int engineers = payload.get("engineers", 0).asInt();
	int qty = payload.get("qty", 1).asInt();
	if (qty < 1) qty = 1;
	Production* p = new Production(rule, qty);
	p->setInfiniteAmount(payload.get("infinite", false).asBool());
	p->setAssignedEngineers(engineers);
	p->setSellItems(payload.get("sell", false).asBool());
	base->addProduction(p);
	p->setCoopStarterSeat(seat); // the starter owns what it spawns
	base->setEngineers(base->getEngineers() - engineers);
	if (payload.get("fallback", false).asBool())
	{
		for (auto* pp : base->getProductions()) pp->setFallback(false);
		p->setFallback(true);
	}
	// Vanilla startItem's non-funds effects (funds are the protocol's job): remove
	// the first unit's required items + consume one matching required craft each.
	for (const auto& i : rule->getRequiredItems())
		base->getStorageItems()->removeItem(i.first, i.second);
	// The host picks the craft (one at home, as the check counts them) and names it in the
	// payload, so that a replica whose craft states lag behind removes the same one.
	if (!payload.isMember("usedCrafts"))
	{
		Json::Value used(Json::arrayValue);
		for (const auto& i : rule->getRequiredCrafts())
		{
			for (auto* c : *base->getCrafts())
			{
				if (c->getRules() != i.first || c->getStatus() == "STR_OUT") continue;
				Json::Value craft;
				craft["type"] = c->getRules()->getType();
				craft["id"] = c->getId();
				used.append(craft);
				break;
			}
		}
		payload["usedCrafts"] = used;
	}
	for (const auto& used : payload["usedCrafts"])
	{
		Craft* c = findCraft(base, used.get("id", -1).asInt(), used.get("type", "").asString());
		if (c) { base->removeCraft(c, true); delete c; }
	}
}

// man_alloc payload: { item, engineers, qty, infinite, sell, fallback } (absolute).
bool manAllocValidate(Game* game, const Json::Value& payload, Base* base, int /*seat*/,
                      int64_t& cost, std::string& failReason)
{
	if (!base) { failReason = "base not found"; return false; }
	std::string item = payload.get("item", "").asString();
	Production* p = findProduction(base, item);
	if (!p) { failReason = "production not running: " + item; return false; }
	int engineers = payload.get("engineers", -1).asInt();
	if (engineers < 0) { failReason = "bad allocation"; return false; }
	int delta = engineers - p->getAssignedEngineers();
	if (delta > base->getAvailableEngineers()) { failReason = "STR_NOT_ENOUGH_ENGINEERS"; return false; }
	int wsNeed = delta;
	if (p->isQueuedOnly() && engineers > 0) wsNeed += p->getRules()->getRequiredSpace();
	if (wsNeed > base->getFreeWorkshops()) { failReason = "STR_NOT_ENOUGH_WORK_SPACE"; return false; }
	cost = 0;
	return true;
}

void manAllocApply(Game* game, Json::Value& payload, Base* base, int /*seat*/)
{
	if (!base) return;
	std::string item = payload.get("item", "").asString();
	Production* p = findProduction(base, item);
	if (!p) return;
	int engineers = payload.get("engineers", p->getAssignedEngineers()).asInt();
	int delta = engineers - p->getAssignedEngineers();
	p->setAssignedEngineers(engineers);
	base->setEngineers(base->getEngineers() - delta);
	p->setInfiniteAmount(payload.get("infinite", p->getInfiniteAmount()).asBool());
	int qty = payload.get("qty", p->getAmountTotal()).asInt();
	if (qty >= 1) p->setAmountTotal(qty);
	p->setSellItems(payload.get("sell", p->getSellItems()).asBool());
	if (payload.get("fallback", false).asBool())
	{
		for (auto* pp : base->getProductions()) pp->setFallback(false);
		p->setFallback(true);
	}
	else p->setFallback(false);
}

// man_cancel payload: { item, refund } (refund re-derived host-side from the rule).
bool manCancelValidate(Game* game, const Json::Value& payload, Base* base, int /*seat*/,
                       int64_t& cost, std::string& failReason)
{
	if (!base) { failReason = "base not found"; return false; }
	std::string item = payload.get("item", "").asString();
	Production* p = findProduction(base, item);
	if (!p) { failReason = "production not running: " + item; return false; }
	// Refund is a property of the rule, not a client choice - re-derive it.
	cost = p->getRules()->getRefund() ? -(int64_t)p->getRules()->getManufactureCost() : 0;
	return true;
}

void manCancelApply(Game* game, Json::Value& payload, Base* base, int /*seat*/)
{
	if (!base) return;
	std::string item = payload.get("item", "").asString();
	Production* p = findProduction(base, item);
	if (!p) return;
	const RuleManufacture* rule = p->getRules();
	if (rule->getRefund())
	{
		// refundItem's non-funds effects (funds via the protocol credit above).
		for (const auto& i : rule->getRequiredItems())
			base->getStorageItems()->addItem(i.first, i.second);
	}
	base->removeProduction(p); // frees engineers, deletes the Production
}

// ---- Facilities, rename, sack, new base, base destroyed -------------
// Shared-base construction/management via shared_cmd. baseId = index into
// getBases() (load-bearing: every command routes by it and base add/remove rides
// shared_apply so host and replicas keep the index in lock-step).

// A transient, headless BaseView so the host validates/applies facility placement
// EXACTLY as the interactive PlaceFacilityState does (connectivity/overlap rules,
// build queue), without a mouse. Caller deletes it.
BaseView* makeGridView(Base* base, int x, int y)
{
	BaseView* v = new BaseView(192, 192, 0, 8);
	v->setBase(base);
	v->setGridPosition(x, y);
	return v;
}

// Accumulate the funds refund + item refunds that placing @a rule at (x,y) would
// yield by building over the facilities it intersects - byte-identical to
// PlaceFacilityState::viewClick's removal loop, but WITHOUT mutating (validator
// side). Funds ride the protocol cost; items are re-derived by the applier.
void accumulateBuildOverRefunds(Game* game, Base* base, const RuleBaseFacility* rule,
                                int gridX, int gridY, int64_t& refundValue,
                                std::map<std::string, int>& refundItems)
{
	refundValue = 0;
	const BaseAreaSubset area = BaseAreaSubset(rule->getSizeX(), rule->getSizeY()).offset(gridX, gridY);
	for (int i = (int)base->getFacilities()->size() - 1; i >= 0; --i)
	{
		BaseFacility* over = base->getFacilities()->at(i);
		if (!BaseAreaSubset::intersection(area, over->getPlacement())) continue;
		const auto& itemCost = over->getRules()->getBuildCostItems();
		if (over->getBuildTime() > over->getRules()->getBuildTime())
		{
			refundValue += over->getRules()->getBuildCost();
			for (auto& it : itemCost) refundItems[it.first] += it.second.first;
		}
		else
		{
			refundValue += over->getRules()->getRefundValue();
			for (auto& it : itemCost) refundItems[it.first] += it.second.second;
		}
		if (over->getAmmo() > 0)
			refundItems[over->getRules()->getAmmoItem()->getType()] += over->getAmmo();
	}
	(void)game;
}

// fac_build payload: { facilityType:<ruleName>, x, y }. Client-originated START of
// a facility build (analogous to man_start). Host re-validates placement + funds +
// items against the live world; the vanilla validity re-check IS the tile-conflict
// guard (two players targeting the same tiles -> loser gets shared_fail).
bool facBuildValidate(Game* game, const Json::Value& payload, Base* base, int /*seat*/,
                      int64_t& cost, std::string& failReason)
{
	if (!base) { failReason = "base not found"; return false; }
	SavedGame* save = game->getSavedGame();
	Mod* mod = game->getMod();
	if (!save || !mod) { failReason = "no world"; return false; }
	RuleBaseFacility* rule = mod->getBaseFacility(payload.get("facilityType", "").asString(), false);
	if (!rule) { failReason = "unknown facility"; return false; }
	// Buildability gates (BuildFacilitiesState/PlaceLiftState list filters).
	if (!save->isResearched(rule->getRequirements()))
		{ failReason = "facility not researched"; return false; }
	if (!rule->isAllowedForBaseType(base->isFakeUnderwater()))
		{ failReason = "facility not allowed for base type"; return false; }
	if (rule->isLift() && !rule->isUpgradeOnly())
		{ failReason = "access lift only with a new base"; return false; }
	if (base->isMaxAllowedLimitReached(rule))
		{ failReason = "STR_COOP_REFUSED_FACILITY_LIMIT"; return false; }
	if ((~base->getProvidedBaseFunc({}) & rule->getRequireBaseFunc()).any())
		{ failReason = "STR_COOP_REFUSED_FACILITY_NEEDS"; return false; }
	int x = payload.get("x", -1).asInt();
	int y = payload.get("y", -1).asInt();

	BaseView* v = makeGridView(base, x, y);
	BasePlacementErrors err = v->getPlacementError(rule);
	delete v;
	if (err != BPE_None) { failReason = "STR_CANNOT_BUILD_HERE"; return false; }

	int64_t refundValue = 0;
	std::map<std::string, int> refundItems;
	accumulateBuildOverRefunds(game, base, rule, x, y, refundValue, refundItems);

	int64_t net = (int64_t)rule->getBuildCost() - refundValue;
	if (save->getFunds() < net) { failReason = "STR_NOT_ENOUGH_MONEY"; return false; }
	for (const auto& item : rule->getBuildCostItems())
	{
		int needed = (item.second.first - refundItems[item.first]) - base->getStorageItems()->getItem(item.first);
		if (needed > 0) { failReason = "STR_NOT_ENOUGH_ITEMS"; return false; }
	}
	cost = net; // net debit (build cost minus build-over refunds); funds via protocol
	return true;
}

void facBuildApply(Game* game, Json::Value& payload, Base* base, int /*seat*/)
{
	if (!base) return;
	Mod* mod = game->getMod();
	if (!mod) return;
	RuleBaseFacility* rule = mod->getBaseFacility(payload.get("facilityType", "").asString(), false);
	if (!rule) return;
	int gridX = payload.get("x", -1).asInt();
	int gridY = payload.get("y", -1).asInt();

	BaseView* view = makeGridView(base, gridX, gridY);

	// Remove any facilities we're building over (refunding items only; funds are the
	// protocol's job, resolved into the command cost). Mirrors PlaceFacilityState.
	double reducedBuildTime = 0.0;
	bool buildingOver = false;
	const BaseAreaSubset areaToBuildOver = BaseAreaSubset(rule->getSizeX(), rule->getSizeY()).offset(gridX, gridY);
	for (int i = (int)base->getFacilities()->size() - 1; i >= 0; --i)
	{
		BaseFacility* checkFacility = base->getFacilities()->at(i);
		if (!BaseAreaSubset::intersection(areaToBuildOver, checkFacility->getPlacement())) continue;
		const auto& itemCost = checkFacility->getRules()->getBuildCostItems();
		if (checkFacility->getBuildTime() > checkFacility->getRules()->getBuildTime())
		{
			for (auto& item : itemCost)
				base->getStorageItems()->addItem(mod->getItem(item.first, true), item.second.first);
		}
		else
		{
			for (auto& item : itemCost)
				base->getStorageItems()->addItem(mod->getItem(item.first, true), item.second.second);
			double oldSizeSquared = (checkFacility->getRules()->getSizeX() * checkFacility->getRules()->getSizeY());
			double newSizeSquared = (rule->getSizeX() * rule->getSizeY());
			reducedBuildTime += (checkFacility->getRules()->getBuildTime() - checkFacility->getBuildTime()) * oldSizeSquared / newSizeSquared;
			if (checkFacility->getBuildTime() == 0) buildingOver = true;
		}
		if (checkFacility->getAmmo() > 0)
		{
			base->getStorageItems()->addItem(checkFacility->getRules()->getAmmoItem(), checkFacility->getAmmo());
			checkFacility->setAmmo(0);
		}
		base->getFacilities()->erase(base->getFacilities()->begin() + i);
		delete checkFacility;
	}

	BaseFacility* fac = new BaseFacility(rule, base);
	fac->setX(gridX);
	fac->setY(gridY);
	fac->setBuildTime(rule->getBuildTime());
	if (buildingOver)
	{
		fac->setIfHadPreviousFacility(true);
		reducedBuildTime = reducedBuildTime * mod->getBuildTimeReductionScaling() / 100.0;
		int reducedBuildTimeRounded = (int)std::round(reducedBuildTime);
		fac->setBuildTime(std::max(1, fac->getBuildTime() - reducedBuildTimeRounded));
	}
	base->getFacilities()->push_back(fac);
	if (Options::allowBuildingQueue)
	{
		if (view->isQueuedBuilding(rule)) fac->setBuildTime(INT_MAX);
		view->reCalcQueuedBuildings();
	}
	// Debit the build-cost items (funds handled by the protocol).
	for (const auto& item : rule->getBuildCostItems())
		base->getStorageItems()->removeItem(item.first, item.second.first);
	delete view;
}

// fac_dismantle payload: { x, y }. Dismantle the facility at (x,y). If it is the
// access lift (last facility), the whole base is removed - both cases ride
// shared_apply so the base-index stays in lock-step. Refund funds ride the cost.
bool facDismantleValidate(Game* game, const Json::Value& payload, Base* base, int /*seat*/,
                          int64_t& cost, std::string& failReason)
{
	if (!base) { failReason = "base not found"; return false; }
	int x = payload.get("x", -1).asInt();
	int y = payload.get("y", -1).asInt();
	BaseFacility* fac = nullptr;
	for (auto* f : *base->getFacilities())
		if (f->getX() == x && f->getY() == y) { fac = f; break; }
	if (!fac) { failReason = "facility not found"; return false; }

	// Re-run the vanilla dismantle-ability guards (BasescapeState checked them before
	// opening the dialog; re-check on the host in case the world changed).
	if (fac->inUse()) { failReason = "STR_FACILITY_IN_USE"; return false; }
	if (fac->getRules()->isLift())
	{
		// The access lift goes last: another facility may have been ordered since the question opened.
		if (base->getFacilities()->size() > 1) { failReason = "STR_CANNOT_DISMANTLE_FACILITY"; return false; }
		// dismantling the access lift removes the whole base; no refund (vanilla).
		cost = 0;
		return true;
	}
	if (!base->getDisconnectedFacilities(fac).empty() && fac->getRules()->getLeavesBehindOnSell().empty())
		{ failReason = "STR_CANNOT_DISMANTLE_FACILITY"; return false; }
	if (fac->getBuildTime() > 0 && fac->getIfHadPreviousFacility())
		{ failReason = "STR_CANNOT_DISMANTLE_FACILITY_UPGRADING"; return false; }

	// Refund (credit): full if a not-yet-started queued build, else partial.
	int64_t refund = (fac->getBuildTime() > fac->getRules()->getBuildTime())
		? fac->getRules()->getBuildCost() : fac->getRules()->getRefundValue();
	cost = -refund; // negative debit = credit; a negative refund becomes an expense
	return true;
}

void facDismantleApply(Game* game, Json::Value& payload, Base* base, int /*seat*/)
{
	if (!base) return;
	Mod* mod = game->getMod();
	SavedGame* save = game->getSavedGame();
	if (!mod || !save) return;
	int x = payload.get("x", -1).asInt();
	int y = payload.get("y", -1).asInt();
	BaseFacility* fac = nullptr;
	for (auto* f : *base->getFacilities())
		if (f->getX() == x && f->getY() == y) { fac = f; break; }
	if (!fac) return;

	if (fac->getRules()->isLift())
	{
		// The geoscape windows that hold this base or one of its crafts (a destination
		// confirm, a target list, a craft's window) close first, as their CANCEL does.
		std::vector<Target*> doomedTargets{ base };
		for (Craft* doomedCraft : *base->getCrafts())
			doomedTargets.push_back(doomedCraft);
		coopCloseMirrorHolders(game, doomedTargets);
		// Remove the whole base (index lock-step: both host and replica erase the
		// same index; subsequent bases shift identically).
		auto* bases = save->getBases();
		for (auto it = bases->begin(); it != bases->end(); ++it)
			if (*it == base) { save->stopHuntingXcomCrafts(base); bases->erase(it); delete base; break; }
		return;
	}

	// Item refund (funds ride the protocol credit): full if queued, else partial.
	const auto& itemCost = fac->getRules()->getBuildCostItems();
	if (fac->getBuildTime() > fac->getRules()->getBuildTime())
		for (auto& pair : itemCost) base->getStorageItems()->addItem(mod->getItem(pair.first, true), pair.second.first);
	else
		for (auto& pair : itemCost) base->getStorageItems()->addItem(mod->getItem(pair.first, true), pair.second.second);
	if (fac->getAmmo() > 0)
	{
		base->getStorageItems()->addItem(fac->getRules()->getAmmoItem(), fac->getAmmo());
		fac->setAmmo(0);
	}

	for (auto facIt = base->getFacilities()->begin(); facIt != base->getFacilities()->end(); ++facIt)
	{
		if (*facIt != fac) continue;
		base->getFacilities()->erase(facIt);
		// Leaves-behind facilities (mods): mirror PlaceFacilityState's rules exactly.
		if (fac->getBuildTime() == 0 && !fac->getRules()->getLeavesBehindOnSell().empty())
		{
			const auto& facList = fac->getRules()->getLeavesBehindOnSell();
			if (facList.at(0)->getSizeX() == fac->getRules()->getSizeX() && facList.at(0)->getSizeY() == fac->getRules()->getSizeY())
			{
				BaseFacility* nf = new BaseFacility(facList.at(0), base);
				nf->setX(fac->getX());
				nf->setY(fac->getY());
				nf->setBuildTime(fac->getRules()->getRemovalTime() <= -1 ? nf->getRules()->getBuildTime() : fac->getRules()->getRemovalTime());
				if (nf->getBuildTime() != 0) nf->setIfHadPreviousFacility(true);
				base->getFacilities()->push_back(nf);
			}
			else
			{
				size_t j = 0;
				for (int ny = fac->getY(); ny != fac->getY() + fac->getRules()->getSizeY(); ++ny)
					for (int nx = fac->getX(); nx != fac->getX() + fac->getRules()->getSizeX(); ++nx)
					{
						BaseFacility* nf = new BaseFacility(facList.at(j), base);
						nf->setX(nx);
						nf->setY(ny);
						nf->setBuildTime(fac->getRules()->getRemovalTime() <= -1 ? nf->getRules()->getBuildTime() : fac->getRules()->getRemovalTime());
						if (nf->getBuildTime() != 0) nf->setIfHadPreviousFacility(true);
						base->getFacilities()->push_back(nf);
						if (++j == facList.size()) j = 0;
					}
			}
		}
		delete fac;
		if (Options::allowBuildingQueue)
		{
			BaseView* view = makeGridView(base, x, y);
			view->reCalcQueuedBuildings();
			delete view;
		}
		break;
	}
}

// base_rename payload: { name }. Replaces the SEPARATE changeBaseName packet in
// SHARED; host applies + broadcasts (last-write-wins).
bool baseRenameValidate(Game* /*game*/, const Json::Value& payload, Base* base, int /*seat*/,
                        int64_t& cost, std::string& failReason)
{
	if (!base) { failReason = "base not found"; return false; }
	const Json::Value name = payload.get("name", Json::Value());
	if (!name.isString() || name.asString().empty()) { failReason = "a base needs a name"; return false; }
	cost = 0;
	return true;
}
void baseRenameApply(Game* /*game*/, Json::Value& payload, Base* base, int /*seat*/)
{
	if (!base) return;
	base->setName(payload.get("name", base->getName()).asString());
}

// sack payload: { soldierId }. The owner's own soldiers only. No refund (vanilla).
bool sackValidate(Game* game, const Json::Value& payload, Base* base, int seat,
                  int64_t& cost, std::string& failReason)
{
	if (!base) { failReason = "base not found"; return false; }
	int id = payload.get("soldierId", -1).asInt();
	for (auto* s : *base->getSoldiers())
		if (s->getId() == id)
		{
			if (!soldierOrderOwnerOk(game, s, seat))
				{ failReason = "STR_COOP_NOT_YOUR_SOLDIER"; return false; }
			if (soldierFights(game, s)) { failReason = "soldier not eligible"; return false; }
			cost = 0;
			return true;
		}
	failReason = "soldier not found";
	return false;
}
void sackApply(Game* /*game*/, Json::Value& payload, Base* base, int /*seat*/)
{
	if (!base) return;
	int id = payload.get("soldierId", -1).asInt();
	for (auto it = base->getSoldiers()->begin(); it != base->getSoldiers()->end(); ++it)
	{
		Soldier* s = *it;
		if (s->getId() != id) continue;
		if (s->getArmor()->getStoreItem())
			base->getStorageItems()->addItem(s->getArmor()->getStoreItem());
		base->getSoldiers()->erase(it);
		delete s;
		break;
	}
}

// ---- soldier_transform { rule, soldierId, dead, name } ------------------------------
// Player-origin; own soldiers only; vanilla's list / Start gates re-checked on the host; cost = the rule's cost.
// HOST: vanilla's stores loop + its own retire() / performTransformation() on a never-pushed screen (the dice roll
// once, here); the result rides the payload: out (retire | clone | self), hours (0 = no Transfer), soldier, history
// and soldierCounter (clone), stores, craft (the source's former craft). The clone is the seat's. REPLICA: adopts.
Soldier* findTransformSource(Game* game, Base* base, const Json::Value& payload)
{
	int id = payload.get("soldierId", -1).asInt();
	if (!payload.get("dead", false).asBool()) return findSoldier(base, id);
	for (auto* s : *game->getSavedGame()->getDeadSoldiers())
		if (s->getId() == id) return s;
	return nullptr;
}

bool soldierTransformValidate(Game* game, const Json::Value& payload, Base* base, int seat,
                              int64_t& cost, std::string& failReason)
{
	cost = 0;
	if (!base) { failReason = "base not found"; return false; }
	SavedGame* save = game->getSavedGame();
	Mod* mod = game->getMod();
	RuleSoldierTransformation* rule = mod->getSoldierTransformation(payload.get("rule", "").asString(), false);
	if (!rule) { failReason = "unknown transformation"; return false; }
	std::vector<RuleSoldierTransformation*> available;
	save->getAvailableTransformations(available, mod, base);
	if (std::find(available.begin(), available.end(), rule) == available.end())
		{ failReason = "transformation not available"; return false; }
	Soldier* s = findTransformSource(game, base, payload);
	if (!s) { failReason = "soldier not found"; return false; }
	if (!separateSoldierOwnerOk(game, s, seat))
		{ failReason = "STR_COOP_NOT_YOUR_SOLDIER"; return false; }
	if (game->getSavedGame()->getCampaignType() != CoopCampaignType::Separate && s->getOwnerPlayerId() != seat)
		{ failReason = "not your soldier"; return false; } // own soldiers only
	// vanilla's gates: SoldiersState :458-463 (list), SoldierTransformationState::initTransformationData :191-232 (Start button)
	if (s->getCraft() && s->getCraft()->getStatus() == "STR_OUT") { failReason = "craft out on mission"; return false; }
	s->prepareStatsWithBonuses(mod);
	if (!s->isEligibleForTransformation(rule)) { failReason = "soldier not eligible"; return false; }
	if (save->getFunds() < rule->getCost()) { failReason = "STR_NOT_ENOUGH_MONEY"; return false; }
	for (const auto& ri : rule->getRequiredItems())
	{
		const RuleItem* item = mod->getItem(ri.first);
		if (item && base->getStorageItems()->getItem(item) < ri.second)
			{ failReason = "not enough items"; return false; }
	}
	if (base->getAvailableQuarters() <= base->getUsedQuarters()
		&& (rule->isCreatingClone() || (rule->isAllowingDeadSoldiers() && s->getDeath())))
		{ failReason = "STR_NOT_ENOUGH_LIVING_SPACE"; return false; }
	cost = rule->getCost();
	return true;
}

void soldierTransformApply(Game* game, Json::Value& payload, Base* base, int seat)
{
	if (!base) return;
	SavedGame* save = game->getSavedGame();
	Mod* mod = game->getMod();
	RuleSoldierTransformation* rule = mod->getSoldierTransformation(payload.get("rule", "").asString(), false);
	Soldier* src = findTransformSource(game, base, payload);
	if (!rule || !src) return;
	const bool retiring = !Mod::isEmptyRuleName(rule->getProducedItem());
	const std::string transferOwner = connectionTCP::seatName(seat);
	if (connectionTCP::getHost())
	{
		// HOST: vanilla's btnStartClick minus the funds (debited by the caller) and the pop
		Craft* oldCraft = src->getCraft();
		size_t nT = base->getTransfers()->size();
		for (auto& ri : rule->getRequiredItems())
			if (const auto* item = mod->getItem(ri.first))
				base->getStorageItems()->removeItem(item, ri.second);
		// the rule's event (vanilla btnStartClick); Separate: it belongs to the requesting player
		const std::string choice = rule->chooseEvent();
		if (!choice.empty())
			if (const RuleEvent* eventToSpawn = mod->getEvent(choice, false))
				save->spawnEvent(eventToSpawn, save->isSeparateCoopCampaign() ? transferOwner : std::string());
		{
			SoldierTransformationState vanilla(rule, base, src, nullptr); // never pushed
			if (retiring) vanilla.retire(); // deletes src: never touched after this
			else vanilla.performTransformation();
		}
		Transfer* t = base->getTransfers()->size() > nT ? base->getTransfers()->back() : nullptr;
		if (t) t->setOwnerPlayerName(transferOwner);
		payload["hours"] = t ? t->getHours() : 0;
		payload["out"] = retiring ? "retire" : rule->isCreatingClone() ? "clone" : "self";
		if (!retiring)
		{
			Soldier* dst = rule->isCreatingClone() && t ? t->getSoldier() : src;
			dst->setName(payload.get("name", dst->getName()).asString()); // the screen's name box
			if (rule->isCreatingClone())
			{
				dst->setOwnerPlayerId(seat);
				payload["history"] = Json::Value(Json::objectValue);
				for (const auto& kv : src->getPreviousTransformations()) payload["history"][kv.first] = kv.second;
				const auto& ids = save->getAllIds();
				payload["soldierCounter"] = ids.find("STR_SOLDIER") != ids.end() ? ids.at("STR_SOLDIER") : 0;
			}
			payload["soldier"] = serializeSoldier(game, dst);
		}
		payload["stores"] = Json::Value(Json::objectValue);
		for (const auto& kv : *base->getStorageItems()->getContents())
			payload["stores"][kv.first->getType()] = kv.second;
		if (oldCraft)
		{
			payload["craft"]["id"] = oldCraft->getId();
			payload["craft"]["type"] = oldCraft->getRules()->getType();
			payload["craft"]["items"] = Json::Value(Json::objectValue);
			for (const auto& kv : *oldCraft->getItems()->getContents())
				payload["craft"]["items"][kv.first->getType()] = kv.second;
		}
		return;
	}

	// Replica: adopt the host's result; never roll and never run the transformation.
	const std::string out = payload.get("out", "").asString();
	const int hours = payload.get("hours", 0).asInt();
	std::vector<Soldier*>* home = payload.get("dead", false).asBool() ? save->getDeadSoldiers() : base->getSoldiers();
	auto it = std::find(home->begin(), home->end(), src);
	auto push = [&](Transfer* t) { t->setOwnerPlayerName(transferOwner); base->getTransfers()->push_back(t); return t; };
	if (out == "retire")
	{
		if (it != home->end()) home->erase(it);
		delete src;
		push(new Transfer(hours))->setItems(mod->getItem(rule->getProducedItem(), true), 1);
	}
	else if (out == "clone")
	{
		src->setCraft(0); // vanilla unseats the source; its kit rides stores / craft below
		std::map<std::string, int>& hist = src->getPreviousTransformations();
		hist.clear();
		for (const auto& k : payload["history"].getMemberNames()) hist[k] = payload["history"][k].asInt();
		if (Soldier* c = deserializeSoldier(game, payload.get("soldier", "").asString()))
			push(new Transfer(hours))->setSoldier(c);
		const int want = payload.get("soldierCounter", 0).asInt(); // keep the id counter in step
		const auto& ids = save->getAllIds();
		while (ids.find("STR_SOLDIER") == ids.end() || ids.at("STR_SOLDIER") < want) save->getId("STR_SOLDIER");
	}
	else if (out == "self")
	{
		Soldier* d = deserializeSoldier(game, payload.get("soldier", "").asString());
		if (!d) return;
		if (hours > 0)
		{
			if (it != home->end()) home->erase(it);
			delete src;
			push(new Transfer(hours))->setSoldier(d);
		}
		else if (it != home->end()) { *it = d; delete src; } // same roster place; unseated like the host's
		else delete d;
	}
	auto setItems = [&](ItemContainer* ic, const Json::Value& items)
	{
		ic->clear();
		for (const auto& k : items.getMemberNames())
			if (RuleItem* ri = mod->getItem(k, false)) ic->addItem(ri, items[k].asInt());
	};
	setItems(base->getStorageItems(), payload["stores"]);
	if (payload.isMember("craft"))
		if (Craft* cr = findCraft(base, payload["craft"].get("id", -1).asInt(), payload["craft"].get("type", "").asString()))
			setItems(cr->getItems(), payload["craft"]["items"]);
}

// soldier_rename payload: { soldierId, name }. Soldier renames were
// local-only; in SHARED they ride the shared_cmd like base_rename (host applies +
// broadcasts, last-write-wins). The owner's own soldiers only. The soldier is
// looked up by id at the command's base.
bool soldierRenameValidate(Game* game, const Json::Value& payload, Base* base, int seat,
                           int64_t& cost, std::string& failReason)
{
	if (!base) { failReason = "base not found"; return false; }
	int id = payload.get("soldierId", -1).asInt();
	for (auto* s : *base->getSoldiers())
		if (s->getId() == id)
		{
			if (!soldierOrderOwnerOk(game, s, seat))
				{ failReason = "STR_COOP_NOT_YOUR_SOLDIER"; return false; }
			cost = 0;
			return true;
		}
	failReason = "soldier not found";
	return false;
}
void baseEquipMarkName(Soldier* s); // defined after soldierEquipApply
void soldierRenameApply(Game* /*game*/, Json::Value& payload, Base* base, int /*seat*/)
{
	if (!base) return;
	int id = payload.get("soldierId", -1).asInt();
	for (auto* s : *base->getSoldiers())
		if (s->getId() == id) { s->setName(payload.get("name", s->getName()).asString()); break; }
	baseEquipMarkName(findSoldier(base, id)); // an open base screen's mark keeps this rename (no put-back at its OK)
}

// soldier_gift payload: { soldierId, newOwner }. Playtest: gifting (give-unit) a
// soldier to the other player must be host-authoritative in SHARED (the SEPARATE
// local+broadcast path never reached the SHARED replica). Host validates + sets the
// owner, broadcasts shared_apply; replicas adopt. Ownership move only - the soldier
// stays in the one shared roster. Only the soldier's own player gives it away, at any base. The new owner is a player
// of the campaign, and never an opponent of a PvP campaign.
bool soldierGiftValidate(Game* game, const Json::Value& payload, Base* base, int seat,
                         int64_t& cost, std::string& failReason)
{
	if (!base) { failReason = "base not found"; return false; }
	const int newOwner = payload.get("newOwner", -1).asInt();
	const bool opponent = CoopSide::pvpOneWorld(game->getSavedGame()) && !CoopSide::sameSide(game->getSavedGame(), seat, newOwner);
	if (opponent || newOwner < 0 || newOwner >= connectionTCP::seatCount())
		{ failReason = "STR_COOP_ACTION_REFUSED"; return false; }
	int id = payload.get("soldierId", -1).asInt();
	for (auto* s : *base->getSoldiers())
		if (s->getId() == id)
		{
			if (s->getOwnerPlayerId() != seat) { failReason = "STR_COOP_NOT_YOUR_SOLDIER"; return false; }
			cost = 0;
			return true;
		}
	failReason = "soldier not found";
	return false;
}
void soldierGiftApply(Game* game, Json::Value& payload, Base* base, int /*seat*/)
{
	if (!base) return;
	int id = payload.get("soldierId", -1).asInt();
	int newOwner = payload.get("newOwner", 0).asInt();
	for (auto* s : *base->getSoldiers())
		if (s->getId() == id)
		{
			const int previousOwner = s->getOwnerPlayerId();
			s->setOwnerPlayerId(newOwner);
			s->setCoop(newOwner);
			// tell the receiving player about the gift, and nobody else
			if (game && previousOwner != newOwner && newOwner == connectionTCP::localSeat())
			{
				game->pushState(new GiftNoticeState(CoopNames::ofSeats(game->getLanguage(), { previousOwner })
					+ " gifted " + s->getName() + " to you at base " + base->getName()));
			}
			break;
		}
}

// base_new payload: { lon, lat, name, liftType, liftX, liftY } (+ host-resolved
// coopbaseid). Client-originated creation of a SUBSEQUENT base (the initial
// campaign base is made at campaign start, host-side pre-stream). baseId is -1 (no existing base);
// the applier appends the new base at the SAME index on host and every replica so
// the index stays in lock-step. Host debits the region base cost once.
bool baseNewValidate(Game* game, const Json::Value& payload, Base* /*base*/, int seat,
                     int64_t& cost, std::string& failReason)
{
	SavedGame* save = game->getSavedGame();
	Mod* mod = game->getMod();
	if (!save || !mod) { failReason = "no world"; return false; }
	// The eight-base limit is campaign-wide in both co-op campaign types.  It
	// must not scale with the number of seats.
	failReason = newBaseRefusal(save, payload.get("ownerPlayerName", connectionTCP::seatName(seat)).asString());
	if (!failReason.empty()) return false;
	double lon = payload.get("lon", 0.0).asDouble();
	double lat = payload.get("lat", 0.0).asDouble();
	int regionCost = -1;
	for (const auto* region : *save->getRegions())
		if (region->getRules()->insideRegion(lon, lat)) { regionCost = region->getRules()->getBaseCost(); break; }
	if (regionCost < 0) { failReason = "no region for base"; return false; }
	// Where a base may stand, as a click on the globe decides it (BuildNewBaseState::globeClick).
	const bool underwater = payload.get("fakeUnderwater", false).asBool();
	if (const GeoscapeState* gs = findGeoState(game))
	{
		const Globe* globe = gs->getGlobe();
		const RuleResearch* unlock = mod->getFakeUnderwaterBaseUnlockResearch();
		if (!globe->insideLand(lon, lat) || underwater != globe->insideFakeUnderwaterTexture(lon, lat)
			|| (underwater && unlock && !save->isResearched(unlock, true)))
			{ failReason = "STR_XCOM_BASE_CANNOT_BE_BUILT"; return false; }
	}
	// The access lifts the screen offers (PlaceLiftState), inside the base's grid.
	const RuleBaseFacility* lift = mod->getBaseFacility(payload.get("liftType", "").asString(), false);
	if (!lift || !lift->isLift() || lift->isUpgradeOnly() || !lift->isAllowedForBaseType(underwater)
		|| !save->isResearched(lift->getRequirements()))
		{ failReason = "unknown access lift"; return false; }
	const int gridSize = 6; // Base::BASE_SIZE
	const int liftX = payload.get("liftX", 0).asInt(), liftY = payload.get("liftY", 0).asInt();
	if (liftX < 0 || liftY < 0 || liftX > gridSize - lift->getSizeX() || liftY > gridSize - lift->getSizeY())
		{ failReason = "access lift outside the base"; return false; }
	if (save->getFunds() < regionCost) { failReason = "STR_NOT_ENOUGH_MONEY"; return false; }
	cost = regionCost;
	return true;
}

void baseNewApply(Game* game, Json::Value& payload, Base* /*base*/, int seat)
{
	SavedGame* save = game->getSavedGame();
	Mod* mod = game->getMod();
	if (!save || !mod) return;

	Base* nb = new Base(mod); // ctor random-mints _coop_base_id
	std::string ownerName = payload.get("ownerPlayerName", connectionTCP::seatName(seat)).asString();
	nb->setOwnerPlayerName(ownerName);
	if (save->isSeparateSingleWorld())
		nb->_isForeignBase = !nb->isOwnedByPlayer(connectionTCP::seatName(connectionTCP::localSeat()));
	nb->setFakeUnderwater(payload.get("fakeUnderwater", false).asBool());
	nb->setLongitude(payload.get("lon", 0.0).asDouble());
	nb->setLatitude(payload.get("lat", 0.0).asDouble());
	nb->setName(payload.get("name", "").asString());
	nb->calculateServices(save);

	// coopbaseid: host mints (already done by the ctor); serialize into the payload
	// so replicas adopt the SAME id (the buy-soldier host-RNG-into-payload pattern).
	if (connectionTCP::getHost() && !payload.isMember("coopbaseid"))
		payload["coopbaseid"] = nb->_coop_base_id;
	else if (payload.isMember("coopbaseid"))
		nb->_coop_base_id = payload["coopbaseid"].asInt();

	RuleBaseFacility* liftRule = mod->getBaseFacility(payload.get("liftType", "").asString(), false);
	if (liftRule)
	{
		BaseFacility* lift = new BaseFacility(liftRule, nb); // default buildTime 0 = instant
		lift->setX(payload.get("liftX", 0).asInt());
		lift->setY(payload.get("liftY", 0).asInt());
		nb->getFacilities()->push_back(lift);
	}
	nb->calculateServices(save);
	save->getBases()->push_back(nb);
}

// base_destroyed payload: { name } (baseId = index of the destroyed base). Host
// simulates retaliation and removes the base in BaseDestroyedState; this
// mirrors the removal to replicas (applier runs REPLICA-ONLY: the host already
// erased the base) and pops an informational popup.
void baseDestroyedApply(Game* game, Json::Value& payload, Base* base, int /*seat*/)
{
	if (connectionTCP::getHost()) return; // host already removed it in BaseDestroyedState
	g_sel.clear(); // base indices shift - every binder re-keys on its next think()
	SavedGame* save = game->getSavedGame();
	if (!save) return;
	// The host erased the base before it ran this command, so the base the command resolved to can be the one that
	// moved into its place. The payload's id names the destroyed base; it wins when exactly one base holds it.
	const int destroyedId = payload.get("baseCoopId", 0).asInt();
	if (destroyedId != 0)
	{
		Base* byId = nullptr;
		int holders = 0;
		for (Base* candidate : *save->getBases())
			if (candidate->_coop_base_id == destroyedId) { byId = candidate; ++holders; }
		if (holders == 1) base = byId;
	}
	if (!base) return;
	std::string name = payload.get("name", base->getName()).asString();
	// coop: the geoscape windows that hold this
	// base or one of its crafts (a craft's window, the INTERCEPT list, a destination pick, list or confirm, a patrol, dogfight, landing,
	// Cydonia or pilots notice) close first, as their CANCEL does (coopCloseMirrorHolders); the base is deleted either way.
	std::vector<Target*> doomedTargets{ base };
	for (Craft* doomedCraft : *base->getCrafts())
		doomedTargets.push_back(doomedCraft);
	coopCloseMirrorHolders(game, doomedTargets);
	auto* bases = save->getBases();
	for (auto it = bases->begin(); it != bases->end(); ++it)
		if (*it == base) { save->stopHuntingXcomCrafts(base); bases->erase(it); delete base; break; }
	// Match the host's wording: an alien MISSILE strike reads differently from an
	// undefended base being overrun. The alien player of a PvP campaign is told too, in
	// its own words. (The base is erased immediately rather than when
	// the player dismisses a dialog, so that every machine drops the same base INDEX at
	// the same moment - baseId is the protocol's routing key - which is why this is a
	// message rather than the full BaseDestroyedState dialog.)
	const std::string msgKey = baseDestroyedText(game, payload.get("missiles", false).asBool());
	auto* itf = game->getMod()->getInterface("geoscape");
	ErrorMessageState* notice = new ErrorMessageState(
		game->getLanguage()->getString(msgKey).arg(name),
		game->getScreen()->getPalette(),
		itf->getElement("genericWindow")->color, "BACK01.SCR", itf->getElement("palette")->color);
	// An X-COM player of a PvP campaign can have the attack alert open or queued on its geoscape: the notice queues
	// behind it, so the alert is read first.
	GeoscapeState* gs = CoopSide::pvpOneWorld(save) && !save->pvpOneWorldAlienHere() ? findGeoState(game) : nullptr;
	if (gs) gs->popup(notice);
	else game->pushState(notice);
	g_baseLossNotice = notice; // an ending that arrives while it is open waits for its close
}

// ---- Host simulation-result commands --------------------------------
// These mirror a host-only completion to replicas. The host has ALREADY applied
// the change via vanilla sim, so:
//   validator : always accept, cost 0 (funds stay host-authoritative; the packet
//               carries getFunds() so replicas re-sync funds for free).
//   applier   : runs on the REPLICA only (early-returns on the host) to avoid a
//               double-apply.

// Locate the live GeoscapeState (for completion popups that need it). Null if the
// replica is currently in a sub-screen/battle -> we simply skip the popup then.
GeoscapeState* findGeoState(Game* game)
{
	if (!game) return nullptr;
	for (auto* st : game->getStates())
	{
		if (auto* gs = dynamic_cast<GeoscapeState*>(st)) return gs;
	}
	return nullptr;
}

// The soldier state the host's day and month steps write: wound recovery and
// missing health/mana (replenishStats), martial and psi training (stats, the
// training flags, the psi improvement scores) and the dogfight-XP reset. The
// host snapshots it before the step (hostSoldierStepBegin) and day_tick carries
// every soldier whose state changed, so the replica holds the host's values
// right after the step instead of waiting for a checksum restream.
struct SoldierStepState
{
	int id = -1;
	int owner = -1;
	float recovery = 0.0f;
	int healthMissing = 0;
	int manaMissing = 0;
	UnitStats stats;
	UnitStats dogfight;
	bool training = false;
	bool psiTraining = false;
	bool trainingQueued = false;
	int improvement = 0;
	int psiStrImprovement = 0;
};

SoldierStepState soldierStepState(Soldier* s)
{
	SoldierStepState st;
	st.id = s->getId();
	st.owner = s->getOwnerPlayerId();
	st.recovery = s->getWoundRecoveryExact();
	st.healthMissing = s->getHealthMissing();
	st.manaMissing = s->getManaMissing();
	st.stats = *s->getCurrentStats();
	st.dogfight = *s->getDailyDogfightExperienceCache();
	st.training = s->isInTraining();
	st.psiTraining = s->isInPsiTraining();
	st.trainingQueued = s->getReturnToTrainingWhenHealed();
	st.improvement = s->getImprovement();
	st.psiStrImprovement = s->getPsiStrImprovement();
	return st;
}

bool sameUnitStats(const UnitStats& a, const UnitStats& b)
{
	bool same = true;
	UnitStats::fieldLoop([&](UnitStats::Ptr field) { if (a.*field != b.*field) same = false; });
	return same;
}

bool sameStepState(const SoldierStepState& a, const SoldierStepState& b)
{
	return a.id == b.id && a.owner == b.owner && a.recovery == b.recovery
		&& a.healthMissing == b.healthMissing && a.manaMissing == b.manaMissing
		&& sameUnitStats(a.stats, b.stats) && sameUnitStats(a.dogfight, b.dogfight)
		&& a.training == b.training && a.psiTraining == b.psiTraining
		&& a.trainingQueued == b.trainingQueued && a.improvement == b.improvement
		&& a.psiStrImprovement == b.psiStrImprovement;
}

Json::Value unitStatsJson(const UnitStats& st)
{
	Json::Value arr(Json::arrayValue);
	UnitStats::fieldLoop([&](UnitStats::Ptr field) { arr.append((int)(st.*field)); });
	return arr;
}

void readUnitStats(const Json::Value& arr, UnitStats& out)
{
	if (!arr.isArray() || arr.size() == 0) return;
	Json::ArrayIndex i = 0;
	UnitStats::fieldLoop([&](UnitStats::Ptr field)
	{
		if (i < arr.size()) out.*field = (UnitStats::Type)arr[i].asInt();
		++i;
	});
}

// day_tick soldier entry: the soldier's id and owner (ids may repeat across
// players) and its complete step state, stats in UnitStats::fieldLoop order.
Json::Value soldierStepJson(const SoldierStepState& st)
{
	Json::Value js;
	js["id"] = st.id;
	js["owner"] = st.owner;
	js["recovery"] = (double)st.recovery;
	js["healthMissing"] = st.healthMissing;
	js["manaMissing"] = st.manaMissing;
	js["stats"] = unitStatsJson(st.stats);
	js["dogfight"] = unitStatsJson(st.dogfight);
	js["training"] = st.training;
	js["psiTraining"] = st.psiTraining;
	js["trainingQueued"] = st.trainingQueued;
	js["improvement"] = st.improvement;
	js["psiStrImprovement"] = st.psiStrImprovement;
	return js;
}

// The snapshot taken before the step, per soldier object. Armed by
// hostSoldierStepBegin, consumed (and cleared) by hostDayTick.
std::map<const Soldier*, SoldierStepState> g_soldierStepBefore;
const SavedGame* g_soldierStepSave = nullptr;
bool g_soldierStepArmed = false;

bool simAccept(Game* /*game*/, const Json::Value& /*payload*/, Base* /*base*/,
               int /*seat*/, int64_t& cost, std::string& /*failReason*/)
{
	cost = 0; // host-authoritative funds unchanged; broadcast carries getFunds()
	return true;
}

// ---- Shared craft command + dogfight coordination --------------------
// Any player commands any craft. Orders are shared_cmds; the host validates the
// vanilla fuel/crew/status rules against the authoritative world and applies in
// ARRIVAL order (last-command-wins - a later order for the same craft simply
// overrides the destination; no locking). Craft identity across machines =
// rule type + per-type id (the proven findCraft identity).

std::string craftKey(const std::string& type, int id)
{
	return type + "#" + std::to_string(id);
}
std::string craftKey(const Craft* c)
{
	return craftKey(c->getRules()->getType(), c->getId());
}

// Seat of the last APPLIED order per craft. Host and every replica record it
// from the same shared_apply stream, so it is identical everywhere. The host
// routes dogfights by it (the initiating seat flies). -1 / absent = the craft
// was never commanded through the protocol -> treat as host-owned (vanilla).
std::map<std::string, int> g_craftOrderSeat;

// Resolve the ordered craft: prefer the command's base, fall back to a
// world-wide search (the craft may have been transferred since the order).
Craft* resolveOrderCraft(Game* game, const Json::Value& p, Base* base)
{
	int id = p.get("craftId", -1).asInt();
	std::string type = p.get("craftType", "").asString();
	if (base)
		if (Craft* c = findCraft(base, id, type)) return c;
	SavedGame* save = game->getSavedGame();
	if (save)
		for (auto* b : *save->getBases())
			if (Craft* c = findCraft(b, id, type)) return c;
	return nullptr;
}

// Resolve the order's target on THIS machine's world (real shared ids). Null
// for targetType "point" (the applier creates the shared waypoint) or when the
// id does not resolve here (replica snapshot race - harmless, see applier).
Target* resolveOrderTarget(Game* game, const Json::Value& p)
{
	SavedGame* save = game->getSavedGame();
	if (!save) return nullptr;
	std::string tt = p.get("targetType", "").asString();
	int tid = p.get("targetId", -1).asInt();
	// site and alien base ids are counted per marker name, so those match the marker name too
	const std::string marker = p.get("targetMarker", "").asString();
	if (tt == "ufo")
	{
		for (auto* u : *save->getUfos()) if (u->getId() == tid) return u;
	}
	else if (tt == "site")
	{
		for (auto* s : *save->getMissionSites()) if (s->getId() == tid && s->getType() == marker) return s;
	}
	else if (tt == "abase")
	{
		for (auto* b : *save->getAlienBases()) if (b->getId() == tid && b->getType() == marker) return b;
	}
	else if (tt == "xbase")
	{
		return resolveBase(game, p.get("tBaseId", -1).asInt());
	}
	else if (tt == "xcraft")
	{
		Base* b = resolveBase(game, p.get("tBaseId", -1).asInt());
		if (b) return findCraft(b, p.get("tCraftId", -1).asInt(), p.get("tCraftType", "").asString());
	}
	return nullptr;
}

// craft_launch / craft_retarget payload: { craftId, craftType, targetType:
// "ufo"|"site"|"abase"|"xbase"|"xcraft"|"point", targetId | tBaseId(+tCraftId,
// tCraftType), lon, lat }. baseId = the craft's home-base index. The two cmds
// share semantics (set destination); the distinct names keep intent readable.
bool craftOrderValidate(Game* game, const Json::Value& payload, Base* base, int seat,
                        int64_t& cost, std::string& failReason)
{
	Craft* craft = resolveOrderCraft(game, payload, base);
	if (!craft) { failReason = "craft not found"; return false; }
	if (craft->isInBattlescape()) { failReason = "craft not ready"; return false; } // its battle has just begun, see craftExistsValidate
	// vanilla launch/redirect gate (InterceptState::lstCraftsLeftClick allowStart).
	const std::string status = craft->getStatus();
	bool allow = status == "STR_READY"
		|| ((status == "STR_OUT" || Options::craftLaunchAlways)
			&& !craft->getLowFuel() && !craft->getMissionComplete());
	if (!allow) { failReason = "craft not ready"; return false; }
	// vanilla crew gate (ConfirmDestinationState::btnOkClick).
	if (!craft->arePilotsOnboard(game->getMod())) { failReason = "STR_PILOT_MISSING"; return false; }
	std::string tt = payload.get("targetType", "").asString();
	const Target* target = tt == "point" ? nullptr : resolveOrderTarget(game, payload);
	if (tt != "point" && !target)
		{ failReason = "target not found"; return false; }
	// Separate with different factions: the mission belongs to one player, whichever screen the order came from.
	if (!SeparateEcon::ownsMissionTarget(game, target, seat))
	{
		failReason = game->getLanguage()->getString("STR_COOP_MISSION_BELONGS_TO_PLAYER")
			.arg(SeparateEcon::missionTargetOwner(target));
		return false;
	}
	cost = 0;
	return true;
}

// issue #78: prune waypoints nobody follows any more. The vanilla sweep lives
// in GeoscapeState::timeAdvance, which never runs on a SHARED replica - so the
// craft-order appliers call this on BOTH machines right after changing a
// destination, keeping the marker set converged the moment the order lands.
static void sweepOrphanWaypoints(SavedGame* save)
{
	if (!save) return;
	auto* ways = save->getWaypoints();
	for (auto it = ways->begin(); it != ways->end(); )
	{
		if ((*it)->getFollowers()->empty())
		{
			delete *it;
			it = ways->erase(it);
		}
		else
		{
			++it;
		}
	}
}

void craftOrderApply(Game* game, Json::Value& payload, Base* base, int seat)
{
	SavedGame* save = game->getSavedGame();
	if (!save) return;
	Craft* craft = resolveOrderCraft(game, payload, base);
	if (!craft) return;
	g_craftOrderSeat[craftKey(craft)] = seat; // initiating seat (dogfight routing)
	// the launch check's automatic pilots (craftOrderValidate's arePilotsOnboard) reach the replica too
	if (craft->getRules()->getPilots() > 0)
	{
		if (connectionTCP::getHost())
		{
			Json::Value ids(Json::arrayValue);
			for (auto* p : craft->getPilotList(true, game->getMod())) ids.append(p->getId());
			payload["pilots"] = ids;
		}
		else if (payload.isMember("pilots"))
		{
			craft->removeAllPilots();
			for (const auto& id : payload["pilots"]) craft->addPilot(id.asInt());
		}
	}

	std::string tt = payload.get("targetType", "").asString();
	Target* target = nullptr;
	bool resolved = false;
	if (tt == "point")
	{
		// A shared waypoint, created by this applier on the host AND every
		// replica, so the STR_WAY_POINT id counter stays in lock-step.
		Waypoint* w = new Waypoint();
		w->setLongitude(payload.get("lon", 0.0).asDouble());
		w->setLatitude(payload.get("lat", 0.0).asDouble());
		w->setId(save->getId("STR_WAY_POINT"));
		save->getWaypoints()->push_back(w);
		target = w;
		resolved = true;
	}
	else
	{
		target = resolveOrderTarget(game, payload);
		resolved = (target != nullptr);
	}
	if (resolved)
	{
		if (target == craft) target = nullptr; // vanilla: self-target = "patrol here"
		craft->setDestination(target);
	}
	// else: a replica that has not yet seen the target via the position
	// snapshot. Skip the local _dest label; position/status still track the
	// host through the snapshot, and dogfight_start re-asserts _dest if needed.
	if (craft->getRules()->canAutoPatrol())
		craft->setIsAutoPatrolling(false); // vanilla: a new order cancels auto-patrol
	craft->setStatus("STR_OUT");
	sweepOrphanWaypoints(save); // issue #78: the retargeted-away waypoint dies NOW
}

// craft_return / craft_patrol payload: { craftId, craftType } (+ patrol:
// { auto:bool } - true from the geoscape craft dialog, which starts
// auto-patrol on capable craft; false from the "self-target" confirm path).
bool craftExistsValidate(Game* game, const Json::Value& payload, Base* base, int /*seat*/,
                         int64_t& cost, std::string& failReason)
{
	const Craft* craft = resolveOrderCraft(game, payload, base);
	if (!craft) { failReason = "craft not found"; return false; }
	// An order can arrive when the craft's battle has just begun. The end of a battle reads from the craft's destination what
	// was fought over: with the own base there, the battle would count as a lost defence of that base and destroy it.
	if (craft->isInBattlescape()) { failReason = "craft not ready"; return false; }
	cost = 0;
	return true;
}

// PATROL: a craft that has to go home (low fuel, mission complete) takes no other order, as its window offers none.
bool craftPatrolValidate(Game* game, const Json::Value& payload, Base* base, int seat,
                         int64_t& cost, std::string& failReason)
{
	if (!craftExistsValidate(game, payload, base, seat, cost, failReason)) return false;
	const Craft* craft = resolveOrderCraft(game, payload, base);
	if (craft->getLowFuel() || craft->getMissionComplete()) { failReason = "craft not ready"; return false; }
	return true;
}

void craftReturnApply(Game* game, Json::Value& payload, Base* base, int seat)
{
	Craft* craft = resolveOrderCraft(game, payload, base);
	if (!craft) return;
	g_craftOrderSeat[craftKey(craft)] = seat;
	craft->returnToBase();
	if (craft->getRules()->canAutoPatrol())
		craft->setIsAutoPatrolling(false); // vanilla GeoscapeCraftState::btnBaseClick
	sweepOrphanWaypoints(game->getSavedGame()); // issue #78
}

void craftPatrolApply(Game* game, Json::Value& payload, Base* base, int seat)
{
	Craft* craft = resolveOrderCraft(game, payload, base);
	if (!craft) return;
	g_craftOrderSeat[craftKey(craft)] = seat;
	craft->setDestination(0);
	if (payload.get("auto", false).asBool() && craft->getRules()->canAutoPatrol())
	{
		// vanilla GeoscapeCraftState::btnPatrolClick auto-patrol anchor.
		craft->setLatitudeAuto(craft->getLatitude());
		craft->setLongitudeAuto(craft->getLongitude());
		craft->setIsAutoPatrolling(true);
	}
	sweepOrphanWaypoints(game->getSavedGame()); // issue #78
}

// ---- Shared-world squad assembly -----------------------------------
// In SHARED there is ONE base/craft/roster shared by both players, so assigning
// or removing a soldier to/from a craft is a shared-world mutation and rides the
// protocol (never mutated locally on a replica). payload:
//   { craftId, craftType, soldierId, onOff }   baseId = the craft's home-base
// index (the soldier lives at the same base). onOff = the DESIRED final state
// (true = aboard this craft, false = off it) so host and replica converge
// regardless of arrival order (last-write-wins, like the craft orders). Vehicles
// are covered by the same craft space accounting (getSpaceAvailable counts unit
// size); a dedicated vehicle assign command was not needed for the AC.
Soldier* findSoldierAtBase(Base* base, int id, int owner = -1)
{
	if (!base) return nullptr;
	for (auto* s : *base->getSoldiers())
		if (s->getId() == id && (owner < 0 || s->getOwnerPlayerId() == owner)) return s;
	return nullptr;
}

bool craftAssignValidate(Game* game, const Json::Value& payload, Base* base, int seat,
                         int64_t& cost, std::string& failReason)
{
	if (game && game->getSavedGame()
		&& game->getSavedGame()->isSeparateSingleWorld())
		return SeparateEcon::validateCraftAssign(
			game, payload, base, seat, cost, failReason);

	cost = 0; // no funds effect; broadcast still carries authoritative getFunds()
	if (!base) { failReason = "base not found"; return false; }
	Craft* craft = resolveOrderCraft(game, payload, base);
	if (!craft) { failReason = "craft not found"; return false; }
	Soldier* s = findSoldierAtBase(base, payload.get("soldierId", -1).asInt(),
		payload.get("soldierOwner", -1).asInt());
	if (!s) { failReason = "soldier not found"; return false; }
	if (!soldierOrderOwnerOk(game, s, seat)) { failReason = "STR_COOP_NOT_YOUR_SOLDIER"; return false; }
	const bool onOff = payload.get("onOff", false).asBool();
	// A craft already OUT on a mission is locked (vanilla lstSoldiersClick).
	if (s->getCraft() && s->getCraft()->getStatus() == "STR_OUT")
		{ failReason = "craft out on mission"; return false; }
	if (onOff && s->getCraft() != craft)
	{
		// vanilla CraftSoldiersState::lstSoldiersClick add gates.
		if (!s->hasFullHealth()) { failReason = "STR_SOLDIER_NOT_APPROVED"; return false; }
		int space = craft->getSpaceAvailable();
		CraftPlacementErrors err = craft->validateAddingSoldier(space, s);
		if (err != CPE_None) { failReason = "STR_NOT_ENOUGH_CRAFT_SPACE"; return false; }
	}
	return true;
}

void craftAssignApply(Game* game, Json::Value& payload, Base* base, int /*seat*/)
{
	if (!base) return;
	Craft* craft = resolveOrderCraft(game, payload, base);
	Soldier* s = findSoldierAtBase(base, payload.get("soldierId", -1).asInt(),
		payload.get("soldierOwner", -1).asInt());
	if (!craft || !s) return;
	const bool onOff = payload.get("onOff", false).asBool();
	const bool newBattle = game->getSavedGame()->getMonthsPassed() == -1;
	if (onOff)
		s->setCraftAndMoveEquipment(craft, base, newBattle, true);
	else if (s->getCraft() == craft)
		s->setCraftAndMoveEquipment(0, base, newBattle);
}

// ---- craft pilot picks ----------------------------------------------------------------
// craft_pilots { craftId, craftType, op: "add" | "clear", soldierId (add) }, baseId = the craft's home base. Player-origin
// from either seat. The host applies vanilla's rules to its own world (add: a free seat for a crew soldier able to fly, else
// kept silently; clear: the seat's own pilots go, the partner's stay) and writes the resolved list as "pilots".
bool craftPilotsValidate(Game* game, const Json::Value& payload, Base* base, int seat,
                         int64_t& cost, std::string& failReason)
{
	cost = 0;
	if (!base) { failReason = "base not found"; return false; }
	if (!resolveOrderCraft(game, payload, base)) { failReason = "craft not found"; return false; }
	const std::string op = payload.get("op", "").asString();
	if (op == "clear") return true;
	if (op != "add") { failReason = "unknown pilot order"; return false; }
	Soldier* s = findSoldier(base, payload.get("soldierId", -1).asInt());
	if (!s) { failReason = "soldier not found"; return false; }
	if (!separateSoldierOwnerOk(game, s, seat)) { failReason = "STR_COOP_NOT_YOUR_SOLDIER"; return false; }
	if (s->getOwnerPlayerId() != seat) { failReason = "not your soldier"; return false; } // own soldiers only
	return true;
}
void craftPilotsApply(Game* game, Json::Value& payload, Base* base, int seat)
{
	if (!base) return;
	Craft* craft = resolveOrderCraft(game, payload, base);
	if (!craft) return;
	if (connectionTCP::getHost())
	{
		// vanilla's manual list, as the pilots screen shows it (CraftPilotsState :165)
		std::vector<Soldier*> list = craft->getPilotList(false, game->getMod());
		if (payload.get("op", "").asString() == "clear")
		{
			craft->removeAllPilots();
			for (auto* p : list)
				if (p->getOwnerPlayerId() != seat) craft->addPilot(p->getId()); // the partner's picks stay
		}
		else
		{
			Soldier* s = findSoldier(base, payload.get("soldierId", -1).asInt());
			// vanilla's gates: the select screen offers crew able to fly (CraftPilotSelectState :99); Add shows only
			// while a seat is free (CraftPilotsState :209)
			if (s && s->getCraft() == craft && s->hasAllPilotingRequirements()
				&& (int)list.size() < craft->getRules()->getPilots())
				craft->addPilot(s->getId());
		}
		Json::Value ids(Json::arrayValue);
		for (auto* p : craft->getPilotList(false, game->getMod())) ids.append(p->getId());
		payload["pilots"] = ids; // the resolved list rides the broadcast
	}
	else
	{
		craft->removeAllPilots();
		for (const auto& id : payload["pilots"]) craft->addPilot(id.asInt());
	}
}

// ---- Shared-world craft equipment loadout ---------------------
// Equipping a craft at the BASE screen (CraftEquipmentState) moves items between
// the shared base stores and the craft. Those base stores are host-authoritative
// (they are exactly what the checksum sums), so a replica must never mutate
// them locally - it routes the move through this command instead. payload:
//   { craftId, craftType, item, count }   baseId = the craft's home-base index.
// count = the ABSOLUTE desired quantity of `item` loaded on the craft, so host
// and replica converge regardless of arrival order (the last-write-wins
// idiom). A vehicle item (an HWP) counts whole vehicles with their clip ammo (craftEquipVehicles);
// CraftEquipmentState routes an item move before vanilla's and an HWP move's end-state right after it.
// Separate Campaign vehicles share this command envelope, but their ownership and
// seat-priority rules live in SeparateEcon.
bool craftEquipValidate(Game* game, const Json::Value& payload, Base* base, int seat,
                        int64_t& cost, std::string& failReason)
{
	cost = 0; // no funds effect; broadcast still carries authoritative getFunds()
	if (!base) { failReason = "base not found"; return false; }
	if (!resolveOrderCraft(game, payload, base)) { failReason = "craft not found"; return false; }
	if (game->getSavedGame()->isSeparateSingleWorld())
		return SeparateEcon::validateCraftEquip(
			game, payload, base, seat, cost, failReason);
	const RuleItem* item = game->getMod()->getItem(payload.get("item", "").asString(), false);
	if (!item) { failReason = "unknown item"; return false; }
	return true;
}

// the HWP branch of craft_equip. `count` = the ABSOLUTE number of vehicles of type `item` on the craft, resolved
// with vanilla's CraftEquipmentState rules (moveRightByValue / moveLeftByValue): a vehicle leaves the stores with its clip ammo while the
// craft has room and enters with full ammo (each one resets a custom craft deployment); an unloaded one returns with its clips. The host
// writes its resolved count into the payload, so the replica ends on the host's result; the presser already holds it (a no-op).
void craftEquipVehicles(Json::Value& payload, Base* base, Craft* craft, const RuleItem* item)
{
	ItemContainer* store = base->getStorageItems();
	const RuleItem* ammo = item->getVehicleClipAmmo();
	const int perVehicle = ammo ? item->getVehicleClipsLoaded() : 0;
	const bool clips = ammo && perVehicle > 0;
	const int size = item->getVehicleUnit()->getArmor()->getTotalSize();
	const int current = craft->getVehicleCount(item->getType());
	int target = std::max(0, payload.get("count", 0).asInt());
	if (target > current)
	{
		int add = std::min(target - current, store->getItem(item)); // the vehicles the base holds,
		add = std::min(add, craft->validateAddingVehicles(size));   // the craft's room,
		if (clips) add = std::min(add, store->getItem(ammo) / perVehicle); // the clips to arm them
		for (int i = 0; i < add; ++i)
		{
			if (clips) store->removeItem(ammo, perVehicle);
			store->removeItem(item);
			craft->getVehicles()->push_back(new Vehicle(item, item->getVehicleClipSize(), size));
			craft->resetCustomDeployment(); // adding a vehicle into a craft invalidates a custom craft deployment (vanilla)
		}
		target = current + std::max(0, add);
	}
	else if (target < current)
	{
		store->addItem(item, current - target);
		if (clips) store->addItem(ammo, perVehicle * (current - target));
		Collections::deleteIf(*craft->getVehicles(), current - target, [&](Vehicle* v) { return v->getRules() == item; });
	}
	if (connectionTCP::getHost()) payload["count"] = target; // the host's resolution rides the broadcast
	Log(LOG_INFO) << "[SHARED] craft_equip vehicles: " << item->getType() << " " << current << " -> " << target << ", craft " << craft->getId();
}

// Moves (non-vehicle) @a item between @a base's stores and @a craft until the
// craft holds @a target, within what the stores hold and the craft's capacity.
static void setCraftItemCount(Craft* craft, Base* base, const RuleItem* item, int target)
{
	ItemContainer* craftItems = craft->getItems();
	ItemContainer* store = base->getStorageItems();
	int current = craftItems->getItem(item);
	if (target < 0) target = 0;

	// Clamp UP by base availability (never move more than the base holds) and by
	// the craft's capacity, mirroring CraftEquipmentState::moveRightByValue's
	// vanilla gates. Host and replica run this on the one replicated world, so
	// the clamp is identical on both -> they converge with no drift.
	if (target > current + store->getItem(item))
		target = current + store->getItem(item);
	if (target > current)
	{
		int addByCount = craft->getMaxItemsClamped() - craftItems->getTotalQuantity();
		if (addByCount < 0) addByCount = 0;
		if (target - current > addByCount) target = current + addByCount;
		if (item->getSize() > 0.0)
		{
			double freeSpace = craft->getMaxStorageSpaceClamped() + 0.05 - craft->getTotalItemStorageSize();
			int addBySize = (int)std::floor(freeSpace / item->getSize());
			if (addBySize < 0) addBySize = 0;
			if (target - current > addBySize) target = current + addBySize;
		}
	}

	int delta = target - current;
	if (delta > 0)      { craftItems->addItem(item, delta);   store->removeItem(item, delta); }
	else if (delta < 0) { craftItems->removeItem(item, -delta); store->addItem(item, -delta); }
}

void craftEquipApply(Game* game, Json::Value& payload, Base* base, int seat)
{
	if (!base) return;
	Craft* craft = resolveOrderCraft(game, payload, base);
	const RuleItem* item = game->getMod()->getItem(payload.get("item", "").asString(), false);
	if (!craft || !item) return;
	if (item->getVehicleUnit())
	{
		if (game->getSavedGame()->isSeparateSingleWorld())
			SeparateEcon::applyVehicleEquip(game, payload, base, seat);
		else
			craftEquipVehicles(payload, base, craft, item); // HWPs: whole vehicles with their clip ammo
		return;
	}
	setCraftItemCount(craft, base, item, payload.get("count", 0).asInt());
}

// SHARED vehicles on the craft equipment screen: CraftEquipmentState's own
// vehicle moves (a vehicle and its ammo leave the stores together and come back
// together; a vehicle needs craft room and a full clip load), on the shared world.
static void setSharedVehicleCount(Craft* craft, Base* base, const RuleItem* item, int target)
{
	ItemContainer* store = base->getStorageItems();
	const int current = craft->getVehicleCount(item->getType());
	const RuleItem* ammo = item->getVehicleClipAmmo();
	const int ammoPerVehicle = item->getVehicleClipsLoaded();
	if (target < current)
	{
		const int change = current - target;
		store->addItem(item, change);
		if (ammo) store->addItem(ammo, ammoPerVehicle * change);
		Collections::deleteIf(*craft->getVehicles(), change,
			[&](Vehicle* v) { return v->getRules() == item; });
	}
	else if (target > current)
	{
		const int size = item->getVehicleUnit()->getArmor()->getTotalSize();
		int change = std::min(target - current, store->getItem(item));
		change = std::min(change, craft->validateAddingVehicles(size));
		if (ammo && ammoPerVehicle > 0)
			change = std::min(change, store->getItem(ammo) / ammoPerVehicle);
		for (int i = 0; i < change; ++i)
		{
			if (ammo) store->removeItem(ammo, ammoPerVehicle);
			store->removeItem(item);
			craft->getVehicles()->push_back(new Vehicle(item, item->getVehicleClipSize(), size));
			craft->resetCustomDeployment();
		}
	}
}

// craft_loadout payload: { craftId, craftType, onlyAdd, listed:[itemType...],
// template:{itemType: qty} }, baseId = the craft's home-base index. A craft
// equipment template load (CraftEquipmentState::loadGlobalLoadout): listed are
// the item types the screen shows, template the slot's contents. Unless onlyAdd,
// every listed item first goes back to the stores; then each listed item takes
// its template quantity on top, within the stores and the craft's capacity
// (the screen's moves with the alternate management off, as vanilla's load
// does). The host turns that into steps (absolute counts, in order) and the
// "cannot re-equip" shortfall; every machine runs the same steps, and the
// player who loaded sees the shortfall. Separate: a player's own vehicles
// only, with the craft screen's owner priority, and only the base owner may
// load a template.
bool craftLoadoutValidate(Game* game, const Json::Value& payload, Base* base, int seat,
                          int64_t& cost, std::string& failReason)
{
	cost = 0;
	if (!base) { failReason = "base not found"; return false; }
	if (!resolveOrderCraft(game, payload, base)) { failReason = "craft not found"; return false; }
	if (!payload["listed"].isArray() || !payload["template"].isObject())
		{ failReason = "bad craft loadout"; return false; }
	if (game->getSavedGame()->isSeparateSingleWorld()
		&& !base->isOwnedByPlayer(connectionTCP::seatName(seat)))
		{ failReason = "Only the base owner can change craft equipment"; return false; }
	return true;
}

void craftLoadoutApply(Game* game, Json::Value& payload, Base* base, int seat)
{
	if (!base || !game->getSavedGame()) return;
	Craft* craft = resolveOrderCraft(game, payload, base);
	if (!craft) return;
	const bool separate = game->getSavedGame()->isSeparateSingleWorld();
	auto countOf = [&](const RuleItem* item)
	{
		if (!item->getVehicleUnit()) return craft->getItems()->getItem(item);
		return separate
			? SeparateEcon::vehicleSelectionCount(game, craft, item->getType(), seat)
			: craft->getVehicleCount(item->getType());
	};
	const bool onlyAdd = payload.get("onlyAdd", false).asBool();
	const Json::Value& tmpl = payload["template"];
	std::map<std::string, int> before;
	if (isHost())
	{
		for (const auto& name : tmpl.getMemberNames())
			if (const RuleItem* item = game->getMod()->getItem(name, false))
				before[name] = countOf(item);
		Json::Value steps(Json::arrayValue);
		std::vector<std::pair<std::string, int>> adds;
		for (const auto& entry : payload["listed"])
		{
			const std::string type = entry.asString();
			const RuleItem* item = game->getMod()->getItem(type, false);
			if (!item) continue;
			const int now = countOf(item);
			if (!onlyAdd && now > 0)
			{
				Json::Value step;
				step["item"] = type;
				step["count"] = 0;
				steps.append(step);
			}
			const int qty = tmpl.get(type, 0).asInt();
			if (qty > 0) adds.push_back({ type, (onlyAdd ? now : 0) + qty });
		}
		for (const auto& add : adds)
		{
			Json::Value step;
			step["item"] = add.first;
			step["count"] = add.second;
			steps.append(step);
		}
		payload["steps"] = steps;
	}
	for (auto& step : payload["steps"])
	{
		const RuleItem* item = game->getMod()->getItem(step.get("item", "").asString(), false);
		if (!item) continue;
		if (!item->getVehicleUnit())
			setCraftItemCount(craft, base, item, step.get("count", 0).asInt());
		else if (separate)
		{
			// applyVehicleEquip names the craft itself; on the host it writes the
			// resolved count and owners into the step for the replicas.
			step["craftId"] = craft->getId();
			step["craftType"] = craft->getRules()->getType();
			SeparateEcon::applyVehicleEquip(game, step, base, seat);
		}
		else
			setSharedVehicleCount(craft, base, item, step.get("count", 0).asInt());
	}
	if (isHost())
	{
		Json::Value missing(Json::arrayValue);
		for (const auto& name : tmpl.getMemberNames())
		{
			const RuleItem* item = game->getMod()->getItem(name, false);
			if (!item) continue;
			const int got = countOf(item) - (onlyAdd ? before[name] : 0);
			const int short_ = tmpl[name].asInt() - got;
			if (short_ > 0)
			{
				Json::Value m;
				m["item"] = name;
				m["qty"] = short_;
				missing.append(m);
			}
		}
		payload["missing"] = missing;
	}
	// The player who loaded the template sees what was missing (vanilla's report).
	if (seat == connectionTCP::localSeat() && payload["missing"].isArray()
		&& !payload["missing"].empty())
	{
		const std::string craftName = craft->getName(game->getLanguage());
		std::vector<ReequipStat> stats;
		for (const auto& m : payload["missing"])
		{
			const RuleItem* item = game->getMod()->getItem(m.get("item", "").asString(), false);
			if (!item) continue;
			ReequipStat stat = { item->getType(), m.get("qty", 0).asInt(), craftName, item->getListOrder() };
			stats.push_back(stat);
		}
		std::sort(stats.begin(), stats.end(), [](const ReequipStat& a, const ReequipStat& b)
			{
				return a.listOrder < b.listOrder;
			});
		if (!stats.empty())
			game->pushState(new CannotReequipState(stats, base));
	}
}

// ---- Shared-world base-screen store mutators ------------------
// Same class as CraftEquipmentState: a base-screen action moves items in
// and out of the host-authoritative base stores (the exact quantity the checksum's
// chkItems sums). On a replica those mutations ran ungated and drifted chkItems
// from the host; each now routes an ABSOLUTE end-state command instead. The host
// validates + applies + broadcasts; the applier is pure world-state math run on
// the one replicated world, so host and replica converge with no drift.

// craft_rearm payload: { craftId, craftType, slot, weapon }. weapon="" dismounts
// the slot. baseId = the craft's home-base index. End-state = which craft-weapon
// type is mounted in `slot` (last-write-wins). Mirrors CraftWeaponsState::
// lstWeaponsClick's launcher/clip store moves; clip rearm-over-time stays host-sim
// only, as does the deferred re-equip-with-loaded-clips case (checksum backstop).
bool craftRearmValidate(Game* game, const Json::Value& payload, Base* base, int /*seat*/,
                        int64_t& cost, std::string& failReason)
{
	cost = 0; // no funds effect; broadcast still carries authoritative getFunds()
	if (!base) { failReason = "base not found"; return false; }
	Craft* craft = resolveOrderCraft(game, payload, base);
	if (!craft) { failReason = "craft not found"; return false; }
	int slot = payload.get("slot", -1).asInt();
	if (slot < 0 || slot >= (int)craft->getWeapons()->size()) { failReason = "bad weapon slot"; return false; }
	std::string wtype = payload.get("weapon", "").asString();
	const RuleCraftWeapon* selRule = nullptr;
	if (!wtype.empty())
	{
		selRule = game->getMod()->getCraftWeapon(wtype, false);
		if (!selRule) { failReason = "unknown craft weapon"; return false; }
		if (!craft->getRules()->isValidWeaponSlot((size_t)slot, selRule->getWeaponType()))
		{ failReason = "weapon not valid for slot"; return false; }
	}

	// issue #121: re-run the SAME four capacity gates the client's CraftWeaponsState
	// enforces, against the host-authoritative craft. The client gate can pass on a
	// stale replica view; the host is the single authority, so it must reject an
	// over-capacity swap here rather than apply it and desync/deploy-fault later.
	CraftWeapon* current = craft->getWeapons()->at(slot);
	const RuleCraftWeapon* curRule = current ? current->getRules() : nullptr;
	std::string capErr = CraftWeaponsState::equipCapacityError(game->getMod(), craft, selRule, curRule);
	if (!capErr.empty()) { failReason = capErr; return false; }
	return true;
}

void craftRearmApply(Game* game, Json::Value& payload, Base* base, int /*seat*/)
{
	if (!base) return;
	Craft* craft = resolveOrderCraft(game, payload, base);
	if (!craft) return;
	int slot = payload.get("slot", -1).asInt();
	if (slot < 0 || slot >= (int)craft->getWeapons()->size()) return;
	std::string wtype = payload.get("weapon", "").asString();
	const RuleCraftWeapon* selRule = wtype.empty() ? nullptr
		: game->getMod()->getCraftWeapon(wtype, false);
	if (!wtype.empty() && !selRule) return;

	ItemContainer* store = base->getStorageItems();
	CraftWeapon* current = craft->getWeapons()->at(slot);
	const RuleCraftWeapon* curRule = current ? current->getRules() : nullptr;
	if (curRule == selRule) return; // idempotent: a late/duplicate apply can't double-charge

	// Dismount the current weapon: return the launcher + any loaded clips to the
	// shared stores (mirrors lstWeaponsClick "Remove current weapon").
	if (current)
	{
		store->addItem(current->getRules()->getLauncherItem());
		store->addItem(current->getRules()->getClipItem(), current->getClipsLoaded());
		craft->addCraftStats(-current->getRules()->getBonusStats());
		craft->setShield(craft->getShield()); // exploit protection (as vanilla)
		delete current;
		craft->getWeapons()->at(slot) = 0;
	}

	// Mount the new weapon: consume one launcher from the shared stores. Only if
	// available, so a race can never drive stores negative; deterministic on host
	// + replica -> they converge. Clips load over time via the host sim (vanilla).
	if (selRule && store->getItem(selRule->getLauncherItem()) > 0)
	{
		CraftWeapon* cw = new CraftWeapon(const_cast<RuleCraftWeapon*>(selRule), 0);
		craft->addCraftStats(selRule->getBonusStats());
		store->removeItem(selRule->getLauncherItem());
		craft->getWeapons()->at(slot) = cw;
	}
	craft->checkup();
}

// soldier_rank payload: { soldierId, rank }. a manual promotion
// or demotion (SoldierRankState) keeps vanilla's local write and submits the result as an
// absolute end-state. HOST: when the rank differs, re-run the vanilla openings rule against
// the host's world and apply or keep it; ALWAYS write the resolved rank into the payload
// (the buy idiom: the broadcast carries it). REPLICA (the initiator included): adopt the
// payload's rank. A lost race for the last opening is undone by the host's result.
bool soldierRankValidate(Game* game, const Json::Value& payload, Base* base, int seat,
                         int64_t& cost, std::string& failReason)
{
	cost = 0;
	if (!base) { failReason = "base not found"; return false; }
	Soldier* s = findSoldier(base, payload.get("soldierId", -1).asInt());
	if (!s) { failReason = "soldier not found"; return false; }
	if (!soldierOrderOwnerOk(game, s, seat)) { failReason = "STR_COOP_NOT_YOUR_SOLDIER"; return false; }
	int rank = payload.get("rank", -1).asInt();
	if (rank < (int)RANK_ROOKIE || rank > (int)RANK_COMMANDER) { failReason = "bad rank"; return false; }
	return true;
}
void soldierRankApply(Game* game, Json::Value& payload, Base* base, int /*seat*/)
{
	if (!base) return;
	Soldier* s = findSoldier(base, payload.get("soldierId", -1).asInt());
	int rank = payload.get("rank", -1).asInt();
	if (!s || rank < (int)RANK_ROOKIE || rank > (int)RANK_COMMANDER) return;
	if (connectionTCP::getHost())
	{
		SavedGame* save = game ? game->getSavedGame() : nullptr;
		if (save && s->getRank() != (SoldierRank)rank
			&& PromotionOpenings(promotionSoldiers(game, s), game->getMod()).isManualPromotionPossible(s, (SoldierRank)rank))
			s->setRank((SoldierRank)rank);
		payload["rank"] = (int)s->getRank(); // the resolved rank rides the broadcast
	}
	else
	{
		s->setRank((SoldierRank)rank);
	}
}

// soldier_nationality payload: { soldierId, nationality }. the flag on the
// soldier screen (SoldierInfoState::btnFlagClick) keeps vanilla's local write and submits the
// result as an absolute end-state; both roles set it (last-write-wins, like soldier_rename).
bool soldierNationalityValidate(Game* game, const Json::Value& payload, Base* base, int seat,
                                int64_t& cost, std::string& failReason)
{
	cost = 0;
	if (!base) { failReason = "base not found"; return false; }
	Soldier* s = findSoldier(base, payload.get("soldierId", -1).asInt());
	if (!s) { failReason = "soldier not found"; return false; }
	if (!soldierOrderOwnerOk(game, s, seat)) { failReason = "STR_COOP_NOT_YOUR_SOLDIER"; return false; }
	if (payload.get("nationality", -1).asInt() < 0) { failReason = "bad nationality"; return false; }
	return true;
}
void soldierNationalityApply(Game* /*game*/, Json::Value& payload, Base* base, int /*seat*/)
{
	if (!base) return;
	Soldier* s = findSoldier(base, payload.get("soldierId", -1).asInt());
	int nationality = payload.get("nationality", -1).asInt();
	if (s && nationality >= 0) s->setNationality(nationality);
}

// soldier_voice payload: { soldierId, voice }. a voice set picked outside a battle (SoldierVoiceState, opened from the
// soldier screen or the base equipment screen) keeps vanilla's local write and submits the soldier's voice as an
// absolute end-state; both roles set it (last-write-wins, like soldier_nationality). Own soldiers only; a voice set the
// mod does not define is refused.
bool soldierVoiceValidate(Game* game, const Json::Value& payload, Base* base, int seat,
                          int64_t& cost, std::string& failReason)
{
	cost = 0;
	if (!base) { failReason = "base not found"; return false; }
	Soldier* s = findSoldier(base, payload.get("soldierId", -1).asInt());
	if (!s) { failReason = "soldier not found"; return false; }
	if (!separateSoldierOwnerOk(game, s, seat)) { failReason = "STR_COOP_NOT_YOUR_SOLDIER"; return false; }
	if (game->getSavedGame()->getCampaignType() != CoopCampaignType::Separate && s->getOwnerPlayerId() != seat)
		{ failReason = "not your soldier"; return false; } // own soldiers only
	if (!game->getMod()->getVoiceSet(payload.get("voice", "").asString(), false)) { failReason = "unknown voice set"; return false; }
	return true;
}
void soldierVoiceApply(Game* game, Json::Value& payload, Base* base, int /*seat*/)
{
	if (!base || !game) return;
	Soldier* s = findSoldier(base, payload.get("soldierId", -1).asInt());
	const std::string voice = payload.get("voice", "").asString();
	if (s && game->getMod()->getVoiceSet(voice, false)) s->setVoiceSetType(voice);
}

// soldier_look payload: { soldierId, gender, look, lookVariant }. the look picked in the base equipment screen
// (SoldierAvatarState) keeps vanilla's local write and submits it as an absolute end-state; both roles set it
// (last-write-wins). Own soldiers only, as soldier_voice.
bool soldierLookValidate(Game* game, const Json::Value& payload, Base* base, int seat,
                         int64_t& cost, std::string& failReason)
{
	cost = 0;
	if (!base) { failReason = "base not found"; return false; }
	Soldier* s = findSoldier(base, payload.get("soldierId", -1).asInt());
	if (!s) { failReason = "soldier not found"; return false; }
	if (s->getOwnerPlayerId() != seat) { failReason = "STR_COOP_NOT_YOUR_SOLDIER"; return false; }
	const int gender = payload.get("gender", -1).asInt();
	const int look = payload.get("look", -1).asInt();
	const int variant = payload.get("lookVariant", -1).asInt();
	if ((gender != GENDER_MALE && gender != GENDER_FEMALE) || look < LOOK_BLONDE || look > LOOK_AFRICAN
		|| variant < 0 || variant >= RuleSoldier::LookVariantMax)
		{ failReason = "unknown look"; return false; }
	return true;
}
void soldierLookApply(Game* /*game*/, Json::Value& payload, Base* base, int /*seat*/)
{
	if (!base) return;
	Soldier* s = findSoldier(base, payload.get("soldierId", -1).asInt());
	if (!s) return;
	s->setGender((SoldierGender)payload.get("gender", (int)s->getGender()).asInt());
	s->setLook((SoldierLook)payload.get("look", (int)s->getLook()).asInt());
	s->setLookVariant(payload.get("lookVariant", s->getLookVariant()).asInt());
}

// craft_rename payload: { craftId, craftType, name }, name "" = the craft's default name. craft_skin payload:
// { craftId, craftType, skin }. Both keep vanilla's local write (CraftInfoState) and carry an absolute end-state for a
// craft of the command's base; both roles set it (last-write-wins, like base_rename).
bool craftRenameValidate(Game* /*game*/, const Json::Value& payload, Base* base, int /*seat*/,
                         int64_t& cost, std::string& failReason)
{
	cost = 0;
	if (base && findCraft(base, payload.get("craftId", -1).asInt(), payload.get("craftType", "").asString())) return true;
	failReason = "craft not found";
	return false;
}
void craftRenameApply(Game* /*game*/, Json::Value& payload, Base* base, int /*seat*/)
{
	if (!base) return;
	Craft* craft = findCraft(base, payload.get("craftId", -1).asInt(), payload.get("craftType", "").asString());
	if (craft) craft->setName(payload.get("name", "").asString());
}
bool craftSkinValidate(Game* /*game*/, const Json::Value& payload, Base* base, int /*seat*/,
                       int64_t& cost, std::string& failReason)
{
	cost = 0;
	Craft* craft = !base ? nullptr : findCraft(base, payload.get("craftId", -1).asInt(), payload.get("craftType", "").asString());
	if (!craft) { failReason = "craft not found"; return false; }
	const int skin = payload.get("skin", -1).asInt();
	if (skin < 0 || skin > craft->getRules()->getMaxSkinIndex()) { failReason = "unknown skin"; return false; }
	return true;
}
void craftSkinApply(Game* /*game*/, Json::Value& payload, Base* base, int /*seat*/)
{
	if (!base) return;
	Craft* craft = findCraft(base, payload.get("craftId", -1).asInt(), payload.get("craftType", "").asString());
	if (craft) craft->setSkinIndex(payload.get("skin", 0).asInt());
}

// target_rename payload: { targetType: "site"|"abase"|"waypoint", targetId, targetMarker, name }, name "" = the default
// name; baseId -1 (no base). The name typed on a target's globe window (TargetInfoState) keeps vanilla's local write and
// is an absolute end-state; any player names any target, last write wins.
Target* resolveNamedTarget(Game* game, const Json::Value& p)
{
	const std::string type = p.get("targetType", "").asString();
	if (type == "site" || type == "abase") return resolveOrderTarget(game, p);
	if (type == "waypoint" && game->getSavedGame())
		for (auto* w : *game->getSavedGame()->getWaypoints())
			if (w->getId() == p.get("targetId", -1).asInt()) return w;
	return nullptr;
}
bool targetRenameValidate(Game* game, const Json::Value& payload, Base* /*base*/, int /*seat*/,
                          int64_t& cost, std::string& failReason)
{
	cost = 0;
	if (resolveNamedTarget(game, payload)) return true;
	failReason = "target not found";
	return false;
}
void targetRenameApply(Game* game, Json::Value& payload, Base* /*base*/, int /*seat*/)
{
	if (Target* target = resolveNamedTarget(game, payload)) target->setName(payload.get("name", "").asString());
}

// soldier_psi_training payload: { soldierId, psi }.
// a psi allocation (AllocatePsiTrainingState)
// keeps vanilla's local write and submits the soldier's flags as an absolute end-state. The host refuses a
// soldier the sending seat does not own. HOST: re-run vanilla's gates against the host's world,
// apply or keep, and ALWAYS write the resolved flags into the payload (the broadcast carries them).
// REPLICA (the initiator included): adopt the payload's flags. A lost race for the last place is undone.
bool soldierPsiTrainingValidate(Game* /*game*/, const Json::Value& payload, Base* base, int seat,
                                int64_t& cost, std::string& failReason)
{
	cost = 0;
	if (!base) { failReason = "base not found"; return false; }
	Soldier* s = findSoldier(base, payload.get("soldierId", -1).asInt());
	if (!s) { failReason = "soldier not found"; return false; }
	if (s->getOwnerPlayerId() != seat) { failReason = "not your soldier"; return false; } // own soldiers only
	return true;
}
void soldierPsiTrainingApply(Game* game, Json::Value& payload, Base* base, int /*seat*/)
{
	if (!base) return;
	Soldier* s = findSoldier(base, payload.get("soldierId", -1).asInt());
	if (!s) return;
	bool psi = payload.get("psi", false).asBool();
	if (connectionTCP::getHost())
	{
		// vanilla's gates (AllocatePsiTrainingState :492-502) against the HOST's world
		if (psi && !s->isInPsiTraining()
			&& (s->getRules()->getTrainingStatCaps().psiSkill <= 0 || s->isFullyPsiTrained()
				|| base->getUsedPsiLabs() >= base->getAvailablePsiLabs()))
			psi = false;
		s->setPsiTraining(psi);
		payload["psi"] = s->isInPsiTraining(); // the resolved flag rides the broadcast
	}
	else
	{
		s->setPsiTraining(psi);
	}
	// both roles: the stat string with THIS machine's psiStrengthEval (AllocatePsiTrainingState::btnOkClick)
	if (game && game->getSavedGame())
		s->calcStatString(game->getMod()->getStatStrings(), Options::psiStrengthEval &&
			game->getSavedGame()->isResearched(game->getMod()->getPsiRequirements()));
}

// soldier_armor payload: { soldierId, armor }. baseId = the soldier's base index.
// End-state = which armor the soldier wears (identity swap, last-write-wins - the
// "model the payload to the state, not literally a count" adaptation). Mirrors
// SoldierArmorState / CraftArmorState: return the old armor's store item + consume
// the new one against the shared stores.
// Separate Campaign: a player changes only their own soldier's armor,
// also at another player's base, where the armor comes from that base's stores.
bool soldierArmorValidate(Game* game, const Json::Value& payload, Base* base, int seat,
                          int64_t& cost, std::string& failReason)
{
	cost = 0;
	if (!base) { failReason = "base not found"; return false; }
	Soldier* s = findSoldier(base, payload.get("soldierId", -1).asInt());
	if (!s) { failReason = "soldier not found"; return false; }
	if (!separateSoldierOwnerOk(game, s, seat))
		{ failReason = "STR_COOP_NOT_YOUR_SOLDIER"; return false; }
	Armor* next = game->getMod()->getArmor(payload.get("armor", "").asString(), false);
	if (!next) { failReason = "unknown armor"; return false; }
	// The armor screen offers a stored armor only while the base holds one (or
	// the soldier's current armor uses the same store item); a stale replica can
	// still ask for the last one twice.
	SavedGame* save = game->getSavedGame();
	if (save && save->getMonthsPassed() != -1 && next != s->getArmor()
		&& next->getStoreItem() && next->getStoreItem() != s->getArmor()->getStoreItem()
		&& base->getStorageItems()->getItem(next->getStoreItem()) < 1)
		{ failReason = "armor not in base stores"; return false; }

	// issue #121: re-run the client's craft-space gate (SoldierArmorState::lstArmorClick)
	// against the host-authoritative world. If the soldier rides a craft, a larger armor
	// must still fit; the client gate can pass on a stale replica view, so the host is the
	// backstop that keeps a shared craft from being pushed over capacity.
	Craft* craft = s->getCraft();
	if (craft && !craft->validateArmorChange(s->getArmor()->getSize(), next->getSize()))
	{ failReason = "STR_NOT_ENOUGH_CRAFT_SPACE"; return false; }
	if (s->getOwnerPlayerId() != seat) { failReason = "not your soldier"; return false; } // own soldiers only
	return true;
}

void soldierArmorApply(Game* game, Json::Value& payload, Base* base, int /*seat*/)
{
	if (!base) return;
	Soldier* s = findSoldier(base, payload.get("soldierId", -1).asInt());
	Armor* next = game->getMod()->getArmor(payload.get("armor", "").asString(), false);
	if (!s || !next) return;
	Armor* prev = s->getArmor();
	if (prev == next) return; // idempotent
	// Store bookkeeping only in a live campaign (monthsPassed != -1), matching the
	// UI screens; pre-game (new battle) never touches stores.
	SavedGame* save = game->getSavedGame();
	if (save && save->getMonthsPassed() != -1)
	{
		if (prev->getStoreItem()) base->getStorageItems()->addItem(prev->getStoreItem());
		if (next->getStoreItem()) base->getStorageItems()->removeItem(next->getStoreItem());
	}
	s->setArmor(next, true);
	if (payload.get("tmpl", false).asBool()) return; // a template's armor change leaves the last-selected armor (vanilla)
	if (save) save->setLastSelectedArmor(next->getType());
}

// ---- soldier_equip - a SHARED base equipment screen's OK --------------------------------------------------------
// payload: { soldiers: [{id, layout, personal, personalArmor}] }, baseId = the screen's base. layout / personal = the soldier's equipment
// layout and personal layout as vanilla's own save writes them (Soldier.cpp :381-:386; EquipmentLayoutItem::save) under key "l";
// personalArmor = the personal layout's armor type ("" = none). Player-origin from either seat at its base-screen OK: one entry per OWN
// soldier whose record changed. The host writes an entry only for a soldier the sending seat owns and broadcasts its
// own record for any other entry; a replica adopts every entry. No stores move here (option ON's craft moves are committed separately).
Json::Value g_baseEquipMark(Json::nullValue); // the open base screen's records {base: index, soldiers: {"<id>": record}}

std::string equipYaml(const std::vector<EquipmentLayoutItem*>& layout)
{
	if (layout.empty()) return std::string(); // "" = an empty layout (never parsed)
	YAML::YamlRootNodeWriter w;
	w.setAsMap();
	w.write("l", layout, [](YAML::YamlNodeWriter& n, EquipmentLayoutItem* i) { i->save(n.write()); });
	return w.emit().yaml;
}

// Vanilla's own load (Soldier.cpp :243-:251) of an equipYaml string into @a out (emptied first); an item this mod cannot load is skipped.
void equipFromYaml(Game* game, const std::string& yaml, std::vector<EquipmentLayoutItem*>& out)
{
	for (auto* li : out) delete li;
	out.clear();
	if (yaml.empty()) return;
	try
	{
		YAML::YamlRootNodeReader reader(YAML::YamlString{yaml}, "soldierEquip");
		for (const auto& n : reader["l"].children())
		{
			try { out.push_back(new EquipmentLayoutItem(n, game->getMod())); }
			catch (const std::exception& e) { Log(LOG_ERROR) << "[SHARED] soldier_equip: layout item not loaded: " << e.what(); }
		}
	}
	catch (const std::exception& e) { Log(LOG_ERROR) << "[SHARED] soldier_equip: layout not read: " << e.what(); }
}

Json::Value soldierEquipRecord(Soldier* s)
{
	Json::Value r(Json::objectValue);
	r["id"] = s->getId();
	r["layout"] = equipYaml(*s->getEquipmentLayout());
	r["personal"] = equipYaml(*s->getPersonalEquipmentLayout());
	r["personalArmor"] = s->getPersonalEquipmentArmor() ? s->getPersonalEquipmentArmor()->getType() : std::string();
	r["name"] = s->getName(); // a rename typed on the base screen rides the record
	return r;
}

// Writes the present fields of record @a r into @a s.
void soldierEquipAdopt(Game* game, Soldier* s, const Json::Value& r)
{
	if (r.isMember("layout")) equipFromYaml(game, r["layout"].asString(), *s->getEquipmentLayout());
	if (r.isMember("personal")) equipFromYaml(game, r["personal"].asString(), *s->getPersonalEquipmentLayout());
	if (r.isMember("personalArmor")) s->setPersonalEquipmentArmor(game->getMod()->getArmor(r["personalArmor"].asString(), false));
	if (r.isMember("name")) s->setName(r["name"].asString());
}

bool soldierEquipValidate(Game* /*game*/, const Json::Value& payload, Base* base, int /*seat*/,
                          int64_t& cost, std::string& failReason)
{
	cost = 0;
	if (!base) { failReason = "base not found"; return false; }
	if (!payload["soldiers"].isArray()) { failReason = "soldier not found"; return false; }
	return true;
}

void soldierEquipApply(Game* game, Json::Value& payload, Base* base, int seat)
{
	if (!game || !base) return;
	const bool host = connectionTCP::getHost();
	const int bi = baseIndex(game, base);
	const bool marked = g_baseEquipMark.isObject() && g_baseEquipMark.get("base", -1).asInt() == bi;
	Json::Value resolved(Json::arrayValue);
	int adopted = 0, kept = 0;
	for (const auto& r : payload["soldiers"])
	{
		Soldier* s = findSoldier(base, r.get("id", -1).asInt());
		if (!s) continue; // not at this base (any more): left out of the broadcast
		if (host && s->getOwnerPlayerId() != seat)
		{
			resolved.append(soldierEquipRecord(s)); // not the sender's soldier - the host's record rides instead
			++kept;
			continue;
		}
		soldierEquipAdopt(game, s, r);
		resolved.append(r);
		++adopted;
		if (marked) g_baseEquipMark["soldiers"][std::to_string(s->getId())] = soldierEquipRecord(s); // an open screen keeps it
	}
	if (host) payload["soldiers"] = resolved;
	Log(LOG_INFO) << "[SHARED] soldier_equip: " << adopted << " adopted, " << kept << " kept by the host, base " << bi;
}

// a rename applied while a base screen is open (the partner's soldier_rename) refreshes that soldier's name in the open
// screen's mark, so the screen's OK does not put the old name back (the open screen's refresh rule, the name field only).
void baseEquipMarkName(Soldier* s)
{
	if (!s || !g_baseEquipMark.isObject()) return;
	const std::string key = std::to_string(s->getId());
	if (g_baseEquipMark["soldiers"].isMember(key)) g_baseEquipMark["soldiers"][key]["name"] = s->getName();
}

// ---- craft_deployment - a craft type's generic deployment (the Ufopaedia craft preview's save) ----------
// payload: { craftType, saved, positions [[x, y, z, dir], ...] (saved only) }, baseId -1 (no base; base_new's precedent). Player-origin from
// either seat right after vanilla's own local save or delete (SavedBattleGame::saveDummyCraftDeployment); both roles repeat vanilla's write:
// the crafts of that type lose their own custom deployment, then the type's entry is written or erased.
// SHARED: one entry per type for both players, every craft of the type is reset, last write wins.
// Separate: the entry is the sending player's own. Only that player's crafts are reset; the machine of that player writes it in the
// world's own map, and a non-host player's entry is also kept in its profile (both machines hold the profile, the host's save keeps it).
// A client keeps the host's entry in the host's profile, to know where a crew stands in a craft at the host's base.
bool craftDeploymentValidate(Game* game, const Json::Value& payload, Base* /*base*/, int seat,
                             int64_t& cost, std::string& failReason)
{
	cost = 0;
	if (game->getSavedGame() && game->getSavedGame()->isSeparateSingleWorld() && connectionTCP::seatName(seat).empty())
	{
		failReason = "Craft deployment from an unknown player.";
		return false;
	}
	return game->getMod()->getCraft(payload.get("craftType", "").asString(), false) != nullptr; // a refusal reads "rejected"
}

void craftDeploymentApply(Game* game, Json::Value& payload, Base* /*base*/, int seat)
{
	SavedGame* sg = game ? game->getSavedGame() : nullptr;
	const RuleCraft* rule = sg ? game->getMod()->getCraft(payload.get("craftType", "").asString(), false) : nullptr;
	if (!rule) return;
	const bool separate = sg->isSeparateSingleWorld();
	const std::string owner = separate ? connectionTCP::seatName(seat) : std::string();
	for (auto* xbase : *sg->getBases())
		if (!separate || xbase->isOwnedByPlayer(owner))
			for (auto* xcraft : *xbase->getCrafts())
				if (xcraft->getRules() == rule) xcraft->resetCustomDeployment(); // vanilla: a type deployment invalidates every craft's own one
	const bool saved = payload.get("saved", false).asBool();
	const Json::Value positions = payload.get("positions", Json::Value(Json::arrayValue));
	RuleCraftDeployment deploy;
	for (const auto& p : positions)
		if (p.isArray() && p.size() == 4) deploy.push_back({ p[0].asInt(), p[1].asInt(), p[2].asInt(), p[3].asInt() });
	auto write = [&](std::map<std::string, RuleCraftDeployment>& data)
	{
		if (!saved)
			data.erase(rule->getType());
		else
			data[rule->getType()] = deploy;
	};
	// coop: a co-op Separate player keeps its deployments in its profile; a PvP campaign keeps one set, the world's own
	const bool profiles = sg->isSeparateCoopCampaign();
	if (!profiles || seat == connectionTCP::localSeat())
		write(sg->getCustomRuleCraftDeployments());
	if (profiles && (seat > 0 || !connectionTCP::getServerOwner()))
	{
		SeparateEcon::CampaignData& campaign = sg->getSeparateCampaign();
		campaign.ensurePlayers(std::vector<std::string>{ owner });
		if (SeparateEcon::CampaignData::PlayerState* profile = campaign.getPlayer(owner))
			write(profile->craftDeployments);
	}
	Log(LOG_INFO) << "[SHARED] craft_deployment: " << rule->getType() << (saved ? " saved, " : " deleted, ") << positions.size() << " position(s)"
		<< (separate ? ", player " + owner : std::string());
}

// soldier_training payload: { kind: "martial" | "psi", soldiers: [{ id, training,
// queued }] }. baseId = the soldiers' base. The training screens send the flags a
// click or assign-all / de-assign-all sets; the host runs the training, so the
// flags live in its world. Both campaigns: only the requester's own soldiers
// (Separate also at another player's base). The checks are the screen's: no
// training for a fully trained soldier, a wounded one is only queued (martial),
// and the base must have the room. Separate refuses a change that fails them.
// SHARED settles them in the host's apply instead: a change the screen allowed
// against an older world (the last place taken meanwhile) is undone there with
// no refusal, and the settled flags go to every machine.
bool soldierTrainingValidate(Game* game, const Json::Value& payload, Base* base, int seat,
                             int64_t& cost, std::string& failReason)
{
	cost = 0;
	if (!base) { failReason = "base not found"; return false; }
	const std::string kind = payload.get("kind", "").asString();
	if (kind != "martial" && kind != "psi") { failReason = "unknown training"; return false; }
	const bool psi = kind == "psi";
	const bool shared = game && game->getCoopMod() && game->getCoopMod()->isSharedCampaign();
	const Json::Value& soldiers = payload["soldiers"];
	if (!soldiers.isArray() || soldiers.empty()) { failReason = "no soldiers"; return false; }
	int added = 0;
	int removed = 0;
	for (const auto& entry : soldiers)
	{
		Soldier* s = findSoldier(base, entry.get("id", -1).asInt());
		if (!s) { failReason = "soldier not found"; return false; }
		if (s->getOwnerPlayerId() != seat)
			{ failReason = "STR_COOP_NOT_YOUR_SOLDIER"; return false; }
		if (shared) continue; // the host's apply settles the screen's checks
		const bool training = entry.get("training", false).asBool();
		const bool now = psi ? s->isInPsiTraining() : s->isInTraining();
		if (training && !now)
		{
			const bool trainable = psi
				? s->getRules()->getTrainingStatCaps().psiSkill > 0 && !s->isFullyPsiTrained()
				: !s->isFullyTrained() && !s->isWounded();
			if (!trainable) { failReason = "soldier cannot train"; return false; }
			++added;
		}
		else if (!training && now) ++removed;
		if (!psi && entry.get("queued", false).asBool() && s->isFullyTrained())
			{ failReason = "soldier cannot train"; return false; }
	}
	const int used = psi ? base->getUsedPsiLabs() : base->getUsedTraining();
	const int room = psi ? base->getAvailablePsiLabs() : base->getAvailableTraining();
	if (added > 0 && used - removed + added > room)
		{ failReason = "no free training space"; return false; }
	return true;
}

void soldierTrainingApply(Game* game, Json::Value& payload, Base* base, int /*seat*/)
{
	if (!base) return;
	const bool psi = payload.get("kind", "").asString() == "psi";
	if (connectionTCP::getHost() && game && game->getCoopMod() && game->getCoopMod()->isSharedCampaign())
	{
		// SHARED: settle the screen's checks against the host's world before the apply below,
		// changes that add nobody first so a place they free can be filled; the settled flags
		// are written into the payload that goes to every machine.
		for (int pass = 0; pass < 2; ++pass)
		{
			for (auto& entry : payload["soldiers"])
			{
				Soldier* s = findSoldier(base, entry.get("id", -1).asInt());
				if (!s) continue;
				const bool adds = entry.get("training", false).asBool()
					&& !(psi ? s->isInPsiTraining() : s->isInTraining());
				if (adds != (pass == 1)) continue;
				if (adds)
				{
					const bool trainable = psi
						? s->getRules()->getTrainingStatCaps().psiSkill > 0 && !s->isFullyPsiTrained()
						: !s->isFullyTrained() && !s->isWounded();
					const int used = psi ? base->getUsedPsiLabs() : base->getUsedTraining();
					const int room = psi ? base->getAvailablePsiLabs() : base->getAvailableTraining();
					if (!trainable || used >= room) entry["training"] = false;
				}
				if (!psi && entry.get("queued", false).asBool() && s->isFullyTrained()) entry["queued"] = false;
				if (psi) s->setPsiTraining(entry.get("training", false).asBool());
				else s->setTraining(entry.get("training", false).asBool());
			}
		}
	}
	for (const auto& entry : payload["soldiers"])
	{
		Soldier* s = findSoldier(base, entry.get("id", -1).asInt());
		if (!s) continue;
		if (psi)
		{
			s->setPsiTraining(entry.get("training", false).asBool());
			// both roles: the stat string with THIS machine's psiStrengthEval (AllocatePsiTrainingState::btnOkClick)
			if (game && game->getSavedGame())
				s->calcStatString(game->getMod()->getStatStrings(), Options::psiStrengthEval &&
					game->getSavedGame()->isResearched(game->getMod()->getPsiRequirements()));
		}
		else
		{
			s->setTraining(entry.get("training", false).asBool());
			s->setReturnToTrainingWhenHealed(entry.get("queued", false).asBool());
		}
	}
}

// ---- equip_template - a SHARED template save ------------------------------------
// payload: { kind: "layout" | "loadout", index, name, layout + armor (kind layout: the slot's equipYaml and armor type) | items {type: count}
// (kind loadout) }, baseId = the saving screen's base. Player-origin from either seat right after vanilla's own local save; the whole slot
// travels and both roles write it, so the one shared world keeps ONE template set (last write wins). No store, soldier or craft is touched.
bool equipTemplateValidate(Game* /*game*/, const Json::Value& payload, Base* base, int /*seat*/,
                           int64_t& cost, std::string& failReason)
{
	cost = 0;
	if (!base) { failReason = "base not found"; return false; }
	const std::string kind = payload.get("kind", "").asString();
	const int index = payload.get("index", -1).asInt();
	if (kind == "layout") return index >= 0 && index < SavedGame::MAX_EQUIPMENT_LAYOUT_TEMPLATES; // a refusal reads "rejected"
	if (kind == "loadout") return index >= 0 && index < SavedGame::MAX_CRAFT_LOADOUT_TEMPLATES;
	return false;
}

void equipTemplateApply(Game* game, Json::Value& payload, Base* /*base*/, int /*seat*/)
{
	SavedGame* sg = game ? game->getSavedGame() : nullptr;
	if (!sg) return;
	const int index = payload.get("index", -1).asInt();
	const std::string kind = payload.get("kind", "").asString();
	if (kind == "layout" && index >= 0 && index < SavedGame::MAX_EQUIPMENT_LAYOUT_TEMPLATES)
	{
		equipFromYaml(game, payload.get("layout", "").asString(), *sg->getGlobalEquipmentLayout(index));
		sg->setGlobalEquipmentLayoutArmor(index, payload.get("armor", "").asString());
		sg->setGlobalEquipmentLayoutName(index, payload.get("name", "").asString());
	}
	else if (kind == "loadout" && index >= 0 && index < SavedGame::MAX_CRAFT_LOADOUT_TEMPLATES)
	{
		ItemContainer* tmpl = sg->getGlobalCraftLoadout(index);
		tmpl->clear();
		const Json::Value& items = payload["items"];
		for (const auto& type : items.getMemberNames())
			if (const RuleItem* rule = game->getMod()->getItem(type, false)) tmpl->addItem(rule, items[type].asInt());
		sg->setGlobalCraftLoadoutName(index, payload.get("name", "").asString());
	}
	Log(LOG_INFO) << "[SHARED] equip_template: " << kind << " " << index << " written";
}

// THIS machine's open option-ON staging window, null = closed: {base: index, crafts: [{craftId, craftType, items
// {type: count}}], seats {"<soldier id>": {craftId, craftType} or null}}. craftStageOpen opens it, craftStageClose commits and closes it,
// notifyWorldAdopted / resetSessionQueues drop it; while it is open verifyWorldChecksum skips this machine's check.
Json::Value g_craftStage(Json::nullValue);

// fac_disable { x, y, disabled }, baseId = the base index: the host re-checks vanilla's gate, applies and broadcasts the resolved flag; a replica adopts it.
bool facDisableValidate(Game* /*game*/, const Json::Value& payload, Base* base, int /*seat*/,
                        int64_t& cost, std::string& failReason)
{
	cost = 0;
	if (!base) { failReason = "base not found"; return false; }
	int x = payload.get("x", -1).asInt();
	int y = payload.get("y", -1).asInt();
	for (auto* f : *base->getFacilities())
		if (f->getX() == x && f->getY() == y && f->getRules()->isMindShield()) return true;
	failReason = "mind shield not found";
	return false;
}
void facDisableApply(Game* /*game*/, Json::Value& payload, Base* base, int /*seat*/)
{
	if (!base) return;
	int x = payload.get("x", -1).asInt();
	int y = payload.get("y", -1).asInt();
	BaseFacility* fac = nullptr;
	for (auto* f : *base->getFacilities())
		if (f->getX() == x && f->getY() == y) { fac = f; break; }
	if (!fac || !fac->getRules()->isMindShield()) return;
	if (connectionTCP::getHost())
	{
		if (fac->getBuildTime() == 0) // vanilla's gate (BasescapeState::viewRightClick)
			fac->setDisabled(payload.get("disabled", false).asBool());
		payload["disabled"] = fac->getDisabled(); // the resolved flag rides the broadcast
	}
	else
	{
		fac->setDisabled(payload.get("disabled", false).asBool());
	}
}

// craft_weapon_disable { craftId, craftType, slot, disabled }: as fac_disable; the host also decides the craft re-check, never for a craft that is out.
bool craftWeaponDisableValidate(Game* game, const Json::Value& payload, Base* base, int /*seat*/,
                                int64_t& cost, std::string& failReason)
{
	cost = 0;
	if (!base) { failReason = "base not found"; return false; }
	Craft* craft = resolveOrderCraft(game, payload, base);
	if (!craft) { failReason = "craft not found"; return false; }
	int slot = payload.get("slot", -1).asInt();
	if (slot < 0 || slot >= (int)craft->getWeapons()->size() || !craft->getWeapons()->at(slot))
	{ failReason = "no weapon in slot"; return false; }
	return true;
}
void craftWeaponDisableApply(Game* game, Json::Value& payload, Base* base, int /*seat*/)
{
	if (!base) return;
	Craft* craft = resolveOrderCraft(game, payload, base);
	if (!craft) return;
	int slot = payload.get("slot", -1).asInt();
	if (slot < 0 || slot >= (int)craft->getWeapons()->size()) return;
	CraftWeapon* w = craft->getWeapons()->at(slot);
	if (!w) return;
	bool disabled = payload.get("disabled", false).asBool();
	bool checkup;
	if (connectionTCP::getHost())
	{
		// vanilla re-checks on enabling (CraftInfoState::btnWIconClick), a screen an out craft never reaches
		checkup = !disabled && craft->getStatus() != "STR_OUT";
		payload["checkup"] = checkup; // the host's decision rides the broadcast
	}
	else
	{
		checkup = payload.get("checkup", false).asBool();
	}
	w->setDisabled(disabled);
	if (checkup) craft->checkup();
}

// soldier_layout payload: { soldiers:[{ soldierId, soldierOwner, layout, personal,
// personalArmor }] }, baseId = the base whose inventory screen closed. layout and
// personal are serializeLayout() texts, each the soldier's ABSOLUTE end state
// (last-write-wins), so every machine adopts the same layouts. Without it a layout
// set on a replica never reached the host, which builds every battle.
// Separate Campaign: a player sets only their own soldiers' layouts, also at the
// other player's base, where the equipment comes from that base's stores. With the
// alternate craft equipment management the gear follows the layout between the
// soldier's craft and the stores, as vanilla's unseat / re-seat around the
// inventory screen moves it; the host's option decides and travels in the
// payload, so every machine moves the same items.
bool soldierLayoutValidate(Game* game, const Json::Value& payload, Base* base, int seat,
                           int64_t& cost, std::string& failReason)
{
	cost = 0;
	if (!base) { failReason = "base not found"; return false; }
	const Json::Value& list = payload["soldiers"];
	if (!list.isArray() || list.empty()) { failReason = "no soldiers"; return false; }
	for (const auto& entry : list)
	{
		Soldier* s = findSoldierAtBase(base, entry.get("soldierId", -1).asInt(),
			entry.get("soldierOwner", -1).asInt());
		if (!s) { failReason = "soldier not found"; return false; }
		if (!soldierOrderOwnerOk(game, s, seat))
			{ failReason = "STR_COOP_NOT_YOUR_SOLDIER"; return false; }
	}
	return true;
}

void soldierLayoutApply(Game* game, Json::Value& payload, Base* base, int /*seat*/)
{
	if (!base || !game->getSavedGame()) return;
	SavedGame* save = game->getSavedGame();
	if (isHost())
		payload["moveGear"] = save->isSeparateSingleWorld()
			&& Options::oxceAlternateCraftEquipmentManagement
			&& save->getMonthsPassed() != -1;
	const bool moveGear = payload.get("moveGear", false).asBool();
	for (const auto& entry : payload["soldiers"])
	{
		Soldier* s = findSoldierAtBase(base, entry.get("soldierId", -1).asInt(),
			entry.get("soldierOwner", -1).asInt());
		if (!s) continue;
		std::vector<EquipmentLayoutItem*> layout =
			deserializeLayout(game, entry.get("layout", "").asString());
		const Craft* craft = s->getCraft();
		const bool atHome = craft && craft->getStatus() != "STR_OUT" && craft->getBase() == base;
		s->replaceEquipmentLayout(layout, moveGear && atHome ? base : nullptr);
		if (entry.isMember("personal"))
		{
			std::vector<EquipmentLayoutItem*> personal =
				deserializeLayout(game, entry.get("personal", "").asString());
			Collections::deleteAll(*s->getPersonalEquipmentLayout());
			s->getPersonalEquipmentLayout()->swap(personal);
			const std::string armor = entry.get("personalArmor", "").asString();
			s->setPersonalEquipmentArmor(armor.empty() ? nullptr
				: game->getMod()->getArmor(armor, false));
		}
	}
}

// base_move payload: {}. baseId = the base the mini base strip moves one place
// left (a right-click in the strip). Commands name bases by index, so the move is a host
// command that every machine applies at the same point in the apply order.
bool baseMoveValidate(Game* game, const Json::Value& /*payload*/, Base* base, int /*seat*/,
                      int64_t& cost, std::string& failReason)
{
	cost = 0;
	if (!base) { failReason = "base not found"; return false; }
	if (baseMoveTarget(game, base) < 0) { failReason = "base cannot move left"; return false; }
	return true;
}

void baseMoveApply(Game* game, Json::Value& /*payload*/, Base* base, int /*seat*/)
{
	if (!base) return;
	const int from = baseIndex(game, base);
	const int to = baseMoveTarget(game, base);
	if (from < 0 || to < 0) return;
	auto& bases = *game->getSavedGame()->getBases();
	std::swap(bases[from], bases[to]);
}

// soldier_order payload: { order:[soldierId...] }. baseId = the base. The named
// soldiers take the places they hold together in the order in which the base's
// soldiers leave their craft; every other soldier keeps its place. Every player may
// order the soldiers of all players, at every base: that takes nothing from anybody.
// Ids no longer at the base are skipped, so a sack or arrival in flight cannot fail
// the move.
bool soldierOrderValidate(Game* /*game*/, const Json::Value& payload, Base* base, int /*seat*/,
                          int64_t& cost, std::string& failReason)
{
	cost = 0;
	if (!base) { failReason = "base not found"; return false; }
	if (!payload["order"].isArray()) { failReason = "no soldier order"; return false; }
	return true;
}

void soldierOrderApply(Game* /*game*/, Json::Value& payload, Base* base, int /*seat*/)
{
	if (!base || !payload["order"].isArray()) return;
	std::vector<int> ids;
	for (const auto& id : payload["order"]) ids.push_back(id.asInt());
	CrewOrder::change(base, ids);
}

// df_open applier (REPLICA only). The host publishes the FULL dogfight
// membership set + epoch on every change; the replica adopts it and reconciles its
// render-only windows (opens new tuples once their craft + UFO are replicated,
// closes departed ones). Payload: { epoch, dogfights:[ {craftId, craftType, ufoId,
// ufoIsAttacking} ] }. This REPLACES the old dogfightStartApply (initiator model).
void dfOpenApply(Game* game, Json::Value& payload, Base* /*base*/, int /*seat*/)
{
	if (connectionTCP::getHost()) return; // host owns its own DogfightState set
	GeoscapeState* gs = findGeoState(game);
	if (!gs) return; // no geoscape (sub-screen/battle): reconcile when it returns
	gs->sharedApplyDogfightMembership(payload["dogfights"], payload.get("epoch", 0).asInt());
}

// df_cmd applier (HOST only). A replica emits df_cmd on the reliable FIFO
// shared_cmd lane when any player presses a stance / weapon / disengage / self-destruct
// button on a replica-view dogfight; the host drives its authoritative DogfightState
// through the SAME lane the local UI uses, arbitrated in g_cmdQ receive-order
// (last-received-wins). Epoch guard (6): the (craftId,ufoId) must still be a live host
// dogfight, else the command is a stale pre-reshuffle order and is dropped (logged
// once). Payload: { craftId, craftType, ufoId, action, arg }. Minimize is NOT sent here
// (per-machine VIEW state, 4). The uniform shared_apply echo to replicas is a no-op
// (this applier early-returns off-host).
void dfCmdApply(Game* game, Json::Value& payload, Base* /*base*/, int /*seat*/)
{
	if (!connectionTCP::getHost()) return; // host applies; a replica ignores the echo
	GeoscapeState* gs = findGeoState(game);
	if (!gs) return;
	int craftId = payload.get("craftId", -1).asInt();
	int baseId = payload.get("baseId", -1).asInt();
	int ufoId = payload.get("ufoId", -1).asInt();
	std::string craftType = payload.get("craftType", "").asString();
	std::string action = payload.get("action", "").asString();
	int arg = payload.get("arg", -1).asInt();
	if (!gs->sharedApplyDogfightCmd(baseId, craftId, ufoId, craftType, action, arg))
	{
		static bool warned = false;
		if (!warned)
		{
			warned = true;
			Log(LOG_INFO) << "[SHARED] df_cmd dropped (stale/unknown membership): craft "
				<< craftId << " ufo " << ufoId << " action '" << action << "' (logged once)";
		}
	}
}

// ---- The landing broker ---------------------------------------------
// land_prompt payload: { craftId, craftType, initiatorSeat, shade, number, answered }.
// Host-origin (simAccept; applier replica-only). SHARED asks every player, SEPARATE the
// craft's owner. The host sends it again while an answer is missing, so it may name a
// question this player has answered (number, answered) or still has open.
// Battle authority is untouched - if the answers say yes, the HOST still generates the battle.
void landPromptApply(Game* game, Json::Value& payload, Base* base, int /*seat*/)
{
	if (connectionTCP::getHost()) return; // the host pops its own copy directly
	Craft* craft = resolveOrderCraft(game, payload, base);
	if (game && game->getCoopMod() && game->getCoopMod()->isSeparateCampaign()
		&& !SeparateEcon::ownsCraft(game, craft))
		return;
	GeoscapeState* gs = findGeoState(game);
	// The dialog renders the destination's name, so a replica that has not yet
	// replicated the target (or is not on the geoscape) cannot ask now. The host
	// sends the question again.
	if (!craft || !craft->getDestination() || !gs)
	{
		return;
	}
	const int number = payload.get("number", 0).asInt();
	bool answered = gs->hasAnsweredLanding(number); // the answer is on its way
	for (const Json::Value& seat : payload["answered"])
		answered = answered || seat.asInt() == connectionTCP::localSeat();
	if (answered)
		return;
	if (ConfirmLandingState* open = gs->landingWindow(craft))
	{
		open->setQuestion(number);
		return;
	}
	// coop: the X-COM player already answered and waits in the "Waiting for" box for the host's battle
	for (State* st : game->getStates())
		if (CoopState* hold = dynamic_cast<CoopState*>(st))
			if (hold->getStateCode() == 3)
				return;
	// Textures are null on purpose: this dialog only ASKS. It never runs
	// checkStartingCondition or the battle generator (its broker branch submits
	// land_reply instead), and the only thing it draws from the host's world is
	// the day/night shade, which rides the payload.
	ConfirmLandingState* window = new ConfirmLandingState(craft, nullptr, nullptr,
		payload.get("shade", 0).asInt(), true /*sharedBroker*/);
	window->setQuestion(number);
	gs->popup(window);
}

// land_reply payload: { craftId, craftType, yes, patrol }. Client -> host; the
// applier is HOST-ONLY (the host owns the consequence, and it is the only machine
// that can generate the authoritative battle).
void landReplyApply(Game* game, Json::Value& payload, Base* base, int seat)
{
	if (!connectionTCP::getHost()) return;
	Craft* craft = resolveOrderCraft(game, payload, base);
	GeoscapeState* gs = findGeoState(game);
	const bool yes = payload.get("yes", false).asBool();
	const bool patrol = payload.get("patrol", false).asBool();
	// coop: when the host plays the aliens on one world, an X-COM landing starts while the alien player's globe is on
	// top (its own screens stop the world); until then the answer waits there. A NO starts nothing and applies now.
	const bool alienHost = yes && game->getSavedGame() && game->getSavedGame()->pvpOneWorldAlienHere();
	if (!craft || !gs)
	{
		if (alienHost)
			SeparateEcon::refuseXcomBattle(game, "");
		return;
	}
	if (alienHost)
	{
		gs->queueXcomBattleRequest(craft, false, yes, patrol);
		return;
	}
	gs->sharedLandingReply(craft, seat, yes, patrol);
}
void landCloseApply(Game* game, Json::Value& payload, Base* base, int /*seat*/)
{
	if (connectionTCP::getHost()) return; // the host closed its own copy in sharedLandingReply
	Craft* craft = resolveOrderCraft(game, payload, base);
	GeoscapeState* gs = findGeoState(game);
	if (craft && gs)
		gs->closeLandingWindows(craft);
}

// patrol_prompt: a craft reached a plain patrol waypoint on the host. Replica-only: the
// client's frozen sim never ran the arrival handler, so pop the "reached destination"
// alert and clear the now-stale destination line + orphan waypoint marker.
void patrolPromptApply(Game* game, Json::Value& payload, Base* base, int /*seat*/)
{
	if (connectionTCP::getHost()) return; // the host handled its own copy in time5Seconds
	Craft* craft = resolveOrderCraft(game, payload, base);
	GeoscapeState* gs = findGeoState(game);
	if (!craft || !gs) return;
	gs->clientCraftReachedWaypoint(craft);
}

// base_damaged payload: { ufoId, missileHit, facilities:[{type,x,y,buildTime}] }.
// Host-origin, replica-only apply.
//
// A missile-armed UFO that survives the base's defences bombards the base instead of
// landing: Base::damageFacilities() destroys/replaces facilities and the base SURVIVES
// (no battle at all). That runs in handleBaseDefense, which only the host reaches (the
// replica's geoscape sim is frozen), and BaseDestroyedState::btnOkClick returns early for
// a partial destruction - so nothing was ever broadcast and the client's copy of the ONE
// shared base kept the facilities the host had just lost.
//
// damageFacilities() is RNG-driven (WeightedOptions::choose), so a replica cannot re-roll
// it; the host sends the resulting layout as an ABSOLUTE end-state and the replica adopts
// it verbatim (same idiom as the equip commands).
// The other fields say what went with the facilities (baseLossesApply); a missing one changes nothing.
void baseLossesApply(Game* game, const Json::Value& payload, Base* base);
void baseDamagedApply(Game* game, Json::Value& payload, Base* base, int /*seat*/)
{
	if (connectionTCP::getHost()) return; // the host already applied its own roll
	if (!base) return;
	Mod* mod = game->getMod();
	SavedGame* save = game->getSavedGame();
	if (!mod || !save) return;

	// What the lost facilities took along, before the layout changes.
	baseLossesApply(game, payload, base);

	// Adopt the host's post-damage facility layout wholesale.
	auto* facs = base->getFacilities();
	for (auto* f : *facs) delete f;
	facs->clear();
	const Json::Value& jf = payload["facilities"];
	for (Json::ArrayIndex i = 0; i < jf.size(); ++i)
	{
		RuleBaseFacility* rule = mod->getBaseFacility(jf[i].get("type", "").asString(), false);
		if (!rule) continue;
		BaseFacility* f = new BaseFacility(rule, base);
		f->setX(jf[i].get("x", 0).asInt());
		f->setY(jf[i].get("y", 0).asInt());
		f->setBuildTime(jf[i].get("buildTime", 0).asInt());
		f->setAmmo(jf[i].get("ammo", 0).asInt());
		f->setDisabled(jf[i].get("disabled", false).asBool());
		f->setIfHadPreviousFacility(jf[i].get("hadPreviousFacility", false).asBool());
		facs->push_back(f);
	}
	auto* destroyed = base->getDestroyedFacilitiesCache(); // the window's list
	destroyed->clear();
	for (const auto& type : payload["destroyed"].getMemberNames())
		if (const RuleBaseFacility* rule = mod->getBaseFacility(type, false))
			(*destroyed)[rule] = payload["destroyed"][type].asInt();
	save->stopHuntingXcomCrafts(base);
	base->cleanupDefenses(true);

	// Same "base damaged but survived" dialog the host shows. Safe to pop the real one:
	// its OK handler returns early for a partial destruction and never erases the base.
	// Separate: only the base owner gets it.
	GeoscapeState* gs = findGeoState(game);
	if (!gs || !SeparateEcon::showBaseNotification(game, base)) return;
	Ufo* ufo = nullptr;
	const int ufoId = payload.get("ufoId", -1).asInt();
	for (auto* u : *save->getUfos())
		if (u->getId() == ufoId) { ufo = u; break; }
	gs->popup(new BaseDestroyedState(base, ufo, true, true));
}

// alien_base_found payload carries the complete target.  A freshly spawned base
// does not exist in a frozen replica yet, so discovery must be able to create it
// before applying the flag and popup.
// X-Com discovering an alien base is a shared-world MUTATION (setDiscovered), not just an
// alert, so it must not be rolled twice. The replica's time1MonthCoop used to run its OWN
// RNG::percent(chanceToDetectAlienBaseEachMonth) and pick its own base, so host and client
// could disagree about which base (if any) was found. The host now rolls alone and names
// the winner here.
// A replica's copy of the alien base a payload names. Alien base ids are counted per marker name, so the marker name is
// matched too. A replica may already hold the base under its coop id (a world stream or, for the alien player of a PvP
// campaign on one world, the position snapshot) while its display id was still 0.
AlienBase* findAlienBase(SavedGame* save, int id, const std::string& marker, int coopId)
{
	for (auto* ab : *save->getAlienBases())
		if ((ab->getId() == id && ab->getType() == marker) || (coopId != 0 && ab->_coop_alienbase_id == coopId)) return ab;
	return nullptr;
}

void alienBaseFoundApply(Game* game, Json::Value& payload, Base* /*base*/, int /*seat*/)
{
	if (connectionTCP::getHost()) return; // the host already applied its own roll
	SavedGame* save = game->getSavedGame();
	GeoscapeState* gs = findGeoState(game);
	if (!save || !gs) return;
	const int id = payload.get("alienBaseId", -1).asInt();
	AlienBase* found = findAlienBase(save, id, payload.get("type", "").asString(), payload.get("coopId", 0).asInt());
	if (!found)
	{
		const std::string deploymentName = payload.get("deployment", "").asString();
		AlienDeployment* deployment = game->getMod()->getDeployment(deploymentName, false);
		if (!deployment) return;
		found = new AlienBase(deployment, payload.get("startMonth", 0).asInt());
		found->setId(id);
		found->_coop_alienbase_id = payload.get("coopId", 0).asInt();
		// The alien player of a PvP campaign holds every alien base as a real one. The position snapshot brings
		// them, but a base found right after it appeared can be reported here first.
		found->_coop = !save->pvpOneWorldAlienHere();
		save->getAlienBases()->push_back(found);
	}
	found->setLongitude(payload.get("lon", 0.0).asDouble());
	found->setLatitude(payload.get("lat", 0.0).asDouble());
	found->setPactCountry(payload.get("pactCountry", "").asString());
	found->setAlienRace(payload.get("race", "").asString());
	found->setOwnerPlayerName(payload.get("ownerPlayerName", "").asString());
	found->setDiscovered(true);
	if (SeparateEcon::showsHostNotices(game))
		gs->popup(new AlienBaseState(found, gs));
}

// alien_bases payload: { changed: [{id, type, coopId, deployment, race, startMonth}], gone: [{id, type, coopId}] }, id and
// type as they were before the change. A base this machine does not know yet arrives whole with alien_base_found or a world
// stream. A gone base waits for flushGoneAlienBases, because a window may still hold it.
std::vector<Json::Value> g_goneAlienBases; // replica: entries of "gone" waiting for the geoscape

AlienBase* alienBaseOf(SavedGame* save, const Json::Value& entry)
{
	return findAlienBase(save, entry.get("id", -1).asInt(), entry.get("type", "").asString(), entry.get("coopId", 0).asInt());
}

void alienBasesApply(Game* game, Json::Value& payload, Base* /*base*/, int /*seat*/)
{
	if (connectionTCP::getHost() || !game->getSavedGame()) return; // the host's own step did it
	for (const auto& entry : payload["changed"])
		if (AlienBase* ab = alienBaseOf(game->getSavedGame(), entry))
		{
			if (AlienDeployment* deployment = game->getMod()->getDeployment(entry.get("deployment", "").asString(), false))
				ab->setDeployment(deployment);
			ab->setAlienRace(entry.get("race", ab->getAlienRace()).asString());
			ab->setStartMonth(entry.get("startMonth", ab->getStartMonth()).asInt());
		}
	for (const auto& entry : payload["gone"]) g_goneAlienBases.push_back(entry);
	Log(LOG_INFO) << "[SHARED] alien_bases: " << payload["changed"].size() << " changed, " << payload["gone"].size() << " gone";
}

// ---- generic informational-alert replication --------------------------------
// In SHARED only the host runs the geoscape sim, so EVERY informational popup it raises
// (UFO lost, low fuel, items arrived, new research possibilities, training finished, ...)
// is invisible to the clients. Rather than a bespoke shared_cmd per dialog, the host
// broadcasts ONE `alert` command naming the dialog class plus the ids/rule names needed to
// rebuild it, and this replica-only applier reconstructs and pops the real dialog.
// payload: { cls, msg, craftId, craftType, baseIdx, names[], ids[], flag }
//
// Only informational dialogs belong here - anything that also MUTATES the shared world
// (base defense, alien base spawns) needs real state mirroring, not just a popup.
// Craft ids count per craft type (SKYRANGER-1 and INTERCEPTOR-1 share id 1), so the
// craft is matched by type and id. An empty type (an older host) matches by id only.
static Craft* alertCraft(Game* game, int craftId, const std::string& craftType)
{
	if (craftId < 0 || !game->getSavedGame()) return nullptr;
	for (auto* b : *game->getSavedGame()->getBases())
		for (auto* c : *b->getCrafts())
			if (c->getId() == craftId && (craftType.empty() || c->getRules()->getType() == craftType)) return c;
	return nullptr;
}

void alertApply(Game* game, Json::Value& payload, Base* base, int /*seat*/)
{
	if (connectionTCP::getHost()) return; // the host already popped its own copy
	GeoscapeState* gs = findGeoState(game);
	if (!gs || !game->getSavedGame()) return;
	if (!SeparateEcon::showsHostNotices(game)) return; // X-COM's alerts are not the alien player's
	Mod* mod = game->getMod();
	const std::string cls = payload.get("cls", "").asString();
	const std::string msg = payload.isMember("text") ? textRender(game, payload["text"]) : payload.get("msg", "").asString(); // this machine's language


	std::vector<std::string> names;
	const Json::Value& jn = payload["names"];
	for (Json::ArrayIndex i = 0; i < jn.size(); ++i) names.push_back(jn[i].asString());

	// `base` is routed by baseIdx already; fall back to the first base for dialogs that
	// need one but were raised without a meaningful index.
	if (!base && !game->getSavedGame()->getBases()->empty())
		base = game->getSavedGame()->getBases()->front();

	const bool researchUnlockAlert = cls == "ResearchRequiredState"
		|| cls == "NewPossibleResearchState"
		|| cls == "NewPossibleManufactureState"
		|| cls == "NewPossiblePurchaseState"
		|| cls == "NewPossibleCraftState"
		|| cls == "NewPossibleFacilityState";
	if (researchUnlockAlert && !SeparateEcon::showResearchCompletion(game, base))
		return;

	if (cls == "UfoLostState")
	{
		gs->popup(new UfoLostState(msg));
	}
	else if (cls == "CraftErrorState")
	{
		// flag = a base-scoped notice (rearm, refuel, craft ready): Separate shows it to the base owner only.
		if (payload.get("flag", false).asBool() && !SeparateEcon::showBaseNotification(game, base))
			return;
		// player = a notice for one player (hostPlayerNotice: the month-end
		// economy warning); every other machine ignores it.
		if (payload.isMember("player")
			&& payload["player"].asString() != connectionTCP::seatName(connectionTCP::localSeat()))
			return;
		gs->popup(new CraftErrorState(gs, msg));
	}
	else if (cls == "DogfightErrorState")
	{
		Craft* c = alertCraft(game, payload.get("craftId", -1).asInt(), payload.get("craftType", "").asString());
		// Separate: only the craft owner gets the notice.
		if (c && SeparateEcon::ownsCraft(game, c)) gs->popup(new DogfightErrorState(c, msg));
	}
	else if (cls == "LowFuelState")
	{
		Craft* c = alertCraft(game, payload.get("craftId", -1).asInt(), payload.get("craftType", "").asString());
		// Separate: only the craft owner gets the notice.
		if (c && SeparateEcon::ownsCraft(game, c)) gs->popup(new LowFuelState(c, gs));
	}
	else if (cls == "GeoscapeCraftState")
	{
		// The UFO the craft followed is lost: the craft's owner says where it flies now. ids: the UFO, rows: its last place.
		Craft* c = alertCraft(game, payload.get("craftId", -1).asInt(), payload.get("craftType", "").asString());
		const Json::Value& place = payload["rows"];
		if (c && SeparateEcon::ownsCraft(game, c) && place.isArray() && place.size() == 2)
		{
			Waypoint* w = new Waypoint();
			w->setLongitude(place[0u].asDouble());
			w->setLatitude(place[1u].asDouble());
			if (!payload["ids"].empty()) w->setId(payload["ids"][0u].asInt());
			gs->popup(new GeoscapeCraftState(c, gs->getGlobe(), w, false));
		}
	}
	else if (cls == "ItemsArrivingState")
	{
		const Json::Value& jr = payload["rows"];
		if (jr.isArray() && !jr.empty())
		{
			std::vector<ArrivalRow> rows;
			for (Json::ArrayIndex i = 0; i < jr.size(); ++i)
			{
				ArrivalRow row;
				row.type = jr[i].get("type", 0).asInt();
				row.name = jr[i].isMember("text") ? textRender(game, jr[i]["text"]) : jr[i].get("name", "").asString();
				row.qty = jr[i].get("qty", 0).asInt();
				row.base = jr[i].get("base", "").asString();
				row.baseIdx = jr[i].get("baseIdx", -1).asInt();
				row.ownerSeat = jr[i].get("ownerSeat", -1).asInt();
				row.ownerPlayerName = jr[i].get("ownerPlayerName", "").asString();
				if (ItemsArrivingState::showsArrivalLocally(row))
					rows.push_back(row);
			}
			if (!rows.empty()) gs->popup(new ItemsArrivingState(gs, rows));
		}
	}
	else if (cls == "SeparateStorageExceeded")
	{
		// The host simulates storage for every Separate base, but only the base
		// owner may receive and resolve this mandatory sell dialog.
		if (!base || !game->getCoopMod()->isSeparateCampaign()
			|| !SeparateEcon::showBaseNotification(game, base))
			return;
		auto* itf = mod->getInterface("geoscape");
		gs->popup(new ErrorMessageState(
			game->getLanguage()->getString("STR_STORAGE_EXCEEDED").arg(base->getName()),
			game->getScreen()->getPalette(), itf->getElement("errorMessage")->color,
			"BACK13.SCR", itf->getElement("errorPalette")->color));
		gs->popup(new SellState(base, nullptr));
	}
	else if (cls == "ContainmentExceeded")
	{
		// In the first hour after a load, from a host who plays the aliens or
		// does not own the base: the prison type in ids is over its limit at
		// this player's base.
		const Json::Value& ids = payload["ids"];
		if (!base || ids.empty() || !SeparateEcon::showBaseNotification(game, base))
			return;
		const int prisonType = ids[0u].asInt();
		const std::string key = prisonType > 0
			? "STR_CONTAINMENT_EXCEEDED_" + std::to_string(prisonType) : "STR_CONTAINMENT_EXCEEDED";
		auto* itf = mod->getInterface("geoscape");
		gs->popup(new ErrorMessageState(
			game->getLanguage()->getString(key).arg(base->getName()),
			game->getScreen()->getPalette(), itf->getElement("errorMessage")->color,
			"BACK01.SCR", itf->getElement("errorPalette")->color));
		gs->popup(new ManageAlienContainmentState(base, prisonType, OPT_GEOSCAPE));
	}
	else if (cls == "ResearchRequiredState")
	{
		if (RuleItem* it = mod->getItem(msg, false)) gs->popup(new ResearchRequiredState(it));
	}
	else if (cls == "GeoscapeEventState")
	{
		if (const RuleEvent* ev = mod->getEvent(msg, false))
		{
			CoopEventPicks none; // the generic lane only displays (empty picks, own language); no world write
			GeoscapeEventState::coopArmDisplay(&none);
			gs->popup(new GeoscapeEventState(*ev));
		}
	}
	else if (cls == "NewPossibleResearchState")
	{
		std::vector<RuleResearch*> v;
		for (const auto& n : names) if (auto* r = mod->getResearch(n, false)) v.push_back(r);
		if (base) gs->popup(new NewPossibleResearchState(base, v));
	}
	else if (cls == "NewPossibleManufactureState")
	{
		std::vector<RuleManufacture*> v;
		for (const auto& n : names) if (auto* r = mod->getManufacture(n, false)) v.push_back(r);
		if (base) gs->popup(new NewPossibleManufactureState(base, v));
	}
	else if (cls == "NewPossiblePurchaseState")
	{
		std::vector<RuleItem*> v;
		for (const auto& n : names) if (auto* r = mod->getItem(n, false)) v.push_back(r);
		if (base) gs->popup(new NewPossiblePurchaseState(base, v));
	}
	else if (cls == "NewPossibleCraftState")
	{
		std::vector<RuleCraft*> v;
		for (const auto& n : names) if (auto* r = mod->getCraft(n, false)) v.push_back(r);
		if (base) gs->popup(new NewPossibleCraftState(base, v));
	}
	else if (cls == "NewPossibleFacilityState")
	{
		std::vector<RuleBaseFacility*> v;
		for (const auto& n : names) if (auto* r = mod->getBaseFacility(n, false)) v.push_back(r);
		if (base) gs->popup(new NewPossibleFacilityState(base, gs->getGlobe(), v));
	}
	else if (cls == "TrainingFinishedState")
	{
		std::vector<Soldier*> v;
		const Json::Value& ids = payload["ids"];
		if (base && SeparateEcon::showBaseNotification(game, base))
		{
			for (Json::ArrayIndex i = 0; i < ids.size(); ++i)
				for (auto* s : *base->getSoldiers())
					if (s->getId() == ids[i].asInt()) v.push_back(s);
			if (!v.empty())
				gs->popup(new TrainingFinishedState(base, v, payload.get("flag", false).asBool()));
		}
	}
}

// ---- geo_event - the replica side ------------------------------------------------------
// A GeoscapeEventState's ctor runs eventLogic, which writes the world with the host's dice. Only the host runs it; the
// host-origin geo_event carries its exact result (hostGeoEvent) and the window's picks as ids. The replica adopts the
// result absolutely and draws a display-only window in its own language - it never re-runs eventLogic.
struct QueuedEventWindow { const RuleEvent* rule; CoopEventPicks picks; };
std::vector<QueuedEventWindow> g_eventWindows; // replica: windows waiting for the geoscape

// The ONE place a geo_event window is built: popped on the live geoscape, else queued until GeoscapeState::init
// (a SHARED client's debriefing OK replaces its stack with a new GeoscapeState, which would drop a queued popup).
void showEventWindow(Game* game, GeoscapeState* gs, const RuleEvent& rule, const CoopEventPicks& picks)
{
	if (!SeparateEcon::showsHostNotices(game)) return; // nor X-COM's event windows (none is queued)
	bool debrief = false;
	for (auto* st : game->getStates()) debrief = debrief || dynamic_cast<DebriefingState*>(st) != nullptr;
	if (!gs || debrief)
	{
		g_eventWindows.push_back(QueuedEventWindow{ &rule, picks });
		Log(LOG_INFO) << "[SHARED] geo_event " << rule.getName() << ": window queued until the geoscape returns ("
			<< g_eventWindows.size() << " pending)";
		return;
	}
	GeoscapeEventState::coopArmDisplay(&picks); // consumed by the ctor below: the window draws these picks
	gs->popup(new GeoscapeEventState(rule));
}

// geo_event payload (hostGeoEvent): { event, picks {region, city, rows [[item, qty]], research, bonus}, transfers [yaml],
// crafts [yaml], store [{base, items}], craftItems [{base, craft, id, items}], research {added, removed [{name,
// popped}], status {name: value}, diary [yaml], projects [{base, names}]}, score, regions {type: value}, ids {name:
// value} }. Funds are the packet's (processApply adopted them first).
void geoEventApply(Game* game, Json::Value& payload, Base* /*base*/, int /*seat*/)
{
	if (connectionTCP::getHost()) return;
	SavedGame* save = game->getSavedGame();
	Mod* mod = game->getMod();
	const RuleEvent* rule = mod ? mod->getEvent(payload.get("event", "").asString(), false) : nullptr;
	if (!save || !rule || save->getBases()->empty()) return;
	auto* bases = save->getBases();
	Base* hq = bases->front();
	auto baseAt = [&](const Json::Value& v) -> Base* { const int i = v.asInt(); return i >= 0 && i < (int)bases->size() ? (*bases)[i] : nullptr; };

	// 1) research: obsolete projects (3j), discovered, statuses, popped flags, diary - the host's state, no dice
	const Json::Value& rs = payload["research"];
	for (const auto& pr : rs["projects"])
	{
		Base* b = baseAt(pr["base"]);
		if (!b) continue;
		std::set<std::string> keep;
		for (const auto& n : pr["names"]) keep.insert(n.asString());
		std::vector<ResearchProject*> gone;
		for (auto* rp : b->getResearch()) if (!keep.count(rp->getRules()->getName())) gone.push_back(rp);
		for (auto* rp : gone) b->removeResearch(rp, true); // no replica-side stores change (the host's rides `store`)
	}
	for (const auto& e : rs["added"])
		if (const RuleResearch* r = mod->getResearch(e["name"].asString(), false))
			if (!save->isResearched(r, false)) save->addFinishedResearchSimple(r);
	for (const auto& e : rs["removed"])
		if (const RuleResearch* r = mod->getResearch(e["name"].asString(), false)) save->removeDiscoveredResearch(r);
	for (const auto& k : rs["status"].getMemberNames()) save->setResearchRuleStatus(k, rs["status"][k].asInt());
	for (const Json::Value* list : { &rs["added"], &rs["removed"] })
		for (const auto& e : *list)
			if (const RuleResearch* r = mod->getResearch(e["name"].asString(), false))
			{
				if (e["popped"].asBool()) save->addPoppedResearch(r);
				else save->removePoppedResearch(r);
			}
	for (const auto& y : rs["diary"])
	{
		YAML::YamlRootNodeReader reader(YAML::YamlString{ y.asString() }, "geo_event diary");
		auto* entry = new ResearchDiaryEntry(nullptr);
		entry->load(reader["n"], mod);
		save->addResearchDiaryEntry(entry);
	}

	// 2) the host's new hq transfers and crafts, as their own YAML (soldiers, ids and names are the host's)
	for (const auto& y : payload["transfers"])
	{
		YAML::YamlRootNodeReader reader(YAML::YamlString{ y.asString() }, "geo_event transfer");
		auto* t = new Transfer(0);
		if (t->load(reader["n"], hq, mod, save)) hq->getTransfers()->push_back(t); // false: load already deleted it
	}
	for (const auto& y : payload["crafts"])
	{
		YAML::YamlRootNodeReader reader(YAML::YamlString{ y.asString() }, "geo_event craft");
		const RuleCraft* cr = mod->getCraft(reader["n"]["type"].readVal<std::string>(), false);
		if (!cr) continue;
		auto* c = new Craft(cr, hq);
		c->load(reader["n"], mod->getScriptGlobal(), mod, save);
		hq->getCrafts()->push_back(c);
	}

	// 3) stores and pre-existing crafts' items: each listed container is set to the host's map exactly
	auto setItems = [&](ItemContainer* ic, const Json::Value& items)
	{
		ic->clear();
		for (const auto& k : items.getMemberNames())
			if (RuleItem* ri = mod->getItem(k, false)) ic->addItem(ri, items[k].asInt());
	};
	for (const auto& s : payload["store"])
		if (Base* b = baseAt(s["base"])) setItems(b->getStorageItems(), s["items"]);
	for (const auto& ci : payload["craftItems"])
		if (Base* b = baseAt(ci["base"]))
			for (auto* c : *b->getCrafts())
				if (craftKey(c) == craftKey(ci["craft"].asString(), ci["id"].asInt())) setItems(c->getItems(), ci["items"]);

	// 4) score, region activity, id counters (stepped with getId, as prod_fx keeps craft ids in step)
	if (payload.isMember("score") && !save->getResearchScores().empty())
		save->getResearchScores().back() = payload["score"].asInt();
	const Json::Value& regions = payload["regions"];
	for (auto* rg : *save->getRegions())
		if (regions.isMember(rg->getRules()->getType()) && !rg->getActivityXcom().empty())
			rg->getActivityXcom().back() = regions[rg->getRules()->getType()].asInt();
	const std::map<std::string, int>& ids = save->getAllIds();
	for (const auto& k : payload["ids"].getMemberNames())
		while (ids.find(k) == ids.end() || ids.at(k) < payload["ids"][k].asInt()) save->getId(k);

	// 5) the window: the host's picks, drawn by this machine in its own language
	CoopEventPicks picks;
	const Json::Value& pk = payload["picks"];
	picks.region = pk.get("region", "").asString();
	picks.city = pk.get("city", -1).asInt();
	for (const auto& r : pk["rows"]) picks.rows.push_back(std::make_pair(r[0u].asString(), r[1u].asInt()));
	picks.research = pk.get("research", "").asString();
	picks.bonus = pk.get("bonus", "").asString();
	showEventWindow(game, findGeoState(game), *rule, picks);
}

// The old host-applies-reported-result path is GONE. The host now
// simulates every SHARED dogfight in its own DogfightState::update, which is the
// SINGLE home for the UFO-downed consequences (country/region score + the
// retaliation roll) - so hostRollRetaliation + dogfightResultApply are deleted
// to avoid a double-roll. The world outcome reaches replicas via the geo
// position snapshot (UFO CRASHED/crashId, craft damage/fuel/ammo).
// research_done payload: { research, bonus, newResearch } (rule names; bonus /
// newResearch may be "").
void researchDoneApply(Game* game, Json::Value& payload, Base* base, int /*seat*/)
{
	if (connectionTCP::getHost()) return; // host already applied in time1Day
	if (!base) return;
	SavedGame* save = game->getSavedGame();
	Mod* mod = game->getMod();
	if (!save || !mod) return;

	const std::string rName = payload.get("research", "").asString();
	RuleResearch* research = mod->getResearch(rName, false);
	if (!research) return;
	const std::string bName = payload.get("bonus", "").asString();
	RuleResearch* bonus = bName.empty() ? nullptr : mod->getResearch(bName, false);
	// the BASE / FREE_FROM diary lines exactly as the host's time1Day writes them (GeoscapeState
	// addResearchDiaryEntryForBase), interleaved with the adds below in the host's order.
	const size_t h17Diary0 = save->getResearchDiary().size();
	auto h17Diary = [&](const RuleResearch* discovered, DiscoverySourceType sourceType, const RuleResearch* sourceResearch)
	{
		if (save->isResearched(discovered) || save->isResearchRuleStatusDisabled(discovered->getName())) return;
		ResearchDiaryEntry* entry = new ResearchDiaryEntry(discovered);
		entry->setDate(save->getTime());
		entry->source.type = sourceType;
		if (sourceType == DiscoverySourceType::BASE) entry->source.name = base->getName();
		else { entry->source.research = sourceResearch; entry->source.name = sourceResearch->getName(); } // FREE_FROM
		save->addResearchDiaryEntry(entry);
	};

	// Remove the base's matching ResearchProject and free its scientists, exactly
	// as the host's time1Day did. The stores stay untouched: this copy decides no
	// item (its own options and its frozen progress are not the host's); the host's
	// item result is added below.
	for (auto* proj : base->getResearch())
	{
		if (proj->getRules()->getName() == rName)
		{
			base->removeResearch(proj, true);
			break;
		}
	}
	// The host's finished project gave its needed item back when the rule returns it.
	if (research->isHoldingNeededItem() && research->returnItem())
		base->getStorageItems()->addItem(research->getNeededItem(), 1);
	// A finished interrogation put the alien's corpse back in the host's stores
	// (time1Day 3b, the host's retainCorpses option); keep exactly that corpse.
	if (const RuleItem* corpse = mod->getItem(payload.get("corpse", "").asString(), false))
		base->getStorageItems()->addItem(corpse);

	// Add the discovered topic(s). The host already selected the getOneFree
	// (RNG) and passed it as `bonus`; addFinishedResearch itself is deterministic,
	// so applying the host's exact choices keeps the replica identical.
	h17Diary(research, DiscoverySourceType::BASE, nullptr); // GS 3bb, the topic and its lookup
	if (const RuleResearch* lr = research->getLookup())
		h17Diary(lr, DiscoverySourceType::BASE, nullptr);
	if (bonus)
	{
		h17Diary(bonus, DiscoverySourceType::FREE_FROM, research); // GS 3c, the bonus and its lookup
		save->addFinishedResearch(bonus, mod, base);
		if (bonus->getLookup())
		{
			h17Diary(bonus->getLookup(), DiscoverySourceType::FREE_FROM, research);
			save->addFinishedResearch(bonus->getLookup(), mod, base);
		}
	}
	save->addFinishedResearch(research, mod, base);
	if (research->getLookup())
		save->addFinishedResearch(research->getLookup(), mod, base);
	// every diary line this apply appended (BASE, FREE_FROM, addFinishedResearch's FREE_AFTER)
	// carries the host's date, so a replica clock behind the host's midnight cannot date them differently.
	const Json::Value h17Date = payload.get("date", Json::Value());
	if (h17Date.isArray() && h17Date.size() == 3)
		for (size_t i = h17Diary0; i < save->getResearchDiary().size(); ++i)
		{
			ResearchDiaryEntry* e = save->getResearchDiary()[i];
			e->year = h17Date[0u].asUInt(); e->month = h17Date[1u].asUInt(); e->day = h17Date[2u].asUInt();
		}

	// Mirror the host popup (coop=true -> the ctor does NOT re-broadcast).
	const std::string nrName = payload.get("newResearch", "").asString();
	const RuleResearch* newResearch = nrName.empty() ? nullptr : mod->getResearch(nrName, false);
	if (connectionTCP::campaignEnded()) return; // coop: the host's window died with its setState
	if (SeparateEcon::showResearchCompletion(game, base))
		game->pushState(new ResearchCompleteState(newResearch, bonus, research, base, true));
	// Separate: a non-ending research cutscene plays for the research owner only
	// (the host plays its own; an ending arrives as faction_campaign_end).
	if (game->getCoopMod() && game->getCoopMod()->isSeparateCampaign()
		&& SeparateEcon::showBaseNotification(game, base))
		for (const RuleResearch* topic : { research, bonus })
		{
			if (!topic || topic->getCutscene().empty()) continue;
			const RuleVideo* video = mod->getVideo(topic->getCutscene(), false);
			if (!video || video->getWinGame() || video->getLoseGame()) continue;
			game->getCoopMod()->allow_cutscene = false;
			game->pushState(new CutsceneState(topic->getCutscene()));
		}
}

// world_extras and month_scores: defined beside the world checksum terms they share (hostWorldExtras, hostMonthScores).
void worldExtrasApply(Game* game, Json::Value& payload, Base* base, int seat);
void monthScoresApply(Game* game, Json::Value& payload, Base* base, int seat);

// research_effects payload: { removed: [ {baseIdx, research, refund} ],
// transfers: [ {item, qty, hours, owner} ] }; baseId = the researching base.
// The host's handlePrimaryResearchSideEffects results for one base's completed
// topics (hostResearchSideEffects), sent after that base's research_done results.
// Without a base and transfers: the projects a finished topic ruled out (hostProjectsRemoved).
void researchEffectsApply(Game* game, Json::Value& payload, Base* base, int /*seat*/)
{
	if (connectionTCP::getHost()) return; // host already applied in time1Day
	Mod* mod = game->getMod();
	if (!mod) return;
	for (const auto& r : payload["removed"])
	{
		Base* from = resolveBase(game, r.get("baseIdx", -1).asInt());
		ResearchProject* proj = from
			? findResearchProject(from, r.get("research", "").asString()) : nullptr;
		if (!proj) continue;
		// The host decided the needed-item refund from its own progress. Remove the
		// copy without any stores change, then refund exactly as the host did.
		const RuleItem* needed = proj->getRules()->getNeededItem();
		if (r.get("refund", false).asBool() && needed)
			from->getStorageItems()->addItem(needed, 1);
		from->removeResearch(proj, true);
	}
	if (!base) return;
	for (const auto& s : payload["transfers"])
	{
		const RuleItem* item = mod->getItem(s.get("item", "").asString(), false);
		if (!item) continue;
		Transfer* t = new Transfer(s.get("hours", 1).asInt());
		t->setOwnerPlayerName(s.get("owner", "").asString());
		t->setItems(item, s.get("qty", 1).asInt());
		base->getTransfers()->push_back(t);
	}
}

// research_fx payload (hostResearchFx): { removed [{base, name}], stores [{base,
// items {itemType: qty}}], transfers [{base, item, qty, hours}], ids {name: value} } - the host's research-completion side
// effects (3b corpse, 3j obsolete projects + refunds, 3k spawned items, 3m counters), adopted absolutely. Replica only:
// it runs none of the host's side-effect code (no RNG, no spawned event; 3l stays host-only).
void researchFxApply(Game* game, Json::Value& payload, Base* /*base*/, int /*seat*/)
{
	if (connectionTCP::getHost()) return;
	SavedGame* save = game->getSavedGame();
	Mod* mod = game->getMod();
	if (!save || !mod) return;
	for (const auto& r : payload["removed"])
		if (Base* b = resolveBase(game, r.get("base", -1).asInt()))
			for (auto* rp : b->getResearch())
				if (rp->getRules()->getName() == r.get("name", "").asString())
				{
					b->removeResearch(rp, true); // no replica-side stores change (the host's rides `stores`)
					break;
				}
	for (const auto& st : payload["stores"]) // the host's quantities of every changed item
		if (Base* b = resolveBase(game, st.get("base", -1).asInt()))
			for (const auto& k : st["items"].getMemberNames())
				if (const RuleItem* ri = mod->getItem(k, false))
				{
					const int d = st["items"][k].asInt() - b->getStorageItems()->getItem(ri);
					if (d > 0) b->getStorageItems()->addItem(ri, d);
					else if (d < 0) b->getStorageItems()->removeItem(ri, -d);
				}
	for (const auto& t : payload["transfers"]) // delivered by the host's transfer_arrived (same queue, after this)
	{
		Base* b = resolveBase(game, t.get("base", -1).asInt());
		const RuleItem* ri = mod->getItem(t.get("item", "").asString(), false);
		if (!b || !ri) continue;
		Transfer* tr = new Transfer(t.get("hours", 1).asInt());
		tr->setItems(ri, t.get("qty", 1).asInt());
		b->getTransfers()->push_back(tr);
	}
	const std::map<std::string, int>& idsNow = save->getAllIds();
	for (const auto& k : payload["ids"].getMemberNames())
	{
		const int want = payload["ids"][k].asInt();
		if (k.empty()) continue;
		if (!idsNow.count(k)) // absent: an increase creates 2, a decrease creates 1
		{
			if (want > 1) save->increaseCustomCounter(k);
			else save->decreaseCustomCounter(k);
		}
		while (idsNow.at(k) < want) save->increaseCustomCounter(k);
		while (idsNow.at(k) > want && idsNow.at(k) > 1) save->decreaseCustomCounter(k);
	}
}

// research_grant (hostResearchGrant): { source, research {added / removed [{name, popped}], status
// {name: value}, diary [yaml], projects [{base, names}]}, score?, ids {name: value}, articles [id], players? [name: the
// articles are theirs alone] } - adopted absolutely (geoEventApply step 1's twin), then the host's arc articles open in order. Replica only; no RNG, no mission interruption.
void researchGrantApply(Game* game, Json::Value& payload, Base* /*base*/, int /*seat*/)
{
	if (connectionTCP::getHost()) return;
	SavedGame* save = game->getSavedGame();
	Mod* mod = game->getMod();
	if (!save || !mod) return;
	auto* bases = save->getBases();
	const Json::Value& rs = payload["research"];
	for (const auto& pr : rs["projects"])
	{
		const int bi = pr["base"].asInt();
		if (bi < 0 || bi >= (int)bases->size()) continue;
		Base* b = (*bases)[bi];
		std::set<std::string> keep;
		for (const auto& n : pr["names"]) keep.insert(n.asString());
		std::vector<ResearchProject*> gone;
		for (auto* rp : b->getResearch()) if (!keep.count(rp->getRules()->getName())) gone.push_back(rp);
		for (auto* rp : gone) b->removeResearch(rp, true); // no replica-side stores change
	}
	for (const auto& e : rs["added"])
		if (const RuleResearch* r = mod->getResearch(e["name"].asString(), false))
			if (!save->isResearched(r, false)) save->addFinishedResearchSimple(r);
	for (const auto& e : rs["removed"])
		if (const RuleResearch* r = mod->getResearch(e["name"].asString(), false)) save->removeDiscoveredResearch(r);
	for (const auto& k : rs["status"].getMemberNames()) save->setResearchRuleStatus(k, rs["status"][k].asInt());
	for (const Json::Value* list : { &rs["added"], &rs["removed"] })
		for (const auto& e : *list)
			if (const RuleResearch* r = mod->getResearch(e["name"].asString(), false))
			{
				if (e["popped"].asBool()) save->addPoppedResearch(r);
				else save->removePoppedResearch(r);
			}
	for (const auto& y : rs["diary"])
	{
		YAML::YamlRootNodeReader reader(YAML::YamlString{ y.asString() }, "research_grant diary");
		auto* entry = new ResearchDiaryEntry(nullptr);
		entry->load(reader["n"], mod);
		save->addResearchDiaryEntry(entry);
	}
	if (payload.isMember("score") && !save->getResearchScores().empty())
		save->getResearchScores().back() = payload["score"].asInt();
	const std::map<std::string, int>& idsNow = save->getAllIds();
	for (const auto& k : payload["ids"].getMemberNames())
	{
		const int want = payload["ids"][k].asInt();
		if (k.empty()) continue;
		if (!idsNow.count(k)) // absent: an increase creates 2, a decrease creates 1 (SG :2379-2417)
		{
			if (want > 1) save->increaseCustomCounter(k);
			else save->decreaseCustomCounter(k);
		}
		while (idsNow.at(k) < want) save->increaseCustomCounter(k);
		while (idsNow.at(k) > want && idsNow.at(k) > 1) save->decreaseCustomCounter(k);
	}
	// coop: on a PvP campaign on one world the articles are the X-COM player's: its machine opens each one, and the alien
	// player's machine opens none
	const bool pvpArticles = CoopSide::pvpOneWorld(save);
	const Json::Value& players = payload["players"];
	if (!players.empty() && std::none_of(players.begin(), players.end(), [](const Json::Value& name)
			{ return name.asString() == connectionTCP::seatName(connectionTCP::localSeat()); }))
		return;
	// An article opens only for a topic that is known. This command runs for the host's player, and with private research
	// that player's topics are not those of this machine's player.
	const SeparateResearchScope reader(save, connectionTCP::seatName(connectionTCP::localSeat()));
	for (const auto& a : payload["articles"])
	{
		if (!pvpArticles)
			Ufopaedia::openArticle(game, a.asString());
		else if (SeparateEcon::showsHostNotices(game))
			Ufopaedia::openArticle(game, a.asString());
	}
}

// arc_research payload: { topics: [name], owner, date: [y, m, d] } (baseId = the base the host filed them for). The host rolled
// which topics the arcs grant; the replica files them as the host did, so private research credits the same player and
// shared research both. The article opens for the owner of the pass, or for both players when the research is shared.
void arcResearchApply(Game* game, Json::Value& payload, Base* base, int /*seat*/)
{
	if (connectionTCP::getHost() || !base) return; // the host's own pass did it
	SavedGame* save = game->getSavedGame();
	Mod* mod = game->getMod();
	const std::string owner = payload.get("owner", "").asString();
	const bool showArticles = (owner.empty() || !save->usesSeparatePrivateResearch()
		|| owner == connectionTCP::seatName(connectionTCP::localSeat())) && SeparateEcon::showsHostNotices(game);
	const size_t diary = save->getResearchDiary().size();
	std::vector<std::string> articles;
	for (const auto& name : payload["topics"])
	{
		const RuleResearch* topic = mod->getResearch(name.asString(), false);
		if (!topic) continue;
		save->addFinishedResearch(topic, mod, base, false); // no score: the monthly report carries the ended month's
		if (topic->getLookup()) save->addFinishedResearch(topic->getLookup(), mod, base, false);
		articles.push_back(!topic->getLookup() ? topic->getName() : topic->getLookup()->getName());
	}
	const Json::Value& date = payload["date"]; // this machine's clock can be behind the host's month
	if (date.isArray() && date.size() == 3)
		for (size_t i = diary; i < save->getResearchDiary().size(); ++i)
		{
			ResearchDiaryEntry* e = save->getResearchDiary()[i];
			e->year = date[0u].asUInt(); e->month = date[1u].asUInt(); e->day = date[2u].asUInt();
		}
	const SeparateResearchScope reader(save, connectionTCP::seatName(connectionTCP::localSeat())); // as in researchGrantApply
	if (showArticles)
		for (const auto& article : articles) Ufopaedia::openArticle(game, article);
	Log(LOG_INFO) << "[SHARED] arc_research: " << articles.size() << " topic(s) at base " << baseIndex(game, base);
}

// fac_done payload: { x, y, type }.
void facDoneApply(Game* game, Json::Value& payload, Base* base, int /*seat*/)
{
	if (connectionTCP::getHost()) return;
	if (!base) return;
	int x = payload.get("x", -1).asInt();
	int y = payload.get("y", -1).asInt();
	for (auto* fac : *base->getFacilities())
	{
		if (fac->getX() == x && fac->getY() == y && fac->getBuildTime() > 0)
		{
			fac->setBuildTime(0);
			GeoscapeState* gs = findGeoState(game);
			if (gs && SeparateEcon::showBaseNotification(game, base))
				game->pushState(new ProductionCompleteState(
					base, game->getLanguage()->getString(payload.get("type", "").asString()),
					gs, PROGRESS_CONSTRUCTION));
			break;
		}
	}
}

// prod_done payload: { manufacture, progress, random? }. The batch is done. Every unit already reached this replica by
// prod_fx in the hour the host made it.
void prodDoneApply(Game* game, Json::Value& payload, Base* base, int /*seat*/)
{
	if (connectionTCP::getHost()) return;
	if (!base) return;
	if (!game->getSavedGame() || !game->getMod()) return;

	const std::string mName = payload.get("manufacture", "").asString();
	if (!game->getMod()->getManufacture(mName, false)) return;

	// Remove the matching Production (returns its engineers to the base pool) and
	// mirror the completion popup.
	for (auto* prod : base->getProductions())
	{
		if (prod->getRules()->getName() == mName)
		{
			if (payload.isMember("random")) // the host's list, so this window lists and sells what the host's does
			{
				std::map<std::string, int> info;
				for (const auto& k : payload["random"].getMemberNames()) info[k] = payload["random"][k].asInt();
				prod->setRandomProductionInfo(info);
			}
			GeoscapeState* gs = findGeoState(game);
			if (gs && SeparateEcon::showBaseNotification(game, base))
				game->pushState(new ProductionCompleteState(
					base, game->getLanguage()->getString(mName), gs,
					(productionProgress_e)payload.get("progress", PROGRESS_COMPLETE).asInt(),
					prod));
			base->removeProduction(prod);
			break;
		}
	}
}

// prod_fx payload: { manufacture, transfers: [yaml], crafts: [yaml], craftsRemoved: [{type, id}], stores?: {item: delta},
// engineers?, assigned?, ids: {counter: value}, score? }. host-origin after each Production::step that changed its
// base - the replica adopts the host's result (new transfers / crafts are the host's own YAML: soldier, craft, names, ids, owner);
// it never rolls. Funds ride the shared_apply. prod_done then only removes the production and shows the window.
void prodFxApply(Game* game, Json::Value& payload, Base* base, int /*seat*/)
{
	if (connectionTCP::getHost()) return; // the host's step wrote these
	if (!game || !base) return;
	SavedGame* save = game->getSavedGame();
	Mod* mod = game->getMod();
	if (!save || !mod) return;
	for (const auto& y : payload["transfers"])
	{
		YAML::YamlRootNodeReader reader(YAML::YamlString{ y.asString() }, "prod_fx transfer");
		auto* t = new Transfer(0);
		if (!t->load(reader["n"], base, mod, save)) continue; // load already deleted it
		// A world stream after the host's step can have brought the soldier or the craft already.
		const Soldier* s = t->getSoldier();
		const Craft* c = t->getCraft();
		if ((s && baseHasSoldier(base, s->getId())) || (c && baseHasCraft(base, c->getId(), c->getRules()->getType()))) delete t;
		else base->getTransfers()->push_back(t);
	}
	for (const auto& y : payload["crafts"])
	{
		YAML::YamlRootNodeReader reader(YAML::YamlString{ y.asString() }, "prod_fx craft");
		const RuleCraft* cr = mod->getCraft(reader["n"]["type"].readVal<std::string>(), false);
		if (!cr) continue;
		auto* c = new Craft(cr, base);
		c->load(reader["n"], mod->getScriptGlobal(), mod, save);
		if (baseHasCraft(base, c->getId(), cr->getType())) delete c;
		else base->getCrafts()->push_back(c);
	}
	for (const auto& k : payload["craftsRemoved"])
		if (Craft* c = findCraft(base, k.get("id", -1).asInt(), k.get("type", "").asString()))
		{
			for (auto* s : *base->getSoldiers())
				if (s->getCraft() == c) s->setCraft(0);
			base->removeCraft(c, false); // what it carried comes back with the host's stores
			delete c;
		}
	applyStoresChange(mod, base, payload["stores"]);
	if (payload.isMember("engineers")) base->setEngineers(payload["engineers"].asInt());
	if (payload.isMember("assigned"))
		if (Production* p = findProduction(base, payload.get("manufacture", "").asString()))
			p->setAssignedEngineers(payload["assigned"].asInt());
	const std::map<std::string, int>& ids = save->getAllIds();
	for (const auto& k : payload["ids"].getMemberNames())
		while (ids.find(k) == ids.end() || ids.at(k) < payload["ids"][k].asInt()) save->getId(k);
	if (payload.isMember("score") && !save->getResearchScores().empty())
		save->getResearchScores().back() = payload["score"].asInt();
	Log(LOG_INFO) << "[SHARED] prod_fx: " << payload.get("manufacture", "").asString() << " at base " << baseIndex(game, base) << ": "
		<< payload["transfers"].size() << " transfer(s), " << payload["crafts"].size() << " craft(s)";
}

// transfer_arrived payload: { arrived: [ {type, rule, qty, id?} ] }, id = the soldier's or the craft's (arrivedTransfer).
// Both machines list a base's transfers in the order they were made, but a later one can arrive first: a move from another
// base takes hours, a hire days. A soldier and a craft are therefore matched by id. Equal stacks of one item and equal
// groups of scientists or engineers are interchangeable but for their hours, so the one that is due first is delivered.
void transferArrivedApply(Game* game, Json::Value& payload, Base* base, int /*seat*/)
{
	if (connectionTCP::getHost()) return;
	if (!base) return;
	const Json::Value& arrived = payload["arrived"];
	if (!arrived.isArray()) return;

	auto& transfers = *base->getTransfers();
	for (const auto& d : arrived)
	{
		int type = d.get("type", -1).asInt();
		std::string rule = d.get("rule", "").asString();
		int qty = d.get("qty", 0).asInt();
		const int id = d.get("id", -1).asInt(); // -1: an older host sends no id, the first of the type is delivered
		auto due = transfers.end();
		for (auto it = transfers.begin(); it != transfers.end(); ++it)
		{
			Transfer* t = *it;
			bool match = (t->getType() == type);
			if (match && type == TRANSFER_ITEM)
				match = (t->getItems() && t->getItems()->getType() == rule && t->getQuantity() == qty);
			else if (match && (type == TRANSFER_SCIENTIST || type == TRANSFER_ENGINEER))
				match = (t->getQuantity() == qty);
			else if (match && type == TRANSFER_CRAFT)
				match = (t->getCraft() && t->getCraft()->getRules()->getType() == rule
					&& (id < 0 || t->getCraft()->getId() == id));
			else if (match && type == TRANSFER_SOLDIER)
				// rule may be "" from an older host
				match = (t->getSoldier() && (id >= 0 ? t->getSoldier()->getId() == id
					: rule.empty() || t->getSoldier()->getRules()->getType() == rule));
			if (match && (due == transfers.end() || t->getArrivalHour() < (*due)->getArrivalHour()))
				due = it;
		}
		if (due == transfers.end()) continue;

		// Force delivery: advance() delivers exactly once when hours reach 0
		// and sets _delivered, so the subsequent delete won't free a craft/
		// soldier now owned by the base. A mod can order with 0 hours: like the
		// host's next full hour, one advance() delivers that transfer too.
		Transfer* t = *due;
		do t->advance(base); while (t->getHours() > 0);
		transfers.erase(due);
		delete t;
	}
}

// base_upkeep payload: { stores: { item: delta } }. Host-origin after the clock's craft and base defense upkeep
// (craft rearm and refuel, base defense rearm) changed this base's stores. Those steps run on the host only, so the
// replica takes the same change.
void baseUpkeepApply(Game* game, Json::Value& payload, Base* base, int /*seat*/)
{
	if (connectionTCP::getHost()) return; // the host's step wrote these
	if (!game || !base || !game->getMod()) return;
	applyStoresChange(game->getMod(), base, payload["stores"]);
}

// the soldier_fx stats, named as the soldier_training_probe names them (UnitStats::fieldLoop order).
const std::pair<const char*, UnitStats::Ptr> kSoldierFxStats[] = {
	{"tu", &UnitStats::tu}, {"stamina", &UnitStats::stamina}, {"health", &UnitStats::health},
	{"bravery", &UnitStats::bravery}, {"reactions", &UnitStats::reactions}, {"firing", &UnitStats::firing},
	{"throwing", &UnitStats::throwing}, {"strength", &UnitStats::strength}, {"psiStrength", &UnitStats::psiStrength},
	{"psiSkill", &UnitStats::psiSkill}, {"melee", &UnitStats::melee}, {"mana", &UnitStats::mana}};

// one soldier's training / recovery record for soldier_fx (absolute values): the 12 current stats, this
// month's psi improvements, the three training flags, health / mana missing, the exact wound recovery, today's pilot
// experience and the UFOs a pilot has shot down.
Json::Value soldierFxRecord(Soldier* s)
{
	Json::Value r(Json::objectValue), st(Json::objectValue);
	for (const auto& f : kSoldierFxStats)
		st[f.first] = (int)(s->getCurrentStats()->*f.second);
	r["id"] = s->getId();
	r["stats"] = st;
	r["improvement"] = s->getImprovement();
	r["psiStrImprovement"] = s->getPsiStrImprovement();
	r["psiTraining"] = s->isInPsiTraining();
	r["training"] = s->isInTraining();
	r["rtwh"] = s->getReturnToTrainingWhenHealed();
	r["healthMissing"] = s->getHealthMissing();
	r["manaMissing"] = s->getManaMissing();
	r["recovery"] = (double)s->getWoundRecoveryExact(); // exact; replaces day_tick's cached ceil
	UnitStats* xp = s->getDailyDogfightExperienceCache(); // today's pilot experience
	r["dogfightXp"]["firing"] = (int)xp->firing; r["dogfightXp"]["reactions"] = (int)xp->reactions; r["dogfightXp"]["bravery"] = (int)xp->bravery;
	r["ufosShotDown"] = s->getDiary()->getUfosShotDown(); // the diary's two counts of the craft's fights: medals depend on them
	r["ufosDamage"] = s->getDiary()->getUfosDamage();
	r["reportClosed"] = g_reportClosed;
	return r;
}

// day_tick payload: { soldiers:[soldierStepJson], productions:[{item,spent}],
// research:[{project,spent}], facilities:[{x,y,days}] }. The replica's timeXxx handlers are
// frozen, so production _timeSpent and research _spent never advance locally;
// the host broadcasts the day's progress so the "days left" / "Progress" columns
// render current on replicas. Display-only (completion is host-driven).
// The soldier entries are the host's day/month step results (wounds, training);
// the replica adopts them exactly and never rolls its own.
void dayTickApply(Game* game, Json::Value& payload, Base* base, int /*seat*/)
{
	if (connectionTCP::getHost()) return;
	if (!base) return;
	const Json::Value& soldiers = payload["soldiers"];
	if (soldiers.isArray())
		for (const auto& s : soldiers)
		{
			Soldier* soldier = findSoldierAtBase(base, s.get("id", -1).asInt(),
				s.get("owner", -1).asInt());
			if (!soldier) continue;
			soldier->setWoundRecoveryExact((float)s.get("recovery", 0.0).asDouble());
			soldier->setHealthMissing(s.get("healthMissing", soldier->getHealthMissing()).asInt());
			soldier->setManaMissing(s.get("manaMissing", soldier->getManaMissing()).asInt());
			readUnitStats(s["stats"], *soldier->getCurrentStatsEditable());
			readUnitStats(s["dogfight"], *soldier->getDailyDogfightExperienceCache());
			soldier->setTraining(s.get("training", soldier->isInTraining()).asBool());
			soldier->setPsiTraining(s.get("psiTraining", soldier->isInPsiTraining()).asBool());
			soldier->setReturnToTrainingWhenHealed(
				s.get("trainingQueued", soldier->getReturnToTrainingWhenHealed()).asBool());
			soldier->setImprovements(s.get("improvement", soldier->getImprovement()).asInt(),
				s.get("psiStrImprovement", soldier->getPsiStrImprovement()).asInt());
			// The stat string is derived; recompute it the way loading a save does.
			SavedGame* save = game->getSavedGame();
			Mod* mod = game->getMod();
			soldier->calcStatString(mod->getStatStrings(),
				Options::psiStrengthEval && save->isResearched(mod->getPsiRequirements()));
		}
	const Json::Value& productions = payload["productions"];
	if (productions.isArray())
		for (const auto& pr : productions)
		{
			Production* p = findProduction(base, pr.get("item", "").asString());
			if (p) p->setTimeSpent(pr.get("spent", p->getTimeSpent()).asInt());
		}
	const Json::Value& research = payload["research"];
	if (research.isArray())
		for (const auto& rr : research)
		{
			ResearchProject* rp = findResearchProject(base, rr.get("project", "").asString());
			if (rp) rp->setSpent(rr.get("spent", rp->getSpent()).asInt());
		}
	for (const auto& jf : payload["facilities"]) // under construction: the days left (fac_done finishes one)
		for (auto* fac : *base->getFacilities())
			if (fac->getX() == jf.get("x", -1).asInt() && fac->getY() == jf.get("y", -1).asInt())
				fac->setBuildTime(jf.get("days", fac->getBuildTime()).asInt());
}

// Replica: the month whose report its player has not closed yet, -1 = none.
int openMonthReport(Game* game)
{
	const connectionTCP* coop = game->getCoopMod();
	if (coop->show_coop_monthly_report) return coop->monthlyReportMonthsPassed; // not shown yet
	auto isReport = [](State* state) { return dynamic_cast<MonthlyReportState*>(state) != nullptr; };
	const std::list<State*>& states = game->getStates();
	const GeoscapeState* gs = findGeoState(game);
	if (std::any_of(states.begin(), states.end(), isReport)
		|| (gs && std::any_of(gs->coopQueuedPopups().begin(), gs->coopQueuedPopups().end(), isReport)))
		return game->getSavedGame()->getMonthsPassed();
	return -1;
}

// soldier_fx payload: { soldiers: [soldierFxRecord] }. host-origin after the host's day / month
// soldier loops - the replica adopts the host's training and recovery results (it never rolls its own: time1Day is
// frozen and time1MonthCoop's psi block is gated on a SHARED replica). Replica only; no RNG, no training call.
void soldierFxApply(Game* game, Json::Value& payload, Base* base, int /*seat*/)
{
	if (connectionTCP::getHost()) return; // the host's own loops wrote these values
	if (!game || !base) return;
	const Json::Value& soldiers = payload["soldiers"];
	if (!soldiers.isArray()) return;
	Mod* mod = game->getMod();
	SavedGame* save = game->getSavedGame();
	// the stat string with THIS player's display option (psiStrengthEval is not a synced option)
	const bool psiStrengthEval = Options::psiStrengthEval && save && save->isResearched(mod->getPsiRequirements());
	const int openReport = openMonthReport(game);
	int adopted = 0;
	for (const auto& r : soldiers)
	{
		Soldier* s = findSoldier(base, r.get("id", -1).asInt());
		if (!s) continue; // not at this base here: left out of the adopted count
		UnitStats* u = s->getCurrentStatsEditable();
		for (const auto& f : kSoldierFxStats)
			u->*f.second = (UnitStats::Type)r["stats"].get(f.first, (int)(u->*f.second)).asInt();
		s->setImprovements(r.get("improvement", s->getImprovement()).asInt(),
			r.get("psiStrImprovement", s->getPsiStrImprovement()).asInt());
		s->setPsiTraining(r.get("psiTraining", s->isInPsiTraining()).asBool());
		s->setTraining(r.get("training", s->isInTraining()).asBool());
		s->setReturnToTrainingWhenHealed(r.get("rtwh", s->getReturnToTrainingWhenHealed()).asBool());
		s->setHealthMissing(r.get("healthMissing", s->getHealthMissing()).asInt());
		s->setManaMissing(r.get("manaMissing", s->getManaMissing()).asInt());
		s->setWoundRecoveryExact((float)r.get("recovery", (double)s->getWoundRecoveryExact()).asDouble());
		UnitStats* xp = s->getDailyDogfightExperienceCache();
		const Json::Value& jx = r["dogfightXp"];
		xp->firing = (UnitStats::Type)jx.get("firing", (int)xp->firing).asInt();
		xp->reactions = (UnitStats::Type)jx.get("reactions", (int)xp->reactions).asInt();
		xp->bravery = (UnitStats::Type)jx.get("bravery", (int)xp->bravery).asInt();
		SoldierDiary* diary = s->getDiary();
		const int ufos = r.get("ufosShotDown", diary->getUfosShotDown()).asInt();
		const int damage = r.get("ufosDamage", diary->getUfosDamage()).asInt();
		// Each machine gives the month's medals when its player closes the report, so a UFO of the time after the host
		// closed it waits here until this player closes it too.
		if (openReport >= 0 && r.get("reportClosed", -1).asInt() == openReport) g_ufoCountsHeld[s->getId()] = { ufos, damage };
		else diary->setUfosShotDown(ufos, damage);
		s->calcStatString(mod->getStatStrings(), psiStrengthEval);
		++adopted;
	}
	Log(LOG_INFO) << "[SHARED] soldier_fx: " << adopted << " of " << soldiers.size() << " soldier(s) at base "
		<< baseIndex(game, base);
}

// craft_lost payload: { craftId, craftType, evacuated: [{id, hours, training, rtwh}], killed: [id], lostDogfight } (baseId = the
// craft's base). lostDogfight = the host's crafts-lost-in-dogfights total after this loss.
// host-origin when the host's time5Seconds removes a destroyed craft. The replica queues it and
// flushLostCrafts applies vanilla's sequence from the replica's own geoscape think, never while one of its dogfight windows still
// holds the craft. No RNG: the host resolved who escaped.
std::vector<std::pair<int, Json::Value> > g_lostCrafts; // replica: (base index, payload) waiting for the geoscape

void craftLostApply(Game* game, Json::Value& payload, Base* base, int /*seat*/)
{
	if (connectionTCP::getHost()) return; // the host's vanilla block already did it
	if (!game || !base) return;
	g_lostCrafts.push_back(std::make_pair(baseIndex(game, base), payload));
}

// The rest of base_damaged: { craftsRemoved: [{type, id}], productionsRemoved: [name], transfersRemoved: [arrivedTransfer],
// research: {project: scientists}, productions: {name: engineers}, training: {soldier id: [psi, martial]},
// scientists?, engineers?, stores? }. Every value is the host's own after the damage, so the order here cannot matter.
void baseLossesApply(Game* game, const Json::Value& payload, Base* base)
{
	for (const auto& c : payload["craftsRemoved"])
	{
		const int id = c.get("id", -1).asInt();
		const std::string type = c.get("type", "").asString();
		Craft* craft = findCraft(base, id, type);
		if (!craft) continue;
		for (auto* s : *base->getSoldiers())
			if (s->getCraft() == craft) s->setCraft(0);
		bool inDogfight = false;
		if (GeoscapeState* gs = findGeoState(game))
			for (auto* df : gs->getDogfights())
				if (df->getCraft() == craft) inDogfight = true;
		if (inDogfight) // its window closes first, then flushLostCrafts removes it
		{
			Json::Value lost(Json::objectValue);
			lost["craftId"] = id;
			lost["craftType"] = type;
			g_lostCrafts.push_back(std::make_pair(baseIndex(game, base), lost));
			continue;
		}
		coopCloseMirrorHolders(game, { craft });
		base->removeCraft(craft, false);
		delete craft;
	}
	for (const auto& name : payload["productionsRemoved"])
		if (Production* p = findProduction(base, name.asString())) base->removeProduction(p);
	for (const auto& gone : payload["transfersRemoved"])
	{
		auto& transfers = *base->getTransfers();
		for (auto it = transfers.begin(); it != transfers.end(); ++it)
			if (arrivedTransfer(*it) == gone)
			{
				delete *it;
				transfers.erase(it);
				break;
			}
	}
	for (const auto& name : payload["research"].getMemberNames())
		if (ResearchProject* project = findResearchProject(base, name)) project->setAssigned(payload["research"][name].asInt());
	for (const auto& name : payload["productions"].getMemberNames())
		if (Production* p = findProduction(base, name)) p->setAssignedEngineers(payload["productions"][name].asInt());
	for (auto* s : *base->getSoldiers())
	{
		const Json::Value& training = payload["training"][std::to_string(s->getId())];
		if (!training.isArray() || training.size() != 2) continue;
		s->setPsiTraining(training[0].asBool());
		s->setTraining(training[1].asBool());
	}
	if (payload.isMember("scientists")) base->setScientists(payload["scientists"].asInt());
	if (payload.isMember("engineers")) base->setEngineers(payload["engineers"].asInt());
	if (payload.isMember("stores"))
	{
		base->getStorageItems()->clear();
		for (const auto& type : payload["stores"].getMemberNames())
			if (RuleItem* item = game->getMod()->getItem(type, false))
				base->getStorageItems()->addItem(item, payload["stores"][type].asInt());
	}
	Log(LOG_INFO) << "[SHARED] base_damaged: base " << baseIndex(game, base) << " lost " << payload["craftsRemoved"].size()
		<< " craft(s), " << payload["productionsRemoved"].size() << " production(s), " << payload["transfersRemoved"].size()
		<< " transfer(s)";
}

// unassign_wounded payload: { ids: [soldier id] } (baseId = the debriefing base).
// Host-origin at a SHARED or Separate campaign debriefing's OK - mirrors vanilla's host-only wounded loop (replicas only).
void unassignWoundedApply(Game* game, Json::Value& payload, Base* base, int /*seat*/)
{
	if (connectionTCP::getHost()) return; // the host's vanilla loop already did it
	if (!game || !base) return;
	const Json::Value& ids = payload["ids"];
	if (!ids.isArray()) return;
	int unassigned = 0;
	for (const auto& v : ids)
		for (auto* soldier : *base->getSoldiers())
			if (soldier->getId() == v.asInt() && soldier->getCraft() != nullptr)
			{
				soldier->setCraftAndMoveEquipment(nullptr, base, false);
				++unassigned;
				break;
			}
	Log(LOG_INFO) << "[SHARED] unassign_wounded: " << unassigned << " of " << ids.size() << " soldier(s) off their crafts";
}

// ---- the sel_* commands and the host's confirm rules ----
// Key "<screen>|<variant>|<baseIdx>|<extra>" (sellKey / xferKey / contKey).
bool selParseKey(const std::string& key, std::string& screen, char& variant, int& baseIdx, std::string& extra)
{
	const size_t a = key.find('|'), b = a == std::string::npos ? a : key.find('|', a + 1);
	const size_t c = b == std::string::npos ? b : key.find('|', b + 1);
	if (c == std::string::npos || b != a + 2 || c == b + 1) return false;
	screen = key.substr(0, a); variant = key[a + 1]; extra = key.substr(c + 1);
	try { baseIdx = std::stoi(key.substr(b + 1, c - b - 1)); } catch (...) { return false; }
	return screen == "sell" || screen == "xfer" || screen == "cont" || screen == "buy"; // + buy
}

// What the host's confirm validator would accept for @a row now. Sell (sellValidate's rules): i: =
// base stock (forced: what the forced screen lists); s: 1 iff that soldier is at the base off its craft; c: 1 iff
// the craft is there and not out; sci / eng <= available. Unknown or negative -> 0 (erased). Transfer the same
// (transferValidate's, from the source; c: also a craft in the air that transferValidate takes), containment i: = stock only (containmentValidate's).
int selClamp(Game* game, const std::string& key, const std::string& row, int amount)
{
	std::string screen, extra; char variant = 'n'; int idx = -1;
	if (amount <= 0 || !selParseKey(key, screen, variant, idx, extra)) return 0;
	Base* base = resolveBase(game, idx);
	if (!base || (screen == "cont" && row.compare(0, 2, "i:") != 0)) return 0;
	if (screen == "buy") // per row only - an unknown rule -> 0, else the mods-only
	{                    // monthly limit; funds / stores / quarters / hangars / containment stay buyValidate's
		if (row == "sci" || row == "eng") return amount;
		Mod* mod = game->getMod();
		const bool item = row.compare(0, 2, "i:") == 0, hire = row.compare(0, 2, "h:") == 0, craft = row.compare(0, 3, "cr:") == 0;
		const std::string type = item || hire ? row.substr(2) : craft ? row.substr(3) : std::string();
		const RuleItem* ri = item ? mod->getItem(type, false) : nullptr;
		const RuleSoldier* rs = hire ? mod->getSoldier(type, false) : nullptr;
		const RuleCraft* rc = craft ? mod->getCraft(type, false) : nullptr;
		if (!ri && !rs && !rc) return 0;
		const int limit = ri ? ri->getMonthlyBuyLimit() : rs ? rs->getMonthlyBuyLimit() : rc->getMonthlyBuyLimit();
		if (limit <= 0) return amount;
		const auto& log = game->getSavedGame()->getMonthlyPurchaseLimitLog();
		const auto used = log.find(type);
		return std::max(0, std::min(amount, limit - (used == log.end() ? 0 : used->second)));
	}
	if (row.compare(0, 2, "i:") == 0)
	{
		const RuleItem* rule = game->getMod()->getItem(row.substr(2), false);
		const bool allGoods = screen == "sell" && (variant == 'f'
			|| (variant == 'n' && Options::storageLimitsEnforced && base->storesOverfullCritical())); // sellListsAllGoods
		return !rule ? 0 : std::min(amount, allGoods
			? forcedSellAvailable(base, rule, base->storesOverfullCritical()) : base->getStorageItems()->getItem(rule));
	}
	for (auto* s : *base->getSoldiers())
		if (row == "s:" + std::to_string(s->getId())) return s->getCraft() == 0 ? 1 : 0;
	for (auto* c : *base->getCrafts())
		if (row == "c:" + std::to_string(c->getId()) + ":" + c->getRules()->getType())
		{
			if (c->getStatus() != "STR_OUT") return 1;
			Base* toBase = screen == "xfer" ? resolveBase(game, std::atoi(extra.c_str())) : nullptr;
			return toBase && Options::canTransferCraftsWhileAirborne && c->getFuel() >= c->getFuelLimit(toBase) ? 1 : 0;
		}
	if (row == "sci" || row == "eng") return std::min(amount, row == "sci" ? base->getAvailableScientists() : base->getAvailableEngineers());
	return 0;
}

// May @a seat mark @a row? A soldier's row belongs to the soldier's owner: nobody sells, sacks or transfers another
// player's soldier, and so no craft to another base with such a soldier aboard. Every other row is everybody's.
bool selMayMark(Game* game, const std::string& key, const std::string& row, int seat)
{
	const bool craft = row.compare(0, 2, "c:") == 0;
	if (row.compare(0, 2, "s:") != 0 && !craft) return true;
	std::string screen, extra; char variant = 'n'; int idx = -1;
	Base* base = selParseKey(key, screen, variant, idx, extra) ? resolveBase(game, idx) : nullptr;
	if (craft && screen != "xfer") return true; // a sold craft leaves its crew at the base
	if (!base) return false;
	if (craft)
	{
		for (auto* c : *base->getCrafts())
			if (row == "c:" + std::to_string(c->getId()) + ":" + c->getRules()->getType()) return othersAboard(base, c, seat).empty();
		return false;
	}
	for (auto* s : *base->getSoldiers())
		if (row == "s:" + std::to_string(s->getId())) return s->getOwnerPlayerId() == seat;
	return false;
}

// What of a row already on the list still stands: as much as the confirm would accept, and nothing when the soldier
// belongs to another player than the one who marked it (it was given away since).
int selStands(Game* game, const std::string& key, const SharedSel& s, const std::string& row, int amount)
{
	auto e = s.editors.find(row);
	return selMayMark(game, key, row, e == s.editors.end() ? -1 : e->second) ? selClamp(game, key, row, amount) : 0;
}

// The number a sel_set asks for in @a row. The sender counted it from the list at "rev". What a confirm has taken from the
// row since then is done, so it is not asked for once more. Without "rev" the number counts as it is.
int selAsked(const SharedSel& s, const Json::Value& payload, const std::string& row)
{
	int asked = payload.get("amount", 0).asInt();
	if (!payload.isMember("rev")) return asked;
	for (const auto& c : s.consumed)
	{
		auto taken = c.rows.find(row);
		if (c.rev >= payload["rev"].asUInt() && taken != c.rows.end()) asked -= taken->second;
	}
	return std::max(0, asked);
}

// FNV-1a 64 over the sorted "row=amount;" pairs: the identity of a consumed selection.
uint64_t selHash(const std::map<std::string, int>& rows)
{
	uint64_t h = 1469598103934665603ULL;
	for (const auto& r : rows)
		for (char ch : r.first + "=" + std::to_string(r.second) + ";") h = (h ^ (unsigned char)ch) * 1099511628211ULL;
	return h;
}

std::map<std::string, int> selMapOf(const Json::Value& v, bool positiveOnly)
{
	std::map<std::string, int> m;
	for (const auto& k : v.isObject() ? v.getMemberNames() : Json::Value::Members())
		if (!positiveOnly || v[k].asInt() > 0) m[k] = v[k].asInt();
	return m;
}

// The list's full state, as every sel_* broadcast carries it (the host resolves it; a replica adopts it verbatim).
Json::Value selStateJson(const std::string& key)
{
	Json::Value st(Json::objectValue);
	auto it = g_sel.find(key);
	st["erased"] = it == g_sel.end();
	if (it == g_sel.end()) return st;
	const char* names[] = { "rows", "editors" };
	const std::map<std::string, int>* maps[] = { &it->second.rows, &it->second.editors };
	for (int i = 0; i < 2; ++i)
	{
		st[names[i]] = Json::Value(Json::objectValue);
		for (const auto& kv : *maps[i]) st[names[i]][kv.first] = kv.second;
	}
	st["edits"] = Json::Value(Json::objectValue);
	for (const auto& row : it->second.edits)
		for (const auto& e : row.second) st["edits"][row.first][std::to_string(e.first)] = e.second;
	st["rev"] = Json::UInt(it->second.rev);
	st["viewers"] = Json::Value(Json::arrayValue);
	for (int seat : it->second.viewers) st["viewers"].append(seat); // std::set: sorted
	return st;
}

// sel_open {key, seed} / sel_set {key, row, amount, eseq, rev} / sel_close {key} / sel_sync {key} (host-origin).
// The host applies the rule and resolves the list's full state into payload["state"]; a replica adopts it. Then this
// machine notes its own open answered and its own edits seen. A malformed payload changes nothing (never a
// reject: a reject would raise a fail box).
void selApplyOp(Game* game, Json::Value& payload, int seat, const std::string& op)
{
	const std::string key = payload.get("key", "").asString(), row = payload.get("row", "").asString();
	std::string screen, extra; char variant = 'n'; int idx = -1;
	if (!selParseKey(key, screen, variant, idx, extra) || (op == "sel_set" && row.empty()))
		{ Log(LOG_WARNING) << "[SHARED] sel: malformed " << op << " (key '" << key << "') ignored"; return; }
	if (isHost())
	{
		auto it = g_sel.find(key);
		if (op == "sel_open")
		{
			SharedSel& s = g_sel[key];
			s.viewers.erase(seat);
			if (s.viewers.empty()) // a lone opener starts the list: at zero, or with its seed
			{
				s.rows.clear(); s.editors.clear(); s.edits.clear();
				for (const auto& r : selMapOf(payload.get("seed", Json::Value()), true))
					if (const int a = selMayMark(game, key, r.first, seat) ? selClamp(game, key, r.first, r.second) : 0) { s.rows[r.first] = a; s.editors[r.first] = seat; }
				++s.rev;
			}
			s.viewers.insert(seat);
		}
		else if (it == g_sel.end())
			Log(LOG_INFO) << "[SHARED] sel: " << op << " for " << key << ", which nobody has open - no change";
		else if (op == "sel_set" && !selMayMark(game, key, row, seat)
			&& (row.compare(0, 2, "c:") != 0 || selAsked(it->second, payload, row) > 0)) // a craft's mark may go at any time
		{
			Log(LOG_WARNING) << "[SHARED] sel: seat " << seat << " may not mark " << row << " on " << key << " (another player's soldier) - no change";
			++it->second.rev; // the sender's screen reads the list again and drops the mark
		}
		else if (op == "sel_set")
		{
			const int a = selClamp(game, key, row, selAsked(it->second, payload, row));
			if (!it->second.rows.count(row)) it->second.edits.erase(row); // the row stood at 0: its records start again
			if (a > 0) it->second.rows[row] = a; else it->second.rows.erase(row);
			it->second.editors[row] = seat; // both kept at amount 0: the sender always sees its echo
			it->second.edits[row][seat] = payload.get("eseq", 0).asInt();
			++it->second.rev;
		}
		else if (op == "sel_close")
			{ it->second.viewers.erase(seat); if (it->second.viewers.empty()) g_sel.erase(it); }
		else // sel_sync: re-clamp to the world as it is now
		{
			std::map<std::string, int> rows;
			for (const auto& r : it->second.rows)
				if (const int a = selStands(game, key, it->second, r.first, r.second)) rows[r.first] = a;
			if (rows != it->second.rows) { it->second.rows = rows; ++it->second.rev; }
		}
		payload["state"] = selStateJson(key);
	}
	else
	{
		const Json::Value st = payload.get("state", Json::Value());
		if (!st.isObject()) { Log(LOG_WARNING) << "[SHARED] sel: " << op << " for " << key << " without a state ignored"; return; }
		if (st.get("erased", false).asBool()) g_sel.erase(key);
		else
		{
			SharedSel& s = g_sel[key];
			s.rows = selMapOf(st["rows"], true); s.editors = selMapOf(st["editors"], false);
			s.rev = st.get("rev", 0).asUInt(); s.edits.clear(); s.viewers.clear();
			const Json::Value edits = st.get("edits", Json::Value(Json::objectValue));
			for (const auto& r : edits.isObject() ? edits.getMemberNames() : Json::Value::Members())
				for (const auto& e : selMapOf(edits[r], false)) s.edits[r][std::atoi(e.first.c_str())] = e.second;
			for (const auto& v : st["viewers"]) s.viewers.insert(v.asInt());
		}
	}
	SelLocal& loc = g_selLocal[key];
	const int me = connectionTCP::localSeat();
	if (op == "sel_open" && seat == me) ++loc.openEchoes;
	// an edit the host did not take is answered too: the screen shows the list's amount again
	if (op == "sel_set" && seat == me) loc.ownSeen[row] = std::max(loc.ownSeen[row], payload.get("eseq", 0).asInt());
	auto it = g_sel.find(key);
	if (it != g_sel.end())
		for (const auto& row : it->second.edits)
			for (const auto& e : row.second)
				if (e.first == me) loc.ownSeen[row.first] = std::max(loc.ownSeen[row.first], e.second);
}

// A stamped confirm applied on a list - host: remember what was consumed, clear the list, rev++ and
// stamp the new rev; replica: clear the mirror and adopt that rev. Every binder then shows zeros.
void selConsume(Json::Value& payload)
{
	const std::string key = payload.get("selKey", "").asString();
	auto it = g_sel.find(key);
	if (it == g_sel.end() || (isHost() ? g_selConfirmKey != key : !payload.isMember("selRevAfter"))) return;
	SharedSel& s = it->second;
	if (isHost())
	{
		s.consumed.push_back({ s.rev, g_selConfirmHash, s.rows });
		if (s.consumed.size() > SEL_CONSUMED_KEPT) s.consumed.pop_front();
		g_selConfirmKey.clear();
	}
	s.rows.clear(); s.editors.clear(); s.edits.clear();
	if (isHost()) payload["selRevAfter"] = Json::UInt(++s.rev);
	else s.rev = payload["selRevAfter"].asUInt();
	Log(LOG_INFO) << "[SHARED] sel: " << key << " consumed (rev " << s.rev << ")";
}

// Before the validate of a confirm stamped with a list the host holds: (i) the duplicate
// of a consumed selection -> true = coop_sel_dup, a success; (ii) the row arrays are rebuilt from the host's clamped
// list (the host applies its current list, whatever rev the confirm saw; page 3 also capped by the stamped selCaps),
// every other key stays the confirmer's; (iii) nothing left on a non-page-3 key -> true; (iv) a key the host does
// not hold -> false, applied as sent. "sell", "transfer" (+ the soldiers' gear), "containment" and "buy" alike.
bool selConfirmRules(Game* game, const PendingCmd& pc, Json::Value& cmdPayload)
{
	g_selConfirmKey.clear();
	if (cmdPayload.isObject()) cmdPayload.removeMember("markedBy"); // the host's own, below
	const std::string key = cmdPayload.get("selKey", "").asString();
	const std::string screen = pc.cmd == "sell" ? "sell|" : pc.cmd == "transfer" ? "xfer|" : pc.cmd == "containment" ? "cont|"
		: pc.cmd == "buy" ? "buy|" : ""; // + buy
	auto it = !screen.empty() && key.compare(0, screen.size(), screen) == 0 ? g_sel.find(key) : g_sel.end();
	if (it == g_sel.end()) return false;
	const SharedSel& s = it->second;
	const uint32_t seenRev = cmdPayload.get("selRev", 0).asUInt();
	const uint64_t seenHash = selHash(selMapOf(cmdPayload.get("selRows", Json::Value()), true));
	for (const auto& c : s.consumed)
		if (seenRev <= c.rev && seenHash == c.hash) return true;
	const bool page3 = key.find("|d|") != std::string::npos;
	const Json::Value caps = cmdPayload.get("selCaps", Json::Value());
	std::map<std::string, int> rows;
	for (const auto& r : s.rows)
	{
		int a = selStands(game, key, s, r.first, r.second);
		if (page3 && r.first.compare(0, 2, "i:") == 0) a = std::min(a, caps.get(r.first, 0).asInt());
		if (a > 0) rows[r.first] = a;
	}
	if (rows.empty() && !page3) return true;
	if (pc.cmd == "buy") // typed rows (Transfer.h: ITEM 0, CRAFT 1, SOLDIER 2, SCIENTIST 3, ENGINEER 4)
	{                    // from the host's list; total (an estimate the validator ignores) and reequip stay the confirmer's
		Json::Value buy(Json::arrayValue);
		for (const auto& r : rows)
		{
			Json::Value e;
			const bool staff = r.first == "sci" || r.first == "eng";
			e["type"] = (int)(r.first == "sci" ? TRANSFER_SCIENTIST : r.first == "eng" ? TRANSFER_ENGINEER : r.first.compare(0, 2, "i:") == 0
				? TRANSFER_ITEM : r.first.compare(0, 3, "cr:") == 0 ? TRANSFER_CRAFT : TRANSFER_SOLDIER);
			e["rule"] = staff ? std::string() : r.first.substr(r.first.find(':') + 1);
			e["qty"] = r.second;
			if (r.first.compare(0, 2, "h:") == 0 && s.editors.count(r.first)) e["owner"] = s.editors.at(r.first); // the row's last editor owns its hires
			buy.append(e);
		}
		cmdPayload["items"] = buy;
		g_selConfirmKey = key; g_selConfirmHash = selHash(rows);
		return false;
	}
	// The rows hold every player's soldiers, each marked by its owner: markedBy {soldier id: seat} says so, whoever confirms.
	// A craft stands there under its row, "c:<id>:<type>".
	Json::Value items(Json::arrayValue), soldiers(Json::arrayValue), crafts(Json::arrayValue), markedBy(Json::objectValue);
	for (const auto& r : rows)
	{
		const size_t p = r.first.find(':', 2);
		Json::Value e;
		if (r.first.compare(0, 2, "i:") == 0) { e["rule"] = r.first.substr(2); e["qty"] = r.second; items.append(e); }
		else if (r.first.compare(0, 2, "s:") == 0)
			{ soldiers.append(std::atoi(r.first.c_str() + 2)); markedBy[r.first.substr(2)] = s.editors.at(r.first); }
		else if (r.first.compare(0, 2, "c:") == 0 && p != std::string::npos)
		{
			e["id"] = std::atoi(r.first.substr(2, p - 2).c_str()); e["type"] = r.first.substr(p + 1); crafts.append(e);
			markedBy[r.first] = s.editors.at(r.first);
		}
	}
	// The soldiers' alternate-equipment gear as item rows, TransferItemsState :784-:817's rule on this world.
	Base* from = pc.cmd == "transfer" ? resolveBase(game, pc.baseId) : nullptr;
	if (from && Options::oxceAlternateCraftEquipmentManagement && !soldiers.empty())
	{
		std::map<const RuleItem*, int> claimed, gear;
		for (const auto& e : items) claimed[game->getMod()->getItem(e["rule"].asString(), false)] += e["qty"].asInt();
		auto take = [&](const RuleItem* rule)
			{ if (rule && claimed[rule] + gear[rule] < from->getStorageItems()->getItem(rule)) gear[rule]++; };
		for (auto* sol : *from->getSoldiers())
			if (rows.count("s:" + std::to_string(sol->getId())))
				for (auto* li : *sol->getEquipmentLayout())
				{
					take(li->getItemType());
					for (int slot = 0; slot < RuleItem::AmmoSlotMax; ++slot) take(li->getAmmoItemForSlot(slot));
				}
		for (const auto& g : gear) { Json::Value e; e["rule"] = g.first->getType(); e["qty"] = g.second; items.append(e); }
	}
	if (pc.cmd == "containment") cmdPayload["prisoners"] = items; // a containment list holds i: rows only
	else
	{
		cmdPayload["items"] = items; cmdPayload["soldiers"] = soldiers; cmdPayload["crafts"] = crafts;
		if (!markedBy.empty()) cmdPayload["markedBy"] = markedBy;
		cmdPayload["scientists"] = rows.count("sci") ? rows["sci"] : 0;
		cmdPayload["engineers"] = rows.count("eng") ? rows["eng"] : 0;
	}
	g_selConfirmKey = key; g_selConfirmHash = selHash(rows);
	return false;
}

void processHostCmd(Game* game, const PendingCmd& pc);

// After a world apply the host re-clamps every list it touched (its base; a transfer's destination and
// every xfer key naming either; baseId < 0 = every list) and sel_syncs each changed one AT ONCE, never through g_cmdQ:
// the apply's broadcast precedes the sel_sync's on the ordered lane, so no queued confirm sees an unclamped list.
void selSyncTouched(Game* game, const PendingCmd& pc)
{
	const int toBase = pc.cmd == "transfer" ? pc.payload.get("toBaseId", -1).asInt() : -1;
	std::vector<std::pair<std::string, int>> changed;
	for (const auto& kv : g_sel)
	{
		std::string screen, extra; char variant = 'n'; int idx = -1;
		if (!selParseKey(kv.first, screen, variant, idx, extra)) continue;
		const std::string other = screen == "xfer" ? extra : "";
		const bool touched = pc.baseId < 0 || idx == pc.baseId || (toBase >= 0 && idx == toBase)
			|| (!other.empty() && (other == std::to_string(pc.baseId) || (toBase >= 0 && other == std::to_string(toBase))));
		for (const auto& r : kv.second.rows)
			if (touched && selStands(game, kv.first, kv.second, r.first, r.second) != r.second) { changed.push_back({ kv.first, idx }); break; }
	}
	for (const auto& c : changed)
	{
		PendingCmd sync;
		sync.cmd = "sel_sync"; sync.seq = ++g_seqCounter; sync.seat = connectionTCP::localSeat();
		sync.baseId = c.second; sync.payload["key"] = c.first; sync.separateProtocol = connectionTCP::isSeparateEconomyStatic();
		processHostCmd(game, sync);
	}
}

// ---- Host-side command processing (main thread) ------------------------------
void rejectHostCmd(Game* game, const PendingCmd& pc, const std::string& reason)
{
	++g_failN;
	setLastFail(reason);
	if (pc.remote)
	{
		Json::Value fail;
		fail["state"] = pc.separateProtocol ? "separate_fail" : "shared_fail";
		fail["seq"] = pc.seq;
		fail["for"] = pc.seat;
		fail["reason"] = reason;
		CoopNet::sendTo(pc.seat, fail);
	}
	else
	{
		// The host's own command failed: surface it locally, exactly as a replica
		// surfaces a shared_fail received from the host (one helper, one
		// dialog, both roles).
		showFail(game, reason);
		recordResult(pc.seq, reason == "coop_sel_dup" ? 1 : -1); // the host's own awaiting screen stays under the box; a duplicate confirm is a success
	}
}

void processHostCmd(Game* game, const PendingCmd& pc)
{
	auto& reg = registry();
	auto hit = reg.find(pc.cmd);
	if (hit == reg.end())
	{
		++g_unknownN;
		rejectHostCmd(game, pc, "unknown command: " + pc.cmd);
		return;
	}

	// The alien player of a PvP campaign commands nothing in the X-COM world: the host refuses every command that
	// arrives from it, whatever its screens allowed. The seat is the one of the connection the command came from, so
	// a command of an X-COM player beside it passes.
	if (pc.remote && game->getSavedGame() && game->getSavedGame()->pvpOneWorldAlienSeat(pc.seat))
	{
		rejectHostCmd(game, pc, "STR_COOP_ACTION_REFUSED");
		setLastFail("alien player command refused");
		Log(LOG_INFO) << "[SHARED] " << pc.cmd << " refused: sent by the alien player";
		return;
	}

	// The host that plays the aliens never changes the X-COM world from its own screens. Its simulation results
	// (simAccept: results and screen-selection sync) are not player actions and pass.
	if (!pc.remote && pc.separateProtocol && game->getSavedGame() && game->getSavedGame()->pvpOneWorldAlienHere())
	{
		using SimValidator = bool (*)(Game*, const Json::Value&, Base*, int, int64_t&, std::string&);
		const SimValidator* fn = hit->second.validate.target<SimValidator>();
		if (!fn || *fn != &simAccept)
		{
			rejectHostCmd(game, pc, "STR_COOP_ACTION_REFUSED");
			setLastFail("alien player command refused");
			Log(LOG_INFO) << "[SHARED] " << pc.cmd << " refused: the alien player's own screens";
			return;
		}
	}

	// A screen's sel_close may be queued in the teardown frame before the world is dropped.
	if (!game->getSavedGame() && pc.cmd.compare(0, 4, "sel_") == 0) { Log(LOG_WARNING) << "[SHARED] " << pc.cmd << " dropped: no world"; return; }
	// The sender named its bases by index in ITS list and by key; this machine's
	// index for the same base is what replicas and appliers use from here on.
	Base* base = resolveBaseRef(game, pc.baseId, pc.baseKey);
	const int hostBaseId = base ? baseIndex(game, base) : (pc.baseKey ? -1 : pc.baseId);
	Json::Value cmdPayload = pc.payload;
	resolvePayloadBaseRefs(game, cmdPayload);
	// A purchase's hired soldiers, craft ids and owners are the host's own results: never taken from an order.
	if (pc.remote && pc.cmd == "buy" && cmdPayload["items"].isArray())
		for (Json::Value& row : cmdPayload["items"])
			for (const char* field : { "soldiers", "craftIds", "owner" })
				if (row.isObject()) row.removeMember(field);
	// Nor are the owner of a new base, who is the sender, and its key.
	if (pc.remote && pc.cmd == "base_new" && cmdPayload.isObject())
	{
		cmdPayload["ownerPlayerName"] = connectionTCP::seatName(pc.seat);
		cmdPayload.removeMember("coopbaseid");
	}
	// The host already ran a simulation result when it queued it; it runs any other command now.
	using SimValidator = bool (*)(Game*, const Json::Value&, Base*, int, int64_t&, std::string&);
	const SimValidator* fn = hit->second.validate.target<SimValidator>();
	const bool simResult = fn && *fn == &simAccept;
	// Only this host's own simulation makes results, so one that the other player sends is refused, whatever its name.
	// The inputs of that player's screens which have no check of their own share the validator.
	static const std::set<std::string> uncheckedInputs = { "df_cmd", "land_reply", "sel_open", "sel_set", "sel_close" };
	if (pc.remote && simResult && !uncheckedInputs.count(pc.cmd))
	{
		rejectHostCmd(game, pc, "STR_COOP_ACTION_REFUSED");
		setLastFail("host result command refused");
		Log(LOG_WARNING) << "[SHARED] " << pc.cmd << " refused: only the host's own simulation makes it";
		return;
	}
	// Schema-3 SEPARATE policy is intentionally stricter than SHARED.  A seat may
	// mutate only bases carrying its player name. The explicit player-facing
	// foreign-base exceptions are the agreed co-op services: purchasing into that
	// base and equipping/rearming a craft stationed there. Host simulation results
	// are not player actions: they must reach every replica even when the affected
	// base belongs to another player (most visibly transfer_arrived, which removes
	// an arrived soldier from the replica's Transfers list). Keep the distinction
	// host-side so a stale or modified client UI can never bypass ownership.
	if (pc.separateProtocol && base && game && game->getSavedGame()
		&& game->getSavedGame()->isSeparateSingleWorld())
	{
		const std::string playerName = connectionTCP::seatName(pc.seat);
		const bool foreign = !base->isOwnedByPlayer(playerName);
		const bool foreignAllowed = SeparateEcon::allowsForeignBaseCommand(
			pc.cmd, pc.remote, cmdPayload, base, pc.seat)
			|| CoopBattleSale::allows(pc.cmd, cmdPayload, base, playerName) // the recovered items' list
			|| (!pc.remote && pc.cmd == "sel_sync");                        // that list, as the host holds it
		if (foreign && !foreignAllowed)
		{
			// Normal Separate UI permissions prevent most of these actions; the
			// host keeps the security boundary. Tell the player who asked (the
			// remote initiator gets separate_fail, the host's own command shows
			// the fail dialog locally) instead of dropping it silently. The host
			// diagnostic keeps its own text for the harness. A host simulation
			// result (simAccept validator) is not a player action: no dialog.
			if (simResult)
				++g_failN;
			else
				rejectHostCmd(game, pc, "STR_COOP_ACTION_REFUSED");
			setLastFail("foreign base command rejected");
			return;
		}
	}
	// A flight order, a dogfight command and a landing answer name a base and a craft, and the craft may be at another
	// base (resolveOrderCraft): its own base decides whose craft it is.
	if (pc.separateProtocol && game->getSavedGame() && game->getSavedGame()->isSeparateSingleWorld()
		&& (pc.cmd == "craft_launch" || pc.cmd == "craft_retarget" || pc.cmd == "craft_return"
			|| pc.cmd == "craft_patrol" || pc.cmd == "craft_weapon_disable" || pc.cmd == "df_cmd" || pc.cmd == "land_reply"))
	{
		// a dogfight command names its base in the payload; without one it is stale (that base is gone)
		Base* named = pc.cmd == "df_cmd" ? resolveBase(game, cmdPayload.get("baseId", -1).asInt()) : base;
		if (!named && pc.cmd == "df_cmd")
		{
			Log(LOG_INFO) << "[SHARED] df_cmd dropped: it names no base";
			return;
		}
		const Craft* craft = resolveOrderCraft(game, cmdPayload, named);
		if (craft && craft->getBase() && !craft->getBase()->isOwnedByPlayer(connectionTCP::seatName(pc.seat)))
		{
			rejectHostCmd(game, pc, "STR_COOP_ACTION_REFUSED");
			setLastFail("foreign craft command rejected");
			return;
		}
	}
	SavedGame* save = game->getSavedGame();
	// A host simulation result (prod_done, research_done, ...) settles the base
	// owner's wallet, so it reports that wallet to replicas, not the host seat's.
	const std::string fundsPlayer = !pc.separateProtocol ? std::string()
		: (!pc.remote && base && !base->getOwnerPlayerName().empty()
			&& SeparateEcon::isHostSimulationResult(pc.cmd))
			? base->getOwnerPlayerName() : connectionTCP::seatName(pc.seat);
	if (pc.separateProtocol && save)
		save->setSeparateFundsContext(fundsPlayer);
	int64_t cost = 0;
	std::string failReason;
	++g_cmdN;
	// a stamped confirm is checked and rewritten from the host's list before the validate.
	if (selConfirmRules(game, pc, cmdPayload)) // a success
	{
		if (pc.separateProtocol && save) save->clearSeparateFundsContext();
		rejectHostCmd(game, pc, "coop_sel_dup");
		return;
	}
	if (!hit->second.validate(game, cmdPayload, base, pc.seat, cost, failReason))
	{
		if (pc.separateProtocol && save) save->clearSeparateFundsContext();
		rejectHostCmd(game, pc, failReason.empty() ? "rejected" : failReason);
		return;
	}

	// Passed: debit the authoritative funds, apply the mutation, then broadcast
	// shared_apply (carrying the post-mutation funds) to every client and shared_ok
	// to the player who sent the order. The applier gets a MUTABLE payload copy so it can resolve
	// host-only RNG into it (e.g. buy serializes generated soldiers); the resolved
	// payload is what we broadcast, so replicas reconstruct instead of re-rolling.
	// Replicas hold the host's base order up to this command, so the broadcast
	// names the base by the host's index from before the apply (and its key).
	const int baseKey = base ? base->_coop_base_id : 0;
	// Separate: a sale on the page after a battle pays every player who had a unit in that battle.
	const bool battleSale = pc.separateProtocol && pc.cmd == "sell" && cmdPayload.get("debrief", false).asBool()
		&& CoopBattleSale::isAt(base);
	if (battleSale) CoopBattleSale::pay(save, -cost);
	else save->setFunds(save->getFunds() - cost);
	Json::Value payload = cmdPayload;
	hit->second.apply(game, payload, base, pc.seat);
	++g_applyN;

	Json::Value apply;
	apply["state"] = pc.separateProtocol ? "separate_apply" : "shared_apply";
	apply["cmd"] = pc.cmd;
	apply["seq"] = pc.seq;
	apply["seat"] = pc.seat;
	apply["baseId"] = hostBaseId;
	apply["baseKey"] = baseKey;
	apply["hour"] = simResult && !pc.remote ? pc.hour : g_transferHour; // what a new transfer's hours count from
	apply["payload"] = payload;
	apply["funds"] = Json::Value::Int64(save->getFunds());
	if (pc.separateProtocol) apply["fundsPlayer"] = fundsPlayer;
	if (battleSale) apply["wallets"] = CoopBattleSale::wallets(save);
	// Carry the host's authoritative current-month income/expenditure tails
	// (read AFTER apply, so they include any gross flow the applier booked, e.g. a
	// prod_done that both sells and restarts a unit). The replica adopts these
	// verbatim instead of net-inferring them from setFunds, keeping the Graphs->
	// Finance series exactly the host's. Funds alone are not enough: the host's
	// gross income/expenditure decomposition cannot be reconstructed from the net.
	if (!save->getIncomes().empty())
		apply["incTail"] = Json::Value::Int64(save->getIncomes().back());
	if (!save->getExpenditures().empty())
		apply["expTail"] = Json::Value::Int64(save->getExpenditures().back());
	broadcast(game, apply);

	if (pc.remote)
	{
		Json::Value ok;
		ok["state"] = pc.separateProtocol ? "separate_ok" : "shared_ok";
		ok["seq"] = pc.seq;
		ok["for"] = pc.seat;
		CoopNet::sendTo(pc.seat, ok);
		++g_okN;
	}

	// The host's own open screens are as stale as a replica's after an
	// apply (a client's buy moves the host's funds too), so both roles notify.
	fireApplyListener(pc.cmd, hostBaseId, pc.seat);
	if (!pc.remote) recordResult(pc.seq, 1); // the host's own awaiting screen closes
	if (pc.cmd.compare(0, 4, "sel_") != 0) selSyncTouched(game, pc); // re-clamp the touched lists now
	if (pc.separateProtocol && save) save->clearSeparateFundsContext();
}

// ---- Replica-side apply (main thread) ----------------------------------------
// Every transfer without an arrival hour gets it: its hours were left at @a hour. The replica's clock can be past
// that hour (the host's time and its commands travel apart), then the hours are counted down to the clock at once.
void setArrivalHours(SavedGame* save, int hour)
{
	if (!save || !save->getTime()) return;
	const int now = save->getTime()->getTotalHours();
	for (auto* base : *save->getBases())
		for (auto* transfer : *base->getTransfers())
		{
			transfer->setArrivalHour(hour);
			if (now > hour) transfer->countDownTo(now);
		}
}

int clockHour(SavedGame* save)
{
	return save && save->getTime() ? save->getTime()->getTotalHours() : 0;
}

void processApply(Game* game, const Json::Value& ap)
{
	SavedGame* save = game->getSavedGame();
	const bool separateApply = ap.get("state", "").asString() == "separate_apply";
	if (save && separateApply)
	{
		std::string fundsPlayer = ap.get("fundsPlayer", "").asString();
		if (fundsPlayer.empty())
			fundsPlayer = connectionTCP::seatName(ap.get("seat", 0).asInt());
		save->setSeparateFundsContext(fundsPlayer);
	}
	// Funds are host-authoritative: adopt them from the packet no matter what, so
	// the replica cannot drift even if the mutation itself cannot be reconstructed.
	if (save && ap.isMember("funds"))
	{
		if (ap.isMember("incTail") && ap.isMember("expTail"))
		{
			// Adopt the host's authoritative funds AND its income/expenditure
			// tails verbatim. setFunds() would net-infer the direction from the delta
			// and drift the Graphs->Finance series (the host reached this value through
			// gross income AND expenditure, e.g. a prod_done that sells + restarts a
			// unit); setFundsRaw() moves only _funds.back(), then we copy the tails.
			save->setFundsRaw(ap["funds"].asInt64());
			if (!save->getIncomes().empty())
				save->getIncomes().back() = ap["incTail"].asInt64();
			if (!save->getExpenditures().empty())
				save->getExpenditures().back() = ap["expTail"].asInt64();
		}
		else
		{
			// Legacy packet without the series tails: keep the old net-inference so
			// funds still stay exact (series may drift, as before the fix).
			save->setFunds(ap["funds"].asInt64());
		}
	}

	if (separateApply) CoopBattleSale::adoptWallets(save, ap["wallets"]); // a sale that several players share

	std::string cmd = ap.get("cmd", "").asString();
	Base* base = resolveBaseRef(game, ap.get("baseId", -1).asInt(), ap.get("baseKey", 0).asInt());
	const int applyBaseId = base ? baseIndex(game, base) : ap.get("baseId", -1).asInt();
	auto& reg = registry();
	auto hit = reg.find(cmd);
	// NOTE: no "!base" early-return here. A creation command (base_new) carries
	// baseId=-1 (no existing base) and its applier ignores @a base; every OTHER
	// applier already null-guards @a base itself (if (!base) return;), so passing a
	// null base straight through is safe and keeps base creation working on replicas.
	if (hit == reg.end())
	{
		if (save && separateApply) save->clearSeparateFundsContext();
		return;
	}

	// Mutable copy for the applier signature; the replica only READS the resolved
	// payload (host already resolved any RNG before broadcasting).
	Json::Value payload = ap["payload"];
	resolvePayloadBaseRefs(game, payload);
	int seat = ap.get("seat", 0).asInt();
	setArrivalHours(save, clockHour(save)); // the transfers of a world loaded since the last clock change
	hit->second.apply(game, payload, base, seat);
	setArrivalHours(save, ap.get("hour", clockHour(save)).asInt()); // the ones this command made
	if (save && separateApply) save->clearSeparateFundsContext();
	++g_applyN;

	// Tell the open screen its world just moved under it.
	fireApplyListener(cmd, applyBaseId, seat);
}

} // anonymous namespace

// see SharedEcon.h.
std::vector<Soldier*> promotionSoldiers(Game* game, const Soldier* soldier)
{
	std::vector<Soldier*> all = game->getSavedGame()->getAllActiveSoldiers();
	if (!soldier || !game->getSavedGame()->isSeparateSingleWorld()) return all;
	std::vector<Soldier*> own;
	for (auto* s : all)
		if (s->getOwnerPlayerId() == soldier->getOwnerPlayerId()) own.push_back(s);
	return own;
}

// ---- Public API --------------------------------------------------------------

// coop: the SHARED pre-battle equip end's soldier
// gear records (both called from connectionTCP.cpp). soldierEquipRecord / soldierEquipAdopt sit in the anonymous namespace above;
// these two are their public seam. HOST: one record per battle unit with a geoscape soldier - id, layout, personal, personalArmor
// (no name).
Json::Value equipEndGearRecords(SavedBattleGame* save)
{
	Json::Value out(Json::arrayValue);
	if (!save)
		return out;
	for (BattleUnit* bu : *save->getUnits())
	{
		Soldier* s = bu ? bu->getGeoscapeSoldier() : nullptr;
		if (!s)
			continue;
		Json::Value r = soldierEquipRecord(s);
		r.removeMember("name"); // the gear only
		out.append(r);
	}
	return out;
}

// coop: CLIENT - each record into the soldier of this machine's battle unit with that soldier id (soldierEquipAdopt: the
// present fields only). Returns the records adopted; a record with no such unit is skipped.
int equipEndGearAdopt(Game* game, SavedBattleGame* save, const Json::Value& records)
{
	int adopted = 0;
	if (!game || !save || !records.isArray())
		return adopted;
	for (const auto& r : records)
	{
		const int id = r.get("id", -1).asInt();
		for (BattleUnit* bu : *save->getUnits())
		{
			Soldier* s = bu ? bu->getGeoscapeSoldier() : nullptr;
			if (s && s->getId() == id)
			{
				soldierEquipAdopt(game, s, r);
				++adopted;
				break;
			}
		}
	}
	return adopted;
}

void registerCmd(const std::string& cmd, CmdValidator validate, CmdApplier apply)
{
	registry()[cmd] = Handler{ std::move(validate), std::move(apply) };
}

// ---- Apply notification ---------------------------------------------
void setApplyListener(const void* owner, ApplyListener listener)
{
	g_listenerOwner = owner;
	g_listener = std::move(listener);
}

void clearApplyListener(const void* owner)
{
	// Only the CURRENT owner may clear. A popped screen's destructor runs one
	// frame late - by then its replacement already registered, and an
	// unconditional clear here would kill live refresh for good.
	if (g_listenerOwner != owner) return;
	g_listenerOwner = nullptr;
	g_listener = nullptr;
}

int lastApplySeat()
{
	return g_lastApplySeat.load();
}

int baseIndex(Game* game, const Base* base)
{
	if (!game || !game->getSavedGame() || !base) return -1;
	auto* bases = game->getSavedGame()->getBases();
	for (size_t i = 0; i < bases->size(); ++i)
		if ((*bases)[i] == base) return (int)i;
	return -1;
}

Base* resolveBaseReference(Game* game, int baseId, int baseKey)
{
	return resolveBaseRef(game, baseId, baseKey);
}

int baseMoveTarget(Game* game, const Base* base)
{
	const int from = baseIndex(game, base);
	if (from <= 0) return -1;
	SavedGame* save = game->getSavedGame();
	if (!save->isSeparateSingleWorld()) return from - 1;
	// The Separate strip lists each player's own bases together, so a base moves
	// past the previous base of the same owner.
	auto* bases = save->getBases();
	for (int i = from - 1; i >= 0; --i)
		if ((*bases)[i]->getOwnerPlayerName() == base->getOwnerPlayerName()) return i;
	return -1;
}

void ScreenRefresh::bind(Game* game, const void* owner, Base* base, bool wantProgress)
{
	if (!game || !game->getCoopMod() || !(game->getCoopMod()->isSharedCampaign() || game->getCoopMod()->isSeparateCampaign())) return;
	_game = game;
	_base = base;
	_wantProgress = wantProgress;
	_bound = true;
	setApplyListener(owner, [this](const std::string& cmd, int applyBaseId)
	{
		// day_tick is pure progress bookkeeping (wound recovery, research/production
		// "days left"). List views want it; a command screen must NOT throw away the
		// player's half-entered order once per game-day because of it.
		if (cmd.compare(0, 4, "sel_") == 0) return; // selection traffic never rebuilds a screen
		if (!_wantProgress && cmd == "day_tick") return;
		if (!_wantProgress && cmd == "soldier_fx") return; // per-day soldier bookkeeping, like day_tick
		// applyBaseId < 0 = world-scoped (funds-only, base creation, dogfights):
		// always relevant. Otherwise only this screen's own base matters.
		if (applyBaseId >= 0 && _base)
		{
			int mine = baseIndex(_game, _base);
			if (mine >= 0 && mine != applyBaseId) return;
		}
		_dirty = true;
	});
}

void ScreenRefresh::unbind(const void* owner)
{
	clearApplyListener(owner);
	_bound = false;
}

bool ScreenRefresh::consume()
{
	if (!_dirty) return false;
	_dirty = false;
	return true;
}

// The sentence for a refusal. A reason is an STR_ id with an entry in the language files, or one of the short texts the
// handlers use (the log and the tests read those).
static std::string failSentence(Game* game, const std::string& reason)
{
	static const std::map<std::string, std::string> sentences = {
		{ "base not found", "STR_COOP_REFUSED_BASE_GONE" },
		{ "source base not found", "STR_COOP_REFUSED_BASE_GONE" },
		{ "bad destination base", "STR_COOP_REFUSED_BASE_GONE" },
		{ "craft not found", "STR_COOP_REFUSED_CRAFT_GONE" },
		{ "craft not ready", "STR_COOP_REFUSED_CRAFT_BUSY" },
		{ "craft not sellable", "STR_COOP_REFUSED_CRAFT_BUSY" },
		{ "craft not transferable", "STR_COOP_REFUSED_CRAFT_BUSY" },
		{ "craft out on mission", "STR_COOP_REFUSED_CRAFT_BUSY" },
		{ "target not found", "STR_COOP_REFUSED_TARGET_GONE" },
		{ "soldier not found", "STR_COOP_REFUSED_SOLDIER_GONE" },
		{ "soldier not sellable", "STR_COOP_REFUSED_SOLDIER_BUSY" },
		{ "soldier not transferable", "STR_COOP_REFUSED_SOLDIER_BUSY" },
		{ "soldier not eligible", "STR_COOP_REFUSED_SOLDIER_BUSY" },
		{ "soldier cannot train", "STR_COOP_REFUSED_SOLDIER_BUSY" },
		{ "soldier not owned by player", "STR_COOP_NOT_YOUR_SOLDIER" },
		{ "not your soldier", "STR_COOP_NOT_YOUR_SOLDIER" },
		{ "not enough scientists", "STR_NOT_ENOUGH_SCIENTISTS" },
		{ "not enough engineers", "STR_NOT_ENOUGH_ENGINEERS" },
		{ "not enough items", "STR_NOT_ENOUGH_ITEMS" },
		{ "armor not in base stores", "STR_NOT_ENOUGH_ITEMS" },
		{ "no free training space", "STR_COOP_REFUSED_NO_TRAINING_SPACE" },
		{ "facility not found", "STR_COOP_REFUSED_FACILITY_GONE" },
		{ "mind shield not found", "STR_COOP_REFUSED_FACILITY_GONE" },
		{ "research not running", "STR_COOP_REFUSED_PROJECT_GONE" },
		{ "production not running", "STR_COOP_REFUSED_PROJECT_GONE" },
	};
	const std::string aboard = std::string(OTHERS_ABOARD) + ":";
	if (reason.compare(0, aboard.size(), aboard) == 0)
	{
		std::istringstream list(reason.substr(aboard.size()));
		std::vector<int> seats;
		for (int seat; list >> seat; ) seats.push_back(seat);
		return game->getLanguage()->getString("STR_COOP_CRAFT_OTHERS_ABOARD").arg(CoopNames::ofSeats(game->getLanguage(), seats));
	}
	// "research not running: <name>" is looked up without the name
	const auto known = sentences.find(reason.substr(0, reason.find(':')));
	const std::string id = known == sentences.end() ? reason : known->second;
	const std::string text = game->getLanguage()->getString(id);
	// No entry and no sentence of its own: say that the host refused, and keep the reason for a report.
	if (text == id && (id.compare(0, 4, "STR_") == 0 || std::islower((unsigned char)id[0])))
		return std::string(game->getLanguage()->getString("STR_COOP_REFUSED_OTHER")) + " (" + reason + ")";
	return text;
}

void showFail(Game* game, const std::string& reason)
{
	if (!game) return;
	if (reason == "coop_forced_resolved") return; // no box - the forced screen closes itself
	if (reason == "coop_sel_dup") return; // a duplicate confirm is a success - no box
	std::string text = "The host rejected your command.";
	if (!reason.empty() && game->getLanguage())
	{
		text = failSentence(game, reason);
	}
	connectionTCP::sharedFailReason = text;
	game->pushState(new CoopState(COOP_DLG_SHARED_FAIL));
}

void init()
{
	if (g_inited) return;
	g_inited = true;
	registerCmd("buy", &buyValidate, &buyApply);
	// Economy commands (client -> host mutation requests).
	registerCmd("sell",        &sellValidate,        &sellApply);
	registerCmd("containment", &containmentValidate, &containmentApply);
	registerCmd("transfer",    &transferValidate,    &transferApply);
	// craft pilot picks (player-origin from either seat; the host resolves the list).
	registerCmd("craft_pilots", &craftPilotsValidate, &craftPilotsApply);
	// Research + manufacture commands (client -> host mutation requests).
	registerCmd("res_start",   &resStartValidate,    &resStartApply);
	registerCmd("res_alloc",   &resAllocValidate,    &resAllocApply);
	registerCmd("res_cancel",  &resCancelValidate,   &resCancelApply);
	registerCmd("man_start",   &manStartValidate,    &manStartApply);
	registerCmd("man_alloc",   &manAllocValidate,    &manAllocApply);
	registerCmd("man_cancel",  &manCancelValidate,   &manCancelApply);
	// Facilities / bases (client -> host mutation requests).
	registerCmd("fac_build",     &facBuildValidate,     &facBuildApply);
	registerCmd("fac_dismantle", &facDismantleValidate, &facDismantleApply);
	registerCmd("base_rename",   &baseRenameValidate,   &baseRenameApply);
	registerCmd("soldier_rename", &soldierRenameValidate, &soldierRenameApply);
	registerCmd("soldier_gift",   &soldierGiftValidate,   &soldierGiftApply);
	// A soldier transformation: the host runs it once and every machine adopts it.
	registerCmd("soldier_transform", &soldierTransformValidate, &soldierTransformApply);
	registerCmd("sack",          &sackValidate,         &sackApply);
	registerCmd("base_new",      &baseNewValidate,      &baseNewApply);
	// base_destroyed: host-originated (retaliation); replica-only apply.
	registerCmd("base_destroyed", &simAccept, &baseDestroyedApply);
	// Craft orders (any player -> host; last-command-wins by arrival order).
	registerCmd("craft_launch",   &craftOrderValidate,  &craftOrderApply);
	registerCmd("craft_retarget", &craftOrderValidate,  &craftOrderApply);
	registerCmd("craft_return",   &craftExistsValidate, &craftReturnApply);
	registerCmd("craft_patrol",   &craftPatrolValidate, &craftPatrolApply);
	// the mind-shield and craft-weapon switches (player-origin from either seat; host-origin from the host's dogfight).
	registerCmd("fac_disable",          &facDisableValidate,         &facDisableApply);
	registerCmd("craft_weapon_disable", &craftWeaponDisableValidate, &craftWeaponDisableApply);

	// Shared-world squad assembly (mixed-owner deployment).
	registerCmd("craft_assign",   &craftAssignValidate, &craftAssignApply);
	// Shared-world craft equipment loadout (base-screen equip).
	registerCmd("craft_equip",    &craftEquipValidate,  &craftEquipApply);
	// A craft equipment template load (the whole loadout as one command).
	registerCmd("craft_loadout",  &craftLoadoutValidate, &craftLoadoutApply);
	// The sibling base-screen store mutators (arm/rearm a craft
	// weapon; change a soldier's armor - SoldierArmorState + CraftArmorState).
	registerCmd("craft_rearm",    &craftRearmValidate,  &craftRearmApply);
	registerCmd("soldier_armor",  &soldierArmorValidate, &soldierArmorApply);
	registerCmd("soldier_equip",  &soldierEquipValidate, &soldierEquipApply); // base-screen OK, player-origin, owner-gated
	registerCmd("equip_template", &equipTemplateValidate, &equipTemplateApply); // a template save, player-origin, last write wins
	registerCmd("craft_deployment", &craftDeploymentValidate, &craftDeploymentApply); // a craft type's generic deployment, player-origin, last write wins
	// manual promotion and nationality (player-origin from either seat; the host resolves the rank).
	registerCmd("soldier_rank",   &soldierRankValidate,   &soldierRankApply);
	registerCmd("soldier_nationality", &soldierNationalityValidate, &soldierNationalityApply);
	registerCmd("soldier_voice", &soldierVoiceValidate, &soldierVoiceApply);
	// the names and looks a player picks: the soldier's look, the craft's name and skin, the name of a site on the globe
	registerCmd("soldier_look",  &soldierLookValidate,  &soldierLookApply);
	registerCmd("craft_rename",  &craftRenameValidate,  &craftRenameApply);
	registerCmd("craft_skin",    &craftSkinValidate,    &craftSkinApply);
	registerCmd("target_rename", &targetRenameValidate, &targetRenameApply);
	// psi training allocations (player-origin; own soldiers only, the host resolves the flag).
	registerCmd("soldier_psi_training", &soldierPsiTrainingValidate, &soldierPsiTrainingApply);
	// The training screens' flags (martial and psi): the host runs the training.
	registerCmd("soldier_training", &soldierTrainingValidate, &soldierTrainingApply);
	// The equipment layouts an inventory screen at a base produced (the host builds
	// every battle from them).
	registerCmd("soldier_layout", &soldierLayoutValidate, &soldierLayoutApply);
	// The base list order and a player's roster order, kept the same on every
	// machine (the mini base strip move and the roster screens' move up / down).
	registerCmd("base_move",      &baseMoveValidate,     &baseMoveApply);
	registerCmd("soldier_order",  &soldierOrderValidate, &soldierOrderApply);
	// Separate: a client's saved soldier layout or craft loadout slot, kept in
	// that player's profile on the host.
	registerCmd("equipment_template", &SeparateEcon::validateEquipmentTemplate,
		&SeparateEcon::applyEquipmentTemplate);
	// Shared/replicated dogfights: host-originated membership broadcast
	// (df_open, full set + epoch each change; replica reconciles its render-only
	// windows). df_state (per-tick render frames) rides the SNAP_DOGFIGHT conflation
	// slot, NOT this reliable FIFO lane, so it has no registerCmd entry.
	registerCmd("df_open", &simAccept, &dfOpenApply);
	// Replicated control: client->host dogfight command (stance / weapon /
	// disengage / self-destruct). Host applies to the authoritative sim in receive-order.
	registerCmd("df_cmd", &simAccept, &dfCmdApply);
	// Landing broker: host-origin prompt (seat-gated replica applier);
	// initiator-reported answer (host-only applier).
	registerCmd("land_prompt", &simAccept, &landPromptApply);
	registerCmd("land_reply",  &simAccept, &landReplyApply);
	registerCmd("land_close",  &simAccept, &landCloseApply);
	// Playtest (waypoint arrival): host-origin alert so replicas pop the "reached
	// destination" popup and clear the stale destination line + orphan waypoint marker.
	registerCmd("patrol_prompt", &simAccept, &patrolPromptApply);
	// Generic informational-alert replication: ONE command for every host-sim popup the
	// frozen replica would otherwise never see (UFO lost, low fuel, items arriving,
	// new-possibility dialogs, training finished, ...). Replica-only applier.
	registerCmd("alert", &simAccept, &alertApply);
	registerCmd("geo_event", &simAccept, &geoEventApply); // host-origin event result, replica-only
	// Host-authoritative alien-base discovery: a shared-world mutation, so the replica
	// must NOT roll its own (it used to, and the two could disagree).
	registerCmd("alien_base_found", &simAccept, &alienBaseFoundApply);
	registerCmd("alien_bases", &simAccept, &alienBasesApply); // host-origin, replica-only
	// Missile-UFO base bombardment: facilities lost host-side must reach the replica
	// (shared world), and the "damaged but survived" dialog with it.
	registerCmd("base_damaged", &simAccept, &baseDamagedApply);
	// Host simulation-result mirrors (always-accept validator; appliers
	// run replica-side only).
	registerCmd("research_done",    &simAccept, &researchDoneApply);
	registerCmd("research_fx", &simAccept, &researchFxApply);
	registerCmd("research_grant", &simAccept, &researchGrantApply);
	registerCmd("arc_research", &simAccept, &arcResearchApply); // host-origin, Separate replica only
	registerCmd("research_effects", &simAccept, &researchEffectsApply);
	registerCmd("world_extras",     &simAccept, &worldExtrasApply);
	registerCmd("month_scores",     &simAccept, &monthScoresApply); // host-origin, replica-only
	registerCmd("fac_done",         &simAccept, &facDoneApply);
	registerCmd("prod_done",        &simAccept, &prodDoneApply);
	registerCmd("transfer_arrived", &simAccept, &transferArrivedApply);
	registerCmd("base_upkeep",      &simAccept, &baseUpkeepApply); // host-origin, replica-only
	registerCmd("prod_fx",          &simAccept, &prodFxApply); // host-origin, replica-only
	registerCmd("day_tick",         &simAccept, &dayTickApply);
	registerCmd("soldier_fx",       &simAccept, &soldierFxApply); // host-origin, replica-only
	registerCmd("unassign_wounded", &simAccept, &unassignWoundedApply); // host-origin, replica-only
	registerCmd("craft_lost",       &simAccept, &craftLostApply); // host-origin, replica-only (applied from the replica's geoscape)
	// the shared selection - the host resolves the list's state, replicas adopt it.
	registerCmd("sel_open", &simAccept, [](Game* g, Json::Value& p, Base*, int seat) { selApplyOp(g, p, seat, "sel_open"); });
	registerCmd("sel_set", &simAccept, [](Game* g, Json::Value& p, Base*, int seat) { selApplyOp(g, p, seat, "sel_set"); });
	registerCmd("sel_close", &simAccept, [](Game* g, Json::Value& p, Base*, int seat) { selApplyOp(g, p, seat, "sel_close"); });
	registerCmd("sel_sync", &simAccept, [](Game* g, Json::Value& p, Base*, int seat) { selApplyOp(g, p, seat, "sel_sync"); }); // host-origin
}

void broadcast(Game* game, const Json::Value& msg)
{
	if (!game || !game->getCoopMod()) return;
	CoopNet::sendAll(msg);
}

// df_state router (REPLICA only). df_state rides the SNAP_DOGFIGHT
// conflation slot (a raw top-level message, NOT the shared_apply lane), so
// connectionTCP::onTCPMessage hands it straight here. The GeoscapeState
// epoch-guards it against the reshuffle race and routes each frame to the
// matching render-only window by (craftId, craftType, ufoId).
void applyDogfightState(Game* game, const Json::Value& obj)
{
	if (!game || connectionTCP::getHost()) return; // host renders from its own sim
	GeoscapeState* gs = findGeoState(game);
	if (gs) gs->sharedApplyDogfightState(obj);
}

void requestDogfightSet(Game* game)
{
	if (!game || !game->getCoopMod()) return;
	Json::Value req;
	req["state"] = "df_request";
	CoopNet::sendToHost(req);
}

void resendDogfightSet(Game* game)
{
	if (!game || !connectionTCP::getServerOwner()) return;
	if (GeoscapeState* gs = findGeoState(game)) gs->sharedResendDogfightSet();
}

void beginRestreamHold();
void releaseHeldResults(Game* game);

// Every machine numbers its own orders, so an answer's number alone does not say whose order it answers: the host names
// that player's seat. An older host names none, then the answer is for this machine.
static bool answersThisMachine(const Json::Value& answer)
{
	return !answer.isMember("for") || answer["for"].asInt() == connectionTCP::localSeat();
}

bool onMessage(Game* game, const std::string& state, const Json::Value& obj)
{
	if (state == "shared_restream_mark" || state == "separate_restream_mark")
	{
		// The host just snapshotted its world for a restream (sharedResyncStream).
		if (!connectionTCP::getServerOwner())
			beginRestreamHold();
		return true;
	}
	if (state == "shared_cmd" || state == "separate_cmd")
	{
		// Only the host validates/applies commands; a replica ignores stray cmds.
		if (isHost())
		{
			PendingCmd pc;
			pc.cmd = obj.get("cmd", "").asString();
			pc.seq = obj.get("seq", 0).asInt();
			// The order comes from that player's connection, so it is that player's, whatever seat it names.
			pc.seat = CoopNet::sender();
			pc.baseId = obj.get("baseId", -1).asInt();
			pc.baseKey = obj.get("baseKey", 0).asInt();
			pc.payload = obj["payload"];
			pc.remote = true;
			pc.separateProtocol = (state == "separate_cmd");
			std::lock_guard<std::mutex> lk(g_mx);
			g_cmdQ.push_back(std::move(pc));
		}
		return true;
	}
	if (state == "shared_apply" || state == "separate_apply")
	{
		// Replicas (and only replicas) adopt applied mutations. The host applied
		// at broadcast time and must never re-apply its own broadcast.
		if (!isHost())
		{
			std::lock_guard<std::mutex> lk(g_mx);
			g_applyQ.push_back(obj);
		}
		return true;
	}
	if (state == "shared_ok" || state == "separate_ok")
	{
		if (!answersThisMachine(obj)) return true;
		++g_okN; // informational: the mutation self-applies from shared_apply
		recordResult(obj.get("seq", 0).asInt(), 1); // an awaiting screen closes on it
		return true;
	}
	if (state == "shared_fail" || state == "separate_fail")
	{
		if (!answersThisMachine(obj)) return true;
		std::string reason = obj.get("reason", "").asString();
		++g_failN;
		setLastFail(reason);
		std::lock_guard<std::mutex> lk(g_mx);
		g_failQ.push_back({ reason, obj.get("seq", 0).asInt() });
		return true;
	}
	if (state == "shared_resync_request" || state == "separate_resync_request")
	{
		// a replica's world checksum diverged from ours. Only the host
		// can answer; queue it for the main-thread pump (the restream serializes
		// the whole SavedGame, which must not race the apply drain).
		if (isHost())
		{
			std::lock_guard<std::mutex> lk(g_mx);
			std::string& asked = g_repairQ[CoopNet::sender()]; // a second request of the same player joins the first
			const std::string id = CoopReport::cleanReportId(obj.get("reportId", "").asString());
			if (!id.empty())
				asked = id; // coop: that player's desync id, for the host's own report
		}
		return true;
	}
	return false;
}

void update(Game* game)
{
	if (!game) return;

	// Replica: the base-loss notice closed. An ending that waited for it plays now. The host plays its own,
	// so this machine sends no cutscene back.
	if (g_baseLossNotice && !baseLossNoticeOpen(game))
	{
		g_baseLossNotice = nullptr;
		if (!g_endingAfterNotice.empty() && game->getSavedGame() && game->getCoopMod())
		{
			game->getCoopMod()->allow_cutscene = false;
			game->pushState(new CutsceneState(g_endingAfterNotice));
		}
		g_endingAfterNotice.clear();
	}

	// 0) Replica: a restream's world was adopted (or its hold timed out). Hand the
	// results that arrived after its mark to the normal receive path, in arrival
	// order, ahead of the apply drain below.
	releaseHeldResults(game);

	if (isHost()) hostTransfersCounted(game); // between two steps of the clock every full hour is counted

	// 1) Host: drain queued commands -> validate, debit, apply, broadcast.
	// the host fence - nothing is applied or broadcast while a
	// world streams (the client would discard it); the queue runs in order once the completion message has left.
	const bool fenced = isHost() && connectionTCP::coopWorldStreamBusy();
	if (fenced)
	{
		std::unique_lock<std::mutex> lk(g_mx);
		const bool queued = !g_cmdQ.empty();
		lk.unlock();
		if (queued)
			CoopDelta::battleEndRecordSet("fenceDeferredPasses",
				CoopDelta::battleEndRecord()["fenceDeferredPasses"].asInt() + 1);
	}
	for (; !fenced;)
	{
		PendingCmd pc;
		{
			std::lock_guard<std::mutex> lk(g_mx);
			if (g_cmdQ.empty()) break;
			pc = std::move(g_cmdQ.front());
			g_cmdQ.pop_front();
		}
		processHostCmd(game, pc);
	}

	// 2) Replica: drain queued applies -> setFunds + apply (held while a streamed world awaits adoption).
	for (; !g_applyHold;)
	{
		Json::Value ap;
		{
			std::lock_guard<std::mutex> lk(g_mx);
			if (g_applyQ.empty()) break;
			ap = std::move(g_applyQ.front());
			g_applyQ.pop_front();
		}
		processApply(game, ap);
	}

	// 3) Initiator: surface queued failures (one dialog per fail).
	for (;;)
	{
		std::pair<std::string, int> fail;
		bool have = false;
		{
			std::lock_guard<std::mutex> lk(g_mx);
			if (!g_failQ.empty()) { fail = g_failQ.front(); g_failQ.pop_front(); have = true; }
		}
		if (!have) break;
		showFail(game, fail.first);
		recordResult(fail.second, fail.first == "coop_sel_dup" ? 1 : -1); // the awaiting screen stays under the fail box; a duplicate is a success
		SeparateEcon::onCommandFailed(fail.second); // coop: a refused landing answer closes the X-COM player's "Waiting for" box
	}

	// 4) Host: serve the players who asked for a fresh world, each down the bootstrap lane. Several copies can be on
	// their way at the same time, one per player. A request of a player whose copy is still on its way is dropped, the
	// next mismatching checksum asks again.
	for (;;)
	{
		int seat = -1;
		std::string reportId;
		{
			std::lock_guard<std::mutex> lk(g_mx);
			if (g_repairQ.empty()) break;
			seat = g_repairQ.begin()->first;
			reportId = g_repairQ.begin()->second;
			g_repairQ.erase(g_repairQ.begin());
		}
		connectionTCP* coop = game->getCoopMod();
		if (!coop || !coop->getServerOwner() || !CoopPlayers::isConnected(seat)
			|| (!coop->isSharedCampaign() && !coop->isSeparateCampaign())) continue;
		++g_resyncReqN;
		Log(LOG_WARNING) << "[SHARED] resync requested by seat " << seat << "; re-streaming"
			<< " the authoritative world";
		// coop: the host's own report of this desync, once per desync id (a re-ask carries the same id). The host's
		// game is the one the replica adopts, so its report says the game is fine.
		if (!reportId.empty() && reportId != g_servedReportIds[seat])
		{
			g_servedReportIds[seat] = reportId;
			Json::Value sums(Json::objectValue);
			Json::Value mine(Json::objectValue);
			attachWorldChecksum(game, mine);
			sums["host"] = mine;
			reportWorldDesync(game, sums, "host", reportId, 1, seat);
		}
		// Loading a Shared world gives every soldier without an owner to a player, so the replica does that with this
		// world. The host's own world gets the same owners first, or the two would differ again after the repair.
		if (coop->isSharedCampaign() && game->getSavedGame())
			game->getSavedGame()->migrateSharedSoldierOwnership();
		coop->sharedResyncStream(seat);
	}
}

std::string baseDestroyedText(Game* game, bool missiles)
{
	if (!missiles)
		return "STR_THE_ALIENS_HAVE_DESTROYED_THE_UNDEFENDED_BASE";
	return SeparateEcon::showsHostNotices(game) ? "STR_ALIEN_MISSILES_HAVE_DESTROYED_OUR_BASE"
		: "STR_COOP_ALIEN_MISSILES_DESTROYED_XCOM_BASE";
}

bool holdEndingForBaseLossNotice(Game* game, const std::string& cutsceneId)
{
	if (!game || !game->getSavedGame() || connectionTCP::getServerOwner())
		return false;
	update(game); // the results the host sent before this ending first, in wire order
	if (!baseLossNoticeOpen(game))
		return false;
	g_endingAfterNotice = cutsceneId;
	return true;
}

std::string newBaseRefusal(SavedGame* save, const std::string& player)
{
	if (!save) return "";
	if (save->getBases()->size() >= 8) return "STR_MAXIMUM_NUMBER_OF_BASES_REACHED"; // MiniBaseView::MAX_BASES
	if (!save->isSeparateCoopCampaign()) return "";
	auto hasBase = [save](const std::string& name)
	{
		for (const Base* base : *save->getBases())
			if (base->isOwnedByPlayer(name)) return true;
		return false;
	};
	if (!hasBase(player)) return "";
	size_t kept = 0;
	for (const std::string& name : save->economyPlayers()) // an alien player never has a base
		if (!name.empty() && !hasBase(name)) ++kept;
	return save->getBases()->size() + kept < 8 ? "" : "STR_COOP_BASE_PLACE_KEPT";
}

int submitLocalCmd(Game* game, const std::string& cmd, int baseId,
                    const Json::Value& payload)

{
	const bool separate = game && game->getCoopMod()
		&& (game->getCoopMod()->isSharedCampaign() || game->getCoopMod()->isSeparateCampaign())
		&& !game->getCoopMod()->isSharedCampaign();
	return submitCommandEngine(game, cmd, baseId, payload, separate);
}

int submitCommandEngine(Game* game, const std::string& cmd, int baseId,
	const Json::Value& payload, bool separateProtocol, int seat)
{
	if (!game) return 0;
	int seq = ++g_seqCounter;
	if (seat < 0 || !isHost()) seat = connectionTCP::localSeat();
	// Key every base the command names now, while the indexes still mean the
	// bases the player picked (a base_move can land before this command does).
	const int baseKey = baseKeyAt(game, baseId);
	Json::Value keyedPayload = payload;
	keyPayloadBaseRefs(game, keyedPayload);

	if (isHost())
	{
		// Host originates: queue for local validate+apply+broadcast (unified with
		// the client-cmd path in update(); host-origin skips the shared_cmd wire).
		PendingCmd pc;
		pc.cmd = cmd;
		pc.seq = seq;
		pc.seat = seat;
		pc.baseId = baseId;
		pc.baseKey = baseKey;
		pc.hour = g_transferHour;
		pc.payload = keyedPayload;
		pc.remote = false;
		pc.separateProtocol = separateProtocol;
		std::lock_guard<std::mutex> lk(g_mx);
		g_cmdQ.push_back(std::move(pc));
	}
	else
	{
		// Replica: send the command to the host; mutate nothing locally.
		Json::Value msg;
		msg["state"] = separateProtocol ? "separate_cmd" : "shared_cmd";
		msg["cmd"] = cmd;
		msg["seq"] = seq;
		msg["seat"] = seat;
		msg["baseId"] = baseId;
		msg["baseKey"] = baseKey;
		msg["payload"] = keyedPayload;
		CoopNet::sendToHost(msg);
	}
	return seq;
}

// ---- screen keys, awaited answers, closing ----------
namespace
{
std::string screenKey(const char* screen, char variant, int baseIdx, const std::string& extra)
{
	return std::string(screen) + "|" + variant + "|" + std::to_string(baseIdx) + "|" + extra;
}

bool sharedGame(Game* game)
{
	return game && game->getCoopMod() && game->getCoopMod()->isSharedCampaign();
}

// Do several players edit the list of this screen key? Every list of a SHARED campaign, and in Separate the recovered
// items after a battle in which several players had a unit.
bool sharedList(Game* game, const std::string& key)
{
	return sharedGame(game) || (key.compare(0, 7, "sell|d|") == 0 && CoopBattleSale::isShared(game));
}
}

std::string sellKey(Game* game, Base* base, bool debrief, bool battlescapeOrigin)
{
	return screenKey("sell", debrief ? 'd' : battlescapeOrigin ? 'f' : 'n', baseIndex(game, base), "");
}

std::string xferKey(Game* game, Base* from, Base* to, bool debrief)
{
	return screenKey("xfer", debrief ? 'd' : 'n', baseIndex(game, from), std::to_string(baseIndex(game, to)));
}

std::string contKey(Game* game, Base* base, int prisonType, bool battlescapeOrigin)
{
	return screenKey("cont", battlescapeOrigin ? 'f' : 'n', baseIndex(game, base), "p" + std::to_string(prisonType));
}

// The Purchase/Hire screen; the one opened from "not enough equipment" has its own list.
std::string buyKey(Game* game, Base* base, bool reequip)
{
	return screenKey("buy", reequip ? 'r' : 'n', baseIndex(game, base), "");
}

void awaitResult(const std::string& key, int seq)
{
	std::lock_guard<std::mutex> lk(g_resMx);
	auto k = g_awaitByKey.find(key);
	if (k != g_awaitByKey.end()) g_awaitBySeq.erase(k->second);
	g_awaitByKey[key] = seq;
	g_awaitBySeq[seq] = key;
	g_resultByKey.erase(key);
}

bool awaiting(const std::string& key)
{
	std::lock_guard<std::mutex> lk(g_resMx);
	return g_awaitByKey.count(key) > 0;
}

int takeResult(const std::string& key)
{
	std::lock_guard<std::mutex> lk(g_resMx);
	auto r = g_resultByKey.find(key);
	if (r == g_resultByKey.end()) return 0;
	const int result = r->second;
	g_resultByKey.erase(r);
	return result;
}

void forgetResult(const std::string& key)
{
	std::lock_guard<std::mutex> lk(g_resMx);
	auto k = g_awaitByKey.find(key);
	if (k != g_awaitByKey.end()) { g_awaitBySeq.erase(k->second); g_awaitByKey.erase(k); }
	g_resultByKey.erase(key);
}

bool keepAfterSubmit(Game* game, const std::string& key, int seq, bool bound)
{
	if (!bound || !sharedList(game, key)) return false; // a harness test command never ran init(): an immediate pop
	if (key.find("|f|") != std::string::npos) return true; // a forced screen stays until solved
	if (seq <= 0) return false;
	awaitResult(key, seq); // the screen waits for the host's answer
	return true;
}

bool sellScreenShouldClose(Game* game, Base* base, bool debrief, bool battlescapeOrigin)
{
	if (!sharedList(game, sellKey(game, base, debrief, battlescapeOrigin)) || baseIndex(game, base) < 0) return false;
	if (!debrief && battlescapeOrigin) return storageSolved(base);
	return takeResult(sellKey(game, base, debrief, battlescapeOrigin)) == 1;
}

bool xferScreenShouldClose(Game* game, Base* from, Base* to, bool debrief)
{
	if (!sharedGame(game)) return false;
	return takeResult(xferKey(game, from, to, debrief)) == 1;
}

bool contScreenShouldClose(Game* game, Base* base, int prisonType, bool battlescapeOrigin)
{
	if (!sharedGame(game) || baseIndex(game, base) < 0) return false;
	if (battlescapeOrigin) return containmentSolved(base, prisonType);
	return takeResult(contKey(game, base, prisonType, battlescapeOrigin)) == 1;
}

// A Purchase/Hire screen closes on its OK answer.
bool buyScreenShouldClose(Game* game, Base* base, bool reequip)
{
	return sharedGame(game) && baseIndex(game, base) >= 0 && takeResult(buyKey(game, base, reequip)) == 1;
}

void resetSessionQueues()
{
	g_craftStage = Json::Value(Json::nullValue); // no staging window outlives its session
	size_t cmds = 0, applies = 0, fails = 0;
	{
		std::lock_guard<std::mutex> lk(g_mx);
		cmds = g_cmdQ.size();
		applies = g_applyQ.size();
		fails = g_failQ.size();
		g_cmdQ.clear();
		g_applyQ.clear();
		g_failQ.clear();
		g_repairQ.clear();
	}
	{
		std::lock_guard<std::mutex> lk(g_resMx);
		g_awaitBySeq.clear();
		g_awaitByKey.clear();
		g_resultByKey.clear();
	}
	const bool held = g_applyHold;
	g_applyHold = false;
	endMismatchStreak(); // the next session's worlds are compared from scratch
	g_sel.clear(); g_selLocal.clear(); g_selCarry.clear(); // no shared list outlives its session
	CoopBattleSale::clear();
	g_heldArticles.clear(); // no article waits into the next session
	g_lostCrafts.clear(); // a craft lost in this session must not leave a later game
	g_goneAlienBases.clear(); // nor an alien base
	dropMonthScores();
	g_ufoCountsHeld.clear();
	g_reportClosed = -1;
	Log(LOG_INFO) << "[SHARED] session reset: dropped " << cmds << " command(s), " << applies << " apply(s), " << fails
		<< " failure(s); apply hold was " << (held ? "on" : "off") << " (resetSessionQueues)";
}

// TestServer sel_state's read of the shared selection store (read-only).
Json::Value selectionSnapshot()
{
	Json::Value out(Json::objectValue);
	for (const auto& kv : g_sel) { out[kv.first] = selStateJson(kv.first); out[kv.first].removeMember("erased"); }
	return out;
}

// the host's seat-leave chokepoint (CoopSession::onClientDrop). The seat (< 0: every
// other seat) leaves every list; an unviewed list is erased. The amounts and who changed them stay. Other players on a
// list hear of it with the next pump (a sel_sync), so their screens stop naming the seat.
void onPeerLeft(int seat)
{
	const int me = connectionTCP::localSeat();
	int dropped = 0;
	for (auto it = g_sel.begin(); it != g_sel.end();)
	{
		int left = 0;
		for (auto v = it->second.viewers.begin(); v != it->second.viewers.end();)
			if (seat < 0 ? *v != me : *v == seat) { v = it->second.viewers.erase(v); ++left; } else ++v;
		dropped += left;
		if (it->second.viewers.empty()) { it = g_sel.erase(it); continue; }
		if (left > 0 && it->second.viewers.size() > it->second.viewers.count(me))
		{
			PendingCmd sync;
			std::string screen, extra; char variant = 'n';
			selParseKey(it->first, screen, variant, sync.baseId, extra);
			sync.cmd = "sel_sync"; sync.seq = ++g_seqCounter; sync.seat = me; sync.payload["key"] = it->first;
			sync.separateProtocol = connectionTCP::isSeparateEconomyStatic();
			std::lock_guard<std::mutex> lk(g_mx);
			g_cmdQ.push_back(sync);
		}
		++it;
	}
	Log(LOG_INFO) << "[SHARED] sel: seat " << seat << " left - " << dropped << " viewer(s) dropped, " << g_sel.size() << " list(s) left";
}

// ---- the SelectionBinder on SellState ----
namespace
{
std::string selRowKey(const TransferRow& row)
{
	switch (row.type)
	{
	case TRANSFER_ITEM: return "i:" + ((const RuleItem*)row.rule)->getType();
	case TRANSFER_SOLDIER: return "s:" + std::to_string(((const Soldier*)row.rule)->getId());
	case TRANSFER_CRAFT: return "c:" + std::to_string(((const Craft*)row.rule)->getId()) + ":" + ((const Craft*)row.rule)->getRules()->getType();
	case TRANSFER_SCIENTIST: return "sci";
	case TRANSFER_ENGINEER: return "eng";
	}
	return "";
}

// a Purchase row holds a rule, never a Soldier / Craft - its own row key.
std::string buyRowKey(const TransferRow& row)
{
	switch (row.type)
	{
	case TRANSFER_ITEM: return "i:" + ((const RuleItem*)row.rule)->getType();
	case TRANSFER_SOLDIER: return "h:" + ((const RuleSoldier*)row.rule)->getType();
	case TRANSFER_CRAFT: return "cr:" + ((const RuleCraft*)row.rule)->getType();
	case TRANSFER_SCIENTIST: return "sci";
	case TRANSFER_ENGINEER: return "eng";
	}
	return "";
}

// ---- Transfer and containment rows, label, signs ----
// A row adopts min(list amount, its maximum) unless its own last edit is not answered yet. True = changed.
bool selAdopt(int& amount, const std::string& rk, int max, const SharedSel& m, const SelLocal& loc,
	const std::map<std::string, int>& sent)
{
	auto s = sent.find(rk), o = loc.ownSeen.find(rk), r = m.rows.find(rk);
	const int target = std::max(0, std::min(r == m.rows.end() ? 0 : r->second, max));
	if ((s != sent.end() && (o == loc.ownSeen.end() || o->second < s->second)) || amount == target) return false;
	amount = target;
	return true;
}

uint64_t selSig(const std::vector<int>& v)
{
	uint64_t h = 1469598103934665603ULL ^ v.size();
	for (int x : v) h = (h ^ (uint32_t)x) * 1099511628211ULL;
	return h;
}

// In a SHARED campaign a Sell / Transfer list gives up its last text row for good (TextList::
// setHeight re-places its down arrow and scrollbar and recounts its visible rows, TextList.cpp :542-549, :105-113,
// :982-990); the label (State-owned, hidden while alone) takes the line above the buttons (containment: its gap).
Text* selLayout(Game* game, State* screen, TextList* list, Surface* buttons, const char* cat, bool shrink)
{
	const Font* f = game->getMod()->getFont("FONT_SMALL");
	if (shrink) list->setHeight(list->getHeight() - (f->getHeight() + f->getSpacing()));
	Text* label = new Text(list->getWidth() - 2, f->getHeight(), list->getX() + 2, buttons->getY() - f->getHeight() - 1);
	screen->add(label, "text", cat);
	label->setVisible(false);
	Log(LOG_INFO) << "[SHARED] sel: " << cat << " list y " << list->getY() << " h " << list->getHeight() << " ("
		<< list->getVisibleRows() << " rows), presence label y " << label->getY() << ", buttons y " << buttons->getY();
	return label;
}

// Cuts the longest name by one character at a time until the line fits the label.
void selFitNames(Text* label, const std::function<std::string()>& line, std::vector<std::string>& names)
{
	for (label->setText(line()); label->getTextWidth() > label->getWidth(); label->setText(line()))
	{
		auto longest = std::max_element(names.begin(), names.end(),
			[](const std::string& a, const std::string& b) { return a.size() < b.size(); });
		UString name = Unicode::convUtf8ToUtf32(*longest);
		while (!name.empty() && name.back() == '.') name.pop_back();
		if (name.size() < 2) break;
		name.pop_back();
		*longest = Unicode::convUtf32ToUtf8(name) + "..";
	}
}
}

// The label, one text per seat for its name on that label, one plus sign per seat for the rows. The texts are the
// screen's, the signs are drawn by the list only and belong to the binder.
void SelectionBinder::layout(State* screen, TextList* list, Surface* buttons, const char* cat, bool shrink,
	const std::function<std::string(size_t)>& rowKey)
{
	_label = selLayout(_game, screen, list, buttons, cat, shrink);
	Mod* mod = _game->getMod();
	const Font* f = mod->getFont("FONT_SMALL");
	for (int seat = 0; seat < CoopPlayerColours::SEATS; ++seat)
	{
		Uint8 shades[CoopPlayerColours::SHADES];
		CoopPlayerColours::outlinedShades(mod, screen->getPalette(), seat, shades);
		_names[seat] = new CoopPlayerText(_label->getWidth(), _label->getHeight(), _label->getX(), _label->getY());
		screen->add(_names[seat], "text", cat);
		_names[seat]->setPlayerShades(shades);
		_names[seat]->setVisible(false);
		_signs[seat] = new CoopPlayerText(f->getCharSize('+').w + 1, f->getHeight());
		_signs[seat]->setPalette(screen->getPalette());
		_signs[seat]->initText(mod->getFont("FONT_BIG"), mod->getFont("FONT_SMALL"), _game->getLanguage());
		_signs[seat]->setText("+");
		_signs[seat]->setPlayerShades(shades);
	}
	list->setRowMarks([this, rowKey](size_t row)
	{
		std::vector<Surface*> signs;
		auto it = Options::coopShowListEditors ? g_sel.find(_key) : g_sel.end();
		const std::string rk = it == g_sel.end() ? std::string() : rowKey(row);
		if (it == g_sel.end() || !it->second.rows.count(rk) || !it->second.edits.count(rk)) return signs; // nothing chosen on this row
		for (const auto& e : it->second.edits.at(rk))
			if (e.first >= 0 && e.first < CoopPlayerColours::SEATS && _signs[e.first]) signs.push_back(_signs[e.first]);
		return signs;
	});
}

// The label names the other players on the list, each in that player's colour. The list is drawn again when the
// signs behind its rows can have changed: a new rev, other rows in view, the setting.
void SelectionBinder::present(State* screen, TextList* list, uint64_t rowsSig)
{
	auto it = g_sel.find(_key);
	if (it == g_sel.end()) return;
	std::vector<int> seats;
	std::vector<std::string> names;
	std::string shown;
	auto addName = [&](int seat, const std::string& name)
	{
		if (seat == connectionTCP::localSeat() || name.empty()) return;
		seats.push_back(seat); names.push_back(name);
		shown += std::to_string(seat) + ":" + name + "\n";
	};
	const bool split = !sharedGame(_game); // a Separate list: the players who get a share, on the screen or not
	if (split) for (const auto& player : CoopBattleSale::players()) addName(player.seat, player.name);
	else for (int seat : it->second.viewers) addName(seat, connectionTCP::seatName(seat));
	if (shown != _labelShown)
	{
		_labelShown = shown;
		auto joined = [&](size_t count)
		{
			std::string s;
			for (size_t i = 0; i < count; ++i) s += (i ? ", " : "") + names[i];
			return s;
		};
		auto line = [&]() { return std::string(screen->tr(split ? "STR_COOP_SPLIT_WITH" : "STR_COOP_ALSO_ON_SCREEN").arg(joined(names.size()))); };
		selFitNames(_label, line, names);
		const std::string text = line();
		const std::string head = text.substr(0, text.find(joined(names.size())));
		const int dir = _game->getLanguage()->getTextDirection() == DIRECTION_RTL ? -1 : 1;
		for (auto* name : _names) if (name) name->setVisible(false);
		for (size_t i = 0; i < seats.size(); ++i)
		{
			CoopPlayerText* name = seats[i] >= 0 && seats[i] < CoopPlayerColours::SEATS ? _names[seats[i]] : nullptr;
			if (!name) continue;
			_label->setText(head + joined(i) + (i ? ", " : "")); // measures what stands before the name
			name->setX(_label->getX() + dir * _label->getTextWidth());
			name->setText(names[i]);
			name->setVisible(true);
		}
		_label->setText(text);
		_label->setVisible(!names.empty());
	}
	const uint64_t sig = ((rowsSig ^ it->second.rev) * 1099511628211ULL + (Options::coopShowListEditors ? 1 : 0)) | (1ULL << 63);
	if (sig == _signSig) return;
	_signSig = sig;
	list->invalidate();
}

std::string SelectionBinder::keyOf(Game* game, SellState* screen)
{
	return sellKey(game, screen->_base, screen->_debriefingState != 0, screen->_origin == OPT_BATTLESCAPE);
}

Json::Value SelectionBinder::rowsOf(SellState* screen)
{
	Json::Value rows(Json::objectValue);
	for (const auto& row : screen->_items)
		if (row.amount > 0) rows[selRowKey(row)] = row.amount;
	return rows;
}

void SelectionBinder::sendOpen(const Json::Value& seed)
{
	_lastSent.clear(); _countedFrom.clear();
	_acked = _seen = false;
	_openWant = g_selLocal[_key].openEchoes + 1; // acked once the list answers this open and lists this seat
	Json::Value p;
	p["key"] = _key; p["seed"] = seed;
	submitLocalCmd(_game, "sel_open", _baseIdx, p);
}

void SelectionBinder::sendEdit(const std::string& row, int amount)
{
	Json::Value p;
	p["key"] = _key; p["row"] = row; p["amount"] = amount;
	p["eseq"] = _lastSent[row] = ++g_selEseq;
	auto from = _countedFrom.find(row);
	const uint32_t rev = from == _countedFrom.end() ? _seenRev : from->second;
	if (rev > 0) p["rev"] = Json::UInt(rev);
	submitLocalCmd(_game, "sel_set", _baseIdx, p);
}

void SelectionBinder::adoptRev(uint32_t rev)
{
	const SelLocal& loc = g_selLocal[_key];
	for (const auto& sent : _lastSent)
	{
		auto seen = loc.ownSeen.find(sent.first);
		if (seen == loc.ownSeen.end() || seen->second < sent.second) _countedFrom.emplace(sent.first, _seenRev); // the oldest stays
		else _countedFrom.erase(sent.first);
	}
	_seen = true; _seenRev = rev;
}

SelectionBinder::~SelectionBinder()
{
	for (auto* sign : _signs) delete sign;
	if (!_opened || _carried || !connectionTCP::getCoopStatic() || !sharedList(_game, _key)) return;
	Json::Value p; p["key"] = _key;
	try { submitLocalCmd(_game, "sel_close", _baseIdx, p); } catch (...) {}
}

void SelectionBinder::open(Game* game, SellState* screen, bool bound)
{
	if (_opened || _inert) return;
	_game = game;
	if (!bound || !sharedList(game, keyOf(game, screen))) { _inert = true; return; }
	_sell = screen; _opened = true;
	layout(screen, screen->_lstItems, screen->_btnCancel, "sellMenu", true,
		[screen](size_t v) { return v < screen->_rows.size() ? selRowKey(screen->_items[screen->_rows[v]]) : std::string(); });
	_key = keyOf(game, screen);
	_baseIdx = baseIndex(game, screen->_base);
	auto c = g_selCarry.find(_key);
	if (c == g_selCarry.end()) { sendOpen(rowsOf(screen)); return; }
	_acked = c->second.first; // a refresh rebuild: adopt the list, send nothing
	_openWant = c->second.second;
	g_selCarry.erase(c);
}

void SelectionBinder::think(SellState* screen)
{
	const int baseIdx = _opened ? baseIndex(_game, screen->_base) : -1;
	if (baseIdx < 0) return; // inert, or the base is gone (the screen closes itself)
	const std::string key = keyOf(_game, screen);
	if (key != _key) { _key = key; _baseIdx = baseIdx; sendOpen(rowsOf(screen)); return; } // the indices shifted
	if (!_acked && g_selLocal[_key].openEchoes < _openWant) return; // keep the local (seeded) rows until answered
	auto it = g_sel.find(_key);
	if (it == g_sel.end() || !it->second.viewers.count(connectionTCP::localSeat())) { sendOpen(rowsOf(screen)); return; } // dropped
	_acked = true;
	const SharedSel& m = it->second;
	present(screen, screen->_lstItems, selSig(screen->_rows));
	if (_seen && m.rev == _seenRev) return;
	adoptRev(m.rev);
	// Each row adopts min(list amount, its maximum), unless its own last edit is not answered yet; then the
	// totals come from every row plus the list's rows this screen does not show (another seat's soldiers).
	const SelLocal& loc = g_selLocal[_key];
	std::set<std::string> shown;
	std::vector<size_t> changed;
	int64_t total = 0; double space = 0;
	for (size_t i = 0; i < screen->_items.size(); ++i)
	{
		TransferRow& row = screen->_items[i];
		const std::string rk = selRowKey(row);
		shown.insert(rk);
		auto sent = _lastSent.find(rk);
		auto seen = loc.ownSeen.find(rk);
		auto mr = m.rows.find(rk);
		const int target = std::max(0, std::min(mr == m.rows.end() ? 0 : mr->second, row.qtySrc));
		const bool pending = sent != _lastSent.end() && (seen == loc.ownSeen.end() || seen->second < sent->second);
		if (!pending && row.amount != target) { row.amount = target; changed.push_back(i); }
		if (row.amount <= 0) continue;
		total += (int64_t)row.cost * row.amount;
		if (row.type == TRANSFER_ITEM) space -= row.amount * ((const RuleItem*)row.rule)->getSize();
		else if (row.type == TRANSFER_SOLDIER && ((Soldier*)row.rule)->getArmor()->getStoreItem())
			space += row.amount * ((Soldier*)row.rule)->getArmor()->getStoreItem()->getSize();
	}
	for (const auto& r : m.rows)
	{
		if (shown.count(r.first)) continue;
		const RuleItem* rule = r.first.compare(0, 2, "i:") == 0 ? _game->getMod()->getItem(r.first.substr(2), false) : nullptr;
		if (rule) total += (int64_t)rule->getSellCostAdjusted(screen->_base, _game->getSavedGame()) * r.second;
		if (rule) space -= r.second * rule->getSize();
		for (auto* s : *screen->_base->getSoldiers())
			if (r.first == "s:" + std::to_string(s->getId()) && s->getArmor()->getStoreItem())
				space += r.second * s->getArmor()->getStoreItem()->getSize();
		for (auto* c : *screen->_base->getCrafts())
			if (r.first == "c:" + std::to_string(c->getId()) + ":" + c->getRules()->getType())
				total += (int64_t)c->getRules()->getSellCost() * r.second;
	}
	if (changed.empty() && total == screen->_total && std::fabs(space - screen->_spaceChange) < 1e-9) return;
	screen->_total = total; screen->_spaceChange = space;
	// Redraw through the screen's own updater: each changed visible row, else one row for the totals.
	const size_t sel0 = screen->_sel;
	bool drawn = false;
	_applying = true;
	for (size_t v = 0; v < screen->_rows.size(); ++v)
		if (std::find(changed.begin(), changed.end(), (size_t)screen->_rows[v]) != changed.end())
			{ screen->_sel = v; screen->updateItemStrings(); drawn = true; }
	if (!drawn && !screen->_rows.empty())
		{ screen->_sel = sel0 < screen->_rows.size() ? sel0 : 0; screen->updateItemStrings(); }
	else if (!drawn)
	{
		screen->showSaleTotal();
		if (screen->_debriefingState == 0 && Options::storageLimitsEnforced)
			screen->_btnOk->setVisible(!screen->_base->storesOverfull(screen->_spaceChange));
	}
	_applying = false; screen->_sel = sel0;
}

void SelectionBinder::localEdit(SellState* screen)
{
	if (!_opened || _applying || screen->_sel >= screen->_rows.size()) return;
	const TransferRow& row = screen->_items[screen->_rows[screen->_sel]];
	sendEdit(selRowKey(row), row.amount);
}

void SelectionBinder::carryOver()
{
	if (!_opened) return;
	g_selCarry[_key] = { _acked, _openWant };
	_carried = true;
}

void SelectionBinder::stamp(Json::Value& payload)
{
	if (!_opened) return; // a harness test command never opened one: its confirm carries no selKey
	auto it = g_sel.find(_key);
	payload["selKey"] = _key;
	payload["selRev"] = Json::UInt(it == g_sel.end() ? 0 : it->second.rev);
	payload["selRows"] = _sell ? rowsOf(_sell) : _xfer ? rowsOf(_xfer) : _buy ? rowsOf(_buy) : rowsOf(_cont);
	if (_buy && _key.compare(0, 6, "buy|r|") == 0) payload["reequip"] = true;
	if (_key.find("|d|") == std::string::npos || (!_sell && !_xfer)) return;
	payload["selCaps"] = Json::Value(Json::objectValue); // page 3: each row's recovered count
	for (const auto& row : _sell ? _sell->_items : _xfer->_items)
		if (row.type == TRANSFER_ITEM) payload["selCaps"][selRowKey(row)] = row.qtySrc;
}

bool SelectionBinder::listed() const
{
	auto it = _opened ? g_sel.find(_key) : g_sel.end();
	return it != g_sel.end() && !it->second.rows.empty();
}

// ---- the binder on Transfer and containment ----
std::string SelectionBinder::keyOf(Game* game, TransferItemsState* screen)
	{ return xferKey(game, screen->_baseFrom, screen->_baseTo, screen->_debriefingState != 0); }
std::string SelectionBinder::keyOf(Game* game, ManageAlienContainmentState* screen)
	{ return contKey(game, screen->_base, screen->_prisonType, screen->_origin == OPT_BATTLESCAPE); }

Json::Value SelectionBinder::rowsOf(TransferItemsState* screen)
{
	Json::Value rows(Json::objectValue);
	for (const auto& row : screen->_items)
		if (row.amount > 0) rows[selRowKey(row)] = row.amount;
	return rows;
}

Json::Value SelectionBinder::rowsOf(ManageAlienContainmentState* screen)
{
	Json::Value rows(Json::objectValue);
	for (size_t i = 0; i < screen->_qtys.size() && i < screen->_aliens.size(); ++i)
		if (screen->_qtys[i] > 0) rows["i:" + screen->_aliens[i]] = screen->_qtys[i];
	return rows;
}

void SelectionBinder::open(Game* game, TransferItemsState* screen, bool bound)
{
	if (_opened || _inert) return;
	if (!bound || !sharedGame(game)) { _inert = true; return; }
	_game = game; _xfer = screen; _opened = true;
	layout(screen, screen->_lstItems, screen->_btnCancel, "transferMenu", true,
		[screen](size_t v) { return v < screen->_rows.size() ? selRowKey(screen->_items[screen->_rows[v]]) : std::string(); });
	_key = keyOf(game, screen); _baseIdx = baseIndex(game, screen->_baseFrom);
	auto c = g_selCarry.find(_key);
	if (c == g_selCarry.end()) { sendOpen(rowsOf(screen)); return; }
	_acked = c->second.first; _openWant = c->second.second; // a refresh rebuild: adopt the list, send nothing
	g_selCarry.erase(c);
}

void SelectionBinder::open(Game* game, ManageAlienContainmentState* screen, bool bound)
{
	if (_opened || _inert) return;
	if (!bound || !sharedGame(game)) { _inert = true; return; }
	_game = game; _cont = screen; _opened = true; // rebuilds in place: never carried over
	layout(screen, screen->_lstAliens, screen->_btnCancel, "manageContainment", false,
		[screen](size_t v) { return v < screen->_aliens.size() ? "i:" + screen->_aliens[v] : std::string(); });
	_key = keyOf(game, screen); _baseIdx = baseIndex(game, screen->_base);
	sendOpen(rowsOf(screen));
}

void SelectionBinder::think(TransferItemsState* screen)
{
	const int baseIdx = _opened && baseIndex(_game, screen->_baseTo) >= 0 ? baseIndex(_game, screen->_baseFrom) : -1;
	if (baseIdx < 0) return; // inert, or a base is gone (the screen leaves itself)
	const std::string key = keyOf(_game, screen);
	if (key != _key) { _key = key; _baseIdx = baseIdx; sendOpen(rowsOf(screen)); return; } // the indices shifted
	if (!_acked && g_selLocal[_key].openEchoes < _openWant) return;
	auto it = g_sel.find(_key);
	if (it == g_sel.end() || !it->second.viewers.count(connectionTCP::localSeat())) { sendOpen(rowsOf(screen)); return; }
	_acked = true;
	const SharedSel& m = it->second;
	if (!_seen || m.rev != _seenRev)
	{
		// The rows adopt the list; totals as increase/decreaseByValue keep them (:1386-:1546), + hidden rows.
		adoptRev(m.rev);
		std::set<std::string> shown; std::vector<size_t> changed;
		int total = 0, pQty = 0, cQty = 0, aQty = 0; double iQty = 0;
		for (size_t i = 0; i < screen->_items.size(); ++i)
		{
			TransferRow& row = screen->_items[i];
			shown.insert(selRowKey(row));
			if (selAdopt(row.amount, selRowKey(row), row.qtySrc, m, g_selLocal[_key], _lastSent)) changed.push_back(i);
			if (row.amount <= 0) continue;
			if (row.type == TRANSFER_CRAFT)
			{
				Craft* c = (Craft*)row.rule;
				++cQty; pQty += c->getNumTotalSoldiers(); iQty += c->getTotalItemStorageSize();
				total += !Options::canTransferCraftsWhileAirborne || c->getStatus() != "STR_OUT" ? row.cost : 0;
				continue;
			}
			total += row.cost * row.amount;
			if (row.type != TRANSFER_ITEM) pQty += row.amount;
			else { iQty += row.amount * ((RuleItem*)row.rule)->getSize(); aQty += ((RuleItem*)row.rule)->isAlien() ? row.amount : 0; }
		}
		for (const auto& r : m.rows)
			for (auto* s : *screen->_baseFrom->getSoldiers())
				if (!shown.count(r.first) && r.first == "s:" + std::to_string(s->getId())) { ++pQty; total += (int)(5 * screen->_distance); }
		screen->_total = total; screen->_pQty = pQty; screen->_cQty = cQty; screen->_aQty = aQty; screen->_iQty = iQty;
		const size_t sel0 = screen->_sel; _applying = true;
		for (size_t v = 0; v < screen->_rows.size(); ++v)
			if (std::find(changed.begin(), changed.end(), (size_t)screen->_rows[v]) != changed.end())
				{ screen->_sel = v; screen->updateItemStrings(); }
		_applying = false; screen->_sel = sel0;
	}
	present(screen, screen->_lstItems, selSig(screen->_rows));
}

void SelectionBinder::think(ManageAlienContainmentState* screen)
{
	const int baseIdx = _opened ? baseIndex(_game, screen->_base) : -1;
	if (baseIdx < 0) return; // inert, or the base is gone
	const std::string key = keyOf(_game, screen);
	if (key != _key) { _key = key; _baseIdx = baseIdx; sendOpen(rowsOf(screen)); return; } // the indices shifted
	if (!_acked && g_selLocal[_key].openEchoes < _openWant) return;
	auto it = g_sel.find(_key);
	if (it == g_sel.end() || !it->second.viewers.count(connectionTCP::localSeat())) { sendOpen(rowsOf(screen)); return; }
	_acked = true;
	const SharedSel& m = it->second;
	// init() and a refresh rebuild the list in place (resetListAndTotals zeroes and repaints every row): re-apply, re-draw.
	if (selSig(screen->_qtys) != _contSig) { _seen = false; _signSig = 0; }
	if (!_seen || m.rev != _seenRev)
	{
		adoptRev(m.rev);
		std::vector<size_t> changed; int sold = 0;
		for (size_t i = 0; i < screen->_qtys.size() && i < screen->_aliens.size(); ++i)
		{
			const int stock = screen->_base->getStorageItems()->getItem(screen->_aliens[i]);
			if (selAdopt(screen->_qtys[i], "i:" + screen->_aliens[i], stock, m, g_selLocal[_key], _lastSent)) changed.push_back(i);
			sold += screen->_qtys[i];
		}
		screen->_aliensSold = sold; // updateStrings reads it for the space / button totals
		const size_t sel0 = screen->_sel; _applying = true;
		for (size_t i : changed) { screen->_sel = i; screen->updateStrings(); }
		_applying = false; screen->_sel = sel0;
		_contSig = selSig(screen->_qtys);
	}
	present(screen, screen->_lstAliens, selSig(std::vector<int>(1, (int)screen->_qtys.size())));
}

void SelectionBinder::localEdit(TransferItemsState* screen)
{
	if (!_opened || _applying || screen->_sel >= screen->_rows.size()) return;
	const TransferRow& row = screen->_items[screen->_rows[screen->_sel]];
	sendEdit(selRowKey(row), row.amount);
}

void SelectionBinder::localEdit(ManageAlienContainmentState* screen)
{
	if (!_opened || _applying || screen->_sel >= screen->_qtys.size() || screen->_sel >= screen->_aliens.size()) return;
	sendEdit("i:" + screen->_aliens[screen->_sel], screen->_qtys[screen->_sel]);
	_contSig = selSig(screen->_qtys); // the screen's own edit, not a rebuild
}

// ---- the binder on Purchase/Hire ----------
// Both variants (normal buy|n|, reequip buy|r|); rows keyed by buyRowKey (a Purchase row holds a rule).
std::string SelectionBinder::keyOf(Game* game, PurchaseState* screen)
	{ return buyKey(game, screen->_base, screen->_parent != nullptr); }

Json::Value SelectionBinder::rowsOf(PurchaseState* screen)
{
	Json::Value rows(Json::objectValue);
	for (const auto& row : screen->_items)
		if (row.amount > 0) rows[buyRowKey(row)] = row.amount;
	return rows;
}

void SelectionBinder::open(Game* game, PurchaseState* screen, bool bound)
{
	if (_opened || _inert) return;
	if (!bound || !sharedGame(game)) { _inert = true; return; } // the buy test command never runs init()
	_game = game; _buy = screen; _opened = true;
	layout(screen, screen->_lstItems, screen->_btnCancel, "buyMenu", true, // the Sell / Transfer list layout, by analogy
		[screen](size_t v) { return v < screen->_rows.size() ? buyRowKey(screen->_items[screen->_rows[v]]) : std::string(); });
	_key = keyOf(game, screen); _baseIdx = baseIndex(game, screen->_base);
	auto c = g_selCarry.find(_key);
	if (c == g_selCarry.end()) { sendOpen(rowsOf(screen)); return; } // seed = the reequip pre-fill only
	_acked = c->second.first; _openWant = c->second.second; // a refresh rebuild: adopt the list, send nothing
	g_selCarry.erase(c);
}

void SelectionBinder::think(PurchaseState* screen)
{
	const int baseIdx = _opened ? baseIndex(_game, screen->_base) : -1;
	if (baseIdx < 0) return; // inert, or the base is gone (the screen leaves itself)
	const std::string key = keyOf(_game, screen);
	if (key != _key) { _key = key; _baseIdx = baseIdx; sendOpen(rowsOf(screen)); return; } // the indices shifted
	if (!_acked && g_selLocal[_key].openEchoes < _openWant) return;
	auto it = g_sel.find(_key);
	if (it == g_sel.end() || !it->second.viewers.count(connectionTCP::localSeat())) { sendOpen(rowsOf(screen)); return; }
	_acked = true;
	const SharedSel& m = it->second;
	if (!_seen || m.rev != _seenRev)
	{
		// Each row adopts the list's amount with no local cap - qtySrc is the base's stock, not a maximum - unless its
		// own last edit is unanswered. The five totals increaseByValue gates on come from every row, hidden or
		// filtered too, plus the list's rows this screen does not build, at their rule's cost and size.
		adoptRev(m.rev);
		Mod* mod = _game->getMod();
		std::set<std::string> shown; std::vector<size_t> changed;
		int64_t total = 0; int pQty = 0, cQty = 0; double iQty = 0; std::map<int, int> prison;
		auto addItem = [&](const RuleItem* r, int n) { iQty += n * r->getSize(); if (r->isAlien()) prison[r->getPrisonType()] += n; };
		for (size_t i = 0; i < screen->_items.size(); ++i)
		{
			TransferRow& row = screen->_items[i];
			const std::string rk = buyRowKey(row);
			shown.insert(rk);
			if (selAdopt(row.amount, rk, INT_MAX, m, g_selLocal[_key], _lastSent)) changed.push_back(i);
			if (row.amount <= 0) continue;
			total += (int64_t)row.cost * row.amount;
			if (row.type == TRANSFER_ITEM) addItem((const RuleItem*)row.rule, row.amount);
			else if (row.type == TRANSFER_CRAFT) cQty += row.amount;
			else pQty += row.amount;
		}
		for (const auto& r : m.rows)
		{
			if (shown.count(r.first)) continue;
			const std::string type = r.first.substr(r.first.find(':') + 1);
			if (r.first == "sci" || r.first == "eng")
				{ total += (int64_t)r.second * (r.first == "sci" ? mod->getHireScientistCost() : mod->getHireEngineerCost()); pQty += r.second; }
			else if (const RuleSoldier* rs = r.first.compare(0, 2, "h:") == 0 ? mod->getSoldier(type, false) : nullptr)
				{ total += (int64_t)r.second * rs->getBuyCost(); pQty += r.second; }
			else if (const RuleCraft* rc = r.first.compare(0, 3, "cr:") == 0 ? mod->getCraft(type, false) : nullptr)
				{ total += (int64_t)r.second * rc->getBuyCost(); cQty += r.second; }
			else if (const RuleItem* ri = r.first.compare(0, 2, "i:") == 0 ? mod->getItem(type, false) : nullptr)
				{ total += (int64_t)r.second * ri->getBuyCostAdjusted(screen->_base, _game->getSavedGame()); addItem(ri, r.second); }
		}
		const bool redraw = !changed.empty() || total != screen->_total || std::fabs(iQty - screen->_iQty) > 1e-9;
		screen->_total = (int)total; screen->_pQty = pQty; screen->_cQty = cQty; screen->_iQty = iQty; screen->_iPrisonQty = prison;
		const size_t sel0 = screen->_sel;
		bool drawn = false;
		_applying = true;
		for (size_t v = 0; redraw && v < screen->_rows.size(); ++v) // each changed visible row, else one row for the totals
			if (std::find(changed.begin(), changed.end(), (size_t)screen->_rows[v]) != changed.end())
				{ screen->_sel = v; screen->updateItemStrings(); drawn = true; }
		if (redraw && !drawn && !screen->_rows.empty())
			{ screen->_sel = sel0 < screen->_rows.size() ? sel0 : 0; screen->updateItemStrings(); }
		else if (redraw && !drawn) // no visible row: the two totals texts as updateItemStrings sets them (PurchaseState :1497, :1517-:1526)
		{
			std::ostringstream ss;
			ss << screen->_base->getUsedStores();
			if (std::abs(screen->_iQty) > 0.05)
				ss << "(" << (screen->_iQty > 0.05 ? "+" : "") << std::fixed << std::setprecision(1) << screen->_iQty << ")";
			ss << ":" << screen->_base->getAvailableStores();
			screen->_txtPurchases->setText(screen->tr("STR_COST_OF_PURCHASES").arg(Unicode::formatFunding(screen->_total)));
			screen->_txtSpaceUsed->setText(screen->tr("STR_SPACE_USED").arg(ss.str()));
		}
		_applying = false; screen->_sel = sel0;
	}
	present(screen, screen->_lstItems, selSig(screen->_rows));
}

void SelectionBinder::localEdit(PurchaseState* screen)
{
	if (!_opened || _applying || screen->_sel >= screen->_rows.size()) return;
	const TransferRow& row = screen->_items[screen->_rows[screen->_sel]];
	sendEdit(buyRowKey(row), row.amount);
}

Stats stats()
{
	Stats s;
	s.cmd = g_cmdN.load();
	s.ok = g_okN.load();
	s.fail = g_failN.load();
	s.apply = g_applyN.load();
	s.unknown = g_unknownN.load();
	return s;
}

int lastOrderNumber()
{
	return g_seqCounter.load();
}

std::string lastFailReason()
{
	std::lock_guard<std::mutex> lk(g_failMx);
	return g_lastFail;
}

// read-only, TestServer shared_stats.applyQueued.
int applyQueueDepth() { std::lock_guard<std::mutex> lk(g_mx); return (int)g_applyQ.size(); }
int heldArticleCount() { return (int)g_heldArticles.size(); }
bool applyHoldOn() { return g_applyHold; } // read-only, TestServer shared_stats.applyHold

void resetStats()
{
	g_cmdN = 0; g_okN = 0; g_failN = 0; g_applyN = 0; g_unknownN = 0;
	std::lock_guard<std::mutex> lk(g_failMx);
	g_lastFail.clear();
}

// ---- Host sim-result broadcasts --------------------------------------
// All gate on isSharedCampaign() && host; each rides submitLocalCmd (host-origin),
// which validate(accept)+apply(host no-op)+broadcasts shared_apply to the replica.
namespace {
bool sharedHost(Game* game)
{
	return game && game->getCoopMod() && (game->getCoopMod()->isSharedCampaign() || game->getCoopMod()->isSeparateCampaign())
		&& game->getCoopMod()->getServerOwner();
}

// The SHARED host only: research_fx and geo_event. A Separate replica takes the same
// results from its own commands (research_effects, the replicated event window).
bool sharedCampaignHost(Game* game)
{
	return game && game->getCoopMod() && game->getCoopMod()->isSharedCampaign() && game->getCoopMod()->getServerOwner();
}

// The host of a campaign with one research list: SHARED, or PvP on one world with one X-COM player. It sends research_grant.
// Several X-COM players play by the Separate rules: their topics and events go out as in a Separate campaign.
bool oneResearchListHost(Game* game)
{
	return sharedCampaignHost(game)
		|| (game && game->getCoopMod() && game->getCoopMod()->isSeparateCampaign() && game->getCoopMod()->getServerOwner()
			&& game->getSavedGame() && CoopSide::pvpOneWorld(game->getSavedGame()) && !game->getSavedGame()->isSeparateCoopCampaign());
}

}

void hostResearchDone(Game* game, int baseId, const std::string& research,
                      const std::string& bonus, const std::string& newResearch,
                      const std::string& corpse)
{
	if (!sharedHost(game)) return;
	Json::Value p;
	p["research"] = research;
	p["bonus"] = bonus;
	p["newResearch"] = newResearch;
	p["corpse"] = corpse;
	const GameTime* hostTime = game->getSavedGame()->getTime(); // the host's date stamps the replica's diary
	Json::Value hostDate(Json::arrayValue); hostDate.append(hostTime->getYear()); hostDate.append(hostTime->getMonth()); hostDate.append(hostTime->getDay());
	p["date"] = hostDate;
	submitLocalCmd(game, "research_done", baseId, p);
}

// ---- research_fx - the host side ----------------------------------------------------
// time1Day marks the world right before a base's completion block (3a) and diffs it right after
// handlePrimaryResearchSideEffects (3j-3m): one synchronous chain, so the diff is exactly this base's completion effects,
// incl. 3j removals and refunds in every base. 3l (spawned events) stays host-only.
Json::Value researchFxMark(Game* game, bool armed)
{
	if (!armed || !sharedCampaignHost(game) || !game->getSavedGame()) return Json::Value(Json::nullValue);
	SavedGame* save = game->getSavedGame();
	Json::Value m(Json::objectValue), bases(Json::arrayValue), transfers(Json::arrayValue), ids(Json::objectValue);
	for (auto* b : *save->getBases())
	{
		Json::Value e(Json::objectValue), stores(Json::objectValue), projects(Json::arrayValue);
		for (const auto& kv : *b->getStorageItems()->getContents()) stores[kv.first->getType()] = kv.second;
		for (auto* rp : b->getResearch()) projects.append(rp->getRules()->getName());
		e["stores"] = stores; e["projects"] = projects;
		bases.append(e);
		transfers.append((int)b->getTransfers()->size());
	}
	for (const auto& kv : save->getAllIds()) ids[kv.first] = kv.second;
	m["bases"] = bases; m["transfers"] = transfers; m["ids"] = ids;
	return m;
}

void hostResearchFx(Game* game, int baseId, const Json::Value& mark)
{
	if (mark.isNull() || !sharedCampaignHost(game) || !game->getSavedGame()) return;
	const Json::Value now = researchFxMark(game, true);
	const std::vector<Base*>& bases = *game->getSavedGame()->getBases();
	Json::Value p(Json::objectValue), removed(Json::arrayValue), stores(Json::arrayValue), transfers(Json::arrayValue),
		ids(Json::objectValue);
	for (Json::ArrayIndex i = 0; i < now["bases"].size() && i < mark["bases"].size() && i < bases.size(); ++i)
	{
		const Json::Value& was = mark["bases"][i];
		const Json::Value& cur = now["bases"][i];
		std::set<std::string> left; // removed: in the mark, absent now (the finished topic too; the replica skips it)
		for (const auto& n : cur["projects"]) left.insert(n.asString());
		for (const auto& n : was["projects"])
			if (!left.count(n.asString()))
			{
				Json::Value r(Json::objectValue);
				r["base"] = (int)i; r["name"] = n;
				removed.append(r);
			}
		Json::Value items(Json::objectValue), st(Json::objectValue); // stores: changed items only, absolute, 0 when gone
		for (const auto& k : was["stores"].getMemberNames())
			if (!cur["stores"].isMember(k)) items[k] = 0;
		for (const auto& k : cur["stores"].getMemberNames())
			if (was["stores"][k] != cur["stores"][k]) items[k] = cur["stores"][k];
		st["base"] = (int)i; st["items"] = items;
		if (!items.empty()) stores.append(st);
		const std::vector<Transfer*>& tv = *bases[i]->getTransfers(); // transfers: appended past the mark (3k)
		for (size_t t = mark["transfers"][i].asUInt(); t < tv.size(); ++t)
		{
			if (tv[t]->getType() != TRANSFER_ITEM || !tv[t]->getItems())
			{
				static bool logged = false;
				if (!logged)
					Log(LOG_WARNING) << "[SHARED] research_fx: a new non-item transfer (type " << (int)tv[t]->getType()
						<< ") is not mirrored (logged once)";
				logged = true;
				continue;
			}
			Json::Value tj(Json::objectValue);
			tj["base"] = (int)i; tj["item"] = tv[t]->getItems()->getType(); tj["qty"] = tv[t]->getQuantity();
			tj["hours"] = tv[t]->getHours();
			transfers.append(tj);
		}
	}
	for (const auto& k : now["ids"].getMemberNames()) // ids: changed or new counters (3m)
		if (!mark["ids"].isMember(k) || mark["ids"][k] != now["ids"][k]) ids[k] = now["ids"][k];
	p["removed"] = removed; p["stores"] = stores; p["transfers"] = transfers; p["ids"] = ids;
	submitLocalCmd(game, "research_fx", baseId, p);
}

Json::Value projectsMark(Game* game)
{
	if (!sharedHost(game) || !game->getSavedGame()) return Json::Value(Json::nullValue);
	// A base never runs two projects of one topic, so (base index, topic) names a project.
	Json::Value m(Json::arrayValue);
	const auto& bases = *game->getSavedGame()->getBases();
	for (size_t i = 0; i < bases.size(); ++i)
		for (ResearchProject* proj : bases[i]->getResearch())
		{
			Json::Value r;
			r["baseIdx"] = (int)i;
			r["research"] = proj->getRules()->getName();
			// Base::removeResearch refunds the needed item of an unfinished project.
			r["refund"] = !proj->isFinished() && proj->getRules()->isHoldingNeededItem();
			m.append(r);
		}
	return m;
}

namespace {
// The entries of @a mark (projectsMark) whose project no longer runs.
Json::Value projectsGone(Game* game, const Json::Value& mark)
{
	Json::Value gone(Json::arrayValue);
	const auto& bases = *game->getSavedGame()->getBases();
	for (const auto& r : mark)
		if (!findResearchProject(bases[r["baseIdx"].asInt()], r["research"].asString())) gone.append(r);
	return gone;
}
}

void hostProjectsRemoved(Game* game, const Json::Value& mark)
{
	if (mark.isNull() || !sharedHost(game) || !game->getSavedGame()) return;
	Json::Value p;
	p["removed"] = projectsGone(game, mark);
	if (!p["removed"].empty()) submitLocalCmd(game, "research_effects", -1, p);
}

void hostResearchSideEffects(Game* game, const std::vector<const RuleResearch*>& topics,
                             Base* base)
{
	SavedGame* save = game ? game->getSavedGame() : nullptr;
	if (!save || topics.empty()) return;
	Mod* mod = game->getMod();
	if (!sharedHost(game) || !base)
	{
		save->handlePrimaryResearchSideEffects(topics, mod, base);
		return;
	}
	const int baseIdx = baseIndex(game, base);
	const Json::Value before = projectsMark(game);
	const size_t transfersBefore = base->getTransfers()->size();
	save->handlePrimaryResearchSideEffects(topics, mod, base);
	if (baseIdx < 0) return;

	const Json::Value removed = projectsGone(game, before);
	// handlePrimaryResearchSideEffects only appends the spawned item transfers.
	Json::Value spawned(Json::arrayValue);
	const auto& transfers = *base->getTransfers();
	for (size_t i = transfersBefore; i < transfers.size(); ++i)
	{
		const Transfer* t = transfers[i];
		if (!t->getItems()) continue;
		Json::Value s;
		s["item"] = t->getItems()->getType();
		s["qty"] = t->getQuantity();
		s["hours"] = t->getHours();
		s["owner"] = t->getOwnerPlayerName();
		spawned.append(s);
	}
	if (removed.empty() && spawned.empty()) return;
	Json::Value p;
	p["removed"] = removed;
	p["transfers"] = spawned;
	submitLocalCmd(game, "research_effects", baseIdx, p);
}

void hostFacilityDone(Game* game, int baseId, int x, int y, const std::string& facilityType)
{
	if (!sharedHost(game)) return;
	Json::Value p;
	p["x"] = x;
	p["y"] = y;
	p["type"] = facilityType;
	submitLocalCmd(game, "fac_done", baseId, p);
}

void hostProductionDone(Game* game, int baseId, const std::string& manufacture, int progress)
{
	if (!sharedHost(game)) return;
	Json::Value p;
	p["manufacture"] = manufacture;
	p["progress"] = progress;
	// the finished production's random-production list, absolute (GeoscapeState removes the production after this call)
	if (Base* b = resolveBase(game, baseId))
		if (Production* pr = findProduction(b, manufacture))
			if (!pr->getRules()->getRandomProducedItems().empty())
			{
				p["random"] = Json::Value(Json::objectValue);
				for (const auto& kv : pr->getRandomProductionInfo()) p["random"][kv.first] = kv.second;
			}
	submitLocalCmd(game, "prod_done", baseId, p);
}

Json::Value arrivedTransfer(Transfer* transfer)
{
	Json::Value d;
	d["type"] = transfer->getType();
	d["rule"] = "";
	d["qty"] = transfer->getQuantity();
	if (transfer->getType() == TRANSFER_ITEM && transfer->getItems())
	{
		d["rule"] = transfer->getItems()->getType();
	}
	else if (transfer->getType() == TRANSFER_CRAFT && transfer->getCraft())
	{
		d["rule"] = transfer->getCraft()->getRules()->getType();
		d["id"] = transfer->getCraft()->getId();
	}
	else if (transfer->getType() == TRANSFER_SOLDIER && transfer->getSoldier())
	{
		d["rule"] = transfer->getSoldier()->getRules()->getType();
		d["id"] = transfer->getSoldier()->getId();
	}
	return d;
}

void hostTransfersCounted(Game* game)
{
	g_transferHour = clockHour(game ? game->getSavedGame() : nullptr);
}

void followTransferHours(Game* game, const GameTime& hostTime)
{
	SavedGame* save = game ? game->getSavedGame() : nullptr;
	if (!save || !save->getTime()) return;
	const int before = clockHour(save), now = hostTime.getTotalHours();
	setArrivalHours(save, before); // a loaded world's hours belong to the time it was saved at
	if (now == before) return;
	for (auto* base : *save->getBases())
		for (auto* transfer : *base->getTransfers())
			transfer->countDownTo(now);
}

void hostTransferArrived(Game* game, int baseId, const Json::Value& arrived)
{
	if (!sharedHost(game)) return;
	if (!arrived.isArray() || arrived.empty()) return;
	Json::Value p;
	p["arrived"] = arrived;
	submitLocalCmd(game, "transfer_arrived", baseId, p);
}

void hostBaseDestroyed(Game* game, int baseId, const std::string& name, bool missiles)
{
	if (!sharedHost(game)) return;
	g_sel.clear(); // base indices shift - every binder re-keys on its next think()
	Json::Value p;
	p["name"] = name;
	p["missiles"] = missiles;
	p["baseCoopId"] = baseKeyAt(game, baseId); // read while the base is still listed (BaseDestroyedState::removeBase)
	submitLocalCmd(game, "base_destroyed", baseId, p);
}

// ---- Public API --------------------------------------------------------

namespace {

// Index of the base holding @a craft (baseId of a craft order), or -1.
int craftBaseIndex(Game* game, const Craft* craft)
{
	SavedGame* save = game ? game->getSavedGame() : nullptr;
	if (!save) return -1;
	auto* bases = save->getBases();
	for (int i = 0; i < (int)bases->size(); ++i)
		for (auto* c : *(*bases)[i]->getCrafts())
			if (c == craft) return i;
	return -1;
}

// Serialize @a target into an order payload (shared real ids; lon/lat always
// carried so a "point" fallback and the UI echo stay possible).
void describeTarget(Game* game, Target* target, Json::Value& p)
{
	p["lon"] = target->getLongitude();
	p["lat"] = target->getLatitude();
	if (auto* u = dynamic_cast<Ufo*>(target))
	{
		p["targetType"] = "ufo";
		p["targetId"] = u->getId();
	}
	else if (auto* s = dynamic_cast<MissionSite*>(target))
	{
		p["targetType"] = "site";
		p["targetId"] = s->getId();
		p["targetMarker"] = s->getType(); // ids are counted per marker name
	}
	else if (auto* ab = dynamic_cast<AlienBase*>(target))
	{
		p["targetType"] = "abase";
		p["targetId"] = ab->getId();
		p["targetMarker"] = ab->getType(); // ids are counted per marker name
	}
	else if (auto* b = dynamic_cast<Base*>(target))
	{
		p["targetType"] = "xbase";
		SavedGame* save = game->getSavedGame();
		auto* bases = save->getBases();
		for (int i = 0; i < (int)bases->size(); ++i)
			if ((*bases)[i] == b) { p["tBaseId"] = i; break; }
	}
	else if (auto* c = dynamic_cast<Craft*>(target))
	{
		p["targetType"] = "xcraft";
		p["tBaseId"] = craftBaseIndex(game, c);
		p["tCraftId"] = c->getId();
		p["tCraftType"] = c->getRules()->getType();
	}
	else
	{
		p["targetType"] = "point"; // waypoint (or unknown) -> a lon/lat point
	}
}

// Launch when the craft is grounded, retarget when airborne (same handler; the
// name keeps the wire readable).
const char* orderCmdFor(const Craft* craft)
{
	return craft->getStatus() == "STR_OUT" ? "craft_retarget" : "craft_launch";
}

} // anonymous namespace

void submitCraftTarget(Game* game, Craft* craft, Target* target)
{
	if (!game || !craft || !target) return;
	Json::Value p;
	p["craftId"] = craft->getId();
	p["craftType"] = craft->getRules()->getType();
	describeTarget(game, target, p);
	submitLocalCmd(game, orderCmdFor(craft), craftBaseIndex(game, craft), p);
}

void submitCraftPoint(Game* game, Craft* craft, double lon, double lat)
{
	if (!game || !craft) return;
	Json::Value p;
	p["craftId"] = craft->getId();
	p["craftType"] = craft->getRules()->getType();
	p["targetType"] = "point";
	p["lon"] = lon;
	p["lat"] = lat;
	submitLocalCmd(game, orderCmdFor(craft), craftBaseIndex(game, craft), p);
}

void submitCraftReturn(Game* game, Craft* craft)
{
	if (!game || !craft) return;
	Json::Value p;
	p["craftId"] = craft->getId();
	p["craftType"] = craft->getRules()->getType();
	submitLocalCmd(game, "craft_return", craftBaseIndex(game, craft), p);
}

void submitCraftPatrol(Game* game, Craft* craft, bool autoPatrol)
{
	if (!game || !craft) return;
	Json::Value p;
	p["craftId"] = craft->getId();
	p["craftType"] = craft->getRules()->getType();
	p["auto"] = autoPatrol;
	submitLocalCmd(game, "craft_patrol", craftBaseIndex(game, craft), p);
}

Json::Value craftDestJson(Game* game, const Craft* craft)
{
	Target* dest = craft ? craft->getDestination() : nullptr;
	if (!game || !game->getSavedGame() || !dest) return Json::Value(Json::nullValue);
	Json::Value p;
	if (auto* w = dynamic_cast<Waypoint*>(dest))
	{
		// the order appliers create a waypoint on every machine with the same id
		p["targetType"] = "waypoint";
		p["targetId"] = w->getId();
	}
	else
	{
		describeTarget(game, dest, p);
	}
	return p;
}

void applyCraftDest(Game* game, Craft* craft, const Json::Value& dest)
{
	SavedGame* save = game ? game->getSavedGame() : nullptr;
	if (!save || !craft) return;
	Target* target = nullptr;
	if (!dest.isNull())
	{
		if (dest.get("targetType", "").asString() == "waypoint")
		{
			const int id = dest.get("targetId", -1).asInt();
			for (auto* w : *save->getWaypoints())
				if (w->getId() == id) { target = w; break; }
		}
		else
		{
			target = resolveOrderTarget(game, dest);
		}
		if (!target) return; // not on this machine yet: a later snapshot sets it
	}
	if (craft->getDestination() == target) return;
	// The arrival at a waypoint comes as patrol_prompt, which pops the alert from the waypoint the craft
	// still follows and then clears it: a snapshot that gets here first leaves that to it. A craft that is not
	// out any more (the snapshot's status is set before this) turned round on the way: no arrival comes then.
	if (!target && craft->getStatus() == "STR_OUT" && dynamic_cast<Waypoint*>(craft->getDestination())) return;
	craft->setDestination(target);
	sweepOrphanWaypoints(save); // a waypoint the craft left dies here too, as on the host
}

int lastCraftOrderSeat(const Craft* craft)
{
	if (!craft) return -1;
	auto it = g_craftOrderSeat.find(craftKey(craft));
	return it == g_craftOrderSeat.end() ? -1 : it->second;
}

// SHARED: every change goes to the host. SEPARATE: a change to this player's own soldier, craft or base goes to the
// host, which applies it to the one world; a client's change to another player's is sent too and refused there. The
// host does not send a change to the partner's.
static bool sendsChange(Game* game, bool own)
{
	connectionTCP* coop = game ? game->getCoopMod() : nullptr;
	if (!coop) return false;
	if (coop->isSharedCampaign()) return true;
	return coop->isSeparateCampaign() && (own || !coop->getServerOwner());
}

void submitCraftPilotAdd(Game* game, Craft* craft, int soldierId)
{
	if (!game || !craft) return;
	if (!sendsChange(game, SeparateEcon::ownsCraft(game, craft))) return;
	Json::Value p;
	p["craftId"] = craft->getId();
	p["craftType"] = craft->getRules()->getType();
	p["op"] = "add";
	p["soldierId"] = soldierId;
	submitLocalCmd(game, "craft_pilots", craftBaseIndex(game, craft), p);
}

bool removeOwnCraftPilots(Game* game, Craft* craft)
{
	if (!game || !craft) return false;
	if (!sendsChange(game, SeparateEcon::ownsCraft(game, craft))) return false;
	std::vector<Soldier*> list = craft->getPilotList(false, game->getMod());
	craft->removeAllPilots();
	for (auto* s : list)
		if (!ownsSoldier(game, s)) craft->addPilot(s->getId()); // the partner's picks stay
	Json::Value p;
	p["craftId"] = craft->getId();
	p["craftType"] = craft->getRules()->getType();
	p["op"] = "clear";
	submitLocalCmd(game, "craft_pilots", craftBaseIndex(game, craft), p);
	return true;
}

void submitCraftAssign(Game* game, Craft* craft, Soldier* soldier, bool onOff, int seat)
{
	if (!game || !craft || !soldier) return;
	Json::Value p;
	p["craftId"] = craft->getId();
	p["craftType"] = craft->getRules()->getType();
	p["soldierId"] = soldier->getId();
	p["soldierOwner"] = soldier->getOwnerPlayerId();
	p["onOff"] = onOff;
	submitCommandEngine(game, "craft_assign", craftBaseIndex(game, craft), p, false, seat);
}

void submitCraftEquip(Game* game, Craft* craft, const std::string& itemType, int desiredOnCraft)
{
	if (!game || !craft) return;
	Json::Value p;
	p["craftId"] = craft->getId();
	p["craftType"] = craft->getRules()->getType();
	p["item"] = itemType;
	p["count"] = desiredOnCraft;
	submitLocalCmd(game, "craft_equip", craftBaseIndex(game, craft), p);
}

// see SharedEcon.h.
void craftVehiclesMoved(Game* game, Base* base, Craft* craft, const std::string& itemType, int before)
{
	if (!game || !base || !craft || base->_isForeignBase || !game->getSavedGame() || game->getSavedGame()->getMonthsPassed() == -1
		|| !game->getCoopMod() || !game->getCoopMod()->isSharedCampaign()) return;
	const RuleItem* item = game->getMod()->getItem(itemType, false);
	const int now = craft->getVehicleCount(itemType);
	if (item && item->getVehicleUnit() && now != before)
		submitCraftEquip(game, craft, itemType, now); // the absolute count; the host resolves it, the replica adopts (craftEquipVehicles)
}

void submitFacilityDisabled(Game* game, Base* base, int x, int y, bool disabled)
{
	if (!game || !base || base->_isForeignBase) return;
	if (!sendsChange(game, true)) return;
	Json::Value p;
	p["x"] = x;
	p["y"] = y;
	p["disabled"] = disabled;
	submitLocalCmd(game, "fac_disable", baseIndex(game, base), p);
}

static Json::Value craftWeaponPayload(Craft* craft, int slot)
{
	Json::Value p;
	p["craftId"] = craft->getId();
	p["craftType"] = craft->getRules()->getType();
	p["slot"] = slot;
	p["disabled"] = craft->getWeapons()->at(slot)->isDisabled();
	return p;
}

void submitDogfightWeaponDisabled(Game* game, Craft* craft, int slot)
{
	if (!game || !craft || !craft->getBase()) return;
	connectionTCP* coop = game->getCoopMod();
	if (!coop || !coop->isSeparateCampaign() || !isHost() || SeparateEcon::ownsCraft(game, craft))
	{
		submitCraftWeaponDisabled(game, craft, slot);
		return;
	}
	if (slot < 0 || slot >= (int)craft->getWeapons()->size() || !craft->getWeapons()->at(slot)) return;
	int owner = -1;
	for (int seat = 0; seat < connectionTCP::seatCount() && owner < 0; ++seat)
		if (!connectionTCP::seatName(seat).empty() && craft->getBase()->isOwnedByPlayer(connectionTCP::seatName(seat)))
			owner = seat;
	if (owner < 0) return;
	submitCommandEngine(game, "craft_weapon_disable", craftBaseIndex(game, craft), craftWeaponPayload(craft, slot), true, owner);
}

void submitCraftWeaponDisabled(Game* game, Craft* craft, int slot)
{
	if (!game || !craft) return;
	if (!sendsChange(game, SeparateEcon::ownsCraft(game, craft))) return;
	if (slot < 0 || slot >= (int)craft->getWeapons()->size() || !craft->getWeapons()->at(slot)) return;
	Json::Value p = craftWeaponPayload(craft, slot);
	submitLocalCmd(game, "craft_weapon_disable", craftBaseIndex(game, craft), p);
}

void submitCraftLoadout(Game* game, Craft* craft, const std::vector<std::string>& listed,
                        const ItemContainer& tmpl, bool onlyAdd)
{
	if (!game || !craft) return;
	Json::Value p;
	p["craftId"] = craft->getId();
	p["craftType"] = craft->getRules()->getType();
	p["onlyAdd"] = onlyAdd;
	Json::Value types(Json::arrayValue);
	for (const auto& type : listed) types.append(type);
	p["listed"] = types;
	Json::Value contents(Json::objectValue);
	for (const auto& entry : *tmpl.getContents())
		if (entry.first && entry.second > 0)
			contents[entry.first->getType()] = entry.second;
	p["template"] = contents;
	submitLocalCmd(game, "craft_loadout", craftBaseIndex(game, craft), p);
}

void submitCraftRearm(Game* game, Craft* craft, int slot, const std::string& weaponType)
{
	if (!game || !craft) return;
	Json::Value p;
	p["craftId"] = craft->getId();
	p["craftType"] = craft->getRules()->getType();
	p["slot"] = slot;
	p["weapon"] = weaponType;
	submitLocalCmd(game, "craft_rearm", craftBaseIndex(game, craft), p);
}

void submitSoldierArmor(Game* game, Base* base, Soldier* soldier, const std::string& armorType)
{
	if (!game || !base || !soldier) return;
	Json::Value p;
	p["soldierId"] = soldier->getId();
	p["armor"] = armorType;
	submitLocalCmd(game, "soldier_armor", baseIndex(game, base), p);
}

// see SharedEcon.h.
void baseEquipOpen(Game* game, Base* base)
{
	g_baseEquipMark = Json::Value(Json::nullValue);
	if (!game || !base || base->_isForeignBase || !game->getCoopMod() || !game->getCoopMod()->isSharedCampaign()) return;
	Json::Value m(Json::objectValue);
	m["base"] = baseIndex(game, base);
	m["soldiers"] = Json::Value(Json::objectValue);
	for (auto* s : *base->getSoldiers())
		m["soldiers"][std::to_string(s->getId())] = soldierEquipRecord(s);
	g_baseEquipMark = m;
	craftStageOpen(game, base); // the soldier screen's de-assign follows (the craft screen opened it before its staging)
}

void baseEquipOk(Game* game, Base* base)
{
	Json::Value mark = g_baseEquipMark;
	g_baseEquipMark = Json::Value(Json::nullValue);
	if (!game || !base || !mark.isObject() || mark.get("base", -1).asInt() != baseIndex(game, base)) return;
	if (!game->getCoopMod() || !game->getCoopMod()->isSharedCampaign()) return;
	Json::Value soldiers(Json::arrayValue);
	int restored = 0;
	for (auto* s : *base->getSoldiers())
	{
		const std::string key = std::to_string(s->getId());
		if (!mark["soldiers"].isMember(key)) continue; // arrived after the screen opened: not on it
		Json::Value now = soldierEquipRecord(s);
		if (now == mark["soldiers"][key]) continue;
		if (ownsSoldier(game, s))
			soldiers.append(now);
		else
		{
			soldierEquipAdopt(game, s, mark["soldiers"][key]); // the partner's gear stays the partner's
			++restored;
		}
	}
	Log(LOG_INFO) << "[SHARED] base equip OK: " << soldiers.size() << " own record(s) sent, " << restored
		<< " partner record(s) put back, base " << baseIndex(game, base);
	if (soldiers.empty()) return;
	Json::Value p(Json::objectValue);
	p["soldiers"] = soldiers;
	submitLocalCmd(game, "soldier_equip", baseIndex(game, base), p);
}

namespace
{
/// The machines whose template saves go to the host world's own slots: every Shared player, and the one X-COM player of
/// a PvP campaign on one world, whose templates are the world's slots. Several X-COM players keep theirs in their profiles.
bool sendsWorldTemplates(Game* game)
{
	return game->getCoopMod()->isSharedCampaign()
		|| (CoopSide::pvpOneWorld(game->getSavedGame()) && game->getCoopMod()->isCampaignReplica()
			&& !game->getCoopMod()->isSeparateEconomy());
}
}

// see SharedEcon.h.
void submitLayoutTemplate(Game* game, Base* base, int index)
{
	if (!game || !base || base->_isForeignBase || !game->getSavedGame() || !game->getCoopMod() || !sendsWorldTemplates(game)) return;
	if (index < 0 || index >= SavedGame::MAX_EQUIPMENT_LAYOUT_TEMPLATES) return;
	SavedGame* sg = game->getSavedGame();
	Json::Value p(Json::objectValue);
	p["kind"] = "layout";
	p["index"] = index;
	p["layout"] = equipYaml(*sg->getGlobalEquipmentLayout(index));
	p["armor"] = sg->getGlobalEquipmentLayoutArmor(index);
	p["name"] = sg->getGlobalEquipmentLayoutName(index);
	submitLocalCmd(game, "equip_template", baseIndex(game, base), p);
}

void submitLoadoutTemplate(Game* game, Base* base, int index)
{
	if (!game || !base || base->_isForeignBase || !game->getSavedGame() || !game->getCoopMod() || !sendsWorldTemplates(game)) return;
	if (index < 0 || index >= SavedGame::MAX_CRAFT_LOADOUT_TEMPLATES) return;
	SavedGame* sg = game->getSavedGame();
	Json::Value p(Json::objectValue);
	p["kind"] = "loadout";
	p["index"] = index;
	p["items"] = Json::Value(Json::objectValue);
	for (const auto& pr : *sg->getGlobalCraftLoadout(index)->getContents())
		p["items"][pr.first->getType()] = pr.second;
	p["name"] = sg->getGlobalCraftLoadoutName(index);
	submitLocalCmd(game, "equip_template", baseIndex(game, base), p);
}

// see SharedEcon.h.
void craftDeploymentSaved(Game* game, const std::string& craftType)
{
	if (!game || !game->getSavedGame() || game->getSavedGame()->getMonthsPassed() == -1 || !game->getCoopMod()
		|| (!game->getCoopMod()->isSharedCampaign() && !game->getSavedGame()->isSeparateSingleWorld())) return;
	const auto& data = game->getSavedGame()->getCustomRuleCraftDeployments();
	const auto it = data.find(craftType);
	Json::Value p(Json::objectValue);
	p["craftType"] = craftType;
	p["saved"] = it != data.end();
	p["positions"] = Json::Value(Json::arrayValue);
	if (it != data.end())
		for (const auto& v : it->second)
		{
			Json::Value row(Json::arrayValue);
			for (int c : v) row.append(c);
			p["positions"].append(row);
		}
	submitLocalCmd(game, "craft_deployment", -1, p); // the end-state; the presser's own apply writes the same entry again
}

// See SharedEcon.h.
void baseArmorChanged(Game* game, Base* base, Soldier* soldier, const std::string& prevArmorType)
{
	if (!game || !base || !soldier || !game->getCoopMod()) return;
	const bool separate = game->getCoopMod()->isSeparateCampaign();
	if (!game->getCoopMod()->isSharedCampaign() && !separate) return;
	if (base->_isForeignBase && !separate) return; // SEPARATE: a player's own soldier at another player's base too
	Armor* prev = game->getMod()->getArmor(prevArmorType, false);
	Armor* next = soldier->getArmor();
	if (!prev || !next || next == prev) return;
	if (ownsSoldier(game, soldier))
	{
		Json::Value p(Json::objectValue);
		p["soldierId"] = soldier->getId();
		p["armor"] = next->getType();
		p["tmpl"] = true; // soldierArmorApply: vanilla's template change leaves the last-selected armor
		submitLocalCmd(game, "soldier_armor", baseIndex(game, base), p);
		return;
	}
	// the partner's soldier: vanilla's change is put back at once - its armor store items, then its armor
	SavedGame* save = game->getSavedGame();
	if (save && save->getMonthsPassed() != -1)
	{
		if (next->getStoreItem()) base->getStorageItems()->addItem(next->getStoreItem());
		if (prev->getStoreItem()) base->getStorageItems()->removeItem(prev->getStoreItem());
	}
	soldier->setArmor(prev, true);
	Log(LOG_INFO) << "[SHARED] base armor change on the partner's soldier " << soldier->getId() << " put back, base " << baseIndex(game, base);
}

// see SharedEcon.h.
Json::Value craftItemsMark(Game* game, Base* base, Craft* craft)
{
	if (!game || !base || !craft || base->_isForeignBase || !game->getSavedGame() || game->getSavedGame()->getMonthsPassed() == -1
		|| !game->getCoopMod() || !(game->getCoopMod()->isSharedCampaign() || game->getCoopMod()->isSeparateCampaign()))
		return Json::Value(Json::nullValue);
	Json::Value m(Json::objectValue);
	for (const auto& pr : *craft->getItems()->getContents())
		if (pr.second > 0) m[pr.first->getType()] = pr.second;
	return m;
}

// See SharedEcon.h.
void craftItemsCommit(Game* game, Base* base, Craft* craft, const Json::Value& mark, bool every)
{
	if (!game || !base || !craft || !mark.isObject()) return;
	if (g_craftStage.isObject() && g_craftStage.get("base", -1).asInt() == baseIndex(game, base)) return; // the close commits
	const Json::Value now = craftItemsMark(game, base, craft);
	if (!now.isObject()) return;
	std::set<std::string> types;
	for (const auto& t : mark.getMemberNames()) types.insert(t);
	for (const auto& t : now.getMemberNames()) types.insert(t);
	std::vector<std::pair<std::string, int>> down, up; // decreases first: the host's capacity clamp (craftEquipApply) sees the room
	for (const auto& t : types)
	{
		const int before = mark.get(t, 0).asInt(), after = now.get(t, 0).asInt();
		const RuleItem* rule = game->getMod()->getItem(t, false);
		if ((after == before && !every) || !rule || rule->getVehicleUnit()) continue;
		(after < before ? down : up).emplace_back(t, after);
	}
	for (const auto& d : down) submitCraftEquip(game, craft, d.first, d.second);
	for (const auto& u : up) submitCraftEquip(game, craft, u.first, u.second);
	if (!down.empty() || !up.empty())
		Log(LOG_INFO) << "[SHARED] craft items commit: " << (down.size() + up.size()) << " type(s), craft " << craft->getId() << ", base " << baseIndex(game, base);
}

// see SharedEcon.h.
void craftStageOpen(Game* game, Base* base)
{
	if (!game || !base || base->_isForeignBase || !Options::oxceAlternateCraftEquipmentManagement || !game->getSavedGame()
		|| game->getSavedGame()->getMonthsPassed() == -1 || !game->getCoopMod() || !game->getCoopMod()->isSharedCampaign()) return;
	if (g_craftStage.isObject() && g_craftStage.get("base", -1).asInt() == baseIndex(game, base)) return; // the craft screen opened it
	Json::Value w(Json::objectValue);
	w["base"] = baseIndex(game, base);
	w["crafts"] = Json::Value(Json::arrayValue);
	for (auto* c : *base->getCrafts())
	{
		Json::Value rec(Json::objectValue);
		rec["craftId"] = c->getId();
		rec["craftType"] = c->getRules()->getType();
		rec["items"] = craftItemsMark(game, base, c);
		w["crafts"].append(rec);
	}
	w["seats"] = Json::Value(Json::objectValue);
	for (auto* s : *base->getSoldiers())
	{
		Json::Value seat(Json::nullValue);
		if (Craft* c = s->getCraft()) { seat = Json::Value(Json::objectValue); seat["craftId"] = c->getId(); seat["craftType"] = c->getRules()->getType(); }
		w["seats"][std::to_string(s->getId())] = seat;
	}
	g_craftStage = w;
	Log(LOG_INFO) << "[SHARED] craft staging window opened, base " << w["base"].asInt();
}

// see SharedEcon.h.
void craftStageClose(Game* game, Base* base)
{
	if (!game || !base || !g_craftStage.isObject() || g_craftStage.get("base", -1).asInt() != baseIndex(game, base)) return;
	Json::Value w = g_craftStage; // a copy: baseEquipOk's idiom
	g_craftStage = Json::Value(Json::nullValue); // closed first, so the commits below are not deferred
	std::set<Craft*> unseated;
	for (auto* s : *base->getSoldiers())
	{
		const std::string key = std::to_string(s->getId());
		if (s->getCraft() || !w["seats"].isMember(key) || !w["seats"][key].isObject()) continue;
		Craft* c = findCraft(base, w["seats"][key]["craftId"].asInt(), w["seats"][key]["craftType"].asString());
		if (!c) continue;
		if (!ownsSoldier(game, s)) { s->setCraftAndMoveEquipment(c, base, false); continue; } // another player's soldier keeps its seat
		submitCraftAssign(game, c, s, false); // vanilla's capacity outcome here is the shared seat
		unseated.insert(c);
	}
	for (const auto& rec : w["crafts"])
		if (Craft* c = findCraft(base, rec["craftId"].asInt(), rec["craftType"].asString()))
			craftItemsCommit(game, base, c, rec["items"], unseated.count(c) > 0); // a craft that lost a seat: every type
	Log(LOG_INFO) << "[SHARED] craft staging window closed, base " << w["base"].asInt() << ", " << unseated.size() << " craft(s) lost a seat";
}

// see SharedEcon.h. The rule travels by name; the host resolves the rest.
bool submitSoldierTransform(Game* game, Base* base, const std::string& rule, Soldier* soldier, const std::string& name)
{
	if (!game || !base || !soldier || !game->getCoopMod()) return false;
	if (game->getCoopMod()->isSharedCampaign())
	{
		if (base->_isForeignBase) return false;
	}
	else if (!game->getCoopMod()->isSeparateCampaign())
		return false;
	Json::Value p;
	p["rule"] = rule;
	p["soldierId"] = soldier->getId();
	p["dead"] = soldier->getDeath() != nullptr;
	p["name"] = name;
	submitLocalCmd(game, "soldier_transform", baseIndex(game, base), p);
	return true;
}

// see SharedEcon.h. The random-production window's right-click sale goes through the host's "sell" (re-priced there
// with the window's own formula; capped at the host's stores); nothing is written locally.
bool submitRandomProductionSale(Game* game, Base* base, const std::string& itemType, int qty)
{
	if (!game || !base || base->_isForeignBase) return false;
	if (!game->getCoopMod() || !game->getCoopMod()->isSharedCampaign()) return false;
	if (qty <= 0) return true; // nothing left to sell here; the window keeps vanilla's row bookkeeping
	Json::Value item(Json::objectValue), p(Json::objectValue);
	item["rule"] = itemType;
	item["qty"] = qty;
	p["items"] = Json::Value(Json::arrayValue);
	p["items"].append(item);
	p["capToStores"] = true;
	submitLocalCmd(game, "sell", baseIndex(game, base), p);
	return true;
}

// A real base only (the SoldierInfoState rename guard; in SEPARATE also this player's own soldier at another player's
// base); vanilla's local write already ran. The host resolves the value both worlds hold.
static bool sendsSoldierChange(Game* game, Base* base, Soldier* soldier)
{
	if (!game || !base || !soldier) return false;
	if (base->_isForeignBase && !(game->getCoopMod() && game->getCoopMod()->isSeparateCampaign())) return false;
	return sendsChange(game, ownsSoldier(game, soldier));
}

void submitSoldierRank(Game* game, Base* base, Soldier* soldier)
{
	if (!sendsSoldierChange(game, base, soldier)) return;
	Json::Value p;
	p["soldierId"] = soldier->getId();
	p["rank"] = (int)soldier->getRank();
	submitLocalCmd(game, "soldier_rank", baseIndex(game, base), p);
}

void submitSoldierNationality(Game* game, Base* base, Soldier* soldier)
{
	if (!sendsSoldierChange(game, base, soldier)) return;
	Json::Value p;
	p["soldierId"] = soldier->getId();
	p["nationality"] = soldier->getNationality();
	submitLocalCmd(game, "soldier_nationality", baseIndex(game, base), p);
}

/// The base that holds @a soldier, or null.
static Base* soldierBase(Game* game, const Soldier* soldier)
{
	for (auto* b : *game->getSavedGame()->getBases())
		if (std::find(b->getSoldiers()->begin(), b->getSoldiers()->end(), soldier) != b->getSoldiers()->end())
			return b;
	return nullptr;
}

void submitSoldierLook(Game* game, Soldier* soldier)
{
	if (!game || !soldier || !game->getSavedGame()) return;
	Base* base = soldierBase(game, soldier);
	if (!sendsSoldierChange(game, base, soldier)) return;
	Json::Value p;
	p["soldierId"] = soldier->getId();
	p["gender"] = (int)soldier->getGender();
	p["look"] = (int)soldier->getLook();
	p["lookVariant"] = soldier->getLookVariant();
	submitLocalCmd(game, "soldier_look", baseIndex(game, base), p);
}

/// The name a player gave @a target, "" when it has its default name (each machine shows that in its own language).
static std::string givenName(Game* game, const Target* target)
{
	const std::string name = target->getName(game->getLanguage());
	return name == target->getDefaultName(game->getLanguage()) ? std::string() : name;
}

void renameBase(Game* game, Base* base, const std::string& name)
{
	if (base->_isForeignBase) return;
	connectionTCP* coop = game->getCoopMod();
	if (coop->isSharedCampaign() || coop->isSeparateCampaign())
	{
		Json::Value p;
		p["name"] = name;
		if (coop->isSharedCampaign())
			submitLocalCmd(game, "base_rename", baseIndex(game, base), p);
		else
			SeparateEcon::submitLocalCmd(game, "base_rename", baseIndex(game, base), p);
	}
	else if (coop->getCoopStatic())
	{
		Json::Value root;
		root["state"] = "changeBaseName";
		root["oldName"] = base->getName();
		root["newName"] = name;
		coop->sendTCPPacketData(root.toStyledString());
	}
	base->setName(name);
}

void submitCraftName(Game* game, Craft* craft)
{
	if (!game || !craft || !sendsChange(game, SeparateEcon::ownsCraft(game, craft))) return;
	Json::Value p;
	p["craftId"] = craft->getId();
	p["craftType"] = craft->getRules()->getType();
	p["name"] = givenName(game, craft);
	submitLocalCmd(game, "craft_rename", craftBaseIndex(game, craft), p);
}

void submitCraftSkin(Game* game, Craft* craft)
{
	if (!game || !craft || !sendsChange(game, SeparateEcon::ownsCraft(game, craft))) return;
	Json::Value p;
	p["craftId"] = craft->getId();
	p["craftType"] = craft->getRules()->getType();
	p["skin"] = craft->getSkinIndex();
	submitLocalCmd(game, "craft_skin", craftBaseIndex(game, craft), p);
}

void submitTargetName(Game* game, Target* target)
{
	if (!game || !target || !sendsChange(game, true)) return;
	if (CoopSide::thisMachinePlaysAliens(game->getSavedGame())) return; // the alien player gives no orders to this world
	Json::Value p;
	if (auto* w = dynamic_cast<Waypoint*>(target))
	{
		p["targetType"] = "waypoint";
		p["targetId"] = w->getId();
	}
	else
	{
		describeTarget(game, target, p);
	}
	p["name"] = givenName(game, target);
	submitLocalCmd(game, "target_rename", -1, p);
}

void submitSoldierVoice(Game* game, Soldier* soldier)
{
	if (!game || !soldier || !game->getSavedGame()) return;
	Base* base = soldierBase(game, soldier);
	if (!sendsSoldierChange(game, base, soldier)) return;
	Json::Value p;
	p["soldierId"] = soldier->getId();
	p["voice"] = soldier->getVoiceSetType();
	submitLocalCmd(game, "soldier_voice", baseIndex(game, base), p);
}

void submitSoldierPsiTraining(Game* game, Base* base, Soldier* soldier)
{
	if (!game || !base || !soldier || base->_isForeignBase) return;
	if (!game->getCoopMod() || !game->getCoopMod()->isSharedCampaign()) return;
	Json::Value p;
	p["soldierId"] = soldier->getId();
	p["psi"] = soldier->isInPsiTraining();
	submitLocalCmd(game, "soldier_psi_training", baseIndex(game, base), p);
}

// the crew screen's two "remove soldiers" keys in SHARED - craft_assign off for every
// own soldier of @a base on a craft that is not OUT (only @a onlyCraft when non-null); true = handled.
bool submitCraftDeassign(Game* game, Base* base, Craft* onlyCraft)
{
	if (!game || !base || base->_isForeignBase) return false;
	if (!game->getCoopMod() || !game->getCoopMod()->isSharedCampaign()) return false;
	for (auto* s : *base->getSoldiers())
	{
		if (!ownsSoldier(game, s)) continue; // the hotkeys unseat only the local player's own soldiers
		Craft* sc = s->getCraft();
		if (!sc || sc->getStatus() == "STR_OUT") continue; // an OUT craft is locked (CraftSoldiersState :675-679, craftAssignValidate)
		if (onlyCraft && sc != onlyCraft) continue;
		submitCraftAssign(game, sc, s, false);
	}
	return true;
}

void submitSoldierTraining(Game* game, Base* base, bool psi,
	const std::vector<TrainingChange>& changes)
{
	if (!game || !base || changes.empty()) return;
	Json::Value soldiers(Json::arrayValue);
	for (const TrainingChange& change : changes)
	{
		Json::Value s;
		s["id"] = change.soldier->getId();
		s["training"] = change.training;
		if (!psi) s["queued"] = change.queued;
		soldiers.append(s);
	}
	Json::Value p;
	p["kind"] = psi ? "psi" : "martial";
	p["soldiers"] = soldiers;
	submitLocalCmd(game, "soldier_training", baseIndex(game, base), p);
}

void submitSoldierLayouts(Game* game, Base* base, const Json::Value& soldiers)
{
	if (!game || !base || !soldiers.isArray() || soldiers.empty()) return;
	Json::Value p;
	p["soldiers"] = soldiers;
	submitLocalCmd(game, "soldier_layout", baseIndex(game, base), p);
}

std::string serializeLayout(const std::vector<EquipmentLayoutItem*>& layout)
{
	YAML::YamlRootNodeWriter writer;
	writer.setAsMap();
	writer.write("layout", layout,
		[](YAML::YamlNodeWriter& w, EquipmentLayoutItem* i)
		{ i->save(w.write()); });
	return writer.emit().yaml;
}

std::vector<EquipmentLayoutItem*> deserializeLayout(Game* game, const std::string& text)
{
	std::vector<EquipmentLayoutItem*> out;
	if (!game || text.empty()) return out;
	YAML::YamlRootNodeReader reader(YAML::YamlString{text}, "soldierLayout");
	for (const auto& entry : reader["layout"].children())
	{
		try
		{
			out.push_back(new EquipmentLayoutItem(entry, game->getMod()));
		}
		catch (Exception&)
		{
			// an item this machine's mod does not know: skip it, as Soldier::load does
		}
	}
	return out;
}

void hostLandingPrompt(Game* game, Craft* craft, int seat, int shade, int number, const std::vector<int>& answered)
{
	if (!sharedHost(game) || !craft) return;
	Json::Value p;
	p["craftId"] = craft->getId();
	p["craftType"] = craft->getRules()->getType();
	p["initiatorSeat"] = seat;
	p["shade"] = shade;
	p["number"] = number;
	p["answered"] = Json::Value(Json::arrayValue);
	for (int player : answered)
		p["answered"].append(player);
	Log(LOG_INFO) << "[SHARED] landing prompt " << number << " for " << craftKey(craft);
	submitLocalCmd(game, "land_prompt", craftBaseIndex(game, craft), p);
}

// patrol_prompt payload: { craftId, craftType }. Host-origin (simAccept; applier
// replica-only). A craft reached a plain patrol WAYPOINT. The host runs the only sim,
// so without this the alert + waypoint cleanup never reach the clients (the client's
// craft keeps a stale _dest -> the destination line and waypoint marker render forever,
// and no "reached destination" popup appears). Mirrors land_prompt, but patrol needs no
// host-authoritative resolver: OK is a local no-op and Redirect rides the craft_order lane.
void hostPatrolPrompt(Game* game, Craft* craft)
{
	if (!sharedHost(game) || !craft) return;
	Json::Value p;
	p["craftId"] = craft->getId();
	p["craftType"] = craft->getRules()->getType();
	submitLocalCmd(game, "patrol_prompt", craftBaseIndex(game, craft), p);
}

Json::Value baseDamageMark(Game* game, Base* base)
{
	if (!sharedHost(game) || !base) return Json::Value(Json::nullValue);
	Json::Value m(Json::objectValue);
	m["stores"] = Json::Value(Json::objectValue);
	for (const auto& kv : *base->getStorageItems()->getContents()) m["stores"][kv.first->getType()] = kv.second;
	m["scientists"] = base->getScientists();
	m["engineers"] = base->getEngineers();
	for (const char* list : { "crafts", "transfers" }) m[list] = Json::Value(Json::arrayValue);
	for (const char* map : { "research", "productions", "training" }) m[map] = Json::Value(Json::objectValue);
	for (const auto* c : *base->getCrafts())
	{
		Json::Value craft(Json::objectValue);
		craft["type"] = c->getRules()->getType();
		craft["id"] = c->getId();
		m["crafts"].append(craft);
	}
	for (auto* t : *base->getTransfers()) m["transfers"].append(arrivedTransfer(t));
	for (const auto* r : base->getResearch()) m["research"][r->getRules()->getName()] = r->getAssigned();
	for (const auto* p : base->getProductions()) m["productions"][p->getRules()->getName()] = p->getAssignedEngineers();
	for (auto* s : *base->getSoldiers())
	{
		Json::Value training(Json::arrayValue);
		training.append(s->isInPsiTraining());
		training.append(s->isInTraining());
		m["training"][std::to_string(s->getId())] = training;
	}
	return m;
}

void hostBaseDamaged(Game* game, Base* base, const Ufo* ufo, const Json::Value& mark)
{
	if (!sharedHost(game) || !base) return;
	Json::Value p;
	p["ufoId"] = ufo ? ufo->getId() : -1;
	if (!mark.isNull())
	{
		const Json::Value now = baseDamageMark(game, base);
		// Entries of the list @a was that the list @a is no longer has, equal ones counted.
		auto gone = [](const Json::Value& was, const Json::Value& is)
		{
			Json::Value out(Json::arrayValue);
			std::vector<Json::Value> left(is.begin(), is.end());
			for (const auto& entry : was)
			{
				auto it = std::find(left.begin(), left.end(), entry);
				if (it != left.end()) left.erase(it);
				else out.append(entry);
			}
			return out;
		};
		p["craftsRemoved"] = gone(mark["crafts"], now["crafts"]);
		p["transfersRemoved"] = gone(mark["transfers"], now["transfers"]);
		p["productionsRemoved"] = Json::Value(Json::arrayValue);
		for (const auto& name : mark["productions"].getMemberNames())
			if (!now["productions"].isMember(name)) p["productionsRemoved"].append(name);
		for (const char* map : { "research", "productions", "training" })
		{
			p[map] = Json::Value(Json::objectValue);
			for (const auto& name : now[map].getMemberNames())
				if (mark[map][name] != now[map][name]) p[map][name] = now[map][name];
		}
		for (const char* value : { "scientists", "engineers", "stores" })
			if (mark[value] != now[value]) p[value] = now[value];
	}
	p["destroyed"] = Json::Value(Json::objectValue);
	if (!mark.isNull())
		for (const auto& kv : *base->getDestroyedFacilitiesCache()) p["destroyed"][kv.first->getType()] = kv.second;
	Json::Value facs(Json::arrayValue);
	for (const auto* f : *base->getFacilities())
	{
		Json::Value j;
		j["type"] = f->getRules()->getType();
		j["x"] = f->getX();
		j["y"] = f->getY();
		j["buildTime"] = f->getBuildTime();
		j["ammo"] = f->getAmmo();
		j["disabled"] = f->getDisabled();
		j["hadPreviousFacility"] = f->getIfHadPreviousFacility();
		facs.append(j);
	}
	p["facilities"] = facs;
	submitLocalCmd(game, "base_damaged", baseIndex(game, base), p);
}

Json::Value alienBaseMark(Game* game)
{
	if (!sharedHost(game) || !game->getSavedGame()) return Json::Value(Json::nullValue);
	Json::Value m(Json::arrayValue);
	for (auto* ab : *game->getSavedGame()->getAlienBases())
	{
		Json::Value entry(Json::objectValue);
		entry["id"] = ab->getId();
		entry["type"] = ab->getType(); // the marker name: ids are counted per marker name
		entry["coopId"] = ab->_coop_alienbase_id;
		entry["deployment"] = ab->getDeployment()->getType();
		entry["race"] = ab->getAlienRace();
		entry["startMonth"] = ab->getStartMonth();
		m.append(entry);
	}
	return m;
}

void hostAlienBasesChanged(Game* game, const Json::Value& mark)
{
	if (mark.isNull() || !sharedHost(game)) return;
	const Json::Value now = alienBaseMark(game); // the same order: these steps only remove or change
	Json::Value changed(Json::arrayValue), gone(Json::arrayValue);
	Json::ArrayIndex next = 0;
	for (const auto& was : mark)
	{
		// An upgrade can change the marker name, so the display id and the coop id say which base it is.
		if (next >= now.size() || now[next]["id"] != was["id"] || now[next]["coopId"] != was["coopId"])
		{
			gone.append(was);
			continue;
		}
		if (now[next] != was)
		{
			Json::Value entry = now[next];
			entry["type"] = was["type"];
			changed.append(entry);
		}
		++next;
	}
	if (changed.empty() && gone.empty()) return;
	Json::Value p(Json::objectValue);
	p["changed"] = changed;
	p["gone"] = gone;
	submitLocalCmd(game, "alien_bases", 0, p);
}

void flushGoneAlienBases(Game* game)
{
	if (!game || !game->getSavedGame() || connectionTCP::getHost() || g_goneAlienBases.empty()) return;
	SavedGame* save = game->getSavedGame();
	std::vector<Json::Value> keep;
	for (const auto& entry : g_goneAlienBases)
	{
		AlienBase* ab = alienBaseOf(save, entry);
		if (!ab) continue;
		if (!coopCloseMirrorHolders(game, { ab })) { keep.push_back(entry); continue; }
		save->clearLinksForAlienBase(ab, game->getMod());
		auto* bases = save->getAlienBases();
		bases->erase(std::find(bases->begin(), bases->end(), ab));
		delete ab; // sends the craft that flew to it home, as on the host
	}
	g_goneAlienBases.swap(keep);
}

void hostArcResearch(Game* game, Base* base, const std::string& owner, const std::vector<std::string>& topics)
{
	if (!sharedHost(game) || !game->getCoopMod()->isSeparateCampaign() || !base || topics.empty()) return;
	const GameTime* time = game->getSavedGame()->getTime();
	Json::Value p(Json::objectValue);
	p["owner"] = owner;
	p["topics"] = Json::Value(Json::arrayValue);
	for (const auto& topic : topics) p["topics"].append(topic);
	p["date"] = Json::Value(Json::arrayValue);
	p["date"].append(time->getYear());
	p["date"].append(time->getMonth());
	p["date"].append(time->getDay());
	submitLocalCmd(game, "arc_research", baseIndex(game, base), p);
}

void hostAlienBaseFound(Game* game, AlienBase* alienBase)
{
	if (!sharedHost(game) || !alienBase) return;
	Json::Value p;
	p["alienBaseId"] = alienBase->getId();
	p["type"] = alienBase->getType(); // the marker name: ids are counted per marker name
	p["coopId"] = alienBase->_coop_alienbase_id;
	p["deployment"] = alienBase->getDeployment()->getType();
	p["startMonth"] = alienBase->getStartMonth();
	p["lon"] = alienBase->getLongitude();
	p["lat"] = alienBase->getLatitude();
	p["pactCountry"] = alienBase->getPactCountry();
	p["race"] = alienBase->getAlienRace();
	p["ownerPlayerName"] = alienBase->getOwnerPlayerName();
	submitLocalCmd(game, "alien_base_found", 0, p);
}

// ---- text nodes - the sender ships a key and its pieces, never its own language ----
Json::Value textKey(const std::string& key, std::initializer_list<Json::Value> args)
{
	Json::Value n(Json::objectValue);
	n["k"] = key;
	Json::Value a(Json::arrayValue);
	for (const auto& arg : args)
		a.append(arg);
	n["a"] = a;
	return n;
}

Json::Value textLiteral(const std::string& text)
{
	Json::Value n(Json::objectValue);
	n["t"] = text;
	return n;
}

Json::Value textName(Game* game, const Target* target)
{
	if (!target)
		return textLiteral("");
	Language* lang = game->getLanguage();
	const std::string shown = target->getName(lang);
	if (dynamic_cast<const Base*>(target) || shown != target->getDefaultName(lang))
		return textLiteral(shown); // a player-typed name reads the same in every language
	if (const Craft* craft = dynamic_cast<const Craft*>(target))
		return textKey("STR_CRAFTNAME", {textKey(craft->getType()), Json::Value(craft->getId())}); // Craft::getDefaultName
	return textKey(target->getMarkerName(), {Json::Value(target->getMarkerId())}); // Target / Ufo::getDefaultName
}

Json::Value craftStatusText(Game* game, const Craft* craft)
{
	// the branches of Craft::getGeoscapeStatusString (Craft.cpp :1107-:1146), same order
	if (craft->getLowFuel())
		return textKey("STR_LOW_FUEL_RETURNING_TO_BASE");
	if (craft->getMissionComplete())
		return textKey("STR_MISSION_COMPLETE_RETURNING_TO_BASE");
	const Target* dest = craft->getDestination();
	if (dest == nullptr)
		return textKey("STR_PATROLLING");
	if (dest == (const Target*)craft->getBase())
		return textKey("STR_RETURNING_TO_BASE");
	if (const Ufo* u = dynamic_cast<const Ufo*>(dest))
	{
		if (craft->isInDogfight())
			return textKey("STR_TAILING_UFO");
		if (u->getStatus() == Ufo::FLYING)
			return textKey("STR_INTERCEPTING_UFO", {Json::Value(u->getId())});
		return textKey("STR_DESTINATION_UC_", {textName(game, u)});
	}
	return textKey("STR_DESTINATION_UC_", {textName(game, dest)});
}

std::string textRender(Game* game, const Json::Value& node)
{
	if (!node.isObject())
		return "";
	if (node.isMember("t"))
		return node["t"].asString();
	LocalizedText text = game->getLanguage()->getString(node.get("k", "").asString());
	const Json::Value& args = node["a"];
	for (Json::ArrayIndex i = 0; args.isArray() && i < args.size(); ++i)
	{
		if (args[i].isIntegral())
			text = static_cast<const LocalizedText&>(text).arg(args[i].asInt());
		else
			text = static_cast<const LocalizedText&>(text).arg(textRender(game, args[i]));
	}
	return text;
}

void hostAlert(Game* game, const std::string& cls, const std::string& msg,
               Base* base, int craftId, const std::vector<std::string>& names,
               const std::vector<int>& ids, bool flag, const Json::Value& rows, const Json::Value& text,
               const std::string& craftType)
{
	if (!sharedHost(game)) return;
	Json::Value p;
	p["cls"] = cls;
	p["msg"] = msg;
	p["craftId"] = craftId;
	if (!craftType.empty()) p["craftType"] = craftType;
	p["flag"] = flag;
	Json::Value jn(Json::arrayValue);
	for (const auto& n : names) jn.append(n);
	p["names"] = jn;
	Json::Value ji(Json::arrayValue);
	for (int i : ids) ji.append(i);
	p["ids"] = ji;
	if (rows.isArray() && !rows.empty())
		p["rows"] = rows;
	if (text.isObject()) p["text"] = text; // the replica renders it instead of msg
	submitLocalCmd(game, "alert", base ? baseIndex(game, base) : 0, p);
}

void hostAskLostUfoCraft(Game* game, const Craft* craft, const Target* lastPlace)
{
	if (!craft || !lastPlace) return;
	Json::Value place(Json::arrayValue);
	place.append(lastPlace->getLongitude());
	place.append(lastPlace->getLatitude());
	hostAlert(game, "GeoscapeCraftState", "", nullptr, craft->getId(), {}, { lastPlace->getId() }, false, place,
		Json::Value(), craft->getRules()->getType());
}

void hostAlertText(Game* game, const std::string& cls, const Json::Value& text, Base* base, int craftId,
                   const std::string& craftType)
{
	hostAlert(game, cls, "", base, craftId, {}, {}, false, Json::Value(), text, craftType);
}

// ---- geo_event - the host side ------------------------------------------------------------
namespace {
Json::Value geoItemMap(const ItemContainer* ic)
{
	Json::Value m(Json::objectValue);
	for (const auto& kv : *ic->getContents()) m[kv.first->getType()] = kv.second;
	return m;
}
// What changed between two geoItemMaps, as {item: delta}: an order that waits in the queue at that moment keeps its effect.
Json::Value storesChange(const Json::Value& before, const Json::Value& after)
{
	Json::Value change(Json::objectValue);
	std::set<std::string> types;
	for (const std::string& k : before.getMemberNames()) types.insert(k);
	for (const std::string& k : after.getMemberNames()) types.insert(k);
	for (const std::string& k : types)
	{
		const int delta = after.get(k, 0).asInt() - before.get(k, 0).asInt();
		if (delta != 0) change[k] = delta;
	}
	return change;
}
template <typename F> std::string geoYaml(F save)
{
	YAML::YamlRootNodeWriter writer;
	writer.setAsMap();
	save(writer["n"]);
	return writer.emit().yaml;
}
// Changed members of two flat objects: @a now's value for every key whose value differs from @a was.
Json::Value geoChanged(const Json::Value& was, const Json::Value& now)
{
	Json::Value out(Json::objectValue);
	for (const auto& k : now.getMemberNames())
		if (!was.isMember(k) || was[k] != now[k]) out[k] = now[k];
	return out;
}
}

Json::Value eventMark(Game* game)
{
	if (!oneResearchListHost(game) || !game->getSavedGame() || game->getSavedGame()->getBases()->empty())
		return Json::Value(Json::nullValue);
	SavedGame* save = game->getSavedGame();
	Base* hq = save->getBases()->front();
	Json::Value m(Json::objectValue), stores(Json::arrayValue), projects(Json::arrayValue), craftItems(Json::objectValue),
		discovered(Json::arrayValue), status(Json::objectValue), regions(Json::objectValue), ids(Json::objectValue);
	m["transfers"] = (int)hq->getTransfers()->size();
	m["crafts"] = (int)hq->getCrafts()->size();
	for (size_t i = 0; i < save->getBases()->size(); ++i)
	{
		Base* b = (*save->getBases())[i];
		stores.append(geoItemMap(b->getStorageItems()));
		Json::Value names(Json::arrayValue);
		for (auto* rp : b->getResearch()) names.append(rp->getRules()->getName());
		projects.append(names);
		for (auto* c : *b->getCrafts())
		{
			Json::Value& j = craftItems[craftKey(c)];
			j["base"] = (int)i; j["craft"] = c->getRules()->getType(); j["id"] = c->getId(); j["items"] = geoItemMap(c->getItems());
		}
	}
	for (auto* r : save->getDiscoveredResearch()) discovered.append(r->getName());
	for (const auto& kv : save->getResearchRuleStatusRaw()) status[kv.first] = kv.second;
	for (auto* rg : *save->getRegions())
		regions[rg->getRules()->getType()] = rg->getActivityXcom().empty() ? 0 : rg->getActivityXcom().back();
	for (const auto& kv : save->getAllIds()) ids[kv.first] = kv.second;
	m["stores"] = stores; m["projects"] = projects; m["craftItems"] = craftItems; m["discovered"] = discovered;
	m["status"] = status; m["regions"] = regions; m["ids"] = ids;
	m["diary"] = (int)save->getResearchDiary().size();
	m["score"] = save->getResearchScores().empty() ? 0 : save->getResearchScores().back();
	return m;
}

Json::Value lastDiaryEntries(Game* game, int count)
{
	Json::Value entries(Json::arrayValue);
	if (!game || !game->getSavedGame()) return entries;
	const auto& diary = game->getSavedGame()->getResearchDiary();
	for (size_t i = diary.size() - std::min(diary.size(), (size_t)std::max(0, count)); i < diary.size(); ++i)
	{
		const ResearchDiaryEntry* e = diary[i];
		entries.append(geoYaml([&](YAML::YamlNodeWriter w) { e->save(w); }));
	}
	return entries;
}

void adoptDiaryEntries(Game* game, size_t kept, const Json::Value& entries)
{
	if (!entries.isArray() || !game || !game->getSavedGame() || !game->getMod()) return;
	game->getSavedGame()->cutResearchDiary(kept);
	for (const auto& y : entries)
	{
		YAML::YamlRootNodeReader reader(YAML::YamlString{ y.asString() }, "event diary");
		auto* entry = new ResearchDiaryEntry(nullptr);
		entry->load(reader["n"], game->getMod());
		game->getSavedGame()->addResearchDiaryEntry(entry);
	}
}

void hostGeoEvent(Game* game, const RuleEvent& rule, const Json::Value& mark, State* eventState)
{
	auto* ev = dynamic_cast<GeoscapeEventState*>(eventState);
	if (mark.isNull() || !ev || !sharedCampaignHost(game)) return;
	SavedGame* save = game->getSavedGame();
	Mod* mod = game->getMod();
	Base* hq = save->getBases()->front();
	const Json::Value now = eventMark(game);
	Json::Value p(Json::objectValue), picks(Json::objectValue), rows(Json::arrayValue), transfers(Json::arrayValue),
		crafts(Json::arrayValue), store(Json::arrayValue), craftItems(Json::arrayValue), research(Json::objectValue),
		added(Json::arrayValue), removed(Json::arrayValue), diary(Json::arrayValue), projects(Json::arrayValue);
	p["event"] = rule.getName();
	// the window's picks, recorded by eventLogic where vanilla made them (ids only; the replica renders them)
	const CoopEventPicks pk = ev->coopPicks();
	for (const auto& r : pk.rows)
	{
		Json::Value a(Json::arrayValue);
		a.append(r.first);
		a.append(r.second);
		rows.append(a);
	}
	picks["region"] = pk.region; picks["city"] = pk.city; picks["rows"] = rows;
	picks["research"] = pk.research; picks["bonus"] = pk.bonus;
	p["picks"] = picks;
	// new hq transfers / crafts: eventLogic and its research side effects only append
	for (size_t i = mark["transfers"].asUInt(); i < hq->getTransfers()->size(); ++i)
	{
		Transfer* t = (*hq->getTransfers())[i];
		transfers.append(geoYaml([&](YAML::YamlNodeWriter w) { t->save(w, hq, mod); }));
	}
	for (size_t i = mark["crafts"].asUInt(); i < hq->getCrafts()->size(); ++i)
	{
		Craft* c = (*hq->getCrafts())[i];
		crafts.append(geoYaml([&](YAML::YamlNodeWriter w) { c->save(w, mod->getScriptGlobal()); }));
	}
	p["transfers"] = transfers; p["crafts"] = crafts;
	// changed stores (whole map per base) and changed items of crafts that existed before the event
	for (Json::ArrayIndex b = 0; b < now["stores"].size(); ++b)
	{
		if (b < mark["stores"].size() && mark["stores"][b] == now["stores"][b]) continue;
		Json::Value s(Json::objectValue);
		s["base"] = (int)b; s["items"] = now["stores"][b];
		store.append(s);
	}
	for (const auto& k : now["craftItems"].getMemberNames())
		if (mark["craftItems"].isMember(k) && mark["craftItems"][k]["items"] != now["craftItems"][k]["items"])
			craftItems.append(now["craftItems"][k]);
	p["store"] = store; p["craftItems"] = craftItems;
	// research: discovered added / removed (with the popped flag), changed statuses, new diary entries, changed projects
	std::set<std::string> before, after;
	for (const auto& n : mark["discovered"]) before.insert(n.asString());
	for (const auto& n : now["discovered"]) after.insert(n.asString());
	auto named = [&](const std::string& n)
	{
		Json::Value e(Json::objectValue);
		const RuleResearch* r = mod->getResearch(n, false);
		e["name"] = n;
		e["popped"] = r != nullptr && save->wasResearchPopped(r);
		return e;
	};
	for (const auto& n : after) if (!before.count(n)) added.append(named(n));
	for (const auto& n : before) if (!after.count(n)) removed.append(named(n));
	const auto& di = save->getResearchDiary();
	for (size_t i = mark["diary"].asUInt(); i < di.size(); ++i)
	{
		const ResearchDiaryEntry* e = di[i];
		diary.append(geoYaml([&](YAML::YamlNodeWriter w) { e->save(w); }));
	}
	for (Json::ArrayIndex b = 0; b < now["projects"].size(); ++b)
	{
		if (b < mark["projects"].size() && mark["projects"][b] == now["projects"][b]) continue;
		Json::Value pr(Json::objectValue);
		pr["base"] = (int)b; pr["names"] = now["projects"][b];
		projects.append(pr);
	}
	research["added"] = added; research["removed"] = removed; research["diary"] = diary; research["projects"] = projects;
	research["status"] = geoChanged(mark["status"], now["status"]);
	p["research"] = research;
	if (mark["score"] != now["score"]) p["score"] = now["score"];
	p["regions"] = geoChanged(mark["regions"], now["regions"]);
	p["ids"] = geoChanged(mark["ids"], now["ids"]);
	submitLocalCmd(game, "geo_event", 0, p);
}

namespace { // ---- research_grant - the host side ---------------------------------------------
std::vector<ArcArticle> g_grantArticles; // host: the arc articles vanilla opened since the last research_grant

/// The host of a PvP campaign on one world where the host plays the aliens: it runs X-COM's arc scripts, and their
/// articles are the X-COM player's.
bool alienHostRelaysArticles(Game* game)
{
	return game && game->getCoopMod() && game->getCoopMod()->getServerOwner() && game->getSavedGame()
		&& game->getSavedGame()->pvpOneWorldAlienHere();
}

/// That host: whether the X-COM client holds this world now, so an article sent now opens over it. The client
/// acknowledged the last world it was streamed (cleared when it leaves), and this is no month-zero pass: the
/// month-zero world is streamed to it after the pass, so its articles wait for that world's load.
bool xcomClientHoldsWorld(Game* game)
{
	return connectionTCP::session.resumeAck && game->getSavedGame()->getMonthsPassed() > 0;
}

/// A host in the campaign's first month whose arc scripts give the other players articles: they run before these players
/// hold the world. Not with one research list in a cooperative Separate campaign: there every player has played the
/// first day in a world of its own and seen the articles.
bool firstMonthHost(Game* game)
{
	return sharedHost(game) && game->getSavedGame() && game->getSavedGame()->getMonthsPassed() == 0
		&& (sharedCampaignHost(game) || game->getSavedGame()->usesSeparatePrivateResearch()
			|| CoopSide::pvpOneWorld(game->getSavedGame()));
}

}
void noteGrantArticle(Game* game, const RuleResearch* research, const std::vector<std::string>& players)
{
	if (!research || !(sharedCampaignHost(game) || alienHostRelaysArticles(game) || firstMonthHost(game))) return;
	g_grantArticles.push_back({ !research->getLookup() ? research->getName() : research->getLookup()->getName(), players });
}
void hostResearchGrant(Game* game, const Json::Value& mark, const char* source, bool withScore)
{
	Json::Value articles(Json::arrayValue);
	if (alienHostRelaysArticles(game) || firstMonthHost(game))
	{
		// The host that plays the aliens: the noted articles are the X-COM player's. They follow the research below, or
		// wait until that player holds this world. The research never waits: a world streamed later carries it.
		// The articles of the first day wait under every host, because nobody else holds the world yet.
		g_heldArticles.insert(g_heldArticles.end(), g_grantArticles.begin(), g_grantArticles.end());
		if (!g_heldArticles.empty() && !xcomClientHoldsWorld(game))
			Log(LOG_INFO) << "[SHARED] research_grant: " << g_heldArticles.size()
				<< " arc article(s) wait for the other players' world (month " << game->getSavedGame()->getMonthsPassed()
				<< ", world acknowledged " << connectionTCP::session.resumeAck << ")";
	}
	else
		for (const auto& a : g_grantArticles) articles.append(a.article);
	g_grantArticles.clear();
	if (mark.isNull() || !oneResearchListHost(game)) return;
	SavedGame* save = game->getSavedGame();
	Mod* mod = game->getMod();
	const Json::Value now = eventMark(game);
	Json::Value p(Json::objectValue), research(Json::objectValue), added(Json::arrayValue), removed(Json::arrayValue),
		diary(Json::arrayValue), projects(Json::arrayValue);
	std::set<std::string> before, after;
	for (const auto& n : mark["discovered"]) before.insert(n.asString());
	for (const auto& n : now["discovered"]) after.insert(n.asString());
	auto named = [&](const std::string& n)
	{
		Json::Value e(Json::objectValue);
		const RuleResearch* r = mod->getResearch(n, false);
		e["name"] = n;
		e["popped"] = r != nullptr && save->wasResearchPopped(r);
		return e;
	};
	for (const auto& n : after) if (!before.count(n)) added.append(named(n));
	for (const auto& n : before) if (!after.count(n)) removed.append(named(n));
	const auto& di = save->getResearchDiary();
	for (size_t i = mark["diary"].asUInt(); i < di.size(); ++i)
	{
		const ResearchDiaryEntry* e = di[i];
		diary.append(geoYaml([&](YAML::YamlNodeWriter w) { e->save(w); }));
	}
	for (Json::ArrayIndex b = 0; b < now["projects"].size(); ++b)
	{
		if (b < mark["projects"].size() && mark["projects"][b] == now["projects"][b]) continue;
		Json::Value pr(Json::objectValue);
		pr["base"] = (int)b; pr["names"] = now["projects"][b];
		projects.append(pr);
	}
	research["added"] = added; research["removed"] = removed; research["diary"] = diary; research["projects"] = projects;
	research["status"] = geoChanged(mark["status"], now["status"]);
	const Json::Value ids = geoChanged(mark["ids"], now["ids"]);
	const bool scoreChanged = withScore && mark["score"] != now["score"];
	// nothing granted: no arc fired; a deployment without despawn research or counters
	if (!added.empty() || !removed.empty() || !diary.empty() || !projects.empty() || !research["status"].empty() || !ids.empty()
		|| scoreChanged || !articles.empty())
	{
		p["source"] = source;
		p["research"] = research;
		if (scoreChanged) p["score"] = now["score"];
		p["ids"] = ids;
		p["articles"] = articles;
		submitLocalCmd(game, "research_grant", sharedCampaignHost(game) ? 0 : -1, p); // PvP: no base, the first one can be the X-COM client's
	}
	if (xcomClientHoldsWorld(game)) sendHeldArticles(game);
}

void sendHeldArticles(Game* game)
{
	if (g_heldArticles.empty() || !connectionTCP::session.resumeAck || !(alienHostRelaysArticles(game) || sharedHost(game))) return;
	std::vector<ArcArticle> held;
	held.swap(g_heldArticles);
	Log(LOG_INFO) << "[SHARED] research_grant: " << held.size() << " arc article(s) sent to the players who waited for this world";
	for (size_t i = 0; i < held.size();)
	{
		Json::Value p(Json::objectValue); // articles only: these machines have just loaded this world with the research
		p["source"] = "arc";
		p["articles"] = Json::Value(Json::arrayValue);
		p["players"] = Json::Value(Json::arrayValue);
		for (const std::string& player : held[i].players) p["players"].append(player);
		const std::vector<std::string> players = held[i].players;
		for (; i < held.size() && held[i].players == players; ++i) p["articles"].append(held[i].article);
		submitLocalCmd(game, "research_grant", sharedCampaignHost(game) ? 0 : -1, p);
	}
}

// ---- prod_fx - the host side --------------------------------------------------------------
Json::Value productionFxMark(Game* game, Base* base)
{
	if (!sharedHost(game) || !base || !game->getSavedGame()) return Json::Value(Json::nullValue);
	SavedGame* save = game->getSavedGame();
	Json::Value m(Json::objectValue), crafts(Json::objectValue), ids(Json::objectValue);
	m["stores"] = geoItemMap(base->getStorageItems());
	m["transfers"] = (int)base->getTransfers()->size();
	for (auto* c : *base->getCrafts())
	{
		Json::Value k(Json::objectValue);
		k["type"] = c->getRules()->getType(); k["id"] = c->getId();
		crafts[craftKey(c)] = k;
	}
	m["crafts"] = crafts;
	m["engineers"] = base->getEngineers();
	for (const auto& kv : save->getAllIds()) ids[kv.first] = kv.second;
	m["ids"] = ids;
	m["score"] = save->getResearchScores().empty() ? 0 : save->getResearchScores().back();
	m["funds"] = Json::Value::Int64(save->getFunds());
	return m;
}

void hostProductionFx(Game* game, Base* base, const std::string& manufacture, const Json::Value& mark)
{
	if (mark.isNull() || !sharedHost(game) || !base) return;
	Mod* mod = game->getMod();
	Production* prod = findProduction(base, manufacture);
	int ownerSeat = SeparateEcon::baseOwnerSeat(game, base); // a produced soldier's owner. Separate: the base owner
	if (ownerSeat < 0 && prod) ownerSeat = prod->getCoopStarterSeat(); // SHARED: who started the production
	Json::Value p(Json::objectValue), transfers(Json::arrayValue), crafts(Json::arrayValue), removed(Json::arrayValue);
	p["manufacture"] = manufacture;
	for (size_t i = mark["transfers"].asUInt(); i < base->getTransfers()->size(); ++i) // Production::step only appends
	{
		Transfer* t = (*base->getTransfers())[i];
		if (Soldier* s = t->getSoldier())
			if (s->getOwnerPlayerId() == 999) s->setOwnerPlayerId(ownerSeat >= 0 ? ownerSeat : game->getSavedGame()->getSeatOfUnhiredSoldier(s->getId()));
		transfers.append(geoYaml([&](YAML::YamlNodeWriter w) { t->save(w, base, mod); }));
	}
	std::set<std::string> now;
	for (auto* c : *base->getCrafts())
	{
		now.insert(craftKey(c));
		if (!mark["crafts"].isMember(craftKey(c)))
			crafts.append(geoYaml([&](YAML::YamlNodeWriter w) { c->save(w, mod->getScriptGlobal()); }));
	}
	for (const auto& k : mark["crafts"].getMemberNames())
		if (!now.count(k)) removed.append(mark["crafts"][k]); // startItem's required crafts
	const Json::Value after = productionFxMark(game, base);
	const Json::Value stores = storesChange(mark["stores"], after["stores"]);
	if (!stores.empty()) p["stores"] = stores;
	if (mark["engineers"] != after["engineers"]) // the fallback production took free engineers
	{
		p["engineers"] = after["engineers"];
		if (prod) p["assigned"] = prod->getAssignedEngineers();
	}
	p["ids"] = geoChanged(mark["ids"], after["ids"]);
	if (mark["score"] != after["score"]) p["score"] = after["score"];
	if (transfers.empty() && crafts.empty() && removed.empty() && !p.isMember("stores") && !p.isMember("engineers")
		&& p["ids"].empty() && !p.isMember("score") && mark["funds"] == after["funds"])
		return; // this hour changed nothing at the base (progress rides day_tick)
	p["transfers"] = transfers;
	p["crafts"] = crafts;
	p["craftsRemoved"] = removed;
	submitLocalCmd(game, "prod_fx", baseIndex(game, base), p);
}

// ---- base_upkeep - the host side ----------------------------------------------------------
Json::Value upkeepMark(Game* game)
{
	if (!sharedHost(game) || !game->getSavedGame()) return Json::Value(Json::nullValue);
	Json::Value m(Json::arrayValue);
	for (Base* base : *game->getSavedGame()->getBases()) m.append(geoItemMap(base->getStorageItems()));
	return m;
}

void hostUpkeep(Game* game, const Json::Value& mark)
{
	if (mark.isNull() || !sharedHost(game) || !game->getSavedGame()) return;
	const auto& bases = *game->getSavedGame()->getBases();
	if (bases.size() != mark.size()) return; // the upkeep adds or removes no base
	for (size_t i = 0; i < bases.size(); ++i)
	{
		const Json::Value stores = storesChange(mark[(Json::ArrayIndex)i], geoItemMap(bases[i]->getStorageItems()));
		if (stores.empty()) continue;
		Json::Value p;
		p["stores"] = stores;
		submitLocalCmd(game, "base_upkeep", (int)i, p);
	}
}

void flushEventWindows(Game* game, GeoscapeState* gs)
{
	if (!game || connectionTCP::getHost() || g_eventWindows.empty()) return;
	std::vector<QueuedEventWindow> queued;
	queued.swap(g_eventWindows);
	Log(LOG_INFO) << "[SHARED] geo_event: " << queued.size() << " queued event window(s) shown on the returned geoscape";
	for (const auto& w : queued) showEventWindow(game, gs, *w.rule, w.picks);
}

int pendingEventWindows() { return (int)g_eventWindows.size(); }

void clearEventWindows()
{
	if (!g_eventWindows.empty())
		Log(LOG_INFO) << "[SHARED] geo_event: session teardown drops " << g_eventWindows.size() << " queued event window(s)";
	g_eventWindows.clear();
}

void submitLandReply(Game* game, Craft* craft, bool yes, bool patrol)
{
	if (!game || !craft) return;
	Json::Value p;
	p["craftId"] = craft->getId();
	p["craftType"] = craft->getRules()->getType();
	p["yes"] = yes;
	p["patrol"] = patrol;
	submitLocalCmd(game, "land_reply", craftBaseIndex(game, craft), p);
}

// land_close payload: { craftId, craftType }. Host -> all seats: the landing is
// decided, so every remaining broker ConfirmLandingState for that craft closes. Replica-only apply.
void broadcastLandClose(Game* game, Craft* craft)
{
	if (!sharedHost(game) || !craft) return;
	Json::Value p;
	p["craftId"] = craft->getId();
	p["craftType"] = craft->getRules()->getType();
	submitLocalCmd(game, "land_close", craftBaseIndex(game, craft), p);
}

bool ownsSoldier(Game* game, const Soldier* soldier)
{
	if (!game || !soldier) return false;
	connectionTCP* coop = game->getCoopMod();
	if (!coop || !(coop->isSharedCampaign() || coop->isSeparateCampaign()))
		return true; // solo: not owner-gated
	return soldier->getOwnerPlayerId() == connectionTCP::localSeat();
}

std::string craftTransferRefusal(Game* game, const Base* base, const Craft* craft)
{
	connectionTCP* coop = game ? game->getCoopMod() : nullptr;
	if (!coop || !base || !craft || !(coop->isSharedCampaign() || coop->isSeparateCampaign())) return "";
	const std::vector<int> others = othersAboard(base, craft, connectionTCP::localSeat());
	if (others.empty()) return "";
	return game->getLanguage()->getString("STR_COOP_CRAFT_OTHERS_ABOARD").arg(CoopNames::ofSeats(game->getLanguage(), others));
}

size_t nextOwnSoldier(Game* game, const std::vector<Soldier*>& list, size_t place, bool forward)
{
	const size_t n = list.size();
	for (size_t i = 0; i < n; ++i)
	{
		place = forward ? (place + 1 < n ? place + 1 : 0) : (place == 0 || place > n ? n - 1 : place - 1);
		if (ownsSoldier(game, list[place])) break;
	}
	return place;
}

std::vector<Soldier*> visibleSoldiers(Game* game, Base* base)
{
	std::vector<Soldier*> out;
	if (!base) return out;
	connectionTCP* coop = game ? game->getCoopMod() : nullptr;
	bool playerOwnedRoster = coop
		&& (coop->isSharedCampaign() || coop->isSeparateCampaign());
	int seat = playerOwnedRoster ? connectionTCP::localSeat() : -1;
	for (auto* s : *base->getSoldiers())
	{
		if (!playerOwnedRoster || s->getOwnerPlayerId() == seat)
			out.push_back(s);
	}
	return out;
}

// The roster index behind display row @a row of an own-only list
// (AllocateTrainingState / AllocatePsiTrainingState); identity outside SHARED.
size_t visibleRowToRosterIndex(Game* game, Base* base, size_t row)
{
	if (!base) return row;
	std::vector<Soldier*> view = visibleSoldiers(game, base);
	if (row >= view.size()) return row;
	const auto& all = *base->getSoldiers();
	for (size_t i = 0; i < all.size(); ++i)
		if (all[i] == view[row]) return i;
	return row;
}

bool submitSoldierMove(Game* game, Base* base, const std::vector<Soldier*>& visible,
	unsigned int row, bool up, bool max)
{
	if (!game || !base || row >= visible.size()) return false;
	if (up ? row == 0 : row + 1 >= visible.size()) return false;
	std::vector<Soldier*> order = visible;
	Soldier* moved = order[row];
	order.erase(order.begin() + row);
	const size_t to = max ? (up ? 0 : order.size()) : (up ? row - 1 : row + 1);
	order.insert(order.begin() + to, moved);
	submitSoldierOrder(game, base, order, visible);
	return true;
}

void submitSoldierOrder(Game* game, Base* base, const std::vector<Soldier*>& order, const std::vector<Soldier*>& shown)
{
	if (!game || !base || order == shown || order.size() != shown.size()) return;
	size_t from = 0, to = order.size();
	while (order[from] == shown[from]) ++from;
	while (order[to - 1] == shown[to - 1]) --to;
	Json::Value ids(Json::arrayValue);
	for (size_t i = from; i < to; ++i) ids.append(order[i]->getId());
	Json::Value p;
	p["order"] = ids;
	submitLocalCmd(game, "soldier_order", baseIndex(game, base), p);
}

void hostPlayerNotice(Game* game, const std::string& playerName, const Json::Value& text)
{
	if (!sharedHost(game)) return;
	Json::Value p;
	p["cls"] = "CraftErrorState";
	p["text"] = text;
	p["player"] = playerName;
	submitLocalCmd(game, "alert", 0, p);
}

void hostSoldierStepBegin(Game* game, bool keepArmed)
{
	SavedGame* save = sharedHost(game) ? game->getSavedGame() : nullptr;
	if (!save)
	{
		g_soldierStepBefore.clear();
		g_soldierStepArmed = false;
		return;
	}
	// time1Month arms the snapshot and falls through into time1Day, whose own
	// call must keep it so the month's psi training is carried too.
	if (keepArmed && g_soldierStepArmed && g_soldierStepSave == save) return;
	g_soldierStepBefore.clear();
	for (auto* base : *save->getBases())
		for (auto* soldier : *base->getSoldiers())
			g_soldierStepBefore[soldier] = soldierStepState(soldier);
	g_soldierStepSave = save;
	g_soldierStepArmed = true;
}

void hostDayTick(Game* game)
{
	if (!sharedHost(game)) return;
	SavedGame* save = game->getSavedGame();
	if (!save) return;
	// Only a snapshot of this world, taken before this step, can say what the
	// step changed.
	const bool armed = g_soldierStepArmed && g_soldierStepSave == save;
	auto* bases = save->getBases();
	for (int bi = 0; bi < (int)bases->size(); ++bi)
	{
		Base* base = (*bases)[bi];
		Json::Value soldiers(Json::arrayValue);
		if (armed)
			for (auto* soldier : *base->getSoldiers())
			{
				auto hit = g_soldierStepBefore.find(soldier);
				if (hit == g_soldierStepBefore.end()) continue; // new this step: carried by its own result
				const SoldierStepState now = soldierStepState(soldier);
				if (!sameStepState(hit->second, now))
					soldiers.append(soldierStepJson(now));
			}
		// carry each running production's _timeSpent and each research
		// project's _spent so the frozen replica's progress columns stay current
		// (its own step() never runs). Small payload; sent whole each active day.
		Json::Value productions(Json::arrayValue);
		for (auto* prod : base->getProductions())
		{
			Json::Value jp;
			jp["item"] = prod->getRules()->getName();
			jp["spent"] = prod->getTimeSpent();
			productions.append(jp);
		}
		Json::Value research(Json::arrayValue);
		for (auto* rp : base->getResearch())
		{
			Json::Value jr;
			jr["project"] = rp->getRules()->getName();
			jr["spent"] = rp->getSpent();
			research.append(jr);
		}
		Json::Value facilities(Json::arrayValue);
		for (auto* fac : *base->getFacilities())
		{
			if (fac->getBuildTime() <= 0) continue;
			Json::Value jf;
			jf["x"] = fac->getX();
			jf["y"] = fac->getY();
			jf["days"] = fac->getBuildTime();
			facilities.append(jf);
		}
		if (!soldiers.empty() || !productions.empty() || !research.empty() || !facilities.empty())
		{
			Json::Value p;
			p["soldiers"] = soldiers;
			p["productions"] = productions;
			p["research"] = research;
			p["facilities"] = facilities;
			submitLocalCmd(game, "day_tick", bi, p);
		}
	}
	g_soldierStepBefore.clear();
	g_soldierStepArmed = false;
}

Json::Value soldierFxMark(Game* game)
{
	if (!sharedHost(game) || !game->getSavedGame()) return Json::Value(Json::nullValue);
	Json::Value m(Json::objectValue);
	for (auto* base : *game->getSavedGame()->getBases())
		for (auto* s : *base->getSoldiers())
			m[std::to_string(s->getId())] = soldierFxRecord(s);
	return m;
}

void monthReportClosed(Game* game)
{
	if (!game || !game->getSavedGame()) return;
	if (sharedHost(game)) g_reportClosed = game->getSavedGame()->getMonthsPassed();
	for (auto* base : *game->getSavedGame()->getBases())
		for (auto* s : *base->getSoldiers())
		{
			auto held = g_ufoCountsHeld.find(s->getId());
			if (held != g_ufoCountsHeld.end()) s->getDiary()->setUfosShotDown(held->second.first, held->second.second);
		}
	g_ufoCountsHeld.clear();
}

void hostSoldierFx(Game* game, const Json::Value& mark)
{
	if (mark.isNull() || !sharedHost(game) || !game->getSavedGame()) return;
	auto* bases = game->getSavedGame()->getBases();
	for (int bi = 0; bi < (int)bases->size(); ++bi)
	{
		Json::Value soldiers(Json::arrayValue);
		for (auto* s : *(*bases)[bi]->getSoldiers())
		{
			const std::string key = std::to_string(s->getId());
			if (!mark.isMember(key)) continue; // not in the mark (arrived since): no training / recovery change to send
			Json::Value r = soldierFxRecord(s);
			if (r != mark[key]) soldiers.append(r);
		}
		if (!soldiers.empty())
		{
			Json::Value p(Json::objectValue);
			p["soldiers"] = soldiers;
			submitLocalCmd(game, "soldier_fx", bi, p);
		}
	}
}

// ---- craft_lost ----------------------------------------------------------------------------
Json::Value craftLostMark(Game* game, Base* base, Craft* craft)
{
	if (!sharedHost(game) || !base || !craft || !game->getSavedGame()) return Json::Value(Json::nullValue);
	Json::Value m(Json::objectValue), crew(Json::arrayValue);
	for (auto* s : *base->getSoldiers())
		if (s->getCraft() == craft) crew.append(s->getId());
	m["crew"] = crew;
	m["transfers"] = (int)base->getTransfers()->size();
	return m;
}

void hostCraftLost(Game* game, Base* base, Craft* craft, const Json::Value& mark)
{
	if (mark.isNull() || !sharedHost(game) || !base || !craft) return;
	SavedGame* save = game->getSavedGame();
	Json::Value p(Json::objectValue), evacuated(Json::arrayValue), killed(Json::arrayValue);
	p["craftId"] = craft->getId();
	p["craftType"] = craft->getRules()->getType();
	for (size_t i = mark["transfers"].asUInt(); i < base->getTransfers()->size(); ++i) // evacuateCrew only appends
		if (Soldier* s = (*base->getTransfers())[i]->getSoldier())
		{
			Json::Value e(Json::objectValue);
			e["id"] = s->getId();
			e["hours"] = (*base->getTransfers())[i]->getHours();
			e["training"] = s->isInTraining();
			e["rtwh"] = s->getReturnToTrainingWhenHealed();
			evacuated.append(e);
		}
	for (const auto& id : mark["crew"])
		for (auto* d : *save->getDeadSoldiers())
			if (d->getId() == id.asInt()) { killed.append(id.asInt()); break; }
	p["evacuated"] = evacuated;
	p["killed"] = killed;
	p["lostDogfight"] = save->getCraftLostDogfight(); // the host's total, this craft counted
	submitLocalCmd(game, "craft_lost", baseIndex(game, base), p);
}

int pendingLostCrafts() { return (int)g_lostCrafts.size(); }

void flushLostCrafts(Game* game, GeoscapeState* gs)
{
	if (!game || !gs || connectionTCP::getHost() || g_lostCrafts.empty()) return;
	SavedGame* save = game->getSavedGame();
	if (!save) { g_lostCrafts.clear(); return; }
	std::vector<std::pair<int, Json::Value> > keep;
	for (auto& e : g_lostCrafts)
	{
		Base* base = resolveBase(game, e.first);
		const Json::Value& p = e.second;
		Craft* craft = base ? findCraft(base, p.get("craftId", -1).asInt(), p.get("craftType", "").asString()) : nullptr;
		bool held = false;
		for (auto* df : gs->getDogfights())
			if (craft && df->getCraft() == craft) held = true;
		if (held) { keep.push_back(e); continue; } // its window closes first (df_open membership)
		int moved = 0, killedN = 0;
		if (base)
		{
			auto& roster = *base->getSoldiers();
			for (const auto& ev : p["evacuated"])
				for (auto it = roster.begin(); it != roster.end(); ++it)
					if ((*it)->getId() == ev.get("id", -1).asInt())
					{
						Soldier* s = *it;
						s->setCraft(0);
						s->setTraining(ev.get("training", false).asBool());
						s->setReturnToTrainingWhenHealed(ev.get("rtwh", s->getReturnToTrainingWhenHealed()).asBool());
						roster.erase(it);
						Transfer* t = new Transfer(ev.get("hours", 1).asInt());
						t->setSoldier(s);
						base->getTransfers()->push_back(t);
						++moved;
						break;
					}
			for (const auto& kv : p["killed"])
				if (Soldier* s = findSoldier(base, kv.asInt())) { save->killSoldier(true, s); ++killedN; }
		}
		if (craft)
		{
			save->stopHuntingXcomCraft(craft);
			base->removeCraft(craft, false);
			delete craft;
		}
		if (p.isMember("lostDogfight"))
			save->setCraftLostDogfight(p["lostDogfight"].asInt());
		Log(LOG_INFO) << "[SHARED] craft_lost: " << p.get("craftType", "").asString() << " " << p.get("craftId", -1).asInt()
			<< (craft ? " removed" : " not found") << ", " << moved << " evacuated, " << killedN << " killed, base " << e.first;
	}
	g_lostCrafts.swap(keep);
}

// ---- Detect + repair: world checksum ---------------------------------
const int RESYNC_COOLDOWN_MINUTES = 60; // one game hour between auto-resyncs
const int RESYNC_DEBOUNCE_MS = 3000;    // a mismatch must survive this to count
const int HEARTBEAT_GAP_MS = 500;       // a longer silence between two heartbeats counts as this much of it
// A resync request whose stream shows no progress (no mark, no chunk) for this
// long was dropped by the host or died with the stream; the replica asks again.
// A result hold whose world is not adopted in this long is released (see
// releaseHeldResults).
const int RESYNC_PENDING_TIMEOUT_MS = 30000;

namespace {
// Wall-clock (not game-time) milliseconds: the debounce below measures how long a
// mismatch has SURVIVED, and a paused/slow geoscape must not stretch it.
int64_t steadyMs()
{
	using namespace std::chrono;
	return duration_cast<milliseconds>(steady_clock::now().time_since_epoch()).count();
}

// A monotone game-minute stamp for the throttle. GameTime has no epoch accessor,
// so compose one from its fields; months are 1-12 and days 1-31, so the ladder is
// strictly increasing even though it skips (nonexistent) day 30/31 of February.
// Only DIFFERENCES matter here, and only against a 60-minute window.
int64_t gameMinutes(SavedGame* save)
{
	if (!save || !save->getTime()) return -1;
	GameTime* t = save->getTime();
	int64_t days = ((int64_t)t->getYear() * 12 + t->getMonth()) * 31 + t->getDay();
	return days * 24 * 60 + t->getHour() * 60 + t->getMinute();
}

// The widened checksum's cheap O(bases) integer aggregates. Computed the
// SAME way on host (stamp) and replica (verify) so they are identical BY
// CONSTRUCTION - both walk the one replicated world - and only real store /
// roster / transfer / production drift moves them. Counts only: no per-item
// hashing and no string building, because this rides the `time` heartbeat (about ten per second).
// Deliberately NOT the income/expenditure series: the host's values are
// authoritative (the shared_apply carries them, the replica adopts
// them verbatim), so they are now equal AT REST - but they still take a discrete
// jump at the monthly roll that host and replica apply a few ticks apart (the same
// transient funds has, only funds already gates the checksum). Adding them would
// double the false-positive surface for that roll transient without catching any
// desync funds/counts don't already catch, so they stay out.
void worldAggregates(SavedGame* save, int64_t& items, int64_t& soldiers,
	int64_t& transfers, int64_t& productions)
{
	items = soldiers = transfers = productions = 0;
	if (!save) return;
	for (Base* base : *save->getBases())
	{
		items += base->getStorageItems()->getTotalQuantity();
		soldiers += (int64_t)base->getSoldiers()->size();
		transfers += (int64_t)base->getTransfers()->size();
		productions += (int64_t)base->getProductions().size();
	}
}

// Content terms of the world checksum. Each is an order-free sum of one hash
// per entry, so a container's iteration order (ItemContainer is keyed by rule
// POINTER, which differs per machine) never matters. Masked to 63 bits so the
// value travels as a non-negative Json Int64.
uint64_t chkMix(uint64_t x)
{
	x += 0x9E3779B97F4A7C15ULL;
	x = (x ^ (x >> 30)) * 0xBF58476D1CE4E5B9ULL;
	x = (x ^ (x >> 27)) * 0x94D049BB133111EBULL;
	return x ^ (x >> 31);
}

uint64_t chkEntry(const std::string& name, int64_t a, int64_t b)
{
	uint64_t h = 1469598103934665603ULL; // FNV-1a
	for (unsigned char c : name) { h ^= c; h *= 1099511628211ULL; }
	h = chkMix(h ^ ((uint64_t)a * 0x9E3779B97F4A7C15ULL));
	return chkMix(h ^ ((uint64_t)b * 0xC2B2AE3D27D4EB4FULL));
}

int64_t chkValue(uint64_t sum) { return (int64_t)(sum & 0x7FFFFFFFFFFFFFFFULL); }

// Every custom counter a rule can write (research increase/decreaseCounter and
// the eight deployment counters). The id map also holds object ids (craft, UFO,
// site numbers) that a replica does not mint, so only these names are compared.
const std::vector<std::string>& customCounterNames(const Mod* mod)
{
	static const Mod* cachedMod = nullptr;
	static std::vector<std::string> names;
	if (mod == cachedMod) return names;
	cachedMod = mod;
	names.clear();
	if (!mod) return names;
	auto add = [](const std::string& name) { if (!name.empty()) names.push_back(name); };
	for (const auto& entry : mod->getResearchMap())
		if (entry.second)
		{
			for (const auto& name : entry.second->getIncreaseCounter()) add(name);
			for (const auto& name : entry.second->getDecreaseCounter()) add(name);
		}
	for (const auto& type : mod->getDeploymentsList())
		if (const AlienDeployment* d = mod->getDeployment(type, false))
		{
			add(d->getCounterSuccess()); add(d->getCounterFailure());
			add(d->getCounterDespawn()); add(d->getCounterAll());
			add(d->getDecreaseCounterSuccess()); add(d->getDecreaseCounterFailure());
			add(d->getDecreaseCounterDespawn()); add(d->getDecreaseCounterAll());
		}
	std::sort(names.begin(), names.end());
	names.erase(std::unique(names.begin(), names.end()), names.end());
	return names;
}

int64_t chkCounters(SavedGame* save, const Mod* mod)
{
	uint64_t sum = 0;
	const auto& ids = save->getAllIds();
	for (const auto& name : customCounterNames(mod))
	{
		auto it = ids.find(name);
		if (it != ids.end()) sum += chkEntry(name, it->second, 0);
	}
	return chkValue(sum);
}

// Pending geoscape events by name, owner and the Separate shared flag. Not the
// countdown: a replica never counts down, so it holds the host's value at the
// last world_extras result.
int64_t chkEvents(SavedGame* save)
{
	uint64_t sum = 0;
	for (const GeoscapeEvent* ge : save->getGeoscapeEvents())
		if (!ge->isOver())
			sum += chkEntry(ge->getRules().getName() + '\x1f' + ge->getOwnerPlayerName() + '\x1f' + ge->getRewardPlayerName(),
				ge->isCoopShared() ? 1 : 0, 0);
	return chkValue(sum);
}

int64_t chkProjects(SavedGame* save)
{
	uint64_t sum = 0;
	const auto& bases = *save->getBases();
	for (size_t i = 0; i < bases.size(); ++i)
		for (const ResearchProject* proj : bases[i]->getResearch())
			sum += chkEntry(proj->getRules()->getName(), (int64_t)i, 0);
	return chkValue(sum);
}

// Every facility by base, kind and place, with the days left of its construction.
int64_t chkFacilities(SavedGame* save)
{
	uint64_t sum = 0;
	const auto& bases = *save->getBases();
	for (size_t i = 0; i < bases.size(); ++i)
		for (const BaseFacility* fac : *bases[i]->getFacilities())
			sum += chkEntry(fac->getRules()->getType(), ((int64_t)i << 16) | (fac->getX() << 8) | fac->getY(), fac->getBuildTime());
	return chkValue(sum);
}

// Every base's stores by item type and quantity. This walks every stored item
// type, so it is recomputed at most every CHK_STORES_MS of real time; the stale
// value is far inside the RESYNC_DEBOUNCE_MS a mismatch must survive.
const int64_t CHK_STORES_MS = 250;

int64_t chkStores(SavedGame* save)
{
	static const SavedGame* cachedSave = nullptr;
	static int64_t cachedAt = -1;
	static int64_t cached = 0;
	const int64_t now = steadyMs();
	if (save == cachedSave && cachedAt >= 0 && now - cachedAt < CHK_STORES_MS) return cached;
	uint64_t sum = 0;
	const auto& bases = *save->getBases();
	for (size_t i = 0; i < bases.size(); ++i)
		for (const auto& item : *bases[i]->getStorageItems()->getContents())
			if (item.second != 0)
				sum += chkEntry(item.first->getType(), (int64_t)i, item.second);
	cachedSave = save;
	cachedAt = now;
	cached = chkValue(sum);
	return cached;
}

// Every base soldier's current stats, keyed by soldier id. The host alone trains
// soldiers (martial and psi training) and no result carries their stats, so a
// replica's soldiers can drift with every count equal. Walks every soldier, so it
// is cached like chkStores.
int64_t chkSoldierStats(SavedGame* save)
{
	static const SavedGame* cachedSave = nullptr;
	static int64_t cachedAt = -1;
	static int64_t cached = 0;
	const int64_t now = steadyMs();
	if (save == cachedSave && cachedAt >= 0 && now - cachedAt < CHK_STORES_MS) return cached;
	uint64_t sum = 0;
	for (Base* base : *save->getBases())
		for (const Soldier* soldier : *base->getSoldiers())
		{
			const UnitStats* stats = soldier->getCurrentStats();
			uint64_t h = chkMix((uint64_t)(int64_t)soldier->getId());
			UnitStats::fieldLoop([&](UnitStats::Ptr field)
			{
				h = chkMix(h ^ (uint64_t)(uint16_t)(stats->*field));
			});
			sum += h;
		}
	cachedSave = save;
	cachedAt = now;
	cached = chkValue(sum);
	return cached;
}

// Whose soldier every soldier is, by soldier id: the soldiers at the bases and those on their way to one in the same sum,
// so an arrival does not change it. In a Separate campaign a loaded world and every applied result give a soldier without an
// owner to the player of its base (connectionTCP::refreshSeparateBaseOwnership), on a replica earlier than on the host, so
// it counts as that player's on both.
int64_t chkSoldierOwners(Game* game, SavedGame* save)
{
	uint64_t sum = 0;
	for (Base* base : *save->getBases())
	{
		const int baseSeat = SeparateEcon::baseOwnerSeat(game, base); // -1 outside a Separate campaign
		auto add = [&sum, baseSeat](const Soldier* soldier)
		{
			if (!soldier) return;
			int owner = soldier->getOwnerPlayerId();
			if (owner == 999 && baseSeat >= 0 && soldier->getCoop() == 0) owner = baseSeat;
			sum += chkMix(chkMix((uint64_t)(int64_t)soldier->getId()) ^ (uint64_t)(int64_t)owner);
		};
		for (const Soldier* soldier : *base->getSoldiers()) add(soldier);
		for (Transfer* transfer : *base->getTransfers()) add(transfer->getSoldier());
	}
	return chkValue(sum);
}

// Separate's one world keeps each player's wallet and private research in that
// player's profile. getFunds() reads the LOCAL player's wallet, which differs by
// machine, so the Separate checksum stamps every profile instead: one wallet and
// one completed-research count per player name, plus the sum of the wallets as
// the machine-independent chkFunds. Stamp and verify both call this.
bool separateChecksumTerms(SavedGame* save, Json::Value& funds, Json::Value& research,
	int64_t& totalFunds)
{
	funds = Json::Value(Json::objectValue);
	research = Json::Value(Json::objectValue);
	totalFunds = 0;
	if (!save || !save->isSeparateCoopCampaign()) return false;
	for (const auto& player : save->getSeparateCampaign().getPlayers())
	{
		const int64_t wallet = player.second.funds.empty() ? 0 : player.second.funds.back();
		funds[player.first] = Json::Value::Int64(wallet);
		research[player.first] = (int)player.second.completedResearch.size();
		totalFunds += wallet;
	}
	return true;
}

// The score points of the running month. They can change with every step of the clock, so the host's heartbeat also
// names the month_scores that told these points, and a replica compares only when that is the last one it applied.
int64_t chkScores(SavedGame* save)
{
	auto last = [](const std::vector<int>& months) { return months.empty() ? 0 : months.back(); };
	uint64_t sum = chkEntry("research", last(save->getResearchScores()), 0);
	for (Region* region : *save->getRegions())
		sum += chkEntry("region " + region->getRules()->getType(), last(region->getActivityXcom()), last(region->getActivityAlien()));
	for (Country* country : *save->getCountries())
		sum += chkEntry("country " + country->getRules()->getType(), last(country->getActivityXcom()), last(country->getActivityAlien()));
	if (save->isSeparateCoopCampaign())
		for (const auto& player : save->getSeparateCampaign().getPlayers())
			if (const int points = last(player.second.factionScores)) sum += chkEntry("player " + player.first, points, 0);
	return chkValue(sum);
}

// Name-keyed integer maps compared by value (a parsed and a locally built
// Json::Value may differ in integer type).
bool sameNamedTerms(const Json::Value& a, const Json::Value& b)
{
	if (!a.isObject() || !b.isObject() || a.size() != b.size()) return false;
	for (const std::string& name : a.getMemberNames())
		if (!b.isMember(name) || a[name].asInt64() != b[name].asInt64()) return false;
	return true;
}

std::string namedTermsText(const Json::Value& terms)
{
	std::ostringstream ss;
	ss << "{";
	bool first = true;
	if (terms.isObject())
		for (const std::string& name : terms.getMemberNames())
		{
			ss << (first ? "" : ", ") << name << "=" << terms[name].asInt64();
			first = false;
		}
	ss << "}";
	return ss.str();
}
} // namespace

void attachWorldChecksum(Game* game, Json::Value& msg)
{
	if (!game || !game->getSavedGame()) return;
	// A copy of the world is on its way to one player, and until it is there nobody gets a result (update()). This world goes on,
	// so the others are behind it through no fault of their own, and have nothing to compare.
	if (connectionTCP::coopWorldStreamBusy())
	{
		msg["chkWaits"] = true;
		return;
	}
	SavedGame* save = game->getSavedGame();
	Json::Value playerFunds, playerResearch;
	int64_t totalFunds = 0;
	const bool separate = separateChecksumTerms(save, playerFunds, playerResearch, totalFunds);
	msg["chkFunds"] = Json::Value::Int64(separate ? totalFunds : save->getFunds());
	msg["chkBases"] = (int)save->getBases()->size();
	msg["chkResearch"] = (int)save->getDiscoveredResearch().size();
	if (separate)
	{
		// Separate: every player's wallet and private research count, by name.
		msg["chkPlayerFunds"] = playerFunds;
		msg["chkPlayerResearch"] = playerResearch;
	}

	// Widen past funds/bases/research so store, roster, transfer and
	// production drift can no longer hide from the auto-repair (funds is the only
	// exact-VALUE field; the four below are counts). Stamp and compare MUST stay
	// in lock-step - both go through worldAggregates().
	int64_t items, soldiers, transfers, productions;
	worldAggregates(save, items, soldiers, transfers, productions);
	msg["chkItems"] = Json::Value::Int64(items);
	msg["chkSoldiers"] = Json::Value::Int64(soldiers);
	msg["chkTransfers"] = Json::Value::Int64(transfers);
	msg["chkProduction"] = Json::Value::Int64(productions);
	// issue #78: an orphaned replica mission site (a despawn the snapshot missed)
	// must trip the auto-repair too. Count only - the restream is the repair.
	msg["chkSites"] = (int)save->getMissionSites()->size();
	// Content terms: drift that keeps every count equal (a swapped store item, a
	// project only one machine runs, a custom counter, a pending event).
	msg["chkStores"] = Json::Value::Int64(chkStores(save));
	msg["chkProjects"] = Json::Value::Int64(chkProjects(save));
	msg["chkFacilities"] = Json::Value::Int64(chkFacilities(save));
	msg["chkCounters"] = Json::Value::Int64(chkCounters(save, game->getMod()));
	msg["chkEvents"] = Json::Value::Int64(chkEvents(save));
	msg["chkSoldierStats"] = Json::Value::Int64(chkSoldierStats(save));
	msg["chkSoldierOwners"] = Json::Value::Int64(chkSoldierOwners(game, save));
	const int64_t scores = chkScores(save);
	msg["chkScores"] = Json::Value::Int64(scores);
	if (g_scoresNumber >= 0 && scores == g_scoresSent) msg["scoresNumber"] = g_scoresNumber; // what this month_scores told
}

bool requestResync(Game* game, const std::string& why, bool force)
{
	if (!game || !game->getCoopMod() || !game->getCoopMod()->isSharedReplica()) return false;
	if (!force && g_resyncPending) return false;

	g_resyncPending = true;
	g_lastResyncGameMin = gameMinutes(game->getSavedGame());
	g_streamProgressMs = steadyMs();
	++g_resyncReqN;
	Log(LOG_WARNING) << "[SHARED] requesting a world resync from the host (" << why
		<< (force ? ", forced)" : ")");

	Json::Value req;
	// Separate keeps its own wire namespace (SeparateEcon.h).
	req["state"] = game->getCoopMod()->isSeparateCampaign()
		? "separate_resync_request" : "shared_resync_request";
	if (!g_worldReportId.empty())
		req["reportId"] = g_worldReportId; // coop: the host's report of this desync carries the same id
	CoopNet::sendToHost(req);
	return true;
}

void notifyWorldAdopted()
{
	// A fresh authoritative world just landed: the repair took, so re-arm both the
	// in-flight guard and the "give up" latch. The cooldown stamp stays, so a
	// mismatch that reappears within the window is still treated as unrepairable.
	g_resyncPending = false;
	g_resyncGaveUp = false;
	g_mismatchSinceMs = -1; // the adopted world is compared from scratch
	if (!g_worldReportId.empty())
	{
		// coop: the report of the desync this world repaired
		CoopReport::settlePending(CoopReport::Kind::WorldDesync, true);
		g_worldReportId.clear();
	}
	g_applyHold = false; // the held shared applies drain onto the adopted world
	g_postBattleWorldAwaited = false;
	g_craftStage = Json::Value(Json::nullValue); // an adopted world ends any open staging window
	g_lostCrafts.clear(); // they are about the world this one replaces, and a restream snapshot already has them
	g_goneAlienBases.clear();
	dropMonthScores();
	g_ufoCountsHeld.clear(); // the adopted world has them
	if (g_restreamMarks > 0)
	{
		// This world is a restream snapshot. Results still queued from before its
		// mark are already in it, so they must not apply again. The results after
		// the mark wait in g_heldResults and apply on the next update, to this world.
		{
			std::lock_guard<std::mutex> lk(g_mx);
			g_applyQ.clear();
		}
		if (--g_restreamMarks == 0) g_releaseHeld = true;
	}
}

void setApplyHold(bool on)
{
	g_applyHold = on;
}

void verifyWorldChecksum(Game* game, const Json::Value& msg)
{
	// Both single-world campaigns repair here. Separate's wallets are views of
	// the local player, so its funds and research terms are every player's
	// profile (separateChecksumTerms), never this machine's own wallet.
	if (!game || !game->getSavedGame() || !game->getCoopMod()
		|| !game->getCoopMod()->isSharedReplica()) return;
	if (msg.get("chkWaits", false).asBool()) { endMismatchStreak(); return; } // the host holds its results back
	if (!msg.isMember("chkFunds")) return; // older/non-single-world host
	if (g_craftStage.isObject()) { g_mismatchSinceMs = -1; return; } // this machine's own option-ON staging moves its stores until the screen closes
	// A new Separate client still on its own temporary start world: the host's merged world is on its way, and on a slow link
	// it takes longer than the debounce. Adopting any streamed world clears both flags (LoadGameState), and so does a disconnect.
	if (game->getCoopMod()->separateLocalStartWorld || game->getCoopMod()->separateAwaitingFirstWorld)
	{
		g_mismatchSinceMs = -1;
		return;
	}
	// The same after a battle: the host can be back on its geoscape while its post-battle world is still on its way here. A world
	// that shows no progress for this long failed, and then the check and its repair run again.
	if (g_postBattleWorldAwaited && steadyMs() - g_streamProgressMs < RESYNC_PENDING_TIMEOUT_MS)
	{
		g_mismatchSinceMs = -1;
		return;
	}
	SavedGame* save = game->getSavedGame();
	int64_t hostFunds = msg["chkFunds"].asInt64();
	int hostBases = msg.get("chkBases", -1).asInt();
	int hostResearch = msg.get("chkResearch", -1).asInt();
	// The widened-checksum fields. -1 default => a host that predates this change did not stamp
	// them; since every real aggregate is >= 0, a negative host value can ONLY
	// mean "not sent" and must read as agreement, never a cross-version false
	// positive. Absent-or-equal, folded into the condition below.
	int64_t hostItems = msg.get("chkItems", -1).asInt64();
	int64_t hostSoldiers = msg.get("chkSoldiers", -1).asInt64();
	int64_t hostTransfers = msg.get("chkTransfers", -1).asInt64();
	int64_t hostProductions = msg.get("chkProduction", -1).asInt64();
	int hostSites = msg.get("chkSites", -1).asInt(); // issue #78; -1 = old host
	Json::Value myPlayerFunds, myPlayerResearch;
	int64_t myTotalFunds = 0;
	const bool separate = separateChecksumTerms(save, myPlayerFunds, myPlayerResearch,
		myTotalFunds);
	int64_t myFunds = separate ? myTotalFunds : save->getFunds();
	int myBases = (int)save->getBases()->size();
	int myResearch = (int)save->getDiscoveredResearch().size();
	int mySites = (int)save->getMissionSites()->size();
	int64_t myItems, mySoldiers, myTransfers, myProductions;
	worldAggregates(save, myItems, mySoldiers, myTransfers, myProductions);
	// Separate per-player terms; absent from a host that predates them.
	const Json::Value& hostPlayerFunds = msg["chkPlayerFunds"];
	const Json::Value& hostPlayerResearch = msg["chkPlayerResearch"];
	const bool playersAgree = !separate
		|| ((hostPlayerFunds.isNull() || sameNamedTerms(hostPlayerFunds, myPlayerFunds))
			&& (hostPlayerResearch.isNull()
				|| sameNamedTerms(hostPlayerResearch, myPlayerResearch)));
	// Content terms; absent from a host that predates them (agreement).
	const int64_t myStores = chkStores(save), myProjects = chkProjects(save);
	const int64_t myCounters = chkCounters(save, game->getMod()), myEvents = chkEvents(save);
	const int64_t mySoldierStats = chkSoldierStats(save), myFacilities = chkFacilities(save);
	const int64_t mySoldierOwners = chkSoldierOwners(game, save);
	auto contentAgrees = [&msg](const char* key, int64_t mine)
	{
		return !msg.isMember(key) || msg[key].asInt64() == mine;
	};
	// While the host still builds the first base, this copy has none of its facilities yet: they come with the finished world.
	const bool facilitiesAgree = CoopSharedStart::watchSitePick(game) || contentAgrees("chkFacilities", myFacilities);
	// A replica that still has to roll its month, or whose world is newer than the last month_scores it applied, has no
	// month_scores in common with the host yet.
	const bool scoresAgree = game->getCoopMod()->show_coop_monthly_report || g_scoresNumber < 0
		|| msg.get("scoresNumber", -1).asInt() != g_scoresNumber || contentAgrees("chkScores", chkScores(save));
	const bool contentAgree = contentAgrees("chkStores", myStores)
		&& contentAgrees("chkProjects", myProjects)
		&& contentAgrees("chkCounters", myCounters)
		&& contentAgrees("chkEvents", myEvents)
		&& contentAgrees("chkSoldierStats", mySoldierStats)
		&& contentAgrees("chkSoldierOwners", mySoldierOwners)
		&& facilitiesAgree && scoresAgree;
	if (hostFunds == myFunds && hostBases == myBases && hostResearch == myResearch
		&& playersAgree && contentAgree
		&& (hostItems < 0 || hostItems == myItems)
		&& (hostSoldiers < 0 || hostSoldiers == mySoldiers)
		&& (hostTransfers < 0 || hostTransfers == myTransfers)
		&& (hostProductions < 0 || hostProductions == myProductions)
		&& (hostSites < 0 || hostSites == mySites))
	{
		// Back in agreement: whatever drifted is gone. Re-arm the repair so a later,
		// unrelated drift gets its own auto-resync instead of the give-up popup.
		if (g_mismatchLogged)
		{
			Log(LOG_INFO) << "[SHARED] world checksum back in agreement with the host";
			g_mismatchLogged = false;
		}
		g_mismatchSinceMs = -1;
		g_resyncGaveUp = false;
		g_lastResyncGameMin = -1;
		if (!g_worldReportId.empty())
		{
			// coop: the games match again: the open desync's report says so
			CoopReport::settlePending(CoopReport::Kind::WorldDesync, true);
			g_worldReportId.clear();
		}
		return;
	}

	++g_mismatchN;

	// DEBOUNCE. A single mismatching heartbeat does NOT mean the world diverged:
	// the checksum and the shared_apply that moves it are separate packets, so any
	// in-flight mutation shows up here as a brief skew that closes by itself a
	// frame or two later. Only a mismatch that SURVIVES is worth a multi-megabyte
	// world restream (which also replaces the replica's whole state stack). With about
	// ten heartbeats per second a real desync still shows in a few seconds.
	const int64_t nowMs = steadyMs();
	if (g_mismatchSinceMs < 0) g_mismatchSinceMs = nowMs;
	// On a line that stalls, the result which ends the mismatch waits behind the same lost packets as the next heartbeat.
	// The silence says nothing about the two worlds, so most of it does not count.
	else if (nowMs - g_mismatchHeardMs > HEARTBEAT_GAP_MS) g_mismatchSinceMs += nowMs - g_mismatchHeardMs - HEARTBEAT_GAP_MS;
	g_mismatchHeardMs = nowMs;
	if (nowMs - g_mismatchSinceMs < RESYNC_DEBOUNCE_MS) return;

	if (!g_mismatchLogged)
	{
		// once per episode - see g_mismatchLogged
		g_mismatchLogged = true;
		Log(LOG_WARNING) << "[SHARED] world checksum mismatch (persisted "
			<< RESYNC_DEBOUNCE_MS << "ms): "
			<< "funds host=" << hostFunds << " replica=" << myFunds
			<< ", bases host=" << hostBases << " replica=" << myBases
			<< ", research host=" << hostResearch << " replica=" << myResearch
			<< ", items host=" << hostItems << " replica=" << myItems
			<< ", soldiers host=" << hostSoldiers << " replica=" << mySoldiers
			<< ", transfers host=" << hostTransfers << " replica=" << myTransfers
			<< ", production host=" << hostProductions << " replica=" << myProductions
			<< ", sites host=" << hostSites << " replica=" << mySites
			<< ", content (stores/projects/counters/events/soldier stats/facilities/scores/soldier owners) agree="
			<< contentAgrees("chkStores", myStores) << contentAgrees("chkProjects", myProjects)
			<< contentAgrees("chkCounters", myCounters) << contentAgrees("chkEvents", myEvents)
			<< contentAgrees("chkSoldierStats", mySoldierStats) << facilitiesAgree << scoresAgree
			<< contentAgrees("chkSoldierOwners", mySoldierOwners);
		if (separate)
			Log(LOG_WARNING) << "[SHARED] Separate player terms: wallets host="
				<< namedTermsText(hostPlayerFunds) << " replica=" << namedTermsText(myPlayerFunds)
				<< ", research host=" << namedTermsText(hostPlayerResearch)
				<< " replica=" << namedTermsText(myPlayerResearch);
	}

	const int64_t now = gameMinutes(save);
	const bool cooling = (g_lastResyncGameMin >= 0 && now >= 0
		&& now - g_lastResyncGameMin < RESYNC_COOLDOWN_MINUTES);

	// coop: both machines' checksum terms, for this machine's report of the desync
	auto reportSums = [&]()
	{
		Json::Value sums(Json::objectValue);
		Json::Value host(Json::objectValue);
		for (const std::string& k : msg.getMemberNames())
			if (k.compare(0, 3, "chk") == 0)
				host[k] = msg[k];
		Json::Value mine(Json::objectValue);
		attachWorldChecksum(game, mine);
		sums["host"] = host;
		sums["replica"] = mine;
		return sums;
	};

	if (g_resyncPending)
	{
		// A restream is already on the wire: every heartbeat until it lands still
		// mismatches, and re-asking would make the host drop the request ("streamer
		// busy") or serialize the whole world twice. Wait for the adoption. The wait
		// is REAL time since the last sign of the stream (the request, its mark or a
		// chunk): at the fastest speed many game hours pass while a large world
		// streams, so a game-time guard expired mid-stream. A request that shows no
		// progress for RESYNC_PENDING_TIMEOUT_MS was dropped or died: ask again. That
		// repair never landed, so it does not count toward giving up below.
		if (nowMs - g_streamProgressMs < RESYNC_PENDING_TIMEOUT_MS) return;
		Log(LOG_WARNING) << "[SHARED] no world stream within "
			<< RESYNC_PENDING_TIMEOUT_MS << "ms of the resync request; asking again";
		g_resyncPending = false;
		requestResync(game, "previous resync request got no stream");
		return;
	}

	if (cooling)
	{
		// A resync DID land and we are diverging again inside the cooldown: the
		// auto-repair does not stick, so something is drifting faster than a
		// restream can heal it. Stop looping on multi-megabyte world streams and
		// hand it to the player.
		if (!g_resyncGaveUp)
		{
			g_resyncGaveUp = true;
			Log(LOG_ERROR) << "[SHARED] world desync persisted through an auto-resync"
				<< " (within " << RESYNC_COOLDOWN_MINUTES << " game minutes);"
				<< " automatic repair disabled - advise the host to save and reload";
			// coop: a report of the desync that did not stay repaired. Its window (Ask every time) says what to do;
			// otherwise the older popup does, beside the corner notice.
			const bool windowShown = reportWorldDesync(game, reportSums(), "client", CoopReport::newReportId(), 0)
				&& CoopReport::mode() == CoopReport::MODE_ASK;
			if (!windowShown)
				showFail(game, "Desync repair failed. Ask the host to save and reload the campaign.");
		}
		return;
	}

	// coop: the first request of a desync writes this machine's report, pending until the host's world is adopted
	if (g_worldReportId.empty())
	{
		const std::string id = CoopReport::newReportId();
		if (reportWorldDesync(game, reportSums(), "client", id, -1))
			g_worldReportId = id;
	}
	requestResync(game, "world checksum mismatch");
}

void hostWorldExtras(Game* game)
{
	SavedGame* save = game ? game->getSavedGame() : nullptr;
	if (!save || !sharedHost(game)) return;
	static const SavedGame* lastSave = nullptr;
	static int64_t lastEvents = -1, lastCounters = -1;
	const int64_t events = chkEvents(save);
	const int64_t counters = chkCounters(save, game->getMod());
	if (save == lastSave && events == lastEvents && counters == lastCounters) return;
	lastSave = save;
	lastEvents = events;
	lastCounters = counters;

	Json::Value list(Json::arrayValue);
	for (const GeoscapeEvent* ge : save->getGeoscapeEvents())
	{
		if (ge->isOver()) continue;
		Json::Value e;
		e["name"] = ge->getRules().getName();
		e["owner"] = ge->getOwnerPlayerName();
		e["reward"] = ge->getRewardPlayerName();
		e["countdown"] = Json::Value::UInt64(ge->getSpawnCountdown());
		e["shared"] = ge->isCoopShared();
		list.append(e);
	}
	Json::Value values(Json::objectValue);
	const auto& ids = save->getAllIds();
	for (const auto& name : customCounterNames(game->getMod()))
	{
		auto it = ids.find(name);
		if (it != ids.end()) values[name] = it->second;
	}
	Json::Value p;
	p["events"] = list;
	p["counters"] = values;
	submitLocalCmd(game, "world_extras", -1, p);
}

namespace {
// world_extras payload: { events: [ {name, owner, reward, countdown, shared} ],
// counters: { name: value } }. The host's whole set; the replica replaces its own.
void worldExtrasApply(Game* game, Json::Value& payload, Base* /*base*/, int /*seat*/)
{
	if (connectionTCP::getHost()) return;
	SavedGame* save = game->getSavedGame();
	Mod* mod = game->getMod();
	if (!save || !mod) return;
	auto& events = save->getGeoscapeEvents();
	for (GeoscapeEvent* ge : events) delete ge;
	events.clear();
	for (const auto& e : payload["events"])
	{
		const RuleEvent* rule = mod->getEvent(e.get("name", "").asString(), false);
		if (!rule) continue;
		GeoscapeEvent* ge = new GeoscapeEvent(*rule);
		ge->setOwnerPlayerName(e.get("owner", "").asString());
		ge->setRewardPlayerName(e.get("reward", "").asString());
		ge->setSpawnCountdown((size_t)e.get("countdown", 30).asUInt64());
		ge->setCoopShared(e.get("shared", false).asBool());
		events.push_back(ge);
	}
	std::map<std::string, int> ids = save->getAllIds();
	const Json::Value& counters = payload["counters"];
	for (const auto& name : customCounterNames(mod))
	{
		if (counters.isMember(name)) ids[name] = counters[name].asInt();
		else ids.erase(name);
	}
	save->setAllIds(ids);
}

void takeFactionScores(SavedGame* save, const Json::Value& factions)
{
	if (factions.empty()) return;
	save->getSeparateCampaign().ensureFactionScores(save->economyPlayers(), save->getResearchScores().size());
	for (const std::string& name : factions.getMemberNames())
		if (SeparateEcon::CampaignData::PlayerState* player = save->getSeparateCampaign().getPlayer(name))
			if (!player->factionScores.empty()) player->factionScores.back() = factions[name].asInt();
}

// month_scores payload: { month (monthsPassed), number, research, regions: { type: [xcom, alien] },
// countries: { type: [xcom, alien] }, factions: { player: points } }. The host's values of the running month, only
// those that changed; a missing one stays as it is.
void takeMonthScores(SavedGame* save, const Json::Value& scores)
{
	auto take = [](std::vector<int>& months, const Json::Value& value)
	{
		if (!months.empty() && value.isInt()) months.back() = value.asInt();
	};
	take(save->getResearchScores(), scores["research"]);
	const Json::Value& regions = scores["regions"];
	for (Region* region : *save->getRegions())
		if (regions.isMember(region->getRules()->getType()))
		{
			const Json::Value& points = regions[region->getRules()->getType()];
			take(region->getActivityXcom(), points[0]);
			take(region->getActivityAlien(), points[1]);
		}
	const Json::Value& countries = scores["countries"];
	for (Country* country : *save->getCountries())
		if (countries.isMember(country->getRules()->getType()))
		{
			const Json::Value& points = countries[country->getRules()->getType()];
			take(country->getActivityXcom(), points[0]);
			take(country->getActivityAlien(), points[1]);
		}
	takeFactionScores(save, scores["factions"]);
	g_scoresNumber = scores.get("number", -1).asInt();
}

void monthScoresApply(Game* game, Json::Value& payload, Base* /*base*/, int /*seat*/)
{
	if (connectionTCP::getHost()) return;
	SavedGame* save = game->getSavedGame();
	if (!save) return;
	const connectionTCP* coop = game->getCoopMod();
	// The host's month end brings the final points of the month, so points of an older month are out of date. It writes
	// the activity at once, but the research and faction scores get their new month only when this machine rolls its own.
	const bool rollWaits = coop->show_coop_monthly_report;
	const int month = payload.get("month", -1).asInt();
	const int newest = rollWaits ? coop->monthlyReportMonthsPassed : save->getMonthsPassed();
	if (month < newest)
	{
		// Only a player's own faction points are not part of the month end.
		if (rollWaits && month == newest - 1) takeFactionScores(save, payload["factions"]);
		return;
	}
	if (!rollWaits)
	{
		takeMonthScores(save, payload);
		return;
	}
	for (const std::string& key : payload.getMemberNames())
	{
		if (!payload[key].isObject()) g_scoresHeld[key] = payload[key];
		else for (const std::string& name : payload[key].getMemberNames()) g_scoresHeld[key][name] = payload[key][name];
	}
}

std::map<std::string, int> itemCounts(const ItemContainer* items)
{
	std::map<std::string, int> out;
	for (const auto& item : *items->getContents())
		if (item.second != 0) out[item.first->getType()] = item.second;
	return out;
}

// Appends {<keys>, item, delta} for every type whose count changed.
void appendItemDeltas(Json::Value& out, const std::map<std::string, int>& before,
	const std::map<std::string, int>& after, const Json::Value& keys)
{
	std::set<std::string> types;
	for (const auto& item : before) types.insert(item.first);
	for (const auto& item : after) types.insert(item.first);
	for (const auto& type : types)
	{
		auto b = before.find(type), a = after.find(type);
		const int delta = (a == after.end() ? 0 : a->second) - (b == before.end() ? 0 : b->second);
		if (delta == 0) continue;
		Json::Value d = keys;
		d["item"] = type;
		d["delta"] = delta;
		out.append(d);
	}
}

Craft* newRewardCraft(Game* game, Base* base, const Json::Value& c)
{
	const RuleCraft* rule = game->getMod()->getCraft(c.get("type", "").asString(), false);
	if (!rule) return nullptr;
	Craft* craft = new Craft(rule, base, c.get("id", 0).asInt());
	craft->initFixedWeapons(game->getMod());
	craft->setStatus(c.get("status", "STR_READY").asString());
	return craft;
}

Json::Value rewardCraft(Craft* craft)
{
	Json::Value c;
	c["type"] = craft->getRules()->getType();
	c["id"] = craft->getId();
	c["status"] = craft->getStatus();
	return c;
}
} // namespace

void hostMonthScores(Game* game)
{
	SavedGame* save = game ? game->getSavedGame() : nullptr;
	if (!save || !sharedHost(game)) return;
	static const SavedGame* lastSave = nullptr;
	static int lastMonth = -1;
	static std::vector<int> last;
	std::vector<int> now;
	auto add = [&now](const std::vector<int>& months) { now.push_back(months.empty() ? 0 : months.back()); };
	add(save->getResearchScores());
	for (Region* region : *save->getRegions()) { add(region->getActivityXcom()); add(region->getActivityAlien()); }
	for (Country* country : *save->getCountries()) { add(country->getActivityXcom()); add(country->getActivityAlien()); }
	const bool separate = save->isSeparateCoopCampaign();
	if (separate)
		for (const auto& player : save->getSeparateCampaign().getPlayers()) add(player.second.factionScores);
	const int month = save->getMonthsPassed();
	const bool all = save != lastSave || month != lastMonth || now.size() != last.size();
	if (!all && now == last) return;

	Json::Value p(Json::objectValue);
	size_t i = 0; // walks the values in the order above
	auto changed = [&](size_t count)
	{
		bool differs = all;
		for (size_t n = 0; n < count && !differs; ++n) differs = now[i + n] != last[i + n];
		i += count;
		return differs;
	};
	auto points = [&]()
	{
		Json::Value pair(Json::arrayValue);
		pair.append(now[i - 2]);
		pair.append(now[i - 1]);
		return pair;
	};
	if (changed(1)) p["research"] = now[0];
	for (Region* region : *save->getRegions())
		if (changed(2)) p["regions"][region->getRules()->getType()] = points();
	for (Country* country : *save->getCountries())
		if (changed(2)) p["countries"][country->getRules()->getType()] = points();
	if (separate)
		for (const auto& player : save->getSeparateCampaign().getPlayers())
			if (changed(1)) p["factions"][player.first] = now[i - 1];
	p["month"] = month;
	p["number"] = ++g_scoresNumber;
	g_scoresSent = chkScores(save);
	lastSave = save;
	lastMonth = month;
	last = now;
	submitLocalCmd(game, "month_scores", -1, p);
}

void applyHeldMonthScores(Game* game)
{
	if (!game || !game->getSavedGame() || !game->getCoopMod()->isSharedReplica()) return;
	g_scoresNumber = -1; // the month's end brought its own values
	const Json::Value held = g_scoresHeld;
	g_scoresHeld = Json::Value();
	if (!held.isNull()) takeMonthScores(game->getSavedGame(), held);
}

EventRewardSnapshot snapshotEventRewards(Game* game, Base* hq)
{
	EventRewardSnapshot s;
	SavedGame* save = game ? game->getSavedGame() : nullptr;
	if (!save || !hq || !game->getCoopMod() || !game->getCoopMod()->isSeparateCampaign()
		|| !game->getCoopMod()->getServerOwner())
		return s;
	s.active = true;
	for (Base* base : *save->getBases())
	{
		s.stores.push_back(itemCounts(base->getStorageItems()));
		std::vector<std::map<std::string, int> > crafts;
		for (Craft* craft : *base->getCrafts())
			crafts.push_back(itemCounts(craft->getItems()));
		s.craftItems.push_back(crafts);
	}
	s.hqTransfers = hq->getTransfers()->size();
	s.hqCrafts = hq->getCrafts()->size();
	return s;
}

std::string describeEventRewards(Game* game, Base* hq, const EventRewardSnapshot& before)
{
	SavedGame* save = game ? game->getSavedGame() : nullptr;
	if (!before.active || !save || !hq) return std::string();
	const auto& bases = *save->getBases();
	// eventLogic adds no base; a base list that changed is left to the checksum.
	if (bases.size() != before.stores.size()) return std::string();
	int hqIdx = -1;
	Json::Value stores(Json::arrayValue), craftItems(Json::arrayValue);
	for (size_t i = 0; i < bases.size(); ++i)
	{
		if (bases[i] == hq) hqIdx = (int)i;
		Json::Value keys;
		keys["baseIdx"] = (int)i;
		appendItemDeltas(stores, before.stores[i], itemCounts(bases[i]->getStorageItems()), keys);
		const auto& crafts = *bases[i]->getCrafts();
		for (size_t j = 0; j < before.craftItems[i].size() && j < crafts.size(); ++j)
		{
			Json::Value craftKeys = keys;
			craftKeys["craftId"] = crafts[j]->getId();
			craftKeys["craftType"] = crafts[j]->getRules()->getType();
			appendItemDeltas(craftItems, before.craftItems[i][j], itemCounts(crafts[j]->getItems()),
				craftKeys);
		}
	}
	if (hqIdx < 0) return std::string();
	Json::Value transfers(Json::arrayValue), crafts(Json::arrayValue), ids(Json::objectValue);
	const auto& hqTransfers = *hq->getTransfers();
	for (size_t i = before.hqTransfers; i < hqTransfers.size(); ++i)
	{
		Transfer* t = hqTransfers[i];
		Json::Value d;
		d["type"] = (int)t->getType();
		d["hours"] = t->getHours();
		d["owner"] = t->getOwnerPlayerName();
		d["qty"] = t->getQuantity();
		// By type: a Transfer leaves the members of the other kinds unset.
		if (t->getType() == TRANSFER_ITEM && t->getItems())
			d["item"] = t->getItems()->getType();
		if (t->getType() == TRANSFER_CRAFT && t->getCraft())
		{
			d["craft"] = rewardCraft(t->getCraft());
			ids[t->getCraft()->getRules()->getType()] = 0;
		}
		if (t->getType() == TRANSFER_SOLDIER && t->getSoldier())
			d["soldier"] = serializeSoldier(game, t->getSoldier());
		transfers.append(d);
	}
	const auto& hqCrafts = *hq->getCrafts();
	for (size_t i = before.hqCrafts; i < hqCrafts.size(); ++i)
	{
		crafts.append(rewardCraft(hqCrafts[i]));
		ids[hqCrafts[i]->getRules()->getType()] = 0;
	}
	// The host minted the new crafts' ids; the replica's id counters follow.
	const auto& allIds = save->getAllIds();
	for (const std::string& type : ids.getMemberNames())
	{
		auto it = allIds.find(type);
		if (it != allIds.end()) ids[type] = it->second;
		else ids.removeMember(type);
	}
	if (stores.empty() && craftItems.empty() && transfers.empty() && crafts.empty())
		return std::string();
	Json::Value r;
	r["baseIdx"] = hqIdx;
	r["stores"] = stores;
	r["craftItems"] = craftItems;
	r["transfers"] = transfers;
	r["crafts"] = crafts;
	r["ids"] = ids;
	r["hour"] = g_transferHour; // what the new transfers' hours count from
	return r.toStyledString();
}

void applyEventRewards(Game* game, const Json::Value& r)
{
	SavedGame* save = game ? game->getSavedGame() : nullptr;
	Mod* mod = game ? game->getMod() : nullptr;
	if (!save || !mod || !r.isObject() || connectionTCP::getHost()) return;
	for (const auto& d : r["stores"])
	{
		Base* base = resolveBase(game, d.get("baseIdx", -1).asInt());
		const RuleItem* item = mod->getItem(d.get("item", "").asString(), false);
		const int delta = d.get("delta", 0).asInt();
		if (!base || !item) continue;
		if (delta > 0) base->getStorageItems()->addItem(item, delta);
		else base->getStorageItems()->removeItem(item, -delta);
	}
	for (const auto& d : r["craftItems"])
	{
		Base* base = resolveBase(game, d.get("baseIdx", -1).asInt());
		Craft* craft = base ? findCraft(base, d.get("craftId", -1).asInt(),
			d.get("craftType", "").asString()) : nullptr;
		const RuleItem* item = mod->getItem(d.get("item", "").asString(), false);
		const int delta = d.get("delta", 0).asInt();
		if (!craft || !item) continue;
		if (delta > 0) craft->getItems()->addItem(item, delta);
		else craft->getItems()->removeItem(item, -delta);
	}
	Base* hq = resolveBase(game, r.get("baseIdx", -1).asInt());
	if (!hq) return;
	const Json::Value& ids = r["ids"];
	if (ids.isObject() && !ids.empty())
	{
		std::map<std::string, int> all = save->getAllIds();
		for (const std::string& type : ids.getMemberNames()) all[type] = ids[type].asInt();
		save->setAllIds(all);
	}
	for (const auto& c : r["crafts"])
		if (Craft* craft = newRewardCraft(game, hq, c))
			hq->getCrafts()->push_back(craft);
	setArrivalHours(save, clockHour(save));
	for (const auto& d : r["transfers"])
	{
		Transfer* t = new Transfer(d.get("hours", 1).asInt());
		t->setOwnerPlayerName(d.get("owner", "").asString());
		const int qty = d.get("qty", 1).asInt();
		bool made = true;
		switch (d.get("type", -1).asInt())
		{
		case TRANSFER_ITEM:
			if (const RuleItem* item = mod->getItem(d.get("item", "").asString(), false))
				t->setItems(item, qty);
			else made = false;
			break;
		case TRANSFER_SCIENTIST: t->setScientists(qty); break;
		case TRANSFER_ENGINEER: t->setEngineers(qty); break;
		case TRANSFER_CRAFT:
			if (Craft* craft = newRewardCraft(game, hq, d["craft"])) t->setCraft(craft);
			else made = false;
			break;
		case TRANSFER_SOLDIER:
			if (Soldier* s = deserializeSoldier(game, d.get("soldier", "").asString()))
				t->setSoldier(s);
			else made = false;
			break;
		default: made = false;
		}
		if (made) hq->getTransfers()->push_back(t);
		else delete t;
	}
	setArrivalHours(save, r.get("hour", clockHour(save)).asInt());
}

void noteWorldStreamProgress()
{
	// A chunk of a world stream arrived. A large world takes many seconds to
	// stream; the in-flight resync guard and the result hold live while chunks
	// keep coming.
	if (g_resyncPending || g_restreamMarks > 0 || g_postBattleWorldAwaited) g_streamProgressMs = steadyMs();
}

void awaitPostBattleWorld()
{
	g_postBattleWorldAwaited = true;
	g_streamProgressMs = steadyMs();
}

void sendRestreamMark(Game* game, int seat)
{
	if (!game || !game->getCoopMod()) return;
	Json::Value mark;
	// Separate keeps its own wire namespace (SeparateEcon.h).
	mark["state"] = game->getCoopMod()->isSeparateCampaign()
		? "separate_restream_mark" : "shared_restream_mark";
	if (seat > 0)
		CoopNet::sendTo(seat, mark);
	else
		CoopNet::sendAll(mark);
}

void beginRestreamHold()
{
	// Anything still held was sent before this newer snapshot, so it is in it.
	const size_t inSnapshot = g_heldResults.size();
	g_heldResults.clear();
	g_releaseHeld = false;
	++g_restreamMarks;
	g_streamProgressMs = steadyMs();
	Log(LOG_INFO) << "[SHARED] restream mark: host results wait for the adopted world ("
		<< inSnapshot << " earlier held result(s) are in this snapshot)";
}

bool holdResultDuringRestream(const std::string& state, const Json::Value& obj)
{
	if (g_restreamMarks <= 0 && !g_releaseHeld) return false;
	// The host's world results: every command result (production, research,
	// research_effects, world_extras, ...) rides shared_apply / separate_apply; the
	// Separate event and mission-research results change the world on receipt.
	if (state != "shared_apply" && state != "separate_apply"
		&& state != "separate_geoscape_event" && state != "separate_mission_research")
		return false;
	g_heldResults.emplace_back(state, obj);
	return true;
}

void releaseHeldResults(Game* game)
{
	bool timedOut = false;
	if (g_restreamMarks > 0 && !g_releaseHeld
		&& steadyMs() - g_streamProgressMs >= RESYNC_PENDING_TIMEOUT_MS)
	{
		// The marked world never landed (a failed load or a lost stream). Do not sit
		// on the results forever: apply them to the world this replica has, and let
		// the checksum repair whatever that leaves.
		Log(LOG_WARNING) << "[SHARED] restream not adopted within "
			<< RESYNC_PENDING_TIMEOUT_MS << "ms; applying " << g_heldResults.size()
			<< " held result(s) to the current world";
		g_restreamMarks = 0;
		g_releaseHeld = true;
		timedOut = true;
	}
	if (!g_releaseHeld) return;
	g_releaseHeld = false;
	std::deque<std::pair<std::string, Json::Value>> held;
	held.swap(g_heldResults);
	if (held.empty() || !game || !game->getCoopMod()) return;
	if (!timedOut)
		Log(LOG_INFO) << "[SHARED] restream adopted: applying " << held.size()
			<< " result(s) held during the restream";
	for (auto& result : held)
	{
		game->getCoopMod()->onTCPMessage(result.first, result.second);
		// An event result changes the world on receipt, while an apply waits in
		// g_applyQ. Drain after each one so the held results apply in arrival
		// order: an apply carries absolute funds, so a day_tick applied after a
		// later event would undo that event's funds.
		for (;;)
		{
			Json::Value ap;
			{
				std::lock_guard<std::mutex> lk(g_mx);
				if (g_applyQ.empty()) break;
				ap = std::move(g_applyQ.front());
				g_applyQ.pop_front();
			}
			processApply(game, ap);
		}
	}
}

void resetRestreamHold()
{
	g_restreamMarks = 0;
	g_releaseHeld = false;
	g_heldResults.clear();
	g_postBattleWorldAwaited = false;
}

ResyncStats resyncStats()
{
	ResyncStats s;
	s.mismatches = g_mismatchN.load();
	s.requests = g_resyncReqN.load();
	s.pending = g_resyncPending;
	s.gaveUp = g_resyncGaveUp;
	s.lastGameMin = g_lastResyncGameMin;
	s.heldResults = (int)g_heldResults.size();
	return s;
}

void resetResyncStats()
{
	g_mismatchN = 0;
	g_resyncReqN = 0;
	g_resyncPending = false;
	g_resyncGaveUp = false;
	g_mismatchLogged = false;
	g_mismatchSinceMs = -1;
	g_lastResyncGameMin = -1;
	g_worldReportId.clear(); // a still-pending report is raised once its campaign is over (CoopReport)
}

// ===== battle hash buckets =====
// DEFINITIONS ONLY: the FNV mixer, the tile-inclusion test and the saveBlob
// node-tree walk + FOW bin-tiles masking. No ring, compare, side-gate,
// promotion-table or boundary-persistence machinery: there is no host-side
// ring to compare against (the host never compares).

namespace
{

const std::uint64_t FNV_OFFSET = 1469598103934665603ULL;
const std::uint64_t FNV_PRIME = 1099511628211ULL;

inline std::uint64_t mix(std::uint64_t h, std::int64_t v)
{
	return (h ^ (std::uint64_t)v) * FNV_PRIME;
}

std::uint64_t fnv1a(const std::string& s)
{
	std::uint64_t h = FNV_OFFSET;
	for (char c : s)
	{
		h ^= (std::uint64_t)(unsigned char)c;
		h *= FNV_PRIME;
	}
	return h;
}

// As in older versions' unitLiveness(): STANDING/WALKING/FLYING/... are
// animation phases the two machines are never on the same frame of - what
// must agree is on-feet / dead / unconscious / ignored.
int unitLiveness(const BattleUnit* unit)
{
	switch (unit->getStatus())
	{
	case STATUS_DEAD:        return 1;
	case STATUS_UNCONSCIOUS: return 2;
	case STATUS_IGNORE_ME:   return 3;
	default:                 return 0;
	}
}

// the `synced` bucket's script-tag form - the raw
// script-value vector with trailing zeros stripped, exactly as the delta's
// `tags` ships it (CoopDelta's stripTags), mixed as size then values.
std::uint64_t mixSyncedTags(std::uint64_t h, std::vector<int> tags)
{
	while (!tags.empty() && tags.back() == 0)
		tags.pop_back();
	h = mix(h, (std::int64_t)tags.size());
	for (int v : tags)
		h = mix(h, v);
	return h;
}

} // namespace

const char* battleHashBucketName(int i)
{
	static const char* const kNames[BATTLE_HASH_BUCKETS] =
	{
		"terrain", "fire", "smoke", "items", "unitsCore", "unitsStats", "itemIdCtr",
		"synced", "sight",
	};
	return (i >= 0 && i < BATTLE_HASH_BUCKETS) ? kNames[i] : "?";
}

std::uint64_t battleHashBucketValue(const BattleHashSet& h, int i)
{
	switch (i)
	{
	case 0: return h.terrain;
	case 1: return h.fire;
	case 2: return h.smoke;
	case 3: return h.items;
	case 4: return h.unitsCore;
	case 5: return h.unitsStats;
	case 6: return h.itemIdCtr;
	case 7: return h.synced;
	case 8: return h.sight;
	default: return 0;
	}
}

bool computeBattleHashes(SavedBattleGame* battle, BattleHashSet& out)
{
	out.terrain = out.fire = out.smoke = out.items = 0;
	out.unitsCore = out.unitsStats = out.itemIdCtr = 0;
	out.synced = 0;
	out.sight = 0;
	if (!battle)
		return false;

	// `synced` = every delta
	// field no other bucket covers (33 rows), in the same sweep. Per entity an
	// FNV that first mixes a kind tag (1 unit, 2 tile, 3 node, 4 item,
	// 5 battle) and the id/index, then the fields in a fixed order,
	// summed like every other bucket (order-free). FIELD-PARITY:
	// connectionTCP.cpp's CoopDelta captureUnit/captureTile/captureItem/
	// captureBattle read exactly these getters - a field added there joins a
	// legacy bucket or this one in the same commit.

	// --- tiles: terrain, fire, smoke ---------------------------------------
	// A VOID tile (no map-data part AND no explosive accumulator) contributes
	// nothing - the skip is a pure function of the tile's own state, so a
	// tile that went void on one machine only is skipped there and mixed
	// here, and the sums differ (the detection we want).
	const int tileCount = battle->getMapSizeXYZ();
	for (int i = 0; i < tileCount; ++i)
	{
		Tile* tile = battle->getTile(i);
		if (!tile)
			continue;

		bool hasPart = false;
		for (int part = 0; part < O_MAX && !hasPart; ++part)
			hasPart = tile->getMapData((TilePart)part) != nullptr;
		if (hasPart || tile->getExplosive() != 0)
		{
			std::uint64_t h = FNV_OFFSET;
			h = mix(h, i);
			for (int part = 0; part < O_MAX; ++part)
			{
				int mapDataID = -1, mapDataSetID = -1;
				tile->getMapData(&mapDataID, &mapDataSetID, (TilePart)part);
				h = mix(h, mapDataID);
				h = mix(h, mapDataSetID);
			}
			h = mix(h, tile->getExplosive());
			h = mix(h, tile->getExplosiveType());
			out.terrain += h;
		}

		const int f = tile->getFire();
		if (f > 0)
		{
			std::uint64_t h = FNV_OFFSET;
			h = mix(h, i);
			h = mix(h, f);
			out.fire += h;
		}
		const int sm = tile->getSmoke();
		if (sm > 0)
		{
			std::uint64_t h = FNV_OFFSET;
			h = mix(h, i);
			h = mix(h, sm);
			out.smoke += h;
		}

		// synced: doorBits, captureTile's formula; tiles with
		// every UFO-door part closed contribute nothing.
		const int doorBits = (tile->isUfoDoorOpen(O_WESTWALL) ? 1 : 0)
			| (tile->isUfoDoorOpen(O_NORTHWALL) ? 2 : 0)
			| (tile->isUfoDoorOpen(O_FLOOR) ? 4 : 0);
		if (doorBits != 0)
		{
			std::uint64_t y = FNV_OFFSET;
			y = mix(y, 2);
			y = mix(y, i);
			y = mix(y, doorBits);
			out.synced += y;
		}
	}

	// The unit-side special-weapon link
	// (BattleUnit::_specWeapon, written by addLoadedSpecialWeapon /
	// coopDetachSpecialWeapon on the client) has no slot enumerator, so each
	// unit's link is read as the _items entries x with
	// unit->getSpecialWeapon(x's rules) == x - asked once per DISTINCT item rule
	// (getSpecialWeapon(rules) returns the first slot holding that rule, the
	// only one the per-item test can match). Collected by the items sweep below.
	std::set<const RuleItem*> specRules;
	std::set<const BattleItem*> liveItems;

	// --- items: the strict census -------------------------------------------
	// Includes ammoQty and fuse (getFuseTimer()). Ground-strip
	// x/y is a pure client-local Inventory::arrangeGround() display recompute
	// (never replicated) - only INV_SLOT items carry a meaningful x/y,
	// exactly the guard vanilla's own BattleItem::save() already applies.
	for (BattleItem* item : *battle->getItems())
	{
		if (!item)
			continue;
		liveItems.insert(item);
		if (item->getRules())
			specRules.insert(item->getRules());
		std::uint64_t h = FNV_OFFSET;
		h = mix(h, item->getId());
		h ^= fnv1a(item->getRules() ? item->getRules()->getType() : std::string("?"));
		h *= FNV_PRIME;
		h = mix(h, item->getOwner() ? item->getOwner()->getId() : -1);
		const RuleInventory* slot = item->getSlot();
		h ^= fnv1a(slot ? slot->getId() : std::string("-"));
		h *= FNV_PRIME;
		if (slot && slot->getType() == INV_SLOT) // ground/hand carry no x/y
		{
			h = mix(h, item->getSlotX());
			h = mix(h, item->getSlotY());
		}
		const Tile* t = item->getTile();
		h = mix(h, t ? t->getPosition().x : -1);
		h = mix(h, t ? t->getPosition().y : -1);
		h = mix(h, t ? t->getPosition().z : -1);
		h = mix(h, item->getFuseTimer());
		h = mix(h, item->getAmmoQuantity()); // ammoQty
		out.items += h;

		// synced: captureItem's getters.
		std::uint64_t y = FNV_OFFSET;
		y = mix(y, 4);
		y = mix(y, item->getId());
		y = mix(y, item->getPreviousOwner() ? item->getPreviousOwner()->getId() : -1);
		y = mix(y, item->getUnit() ? item->getUnit()->getId() : -1);
		for (int k = 0; k < RuleItem::AmmoSlotMax; ++k)
		{
			const BattleItem* a = item->getAmmoForSlot(k);
			y = mix(y, a ? a->getId() : -1); // self = the item's own id
		}
		y = mix(y, item->isFuseEnabled() ? 1 : 0);
		y = mix(y, item->getPainKillerQuantity());
		y = mix(y, item->getHealQuantity());
		y = mix(y, item->getStimulantQuantity());
		y = mix(y, item->getTurnFlag() ? 1 : 0);
		y = mix(y, item->getXCOMProperty() ? 1 : 0);
		y = mixSyncedTags(y, item->coopScriptValuesRaw());
		out.synced += y;
	}

	// --- units: core identity/liveness/position, then unitsStats ------------
	// unitsStats is the RE-MERGED single bucket (legacy unitsCombat/
	// unitsRegen fold back in) - tu, energy, health, stun, morale, mana,
	// fire, kneeling, mcId, wounds, motionPoints.
	for (BattleUnit* unit : *battle->getUnits())
	{
		if (!unit)
			continue;
		const Position p = unit->getPosition();

		std::uint64_t c = FNV_OFFSET;
		c = mix(c, unit->getId());
		c = mix(c, (int)unit->getFaction());
		c = mix(c, unitLiveness(unit));
		c = mix(c, p.x);
		c = mix(c, p.y);
		c = mix(c, p.z);
		out.unitsCore += c;

		std::uint64_t s = FNV_OFFSET;
		s = mix(s, unit->getId());
		s = mix(s, unit->getTimeUnits());
		s = mix(s, unit->getEnergy());
		s = mix(s, unit->getHealth());
		s = mix(s, unit->getStunlevel());
		s = mix(s, unit->getMorale());
		s = mix(s, unit->getMana());
		s = mix(s, unit->getFire());
		s = mix(s, unit->isKneeled() ? 1 : 0);
		s = mix(s, unit->getMindControllerId());
		for (int part = 0; part < BODYPART_MAX; ++part)
			s = mix(s, unit->getFatalWound((UnitBodyPart)part));
		s = mix(s, unit->getMotionPoints());
		out.unitsStats += s;

		// synced: captureUnit's getters;
		// `status` raw, unitsCore keeps liveness.
		std::uint64_t y = FNV_OFFSET;
		y = mix(y, 1);
		y = mix(y, unit->getId());
		y = mix(y, unit->getTile() != nullptr ? 1 : 0);
		y = mix(y, unit->getDirection());
		y = mix(y, unit->getTurretDirection());
		y = mix(y, (int)unit->getStatus());
		y = mix(y, unit->isFloating() ? 1 : 0);
		for (int side = 0; side < (int)SIDE_MAX; ++side)
			y = mix(y, unit->getArmor((UnitSide)side));
		y = mix(y, unit->wantsToSurrender() ? 1 : 0);
		y = mix(y, unit->isSurrendering() ? 1 : 0);
		y = mix(y, unit->coopGetMoraleRestored());
		y ^= fnv1a(unit->getSpawnUnit() ? unit->getSpawnUnit()->getType() : std::string());
		y *= FNV_PRIME;
		y = mix(y, unit->getRespawn() ? 1 : 0);
		y = mix(y, (int)unit->getSpawnUnitFaction());
		y = mix(y, unit->getAlreadyRespawned() ? 1 : 0);
		y ^= fnv1a(unit->isRightHandPreferredForReactions() ? std::string("STR_RIGHT_HAND")
			: (unit->isLeftHandPreferredForReactions() ? std::string("STR_LEFT_HAND") : std::string()));
		y *= FNV_PRIME;
		y = mix(y, unit->isLeftHandDisabledForReactions() ? 1 : 0);
		y = mix(y, unit->isRightHandDisabledForReactions() ? 1 : 0);
		y = mixSyncedTags(y, unit->coopScriptValuesRaw());
		// captureUnit's two names - the unit's own stored name and its geoscape Soldier's raw name ("" without one) - in this
		// function's own string mix. A unit with a geoscape Soldier mixes "" for its stored name: that name is the Soldier's
		// raw name plus a stat string each machine works out from its own Soldier record and its own player's psiStrengthEval
		// option (BattleUnit's constructor, Soldier::getName(true)), display text the battle data does not carry, so the two
		// machines can legitimately differ there. The raw name below is the synced part.
		y ^= fnv1a(unit->getGeoscapeSoldier() ? std::string() : unit->getName(nullptr));
		y *= FNV_PRIME;
		y ^= fnv1a(unit->getGeoscapeSoldier() ? unit->getGeoscapeSoldier()->getName(false) : std::string());
		y *= FNV_PRIME;
		// FIELD-PARITY: captureUnit's seat tag, after the names.
		y = mix(y, (int)unit->getCoopSeat());
		// the unit's special-weapon link - the ids
		// of the _items entries its own slots hold, ascending, as size then ids.
		{
			std::vector<int> spec;
			for (const RuleItem* rule : specRules)
			{
				const BattleItem* w = unit->getSpecialWeapon(rule);
				if (w && liveItems.count(w))
					spec.push_back(w->getId());
			}
			std::sort(spec.begin(), spec.end());
			y = mix(y, (std::int64_t)spec.size());
			for (int sid : spec)
				y = mix(y, sid);
		}
		out.synced += y;

		// sight: captureUnit's `vis`, `sees` and `spotted`, the lists in the unit's own order.
		std::uint64_t v = FNV_OFFSET;
		v = mix(v, 6);
		v = mix(v, unit->getId());
		v = mix(v, unit->getVisible() ? 1 : 0);
		const std::vector<BattleUnit*>* sees = unit->getVisibleUnits();
		v = mix(v, (std::int64_t)sees->size());
		for (const BattleUnit* seen : *sees)
			v = mix(v, seen ? seen->getId() : -1);
		const std::vector<BattleUnit*>& spotted = unit->getUnitsSpottedThisTurn();
		v = mix(v, (std::int64_t)spotted.size());
		for (const BattleUnit* sp : spotted)
			v = mix(v, sp ? sp->getId() : -1);
		out.sight += v;
	}

	// synced: every node's type.
	if (std::vector<Node*>* nodes = battle->getNodes())
	{
		for (Node* node : *nodes)
		{
			if (!node)
				continue;
			std::uint64_t y = FNV_OFFSET;
			y = mix(y, 3);
			y = mix(y, node->getID());
			y = mix(y, node->getType());
			out.synced += y;
		}
	}

	// synced: the battle as one entity, captureBattle's
	// getters; moduleMap cells x-major (x, y, first, second).
	{
		std::uint64_t y = FNV_OFFSET;
		y = mix(y, 5);
		y = mix(y, 0);
		y = mix(y, battle->coopGetObjectivesDestroyed());
		const auto& moduleMap = battle->getModuleMap();
		for (size_t x = 0; x < moduleMap.size(); ++x)
		{
			for (size_t my = 0; my < moduleMap[x].size(); ++my)
			{
				y = mix(y, (std::int64_t)x);
				y = mix(y, (std::int64_t)my);
				y = mix(y, moduleMap[x][my].first);
				y = mix(y, moduleMap[x][my].second);
			}
		}
		y = mix(y, battle->getBughuntMode() ? 1 : 0);
		y = mix(y, battle->getTurn());
		y = mix(y, (int)battle->getSide());
		y = mixSyncedTags(y, battle->coopScriptValuesRaw());
		// reinforcementsMemory, captureBattle's getter -
		// size, then each {wave type, count} in the map's own (key) order.
		const std::map<std::string, int>& rm = battle->getReinforcementsMemory();
		y = mix(y, (std::int64_t)rm.size());
		for (const auto& kv : rm)
		{
			y ^= fnv1a(kv.first);
			y *= FNV_PRIME;
			y = mix(y, kv.second);
		}
		out.synced += y;
	}

	out.itemIdCtr = (std::uint64_t)(std::int64_t)*battle->getCurrentItemId();
	return true;
}

// ----- the saveBlob (whole-document) hash --------

namespace
{

// Which top-level array (if any) the current node-tree walk descended from -
// needed for exactly one scope-gated exclusion (previousOwner, see below).
enum class SbScope { Other, Unit, Item, Node };

// TOP-LEVEL of the battle document only (SavedBattleGame-scoped, per-seat UI/
// display/audio-transient/battle-end-adjacent fields), PLUS the two
// BriefingState display labels (see below).
bool saveBlobExcludedTopKey(std::string_view k)
{
	return k == "nameDisplay"
		|| k == "selectedUnit" || k == "undoUnit"
		// PER-MACHINE RESERVE SETTINGS (a contract, not code). These two exclusions are
		// LOAD-BEARING, not housekeeping: they are what makes each player's TU/
		// kneel reserve THEIR OWN. Because no bucket reads them, two machines
		// may legitimately hold different values forever, which is why the
		// reserve buttons are deliberately NOT coop-gated
		// (BattlescapeState::btnReserveKneelClick carries the other half of this
		// note) and why no `reserve` field goes on the wire. The knock-on rules
		// are fixed: the host does NOT apply its own reserve to a
		// CLIENT-origin walk, and the client checks its own reserve per step when
		// it builds the walk intent, because vanilla's sole enforcement point
		// (UnitWalkBState.cpp:324) runs on the host - Pathfinding::previewPath
		// only COLOURS tiles (Pathfinding.cpp:1269 -> :1303), it never refuses.
		// Do not remove these two entries.
		|| k == "tuReserved" || k == "kneelReserved"
		// The battle's
		// TURN MODE. Session CONFIGURATION, not simulated state - both machines
		// already agree on it because the host stamps it on battle_offer and the
		// client mirrors it, so it must never ride the saveBlob hash. Same
		// treatment, and the same reason, as the two BriefingState labels below.
		|| k == "coopTurnMode"
		// the mission
		// deployment label and the traditional-mode baton holder - both
		// machines already agree on the value via the offer (a disk resume
		// carries it in the battle block instead), same treatment as
		// coopTurnMode above.
		|| k == "coopDeployment" || k == "coopActiveSeat"
		// the players' names of a Custom Battle with more than two, for the lobby of its save
		|| k == "coopBattlePlayers"
		// the aliens' explored map in a PvP battle: only the host writes it, for its own save. The
		// revealHostile bucket compares the live maps.
		|| k == "coopHostileReveal"
		// the host's carried item-id counter. Both
		// machines write the same value once the adopt works, so this is
		// belt-and-braces - but it also keeps a legitimately different value
		// from redding saveBlob instead of the itemIdCtr bucket that is
		// supposed to report it.
		|| k == "coopItemIdCtr"
		|| k == "togglePersonalLight" || k == "toggleNightVision" || k == "toggleBrightness"
		|| k == "animFrame"
		|| k == "currentAmbienceDelay"
		|| k == "vipsSaved" || k == "vipsSavedScore"
		|| k == "vipsLost" || k == "vipsLostScore"
		|| k == "vipsWaitingOutside" || k == "vipsWaitingOutsideScore"
		// Found by a divergence hunt: at the time, the ONLY unexcluded
		// saveBlob divergence in a live coop battle. Both are DISPLAY-ONLY
		// briefing/HUD labels ("LANDING SITE-0", "CRAFT> SKYRANGER-1"), written by
		// BriefingState (BriefingState.cpp:151-188). The host ran BriefingState;
		// the thin client loaded the streamed blob straight to BattlescapeState
		// (no briefing), so they stayed empty on the client. No sim effect - same
		// per-battle display class as the excluded unit fields (saveBlobExcludedUnitKey).
		//
		// The underlying gap is closed: the
		// host now mints both labels BEFORE the offer and battle_offer.missionLabel
		// carries them, so the two machines agree on them in real play. THE
		// EXCLUSION STAYS, and is now load-bearing in the other direction: it is
		// what makes carrying the labels hash-neutral by construction, so a future
		// label change can never make a bucket differ. Do not "clean it up" now that the
		// values happen to match.
		|| k == "strTarget" || k == "strCraftOrBase";
}

// ANY DEPTH, but only meaningful (and only ever reached) inside a "units"
// array element (see the SbScope::Unit gate at the call site): legacy
// kills/exp*/tempUnitStatistics, the per-unit FOV fields visible/turnsSinceSpotted*,
// and the other fields listed below. previousOwner
// collides with BattleItem's OWN previousOwner field (which must stay
// hashed) - it is scope-gated separately at
// the call site instead of listed here, so this function alone is never
// depth-ambiguous.
bool saveBlobExcludedUnitKey(std::string_view k)
{
	return k == "kills"
		|| k == "expBravery" || k == "expReactions" || k == "expFiring" || k == "expThrowing"
		|| k == "expPsiSkill" || k == "expPsiStrength" || k == "expMana" || k == "expMelee"
		|| k == "tempUnitStatistics"
		|| k == "visible"
		|| k == "turnsSinceSpotted" || k == "turnsSinceSpottedByXcom" || k == "turnsSinceSpottedByCivilian"
		|| k == "turnsLeftSpottedForSnipers" || k == "turnsLeftSpottedForSnipersByXcom"
		|| k == "turnsLeftSpottedForSnipersByCivilian"
		|| k == "turnsSinceStunned"
		|| k == "dontReselect"
		|| k == "aiMedikitUsed"
		// a client runs no AI. The whole AIModule::save() map -
		// fromNode, toNode, AIMode, wasHitBy, weaponPickedUp, targetFaction -
		// is written under the unit (BattleUnit.cpp:767) only on the machine
		// that ran think(), so it is host-only by construction.
		|| k == "AI"
		|| k == "activeHand"
		|| k == "notificationShown"
		|| k == "killedBy"
		|| k == "customMarker"
		|| k == "murdererId"
		|| k == "fatalShotSide" || k == "fatalShotBodyPart"
		|| k == "murdererWeapon" || k == "murdererWeaponAmmo"
		|| k == "resummonedFakeCivilian"
		|| k == "meleeAttackedBy"
		|| k == "summonedPlayerUnit";
}

// The binTiles FOW bits are NOT masked: revealed tiles are game state,
// authored exclusively by the host and synced as `reveal` deltas
// (CoopReveal.h), and a thin client's own tile-FOV sweep is suppressed
// (TileEngine::calculateTilesInFOV), so the two machines' discovered sets
// must match exactly. binTiles falls through to the scalar branch below and
// its base64 text is hashed whole, discovered bits included, so the saveBlob
// bucket VERIFIES the fog instead of hiding it.
//
// Deterministic FNV-1a over the re-parsed node tree (keys + scalar values in
// document order, recursing maps/seqs) - hashing the STRUCTURE, not raw emit
// bytes, so a whitespace/quoting difference between the two builds cannot
// register as a divergence. @a top marks the battle document's own direct
// children (where the top-level-only exclusions apply); @a scope tracks
// which of four scopes the walk is inside: "units" (the scope-gated
// previousOwner exclusion fires only here), "items"/"itemsSpecial" (where
// BattleItem's own previousOwner field stays hashed), "nodes" (SbScope::Node -
// the allocated flag is skipped here; see below), or Other.
//
// SbScope::Node / nodes[].allocated: the pathfinding node the host's AI
// reserved while it ran think(). A client runs no AI and no wire shape
// carries it, so this flag is host-only by
// construction and cannot be made to match. Every other node
// field (id, position, segment, type, rank, flags, reserved, priority,
// links) stays hashed.
void saveBlobHashTree(const YAML::YamlNodeReader& node, std::uint64_t& h, bool top, SbScope scope)
{
	if (node.isMap())
	{
		for (const auto& child : node.children())
		{
			std::string_view key = child.key();
			if (top && saveBlobExcludedTopKey(key))
				continue;
			if (scope == SbScope::Unit && (saveBlobExcludedUnitKey(key) || key == "previousOwner"))
				continue;
			if (scope == SbScope::Node && key == "allocated")
				continue;

			SbScope childScope = scope;
			if (top)
			{
				if (key == "units") childScope = SbScope::Unit;
				else if (key == "items" || key == "itemsSpecial") childScope = SbScope::Item;
				else if (key == "nodes") childScope = SbScope::Node;
				else childScope = SbScope::Other;
			}

			for (char ch : key) { h ^= (std::uint64_t)(unsigned char)ch; h *= FNV_PRIME; }

			// binTiles is an ordinary scalar node here (no FOW mask special case; see
			// the note above saveBlobHashTree()): its base64 text is hashed whole.
			saveBlobHashTree(child, h, false, childScope);
		}
	}
	else if (node.isSeq())
	{
		for (const auto& child : node.children())
			saveBlobHashTree(child, h, false, scope);
	}
	else
	{
		std::string_view val = node.val();
		for (char ch : val) { h ^= (std::uint64_t)(unsigned char)ch; h *= FNV_PRIME; }
	}
}

} // namespace

bool computeSaveBlobHash(SavedBattleGame* battle, std::uint64_t& out, std::string* yamlOut)
{
	out = 0;
	if (!battle)
		return false;

	// Battle document ONLY (SavedBattleGame::save is self-contained), so none
	// of the geoscape/session/RNG state a full SavedGame::save would drag in
	// is ever hashed.
	YAML::YamlRootNodeWriter writer;
	writer.setAsMap();
	battle->save(writer["battle"]);
	YAML::YamlString text = writer.emit();

	// Re-parse and hash the STRUCTURE, so emit-formatting differences between
	// the two builds cannot register as a divergence.
	{
		YAML::YamlRootNodeReader reader(text, "saveBlob");
		std::uint64_t h = FNV_OFFSET;
		saveBlobHashTree(reader["battle"], h, true, SbScope::Other);
		out = h;
	}
	// the hashed document for the desync diagnostics. The
	// reader parsed into its own arena and is gone, so the text can move out.
	if (yamlOut)
		*yamlOut = std::move(text.yaml);
	return true;
}

// ----- minimal desync diagnostic bundle -----------------------

namespace
{

std::string desyncTimeString()
{
	std::time_t t = std::time(nullptr);
	std::tm local{};
	if (const std::tm* p = std::localtime(&t))
		local = *p;
	char buf[32] = { 0 };
	std::strftime(buf, sizeof(buf), "%Y%m%d-%H%M%S", &local);
	return std::string(buf);
}

// The path of a new report in the folder `dir`: dir + name, or with "_2", "_3" ... before the extension when a report of that
// name is there. Two reports of one second would share a file otherwise. The underscore keeps them in the order they were
// written when the folder is sorted by name: "-" sorts before the dot, "_" after it.
std::string newReportPath(const std::string& dir, const std::string& name)
{
	const size_t dot = name.find_last_of('.');
	const std::string stem = name.substr(0, dot);
	const std::string ext = dot == std::string::npos ? std::string() : name.substr(dot);
	std::string path = dir + name;
	for (int n = 2; CrossPlatform::fileExists(path); ++n)
		path = dir + stem + "_" + std::to_string(n) + ext;
	return path;
}

const char* desyncPlatform()
{
#ifdef _WIN64
	return "Windows 64 bit";
#elif defined(_WIN32)
	return "Windows 32 bit";
#elif defined(__APPLE__)
	return "OSX";
#elif defined(__ANDROID_API__)
	return "Android";
#elif defined(__linux__)
	return "Linux";
#else
	return "Unix-like";
#endif
}

/// "20260803-141530". CrossPlatform::now() is dd-MM-yyyy_HH-mm-ss, which does not
/// sort; a folder of reports wants the sortable form.
std::string crashTimeString(const char* format)
{
	std::time_t t = std::time(0);
	std::tm local;
	std::memset(&local, 0, sizeof(local));
	if (const std::tm* p = std::localtime(&t)) local = *p;
	char buf[40];
	std::memset(buf, 0, sizeof(buf));
	if (std::strftime(buf, sizeof(buf), format, &local) == 0) return "unknown";
	return buf;
}

// ----- keeping a public report free of personal data -----
// Reports are attached to public GitHub issues. Every text member of a report (the values of its
// report object, the log, the crash log, the battle document) goes through scrubReportText(): a home
// folder ("C:\Users\<name>", "/home/<name>", "/var/home/<name>", "/Users/<name>", or where HOME says; any drive, any
// case, either separator) becomes "<home>", the company in a work OneDrive folder right under it ("OneDrive - <company>")
// becomes "<org>", and an IPv4 address becomes "<lan-ip>" (private ranges) or "<ip>". Loopback,
// 0.0.0.0 and ports stay. The minidump is binary and goes as it is.

bool isPathSep(char c)
{
	return c == '/' || c == '\\';
}

// Ends a folder name: a separator, a character Windows forbids in a user name, a quote or a control character.
bool endsFolderName(char c)
{
	return isPathSep(c) || (unsigned char)c < 0x20 || std::strchr("\"'*:<>?|[];,=+", c) != nullptr;
}

// The end of the folder name that starts at `at`. An apostrophe with a letter, a digit or a separator right after it is
// part of the name ("Pat.O'Neil"); any other one closes a quoted path.
size_t folderNameEnd(const std::string& s, size_t at)
{
	for (; at < s.size(); ++at)
	{
		const unsigned char next = at + 1 < s.size() ? (unsigned char)s[at + 1] : ' ';
		if (s[at] == '\'' && (std::isalnum(next) || next >= 0x80 || isPathSep((char)next)))
			continue;
		if (endsFolderName(s[at]))
			break;
	}
	return at;
}

bool equalsNoCase(const std::string& s, size_t at, const char* word)
{
	for (size_t k = 0; word[k]; ++k)
	{
		if (at + k >= s.size() || std::tolower((unsigned char)s[at + k]) != std::tolower((unsigned char)word[k]))
			return false;
	}
	return true;
}

// The length of this machine's own home folder path at `at` when it lies at another place than the usual ones, such as
// "/root" or "/data/people/<name>" (HOME, which Windows does not set), or 0.
size_t ownHomeAt(const std::string& s, size_t at)
{
	static const std::string home = []
	{
		const char* value = std::getenv("HOME");
		std::string path = value ? value : "";
		while (!path.empty() && isPathSep(path.back()))
			path.pop_back();
		return path;
	}();
	if (home.empty() || home[0] != '/' || !equalsNoCase(s, at, home.c_str()))
		return 0;
	const size_t end = at + home.size();
	const unsigned char next = end < s.size() ? (unsigned char)s[end] : ' ';
	return std::isalnum(next) || next >= 0x80 || next == '_' || next == '-' ? 0 : home.size();
}

// The length of a home folder path ("<drive>:\Users\<name>", "/home/<name>", "/var/home/<name>", "/Users/<name>", or
// this machine's own one) that starts at `at`, or 0.
size_t homePathAt(const std::string& s, size_t at)
{
	size_t i = at;
	const unsigned char prev = at > 0 ? (unsigned char)s[at - 1] : ' ';
	if (std::isalpha((unsigned char)s[i]) && i + 1 < s.size() && s[i + 1] == ':')
	{
		if (std::isalnum(prev))
			return 0;
		i += 2;
		if (i >= s.size() || !isPathSep(s[i]))
			return 0;
		while (i < s.size() && isPathSep(s[i]))
			++i;
		if (!equalsNoCase(s, i, "users"))
			return 0;
		i += 5;
	}
	else if (s[i] == '/' && !std::isalnum(prev) && !isPathSep((char)prev) && prev != ':' && prev != '.' && prev != '_' && prev != '-')
	{
		if (const size_t own = ownHomeAt(s, at))
			return own;
		++i;
		if (equalsNoCase(s, i, "var/home")) // where some Linux systems keep the home folders
			i += 8;
		else if (equalsNoCase(s, i, "home"))
			i += 4;
		else if (equalsNoCase(s, i, "users"))
			i += 5;
		else
			return 0;
	}
	else
		return 0;
	if (i >= s.size() || !isPathSep(s[i]))
		return 0;
	while (i < s.size() && isPathSep(s[i]))
		++i;
	const size_t name = i;
	i = folderNameEnd(s, i);
	return i > name ? i - at : 0;
}

// The length of an IPv4 address that starts at `at` (four fields of 0-255, not part of a longer
// dotted number or a word such as "v1.2.3.4"), or 0. `o` gets the four fields.
size_t ipv4At(const std::string& s, size_t at, int o[4])
{
	if (at > 0)
	{
		const unsigned char prev = (unsigned char)s[at - 1];
		if (std::isalnum(prev) || prev == '.' || prev == '_')
			return 0;
	}
	size_t i = at;
	for (int k = 0; k < 4; ++k)
	{
		if (k > 0)
		{
			if (i >= s.size() || s[i] != '.')
				return 0;
			++i;
		}
		int digits = 0, v = 0;
		while (i < s.size() && digits < 4 && std::isdigit((unsigned char)s[i]))
		{
			v = v * 10 + (s[i] - '0');
			++i;
			++digits;
		}
		if (digits == 0 || digits > 3 || v > 255)
			return 0;
		o[k] = v;
	}
	if (i < s.size())
	{
		const unsigned char next = (unsigned char)s[i];
		if (std::isalnum(next) || next == '_' || (next == '.' && i + 1 < s.size() && std::isdigit((unsigned char)s[i + 1])))
			return 0;
	}
	return i - at;
}

// What replaces an address: null keeps it (loopback, 0.0.0.0).
const char* ipv4Label(const int o[4])
{
	if (o[0] == 127 || (o[0] == 0 && o[1] == 0 && o[2] == 0 && o[3] == 0))
		return nullptr;
	if (o[0] == 10 || (o[0] == 172 && o[1] >= 16 && o[1] <= 31) || (o[0] == 192 && o[1] == 168) || (o[0] == 169 && o[1] == 254))
		return "<lan-ip>";
	return "<ip>";
}

std::string scrubReportText(const std::string& s)
{
	static const char ONEDRIVE_ORG[] = "OneDrive - ";
	const size_t oneDriveLen = sizeof(ONEDRIVE_ORG) - 1;
	std::string out;
	out.reserve(s.size());
	size_t i = 0;
	while (i < s.size())
	{
		const char c = s[i];
		if (std::isalpha((unsigned char)c) || c == '/')
		{
			const size_t n = homePathAt(s, i);
			if (n)
			{
				out += "<home>";
				i += n;
				size_t j = i;
				while (j < s.size() && isPathSep(s[j]))
					++j;
				if (j > i && equalsNoCase(s, j, ONEDRIVE_ORG))
				{
					const size_t end = folderNameEnd(s, j + oneDriveLen);
					out.append(s, i, j + oneDriveLen - i);
					out += "<org>";
					i = end;
				}
				continue;
			}
		}
		else if (std::isdigit((unsigned char)c))
		{
			int o[4];
			const size_t n = ipv4At(s, i, o);
			if (n)
			{
				if (const char* label = ipv4Label(o))
					out += label;
				else
					out.append(s, i, n);
				i += n;
				continue;
			}
		}
		out += c;
		++i;
	}
	return out;
}

void scrubReportJson(Json::Value& v)
{
	if (v.isString())
		v = scrubReportText(v.asString());
	else if (v.isArray() || v.isObject())
	{
		for (Json::Value::iterator it = v.begin(); it != v.end(); ++it)
			scrubReportJson(*it);
	}
}

// The header every report's info json shares: `schema`, `report` ("desync" | "crash"), `generated`
// (local time), `build`, `mods` ([{id, version}], load order), `options` ({id: value}) and
// `session` (role, mode, screen, mission, turn). Each report adds one object of its own (`desync` or
// `crash`). A desync report reads them from the running game. A crash report is written on the next
// launch, so the running game logs its build, mods and options (REPORT_CONTEXT_TAG) and its session
// (REPORT_SESSION_TAG) whenever they change, and the crash report reads the crashed session's last
// such lines from that session's own log. Reports are posted publicly, so `options` leaves out key
// bindings (input only), `password` (a secret) and the folders of `useOpenGLShader` (an absolute
// path names the user's folders; its file name stays). The options registry holds no player name,
// address or port.
const char* const REPORT_CONTEXT_TAG = "[report-context] ";
const char* const REPORT_SESSION_TAG = "[report-session] ";
Game* g_reportGame = nullptr; // for the session; set by noteReportContext()

/// `build`, `mods` and `options` of the running game.
void addReportBuildModsOptions(Json::Value& root)
{
	Json::Value build(Json::objectValue);
	build["version"] = std::string(OPENXCOM_VERSION_SHORT) + OPENXCOM_VERSION_GIT;
	build["engine"] = OPENXCOM_VERSION_ENGINE;
	build["oxce"] = OPENXCOM_VERSION_OXCE;
	build["platform"] = desyncPlatform();
	root["build"] = build;

	Json::Value mods(Json::arrayValue);
	for (const ModInfo* mi : Options::getActiveMods())
	{
		if (!mi)
			continue;
		Json::Value m(Json::objectValue);
		m["id"] = mi->getId();
		m["version"] = mi->getVersion();
		mods.append(m);
	}
	root["mods"] = mods;

	Json::Value opts(Json::objectValue);
	for (const OptionInfo& oi : Options::getOptionInfo())
	{
		const std::string& id = oi.id();
		if (id == "password")
			continue;
		if (oi.type() == OPTION_BOOL)
			opts[id] = *oi.asBool();
		else if (oi.type() == OPTION_INT)
			opts[id] = *oi.asInt();
		else if (oi.type() == OPTION_STRING)
		{
			std::string value = *oi.asString();
			if (id == "useOpenGLShader")
			{
				const size_t cut = value.find_last_of("/\\");
				if (cut != std::string::npos)
					value = value.substr(cut + 1);
			}
			opts[id] = value;
		}
	}
	root["options"] = opts;
}

/// a state's class name without its namespace ("BattlescapeState")
std::string reportStateName(const State* state)
{
	std::string name = typeid(*state).name();
#if defined(__GNUC__)
	int status = 0;
	if (char* plain = abi::__cxa_demangle(name.c_str(), nullptr, nullptr, &status))
	{
		if (status == 0)
			name = plain;
		std::free(plain);
	}
#endif
	const std::string cls = "class ";
	if (name.compare(0, cls.size(), cls) == 0)
		name.erase(0, cls.size());
	const std::string ns = "OpenXcom::";
	if (name.compare(0, ns.size(), ns) == 0)
		name.erase(0, ns.size());
	return name;
}

/// the running game's session: this machine's co-op role and seat (-1 = none), how many players belong to the game and
/// which seats are connected, the game's random number (the same in the reports of all its machines, "" outside of a
/// co-op game), the game mode, the top screen, and the battle's mission and turn (empty and 0 outside a battle).
/// Reports are public, so no player is named.
Json::Value liveReportSession(Game* game)
{
	Json::Value s(Json::objectValue);
	const CoopRole role = connectionTCP::session.role;
	s["role"] = role == CoopRole::Host ? "host" : (role == CoopRole::Client ? "client" : "none");
	s["seat"] = CoopPlayers::mySeat();
	s["players"] = CoopPlayers::count();
	s["connected"] = Json::arrayValue;
	for (int seat : CoopPlayers::connected())
		s["connected"].append(seat);
	const std::uint32_t number = CoopPlayers::sessionNumber();
	char text[9] = "";
	if (number != 0)
		std::snprintf(text, sizeof(text), "%08x", (unsigned)number);
	s["game"] = text;
	SavedGame* save = game ? game->getSavedGame() : nullptr;
	const int gameMode = connectionTCP::getCoopGamemode();
	if (gameMode == 2 || gameMode == 3)
		s["mode"] = "pvp";
	else if (save && save->isCoopSave() && !save->getCountries()->empty())
		s["mode"] = save->getCampaignType() == CoopCampaignType::Shared ? "shared" : "separate";
	else if (role != CoopRole::None)
		s["mode"] = "custom battle";
	else
		s["mode"] = "single player";
	s["screen"] = (game && !game->getStates().empty())
		? reportStateName(game->getStates().back()) : std::string();
	SavedBattleGame* battle = save ? save->getSavedBattle() : nullptr;
	s["mission"] = battle ? battle->getMissionType() : std::string();
	s["turn"] = battle ? battle->getTurn() : 0;
	return s;
}

/// the session of a crash report whose crashed session left no session line
Json::Value unknownReportSession()
{
	Json::Value s(Json::objectValue);
	s["role"] = "unknown";
	s["seat"] = -1;
	s["players"] = -1;
	s["connected"] = Json::arrayValue;
	s["game"] = "unknown";
	s["mode"] = "unknown";
	s["screen"] = "unknown";
	s["mission"] = "unknown";
	s["turn"] = -1;
	return s;
}

void addReportContext(Json::Value& root, const char* report)
{
	root["schema"] = 2;
	root["report"] = report;
	root["generated"] = crashTimeString("%Y-%m-%d %H:%M:%S");
	addReportBuildModsOptions(root);
	root["session"] = liveReportSession(g_reportGame);
}

std::string compactJson(const Json::Value& v)
{
	Json::StreamWriterBuilder b;
	b["indentation"] = "";
	return Json::writeString(b, v);
}

/// The last REPORT_CONTEXT_TAG and REPORT_SESSION_TAG lines a session wrote to its log, parsed
/// (null when absent or unreadable). Read in pieces: a long session's log can be large. The last
/// line may be cut short by the crash; it then fails to parse and the line before it stands.
void readLoggedReportContext(const std::string& path, Json::Value& context, Json::Value& session)
{
	context = Json::Value();
	session = Json::Value();
	if (path.empty())
		return;
	SDL_RWops* rw = SDL_RWFromFile(path.c_str(), "rb");
	if (!rw)
		return;
	const std::string tags[2] = { REPORT_CONTEXT_TAG, REPORT_SESSION_TAG };
	Json::Value* outs[2] = { &context, &session };
	// every tagged line ending at or before `end`
	auto take = [&](const std::string& text, size_t end) {
		for (int i = 0; i < 2; ++i)
		{
			size_t at = 0;
			while ((at = text.find(tags[i], at)) != std::string::npos && at < end)
			{
				const size_t from = at + tags[i].size();
				size_t eol = text.find('\n', from);
				if (eol == std::string::npos || eol > end)
					eol = end;
				std::string body = text.substr(from, eol - from);
				if (!body.empty() && body.back() == '\r')
					body.pop_back();
				std::istringstream ss(body);
				Json::CharReaderBuilder b;
				Json::Value v;
				std::string errs;
				if (Json::parseFromStream(b, ss, &v, &errs) && v.isObject())
					*outs[i] = v;
				at = eol;
			}
		}
	};
	std::string text;
	std::vector<char> chunk(1 << 20);
	for (;;)
	{
		const int n = (int)SDL_RWread(rw, chunk.data(), 1, (int)chunk.size());
		if (n <= 0)
			break;
		text.append(chunk.data(), (size_t)n);
		const size_t nl = text.find_last_of('\n');
		if (nl == std::string::npos)
			continue;
		take(text, nl);
		text.erase(0, nl + 1);
	}
	take(text, text.size());
	SDL_RWclose(rw);
}

// Best-effort, never throws: a capped tail of the log file, or an empty
// string if unreadable.
std::string readLogTail(size_t maxBytes)
{
	std::ifstream f = CrossPlatform::openInput(CrossPlatform::getLogFileName(), std::ios::in | std::ios::binary | std::ios::ate);
	if (!f)
		return std::string();
	const std::streamoff size = f.tellg();
	if (size < 0)
		return std::string();
	const std::streamoff from = (maxBytes != 0 && (size_t)size > maxBytes)
		? (size - (std::streamoff)maxBytes) : 0;
	f.seekg(from);
	std::string out((size_t)(size - from), '\0');
	f.read(&out[0], (std::streamsize)out.size());
	return out;
}

// One zip from in-memory members (the writeZipArchive format of older
// versions). Heap writer only.
bool writeZipArchive(const std::string& path,
	const std::vector<std::pair<std::string, std::string>>& members)
{
	if (members.empty())
		return false;
	mz_zip_archive zip;
	std::memset(&zip, 0, sizeof(zip));
	if (!mz_zip_writer_init_heap(&zip, 0, 256 * 1024))
		return false;

	bool ok = true;
	for (size_t i = 0; ok && i < members.size(); ++i)
	{
		ok = (mz_zip_writer_add_mem(&zip, members[i].first.c_str(),
			members[i].second.data(), members[i].second.size(),
			MZ_DEFAULT_COMPRESSION) != MZ_FALSE);
	}

	void* buf = nullptr;
	size_t size = 0;
	if (ok)
		ok = (mz_zip_writer_finalize_heap_archive(&zip, &buf, &size) != MZ_FALSE);
	if (ok && buf != nullptr && size != 0)
	{
		const unsigned char* first = (const unsigned char*)buf;
		std::vector<unsigned char> bytes(first, first + size);
		ok = CrossPlatform::writeFile(path, bytes);
	}
	if (buf)
		mz_free(buf);
	mz_zip_writer_end(&zip);
	return ok;
}

/// One member of zipInMemory(): `stored` puts it in without compression (data compressed already, as a PNG).
struct ZipMember
{
	std::string name;
	const std::string* data;
	bool stored;
};

/// One zip in memory, as writeZipArchive() writes one, but with a compression choice per member.
bool zipInMemory(const std::vector<ZipMember>& members, std::string& out)
{
	out.clear();
	if (members.empty())
		return false;
	mz_zip_archive zip;
	std::memset(&zip, 0, sizeof(zip));
	if (!mz_zip_writer_init_heap(&zip, 0, 256 * 1024))
		return false;

	bool ok = true;
	for (size_t i = 0; ok && i < members.size(); ++i)
	{
		const ZipMember& m = members[i];
		ok = (mz_zip_writer_add_mem(&zip, m.name.c_str(), m.data->data(), m.data->size(),
			m.stored ? MZ_NO_COMPRESSION : MZ_DEFAULT_COMPRESSION) != MZ_FALSE);
	}

	void* buf = nullptr;
	size_t size = 0;
	if (ok)
		ok = (mz_zip_writer_finalize_heap_archive(&zip, &buf, &size) != MZ_FALSE);
	if (ok && buf != nullptr && size != 0)
		out.assign((const char*)buf, size);
	else
		ok = false;
	if (buf)
		mz_free(buf);
	mz_zip_writer_end(&zip);
	return ok;
}

} // namespace

void noteReportContext(Game* game)
{
	static std::mutex lock;
	static std::string lastContext, lastSession;
	std::lock_guard<std::mutex> guard(lock);
	try
	{
		g_reportGame = game;
		Json::Value c(Json::objectValue);
		addReportBuildModsOptions(c);
		const std::string context = compactJson(c);
		if (context != lastContext)
		{
			lastContext = context;
			Log(LOG_INFO) << REPORT_CONTEXT_TAG << context;
		}
		const std::string session = compactJson(liveReportSession(game));
		if (session != lastSession)
		{
			lastSession = session;
			Log(LOG_INFO) << REPORT_SESSION_TAG << session;
		}
	}
	catch (...)
	{
	}
}

std::string writeDesyncBundle(const std::string& bucket, const std::string& expect,
	const std::string& got, std::uint32_t seq, const std::string& kind,
	const std::string* saveBlobYaml, const char* role, const std::string& peerBundlePath, const std::string& reportId, int seat)
{
	try
	{
		const std::string dir = Options::getUserFolder() + "desync-reports/";
		if (!CrossPlatform::folderExists(dir))
			CrossPlatform::createFolder(dir);
		if (!CrossPlatform::folderExists(dir))
		{
			Log(LOG_ERROR) << "[coop-hash] desync bundle: cannot create " << dir;
			return std::string();
		}
		const std::string path = newReportPath(dir, "desync-" + desyncTimeString() + ".zip");

		Json::Value info(Json::objectValue);
		addReportContext(info, "desync");
		Json::Value d(Json::objectValue);
		d["bucket"] = bucket;
		d["expect"] = expect;
		d["got"] = got;
		d["seq"] = seq;
		d["kind"] = kind;
		d["role"] = role ? role : "client"; // coop: the reporting machine's role
		d["seat"] = seat; // coop: the player whose copy was wrong
		if (!peerBundlePath.empty())
			d["peerBundlePath"] = peerBundlePath;
		if (!reportId.empty())
			d["reportId"] = reportId; // coop: the desync's id, the same in both players' reports
		scrubReportJson(d);
		info["desync"] = d;

		std::vector<std::pair<std::string, std::string>> members;
		members.push_back(std::make_pair(std::string("desync-info.json"), info.toStyledString()));
		const std::string logTail = readLogTail(256 * 1024);
		if (!logTail.empty())
			members.push_back(std::make_pair(std::string("openxcom.log"), scrubReportText(logTail)));
		// a `saveBlob` mismatch names no field by itself;
		// this machine's own battle document goes with the report.
		if (saveBlobYaml && !saveBlobYaml->empty())
			members.push_back(std::make_pair(std::string("saveBlob-") + (role ? role : "client") + ".yaml",
				scrubReportText(*saveBlobYaml)));

		if (!writeZipArchive(path, members))
		{
			Log(LOG_ERROR) << "[coop-hash] desync bundle: failed to write " << path;
			return std::string();
		}
		Log(LOG_ERROR) << "[coop-hash] desync diagnostic bundle written to " << path;
		return path;
	}
	catch (const std::exception& e)
	{
		Log(LOG_ERROR) << "[coop-hash] desync bundle failed: " << e.what();
		return std::string();
	}
	catch (...)
	{
		Log(LOG_ERROR) << "[coop-hash] desync bundle failed";
		return std::string();
	}
}

std::string writeDesyncText(const std::string& suffix, const std::string& text)
{
	try
	{
		const std::string dir = Options::getUserFolder() + "desync-reports/";
		if (!CrossPlatform::folderExists(dir))
			CrossPlatform::createFolder(dir);
		if (!CrossPlatform::folderExists(dir))
		{
			Log(LOG_ERROR) << "[coop-hash] desync text: cannot create " << dir;
			return std::string();
		}
		const std::string path = newReportPath(dir, "desync-" + desyncTimeString() + "-" + suffix);
		if (!CrossPlatform::writeFile(path, text))
		{
			Log(LOG_ERROR) << "[coop-hash] desync text: failed to write " << path;
			return std::string();
		}
		Log(LOG_ERROR) << "[coop-hash] desync text written to " << path;
		return path;
	}
	catch (const std::exception& e)
	{
		Log(LOG_ERROR) << "[coop-hash] desync text failed: " << e.what();
		return std::string();
	}
	catch (...)
	{
		Log(LOG_ERROR) << "[coop-hash] desync text failed";
		return std::string();
	}
}

std::string reportScreenName(const State* state)
{
	return state ? reportStateName(state) : std::string();
}

std::string writeFeedbackBundle(const char* kind, const std::string& description, const std::string& contact,
	const std::vector<FeedbackShot>& shots, const std::string& screen)
{
	try
	{
		const std::string kindName = kind ? kind : "bug";
		Json::Value info(Json::objectValue);
		addReportContext(info, kindName.c_str());
		info["session"]["screen"] = screen;

		std::ostringstream text;
		text << (kindName == "feature" ? "Feature request" : "Bug report") << "\n";
		text << "Contact: " << (contact.empty() ? std::string("none given") : contact) << "\n\n";
		text << description << "\n\n";
		text << "Screenshots:" << (shots.empty() ? " none" : "") << "\n";
		// the screenshots are not in the zip: they go with the report as images, named as the post shows them
		Json::Value list(Json::arrayValue);
		for (size_t i = 0; i < shots.size(); ++i)
		{
			char name[40];
			std::snprintf(name, sizeof(name), "screen-%02d.png", (int)i + 1);
			Json::Value e(Json::objectValue);
			e["file"] = name;
			e["screen"] = shots[i].screen;
			e["taken"] = shots[i].taken;
			list.append(e);
			text << name << "  " << shots[i].screen << "  " << shots[i].taken << "\n";
		}
		Json::Value feedback(Json::objectValue);
		feedback["screenshots"] = list;
		info["feedback"] = feedback;

		const std::string infoText = info.toStyledString();
		const std::string descriptionText = text.str();
		const std::string logTail = scrubReportText(readLogTail(256 * 1024));
		std::vector<ZipMember> members;
		members.push_back(ZipMember{"feedback-info.json", &infoText, false});
		members.push_back(ZipMember{"description.txt", &descriptionText, false});
		if (!logTail.empty())
			members.push_back(ZipMember{"openxcom.log", &logTail, false});
		std::string zip;
		if (!zipInMemory(members, zip))
		{
			Log(LOG_ERROR) << "[coop-feedback] report bundle: the zip could not be built";
			return std::string();
		}

		const std::string dir = Options::getUserFolder() + "feedback-reports/";
		if (!CrossPlatform::folderExists(dir))
			CrossPlatform::createFolder(dir);
		const std::string file = newReportPath(dir, kindName + "-" + desyncTimeString() + ".zip").substr(dir.size());
		if (CrossPlatform::writeFile(dir + file, zip))
		{
			const std::string prefix = kindName + "-";
			for (const auto& f : CrossPlatform::getFolderContents(dir, "zip"))
			{
				const std::string& other = std::get<0>(f);
				if (!std::get<1>(f) && other != file && other.compare(0, prefix.size(), prefix) == 0)
					CrossPlatform::deleteFile(dir + other);
			}
			Log(LOG_INFO) << "[coop-feedback] report bundle written to " << dir + file;
		}
		else
		{
			Log(LOG_ERROR) << "[coop-feedback] report bundle: failed to write " << dir + file;
		}
		return zip;
	}
	catch (const std::exception& e)
	{
		Log(LOG_ERROR) << "[coop-feedback] report bundle failed: " << e.what();
	}
	catch (...)
	{
		Log(LOG_ERROR) << "[coop-feedback] report bundle failed";
	}
	return std::string();
}

// ===== coop: the next-launch crash reporter. The formatted time string is crashTimeString(const char*) (with the
// desync report's helpers above), and the zip goes through this file's writeZipArchive() (the miniz heap writer). =====
namespace {

// SAFETY / bounded work: the log is the only member that can grow without limit,
// so only its TAIL travels. 4 MB is many times a whole battle's worth of co-op
// tracing and keeps the one-shot compress step to a few hundred ms on the single
// frame this ever runs.
const size_t DESYNC_LOG_TAIL_BYTES = 4u * 1024u * 1024u;

/// Raw byte read, tail-capped, never throwing. CrossPlatform::readFile is wrong
/// here twice over: it opens in TEXT mode (which mangles a save's bytes on
/// Windows) and it THROWS on a missing file - a missing member has to degrade to
/// a smaller bundle, never to an exception raised inside a diagnostic.
bool readTailBinary(const std::string& path, size_t maxBytes, std::string& out)
{
	out.clear();
	SDL_RWops* rw = SDL_RWFromFile(path.c_str(), "rb");
	if (!rw) return false;
	bool ok = false;
	const int end = SDL_RWseek(rw, 0, SEEK_END);
	if (end >= 0)
	{
		const size_t total = (size_t)end;
		size_t from = 0, want = total;
		if (maxBytes != 0 && total > maxBytes)
		{
			from = total - maxBytes;
			want = maxBytes;
		}
		if (SDL_RWseek(rw, (int)from, SEEK_SET) >= 0)
		{
			if (want == 0)
			{
				ok = true;
			}
			else
			{
				out.assign(want, '\0');
				ok = (SDL_RWread(rw, &out[0], 1, (int)want) == (int)want);
			}
		}
	}
	SDL_RWclose(rw);
	if (!ok) out.clear();
	return ok;
}

/// Percent-encode a string for use as a URL query value (RFC 3986 unreserved raw).
std::string desyncUrlEncode(const std::string& s)
{
	static const char* hex = "0123456789ABCDEF";
	std::string out;
	out.reserve(s.size() * 3);
	for (unsigned char c : s)
	{
		if ((c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') ||
			(c >= '0' && c <= '9') || c == '-' || c == '_' || c == '.' || c == '~')
			out += (char)c;
		else { out += '%'; out += hex[c >> 4]; out += hex[c & 0xF]; }
	}
	return out;
}

/// the crash bundle's system-info json: the header every report shares
/// (addReportContext), plus the `crash` object: the source, the marker echo
/// (crash timestamp, exception code, the version recorded AT crash time), the
/// dump/log the crash wrote and `contextFrom`. With @a sessionLog (the crashed
/// session's own log) the header's build, mods, options and session are the ones
/// that session last logged, and `contextFrom` is "crashed session"; without it
/// the build, mods and options are this launch's ("next launch") and the session
/// is unknown. 'crash.crash_version' is the version the crash was written under.
/// @a firstError (firstErrorInfo, or null) names the files of an earlier error of the same run.
std::string buildCrashInfo(Game* game, const std::string& source, const std::string& dump,
						   const std::string& log, const std::string& sessionLog,
						   const std::string& version, const std::string& exception,
						   const std::string& timestamp, const Json::Value& firstError)
{
	(void)game;
	Json::Value root(Json::objectValue);
	addReportContext(root, "crash");
	Json::Value context, session;
	readLoggedReportContext(sessionLog, context, session);
	const bool fromCrash = context.isObject() && context.isMember("build")
		&& context.isMember("mods") && context.isMember("options");
	if (fromCrash)
	{
		root["build"] = context["build"];
		root["mods"] = context["mods"];
		root["options"] = context["options"];
	}
	// never this launch's own session: it is the crash prompt, not the crash
	root["session"] = session.isObject() ? session : unknownReportSession();

	Json::Value c(Json::objectValue);
	c["source"] = source; // "crashdump-marker" (classic) or "veh-crashlog" (issue #124)
	c["timestamp"] = timestamp;
	c["exception"] = exception;
	c["crash_version"] = version;
	c["dump"] = dump;
	c["log"] = log;
	c["contextFrom"] = fromCrash ? "crashed session" : "next launch";
	if (firstError.isObject())
		c["firstError"] = firstError; // only when the run survived an error before the one that ended it
	scrubReportJson(c);
	root["crash"] = c;
	return root.toStyledString();
}

/// parse + validate the crash marker. Read through readTailBinary (the
/// UTF-8-safe SDL reader, not std::ifstream) so a user folder with non-ASCII in
/// the path still opens on Windows. Never throws; a missing/corrupt marker returns
/// false and the caller deletes it. @a firstDump and @a crashLog, when asked for, are the dump of an earlier error of
/// the same run and the crash log of the one that ended it, empty in a run with one error.
bool parseCrashMarker(const std::string& markerPath, std::string& dump, std::string& log,
					  std::string& version, std::string& exception, std::string& timestamp,
					  std::string* firstDump = nullptr, std::string* crashLog = nullptr)
{
	std::string blob;
	if (!readTailBinary(markerPath, 0, blob) || blob.empty()) return false;
	std::istringstream ss(blob);
	Json::CharReaderBuilder b;
	Json::Value root;
	std::string errs;
	if (!Json::parseFromStream(b, ss, &root, &errs) || !root.isObject()) return false;
	dump      = root.get("dump", "").asString();
	log       = root.get("log", "").asString();
	version   = root.get("version", "").asString();
	exception = root.get("exception", "").asString();
	timestamp = root.get("timestamp", "").asString();
	if (firstDump) *firstDump = root.get("first_dump", "").asString();
	if (crashLog) *crashLog = root.get("crash_log", "").asString();
	return true;
}

// ---- dual-source discovery: crashlogs scan + seen-ledger --------------------
// The crashed process ALREADY writes crash_<ts>_<seq>.{dmp,log} + mod list to
// <exe>/crashlogs (issue #124 CrashHandler VEH - the robust catch-all that fires
// even when the fault unwinds through a noexcept frame into std::terminate and so
// NEVER reaches CrossPlatform::crashDump). The next launch therefore discovers a
// crash from EITHER the crashDump marker (classic, rich) OR an unseen crashlogs
// entry (the VEH path). A per-user-folder seen-ledger (crash-seen.json) dedups:
// BUNDLE and NEVER mark seen, NOT NOW leaves it unseen. First-run rule (least-
// surprising): the ledger stamps its creation time as a baseline and only entries
// NEWER than it are ever offered, so pre-existing / pre-feature crashlogs never
// retro-nag.

std::string crashSeenLedgerPath() { return Options::getUserFolder() + "crash-seen.json"; }

// Load the ledger; CREATE it (baseline = now, empty seen) if absent. Never throws.
void loadOrCreateSeenLedger(time_t& baseline, std::set<std::string>& seen)
{
	baseline = 0; seen.clear();
	std::string blob;
	if (readTailBinary(crashSeenLedgerPath(), 0, blob) && !blob.empty())
	{
		std::istringstream ss(blob);
		Json::CharReaderBuilder b; Json::Value root; std::string errs;
		if (Json::parseFromStream(b, ss, &root, &errs) && root.isObject())
		{
			baseline = (time_t)root.get("baseline", 0).asInt64();
			const Json::Value& arr = root["seen"];
			if (arr.isArray())
				for (const auto& v : arr) seen.insert(v.asString());
			return;
		}
	}
	baseline = time(nullptr); // fresh: pre-existing crashlogs (older) are never offered
	Json::Value root;
	root["baseline"] = Json::Value::Int64((int64_t)baseline);
	root["seen"] = Json::Value(Json::arrayValue);
	CrossPlatform::writeFile(crashSeenLedgerPath(), root.toStyledString());
}

void crashlogAddSeen(const std::string& dmpBasename)
{
	if (dmpBasename.empty()) return;
	time_t baseline; std::set<std::string> seen;
	loadOrCreateSeenLedger(baseline, seen);
	seen.insert(dmpBasename);
	Json::Value root;
	root["baseline"] = Json::Value::Int64((int64_t)baseline);
	Json::Value arr(Json::arrayValue);
	for (const auto& s : seen) arr.append(s);
	root["seen"] = arr;
	CrossPlatform::writeFile(crashSeenLedgerPath(), root.toStyledString());
}

std::string crashBasename(const std::string& path)
{
	size_t s = path.find_last_of("/\\");
	return (s == std::string::npos) ? path : path.substr(s + 1);
}

// The shared seq token = the last '_'-delimited field before the extension (the
// .dmp and its .log share it; they differ only in the ms part of the timestamp).
std::string crashlogSeq(const std::string& name)
{
	size_t dot = name.find_last_of('.');
	std::string stem = (dot == std::string::npos) ? name : name.substr(0, dot);
	size_t us = stem.find_last_of('_');
	return (us == std::string::npos) ? std::string() : stem.substr(us + 1);
}

// crash_YYYYMMDD_HHMMSS_mmm_seq.ext -> "YYYYMMDD_HHMMSS" (zip name / info ts).
std::string crashlogTsToken(const std::string& name)
{
	static const std::string pre = "crash_";
	if (name.compare(0, pre.size(), pre) != 0 || name.size() < pre.size() + 15) return std::string();
	return name.substr(pre.size(), 15);
}

// Newest crash_*.dmp basename by mtime (or empty) - used to dedup the marker's pair.
std::string crashlogNewestDmp()
{
	const std::string dir = ::CrashHandler::logDirectory();
	if (dir.empty()) return std::string();
	std::string best; time_t bestT = 0;
	for (const auto& e : CrossPlatform::getFolderContents(dir, "dmp"))
	{
		if (std::get<1>(e)) continue;
		const std::string& nm = std::get<0>(e);
		if (nm.compare(0, 6, "crash_") != 0) continue;
		time_t tm = std::get<2>(e);
		if (best.empty() || tm > bestT) { best = nm; bestT = tm; }
	}
	return best;
}

// The crash_*.<ext> file that belongs to the crash_* file `name` written at `time`: the same seq, nearest mtime.
// Its full path, or empty.
std::string crashlogPartner(const std::string& name, time_t time, const char* ext)
{
	const std::string dir = ::CrashHandler::logDirectory();
	const std::string seqWanted = crashlogSeq(name);
	std::string best; time_t bestDiff = 0;
	for (const auto& e : CrossPlatform::getFolderContents(dir, ext))
	{
		if (std::get<1>(e)) continue;
		const std::string& nm = std::get<0>(e);
		if (nm.compare(0, 6, "crash_") != 0) continue;
		if (crashlogSeq(nm) != seqWanted) continue;
		time_t tm = std::get<2>(e);
		time_t diff = (tm > time) ? (tm - time) : (time - tm);
		if (best.empty() || diff < bestDiff) { best = nm; bestDiff = diff; }
	}
	return best.empty() ? std::string() : dir + "/" + best;
}

// The mtime of a file in the crash-log folder, 0 when it is not there.
time_t crashlogTime(const std::string& name, const char* ext)
{
	for (const auto& e : CrossPlatform::getFolderContents(::CrashHandler::logDirectory(), ext))
		if (!std::get<1>(e) && std::get<0>(e) == name)
			return std::get<2>(e);
	return 0;
}

// The first error's dump (a file name) that the crash log at `logPath` names as the ending error's
// (CrashHandler::ENDED_LINE), or empty.
std::string crashlogFirstError(const std::string& logPath)
{
	std::string text;
	if (logPath.empty() || !readTailBinary(logPath, 64 * 1024, text)) return std::string();
	const std::string line = ::CrashHandler::ENDED_LINE;
	const size_t at = text.rfind(line);
	if (at == std::string::npos) return std::string();
	const size_t from = at + line.size();
	const std::string name = text.substr(from, text.find_first_of("\r\n", from) - from);
	return (name.compare(0, 6, "crash_") == 0 && name.find_first_of("/\\") == std::string::npos) ? name : std::string();
}

/// The crash files of one run, full paths. A run that survived an error before the one that ended it has two pairs.
struct CrashFiles
{
	std::string dmp, log;           // the error that ended the game, or the run's only one
	std::string firstDmp, firstLog; // the earlier one, empty when there was none
};

/// All crash files of the run that wrote @a dmpPath and its log @a logPath, whichever of the two errors they are of.
/// `dmp` is empty when the ending error got a log and no dump.
CrashFiles crashFilesOfRun(const std::string& dmpPath, const std::string& logPath)
{
	CrashFiles files;
	files.dmp = dmpPath;
	files.log = logPath;
	const std::string dir = ::CrashHandler::logDirectory();
	const std::string first = crashlogFirstError(logPath);
	if (!first.empty())
	{
		const time_t firstTime = crashlogTime(first, "dmp");
		if (firstTime != 0)
		{
			files.firstDmp = dir + "/" + first;
			files.firstLog = crashlogPartner(first, firstTime, "log");
		}
		return files;
	}
	// this may be the first error's dump: look for a later log that names it
	const std::string name = crashBasename(dmpPath);
	const time_t since = crashlogTime(name, "dmp");
	for (const auto& e : CrossPlatform::getFolderContents(dir, "log"))
	{
		const std::string& nm = std::get<0>(e);
		if (std::get<1>(e) || std::get<2>(e) < since || nm.compare(0, 6, "crash_") != 0) continue;
		if (crashlogFirstError(dir + "/" + nm) != name) continue;
		files.firstDmp = dmpPath;
		files.firstLog = logPath;
		files.log = dir + "/" + nm;
		files.dmp = crashlogPartner(nm, std::get<2>(e), "dmp");
		if (!files.dmp.empty() && crashlogTime(crashBasename(files.dmp), "dmp") < since)
			files.dmp.clear(); // an older run's file with the same number
		break;
	}
	return files;
}

/// The `firstError` object of the crash report's info file, null when the run had one error.
Json::Value firstErrorInfo(const CrashFiles& files)
{
	if (files.firstDmp.empty()) return Json::Value();
	Json::Value v(Json::objectValue);
	v["dump"] = files.firstDmp;
	v["log"] = files.firstLog;
	v["files"] = "first-error.dmp and first-error-log.txt are of an earlier error of the same run, which the game survived; "
		"crash.dmp and crash-log.txt are of the error that ended it";
	if (files.dmp.empty())
		v["noCrashDump"] = "the dump of the error that ended the game could not be written";
	return v;
}

/// Adds the earlier error's pair to a crash report: names that say which error they are of.
void addFirstErrorMembers(std::vector<std::pair<std::string, std::string> >& members, const CrashFiles& files)
{
	if (files.firstDmp.empty()) return;
	std::string blob;
	if (readTailBinary(files.firstDmp, 0, blob))
		members.push_back(std::make_pair(std::string("first-error.dmp"), blob));
	else Log(LOG_WARNING) << "[COOP] crash report: could not read dump " << files.firstDmp;
	if (!files.firstLog.empty() && readTailBinary(files.firstLog, DESYNC_LOG_TAIL_BYTES, blob))
		members.push_back(std::make_pair(std::string("first-error-log.txt"), scrubReportText(blob)));
}

/// Takes the ending error's dump out of a report that holds two, and says so in its info file. False when it holds one.
bool leaveOutCrashDump(std::vector<std::pair<std::string, std::string> >& members)
{
	size_t info = members.size(), crash = members.size(), first = members.size();
	for (size_t i = 0; i < members.size(); ++i)
	{
		if (members[i].first == "crash-info.json") info = i;
		else if (members[i].first == "crash.dmp") crash = i;
		else if (members[i].first == "first-error.dmp") first = i;
	}
	if (info == members.size() || crash == members.size() || first == members.size()) return false;
	std::istringstream ss(members[info].second);
	Json::CharReaderBuilder b; Json::Value root; std::string errs;
	if (Json::parseFromStream(b, ss, &root, &errs) && root.isObject())
	{
		root["crash"]["firstError"]["noCrashDump"] = "crash.dmp is left out: with both dumps the report is larger than 20 MiB";
		members[info].second = root.toStyledString();
	}
	members.erase(members.begin() + crash);
	return true;
}

long long fileBytes(const std::string& path)
{
	SDL_RWops* rw = SDL_RWFromFile(path.c_str(), "rb");
	if (!rw) return 0;
	const long long size = SDL_RWseek(rw, 0, SEEK_END);
	SDL_RWclose(rw);
	return size;
}

// Newest crash_*.dmp with mtime > baseline and basename NOT in seen; pair its .log
// by matching seq + nearest mtime. Fills paths + ts token. Never throws here.
bool findNewestUnseenCrashlog(std::string& dmpPath, std::string& logPath, std::string& tsToken)
{
	dmpPath.clear(); logPath.clear(); tsToken.clear();
	const std::string dir = ::CrashHandler::logDirectory();
	if (dir.empty()) return false;
	time_t baseline; std::set<std::string> seen;
	loadOrCreateSeenLedger(baseline, seen);
	std::string bestName; time_t bestT = 0;
	for (const auto& e : CrossPlatform::getFolderContents(dir, "dmp"))
	{
		if (std::get<1>(e)) continue;
		const std::string& nm = std::get<0>(e);
		if (nm.compare(0, 6, "crash_") != 0) continue;
		time_t tm = std::get<2>(e);
		if (tm <= baseline) continue;   // first-run / pre-feature guard
		if (seen.count(nm)) continue;   // already handled
		// two dumps of one run can have the same second: the name holds the milliseconds
		if (bestName.empty() || tm > bestT || (tm == bestT && nm > bestName)) { bestName = nm; bestT = tm; }
	}
	if (bestName.empty()) return false;
	dmpPath = dir + "/" + bestName;
	tsToken = crashlogTsToken(bestName);
	logPath = crashlogPartner(bestName, bestT, "log");
	return true;
}

// Shared tail of both bundle paths: write the zip, then the report flow (CoopReport::raise) asks, sends or tells.
bool emitCrashBundle(Game* game, std::vector<std::pair<std::string, std::string> > members, bool twoErrors,
					 const std::string& tsFile, const std::string& exception,
					 const std::string& version, const std::string& timestamp)
{
	const std::string dir = Options::getUserFolder() + "crash-reports/";
	if (!CrossPlatform::folderExists(dir)) CrossPlatform::createFolder(dir);
	if (!CrossPlatform::folderExists(dir))
	{
		Log(LOG_ERROR) << "[COOP] crash report: cannot create " << dir;
		return false;
	}
	const std::string tsF = tsFile.empty() ? crashTimeString("%Y%m%d-%H%M%S") : tsFile;
	const std::string path = newReportPath(dir, "crash-" + tsF + ".zip");
	bool written = writeZipArchive(path, members);
	if (written && fileBytes(path) > CoopReport::MAX_REPORT_BYTES && leaveOutCrashDump(members))
	{
		Log(LOG_WARNING) << "[COOP] crash report: too large with two dumps, crash.dmp left out";
		written = writeZipArchive(path, members);
	}
	if (!written)
	{
		Log(LOG_ERROR) << "[COOP] crash report: failed to write " << path;
		return false;
	}
	Log(LOG_INFO) << "[COOP] crash report written to " << path
				  << " (" << (int)members.size() << " members)";
	if (game && game->getLanguage())
	{
		const std::string issueBase =
			"https://github.com/OpenXcom-Coop/OpenXcom-Coop-Mod/issues/new";
		const std::string title = "[coop crash] " + exception + " " + version;
		std::ostringstream body;
		body << "OpenXcom crashed and the next launch bundled the details.\n\n";
		body << "  version:   " << version << "\n";
		body << "  exception: " << exception << "\n";
		body << "  timestamp: " << timestamp << "\n\n";
		// the file name only: the full path names the player's folders, and this text is posted publicly
		body << "Please ATTACH the crash zip (do not paste it) to this issue:\n";
		body << "  crash-reports/" << crashBasename(path) << "\n\n";
		body << "(auto-generated by the co-op crash reporter; " << (twoErrors ? "dumps, logs" : "dump, log")
			 << " + system info are in the zip)\n";
		CoopReport::Report report;
		report.kind = CoopReport::Kind::Crash;
		report.zipPath = path;
		report.githubUrl = issueBase + "?title=" + desyncUrlEncode(title) +
			"&body=" + desyncUrlEncode(body.str()) +
			"&template=bug_report.md"; // the "Report a problem" template in .github/ISSUE_TEMPLATE
		CoopReport::raise(game, report);
	}
	return true;
}

const char* const CRASH_SESSION_LOG_PREFIX = "crash-session-";

/// <user folder>/crash-session-<the dump's file name without its extension>.log
std::string crashSessionLogPath(const std::string& dmpPath)
{
	std::string name = crashBasename(dmpPath);
	const size_t dot = name.find_last_of('.');
	if (dot != std::string::npos)
		name.erase(dot);
	return Options::getUserFolder() + CRASH_SESSION_LOG_PREFIX + name + ".log";
}

/// the dump of the crash this launch will offer to report, or empty: the marker's when it names
/// files that exist, else the newest unseen crash log's (the order maybeReportPreviousCrash uses)
std::string pendingCrashDump()
{
	const std::string markerPath = Options::getUserFolder() + "crash-pending.json";
	std::string dump, log, version, exception, timestamp;
	if (CrossPlatform::fileExists(markerPath)
		&& parseCrashMarker(markerPath, dump, log, version, exception, timestamp)
		&& !dump.empty() && CrossPlatform::fileExists(dump)
		&& !log.empty() && CrossPlatform::fileExists(log))
		return dump;
	std::string dmpPath, logPath, tsToken;
	if (findNewestUnseenCrashlog(dmpPath, logPath, tsToken))
		return dmpPath;
	return std::string();
}

/// This machine's campaign save as text, for a campaign desync report (empty when it cannot be written).
std::string worldSaveTextForReport(Game* game)
{
	if (!game || !game->getSavedGame() || !game->getMod())
		return std::string();
	const std::string key = "coop_desync_report_world";
	game->getSavedGame()->saveCoopToMemory(key, game->getMod(), key);
	std::lock_guard<std::mutex> lock(connectionTCP::coopFilesMutex);
	auto& files = connectionTCP::getServerOwner() ? connectionTCP::coopFilesHost : connectionTCP::coopFilesClient;
	auto it = files.find(key);
	if (it == files.end())
		return std::string();
	std::string text = std::move(it->second);
	files.erase(it);
	return text;
}

/// <user folder>/desync-reports/campaign-desync-<timestamp>.zip, patterned on writeDesyncBundle; empty on failure.
std::string writeWorldDesyncBundle(Game* game, const Json::Value& checksums, const char* role, const std::string& reportId,
	int seat)
{
	try
	{
		const std::string dir = Options::getUserFolder() + "desync-reports/";
		if (!CrossPlatform::folderExists(dir))
			CrossPlatform::createFolder(dir);
		if (!CrossPlatform::folderExists(dir))
		{
			Log(LOG_ERROR) << "[SHARED] campaign desync report: cannot create " << dir;
			return std::string();
		}
		const std::string path = newReportPath(dir, "campaign-desync-" + desyncTimeString() + ".zip");

		Json::Value info(Json::objectValue);
		addReportContext(info, "desync");
		Json::Value d(Json::objectValue);
		d["kind"] = "campaign";
		d["role"] = role ? role : "client";
		d["seat"] = seat; // the player whose copy was wrong
		if (!reportId.empty())
			d["reportId"] = reportId;
		d["checksums"] = checksums;
		scrubReportJson(d);
		info["desync"] = d;

		std::vector<std::pair<std::string, std::string>> members;
		members.push_back(std::make_pair(std::string("desync-info.json"), info.toStyledString()));
		const std::string logTail = readLogTail(256 * 1024);
		if (!logTail.empty())
			members.push_back(std::make_pair(std::string("openxcom.log"), scrubReportText(logTail)));
		const std::string world = worldSaveTextForReport(game);
		if (!world.empty())
			members.push_back(std::make_pair(std::string("campaign-") + (role ? role : "client") + ".sav", scrubReportText(world)));
		else
			Log(LOG_WARNING) << "[SHARED] campaign desync report: no campaign save (" << path << ")";

		if (!writeZipArchive(path, members))
		{
			Log(LOG_ERROR) << "[SHARED] campaign desync report: failed to write " << path;
			return std::string();
		}
		Log(LOG_ERROR) << "[SHARED] campaign desync report written to " << path;
		return path;
	}
	catch (const std::exception& e)
	{
		Log(LOG_ERROR) << "[SHARED] campaign desync report failed: " << e.what();
	}
	catch (...)
	{
		Log(LOG_ERROR) << "[SHARED] campaign desync report failed";
	}
	return std::string();
}

} // namespace

bool reportWorldDesync(Game* game, const Json::Value& checksums, const char* role, const std::string& reportId, int now,
	int seat)
{
	if (seat < 0 && CoopPlayers::mySeat() > 0)
		seat = CoopPlayers::mySeat(); // a client reports its own copy
	const std::string path = writeWorldDesyncBundle(game, checksums, role, reportId, seat);
	if (path.empty())
		return false;
	std::ostringstream body;
	body << "A co-op campaign desync was detected.\n\n";
	if (!reportId.empty())
		body << "  desync id: " << reportId << "\n\n";
	// the file name only: the full path names the player's folders, and this text is posted publicly
	body << "Please ATTACH the diagnostic zip (do not paste it) to this issue:\n";
	body << "  desync-reports/" << crashBasename(path) << "\n\n";
	body << "(auto-generated by the co-op desync reporter; log, campaign save and context are in the zip)\n";
	CoopReport::Report r;
	r.kind = CoopReport::Kind::WorldDesync;
	r.zipPath = path;
	r.reportId = reportId;
	r.seat = seat;
	if (seat > 0 && seat != CoopPlayers::mySeat())
		r.player = CoopNames::ofSeats(game->getLanguage(), { seat });
	r.githubUrl = std::string("https://github.com/OpenXcom-Coop/OpenXcom-Coop-Mod/issues/new?title=")
		+ desyncUrlEncode("[coop desync] campaign") + "&body=" + desyncUrlEncode(body.str())
		+ "&template=bug_report.md"; // the "Report a problem" template in .github/ISSUE_TEMPLATE
	// over once this machine has left the campaign (the main menu)
	CoopReport::setPending(r, [game] { return game->getSavedGame() == nullptr; });
	if (now == 0)
		CoopReport::raisePending(game, CoopReport::Kind::WorldDesync, false, seat);
	else if (now > 0)
		CoopReport::settlePending(CoopReport::Kind::WorldDesync, true, seat);
	return true;
}

// ---- next-launch crash reporter --------------------------------------
// The dying process wrote only a marker (CrossPlatform::crashDump). These run at
// the NEXT launch from the main-menu altitude. Best-effort by contract: every
// path logs and continues, and only a SUCCESSFUL bundle deletes the marker.

void deleteCrashMarkerFile(const std::string& markerPath)
{
	try
	{
		if (!markerPath.empty() && CrossPlatform::fileExists(markerPath))
			CrossPlatform::deleteFile(markerPath);
	}
	catch (...) {}
}

void markCrashlogSeenPath(const std::string& dmpPath)
{
	try { crashlogAddSeen(crashBasename(dmpPath)); } catch (...) {}
}

bool bundleCrashReportFromMarker(Game* game, const std::string& markerPath)
{
	try
	{
		std::string dump, log, version, exception, timestamp;
		CrashFiles files; // coop: filled in for a run with two errors only
		if (!parseCrashMarker(markerPath, dump, log, version, exception, timestamp, &files.firstDmp, &files.log))
		{
			Log(LOG_WARNING) << "[COOP] crash report: marker unreadable, ignoring: " << markerPath;
			deleteCrashMarkerFile(markerPath);
			return false;
		}
		if (dump.empty() || !CrossPlatform::fileExists(dump) ||
			log.empty()  || !CrossPlatform::fileExists(log))
		{
			Log(LOG_WARNING) << "[COOP] crash report: marker names missing files, ignoring";
			deleteCrashMarkerFile(markerPath);
			return false;
		}
		// the crashed session's own log, kept at this launch's start (keepCrashedSessionLog);
		// without it, the log the marker names, which this launch has already restarted
		const std::string kept = crashSessionLogPath(dump);
		const bool haveKept = CrossPlatform::fileExists(kept);
		files.dmp = dump;
		if (!files.firstDmp.empty())
		{
			const std::string first = crashBasename(files.firstDmp);
			files.firstLog = crashlogPartner(first, crashlogTime(first, "dmp"), "log");
		}
		std::vector<std::pair<std::string, std::string> > members;
		members.push_back(std::make_pair(std::string("crash-info.json"),
			buildCrashInfo(game, "crashdump-marker", dump, log, haveKept ? kept : std::string(),
				version, exception, timestamp, firstErrorInfo(files))));
		std::string blob;
		if (readTailBinary(dump, 0, blob))
			members.push_back(std::make_pair(std::string("crash.dmp"), blob));
		else Log(LOG_WARNING) << "[COOP] crash report: could not read dump " << dump;
		if (!files.log.empty() && readTailBinary(files.log, DESYNC_LOG_TAIL_BYTES, blob))
			members.push_back(std::make_pair(std::string("crash-log.txt"), scrubReportText(blob)));
		addFirstErrorMembers(members, files);
		if (readTailBinary(haveKept ? kept : log, DESYNC_LOG_TAIL_BYTES, blob))
			members.push_back(std::make_pair(std::string("openxcom.log"), scrubReportText(blob)));
		else Log(LOG_WARNING) << "[COOP] crash report: could not read log " << log;

		const std::string tsFile = timestamp.empty() ? std::string() : timestamp;
		if (!emitCrashBundle(game, members, !files.firstDmp.empty(), tsFile, exception, version, timestamp))
			return false; // keep the marker; retry next launch
		deleteCrashMarkerFile(markerPath);   // SUCCESS: the marker is spent
		crashlogAddSeen(crashlogNewestDmp()); // and dedup its paired VEH crashlog
		if (!files.firstDmp.empty()) // both pairs are in this report: neither is a crash of its own
		{
			crashlogAddSeen(crashBasename(files.firstDmp));
			crashlogAddSeen(crashBasename(dump));
		}
		return true;
	}
	catch (const std::exception& e) { Log(LOG_ERROR) << "[COOP] crash report failed: " << e.what(); }
	catch (...) { Log(LOG_ERROR) << "[COOP] crash report failed"; }
	return false;
}

// BUNDLE on a VEH crashlog (issue #124): the crash artifacts already exist on
// disk - zip the dump + the #124 crash-log (stack + mod list) + the openxcom.log
// tail + a system-info json (source=veh-crashlog, ts from the filename; the exact
// exception code is inside crash-log.txt). Marks the .dmp basename seen on success.
// A run that survived an error before the one that ended it has two pairs: both go in, both are marked.
bool bundleCrashReportFromCrashlog(Game* game, const std::string& dmpPath, const std::string& logPath)
{
	try
	{
		if (dmpPath.empty() || !CrossPlatform::fileExists(dmpPath))
		{
			Log(LOG_WARNING) << "[COOP] crash report: crashlog dump gone, marking seen: " << dmpPath;
			markCrashlogSeenPath(dmpPath);
			return false;
		}
		const std::string version = std::string(OPENXCOM_VERSION_SHORT) + OPENXCOM_VERSION_GIT;
		const std::string exception = "(see crash-log.txt)";
		const std::string tsToken = crashlogTsToken(crashBasename(dmpPath));
		const std::string kept = crashSessionLogPath(dmpPath); // as in bundleCrashReportFromMarker
		const bool haveKept = CrossPlatform::fileExists(kept);
		const CrashFiles files = crashFilesOfRun(dmpPath, logPath);
		std::vector<std::pair<std::string, std::string> > members;
		members.push_back(std::make_pair(std::string("crash-info.json"),
			buildCrashInfo(game, "veh-crashlog", files.dmp, files.log, haveKept ? kept : std::string(),
				version, exception, tsToken, firstErrorInfo(files))));
		std::string blob;
		if (!files.dmp.empty() && readTailBinary(files.dmp, 0, blob))
			members.push_back(std::make_pair(std::string("crash.dmp"), blob));
		else Log(LOG_WARNING) << "[COOP] crash report: could not read dump " << files.dmp;
		if (!files.log.empty() && readTailBinary(files.log, DESYNC_LOG_TAIL_BYTES, blob))
			members.push_back(std::make_pair(std::string("crash-log.txt"), scrubReportText(blob)));
		addFirstErrorMembers(members, files);
		if (readTailBinary(haveKept ? kept : CrossPlatform::getLogFileName(), DESYNC_LOG_TAIL_BYTES, blob))
			members.push_back(std::make_pair(std::string("openxcom.log"), scrubReportText(blob)));

		if (!emitCrashBundle(game, members, !files.firstDmp.empty(), tsToken, exception, version, tsToken))
			return false; // leave it unseen -> retry next launch
		markCrashlogSeenPath(dmpPath);
		if (!files.firstDmp.empty())
		{
			markCrashlogSeenPath(files.firstDmp);
			markCrashlogSeenPath(files.dmp);
		}
		return true;
	}
	catch (const std::exception& e) { Log(LOG_ERROR) << "[COOP] crash report failed: " << e.what(); }
	catch (...) { Log(LOG_ERROR) << "[COOP] crash report failed"; }
	return false;
}

void maybeReportPreviousCrash(Game* game)
{
	try
	{
		// Source 1 (preferred, rich): the classic crashDump marker.
		const std::string markerPath = Options::getUserFolder() + "crash-pending.json";
		if (CrossPlatform::fileExists(markerPath))
		{
			std::string dump, log, version, exception, timestamp;
			if (!parseCrashMarker(markerPath, dump, log, version, exception, timestamp))
			{
				Log(LOG_WARNING) << "[COOP] crash marker unreadable, deleting: " << markerPath;
				deleteCrashMarkerFile(markerPath); // then fall through to the crashlogs scan
			}
			else if (!dump.empty() && CrossPlatform::fileExists(dump) &&
					 !log.empty()  && CrossPlatform::fileExists(log))
			{
				if (!game || !game->getLanguage()) return; // no UI; leave the marker
				Log(LOG_INFO) << "[COOP] previous crash detected (marker, " << exception << ")";
				// coop: the report zip is written now (the marker is spent with it), then asked, sent or told
				// by the player's setting (issue #253); a zip that cannot be written leaves the marker for next launch
				bundleCrashReportFromMarker(game, markerPath);
				return;
			}
			else
			{
				Log(LOG_INFO) << "[COOP] crash marker names missing files, deleting";
				deleteCrashMarkerFile(markerPath); // fall through to the scan
			}
		}
		// Source 2 (robust catch-all): an unseen issue-#124 VEH crashlog. The
		// ledger's baseline keeps this O(small) and never retro-nags about old ones.
		std::string dmpPath, logPath, tsToken;
		if (findNewestUnseenCrashlog(dmpPath, logPath, tsToken))
		{
			if (!game || !game->getLanguage()) return;
			Log(LOG_INFO) << "[COOP] previous crash detected (crashlog " << dmpPath << ")";
			bundleCrashReportFromCrashlog(game, dmpPath, logPath); // coop: as the marker's, above
		}
	}
	catch (const std::exception& e)
	{
		Log(LOG_ERROR) << "[COOP] crash reporter startup check failed: " << e.what();
	}
	catch (...)
	{
		Log(LOG_ERROR) << "[COOP] crash reporter startup check failed";
	}
}

void keepCrashedSessionLog()
{
	try
	{
		const std::string dir = Options::getUserFolder();
		const std::string log = dir + "openxcom.log";
		const std::string dump = pendingCrashDump();
		const std::string keep = dump.empty() ? std::string() : crashSessionLogPath(dump);
		// one kept log at most: any other belongs to a crash already reported, declined or gone
		const std::string prefix = CRASH_SESSION_LOG_PREFIX;
		for (const auto& entry : CrossPlatform::getFolderContents(dir, "log"))
		{
			const std::string& name = std::get<0>(entry);
			if (std::get<1>(entry) || name.compare(0, prefix.size(), prefix) != 0 || dir + name == keep)
				continue;
			CrossPlatform::deleteFile(dir + name);
		}
		// the first launch after the crash still finds the crashed session's log in openxcom.log;
		// a later one (the player chose NOT NOW) finds it already kept
		if (keep.empty() || CrossPlatform::fileExists(keep) || !CrossPlatform::fileExists(log))
			return;
		if (CrossPlatform::moveFile(log, keep))
			Log(LOG_INFO) << "[COOP] crash report: kept the crashed session's log as " << keep;
		else
			Log(LOG_WARNING) << "[COOP] crash report: could not keep the crashed session's log as " << keep;
	}
	catch (...)
	{
	}
}

} // namespace SharedEcon
} // namespace OpenXcom
