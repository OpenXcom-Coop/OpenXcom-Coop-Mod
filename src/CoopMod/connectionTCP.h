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

#include <iostream>
#include <fstream>
#include <thread>
#include <vector>
#include <array>
#include <atomic>
#include <cstdint>
#include <cstdio>
#include <map>
#include <string>
#include <set>
#include <unordered_map>
#include <unordered_set>
#include <utility>

#include <filesystem>
#include <cctype> // std::isdigit
#include <mutex>

#include <deque>
#include <functional>

#include <json/json.h>

#include <SDL_net.h>

#include "ServerList.h"
#include "LobbyMenu.h"

#include "CoopState.h"
#include "CoopVoteRule.h"
#include "Profile.h"
#include "ChatMenu.h"

#include "../Engine/Options.h"

#include "../Savegame/Ufo.h"
#include "../Mod/RuleInventory.h"

#include "CrashHandler.h" // coop


#include <algorithm> // clamp, minmax
#include <cmath>     // round
#include <optional>

#ifdef _WIN32
#include <windows.h>
#endif

inline void DebugLog(const std::string& msg)
{
#ifdef _WIN32
	OutputDebugStringA(msg.c_str());
#else
	std::fprintf(stderr, "%s\n", msg.c_str());
#endif

	if (OpenXcom::Options::logInfoToFile && OpenXcom::Options::debugMode)
	{
		CrashHandler::log(msg);
	}

}

inline void DebugLog(const char* msg)
{
	DebugLog(std::string(msg));
}

// Bounded ring buffer of std::string slots. NOTE: despite the name, this is NOT
// single-producer/single-consumer in this codebase. g_txQ/g_rxQ each have 3+
// producers and 2+ consumers (main thread, network thread, loopData thread, UDP
// thread, plus clearNetworkSessionQueues). Concurrent buf[] std::string moves on
// the same slot double-free the heap (the crash mis-symbolized as SDL_FreeRW). So
// every operation is serialized by an internal mutex that covers the buf[] move,
// not just the cursor. The name is kept to avoid churn at ~40 call sites.
template <size_t N>
struct SPSCQueue
{
	std::array<std::string, N> buf{};
	size_t head{0}; // producer writes (guarded by m)
	size_t tail{0}; // consumer reads  (guarded by m)
	mutable std::mutex m;

	bool push(std::string&& s)
	{
		std::lock_guard<std::mutex> lk(m);
		size_t n = (head + 1) % N;
		if (n == tail)
			return false; // full
		buf[head] = std::move(s);
		head = n;
		return true;
	}

	bool pop(std::string& out)
	{
		std::lock_guard<std::mutex> lk(m);
		if (tail == head)
			return false; // empty
		out = std::move(buf[tail]);
		tail = (tail + 1) % N;
		return true;
	}

	bool empty() const
	{
		std::lock_guard<std::mutex> lk(m);
		return tail == head;
	}

	bool full() const
	{
		std::lock_guard<std::mutex> lk(m);
		return ((head + 1) % N) == tail;
	}
};

// The received messages. It grows instead of refusing one: the other machine counts a message that arrived here as
// delivered and never sends it again, so one thrown away here (a game that stood still while more than a fixed number
// came in) was lost for good, and with it a step of the running battle.
struct RxQueue
{
	std::deque<std::string> buf;
	mutable std::mutex m;

	bool push(std::string&& s)
	{
		std::lock_guard<std::mutex> lk(m);
		buf.push_back(std::move(s));
		return true;
	}

	bool pop(std::string& out)
	{
		std::lock_guard<std::mutex> lk(m);
		if (buf.empty())
			return false;
		out = std::move(buf.front());
		buf.pop_front();
		return true;
	}
};

namespace OpenXcom
{

// Shared network queues used by both connectionTCP and connectionUDP.
// Definitions must exist exactly once in a .cpp file, normally connectionTCP.cpp:
extern SPSCQueue<1024> g_txQ;
extern RxQueue g_rxQ;
extern int tcp_port;

/// Reads a port that a player typed or a file holds. False unless the text is a whole number from 1 to 65535.
bool parsePort(const std::string& text, uint16_t& outPort);
/// The text that stands in the ADD SERVER window's address field until the player types one.
extern const char* const ADDRESS_PLACEHOLDER;
/// Whether a player typed anything as an address. An unknown name is found out when the game connects.
bool isHostAddress(const std::string& text);

// Count of packets dropped because the TX queue was full (test harness reads
// this via the coop_stats command to detect the "TX queue full" backlog bug).
extern std::atomic<uint64_t> g_txDropCount;

// ===== Geoscape sync conflation slot =====
// The two GeoscapeState::think() heartbeats are full-state, last-write-wins
// snapshots. Instead of FIFO-queuing every per-frame copy onto g_txQ (which
// overflows on a slow link), each channel keeps a single overwrite slot; the
// send thread emits the freshest one at whatever rate the link drains, so a slow
// link never builds a backlog. The senders hand over a snapshot when it changed
// (or its keepalive is due), not once per main-loop pass.
// coop: SNAP_EQUIP_PTR = the co-op partner's mouse pointer on
// the pre-battle equip screen (`bt_equip_ptr`; last write wins, never the FIFO, never hashed).
// SNAP_GEO_CURSOR = this player's mouse on a globe screen (`geo_cursor`, CoopGeoCursor; the same rules).
enum CoopSnapSlot { SNAP_GEO_POSITIONS = 0, SNAP_GEO_TIME = 1, SNAP_DOGFIGHT = 2, SNAP_EQUIP_PTR = 3, SNAP_GEO_CURSOR = 4, SNAP_COUNT };

// Overwrite the conflation slot with the newest snapshot (thread-safe).
void enqueueSnapshot(CoopSnapSlot slot, std::string&& s);

// True if any conflation slot has an unsent snapshot (send thread wake check).
bool anySnapshotDirty();

// Pop one dirty conflation slot as a raw (unframed) payload, clearing its dirty
// flag; returns false if none pending. Used by the UDP transport, whose datagram
// path sends whole messages (the TCP path uses drainSnapshotsInto, which frames).
bool popSnapshot(std::string& out);

// Existing name kept for compatibility: this only enqueues to g_txQ.
// It does not have to mean that the active transport is TCP.
void sendTCPPacketStaticData(std::string data);

// Single place for enqueue logic.
// Returns false if queue is full, so caller may log/drop/retry.
bool enqueueTx(std::string&& s);

// Clears shared TCP/UDP transport queues and the updateCoopTask hold queue.
// Call this when leaving a multiplayer session before starting a new one.
// @a resetAuthority defaults to true (the full
// reset, unchanged for every existing caller); connectionTCP::disconnectTCP's
// host branch and its UDP twin (handleUdpRemotePeerLost) are the ONLY
// callers that ever pass false, on the one mid-`Active`-battle peer-leave
// path where the co-op battle authority must survive the drop.
void clearNetworkSessionQueues(bool resetAuthority = true);
// The packet-queue half of clearNetworkSessionQueues() alone: no battle or session
// state. The UDP ping thread's partner loss on a CLIENT calls only this
// (handleUdpRemotePeerLost): the battle state is main-thread state that the main
// thread reads every frame without a lock, and the main thread's own teardown
// (disconnectTCP, from the "Server connection lost" dialog) resets it.
void clearNetworkTransportQueues();
// The second player's last message before it ends the connection is battle_leave (tellHostOfLeave). What the host has not read by the end can
// be lost with the connection, so the host's network thread answers it at once, and the player's game waits a moment for that answer.
// Network thread of a host: hands a message to the game thread, and answers a leave.
bool queueReceived(std::string&& message);
// Network thread of a client: true for the answer. It is not for the game thread.
bool isLeaveAnswer(const std::string& message);
// The connection to the second player has ended: reads its leave out of the messages that wait for the game thread, and drops the others in
// g_rxQ. Call it before the queues are cleared.
void readWaitingLeave();

class Game;
class Ufo;
class SavedGame;
class BattleUnit;
class SavedBattleGame;
class BattlescapeState;
class VoteMenu;
class ConfirmLandingState;
class ConfirmCydoniaState;
class NewBattleState;
class GeoscapeState;
class DebriefingState;
class Soldier;
class TextList;
class MissionSite;
class RuleResearch;
class Base;
class GeoscapeEvent;

// ===== Coop session lifecycle state =====

enum class CoopRole { None, Host, Client };

/**
 * Single owner of session-lifecycle state, replacing the scattered statics
 * that produced three flavors of the same missed/mis-ordered-reset bug.
 * Rules:
 *  - exactly TWO reset paths (resetSession / onClientDrop) - never clear
 *    fields ad hoc;
 *  - mutate through the named transitions where one fits, so every lifecycle
 *    change is searchable and logged (the encoding is the mirrored
 *    booleans below; every multi-field or cross-file write funnels through a
 *    named, logged transition - there is no separate phase enum to drift from);
 *  - mutate on the main thread. The network threads keep signaling through
 *    onConnect and the pump/teardown translate. (The thread-side role writes
 *    and the transport-glue mirrors that predate this struct are kept raw and
 *    commented.)
 */
struct CoopSession
{
	CoopRole role = CoopRole::None;

	// what the lobby is for: 0 = legacy/new-battle (ready dance),
	// 1 = new co-op campaign (START CAMPAIGN), 2 = resuming a co-op save
	int lobbyMode = 0;
	// a client has passed every join gate (roster, password) and is attached;
	// onConnect==1 only means "listening", so this is the real presence signal
	bool clientInLobby = false;
	// how many clients have been attached so far: tells one player from the next one, also under the same name
	unsigned clientsAttached = 0;
	// players/teams locked (campaign started, resume began, or legacy ready
	// dance completed)
	bool sessionLocked = false;
	// The player joins while a custom battle of its own is loaded. That battle ends when the host lets the player in
	// (coopLeaveOwnCustomBattle), so a join that fails before leaves it as it is.
	bool joinsOverOwnBattle = false;
	// the lobby UI has been dismissed - the session is considered live.
	// Defaults TRUE (historical isLobbyMenuClosed semantics: "no lobby open");
	// LobbyMenu's constructor clears it.
	bool lobbyClosed = true;
	// resume handshake: a client reported its world loaded (CoopState 62/64)
	bool resumeAck = false;
	// A resume snapshot may carry a live battle. Kept until the client confirms
	// that it adopted the combined authoritative world; legacy peers may still
	// use the separate battle-stream fallback.
	bool resumeBattlePending = false;
	// Names of clients that were actually SERVED a world with a live battle
	// this resume cycle. Only an eligible acker gets the battle offer.
	// Cleared together with resumeBattlePending.
	std::set<std::string> resumeBattleEligible;
	// set on clients when the host begins/resumes the campaign; releases the
	// "waiting for players" hold (CoopState 65)
	bool campaignBegun = false;
	// Custom Battle equipment gate. The host locks the selected craft before
	// either player may enter EQUIP CRAFT. The selected craft id then remains
	// authoritative for the lifetime of this multiplayer session.
	bool customBattleCraftLocked = false;
	int customBattleCraftId = -1;
	// CLIENT: this player has opened its EQUIP CRAFT on the locked craft, so its
	// craft's crew is the squad it chose for the host's craft (custom_battle_squad).
	bool customBattleSquadChosen = false;
	// A loaded Custom Battle is being re-hosted through a campaign-style lobby.
	// The existing tactical world stays paused on the host and is streamed only
	// after the host presses CONTINUE BATTLE.
	bool customBattleResumePending = false;
	// CONTINUE BATTLE was pressed and the saved battle is being adopted by the
	// client. The host stays behind WAIT_PLAYERS until the post-load COOP_READY
	// handshake re-arms battlescape roles/turns on both machines.
	bool customBattleResumeLoading = false;
	// issue #93: this client is rejoining a SKIRMISH (lobbyMode 0) session whose
	// battle is already running, so the battle blob it is about to load is a
	// REJOIN, not the start of a mission. One-shot: the load consumes it to send
	// the resume_ack that flips the host's freeze dialog to RESUME, and to hold
	// the client until the host presses it. The first battle of a skirmish loads
	// the very same blob key ("battleclient") and must not do either.
	bool skirmishRejoinPending = false;

	// --- named transitions (each logs; the log line is the lifecycle trace) ---
	void beginHosting();     // START HOST -> hosting a lobby, not locked yet (also over a campaign that was running)
	void beginJoining();     // client connecting to a host
	void clientAttached();   // a client passed every join gate
	void campaignStarted();  // players/teams locked (START / campaign_start / ready-dance done)
	void sessionLive();      // waiting dialogs released - play begins/resumes
	void freeze();           // a registered player dropped mid-session
	void setRole(CoopRole r);// main-thread role change (setServerOwner)

	// --- multi-field / cross-file lifecycle writes funnelled here ---
	void adoptResumeSave();          // a co-op save is loaded for resume (lobbyMode=2, unlock, clear ack)
	void adoptCustomBattleResume();  // loaded Custom Battle -> HostMenu/lobby, wait for CONTINUE BATTLE
	void finishCustomBattleResume(); // CONTINUE BATTLE accepted; future joins are live reconnects
	void beginCustomBattleResumeLoad(); // map transfer begun; post-load COOP_READY is owed
	void completeCustomBattleResumeLoad(); // post-load handshake reached its completion point
	void armResumeHandshake(bool hasBattle); // resume/rejoin: clear ack, arm battle phase-two if a battle is loaded
	void markLobbyOpen();            // the lobby UI opened (lobbyClosed=false)
	void markLobbyClosed();          // the lobby UI dismissed (lobbyClosed=true)
	void signalCampaignBegun();      // host began/resumed: release the client hold (campaignBegun=true)
	void consumeCampaignBegun();     // client consumed the release / cleared a stale one (campaignBegun=false)
	void lockCustomBattleCraft(int craftId); // freeze Custom Battle craft choice and unlock equipment UI

	// --- the ONLY reset paths ---
	void resetSession();     // full teardown / back to main menu
	void onClientDrop();     // host side: the campaign/lobby context survives
};

// Host-authoritative state for one multiplayer vote.
// Kept here because it is currently used only by connectionTCP and VoteMenu.
enum class VoteDecision
{
	Pending,
	Passed,
	Failed
};

/**
 * Host-authoritative state for one multiplayer vote.
 *
 * The ballot holds the seats that are asked and one answer for each of them. A strict majority is required:
 * 2/3 players, 3/4 players, 3/5 players, and so on.
 * ABORT and the final mission are the exception (needsEverybody): all have to say YES, no deadline, no countdown.
 */
class VoteSession
{
public:
	static constexpr int NOT_VOTED = CoopVoteRule::NO_ANSWER;
	static constexpr int VOTED_NO = CoopVoteRule::ANSWER_NO;
	static constexpr int VOTED_YES = CoopVoteRule::ANSWER_YES;

	bool active = false;
	bool finished = false;
	bool passed = false;
	std::uint64_t id = 0;
	std::string action;
	std::string title;
	std::string question;
	CoopVoteRule::Ballot ballot;
	CoopVoteRule::Rule rule = CoopVoteRule::Rule::Majority;
	int starterSeat = -1; // may be a player who is not asked
	// Host-snapshotted names, one per seat. The menu renders this copy instead
	// of asking each machine to reconstruct the roster independently.
	std::vector<std::string> playerNames;
	// The host owns the real deadline. Clients receive the remaining duration
	// and keep a local display deadline; vote_result remains authoritative.
	static constexpr std::uint32_t DEFAULT_TIMEOUT_MS = 30000;
	static constexpr std::uint32_t NO_DEADLINE_MS = 0xFFFFFFFFu; // VoteMenu's "no countdown" value
	static bool isAbortAction(const std::string &a) { return a == "abandon_mission"; }
	static bool isFinalMission(const std::string &a) { return a == "final_mission"; }
	/// Every player who is asked has to say YES, and the question waits for all of them.
	static bool needsEverybody(const std::string &a) { return isAbortAction(a) || isFinalMission(a); }
	std::uint32_t deadlineTicks = 0;
	bool noDeadline = false; // set by start(): a vote that needs everybody has no deadline and no countdown

	void clear()
	{
		active = false;
		finished = false;
		passed = false;
		id = 0;
		action.clear();
		title.clear();
		question.clear();
		ballot = CoopVoteRule::Ballot();
		rule = CoopVoteRule::Rule::Majority;
		starterSeat = -1;
		playerNames.clear();
		deadlineTicks = 0;
		noDeadline = false;
	}

	void start(
		std::uint64_t voteId,
		const std::string &voteAction,
		const std::string &voteTitle,
		const std::string &voteQuestion,
		const std::vector<int> &voterSeats,
		const std::vector<std::string> &seatNames,
		int starter,
		std::uint32_t timeoutMs = DEFAULT_TIMEOUT_MS)
	{
		clear();

		active = true;
		id = voteId;
		action = voteAction;
		title = voteTitle;
		question = voteQuestion;
		ballot = CoopVoteRule::Ballot(voterSeats);
		noDeadline = needsEverybody(voteAction);
		rule = noDeadline ? CoopVoteRule::Rule::AllYes : CoopVoteRule::Rule::Majority;
		starterSeat = starter;
		playerNames = seatNames;
		deadlineTicks = noDeadline ? 0 : SDL_GetTicks() + std::max<std::uint32_t>(1, timeoutMs);

		// Starting a vote is itself a YES vote. This lets any player request
		// the action without having to confirm it twice. A starter who is not asked has no vote.
		castVote(starterSeat, true);
	}

	/// False when @a seat is not asked or has voted already.
	bool castVote(int seat, bool yes)
	{
		return active && !finished && ballot.cast(seat, yes);
	}

	int totalPlayers() const { return static_cast<int>(ballot.voters.size()); }
	int requiredYesVotes() const { return ballot.needed(rule); }
	int yesVotes() const { return ballot.count(VOTED_YES); }
	int noVotes() const { return ballot.count(VOTED_NO); }

	/// The seats that are asked.
	std::vector<int> voters() const
	{
		std::vector<int> seats;
		for (const CoopVoteRule::Voter &voter : ballot.voters)
			seats.push_back(voter.seat);
		return seats;
	}

	/// One entry per seat, up to the last one that is asked. NOT_VOTED also for a seat that is not asked.
	std::vector<int> votesBySeat() const
	{
		std::vector<int> votes;
		for (const CoopVoteRule::Voter &voter : ballot.voters)
		{
			if (static_cast<int>(votes.size()) <= voter.seat)
				votes.resize(static_cast<std::size_t>(voter.seat) + 1, NOT_VOTED);
			votes[static_cast<std::size_t>(voter.seat)] = voter.answer;
		}
		return votes;
	}

	/// A client takes the answers the host sent.
	void setVotesBySeat(const std::vector<int> &votes)
	{
		for (CoopVoteRule::Voter &voter : ballot.voters)
		{
			const bool sent = voter.seat < static_cast<int>(votes.size());
			const int vote = sent ? votes[static_cast<std::size_t>(voter.seat)] : NOT_VOTED;
			voter.answer = vote == VOTED_YES || vote == VOTED_NO ? vote : NOT_VOTED;
		}
	}

	std::uint32_t remainingMilliseconds(std::uint32_t nowTicks = SDL_GetTicks()) const
	{
		if (!active || deadlineTicks == 0)
		{
			return 0;
		}

		// Signed subtraction is wrap-safe for deadlines less than 2^31 ms away.
		const std::int32_t remaining =
			static_cast<std::int32_t>(deadlineTicks - nowTicks);
		return remaining > 0 ? static_cast<std::uint32_t>(remaining) : 0;
	}

	bool timedOut(std::uint32_t nowTicks = SDL_GetTicks()) const
	{
		return active && !noDeadline && remainingMilliseconds(nowTicks) == 0;
	}

	void setRemainingMilliseconds(std::uint32_t remainingMs)
	{
		if (noDeadline)
		{
			return;
		}
		deadlineTicks = SDL_GetTicks() + std::max<std::uint32_t>(1, remainingMs);
	}

	VoteDecision decision() const
	{
		if (!active || finished)
		{
			return finished && passed ? VoteDecision::Passed :
				(finished ? VoteDecision::Failed : VoteDecision::Pending);
		}

		const CoopVoteRule::Result result = ballot.result(rule);
		return result == CoopVoteRule::Result::Yes ? VoteDecision::Passed
			: result == CoopVoteRule::Result::No ? VoteDecision::Failed : VoteDecision::Pending;
	}

	void finish(bool votePassed)
	{
		active = false;
		finished = true;
		passed = votePassed;
	}
};

/// One try to join a host, from JOIN to its answer. It works on a thread of its own and can end long after the player cancelled it, while
/// this machine already hosts a game or joins another one. So every try has a number, and only the current one may change the session.
namespace CoopJoin
{
	/// Game thread: a new try begins, and the one before is over. Returns its number.
	unsigned begin();
	/// Game thread: no try is current any more, because the player cancelled, the session ended or this machine hosts.
	void end();
	bool isCurrent(unsigned attempt);
	/// Does @a what if the try is current, and returns whether it was. begin() and end() wait until @a what is done.
	bool whileCurrent(unsigned attempt, const std::function<void()>& what);
}

class connectionTCP
{
  private:
	std::thread _loopThread;
	std::thread _clientThread;
	std::thread _hostThread;
	// chat menu
	ChatMenu* _chatMenu = nullptr;
	Game* _game;
	// Process-single Game handle so the static seat accessors can
	// read the active roster (SavedGame::_coopPlayers). Set once in the ctor.
	static Game* _staticGame;
	Uint32 lastRandomClear = 0;
	void generateCraftSoldiers();
	bool _onTCP = false;
	// Stop requests for the worker threads; set on the main thread, read by the
	// threads themselves.
	std::atomic<bool> _stop{false};
	std::atomic<bool> _hostStop{false};
	std::atomic<bool> _clientStop{false};
	// True from a worker thread's start until its thread function returns.
	std::atomic<bool> _loopRunning{false};
	std::atomic<bool> _hostRunning{false};
	std::atomic<bool> _clientRunning{false};
	void loopData();
	void startTCPClient(unsigned attempt, const std::string& hostPassword);
	void stopClientThread();
	void startTCPHost();

	// Host-authoritative multiplayer vote. Votes are indexed by co-op seat,
	// so strict-majority calculation supports three or more players.
	VoteSession _activeVote;
	bool _voteRequestPending = false;
	std::uint64_t _voteSequence = 0;
	// Per-seat host-authoritative vote-start cooldown. Starting a vote writes a
	// 60-second deadline for that seat; other seats remain free to start votes.
	static constexpr std::uint32_t VOTE_START_COOLDOWN_MS = 60000;
	std::vector<std::uint32_t> _voteStarterCooldownUntil;
	// Different-faction Separate finales wait until every player has closed the
	// debriefing, then reuse VoteMenu for the continue/end-campaign decision.
	std::string _pendingFactionFinaleOwner;
	std::set<int> _factionFinaleReadySeats;
	bool _localFactionFinaleReady = false;
	// A Separate client may enter its old Geoscape before the host's post-battle
	// world snapshot arrives. Do not open the finale vote until that snapshot has
	// been adopted and the host has released the resume hold.
	bool _factionFinaleReplicaSynced = false;
	std::string _endingFactionDisplayName;
	std::string _endingCutsceneId;
	VoteMenu* findVoteMenu(std::uint64_t voteId) const;
	void openVoteMenu();
	void updateVoteMenu();
	std::string _finalMissionCraft; // HOST: the craft of the open question about the final mission
	std::uint64_t _voteToClose = 0; // a vote that is over and whose window this machine closes by itself
	void sendToVoters(const Json::Value& message);
	void closeOldVoteMenu(); // updateCoopTask() too: a window under another one waits
	bool beginVoteAsHost(const std::string& action, const std::string& title,
		const std::string& question, int starterSeat, const std::vector<int>& voters = std::vector<int>());
	std::uint32_t voteStarterCooldownRemainingMs(int seat,
		std::uint32_t nowTicks = SDL_GetTicks()) const;
	void beginVoteStarterCooldown(int seat);
	void showVoteCooldownDialog(std::uint32_t remainingMs);
	void sendVoteCooldown(int seat, std::uint32_t remainingMs);
	void acceptVote(int seat, bool yes);
	void broadcastVoteStart();
	void broadcastVoteUpdate();
	void evaluateVote();
	void finishVote(bool passed, bool closeMenu = false); // closeMenu: the windows close by themselves
	void executeVoteAction(const std::string& action);
	void abortVotePump(bool quiescent); // updateCoopTask() only
	void tryStartFactionFinaleVote();
	/// Host: adopt the pending finale persisted in the live save. Returns true
	/// when the pending owner changed (a reload, or a world without one).
	bool syncFactionFinaleFromSave();
	/// Host: record the pending finale owner in the live save.
	void storeFactionFinaleOwner(const std::string& owner);
	/// Clear the per-session readiness so both players re-announce it.
	void resetFactionFinaleReadiness();
	void readVoteSnapshot(const Json::Value& obj);
	std::vector<std::string> buildVotePlayerNames(const std::vector<int>& voters) const;

  public:
	// coop
	connectionTCP(Game* game);
	~connectionTCP();  
	bool _isMainCampaignBaseDefense = false;
	bool coop_end_turn = false;
	bool allow_cutscene = true;
	// research
	Json::Value waitedResearch;
	static bool _isChatActiveStatic;
	void initProfile(bool clientInBattle, bool inBattle);
	/// Push a state without burying an open "player joined" (Profile) popup.
	void pushKeepingProfileOnTop(State* state);
	/// Retire the "Connecting..." dialog when a connect attempt resolves.
	void closeConnectingDialog();
	long long getDateTimeCoop() const;
	void clearAllReceivedTCPPackets();
	void createLoopdataThread();
	/// Ask the worker threads (data loop, TCP host, TCP client) to stop and join
	/// them, waiting at most timeoutMs for each. A thread still running then is
	/// detached. Returns the names of the threads left running ("" when none).
	std::string stopWorkerThreads(unsigned timeoutMs);
	/// The names of the worker threads running now ("" when none).
	std::string runningWorkerThreads() const;
	void updateCoopTask();
	std::vector<std::string> splitVectorMod(std::string s, std::string delimiter);
	bool hasRequiredMods(const std::string& mod_hash);
	std::string getCurrentClientName();
	std::string getCurrentClientServer();
	void setCurrentClientServer(std::string servername);
	std::string getHostName();
	std::string getHostServer();
	void setHostName(std::string playername);
	void setHostServer(std::string servername);
	void deleteAllCoopBases();
	void fixCoopSave();
	// coop
	// battle states
	void setConfirmLandingState(ConfirmLandingState* landing);
	void setConfirmCydoniaState(ConfirmCydoniaState* cydonia);
	void setNewBattleState(NewBattleState* battlesate);
	void setGeoscapeState(GeoscapeState* base_geo);
	NewBattleState* getNewBattleState();
	bool getLanding();
	void setSelectedCraft(Craft* selectedCraft);
	Craft* getSelectedCraft();
	void hostTCPServer(std::string servername, std::string port);
	/// @a hostPassword is what the player typed for this host, empty before the host has asked for one.
	void connectTCPServer(std::string ipaddress, std::string port, std::string hostPassword = "");
	// Direct-LAN UDP transport (test/LAN): real connectionUDP threads on a
	// 127.0.0.1 password-derived session, no rendezvous. See the .cpp.
	void hostDirectLanUDP(std::string port, std::string player, std::string password);
	void joinDirectLanUDP(std::string ipaddress, std::string port, std::string localport,
	                      std::string player, std::string password);
	/// Takes one message: checks that its kind may come from the other side, gives it the seat of its sender, and has
	/// the host pass it on where the kind says so.
	void onTCPMessage(std::string data, Json::Value obj);
	void handleMessage(const std::string& stateString, Json::Value obj);
	/// Quarantine catch-all: true (and drops/logs) if `state` names one of
	/// the retired battle-sim wire messages
	/// (see connectionTCP.cpp).
	static bool legacyBattleMessageDropped(const std::string& state);
	void sendMissionFile();
	/// issue #93: stream the RUNNING skirmish battle to a rejoining client.
	void streamSkirmishBattleToClient();
	int gamePaused = 0; // 0 = no set, 1 = team, 2 = your
	int getCurrentTurn();
	static bool getCoopStatic(); // is the player actually connected?
	void sendTCPPacketData(std::string data); // Send TCP packet data

	// Requests a multiplayer vote. The host creates the authoritative vote,
	// and the requesting seat is automatically counted as YES.
	bool requestVote(const std::string& action, const std::string& title,
		const std::string& question);
	/// Queue the different-faction finale choice and synchronize debrief closure.
	void queueFactionFinaleVote(const std::string& ownerPlayerName);
	/// Called only while GeoscapeState is actually thinking, after all
	/// post-debrief screens have closed.
	void factionFinaleGeoscapeReady();
	/// Host: re-send a pending finale to a (re)joining client. Called right
	/// before campaign_begun so the client holds it when it is released.
	void sendPendingFactionFinale();
	/// Forget every finale value (main-menu teardown and client teardown).
	void clearFactionFinaleState();
	/// Test hook: the finale state as JSON.
	Json::Value factionFinaleStateForTest() const;
	const std::string& getEndingFactionDisplayName() const { return _endingFactionDisplayName; }
	const std::string& getEndingCutsceneId() const { return _endingCutsceneId; }
	void setEndingCutsceneId(const std::string& id) { _endingCutsceneId = id; }
	/// Select the local player's faction for a Separate end-game statistics screen.
	void prepareLocalEndingFactionDisplayName();
	// Casts the local seat's vote. Duplicate votes are rejected.
	bool castVote(std::uint64_t voteId, bool yes);
	/// HOST: the player at @a seat wants to start the final mission. True when somebody else has to agree first.
	bool finalMissionNeedsVote(int seat) const;
	/// HOST: that player has said YES to the final mission of @a craft (SeparateEcon::craftMessage), the others are asked.
	void askFinalMission(int seat, const std::string& craft);
	bool hasVoteInProgress() const { return _activeVote.active || _voteRequestPending; }
	// Host-only Custom Battle transition. Once locked, the selected craft cannot
	// be changed and clients may open their local EQUIP CRAFT screen.
	bool lockCustomBattleCraft(std::size_t craftId);
	bool isCustomBattleCraftLocked() const { return session.customBattleCraftLocked; }
	// CLIENT, per tick: the crew of this player's locked Custom Battle craft, sent to the host as
	// `custom_battle_squad` {seat, soldiers: [Soldier::save() YAML]} whenever it changes, once the
	// player has opened EQUIP CRAFT. The host merges it onto its craft before generation
	// (coopMergeCustomBattleSquads(), CoopBattleSetup.h).
	void sendCustomBattleSquad();
	int getLockedCustomBattleCraftId() const { return session.customBattleCraftId; }
	// Regression-harness accessors keep TestServer out of private members. The
	// session getter is read-only; the menu getter is used to press public controls.
	const VoteSession& getActiveVoteForTest() const { return _activeVote; }
	VoteMenu* getVoteMenuForTest(std::uint64_t voteId) const { return findVoteMenu(voteId); }
	// Deterministic harness hooks: exercise the real host timeout/cooldown paths
	// without making the regression suite sleep for 30 or 60 seconds.
	bool forceActiveVoteTimeoutForTest();
	void clearVoteStarterCooldownsForTest() { _voteStarterCooldownUntil.clear(); }
	std::uint32_t getVoteStarterCooldownRemainingForTest(int seat) const
	{
		return voteStarterCooldownRemainingMs(seat);
	}
	// Send a full-state geoscape snapshot via the conflation slot (last-write-wins,
	// never queued FIFO). slot is a CoopSnapSlot. Used by GeoscapeState::think().
	void sendCoopSnapshot(int slot, std::string data);
	// The same for a snapshot that is built often and seldom changes: hands it over only when it differs from
	// the last one this slot got, or when that one is at least keepaliveMs old. Main thread only.
	void sendCoopSnapshotOnChange(int slot, const Json::Value& snapshot, Uint32 keepaliveMs);
	// The geoscape heartbeat ("time"), sent by GeoscapeState::think() while the geoscape is the top screen.
	void sendCoopGeoHeartbeat(const Json::Value& heartbeat);
	// True from a heartbeat until the player leaves the geoscape.
	bool isCoopGeoHeartbeatLive() const { return _geoHeartbeatLive; }
	// Once per main-loop pass: when another screen covers the geoscape, sends the last heartbeat again marked
	// "away", so the partner's clock stops counting on this player's speed at once.
	void coopGeoHeartbeatPump();
	// Tells the partner where this player's "+" mark belongs on its geoscape: 0..5 = the Intercept, Bases, Graphs,
	// Ufopaedia, Options or Funding button. The next heartbeat from the geoscape puts it back on the speed button.
	void sendCoopFocus(int screen);
	// The geoscape speed the partner plays at right now, for the shared clock: "" while the partner is off the
	// geoscape or its heartbeat is late.
	std::string coopPeerClockSpeed() const;
	// Reliable geoscape lifecycle: returns true (and updates the tracked set) when
	// the UFO/mission membership in the snapshot changed since the last call. The
	// conflation slot silently drops transient spawns/despawns, so the caller also
	// sends the snapshot on the reliable FIFO lane whenever this returns true. The
	// set rarely changes, so the extra reliable sends do not reintroduce the flood.
	// The ids are the ones the snapshot's receiver keys on: real ids (UFO unique id,
	// mission site id). A mission site is keyed by its marker name and id: ids
	// are counted per marker name, so sites of two markers can share an id.
	bool geoMembershipChanged(const Json::Value& root);
	std::set<int> _lastGeoUfoIds;
	std::set<std::pair<std::string, int>> _lastGeoMissionIds;
	// How many snapshots geoMembershipChanged() flagged for the reliable resend
	// (read by the test server).
	unsigned _geoMembershipChanges = 0;
	static bool getHost();
	static int getHostSpaceAvailable();
	static void setHostSpaceAvailable(int _hostSpace);
	bool _coop_task_completed = true; // is the co-op task completed (walk, turn, shoot, etc.)?
	size_t _coop_selected_craft_id = 0;
	std::string getPing();
	bool isCoopSession(); // is the co-op session created? (does not consider whether a player has joined)
	void setCoopSession(bool session);
	void setServerOwner(bool owner);
	// Rebuild Separate's local purple/own-base presentation from persistent
	// owner names after this process's seat is known or a streamed world lands.
	void refreshSeparateBaseOwnership();
	/// Leave the session from this machine and return to the main menu
	/// (same teardown as Abandon / Save & Quit; the peer sees a player drop).
	void leaveSessionToMainMenu();
	static bool _coopCampaign;
	void setCoopCampaign(bool coop);
	static int _coopGamemode; // no mode = 0, PVE = 1, PVP = 2, PVP2 = 3, PVE2 = 4,
	static int coop_save_owner_player_id; // ID of the player who owns the co-op save
	/// Value a just-loaded save may leave in coop_save_owner_player_id. In the
	/// single-world campaigns the stored value is the writer's seat, not this
	/// machine's, so it never overrides the local role. PvP and
	/// custom battles use the loaded value as is: it names the battle host.
	static int loadedSaveOwnerId(int storedOwnerId, bool singleWorldCampaign);
	// Campaign economy model carried to a joining client during the
	// lobby handshake (before its save exists) so the type label can render.
	// 0 = Separate, 1 = Shared. Mirrors SavedGame::getCampaignType().
	static int _lobbyCampaignType;
	bool getCoopCampaign();
	// True when the ACTIVE save is a SHARED co-op campaign. Every later
	// SHARED-gated behavior tests this; SEPARATE/solo return false.
	bool isSharedCampaign();
	// True only for an actual SEPARATE co-op campaign. Do not replace this with
	// !isSharedCampaign(): that expression is also true in single-player, PvP,
	// custom battles, and before an active co-op save has been installed.
	bool isSeparateCampaign();
	// The per-player economy of a co-op Separate campaign (wallets, research profiles, factions, scores, mission
	// ownership). False for PvP. isSeparateCampaign() is the wider test: owners by name, replica client.
	bool isSeparateEconomy();
	// Static mirror for engine-level callers with no CoopMod instance (Craft capacity).
	static bool isSharedCampaignStatic();
	// Static mirror of isSeparateCampaign() for the same engine-level callers.
	static bool isSeparateCampaignStatic();
	// Static mirror of isSeparateEconomy() for the same engine-level callers. It also decides whether the players share
	// a craft's places: in a PvP campaign the X-COM player has the whole craft.
	static bool isSeparateEconomyStatic();
	static bool isCampaignReplicaStatic(); // isCampaignReplica() of the running game's connection
	// True for a client replica in either host-authoritative campaign type.
	// Shared and Separate have different economy/permission rules, but neither
	// client owns a second strategic world or writes a campaign save to disk.
	bool isSharedReplica();
	/// True when this machine displays a host-authoritative campaign world.
	/// Shared and schema-3 Separate clients never simulate Geoscape time locally.
	bool isCampaignReplica();
	// Serialize the host's authoritative world fresh and hand it to the
	// streamer (single-client resume-blob lane) so the connected client adopts
	// it as its replica. Host only; used at SHARED campaign start and resume.
	void streamSharedWorldToClient();
	// HOST - true once (then cleared) when this battle's SHARED
	// post-battle world went out at the debriefing (GeoscapeState's restream is skipped); the world streamer is busy
	// (SharedEcon's command fence). CLIENT - adopt the streamed world held under @a key in place (false = nothing).
	bool coopTakePostBattleWorldSent();
	static bool coopWorldStreamBusy();
	bool coopAdoptWorldInPlace(const std::string& key);
	// CLIENT - page 3 live on the adopted world (every adoption);
	// EVERY machine - a page-3 sell/transfer apply's autosell marks and its open campaign debriefing's counts.
	void coopDebriefPage3Live(DebriefingState* deb);
	static void coopDebriefRecoveredSold(Game* game, const Json::Value& payload, bool sell);
	// CLIENT, SHARED or its own base in Separate - the campaign OK's last step: vanilla's forced
	// containment / storage screens on the adopted world for whatever is still over its limit.
	static void coopSharedForcedScreens(Game* game, DebriefingState* db);
	// `[Player] Name` for another seat's soldier
	// on every co-op debrief (else the plain name); the host's page-2 name site; PromotionsState's row hook (the client's
	// chain only, true = rows filled); CLIENT - the after-battle follow-up screens at its campaign OK.
	static std::string coopSeatDisplayName(int seat, const std::string& rawName);
	static std::string coopSoldierDisplayName(Soldier* soldier);
	std::string coopDebriefSoldierName(DebriefingState* db, Soldier* soldier);
	bool coopPromotionRows(TextList* list);
	void coopCampaignFollowupChain(DebriefingState* db);
	// HOST - after its post-battle chain, delete the
	// memorial's SEPARATE guest copies (coopName "coop-origin:"); each guest's death lives in its owner's world.
	void coopRemoveGuestMemorialCopies();
	// Serve a replica's shared_resync_request - stream the authoritative
	// world. No-op (the replica re-asks on its next mismatching checksum) if the
	// single-slot streamer is busy.
	//
	// issue #91: this used to also arm a one-shot "auto-release" flag read by the
	// resume_ack handler. It no longer does, and neither does the post-battle
	// restream: two restreams in a row shared the one flag and the second client
	// hold was never released. The handler now decides from the host's own state
	// (no wait dialog on the stack => the release is owed), which covers every
	// stream site instead of the two that remembered to arm a flag.
	void sharedResyncStream();
	// Seat = index into SavedGame::_coopPlayers (host = 0). N-player safe.
	static int localSeat();                 // this machine's seat
	static int clientSeat();                // the seat the host gave this client, 1 while it has none
	static int seatCount();                 // active roster size
	static std::string seatName(int seat);  // player name for a seat
	// no mode = 0, PVE = 1, PVP = 2, PVP2 = 3, PVE2 = 4,
	static int getCoopGamemode();
	void createCoopMenu();
	static void sendTCPPacketStaticData2(std::string data);
	bool writeHostMapSaveProgressFile();
	void writeHostMapLoadProgressFile();
	bool inventory_battle_window = true; // Do not use inventory if another player joins a saved game
	static bool getServerOwner();
	// Minimal static accessor to the
	// live SavedBattleGame, mirroring localSeat()/getServerOwner()'s existing
	// static-accessor shape. CoopArbiter::onIntent() has no save/game
	// parameter in its signature, so it
	// needs this to reach the battle without touching the private _staticGame
	// directly. Returns nullptr if no battle (or no game) is live.
	static SavedBattleGame* getStaticBattle();
	/// The live campaign or skirmish save of this machine, nullptr without one. Needs no battle window.
	static SavedGame* getStaticSave();
	// SavedBattleGame::getBattleState() caches its
	// BattlescapeState* pointer and keeps returning it even after that state
	// is popped+freed at battle end (getStaticBattle() itself only tells you
	// the SavedBattleGame is still around, not that the cached state is).
	// This is the shared coop-side liveness check - same reach-the-live-stack
	// idiom as the dynamic_cast<BattlescapeState*>(_game->getStates()...)
	// call sites elsewhere in this file, but without exposing the private
	// _staticGame handle itself. Returns false for a null bs.
	static bool isBattlescapeStateLive(BattlescapeState* bs);
	bool ready_coop_battle = false; // notify the other player that the co-op mission is starting
	std::vector<Soldier*> coopSoldiers;
	std::string current_base_name = "";
	int64_t coopFunds = 0; // Stores the current player’s funds
	int64_t playersFunds = 0; // Stores the funds of all players
	int64_t playersCrafts = 0;  // Stores the crafts of all players
	int64_t playersBases = 0; // Stores the bases of all players
	void setHost(bool host);
	static bool playerInsideCoopBase; // is the player really in another player's base?
	// coop: the display-only copies the
	// visit deferral of a received gift adds to the visited base's view (connectionTCP.cpp, "RECV deferred (viewing peer base)").
	// Identity tokens, never dereferenced.
	static std::set<const Soldier*> visitDisplayCopies;
	bool coopMissionEnd = false; // is the co-op mission completed?
	// The three DebriefingState hooks (DebriefingState befriends
	// this class). coopDebriefClientFill: a skirmish client's display-only debrief
	// fills its pages from the host's stored bt_debrief_result instead of running
	// prepareDebriefing() (true = handled). coopDebriefClientFinish: that
	// display-only debrief's end of init() - no world write, no save, drops the
	// battle (true = return early). coopDebriefHostSend: the host serializes what
	// its own vanilla debrief computed and sends it (skirmish, PLAYER-faction
	// client seat only). Every one is a no-op outside a coop skirmish end.
	bool coopDebriefClientFill(DebriefingState* db);
	bool coopDebriefClientFinish(DebriefingState* db);
	void coopDebriefHostSend(DebriefingState* db);
	/// The debriefing is up (DebriefingState::init(), coopDebriefClientFinish()): the alien player of a PvP battle
	/// that X-COM left reads so. No-op otherwise.
	void coopTellXcomRetreated();
	// HOST - a one-world Separate battle's end, before its result and world go out: unique soldier ids, and the
	// battle copy of the partner's soldier an older mid-battle save holds is removed.
	void coopSeparateBattleEndRoster(DebriefingState* db);
	// Called as the first statement of DebriefingState::btnOkClick - a co-op skirmish
	// battle-end debriefing's OK (the client leaves via GoToMainMenuState: true = handled; the host resets its battle
	// scope: false = vanilla's own exit). A no-op returning false for any other debriefing.
	bool coopDebriefOk(DebriefingState* db);
	// CLIENT: the campaign debriefing's OK is waiting for the host's post-battle world (the campaign-return dialog
	// COOP_DLG_CAMPAIGN_RETURN stays up while this holds). Reads only.
	static bool coopCampaignReturnPending();
	// The share (0-100) of the world stream this machine is receiving now, from each map_result_data chunk's `total`;
	// -1 while no stream with a known size is arriving. The loading dialogs' percent. Main thread. Reads only.
	static int coopStreamPercent();
	// The campaign-return dialog's percent: the post-battle world's stream, 100 once it has arrived.
	static int coopCampaignReturnPercent();
	Json::Value _jsonTargets, _jsonDamages, _jsonInventory, jsonAddedCoopItems;
	void syncCoopInventory();
	static bool coopInventory;
	int _pathLock = -1;
	void setPathLock(int lock);
	bool _waitBC = false; // is the client ready in battle?
	bool _waitBH = false; // is the host ready in battle?
	bool _battleWindow = false; // end turn screen
	static bool _battleInit; // when both have joined and are ready for battle, initialize
	int _playerTurn = 0; // 0 = no one, 1 = team, 2 = your, 3 = waiting, 4 = spectator mode
	void setPlayerTurn(int turn);
	int getPlayerTurn() const { return _playerTurn; }
	void sendFile();
	// is the player actually connected?
	int isConnected();
	void setConnected(int state);
	void disconnectTCP(bool isMain = false);
	// The second player leaves a running battle on purpose: the host's waiting window says so. Before the connection ends.
	void tellHostOfLeave();
	ChatMenu* getChatMenu();
	void setChatMenu(ChatMenu* menu);

	int unitstatusToInt(UnitStatus status);
	UnitStatus intToUnitstatus(int status);
	int ufostatusToInt(Ufo::UfoStatus status);
	int ItemDamageRandomTypeToInt(ItemDamageRandomType type);
	ItemDamageRandomType intToItemDamageRandomType(int type);
	int ItemDamageTypeToInt(ItemDamageType type);
	ItemDamageType intToItemDamageType(int type);
	int InventoryTypeToInt(InventoryType type);
	InventoryType intToInventoryType(int type);
	int SoldierRanktoInt(SoldierRank rank);
	SoldierRank intToSoldierRank(int rank);

	// coop projectiles
	Json::Value _coopProjectilesClient;
	Json::Value _coopProjectilesHost;

	Json::Value _coopEndPath = Json::nullValue;

	bool _coopInitDeath = false;
	bool _coopWalkInit = false;
	bool _coopAllow = true;

	int _coopPVPwin = 0; // 0 = not set, 1 = xcom, 2 = ufo

	bool _clientPanicHandle = false;

	static bool _isActiveAISync;

	static bool _isActivePlayerSync;

	bool _onClickClose = false;

	int _currentAmmoID = -1;
	std::string currentAmmoType = "";

	bool _enable_research_sync = false;

	// SEPARATE research sync: mirror one discovery to the other player (no-op unless
	// this is a SEPARATE campaign with research sync on). ResearchCompleteState sends
	// completed projects; GeoscapeEventState sends research an event granted.
	// coop: senderSideEffects = this world ran the topics' side effects (spawned their events): true from
	// ResearchCompleteState and GeoscapeEventState, false for a mission outcome (SavedGame::handleResearchUnlockedByMissions).
	void sendResearchSync(const RuleResearch* newResearch, const RuleResearch* bonus, const RuleResearch* research, const Base* base, bool senderSideEffects = false);

	// SEPARATE certain-event sync: a certain geoscape event (odds 100, one possible
	// event) that both players spawn in the same roll fires on the host's timer.
	// Each side announces its certain spawns ("certain_event": name, the month of the
	// roll, the countdown it rolled); a spawn pairs with the other side's spawn of the
	// same event in the same month. The pair is marked shared on both sides and the
	// client adopts the host's countdown. Random events are never announced, so they
	// stay independent.
	struct CoopCertainSpawn { std::string name; int month; long long countdown; };
	std::vector<CoopCertainSpawn> _ownCertainSpawns, _peerCertainSpawns;
	void coopCertainEventSpawned(GeoscapeEvent* ev);
	void coopPeerCertainEvent(const CoopCertainSpawn& peer);
	void sendCertainEventTimer(GeoscapeEvent* paired, int month);
	void coopCertainEventTimer(const std::string& name, long long countdown);
	// coop: researchPick = the host's copy showed its window; pick = the (research, bonus) rule names it learned ("" = none)
	void sendCertainEventFire(GeoscapeEvent* ge, bool researchPick = false, const std::pair<std::string, std::string>& pick = std::pair<std::string, std::string>());
	void coopCertainEventFire(const std::string& name, bool researchPick = false, const std::string& research = "", const std::string& bonus = "");

	static bool _enable_reaction_shoot;

	static bool _enable_other_player_footsteps;

	static bool _enable_host_only_time_speed;

	static bool _enable_xcom_equipment_aliens_pvp;

	static bool _unbalanced_craft_soldiers_limit;

	int walk_end_unit_id = -1;

	bool AbortCoopWalk = false;

	// time
	static int _weekday;
	static int _day;
	static int _month;
	static int _year;
	static int _hour;
	static int _minute;
	static int _second;

	static int monthsPassed;
	static int daysPassed;

	// coop: the geoscape clock of a client whose own world runs the geoscape loops (no campaign client: each displays the
	// host's world). The host counts the 5-second ticks its own
	// timeAdvance() loop steps (_geoTicksStepped) and sends the count on its "time" heartbeat ("ticks"); such a client
	// runs exactly those ticks, once each, from its own clock
	// (_appliedHostGeoTicks of _hostGeoTicks, for the world _geoTickBase) instead of having its clock assigned past
	// a boundary its own step has not processed. _hostGeoTicks -1 = the last heartbeat carried no count.
	static long long _geoTicksStepped;
	static long long _hostGeoTicks;
	static long long _appliedHostGeoTicks;
	static const SavedGame* _geoTickBase;
	/// TRUE on a co-op client with time sync whose own world runs the geoscape loops: GeoscapeState's
	/// time5Seconds..time1Day bodies run there. FALSE on every campaign client, a replica of the host's world.
	bool coopClientOwnClock();
	/// The host ticks such a client has not run yet (>= 0), or -1 when the old speed span applies (any other machine,
	/// a heartbeat without a count, or no baseline for the current world).
	int coopClientPendingGeoTicks();
	/// Once per tick of GeoscapeState::timeAdvance(): the host counts its ticks; such a client counts the host ticks it ran.
	void coopGeoTickDone();
	/// updateCoopTask(): FALSE = assign the host's heartbeat time, months and days (any other machine, the baseline of a
	/// world, a host counter restart, or a host clock that moved without stepping); TRUE = the client's own steps keep it.
	bool coopClientKeepsOwnClock();
	/// coop: the month / year the monthly_report handler last wrote into such a client's clock
	/// (setMonthCoop / setYearCoop); coopClientKeepsOwnClock() does not count them as a host jump. Month 0 = none.
	static int _coopReportMonth;
	static int _coopReportYear;
	static int _coopReportOwnMonth; // coop: the own month / year that write replaced, given back
	static int _coopReportOwnYear; // once the report screen has read the host's (coopClientKeepsOwnClock)

	int _AIProgressCoop = -1;
	bool _AISecondMoveCoop = false;
	int _coopEnd = 0;
	int _psi_target_id = -1;

	int _melee_target_id = -1;
	int _melee_hit_number = -1;

	std::vector<BattleActionAttack> _battleActions;

	std::vector <int> _smokeRNGs;

	bool pve2_init = false;

	// coop: teammate's last-reported geoscape time-speed id ("_btn5Secs".."_btn1Day"),
	// "" if unknown. It persists while the teammate is on another screen, so the
	// geoscape UI can show which speed the ally has selected; the clock reads
	// coopPeerClockSpeed() instead.
	std::string peerTimeSpeedId = "";
	// coop: the teammate's last heartbeat said it left the geoscape.
	bool peerGeoAway = false;
	// coop: this machine's last heartbeat, and whether the geoscape it came from is still the top screen.
	Json::Value _geoHeartbeat;
	bool _geoHeartbeatLive = false;
	// coop: sends this machine's last heartbeat again, marked "away", unless that is done already.
	void sendCoopGeoAway();
	// coop: wall-clock ms of the last "time" heartbeat received from the peer,
	// updated on both sides. The peer sends one after every clock step and at least
	// every 100 ms while it is on the geoscape; if it goes stale the peer is away
	// (base/options/popup/etc.). The host uses this to freeze the shared clock, and
	// both sides use it to dim the ally marker to yellow. Written on the packet-handler
	// thread, read on the main thread, hence atomic.
	std::atomic<Uint32> lastPeerTimePacketMs{0};
	// coop: the client's last "time" heartbeat asked to hold the shared clock (a popup queued or shown, or closed
	// before its geoscape ran a step since); the host's GeoscapeState::timeAdvance() holds while it is set.
	std::atomic<bool> peerGeoHold{false};
	// coop: which geoscape location the teammate is looking at, for the ally marker.
	// -1 = on the geoscape (use peerTimeSpeedId); 0..5 = a toolbar sub-screen index
	// (Intercept/Bases/Graphs/Ufopaedia/Options/Funding). Reset to -1 whenever a
	// "time" packet arrives from the geoscape (one marked "away" leaves it alone).
	std::atomic<int> peerFocusScreen{-1};

	int show_coop_mission_popup = -1;
	// The marker name (MissionSite::getType) of the site show_coop_mission_popup
	// names: site ids are counted per marker name, so the id alone can match a
	// site of another marker. Written on the packet-handler thread, so it is read
	// and written under sharedLiveSiteIdsMutex.
	std::string show_coop_mission_popup_type;

	// issue #78: authoritative mission-site set from the last SHARED geoscape
	// snapshot, keyed by marker name and id (ids are counted per marker name).
	// Written on the packet-handler thread; the actual despawn of
	// replica sites absent from this set happens on the main thread
	// (GeoscapeState::think, which only runs with the geoscape on top, so no
	// popup can be holding a dangling MissionSite*) - hence the mutex.
	std::mutex sharedLiveSiteIdsMutex;
	std::set<std::pair<std::string, int>> sharedLiveSiteIds;
	bool sharedLiveSiteIdsValid = false;

	std::string show_coop_ufo_popup_type = "";
	std::string show_coop_ufo_popup_race = "";
	std::string show_coop_ufo_popup_altitude = "";

	// Pending peer UFO-detected alerts. This used to be the single type/race pair above,
	// which was lossy twice over: a second detection in the same window overwrote the
	// first (alert silently lost), and matching on type+race alone could pop the dialog
	// for the WRONG UFO of the same race/type. Queued, and carrying the peer's ufo id so
	// the match is exact in SHARED (shared world -> identical ids).
	struct CoopUfoAlert
	{
		int ufoId = -1;
		std::string type;
		std::string race;
		// The host's hyperwave decode for this detection. Empty when the packet
		// came from an older peer; the popup then falls back to the replicated
		// UFO state.
		std::optional<bool> hyperDetected;
	};
	std::vector<CoopUfoAlert> coopUfoAlerts;
	static const size_t kMaxCoopUfoAlerts = 16; // bound: drop oldest, never grow forever

	bool show_coop_monthly_report = false;
	// The host's monthsPassed for the pending monthly report (-1: an older host did
	// not send it). time1MonthCoop rolls the client's month with this exact value:
	// the time sync may already have copied it, so a plain addMonth() could run the
	// client's mission/event scripts one month ahead.
	int monthlyReportMonthsPassed = -1;

	int fundingDiffCoop = -1;
	int ratingTotalCoop = -1;
	int lastMonthsRatingCoop = -1;

	// Authoritative monthly settlement carried on the extended
	// monthly_report packet (SHARED). A replica overwrites its own recomputed tails
	// with these in time1MonthCoop, so funds/maintenance never drift from the host.
	bool sharedMonthlyPending = false;
	bool separateMonthlyPending = false;
	// Separate: the host's debt verdict for the month (combined player funds).
	bool separateMonthlyDebt = false;
	bool separateMonthlyWarned = false;
	Json::Value separateMonthlyPlayerFunds;
	Json::Value separateMonthlyPlayerCosts;
	int64_t sharedMonthlyFunds = 0;
	int64_t sharedMonthlyMaintenance = 0;
	int64_t sharedMonthlyIncome = 0;
	int64_t sharedMonthlyExpenditure = 0;
	int sharedMonthlyResearchScore = 0;
	int sharedMonthlyResearchScoreEnded = 0; // the host's research score of the month it just ended

	std::vector<std::string> _happyListCoop, _sadListCoop, _pactListCoop, _cancelPactListCoop;

	Json::Value _coopFacility;

	Json::Value _deleteCoopFacility;

	Json::Value _soldier_stats;

	Json::Value _battle_stats;

	bool show_briefing_state = false;

	std::vector<Position> _trajectoryCoop;

	std::string _debriefing_coop_title = "";

	std::string load_state = "Please wait";

	static bool moveCoopItems;

	int _selectedItemID = -1;
	std::string _selectedItemType = "";

	bool _coop_promotions = false;

	int _hasHitUnit = -1;

	// hotseat
	static bool _isHotseatActive;
	static bool _isHotseatReactionFireEnabled;
	bool _changeHotseatTurn = false;
	bool _isHotseatAlienTurn = false;
	Json::Value _discoveredTilesAlienTurn;
	Json::Value _discoveredTilesXComTurn;
	bool _firstAlienInit = false;

	// MissionStatistics
	Json::Value toJson(const std::map<int, int>& m);
	std::map<int, int> fromJson(const Json::Value& j);
	Json::Value _missionStatisticsCoop = Json::nullValue;

	// inventory
	static bool show_inactive_player_inventory;

	// pause
	static bool pauseSound;

	// LOAD_PROGRESS
	bool _isLoadProgress = false;

	// Transport scratch for battles and authoritative campaign-world streams.
	// Shared/Separate campaign saves never persist entries from these maps.
	// Stores coop files in a hash map instead of separate files in the host folders
	static std::unordered_map<std::string, std::string> coopFilesHost;
	// Stores coop files in a hash map instead of separate files in the client folders
	static std::unordered_map<std::string, std::string> coopFilesClient;
	// Guards both transfer maps: the loopData streamer thread reads them while the
	// main thread stores/erases entries. Hold only around map access; copy the
	// blob out before any long work.
	static std::mutex coopFilesMutex;
	static bool hasCoopFile(const std::string& key);
	// Single authority: may this machine read/write local .sav files right now?
	// Truth table: solo play -> yes; coop host -> yes; coop client -> no.
	// Every local save/load gate and Load/Save button-visibility decision must
	// route through this so the rule lives in one place (tune the host
	// case by editing only this function).
	static bool localSavesAllowed();
	// issue #79: the campaign is OVER on this machine (won or lost) - the
	// active save carries an ending. A peer leaving after that is not a drop
	// to recover from, it is two players walking away from a finished game, so
	// every "the other player vanished" notice and freeze is suppressed.
	static bool campaignEnded();
	// May this machine LOAD a local save RIGHT NOW? False whenever a
	// live coop session is attached (host OR client) - loading mid-session forks
	// the served world silently. True when solo / after the session ends (the
	// lobby resume/rejoin flows are the sanctioned way to change worlds).
	static bool localLoadsAllowed();
	// One authority for the packet that starts a client on a new campaign
	// (fields: state=campaign_start, difficulty, gamemode, saveID, players[]).
	// Built identically by host lobby start, and by the resume and
	// request_load_progress arms that have no world to stream yet.
	static Json::Value buildCampaignStartPacket(const SavedGame* save);
	// STATELESS campaign-context check derived from the live save (a co-op
	// campaign world is loaded). Prefer this over session.lobbyMode for
	// host-side routing decisions: lobby mode is transport-lifecycle state.
	bool inCoopCampaignContext() const;
	// A custom battle is loaded here that no running session plays: this player's own. It ends when another game lets the
	// player in, so the server list and Direct Connect ask before they join.
	static bool holdsOwnCustomBattle();

	// The single owner of session-lifecycle state: see CoopSession above the
	// class. Mutate via its named transitions / the two reset methods.
	static CoopSession session;

	// Reason string from the last lobby_join_refused, shown by the refusal
	// dialog (CoopState 63).
	static std::string joinRefusalReason;

	// Already-translated text of the last rejected SHARED command, shown by
	// the single failure dialog (CoopState COOP_DLG_SHARED_FAIL). Written only by
	// SharedEcon::showFail - same idiom as joinRefusalReason above.
	static std::string sharedFailReason;

	// save
	static bool saveError;
	static long long saveID;

	// password
	static bool isPasswordRequired;
	static std::string password;

	// lobby menu (legacy ready-dance fields; campaign lobbies don't use them)
	static bool isPlayerReady;
	static bool isPlayersReady;
	static int LobbyFileStatus;
	static int lobby_timer;
	// One-shot signal from the network thread that the host replied
	// "busy" to a request_load_progress. The client's load-wait dialog (CoopState
	// 52) consumes it and schedules a retry.
	static bool loadProgressBusy;
	static bool forceCloseCoopStateMenu;
	static bool forceClosePasswordCheckMenu;

	// other
	static int manuallyAddedServerRemoveID;
	static bool canRemoveManuallyAddedServer;
	static bool isInfoboxClosed;

	// True when this machine may transfer control of the given live Battlescape
	// unit. This deliberately does not depend on whose turn it is: players may
	// gift their own soldiers while another player is acting.
	bool canGiftBattleUnit(const BattleUnit* unit) const;
	// Keeps a local gift-selection separate from SavedBattleGame::selectedUnit.
	// The normal selection belongs to the active tactical turn and is not updated
	// by an off-turn player's left click. mapClick updates this local selection
	// whenever this machine clicks one of its own giftable soldiers.
	void setGiftSelectedBattleUnit(BattleUnit* unit);
	BattleUnit* getGiftSelectedBattleUnit() const;
	void clearGiftSelectedBattleUnit();
	// Transfers a deployed unit to another seat. Campaign soldiers use the
	// permanent gift path; skirmish-only units use a battle-only control flip.
	void giftBattleUnit(BattleUnit* unit, int newOwnerId, bool broadcast);
	// Re-evaluates this machine's local tactical roster after a transfer. If no
	// living local soldiers remain, Battlescape enters spectator mode
	// immediately. Receiving a soldier restores control from spectator mode.
	void refreshBattleGiftControlState();

	// Permanently gifts a soldier to another player (0 = host, 1 = client).
	// Follows the guest-soldier model: a soldier's object lives in its OWNER's
	// save, tagged with coopBase = the station base's coop id when that base
	// belongs to the other player (-1 when stationed at one of the owner's own
	// bases). The soldier is serialized, removed from the giver's save and
	// recreated in the receiver's save, keeping the same station base - so it
	// stays "in" the base it was in, and shows up when the new owner views
	// that base. During battle only the control flags flip immediately; the
	// physical move is queued and runs after the mission ends. A newer,
	// ownership-validated transfer supersedes an older pending destination.
	void giftSoldier(Soldier* soldier, int newOwnerId, bool broadcast);
	// Completes queued in-battle gifts once no battle is active. Must run
	// before the post-battle coop cleanup (GeoscapeState calls it first).
	void processPendingSoldierGifts();

  private:
	// Serializes the soldier (with its station base id) and sends the
	// physical-gift packet to the peer.
	void sendSoldierGiftPacket(Soldier* soldier, int newOwnerId);
	// Erases the soldier pointer from every base roster.
	void removeSoldierFromLocalBases(Soldier* soldier);
	// In-battle gifts waiting for the mission to end. Snapshot the craft id and
	// type while the battle world is still alive: Soldier::getCraft() may keep a
	// non-null pointer to a Craft that has already been destroyed or replaced by
	// the time processPendingSoldierGifts() runs. Dereferencing that stale Craft*
	// after mission teardown is a use-after-free and can crash in Craft::getType().
	struct PendingSoldierGift
	{
		Soldier* soldier;
		int newOwnerId;
		int craftId;
		std::string craftType;

		PendingSoldierGift(Soldier* soldier_, int newOwnerId_, int craftId_, const std::string& craftType_)
			: soldier(soldier_), newOwnerId(newOwnerId_), craftId(craftId_), craftType(craftType_)
		{
		}
	};
	std::vector<PendingSoldierGift> _pendingSoldierGifts;
	// Soldiers gifted away are parked here instead of deleted: UI states
	// (sort snapshots, open dialogs) may still hold pointers to them.
	std::vector<Soldier*> _giftedSoldiers;
	// Ids of soldiers gifted away this session. The cleanup sweep parks exactly
	// these and nothing else; legacy saves can contain unrelated owner ids.
	std::unordered_set<int> _giftedAwaySoldierIds;
	// Counter feeding the unique per-packet gift id, plus the in-memory
	// duplicate-delivery guard (sufficient now: the host's save is the single
	// authority, so packets are never re-sent across sessions).
	int _giftSendCounter = 0;
	// Mints the next outgoing gift packet id. Seat-keyed so two senders
	// never share an id space; see the definition in connectionTCP.cpp.
	long long nextGiftXferId();
	// Local-only id of the soldier last left-clicked for gifting. It must not use
	// SavedBattleGame::_selectedUnit because that is controlled by the active turn.
	int _giftSelectedBattleUnitId = -1;
	std::unordered_set<long long> _seenGiftPacketIds;
	// Incoming physical gifts received while our SavedGame is swapped out
	// (viewing the peer's base, playerInsideCoopBase). Applying them then
	// would mutate the temporary peer world and be discarded on exit - the
	// soldier would vanish on both machines. Replayed once our world is back.
	std::vector<Json::Value> _pendingIncomingGifts;
  public:
	// New SEPARATE campaign only: contribute the client's freshly placed first
	// base to the host world once. The transient transfer is discarded after
	// merge and is never embedded as a player-world save.
	bool isInitialSeparateContributionWorld();
	void sendInitialSeparateBaseToHost();
	// A new Separate client's own start, set only where that client builds its
	// temporary world: the world stands until the first base is sent, then the
	// client waits for the host's world. A later world load (a resync or a
	// rejoin) and a base lost in month zero are not that start.
	bool separateLocalStartWorld = false;
	bool separateAwaitingFirstWorld = false;
	// Clears session gift state (pending queues, dedup ids, away-ids)
	// after a save load - stale in-memory state must never outlive the save
	// that is now the authority.
	void resetGiftSessionState();
	// COOP living quarters: a soldier TRANSFERRED to a peer's base is never
	// erased from this machine's roster (it stays tagged with getCoopBase() =
	// that base's id), so the peer has no object to count. Report the headcount
	// per peer base so the base that HOUSES a soldier is the one that pays for
	// it. Sends only when the tally actually changed; call freely.
	void sendGuestCensus(bool force = false);
	// Per-tick census of THIS machine's guest
	// soldiers seated on a peer craft (getCoopBase()/getCoopCraft() both set),
	// grouped by destination (baseId/craftId/craftType) and sent as
	// battle_roster_contrib (BattleWire.h) so the host can materialise them at
	// the craft-landing entry BEFORE generation. Mirrors sendGuestCensus()'s
	// shape exactly: computed every tick, sent only when a destination's
	// serialized set changed. No-op on SHARED (one world, no guest concept).
	void sendGuestRosterContrib();
};

}
