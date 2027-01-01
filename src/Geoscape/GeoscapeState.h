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
#include <list>
#include <map>
#include <set>
#include <string>
#include <vector>
#include "../CoopMod/CoopClockRule.h"
#include "../CoopMod/CoopPlayers.h"
#include "../CoopMod/CoopVoteRule.h"

namespace Json { class Value; }

namespace OpenXcom
{

class Surface;
class Globe;
class GeoscapeEvent;
class TextButton;
class SavedGame;
class InteractiveSurface;
class Text;
class CoopPlayerText;
class CoopGeoCursorLayer;
class ComboBox;
class Timer;
class DogfightState;
class ConfirmLandingState;
class Craft;
class Target;
class Ufo;
class MissionSite;
class Target;
class Base;
class RuleMissionScript;
class RuleEvent;
class AlienBase;
class Texture;

/**
 * Geoscape screen which shows an overview of
 * the world and lets the player manage the game.
 */
class GeoscapeState : public State
{
private:
	Surface *_bg, *_sideLine, *_sidebar;
	Globe *_globe;
	TextButton *_btnIntercept, *_btnBases, *_btnGraphs, *_btnUfopaedia, *_btnOptions, *_btnFunding;
	TextButton *_timeSpeed;
	TextButton *_btn5Secs, *_btn1Min, *_btn5Mins, *_btn30Mins, *_btn1Hour, *_btn1Day;
	TextButton *_sideTop, *_sideBottom;
	InteractiveSurface *_btnRotateLeft, *_btnRotateRight, *_btnRotateUp, *_btnRotateDown, *_btnZoomIn, *_btnZoomOut;
	Text *_txtFunds, *_txtHour, *_txtHourSep, *_txtMin, *_txtMinSep, *_txtSec, *_txtWeekday, *_txtDay, *_txtMonth, *_txtYear;
	// coop: ally-location markers, a '+' per other player: the marks of a button from right to left. The buttons
	// are 0..5 = 5 Secs / 1 Min / 5 Mins / 30 Mins / 1 Hour / 1 Day (shown while that player is on the geoscape) and
	// 6..11 = Intercept / Bases / Graphs / Ufopaedia / Options / Funding (while that player is looking at that screen).
	CoopPlayerText *_peerMarker[12][COOP_MAX_SEATS - 1];
	// coop: the partners' geoscape cursors, over the globe and the side panel
	CoopGeoCursorLayer *_partnerCursors;
	Timer *_gameTimer, *_zoomInEffectTimer, *_zoomOutEffectTimer, *_dogfightStartTimer, *_dogfightTimer;
	bool _pause, _zoomInEffectDone, _zoomOutEffectDone;
	// coop: set by popup(), cleared by the first timeAdvance() that runs with no popup in the way; a co-op
	// client's "time" heartbeat asks the host to hold the shared clock while it is set (see think()).
	bool _coopPopupHold = false;
	// coop, HOST: a craft's window is on its way to the owner on another machine, and since when (craftWindowSent)
	bool _craftWindowWait = false;
	Uint32 _craftWindowAt = 0;
	static constexpr Uint32 CRAFT_WINDOW_WAIT_MS = 1000;
	// coop test-harness: where harnessClockSteps() wants the number of steps, instead of the steps themselves
	int *_harnessClockSteps = nullptr;
	std::string _coopAlienWorldSent;   // what the alien players were last told of their bases, and when
	Uint32 _coopAlienWorldSentAt = 0;
	// coop: set at the first lose cutscene; a co-op frame walks several 5-second steps, and each reaches the loss check
	bool _coopLossCutscenePushed = false;
	// coop: what coopSnapshotsDue() saw when it last said yes, and when.
	struct CoopSnapshotMark
	{
		const SavedGame *save = nullptr;
		int64_t clock = 0;
		const TextButton *speed = nullptr;
		bool popups = false, popupHold = false, dogfight = false;
		Uint32 at = 0;
	};
	CoopSnapshotMark _coopSnapshotMark;
	/// coop: is a dogfight window open (not minimized) on this machine?
	bool coopDogfightOpen() const;
	/// coop: does the partner need this pass's geoscape snapshots?
	bool coopSnapshotsDue();
	Text *_txtDebug;
	ComboBox *_cbxRegion, *_cbxZone, *_cbxArea, *_cbxCountry;
	Text *_txtSlacking;
	Text *_txtTraining;
	std::list<State*> _popups;
	std::list<DogfightState*> _dogfights, _dogfightsToBeStarted;
	std::vector<Craft*> _activeCrafts;
	// Separate host-side guard: do not queue one storage dialog per simulated
	// hour while the owner is already resolving the same overfull base.
	std::set<const Base*> _separateStorageAlerts;
	size_t _minimizedDogfights;
	int _slowdownCounter;

	// Shared/replicated SHARED dogfights.
	// HOST emission bookkeeping: a monotonically increasing membership epoch and the
	// signature of the last-broadcast membership set (so df_open fires only on a real
	// change). REPLICA: the epoch of the last df_open applied (guards df_state against
	// the reshuffle race) plus the desired membership set it reconciles its
	// render-only windows against every think() (opens a window as soon as the craft +
	// UFO are replicated, closes windows no longer in the set).
	// commandingSeat = lastCraftOrderSeat(craft), carried in df_open so a
	// replica opens the window minimized unless it IS the commanding seat (<=0 = host-
	// commanded/HK -> the host commands, so every client gets the minimized icon).
	struct DfMember { std::string craftType; int baseId; int craftId; int ufoId; bool ufoIsAttacking; int commandingSeat; };
	int _dfEpoch = 0;
	std::string _dfMembershipSig;
	// A globe built anew (OK in Options, a world from the host) starts without this
	// bookkeeping, while the other machine keeps its own. HOST: the set goes out whether it
	// changed or not - the old globe's dogfights ended with it, or the second player asked.
	// Only then: df_open also carries the host's funds, which hide a desync of that wallet.
	// REPLICA: this globe has asked the host for the set.
	bool _dfSetUnsent = false;
	bool _dfSetRequested = false;
	int _dfReplicaEpoch = 0;
	std::vector<DfMember> _dfDesired;
	// Dual-clock fix: the host's authoritative "any
	// non-minimized dogfight window on the host", adopted from df_state. On a replica
	// this - NOT the replica's own local minimize - gates whether the world clock runs,
	// so host and replica agree regardless of a replica's per-machine minimize choice.
	bool _dfHostAnyOpen = true;
	// coop: the index (SavedGame::getBases()) of the base whose co-op base defense waits for the
	// partner after its start failed on a lost partner; -1 = none. think() starts it again once RESUME made this the top state.
	int _coopRearmBase = -1;
	/// coop: starts the waiting base defense again (host, partner back, no battle in flight).
	void coopStartRearmedBaseDefense();
	/// HOST: emit df_open on a membership change (or when it is due, _dfSetUnsent) + one df_state frame per tick.
	void sharedBroadcastDogfights();
	/// REPLICA: reconcile render-only windows toward _dfDesired (open new, close gone).
	void sharedReconcileReplicaDogfights();
	/// REPLICA: delete the UFOs the host no longer lists (marked by the position snapshot).
	void replicaRemoveDespawnedUfos();

	// Landing broker (HOST only). A craft reached a landable target: the players who
	// decide about it are asked - every player in SHARED, the craft's owner in SEPARATE -
	// and the craft waits there. This map is both the "already asked, do not ask again
	// every tick" guard and the stash of the world data the dialog needs, which only the
	// host's globe can compute.
	struct SharedLandingPrompt
	{
		Texture* missionTexture;
		Texture* globeTexture;
		int shade;
		Target* target;               // what the craft was at when the question was asked (compared, never used)
		CoopVoteRule::Ballot answers;
		int number = 0;               // a question that is asked again has a new number
		bool patrol = false;          // a player who said NO wants the craft to stay where it is
		bool askAgain = false;        // a battle came in between: everybody is asked again after it
		Uint32 sentTicks = 0;
	};
	std::map<Craft*, SharedLandingPrompt> _sharedLandingPending;
	int _landingNumber = 0;
	// REPLICA: the questions this player has answered. The host repeats a question until it has the answer.
	std::set<int> _landingAnswered;
	/// HOST: asks everybody who decides about this landing, with no answers yet.
	void askAboutLanding(Craft* craft, SharedLandingPrompt& prompt);
	/// HOST: sends the question to the other machines.
	void sendLandingQuestion(Craft* craft, SharedLandingPrompt& prompt);
	// coop: X-COM battle requests waiting for this globe on a host that plays the aliens
	struct XcomBattleRequest { Craft* craft; bool cydonia; bool yes; bool patrol; };
	std::vector<XcomBattleRequest> _xcomBattleRequests;
	/// Broker this landing to the players who decide about it instead of asking here.
	/// True = brokered (the caller must NOT pop its own dialog).
	bool brokerSharedLanding(Craft* craft, Texture* missionTexture, Texture* globeTexture, int shade);

	/// Update list of active crafts.
	const std::vector<Craft*>* updateActiveCrafts();

	void cbxRegionChange(Action *action);
	void cbxZoneChange(Action *action);
	void cbxAreaChange(Action *action);
	void updateZoneInfo();
	void cbxCountryChange(Action *action);

public:
	/// Creates the Geoscape state.
	GeoscapeState();
	/// Cleans up the Geoscape state.
	~GeoscapeState();
	// coop
	void startCoopMission();
	/// coop: the start of this host's co-op base defense failed on a lost partner - put back what
	/// it took from the base and wait for the partner (think() starts it again); returns the battle marks cleared.
	int coopRearmBaseDefense();
	/// Handle keypresses.
	void handle(Action *action) override;
	/// Updates the palette and timer.
	void init() override;
	/// Runs the timer.
	void think() override;
	/// Displays the game time/date. (+Funds)
	void timeDisplay();
	/// Advances the game timer.
	void timeAdvance();
	/// Trigger whenever 5 seconds pass.
	void time5Seconds();
	/// Trigger whenever 10 minutes pass.
	void time10Minutes();
	void ufoHuntingAndEscorting();
	void baseHunting();
	/// Trigger whenever 30 minutes pass.
	void time30Minutes();
	/// Pops up a geoscape event whose time has come (unless interrupted).
	void fireGeoscapeEvent(GeoscapeEvent* ge);
	void ufoDetection(Ufo* ufo, const std::vector<Craft*>* activeCrafts);
	/// Trigger whenever 1 hour passes.
	void time1Hour();
	/// Trigger whenever 1 day passes.
	void time1Day();
	/// Trigger whenever 1 month passes.
	void time1Month();
	/// Trigger whenever 1 month passes.
	void time1MonthCoop();
	/// Resets the timer to minimum speed.
	void timerReset();
	/// Displays a popup window. coop: @a forAlienSide also shows it to a PvP campaign's alien player, whose machine
	/// otherwise shows only its own windows.
	void popup(State *state, bool forAlienSide = false);
	/// Gets the Geoscape globe.
	Globe *getGlobe() const;
	/// Gets the side panel: the 64 x 200 picture behind the toolbar and speed buttons.
	Surface *getSidePanel() const;
	/// Handler for clicking the globe.
	void globeClick(Action *action);
	/// Route targets found under one globe click. Public for the co-op harness.
	void openGlobeTargets(const std::vector<Target*>& targets);
	/// Handler for clicking the Intercept button.
	void btnInterceptClick(Action *action);
	/// Handler for clicking the UFO Tracker button.
	void btnUfoTrackerClick(Action *action);
	/// Handler for clicking the TechTreeViewer button.
	void btnTechTreeViewerClick(Action *action);
	/// Handler for clicking the [SelectMusicTrack] button.
	void btnSelectMusicTrackClick(Action *action);
	/// Handler for clicking the [GlobalProduction] key.
	void btnGlobalProductionClick(Action *action);
	/// Handler for clicking the [GlobalResearch] key.
	void btnGlobalResearchClick(Action *action);
	/// Handler for clicking the [GlobalAlienContainment] key.
	void btnGlobalAlienContainmentClick(Action *action);
	/// Handler for clicking the [DogfightExperience] key.
	void btnDogfightExperienceClick(Action *action);
	/// Handler for clicking the [Debug] key.
	void btnDebugClick(Action *action);
	/// Handler for clicking the Bases button.
	void btnBasesClick(Action *action);
	/// Handler for clicking the Graph button.
	void btnGraphsClick(Action *action);
	/// Handler for clicking the Ufopaedia button.
	void btnUfopaediaClick(Action *action);
	/// Handler for clicking the Options button.
	void btnOptionsClick(Action *action);
	/// Handler for clicking the Funding button.
	void btnFundingClick(Action *action);
	/// Handler for pressing the Rotate Left arrow.
	void btnRotateLeftPress(Action *action);
	/// Handler for releasing the Rotate Left arrow.
	void btnRotateLeftRelease(Action *action);
	/// Handler for pressing the Rotate Right arrow.
	void btnRotateRightPress(Action *action);
	/// Handler for releasing the Rotate Right arrow.
	void btnRotateRightRelease(Action *action);
	/// Handler for pressing the Rotate Up arrow.
	void btnRotateUpPress(Action *action);
	/// Handler for releasing the Rotate Up arrow.
	void btnRotateUpRelease(Action *action);
	/// Handler for pressing the Rotate Down arrow.
	void btnRotateDownPress(Action *action);
	/// Handler for releasing the Rotate Down arrow.
	void btnRotateDownRelease(Action *action);
	/// Handler for left-clicking the Zoom In icon.
	void btnZoomInLeftClick(Action *action);
	/// Handler for right-clicking the Zoom In icon.
	void btnZoomInRightClick(Action *action);
	/// Handler for left-clicking the Zoom Out icon.
	void btnZoomOutLeftClick(Action *action);
	/// Handler for right-clicking the Zoom Out icon.
	void btnZoomOutRightClick(Action *action);
	/// Blit method - renders the state and dogfights.
	void blit() override;
	/// Globe zoom in effect for dogfights.
	void zoomInEffect();
	/// Globe zoom out effect for dogfights.
	void zoomOutEffect();
	/// Multi-dogfights logic handling.
	void handleDogfights();
	void handleDogfightMultiAction(int button);
	/// Dogfight experience handling.
	void handleDogfightExperience();
	/// Gets the number of minimized dogfights.
	int minimizedDogfightsCount();
	/// Starts a new dogfight.
	void startDogfight();
	/// SHARED: open a render-only replica dogfight window for a craft/UFO
	/// pair on THIS (replica) machine - mirrors the vanilla start block. @a
	/// ufoIsAttacking carries the HK flag from df_open so the ctor derives the same
	/// static-per-fight fields (disable flags, initial mode) as the host.
	/// @a startMinimized opens the replica window as a minimized icon (the
	/// presentation policy: only the commanding seat gets the full window).
	void startSharedDogfight(Craft* craft, Ufo* ufo, bool ufoIsAttacking,
		bool startMinimized = false, bool harnessHold = false);
	/// HOST: a replica's globe is new and knows no dogfight: send it the set (df_open) on the next tick, if there is one.
	void sharedResendDogfightSet() { _dfSetUnsent = _dfSetUnsent || !_dogfights.empty() || !_dogfightsToBeStarted.empty(); }
	/// REPLICA: adopt a df_open membership set (opens/closes windows).
	void sharedApplyDogfightMembership(const Json::Value& dogfights, int epoch);
	/// REPLICA: adopt a df_state frame set (epoch-guarded; routes each
	/// frame to the matching render-only window by (craftId,ufoId)).
	void sharedApplyDogfightState(const Json::Value& root);
	/// HOST: apply a replicated df_cmd to the authoritative DogfightState
	/// for (craftId,craftType,ufoId). Returns false if no such live fight exists
	/// (stale/reshuffled membership -> the caller drops + logs once).
	bool sharedApplyDogfightCmd(int baseId, int craftId, int ufoId, const std::string& craftType,
	                           const std::string& action, int arg);
	/// HOST: the player in @a seat answered a brokered landing prompt. The first YES generates
	/// the battle exactly as the host's own ConfirmLandingState would. When everybody who was asked
	/// has said NO, the craft patrols here / returns to base.
	void sharedLandingReply(Craft* craft, int seat, bool yes, bool patrol,
		bool hostDialogAnswered = false);
	/// HOST: keeps the open landing questions alive, on every pass and under any screen.
	void updateLandingQuestions();
	/// The window that asks about this craft on this machine, shown or queued; null without one.
	ConfirmLandingState* landingWindow(const Craft* craft) const;
	/// Closes the windows that ask about this craft on this machine.
	void closeLandingWindows(const Craft* craft);
	/// REPLICA: this player has answered the question with this number.
	void landingAnswered(int number) { _landingAnswered.insert(number); }
	/// REPLICA: has this player answered the question with this number?
	bool hasAnsweredLanding(int number) const { return _landingAnswered.count(number) != 0; }
	/// coop: queues an X-COM player's battle request (a landing answer or the final mission) until this globe is on top,
	/// on a host that plays the aliens.
	void queueXcomBattleRequest(Craft* craft, bool cydonia, bool yes, bool patrol);
	/// coop: drops the waiting X-COM battle requests (the X-COM player left).
	void clearXcomBattleRequests();
	/// SHARED replica: a craft reached its patrol waypoint on the host (patrol_prompt).
	/// Pops the "reached destination" alert and clears the stale destination line +
	/// orphan waypoint marker the client's frozen sim never would.
	void clientCraftReachedWaypoint(Craft* craft);
	/// Shows (or, for another Separate player's base, applies) a base loss.
	void showBaseDestroyed(Base* base, Ufo* ufo, bool missiles);
	/// coop: PvP on one world: opens this machine's ending when X-COM's last base is gone, without a step of the clock.
	void showLastBaseLost();
	/// Test-harness: is a brokered landing decision outstanding on this host?
	bool hasSharedLandingPending() const { return !_sharedLandingPending.empty(); }
	/// Test-harness: the open landing questions with the answer of every player who is asked.
	Json::Value landingQuestions() const;
	/// Test-harness introspection of the live dogfight list.
	const std::list<DogfightState*>& getDogfights() const { return _dogfights; }
	/// coop: ends and deletes every dogfight (open, minimized or waiting to start) on @a ufo; co-op code
	/// calls it right before it deletes that UFO (a partner's mirror), as vanilla's time5Seconds() does for a destroyed UFO.
	void coopDropDogfightsFor(Ufo* ufo);
	/// coop: drops (deletes) every queued popup that holds one of @a doomed - co-op mirrors about to be
	/// deleted - so none opens later on a freed object. Returns how many were dropped.
	int coopDropQueuedPopupsHolding(const std::vector<Target*>& doomed);
	/// Test-harness: dogfights queued but not yet started.
	size_t pendingDogfightCount() const { return _dogfightsToBeStarted.size(); }
	/// coop test-harness: the dogfights (@a pending: those queued to start) whose UFO pointer is not in the
	/// saved game's UFO list - compared as pointers, never dereferenced.
	int harnessDanglingDogfights(bool pending) const;
	/// coop test-harness: how many such dogfights handleDogfights() has met since the game started (every GeoscapeState).
	static int harnessDanglingDogfightsSeen();
	/// coop test-harness: how many times this process ran month zero (every GeoscapeState).
	static int harnessMonthZeroRuns();
	/// coop: the pointers a geoscape popup (UfoDetectedState, MissionDetectedState, TargetInfoState, InterceptState,
	/// ConfirmDestinationState, MultipleTargetsState, UfoTrackerState, GeoscapeCraftState) holds; copied, never dereferenced. Returns
	/// true when @a state is such a popup, even one that holds nothing.
	static bool coopHeldTargets(State* state, std::vector<Target*>& out);
	/// coop: the crafts a geoscape window or notice holds - the INTERCEPT list, a destination pick, list or confirm,
	/// a patrol, dogfight, landing, Cydonia or pilots notice (in SHARED: the crafts of every base); copied, never dereferenced. Returns
	/// true when @a state is one of those nine windows, even one that holds nothing.
	static bool coopHeldCrafts(State* state, std::vector<Target*>& out);
	/// coop: the popups queued to open (pushed one per think while the geoscape is on top).
	const std::list<State*>& coopQueuedPopups() const { return _popups; }
	/// Test-harness: this machine's dogfight membership epoch (host: the
	/// current _dfEpoch it broadcasts; replica: _dfReplicaEpoch, the epoch of the last
	/// df_open it applied). Lets a test assert host/replica epoch lock-step across an
	/// HK reshuffle (no stale-epoch window survives).
	int harnessDogfightEpoch() const;
	/// Get first free dogfight slot: a place on this machine's screen, or a number among all running dogfights.
	int getFirstFreeDogfightSlot(bool onScreen);
	/// How many dogfights count for the limit of four when this craft wants to start one.
	size_t dogfightsBeside(const Craft* craft) const;
	/// Handler for clicking the timer button.
	void btnTimerClick(Action *action);
	/// Selects a time-speed button by index (0=5s,1=1min,2=5min,3=30min,4=1hr,5=1day). For the test harness.
	void setTimeSpeedIndex(int idx);
	/// the index of the currently selected time-speed button in the same order, or -1. For the test harness.
	int getTimeSpeedIndex() const;
	/// How many 5-second steps the clock would run now with the selected speed. Nothing runs. For the test harness.
	int harnessClockSteps();
	/// Gets the button that shows where another player is: 0-5 the speed buttons, 6-11 the toolbar buttons, -1 none.
	int getPeerButton(int seat) const;
	/// Gets the co-op ally markers of a button that are in use, from left to right. For the test harness.
	std::vector<Text*> getPeerMarkers(int button) const;
	/// Updates the co-op ally markers on the speed/toolbar buttons.
	void updatePeerSpeedIndicators();
	/// What the clock rule has to know about every other player (co-op).
	std::vector<CoopClockRule::Player> coopClockPlayers() const;
	/// HOST: stops the clock until the owner of a craft has the window that was sent.
	void craftWindowSent();
	/// Tells the other player which geoscape sub-screen this player navigated to (0..5).
	void sendCoopFocus(int screen);
	/// Maps an event popup to the ally-marker toolbar button (0..5), or -1 to leave it yellow (busy).
	int coopFocusForPopup(State *state);
	/// Process a mission site
	bool processMissionSite(MissionSite *site);
	/// Handles base defense
	void handleBaseDefense(Base *base, Ufo *ufo);
	/// Update the resolution settings, we just resized the window.
	void resize(int &dX, int &dY) override;
	/// Handle alien mission generation.
	/// eventOwnerPlayerName: the Separate owner of the event whose mission scripts run.
	void determineAlienMissions(bool isNewMonth = true, const RuleEvent* p_eventRules = nullptr,
		const std::string& eventOwnerPlayerName = std::string());
private:
	bool attemptAlienRaceEvolution(int month, AlienBase* ab) const;
	/// Process each individual mission script command.
	bool processCommand(RuleMissionScript *command, const std::string& ownerPlayerName = std::string());
	bool buttonsDisabled();
	void updateSlackingIndicator();
};

}
