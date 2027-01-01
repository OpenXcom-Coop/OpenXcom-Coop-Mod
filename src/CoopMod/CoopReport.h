#pragma once
/*
 * Copyright 2010-2026 OpenXcom Developers.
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
#include <cstddef>
#include <functional>
#include <string>
#include <vector>
#include <SDL.h>
#include <json/json.h>
#include "../Engine/State.h"

namespace OpenXcom
{

class Game;
class Action;
class Window;
class Text;
class TextButton;

/**
 * coop: automatic desync and crash reports (issue #253).
 *
 * A report zip is written on disk first (SharedEcon::writeDesyncBundle, the crash bundle at the next
 * launch). Then CoopReport::raise() does what the player's setting (Options::coopAutoReport) says:
 *  - Ask every time: the report window (CoopReportState) asks SEND ONCE / DON'T SEND;
 *  - Always send:    the zip is sent to the report relay in the background, and a corner notice says so;
 *  - Never send:     only the corner notice ("Desync detected and repaired" / "Crash detected").
 * A click on the corner notice opens the same window, which explains what a report holds and lets the
 * player change the setting. Uploads never block the game: they run on a worker thread and their result
 * comes back through CoopReport::think() on the main thread.
 */
namespace CoopReport
{

/// The values of Options::coopAutoReport.
enum Mode { MODE_ASK = 0, MODE_ALWAYS = 1, MODE_NEVER = 2, MODE_COUNT = 3 };

enum class Kind { BattleDesync, WorldDesync, Crash };

/// Where a report stands; picks the window's status line and buttons.
enum class Outcome
{
	Pending,  ///< not decided yet (Ask every time)
	Sending,  ///< the upload is running
	Sent,     ///< the relay accepted it
	Failed,   ///< the upload failed (no retry; the player may SEND ONCE or report it by hand)
	NotSent   ///< Never send, or DON'T SEND
};

struct Report
{
	Kind kind = Kind::BattleDesync;
	std::string zipPath;     ///< the report zip on this machine
	std::string reportId;    ///< the desync's id, the same in both players' reports; empty for a crash
	bool repaired = true;    ///< a desync: the automatic repair made both games match again
	std::string player;      ///< a desync, on the host: the player whose copy was wrong; empty on that player's own machine
	int seat = -1;           ///< a desync: the seat of the player whose copy was wrong; -1 = not known
	std::string githubUrl;   ///< REPORT ON GITHUB: a prefilled new-issue page
	Outcome outcome = Outcome::Pending;
	bool sentByPlayer = false; ///< SEND ONCE sent it (the notice then does not say "automatically")
};

/// The player's setting, clamped to a valid Mode.
Mode mode();
/// Sets and saves the player's setting.
void setMode(Mode m);
/// Label keys for a mode: the option row's short value and the window's button.
const char* modeShortKey(Mode m);

/// A report zip is on disk: ask, send or only tell, by the player's setting.
void raise(Game* game, const Report& report);
/// Starts the upload of @a report in the background; the result arrives through think().
void send(Game* game, const Report& report);

/// The relay's (and Discord's) limit for one report file.
const long long MAX_REPORT_BYTES = 20LL * 1024 * 1024;

/// Where uploads go: OXC_REPORT_URL when it is set; else nothing under the test harness (OXC_TEST_PORT), so a
/// test run never posts to the real channel; else the report relay.
std::string relayUrl();
/// The game version the relay prints, e.g. "2.0.290.0-nightly" (only [0-9A-Za-z._+-], as the relay accepts).
std::string reportVersion();

/// A desync report written on this machine whose repair has not finished: one per kind (battle, campaign) and per
/// Report::seat, a newer one replaces it. @a over says its battle or campaign ended without a repair: once that has held for
/// 2 s with the geoscape or the main menu on top, think() raises the report as not repaired. Any thread.
void setPending(const Report& report, std::function<bool()> over);
/// For raisePending() and settlePending(): the reports about every player's copy.
const int EVERY_SEAT = -2;
/// Raises the pending report of @a kind about the copy of @a seat now; false when there is none. When several match, the
/// others are settled the same way and follow one after the other. Main thread.
bool raisePending(Game* game, Kind kind, bool repaired, int seat = EVERY_SEAT);
/// Marks the pending report of @a kind about the copy of @a seat settled, from any thread: think() raises it once the
/// geoscape, a battle or the main menu is on top, one at a time. No pending report: nothing happens.
void settlePending(Kind kind, bool repaired, int seat = EVERY_SEAT);
/// A new desync id: 16 random hex digits. The detecting machine makes it, and both players' reports carry it.
std::string newReportId();
/// @a id cut to what a report id may hold (hex digits, at most 32); a peer's id is checked with it.
std::string cleanReportId(const std::string& id);

/// The loading screen is up, or the main menu is not back yet after it. The loading screen's second thread deletes the
/// fonts, the rules and the language and loads them again, so nothing of the reports may be made, drawn or clicked.
bool dataLoads(Game* game);
/// Per frame (Game::run): delivers finished uploads and expires the corner notice.
void think(Game* game);
/// Draws the corner notice over everything but the cursor, on an 8-bit or a 32-bit frame (Game::run).
void drawNotice(Game* game, SDL_Surface* screen);
/// Routes a click on the corner notice; true when it took the event (Game::run).
bool handleNotice(Game* game, Action* action);
/// The first free row below the corner notice, so the mini chat starts under it; 0 when hidden.
int noticeBottom();
/// Copies @a text's letters onto @a dst (an 8-bit or a 32-bit frame) at (@a dx, @a dy) in one flat @a color (a pixel
/// value of @a dst's format), so the text reads on any palette. Draw the text with color 0 first.
void copyTextFlat(Text* text, SDL_Surface* dst, int dx, int dy, Uint32 color);

/// Shows the corner notice for @a report (its text follows the report's kind and outcome).
void showNotice(Game* game, const Report& report);
/// Shows the corner notice of a bug report (@a feedbackKind 0) or a feature request (1): the one @a line, in the
/// warning color when @a warning is set, and no "click" line. Like every notice it replaces one that is showing.
void showFeedbackNotice(Game* game, int feedbackKind, const std::string& line, bool warning);

/// Test hooks (TestServer): report_show, report_notice, report_state, report_click_notice. True when
/// @a cmd was one of them and @a resp is filled.
bool executeTestCommand(Game* game, const std::string& cmd, const Json::Value& req, Json::Value& resp);

} // namespace CoopReport

/**
 * coop: the report window. One window for every report moment: the Ask-every-time question, and the
 * details a click on the corner notice opens. Top to bottom: what happened (after a desync, first,
 * whether the game was repaired), whether the report was sent, what a report holds and does not hold,
 * the setting for future reports, then SEND ONCE / DON'T SEND (or OK), OPEN FOLDER and REPORT ON GITHUB.
 * Palette handling as the older desync notice: the co-op lobby's combination in battle, else the screen
 * underneath.
 */
class CoopReportState : public State
{
	friend class CoopReportLift;
  private:
	CoopReport::Report _report;
	Window *_window;
	Text *_txtTitle, *_txtStatus, *_txtSendState, *_txtContents, *_txtFuture;
	TextButton *_btnMode[CoopReport::MODE_COUNT];
	TextButton *_modeGroup;
	TextButton *_btnSend, *_btnClose, *_btnOpenFolder, *_btnGithub;
	int _modeOnOpen;
	void buildLayout();
	void refreshSendState();
	void closeWindow();
  public:
	CoopReportState(const CoopReport::Report &report);
	~CoopReportState() override;
	const CoopReport::Report &getReport() const { return _report; }
	/// Harness introspection: the window's texts and visible buttons.
	Json::Value describe() const;
	void btnModeClick(Action *action);
	void btnSendClick(Action *action);
	void btnCloseClick(Action *action);
	void btnOpenFolderClick(Action *action);
	void btnGithubClick(Action *action);
	/// Test hook: how many report windows were opened this process.
	static int s_openCount;
};

/**
 * coop: the report windows on top of the stack close while the screens under them close (the geoscape popups that hold
 * a base, craft or UFO the host deletes, coopCloseMirrorHolders), and open again on top, with the same report and the
 * same setting to save, when the lift ends. Only the top of the stack thinks and draws, so the player sees the popups
 * under the window go and the window stay.
 */
class CoopReportLift
{
  public:
	/// Closes the report windows at the top of the stack; nothing when the top is not one.
	explicit CoopReportLift(Game *game);
	/// Opens the closed windows again on top.
	~CoopReportLift();
	CoopReportLift(const CoopReportLift &) = delete;
	CoopReportLift &operator=(const CoopReportLift &) = delete;
	/// How many screens at the top of the stack are report windows; 0 when the top is not one.
	static size_t blockSize(Game *game);
  private:
	/// A closed window: its report and the setting it saves on close when it changed.
	struct Reopen
	{
		CoopReport::Report report;
		int modeOnOpen;
	};
	Game *_game;
	std::vector<Reopen> _reopen; ///< bottom to top
};

}
