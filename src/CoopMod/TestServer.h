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
#include <atomic>
#include <deque>
#include <mutex>
#include <string>
#include <thread>

#include <json/json.h>

namespace OpenXcom
{

class Game;

/**
 * Automation/test command server. Only active when the OXC_TEST_PORT
 * environment variable is set: listens on 127.0.0.1:<port> for one client
 * speaking newline-delimited JSON commands, and executes them on the main
 * thread via pump() (called once per frame from Game::run). Lets an external
 * driver load saves, host/join coop sessions, inspect soldiers/coop state and
 * trigger soldier transfers without a human at the keyboard.
 */
class TestServer
{
public:
	static TestServer& instance();

	// Reads OXC_TEST_PORT; if set, starts the listener thread. Safe to call
	// more than once. Called from Game::run() startup.
	void startFromEnvironment(Game* game);
	// Executes queued commands on the main thread. Called once per frame.
	void pump();
	// Stops the listener thread (called from shutdown).
	void stop();

private:
	TestServer() = default;
	void ioThread(int port);
	std::string execute(const std::string& line);
	/// TEST-ONLY `pump_hold` (see its comment in TestServer.cpp). True = @a line was that command and @a resp holds
	/// its final reply. Lives beside pump(), not in execute(), because it waits on the inbox pump() drains.
	bool pumpHold(const std::string& line, std::string& resp);
	/// Extra dispatchers. execute()'s command chain is at MSVC's 128-block nesting
	/// limit (C1061), so newer commands get their own dispatcher; execute() tries
	/// this one first. True = @a cmd was handled here.
	bool executeShared10(const std::string& cmd, const Json::Value& req, Json::Value& resp);
	/// Second sub-dispatcher: after an upstream rebase re-stacked commands onto the
	/// chain it tipped C1061 again, so the back half of execute()'s chain lives here.
	/// execute() tries this after executeShared10. True = @a cmd was handled here.
	bool executeShared11(const std::string& cmd, const Json::Value& req, Json::Value& resp);
	bool executeBaseScreens(const std::string& cmd, const Json::Value& req, Json::Value& resp);
	/// Third sub-dispatcher: battlescape item/fire introspection + drivers (issue #74).
	/// execute() tries this FIRST, so it never grows execute()'s own if/else chain.
	bool executeBattle12(const std::string& cmd, const Json::Value& req, Json::Value& resp);
	/// Fourth sub-dispatcher: battle-lane introspection
	/// (event_log/event_state/hash_now/corrupt_bucket/corrupt_next_blob/
	/// battle_intent/inject_ev), plus the
	/// deterministic placement test commands battle_teleport_unit/
	/// battle_teleport_all (TEST-ONLY: applied to each machine independently
	/// by the harness with identical absolute arguments; emit nothing; never
	/// call from product code). Same C1061-avoidance reason as the three
	/// dispatchers above.
	bool executeIntrospect13(const std::string& cmd, const Json::Value& req, Json::Value& resp);
	/// Join-check hooks (server browser rows, the incompatible-mods screen, the
	/// reported build version and mod list). executeIntrospect13 tries it first.
	bool executeJoinChecks14(const std::string& cmd, const Json::Value& req, Json::Value& resp);
	/// PvP side probes (coop_sides). executeJoinChecks14 tries it first.
	bool executeSides15(const std::string& cmd, const Json::Value& req, Json::Value& resp);
	/// The alien player's globe probes (globe_view, alien_view, xcom_base_found, place_craft, xcom_detect_ufo).
	bool executeAlienGlobe16(const std::string& cmd, const Json::Value& req, Json::Value& resp);
	/// The alien player's information screens probe (alien_screens). executeSides15 tries it first.
	bool executeAlienScreens17(const std::string& cmd, const Json::Value& req, Json::Value& resp);
	/// The month-zero probe (month_zero_runs). executeAlienScreens17 tries it first.
	bool executeHostAliens18(const std::string& cmd, const Json::Value& req, Json::Value& resp);
	bool executeOwnerScreens(const std::string& cmd, const Json::Value& req, Json::Value& resp);
	/// Crew hooks (craft_seat_shares, craft_crew_raw, soldier_split), in TestServerCrew.cpp. executeOwnerScreens tries it first.
	bool executeCrews(const std::string& cmd, const Json::Value& req, Json::Value& resp);
	/// PvP one-world probes (pvp_funds_shown, send_peer_message, pvp_bases_found). executeSides15 tries it first.
	bool executePvpWorld16(const std::string& cmd, const Json::Value& req, Json::Value& resp);
	/// Battle staging where the host plays the aliens (remove_mission_site). executeSides15 tries it first.
	bool executeHostAliensBattle19(const std::string& cmd, const Json::Value& req, Json::Value& resp);
	/// Results the host works out alone (lose_craft, lost_crafts, send_to_alien_base). executeHostAliensBattle19 tries it first.
	bool executeHostResults21(const std::string& cmd, const Json::Value& req, Json::Value& resp);
	/// Base-defence window probe (base_defense_view). executeSides15 tries it first.
	bool executeBaseDefense20(const std::string& cmd, const Json::Value& req, Json::Value& resp);
	/// Own-cursor colour hooks (cursor_colours, open_graphs, open_article). executeIntrospect13 tries it after
	/// the join checks.
	bool executeCursorColours(const std::string& cmd, const Json::Value& req, Json::Value& resp);
	/// Geoscape ally-marker hook (peer_marks). executeIntrospect13 tries it after the own-cursor colour hooks.
	bool executePeerMarks(const std::string& cmd, const Json::Value& req, Json::Value& resp);
	bool executeClockRule(const std::string& cmd, const Json::Value& req, Json::Value& resp);
	bool executeVoteRule(const std::string& cmd, const Json::Value& req, Json::Value& resp);
	bool executeOrderLine(const std::string& cmd, const Json::Value& req, Json::Value& resp);
	/// Commands about the players of a session (clock_rule, split_battle, ...), in TestServerSeats.cpp. executeIntrospect13 tries it after
	/// the ally-marker hook.
	bool executeSeats(const std::string& cmd, const Json::Value& req, Json::Value& resp);
	int faultSeat(const std::string& cmd, const Json::Value& req, Json::Value& resp);
	/// Geoscape cursor hook (geo_cursors). executeIntrospect13 tries it after the ally-marker hook.
	bool executeGeoCursors(const std::string& cmd, const Json::Value& req, Json::Value& resp);
	/// Partner geoscape cursor drawing hook (geo_cursor_marks). executeIntrospect13 tries it after the cursor hook.
	bool executeGeoCursorMarks(const std::string& cmd, const Json::Value& req, Json::Value& resp);
	/// Campaign player list hook (campaign_roster). executeIntrospect13 tries it after the partner cursor drawing hook.
	bool executeCampaignRoster(const std::string& cmd, const Json::Value& req, Json::Value& resp);
	/// Alien mission report (mission_links). executeIntrospect13 tries it before the campaign player list hook.
	bool executeMissionLinks(const std::string& cmd, const Json::Value& req, Json::Value& resp);
	/// First base placement hook (site_watch). executeIntrospect13 tries it after the cursor drawing hook.
	bool executeSiteWatch(const std::string& cmd, const Json::Value& req, Json::Value& resp);
	/// Scripted battle values hook (battle_script_values). executeIntrospect13 tries it after the first base placement hook.
	bool executeBattleScriptValues(const std::string& cmd, const Json::Value& req, Json::Value& resp);
	/// Top screen hooks (top_lists, set_text_edit). executeIntrospect13 tries them after the scripted battle values hook.
	bool executeTopScreen(const std::string& cmd, const Json::Value& req, Json::Value& resp);
	/// Text hooks (name_list, top_texts). executeIntrospect13 tries them after the top screen hooks.
	bool executeTexts(const std::string& cmd, const Json::Value& req, Json::Value& resp);
	/// Battle event queue hook (hold_battle_events). executeIntrospect13 tries it after the scripted battle values hook.
	bool executeBattleEvents(const std::string& cmd, const Json::Value& req, Json::Value& resp);
	/// Open base window hooks (window_open, window_craft). execute tries it after the base-screen hooks.
	bool executeOpenWindows(const std::string& cmd, const Json::Value& req, Json::Value& resp);
	/// raise_error (test_crash_two_errors.py): a real error that the game survives, or one that ends it.
	bool executeErrors(const std::string& cmd, const Json::Value& req, Json::Value& resp);
	/// load_pictures (test_mods_menu_newer_oxce_master.py, test_host_bmp_pictures.py): loads one picture many times.
	/// inject_at_load (test_report_during_reload.py): input that arrives while the loading screen is up.
	bool executeLoading(const std::string& cmd, const Json::Value& req, Json::Value& resp);
	void injectAtLoad();

	Game* _game = nullptr;
	std::thread _thread;
	std::atomic<bool> _running{false};
	std::mutex _mutex;
	std::deque<std::string> _inbox;
	std::deque<std::string> _outbox;
};

}
