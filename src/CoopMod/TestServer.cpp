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
// Ephemeral-port probe (bring-up plumbing, test-only): bind an OS-assigned port
// on loopback and read it back via getsockname, so the harness never hardcodes a
// coop/control port. Winsock must precede any windows.h that SDL later pulls in,
// so these come first, before every other include. NOMINMAX keeps windows.h from
// defining the min/max macros that would clobber std::numeric_limits<>::min() in
// the Engine/Mod headers below; WIN32_LEAN_AND_MEAN keeps it from dragging in the
// legacy winsock.h that conflicts with winsock2.h.
#ifdef _WIN32
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <winsock2.h>
#include <ws2tcpip.h>
#pragma comment(lib, "ws2_32.lib")
#else
#include <sys/socket.h>
#include <netinet/in.h>
#include <arpa/inet.h>
#include <unistd.h>
#endif
#include <cstdio>
#include <cstring>
#include "TestServer.h"

#include <algorithm>
#include <atomic>
#include <cerrno>
#include <chrono>
#include <cstdlib>
#include <fstream>
#include <functional>
#include <set>
#include <typeinfo>

#include <json/json.h>
#include <SDL_net.h>
#include <SDL.h>

#include "../Engine/Action.h"
#include "../Engine/Font.h" // (test-only): load_pictures
#include "../Engine/Game.h"
#include "../Engine/Logger.h"
#include "../Engine/Options.h"
#include "../Engine/State.h"
#include "../Menu/ErrorMessageState.h" // (test-only): names_window
#include "../Menu/PauseState.h"
#include "../Geoscape/GeoscapeState.h"
#include "../Geoscape/Globe.h" // globe_point
#include "../Geoscape/CraftErrorState.h"
#include "../Geoscape/ProductionCompleteState.h"
#include "../Geoscape/ItemsArrivingState.h"
#include "../Geoscape/GeoscapeCraftState.h"
#include "../Geoscape/GeoscapeEventState.h"
#include "../Geoscape/BaseDestroyedState.h"
#include "../Geoscape/ResearchCompleteState.h"
#include "../Geoscape/MonthlyReportState.h"
#include "../Geoscape/MissionDetectedState.h"
#include "../Geoscape/ConfirmLandingState.h"
#include "../Geoscape/ConfirmCydoniaState.h"
#include "../Geoscape/CraftPatrolState.h"
#include "../Savegame/AlienBase.h"
#include "../Ufopaedia/ArticleState.h"
#include "../Ufopaedia/Ufopaedia.h" // the pedia_state probe
#include "../Ufopaedia/UfopaediaStartState.h"
#include "../Ufopaedia/UfopaediaSelectState.h"
#include "../Ufopaedia/StatsForNerdsState.h"
#include "../Ufopaedia/Ufopaedia.h"
#include "../Battlescape/BattlescapeState.h"
#include "../Battlescape/BattlescapeGame.h"
#include "../Battlescape/BriefingState.h"
#include "../Battlescape/InventoryState.h"
#include "../Interface/TextEdit.h" // (test-only)
#include "../Battlescape/Inventory.h"
#include "../Battlescape/InventorySaveState.h"
#include "../Battlescape/NextTurnState.h"
#include "../Battlescape/AbortMissionState.h"
#include "../Battlescape/DebriefingState.h"
#include "../Battlescape/AliensCrashState.h"
#include "../Battlescape/PromotionsState.h"       // followup_state
#include "../Battlescape/CommendationState.h"     // followup_state
#include "../Battlescape/CommendationLateState.h" // followup_state
#include "../Battlescape/CannotReequipState.h"    // followup_state
#include "../Battlescape/Pathfinding.h"
#include "../Battlescape/UnitWalkBState.h"
#include "../Battlescape/UnitTurnBState.h"
#include "../Battlescape/ProjectileFlyBState.h"
#include "../Battlescape/PsiAttackBState.h"
#include "../Battlescape/MeleeAttackBState.h" // battle_fire mode melee
#include "../Battlescape/Position.h"
#include "../Battlescape/Map.h"
#include "../Battlescape/Camera.h"
#include "../Battlescape/Explosion.h" // display_rules constants HIT_FRAMES
#include "../Battlescape/WarningMessage.h" // inventory_view lineText / lineVisible
#include "../Interface/Bar.h" // (test-only): battle_script_values
#include "../Interface/Cursor.h" // (test-only): battle_state cursorVisible
#include "../Interface/FpsCounter.h" // (test-only): cursor_colours
#include "../Engine/Palette.h" // (test-only): cursor_colours
#include "../Geoscape/GraphsState.h" // (test-only): open_graphs
#include "CoopPlayerColours.h" // (test-only): cursor_colours
#include "CoopGeoCursor.h" // (test-only): geo_cursors, geo_cursor_marks
#include "CoopSiteWatchState.h" // (test-only): site_watch
#include "CoopNames.h" // (test-only): name_list
#include "CoopOrderLine.h" // (test-only): order_line
#include "CoopPlayers.h" // (test-only): names_window
#include "../Savegame/BattleItem.h"
#include "../Mod/RuleItem.h"
#include "../Mod/RuleInventory.h"
#include "../Mod/RuleSoldier.h"
#include "../Mod/Unit.h"
#include "../Savegame/Base.h"
#include "../Savegame/BaseFacility.h"
#include "../Mod/RuleBaseFacility.h"
#include "../Savegame/BattleUnit.h"
#include "../Savegame/Country.h"
#include "../Mod/RuleCountry.h"
#include "../Savegame/Craft.h"
#include "../Savegame/Vehicle.h"
#include "../Savegame/GameTime.h"
#include "../Savegame/MissionSite.h"
#include "../Savegame/ResearchProject.h"
#include "../Savegame/Production.h"
#include "../Savegame/SavedBattleGame.h"
#include "../Savegame/HitLog.h" // battle_state `hitLog` reads the battle's HitLog
#include "../Savegame/SavedGame.h"
#include "../Savegame/GeoscapeEvent.h"
#include "../Mod/RuleEvent.h"
#include "../Savegame/Soldier.h"
#include "../Savegame/RankCount.h" // soldier_attr_probe openings
#include "../Savegame/Transfer.h"
#include "../Savegame/Region.h" // geo_event_probe
#include "../Mod/RuleRegion.h"  // geo_event_probe
#include "../Mod/City.h"        // geo_event_probe
#include "../Mod/RuleInterface.h" // screen_rows highlightColor
#include "../Savegame/SoldierDiary.h"         // soldier_record
#include "../Savegame/SoldierDeath.h"         // soldier_record
#include "../Savegame/MissionStatistics.h"    // soldier_record
#include "../Savegame/BattleUnitStatistics.h" // soldier_record
#include "../Savegame/EquipmentLayoutItem.h"
#include "../Savegame/ItemContainer.h"
#include "../Savegame/Tile.h"
#include "../Savegame/Node.h" // field_poke's node `type` row
#include "../Battlescape/TileEngine.h"
// corrupt_bucket's terrain-bucket poke needs a MapData* to install
// via Tile::setMapData - the same SavedBattleGame::load()-precedent lookup
// (getMapDataSets()->at(setId)->getObject(id)).
#include "../Mod/MapData.h"
#include "../Mod/MapDataSet.h"
#include "../Savegame/Ufo.h"
#include "../Savegame/CraftWeapon.h"
#include "../Savegame/Target.h"
#include "../Savegame/Waypoint.h"
#include "../Savegame/AlienMission.h"
#include "../Mod/UfoTrajectory.h"
#include "../Mod/RuleAlienMission.h"
#include "../Mod/AlienDeployment.h"
#include "../Mod/Mod.h"
#include "../Engine/RNG.h"
#include "../Mod/RuleCraftWeapon.h"
#include "../Basescape/CraftInfoState.h" // open_craft_info
#include "../Geoscape/TargetInfoState.h" // open_target_info
#include "../Mod/RuleCraft.h"
#include "../Mod/RuleResearch.h"
#include "../Mod/RuleEvent.h"
#include "../Mod/RuleManufacture.h"
#include "../Mod/RuleUfo.h"
#include "../Menu/NewGameState.h"
#include "../Menu/NewBattleState.h"
#include "../Menu/LoadGameState.h"
#include "../Menu/ListLoadState.h"
#include "../Menu/ListSaveState.h"
#include "../Menu/SaveGameState.h"
#include "../Menu/StatisticsState.h"
#include "../Savegame/Upgrade/SaveUpgrade.h"
#include "../Menu/SaveUpgradeDialogState.h"
#include "../Menu/SaveUpgradeClientState.h"
#include "../Menu/SaveUpgradeMessageState.h"
#include "../Menu/SaveUpgradeSummaryState.h"
#include "../Menu/SaveUpgradeFlow.h"
#include "../Engine/Language.h"
#include "../Menu/StartState.h"
#include "../Menu/MainMenuState.h"
#include "../Menu/ModListState.h"
#include "../Interface/ComboBox.h"
#include "../Engine/ModInfo.h"
#include "../Geoscape/BuildNewBaseState.h"
#include "../Geoscape/BaseNameState.h"
#include "../Geoscape/ConfirmNewBaseState.h"
#include "../Geoscape/UfoDetectedState.h"
#include "../Geoscape/InterceptState.h"
#include "../Geoscape/MultipleTargetsState.h"
#include "../Geoscape/ConfirmDestinationState.h"
#include "../Geoscape/SelectDestinationState.h"
#include "../Geoscape/DogfightState.h"
#include "../Geoscape/ProductionCompleteState.h"
#include "LobbyMenu.h"
#include "HostMenu.h"
#include "Profile.h"
#include "connectionTCP.h"
#include "CoopLines.h"
#include "CoopNet.h"
#include "CoopPlayers.h"
#include "CoopStreams.h"
#include "ServerList.h"
#include "DirectConnect.h"
#include "connectionUDP/connection_rendezvous_glue.h" // join_rendezvous, get_coop rendezvousActive
#include "connectionUDP/connection_udp_glue.h" // get_coop udpActive
#include "connectionUDP/rendezvous_config.h" // set_reported_identity
#include "connectionUDP/room_service_client.h" // host_offline_limit, hold_opened_room, hold_arrived_player
#include "PasswordCheckMenu.h"
#include "ModCheckMenu.h"
#include "../Engine/Screen.h"
#include "../Basescape/BasescapeState.h"
#include "../Basescape/MonthlyCostsState.h"
#include "../Basescape/BuildFacilitiesState.h"
#include "../Basescape/SoldiersState.h"
#include "../Basescape/SoldierInfoState.h"
#include "../Basescape/SoldierRankState.h" // soldier_attr_probe rankScreen
#include "../Basescape/SoldierTransformationState.h" // open_transformation
#include "../Mod/RuleSoldierTransformation.h" // open_transformation, transform_probe
#include "../Mod/RuleVoiceSet.h" // voice_probe
#include "../Basescape/CraftSoldiersState.h"
#include "../Basescape/CraftInfoState.h"
#include "../Basescape/TransferItemsState.h"
#include "../Basescape/TransferBaseState.h" // screen_state reads its destination rows
#include "../Basescape/PurchaseState.h"
#include "../Basescape/SellState.h"
#include "../Basescape/ManageAlienContainmentState.h"
#include "../Basescape/ResearchState.h"
#include "../Basescape/NewResearchListState.h"
#include "../Basescape/ResearchInfoState.h"
#include "../Basescape/CraftPilotsState.h" // open_craft_pilots / craft_pilots_probe
#include "../Basescape/CraftPilotSelectState.h" // craft_pilots_probe (the select popup)
#include "../Basescape/StoresState.h"
#include "../Basescape/TransfersState.h"
#include "../Basescape/ManufactureState.h"
#include "../Basescape/ManufactureInfoState.h"
#include "../Basescape/PlaceFacilityState.h"
#include "../Basescape/DismantleFacilityState.h"
#include "../Basescape/SackSoldierState.h"
#include "../Basescape/PlaceLiftState.h"
#include "../Basescape/CraftEquipmentState.h"
#include "../Basescape/CraftEquipmentSaveState.h"
#include "../Basescape/CraftsState.h"
#include "../Basescape/CraftWeaponsState.h"
#include "../Basescape/SoldierArmorState.h"
#include "../Basescape/SoldierTransformationState.h"
#include "../Mod/RuleSoldierTransformation.h"
#include "../Basescape/CraftArmorState.h"
#include "../Geoscape/AllocateTrainingState.h"
#include "../Geoscape/AllocatePsiTrainingState.h"
#include "../Mod/Armor.h"
#include "SharedEcon.h"
#include "SeparateEcon.h"
#include "CoopLobby.h"
#include "CoopPlayers.h"
#include "CoopSide.h"
#include "CoopAlienView.h"
#include "../Basescape/TechTreeViewerState.h" // alien_screens: what the tech tree marks as available
#include "CoopState.h"
// The battle-lane introspection surface below needs the real APIs it reports on.
#include "BattleAuthority.h"
#include "BattlePump.h"
#include "BattleWire.h"
#include "CoopArbiter.h"
#include "CoopHandshake.h"
#include "CoopBattleUi.h" // coopHostInputFrozenRefusals()
#include "CoopReveal.h"
#include "CoopFog.h"
#include "CoopDoor.h"
#include "CoopGhost.h" // event_state's ghostEnqueued/ghostCompleted/ghostQueueDepth
#include "CoopNet.h"
#include "CoopEndTurn.h" // battle_end_turn_ready test command + event_state's coopEndTurn* fields
#include "CoopSpeed.h" // event_state's speed + three set_option arms
#include "CoopDelta.h" // event_state's delta probes + the delta_drop_next test command
#include "CoopIdMaps.h" // item test commands register/forget their ids
#include "CoopBattleSetup.h"
#include "CoopSyncedOptions.h" // synced_options_state + the three synced-option test commands
#include "GiftNoticeState.h"
#include "GiftSoldierMenu.h"
#include "VoteMenu.h"
#include "../Interface/DisableableComboBox.h"
#include "../Interface/Text.h"
#include "../Interface/TextList.h" // the debrief_state probe reads the DebriefingState lists
#include "../Geoscape/BaseDefenseState.h" // the base_defense_view probe
#include "../Interface/TextButton.h"
#include "../Menu/OptionsAdvancedState.h" // the `advanced` view of synced_options_state
#include "../Interface/BattlescapeButton.h" // map_tile_click_pos special-action buttons
#include "../Engine/InteractiveSurface.h"
#include "CoopReport.h" // report_* test hooks
#include "CoopFeedback.h" // feedback_* test hooks
#include "CoopTextArea.h" // textarea_* test hooks
#include "FeedbackIconButton.h" // list_widgets: the pause menu's report buttons

namespace OpenXcom
{

namespace {
// The state-stack scan `for (auto* s : game->getStates()) if (auto*
// t = dynamic_cast<T*>(s)) found = t;` was pasted ~20x. These file-local helpers
// replace the pure find-last and top-only variants. Loops with extra
// per-iteration logic (early break, multi-type, counting) are left inline.

/// Last (topmost) instance of T on the state stack, or nullptr.
template <class T> T* findState(Game* game)
{
	T* found = nullptr;
	for (auto* s : game->getStates())
		if (auto* t = dynamic_cast<T*>(s)) found = t;
	return found;
}

/// T only if it is the current top state, else nullptr.
template <class T> T* topState(Game* game)
{
	return game->getStates().empty() ? nullptr
		: dynamic_cast<T*>(game->getStates().back());
}
}

TestServer& TestServer::instance()
{
	static TestServer s;
	return s;
}

// Bind an OS-assigned ephemeral port on loopback (sockType = SOCK_STREAM or
// SOCK_DGRAM), read the assigned port back, and release the socket. Returns the
// port (1..65535) or 0 on failure. This is how both socket kinds go ephemeral
// without the harness guessing: the game asks the OS for a free port and reports
// what it got. There is a tiny bind->close->reopen window before the real
// listener/host binds the same number, but the OS does not immediately recycle a
// just-released loopback ephemeral port, so a same-port collision is not observed
// in practice - and this categorically removes the fixed-port linger/collision
// class (a prior scenario's instance still holding :NNNNN) that motivated the
// change. Requires winsock to be up (SDLNet_Init / SDL have already done
// WSAStartup by every call site here).
static int probeEphemeralPort(int sockType)
{
#ifdef _WIN32
	SOCKET s = socket(AF_INET, sockType, 0);
	if (s == INVALID_SOCKET) return 0;
#else
	int s = socket(AF_INET, sockType, 0);
	if (s < 0) return 0;
#endif
	sockaddr_in addr;
	std::memset(&addr, 0, sizeof(addr));
	addr.sin_family = AF_INET;
	addr.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
	addr.sin_port = 0; // OS assigns
	int port = 0;
	if (bind(s, reinterpret_cast<sockaddr*>(&addr), sizeof(addr)) == 0)
	{
		sockaddr_in bound;
		std::memset(&bound, 0, sizeof(bound));
#ifdef _WIN32
		int len = sizeof(bound);
#else
		socklen_t len = sizeof(bound);
#endif
		if (getsockname(s, reinterpret_cast<sockaddr*>(&bound), &len) == 0)
			port = ntohs(bound.sin_port);
	}
#ifdef _WIN32
	closesocket(s);
#else
	close(s);
#endif
	return port;
}

// The per-instance file the harness polls to learn the TestServer control port
// when it was bound ephemeral (OXC_TEST_PORT=0). Lives in the instance's own
// -user folder, which the harness owns and creates per instance.
static std::string testServerPortFilePath()
{
	return Options::getUserFolder() + "testserver_port.txt";
}

// Capture startup operations in memory, then log after the publication attempt.
static const char* const kPortFileLogPrefix = "[testserver-port-file]";

// Concurrent appenders can overwrite parts of a game-log record on Windows.
// Capture on the I/O thread; emit from pump() after the loader has finished.
static std::mutex portFileLogMutex;
static std::deque<std::pair<SeverityLevel, std::string>> portFileLogQueue;

class PortFileLog
{
public:
	explicit PortFileLog(SeverityLevel level) : _level(level) {}
	~PortFileLog()
	{
		std::lock_guard<std::mutex> lock(portFileLogMutex);
		portFileLogQueue.emplace_back(_level, _message.str());
	}
	std::ostringstream& get() { return _message; }
private:
	SeverityLevel _level;
	std::ostringstream _message;
};

static void flushPortFileLogs()
{
	std::deque<std::pair<SeverityLevel, std::string>> pending;
	{
		std::lock_guard<std::mutex> lock(portFileLogMutex);
		pending.swap(portFileLogQueue);
	}
	for (const auto& record : pending)
	{
		Log(record.first) << record.second;
	}
}

// Wall time correlates across processes; monotonic epochs are implementation-defined.
struct PortFileOpStamp
{
	long long wallUs;
	long long monoUs;
};

struct PortFileNativeError
{
	bool captured = false;
	unsigned long code = 0;
};

static PortFileNativeError portFileNativeError(int rc)
{
	PortFileNativeError error;
#ifdef _WIN32
	if (rc != 0)
	{
		error.code = _doserrno;
		error.captured = true;
	}
#else
	(void)rc;
#endif
	return error;
}

static PortFileOpStamp portFileStampNow()
{
	using namespace std::chrono;
	PortFileOpStamp s;
	s.wallUs = duration_cast<microseconds>(system_clock::now().time_since_epoch()).count();
	s.monoUs = duration_cast<microseconds>(steady_clock::now().time_since_epoch()).count();
	return s;
}

static unsigned long portFileCurrentPid()
{
#ifdef _WIN32
	return static_cast<unsigned long>(GetCurrentProcessId());
#else
	return static_cast<unsigned long>(getpid());
#endif
}

static void logPortFileCleanup(const std::string& finalPath, const PortFileOpStamp& stamp,
	int rc, int err, const PortFileNativeError& nativeError)
{
	std::string outcome;
	if (rc == 0)
	{
		outcome = "outcome=removed-stale";
	}
	else if (err == ENOENT)
	{
		outcome = "outcome=absent-expected errno=" + std::to_string(err);
	}
	else
	{
		outcome = "outcome=remove-failed errno=" + std::to_string(err)
			+ " errstr=\"" + std::strerror(err) + "\"";
	}
	if (rc != 0)
	{
		outcome += " native_error=" + (nativeError.captured ? std::to_string(nativeError.code) : "unavailable");
	}
	PortFileLog(LOG_INFO).get() << kPortFileLogPrefix << " cleanup.remove"
		<< " pid=" << portFileCurrentPid()
		<< " tid=" << std::this_thread::get_id()
		<< " final=\"" << finalPath << "\""
		<< " wall_us=" << stamp.wallUs
		<< " mono_us=" << stamp.monoUs
		<< " rc=" << rc
		<< " " << outcome;
}

// Streams expose state bits, not a reliable native failure code.
static void logPortFilePublish(const std::string& finalPath, int port,
	bool attempted, bool openOk,
	bool writeGood, bool writeFail, bool writeBad,
	bool closeGood, bool closeFail, bool closeBad,
	bool renameCalled, int renameRc, int renameErr, const PortFileNativeError& renameNativeError,
	const PortFileOpStamp& openStamp, const PortFileOpStamp& writeStamp,
	const PortFileOpStamp& closeStamp, const PortFileOpStamp& renameStamp)
{
	const std::string tmpPath = finalPath + ".tmp";
	const bool published = attempted && openOk && writeGood && closeGood
		&& renameCalled && renameRc == 0;
	PortFileLog(published ? LOG_INFO : LOG_ERROR).get() << kPortFileLogPrefix << " publish"
		<< " pid=" << portFileCurrentPid()
		<< " tid=" << std::this_thread::get_id()
		<< " port=" << port
		<< " tmp=\"" << tmpPath << "\""
		<< " final=\"" << finalPath << "\""
		<< " outcome=" << (published ? "published" : "not-published");
	PortFileLog(openOk ? LOG_INFO : LOG_ERROR).get() << kPortFileLogPrefix << " publish.open"
		<< " tmp=\"" << tmpPath << "\""
		<< " ok=" << (openOk ? 1 : 0)
		<< " wall_us=" << openStamp.wallUs
		<< " mono_us=" << openStamp.monoUs
		<< (openOk ? "" : " note=stream-failbit-only-no-reliable-errno");
	if (!openOk)
	{
		return;
	}
	PortFileLog((writeGood && !writeFail && !writeBad) ? LOG_INFO : LOG_ERROR).get() << kPortFileLogPrefix << " publish.write"
		<< " good=" << (writeGood ? 1 : 0)
		<< " fail=" << (writeFail ? 1 : 0)
		<< " bad=" << (writeBad ? 1 : 0)
		<< " wall_us=" << writeStamp.wallUs
		<< " mono_us=" << writeStamp.monoUs;
	PortFileLog((closeGood && !closeFail && !closeBad) ? LOG_INFO : LOG_ERROR).get() << kPortFileLogPrefix << " publish.close"
		<< " good=" << (closeGood ? 1 : 0)
		<< " fail=" << (closeFail ? 1 : 0)
		<< " bad=" << (closeBad ? 1 : 0)
		<< " wall_us=" << closeStamp.wallUs
		<< " mono_us=" << closeStamp.monoUs;
	std::string renameOutcome;
	if (renameRc == 0)
	{
		renameOutcome = "outcome=renamed";
	}
	else
	{
		renameOutcome = "outcome=rename-failed errno=" + std::to_string(renameErr)
			+ " errstr=\"" + std::strerror(renameErr) + "\""
			+ " native_error=" + (renameNativeError.captured ? std::to_string(renameNativeError.code) : "unavailable");
	}
	PortFileLog(renameRc == 0 ? LOG_INFO : LOG_ERROR).get() << kPortFileLogPrefix << " publish.rename"
		<< " tmp=\"" << tmpPath << "\""
		<< " final=\"" << finalPath << "\""
		<< " rc=" << renameRc
		<< " wall_us=" << renameStamp.wallUs
		<< " mono_us=" << renameStamp.monoUs
		<< " " << renameOutcome;
}

void TestServer::startFromEnvironment(Game* game)
{
	if (_running.load())
	{
		return;
	}
	const char* portStr = std::getenv("OXC_TEST_PORT");
	if (!portStr)
	{
		return;
	}
	int port = std::atoi(portStr);
	// OXC_TEST_PORT=0 means "OS-assigned ephemeral": ioThread probes a free port
	// and reports it to the harness via <userfolder>/testserver_port.txt. A fixed
	// port still works (manual debugging). Reject only out-of-range values.
	if (port < 0 || port > 65535)
	{
		return;
	}
	_game = game;
	_running.store(true);
	_thread = std::thread(&TestServer::ioThread, this, port);
	Log(LOG_INFO) << "[testserver] starting (requested port "
		<< (port == 0 ? "0 = ephemeral" : std::to_string(port)) << ")";
}

void TestServer::stop()
{
	_running.store(false);
	if (_thread.joinable())
	{
		_thread.join();
	}
}

void TestServer::ioThread(int port)
{
	// Clear any stale port file before binding, so the harness never reads a port
	// left over from a previous run in a reused -user folder.
	const std::string portFilePath = testServerPortFilePath();
	const int cleanupRc = std::remove(portFilePath.c_str());
	const int cleanupErrno = errno;
	const PortFileNativeError cleanupNativeError = portFileNativeError(cleanupRc);
	const PortFileOpStamp cleanupStamp = portFileStampNow();

	if (SDLNet_Init() != 0)
	{
		logPortFileCleanup(portFilePath, cleanupStamp, cleanupRc, cleanupErrno, cleanupNativeError);
		Log(LOG_ERROR) << "[testserver] SDLNet_Init failed: " << SDLNet_GetError();
		return;
	}
	// Ephemeral control socket (OXC_TEST_PORT=0): ask the OS for a free port now
	// that winsock is up, then bind SDL_net on that concrete port so we know it.
	// The probed port can be gone by the time it is opened, so an ephemeral
	// request probes again; each failed port is logged to look its holder up by.
	const bool ephemeral = (port == 0);
	const int maxTries = ephemeral ? 5 : 1;
	TCPsocket listening = nullptr;
	for (int attempt = 1; !listening && attempt <= maxTries; ++attempt)
	{
		if (ephemeral)
		{
			port = probeEphemeralPort(SOCK_STREAM);
			if (port <= 0)
			{
				logPortFileCleanup(portFilePath, cleanupStamp, cleanupRc, cleanupErrno, cleanupNativeError);
				Log(LOG_ERROR) << "[testserver] could not probe an ephemeral port";
				SDLNet_Quit();
				return;
			}
		}
		IPaddress ip;
		// NULL host = listen (SDL_net semantics; a concrete address would mean
		// an outbound connect). Test-only server, gated by OXC_TEST_PORT.
		if (SDLNet_ResolveHost(&ip, nullptr, (Uint16)port) != 0)
		{
			logPortFileCleanup(portFilePath, cleanupStamp, cleanupRc, cleanupErrno, cleanupNativeError);
			Log(LOG_ERROR) << "[testserver] resolve failed: " << SDLNet_GetError();
			return;
		}
		listening = SDLNet_TCP_Open(&ip);
		if (!listening)
		{
			Log(LOG_ERROR) << "[testserver] open failed on port " << port
				<< " (try " << attempt << " of " << maxTries << "): " << SDLNet_GetError();
		}
	}
	if (!listening)
	{
		logPortFileCleanup(portFilePath, cleanupStamp, cleanupRc, cleanupErrno, cleanupNativeError);
		return;
	}
	SDLNet_SocketSet set = SDLNet_AllocSocketSet(2);
	SDLNet_TCP_AddSocket(set, listening);

	// The listener is up on `port`. Report it to the harness atomically: write a
	// temp file then rename over the final name, so a poller never reads a
	// half-written value. The log line below is the stdout/log fallback report.
	//
	// Preserve error codes before timestamps/logging; timestamps mark post-call
	// observations. Do not log between temporary-file write, close and rename.
	bool pubAttempted = false;
	bool pubOpenOk = false;
	bool pubWriteGood = false, pubWriteFail = false, pubWriteBad = false;
	bool pubCloseGood = false, pubCloseFail = false, pubCloseBad = false;
	bool pubRenameCalled = false;
	int pubRenameRc = 0;
	int pubRenameErrno = 0;
	PortFileNativeError pubRenameNativeError;
	PortFileOpStamp pubOpenStamp = {};
	PortFileOpStamp pubWriteStamp = {};
	PortFileOpStamp pubCloseStamp = {};
	PortFileOpStamp pubRenameStamp = {};
	{
		const std::string finalPath = portFilePath;
		const std::string tmpPath = finalPath + ".tmp";
		std::ofstream pf = CrossPlatform::openOutput(tmpPath, std::ios::out | std::ios::trunc);
		pubOpenStamp = portFileStampNow();
		if (pf)
		{
			pubAttempted = true;
			pubOpenOk = true;
			pf << port << "\n";
			pubWriteGood = pf.good();
			pubWriteFail = pf.fail();
			pubWriteBad = pf.bad();
			pubWriteStamp = portFileStampNow();
			pf.close();
			pubCloseGood = pf.good();
			pubCloseFail = pf.fail();
			pubCloseBad = pf.bad();
			pubCloseStamp = portFileStampNow();
#ifdef _WIN32
			pubRenameRc = CrossPlatform::moveFile(tmpPath, finalPath) ? 0 : -1; // any letter in the path
#else
			pubRenameRc = std::rename(tmpPath.c_str(), finalPath.c_str());
#endif
			pubRenameErrno = errno;
			pubRenameNativeError = portFileNativeError(pubRenameRc);
			pubRenameStamp = portFileStampNow();
			pubRenameCalled = true;
		}
	}
	Log(LOG_INFO) << "[testserver] listening on 127.0.0.1:" << port;
	logPortFileCleanup(portFilePath, cleanupStamp, cleanupRc, cleanupErrno, cleanupNativeError);
	logPortFilePublish(portFilePath, port, pubAttempted, pubOpenOk,
		pubWriteGood, pubWriteFail, pubWriteBad,
		pubCloseGood, pubCloseFail, pubCloseBad,
		pubRenameCalled, pubRenameRc, pubRenameErrno, pubRenameNativeError,
		pubOpenStamp, pubWriteStamp, pubCloseStamp, pubRenameStamp);

	TCPsocket client = nullptr;
	std::string recvBuf;

	auto flushResponses = [&]()
	{
		if (!client)
		{
			return;
		}
		std::deque<std::string> out;
		{
			std::lock_guard<std::mutex> lock(_mutex);
			out.swap(_outbox);
		}
		for (auto& resp : out)
		{
			resp += '\n';
			int sent = 0;
			int len = (int)resp.size();
			while (sent < len)
			{
				int n = SDLNet_TCP_Send(client, resp.data() + sent, len - sent);
				if (n <= 0)
				{
					break;
				}
				sent += n;
			}
		}
	};

	while (_running.load())
	{
		// 1 ms, not 50: a queued reply is sent only after this wait returns, and the harness sends nothing while it waits for it.
		SDLNet_CheckSockets(set, 1);

		// Only with a connection waiting: without one the call leaves the text "accept() failed", which SDL shares with every
		// thread that it did not start, and SDL_LoadBMP_RW on the main thread takes any text for a failure of its own.
		TCPsocket fresh = SDLNet_SocketReady(listening) ? SDLNet_TCP_Accept(listening) : nullptr;
		if (fresh)
		{
			if (!client)
			{
				client = fresh;
				SDLNet_TCP_AddSocket(set, client);
			}
			else
			{
				SDLNet_TCP_Close(fresh);
			}
		}

		if (client && SDLNet_SocketReady(client))
		{
			char buf[4096];
			int n = SDLNet_TCP_Recv(client, buf, sizeof(buf));
			if (n <= 0)
			{
				SDLNet_TCP_DelSocket(set, client);
				SDLNet_TCP_Close(client);
				client = nullptr;
				recvBuf.clear();
			}
			else
			{
				recvBuf.append(buf, n);
				size_t pos;
				while ((pos = recvBuf.find('\n')) != std::string::npos)
				{
					std::string line = recvBuf.substr(0, pos);
					recvBuf.erase(0, pos + 1);
					if (!line.empty() && line.back() == '\r')
					{
						line.pop_back();
					}
					if (!line.empty())
					{
						std::lock_guard<std::mutex> lock(_mutex);
						_inbox.push_back(line);
					}
				}
			}
		}

		flushResponses();
	}

	// stop() can race the last loop condition after pump() queues the quit reply.
	flushResponses();
	if (client)
	{
		SDLNet_TCP_Close(client);
	}
	SDLNet_TCP_Close(listening);
	SDLNet_FreeSocketSet(set);
}

// TEST-ONLY. A key pressed from the harness reaches the game
// two TCP round trips after the harness decides to press it; an enemy side of ~80 ms (aliens a test set neutral)
// is over before that. `battle_arm_key {key, side, timeoutMs}` arms the press here, in the game thread: on the
// first pump pass where the battle's side is `side` AND the top state is a BattlescapeState, the key goes into
// SDL's queue ONCE through inject_input's own key path (testServerPushKey), so this frame's event loop handles it.
// It never clicks and never touches game state itself; it disarms after firing, or at its deadline (fired false).
// After firing it watches the stack on each pump pass until a NextTurnState is on it: topAfterNextFrame (the top
// one pass later) and inventoryPushesSinceFire (an InventoryState newly on the stack). event_state `armKey`.
static Json::Value armKeyZeros()
{
	Json::Value r(Json::objectValue);
	r["armed"] = false;
	r["fired"] = false;
	r["expired"] = false;
	r["key"] = -1;
	r["side"] = -1;
	r["firedFrame"] = -1;
	r["firedTicks"] = -1;
	r["sideAtFire"] = -1;
	r["topBefore"] = "";
	r["topAfterNextFrame"] = "";
	r["inventoryPushesSinceFire"] = 0;
	r["nextTurnFrame"] = -1;
	r["nextTurnTicks"] = -1;
	return r;
}

static Json::Value g_armKey = armKeyZeros();
static bool g_armKeyArmed = false;
static bool g_armKeyWatch = false;
static bool g_armKeyNeedTopAfter = false;
static bool g_armKeyInvPresent = false;
static int g_armKeyKey = -1;
static int g_armKeySide = -1;
static Uint32 g_armKeyDeadline = 0;
static int g_armKeyFrame = 0;

// inject_input's key path: a real KEYDOWN + KEYUP pair into SDL's queue (Game::run's next event pass).
static void testServerPushKey(int sym, int unicode = -1)
{
	SDL_Event ev;
	memset(&ev, 0, sizeof(ev));
	ev.type = SDL_KEYDOWN;
	ev.key.state = SDL_PRESSED;
	ev.key.keysym.sym = (SDLKey)sym;
	ev.key.keysym.mod = SDL_GetModState();
	// unicode: the character the key types; by default the sym's own below 128 and none above
	// (a keypad key arrives as with Num Lock off unless the caller passes its character)
	ev.key.keysym.unicode = unicode >= 0 ? (Uint16)unicode : (sym < 128) ? (Uint16)sym : 0;
	SDL_PushEvent(&ev);
	memset(&ev, 0, sizeof(ev));
	ev.type = SDL_KEYUP;
	ev.key.state = SDL_RELEASED;
	ev.key.keysym.sym = (SDLKey)sym;
	ev.key.keysym.mod = SDL_GetModState();
	SDL_PushEvent(&ev);
}

/// The co-op seats whose colour is drawn in a part of a surface of @a screen, by where each colour starts, left to right.
static Json::Value seatsDrawnIn(const State* screen, Surface* surface, int left, int top, int width, int height)
{
	std::map<int, int> starts; // x -> seat
	for (int seat = 0; seat < CoopPlayerColours::SEATS; ++seat)
	{
		Uint8 shades[CoopPlayerColours::SHADES];
		if (!screen->getPlayerShades(seat, shades))
			continue;
		int first = -1;
		for (int x = std::max(0, left); x < left + width && x < surface->getWidth() && first < 0; ++x)
			for (int y = std::max(0, top); y < top + height && y < surface->getHeight() && first < 0; ++y)
				if (std::find(shades, shades + CoopPlayerColours::SHADES, surface->getPixel(x, y)) != shades + CoopPlayerColours::SHADES)
					first = x;
		if (first >= 0)
			starts[first] = seat;
	}
	Json::Value seats(Json::arrayValue);
	for (const auto& start : starts)
		seats.append(start.second);
	return seats;
}

static std::string armKeyStateName(const State* s)
{
	if (!s)
		return "none";
	return SharedEcon::reportScreenName(s);
}

static void armKeyTick(Game* game)
{
	++g_armKeyFrame;
	if (!g_armKeyArmed && !g_armKeyWatch)
		return;
	const std::list<State*>& states = game->getStates();
	const State* top = states.empty() ? nullptr : states.back();
	if (g_armKeyWatch)
	{
		if (g_armKeyNeedTopAfter)
		{
			g_armKey["topAfterNextFrame"] = armKeyStateName(top);
			g_armKeyNeedTopAfter = false;
		}
		bool inv = false, nts = false;
		for (const State* s : states)
		{
			inv = inv || dynamic_cast<const InventoryState*>(s) != nullptr;
			nts = nts || dynamic_cast<const NextTurnState*>(s) != nullptr;
		}
		if (inv && !g_armKeyInvPresent)
			g_armKey["inventoryPushesSinceFire"] = g_armKey["inventoryPushesSinceFire"].asInt() + 1;
		g_armKeyInvPresent = inv;
		if (nts)
		{
			g_armKey["nextTurnFrame"] = g_armKeyFrame;
			g_armKey["nextTurnTicks"] = (Json::UInt)SDL_GetTicks();
			g_armKeyWatch = false;
		}
	}
	if (!g_armKeyArmed)
		return;
	if (SDL_GetTicks() > g_armKeyDeadline)
	{
		g_armKeyArmed = false;
		g_armKey["armed"] = false;
		g_armKey["expired"] = true;
		return;
	}
	SavedBattleGame* sbg = game->getSavedGame() ? game->getSavedGame()->getSavedBattle() : nullptr;
	if (!sbg || !top || !dynamic_cast<const BattlescapeState*>(top) || (int)sbg->getSide() != g_armKeySide)
		return;
	g_armKeyArmed = false;
	g_armKey["armed"] = false;
	g_armKey["fired"] = true;
	g_armKey["firedFrame"] = g_armKeyFrame;
	g_armKey["firedTicks"] = (Json::UInt)SDL_GetTicks();
	g_armKey["sideAtFire"] = (int)sbg->getSide();
	g_armKey["topBefore"] = armKeyStateName(top);
	testServerPushKey(g_armKeyKey);
	g_armKeyWatch = true;
	g_armKeyNeedTopAfter = true;
	g_armKeyInvPresent = false;
	Log(LOG_INFO) << "[coop-test] battle_arm_key: key " << g_armKeyKey << " pushed on pump pass " << g_armKeyFrame
		<< " (side " << g_armKeySide << ", top " << armKeyStateName(top) << ")";
}

// TEST-ONLY. A world restream's LoadGameState is on top for ~10 frames (~20 ms), under one harness round
// trip. `dismiss_arm {type, fire, timeoutMs}` arms ONE harness command here: on the first pump pass whose top state's name
// contains `type`, pump runs {"cmd": fire} through execute() as a harness line and records the reply; one-shot, or expires.
static Json::Value g_u7Arm(Json::objectValue);
static bool g_u7ArmArmed = false;
static std::string g_u7ArmType;
static std::string g_u7ArmFire;
static Uint32 g_u7ArmDeadline = 0;

// TEST-ONLY frame stand-in for a loaded machine. `slow_top {type, ms, timeoutMs}` arms it: on every pump pass
// whose top state's name contains `type`, pump sleeps `ms` (1..100) after its own work, so that state lives that much longer per frame
// (the client's own-world LoadGameState took 247 ms at 100 % CPU vs ~25 ms quiet). {off: true} disarms; neither only reports.
static Json::Value g_u7cSlow(Json::objectValue);
static bool g_u7cSlowArmed = false;
static std::string g_u7cSlowType;
static Uint32 g_u7cSlowMs = 0;
static Uint32 g_u7cSlowDeadline = 0;

// TEST-ONLY. A state a world (re)stream owns: every LoadGameState (it adopts the world and pops itself after
// ~10 frames; a raw pop loses the world, leaves a SHARED replica's resync pending and its shared-apply hold set) and the hold the
// adoption pushes (COOP_DLG_CLIENT_RESUME_HOLD, released by the host's campaign_begun). No player can close either.
static bool testServerRestreamOwned(const State* s)
{
	if (!s)
		return false;
	if (dynamic_cast<const LoadGameState*>(s))
		return true;
	const CoopState* cs = dynamic_cast<const CoopState*>(s);
	return cs && cs->getStateCode() == COOP_DLG_CLIENT_RESUME_HOLD;
}

// TEST-ONLY. `pump_hold {timeoutMs = 20000 (1..60000)}` holds this machine's command pump: the game thread runs no
// frame, so no received battle ev is applied, until the harness's NEXT command arrives (or timeoutMs passes); that next
// command then runs in this same pump pass, ahead of the frame's updateCoopTask. Two reply lines: {ok, pumpHold:
// "holding"} as soon as the hold begins (the harness drives the other machine only after reading it), then {ok, pumpHold:
// "released", releasedBy: "next" | "timeout", nextCmd, heldMs} just ahead of the next command's own reply. A hold that
// ends on the harness's next command, not on a time budget, holds however long the other machine takes to answer.
bool TestServer::pumpHold(const std::string& line, std::string& resp)
{
	if (line.find("\"pump_hold\"") == std::string::npos)
	{
		return false;
	}
	Json::CharReaderBuilder rb;
	std::unique_ptr<Json::CharReader> reader(rb.newCharReader());
	Json::Value req;
	std::string errs;
	if (!reader->parse(line.data(), line.data() + line.size(), &req, &errs) || req.get("cmd", "").asString() != "pump_hold")
	{
		return false;
	}
	Json::FastWriter w;
	auto reply = [&](Json::Value& v)
	{
		if (req.isMember("_requestId"))
		{
			v["_requestId"] = req["_requestId"];
		}
		std::string s = w.write(v);
		if (!s.empty() && s.back() == '\n') s.pop_back();
		return s;
	};
	Json::Value out;
	const int timeoutMs = req.get("timeoutMs", 20000).asInt();
	if (timeoutMs < 1 || timeoutMs > 60000)
	{
		out["ok"] = false;
		out["error"] = "pump_hold: timeoutMs must be 1..60000";
		resp = reply(out);
		return true;
	}
	Json::Value holding;
	holding["ok"] = true;
	holding["pumpHold"] = "holding";
	const std::string holdingLine = reply(holding);
	{
		std::lock_guard<std::mutex> lock(_mutex);
		_outbox.push_back(holdingLine);
	}
	const Uint32 start = SDL_GetTicks();
	std::string next;
	while (_running.load() && SDL_GetTicks() - start < (Uint32)timeoutMs)
	{
		{
			std::lock_guard<std::mutex> lock(_mutex);
			if (!_inbox.empty())
			{
				next = _inbox.front();
				break;
			}
		}
		SDL_Delay(1);
	}
	Json::Value nextReq;
	std::string nextErrs;
	out["ok"] = true;
	out["pumpHold"] = "released";
	out["releasedBy"] = next.empty() ? "timeout" : "next";
	out["nextCmd"] = !next.empty() && reader->parse(next.data(), next.data() + next.size(), &nextReq, &nextErrs)
		? nextReq.get("cmd", "").asString() : std::string();
	out["heldMs"] = (Json::UInt)(SDL_GetTicks() - start);
	resp = reply(out);
	return true;
}

namespace
{
bool g_errorThrowInPump = false; // TEST-ONLY raise_error {kind: cpp}, see executeErrors

bool takeErrorThrow()
{
	const bool now = g_errorThrowInPump;
	g_errorThrowInPump = false;
	return now;
}
} // namespace

void TestServer::pump()
{
	if (!_running.load())
	{
		return;
	}
	// While StartState is on the stack the mod is still being loaded on its
	// worker thread; executing commands now races it (e.g. GeoscapeState
	// needs surfaces that modResources() synthesizes at the very end of the
	// load). Leave commands queued until loading finishes.
	// Left inline - returns on first match (presence check / early exit), not find-last
	for (auto* s : _game->getStates())
	{
		if (dynamic_cast<StartState*>(s))
		{
			injectAtLoad(); // TEST-ONLY inject_at_load, see its comment
			return;
		}
	}
	flushPortFileLogs();
	for (;;)
	{
		std::string line;
		{
			std::lock_guard<std::mutex> lock(_mutex);
			if (_inbox.empty())
			{
				break;
			}
			line = std::move(_inbox.front());
			_inbox.pop_front();
		}
		std::string resp;
		try
		{
			if (!pumpHold(line, resp)) // TEST-ONLY pump_hold, see its comment above pump()
				resp = execute(line);
		}
		catch (const std::exception& e)
		{
			Json::Value err;
			err["ok"] = false;
			err["error"] = std::string("exception: ") + e.what();
			Json::FastWriter w;
			resp = w.write(err);
			if (!resp.empty() && resp.back() == '\n') resp.pop_back();
		}
		{
			std::lock_guard<std::mutex> lock(_mutex);
			_outbox.push_back(resp);
		}
	}
	if (takeErrorThrow()) // TEST-ONLY raise_error {kind: cpp}, see executeErrors
		throw std::runtime_error("raise_error cpp");
	armKeyTick(_game); // TEST-ONLY battle_arm_key, see its own comment
	if (g_u7ArmArmed) // TEST-ONLY dismiss_arm, see its comment above pump()
	{
		const State* u7Top = _game->getStates().empty() ? nullptr : _game->getStates().back();
		if (SDL_GetTicks() > g_u7ArmDeadline)
		{
			g_u7ArmArmed = false;
			g_u7Arm["armed"] = false;
			g_u7Arm["expired"] = true;
		}
		else if (u7Top && armKeyStateName(u7Top).find(g_u7ArmType) != std::string::npos)
		{
			g_u7ArmArmed = false;
			g_u7Arm["armed"] = false;
			g_u7Arm["fired"] = true;
			g_u7Arm["topBefore"] = armKeyStateName(u7Top);
			if (const CoopState* u7Cs = dynamic_cast<const CoopState*>(u7Top)) // which dialog, and was its button shown
			{
				g_u7Arm["codeAtFire"] = u7Cs->getStateCode();
				g_u7Arm["backVisibleAtFire"] = u7Cs->isBackVisible();
			}
			g_u7Arm["pendingAtFire"] = SharedEcon::resyncStats().pending;
			g_u7Arm["firedTicks"] = (Json::UInt)SDL_GetTicks();
			std::string u7Resp;
			try
			{
				u7Resp = execute("{\"cmd\":\"" + g_u7ArmFire + "\"}");
			}
			catch (const std::exception& e)
			{
				Json::Value err;
				err["ok"] = false;
				err["error"] = std::string("exception: ") + e.what();
				Json::FastWriter w;
				u7Resp = w.write(err);
				if (!u7Resp.empty() && u7Resp.back() == '\n') u7Resp.pop_back();
			}
			g_u7Arm["response"] = u7Resp;
			g_u7Arm["topAfter"] = armKeyStateName(_game->getStates().empty() ? nullptr : _game->getStates().back());
			Log(LOG_INFO) << "[coop-test] dismiss_arm: " << g_u7ArmFire << " fired on " << g_u7Arm["topBefore"].asString();
		}
	}
	if (g_u7cSlowArmed) // TEST-ONLY slow_top, see its comment above pump()
	{
		const State* slowTop = _game->getStates().empty() ? nullptr : _game->getStates().back();
		if (SDL_GetTicks() > g_u7cSlowDeadline)
		{
			g_u7cSlowArmed = false;
			g_u7cSlow["armed"] = false;
			g_u7cSlow["expired"] = true;
		}
		else if (slowTop && armKeyStateName(slowTop).find(g_u7cSlowType) != std::string::npos)
		{
			if (g_u7cSlow["slowedPasses"].asInt() == 0)
				g_u7cSlow["firstTicks"] = (Json::UInt)SDL_GetTicks();
			g_u7cSlow["slowedPasses"] = g_u7cSlow["slowedPasses"].asInt() + 1;
			g_u7cSlow["lastTicks"] = (Json::UInt)SDL_GetTicks();
			SDL_Delay(g_u7cSlowMs);
		}
	}
}

/**
 * The rule name a pending Transfer carries, for the geo_state dump. Items
 * and crafts name their rule; a soldier transfer names its RuleSoldier type;
 * scientists/engineers are anonymous headcount and have none.
 */
static std::string transferRuleName(Transfer* t)
{
	switch (t->getType())
	{
	case TRANSFER_ITEM:    return t->getItems() ? t->getItems()->getType() : "";
	case TRANSFER_CRAFT:   return t->getCraft() ? t->getCraft()->getRules()->getType() : "";
	case TRANSFER_SOLDIER: return t->getSoldier() ? t->getSoldier()->getRules()->getType() : "";
	default:               return "";
	}
}

// Resolve the (dogfight_action / award_dogfight_xp) target - the specific
// (craft,ufo) fight when a craft_id/ufo_id is given (the 4-concurrent test drives
// distinct fights), else the first live fight. A free helper so the deep execute()
// if-chain (already at the MSVC C1061 nesting limit) stays flat.
static DogfightState* resolveDogfight(GeoscapeState* geo, int craftId, int ufoId)
{
	if (!geo || geo->getDogfights().empty()) return nullptr;
	if (craftId < 0 && ufoId < 0) return geo->getDogfights().front();
	for (auto* d : geo->getDogfights())
		if ((craftId < 0 || (d->getCraft() && d->getCraft()->getId() == craftId))
			&& (ufoId < 0 || (d->getUfo() && d->getUfo()->getId() == ufoId)))
			return d;
	return nullptr;
}

// dogfight_action body, extracted so the deep execute() if-chain (MSVC C1061
// nesting limit) does not carry the stance/weapon dispatch. On a replica the raw Press
// handlers emit df_cmd (+ optimistic echo) regardless of window visibility; on the host
// the Simulate*LeftPress lane. Targets a specific (craft,ufo) fight when given, else front().
static void doDogfightAction(GeoscapeState* geo, const Json::Value& req, Json::Value& resp)
{
	std::string action = req.get("action", "aggressive").asString();
	if (!geo) { resp["error"] = "no geoscape"; return; }
	if (geo->getDogfights().empty()) { resp["error"] = "no dogfight"; return; }
	DogfightState* df = resolveDogfight(geo, req.get("craft_id", -1).asInt(),
	                                    req.get("ufo_id", -1).asInt());
	if (!df) { resp["error"] = "no matching dogfight"; return; }
	if (action == "aggressiveEverywhere") // the right click on AGGRESSIVE: all open windows of this machine
	{
		df->btnAggressiveRightPress(nullptr);
		resp["ok"] = true;
		return;
	}
	int warg = req.get("arg", 0).asInt();
	SDL_Event ev;
	ev.type = SDL_MOUSEBUTTONDOWN;
	ev.button.button = SDL_BUTTON_LEFT;
	Action a = Action(&ev, 0.0, 0.0, 0, 0);
	if (df->isReplicaView())
	{
		if (action == "aggressive") df->btnAggressivePress(&a);
		else if (action == "standard") df->btnStandardPress(&a);
		else if (action == "cautious") df->btnCautiousPress(&a);
		else if (action == "standoff") df->btnStandoffPress(&a);
		else if (action == "disengage") df->btnDisengagePress(&a);
		else if (action == "minimize") df->setMinimized(true);
		else if (action == "minimizeClick") df->btnMinimizeClick(&a);
		else if (action == "weaponToggle") df->harnessToggleWeapon(warg);
		else resp["error"] = "unknown action: " + action;
	}
	else if (action == "aggressive") df->btnAggressiveSimulateLeftPress(&a);
	else if (action == "standard") df->btnStandardSimulateLeftPress(&a);
	else if (action == "cautious") df->btnCautiousSimulateLeftPress(&a);
	else if (action == "standoff") df->btnStandoffSimulateLeftPress(&a);
	else if (action == "disengage") df->btnDisengageSimulateLeftPress(&a);
	else if (action == "minimize") df->setMinimized(true);
	else if (action == "restore") df->setMinimized(false);
	else if (action == "weaponToggle") df->harnessToggleWeapon(warg);
	else resp["error"] = "unknown action: " + action;
	if (!resp.isMember("error")) resp["ok"] = true;
}

static Json::Value soldierToJson(Soldier* s)
{
	Json::Value j;
	j["id"] = s->getId();
	j["name"] = s->getName();
	j["owner"] = s->getOwnerPlayerId();
	j["coop"] = s->getCoop();
	j["coopBase"] = s->getCoopBase();
	j["craft"] = s->getCraft() ? s->getCraft()->getType() : "";
	j["craftId"] = s->getCraft() ? s->getCraft()->getId() : -1;
	j["armor"] = s->getArmor()->getType();
	j["dead"] = s->getDeath() != nullptr;
	// Pilot stats + the daily dogfight-XP accumulator, so a test can
	// assert dogfight XP is host-authoritative (equal on both machines, on the
	// authoritative host Soldier) and never accrues replica-locally.
	j["firing"] = s->getCurrentStats()->firing;
	j["reactions"] = s->getCurrentStats()->reactions;
	j["bravery"] = s->getCurrentStats()->bravery;
	j["dogfightXp"] = s->getDailyDogfightExperienceCache()->firing;
	// Training: the flags the training screens set, and the stats martial
	// training raises (firing above), so a test can see the host train.
	j["training"] = s->isInTraining();
	j["trainingQueued"] = s->getReturnToTrainingWhenHealed();
	j["psiTraining"] = s->isInPsiTraining();
	j["tu"] = s->getCurrentStats()->tu;
	j["stamina"] = s->getCurrentStats()->stamina;
	j["health"] = s->getCurrentStats()->health;
	j["throwing"] = s->getCurrentStats()->throwing;
	j["melee"] = s->getCurrentStats()->melee;
	j["strength"] = s->getCurrentStats()->strength;
	return j;
}

// set_soldier_owner's not-found diag - every base roster in order, the dead list and the
// battle's player units. Read-only; file-static so execute() gains one nesting level only.
static std::string coopSoldierRosterDiag(SavedGame* save, int wantId)
{
	std::ostringstream ss;
	ss << "want=" << wantId;
	if (!save) return ss.str() + " no save loaded";
	ss << " bases:";
	int i = 0;
	for (auto* b : *save->getBases())
	{
		ss << " [" << i++ << " '" << b->getName() << "' coopBase=" << (b->_isForeignBase ? 1 : 0) << ":";
		for (auto* s : *b->getSoldiers())
			ss << " " << s->getId() << "/o" << s->getOwnerPlayerId() << "/c" << (s->getCraft() ? 1 : 0);
		ss << "]";
	}
	ss << " dead:";
	for (auto* s : *save->getDeadSoldiers())
		ss << " " << s->getId();
	if (save->getSavedBattle())
	{
		ss << " units:";
		for (auto* u : *save->getSavedBattle()->getUnits())
			if (u->getOriginalFaction() == FACTION_PLAYER)
				ss << " unit" << u->getId() << "/soldier" << (u->getGeoscapeSoldier() ? u->getGeoscapeSoldier()->getId() : -1)
				   << "/st" << (int)u->getStatus() << "/hp" << u->getHealth() << "/murderer" << u->getMurdererId();
	}
	return ss.str();
}

/**
 * Test hooks, in their own dispatcher. The execute() command chain below
 * sits on MSVC's 128-block nesting limit (C1061: "blocks nested too deeply"), so
 * new commands go here rather than deepening it. Returns true if @a cmd was one of
 * ours (and @a resp was filled).
 */
void coopTestStreamKeyMissSet(bool on); // coop: connectionTCP.cpp (TEST-ONLY hook)
void coopTestBattleSaveHoldArm(int unit, Uint32 timeoutMs); // coop: connectionTCP.cpp (TEST-ONLY hook)
void coopTestBattleSaveHoldInfo(Json::Value& out);          // the same
void coopTestConnectionEndHoldArm(const std::string& at, Uint32 timeoutMs); // the same
void coopTestConnectionEndHoldInfo(Json::Value& out);                       // the same

bool TestServer::executeShared10(const std::string& cmd, const Json::Value& req, Json::Value& resp)
{
	connectionTCP* coop = _game->getCoopMod();

	// coop (TEST-ONLY hook, either machine): {"on": true | false} -
	// while on, this machine keeps its current mapping of the partner's held item on a base screen (connectionTCP.cpp coopTestBaseHeldDefer); off maps
	// it at the next pump pass. Response {ok, on}.
	if (cmd == "base_held_defer")
	{
		coopTestBaseHeldDefer(req.get("on", false).asBool());
		resp["on"] = coopTestBaseHeldDeferred();
		resp["ok"] = true;
		return true;
	}

	// Press Start on the real SoldierTransformationState for soldier <soldierId>
	// at <base> (dead = a memorial soldier) with transformation <rule>, the
	// screen the transformation list opens.
	if (cmd == "soldier_transform")
	{
		const std::string baseName = req.get("base", "").asString();
		const int id = req.get("soldierId", -1).asInt();
		Base* target = nullptr;
		Soldier* soldier = nullptr;
		if (_game->getSavedGame())
			for (Base* base : *_game->getSavedGame()->getBases())
				if (base->getName() == baseName) { target = base; break; }
		if (target && !req.get("dead", false).asBool())
		{
			for (Soldier* s : *target->getSoldiers())
				if (s->getId() == id) { soldier = s; break; }
		}
		else if (target)
		{
			for (Soldier* s : *_game->getSavedGame()->getDeadSoldiers())
				if (s->getId() == id) { soldier = s; break; }
		}
		RuleSoldierTransformation* rule = _game->getMod()->getSoldierTransformation(
			req.get("rule", "").asString(), false);
		if (!target) resp["error"] = "base not found: " + baseName;
		else if (!soldier) resp["error"] = "soldier not found";
		else if (!rule) resp["error"] = "unknown transformation";
		else
		{
			SoldierTransformationState* screen = new SoldierTransformationState(rule, target, soldier, nullptr);
			_game->pushState(screen);
			screen->btnStartClick(nullptr);
			resp["ok"] = true;
		}
		return true;
	}

	// The craft reference a Separate craft request (separate_cydonia_request)
	// carries, built now for the craft <craftId> at <base>, and what such a
	// message names on this machine (separate_resolve_craft).
	if (cmd == "separate_craft_message")
	{
		const std::string baseName = req.get("base", "").asString();
		const int craftId = req.get("craftId", -1).asInt();
		Craft* craft = nullptr;
		if (_game->getSavedGame())
			for (Base* base : *_game->getSavedGame()->getBases())
				if (base->getName() == baseName)
					for (Craft* c : *base->getCrafts())
						if (c->getId() == craftId) { craft = c; break; }
		if (!craft) resp["error"] = "craft not found";
		else
		{
			resp["message"] = SeparateEcon::craftMessage("separate_cydonia_request", _game, craft);
			resp["ok"] = true;
		}
		return true;
	}
	if (cmd == "separate_resolve_craft")
	{
		Craft* craft = SeparateEcon::resolveCraft(_game, req["message"]);
		resp["found"] = craft != nullptr;
		resp["base"] = craft && craft->getBase() ? craft->getBase()->getName() : "";
		resp["craftId"] = craft ? craft->getId() : -1;
		resp["ok"] = true;
		return true;
	}

	// coop (TEST-ONLY hook, either machine): {"on": true | false} arms / disarms connectionTCP.cpp's forced stream-key miss.
	if (cmd == "force_stream_key_miss")
	{
		coopTestStreamKeyMissSet(req.get("on", false).asBool());
		resp["on"] = req.get("on", false).asBool();
		resp["ok"] = true;
		return true;
	}

	// coop (TEST-ONLY hook, either machine): {"unit": 0.., "timeoutMs": 15000} - the next battle this machine writes (for
	// its hash or for a save) stops in front of that unit record (0 = ahead of everything) until the connection to the
	// partner has ended. Without "unit" it only reports. Response {ok, hold: {armed, held, linkEnded}}.
	if (cmd == "battle_save_hold")
	{
		if (req.isMember("unit"))
			coopTestBattleSaveHoldArm(req["unit"].asInt(), req.get("timeoutMs", 15000u).asUInt());
		coopTestBattleSaveHoldInfo(resp["hold"]);
		resp["ok"] = true;
		return true;
	}

	// coop (TEST-ONLY hook, either machine): {"at": "click" | "teardown", "timeoutMs": 15000} - this machine's game thread
	// stops once until the connection to the partner has ended: in the frame that handles the next click, behind the network
	// step, or at the start of the next disconnectTCP(). "leave" (host): from now until the other player's battle_leave
	// waits for the game thread and the connection has ended. "thread" (TCP host): its network thread has read the end of the
	// connection and stops before it says so, until this machine has left the session ("linkEnded"). "read" (TCP host): its network thread
	// stops for timeoutMs whenever something waits to be read, until 0. Without "at" it only reports. Response {ok, hold: {armed, held, linkEnded}}.
	if (cmd == "connection_end_hold")
	{
		if (req.isMember("at"))
			coopTestConnectionEndHoldArm(req["at"].asString(), req.get("timeoutMs", 15000u).asUInt());
		coopTestConnectionEndHoldInfo(resp["hold"]);
		resp["ok"] = true;
		return true;
	}

	// Queue a different-faction finale exactly as a partial
	// faction victory does at the end of a battle.
	if (cmd == "faction_finale_queue")
	{
		coop->queueFactionFinaleVote(req.get("owner", "").asString());
		resp["factionFinale"] = coop->factionFinaleStateForTest();
		resp["ok"] = true;
		return true;
	}

	// coop (TEST-ONLY hook, HOST): {"on": true | false} - while on, the
	// host's pre-battle hold table waits (connectionTCP.cpp coopTestEquipHoldsDefer); off sends the newest one at the next pump pass. Response {ok, on}.
	if (cmd == "equip_holds_defer")
	{
		coopTestEquipHoldsDefer(req.get("on", false).asBool());
		resp["on"] = coopTestEquipHoldsDeferred();
		resp["ok"] = true;
		return true;
	}


	// coop: TEST INTROSPECTION, read-only, safe after a co-op
	// mirror was deleted under a geoscape popup: every pointer a popup holds (GeoscapeState::coopHeldTargets) is compared with the live
	// lists, never dereferenced. Response {ok, holders, dangling, mirror, queued, queuedDangling}: holders = states on the stack that hold
	// a target; dangling = those holding one in no live list (UFOs, mission sites, alien bases, waypoints, bases and their crafts);
	// mirror = those holding a live co-op mirror; queued / queuedDangling = the same two counts for GeoscapeState's queued popups.
	if (cmd == "popup_mirror_check")
	{
		SavedGame* sgM = _game->getSavedGame();
		if (!sgM)
		{
			resp["error"] = "no saved game";
			return true;
		}
		std::vector<Target*> liveM, mirrorM;
		for (auto* u : *sgM->getUfos())
		{
			liveM.push_back(u);
			if (u->_coop)
				mirrorM.push_back(u);
		}
		for (auto* s : *sgM->getMissionSites())
		{
			liveM.push_back(s);
			if (s->_coop)
				mirrorM.push_back(s);
		}
		for (auto* ab : *sgM->getAlienBases())
		{
			liveM.push_back(ab);
			if (ab->_coop)
				mirrorM.push_back(ab);
		}
		for (auto* w : *sgM->getWaypoints())
			liveM.push_back(w);
		for (auto* b : *sgM->getBases())
		{
			liveM.push_back(b);
			if (b->_coopIcon)
				mirrorM.push_back(b);
			for (auto* c : *b->getCrafts())
			{
				liveM.push_back(c);
				if (c->coop || b->_coopIcon)
					mirrorM.push_back(c);
			}
		}
		auto inM = [](const std::vector<Target*>& v, Target* t) { return std::find(v.begin(), v.end(), t) != v.end(); };
		int holdersM = 0, danglingM = 0, mirrorHeldM = 0, queuedM = 0, queuedDanglingM = 0;
		for (State* st : _game->getStates())
		{
			std::vector<Target*> heldM;
			GeoscapeState::coopHeldTargets(st, heldM);
			if (heldM.empty())
				continue;
			++holdersM;
			bool goneM = false, mirM = false;
			for (auto* t : heldM)
			{
				if (!inM(liveM, t))
					goneM = true;
				else if (inM(mirrorM, t))
					mirM = true;
			}
			if (goneM)
				++danglingM;
			if (mirM)
				++mirrorHeldM;
		}
		if (GeoscapeState* gsM = findState<GeoscapeState>(_game))
		{
			for (State* st : gsM->coopQueuedPopups())
			{
				std::vector<Target*> heldM;
				GeoscapeState::coopHeldTargets(st, heldM);
				if (heldM.empty())
					continue;
				++queuedM;
				for (auto* t : heldM)
				{
					if (!inM(liveM, t))
					{
						++queuedDanglingM;
						break;
					}
				}
			}
		}
		resp["holders"] = holdersM;
		resp["dangling"] = danglingM;
		resp["mirror"] = mirrorHeldM;
		resp["queued"] = queuedM;
		resp["queuedDangling"] = queuedDanglingM;
		resp["ok"] = true;
		return true;
	}

	// coop: TEST INTROSPECTION, read-only, safe after a dogfight's
	// UFO was deleted: it never dereferences a dogfight's UFO ("dogfight_state" does). Response {ok, count, pending, minimized,
	// dangling, danglingPending, danglingSeen} (GeoscapeState::harnessDanglingDogfights / harnessDanglingDogfightsSeen).
	if (cmd == "dogfight_ufo_check")
	{
		GeoscapeState* gsD = findState<GeoscapeState>(_game);
		if (!gsD)
		{
			resp["error"] = "no geoscape";
			return true;
		}
		int minimizedD = 0;
		for (auto* df : gsD->getDogfights())
		{
			if (df->isMinimized())
				++minimizedD;
		}
		resp["count"] = (int)gsD->getDogfights().size();
		resp["pending"] = (int)gsD->pendingDogfightCount();
		resp["minimized"] = minimizedD;
		resp["dangling"] = gsD->harnessDanglingDogfights(false);
		resp["danglingPending"] = gsD->harnessDanglingDogfights(true);
		resp["danglingSeen"] = GeoscapeState::harnessDanglingDogfightsSeen();
		resp["ok"] = true;
		return true;
	}

	// coop (TEST-ONLY): change a UFO's radar flags on THIS machine without building
	// a UFO window or sending anything, as GeoscapeState::ufoDetection does on the
	// machine that simulates the world: a hyper-wave decoder decoding a UFO radar
	// already tracks ({"hyperDetected": true}), or the UFO leaving radar cover
	// ({"detected": false, "hyperDetected": false}). Re-detecting the UFO is
	// {"detected": true} followed by ufo_alert, which builds the window. Params:
	// ufo_id (display id, required), detected, hyperDetected (each optional,
	// omitted = unchanged). Response {ok, ufo_id, detected, hyperDetected} with the
	// values the UFO holds afterwards. A replica's next position snapshot
	// overwrites whatever it replicates.
	if (cmd == "set_ufo_detection")
	{
		SavedGame* sgD = _game->getSavedGame();
		const int wantD = req.get("ufo_id", -1).asInt();
		Ufo* ufoD = nullptr;
		if (sgD && req.isMember("ufo_id"))
			for (auto* u : *sgD->getUfos())
				if (u->getId() == wantD) { ufoD = u; break; }
		if (!sgD)
			resp["error"] = "no saved game";
		else if (!ufoD)
			resp["error"] = "ufo id not found";
		else
		{
			if (req.isMember("detected"))
				ufoD->setDetected(req["detected"].asBool());
			if (req.isMember("hyperDetected"))
				ufoD->setHyperDetected(req["hyperDetected"].asBool());
			resp["ufo_id"] = ufoD->getId();
			resp["detected"] = ufoD->getDetected();
			resp["hyperDetected"] = ufoD->getHyperDetected();
			resp["ok"] = true;
		}
		return true;
	}

	// coop: TEST INTROSPECTION, read-only. The
	// geoscape globe's view (centre, zoom, rectangle) and, for a lon / lat, its screen point (base coordinates) and whether it is land, so
	// a test clicks a land point or a base marker as a player does. "centerLon" / "centerLat" move the view only, never the game state.
	if (cmd == "globe_point")
	{
		GeoscapeState* gsP = findState<GeoscapeState>(_game);
		SavedGame* sgP = _game->getSavedGame();
		if (!gsP || !sgP)
		{
			resp["error"] = "no geoscape";
			return true;
		}
		Globe* gl = gsP->getGlobe();
		if (req.isMember("centerLon") && req.isMember("centerLat"))
			gl->center(req["centerLon"].asDouble(), req["centerLat"].asDouble());
		resp["cenLon"] = sgP->getGlobeLongitude();
		resp["cenLat"] = sgP->getGlobeLatitude();
		resp["zoom"] = sgP->getGlobeZoom();
		if (req.isMember("lon") && req.isMember("lat"))
		{
			const double lo = req["lon"].asDouble(), la = req["lat"].asDouble();
			Sint16 px = 0, py = 0;
			gl->polarToCart(lo, la, &px, &py);
			resp["x"] = (int)px;
			resp["y"] = (int)py;
			resp["land"] = gl->insideLand(lo, la);
		}
		resp["globeX"] = gl->getX();
		resp["globeY"] = gl->getY();
		resp["globeW"] = gl->getWidth();
		resp["globeH"] = gl->getHeight();
		resp["ok"] = true;
		return true;
	}

	// CraftInfoState crew-preview regression: open the real summary screen and
	// expose the number of locally visible soldier icons it actually rendered.
	if (cmd == "open_craft_info")
	{
		std::string baseName = req.get("base", "").asString();
		int craftId = req.get("craft_id", -1).asInt();
		Base* target = nullptr;
		size_t craftIndex = 0;
		bool craftFound = false;
		if (_game->getSavedGame())
		{
			for (Base* base : *_game->getSavedGame()->getBases())
			{
				if (base && base->getName() == baseName)
				{
					target = base;
					for (size_t i = 0; i < base->getCrafts()->size(); ++i)
						if (craftId < 0 || base->getCrafts()->at(i)->getId() == craftId)
						{
							craftIndex = i;
							craftId = base->getCrafts()->at(i)->getId();
							craftFound = true;
							break;
						}
					break;
				}
			}
		}
		if (!target || target->getCrafts()->empty()) resp["error"] = "craft base not found";
		else if (!craftFound) resp["error"] = "craft id not found";
		else
		{
			_game->pushState(new CraftInfoState(target, craftIndex));
			resp["craftId"] = craftId;
			resp["ok"] = true;
		}
	}
	else if (cmd == "craft_info_state")
	{
		CraftInfoState* state = findState<CraftInfoState>(_game);
		if (!state) resp["error"] = "no CraftInfoState in state stack";
		else
		{
			resp["visibleCrew"] = state->harnessVisibleCrewCount();
			resp["ok"] = true;
		}
	}
	// Vote regression hooks live in this shallow dispatcher because execute() is
	// already at MSVC's nested-block limit. They drive the real connectionTCP /
	// VoteSession code; no separate test implementation of the vote rules exists.
	else if (cmd == "vote_state")
	{
		const VoteSession& vote = coop->getActiveVoteForTest();
		resp["active"] = vote.active;
		resp["finished"] = vote.finished;
		resp["passed"] = vote.passed;
		resp["id"] = Json::UInt64(vote.id);
		resp["action"] = vote.action;
		resp["totalPlayers"] = vote.totalPlayers();
		resp["requiredYes"] = vote.requiredYesVotes();
		resp["starterSeat"] = vote.starterSeat;
		resp["localSeat"] = connectionTCP::localSeat();
		resp["remainingMs"] = Json::UInt(vote.remainingMilliseconds());
		resp["noDeadline"] = vote.noDeadline;
		resp["defaultTimeoutMs"] = Json::UInt(VoteSession::DEFAULT_TIMEOUT_MS);
		resp["votes"] = Json::arrayValue;
		for (int value : vote.votesBySeat())
		{
			resp["votes"].append(value);
		}
		resp["voters"] = Json::arrayValue;
		for (int seat : vote.voters())
		{
			resp["voters"].append(seat);
		}
		resp["playerNames"] = Json::arrayValue;
		for (const std::string& name : vote.playerNames)
		{
			resp["playerNames"].append(name);
		}

		VoteMenu* menu = vote.id ? coop->getVoteMenuForTest(vote.id) : nullptr;
		resp["menuOpen"] = menu != nullptr;
		resp["menuPlayerNames"] = Json::arrayValue;
		if (menu)
		{
			for (const std::string& name : menu->getPlayerNames())
			{
				resp["menuPlayerNames"].append(name);
			}
			resp["menuRule"] = menu->getRuleText();
			resp["menuRows"] = menu->getPlayerRowsText();
			resp["menuStatus"] = menu->getStatusText();
			resp["menuFinished"] = menu->isFinished();
		}
		resp["ok"] = true;
	}
	else if (cmd == "vote_menu_state")
	{
		const std::uint64_t voteId = req.get("id", Json::UInt64(0)).asUInt64();
		VoteMenu* menu = voteId ? coop->getVoteMenuForTest(voteId) : nullptr;
		resp["menuOpen"] = menu != nullptr;
		if (menu)
		{
			resp["menuFinished"] = menu->isFinished();
			resp["menuStatus"] = menu->getStatusText();
		}
		resp["ok"] = true;
	}
	else if (cmd == "vote_request")
	{
		const bool accepted = coop->requestVote(
			req.get("action", "test_vote").asString(),
			req.get("title", "TEST VOTE").asString(),
			req.get("question", "Run the test vote?").asString());
		resp["accepted"] = accepted;
		// A cooldown rejection is an expected, observable result rather than a
		// TestServer transport failure.
		resp["ok"] = true;
	}
	else if (cmd == "vote_force_timeout")
	{
		resp["accepted"] = coop->forceActiveVoteTimeoutForTest();
		resp["ok"] = true;
	}
	else if (cmd == "vote_clear_cooldown")
	{
		// Expire every seat's 60s starter cooldown so a multi-vote regression
		// test does not have to sleep between votes.
		coop->clearVoteStarterCooldownsForTest();
		resp["ok"] = true;
	}
	else if (cmd == "vote_cooldown_state")
	{
		const int seat = req.get("seat", connectionTCP::localSeat()).asInt();
		resp["seat"] = seat;
		resp["remainingMs"] = Json::UInt(
			coop->getVoteStarterCooldownRemainingForTest(seat));
		resp["ok"] = true;
	}
	else if (cmd == "vote_cast")
	{
		const std::uint64_t voteId = req.isMember("id")
			? req["id"].asUInt64()
			: coop->getActiveVoteForTest().id;
		resp["accepted"] = coop->castVote(
			voteId, req.get("yes", true).asBool());
		// A rejected duplicate is an observable test result, not a harness error.
		resp["ok"] = true;
	}
	else if (cmd == "vote_close")
	{
		const VoteSession& vote = coop->getActiveVoteForTest();
		VoteMenu* menu = vote.id
			? coop->getVoteMenuForTest(vote.id) : nullptr;
		if (!menu)
		{
			resp["error"] = "no VoteMenu";
		}
		else if (!menu->isFinished())
		{
			resp["error"] = "vote is not finished";
		}
		else
		{
			menu->btnCloseClick(nullptr);
			resp["ok"] = true;
		}
	}
	else if (cmd == "vote_session_probe")
	{
		// Pure rule probe using the production VoteSession class. This covers
		// 3/4-player majority and duplicate-seat rejection even while the current
		// transport harness still launches a host plus one client.
		const int players = std::max(1, req.get("players", 3).asInt());
		const int starter = req.get("starter", 0).asInt();
		std::vector<std::string> names;
		if (req.isMember("names") && req["names"].isArray())
		{
			for (const auto& value : req["names"])
			{
				names.push_back(value.asString());
			}
		}

		std::vector<int> seats;
		for (int seat = 0; seat < players; ++seat)
			seats.push_back(seat);
		names.resize((std::size_t)players);

		VoteSession probe;
		probe.start(1, req.get("action", "probe").asString(), "PROBE", "Probe?", seats, names, starter);
		resp["defaultTimeoutMs"] = Json::UInt(VoteSession::DEFAULT_TIMEOUT_MS);
		resp["remainingMs"] = Json::UInt(probe.remainingMilliseconds());
		resp["timedOutAtDeadline"] = probe.timedOut(probe.deadlineTicks);
		resp["noDeadline"] = probe.noDeadline;
		resp["accepted"] = Json::arrayValue;
		if (req.isMember("casts") && req["casts"].isArray())
		{
			for (const auto& cast : req["casts"])
			{
				resp["accepted"].append(probe.castVote(
					cast.get("seat", -1).asInt(),
					cast.get("yes", false).asBool()));
			}
		}

		const VoteDecision decision = probe.decision();
		resp["decision"] = decision == VoteDecision::Passed ? "passed"
			: (decision == VoteDecision::Failed ? "failed" : "pending");
		resp["requiredYes"] = probe.requiredYesVotes();
		resp["yesVotes"] = probe.yesVotes();
		resp["noVotes"] = probe.noVotes();
		resp["votes"] = Json::arrayValue;
		for (int value : probe.votesBySeat())
		{
			resp["votes"].append(value);
		}
		resp["playerNames"] = Json::arrayValue;
		for (const std::string& name : probe.playerNames)
		{
			resp["playerNames"].append(name);
		}
		resp["ok"] = true;
	}
	else if (cmd == "shared_resync_stats")
	{
		// Auto-resync bookkeeping (replica: mismatches seen + repairs
		// asked for, and the host results it holds until it adopts a streamed world;
		// host: repairs served).
		SharedEcon::ResyncStats rs = SharedEcon::resyncStats();
		resp["mismatches"] = Json::Value::UInt64(rs.mismatches);
		resp["requests"] = Json::Value::UInt64(rs.requests);
		resp["pending"] = rs.pending;
		resp["gaveUp"] = rs.gaveUp;
		resp["lastGameMin"] = Json::Value::Int64(rs.lastGameMin);
		resp["heldResults"] = rs.heldResults;
		resp["ok"] = true;
	}
	else if (cmd == "shared_reset_resync_stats")
	{
		SharedEcon::resetResyncStats();
		resp["ok"] = true;
	}
	else if (cmd == "shared_checksum")
	{
		// This machine's world checksum, exactly as the host stamps it onto
		// the geoscape `time` heartbeat (chkFunds / chkBases / chkResearch plus the
		// chkItems / chkSoldiers / chkTransfers / chkProduction counts). Lets a
		// test read what the desync detector compares WITHOUT waiting for a
		// heartbeat, and makes the checksum's coverage visible to the suite.
		SharedEcon::attachWorldChecksum(_game, resp);
		resp["ok"] = true;
	}
	else if (cmd == "force_resync")
	{
		// Debug hook: force the desync repair without waiting for a
		// checksum mismatch. On a REPLICA it sends shared_resync_request past the
		// throttle (a Separate campaign's replica sends its own separate_resync_request);
		// on the HOST it pushes the authoritative world down the same
		// lane the request would have triggered (SHARED only).
		const bool separateReplica = coop->isSeparateCampaign() && !connectionTCP::getServerOwner();
		if (!coop->isSharedCampaign() && !separateReplica)
			resp["error"] = "not a SHARED campaign";
		else if (connectionTCP::getServerOwner())
		{
			for (int seat : CoopPlayers::clients())
				coop->sharedResyncStream(seat);
			resp["role"] = "host";
			resp["ok"] = true;
		}
		else
		{
			resp["role"] = "replica";
			resp["sent"] = SharedEcon::requestResync(_game, "harness force_resync", true);
			resp["ok"] = true;
		}
	}
	else if (cmd == "open_screen")
	{
		// Push a base screen and LEAVE IT OPEN (unlike buy/sell, which
		// drive the OK handler and pop). This is how the refresh tests put a real
		// screen in front of an incoming shared_apply. <base> optional (default:
		// first real base); <craft_id> for craft_soldiers.
		std::string screen = req.get("screen", "").asString();
		std::string baseName = req.get("base", "").asString();
		Base* target = nullptr;
		if (_game->getSavedGame())
			for (auto* base : *_game->getSavedGame()->getBases())
				if (baseName.empty() ? (base->_isForeignBase == false && base->_coopIcon == false)
				                     : base->getName() == baseName)
				{ target = base; break; }

		if (!target)
			resp["error"] = "base not found";
		else if (screen == "purchase")
		{
			_game->pushState(new PurchaseState(target));
			resp["ok"] = true;
		}
		else if (screen == "sell")
		{
			SellState* ss = new SellState(target, nullptr, OPT_GEOSCAPE);
			_game->pushState(ss);
			ss->delayedInit(); // SellState builds its rows lazily, not in the ctor
			resp["ok"] = true;
		}
		else if (screen == "research")
		{
			_game->pushState(new ResearchState(target));
			resp["ok"] = true;
		}
		else if (screen == "new_research")
		{
			// The "NEW RESEARCH PROJECTS" startable-topic list.
			_game->pushState(new NewResearchListState(target, false));
			resp["ok"] = true;
		}
		else if (screen == "manufacture")
		{
			_game->pushState(new ManufactureState(target));
			resp["ok"] = true;
		}
		else if (screen == "stores")
		{
			_game->pushState(new StoresState(target));
			resp["ok"] = true;
		}
		else if (screen == "transfers")
		{
			_game->pushState(new TransfersState(target));
			resp["ok"] = true;
		}
		else if (screen == "soldiers")
		{
			_game->pushState(new SoldiersState(target));
			resp["ok"] = true;
		}
		else if (screen == "crafts")
		{
			_game->pushState(new CraftsState(target));
			resp["ok"] = true;
		}
		else if (screen == "basescape")
		{
			// The base management screen (funds header + facility grid).
			_game->pushState(new BasescapeState(target, nullptr));
			resp["ok"] = true;
		}
		else if (screen == "monthly_costs")
		{
			_game->pushState(new MonthlyCostsState(target));
			resp["ok"] = true;
		}
		else if (screen == "build_facilities")
		{
			// The small "build facilities" popup, ON TOP of a BasescapeState
			// (so the funds/grid behind it are what a live shared_apply must refresh).
			BasescapeState* bs = new BasescapeState(target, nullptr);
			_game->pushState(bs);
			_game->pushState(new BuildFacilitiesState(target, bs));
			resp["ok"] = true;
		}
		else if (screen == "craft_armor")
		{
			int craftId = req.get("craft_id", -1).asInt();
			size_t idx = target->getCrafts()->size();
			for (size_t i = 0; i < target->getCrafts()->size(); ++i)
				if (target->getCrafts()->at(i)->getId() == craftId) { idx = i; break; }
			if (idx >= target->getCrafts()->size())
				resp["error"] = "craft id not at base";
			else
			{
				_game->pushState(new CraftArmorState(target, idx));
				resp["ok"] = true;
			}
		}
		else if (screen == "training")
		{
			_game->pushState(new AllocateTrainingState(target));
			resp["ok"] = true;
		}
		else if (screen == "psi_training")
		{
			_game->pushState(new AllocatePsiTrainingState(target));
			resp["ok"] = true;
		}
		else if (screen == "craft_soldiers")
		{
			int craftId = req.get("craft_id", -1).asInt();
			size_t idx = target->getCrafts()->size();
			for (size_t i = 0; i < target->getCrafts()->size(); ++i)
				if (target->getCrafts()->at(i)->getId() == craftId) { idx = i; break; }
			if (idx >= target->getCrafts()->size())
				resp["error"] = "craft id not at base";
			else
			{
				_game->pushState(new CraftSoldiersState(target, idx));
				resp["ok"] = true;
			}
		}
		else
		{
			resp["error"] = "unknown screen: " + screen;
		}
	}
	else if (cmd == "shared_landing_state")
	{
		// Landing broker introspection (HOST): is a landing decision
		// outstanding with another seat? Non-zero means the host brokered the
		// prompt instead of popping its own dialog.
		GeoscapeState* gs = findState<GeoscapeState>(_game);
		if (!gs)
			resp["error"] = "no GeoscapeState";
		else
		{
			resp["pending"] = gs->hasSharedLandingPending();
			resp["questions"] = gs->landingQuestions();
			resp["ok"] = true;
		}
	}
	else if (cmd == "decline_landing")
	{
		// The NO button of a ConfirmLandingState (brokered or not).
		ConfirmLandingState* cl = findState<ConfirmLandingState>(_game);
		if (!cl)
			resp["error"] = "no ConfirmLandingState on stack";
		else
		{
			cl->btnNoClick(nullptr);
			resp["ok"] = true;
		}
	}
	else if (cmd == "close_screens")
	{
		// Pop everything open_screen pushed, back down to the GeoscapeState,
		// so a test can leave the screens and drive time again. Bounded, so a
		// self-repushing dialog cannot spin the pump forever.
		int popped = 0;
		while (popped < 16 && _game->getStates().size() > 1
			&& !dynamic_cast<GeoscapeState*>(_game->getStates().back())
			&& !testServerRestreamOwned(_game->getStates().back()) // stop at a world load or its hold
			&& !(coopBattleAuthority().phase.load() != CoopBattlePhase::Idle
				&& (findState<BattlescapeState>(_game) || findState<BriefingState>(_game)))) // and at a battle or its briefing
		{
			_game->popState();
			++popped;
		}
		resp["popped"] = popped;
		if (testServerRestreamOwned(_game->getStates().back())) // the restream lands the geoscape itself
		{
			resp["refused"] = "restream";
			resp["stoppedAt"] = typeid(*_game->getStates().back()).name();
		}
		resp["ok"] = true;
	}
	else if (cmd == "screen_state")
	{
		// Introspect the TOP state's constructor-time caches. Those only
		// change when the screen is rebuilt, so they are what proves live refresh
		// happened (rather than the world merely being correct underneath).
		State* top = _game->getStates().empty() ? nullptr : _game->getStates().back();
		resp["top"] = "other";
		if (!top)
		{
			resp["top"] = "none";
		}
		else if (auto* ps = dynamic_cast<PurchaseState*>(top))
		{
			resp["top"] = "purchase";
			resp["funds"] = ps->harnessFundsText();
			std::string item = req.get("item", "").asString();
			if (!item.empty()) resp["stock"] = ps->harnessRowStock(item);
		}
		else if (dynamic_cast<SellState*>(top))        resp["top"] = "sell";
		else if (auto* cs = dynamic_cast<CraftSoldiersState*>(top))
		{
			resp["top"] = "craft_soldiers";
			resp["used"] = cs->harnessUsedText();
			resp["usedNum"] = cs->harnessSpaceUsed();        // combined (all owners)
			resp["availableNum"] = cs->harnessSpaceAvailable(); // full max - used (SHARED: not halved)
			resp["maxUnits"] = cs->harnessMaxUnits();
			Json::Value arr(Json::arrayValue);
			for (int id : cs->harnessDisplayedSoldierIds()) arr.append(id);
			resp["displayed"] = arr;
		}
		else if (auto* nr = dynamic_cast<NewResearchListState*>(top))
		{
			// The startable-topic list is the constructor/refresh cache;
			// report it so a test can prove a started topic dropped live.
			resp["top"] = "new_research";
			Json::Value arr(Json::arrayValue);
			for (const auto& n : nr->harnessProjectNames()) arr.append(n);
			resp["projects"] = arr;
		}
		else if (auto* ca = dynamic_cast<CraftArmorState*>(top))
		{
			resp["top"] = "craft_armor";
			Json::Value arr(Json::arrayValue);
			for (int id : ca->harnessDisplayedSoldierIds()) arr.append(id);
			resp["displayed"] = arr;
		}
		else if (dynamic_cast<ResearchState*>(top))    resp["top"] = "research";
		else if (dynamic_cast<ManufactureState*>(top)) resp["top"] = "manufacture";
		else if (dynamic_cast<StoresState*>(top))      resp["top"] = "stores";
		else if (auto* tr = dynamic_cast<TransfersState*>(top))
		{
			// the rows the player sees: [name, quantity, arrival time in hours], as drawn
			resp["top"] = "transfers";
			Json::Value rows(Json::arrayValue);
			for (auto* s : tr->getSurfaces())
				if (auto* tl = dynamic_cast<TextList*>(s))
					for (size_t r = 0; r < tl->getTexts(); ++r)
					{
						Json::Value row(Json::arrayValue);
						for (size_t c = 0; c < 3; ++c)
							row.append(tl->getCellText(r, c));
						rows.append(row);
					}
			resp["rows"] = rows;
		}
		else if (auto* ss = dynamic_cast<SoldiersState*>(top))
		{
			// What the soldier-list SCREEN actually displays: the soldiers of all
			// players in either one-world campaign type.
			resp["top"] = "soldiers";
			Json::Value arr(Json::arrayValue);
			for (int id : ss->harnessDisplayedSoldierIds()) arr.append(id);
			resp["displayed"] = arr;
		}
		else if (dynamic_cast<BuildFacilitiesState*>(top))
		{
			// The popup itself has no funds label - the stale/refreshed
			// header lives on the BasescapeState it covers. Dig for it and report its
			// cached funds string (proves the covered screen rebuilt under the popup).
			resp["top"] = "build_facilities";
			for (auto it = _game->getStates().rbegin(); it != _game->getStates().rend(); ++it)
				if (auto* bs = dynamic_cast<BasescapeState*>(*it))
				{ resp["funds"] = bs->harnessFundsText(); break; }
		}
		else if (auto* bs = dynamic_cast<BasescapeState*>(top))
		{
			resp["top"] = "basescape";
			resp["funds"] = bs->harnessFundsText();
		}
		else if (auto* tbs = dynamic_cast<TransferBaseState*>(top))
		{
			// the destination rows the Select Destination Base window offers
			// (column 0 of its one TextList = the base name), public API only.
			resp["top"] = "transfer_base";
			Json::Value rows(Json::arrayValue);
			for (auto* s : tbs->getSurfaces())
				if (auto* tl = dynamic_cast<TextList*>(s))
					for (size_t r = 0; r < tl->getTexts(); ++r)
						rows.append(tl->getCellText(r, 0));
			resp["rows"] = rows;
		}
		else if (auto* mc = dynamic_cast<MonthlyCostsState*>(top))
		{
			resp["top"] = "monthly_costs";
			resp["maintenance"] = mc->harnessDisplayedMaintenance();
		}
		else if (dynamic_cast<GeoscapeState*>(top))    resp["top"] = "geoscape";
		else if (auto* ud = dynamic_cast<UfoDetectedState*>(top))
		{
			resp["top"] = "ufo_detected";
			resp["hyperwave"] = ud->harnessHyperwave();
			// The UFO this window shows, so a test can tell one UFO's window from
			// another's: its display id and coop id. Found by pointer in this
			// world's UFO list (the window's pointer is never dereferenced);
			// -1 / -1 once the UFO has left the world.
			int shownId = -1, shownCoopId = -1;
			if (SavedGame* sgU = _game->getSavedGame())
				for (auto* u : *sgU->getUfos())
					if (u == ud->coopHeldUfo()) { shownId = u->getId(); shownCoopId = u->getCoopUfoId(); break; }
			resp["ufoId"] = shownId;
			resp["ufoCoopId"] = shownCoopId;
		}
		else if (auto* cd = dynamic_cast<CoopState*>(top))
		{
			resp["top"] = "coop";
			resp["dialog"] = cd->getStateCode();
			resp["title"] = cd->getTitleText();
		}
		resp["ok"] = true;
	}
	else if (cmd == "trigger_base_defense")
	{
		// Repro: drive the coop base-defense entry headlessly.
		// Base defense is a SEPARATE geoscape entry point from the craft-landing
		// flow (GeoscapeState::handleBaseDefense, NOT ConfirmLandingState), so it
		// needs its own hook. Seeds the given UFO (from a prior spawn_ufo) over the
		// first real base and calls the REAL handler, which in SHARED stamps the
		// ownership control split and ships "battlehost" exactly as a live alien
		// retaliation strike would. Host-only (the replica's sim never reaches it).
		GeoscapeState* gs = findState<GeoscapeState>(_game);
		SavedGame* sg = _game->getSavedGame();
		int ufoId = req.get("ufo_id", -1).asInt();
		Base* base = nullptr;
		Ufo* ufo = nullptr;
		if (sg)
		{
			for (auto* b : *sg->getBases())
				if (!b->_isForeignBase && !b->_coopIcon) { base = b; break; }
			for (auto* u : *sg->getUfos())
				if (u->getId() == ufoId) { ufo = u; break; }
		}
		if (!gs) resp["error"] = "no GeoscapeState";
		else if (!base) resp["error"] = "no own base";
		else if (!ufo) resp["error"] = "ufo id not found";
		else
		{
			// Put the UFO over the base and mark it a non-coop (host-side) strike so
			// handleBaseDefense's coop guard (ufo->getCoop() == false) passes.
			ufo->setLongitude(base->getLongitude());
			ufo->setLatitude(base->getLatitude());
			ufo->setCoop(false);
			ufo->setDetected(true);
			gs->handleBaseDefense(base, ufo);
			resp["base"] = base->getName();
			resp["ok"] = true;
		}
	}
	else if (cmd == "set_ufo_hunt")
	{
		// Repro: turn an existing UFO into a hunter-killer actively HUNTING
		// a specific x-craft (isHunterKiller + isHunting, dest = craft, hunt speed).
		// Drives the UFO-INITIATED attack lane (GeoscapeState::time5Seconds, the
		// UFO loop's ufo->reachedDestination() && ufo->isHunting() branch) - distinct
		// from a craft chasing a UFO. Lives in this (shallow) dispatcher, not the
		// main if-chain, which is at the MSVC C1061 nesting limit. Params: ufo_id,
		// craft_id (+ optional craft_type).
		SavedGame* sg = _game->getSavedGame();
		int uid = req.get("ufo_id", -1).asInt();
		int cid = req.get("craft_id", -1).asInt();
		std::string craftType = req.get("craft_type", "").asString();
		Ufo* ufo = nullptr;
		Craft* craft = nullptr;
		if (sg)
		{
			for (auto* u : *sg->getUfos())
				if (u->getId() == uid) { ufo = u; break; }
			for (auto* b : *sg->getBases())
			{
				for (auto* c : *b->getCrafts())
					if (!c->coop && c->getId() == cid
						&& (craftType.empty() || c->getRules()->getType() == craftType))
					{ craft = c; break; }
				if (craft) break;
			}
		}
		if (!sg) resp["error"] = "no saved game";
		else if (!ufo) resp["error"] = "no matching ufo";
		else if (!craft) resp["error"] = "no matching craft";
		else
		{
			ufo->setHunterKiller(true);
			ufo->setTargetedXcomCraft(craft); // dest=craft, _isHunting=true, hunt speed
			resp["isHunterKiller"] = ufo->isHunterKiller();
			resp["isHunting"] = ufo->isHunting();
			resp["ok"] = true;
		}
	}
	else if (cmd == "craft_equip")
	{
		// Repro/driver: move <count> of item <item> onto (count>0)
		// or off (count<0) the base's craft, through the REAL CraftEquipmentState
		// store path a player uses. In SHARED (after the fix) this routes a
		// craft_equip shared_cmd host-side; before it, it mutates THIS machine's
		// base stores locally - the pre-battle store drift that command closes. Lives in
		// this (shallow) dispatcher, not the main if-chain at the C1061 limit.
		// Params: item, count, optional base + craft_id (default: first craft).
		std::string item = req.get("item", "").asString();
		int count = req.get("count", 0).asInt();
		std::string baseName = req.get("base", "").asString();
		int craftId = req.get("craft_id", -1).asInt();
		Base* target = nullptr;
		if (_game->getSavedGame())
			for (auto* b : *_game->getSavedGame()->getBases())
				if (baseName.empty() ? (b->_isForeignBase == false && b->_coopIcon == false)
				                     : b->getName() == baseName)
				{ target = b; break; }
		size_t idx = target ? target->getCrafts()->size() : 0;
		if (target)
			for (size_t i = 0; i < target->getCrafts()->size(); ++i)
				if (craftId < 0 || target->getCrafts()->at(i)->getId() == craftId)
				{ idx = i; break; }
		if (!target)
			resp["error"] = "base not found";
		else if (idx >= target->getCrafts()->size())
			resp["error"] = "craft not found";
		else
		{
			CraftEquipmentState* ces = new CraftEquipmentState(target, idx);
			_game->pushState(ces);
			bool moved = ces->harnessMove(item, count);
			_game->popState();
			resp["moved"] = moved;
			resp["ok"] = moved;
			if (!moved) resp["error"] = "item not on craft equipment list: " + item;
		}
	}
	else if (cmd == "crafts_state")
	{
		CraftsState* state = findState<CraftsState>(_game);
		int craftId = req.get("craft_id", -1).asInt();
		if (!state) resp["error"] = "no CraftsState in state stack";
		else
		{
			resp["crew"] = state->harnessDisplayedCrew(craftId);
			resp["ok"] = true;
		}
	}
	else if (cmd == "craft_equipment_state")
	{
		CraftEquipmentState* ces = findState<CraftEquipmentState>(_game);
		if (!ces) resp["error"] = "no CraftEquipmentState in state stack";
		else
		{
			resp["crew"] = ces->harnessDisplayedCrew();
			resp["used"] = ces->harnessDisplayedSpaceUsed();
			resp["available"] = ces->harnessDisplayedSpaceAvailable();
			const std::string item = req.get("item", "").asString();
			if (!item.empty())
			{
				resp["stores"] = ces->harnessDisplayedItem(1, item);
				resp["craft"] = ces->harnessDisplayedItem(2, item);
			}
			resp["ok"] = true;
		}
	}
	else if (cmd == "open_craft_equipment" || cmd == "craft_equipment_ok" || cmd == "craft_inventory")
	{
		// The craft-side twin of open_soldiers / soldiers_ok / soldiers_inventory:
		//   open_craft_equipment  push the REAL CraftEquipmentState for a base's
		//                         craft ("Bases > Equip craft > <craft>").
		//                         Params: base (name) | coop:true (the visited peer
		//                         base) | neither (the local own base); craft_id
		//                         (default: the base's first craft).
		//   craft_inventory       click its Inventory button -> InventoryState, whose
		//                         ground/carried panes are then read with
		//                         inventory_ground exactly as for the base screen.
		//   craft_equipment_ok    close it (runs the real alt-management reconcile).
		if (cmd == "craft_inventory" || cmd == "craft_equipment_ok")
		{
			CraftEquipmentState* ces = findState<CraftEquipmentState>(_game);
			if (!ces)
				resp["error"] = "no CraftEquipmentState in state stack";
			else if (cmd == "craft_equipment_ok")
			{
				ces->btnOkClick(nullptr);
				resp["ok"] = true;
			}
			else
			{
				ces->harnessInventory();
				resp["opened"] = (findState<InventoryState>(_game) != nullptr);
				resp["ok"] = true;
			}
		}
		else
		{
			std::string baseName = req.get("base", "").asString();
			bool wantCoop = req.get("coop", false).asBool();
			int craftId = req.get("craft_id", -1).asInt();
			Base* target = nullptr;
			if (_game->getSavedGame())
				for (auto* b : *_game->getSavedGame()->getBases())
				{
					bool match;
					if (wantCoop) match = b->_isForeignBase;
					else if (!baseName.empty()) match = (b->getName() == baseName);
					else match = (b->_isForeignBase == false && b->_coopIcon == false);
					if (match) { target = b; break; }
				}
			size_t idx = target ? target->getCrafts()->size() : 0;
			if (target)
				for (size_t i = 0; i < target->getCrafts()->size(); ++i)
					if (craftId < 0 || target->getCrafts()->at(i)->getId() == craftId)
					{ idx = i; break; }
			if (!target)
				resp["error"] = "base not found";
			else if (idx >= target->getCrafts()->size())
				resp["error"] = "craft not found";
			else
			{
				_game->pushState(new CraftEquipmentState(target, idx));
				resp["craftId"] = target->getCrafts()->at(idx)->getId();
				resp["ok"] = true;
			}
		}
	}
	else if (cmd == "craft_rearm")
	{
		// Repro/driver: mount craft-weapon <weapon> ("" = None) in
		// weapon <slot> of the base's craft, through the REAL CraftWeaponsState
		// store path a player uses (arm/rearm moves the launcher + clips against
		// the shared base stores). In SHARED (after the fix) this routes a
		// craft_rearm shared_cmd host-side; before it, it mutates THIS machine's
		// base stores locally - the pre-battle store drift that command closes.
		// Params: weapon, slot (default 0), optional base + craft_id, optional force.
		// force=true bypasses the client capacity gate (issue #121: models a stale
		// replica whose gate passed), so the request reaches the host un-gated and
		// the host validator is the one under test.
		// Craft ids are per craft TYPE: optional craft_type picks the type. Without
		// it, an id that more than one armed craft at the base uses is an error.
		std::string weapon = req.get("weapon", "").asString();
		int slot = req.get("slot", 0).asInt();
		std::string baseName = req.get("base", "").asString();
		int craftId = req.get("craft_id", -1).asInt();
		const std::string craftType = req.get("craft_type", "").asString();
		bool force = req.get("force", false).asBool();
		Base* target = nullptr;
		if (_game->getSavedGame())
			for (auto* b : *_game->getSavedGame()->getBases())
				if (baseName.empty() ? (b->_isForeignBase == false && b->_coopIcon == false)
				                     : b->getName() == baseName)
				{ target = b; break; }
		size_t idx = target ? target->getCrafts()->size() : 0;
		int matches = 0;
		if (target)
			for (size_t i = 0; i < target->getCrafts()->size(); ++i)
			{
				const Craft* c = target->getCrafts()->at(i);
				if ((craftId >= 0 && c->getId() != craftId)
					|| (!craftType.empty() && c->getRules()->getType() != craftType)
					|| (craftType.empty() && c->getRules()->getWeapons() <= 0))
					continue;
				if (matches++ == 0) idx = i;
				if (craftId < 0) break; // no id: the first (armed) craft, as before
			}
		if (!target)
			resp["error"] = "base not found";
		else if (matches > 1)
			resp["error"] = "ambiguous craft id " + std::to_string(craftId)
				+ ": more than one armed craft type uses it, pass craft_type";
		else if (idx >= target->getCrafts()->size())
			resp["error"] = "craft not found";
		else
		{
			CraftWeaponsState* cws = new CraftWeaponsState(target, idx, (size_t)slot);
			std::string blockedBy;
			bool found = cws->harnessEquip(weapon, force, blockedBy);
			delete cws;
			if (!found)
			{
				resp["moved"] = false;
				resp["ok"] = false;
				resp["error"] = "weapon not on craft armament list: " + weapon;
			}
			else if (!blockedBy.empty())
			{
				// The client capacity gate blocked it (no request sent). Faithful to a
				// real player's screen; the test asserts on resp["gate"].
				resp["moved"] = false;
				resp["ok"] = false;
				resp["gate"] = blockedBy;
			}
			else
			{
				resp["moved"] = true;
				resp["ok"] = true;
			}
		}
	}
	else if (cmd == "soldier_armor")
	{
		// Repro/driver: set soldier <soldier_id>'s armor to <armor>
		// through the REAL SoldierArmorState store path (returns the old armor's
		// store item, consumes the new one). In SHARED (after the fix) this routes a
		// soldier_armor shared_cmd; before it, it mutates THIS machine's base stores.
		// Params: soldier_id, armor, optional base, optional force. force=true bypasses
		// the client craft-space gate (issue #121: models a stale replica whose gate
		// passed), so the host validator is the one under test.
		std::string armor = req.get("armor", "").asString();
		int soldierId = req.get("soldier_id", -1).asInt();
		std::string baseName = req.get("base", "").asString();
		bool force = req.get("force", false).asBool();
		Base* target = nullptr;
		if (_game->getSavedGame())
			for (auto* b : *_game->getSavedGame()->getBases())
				if (baseName.empty() ? (b->_isForeignBase == false && b->_coopIcon == false)
				                     : b->getName() == baseName)
				{ target = b; break; }
		size_t sidx = target ? target->getSoldiers()->size() : 0;
		if (target)
			for (size_t i = 0; i < target->getSoldiers()->size(); ++i)
				if (soldierId < 0 || target->getSoldiers()->at(i)->getId() == soldierId)
				{ sidx = i; break; }
		if (!target)
			resp["error"] = "base not found";
		else if (sidx >= target->getSoldiers()->size())
			resp["error"] = "soldier not found";
		else
		{
			SoldierArmorState* sas = new SoldierArmorState(target, sidx, SA_GEOSCAPE);
			std::string blockedBy;
			bool found = sas->harnessSetArmor(armor, force, blockedBy);
			delete sas;
			if (!found)
			{
				resp["moved"] = false;
				resp["ok"] = false;
				resp["error"] = "armor not on soldier list: " + armor;
			}
			else if (!blockedBy.empty())
			{
				resp["moved"] = false;
				resp["ok"] = false;
				resp["gate"] = blockedBy;
			}
			else
			{
				resp["moved"] = true;
				resp["ok"] = true;
			}
		}
	}
	else if (cmd == "craft_deequip_armor")
	{
		// Repro/driver: de-equip ALL base soldiers to their default
		// armor through the REAL CraftArmorState path (btnDeequipAllArmorClick),
		// which returns each replaced armor's store item to the shared base stores.
		// In SHARED (after the fix) this routes one soldier_armor shared_cmd per
		// soldier; before it, it mutates THIS machine's base stores locally.
		// Params: optional base (any craft on the base is used as the screen anchor).
		std::string baseName = req.get("base", "").asString();
		Base* target = nullptr;
		if (_game->getSavedGame())
			for (auto* b : *_game->getSavedGame()->getBases())
				if (baseName.empty() ? (b->_isForeignBase == false && b->_coopIcon == false)
				                     : b->getName() == baseName)
				{ target = b; break; }
		if (!target)
			resp["error"] = "base not found";
		else if (target->getCrafts()->empty())
			resp["error"] = "base has no craft";
		else
		{
			CraftArmorState* cas = new CraftArmorState(target, 0);
			cas->harnessDeequipAll();
			delete cas;
			resp["ok"] = true;
		}
	}
	else if (cmd == "seed_soldier_armor")
	{
		// Test scaffolding (NOT a drift source): set soldier
		// <soldier_id>'s armor DIRECTLY on THIS machine, no store change, no route.
		// Deterministic - call on host AND client identically to seed an equal
		// shared world (a soldier wearing a store-item armor) before a de-equip
		// drift test. Mirrors give_items' seed-on-both idiom.
		std::string armor = req.get("armor", "").asString();
		int soldierId = req.get("soldier_id", -1).asInt();
		Armor* rule = _game->getMod()->getArmor(armor, false);
		Soldier* found = nullptr;
		if (_game->getSavedGame())
			for (auto* b : *_game->getSavedGame()->getBases())
				for (auto* s : *b->getSoldiers())
					if (s->getId() == soldierId) { found = s; break; }
		if (!rule)
			resp["error"] = "unknown armor: " + armor;
		else if (!found)
			resp["error"] = "soldier not found";
		else
		{
			found->setArmor(rule, true);
			resp["armor"] = found->getArmor()->getType();
			resp["ok"] = true;
		}
	}
	else if (cmd == "assign_crew")
	{
		// Scaffolding: directly seat soldier <soldier_id> on craft
		// <craft_id> on THIS machine (Soldier::setCraft), no SHARED route - call on BOTH
		// machines identically (the spawn_craft idiom) to seat a pilot lock-step for the
		// dogfight-XP test. Keeps the shared world equal (same soldier on the same craft id).
		SavedGame* sg = _game->getSavedGame();
		int sid = req.get("soldier_id", -1).asInt();
		int cid = req.get("craft_id", -1).asInt();
		std::string ctype = req.get("craft_type", "").asString();
		Craft* craft = nullptr;
		Base* base = nullptr;
		if (sg)
			for (auto* b : *sg->getBases())
			{
				for (auto* c : *b->getCrafts())
					if (!c->coop && c->getId() == cid
						&& (ctype.empty() || c->getRules()->getType() == ctype))
					{ craft = c; base = b; break; }
				if (craft) break;
			}
		Soldier* sol = nullptr;
		if (base)
			for (auto* s : *base->getSoldiers())
				if (s->getId() == sid) { sol = s; break; }
		if (!craft) resp["error"] = "craft not found";
		else if (!sol) resp["error"] = "soldier not on craft base";
		else { sol->setCraft(craft); resp["craftId"] = sol->getCraft()->getId(); resp["ok"] = true; }
	}
	else if (cmd == "award_dogfight_xp")
	{
		// HOST: emulate the host awarding dogfight XP to a live fight's
		// crew. The vanilla harness ruleset defines no craft pilots and no dogfight-
		// Experience, so the real award RNG path yields zero; this applies the SAME
		// authoritative mutation host-side (DogfightState::harnessAwardPilotXp), then the
		// test force_resyncs and asserts the XP rode the roster stream onto the host
		// Soldier. HOST-only: a replica must never award (update() early-returns). Params:
		// craft_id, ufo_id (optional; default first fight), firing/reactions/bravery deltas.
		if (!connectionTCP::getServerOwner())
			resp["error"] = "award_dogfight_xp is host-only (replicas never award XP)";
		else
		{
			GeoscapeState* geo = findState<GeoscapeState>(_game);
			int cid = req.get("craft_id", -1).asInt();
			int uid = req.get("ufo_id", -1).asInt();
			int fd = req.get("firing", 1).asInt();
			int rd = req.get("reactions", 0).asInt();
			int bd = req.get("bravery", 0).asInt();
			DogfightState* df = resolveDogfight(geo, cid, uid);
			if (!geo) resp["error"] = "no geoscape";
			else if (!df) resp["error"] = "no matching dogfight";
			else
			{
				std::vector<int> ids = df->harnessAwardPilotXp(fd, rd, bd);
				Json::Value arr(Json::arrayValue);
				for (int id : ids) arr.append(id);
				resp["pilots"] = arr;
				resp["ok"] = true;
			}
		}
	}
	else if (cmd == "resync_state")
	{
		// coop: the automatic desync repair's probe record (read only).
		resp["resync"] = coopResyncRecord();
		resp["ok"] = true;
	}
	else if (cmd == "resync_hold")
	{
		// coop (TEST-ONLY, HOST): {on: true|false} arms / disarms the repair hold; without `on` it only
		// reports. Armed, a desync report is logged and not repaired. Response {ok, armed}.
		if (req.isMember("on"))
			coopResyncHoldArm(req.get("on", false).asBool());
		resp["armed"] = coopResyncRecord().get("holdArmed", false).asBool();
		resp["ok"] = true;
	}
	else if (cmd == "resync_ready_mismatch")
	{
		// coop (TEST-ONLY, HOST): one-shot - the next automatic repair offer expects a wrong copy hash. {ok, armed}.
		coopTestResyncReadyMismatchArm();
		resp["armed"] = true;
		resp["ok"] = true;
	}
	else if (cmd == "battle_ev_drop_next")
	{
		// coop (TEST-ONLY, the second player): {count: n} - the next n battle events that arrive are lost.
		coopTestDropNextBattleEvsArm(req.get("count", 1).asInt());
		resp["ok"] = true;
	}
	else if (cmd == "stall_main")
	{
		// coop (TEST-ONLY): {ms: n} - this game stops for n ms, its network thread does not.
		coopTestStallMainArm(req.get("ms", 0).asInt());
		resp["ok"] = true;
	}
	else
	{
		return false;
	}
	return true;
}

/**
 * Test hooks, second sub-dispatcher. execute()'s command chain hit
 * MSVC's C1061 nested-block limit again after the upstream rebase stacked more
 * commands onto it, so the back half of the chain lives here. Returns true if
 * @a cmd was one of ours (and @a resp was filled).
 */
bool TestServer::executeShared11(const std::string& cmd, const Json::Value& req, Json::Value& resp)
{
	connectionTCP* coop = _game->getCoopMod();

	if (cmd == "build_new_base")
	{
		// Drive the FULL subsequent-base flow end-to-end through the
		// real states: BuildNewBaseState (globe pick at <lon>,<lat>) ->
		// ConfirmNewBaseState (cost gate; SHARED debits nothing locally) ->
		// BaseNameState (<name>) -> PlaceLiftState (lift at <liftX>,<liftY>).
		// In SHARED the lift click submits ONE base_new shared_cmd; the base
		// materializes on both machines via shared_apply. Response carries the
		// region base <cost> so the test can assert the exact single debit.
		double lon = req.get("lon", 0.0).asDouble();
		double lat = req.get("lat", 0.0).asDouble();
		std::string name = req.get("name", "Shared Base").asString();
		int liftX = req.get("liftX", 2).asInt();
		int liftY = req.get("liftY", 2).asInt();
		GeoscapeState* gs = findState<GeoscapeState>(_game);
		if (!gs || !_game->getSavedGame())
			resp["error"] = "no geoscape";
		else
		{
			Base* b = new Base(_game->getMod());
			BuildNewBaseState* build = new BuildNewBaseState(b, gs->getGlobe(), false);
			_game->pushState(build);
			if (!build->placeAt(lon, lat))
			{
				resp["error"] = "coordinates not on land";
				_game->popState();
				delete b;
			}
			else
			{
				ConfirmNewBaseState* conf = findState<ConfirmNewBaseState>(_game);
				if (!conf)
					resp["error"] = "no ConfirmNewBaseState";
				else
				{
					resp["cost"] = conf->harnessCost();
					resp["affordable"] = conf->harnessConfirm();
					conf->btnOkClick(nullptr); // SHARED: no debit, pushes BaseNameState
					BaseNameState* nameState = findState<BaseNameState>(_game);
					if (!nameState)
						resp["error"] = "no BaseNameState (not enough money?)";
					else
					{
						nameState->setNameAndConfirm(name); // pops name+confirm+build, pushes PlaceLiftState
						PlaceLiftState* lift = findState<PlaceLiftState>(_game);
						if (!lift)
							resp["error"] = "no PlaceLiftState";
						else
						{
							bool ok = lift->harnessPlaceLift(liftX, liftY); // SHARED: base_new + pop
							resp["ok"] = ok;
							if (!ok) resp["error"] = "no access lift available";
						}
					}
				}
			}
		}
	}
	else if (cmd == "finish_new_base")
	{
		// A new base whose player is at its name or at its lift already: gives it the name <name> and the lift at <liftX>,<liftY>.
		if (BaseNameState* nameState = findState<BaseNameState>(_game))
			nameState->setNameAndConfirm(req.get("name", "New Base").asString());
		PlaceLiftState* lift = findState<PlaceLiftState>(_game);
		if (!lift)
			resp["error"] = "no PlaceLiftState";
		else if (lift->harnessPlaceLift(req.get("liftX", 2).asInt(), req.get("liftY", 2).asInt()))
			resp["ok"] = true;
		else
			resp["error"] = "no access lift available";
	}
	else if (cmd == "shared_cmd")
	{
		// Submit an arbitrary shared_cmd through the protocol (used to
		// exercise the unknown-command path). <jcmd> = command string,
		// <baseId> = base index, <payload> = optional JSON object.
		std::string jcmd = req.get("jcmd", "").asString();
		int baseId = req.get("baseId", 0).asInt();
		Json::Value payload = req.get("payload", Json::Value(Json::objectValue));
		SharedEcon::submitLocalCmd(_game, jcmd, baseId, payload);
		resp["ok"] = true;
	}
	else if (cmd == "shared_stats")
	{
		// Read this machine's SharedEcon protocol counters + the most
		// recent shared_fail reason surfaced here.
		SharedEcon::Stats st = SharedEcon::stats();
		resp["cmd"] = Json::Value::UInt64(st.cmd);
		resp["okCount"] = Json::Value::UInt64(st.ok);
		resp["failCount"] = Json::Value::UInt64(st.fail);
		resp["applyCount"] = Json::Value::UInt64(st.apply);
		resp["unknownCount"] = Json::Value::UInt64(st.unknown);
		resp["lastFail"] = SharedEcon::lastFailReason();
		resp["lastOrder"] = SharedEcon::lastOrderNumber(); // this machine's own count of orders
		resp["applyQueued"] = SharedEcon::applyQueueDepth(); // the replica's queued shared_apply count
		resp["applyHold"] = SharedEcon::applyHoldOn(); // the replica's apply hold
		resp["heldArticles"] = SharedEcon::heldArticleCount(); // the host's Ufopaedia pages that wait for the other players
		resp["ok"] = true;
	}
	else if (cmd == "shared_reset_stats")
	{
		SharedEcon::resetStats();
		resp["ok"] = true;
	}
	else if (cmd == "set_funds")
	{
		// Test helper: force this world's funds (host-authoritative in
		// SHARED). Used to set up the insufficient-funds rejection path cleanly
		// without also tripping storage/space limits.
		if (!_game->getSavedGame())
			resp["error"] = "no saved game";
		else
		{
			// Optional "player": set that Separate player's wallet (call on both
			// machines to keep the replica equal) instead of this seat's.
			SeparateFundsScope wallet(_game->getSavedGame(), req.get("player", "").asString());
			int64_t value = req.get("value", 0).asInt64();
			_game->getSavedGame()->setFunds(value);
			resp["funds"] = Json::Value::Int64(_game->getSavedGame()->getFunds());
			resp["ok"] = true;
		}
	}
	else if (cmd == "add_research_score")
	{
		// Test helper: add score to the current month (host), so a month
		// end has a known positive rating and a performance bonus.
		SavedGame* sg = _game->getSavedGame();
		if (!sg)
			resp["error"] = "no saved game";
		else
		{
			sg->addResearchScore(req.get("points", 0).asInt());
			resp["ok"] = true;
		}
	}
	else if (cmd == "spawn_event")
	{
		// Test helper: queue a geoscape event for an owner (Separate) the
		// way scripts do (SavedGame::spawnEvent), with a 60-minute countdown.
		SavedGame* sg = _game->getSavedGame();
		const RuleEvent* rule = _game->getMod()->getEvent(req.get("name", "").asString(), false);
		if (!sg || !rule)
			resp["error"] = "no world / unknown event";
		else
		{
			bool spawned = sg->spawnEvent(rule, req.get("owner", "").asString());
			if (spawned && !sg->getGeoscapeEvents().empty())
				sg->getGeoscapeEvents().back()->setSpawnCountdown(60);
			resp["spawned"] = spawned;
			resp["ok"] = spawned;
		}
	}
	else if (cmd == "start_research")
	{
		// Test helper: force-start a research project at the first real
		// base on THIS machine (vanilla has no naturally-available research at
		// game start). Low cost -> finishes in ~1 game day. In SHARED the host
		// ticks it to completion and broadcasts research_done; a replica that
		// also started it here gets its project removed + scientists freed on
		// apply, matching the host.
		SavedGame* sg = _game->getSavedGame();
		if (!sg || sg->getBases()->empty())
			resp["error"] = "no base";
		else
		{
			// <base> optional: a named base (the host simulates every Separate base).
			const std::string baseName = req.get("base", "").asString();
			Base* base = nullptr;
			for (auto* b : *sg->getBases())
				if (baseName.empty() ? (!b->_isForeignBase && !b->_coopIcon) : b->getName() == baseName)
				{ base = b; break; }
			if (!base) base = sg->getBases()->front();
			std::string topic = req.get("topic", "").asString();
			int cost = req.get("cost", 1).asInt();
			int want = req.get("scientists", 1).asInt();
			RuleResearch* rule = nullptr;
			if (!topic.empty())
				rule = _game->getMod()->getResearch(topic, false);
			else
			{
				for (const auto& name : _game->getMod()->getResearchList())
				{
					RuleResearch* r = _game->getMod()->getResearch(name, false);
					if (!r || sg->isResearched(r, false)) continue;
					if (sg->isResearchRuleStatusDisabled(name)) continue;
					bool inProg = false;
					for (auto* p : base->getResearch())
						if (p->getRules() == r) { inProg = true; break; }
					if (!inProg) { rule = r; break; }
				}
			}
			if (!rule)
				resp["error"] = "no research rule";
			else
			{
				int assign = want;
				if (assign > base->getScientists()) assign = base->getScientists();
				if (assign < 1) assign = 1;
				ResearchProject* proj = new ResearchProject(rule, cost);
				proj->setAssigned(assign);
				base->addResearch(proj);
				if (base->getScientists() >= assign)
					base->setScientists(base->getScientists() - assign);
				resp["topic"] = rule->getName();
				resp["assigned"] = assign;
				resp["freeScientists"] = base->getScientists();
				resp["ok"] = true;
			}
		}
	}
	else if (cmd == "is_researched")
	{
		// Test helper: has a research topic been discovered on THIS world?
		SavedGame* sg = _game->getSavedGame();
		RuleResearch* rule = _game->getMod()->getResearch(req.get("topic", "").asString(), false);
		resp["researched"] = (sg && rule) ? sg->isResearched(rule, false) : false;
		resp["ok"] = true;
	}
	else if (cmd == "geo_events")
	{
		// Pending geoscape events on THIS world (spawned by event scripts or
		// research, waiting for their countdown): name, minutes left, fired yet,
		// the Separate player it belongs to ("" = everyone) and, for an ownerless
		// event from shared research, the player who gets its rewards.
		SavedGame* sg = _game->getSavedGame();
		Json::Value list(Json::arrayValue);
		if (sg)
			for (auto* ge : sg->getGeoscapeEvents())
			{
				Json::Value je;
				je["name"] = ge->getRules().getName();
				je["countdown"] = static_cast<Json::UInt64>(ge->getSpawnCountdown());
				je["over"] = ge->isOver();
				je["owner"] = ge->getOwnerPlayerName();
				je["reward"] = ge->getRewardPlayerName();
				list.append(je);
			}
		resp["events"] = list;
		resp["ok"] = sg != nullptr;
	}
	else if (cmd == "custom_counters")
	{
		// Custom counters on THIS world (research increaseCounter / decreaseCounter,
		// deployment counters): the named entries of SavedGame's id map, or every
		// entry when <names> is absent. A missing counter reads as absent.
		SavedGame* sg = _game->getSavedGame();
		Json::Value counters(Json::objectValue);
		if (sg)
		{
			const auto& ids = sg->getAllIds();
			const Json::Value& names = req["names"];
			if (names.isArray())
			{
				for (const auto& n : names)
				{
					auto it = ids.find(n.asString());
					if (it != ids.end()) counters[it->first] = it->second;
				}
			}
			else
			{
				for (const auto& entry : ids) counters[entry.first] = entry.second;
			}
		}
		resp["counters"] = counters;
		resp["ok"] = sg != nullptr;
	}
	else if (cmd == "set_custom_counter")
	{
		// Drift helper: set (value > 0) or erase (value <= 0) one custom counter on
		// THIS world only.
		SavedGame* sg = _game->getSavedGame();
		const std::string name = req.get("name", "").asString();
		if (!sg || name.empty())
			resp["error"] = "no world / no counter name";
		else
		{
			std::map<std::string, int> ids = sg->getAllIds();
			const int value = req.get("value", 0).asInt();
			if (value > 0) ids[name] = value;
			else ids.erase(name);
			sg->setAllIds(ids);
			resp["ok"] = true;
		}
	}
	else if (cmd == "set_event_countdown")
	{
		// Shorten a pending event's countdown on THIS world (a multiple of 30 > 0),
		// so a test can fire it soon without simulating weeks.
		SavedGame* sg = _game->getSavedGame();
		std::string name = req.get("name", "").asString();
		int minutes = req.get("minutes", 60).asInt();
		bool found = false;
		if (sg && minutes > 0 && minutes % 30 == 0)
			for (auto* ge : sg->getGeoscapeEvents())
				if (!ge->isOver() && ge->getRules().getName() == name)
				{
					ge->setSpawnCountdown(minutes);
					found = true;
				}
		resp["found"] = found;
		resp["ok"] = found;
		if (!found) resp["error"] = "no pending event " + name + " (or minutes not a multiple of 30)";
	}
	else if (cmd == "available_research")
	{
		// Test helper: topics res_start would accept at the base right now
		// (SavedGame::getAvailableResearchProjects). Lets a test pick a real topic.
		SavedGame* sg = _game->getSavedGame();
		std::string baseName = req.get("base", "").asString();
		Base* target = nullptr;
		if (sg)
			for (auto* base : *sg->getBases())
				if (baseName.empty() ? (base->_isForeignBase == false && base->_coopIcon == false)
				                     : base->getName() == baseName)
				{ target = base; break; }
		if (!target)
			resp["error"] = "base not found";
		else
		{
			std::vector<RuleResearch*> avail;
			const bool considerDebug = req.get("considerDebugMode", false).asBool();
			sg->getAvailableResearchProjects(avail, _game->getMod(), target, considerDebug);
			Json::Value topics(Json::arrayValue);
			for (auto* r : avail) topics.append(r->getName());
			resp["topics"] = topics;
			resp["debugMode"] = sg->getDebugMode();
			resp["ok"] = true;
		}
	}
	else if (cmd == "discover_research")
	{
		// Test helper: mark <topic> discovered on THIS machine (call on
		// host AND client to keep the shared world equal). Unlocks manufactures /
		// research gated on it so a man_start test has an available production.
		// Deterministic; touches no funds.
		SavedGame* sg = _game->getSavedGame();
		RuleResearch* rule = _game->getMod()->getResearch(req.get("topic", "").asString(), false);
		Base* base = nullptr;
		if (sg)
			for (auto* b : *sg->getBases())
				if (!b->_isForeignBase && !b->_coopIcon) { base = b; break; }
		if (!sg || !rule)
			resp["error"] = "no world / unknown research";
		else
		{
			sg->addFinishedResearch(rule, _game->getMod(), base);
			resp["researched"] = sg->isResearched(rule, false);
			resp["ok"] = true;
		}
	}
	else if (cmd == "set_research_cost")
	{
		// Test helper: override a running project's _cost on THIS machine
		// (call on the HOST to force a fast completion). Host-authoritative
		// completion then broadcasts research_done regardless of replica cost.
		SavedGame* sg = _game->getSavedGame();
		std::string topic = req.get("topic", "").asString();
		int cost = req.get("cost", 1).asInt();
		std::string baseName = req.get("base", "").asString();
		Base* target = nullptr;
		if (sg)
			for (auto* base : *sg->getBases())
				if (baseName.empty() ? (base->_isForeignBase == false && base->_coopIcon == false)
				                     : base->getName() == baseName)
				{ target = base; break; }
		bool found = false;
		if (target)
			for (auto* p : target->getResearch())
				if (p->getRules()->getName() == topic) { p->setCost(cost); found = true; break; }
		resp["found"] = found;
		resp["ok"] = found;
		if (!found) resp["error"] = "research not running: " + topic;
	}
	else if (cmd == "set_production_progress")
	{
		// Test helper: set a running production's _timeSpent on THIS
		// machine (call on the HOST to drive a deterministic completion on the
		// next hourly step - host-authoritative prod_done then delivers items to
		// both). Avoids the coarse speed-5 overshoot completing early.
		SavedGame* sg = _game->getSavedGame();
		std::string item = req.get("item", "").asString();
		int spent = req.get("timeSpent", 0).asInt();
		// Test hook: optionally set the production's assigned engineers too, so a
		// single hourly step can be driven to overshoot _amount*manufactureTime (the
		// prod_done over-materialization repro). Set directly on the Production (NOT via
		// the base pool); removeProduction returns it on completion, so call this on BOTH
		// machines with the SAME value to keep the free-engineer pools in lock-step.
		int engineers = req.get("engineers", -1).asInt();
		std::string baseName = req.get("base", "").asString();
		Base* target = nullptr;
		if (sg)
			for (auto* base : *sg->getBases())
				if (baseName.empty() ? (base->_isForeignBase == false && base->_coopIcon == false)
				                     : base->getName() == baseName)
				{ target = base; break; }
		bool found = false;
		if (target)
			for (auto* p : target->getProductions())
				if (p->getRules()->getName() == item) { p->setTimeSpent(spent); if (engineers >= 0) p->setAssignedEngineers(engineers); found = true; break; }
		resp["found"] = found;
		resp["ok"] = found;
		if (!found) resp["error"] = "production not running: " + item;
	}
	else if (cmd == "research_start")
	{
		// Drive the REAL ResearchInfoState "start project" OK path. In
		// SHARED this emits res_start (+ res_alloc when scientists>0); nothing is
		// applied until the shared_apply round-trip. Proves the UI submit path.
		std::string topic = req.get("topic", "").asString();
		int scientists = req.get("scientists", 0).asInt();
		std::string baseName = req.get("base", "").asString();
		Base* target = nullptr;
		if (_game->getSavedGame())
			for (auto* base : *_game->getSavedGame()->getBases())
				if (baseName.empty() ? (base->_isForeignBase == false && base->_coopIcon == false)
				                     : base->getName() == baseName)
				{ target = base; break; }
		RuleResearch* rule = _game->getMod()->getResearch(topic, false);
		if (!target)
			resp["error"] = "base not found";
		else if (!rule)
			resp["error"] = "unknown research: " + topic;
		else
		{
			ResearchInfoState* st = new ResearchInfoState(target, rule);
			_game->pushState(st);
			bool ok = st->harnessStart(scientists); // btnOkClick -> popState
			resp["sent"] = ok;
			resp["ok"] = ok;
		}
	}
	else if (cmd == "manufacture_start")
	{
		// Drive the REAL ManufactureInfoState "start production" OK path
		// (SHARED -> man_start). A parent ManufactureState is pushed first because
		// ManufactureInfoState::exitState pops TWO states for a new production.
		std::string item = req.get("item", "").asString();
		int engineers = req.get("engineers", 0).asInt();
		int qty = req.get("qty", 1).asInt();
		std::string baseName = req.get("base", "").asString();
		Base* target = nullptr;
		if (_game->getSavedGame())
			for (auto* base : *_game->getSavedGame()->getBases())
				if (baseName.empty() ? (base->_isForeignBase == false && base->_coopIcon == false)
				                     : base->getName() == baseName)
				{ target = base; break; }
		RuleManufacture* rule = _game->getMod()->getManufacture(item, false);
		if (!target)
			resp["error"] = "base not found";
		else if (!rule)
			resp["error"] = "unknown manufacture: " + item;
		else
		{
			_game->pushState(new ManufactureState(target)); // absorbs the 2nd pop
			ManufactureInfoState* st = new ManufactureInfoState(target, rule);
			_game->pushState(st);
			bool ok = st->harnessStart(engineers, qty); // btnOkClick -> exitState
			resp["sent"] = ok;
			resp["ok"] = ok;
		}
	}
	else if (cmd == "set_facility_build_time")
	{
		// Test helper: set a base facility's buildTime on THIS machine.
		// A SHARED replica's time1Day must NOT decrement it; only fac_done (host
		// completion broadcast) may drive it to 0.
		SavedGame* sg = _game->getSavedGame();
		int baseId = req.get("baseId", 0).asInt();
		int index = req.get("index", -1).asInt();
		int t = req.get("time", 10).asInt();
		if (!sg || baseId < 0 || baseId >= (int)sg->getBases()->size())
			resp["error"] = "bad base";
		else
		{
			Base* base = (*sg->getBases())[baseId];
			auto* facs = base->getFacilities();
			BaseFacility* fac = nullptr;
			if (index >= 0 && index < (int)facs->size()) fac = (*facs)[index];
			else if (!facs->empty()) fac = facs->front();
			if (!fac)
				resp["error"] = "no facility";
			else
			{
				fac->setBuildTime(t);
				resp["x"] = fac->getX();
				resp["y"] = fac->getY();
				resp["type"] = fac->getRules()->getType();
				resp["buildTime"] = fac->getBuildTime();
				resp["ok"] = true;
			}
		}
	}
	else if (cmd == "set_geo_day")
	{
		// Test helper: jump the host clock to near month-end so a short
		// advance rolls the month (exercising the monthly settlement sync)
		// without simulating 30 in-game days. Host-authoritative; the client's
		// clock follows via the time packet.
		SavedGame* sg = _game->getSavedGame();
		if (!sg)
			resp["error"] = "no save";
		else
		{
			GameTime* t = sg->getTime();
			int day = req.get("day", 28).asInt();
			int hour = req.get("hour", t->getHour()).asInt();
			GameTime nt(t->getWeekday(), day, t->getMonth(), t->getYear(),
			            hour, t->getMinute(), t->getSecond());
			sg->setTime(nt);
			resp["day"] = sg->getTime()->getDay();
			resp["month"] = sg->getTime()->getMonth();
			resp["ok"] = true;
		}
	}
	else if (cmd == "set_ending")
	{
		// issue #79 test helper: arm the campaign ending (0 none, 1 win, 2 lose)
		// on the live save. The geoscape's own time5Seconds check then takes over
		// on the next tick and runs the SHIPPED defeat path (lose cutscene ->
		// broadcast to the replica -> StatisticsState); the alternative - actually
		// destroying every base - would change the world under the very
		// disconnect behaviour being tested.
		SavedGame* sg = _game->getSavedGame();
		if (!sg)
			resp["error"] = "no save";
		else
		{
			sg->setEnding(static_cast<GameEnding>(req.get("ending", 2).asInt()));
			resp["ending"] = static_cast<int>(sg->getEnding());
			resp["ok"] = true;
		}
	}
	else if (cmd == "ending_state")
	{
		// issue #79: the ending on this machine + whether the end-of-game
		// statistics screen is up, so a test can tell "campaign over" from
		// "still playing" without guessing from the state-stack dump.
		SavedGame* sg = _game->getSavedGame();
		resp["hasSave"] = (sg != nullptr);
		resp["ending"] = sg ? static_cast<int>(sg->getEnding()) : 0;
		resp["campaignEnded"] = connectionTCP::campaignEnded();
		resp["statistics"] = (findState<StatisticsState>(_game) != nullptr);
		resp["mainMenu"] = (findState<MainMenuState>(_game) != nullptr);
		resp["endingFaction"] = _game->getCoopMod()->getEndingFactionDisplayName();
		resp["endingCutscene"] = _game->getCoopMod()->getEndingCutsceneId();
		resp["ok"] = true;
	}
	else if (cmd == "statistics_ok")
	{
		// issue #79: press OK on the end-of-game statistics screen - the click
		// that takes a finished campaign to the main menu (and, for a client,
		// silently drops the co-op session on the way out).
		StatisticsState* st = findState<StatisticsState>(_game);
		if (!st)
			resp["error"] = "no StatisticsState";
		else
		{
			st->btnOkClick(nullptr);
			resp["ok"] = true;
		}
	}
	else if (cmd == "fly_craft")
	{
		// Test helper: launch the first ready craft at the first real
		// base toward a distant waypoint, so the host moves it and the SHARED
		// position snapshot carries the motion to the (frozen) replica.
		const std::string requestedBase = req.get("base", "").asString();
		SavedGame* sg = _game->getSavedGame();
		Base* base = nullptr; Craft* craft = nullptr;
		if (sg)
			for (auto* b : *sg->getBases())
				if ((requestedBase.empty()
						? (!b->_isForeignBase && !b->_coopIcon)
						: b->getName() == requestedBase)
					&& !b->getCrafts()->empty())
				{ base = b; craft = b->getCrafts()->front(); break; }
		if (!craft)
			resp["error"] = "no craft";
		else
		{
			Waypoint* w = new Waypoint();
			// lon/lat are radians; a large longitude offset (wraps, no pole
			// clamp) keeps the craft en route for the whole observation window.
			w->setLongitude(base->getLongitude() + 0.5);
			w->setLatitude(base->getLatitude() + 0.1);
			w->setId(sg->getId("STR_WAY_POINT"));
			sg->getWaypoints()->push_back(w);
			craft->setDestination(w);
			craft->setStatus("STR_OUT");
			resp["craftId"] = craft->getId();
			resp["waypointId"] = w->getId();
			resp["baseLon"] = base->getLongitude();
			resp["baseLat"] = base->getLatitude();
			resp["ok"] = true;
		}
	}
	else if (cmd == "give_layout")
	{
		// Test helper: give every soldier at a base an equipment-layout entry
		// for <item> (optionally capped at <count> soldiers). Reproduces the
		// state a player creates by equipping soldiers - the layout reserves
		// the item, but (as in the real game) base storage is NOT decremented,
		// so the item is double-counted until a battle actually consumes it.
		std::string layoutBase = req.get("base", "").asString();
		bool wantCoop = req.get("coop", false).asBool();
		std::string itemName = req.get("item", "").asString();
		int count = req.get("count", -1).asInt();
		std::string slotName = req.get("slot", "belt").asString();  // belt|right|left|backpack
		std::string onlyName = req.get("name", "").asString();      // limit to soldiers matching this
		int qty = req.get("qty", 1).asInt();                        // entries per soldier
		Base* target = nullptr;
		if (_game->getSavedGame())
		{
			for (auto* base : *_game->getSavedGame()->getBases())
			{
				bool match;
				if (wantCoop) match = base->_isForeignBase;
				else if (!layoutBase.empty()) match = (base->getName() == layoutBase);
				else match = (base->_isForeignBase == false && base->_coopIcon == false);
				if (match) { target = base; break; }
			}
		}
		const RuleItem* rule = itemName.empty() ? nullptr : _game->getMod()->getItem(itemName, false);
		if (!target)
			resp["error"] = "base not found";
		else if (!rule)
			resp["error"] = "unknown item: " + itemName;
		else
		{
			auto* slot = _game->getMod()->getInventoryBelt();
			if (slotName == "right") slot = _game->getMod()->getInventoryRightHand();
			else if (slotName == "left") slot = _game->getMod()->getInventoryLeftHand();
			else if (slotName == "backpack" || slotName == "back") slot = _game->getMod()->getInventoryBackpack();
			int dummyId = 0;
			int given = 0, entries = 0;
			for (auto* s : *target->getSoldiers())
			{
				if (!onlyName.empty() && s->getName().find(onlyName) == std::string::npos) continue;
				if (count >= 0 && given >= count) break;
				// <qty> entries per soldier, each in the first free cell of the slot
				// (a hand slot has exactly one cell, so qty>1 there is a no-op past
				// the first). Occupancy is read off the layout already written, so
				// repeated give_layout calls stack instead of overlapping.
				std::vector<RuleSlot> cells;
				if (slot->getSlots()->empty()) cells.push_back(RuleSlot{0, 0}); // a hand
				else cells = *slot->getSlots();
				for (int n = 0; n < qty; ++n)
				{
					int px = -1, py = -1;
					for (const auto& cell : cells)
					{
						if (px >= 0) break;
						int x = cell.x, y = cell.y;
						if (!slot->fitItemInSlot(rule, x, y)) continue;
						bool clash = false;
						for (auto* eli : *s->getEquipmentLayout())
						{
							if (eli->getSlot() != slot) continue;
							const RuleItem* o = eli->getItemType();
							if (!o) continue;
							if (x + rule->getInventoryWidth() <= eli->getSlotX()
								|| eli->getSlotX() + o->getInventoryWidth() <= x
								|| y + rule->getInventoryHeight() <= eli->getSlotY()
								|| eli->getSlotY() + o->getInventoryHeight() <= y) continue;
							clash = true; break;
						}
						if (!clash) { px = x; py = y; }
					}
					if (px < 0) break; // slot full
					BattleItem tmp(rule, &dummyId);
					tmp.setSlot(slot);
					tmp.setSlotX(px);
					tmp.setSlotY(py);
					s->getEquipmentLayout()->push_back(new EquipmentLayoutItem(&tmp));
					entries++;
				}
				given++;
			}
			resp["given"] = given;
			resp["entries"] = entries;
			resp["ok"] = true;
		}
	}
	else if (cmd == "transfer_to_coop_base")
	{
		// Vanilla base->base transfer of one soldier to a co-op base (no
		// ownership change), driven through the real TransferItemsState /
		// completeTransfer path. This is the "transfer" (distinct from the
		// "gift" ownership change).
		std::string name = req.get("name", "").asString();
		std::string toBaseName = req.get("toBase", "").asString();
		Base* baseFrom = nullptr;
		Soldier* soldier = nullptr;
		Base* baseTo = nullptr;
		if (_game->getSavedGame())
		{
			for (auto* base : *_game->getSavedGame()->getBases())
			{
				if (base->_isForeignBase == false && base->_coopIcon == false)
				{
					for (auto* s : *base->getSoldiers())
					{
						if (s->getName().find(name) != std::string::npos) { soldier = s; baseFrom = base; break; }
					}
				}
				if (soldier) break;
			}
			for (auto* base : *_game->getSavedGame()->getBases())
			{
				if (base->_isForeignBase && (toBaseName.empty() || base->getName() == toBaseName)) { baseTo = base; break; }
			}
			if (!baseTo)
			{
				for (auto* base : *_game->getSavedGame()->getBases())
				{
					if (base->_coopIcon && (toBaseName.empty() || base->getName() == toBaseName)) { baseTo = base; break; }
				}
			}
			// SHARED has no mirror bases - every base in the one shared world is a
			// real base, so fall back to a plain name match.
			if (!baseTo && !toBaseName.empty())
			{
				for (auto* base : *_game->getSavedGame()->getBases())
					if (base->getName() == toBaseName && base != baseFrom) { baseTo = base; break; }
			}
		}
		if (!soldier)
			resp["error"] = "soldier not found in own base: " + name;
		else if (!baseTo)
			resp["error"] = "coop dest base not found: " + toBaseName;
		else
		{
			resp["toBase"] = baseTo->getName();
			resp["toBaseCoopBase"] = baseTo->_isForeignBase;
			resp["toBaseCoopIcon"] = baseTo->_coopIcon;
			TransferItemsState* st = new TransferItemsState(baseFrom, baseTo, nullptr);
			bool ok = st->transferSoldierNow(soldier);
			delete st;
			resp["transferred"] = ok;
			resp["ok"] = ok;
			if (!ok) resp["error"] = "soldier not a transferable row";
		}
	}
	else if (cmd == "set_coop_base")
	{
		// Test helper: force a soldier's coopBase field. A value != -1 makes
		// the own-base SoldiersState treat it as a foreign/guest soldier and
		// strip it from the editable roster (reproducing the own-base variant
		// of issue #33 without a cross-machine transfer).
		std::string name = req.get("name", "").asString();
		int value = req.get("value", -1).asInt();
		Soldier* found = nullptr;
		if (_game->getSavedGame())
		{
			for (auto* base : *_game->getSavedGame()->getBases())
			{
				for (auto* s : *base->getSoldiers())
				{
					if (s->getName().find(name) != std::string::npos) { found = s; break; }
				}
				if (found) break;
			}
		}
		if (!found)
			resp["error"] = "soldier not found: " + name;
		else
		{
			found->setCoopBase(value);
			resp["ok"] = true;
		}
	}
	else if (cmd == "visit_coop_base")
	{
		std::string baseName = req.get("base", "").asString();
		Base* target = nullptr;
		if (_game->getSavedGame())
		{
			for (auto* base : *_game->getSavedGame()->getBases())
			{
				if (base->_isForeignBase == true || base->_coopIcon == true)
				{
					if (baseName.empty() || base->getName() == baseName)
					{
						target = base;
						break;
					}
				}
			}
		}
		GeoscapeState* geo = _game->getGeoscapeState();
		if (!target)
		{
			resp["error"] = "coop base not found: " + baseName;
		}
		else if (!geo)
		{
			resp["error"] = "no GeoscapeState";
		}
		else
		{
			// Shared and Separate keep every real base in the active world.
			_game->pushState(new BasescapeState(target, geo->getGlobe()));
			resp["ok"] = true;
		}
	}
	else if (cmd == "basescape_select_base")
	{
		const std::string baseName = req.get("base", "").asString();
		BasescapeState* state = findState<BasescapeState>(_game);
		Base* target = nullptr;
		if (_game->getSavedGame())
			for (Base* base : *_game->getSavedGame()->getBases())
				if (base && base->getName() == baseName) { target = base; break; }
		if (!state) resp["error"] = "no BasescapeState in state stack";
		else if (!target) resp["error"] = "base not found: " + baseName;
		else
		{
			// Same selection/update path used when the mini-base strip changes base.
			state->setBase(target);
			state->init();
			resp["ok"] = true;
		}
	}
	else if (cmd == "land_craft")
	{
		// Undo fly_craft after a route-visibility assertion so later squad tests
		// can legally edit the crew. This is deterministic setup, not simulation.
		const std::string requestedBase = req.get("base", "").asString();
		Base* base = nullptr;
		Craft* craft = nullptr;
		if (_game->getSavedGame())
			for (Base* candidate : *_game->getSavedGame()->getBases())
				if (candidate->getName() == requestedBase && !candidate->getCrafts()->empty())
				{ base = candidate; craft = candidate->getCrafts()->front(); break; }
		if (!craft) resp["error"] = "no craft";
		else
		{
			craft->setDestination(base);
			craft->setStatus("STR_READY");
			resp["ok"] = true;
		}
	}
	else if (cmd == "basescape_move_base_left")
	{
		// The mini-base strip's right-click: move the named (selected) base one
		// place left in the base list through the real BasescapeState step.
		const std::string baseName = req.get("base", "").asString();
		BasescapeState* state = findState<BasescapeState>(_game);
		int index = -1;
		if (_game->getSavedGame())
		{
			auto* bases = _game->getSavedGame()->getBases();
			for (size_t i = 0; i < bases->size(); ++i)
				if (bases->at(i)->getName() == baseName) { index = (int)i; break; }
		}
		if (!state) resp["error"] = "no BasescapeState in state stack";
		else if (index < 0) resp["error"] = "base not found: " + baseName;
		else
		{
			state->moveBaseLeft((size_t)index);
			Json::Value order(Json::arrayValue);
			for (Base* base : *_game->getSavedGame()->getBases())
				order.append(base->getName());
			resp["order"] = order;
			resp["ok"] = true;
		}
	}
	else if (cmd == "basescape_menu_state")
	{
		BasescapeState* state = findState<BasescapeState>(_game);
		if (!state) resp["error"] = "no BasescapeState in state stack";
		else
		{
			resp["base"] = state->harnessBaseName();
			resp["foreign"] = state->harnessForeignBase();
			const char* buttons[] = {"newBase", "baseInfo", "soldiers", "crafts",
				"facilities", "research", "manufacture", "transfer", "purchase",
				"sell", "geoscape"};
			Json::Value visible(Json::objectValue);
			for (const char* button : buttons)
				visible[button] = state->harnessButtonVisible(button);
			resp["visible"] = visible;
			Json::Value borders(Json::objectValue);
			for (Base* base : *_game->getSavedGame()->getBases())
				borders[base->getName()] = state->harnessMiniBorderColor(base->getName());
			resp["miniBorderColors"] = borders;
			Json::Value slots(Json::objectValue);
			for (Base* base : *_game->getSavedGame()->getBases())
				slots[base->getName()] = state->harnessMiniDisplaySlot(base->getName());
			resp["miniDisplaySlots"] = slots;
			resp["fundsText"] = state->harnessFundsText();
			resp["displayedFunds"] = Json::Int64(state->harnessDisplayedFunds());
			resp["baseOwnerVisible"] = state->harnessBaseOwnerVisible();
			resp["baseOwnerText"] = state->harnessBaseOwnerText();
			resp["ok"] = true;
		}
	}
	else if (cmd == "click_bases")
	{
		GeoscapeState* geo = _game->getGeoscapeState();
		if (!geo) resp["error"] = "no GeoscapeState";
		else
		{
			geo->btnBasesClick(nullptr);
			resp["ok"] = true;
		}
	}
	else if (cmd == "globe_click_base")
	{
		const std::string baseName = req.get("base", "").asString();
		GeoscapeState* geo = _game->getGeoscapeState();
		Base* target = nullptr;
		if (_game->getSavedGame())
			for (Base* base : *_game->getSavedGame()->getBases())
				if (base && base->getName() == baseName) { target = base; break; }
		if (!geo) resp["error"] = "no GeoscapeState";
		else if (!target) resp["error"] = "base not found: " + baseName;
		else
		{
			// Exercise the same routing as a real globe click. Optionally include a
			// craft on the marker to reproduce the post-mission overlap regression.
			std::vector<Target*> targets(1, target);
			if (req.get("include_craft", false).asBool()
				&& !target->getCrafts()->empty())
				targets.push_back(target->getCrafts()->front());
			geo->openGlobeTargets(targets);
			resp["ok"] = true;
		}
	}
	else if (cmd == "globe_click_craft")
	{
		const std::string baseName = req.get("base", "").asString();
		const int craftId = req.get("craft_id", -1).asInt();
		GeoscapeState* geo = _game->getGeoscapeState();
		Craft* target = nullptr;
		if (_game->getSavedGame())
			for (Base* base : *_game->getSavedGame()->getBases())
			{
				if (!baseName.empty() && base->getName() != baseName) continue;
				for (Craft* craft : *base->getCrafts())
					if (craft->getId() == craftId) { target = craft; break; }
				if (target) break;
			}
		if (!geo) resp["error"] = "no GeoscapeState";
		else if (!target) resp["error"] = "craft not found";
		else
		{
			std::vector<Target*> targets(1, target);
			std::vector<Craft*> crafts;
			_game->pushState(new MultipleTargetsState(targets, crafts, geo, false));
			resp["ok"] = true;
		}
	}
	else if (cmd == "geoscape_craft_menu_state")
	{
		GeoscapeCraftState* state = findState<GeoscapeCraftState>(_game);
		if (!state) resp["error"] = "no GeoscapeCraftState in state stack";
		else
		{
			resp["base"] = state->testCraftBaseName();
			resp["controlButtonsVisible"] = state->testControlButtonsVisible();
			resp["ok"] = true;
		}
	}
	else if (cmd == "close_geoscape_craft")
	{
		GeoscapeCraftState* state = findState<GeoscapeCraftState>(_game);
		if (!state) resp["error"] = "no GeoscapeCraftState in state stack";
		else
		{
			state->btnCancelClick(nullptr);
			resp["ok"] = true;
		}
	}
	else if (cmd == "leave_base")
	{
		BasescapeState* st = findState<BasescapeState>(_game);
		if (st)
		{
			st->btnGeoscapeClick(nullptr);
			resp["ok"] = true;
		}
		else
		{
			resp["error"] = "no BasescapeState in state stack";
		}
	}
	else if (cmd == "gift_targets")
	{
		// What the transfer dialog would offer for this soldier - lets
		// tests validate owner resolution + button names without UI.
		std::string name = req.get("name", "").asString();
		// Optional base (name): one Separate world holds every player's bases,
		// and two starting rosters can share soldier names.
		const std::string gtBase = req.get("base", "").asString();
		Soldier* found = nullptr;
		if (_game->getSavedGame())
		{
			for (auto* base : *_game->getSavedGame()->getBases())
			{
				if (!gtBase.empty() && base->getName() != gtBase) continue;
				for (auto* s : *base->getSoldiers())
				{
					if (s->getName().find(name) != std::string::npos)
					{
						found = s;
						break;
					}
				}
				if (found) break;
			}
		}
		if (!found)
		{
			resp["error"] = "soldier not found: " + name;
		}
		else
		{
			int currentOwner = GiftSoldierMenu::resolveOwnerId(found);
			int localPlayerId = connectionTCP::localSeat();
			Json::Value targets(Json::arrayValue);
			for (const auto& target : GiftSoldierMenu::targetsFor(currentOwner))
			{
				Json::Value t;
				t["id"] = target.first;
				t["name"] = target.second;
				targets.append(t);
			}
			resp["currentOwner"] = currentOwner;
			resp["localPlayer"] = localPlayerId;
			resp["targets"] = targets;
			resp["ok"] = true;
		}
	}
	else if (cmd == "open_gift_dialog")
	{
		std::string name = req.get("name", "").asString();
		Soldier* found = nullptr;
		if (_game->getSavedGame())
		{
			for (auto* base : *_game->getSavedGame()->getBases())
			{
				for (auto* s : *base->getSoldiers())
				{
					if (s->getName().find(name) != std::string::npos)
					{
						found = s;
						break;
					}
				}
				if (found) break;
			}
		}
		if (found)
		{
			_game->pushState(new GiftSoldierMenu(found, GiftSoldierMenu::resolveOwnerId(found)));
			resp["ok"] = true;
		}
		else
		{
			resp["error"] = "soldier not found: " + name;
		}
	}
	else if (cmd == "rename_soldier")
	{
		std::string name = req.get("name", "").asString();
		std::string newName = req.get("newName", "").asString();
		Soldier* found = nullptr;
		if (_game->getSavedGame() && !newName.empty())
		{
			for (auto* base : *_game->getSavedGame()->getBases())
			{
				for (auto* s : *base->getSoldiers())
				{
					if (s->getName().find(name) != std::string::npos)
					{
						found = s;
						break;
					}
				}
				if (found) break;
			}
		}
		if (found)
		{
			found->setName(newName);
			resp["ok"] = true;
		}
		else
		{
			resp["error"] = "soldier not found: " + name;
		}
	}
	else if (cmd == "show_notice")
	{
		_game->pushState(new GiftNoticeState(req.get("message", "test notice").asString()));
		resp["ok"] = true;
	}
	else if (cmd == "get_notices")
	{
		Json::Value notices(Json::arrayValue);
		Json::Value messages(Json::arrayValue);
		// Left inline - appends every matching notice to containers.
		for (auto* s : _game->getStates())
		{
			if (auto* n = dynamic_cast<GiftNoticeState*>(s))
			{
				notices.append(n->getCategory());
				messages.append(n->getMessageText());
			}
		}
		resp["categories"] = notices;
		resp["messages"] = messages;
		resp["ok"] = true;
	}
	else if (cmd == "dismiss_notice")
	{
		GiftNoticeState* st = findState<GiftNoticeState>(_game);
		if (st)
		{
			st->btnOkClick(nullptr);
			resp["ok"] = true;
		}
		else
		{
			resp["error"] = "no GiftNoticeState in state stack";
		}
	}
	else if (cmd == "cancel_dialog")
	{
		GiftSoldierMenu* st = findState<GiftSoldierMenu>(_game);
		if (st)
		{
			st->btnCancelClick(nullptr);
			resp["ok"] = true;
		}
		else
		{
			resp["error"] = "no GiftSoldierMenu in state stack";
		}
	}
	else if (cmd == "get_palettes")
	{
		// First N palette entries of the top two states, for asserting
		// that a dialog adopted its parent's palette (flicker check).
		Json::Value states(Json::arrayValue);
		// Left inline - reads every state's palette into a container, not a find
		auto& stack = _game->getStates();
		for (auto* s : stack)
		{
			Json::Value e;
			e["state"] = typeid(*s).name();
			Json::Value cols(Json::arrayValue);
			SDL_Color* pal = s->getPalette();
			for (int i = 0; i < 16; ++i)
			{
				cols.append((pal[i].r << 16) | (pal[i].g << 8) | pal[i].b);
			}
			e["colors"] = cols;
			states.append(e);
		}
		resp["states"] = states;
		// ADDITIVE - the per-state "colors" above report each State's OWN stored
		// _palette, which a BriefingState round trip never touches, so a
		// before/after compare on it alone is VACUOUS for the screen trap. What
		// BriefingState really moves is the SCREEN: its ctor sets the GEOSCAPE base
		// resolution + resetDisplay() and setStandardPalette("PAL_GEOSCAPE", ...)
		// (BriefingState.cpp:58-60), and btnOkClick sets the BATTLESCAPE values back
		// (:297-300). The client pushes that state OVER a live BattlescapeState, so
		// these three are what make "the map still renders correctly afterwards" a
		// real assertion instead of "no crash".
		{
			Json::Value screen(Json::objectValue);
			screen["baseXResolution"] = Options::baseXResolution;
			screen["baseYResolution"] = Options::baseYResolution;
			screen["baseXBattlescape"] = Options::baseXBattlescape;
			screen["baseYBattlescape"] = Options::baseYBattlescape;
			screen["baseXGeoscape"] = Options::baseXGeoscape;
			screen["baseYGeoscape"] = Options::baseYGeoscape;
			Json::Value scols(Json::arrayValue);
			if (SDL_Color* spal = _game->getScreen()->getPalette())
			{
				for (int i = 0; i < 16; ++i)
					scols.append((spal[i].r << 16) | (spal[i].g << 8) | spal[i].b);
			}
			screen["colors"] = scols;
			resp["screen"] = screen;
		}
		resp["ok"] = true;
	}
	else if (cmd == "gift")
	{
		std::string name = req.get("name", "").asString();
		int owner = req.get("owner", -1).asInt();
		if (name.empty() || owner < 0)
		{
			resp["error"] = "need name and owner";
		}
		else if (!_game->getSavedGame())
		{
			resp["error"] = "no save loaded";
		}
		else
		{
			Soldier* found = nullptr;
			for (auto* base : *_game->getSavedGame()->getBases())
			{
				for (auto* s : *base->getSoldiers())
				{
					if (s->getName().find(name) != std::string::npos)
					{
						found = s;
						break;
					}
				}
				if (found) break;
			}
			if (!found)
			{
				resp["error"] = "soldier not found: " + name;
			}
			else
			{
				coop->giftSoldier(found, owner, true);
				resp["soldier"] = soldierToJson(found);
				resp["ok"] = true;
			}
		}
	}
	else if (cmd == "save_game")
	{
		std::string file = req.get("file", "").asString();
		if (file.empty() || !_game->getSavedGame())
		{
			resp["error"] = "need file + loaded save";
		}
		else
		{
			_game->getSavedGame()->save(file, _game->getMod());
			resp["ok"] = true;
		}
	}
	else if (cmd == "reload_save_roundtrip")
	{
		// Prove the ON-LOAD ownership migration without disturbing the
		// live coop session. Save the current world, load it into a THROWAWAY blank
		// SavedGame (exactly the path a real resume/load takes -> SavedGame::load ->
		// migrateSharedSoldierOwnership) and report the loaded roster's owners.
		SavedGame* sg = _game->getSavedGame();
		if (!sg)
		{
			resp["error"] = "no save";
		}
		else
		{
			std::string f = "harness_migrate_roundtrip.sav";
			sg->save(f, _game->getMod());
			SavedGame* fresh = new SavedGame();
			fresh->load(f, _game->getMod(), _game->getLanguage());
			Json::Value arr(Json::arrayValue);
			for (auto* b : *fresh->getBases())
				for (auto* s : *b->getSoldiers())
				{
					Json::Value j;
					j["id"] = s->getId();
					j["owner"] = s->getOwnerPlayerId();
					arr.append(j);
				}
			resp["soldiers"] = arr;
			resp["ownEconomies"] = fresh->isSeparateCoopCampaign(); // the loaded world has a wallet per player
			resp["playerFunds"] = Json::Value(Json::objectValue);
			for (const auto& player : fresh->getSeparateCampaign().getPlayers())
				resp["playerFunds"][player.first] = Json::Value::Int64(player.second.funds.empty() ? 0 : player.second.funds.back());
			// `fresh`'s SavedBattleGame::load() (this save has
			// a live battle) populated its _mapDataSets from Mod::getMapDataSet(name)
			// - a CACHE that returns the Mod's ONE shared MapDataSet per name, the
			// very same objects the LIVE host battle's tiles still point at
			// (Tile::_objects[]). ~SavedBattleGame() unloadData()s every one of them
			// (frees each MapData* + drops the SurfaceSet) - freeing map data the
			// live battle still reads on every frame (Tile::animate ->
			// Tile::updateSprite -> MapData::getDataset()->getSurfaceset(), a freed
			// MapDataSet*). Same borrowed-pointer family as issue #124 and the
			// turn_mode_save_roundtrip test command above. Detach `fresh`'s copy of the
			// vector before deleting it so its dtor has nothing to unload; Mod
			// still owns (and keeps using) the real objects.
			if (fresh->getSavedBattle())
			{
				fresh->getSavedBattle()->getMapDataSets()->clear();
			}
			delete fresh;
			resp["ok"] = true;
		}
	}
	else if (cmd == "turn_mode_save_roundtrip")
	{
		// TEST-ONLY: prove the turn-mode
		// BATTLE-SAVE hook pair END TO END - SavedBattleGame::save writes the key
		// and the READER (coopLoadTurnMode) reads it back to the same value -
		// without disturbing
		// the live co-op session.
		//
		// ===== WHY THIS DOES NOT LOAD A THROWAWAY SavedGame =====
		// Copying reload_save_roundtrip's shape here -
		// `new SavedGame()` -> `load()` -> `delete` - kills the host process
		// about one run in three, and the mechanism is structural, not a race in
		// this command:
		//   * SavedBattleGame::load() populates _mapDataSets from
		//     `Mod::getMapDataSet(name)` (SavedBattleGame.cpp:189-193), which is a
		//     CACHE - it returns the Mod's ONE shared MapDataSet per name
		//     (Mod.cpp), the very same objects the LIVE battle is using;
		//   * ~SavedBattleGame() then calls `mds->unloadData()` on every one of
		//     them (SavedBattleGame.cpp), and unloadData() `delete`s every MapData*
		//     in the set and drops its SurfaceSet (MapDataSet.cpp).
		// So destroying the throwaway FREED THE MAP DATA THE LIVE BATTLE'S TILES
		// STILL POINT AT (Tile::_objects[]), and the next thing to walk a tile -
		// rendering, pathfinding, or the saveBlob sweep - dereferenced freed
		// memory. Intermittent exactly as heap reuse dictates. Same borrowed-pointer
		// family as the issue #124 crashes.
		//
		// THE FIX: run the REAL reader against a DETACHED YAML NODE. No SavedGame,
		// no SavedBattleGame, no MapDataSet is constructed or destroyed - the file
		// is parsed as data and `coopLoadTurnMode()` (the exact function
		// SavedBattleGame::load calls, at SavedBattleGame.cpp's own hook site) is
		// handed the exact `battleGame` node it would have been handed. The
		// PRODUCT hooks run unmodified; only their input (a detached node) is
		// the test's own.
		//
		// coopLoadTurnMode() writes the ONE global BattleAuthority mirror, so the
		// live value is snapshotted, deliberately POISONED to the opposite value,
		// and RESTORED afterwards. The poisoning is what keeps the assertion
		// non-vacuous: a reader that read NOTHING leaves the poisoned value behind,
		// which cannot be mistaken for a reader that worked.
		SavedGame* sg = _game->getSavedGame();
		if (!sg)
		{
			resp["error"] = "turn_mode_save_roundtrip: no save";
		}
		else
		{
			const CoopTurnMode before = coopBattleAuthority().turnMode;
			resp["written"] = coopTurnModeName(before);
			std::string f = req.get("file", "harness_turnmode_roundtrip.sav").asString();
			sg->save(f, _game->getMod()); // the REAL writer, on the LIVE battle

			coopBattleAuthority().turnMode = (before == CoopTurnMode::Traditional)
				? CoopTurnMode::Parallel : CoopTurnMode::Traditional;
			resp["poisoned"] = coopTurnModeName(coopBattleAuthority().turnMode);

			bool ran = false;
			try
			{
				// Same two-document shape SavedGame::load reads: [0] is the brief
				// header, [1] is the world. The root owns the parsed arena, so it
				// must outlive every node taken from it - hence the scope.
				YAML::YamlRootNodeReader documents(Options::getMasterUserFolder() + f, false, false);
				YAML::YamlNodeReader world = documents[1].useIndex();
				YAML::YamlNodeReader battle = world["battleGame"];
				resp["hadBattleBlock"] = battle.isValid();
				if (battle.isValid())
				{
					YAML::YamlNodeReader indexed = battle.useIndex();
					resp["keyInBlock"] = indexed["coopTurnMode"].isValid();
					coopLoadTurnMode(indexed); // THE REAL D.1 READER
					ran = true;
				}
			}
			catch (const std::exception& e)
			{
				resp["parseError"] = std::string(e.what());
			}

			resp["readBack"] = coopTurnModeName(coopBattleAuthority().turnMode);
			coopBattleAuthority().turnMode = before; // restore the live session
			resp["file"] = f;
			resp["ok"] = ran;
		}
	}
	else if (cmd == "save_game_ui")
	{
		// Save through the real SaveGameState funnel (same path as the
		// in-game autosaves/quicksave), unlike save_game which calls
		// SavedGame::save directly. Exercises the coop save cycle and the
		// client-side save suppression gate. Only the single-pop SaveTypes
		// are exposed: SAVE_DEFAULT pops the save+pause menus it normally
		// sits on, which don't exist when pushed from here.
		std::string type = req.get("type", "").asString();
		if (!_game->getSavedGame())
		{
			resp["error"] = "no loaded save";
		}
		else if (type == "auto_geoscape")
		{
			_game->pushState(new SaveGameState(OPT_GEOSCAPE, SAVE_AUTO_GEOSCAPE, _game->getScreen()->getPalette()));
			resp["ok"] = true;
		}
		else if (type == "quick")
		{
			_game->pushState(new SaveGameState(OPT_GEOSCAPE, SAVE_QUICK, _game->getScreen()->getPalette()));
			resp["ok"] = true;
		}
		else if (type == "quick_battle")
		{
			// The real F5/quick-save path
			// (BattlescapeState.cpp) for a MID-BATTLE coop save, so a test's
			// host save goes through SaveGameState rather than the direct
			// save_game test command. Unlike save_game_ui's other
			// types this one is OPT_BATTLESCAPE - the same call shape as the
			// real F5 key.
			_game->pushState(new SaveGameState(OPT_BATTLESCAPE, SAVE_QUICK, _game->getScreen()->getPalette()));
			resp["ok"] = true;
		}
		else
		{
			resp["error"] = "need type (auto_geoscape|quick|quick_battle)";
		}
	}
	else if (cmd == "client_reload_progress")
	{
		// Reconnect flow: ask the host for our world (same as the client
		// branch of Profile::buttonOK).
		if (connectionTCP::getServerOwner())
		{
			resp["error"] = "host cannot reload progress";
		}
		else if (connectionTCP::saveID == 0)
		{
			resp["error"] = "no saveID";
		}
		else
		{
			Json::Value root;
			root["state"] = "request_load_progress";
			coop->sendTCPPacketData(root.toStyledString());
			resp["ok"] = true;
		}
	}
	else if (cmd == "lobby_state")
	{
		// campaign-lobby introspection. {seat}: the second player that "ready", "rowStatus" and "clientRowName" tell about
		const int second = req.get("seat", 1).asInt();
		LobbyMenu* lobby = findState<LobbyMenu>(_game);
		resp["lobbyOpen"] = (lobby != nullptr);
		resp["lobbyMode"] = connectionTCP::session.lobbyMode;
		resp["sessionLocked"] = connectionTCP::session.sessionLocked;
		resp["startEligible"] = (lobby != nullptr) && lobby->startEligible();
		resp["readyPending"] = CoopLobby::testAutoReadyPending(_game);
		resp["ready"][0] = CoopLobby::ready(0); // the host
		resp["ready"][1] = CoopLobby::ready(second);
		if (lobby)
		{
			resp["buttonText"] = lobby->actionButtonText();
			resp["buttonVisible"] = lobby->actionButtonVisible();
			resp["detailsText"] = lobby->detailsText();
			resp["rowStatus"][CoopPlayers::name(0)] = lobby->rowStatusById(1);
			resp["rowStatus"][CoopPlayers::name(second)] = lobby->rowStatusById(second + 1);
			resp["rows"] = Json::arrayValue; // what the list shows: name, READY (not over a running game), team, ping
			for (const auto& cells : lobby->shownRows())
			{
				Json::Value shown(Json::arrayValue);
				for (const auto& cell : cells)
					shown.append(cell);
				resp["rows"].append(shown);
			}
			resp["hostRowName"] = lobby->rowNameById(1);   // playtest: role-correct names
			resp["clientRowName"] = lobby->rowNameById(second + 1);
			int idx = 0;
			for (const auto& n : lobby->rosterNames())
			{
				resp["players"][idx++] = n;
			}
			idx = 0;
			for (const auto& t : lobby->rosterTeams())
			{
				resp["playerTeams"][idx++] = t;
			}
		}
		resp["ok"] = true;
	}
	else if (cmd == "lobby_mouse_out")
	{
		// Fire the save-list mouse-out handler. It used to overwrite the details line
		// with the generic "Waiting for players on port N", losing the named form that a
		// RESUME lobby shows; it now re-renders whatever waitingText() says for the mode.
		LobbyMenu* lobby = findState<LobbyMenu>(_game);
		if (!lobby) resp["error"] = "no LobbyMenu in state stack";
		else { lobby->lstSavesMouseOut(nullptr); resp["ok"] = true; }
	}
	else if (cmd == "open_coop_menu")
	{
		// The in-game coop menu. Reached from the pause screen ->
		// co-op -> (connected) ServerList redirects to the LobbyMenu. Opened over
		// a running campaign it must offer RESUME GAME, not only Disconnect.
		_game->pushState(new LobbyMenu());
		resp["ok"] = true;
	}
	else if (cmd == "open_pause_coop")
	{
		// Drive the real Battlescape pause-menu COOP action. In particular, a
		// freshly loaded Custom Battle must open HostMenu rather than ServerList.
		PauseState* pause = new PauseState(OPT_BATTLESCAPE);
		_game->pushState(pause);
		pause->btnCoopClick(nullptr);
		resp["ok"] = true;
	}
	else if (cmd == "lobby_set_team")
	{
		// Host-only: put lobby row <row> (0 = host, 1 = the joined client) on
		// <team> ("XCOM"/"Alien") through the same LobbyMenu path the host
		// clicking that row uses. The XCOM/Alien split is what selects the co-op
		// game mode: both XCOM = PVE (1), client Alien = PVP (2), host Alien =
		// PVP2 (3), both Alien = PVE2 (4).
		LobbyMenu* lobby = findState<LobbyMenu>(_game);
		if (!lobby)
			resp["error"] = "no LobbyMenu";
		else if (!lobby->setPlayerTeam(req.get("row", 1).asInt(), req.get("team", "Alien").asString()))
			resp["error"] = "no such lobby row";
		else
		{
			resp["gamemode"] = connectionTCP::getCoopGamemode();
			resp["ok"] = true;
		}
	}
	else if (cmd == "lobby_action")
	{
		// Click the lobby's single action button (RESUME GAME when
		// the menu was opened mid-game).
		LobbyMenu* lobby = findState<LobbyMenu>(_game);
		if (!lobby)
			resp["error"] = "no LobbyMenu in state stack";
		else
		{
			lobby->btnCancelClick(nullptr);
			resp["ok"] = true;
		}
	}
	else if (cmd == "load_save_menu")
	{
		// load through the real LoadGameState (runs the co-op routing:
		// coop save -> host window + resume lobby)
		std::string file = req.get("file", "").asString();
		if (file.empty())
		{
			resp["error"] = "need file";
		}
		else
		{
			_game->pushState(new LoadGameState(OPT_MENU, file, _game->getScreen()->getPalette()));
			resp["ok"] = true;
		}
	}
	else if (cmd == "lobby_resume_campaign")
	{
		// host clicks RESUME CAMPAIGN
		LobbyMenu* lobby = findState<LobbyMenu>(_game);
		if (!lobby)
		{
			resp["error"] = "no LobbyMenu in state stack";
		}
		else if (connectionTCP::session.lobbyMode != 2)
		{
			resp["error"] = "lobby is not in resume mode";
		}
		else if (!lobby->missingPlayers().empty())
		{
			std::string missing;
			for (const auto& m : lobby->missingPlayers())
			{
				if (!missing.empty()) missing += ", ";
				missing += m;
			}
			resp["error"] = "waiting for: " + missing;
		}
		else if (!lobby->startEligible())
		{
			resp["error"] = "not every player has pressed READY";
		}
		else
		{
			lobby->resumeCampaign();
			resp["ok"] = true;
		}
	}
	else if (cmd == "lobby_start_campaign")
	{
		// host clicks START CAMPAIGN + confirms
		LobbyMenu* lobby = findState<LobbyMenu>(_game);
		if (!lobby)
		{
			resp["error"] = "no LobbyMenu in state stack";
		}
		else if (connectionTCP::session.lobbyMode != 1)
		{
			resp["error"] = "lobby is not in new-campaign mode";
		}
		else if (req.get("confirm", "").asString() == "dialog")
		{
			// Route through the REAL confirm dialog so the test drives
			// ConfirmStartCampaignState::btnOkClick (the true UI path). Do NOT
			// pre-check startEligible here - the dialog/OK path IS the gate.
			lobby->openStartConfirmDialog();
			resp["ok"] = true;
		}
		else if (!lobby->startEligible())
		{
			resp["error"] = "no client connected, or not every player has pressed READY";
		}
		else
		{
			lobby->startCampaign();
			resp["ok"] = true;
		}
	}
	else if (cmd == "lobby_confirm_ok")
	{
		// Click OK on the START CAMPAIGN confirm dialog (the real
		// ConfirmStartCampaignState::btnOkClick path, which re-checks
		// eligibility before starting).
		LobbyMenu* lobby = findState<LobbyMenu>(_game);
		if (!lobby)
		{
			resp["error"] = "no LobbyMenu in state stack";
		}
		else
		{
			resp["clicked"] = lobby->clickStartConfirmOk();
			resp["ok"] = true;
		}
	}
	else if (cmd == "save_markers")
	{
		// Co-op campaign markers of the live save
		if (!_game->getSavedGame())
		{
			resp["error"] = "no loaded save";
		}
		else
		{
			resp["coop"] = _game->getSavedGame()->isCoopSave();
			int idx = 0;
			for (const auto& p : _game->getSavedGame()->getCoopPlayers())
			{
				resp["coopPlayers"][idx++] = p;
			}
			// Campaign economy model (0 = Separate, 1 = Shared).
			resp["campaignType"] = static_cast<int>(_game->getSavedGame()->getCampaignType());
			resp["saveID"] = Json::Value::Int64(connectionTCP::saveID);
			resp["ok"] = true;
		}
	}
	else if (cmd == "has_coop_file")
	{
		std::string key = req.get("key", "").asString();
		resp["present"] = connectionTCP::hasCoopFile(key);
		resp["ok"] = true;
	}
	else if (cmd == "pvp_world_state")
	{
		resp["saveID"] = Json::Value::Int64(connectionTCP::saveID);
		{
			std::lock_guard<std::mutex> lock(connectionTCP::coopFilesMutex);
			for (const auto& entry : connectionTCP::coopFilesHost)
				resp["hostKeys"].append(entry.first);
		}
		resp["ok"] = true;
	}
	else if (cmd == "dump_coop_file")
	{
		// Test fixture builder: write an in-memory blob to the user dir
		// (used to fabricate legacy sidecar .data files for the
		// v1.8.4-migration test; nothing in normal play calls this).
		std::string key = req.get("key", "").asString();
		std::string blob;
		{
			std::lock_guard<std::mutex> lock(connectionTCP::coopFilesMutex);
			auto it = connectionTCP::coopFilesHost.find(key);
			if (it != connectionTCP::coopFilesHost.end())
				blob = it->second;
			else
			{
				auto cit = connectionTCP::coopFilesClient.find(key);
				if (cit != connectionTCP::coopFilesClient.end())
					blob = cit->second;
			}
		}
		if (blob.empty())
		{
			resp["error"] = "no such blob";
		}
		else
		{
			std::ofstream out(Options::getMasterUserFolder() + key, std::ios::binary);
			out << blob;
			resp["ok"] = true;
		}
	}
	else if (cmd == "set_option")
	{
		std::string name = req.get("name", "").asString();
		if (name == "HostSaveProgress")
		{
			// Removed option (host-save authority is the only mode now);
			// accepted and ignored so older test scripts keep running.
			resp["ok"] = true;
		}
		else if (name == "autosave")
		{
			Options::autosave = req.get("value", false).asBool();
			resp["ok"] = true;
		}
		else if (name == "autosaveFrequency")
		{
			Options::autosaveFrequency = req.get("value", 5).asInt();
			resp["ok"] = true;
		}
		else if (name == "oxceGeoAutosaveFrequency")
		{
			Options::oxceGeoAutosaveFrequency = req.get("value", 0).asInt();
			resp["ok"] = true;
		}
		else if (name == "oxceAlternateCraftEquipmentManagement")
		{
			Options::oxceAlternateCraftEquipmentManagement = req.get("value", false).asBool();
			resp["ok"] = true;
		}
		else if (name == "battleInstantGrenade")
		{
			// BattleItem::fuseThrowEvent only detonates a primed grenade on impact
			// when this is on (or the item's fuseTimerType is BFT_INSTANT);
			// otherwise it just lands and waits for the turn to tick. Set it on
			// BOTH machines - it changes when the explosion happens.
			Options::battleInstantGrenade = req.get("value", false).asBool();
			resp["ok"] = true;
		}
		else if (name == "battleXcomSpeed")
		{
			// a test's per-machine dial. MEMORY ONLY
			// (never Options::save) - CoopSpeed::onLocalChanged() (per-tick
			// pump) picks the new value up and reports/republishes it.
			Options::battleXcomSpeed = req.get("value", Options::battleXcomSpeed).asInt();
			resp["ok"] = true;
		}
		else if (name == "keyChat")
		{
			// the chat key (an SDLKey number). MEMORY ONLY (never Options::save); Game::run reads it on every key.
			Options::keyChat = (SDLKey)req.get("value", (int)Options::keyChat).asInt();
			resp["ok"] = true;
		}
		else if (name == "keyScreenshot")
		{
			// the screenshot key (an SDLKey number, 0 = none bound). MEMORY ONLY (never Options::save).
			Options::keyScreenshot = (SDLKey)req.get("value", (int)Options::keyScreenshot).asInt();
			resp["ok"] = true;
		}
		else if (name == "battleAlienSpeed")
		{
			Options::battleAlienSpeed = req.get("value", Options::battleAlienSpeed).asInt();
			resp["ok"] = true;
		}
		else if (name == "battleFireSpeed")
		{
			Options::battleFireSpeed = req.get("value", Options::battleFireSpeed).asInt();
			resp["ok"] = true;
		}
		else if (name == "coopCancelOnEnemySpotted" || name == "coopCancelOnOwnUnitHit"
			|| name == "coopCancelOnVisibilityGain" || name == "coopCancelOnAnyPartnerAction")
		{
			// The four CLIENT-SIDE
			// auto-cancel toggles. Per-machine, so a test sets them on
			// whichever instance it is driving. Extending the existing
			// set_option dispatcher (never a second command).
			//
			// ROUND-TRIP shape: "value" is OPTIONAL for these four names -
			// omit it and this is a pure READ. Either way the response echoes
			// the LIVE Options:: global read back AFTER the (possible) write,
			// so `set -> read` proves the value actually landed in the option
			// rather than just bouncing off the request.
			bool* opt =
				(name == "coopCancelOnEnemySpotted")   ? &Options::coopCancelOnEnemySpotted :
				(name == "coopCancelOnOwnUnitHit")     ? &Options::coopCancelOnOwnUnitHit :
				(name == "coopCancelOnVisibilityGain") ? &Options::coopCancelOnVisibilityGain :
				                                         &Options::coopCancelOnAnyPartnerAction;
			if (req.isMember("value"))
				*opt = req["value"].asBool();
			resp["value"] = *opt;
			resp["ok"] = true;
		}
		else if (name == "CoopTurnMode")
		{
			// The HOST's remembered TURN MODE. A real
			// OptionInfo in options.cfg, which is precisely what lets this
			// test command exist - and it EXTENDS this dispatcher rather than adding a
			// second command (the toggles' shape above).
			//
			// Same round-trip contract as the toggles above: "value" is OPTIONAL
			// (omit it for a pure read) and the response echoes the LIVE
			// Options:: global AFTER the write. `normalized` is what the game will
			// ACTUALLY put on the wire - anything but "traditional" is parallel
			// - so a test can tell a stored garbage value apart from the
			// mode it degrades to.
			if (req.isMember("value"))
				Options::CoopTurnMode = req["value"].asString();
			resp["value"] = Options::CoopTurnMode;
			resp["normalized"] = coopTurnModeName(coopSessionTurnModeFromOptions());
			resp["ok"] = true;
		}
		else if (name == "coopIntentTimeoutSeconds")
		{
			// The client-side intent round-trip timeout, in SECONDS. A REAL user option
			// (Options.inc.h + an Options.cpp OptionInfo registration), never a
			// connectionTCP static, precisely so this test command can exist. Same round-trip shape
			// as the four bool toggles above: "value" is OPTIONAL (omit it for a pure
			// read) and the response always echoes the LIVE Options:: global read
			// back AFTER the write.
			if (req.isMember("value"))
				Options::coopIntentTimeoutSeconds = req["value"].asInt();
			resp["value"] = Options::coopIntentTimeoutSeconds;
			resp["ok"] = true;
		}
		else if (name == "coopGhostStepper")
		{
			// the ghost stepper toggle (Options::coopGhostStepper).
			// Same round-trip shape as every test command above - "value" is OPTIONAL
			// (omit it for a pure read) and the response echoes the LIVE
			// Options:: global read back AFTER the (possible) write.
			if (req.isMember("value"))
				Options::coopGhostStepper = req["value"].asBool();
			resp["value"] = Options::coopGhostStepper;
			resp["ok"] = true;
		}
		else if (name == "battleAutoEnd")
		{
			// Vanilla's auto-end option (Options.cpp "battleAutoEnd",
			// default false), for a test of the auto-end path. Same round-trip
			// shape as every test command above: "value" is OPTIONAL (omit it for a pure
			// read) and the response echoes the LIVE Options:: global read back
			// AFTER the (possible) write. Memory only, never Options::save.
			if (req.isMember("value"))
				Options::battleAutoEnd = req["value"].asBool();
			resp["value"] = Options::battleAutoEnd;
			resp["ok"] = true;
		}
		else if (name == "EnableResearchSync")
		{
			const bool enabled = req.get("value", true).asBool();
			Options::EnableResearchSync = enabled;
			_game->getCoopMod()->_enable_research_sync = enabled;
			_game->getCoopMod()->waitedResearch.clear();
			if (_game->getSavedGame() && _game->getCoopMod()->isSeparateEconomy())
				_game->getSavedGame()->setSeparateResearchSharingEnabled(enabled, _game->getMod());
			resp["value"] = enabled;
			resp["ok"] = true;
		}
		else
		{
			// TEST-ONLY - any other REGISTERED
			// bool option by id, with the round trip of the branches above ("value" optional, omit it for a pure read; the
			// reply echoes the live global read back after the write, plus the option's description, category and owner;
			// memory only, never Options::save). An id with no bool OptionInfo keeps the error.
			const OptionInfo* infoD249 = nullptr;
			for (const OptionInfo& info : Options::getOptionInfo())
				if (info.id() == name && info.type() == OPTION_BOOL) { infoD249 = &info; break; }
			if (infoD249)
			{
				if (req.isMember("value"))
					*infoD249->asBool() = req["value"].asBool();
				resp["value"] = *infoD249->asBool();
				resp["description"] = infoD249->description();
				resp["category"] = infoD249->category();
				resp["owner"] = (int)infoD249->owner();
				resp["ok"] = true;
			}
			else
				resp["error"] = "unknown option: " + name;
		}
	}
	else if (cmd == "multiplayer_options_state")
	{
		Json::Value runtime;
		runtime["researchSync"] = _game->getCoopMod()->_enable_research_sync;
		runtime["hostOnlyTimeSpeed"] = connectionTCP::_enable_host_only_time_speed;
		runtime["reactionFirePvp"] = connectionTCP::_enable_reaction_shoot;
		runtime["otherPlayerFootsteps"] = connectionTCP::_enable_other_player_footsteps;
		runtime["xcomEquipmentAliensPvp"] = connectionTCP::_enable_xcom_equipment_aliens_pvp;
		runtime["parallelTurns"] = coopBattleAuthority().turnMode.load() == CoopTurnMode::Parallel;
		runtime["unbalancedCraftLimit"] = connectionTCP::_unbalanced_craft_soldiers_limit;
		resp["runtime"] = runtime;
		Json::Value configured;
		configured["researchSync"] = Options::EnableResearchSync;
		configured["hostOnlyTimeSpeed"] = Options::EnableHostOnlyTimeSpeed;
		configured["reactionFirePvp"] = Options::EnableReactionFirePvp;
		configured["otherPlayerFootsteps"] = Options::EnableOtherPlayerFootsteps;
		configured["xcomEquipmentAliensPvp"] = Options::EnableXcomEquipmentAliensPVP;
		configured["parallelTurns"] = coopSessionTurnModeFromOptions() == CoopTurnMode::Parallel;
		configured["unbalancedCraftLimit"] = Options::UnbalancedCraftSoldiersLimit;
		resp["configured"] = configured;
		resp["ok"] = true;
	}
	else if (cmd == "set_seed")
	{
		// Pin the RNG so a scenario's real-sim outcome is reproducible.
		RNG::setSeed((uint64_t)req.get("seed", 1).asInt64());
		resp["seed"] = Json::Value::Int64((int64_t)RNG::getSeed());
		resp["ok"] = true;
	}
	else if (cmd == "craft_force")
	{
		// Owner-side deterministic state setter for craft-status tests. With
		// craft_id omitted, targets the first own (non-coop) craft. Only sets
		// the fields present in the request; optional checkup() re-derives the
		// base-side _status (READY/REFUELLING/REARMING/REPAIRS) from real logic.
		int craftId = req.get("craft_id", -1).asInt();
		std::string baseName = req.get("base", "").asString();
		std::string craftType = req.get("craft_type", "").asString();
		SavedGame* sg = _game->getSavedGame();
		Craft* craft = nullptr; Base* cbase = nullptr;
		if (sg)
		{
			for (auto* b : *sg->getBases())
			{
				if (!baseName.empty() && b->getName() != baseName) continue;
				for (auto* c : *b->getCrafts())
				{
					if ((craftId == -1 ? !c->coop : c->getId() == craftId)
						&& (craftType.empty() || c->getRules()->getType() == craftType))
					{
						craft = c; cbase = b; break;
					}
				}
				if (craft) break;
			}
		}
		if (!craft)
		{
			resp["error"] = "no matching craft";
		}
		else
		{
			if (req.isMember("lowFuel")) craft->setLowFuel(req["lowFuel"].asBool());
			if (req.isMember("mission")) craft->setMissionComplete(req["mission"].asBool());
			// Force the geoscape status string directly (e.g. "STR_OUT" to make
			// an own craft "out"/airborne without the takeoff sim). Honors the
			// coop==false guard in Craft::setStatus.
			if (req.isMember("status")) craft->setStatus(req["status"].asString());
			// Teleport the craft (e.g. away from its base so it reads as OUT).
			if (req.isMember("lon")) craft->setLongitude(req["lon"].asDouble());
			if (req.isMember("lat")) craft->setLatitude(req["lat"].asDouble());
			if (req.isMember("fuel")) craft->setFuel(req["fuel"].asInt());
			if (req.isMember("damage")) craft->setDamage(req["damage"].asInt());
			if (req.isMember("dogfight")) craft->setInDogfight(req["dogfight"].asBool());
			if (req.isMember("ammo"))
			{
				int ammo = req["ammo"].asInt();
				for (auto* cw : *craft->getWeapons())
					if (cw) { cw->setAmmo(ammo); cw->setRearming(ammo < cw->getRules()->getAmmoMax()); }
			}
			if (req.isMember("dest"))
			{
				std::string dest = req["dest"].asString();
				if (dest == "base") craft->setDestination(cbase);
				else if (dest == "patrol") craft->setDestination(nullptr);
				else if (dest.rfind("site:", 0) == 0)
				{
					int id = std::atoi(dest.c_str() + 5);
					for (auto* ms : *sg->getMissionSites())
						if (ms->getId() == id) { craft->setDestination(ms); break; }
				}
				else if (dest.rfind("ufo:", 0) == 0)
				{
					int id = std::atoi(dest.c_str() + 4);
					for (auto* u : *sg->getUfos())
						if (u->getId() == id) { craft->setDestination(u); break; }
				}
				else if (dest.rfind("alienBaseCoop:", 0) == 0) // coop (TEST-ONLY): a coop mirror alien base by its coop id
				{
					int coopId = std::atoi(dest.c_str() + 14);
					for (auto* ab : *sg->getAlienBases())
						if (ab->_coop && ab->_coop_alienbase_id == coopId) { craft->setDestination(ab); break; }
				}
			}
			if (req.get("checkup", false).asBool()) craft->checkup();
			resp["craft_id"] = craft->getId();
			resp["status"] = craft->getStatus();
			resp["displayStatus"] = craft->getDisplayStatus(_game->getLanguage());
			resp["coop"] = craft->coop;
			resp["units"] = craft->getNumTotalUnits();
			resp["items"] = craft->getItems()->getTotalQuantity();
			resp["reached"] = craft->reachedDestination();
			resp["ok"] = true;
		}
	}
	else if (cmd == "spawn_mission_site")
	{
		// Deterministically place a mission site (no alien-mission RNG), so a
		// craft can be dispatched to it -> "heading to <site>" status. Params:
		// mission (RuleAlienMission id), deployment (AlienDeployment id),
		// lon/lat (radians), race (optional).
		SavedGame* sg = _game->getSavedGame();
		Mod* mod = _game->getMod();
		const RuleAlienMission* mission = mod->getAlienMission(req.get("mission", "").asString(), false);
		const AlienDeployment* deployment = mod->getDeployment(req.get("deployment", "").asString(), false);
		if (!sg) resp["error"] = "no saved game";
		else if (!mission) resp["error"] = "unknown mission rule";
		else if (!deployment) resp["error"] = "unknown deployment rule";
		else
		{
			MissionSite* site = new MissionSite(mission, deployment, nullptr);
			site->setLongitude(req.get("lon", 0.0).asDouble());
			site->setLatitude(req.get("lat", 0.0).asDouble());
			site->setId(sg->getId(deployment->getMarkerName()));
			site->setSecondsRemaining((size_t)req.get("hours", 48).asInt() * 3600);
			site->setAlienRace(req.get("race", "STR_SECTOID").asString());
			site->setOwnerPlayerName(req.get("owner", "").asString());
			if (req.isMember("city")) site->setCity(req["city"].asString());
			// detected=false leaves the natural detection window open (the
			// time30Minutes scan will detect + popup), for detection-parity tests.
			site->setDetected(req.get("detected", true).asBool());
			sg->getMissionSites()->push_back(site);
			resp["site_id"] = site->getId();
			resp["ok"] = true;
		}
	}
	else if (cmd == "spawn_ufo")
	{
		// Deterministically place a UFO so a craft can be dispatched to it
		// (B7 intercepting / B8 destination-crashed / B6 tailing). Attaches a
		// registered throwaway AlienMission so the UFO's lifecycle (race bonus,
		// ~Ufo decreaseLiveUfos) is well-formed and doesn't crash on cleanup.
		// Params: type (RuleUfo), mission (RuleAlienMission), region, race,
		// trajectory (UfoTrajectory id), state (flying|crashed|landed), lon/lat.
		SavedGame* sg = _game->getSavedGame();
		Mod* mod = _game->getMod();
		const RuleUfo* ufoRule = mod->getUfo(req.get("type", "").asString(), false);
		const RuleAlienMission* missionRule = mod->getAlienMission(req.get("mission", "").asString(), false);
		const UfoTrajectory* traj = mod->getUfoTrajectory(req.get("trajectory", "").asString(), false);
		if (!sg) resp["error"] = "no saved game";
		else if (!ufoRule) resp["error"] = "unknown ufo type";
		else if (!missionRule) resp["error"] = "unknown mission rule";
		else if (!traj) resp["error"] = "unknown trajectory";
		else
		{
			AlienMission* m = new AlienMission(*missionRule);
			m->setRace(req.get("race", "STR_SECTOID").asString());
			m->setRegion(req.get("region", "STR_NORTH_AMERICA").asString(), *mod);
			m->setId(sg->getId("ALIEN_MISSIONS"));
			sg->getAlienMissions().push_back(m);

			Ufo* u = new Ufo(ufoRule, sg->getId("STR_UFO_UNIQUE"));
			u->setMissionInfo(m, traj);
			// _uniqueId (ctor) is internal; the display id / craft targeting
			// use Target::getId(), which real UFOs get on detection. Assign it
			// so geo_state reports distinct ids and craft_force can target this
			// exact UFO instead of colliding on id 0. detected=false keeps a
			// real undetected UFO instead: display id 0, not on radar.
			const bool detected = req.get("detected", true).asBool();
			if (detected) u->setId(sg->getId("STR_UFO"));
			u->setLongitude(req.get("lon", 0.0).asDouble());
			u->setLatitude(req.get("lat", 0.0).asDouble());
			u->setAltitude("STR_HIGH_UC");
			u->setDetected(detected);
			std::string state = req.get("state", "flying").asString();
			if (state == "crashed")
			{
				u->setStatus(Ufo::CRASHED);
				u->setSecondsRemaining((size_t)req.get("hours", 24).asInt() * 3600);
				u->setSpeed(0);
			}
			else if (state == "landed")
			{
				u->setStatus(Ufo::LANDED);
				u->setSecondsRemaining((size_t)req.get("hours", 24).asInt() * 3600);
				u->setSpeed(0);
			}
			else
			{
				// Flying: give it a destination waypoint so think()->move() is
				// well-formed (a null destination would misbehave).
				u->setStatus(Ufo::FLYING);
				Waypoint* wp = new Waypoint();
				wp->setLongitude(req.get("lon", 0.0).asDouble() + 0.2);
				wp->setLatitude(req.get("lat", 0.0).asDouble());
				u->setDestination(wp);
				u->setSpeed(req.get("speed", 1).asInt());
			}
			sg->getUfos()->push_back(u);
			resp["ufo_id"] = u->getId();
			resp["unique_id"] = u->getUniqueId();
			resp["ok"] = true;
		}
	}
	else if (cmd == "geo_membership")
	{
		// Read-only: the UFO / mission id sets connectionTCP::geoMembershipChanged()
		// recorded from the last geoscape position snapshot this machine built, and
		// how many snapshots it flagged for the reliable resend.
		Json::Value ufoIds(Json::arrayValue), missionIds(Json::arrayValue);
		for (int id : coop->_lastGeoUfoIds) ufoIds.append(id);
		for (const auto& site : coop->_lastGeoMissionIds) missionIds.append(site.second); // (marker name, id)
		resp["ufoIds"] = ufoIds;
		resp["missionIds"] = missionIds;
		resp["changes"] = Json::UInt(coop->_geoMembershipChanges);
		resp["ok"] = true;
	}
	else if (cmd == "spawn_base_assault")
	{
		// Spawn a retaliation UFO that is ASSAULTING an X-Com base: its destination is the
		// Base itself, which is what GeoscapeState's arrival handler dynamic_casts on to
		// run the base-defence path (turrets -> battle / damage / destruction).
		// Params: base (name, default first real base), mission, trajectory, race, hours.
		SavedGame* sg = _game->getSavedGame();
		Mod* mod = _game->getMod();
		const RuleUfo* ufoRule = mod->getUfo(req.get("type", "STR_BATTLESHIP").asString(), false);
		const RuleAlienMission* missionRule = mod->getAlienMission(
			req.get("mission", "STR_ALIEN_RETALIATION").asString(), false);
		const UfoTrajectory* traj = mod->getUfoTrajectory(
			req.get("trajectory", UfoTrajectory::RETALIATION_ASSAULT_RUN).asString(), false);
		std::string baseName = req.get("base", "").asString();
		Base* target = nullptr;
		// A named base may be another Separate player's base (the host simulates
		// every base in the one world).
		if (sg)
			for (auto* b : *sg->getBases())
				if (baseName.empty() ? (!b->_isForeignBase && !b->_coopIcon)
					: b->getName() == baseName) { target = b; break; }
		if (!sg) resp["error"] = "no saved game";
		else if (!ufoRule) resp["error"] = "unknown ufo rule";
		else if (!missionRule) resp["error"] = "unknown mission rule";
		else if (!traj) resp["error"] = "unknown trajectory";
		else if (!target) resp["error"] = "no target base";
		else
		{
			AlienMission* m = new AlienMission(*missionRule);
			m->setRace(req.get("race", "STR_SECTOID").asString());
			m->setRegion(req.get("region", "STR_NORTH_AMERICA").asString(), *mod);
			m->setId(sg->getId("ALIEN_MISSIONS"));
			sg->getAlienMissions().push_back(m);

			Ufo* u = new Ufo(ufoRule, sg->getId("STR_UFO_UNIQUE"));
			u->setMissionInfo(m, traj);
			u->setId(sg->getId("STR_UFO"));
			// sitting on the base, already heading for it -> arrival fires immediately
			u->setLongitude(target->getLongitude());
			u->setLatitude(target->getLatitude());
			u->setAltitude("STR_VERY_LOW");
			u->setDetected(true);
			u->setStatus(Ufo::FLYING);
			u->setSpeed(req.get("speed", 1).asInt());
			u->setDestination(target);
			target->setRetaliationTarget(true);
			sg->getUfos()->push_back(u);
			resp["ufo_id"] = u->getId();
			resp["base"] = target->getName();
			resp["ok"] = true;
		}
	}
	else if (cmd == "host_base_damaged")
	{
		// Drive the MISSILE-bombardment outcome (facilities lost, base survives, NO
		// battle) and its Shared/Separate authoritative broadcast. Base::damageFacilities() only does anything
		// for a UFO with missilePower > 0, and no vanilla ruleset defines one, so the
		// damage itself is simulated here; what is under test is that the host's
		// resulting layout reaches the replica.
		SavedGame* sg = _game->getSavedGame();
		Base* target = nullptr;
		const std::string wantedBase = req.get("base", "").asString();
		if (sg)
			for (auto* b : *sg->getBases())
				if ((wantedBase.empty() && !b->_isForeignBase && !b->_coopIcon)
					|| (!wantedBase.empty() && b->getName() == wantedBase))
				{ target = b; break; }
		if (!target) resp["error"] = "no target base";
		else
		{
			int want = req.get("count", 1).asInt();
			int removed = 0;
			auto* facs = target->getFacilities();
			for (auto it = facs->end(); it != facs->begin() && removed < want; )
			{
				--it;
				if ((*it)->getRules()->isLift()) continue;
				delete *it;
				it = facs->erase(it);
				++removed;
			}
			target->cleanupDefenses(true);
			SharedEcon::hostBaseDamaged(_game, target, nullptr, Json::Value());
			resp["removed"] = removed;
			resp["facilities"] = (int)facs->size();
			resp["ok"] = true;
		}
	}
	else if (cmd == "ufo_alert")
	{
		// Reproduce a native UFO detection on THIS machine, so every player gets the
		// new-UFO alert and not just the host. Building a UfoDetectedState is exactly
		// what the geoscape sim does when a UFO is first detected, and its ctor
		// broadcasts the reliable "ufo_popup" packet (type, race, ufo_id,
		// hyperDetected) to the peer - the SHARED host's one shared sim detecting a
		// UFO must alert every player. Picks the detected UFO with display id
		// `ufo_id`, or the first detected UFO (spawn one first). `hyperwave` (default:
		// the UFO's current flag) is stored on the UFO, as the sim does for a
		// hyper-wave detection, and builds the window with or without the hyper-wave
		// details. Construct + delete: the ctor's broadcast is the point.
		GeoscapeState* gs = findState<GeoscapeState>(_game);
		SavedGame* sg = _game->getSavedGame();
		Ufo* u = nullptr;
		int wantUfo = req.get("ufo_id", -1).asInt();
		if (sg)
			for (auto* x : *sg->getUfos())
				if (x->getDetected() && (wantUfo < 0 || x->getId() == wantUfo)) { u = x; break; }
		if (!gs)
			resp["error"] = "no GeoscapeState";
		else if (!u)
			resp["error"] = "no detected ufo (spawn_ufo first)";
		else
		{
			const bool hyperwave = req.get("hyperwave", u->getHyperDetected()).asBool();
			u->setHyperDetected(hyperwave);
			UfoDetectedState* ud = new UfoDetectedState(u, gs, true, hyperwave, false);
			delete ud; // the ctor already broadcast ufo_popup {type, race, ufo_id, hyperDetected}
			resp["type"] = u->getRules()->getType();
			resp["race"] = u->getAlienRace();
			resp["ufo_id"] = u->getId();
			resp["hyperDetected"] = hyperwave;
			resp["ok"] = true;
		}
	}
	else if (cmd == "spawn_alien_base")
	{
		// Create an alien base in the world. Call on BOTH machines so the shared world
		// holds the same id (the SHARED id counter stays in lock-step).
		SavedGame* sg = _game->getSavedGame();
		if (!sg) resp["error"] = "no saved game";
		else
		{
			AlienBase* ab = new AlienBase(_game->getMod()->getDeployment("STR_ALIEN_BASE_ASSAULT", false),
				sg->getMonthsPassed() < 0 ? 0 : sg->getMonthsPassed());
			ab->setId(sg->getId("STR_ALIEN_BASE"));
			ab->setLongitude(req.get("lon", 0.0).asDouble());
			ab->setLatitude(req.get("lat", 0.0).asDouble());
			ab->setDiscovered(false);
			if (req.isMember("race")) ab->setAlienRace(req["race"].asString()); // coop (TEST-ONLY): a race the landing can generate with
			sg->getAlienBases()->push_back(ab);
			resp["alien_base_id"] = ab->getId();
			resp["ok"] = true;
		}
	}
	else if (cmd == "alien_base_state")
	{
		SavedGame* sg = _game->getSavedGame();
		Json::Value arr(Json::arrayValue);
		if (sg)
			for (auto* ab : *sg->getAlienBases())
			{
				Json::Value j;
				j["id"] = ab->getId();
				j["discovered"] = ab->isDiscovered();
				j["coopId"] = ab->_coop_alienbase_id; // coop: read-only probe fields
				j["coop"] = ab->_coop;
				j["race"] = ab->getAlienRace();
				j["deployment"] = ab->getDeployment()->getType();
				j["startMonth"] = ab->getStartMonth();
				j["inBattlescape"] = ab->isInBattlescape();
				arr.append(j);
			}
		resp["alienBases"] = arr;
		resp["ok"] = true;
	}
	else if (cmd == "host_alien_base_found")
	{
		// Host-authoritative discovery, exactly as time1Month/time1Day do it.
		SavedGame* sg = _game->getSavedGame();
		int id = req.get("alien_base_id", -1).asInt();
		AlienBase* found = nullptr;
		if (sg)
			for (auto* ab : *sg->getAlienBases())
				if (ab->getId() == id) { found = ab; break; }
		if (!found) resp["error"] = "alien base id not found";
		else
		{
			found->setDiscovered(true);
			SharedEcon::hostAlienBaseFound(_game, found);
			resp["ok"] = true;
		}
	}
	else if (cmd == "main_menu_new_game")
	{
		// Open the New Game mode popup (SOLO / CO-OP SHARED / CO-OP SEPARATE) exactly as
		// clicking the main menu's New Game button does, for layout screenshots.
		MainMenuState* mm = findState<MainMenuState>(_game);
		if (!mm) resp["error"] = "no MainMenuState";
		else { mm->btnNewGameClick(nullptr); resp["ok"] = true; }
	}
	else if (cmd == "shared_alert")
	{
		// Drive the generic SHARED alert lane exactly as the host's geoscape sim does
		// (SharedEcon::hostAlert). Only the host runs that sim, so this is how a test proves
		// an informational popup actually reaches the frozen replica.
		// Params: cls (dialog class), msg, craft_id (+ craft_type: ids count per type), names[], ids[], flag.
		std::vector<std::string> alertNames;
		for (const auto& n : req["names"]) alertNames.push_back(n.asString());
		std::vector<int> alertIds;
		for (const auto& i : req["ids"]) alertIds.push_back(i.asInt());
		Base* alertBase = nullptr;
		if (_game->getSavedGame())
			for (auto* b : *_game->getSavedGame()->getBases())
				if (!b->_isForeignBase && !b->_coopIcon) { alertBase = b; break; }
		SharedEcon::hostAlert(_game, req.get("cls", "").asString(),
			req.get("msg", "").asString(), alertBase,
			req.get("craft_id", -1).asInt(), alertNames, alertIds,
			req.get("flag", false).asBool(), req.get("rows", Json::Value()), Json::Value(),
			req.get("craft_type", "").asString());
		resp["ok"] = true;
	}
	else if (cmd == "items_arriving_goto")
	{
		// Repro for the SHARED "ordered soldiers arrive" crash (host orders
		// soldiers in a shared base -> the 2nd player crashes on arrival). On a
		// replica the ItemsArrivingState is raised via SharedEcon::hostAlert and its
		// _base is null (the replica's own transfers are frozen, so the ctor finds
		// no hour-0 transfer). Fire the REAL "Go to Base" path; pre-fix this built
		// BasescapeState(nullptr) and faulted in the ctor's coop block.
		if (auto* ia = topState<ItemsArrivingState>(_game))
		{
			ia->harnessGotoBase();
			resp["ok"] = true;
		}
		else
		{
			resp["error"] = "ItemsArrivingState not on top";
		}
	}
	else if (cmd == "items_arriving_rows")
	{
		// Read the arrival popup's displayed row labels (owner-prefixed) plus this
		// machine's seat and the shared player roster, for the arrival owner-label test.
		if (auto* ia = topState<ItemsArrivingState>(_game))
		{
			Json::Value arr(Json::arrayValue);
			for (const auto& s : ia->harnessRows())
				arr.append(s);
			resp["rows"] = arr;
			resp["localSeat"] = connectionTCP::localSeat();
			Json::Value players(Json::arrayValue);
			if (_game->getSavedGame())
				for (const auto& p : _game->getSavedGame()->getCoopPlayers())
					players.append(p);
			resp["coopPlayers"] = players;
			resp["ok"] = true;
		}
		else
		{
			resp["error"] = "ItemsArrivingState not on top";
		}
	}
	else if (cmd == "spawn_craft")
	{
		// Add a fully-armed craft (e.g. STR_INTERCEPTOR) to the requested base,
		// or to the first own base when no base name is supplied.
		// The coop start base only has an unarmed transport, so REARMING and
		// UFO-interception status tests need a combat craft. Params: type
		// (RuleCraft), weapon (RuleCraftWeapon to mount on every hardpoint).
		SavedGame* sg = _game->getSavedGame();
		Mod* mod = _game->getMod();
		const RuleCraft* rule = mod->getCraft(req.get("type", "").asString(), false);
		const std::string requestedBase = req.get("base", "").asString();
		Base* base = nullptr;
		if (sg)
			for (auto* b : *sg->getBases())
				if (requestedBase.empty() ? !b->_isForeignBase : b->getName() == requestedBase)
				{ base = b; break; }
		if (!sg) resp["error"] = "no saved game";
		else if (!rule) resp["error"] = "unknown craft type";
		else if (!base) resp["error"] = requestedBase.empty() ? "no own base" : "base not found";
		else
		{
			Craft* craft = new Craft(rule, base, sg->getId(rule->getType()));
			craft->setFuel(craft->getFuelMax());
			RuleCraftWeapon* cwRule = const_cast<RuleCraftWeapon*>(
				mod->getCraftWeapon(req.get("weapon", "STR_STINGRAY").asString(), false));
			if (cwRule)
				// The Craft ctor pre-fills getWeapons() null slots; mount INTO
				// them (a push_back would leave the first slots empty - the
				// dogfight only scans the first rule->getWeapons() slots).
				for (size_t i = 0; i < craft->getWeapons()->size(); ++i)
					if (!craft->getWeapons()->at(i))
						craft->getWeapons()->at(i) = new CraftWeapon(cwRule, cwRule->getAmmoMax());
			craft->checkup(); // -> STR_READY
			base->getCrafts()->push_back(craft);
			resp["craft_id"] = craft->getId();
			resp["weapons"] = (int)craft->getWeapons()->size();
			resp["ok"] = true;
		}
	}
	else if (cmd == "spawn_soldier")
	{
		// Deterministic test setup for campaigns whose starting faction has no
		// roster yet. The caller invokes this on both peers; mission launch and
		// battle resolution still use the real game paths.
		SavedGame* sg = _game->getSavedGame();
		Mod* mod = _game->getMod();
		const std::string baseName = req.get("base", "").asString();
		const std::string type = req.get("type", "").asString();
		const int owner = req.get("owner", 0).asInt();
		Base* base = nullptr;
		if (sg)
			for (auto* candidate : *sg->getBases())
				if (candidate->getName() == baseName) { base = candidate; break; }
		RuleSoldier* rule = mod ? mod->getSoldier(type, false) : nullptr;
		if (!sg) resp["error"] = "no saved game";
		else if (!base) resp["error"] = "base not found";
		else if (!rule) resp["error"] = "unknown soldier type";
		else
		{
			// <count> (default 1) spawns that many in one frame, so a test can
			// grow the world without the checksum seeing it half-built.
			const int count = std::max(1, req.get("count", 1).asInt());
			for (int i = 0; i < count; ++i)
			{
				Soldier* soldier = mod->genSoldier(sg, rule, 0);
				soldier->setOwnerPlayerId(owner);
				soldier->setCoop(owner);
				base->getSoldiers()->push_back(soldier);
				resp["soldier_id"] = soldier->getId();
			}
			resp["ok"] = true;
		}
	}
	else if (cmd == "set_soldier_stat")
	{
		// Sets one current stat of one soldier on THIS machine only, e.g. to make a
		// replica's soldier differ from the host's. Params: base, id (soldier id),
		// stat (tu, stamina, health, bravery, reactions, firing, throwing, strength,
		// psiStrength, psiSkill, melee, mana), value.
		static const std::map<std::string, UnitStats::Ptr> fields = {
			{"tu", &UnitStats::tu}, {"stamina", &UnitStats::stamina},
			{"health", &UnitStats::health}, {"bravery", &UnitStats::bravery},
			{"reactions", &UnitStats::reactions}, {"firing", &UnitStats::firing},
			{"throwing", &UnitStats::throwing}, {"strength", &UnitStats::strength},
			{"psiStrength", &UnitStats::psiStrength}, {"psiSkill", &UnitStats::psiSkill},
			{"melee", &UnitStats::melee}, {"mana", &UnitStats::mana},
		};
		SavedGame* sg = _game->getSavedGame();
		const std::string baseName = req.get("base", "").asString();
		const int id = req.get("id", -1).asInt();
		auto field = fields.find(req.get("stat", "").asString());
		Soldier* soldier = nullptr;
		if (sg)
			for (auto* base : *sg->getBases())
				if (base->getName() == baseName)
					for (auto* candidate : *base->getSoldiers())
						if (candidate->getId() == id) { soldier = candidate; break; }
		if (!soldier) resp["error"] = "soldier not found";
		else if (field == fields.end()) resp["error"] = "unknown stat";
		else
		{
			soldier->getCurrentStatsEditable()->*(field->second)
				= (UnitStats::Type)req.get("value", 0).asInt();
			resp["ok"] = true;
		}
	}
	else if (cmd == "force_soldier_craft")
	{
		// Lock-step fixture setup without opening CraftSoldiersState/CoopState.
		// Use on both peers before exercising the real mission-entry path.
		SavedGame* sg = _game->getSavedGame();
		const std::string baseName = req.get("base", "").asString();
		const std::string craftType = req.get("craft_type", "").asString();
		const int craftId = req.get("craft_id", -1).asInt();
		const int soldierId = req.get("soldier_id", -1).asInt();
		Base* base = nullptr;
		Craft* craft = nullptr;
		Soldier* soldier = nullptr;
		if (sg)
			for (auto* candidate : *sg->getBases())
				if (candidate->getName() == baseName) { base = candidate; break; }
		if (base)
		{
			for (auto* candidate : *base->getCrafts())
				if (candidate->getId() == craftId
					&& (craftType.empty() || candidate->getRules()->getType() == craftType))
				{ craft = candidate; break; }
			for (auto* candidate : *base->getSoldiers())
				if (candidate->getId() == soldierId) { soldier = candidate; break; }
		}
		if (!sg) resp["error"] = "no saved game";
		else if (!base) resp["error"] = "base not found";
		else if (!craft) resp["error"] = "craft not found";
		else if (!soldier) resp["error"] = "soldier not found";
		else
		{
			soldier->setCraft(craft);
			resp["ok"] = true;
		}
	}
	else if (cmd == "move_ufo")
	{
		// Teleport an existing UFO to lon/lat (radians). Used to prove a peer
		// craft live-tracks a MOVING coop UFO: move the host's UFO and the
		// client mirror (and any craft bound to it) follows via target_positions.
		// Target by cross-instance coop id (coop_id) or local id (ufo_id).
		SavedGame* sg = _game->getSavedGame();
		int coopId = req.get("coop_id", -1).asInt();
		int id = req.get("ufo_id", -1).asInt();
		Ufo* target = nullptr;
		if (sg)
			for (auto* u : *sg->getUfos())
				if ((coopId != -1 && u->getCoopUfoId() == coopId) || (id != -1 && u->getId() == id))
				{ target = u; break; }
		if (!sg) resp["error"] = "no saved game";
		else if (!target) resp["error"] = "no matching ufo";
		else
		{
			target->setLongitude(req.get("lon", target->getLongitude()).asDouble());
			target->setLatitude(req.get("lat", target->getLatitude()).asDouble());
			resp["lon"] = target->getLongitude();
			resp["lat"] = target->getLatitude();
			resp["ok"] = true;
		}
	}
	else if (cmd == "geo_run")
	{
		// Advance geoscape time while auto-draining event popups, until a stop
		// condition or a game-time budget. Requires GeoscapeState on top after
		// draining. Params: speed (0..5 idx), until (one of: minutes:<n>,
		// craft_status:<STR_key>, craft_dest:<kind>, at_base), max_minutes.
		// NOTE: real advancing happens across pump() frames; this handler sets
		// up the run and reports readiness. The driver polls geo_state between
		// geo_run calls. Here we just (a) enable host-only time so the client
		// mirrors, (b) select the requested speed, (c) drain any popup now.
		GeoscapeState* gs = findState<GeoscapeState>(_game);
		// Drain a single blocking popup if present (driver calls repeatedly).
		State* top = topState<State>(_game);
		bool drained = false;
		if (top && !dynamic_cast<GeoscapeState*>(top)
		    && !dynamic_cast<BattlescapeState*>(top)
		    && !testServerRestreamOwned(top))
		{
			if (auto* ev = dynamic_cast<GeoscapeEventState*>(top)) { ev->btnOkClick(nullptr); drained = true; }
			else if (dynamic_cast<ArticleState*>(top)) { _game->popState(); drained = true; }
			else if (auto* mr = dynamic_cast<MonthlyReportState*>(top)) { mr->btnOkClick(nullptr); drained = true; }
			else if (auto* md = dynamic_cast<MissionDetectedState*>(top)) { md->btnCancelClick(nullptr); drained = true; }
			// A craft reaching a site pops ConfirmLanding; decline it so the
			// craft stays airborne (status tests never enter the battle).
			else if (auto* cl = dynamic_cast<ConfirmLandingState*>(top)) { cl->btnNoClick(nullptr); drained = true; }
			else { _game->popState(); drained = true; }
		}
		resp["drained"] = drained;
		if (testServerRestreamOwned(top)) resp["refused"] = "restream";
		resp["topType"] = top ? typeid(*top).name() : "none";
		if (gs)
		{
			// Coop time only advances when BOTH players hold the same speed;
			// the driver calls geo_run on host AND client each tick, so just
			// select the requested speed here (no host-only override, which
			// stalls the peer's clock).
			gs->setTimeSpeedIndex(req.get("speed", 1).asInt());
			resp["ok"] = true;
		}
		else
		{
			resp["error"] = "no GeoscapeState (in popup/battle?)";
		}
	}
	else if (cmd == "geo_craft_buttons")
	{
		// Control-guard check: build the geoscape craft dialog for a craft and
		// report whether the command buttons (Return to base / Select target /
		// Patrol) are shown. A peer's coop craft must NOT show them, so a
		// non-owning player cannot redirect another player's ship. Params:
		// craft_id, coop (which copy to match - own=false, peer mirror=true).
		int craftId = req.get("craft_id", -1).asInt();
		bool wantCoop = req.get("coop", false).asBool();
		std::string baseName = req.get("base", "").asString();
		SavedGame* sg = _game->getSavedGame();
		Craft* craft = nullptr;
		if (sg)
			for (auto* b : *sg->getBases())
			{
				if (!baseName.empty() && b->getName() != baseName) continue;
				for (auto* c : *b->getCrafts())
					if (c->getId() == craftId && c->coop == wantCoop) { craft = c; break; }
				if (craft) break;
			}
		GeoscapeState* geo = findState<GeoscapeState>(_game);
		if (!craft) resp["error"] = "no matching craft";
		else if (!geo) resp["error"] = "no geoscape";
		else
		{
			// Built but not pushed: the ctor configures button visibility (the
			// guard), which is all we read; then discard it.
			GeoscapeCraftState* gcs = new GeoscapeCraftState(craft, geo->getGlobe(), nullptr, false);
			resp["coop"] = craft->coop;
			resp["buttons_visible"] = gcs->testControlButtonsVisible();
			delete gcs;
			resp["ok"] = true;
		}
	}
	else if (cmd == "geo_craft_route_visibility")
	{
		const std::string baseName = req.get("base", "").asString();
		const int craftId = req.get("craft_id", -1).asInt();
		SavedGame* sg = _game->getSavedGame();
		GeoscapeState* geo = findState<GeoscapeState>(_game);
		Craft* craft = nullptr;
		if (sg)
			for (Base* base : *sg->getBases())
			{
				if (!baseName.empty() && base->getName() != baseName) continue;
				for (Craft* candidate : *base->getCrafts())
					if (candidate->getId() == craftId) { craft = candidate; break; }
				if (craft) break;
			}
		Waypoint* waypoint = craft ? dynamic_cast<Waypoint*>(craft->getDestination()) : nullptr;
		if (!geo) resp["error"] = "no geoscape";
		else if (!craft) resp["error"] = "no matching craft";
		else if (!waypoint) resp["error"] = "craft has no waypoint destination";
		else
		{
			resp["flightVisible"] = geo->getGlobe()->isCraftFlightVisible(craft);
			resp["waypointVisible"] = geo->getGlobe()->isWaypointVisible(waypoint);
			resp["ok"] = true;
		}
	}
	else if (cmd == "craft_order")
	{
		// Drive the REAL craft-command screens - in a SHARED campaign
		// their branches submit shared_cmds (craft_launch/craft_retarget/
		// craft_return/craft_patrol); SEPARATE/solo take the vanilla paths.
		// Params: order = "target" (with ufo_id | site_id | lon+lat) |
		// "return" | "patrol"; craft_id (+ optional craft_type).
		SavedGame* sg = _game->getSavedGame();
		GeoscapeState* geo = findState<GeoscapeState>(_game);
		int craftId = req.get("craft_id", -1).asInt();
		std::string craftType = req.get("craft_type", "").asString();
		Craft* craft = nullptr;
		if (sg)
		{
			for (auto* b : *sg->getBases())
			{
				for (auto* c : *b->getCrafts())
					if (!c->coop && c->getId() == craftId
						&& (craftType.empty() || c->getRules()->getType() == craftType))
					{ craft = c; break; }
				if (craft) break;
			}
		}
		std::string order = req.get("order", "target").asString();
		if (!sg) resp["error"] = "no saved game";
		else if (!geo) resp["error"] = "no geoscape";
		else if (!craft) resp["error"] = "no matching craft";
		else if (order == "return" || order == "patrol")
		{
			// The REAL geoscape craft dialog: its handler pops itself (net 0).
			GeoscapeCraftState* gcs = new GeoscapeCraftState(craft, geo->getGlobe(), nullptr, false);
			_game->pushState(gcs);
			if (order == "return") gcs->btnBaseClick(nullptr);
			else gcs->btnPatrolClick(nullptr);
			resp["ok"] = true;
		}
		else
		{
			Target* target = nullptr;
			if (req.isMember("ufo_id"))
			{
				int id = req["ufo_id"].asInt();
				for (auto* u : *sg->getUfos()) if (u->getId() == id) { target = u; break; }
			}
			else if (req.isMember("site_id"))
			{
				// optional site_type (marker name): site ids are counted per marker name
				int id = req["site_id"].asInt();
				const std::string siteType = req.get("site_type", "").asString();
				for (auto* ms : *sg->getMissionSites())
					if (ms->getId() == id && (siteType.empty() || ms->getType() == siteType)) { target = ms; break; }
			}
			else if (req.isMember("lon") && req.isMember("lat"))
			{
				// A fresh waypoint (id 0), exactly what SelectDestinationState
				// hands to ConfirmDestinationState; the confirm handler owns it.
				Waypoint* w = new Waypoint();
				w->setLongitude(req["lon"].asDouble());
				w->setLatitude(req["lat"].asDouble());
				target = w;
			}
			if (!target)
			{
				resp["error"] = "no matching target";
			}
			else
			{
				// Real screens: a filler InterceptState absorbs the SECOND
				// popState of ConfirmDestinationState::btnOkClick (vanilla
				// pops the destination-selection screen underneath it).
				_game->pushState(new InterceptState(geo->getGlobe(), false, nullptr, nullptr));
				ConfirmDestinationState* cds =
					new ConfirmDestinationState(std::vector<Craft*>{ craft }, target);
				_game->pushState(cds);
				cds->btnOkClick(nullptr);
				resp["ok"] = true;
			}
		}
	}
	else if (cmd == "start_test_dogfight")
	{
		// Deterministic Separate/Shared UI regression setup: put a real craft/UFO
		// pair straight into GeoscapeState's normal DogfightState lane. This avoids
		// a short scout fight opening and ending between two harness polls.
		SavedGame* sg = _game->getSavedGame();
		GeoscapeState* geo = findState<GeoscapeState>(_game);
		int craftId = req.get("craft_id", -1).asInt();
		int ufoId = req.get("ufo_id", -1).asInt();
		std::string baseName = req.get("base", "").asString();
		std::string craftType = req.get("craft_type", "").asString();
		Craft* craft = nullptr;
		Ufo* ufo = nullptr;
		if (sg)
		{
			for (Base* base : *sg->getBases())
			{
				if (!baseName.empty() && base->getName() != baseName) continue;
				for (Craft* candidate : *base->getCrafts())
					if (candidate->getId() == craftId
						&& (craftType.empty() || candidate->getRules()->getType() == craftType))
					{ craft = candidate; break; }
				if (craft) break;
			}
			for (Ufo* candidate : *sg->getUfos())
				if (candidate->getId() == ufoId) { ufo = candidate; break; }
		}
		if (!geo) resp["error"] = "no geoscape";
		else if (!craft) resp["error"] = "no matching craft";
		else if (!ufo) resp["error"] = "no matching ufo";
		else
		{
			craft->setLongitude(ufo->getLongitude());
			craft->setLatitude(ufo->getLatitude());
			craft->setDestination(ufo);
			craft->setStatus("STR_OUT");
			// A held fight does not step. The fight that follows it does, and rolls no countdown of its own.
			if (req.isMember("escape_countdown")) ufo->setEscapeCountdown(req["escape_countdown"].asInt());
			geo->startSharedDogfight(craft, ufo, false, false, true);
			resp["ok"] = true;
		}
	}
	else if (cmd == "dogfight_state")
	{
		// Introspect the live dogfight list (which machine holds the
		// interactive UI - in SHARED only the initiating seat may).
		GeoscapeState* geo = findState<GeoscapeState>(_game);
		if (!geo) resp["error"] = "no geoscape";
		else
		{
			Json::Value list(Json::arrayValue);
			int visibleCount = 0;
			for (auto* df : geo->getDogfights())
			{
				Json::Value jd;
				jd["ufoId"] = df->getUfo() ? df->getUfo()->getId() : -1;
				jd["craftId"] = df->getCraft() ? df->getCraft()->getId() : -1;
				jd["craftType"] = df->getCraft() ? df->getCraft()->getRules()->getType() : "";
				jd["base"] = df->getCraft() && df->getCraft()->getBase()
					? df->getCraft()->getBase()->getName() : "";
				jd["minimized"] = df->isMinimized();
				jd["statusText"] = df->harnessStatusText();
				jd["ended"] = df->dogfightEnded();
				jd["dist"] = df->harnessCurrentDist();
				jd["targetDist"] = df->harnessTargetDist();
				jd["updates"] = df->harnessUpdateCount();
				jd["disengaging"] = df->harnessEnd();
				// Synced UFO attack-mode marker + replica flag + weapon states.
				jd["ufoStance"] = df->harnessUfoStance();
				jd["mode"] = df->harnessMode();
				jd["highlight"] = df->harnessHighlight();
				jd["litStances"] = df->harnessLitStanceCount(); // ground-truth #buttons lit
				jd["soundsPlayed"] = df->harnessSoundsPlayed(); // SFX raised on this machine
				jd["replica"] = df->isReplicaView();
				jd["visible"] = df->isLocallyVisible();
				jd["window"] = Json::Value(Json::arrayValue);
				jd["window"].append(df->harnessWindowPosition().first);
				jd["window"].append(df->harnessWindowPosition().second);
				if (df->isLocallyVisible()) ++visibleCount;
				// Full per-machine frame-agreement fields.
				jd["isReplicaView"] = df->isReplicaView();
				jd["currentDist"] = df->harnessCurrentDist();
				jd["ufoIsAttacking"] = df->isUfoAttacking();
				jd["projectileCount"] = df->harnessProjectileCount();
				jd["epoch"] = geo->harnessDogfightEpoch();
				Json::Value we(Json::arrayValue);
				for (int wi = 0; wi < df->harnessWeaponCount(); ++wi)
					we.append(df->harnessWeaponEnabled(wi));
				jd["weaponEnabled"] = we;
				list.append(jd);
			}
			resp["dogfights"] = list;
			resp["count"] = (int)geo->getDogfights().size();
			resp["visibleCount"] = visibleCount;
			resp["pending"] = (int)geo->pendingDogfightCount();
			resp["epoch"] = geo->harnessDogfightEpoch();
			resp["ok"] = true;
		}
	}
	else if (cmd == "dogfight_action")
	{
		// Drive a live fight's mode/weapon lane. Body extracted to
		// doDogfightAction() so the deep execute() if-chain stays under the C1061 nesting
		// limit; targets a specific (craft,ufo) fight when craft_id/ufo_id is given, else front().
		doDogfightAction(findState<GeoscapeState>(_game), req, resp);
	}
	else if (cmd == "set_ufo_damage")
	{
		// Seed a UFO's damage (e.g. just below the crash threshold,
		// damageMax/2, so the next cannon hit crashes it deterministically).
		SavedGame* sg = _game->getSavedGame();
		int id = req.get("ufo_id", -1).asInt();
		Ufo* ufo = nullptr;
		if (sg)
			for (auto* u : *sg->getUfos())
				if (u->getId() == id) { ufo = u; break; }
		if (!ufo) resp["error"] = "no matching ufo";
		else
		{
			ufo->setDamage(req.get("damage", 0).asInt(), _game->getMod());
			resp["damage"] = ufo->getDamage();
			resp["damageMax"] = ufo->getCraftStats().damageMax;
			resp["status"] = (int)ufo->getStatus();
			resp["ok"] = true;
		}
	}
	else if (cmd == "separate_profile_state")
	{
		SavedGame* sg = _game->getSavedGame();
		// Read the save's persisted campaign type, not the live network-session
		// flag. load_raw intentionally creates no co-op connection, but migration
		// tests still need to inspect the loaded Separate profiles.
		if (!sg || !sg->isCoopSave()
			|| sg->getCampaignType() != CoopCampaignType::Separate)
			resp["error"] = "no Separate campaign";
		else
		{
			Json::Value players(Json::arrayValue);
			for (const auto& entry : sg->getSeparateCampaign().getPlayers())
			{
				Json::Value player;
				player["name"] = entry.first;
				player["faction"] = entry.second.faction;
				player["fundsCount"] = static_cast<int>(entry.second.funds.size());
				player["funds"] = entry.second.funds.empty()
					? Json::Value::Int64(0) : Json::Value::Int64(entry.second.funds.back());
				for (const auto& status : entry.second.ufopediaRuleStatus)
					player["ufopediaRuleStatus"][status.first] = status.second;
				for (const auto& research : entry.second.completedResearch)
					player["completedResearch"].append(research);
				for (int score : entry.second.factionScores)
					player["factionScores"].append(score);
				for (const std::string& event : entry.second.generatedEvents)
					player["generatedEvents"].append(event);
				for (const auto& counter : entry.second.missionRuns)
					player["missionRuns"][counter.first] = counter.second;
				for (const auto& counter : entry.second.missionMarkers)
					player["missionMarkers"][counter.first] = counter.second;
				players.append(player);
			}
			resp["players"] = players;
			resp["worldFundsCount"] = static_cast<int>(sg->getFundsList().size());
			resp["researchSharingEnabled"] = sg->getSeparateCampaign().isResearchSharingEnabled();
			resp["differentFactions"] = sg->getSeparateCampaign().haveDifferentFactions();
			for (const std::string& faction : sg->getSeparateCampaign().getCompletedFactions())
				resp["completedFactions"].append(faction);
			for (const std::string& owner : sg->getSeparateCampaign().getPendingFactionRechecks())
				resp["pendingFactionRechecks"].append(owner);
			resp["ok"] = true;
		}
	}
	else if (cmd == "separate_final_outcome")
	{
		SavedGame* sg = _game->getSavedGame();
		const std::string owner = req.get("owner", "").asString();
		const bool victory = req.get("victory", false).asBool();
		if (!sg || !_game->getCoopMod()->isSeparateEconomy())
			resp["error"] = "no Separate campaign";
		else
		{
			resp["factionDisplayName"] = SeparateEcon::factionDisplayName(_game, owner);
			const bool globalEnding = SeparateEcon::resolveFactionFinalOutcome(
				_game, owner, victory);
			if (globalEnding)
				sg->setEnding(victory ? END_WIN : END_LOSE);
			resp["globalEnding"] = globalEnding;
			resp["ending"] = static_cast<int>(sg->getEnding());
			resp["showFactionVictoryNotice"] = victory && !globalEnding;
			if (victory && !globalEnding
				&& !sg->getSeparateCampaign().getPendingFactionRechecks().empty())
				resp["nextMissionOwner"] =
					sg->getSeparateCampaign().getPendingFactionRechecks().front();
			for (const std::string& faction : sg->getSeparateCampaign().getCompletedFactions())
				resp["completedFactions"].append(faction);
			for (const std::string& pendingOwner :
				sg->getSeparateCampaign().getPendingFactionRechecks())
				resp["pendingFactionRechecks"].append(pendingOwner);
			resp["ok"] = true;
		}
	}
	else if (cmd == "separate_faction_completion_model")
	{
		// Pure three-seat regression model. This covers the future multiplayer
		// roster case even while the normal fixture starts only two game clients.
		SeparateEcon::CampaignData model;
		std::vector<std::string> names;
		for (Json::ArrayIndex i = 0; i < req["factions"].size(); ++i)
		{
			const std::string name = "Player" + std::to_string(i + 1);
			names.push_back(name);
			model.setFaction(name, req["factions"][i].asString());
		}
		for (size_t i = 0; i < names.size() + 1; ++i)
		{
			const std::vector<std::string> asked = model.monthPlayers(names);
			resp["ownerSequence"].append(asked.empty() ? std::string() : asked.front());
		}
		for (Json::ArrayIndex i = 0; i < req["winners"].size(); ++i)
		{
			const int winner = req["winners"][i].asInt();
			if (winner >= 0 && winner < static_cast<int>(names.size()))
				model.completePlayerFaction(names[winner]);
		}
		model.queueUnfinishedFactionRechecks(names);
		// Completing one faction must not strand the campaign on disabled scripts.
		// Read the scheduler again after applying the victories to prove that only
		// unfinished factions continue receiving mission-generation turns.
		for (size_t i = 0; i < names.size() + 1; ++i)
		{
			const std::vector<std::string> asked = model.monthPlayers(names);
			resp["remainingOwnerSequence"].append(asked.empty() ? std::string() : asked.front());
		}
		resp["allCompleted"] = model.allPlayerFactionsCompleted(names);
		for (const std::string& faction : model.getCompletedFactions())
			resp["completedFactions"].append(faction);
		resp["ok"] = true;
	}
	else if (cmd == "separate_profile_set")
	{
		SavedGame* sg = _game->getSavedGame();
		const std::string playerName = req.get("player", "").asString();
		if (!sg || !_game->getCoopMod()->isSeparateEconomy())
			resp["error"] = "no Separate campaign";
		else if (std::find(sg->getCoopPlayers().begin(), sg->getCoopPlayers().end(), playerName)
			== sg->getCoopPlayers().end())
			resp["error"] = "player is not in the campaign roster";
		else
		{
			SeparateEcon::CampaignData& state = sg->getSeparateCampaign();
			if (req.isMember("faction"))
				state.setFaction(playerName, req["faction"].asString());
			if (req.isMember("research"))
				resp["researchAdded"] = state.addCompletedResearch(playerName, req["research"].asString());
			if (req.isMember("removeResearch"))
				resp["researchRemoved"] = state.removeCompletedResearch(
					playerName, req["removeResearch"].asString());
			if (req.isMember("completedResearch"))
			{
				const std::string topic = req["completedResearch"].asString();
				resp["researchCompleted"] = state.completeResearch(playerName, topic);
			}
			if (req.isMember("factionScore"))
			{
				state.ensureFactionScores(sg->getCoopPlayers(), sg->getResearchScores().size());
				state.addFactionScore(playerName, req["factionScore"].asInt());
			}
			if (req.isMember("generatedEvent"))
				state.addGeneratedEvent(playerName, req["generatedEvent"].asString());
			if (req.isMember("missionRun"))
				state.addMissionRun(playerName, req["missionRun"].asString());
			if (req.isMember("missionMarker"))
				state.addMissionMarker(playerName, req["missionMarker"].asString());
			resp["ok"] = true;
		}
	}
	else if (cmd == "separate_ufopedia_status")
	{
		SavedGame* sg = _game->getSavedGame();
		const std::string rule = req.get("rule", "STR_MEDI_KIT").asString();
		if (!sg || !sg->isCoopSave()
			|| sg->getCampaignType() != CoopCampaignType::Separate)
			resp["error"] = "no Separate campaign";
		else
		{
			if (req.isMember("status"))
				SeparateEcon::setUfopediaRuleStatus(
					_game, rule, req["status"].asInt());
			resp["localStatus"] = sg->getUfopediaRuleStatus(rule);
			Json::Value players(Json::objectValue);
			for (const auto& entry : sg->getSeparateCampaign().getPlayers())
			{
				int status = 0;
				if (sg->getSeparateCampaign().getUfopediaRuleStatus(
					entry.first, rule, status))
					players[entry.first] = status;
				else
					players[entry.first] = Json::Value(Json::nullValue);
			}
			resp["players"] = players;
			resp["ok"] = true;
		}
	}
	else if (cmd == "separate_profile_roundtrip")
	{
		SavedGame* sg = _game->getSavedGame();
		if (!sg || !_game->getCoopMod()->isSeparateEconomy())
			resp["error"] = "no Separate campaign";
		else
		{
			YAML::YamlRootNodeWriter writer;
			sg->getSeparateCampaign().save(writer);
			YAML::YamlString yaml = writer.emit();
			YAML::YamlRootNodeReader reader(yaml, "separateConHarness", false);
			SeparateEcon::CampaignData restored;
			restored.load(reader);
			Json::Value players(Json::arrayValue);
			for (const auto& entry : restored.getPlayers())
			{
				Json::Value player;
				player["name"] = entry.first;
				player["faction"] = entry.second.faction;
				for (const auto& research : entry.second.completedResearch)
					player["completedResearch"].append(research);
				for (const auto& status : entry.second.ufopediaRuleStatus)
					player["ufopediaRuleStatus"][status.first] = status.second;
				for (int score : entry.second.factionScores)
					player["factionScores"].append(score);
				for (const std::string& event : entry.second.generatedEvents)
					player["generatedEvents"].append(event);
				for (const auto& counter : entry.second.missionRuns)
					player["missionRuns"][counter.first] = counter.second;
				for (const auto& counter : entry.second.missionMarkers)
					player["missionMarkers"][counter.first] = counter.second;
				players.append(player);
			}
			resp["players"] = players;
			for (const std::string& faction : restored.getCompletedFactions())
				resp["completedFactions"].append(faction);
			for (const std::string& owner : restored.getPendingFactionRechecks())
				resp["pendingFactionRechecks"].append(owner);
			resp["serializedBytes"] = (int)yaml.yaml.size();
			resp["ok"] = true;
		}
	}
	else if (cmd == "research_gates")
	{
		// The research checks the player-facing screens use on THIS machine:
		// SavedGame::isResearched (purchase, facility, armor and other UI gates) and
		// the real Ufopaedia article availability.
		SavedGame* sg = _game->getSavedGame();
		const std::string topic = req.get("topic", "").asString();
		const std::string articleName = req.get("article", topic).asString();
		if (!sg)
			resp["error"] = "no world";
		else
		{
			if (!topic.empty())
				resp["researched"] = sg->isResearchedByName(topic);
			if (!articleName.empty())
			{
				ArticleDefinition* article = _game->getMod()->getUfopaediaArticle(articleName, false);
				resp["articleExists"] = article != nullptr;
				resp["articleAvailable"] = article ? Ufopaedia::isArticleAvailable(sg, article) : false;
			}
			resp["ok"] = true;
		}
	}
	else if (cmd == "separate_research_check")
	{
		SavedGame* sg = _game->getSavedGame();
		const std::string research = req.get("research", "").asString();
		const std::string player = req.get("player", "").asString();
		const std::string baseName = req.get("base", "").asString();
		if (!sg || !_game->getCoopMod()->isSeparateEconomy())
			resp["error"] = "no Separate campaign";
		else if (research.empty())
			resp["error"] = "research is required";
		else if (!baseName.empty())
		{
			Base* base = nullptr;
			for (auto* candidate : *sg->getBases())
				if (candidate->getName() == baseName) { base = candidate; break; }
			if (!base)
				resp["error"] = "base not found";
			else
			{
				resp["ownerPlayerName"] = base->getOwnerPlayerName();
				resp["researched"] = sg->isResearchedForBase(research, base, false);
				resp["ok"] = true;
			}
		}
		else
		{
			resp["researched"] = sg->isResearchedForPlayer(research, player, false);
			resp["ok"] = true;
		}
	}
	else if (cmd == "separate_research_side_effects")
	{
		// Exercise the real private-research completion and side-effect path. This
		// catches ownership leaks which source-shape tests and initial-tree snapshots
		// cannot observe (spawned items/events and cross-player project removal).
		SavedGame* sg = _game->getSavedGame();
		const std::string baseName = req.get("base", "").asString();
		const std::string requestedTopic = req.get("topic", "").asString();
		Base* base = nullptr;
		if (sg)
			for (Base* candidate : *sg->getBases())
				if (candidate && candidate->getName() == baseName) { base = candidate; break; }
		RuleResearch* research = requestedTopic.empty()
			? nullptr : _game->getMod()->getResearch(requestedTopic, false);
		if (!research)
			for (const auto& entry : _game->getMod()->getResearchMap())
				if (entry.second && (!entry.second->getSpawnedItem().empty()
					|| !entry.second->getSpawnedItemList().empty()))
				{
					research = entry.second;
					break;
				}
		if (!sg || !_game->getCoopMod()->isSeparateEconomy())
			resp["error"] = "no Separate campaign";
		else if (!base)
			resp["error"] = "base not found";
		else if (!research)
			resp["error"] = "no research with spawned items found";
		else
		{
			const size_t firstTransfer = base->getTransfers()->size();
			sg->addFinishedResearch(research, _game->getMod(), base, true);
			std::vector<const RuleResearch*> topics{research};
			sg->handlePrimaryResearchSideEffects(topics, _game->getMod(), base);
			Json::Value transfers(Json::arrayValue);
			for (size_t i = firstTransfer; i < base->getTransfers()->size(); ++i)
			{
				Transfer* transfer = base->getTransfers()->at(i);
				Json::Value row;
				row["ownerPlayerName"] = transfer->getOwnerPlayerName();
				row["type"] = transfer->getType();
				row["item"] = transfer->getItems() ? transfer->getItems()->getType() : "";
				row["quantity"] = transfer->getQuantity();
				transfers.append(row);
			}
			resp["topic"] = research->getName();
			resp["baseOwnerPlayerName"] = base->getOwnerPlayerName();
			resp["transfers"] = transfers;
			resp["ok"] = true;
		}
	}
	else if (cmd == "base_detect_trials")
	{
		// Exercise Base::detect directly. A schema-3 Separate foreign base must
		// use its real facilities even though _isForeignBase is true on this seat.
		SavedGame* sg = _game->getSavedGame();
		std::string baseName = req.get("base", "").asString();
		int ufoId = req.get("ufo_id", -1).asInt();
		int trials = req.get("trials", 500).asInt();
		Base* base = nullptr;
		Ufo* ufo = nullptr;
		if (sg)
		{
			for (Base* candidate : *sg->getBases())
				if (candidate->getName() == baseName) { base = candidate; break; }
			for (Ufo* candidate : *sg->getUfos())
				if (candidate->getId() == ufoId) { ufo = candidate; break; }
		}
		if (!base) resp["error"] = "base not found";
		else if (!ufo) resp["error"] = "ufo not found";
		else
		{
			int detected = 0;
			for (int i = 0; i < trials; ++i)
				if (base->detect(ufo, sg, false) != DETECTION_NONE) ++detected;
			resp["detected"] = detected;
			resp["trials"] = trials;
			resp["coopBase"] = base->_isForeignBase;
			resp["ok"] = true;
		}
	}
	else if (cmd == "intercept_list")
	{
		// The REAL InterceptState's rows - every shared base's
		// crafts must list for every player in SHARED.
		GeoscapeState* geo = findState<GeoscapeState>(_game);
		if (!geo) resp["error"] = "no geoscape";
		else
		{
			InterceptState* is = new InterceptState(geo->getGlobe(), false, nullptr, nullptr);
			Json::Value rows(Json::arrayValue);
			for (auto* c : is->harnessListedCrafts())
			{
				Json::Value jr;
				jr["craft"] = c->getName(_game->getLanguage());
				jr["craftId"] = c->getId();
				jr["type"] = c->getRules()->getType();
				jr["base"] = c->getBase()->getName();
				jr["status"] = c->getStatus();
				rows.append(jr);
			}
			delete is;
			resp["rows"] = rows;
			resp["ok"] = true;
		}
	}
	else if (cmd == "repro_craft_uaf")
	{
		// Bug #1 shim: drives the REAL Base::removePendingTransfers + the REAL
		// Transfer dtor. Mirrors createPendingTransfers (one soldier transfer
		// for the crew + one craft transfer), then runs exactly the
		// connectionTCP "transfer_completed" removal+delete sequence and checks
		// whether the kept crew's Craft* is left dangling.
		SavedGame* sg = _game->getSavedGame();
		if (!sg) { resp["error"] = "no save loaded"; }
		else {
			Base* baseFrom = nullptr;
			for (auto* b : *sg->getBases()) if (!b->_isForeignBase && !b->_coopIcon) { baseFrom = b; break; }
			if (!baseFrom) resp["error"] = "no own base";
			else if (baseFrom->getCrafts()->empty()) resp["error"] = "base has no craft";
			else if (baseFrom->getSoldiers()->empty()) resp["error"] = "base has no soldier";
			else {
				Craft* craft = baseFrom->getCrafts()->front();
				Soldier* crew = baseFrom->getSoldiers()->front();
				// SETUP FIX: strip any default crew so the transfer set is complete (else validation rejects).
				for (auto* s : *baseFrom->getSoldiers())
					if (s->getCraft() == craft && s != crew) s->setCraft(nullptr);
				crew->setCraft(craft);

				// Mirror createPendingTransfers: one soldier transfer for the crew + one craft transfer.
				std::vector<Transfer*> pending;
				Transfer* st = new Transfer(6); st->setSoldier(crew); pending.push_back(st);
				Transfer* ct = new Transfer(6); ct->setCraft(craft);  pending.push_back(ct);

				// Exactly the connectionTCP "transfer_completed" sequence:
				bool removeOk = baseFrom->removePendingTransfers(&pending);
				if (removeOk) { for (Transfer* t : pending) delete t; pending.clear(); } // dtor frees _craft

				// Detect the dangling ref WITHOUT dereferencing the freed craft:
				Craft* stored = crew->getCraft();
				bool craftStillLive = false;
				for (auto* c : *baseFrom->getCrafts()) if (c == stored) { craftStillLive = true; break; }

				resp["removeOk"] = removeOk;
				resp["crewName"] = crew->getName();
				resp["crewCraftNonNull"] = (stored != nullptr);
				resp["crewCraftDangling"] = (stored != nullptr && !craftStillLive); // TRUE == bug present
				crew->setCraft(nullptr); // repair the live instance so teardown/save is safe
				resp["ok"] = true;
			}
		}
	}
	else if (cmd == "repro_receiver_ack_gap")
	{
		// Bug #2 shim: drives the REAL onTCPMessage("transfer", ...) + the REAL
		// updateCoopTask() drain. Feeds a transfer whose base_to_id exists on no
		// base and checks the receiver does not accept+queue (and would ACK) it.
		SavedGame* sg = _game->getSavedGame();
		if (!sg || !coop) { resp["error"] = "no save/coop"; }
		else {
			int bogus = 424242;
			for (auto* b : *sg->getBases()) if (b->_coop_base_id == bogus) bogus = 424243;
			int before = 0; for (auto* b : *sg->getBases()) before += (int)b->getTransfers()->size();

			Json::Value obj;
			obj["state"] = "transfer";
			obj["base_to_id"] = bogus; obj["base_from_id"] = bogus; obj["total_funds"] = 0;
			obj["items"][0]["name"] = "STR_PISTOL_CLIP"; obj["items"][0]["amount"] = 3;
			obj["items"][0]["hour"] = 1; obj["items"][0]["type"] = 0; obj["items"][0]["craft_rule"] = "";

			coop->onTCPMessage("transfer", obj);   // real receiver: accepts (items non-empty), would ACK
			coop->updateCoopTask();                // real drain: no base matches -> silently retained

			int afterNoMatch = 0; for (auto* b : *sg->getBases()) afterNoMatch += (int)b->getTransfers()->size();

			// Prove it was accepted+queued (not rejected): give a real base the bogus id, drain again.
			Base* victim = nullptr;
			for (auto* b : *sg->getBases()) if (!b->_isForeignBase && !b->_coopIcon) { victim = b; break; }
			bool acceptedAndQueued = false;
			if (victim) {
				int vBefore = (int)victim->getTransfers()->size();
				int saved = victim->_coop_base_id; victim->_coop_base_id = bogus;
				coop->updateCoopTask();
				acceptedAndQueued = ((int)victim->getTransfers()->size() > vBefore);
				victim->_coop_base_id = saved;
			}
			resp["bogusBaseId"] = bogus;
			resp["appliedToAnyBaseWhenNoMatch"] = (afterNoMatch > before); // FALSE == silent drop
			resp["receiverAcceptedAndQueued"] = acceptedAndQueued;         // TRUE  == bug present
			resp["ok"] = true;
		}
	}
	else
	{
		return false;
	}
	return true;
}

// a TEST COMMAND created or wrote @a item on THIS machine
// (the harness applies item test commands to BOTH machines). HOST: absorbed into the
// delta snapshot, so the test write never rides a delta (no mint race, a
// one-machine poke stays hash-detectable). BOTH: registered in CoopIdMaps -
// a product item reaches the client's id map through the battle-blob load or
// the delta's own materialization, and a test-command mint bypasses both, so without
// this a later delta naming the id (a field change, its removal) could not
// resolve on the client.
static void coopLeverItemWritten(BattleItem* item)
{
	if (!item)
		return;
	CoopDelta::absorbItem(item);
	CoopIdMaps::registerItem(item);
}

// the ids SavedBattleGame::removeItem(@a item) will
// purge - the item and each ammo item loaded in it (self-references excluded).
// Read BEFORE the removal.
static std::vector<int> coopLeverRemovalIds(BattleItem* item)
{
	std::vector<int> ids;
	if (!item)
		return ids;
	ids.push_back(item->getId());
	for (int slot = 0; slot < RuleItem::AmmoSlotMax; ++slot)
	{
		BattleItem* ammo = item->getAmmoForSlot(slot);
		if (ammo && ammo != item)
			ids.push_back(ammo->getId());
	}
	return ids;
}

// a TEST HOOK removed these item ids on THIS machine.
// HOST: dropped from the delta snapshot (the removal never rides a delta).
// BOTH: forgotten by CoopIdMaps (the id is gone).
static void coopLeverItemsRemoved(const std::vector<int>& ids)
{
	for (int id : ids)
	{
		CoopDelta::absorbItemRemoved(id);
		CoopIdMaps::forget(id);
	}
}

bool TestServer::executeBattle12(const std::string& cmd, const Json::Value& req, Json::Value& resp)
{
	// Issue #74 driver set: per-instance battlescape item census + the ability to
	// arm an arbitrary unit and make it fire a specific weapon (incl. BA_LAUNCH,
	// which the generic battle_action shoot cannot express). Kept in its own
	// dispatcher so execute()'s if/else chain does not grow (MSVC C1061).
	if (cmd != "battle_items" && cmd != "battle_give" && cmd != "battle_fire"
		&& cmd != "battle_teleport" && cmd != "battle_open_inventory"
		&& cmd != "battle_close_inventory" && cmd != "battle_drop"
		&& cmd != "battle_prox" && cmd != "tile_info" && cmd != "map_tile_screen_pos"
		&& cmd != "map_tile_click_pos" && cmd != "map_tile_click"
		&& cmd != "find_doors" && cmd != "battle_close_ufo_doors"
		&& cmd != "battle_ui_press" && cmd != "tile_census" && cmd != "inventory_view" && cmd != "inventory_click"
		&& cmd != "inventory_cursor_clear" && cmd != "battle_arm_key" && cmd != "equip_layouts")
	{
		return false;
	}

	SavedGame* sg = _game->getSavedGame();
	SavedBattleGame* sbg = sg ? sg->getSavedBattle() : nullptr;
	if (!sbg)
	{
		resp["error"] = "not in battlescape";
		return true;
	}
	// Same landmine the battle_state handler carried (see the
	// note there) - SavedBattleGame::getBattleGame() dereferences _battleState
	// unconditionally (SavedBattleGame.cpp:1724-1727), so this line hard-killed
	// the process for a host parked in BriefingState (battle generated,
	// BattlescapeState not yet pushed). `tile_info`, in particular, is legitimate
	// introspection at exactly that moment.
	// getBattleState() keeps returning a screen that was popped and freed (a client's
	// battle screen under "Server connection lost", a vanilla next-stage briefing), so only a screen still on the
	// game's state stack counts (connectionTCP::isBattlescapeStateLive).
	BattlescapeState* bstate = connectionTCP::isBattlescapeStateLive(sbg->getBattleState()) ? sbg->getBattleState() : nullptr;
	BattlescapeGame* bg = bstate ? sbg->getBattleGame() : nullptr;

	auto findUnit = [&](int id) -> BattleUnit*
	{
		for (auto* u : *sbg->getUnits())
			if (u->getId() == id) return u;
		return nullptr;
	};

	if (cmd == "battle_items")
	{
		// EVERY BattleItem instance this machine knows about, with the identity
		// (id + type) the coop wire protocol matches on and the owner it hangs
		// off. Comparing the two machines' dumps is what makes an item that
		// vanishes on one side but not the other visible to a test.
		Json::Value items(Json::arrayValue);
		std::map<std::string, int> counts;
		for (auto* it : *sbg->getItems())
		{
			Json::Value ji;
			ji["id"] = it->getId();
			ji["type"] = it->getRules()->getType();
			ji["owner"] = it->getOwner() ? it->getOwner()->getId() : -1;
			ji["slot"] = it->getSlot() ? it->getSlot()->getId() : "";
			ji["isAmmo"] = it->isAmmo();
			ji["qty"] = it->getAmmoQuantity();
			ji["onTile"] = (it->getTile() != nullptr);
			// Where it lies, for the items that lie on the floor: a tile sweep
			// (checkForProximityGrenades) is scoped by position, so a test has to
			// be able to say "this item was on one of the tiles it swept".
			if (it->getTile())
			{
				Position tp = it->getTile()->getPosition();
				ji["tx"] = tp.x;
				ji["ty"] = tp.y;
				ji["tz"] = tp.z;
			}
			ji["fuse"] = it->getFuseTimer();
			// the item fields the delta carries, read-only.
			// previousOwner / unitLink (a corpse's or body's unit) as ids, -1 when
			// none. slotX/slotY only for an INV_SLOT slot: the items bucket hashes
			// them there alone, so a ground or hand item's stale x/y is
			// not state and is not reported.
			ji["previousOwner"] = it->getPreviousOwner() ? it->getPreviousOwner()->getId() : -1;
			ji["unitLink"] = it->getUnit() ? it->getUnit()->getId() : -1;
			if (it->getSlot() && it->getSlot()->getType() == INV_SLOT)
			{
				ji["slotX"] = it->getSlotX();
				ji["slotY"] = it->getSlotY();
			}
			ji["fuseEnabled"] = it->isFuseEnabled();
			// a special built-in weapon (an owner and
			// no inventory slot, BattleItem::isSpecialWeapon), read-only.
			ji["special"] = it->isSpecialWeapon();
			Json::Value am(Json::arrayValue);
			for (int s = 0; s < RuleItem::AmmoSlotMax; ++s)
			{
				BattleItem* a = it->getAmmoForSlot(s);
				if (a) am.append(a->getId());
			}
			ji["ammo"] = am;
			// A medi-kit's three charges, read-only,
			// as [painKiller, heal, stimulant] (field_poke `medikit`'s order), on
			// BT_MEDIKIT items only. The delta carries them and the items bucket
			// hashes them.
			if (it->getRules()->getBattleType() == BT_MEDIKIT)
			{
				Json::Value mk(Json::arrayValue);
				mk.append(it->getPainKillerQuantity());
				mk.append(it->getHealQuantity());
				mk.append(it->getStimulantQuantity());
				ji["medikit"] = mk;
			}
			items.append(ji);
			counts[it->getRules()->getType()]++;
		}
		Json::Value jc(Json::objectValue);
		for (const auto& kv : counts) jc[kv.first] = kv.second;
		resp["items"] = items;
		resp["counts"] = jc;
		resp["total"] = (int)sbg->getItems()->size();
		resp["ok"] = true;
	}
	else if (cmd == "battle_give")
	{
		// Arm <unit> with <item> (+ an optional <ammo> loaded into slot 0).
		// Call it on BOTH machines: nothing in the coop protocol replicates a
		// mid-battle item spawn, and the ids only line up if both sides create
		// the same items in the same order (reported back so a test can check).
		BattleUnit* unit = findUnit(req.get("unit", -1).asInt());
		const RuleItem* wrule = _game->getMod()->getItem(req.get("item", "").asString());
		if (!unit)
			resp["error"] = "no unit id";
		else if (!wrule)
			resp["error"] = "unknown item type";
		else
		{
			if (req.get("clear_hands", false).asBool())
			{
				std::vector<BattleItem*> hands;
				for (auto* bi : *unit->getInventory())
					if (bi->getSlot() && (bi->getSlot()->getId() == "STR_RIGHT_HAND"
						|| bi->getSlot()->getId() == "STR_LEFT_HAND"))
						hands.push_back(bi);
				for (auto* bi : hands)
				{
					const std::vector<int> goneIds = coopLeverRemovalIds(bi);
					sbg->removeItem(bi);
					coopLeverItemsRemoved(goneIds); // incl. its ammo ids
				}
			}
			// slot=ground: drop the item straight onto the unit's tile instead of
			// into an inventory slot. Deterministic loose items - the inventory
			// route (open + drag to ground) silently no-ops under several co-op
			// guards, so it cannot be relied on to place a known number of them.
			if (req.get("slot", "").asString() == "ground")
			{
				// optional x/y/z: any tile, not just the unit's own - a blast test
				// needs items spread over SEVERAL tiles, because explode draws one
				// damage roll per tile.
				Tile* t = unit->getTile();
				if (req.isMember("x"))
				{
					t = sbg->getTile(Position(req.get("x", 0).asInt(), req.get("y", 0).asInt(),
											  req.get("z", 0).asInt()));
				}
				BattleItem* g = t ? sbg->createItemForTile(wrule, t) : nullptr;
				if (!g)
				{
					resp["error"] = "unit has no tile";
					return true;
				}
				if (req.isMember("fuse"))
				{
					g->setFuseTimer(req["fuse"].asInt());
					g->setFuseEnabled(true);
				}
				resp["weaponId"] = g->getId();
				resp["weaponSlot"] = "STR_GROUND";
				resp["ammoId"] = -1;
				resp["ok"] = true;
				// the item counter this mint advanced
				// never rides a delta (both machines mint the same ids).
				CoopDelta::absorbBattle(sbg);
				coopLeverItemWritten(g); // the minted item
				return true;
			}

			// Explicit placement, NOT BattleUnit::addItem: the auto-loadout
			// heuristics refuse to hand a real soldier a weapon (allowAutoLoadout
			// is false for a geoscape soldier), and a test wants the item exactly
			// where it asked for it on both machines.
			RuleInventory* dest = _game->getMod()->getInventoryRightHand();
			std::string slotId = req.get("slot", "").asString();
			if (slotId == "left") dest = _game->getMod()->getInventoryLeftHand();
			else if (!slotId.empty() && slotId != "right")
				dest = _game->getMod()->getInventory(slotId, false) ? _game->getMod()->getInventory(slotId, false) : dest;

			// MINT-WHITELIST-BEGIN: sanctioned test-harness mint.
			// battle_give is a TestServer-only debug/test command that hands a
			// weapon directly to a unit for repro/fixture setup on BOTH
			// machines (test harness convenience, never real gameplay) - it is
			// not a client event applier and never runs outside OXC_TEST_PORT test
			// sessions. tools/ci/lint_no_client_mint.py whitelists everything
			// between this marker and its matching END below.
			BattleItem* w = new BattleItem(wrule, sbg->getCurrentItemId());
			// MINT-WHITELIST-END
			w->moveToOwner(unit);
			w->setSlot(dest);
			w->setSlotX(req.get("slotX", 0).asInt());
			w->setSlotY(req.get("slotY", 0).asInt());
			w->setXCOMProperty(unit->getFaction() == FACTION_PLAYER);
			sbg->getItems()->push_back(w);
			sbg->initItem(w, unit);
			if (req.isMember("fuse"))
			{
				w->setFuseTimer(req["fuse"].asInt());
				w->setFuseEnabled(true);
			}
			resp["weaponId"] = w->getId();
			resp["weaponSlot"] = w->getSlot() ? w->getSlot()->getId() : "";
			std::string ammoType = req.get("ammo", "").asString();
			resp["ammoId"] = -1;
			if (!ammoType.empty())
			{
				const RuleItem* arule = _game->getMod()->getItem(ammoType);
				if (arule)
				{
					// MINT-WHITELIST-BEGIN: sanctioned test-harness mint
					// - same battle_give command as above, minting the
					// requested ammo item for the just-given weapon.
					BattleItem* a = new BattleItem(arule, sbg->getCurrentItemId());
					// MINT-WHITELIST-END
					a->setXCOMProperty(unit->getFaction() == FACTION_PLAYER);
					sbg->getItems()->push_back(a);
					sbg->initItem(a, unit);
					w->setAmmoForSlot(0, a);
					resp["ammoId"] = a->getId();
					coopLeverItemWritten(a); // the minted ammo, as loaded
				}
			}
			resp["ok"] = true;
			CoopDelta::absorbBattle(sbg); // the item counter
			coopLeverItemWritten(w); // the minted item, as placed
		}
	}
	else if (cmd == "battle_open_inventory")
	{
		// Open <unit>'s inventory MID-BATTLE through the real button handler, so
		// the follow-up `inventory_move` runs the same Inventory::moveItem a mouse
		// drop calls - which is where the co-op mirror packet is built.
		BattleUnit* unit = findUnit(req.get("unit", -1).asInt());
		if (!unit || !bstate)
			resp["error"] = "no unit id / no BattlescapeState";
		else
		{
			sbg->setSelectedUnit(unit);
			bstate->btnInventoryClick(nullptr);
			InventoryState* inv = findState<InventoryState>(_game);
			resp["opened"] = (inv != nullptr);
			resp["ok"] = (inv != nullptr);
			if (!inv) resp["error"] = "inventory did not open (unit not playable here?)";
		}
	}
	else if (cmd == "battle_ui_press")
	{
		// press one of the
		// battlescape controls that are hard-gated, THROUGH ITS REAL HANDLER -
		// the same shape battle_open_inventory above already uses for
		// btnInventoryClick, so the gate under test is the one a mouse click
		// would hit, not a synthetic shortcut. Test-only.
		//
		// Two of the three handlers dereference their Action, which is why this
		// synthesizes a real one instead of passing nullptr:
		//   * btnZeroTUsClick calls action->getSender()->mousePress() for the
		//     button's own press animation - a throwaway InteractiveSurface with
		//     no handlers makes that an inert no-op
		//     (InteractiveSurface.cpp:250-264);
		//   * btn{Left,Right}HandItemClick asks Game::isRightClick(action), which
		//     reads action->getDetails()->button.button - so "hand_reaction"
		//     builds a RIGHT-button event, which is the branch that actually
		//     reaches toggle*HandForReactions().
		const std::string control = req.get("control", "").asString();
		if (!bstate)
		{
			resp["error"] = "battle_ui_press: no BattlescapeState";
		}
		else
		{
			SDL_Event ev;
			memset(&ev, 0, sizeof(ev));
			ev.type = SDL_MOUSEBUTTONDOWN;
			ev.button.state = SDL_PRESSED;
			ev.button.button = (control == "hand_reaction") ? SDL_BUTTON_RIGHT : SDL_BUTTON_LEFT;
			Action a(&ev, 1.0, 1.0, 0, 0);
			InteractiveSurface sender(1, 1, 0, 0);
			a.setSender(&sender);
			if (control == "abort")
			{
				bstate->btnAbortClick(&a);
				resp["ok"] = true;
			}
			else if (control == "zero_tu")
			{
				bstate->btnZeroTUsClick(&a);
				resp["ok"] = true;
			}
			else if (control == "hand_reaction")
			{
				if (req.get("hand", "right").asString() == "left")
					bstate->btnLeftHandItemClick(&a);
				else
					bstate->btnRightHandItemClick(&a);
				resp["ok"] = true;
			}
			else
			{
				resp["error"] = "battle_ui_press: unknown control (abort|zero_tu|hand_reaction)";
			}
			resp["control"] = control;
		}
	}
	else if (cmd == "battle_close_inventory")
	{
		InventoryState* inv = findState<InventoryState>(_game);
		if (!inv)
			resp["error"] = "no open InventoryState";
		else
		{
			inv->btnOkClick(nullptr);
			resp["ok"] = true;
		}
	}
	else if (cmd == "inventory_cursor_clear")
	{
		// TEST-ONLY failed-run
		// cleanup. The item on the cursor of the topmost InventoryState on the stack (on top or not) goes back
		// where it was through the force-close's own step, Inventory::setSelectedItem(0) - a pick-up is local
		// display only, the item never left its slot. No click: no Inventory::invClick() and no
		// InventoryState::updateStats(). The caller then closes the screen (battle_close_inventory).
		// Response: {ok, cleared (the item id that left the cursor, -1 = none), top (the screen is the top state)}.
		InventoryState* invState = findState<InventoryState>(_game);
		Inventory* invSurf = nullptr;
		if (invState)
		{
			for (auto* s : invState->getSurfaces())
			{
				if (auto* i = dynamic_cast<Inventory*>(s)) { invSurf = i; break; }
			}
		}
		if (!invSurf)
		{
			resp["error"] = "inventory_cursor_clear: no InventoryState";
		}
		else
		{
			BattleItem* cursorItem = invSurf->getSelectedItem();
			resp["cleared"] = cursorItem ? cursorItem->getId() : -1;
			resp["top"] = (!_game->getStates().empty() && _game->getStates().back() == invState);
			if (cursorItem)
				invSurf->setSelectedItem(0);
			resp["ok"] = true;
		}
	}
	else if (cmd == "battle_arm_key")
	{
		// TEST-ONLY - arm ONE in-game key press for the first
		// pump pass where the battle's side is `side` and the top state is a BattlescapeState (armKeyTick, above
		// TestServer::pump). {key (SDL sym), side (faction int), timeoutMs (default 10000)}. Re-arming replaces
		// the record. Response: {ok, armed, frame (the pump pass count now)}; the record is event_state `armKey`.
		g_armKey = armKeyZeros();
		g_armKeyKey = req.get("key", -1).asInt();
		g_armKeySide = req.get("side", -1).asInt();
		g_armKeyDeadline = SDL_GetTicks() + (Uint32)req.get("timeoutMs", 10000).asInt();
		g_armKeyArmed = g_armKeyKey >= 0 && g_armKeySide >= 0;
		g_armKeyWatch = false;
		g_armKeyNeedTopAfter = false;
		g_armKey["armed"] = g_armKeyArmed;
		g_armKey["key"] = g_armKeyKey;
		g_armKey["side"] = g_armKeySide;
		if (!g_armKeyArmed)
			resp["error"] = "battle_arm_key: needs key >= 0 and side >= 0";
		else
			resp["ok"] = true;
		resp["armed"] = g_armKeyArmed;
		resp["frame"] = g_armKeyFrame;
	}
	else if (cmd == "inventory_view")
	{
		// READ-ONLY view of the mid-battle InventoryState, test-only. The Inventory
		// surface is found through the state's own surface list (getSurfaces() +
		// dynamic_cast), never a vanilla accessor. `open` = an InventoryState is on
		// the stack, `top` = it is the top state; unitId = the screen's unit (-1 =
		// none); selectedItem = the item on the cursor (-1 = none); rect = the
		// Inventory surface; slots = every inventory section of the mod as {x, y,
		// type slot|hand|ground, cells [[x, y]...]}; ground = the items on the
		// screen unit's tile with their laid-out column/row (getSlotX/Y: the
		// ground offset is 0 after an open, and no row scrolls the ground).
		InventoryState* invState = findState<InventoryState>(_game);
		Inventory* invSurf = nullptr;
		if (invState)
		{
			for (auto* s : invState->getSurfaces())
			{
				if (auto* i = dynamic_cast<Inventory*>(s)) { invSurf = i; break; }
			}
		}
		BattleUnit* invUnit = invSurf ? invSurf->getSelectedUnit() : nullptr;
		BattleItem* cursorItem = invSurf ? invSurf->getSelectedItem() : nullptr;
		resp["open"] = (invSurf != nullptr);
		resp["top"] = (invState != nullptr && !_game->getStates().empty()
			&& _game->getStates().back() == invState);
		resp["unitId"] = invUnit ? invUnit->getId() : -1;
		resp["selectedItem"] = cursorItem ? cursorItem->getId() : -1;
		Json::Value rect(Json::objectValue);
		if (invSurf)
		{
			rect["x"] = invSurf->getX(); rect["y"] = invSurf->getY();
			rect["w"] = invSurf->getWidth(); rect["h"] = invSurf->getHeight();
		}
		resp["rect"] = rect;
		Json::Value slots(Json::objectValue);
		for (const auto& kv : *_game->getMod()->getInventories())
		{
			const RuleInventory* r = kv.second;
			Json::Value js(Json::objectValue);
			js["x"] = r->getX();
			js["y"] = r->getY();
			js["type"] = (r->getType() == INV_SLOT) ? "slot" : (r->getType() == INV_HAND) ? "hand" : "ground";
			Json::Value cells(Json::arrayValue);
			for (const auto& c : *r->getSlots())
			{
				Json::Value p(Json::arrayValue);
				p.append(c.x);
				p.append(c.y);
				cells.append(p);
			}
			js["cells"] = cells;
			slots[r->getId()] = js;
		}
		resp["slots"] = slots;
		Json::Value ground(Json::arrayValue);
		if (invUnit && invUnit->getTile())
		{
			for (auto* bi : *invUnit->getTile()->getInventory())
			{
				Json::Value g(Json::objectValue);
				g["id"] = bi->getId();
				g["x"] = bi->getSlotX();
				g["y"] = bi->getSlotY();
				ground.append(g);
			}
		}
		resp["ground"] = ground;
		// coop: TEST-ONLY - drawnSlots = the soldier items the screen's last
		// drawItems() pass drew on the paperdoll (Inventory::getCoopDrawnItems(): the cursor item and every skipped item absent).
		Json::Value drawnSlots(Json::arrayValue);
		if (invSurf)
		{
			for (int drawnId : invSurf->getCoopDrawnItems())
				drawnSlots.append(drawnId);
		}
		resp["drawnSlots"] = drawnSlots;
		// preBattle = this screen is the pre-battle InventoryState the equip phase recorded; okPressed = the
		// flag the co-op layer last applied to its OK button's look; lineText / lineVisible = the screen's own message
		// line (the Inventory's WarningMessage): the text it holds and whether it is shown (it
		// fades 1.2 s after a show).
		resp["preBattle"] = CoopDelta::equipIsScreen(invState);
		resp["okPressed"] = CoopDelta::equipOkPressed();
		WarningMessage* line = invSurf ? invSurf->getWarning() : nullptr;
		resp["lineText"] = line ? line->getMessageText() : std::string();
		resp["lineVisible"] = line ? line->getVisible() : false;
		resp["ok"] = true;
	}
	else if (cmd == "equip_layouts")
	{
		// TEST-ONLY, read-only - the saved equipment layouts THIS machine's pre-battle bulk tools read and
		// write: the SavedGame global layout `index` (default 0; Ctrl+digit saves it, the digit applies it) and, with
		// `unit`, that unit's Soldier personal layout (keyInvSavePersonalEquipment saves it, keyInvLoadPersonalEquipment
		// applies it; null without a geoscape soldier), plus the live Options keys the screen binds to the tools. Each
		// layout item {type, slot, x, y, fuse, fixed, ammo: [the loaded ammo types]}.
		auto layoutJson = [](const std::vector<EquipmentLayoutItem*>& layout)
		{
			Json::Value arr(Json::arrayValue);
			for (const auto* li : layout)
			{
				Json::Value j(Json::objectValue);
				j["type"] = li->getItemType() ? li->getItemType()->getType() : std::string();
				j["slot"] = li->getSlot() ? li->getSlot()->getId() : std::string();
				j["x"] = li->getSlotX();
				j["y"] = li->getSlotY();
				j["fuse"] = li->getFuseTimer();
				j["fixed"] = li->isFixed();
				Json::Value am(Json::arrayValue);
				for (int s = 0; s < RuleItem::AmmoSlotMax; ++s)
					if (const RuleItem* a = li->getAmmoItemForSlot(s)) am.append(a->getType());
				j["ammo"] = am;
				arr.append(j);
			}
			return arr;
		};
		const int index = req.get("index", 0).asInt();
		if (index < 0 || index >= SavedGame::MAX_EQUIPMENT_LAYOUT_TEMPLATES)
		{
			resp["error"] = "equip_layouts: index out of range";
			return true;
		}
		resp["index"] = index;
		resp["global"] = layoutJson(*sg->getGlobalEquipmentLayout(index));
		resp["globalArmor"] = sg->getGlobalEquipmentLayoutArmor(index);
		resp["globalName"] = sg->getGlobalEquipmentLayoutName(index); // the slot's name, read-only
		if (req.isMember("unit"))
		{
			BattleUnit* u = findUnit(req.get("unit", -1).asInt());
			Soldier* s = u ? u->getGeoscapeSoldier() : nullptr;
			resp["unit"] = req.get("unit", -1).asInt();
			resp["soldier"] = (s != nullptr);
			resp["personal"] = s ? layoutJson(*s->getPersonalEquipmentLayout()) : Json::Value();
			resp["personalArmor"] = (s && s->getPersonalEquipmentArmor()) ? s->getPersonalEquipmentArmor()->getType() : std::string();
		}
		Json::Value keys(Json::objectValue);
		keys["keyInvCreateTemplate"] = (int)Options::keyInvCreateTemplate;
		keys["keyInvApplyTemplate"] = (int)Options::keyInvApplyTemplate;
		keys["keyInvClear"] = (int)Options::keyInvClear;
		keys["keyInvAutoEquip"] = (int)Options::keyInvAutoEquip;
		keys["keyInvSavePersonalEquipment"] = (int)Options::keyInvSavePersonalEquipment;
		keys["keyInvLoadPersonalEquipment"] = (int)Options::keyInvLoadPersonalEquipment;
		resp["keys"] = keys;
		// TEST-ONLY, read-only - the
		// live Options THIS machine's layout saves read: vanilla's personal-save armor option (btnCreatePersonalTemplateClick
		// keeps the unit's armor with the layout when it is on) and the key that opens the save dialog (InventorySaveState,
		// whose SAVE+ button is the one global save WITH armor). Outside `keys`: those six are the bulk tools' keys.
		resp["personalLayoutIncludingArmor"] = Options::oxcePersonalLayoutIncludingArmor;
		resp["keyInventorySave"] = (int)Options::keyInventorySave;
		resp["ok"] = true;
	}
	else if (cmd == "inventory_click")
	{
		// A REAL click on the TOP InventoryState, test-only -
		// click_widget's recipe (SDL down/up through Game::run; window px = base x
		// scale + black band) at a point computed from the inventory rules:
		//   {slot, x, y}: an INV_SLOT / INV_GROUND cell at slot.x + x*16 + w*8,
		//     slot.y + y*16 + h*8, (w, h) = the cursor item's size or (1, 1) with
		//     none: the footprint centre puts the dragged item's top-left on cell
		//     (x, y) (Inventory::mouseClick's drop cell). A hand uses its box's
		//     top-left cell (x, y ignored).
		//   {widget: paperdoll|unload}: the rect centre of the state's interactive
		//     surface with that rect (RuleInventory::PAPERDOLL_X/Y/W/H; the UNLOAD
		//     button's 288,32,32,25, InventoryState.cpp _btnUnload).
		// Optional button (left|right|middle) and mod (ctrl|shift|alt|none: SDL's
		// latched modifier state, exactly as inject_input; the caller clears it
		// with inject_input kind modstate mod none).
		InventoryState* invState = topState<InventoryState>(_game);
		Inventory* invSurf = nullptr;
		if (invState)
		{
			for (auto* s : invState->getSurfaces())
			{
				if (auto* i = dynamic_cast<Inventory*>(s)) { invSurf = i; break; }
			}
		}
		double bx = 0.0, by = 0.0;
		bool havePoint = false;
		const std::string widget = req.get("widget", "").asString();
		if (!invSurf)
		{
			resp["error"] = "inventory_click: no InventoryState on top";
		}
		else if (!widget.empty())
		{
			int rx = -1, ry = -1, rw = 0, rh = 0;
			if (widget == "paperdoll")
			{
				rx = RuleInventory::PAPERDOLL_X; ry = RuleInventory::PAPERDOLL_Y;
				rw = RuleInventory::PAPERDOLL_W; rh = RuleInventory::PAPERDOLL_H;
			}
			else if (widget == "unload")
			{
				rx = 288; ry = 32; rw = 32; rh = 25;
			}
			// the ctor rects of InventoryState's OK, PREV, NEXT and the two template buttons (InventoryState.cpp :124-:126,
			// :131-:132 with _templateBtnX 288, _createTemplateBtnY 90, _applyTemplateBtnY 113; xcom1's `inventory`
			// interface overrides none of them). A real click, the same recipe as above.
			else if (widget == "ok")
			{
				rx = 237; ry = 1; rw = 35; rh = 22;
			}
			else if (widget == "prev")
			{
				rx = 273; ry = 1; rw = 23; rh = 22;
			}
			else if (widget == "next")
			{
				rx = 297; ry = 1; rw = 23; rh = 22;
			}
			else if (widget == "create_template")
			{
				rx = 288; ry = 90; rw = 32; rh = 22;
			}
			else if (widget == "apply_template")
			{
				rx = 288; ry = 113; rw = 32; rh = 22;
			}
			Surface* hit = nullptr;
			for (auto* s : invState->getSurfaces())
			{
				if (!s || !dynamic_cast<InteractiveSurface*>(s) || dynamic_cast<Inventory*>(s)) continue;
				if (s->getX() == rx && s->getY() == ry && s->getWidth() == rw && s->getHeight() == rh)
				{
					hit = s;
					break;
				}
			}
			if (rw == 0)
				resp["error"] = "inventory_click: unknown widget (paperdoll|unload|ok|prev|next|create_template|apply_template)";
			else if (!hit)
				resp["error"] = "inventory_click: no interactive surface with the widget's rect";
			else
			{
				bx = hit->getX() + hit->getWidth() / 2.0;
				by = hit->getY() + hit->getHeight() / 2.0;
				havePoint = true;
			}
		}
		else
		{
			const RuleInventory* slot = _game->getMod()->getInventory(req.get("slot", "").asString(), false);
			if (!slot)
			{
				resp["error"] = "inventory_click: unknown slot";
			}
			else
			{
				BattleItem* cursorItem = invSurf->getSelectedItem();
				const int w = cursorItem ? cursorItem->getRules()->getInventoryWidth() : 1;
				const int h = cursorItem ? cursorItem->getRules()->getInventoryHeight() : 1;
				const bool hand = (slot->getType() == INV_HAND);
				const int cx = hand ? 0 : req.get("x", 0).asInt();
				const int cy = hand ? 0 : req.get("y", 0).asInt();
				bx = invSurf->getX() + slot->getX() + cx * RuleInventory::SLOT_W + w * RuleInventory::SLOT_W / 2;
				by = invSurf->getY() + slot->getY() + cy * RuleInventory::SLOT_H + h * RuleInventory::SLOT_H / 2;
				havePoint = true;
				resp["cursorW"] = w;
				resp["cursorH"] = h;
			}
		}
		if (havePoint)
		{
			if (req.isMember("mod"))
			{
				const std::string modName = req.get("mod", "none").asString();
				int mods = KMOD_NONE;
				if (modName == "ctrl") mods = KMOD_LCTRL;
				else if (modName == "shift") mods = KMOD_LSHIFT;
				else if (modName == "alt") mods = KMOD_LALT;
				SDL_SetModState((SDLMod)mods);
				resp["modState"] = modName;
			}
			const std::string icButtonName = req.get("button", "left").asString();
			const Uint8 icButton = (icButtonName == "right") ? SDL_BUTTON_RIGHT
				: (icButtonName == "middle") ? SDL_BUTTON_MIDDLE : SDL_BUTTON_LEFT;
			Screen* scr = _game->getScreen();
			const int wx = (int)(bx * scr->getXScale() + scr->getCursorLeftBlackBand());
			const int wy = (int)(by * scr->getYScale() + scr->getCursorTopBlackBand());
			SDL_Event ev; memset(&ev, 0, sizeof(ev));
			ev.type = SDL_MOUSEBUTTONDOWN; ev.button.button = icButton;
			ev.button.state = SDL_PRESSED; ev.button.x = (Uint16)wx; ev.button.y = (Uint16)wy;
			SDL_PushEvent(&ev);
			memset(&ev, 0, sizeof(ev));
			ev.type = SDL_MOUSEBUTTONUP; ev.button.button = icButton;
			ev.button.state = SDL_RELEASED; ev.button.x = (Uint16)wx; ev.button.y = (Uint16)wy;
			SDL_PushEvent(&ev);
			resp["ok"] = true;
			resp["button"] = icButtonName;
			resp["baseX"] = (int)bx; resp["baseY"] = (int)by;
			resp["winX"] = wx; resp["winY"] = wy;
		}
	}
	else if (cmd == "battle_drop")
	{
		// Put loose items on the FLOOR of <x,y,z> (the tile inventory - not a
		// unit's), optionally primed. Call it on BOTH machines: no coop packet
		// replicates a mid-battle item spawn, and the ids only line up if both
		// sides create the same items in the same order.
		Tile* t = sbg->getTile(Position(req.get("x", 0).asInt(),
									   req.get("y", 0).asInt(),
									   req.get("z", 0).asInt()));
		const RuleItem* rule = _game->getMod()->getItem(req.get("item", "").asString());
		if (!t)
			resp["error"] = "no such tile";
		else if (!rule)
			resp["error"] = "unknown item type";
		else
		{
			Json::Value ids(Json::arrayValue);
			int count = req.get("count", 1).asInt();
			for (int i = 0; i < count; ++i)
			{
				BattleItem* bi = sbg->createItemForTile(rule, t);
				bi->setXCOMProperty(req.get("xcom", true).asBool());
				if (req.get("prime", false).asBool())
				{
					// What priming a grenade does: an armed fuse is the whole
					// precondition of BattleItem::fuseProximityEvent().
					bi->setFuseTimer(req.get("fuse", 0).asInt());
					bi->setFuseEnabled(true);
				}
				ids.append(bi->getId());
				coopLeverItemWritten(bi); // each minted item
			}
			resp["ids"] = ids;
			resp["ok"] = true;
			CoopDelta::absorbBattle(sbg); // the item counter
		}
	}
	else if (cmd == "battle_prox")
	{
		// Run the REAL proximity check for <unit> - the same call UnitWalkBState
		// makes after every step, including its host-side coop packet. Driving it
		// directly keeps the trigger deterministic (no pathfinding, no TU budget)
		// while still exercising the actual sender and the peer's receiver.
		BattleUnit* unit = findUnit(req.get("unit", -1).asInt());
		if (!unit || !bg)
			resp["error"] = "no unit id / no battle game";
		else
		{
			resp["change"] = bg->checkForProximityGrenades(unit);
			resp["ok"] = true;
		}
	}
	else if (cmd == "battle_teleport")
	{
		// Stub: there is no BattlescapeGame::teleport() hook (vanilla has
		// none). The command name stays registered (harness compatibility),
		// but it only answers with an error.
		resp["error"] = "unsupported";
	}
	else if (cmd == "tile_info")
	{
		Tile* t = nullptr;
		if (req.isMember("index"))
		{
			int idx = req["index"].asInt();
			if (idx >= 0 && idx < sbg->getMapSizeXYZ())
				t = sbg->getTile(idx);
		}
		else
		{
			t = sbg->getTile(Position(req.get("x", 0).asInt(),
									  req.get("y", 0).asInt(),
									  req.get("z", 0).asInt()));
		}
		if (!t)
			resp["error"] = "no such tile";
		else
		{
			resp["x"] = t->getPosition().x;
			resp["y"] = t->getPosition().y;
			resp["z"] = t->getPosition().z;
			const char* partNames[] = {"floor", "westwall", "northwall", "object"};
			for (int p = 0; p <= O_OBJECT; ++p)
			{
				TilePart tp = (TilePart)p;
				Json::Value part;
				part["isDoor"] = t->isDoor(tp);
				part["isUfoDoor"] = t->isUfoDoor(tp);
				part["isUfoDoorOpen"] = t->isUfoDoorOpen(tp);
				part["isDiscovered"] = t->isDiscovered(tp);
				part["tuWalk"] = t->getTUCost(tp, MT_WALK); // the part's walking TU cost (a door's open check)
				int did = -1, dsid = -1;
				t->getMapData(&did, &dsid, tp);
				part["mapDataID"] = did;
				part["mapDataSetID"] = dsid;
				resp["parts"][partNames[p]] = part;
			}
			// The tile's own synced state the delta
			// carries - fire and smoke turns, and the pending explosive power
			// and damage type (Tile::setExplosive). Plain getters.
			resp["fire"] = t->getFire();
			resp["smoke"] = t->getSmoke();
			resp["explosive"] = t->getExplosive();
			resp["explosiveType"] = t->getExplosiveType();
			// the unit this tile links (Tile::getUnit), -1 for
			// none - the tile half of BattleUnit::setTile's two-way link; the
			// unit half is battle_state `onTile`. Plain getter.
			resp["unit"] = t->getUnit() ? t->getUnit()->getId() : -1;
			resp["ok"] = true;
		}
	}
	else if (cmd == "tile_census")
	{
		// tile_info's census fields for EVERY tile of an
		// inclusive box {x0,x1,y0,y1,z0,z1} in ONE reply - reading
		// an 800-tile box with ~2,400 separate tile_info round trips (one
		// pump frame each) took ~160 s. Read-only, test-only, no new semantics: each
		// row is the subset of tile_info's reply that census compares, read with
		// the SAME getters and defaults as tile_info above (the four parts'
		// Tile::getMapData ids, -1 when empty, Tile::getFire/getSmoke) under the
		// same key names; a position with no tile is null (tile_info: "no such
		// tile"). Rows run z-, then y-, then x-major. At most 4096 tiles (about
		// 1 MB; the reply is one FastWriter line, which neither the send loop nor
		// harness.py caps). Touches only `sbg`, never `bg`/`bstate`, so it is safe
		// under BriefingState like find_doors below.
		const int x0 = req.get("x0", 0).asInt(), x1 = req.get("x1", -1).asInt();
		const int y0 = req.get("y0", 0).asInt(), y1 = req.get("y1", -1).asInt();
		const int z0 = req.get("z0", 0).asInt(), z1 = req.get("z1", -1).asInt();
		const long long n = (long long)(x1 - x0 + 1) * (y1 - y0 + 1) * (z1 - z0 + 1);
		if (x1 < x0 || y1 < y0 || z1 < z0 || n > 4096)
			resp["error"] = "bad box (inclusive x0..x1, y0..y1, z0..z1; at most 4096 tiles)";
		else
		{
			const char* partNames[] = {"floor", "westwall", "northwall", "object"};
			Json::Value tiles(Json::arrayValue);
			for (int z = z0; z <= z1; ++z)
				for (int y = y0; y <= y1; ++y)
					for (int x = x0; x <= x1; ++x)
					{
						Tile* t = sbg->getTile(Position(x, y, z));
						if (!t)
						{
							tiles.append(Json::Value());
							continue;
						}
						Json::Value row;
						row["x"] = t->getPosition().x;
						row["y"] = t->getPosition().y;
						row["z"] = t->getPosition().z;
						for (int p = 0; p <= O_OBJECT; ++p)
						{
							int did = -1, dsid = -1;
							t->getMapData(&did, &dsid, (TilePart)p);
							row["parts"][partNames[p]]["mapDataID"] = did;
							row["parts"][partNames[p]]["mapDataSetID"] = dsid;
						}
						row["fire"] = t->getFire();
						row["smoke"] = t->getSmoke();
						// coop: the alien side's reveal bits on this machine (1 west wall, 2 north wall, 4 floor) and
						// whether this machine draws the floor as discovered (its seat's fog). Read-only.
						row["hostileBits"] = CoopFog::allocated() ? (int)CoopFog::bits(sbg->getTileIndex(t->getPosition())) : -1;
						row["discoveredHere"] = coopTileDiscoveredHere(t, O_FLOOR);
						// coop: the floor part's special tile type; END_POINT 13 (MapData.h) = the exit area
						row["special"] = (int)t->getFloorSpecialTileType();
						tiles.append(row);
					}
			resp["tiles"] = tiles;
			resp["count"] = (int)tiles.size();
			resp["ok"] = true;
		}
	}
	else if (cmd == "find_doors")
	{
		// Minimal, deterministic, test-only: every
		// DOOR part on the map, in linear tile order. `tile_info` can already
		// report a door, but only one tile per round trip - locating a door by
		// scanning is ~6400 round trips, i.e. a fixture that cannot be built.
		// The harness cannot otherwise SEE it.
		//
		// SAFE UNDER BriefingState (battle generated, BattlescapeState not yet pushed): it touches only
		// `sbg`, never `bg`/`bstate`, which is exactly why the guard above
		// leaves both nullable.
		const int cap = req.get("limit", 512).asInt();
		const bool ufoOnly = req.get("ufoOnly", false).asBool();
		Json::Value doors(Json::arrayValue);
		const int tileCount = sbg->getMapSizeXYZ();
		int found = 0;
		for (int i = 0; i < tileCount && found < cap; ++i)
		{
			Tile* t = sbg->getTile(i);
			if (!t)
				continue;
			for (int p = 0; p <= O_OBJECT; ++p)
			{
				TilePart tp = (TilePart)p;
				const bool isUfo = t->isUfoDoor(tp);
				if (!isUfo && (ufoOnly || !t->isDoor(tp)))
					continue;
				Json::Value jd;
				jd["x"] = t->getPosition().x;
				jd["y"] = t->getPosition().y;
				jd["z"] = t->getPosition().z;
				jd["part"] = p;
				jd["isUfoDoor"] = isUfo;
				jd["isUfoDoorOpen"] = t->isUfoDoorOpen(tp);
				int did = -1, dsid = -1;
				t->getMapData(&did, &dsid, tp);
				jd["mapDataID"] = did;
				// The door's map-DATASET name (e.g. "LIGHTNIN"),
				// not just its raw record id - a Lightning test needs to
				// find "the craft's own UFO door" without hard-coding a dataset index
				// that a mod could renumber. MapDataSet::getName() (MapDataSet.h:52).
				jd["dataSet"] = (dsid >= 0 && sbg->getMapDataSets() && dsid < (int)sbg->getMapDataSets()->size())
					? (*sbg->getMapDataSets())[dsid]->getName() : std::string();
				doors.append(jd);
				if (++found >= cap)
					break;
			}
		}
		resp["doors"] = doors;
		resp["count"] = found;
		resp["mapSizeXYZ"] = tileCount;
		// decomposed map bounds, additive. contact_free_
		// ufo_door_setup() needs the width/length (not just the XYZ product)
		// to pick the CORNER farthest from a given door - the only consumer,
		// and find_doors is the one round trip that already needs a door's
		// position anyway.
		resp["mapSizeX"] = sbg->getMapSizeX();
		resp["mapSizeY"] = sbg->getMapSizeY();
		resp["mapSizeZ"] = sbg->getMapSizeZ();
		resp["ok"] = true;
	}
	else if (cmd == "battle_close_ufo_doors")
	{
		// drives the BOUNDARY-CALLABLE half of the
		// door atom - coopCloseUfoDoors(), the function
		// BattlescapeGame::endTurn (BattlescapeGame.cpp) calls instead of
		// _save->getTileEngine()->closeUfoDoors(). Shipping the function
		// without a way to RUN it would make "callable outside a walk" a claim
		// about code nobody executed; this makes it a tested property.
		//
		// Refused on a co-op CLIENT: there the wrapper degrades to the plain
		// vanilla call, which would be a machine-local terrain mutation - i.e.
		// a deliberate desync, not a test.
		TileEngine* te = sbg->getTileEngine();
		if (!te)
			resp["error"] = "battle_close_ufo_doors: no TileEngine";
		else if (isCoopBattle() && !coopBattleAuthority().hostSim)
			resp["error"] = "battle_close_ufo_doors: host-only (a client would mutate terrain locally)";
		else
		{
			resp["closed"] = coopCloseUfoDoors(te);
			resp["ok"] = true;
		}
	}
	else if (cmd == "map_tile_screen_pos")
	{
		// The faithful-UI repro
		// variant needs a REAL on-screen pixel to feed inject_input's
		// kind="click" - this converts a tile position to the actual
		// window-pixel coordinate the live Camera would place it at right
		// now, via the same Camera::convertVoxelToScreen() a real mouse
		// click's own hit-testing uses in reverse (Camera::
		// convertScreenToMap()). Screen coords are relative to the Map
		// surface's own origin, which BattlescapeState constructs at (0,0)
		// - i.e. already raw window pixel coordinates, usable as-is.
		if (!bstate)
		{
			resp["error"] = "no BattlescapeState";
		}
		else
		{
			Position tilePos(req.get("x", 0).asInt(), req.get("y", 0).asInt(), req.get("z", 0).asInt());
			Position voxelPos = tilePos.toVoxel() + Position(8, 8, 0); // tile center, per BattleUnit::getPositionVexels()
			Position screenPos;
			bstate->getMap()->getCamera()->convertVoxelToScreen(voxelPos, &screenPos);
			resp["screenX"] = screenPos.x;
			resp["screenY"] = screenPos.y;
			resp["mapWidth"] = bstate->getMap()->getWidth();
			resp["mapHeight"] = bstate->getMap()->getHeight();
			resp["ok"] = true;
		}
	}
	else if (cmd == "map_tile_click_pos")
	{
		// Test-only: the exact WINDOW pixel to feed
		// `inject_input kind=click` so that BattlescapeState::mapClick lands on
		// the REQUESTED tile. map_tile_screen_pos alone is not enough, and the
		// three reasons are all real - each was observed in a test run,
		// and each made a naive click silently hit the wrong tile,
		// which is exactly the vacuity a "nothing happened" assertion must not
		// be allowed to inherit:
		//   1. mapClick does NOT project the click itself - it reads
		//      Map::getSelectorPosition() (BattlescapeState.cpp:1109), which
		//      Map::mouseOver set via setSelectorPosition() ->
		//      convertScreenToMap(mx, my + spriteHeight/4) (Map.cpp:2007). That
		//      is NOT the inverse of convertVoxelToScreen, so the projected
		//      point and the point that selects the tile differ.
		//   2. inject_input pushes WINDOW pixels, while the camera works in the
		//      Map surface's own base coordinates. Screen::getXScale() is 2 in
		//      the harness's 640x400 window (proved by click_widget, which
		//      reports base(160,100) -> win(320,200)).
		//   3. a point over the icons panel is swallowed by mapClick's
		//      `if (_mouseOverIcons) return;` (:1102), and after HOME the
		//      selected unit can sit close to that boundary.
		// So: SEARCH the neighbourhood of the projected point for a base
		// coordinate that really round-trips to the requested tile THROUGH THE
		// PRODUCTION PATH (setSelectorPosition/getSelectorPosition, so the
		// spriteHeight fudge and the view level are vanilla's own), convert the
		// winner to window pixels, and re-verify through Action's exact
		// (win - blackBand) / scale math.
		// `verified` false = "this tile cannot be clicked right now" (off view,
		// or under the icons). A caller MUST treat that as a fixture problem,
		// never as a gate result.
		if (!bstate)
		{
			resp["error"] = "no BattlescapeState";
		}
		else
		{
			Position tilePos(req.get("x", 0).asInt(), req.get("y", 0).asInt(), req.get("z", 0).asInt());
			Map* bmap = bstate->getMap();
			Position voxelPos = tilePos.toVoxel() + Position(8, 8, 0);
			Position projected;
			bmap->getCamera()->convertVoxelToScreen(voxelPos, &projected);

			const int baseW = Options::baseXResolution;
			const int baseH = Options::baseYResolution;
			const int iconW = bmap->getIconWidth();
			const int iconH = bmap->getIconHeight();
			const int iconLeft = baseW / 2 - iconW / 2;
			const int iconTop = baseH - iconH;

			// the VISIBLE special-action buttons at the
			// screen's right edge swallow a click the same way the icons panel
			// does (a click there presses the button: a throw click was seen to
			// open the skill menu). They are BattlescapeState's _btnLaunch
			// (screenWidth - 32, 0) and _btnSpecial / _btnSkills / _btnPsi, each
			// placed at one of the SPECIAL_BUTTONS_MAX (3) slots
			// _posSpecialActions = screenWidth - 32, - 64, - 96 at y 25
			// (BattlescapeState.cpp:204-220, updateUiButton :2620-2647), all
			// 32x24. They are private, so they are found among the state's
			// surfaces by that exact type, size and place; a hidden one is not
			// excluded (it takes no click).
			std::vector<SDL_Rect> specialButtons;
			for (auto* s : bstate->getSurfaces())
			{
				if (!s || !s->getVisible() || !dynamic_cast<BattlescapeButton*>(s))
					continue;
				if (s->getWidth() != 32 || s->getHeight() != 24 || (s->getY() != 0 && s->getY() != 25)
					|| s->getX() < baseW - 3 * 32)
					continue;
				SDL_Rect r;
				r.x = (Sint16)s->getX(); r.y = (Sint16)s->getY();
				r.w = (Uint16)s->getWidth(); r.h = (Uint16)s->getHeight();
				specialButtons.push_back(r);
			}

			Position savedSel;
			bmap->getSelectorPosition(&savedSel);

			int bestX = -1, bestY = -1;
			bool centered = false;
			for (int attempt = 0; attempt < 2 && bestX < 0; ++attempt)
			{
				if (attempt == 1)
				{
					// The tile's whole screen band can sit UNDER the icons panel
					// (which spans the full width in the stock interface, so no
					// nearby pixel can substitute), or off view entirely. That is
					// not a failure: it is what a player fixes by scrolling. Do
					// exactly that - centre the camera ON the tile - and search
					// again. Camera-only, no game state touched, and it also puts
					// the view level on the tile's own z, which is what
					// getSelectorPosition() reports.
					bmap->getCamera()->centerOnPosition(tilePos, false);
					bmap->getCamera()->convertVoxelToScreen(voxelPos, &projected);
					centered = true;
				}
				int bestD = 1 << 30;
				for (int dy = -28; dy <= 28; ++dy)
				{
					for (int dx = -28; dx <= 28; ++dx)
					{
						const int mx = projected.x + dx;
						const int my = projected.y + dy;
						if (mx < 0 || my < 0 || mx >= baseW || my >= baseH)
							continue;
						if (my >= iconTop && mx >= iconLeft && mx < iconLeft + iconW)
							continue; // mapClick returns early over the icons panel
						bool onSpecial = false;
						for (const SDL_Rect& b : specialButtons)
						{
							if (mx >= b.x && mx < b.x + b.w && my >= b.y && my < b.y + b.h)
							{
								onSpecial = true;
								break;
							}
						}
						if (onSpecial)
							continue; // the click would press a special-action button
						const int d = dx * dx + dy * dy;
						if (d >= bestD)
							continue;
						bmap->setSelectorPosition(mx, my);
						Position got;
						bmap->getSelectorPosition(&got);
						// Z MATTERS: getSelectorPosition() reports the camera's
						// VIEW LEVEL as z (Map.cpp:2150), and mapClick passes that
						// whole Position to primaryAction. A hit on the right x/y
						// at the wrong level is a click on a DIFFERENT tile, which
						// is how a "verified" click silently reached the wrong
						// place. Requiring z here makes attempt 1 fail when the
						// view level is wrong, so attempt 2's centerOnPosition -
						// which sets _mapOffset.z = tile.z - fixes it.
						if (got.x == tilePos.x && got.y == tilePos.y && got.z == tilePos.z)
						{
							bestD = d; bestX = mx; bestY = my;
						}
					}
				}
			}

			resp["projectedX"] = projected.x;
			resp["projectedY"] = projected.y;
			resp["centered"] = centered;
			resp["viewLevel"] = bmap->getCamera()->getViewLevel();
			resp["zMatches"] = (bmap->getCamera()->getViewLevel() == tilePos.z);
			resp["ok"] = true;

			if (bestX < 0)
			{
				bmap->setSelectorPosition(savedSel.x, savedSel.y);
				resp["verified"] = false;
				resp["reason"] = "no on-screen base pixel round-trips to that tile";
			}
			else
			{
				Screen* scr = _game->getScreen();
				const int wx = (int)(bestX * scr->getXScale() + scr->getCursorLeftBlackBand());
				const int wy = (int)(bestY * scr->getYScale() + scr->getCursorTopBlackBand());
				// Action's own math (Action.cpp:71-72, :133-151): the handler
				// sees (window - blackBand) / scale, truncated to int by
				// Map::mouseOver. Re-verify through exactly that.
				const int ax = (int)((wx - scr->getCursorLeftBlackBand()) / scr->getXScale());
				const int ay = (int)((wy - scr->getCursorTopBlackBand()) / scr->getYScale());
				bmap->setSelectorPosition(ax, ay);
				Position got;
				bmap->getSelectorPosition(&got);
				resp["baseX"] = bestX;
				resp["baseY"] = bestY;
				resp["winX"] = wx;
				resp["winY"] = wy;
				resp["hitX"] = got.x;
				resp["hitY"] = got.y;
				resp["hitZ"] = got.z;
				resp["verified"] = (got.x == tilePos.x && got.y == tilePos.y && got.z == tilePos.z);
			}
		}
	}
	else if (cmd == "map_tile_click")
	{
		// TEST-ONLY. map_tile_click_pos's own search (the arm above, unchanged) and, when it verifies, the
		// click inject_input kind=click pushes (a real SDL button DOWN + UP at the verified window pixel),
		// both on THIS pump pass. Game::run handles the pushed click in the event loop of the same frame
		// (between them only updateCoopTask and a pending state init run), so the click resolves against
		// the camera the pixel was computed for. A probe and a separate inject_input are two harness round
		// trips apart, and a camera move between them sends the click to another tile. Not verified
		// = nothing pushed, `clicked` false. `button`: "left" (default), "right" or "middle", as inject_input.
		executeBattle12("map_tile_click_pos", req, resp);
		resp["clicked"] = false;
		if (resp.get("verified", false).asBool())
		{
			const std::string clickButtonName = req.get("button", "left").asString();
			const Uint8 clickButton = (clickButtonName == "right") ? SDL_BUTTON_RIGHT
				: (clickButtonName == "middle") ? SDL_BUTTON_MIDDLE : SDL_BUTTON_LEFT;
			const int clickX = resp["winX"].asInt();
			const int clickY = resp["winY"].asInt();
			SDL_Event clickEv;
			memset(&clickEv, 0, sizeof(clickEv));
			clickEv.type = SDL_MOUSEBUTTONDOWN;
			clickEv.button.button = clickButton;
			clickEv.button.state = SDL_PRESSED;
			clickEv.button.x = (Uint16)clickX; clickEv.button.y = (Uint16)clickY;
			SDL_PushEvent(&clickEv);
			memset(&clickEv, 0, sizeof(clickEv));
			clickEv.type = SDL_MOUSEBUTTONUP;
			clickEv.button.button = clickButton;
			clickEv.button.state = SDL_RELEASED;
			clickEv.button.x = (Uint16)clickX; clickEv.button.y = (Uint16)clickY;
			SDL_PushEvent(&clickEv);
			resp["clicked"] = true;
			resp["button"] = clickButtonName;
		}
	}
	else if (cmd == "battle_fire")
	{
		// Fire <weapon_id> (or the main hand weapon) from <unit>. mode =
		// snap|aimed|auto|launch|throw, or melee|use (the melee /
		// mind-probe stand-ins below), or spray (the spray
		// stand-in below). launch takes <waypoints> (a list of x/y/z) -
		// exactly what a blaster launcher does. <hand> stamps
		// BattlescapeState::_hand, which is what the coop packet reports as the
		// firing hand. <tu> tops the actor's TU up first so the shot is never
		// refused for want of time units.
		BattleUnit* unit = findUnit(req.get("unit", -1).asInt());
		if (!unit || !bg)
		{
			resp["error"] = "no unit id / no battle game";
			return true;
		}
		std::string mode = req.get("mode", "snap").asString();
		BattleItem* w = nullptr;
		int wid = req.get("weapon_id", -1).asInt();
		if (wid != -1)
		{
			for (auto* bi : *sbg->getItems())
				if (bi->getId() == wid) w = bi;
		}
		else
		{
			w = unit->getMainHandWeapon(false);
			if (!w && mode == "throw")
			{
				// a primed grenade is not a "main hand weapon"
				for (auto* bi : *unit->getInventory())
				{
					if (bi->getSlot() && (bi->getSlot()->getId() == "STR_RIGHT_HAND"
						|| bi->getSlot()->getId() == "STR_LEFT_HAND"))
					{
						w = bi;
						break;
					}
				}
			}
		}
		if (!w)
		{
			resp["error"] = "no weapon";
			return true;
		}
		if (req.isMember("tu"))
		{
			unit->setTimeUnits(req["tu"].asInt());
		}
		// BattlescapeState has no coop firing-hand stamp (_hand), so the <hand>
		// param is accepted but has nowhere to land.

		if (mode == "melee" || mode == "use")
		{
			// HOST stand-ins for a second player's melee and
			// mind probe, for seed hunts. They run what the intent executor
			// runs, in its order, on a LOCAL BattleAction (never the
			// host's _currentAction; no selection change):
			// melee = the target tile vanilla's own validMeleeRange (or
			// validTerrainMeleeRange) gives from the actor's CURRENT position
			// and facing (ActionMenuState::handleAction's BA_HIT branch), then
			// one MeleeAttackBState; use = the mind probe's spendTU
			// (BattlescapeGame.cpp primaryAction's BT_MINDPROBE branch) on
			// <target>'s tile, with no UnitInfoState on the host. Both inside
			// one host-local combat context armed across the push
			// (beginHostLocalCombat's own kind for the action type: melee /
			// psi), so the chain or the spend ends in one bt_action_end.
			const bool melee = (mode == "melee");
			BattleAction la;
			la.actor = unit;
			la.weapon = w;
			la.type = melee ? BA_HIT : BA_USE;
			if (melee)
			{
				TileEngine* te = sbg->getTileEngine();
				if (!te->validMeleeRange(unit->getPosition(), unit->getDirection(), unit, 0, &la.target))
				{
					if (!te->validTerrainMeleeRange(&la))
					{
						resp["error"] = "STR_THERE_IS_NO_ONE_THERE";
						return true;
					}
				}
			}
			else
			{
				BattleUnit* tgt = findUnit(req.get("target", -1).asInt());
				if (!tgt)
				{
					resp["error"] = "no target id";
					return true;
				}
				la.target = tgt->getPosition();
			}
			la.updateTU();
			resp["tuCost"] = la.Time;
			resp["tuHave"] = unit->getTimeUnits();
			resp["weaponId"] = w->getId();
			Json::Value t;
			t["x"] = la.target.x; t["y"] = la.target.y; t["z"] = la.target.z;
			resp["targetTile"] = t;
			resp["terrainPart"] = la.terrainMeleeTilePart;
			CoopArbiter::beginHostLocalCombat(unit, la.type);
			CoopArbiter::beginChainArming();
			if (melee)
			{
				bg->statePushBack(new MeleeAttackBState(bg, la));
			}
			else
			{
				std::string err;
				resp["spent"] = la.spendTU(&err);
				resp["spendError"] = err;
			}
			CoopArbiter::endChainArming(!bg->isBusy());
			resp["ok"] = true;
			return true;
		}

		if (mode == "spray")
		{
			// HOST stand-in for a second
			// player's spray autoshot, for seed hunts - no other test command
			// can start a spray. It runs what the intent executor runs, in
			// its order, on a LOCAL BattleAction (never the host's _currentAction;
			// no selection change): BA_AUTOSHOT with
			// sprayTargeting set and the waypoint VOXELS of vanilla's own spread,
			// then UnitTurnBState + ProjectileFlyBState inside one host-local
			// combat context armed across the two pushes (the `auto` mode's
			// order). <waypoints> = the clicked TILES in click order (1 ..
			// the weapon's sprayWaypoints). The spread below is vanilla
			// BattlescapeGame::primaryAction's spray-fire block (the loop over
			// numberOfShots) copied verbatim over those tiles; the reply carries
			// the voxels (`spray`, back = the first shot) so a test can compare
			// them with what the client's own primaryAction ships.
			const Json::Value& wp = req["waypoints"];
			const int maxWaypoints = w->getRules()->getSprayWaypoints();
			if (maxWaypoints <= 0 || !wp.isArray() || wp.size() < 1 || (int)wp.size() > maxWaypoints)
			{
				resp["error"] = "spray: the weapon has no sprayWaypoints, or <waypoints> is not a list of 1.."
					+ std::to_string(maxWaypoints) + " tiles";
				return true;
			}
			std::vector<Position> clicked;
			for (Json::ArrayIndex i = 0; i < wp.size(); ++i)
			{
				clicked.push_back(Position(wp[i].get("x", 0).asInt(), wp[i].get("y", 0).asInt(),
					wp[i].get("z", 0).asInt()));
			}
			BattleAction la;
			la.actor = unit;
			la.weapon = w;
			la.type = BA_AUTOSHOT;
			la.targeting = true;
			la.sprayTargeting = true;
			int numberOfShots = w->getRules()->getConfigAuto()->shots;
			int numberOfWaypoints = clicked.size();
			for (int i = numberOfShots - 1; i > 0; --i)
			{
				int waypointIndex = std::max(0, std::min(numberOfWaypoints - 1, i * (numberOfWaypoints - 1) / (numberOfShots - 1)));
				Position previousWaypoint = clicked.at(waypointIndex).toVoxel() + TileEngine::voxelTileCenter;
				Position nextWaypoint = clicked.at(std::min((int)clicked.size() - 1, waypointIndex + 1)).toVoxel() + TileEngine::voxelTileCenter;
				Position targetPos;
				targetPos.x = previousWaypoint.x + (nextWaypoint.x - previousWaypoint.x) * (i * (numberOfWaypoints - 1) % (numberOfShots - 1)) / (numberOfShots - 1);
				targetPos.y = previousWaypoint.y + (nextWaypoint.y - previousWaypoint.y) * (i * (numberOfWaypoints - 1) % (numberOfShots - 1)) / (numberOfShots - 1);
				targetPos.z = previousWaypoint.z + (nextWaypoint.z - previousWaypoint.z) * (i * (numberOfWaypoints - 1) % (numberOfShots - 1)) / (numberOfShots - 1);
				la.waypoints.push_back(targetPos);
			}
			la.waypoints.push_back(clicked.front().toVoxel() + TileEngine::voxelTileCenter);
			la.target = la.waypoints.back().toTile();
			la.updateTU();
			resp["tuCost"] = la.Time;
			resp["tuHave"] = unit->getTimeUnits();
			resp["weaponId"] = w->getId();
			resp["ammoId"] = w->getAmmoForAction(BA_AUTOSHOT) ? w->getAmmoForAction(BA_AUTOSHOT)->getId() : -1;
			resp["shots"] = numberOfShots;
			Json::Value spray(Json::arrayValue);
			for (const Position& v : la.waypoints)
			{
				Json::Value jv;
				jv["x"] = v.x; jv["y"] = v.y; jv["z"] = v.z;
				spray.append(jv);
			}
			resp["spray"] = spray;
			CoopArbiter::beginHostLocalCombat(unit, la.type);
			CoopArbiter::beginChainArming();
			bg->statePushBack(new UnitTurnBState(bg, la));
			bg->statePushBack(new ProjectileFlyBState(bg, la));
			CoopArbiter::endChainArming(!bg->isBusy());
			resp["ok"] = true;
			return true;
		}

		BattleActionType bt = BA_SNAPSHOT;
		if (mode == "aimed") bt = BA_AIMEDSHOT;
		else if (mode == "auto") bt = BA_AUTOSHOT;
		else if (mode == "launch") bt = BA_LAUNCH;
		else if (mode == "throw") bt = BA_THROW;

		// <keepSelection> true leaves the host's selected unit as it
		// is, so an alien stand-in's shot at that unit is vanilla's reaction branch with the selected unit
		// as its trigger (ProjectileFlyBState::init) instead of being popped.
		if (!req.get("keepSelection", false).asBool())
			sbg->setSelectedUnit(unit);
		BattleAction* a = bg->getCurrentAction();
		a->actor = unit;
		a->weapon = w;
		a->type = bt;
		a->targeting = true;
		a->waypoints.clear();
		Position target(req.get("x", 0).asInt(), req.get("y", 0).asInt(), req.get("z", 0).asInt());
		int tid = req.get("target", -1).asInt();
		if (tid != -1)
		{
			BattleUnit* tgt = findUnit(tid);
			if (!tgt)
			{
				resp["error"] = "no target id";
				return true;
			}
			target = tgt->getPosition();
		}
		a->target = target;
		if (bt == BA_LAUNCH)
		{
			const Json::Value& wp = req["waypoints"];
			for (Json::ArrayIndex i = 0; i < wp.size(); ++i)
			{
				a->waypoints.push_back(Position(wp[i].get("x", 0).asInt(),
												wp[i].get("y", 0).asInt(),
												wp[i].get("z", 0).asInt()));
			}
			if (a->waypoints.empty())
				a->waypoints.push_back(target);
			a->target = a->waypoints.front();
		}
		a->updateTU();
		resp["tuCost"] = a->Time;
		resp["tuHave"] = unit->getTimeUnits();
		resp["weaponId"] = w->getId();
		resp["ammoId"] = w->getAmmoForAction(bt) ? w->getAmmoForAction(bt)->getId() : -1;
		// this test command bypasses primaryAction, so it
		// mirrors the click's host-local combat context itself.
		// The context is ARMED across the two pushes - on an empty queue
		// the turn push runs UnitTurnBState::init(), which pops at once when the
		// unit already faces the target, and that quiescence must not close the
		// context before the shot state exists.
		CoopArbiter::beginHostLocalCombat(unit, bt);
		CoopArbiter::beginChainArming();
		bg->statePushBack(new UnitTurnBState(bg, *a));
		bg->statePushBack(new ProjectileFlyBState(bg, *a));
		CoopArbiter::endChainArming(!bg->isBusy());
		resp["ok"] = true;
	}
	return true;
}

// ===== Battle-lane introspection
// - event_log/event_state/hash_now/corrupt_bucket/
// corrupt_next_blob/battle_intent/inject_ev. Own sub-dispatcher, same reason
// as executeShared10/11/executeBattle12 above (MSVC C1061 nested-block limit)
// and the same convention (a cmd whitelist gate up front, real bodies below).

static std::string coopTestHex64(std::uint64_t v)
{
	char buf[17];
	std::snprintf(buf, sizeof(buf), "%016llx", (unsigned long long)v);
	return std::string(buf);
}

static const char* coopTestPhaseName(CoopBattlePhase p)
{
	switch (p)
	{
	case CoopBattlePhase::Idle:      return "Idle";
	case CoopBattlePhase::Handshake: return "Handshake";
	case CoopBattlePhase::Active:    return "Active";
	case CoopBattlePhase::Ended:     return "Ended";
	}
	return "?";
}

static Tile* coopTestFirstTile(SavedBattleGame* battle)
{
	const int n = battle->getMapSizeXYZ();
	for (int i = 0; i < n; ++i)
	{
		Tile* t = battle->getTile(i);
		if (t) return t;
	}
	return nullptr;
}

// ----- corrupt_bucket: one minimal, deterministic, test-only poke per
// bucket, bypassing emit entirely (a raw field mutation, such as
// "unitsStats: +1 TU to first live unit"). Each returns false
// (nothing to corrupt - e.g. no items/units in the battle) rather than
// touching anything. Deliberately AVOID Tile::_explosive for the terrain
// bucket: TileEngine::checkForTerrainExplosions() (called from
// BattlescapeGame's own endTurn machinery) sweeps for nonzero explosive and
// triggers a REAL chain detonation - not a safe poke for a test command meant to
// leave everything else undisturbed. Terrain is corrupted instead by cloning
// an existing (already-loaded, already-valid) floor MapData* onto that same
// tile's currently-empty O_OBJECT slot - the exact getMapDataSets()->
// at(setId)->getObject(id) lookup SavedBattleGame::load() itself uses
// (SavedBattleGame.cpp:465), so nothing invalid is ever installed.

static bool coopCorruptUnitsStatsBucket(SavedBattleGame* battle)
{
	for (BattleUnit* u : *battle->getUnits())
	{
		if (!u || u->isOut()) continue;
		// The obvious poke is "+1 TU", but BattleUnit::setTimeUnits()
		// clamps to [0, max] (BattleUnit.cpp:4735-4738) and a fresh battle's
		// units sit at full TU - a blind "+1" silently no-ops (clamped right
		// back to the same max), which would make this test command undetectable at
		// the exact moment (right after handshake) a test is most likely to
		// reach for it. Subtract instead when already at/above max TU (i.e.
		// whenever a plain +1 would be absorbed by the clamp) so the poke is
		// GUARANTEED to change the value; add when there is TU headroom.
		const int cur = u->getTimeUnits();
		const int next = (cur < u->getBaseStats()->tu) ? (cur + 1) : (cur - 1);
		u->setTimeUnits(next);
		// a one-machine poke must stay a divergence the
		// hash detects - never healed by the host's next delta.
		CoopDelta::absorbUnit(u);
		return true;
	}
	return false;
}

static bool coopCorruptUnitsCoreBucket(SavedBattleGame* battle)
{
	for (BattleUnit* u : *battle->getUnits())
	{
		if (!u || u->isOut()) continue;
		const Position p = u->getPosition();
		Position np = p;
		if (p.x + 1 < battle->getMapSizeX()) np.x = p.x + 1;
		else if (p.x - 1 >= 0) np.x = p.x - 1;
		else continue; // degenerate 1-wide map fixture - try the next unit
		// Raw field mutation, bypassing the real move pipeline entirely (no
		// tile-occupancy bookkeeping) - deliberate, same "bypassing emit"
		// spirit as the unitsStats poke above; test-only and short-lived.
		u->setPosition(np);
		CoopDelta::absorbUnit(u);
		return true;
	}
	return false;
}

static bool coopCorruptItemsBucket(SavedBattleGame* battle)
{
	for (BattleItem* it : *battle->getItems())
	{
		if (!it) continue;
		it->setAmmoQuantity(it->getAmmoQuantity() + 1); // an items-bucket field
		CoopDelta::absorbItem(it); // a one-machine poke stays a divergence
		return true;
	}
	return false;
}

static bool coopCorruptFireBucket(SavedBattleGame* battle)
{
	Tile* t = coopTestFirstTile(battle);
	if (!t) return false;
	t->setFire(t->getFire() + 1);
	CoopDelta::absorbTile(t);
	return true;
}

static bool coopCorruptSmokeBucket(SavedBattleGame* battle)
{
	Tile* t = coopTestFirstTile(battle);
	if (!t) return false;
	t->setSmoke(t->getSmoke() + 1);
	CoopDelta::absorbTile(t);
	return true;
}

static bool coopCorruptTerrainBucket(SavedBattleGame* battle)
{
	std::vector<MapDataSet*>* sets = battle->getMapDataSets();
	if (!sets) return false;
	const int n = battle->getMapSizeXYZ();
	for (int i = 0; i < n; ++i)
	{
		Tile* t = battle->getTile(i);
		if (!t) continue;
		int floorId = -1, floorSet = -1;
		t->getMapData(&floorId, &floorSet, O_FLOOR);
		if (floorId < 0 || floorSet < 0 || floorSet >= (int)sets->size())
			continue;
		int objId = -1, objSet = -1;
		t->getMapData(&objId, &objSet, O_OBJECT);
		if (objId >= 0)
			continue; // slot already occupied - try the next tile
		MapData* floorData = (*sets)[floorSet]->getObject(floorId);
		if (!floorData)
			continue;
		t->setMapData(floorData, floorId, floorSet, O_OBJECT);
		CoopDelta::absorbTile(t);
		return true;
	}
	return false;
}

static bool coopCorruptItemIdCtrBucket(SavedBattleGame* battle)
{
	int* ctr = battle->getCurrentItemId();
	if (!ctr) return false;
	++(*ctr);
	CoopDelta::absorbBattle(battle);
	return true;
}

static bool coopCorruptBucket(SavedBattleGame* battle, const std::string& name)
{
	if (!battle) return false;
	if (name == "unitsStats") return coopCorruptUnitsStatsBucket(battle);
	if (name == "unitsCore")  return coopCorruptUnitsCoreBucket(battle);
	if (name == "items")      return coopCorruptItemsBucket(battle);
	if (name == "fire")       return coopCorruptFireBucket(battle);
	if (name == "smoke")      return coopCorruptSmokeBucket(battle);
	if (name == "terrain")    return coopCorruptTerrainBucket(battle);
	if (name == "itemIdCtr")  return coopCorruptItemIdCtrBucket(battle);
	if (name == "sight")
	{
		// the first live unit's seen-units list: its last entry dropped, or a live unit of another faction added
		// when it is empty (getVisible() reads true for player units whatever the flag, so the flag is no poke).
		// Absorbed WITH its sight so a host poke is not shipped either.
		for (BattleUnit* u : *battle->getUnits())
		{
			if (!u || u->isOut()) continue;
			std::vector<BattleUnit*>* sees = u->getVisibleUnits();
			if (!sees->empty())
			{
				sees->pop_back();
				CoopDelta::absorbUnit(u, /*withSight=*/true);
				return true;
			}
			for (BattleUnit* other : *battle->getUnits())
			{
				if (!other || other->isOut() || other->getFaction() == u->getFaction()) continue;
				sees->push_back(other);
				CoopDelta::absorbUnit(u, /*withSight=*/true);
				return true;
			}
		}
		return false;
	}
	// The fog bucket. It is not a BattleHashSet
	// member and lives in coop-owned storage, so its poke goes straight into
	// CoopFog's bitmap, bypassing the emit path entirely (
	// deterministic, minimal, test-only). Prefer poking the CLIENT: on the HOST
	// the corrupted bits become "live but unpublished" and the very next delta
	// would ship them and heal the divergence.
	if (name == "revealHostile") return CoopFog::corrupt();
	return false;
}

// ----- `field_poke` -----
// TEST-ONLY test command, run on the CLIENT by
// test_hash_coverage.py's per-field coverage check: {class:"unit"|"item"|"tile"|"node"|"battle",
// id (unit/item/node) | i (tile index; or x/y/z), field:"<delta key>", value,
// restore:true}. Writes ONE delta field with the setter CoopApply::applyDelta
// uses, hashes every BattleHashSet bucket BY NAME (battleHashBucketName, so the
// test command carries whatever buckets this build has) plus saveBlob, restores the
// prior value with the same setter and hashes again - all inside this one
// command, so no frame ever runs with the poked value. Without `value` it is a
// read-only peek ({before} only). Nothing is emitted and nothing is absorbed.
// Values use the delta's own shapes: factions as wire
// strings, `tags` as the stripped raw script-value vector, `ammo` as one id per
// ammo slot (the item's own id = a self-reference), `moduleMap` as one
// cell [x,y,first,second] - an existing cell is set, a cell one past the end
// of a column (or the first cell of a new column) is pushed and popped again
// on restore.
// Exception-safe. The poke, every bucket hash and the
// saveBlob hash run inside try/catch; the restore ALWAYS runs (also after an
// exception or a refused write) and the post-restore hashes follow it. A hash
// that throws (e.g. saveBlob's re-parse of an unregistered script tag)
// is reported as "unserializable", its exception text in `errors`.

static const char* coopFieldPokeFactionWire(int f)
{
	if (f == (int)FACTION_HOSTILE) return "hostile";
	if (f == (int)FACTION_NEUTRAL) return "neutral";
	return "player";
}

static UnitFaction coopFieldPokeWireFaction(const std::string& s)
{
	if (s == "hostile") return FACTION_HOSTILE;
	if (s == "neutral") return FACTION_NEUTRAL;
	return FACTION_PLAYER;
}

static Json::Value coopFieldPokeTags(const std::vector<int>& raw)
{
	std::vector<int> v(raw);
	while (!v.empty() && v.back() == 0)
		v.pop_back();
	Json::Value out(Json::arrayValue);
	for (int x : v)
		out.append(x);
	return out;
}

static std::vector<int> coopFieldPokeTagsFrom(const Json::Value& a)
{
	std::vector<int> v;
	for (Json::ArrayIndex k = 0; k < a.size(); ++k)
		v.push_back(a[k].asInt());
	return v;
}

/// The unit-side special-weapon link
/// (BattleUnit::_specWeapon, the slots addLoadedSpecialWeapon fills) as the
/// _items entries the unit's own getSpecialWeapon(rules) resolves to, in
/// _items order. getSpecialWeapon() scans the slots up to the first empty one.
static std::vector<BattleItem*> coopFieldPokeSpecialSlots(const BattleUnit* u, SavedBattleGame* bg)
{
	std::vector<BattleItem*> out;
	for (BattleItem* x : *bg->getItems())
	{
		if (x && x->getRules() && u->getSpecialWeapon(x->getRules()) == x)
			out.push_back(x);
	}
	return out;
}

/// Every BattleHashSet bucket by name, plus saveBlob into @a saveBlobHex. A
/// computation that throws reports "unserializable" (every bucket of the
/// sweep, or saveBlob) and appends "<stage> <what>: <exception text>" to
/// @a errors; it never aborts the command.
static Json::Value coopFieldPokeHashes(SavedBattleGame* bg, std::string& saveBlobHex, Json::Value& errors,
	const char* stage)
{
	Json::Value b(Json::objectValue);
	try
	{
		SharedEcon::BattleHashSet hs;
		if (SharedEcon::computeBattleHashes(bg, hs))
		{
			for (int i = 0; i < SharedEcon::BATTLE_HASH_BUCKETS; ++i)
				b[SharedEcon::battleHashBucketName(i)] = coopTestHex64(SharedEcon::battleHashBucketValue(hs, i));
		}
	}
	catch (const std::exception& e)
	{
		for (int i = 0; i < SharedEcon::BATTLE_HASH_BUCKETS; ++i)
			b[SharedEcon::battleHashBucketName(i)] = "unserializable";
		errors.append(std::string(stage) + " buckets: " + e.what());
	}
	catch (...)
	{
		for (int i = 0; i < SharedEcon::BATTLE_HASH_BUCKETS; ++i)
			b[SharedEcon::battleHashBucketName(i)] = "unserializable";
		errors.append(std::string(stage) + " buckets: unknown exception");
	}
	try
	{
		std::uint64_t sb = 0;
		saveBlobHex = SharedEcon::computeSaveBlobHash(bg, sb) ? coopTestHex64(sb) : std::string();
	}
	catch (const std::exception& e)
	{
		saveBlobHex = "unserializable";
		errors.append(std::string(stage) + " saveBlob: " + e.what());
	}
	catch (...)
	{
		saveBlobHex = "unserializable";
		errors.append(std::string(stage) + " saveBlob: unknown exception");
	}
	return b;
}

static void coopFieldPoke(const Mod* mod, SavedBattleGame* bg, const Json::Value& req, Json::Value& resp)
{
	const std::string cls = req.get("class", "").asString();
	const std::string field = req.get("field", "").asString();
	std::function<Json::Value()> read;
	std::function<std::string(const Json::Value&)> write; // "" = written, else the error
	std::function<void()> undo; // set by a write that must be undone by hand (moduleMap)

	auto findUnit = [bg](int id) -> BattleUnit*
	{
		for (BattleUnit* u : *bg->getUnits())
			if (u && u->getId() == id)
				return u;
		return nullptr;
	};
	auto unitLinkJson = [](const BattleUnit* u) { return Json::Value(u ? u->getId() : -1); };

	if (cls == "unit")
	{
		BattleUnit* u = findUnit(req.get("id", -1).asInt());
		if (!u)
		{
			resp["error"] = "field_poke: no unit id " + std::to_string(req.get("id", -1).asInt());
			return;
		}
		resp["id"] = u->getId();
		resp["unitType"] = u->getType();
		auto prefOf = [u]() -> std::string
		{
			return u->isRightHandPreferredForReactions() ? "STR_RIGHT_HAND"
				: (u->isLeftHandPreferredForReactions() ? "STR_LEFT_HAND" : "");
		};
		if (field == "onTile")
		{
			read = [u]() { return Json::Value(u->getTile() != nullptr); };
			write = [u, bg](const Json::Value& v) -> std::string
			{
				const Position p = u->getPosition();
				if (v.asBool() && !bg->getTile(p))
					return "unit position is not a tile";
				u->setTile(v.asBool() ? bg->getTile(p) : nullptr, bg);
				u->setPosition(p, /*updateLastPos=*/false);
				return "";
			};
		}
		else if (field == "dir")
		{
			read = [u]() { return Json::Value(u->getDirection()); };
			write = [u](const Json::Value& v) { u->coopSetBodyDirection(v.asInt()); return std::string(); };
		}
		else if (field == "turretDir")
		{
			read = [u]() { return Json::Value(u->getTurretDirection()); };
			write = [u](const Json::Value& v) { u->setTurretDirection(v.asInt()); return std::string(); };
		}
		else if (field == "status")
		{
			read = [u]() { return Json::Value((int)u->getStatus()); };
			write = [u](const Json::Value& v) { u->coopSetStatus((UnitStatus)v.asInt()); return std::string(); };
		}
		else if (field == "floating")
		{
			read = [u]() { return Json::Value(u->isFloating()); };
			write = [u](const Json::Value& v) { u->coopSetFloating(v.asBool()); return std::string(); };
		}
		else if (field == "armor")
		{
			read = [u]()
			{
				Json::Value a(Json::arrayValue);
				for (int side = 0; side < (int)SIDE_MAX; ++side)
					a.append(u->getArmor((UnitSide)side));
				return a;
			};
			write = [u](const Json::Value& v)
			{
				for (Json::ArrayIndex side = 0; side < v.size() && side < (Json::ArrayIndex)SIDE_MAX; ++side)
					u->setArmor(v[side].asInt(), (UnitSide)side);
				return std::string();
			};
		}
		else if (field == "wantsToSurrender")
		{
			read = [u]() { return Json::Value(u->wantsToSurrender()); };
			write = [u](const Json::Value& v) { u->coopSetWantsToSurrender(v.asBool()); return std::string(); };
		}
		else if (field == "isSurrendering")
		{
			read = [u]() { return Json::Value(u->isSurrendering()); };
			write = [u](const Json::Value& v) { u->setSurrendering(v.asBool()); return std::string(); };
		}
		else if (field == "moraleRestored")
		{
			read = [u]() { return Json::Value(u->coopGetMoraleRestored()); };
			write = [u](const Json::Value& v) { u->coopSetMoraleRestored(v.asInt()); return std::string(); };
		}
		else if (field == "spawnUnit")
		{
			read = [u]() { return Json::Value(u->getSpawnUnit() ? u->getSpawnUnit()->getType() : std::string()); };
			write = [u, mod](const Json::Value& v) -> std::string
			{
				const std::string type = v.asString();
				const Unit* spawn = type.empty() ? nullptr : mod->getUnit(type);
				if (!type.empty() && !spawn)
					return "spawnUnit '" + type + "' is not a unit type";
				u->setSpawnUnit(spawn);
				return "";
			};
		}
		else if (field == "respawn")
		{
			read = [u]() { return Json::Value(u->getRespawn()); };
			write = [u](const Json::Value& v) { u->setRespawn(v.asBool()); return std::string(); };
		}
		else if (field == "spawnUnitFaction")
		{
			read = [u]() { return Json::Value(coopFieldPokeFactionWire((int)u->getSpawnUnitFaction())); };
			write = [u](const Json::Value& v)
			{
				u->setSpawnUnitFaction(coopFieldPokeWireFaction(v.asString()));
				return std::string();
			};
		}
		else if (field == "alreadyRespawned")
		{
			read = [u]() { return Json::Value(u->getAlreadyRespawned()); };
			write = [u](const Json::Value& v) { u->setAlreadyRespawned(v.asBool()); return std::string(); };
		}
		else if (field == "reactPref")
		{
			read = [prefOf]() { return Json::Value(prefOf()); };
			write = [u](const Json::Value& v)
			{
				u->coopSetReactionHands(v.asString(), u->isLeftHandDisabledForReactions(),
					u->isRightHandDisabledForReactions());
				return std::string();
			};
		}
		else if (field == "reactOffLeft")
		{
			read = [u]() { return Json::Value(u->isLeftHandDisabledForReactions()); };
			write = [u, prefOf](const Json::Value& v)
			{
				u->coopSetReactionHands(prefOf(), v.asBool(), u->isRightHandDisabledForReactions());
				return std::string();
			};
		}
		else if (field == "reactOffRight")
		{
			read = [u]() { return Json::Value(u->isRightHandDisabledForReactions()); };
			write = [u, prefOf](const Json::Value& v)
			{
				u->coopSetReactionHands(prefOf(), u->isLeftHandDisabledForReactions(), v.asBool());
				return std::string();
			};
		}
		else if (field == "tags")
		{
			read = [u]() { return coopFieldPokeTags(u->coopScriptValuesRaw()); };
			write = [u](const Json::Value& v)
			{
				u->coopSetScriptValuesRaw(coopFieldPokeTagsFrom(v));
				return std::string();
			};
		}
		else if (field == "specialWeapons")
		{
			// The unit's special-weapon ids as its
			// own slots hold them (coopFieldPokeSpecialSlots), a list of item
			// ids. The write uses the client applier's two setters:
			// BattleUnit::addLoadedSpecialWeapon() links a listed item, and
			// BattleUnit::coopDetachSpecialWeapon() unlinks a slot item that is
			// not listed. coopDetachSpecialWeapon() also clears the item's owner
			// (the removal path's second write); this test command moves ONLY the unit's
			// link, so the item's owner and previousOwner are put back at once.
			read = [u, bg]()
			{
				Json::Value a(Json::arrayValue);
				for (const BattleItem* x : coopFieldPokeSpecialSlots(u, bg))
					a.append(x->getId());
				return a;
			};
			write = [u, bg](const Json::Value& v) -> std::string
			{
				std::vector<BattleItem*> want;
				for (Json::ArrayIndex k = 0; k < v.size(); ++k)
				{
					BattleItem* found = nullptr;
					for (BattleItem* x : *bg->getItems())
					{
						if (x && x->getId() == v[k].asInt())
						{
							found = x;
							break;
						}
					}
					if (!found)
						return "special weapon item " + std::to_string(v[k].asInt()) + " does not resolve";
					want.push_back(found);
				}
				const std::vector<BattleItem*> cur = coopFieldPokeSpecialSlots(u, bg);
				for (BattleItem* x : cur)
				{
					if (std::find(want.begin(), want.end(), x) != want.end())
						continue;
					BattleUnit* owner = x->getOwner();
					BattleUnit* previous = x->getPreviousOwner();
					u->coopDetachSpecialWeapon(x);
					x->setOwner(owner);
					x->setPreviousOwner(previous);
				}
				for (BattleItem* x : want)
				{
					if (std::find(cur.begin(), cur.end(), x) == cur.end())
						u->addLoadedSpecialWeapon(x);
				}
				return std::string();
			};
		}
		else if (field == "name")
		{
			// The unit's own stored name (hashed only for a unit without a geoscape Soldier: a soldier's carries this machine's
			// stat string), the delta's `name`, with BattleUnit::setName.
			read = [u]() { return Json::Value(u->getName(nullptr)); };
			write = [u](const Json::Value& v) { u->setName(v.asString()); return std::string(); };
		}
		else if (field == "rawName")
		{
			// the geoscape Soldier's raw name, the delta's `rawName`, with
			// Soldier::setName; "" and the write refused for a unit without a Soldier.
			read = [u]()
			{
				return Json::Value(u->getGeoscapeSoldier() ? u->getGeoscapeSoldier()->getName(false) : std::string());
			};
			write = [u](const Json::Value& v) -> std::string
			{
				Soldier* s = u->getGeoscapeSoldier();
				if (!s)
					return "unit has no geoscape Soldier";
				s->setName(v.asString());
				return "";
			};
		}
		else if (field == "vis" || field == "sees" || field == "spotted")
		{
			// the unit's sight, the delta's `vis` (BattleUnit::getVisible(), written with setVisible: a FACTION_PLAYER
			// unit reads true whatever the flag) and its `sees` / `spotted` id lists in the unit's own order, written whole
			// as the delta applier writes them.
			if (field == "vis")
			{
				read = [u]() { return Json::Value(u->getVisible()); };
				write = [u](const Json::Value& v) { u->setVisible(v.asBool()); return std::string(); };
			}
			else
			{
				const bool sees = field == "sees";
				read = [u, sees]()
				{
					Json::Value a(Json::arrayValue);
					for (const BattleUnit* x : sees ? *u->getVisibleUnits() : u->getUnitsSpottedThisTurn())
						a.append(x ? x->getId() : -1);
					return a;
				};
				write = [u, sees, findUnit](const Json::Value& v) -> std::string
				{
					std::vector<BattleUnit*> list;
					for (Json::ArrayIndex k = 0; k < v.size(); ++k)
					{
						BattleUnit* x = findUnit(v[k].asInt());
						if (!x)
							return "unit " + std::to_string(v[k].asInt()) + " does not resolve";
						list.push_back(x);
					}
					if (sees)
						*u->getVisibleUnits() = list;
					else
						u->getUnitsSpottedThisTurn() = list;
					return std::string();
				};
			}
		}
		else if (field == "seat")
		{
			// The unit's seat tag, the delta's
			// `seat`, with BattleUnit::setCoopSeat (-1 = COOP_SEAT_NONE).
			read = [u]() { return Json::Value((int)u->getCoopSeat()); };
			write = [u](const Json::Value& v) { u->setCoopSeat((CoopSeat)v.asInt()); return std::string(); };
		}
	}
	else if (cls == "item")
	{
		BattleItem* it = nullptr;
		const int id = req.get("id", -1).asInt();
		for (BattleItem* x : *bg->getItems())
		{
			if (x && x->getId() == id)
			{
				it = x;
				break;
			}
		}
		if (!it)
		{
			resp["error"] = "field_poke: no item id " + std::to_string(id);
			return;
		}
		resp["id"] = it->getId();
		resp["itemType"] = it->getRules() ? it->getRules()->getType() : std::string();
		auto findItem = [bg](int iid) -> BattleItem*
		{
			for (BattleItem* x : *bg->getItems())
				if (x && x->getId() == iid)
					return x;
			return nullptr;
		};
		if (field == "previousOwner")
		{
			read = [it, unitLinkJson]() { return unitLinkJson(it->getPreviousOwner()); };
			write = [it, findUnit](const Json::Value& v) -> std::string
			{
				BattleUnit* prev = v.asInt() < 0 ? nullptr : findUnit(v.asInt());
				if (v.asInt() >= 0 && !prev)
					return "previousOwner unit does not resolve";
				it->setPreviousOwner(prev);
				return "";
			};
		}
		else if (field == "unit")
		{
			read = [it, unitLinkJson]() { return unitLinkJson(it->getUnit()); };
			write = [it, findUnit](const Json::Value& v) -> std::string
			{
				BattleUnit* link = v.asInt() < 0 ? nullptr : findUnit(v.asInt());
				if (v.asInt() >= 0 && !link)
					return "unit link does not resolve";
				it->setUnit(link);
				return "";
			};
		}
		else if (field == "ammo")
		{
			read = [it]()
			{
				Json::Value a(Json::arrayValue);
				for (int s = 0; s < RuleItem::AmmoSlotMax; ++s)
				{
					const BattleItem* x = it->getAmmoForSlot(s);
					a.append(x ? x->getId() : -1); // self = the item's own id
				}
				return a;
			};
			write = [it, findItem](const Json::Value& v) -> std::string
			{
				for (int s = 0; s < RuleItem::AmmoSlotMax && s < (int)v.size(); ++s)
				{
					const int aid = v[(Json::ArrayIndex)s].asInt();
					BattleItem* cur = it->getAmmoForSlot(s);
					if (aid == it->getId() || cur == it)
					{
						if (aid == it->getId() && cur == it)
							continue; // a self-reference stays self
						return "ammo slot " + std::to_string(s) + ": a self-reference cannot be changed";
					}
					BattleItem* want = aid < 0 ? nullptr : findItem(aid);
					if (aid >= 0 && !want)
						return "ammo item " + std::to_string(aid) + " does not resolve";
					if (cur != want)
						it->setAmmoForSlot(s, want);
				}
				return "";
			};
		}
		else if (field == "fuseEnabled")
		{
			read = [it]() { return Json::Value(it->isFuseEnabled()); };
			write = [it](const Json::Value& v) { it->setFuseEnabled(v.asBool()); return std::string(); };
		}
		else if (field == "medikit")
		{
			read = [it]()
			{
				Json::Value a(Json::arrayValue);
				a.append(it->getPainKillerQuantity());
				a.append(it->getHealQuantity());
				a.append(it->getStimulantQuantity());
				return a;
			};
			write = [it](const Json::Value& v)
			{
				it->setPainKillerQuantity(v.get(0u, it->getPainKillerQuantity()).asInt());
				it->setHealQuantity(v.get(1u, it->getHealQuantity()).asInt());
				it->setStimulantQuantity(v.get(2u, it->getStimulantQuantity()).asInt());
				return std::string();
			};
		}
		else if (field == "droppedOnAlienTurn")
		{
			read = [it]() { return Json::Value(it->getTurnFlag()); };
			write = [it](const Json::Value& v) { it->setTurnFlag(v.asBool()); return std::string(); };
		}
		else if (field == "xcomProperty")
		{
			read = [it]() { return Json::Value(it->getXCOMProperty()); };
			write = [it](const Json::Value& v) { it->setXCOMProperty(v.asBool()); return std::string(); };
		}
		else if (field == "tags")
		{
			read = [it]() { return coopFieldPokeTags(it->coopScriptValuesRaw()); };
			write = [it](const Json::Value& v)
			{
				it->coopSetScriptValuesRaw(coopFieldPokeTagsFrom(v));
				return std::string();
			};
		}
	}
	else if (cls == "tile")
	{
		Tile* t = nullptr;
		if (req.isMember("i"))
		{
			const int idx = req["i"].asInt();
			if (idx >= 0 && idx < bg->getMapSizeXYZ())
				t = bg->getTile(idx);
		}
		else
		{
			t = bg->getTile(Position(req.get("x", -1).asInt(), req.get("y", -1).asInt(), req.get("z", -1).asInt()));
		}
		if (!t)
		{
			resp["error"] = "field_poke: no such tile";
			return;
		}
		resp["i"] = bg->getTileIndex(t->getPosition());
		if (field == "doorBits")
		{
			read = [t]()
			{
				return Json::Value((t->isUfoDoorOpen(O_WESTWALL) ? 1 : 0) | (t->isUfoDoorOpen(O_NORTHWALL) ? 2 : 0)
					| (t->isUfoDoorOpen(O_FLOOR) ? 4 : 0));
			};
			write = [t](const Json::Value& v)
			{
				const int bits = v.asInt();
				const TilePart doorParts[3] = { O_WESTWALL, O_NORTHWALL, O_FLOOR };
				const int doorMasks[3] = { 1, 2, 4 };
				for (int k = 0; k < 3; ++k)
				{
					const bool wantOpen = (bits & doorMasks[k]) != 0;
					if (t->isUfoDoorOpen(doorParts[k]) != wantOpen)
						t->coopSetUfoDoorOpen(doorParts[k], wantOpen);
				}
				return std::string();
			};
		}
	}
	else if (cls == "node")
	{
		Node* node = nullptr;
		const int id = req.get("id", -1).asInt();
		if (std::vector<Node*>* nodes = bg->getNodes())
		{
			for (Node* n : *nodes)
			{
				if (n && n->getID() == id)
				{
					node = n;
					break;
				}
			}
		}
		if (!node)
		{
			resp["error"] = "field_poke: no node id " + std::to_string(id);
			return;
		}
		resp["id"] = node->getID();
		if (field == "type")
		{
			read = [node]() { return Json::Value(node->getType()); };
			write = [node](const Json::Value& v) { node->setType(v.asInt()); return std::string(); };
		}
	}
	else if (cls == "battle")
	{
		if (field == "objectivesDestroyed")
		{
			read = [bg]() { return Json::Value(bg->coopGetObjectivesDestroyed()); };
			write = [bg](const Json::Value& v) { bg->coopSetObjectivesDestroyed(v.asInt()); return std::string(); };
		}
		else if (field == "moduleMap")
		{
			read = [bg]()
			{
				const std::vector<std::vector<std::pair<int, int> > >& mm = bg->getModuleMap();
				Json::Value out(Json::objectValue);
				out["columns"] = (int)mm.size();
				Json::Value cells(Json::arrayValue);
				for (std::size_t x = 0; x < mm.size(); ++x)
				{
					for (std::size_t y = 0; y < mm[x].size(); ++y)
					{
						Json::Value c(Json::arrayValue);
						c.append((int)x);
						c.append((int)y);
						c.append(mm[x][y].first);
						c.append(mm[x][y].second);
						cells.append(c);
					}
				}
				out["cells"] = cells;
				return out;
			};
			write = [bg, &undo](const Json::Value& v) -> std::string
			{
				std::vector<std::vector<std::pair<int, int> > >& mm = bg->getModuleMap();
				if (!v.isArray() || v.size() != 4)
					return "moduleMap value must be one cell [x,y,first,second]";
				const int x = v[0u].asInt();
				const int y = v[1u].asInt();
				const std::pair<int, int> cell(v[2u].asInt(), v[3u].asInt());
				if (x >= 0 && y >= 0 && x < (int)mm.size() && y < (int)mm[(std::size_t)x].size())
				{
					const std::pair<int, int> old = mm[(std::size_t)x][(std::size_t)y];
					mm[(std::size_t)x][(std::size_t)y] = cell; // the applier's own write
					undo = [bg, x, y, old]() { bg->getModuleMap()[(std::size_t)x][(std::size_t)y] = old; };
					return "";
				}
				if (x == (int)mm.size() && y == 0)
				{
					mm.push_back(std::vector<std::pair<int, int> >(1, cell));
					undo = [bg]() { bg->getModuleMap().pop_back(); };
					return "";
				}
				if (x >= 0 && x < (int)mm.size() && y == (int)mm[(std::size_t)x].size())
				{
					mm[(std::size_t)x].push_back(cell);
					undo = [bg, x]() { bg->getModuleMap()[(std::size_t)x].pop_back(); };
					return "";
				}
				return "moduleMap cell is neither an existing cell nor one past the end";
			};
		}
		else if (field == "bughuntMode")
		{
			read = [bg]() { return Json::Value(bg->getBughuntMode()); };
			write = [bg](const Json::Value& v) { bg->setBughuntMode(v.asBool()); return std::string(); };
		}
		else if (field == "turn")
		{
			read = [bg]() { return Json::Value(bg->getTurn()); };
			write = [bg](const Json::Value& v) { bg->setTurn(v.asInt()); return std::string(); };
		}
		else if (field == "side")
		{
			read = [bg]() { return Json::Value(coopFieldPokeFactionWire((int)bg->getSide())); };
			write = [bg](const Json::Value& v) { bg->coopSetSide(coopFieldPokeWireFaction(v.asString())); return std::string(); };
		}
		else if (field == "tags")
		{
			read = [bg]() { return coopFieldPokeTags(bg->coopScriptValuesRaw()); };
			write = [bg](const Json::Value& v)
			{
				bg->coopSetScriptValuesRaw(coopFieldPokeTagsFrom(v));
				return std::string();
			};
		}
		else if (field == "reinforcementsMemory")
		{
			// {"<wave type>": count}, written
			// absolutely into getReinforcementsMemory() - the client applier's
			// own write.
			read = [bg]()
			{
				Json::Value o(Json::objectValue);
				for (const auto& kv : bg->getReinforcementsMemory())
					o[kv.first] = kv.second;
				return o;
			};
			write = [bg](const Json::Value& v) -> std::string
			{
				if (!v.isObject())
					return "reinforcementsMemory value must be an object {wave type: count}";
				std::map<std::string, int> m;
				for (const std::string& k : v.getMemberNames())
					m[k] = v[k].asInt();
				bg->getReinforcementsMemory() = m;
				return "";
			};
		}
	}
	else
	{
		resp["error"] = "field_poke: unknown class '" + cls + "' (unit|item|tile|node|battle)";
		return;
	}
	if (!read || !write)
	{
		resp["error"] = "field_poke: unknown field '" + field + "' for class '" + cls + "'";
		return;
	}

	resp["class"] = cls;
	resp["field"] = field;
	const Json::Value before = read();
	resp["before"] = before;
	if (!req.isMember("value"))
	{
		resp["peek"] = true; // read-only: nothing written
		resp["ok"] = true;
		return;
	}

	Json::Value buckets(Json::objectValue);
	Json::Value saveBlob(Json::objectValue);
	Json::Value errors(Json::arrayValue);
	std::string sbHex;
	buckets["before"] = coopFieldPokeHashes(bg, sbHex, errors, "before");
	saveBlob["before"] = sbHex;

	// The poke: a refused write or an exception is recorded, never returned
	// early - the restore below runs either way.
	std::string err;
	try
	{
		err = write(req["value"]);
	}
	catch (const std::exception& e)
	{
		err = std::string("exception: ") + e.what();
	}
	catch (...)
	{
		err = "unknown exception";
	}
	try
	{
		resp["poked"] = read();
	}
	catch (const std::exception& e)
	{
		errors.append(std::string("poked read: ") + e.what());
	}
	buckets["poked"] = coopFieldPokeHashes(bg, sbHex, errors, "poked");
	saveBlob["poked"] = sbHex;

	std::string rerr;
	if (req.get("restore", true).asBool())
	{
		try
		{
			if (undo)
				undo();
			else
				rerr = write(before);
		}
		catch (const std::exception& e)
		{
			rerr = std::string("exception: ") + e.what();
		}
		catch (...)
		{
			rerr = "unknown exception";
		}
		try
		{
			resp["restoredValue"] = read();
		}
		catch (const std::exception& e)
		{
			errors.append(std::string("restored read: ") + e.what());
		}
		buckets["restored"] = coopFieldPokeHashes(bg, sbHex, errors, "restored");
		saveBlob["restored"] = sbHex;
		if (!rerr.empty())
			errors.append("restore: " + rerr);
	}
	resp["buckets"] = buckets;
	resp["saveBlob"] = saveBlob;
	if (!errors.empty())
		resp["errors"] = errors;
	if (!err.empty())
	{
		resp["error"] = "field_poke: " + err;
		return;
	}
	if (!rerr.empty())
	{
		resp["error"] = "field_poke: restore failed: " + rerr;
		return;
	}
	resp["ok"] = true;
}

// ----- `synced_census` -----
// TEST-ONLY, read-only. Every row the `synced` bucket mixes (SharedEcon.cpp computeBattleHashes) for every unit,
// item, node, door tile (doorBits != 0, the bucket's own skip) and the battle, each read through field_poke's own
// peek (coopFieldPoke() without `value`: nothing is written, nothing is hashed), in ONE reply - so a test diffs the
// two machines field by field and recomputes the bucket. A field that does not read answers "ERROR <text>". Called
// from field_poke's own branch of executeIntrospect13, so that chain gains no arm and no nesting level (C1061).
static void coopSyncedCensus(const Mod* mod, SavedBattleGame* bg, Json::Value& resp)
{
	static const char* const kScUnit[] = { "onTile", "dir", "turretDir", "status", "floating", "armor",
		"wantsToSurrender", "isSurrendering", "moraleRestored", "spawnUnit", "respawn", "spawnUnitFaction",
		"alreadyRespawned", "reactPref", "reactOffLeft", "reactOffRight", "tags", "specialWeapons", "name", "rawName", "seat" };
	static const char* const kScItem[] = { "previousOwner", "unit", "ammo", "fuseEnabled", "medikit",
		"droppedOnAlienTurn", "xcomProperty", "tags" };
	static const char* const kScBattle[] = { "objectivesDestroyed", "moduleMap", "bughuntMode", "turn", "side",
		"tags", "reinforcementsMemory" };
	auto peek = [mod, bg](const char* cls, const char* idKey, int id, const char* field) -> Json::Value
	{
		Json::Value q(Json::objectValue);
		q["class"] = cls;
		if (idKey)
			q[idKey] = id;
		q["field"] = field;
		Json::Value r(Json::objectValue);
		coopFieldPoke(mod, bg, q, r);
		if (r.isMember("before"))
			return r["before"];
		return Json::Value("ERROR " + r.get("error", "").asString());
	};
	Json::Value units(Json::arrayValue);
	for (BattleUnit* u : *bg->getUnits())
	{
		if (!u)
			continue;
		Json::Value e(Json::objectValue);
		e["id"] = u->getId();
		for (const char* f : kScUnit)
			e[f] = peek("unit", "id", u->getId(), f);
		units.append(e);
	}
	Json::Value items(Json::arrayValue);
	for (BattleItem* it : *bg->getItems())
	{
		if (!it)
			continue;
		Json::Value e(Json::objectValue);
		e["id"] = it->getId();
		for (const char* f : kScItem)
			e[f] = peek("item", "id", it->getId(), f);
		items.append(e);
	}
	Json::Value nodes(Json::arrayValue);
	if (std::vector<Node*>* all = bg->getNodes())
	{
		for (Node* n : *all)
		{
			if (!n)
				continue;
			Json::Value e(Json::objectValue);
			e["id"] = n->getID();
			e["type"] = peek("node", "id", n->getID(), "type");
			nodes.append(e);
		}
	}
	Json::Value tiles(Json::arrayValue);
	for (int i = 0; i < bg->getMapSizeXYZ(); ++i)
	{
		if (!bg->getTile(i))
			continue;
		const Json::Value bits = peek("tile", "i", i, "doorBits");
		if (bits.isInt() && bits.asInt() == 0)
			continue;
		Json::Value e(Json::objectValue);
		e["i"] = i;
		e["doorBits"] = bits;
		tiles.append(e);
	}
	Json::Value battle(Json::objectValue);
	for (const char* f : kScBattle)
		battle[f] = peek("battle", nullptr, 0, f);
	resp["units"] = units;
	resp["items"] = items;
	resp["nodes"] = nodes;
	resp["tiles"] = tiles;
	resp["battle"] = battle;
	resp["ok"] = true;
}

// Read-only view of the topmost OptionsAdvancedState's list
// for synced_options_state -> advanced:{open, scroll, visibleRows, rows:[{row,name,value,id,prefixed,line,visible,wx,wy}]}.
// `id` = the OptionInfo whose tr(description), or whose "[Synced] "-prefixed form, equals the row name ("" header/blank,
// "?" a collision). `prefixed` = the name is the prefixed form.
// `line` = sum of getNumTextLines of the earlier rows; `visible` = scroll <= line <
// scroll+visibleRows. `wx`/`wy` = the row's first-line centre in window pixels (click_widget's conversion),
// set only when visible (getRowY valid only for drawn rows). No vanilla edit: every accessor is public.
static void coopSyncedAdvancedView(Game* game, Json::Value& out)
{
	Json::Value adv(Json::objectValue);
	adv["rows"] = Json::Value(Json::arrayValue);
	OptionsAdvancedState* advState = nullptr;
	for (auto* st : game->getStates())
		if (auto* a = dynamic_cast<OptionsAdvancedState*>(st))
			advState = a; // the topmost one on the stack
	if (!advState)
	{
		adv["open"] = false;
		out["advanced"] = adv;
		return;
	}
	adv["open"] = true;
	TextList* list = nullptr;
	for (auto* s : advState->getSurfaces())
		if (auto* tl = dynamic_cast<TextList*>(s)) { list = tl; break; }
	if (!list)
	{
		out["advanced"] = adv;
		return;
	}
	// name -> id over every described, non-key OptionInfo: the plain tr(description) and the prefixed form.
	Language* lang = game->getLanguage();
	std::map<std::string, std::string> descToId, prefToId;
	for (const OptionInfo& info : Options::getOptionInfo())
	{
		if (info.type() == OPTION_KEY || info.description().empty())
			continue;
		std::string plain = lang->getString(info.description());
		std::string pref = lang->getString("STR_COOP_SYNCED_OPTION").arg(plain);
		descToId[plain] = (descToId.count(plain) && descToId[plain] != info.id()) ? "?" : info.id();
		prefToId[pref] = (prefToId.count(pref) && prefToId[pref] != info.id()) ? "?" : info.id();
	}
	const size_t scroll = list->getScroll();
	const size_t visibleRows = list->getVisibleRows();
	adv["scroll"] = (Json::Int)scroll;
	adv["visibleRows"] = (Json::Int)visibleRows;
	Screen* scr = game->getScreen();
	int line = 0;
	const int last = list->getLastRowIndex();
	for (int r = 0; r <= last; ++r)
	{
		std::string name = list->getCellText((size_t)r, 0);
		std::string value = list->getCellText((size_t)r, 1);
		std::string id;
		bool prefixed = false;
		if (!name.empty())
		{
			auto pit = prefToId.find(name);
			if (pit != prefToId.end())
			{
				id = pit->second;
				prefixed = true;
			}
			else
			{
				auto dit = descToId.find(name);
				id = (dit != descToId.end()) ? dit->second : std::string();
			}
		}
		const int numLines = list->getNumTextLines((size_t)r);
		const bool visible = (size_t)line >= scroll && (size_t)line < scroll + visibleRows;
		Json::Value row(Json::objectValue);
		row["row"] = r;
		row["name"] = name;
		row["value"] = value;
		row["id"] = id;
		row["prefixed"] = prefixed;
		row["line"] = line;
		row["visible"] = visible;
		if (visible)
		{
			double bx = list->getX() + list->getWidth() / 2.0;
			double by = (double)list->getRowY((size_t)r)
				+ 0.5 * ((double)list->getTextHeight((size_t)r) / (double)(numLines > 0 ? numLines : 1));
			row["wx"] = (int)(bx * scr->getXScale() + scr->getCursorLeftBlackBand());
			row["wy"] = (int)(by * scr->getYScale() + scr->getCursorTopBlackBand());
		}
		adv["rows"].append(row);
		line += (numLines > 0 ? numLines : 1);
	}
	out["advanced"] = adv;
}

// TEST-ONLY test commands on the
// BASE equip screens (Bases > Soldiers > Inventory and the craft's equip screen, i.e. soldiers_inventory /
// craft_inventory). They act on the TOP InventoryState through the vanilla public methods real input reaches:
// Inventory::fitItem (the Ctrl-click), Inventory::quickDrop (the paper-doll drop) and InventoryState::btnUnloadClick
// (the UNLOAD button). The Inventory surface is found through the state's own surface list (getSurfaces() +
// dynamic_cast), never a vanilla accessor. One machine only: never forwarded, never read by game logic, no co-op
// battle exists on these screens. A screen whose battle has a BattlescapeState is refused: a battle's inventory
// uses inventory_click. Contract = as in older versions:
//   inventory_move {name?, item, slot = right|left|belt|backpack|back|ground (default right), from = ground|unit
//     (default ground)} -> {ok = moved, moved, landedSlot, landedOnUnit, warning?, path = quickDrop|fitItem}
static void coopTestBaseInventoryMove(Game* game, const Json::Value& req, Json::Value& resp)
{
	InventoryState* invState = topState<InventoryState>(game);
	Inventory* invSurf = nullptr;
	if (invState)
	{
		for (auto* s : invState->getSurfaces())
		{
			if (auto* i = dynamic_cast<Inventory*>(s)) { invSurf = i; break; }
		}
	}
	SavedGame* sg = game->getSavedGame();
	SavedBattleGame* bg = sg ? sg->getSavedBattle() : nullptr;
	Tile* ground = bg ? bg->getTile(0) : nullptr;
	if (!invState || !invSurf || !bg || !ground)
	{
		resp["error"] = "inventory_move: no base inventory screen on top (soldiers_inventory / craft_inventory first)";
		return;
	}
	if (bg->getBattleState() != nullptr)
	{
		resp["error"] = "inventory_move: base screens only - a battle's inventory uses inventory_click";
		return;
	}

	std::string who = req.get("name", "").asString();
	BattleUnit* unit = nullptr;
	for (auto* u : *bg->getUnits())
	{
		if (u->getFaction() != FACTION_PLAYER) continue;
		Soldier* gs = u->getGeoscapeSoldier();
		if (who.empty() || (gs && gs->getName().find(who) != std::string::npos))
		{ unit = u; break; }
	}
	std::string itemType = req.get("item", "").asString();
	std::string slotName = req.get("slot", "right").asString();
	bool fromUnit = (req.get("from", "ground").asString() == "unit");
	RuleInventory* slot = game->getMod()->getInventoryRightHand();
	if (slotName == "left") slot = game->getMod()->getInventoryLeftHand();
	else if (slotName == "belt") slot = game->getMod()->getInventoryBelt();
	else if (slotName == "backpack" || slotName == "back") slot = game->getMod()->getInventoryBackpack();
	else if (slotName == "ground") slot = game->getMod()->getInventoryGround();

	BattleItem* found = nullptr;
	if (fromUnit && unit)
	{
		for (auto* bi : *unit->getInventory())
			if (bi->getRules()->getType() == itemType) { found = bi; break; }
	}
	else
	{
		for (auto* bi : *ground->getInventory())
			if (bi->getRules()->getType() == itemType) { found = bi; break; }
	}

	if (!unit)
		resp["error"] = "no player unit matching name: " + who;
	else if (!found)
		resp["error"] = "no " + itemType + (fromUnit ? " on that soldier" : " on the ground");
	else
	{
		// select the unit exactly as clicking the soldier arrows does, then put the item on the cursor
		bg->setSelectedUnit(unit);
		invSurf->setSelectedUnit(unit, true);
		invSurf->setSelectedItem(found);
		// the ground has no cell list, so a drop there is the paper-doll drop (quickDrop); every other
		// section takes the Ctrl-click fit (fitItem: first free cell, overlap checked)
		std::string warning;
		const bool toGround = (slot->getType() == INV_GROUND);
		bool moved;
		if (toGround)
			moved = invSurf->quickDrop();
		else
			moved = invSurf->fitItem(slot, found, warning);
		if (invSurf->getSelectedItem())
			invSurf->setSelectedItem(nullptr);
		resp["moved"] = moved;
		// where the item ACTUALLY ended up: read it back instead of trusting the call
		resp["landedSlot"] = found->getSlot() ? found->getSlot()->getId() : std::string("");
		resp["landedOnUnit"] = (found->getOwner() == unit);
		if (!warning.empty()) resp["warning"] = warning;
		resp["path"] = toGround ? "quickDrop" : "fitItem";
		resp["ok"] = moved;
	}
}

// inventory_unload {} -> {ok, unloaded, weapon} on the BASE equip screen (see coopTestBaseInventoryMove above).
// The screen's selected soldier gets empty hands (to the ground) and a built, loaded hand-holdable firearm in the
// right hand, so the UNLOAD button's own handler always reaches the unload path. `unloaded` = no ammo slot of the
// weapon holds the built ammo afterwards.
static void coopTestBaseInventoryUnload(Game* game, const Json::Value& req, Json::Value& resp)
{
	InventoryState* invState = topState<InventoryState>(game);
	Inventory* invSurf = nullptr;
	if (invState)
	{
		for (auto* s : invState->getSurfaces())
		{
			if (auto* i = dynamic_cast<Inventory*>(s)) { invSurf = i; break; }
		}
	}
	SavedGame* sg = game->getSavedGame();
	SavedBattleGame* bg = sg ? sg->getSavedBattle() : nullptr;
	Tile* ground = bg ? bg->getTile(0) : nullptr;
	if (!invState || !invSurf || !bg || !ground)
	{
		resp["error"] = "inventory_unload: no base inventory screen on top (soldiers_inventory / craft_inventory first)";
		return;
	}
	if (bg->getBattleState() != nullptr)
	{
		resp["error"] = "inventory_unload: base screens only - a battle's inventory uses inventory_click";
		return;
	}

	BattleUnit* unit = invSurf->getSelectedUnit();
	if (!unit)
	{
		resp["error"] = "no selected unit in inventory";
		return;
	}

	// Deterministic setup: clear the selected soldier's hands to the
	// ground so the unload always has the free hand it needs -
	// independent of any state a prior unload left on this soldier.
	RuleInventory* groundRule = game->getMod()->getInventoryGround();
	auto* uinv = unit->getInventory();
	for (auto it = uinv->begin(); it != uinv->end(); )
	{
		BattleItem* bi = *it;
		if (bi->getSlot() && bi->getSlot()->getType() == INV_HAND)
		{
			it = uinv->erase(it);
			ground->addItem(bi, groundRule);
		}
		else
		{
			++it;
		}
	}

	// Build + load a firearm on the (now empty-handed) soldier.
	const RuleItem* wRule = nullptr;
	const RuleItem* aRule = nullptr;
	for (auto& name : game->getMod()->getItemsList())
	{
		const RuleItem* r = game->getMod()->getItem(name, false);
		if (!r || r->getBattleType() != BT_FIREARM) continue;
		if (r->isFixed()) continue;  // skip tank/vehicle-mounted weapons - not hand-holdable
		if (r->getInventoryWidth() == 0 || r->getInventoryHeight() == 0) continue;
		auto* ammos = r->getPrimaryCompatibleAmmo();
		if (ammos && !ammos->empty()) { wRule = r; aRule = ammos->front(); break; }
	}
	if (!wRule)
	{
		resp["error"] = "no firearm+ammo rule available in mod";
		return;
	}

	// Place the weapon straight into the (now free) right hand,
	// bypassing addItem()'s weight/placement heuristics which can
	// refuse an off-craft base soldier.
	BattleItem* weapon = bg->createItemForTile(wRule, ground);
	weapon->moveToOwner(unit);
	weapon->setSlot(game->getMod()->getInventoryRightHand());
	weapon->setSlotX(0);
	weapon->setSlotY(0);

	BattleItem* ammo = bg->createItemForTile(aRule, ground);
	ground->removeItem(ammo);
	if (!weapon->setAmmoPreMission(ammo))
	{
		resp["error"] = "could not load ammo into weapon";
		return;
	}

	resp["weapon"] = weapon->getRules()->getType();
	invSurf->setSelectedItem(weapon);
	invState->btnUnloadClick(nullptr); // the UNLOAD button's own handler
	bool unloaded = true;
	for (int a = 0; a < RuleItem::AmmoSlotMax; ++a)
	{
		if (weapon->getAmmoForSlot(a) == ammo) unloaded = false;
	}
	if (invSurf->getSelectedItem())
		invSurf->setSelectedItem(nullptr);
	resp["unloaded"] = unloaded;
	resp["ok"] = true;
}

// TEST-ONLY base_screen_op on ONE
// machine, never forwarded, never read by game logic. Ops:
//   {op: read, index} (read-only, any screen) -> SavedGame craft loadout `index` {type: count}, loadoutName, lastSelectedArmor
//   {op: loadout_save, index} -> the TOP CraftEquipmentState's public saveGlobalLoadout (CraftEquipmentSaveState's call), then read
//   {op: select, name} / {op: rename, name, text} on the TOP base InventoryState (a battle's inventory refused, as by inventory_move):
//     btnNextClick until the selected unit's soldier name contains `name` -> {selected, id}; rename then sets the 210-px name field
//     (the quick search is 40 px) and calls its onChange handler edtSoldierChange -> soldierName = the Soldier's name read back.
//   {op: loadout_load, index, addOnTop} -> the TOP CraftEquipmentState's loadGlobalLoadout; {op: ground_to_base}
//     -> the TOP base InventoryState's onMoveGroundInventoryToBase, reply craftId + the craft's items before / after.
//   {op: craft_vehicles, craft_id, craft_type, base} (read-only) -> that craft's HWPs: vehicles {type: count}, order,
//     vehicleAmmo, spaceUsed, spaceAvailable, customDeployment; {op: deploy_mark, ...} = the same after a TEST-ONLY saved-deployment entry
//     (soldier id -1, this machine only; never start a battle after it) so a test sees a vehicle load's custom deployment reset.
//   {op: craft_deployment, craft_type} (read-only) -> THIS machine's generic deployment of that craft type: saved,
//     positions [[x, y, z, dir], ...], crafts [{id, customDeployment}] (every craft of that type, any base).
static void coopTestBaseScreenOp(Game* game, const Json::Value& req, Json::Value& resp)
{
	const std::string op = req.get("op", "").asString();
	SavedGame* sg = game->getSavedGame();
	if (!sg) { resp["error"] = "base_screen_op: no save loaded"; return; }
	if (op == "read" || op == "loadout_save")
	{
		const int index = req.get("index", 0).asInt();
		if (index < 0 || index >= SavedGame::MAX_CRAFT_LOADOUT_TEMPLATES) { resp["error"] = "base_screen_op: index out of range"; return; }
		if (op == "loadout_save")
		{
			CraftEquipmentState* ces = topState<CraftEquipmentState>(game);
			if (!ces) { resp["error"] = "base_screen_op: no CraftEquipmentState on top"; return; }
			ces->saveGlobalLoadout(index);
		}
		Json::Value loadout(Json::objectValue);
		for (const auto& pr : *sg->getGlobalCraftLoadout(index)->getContents())
			loadout[pr.first->getType()] = pr.second;
		resp["index"] = index;
		resp["loadout"] = loadout;
		resp["loadoutName"] = sg->getGlobalCraftLoadoutName(index);
		resp["lastSelectedArmor"] = sg->getLastSelectedArmor();
		resp["ok"] = true;
		return;
	}
	if (op == "loadout_load") // the TOP CraftEquipmentState's public loadGlobalLoadout (CraftEquipmentLoadState :126's call)
	{
		const int index = req.get("index", 0).asInt();
		CraftEquipmentState* ces = topState<CraftEquipmentState>(game);
		if (index < 0 || index >= SavedGame::MAX_CRAFT_LOADOUT_TEMPLATES) resp["error"] = "base_screen_op: index out of range";
		else if (!ces) resp["error"] = "base_screen_op: no CraftEquipmentState on top";
		else { ces->loadGlobalLoadout(index, req.get("addOnTop", false).asBool()); resp["ok"] = true; }
		return;
	}
	if (op == "ground_to_base") // the TOP base InventoryState's public onMoveGroundInventoryToBase (Ctrl+Alt+keyInvClear)
	{
		InventoryState* inv = topState<InventoryState>(game);
		SavedBattleGame* sbg = sg->getSavedBattle();
		if (!inv || !sbg || sbg->getBattleState() != nullptr) { resp["error"] = "base_screen_op: no base inventory screen on top"; return; }
		BattleUnit* u = sbg->getSelectedUnit();
		Craft* c = (u && u->getGeoscapeSoldier()) ? u->getGeoscapeSoldier()->getCraft() : nullptr;
		Json::Value before(Json::objectValue), after(Json::objectValue);
		if (c) for (const auto& pr : *c->getItems()->getContents()) before[pr.first->getType()] = pr.second;
		inv->onMoveGroundInventoryToBase(nullptr);
		if (c) for (const auto& pr : *c->getItems()->getContents()) after[pr.first->getType()] = pr.second;
		resp["craftId"] = c ? c->getId() : -1;
		resp["before"] = before;
		resp["after"] = after;
		resp["ok"] = true;
		return;
	}
	if (op == "craft_vehicles" || op == "deploy_mark" || op == "deploy_unmark") // one craft's HWPs on THIS machine (deploy_mark / deploy_unmark: test-only write first)
	{
		const std::string bname = req.get("base", "").asString(), ctype = req.get("craft_type", "").asString();
		const int cid = req.get("craft_id", -1).asInt();
		const bool mark = op == "deploy_mark" || op == "deploy_unmark";
		Craft* craft = nullptr;
		for (auto* b : *sg->getBases()) // the marks: another player's base too (a Separate world holds both players' crafts)
			if ((mark || !b->_isForeignBase) && (bname.empty() || b->getName() == bname))
				for (auto* c : *b->getCrafts())
					if (!craft && c->getId() == cid && (ctype.empty() || c->getRules()->getType() == ctype)) craft = c;
		if (!craft) { resp["error"] = "base_screen_op: craft not found"; return; }
		if (op == "deploy_mark") craft->getCustomSoldierDeployment()[-1] = std::make_pair(Position(0, 0, 0), 0); // test-only: no soldier has id -1
		if (op == "deploy_unmark") craft->resetCustomDeployment(); // test-only: a real battle cannot place a crew by the mark
		Json::Value vehicles(Json::objectValue), order(Json::arrayValue), ammo(Json::arrayValue), vcoop(Json::arrayValue); // + vcoop: the co-op parking tags
		for (auto* v : *craft->getVehicles())
		{
			const std::string t = v->getRules()->getType();
			vehicles[t] = vehicles.get(t, 0).asInt() + 1;
			order.append(t);
			ammo.append(v->getAmmo());
			Json::Value vc(Json::arrayValue); // (test-only read): the vehicle's co-op parking tag, aligned with `order`
			vc.append(v->getCoopBase());
			vc.append(v->getCoopCraft());
			vc.append(v->getCoopCraftType());
			vcoop.append(vc);
		}
		resp["vehicles"] = vehicles;
		resp["order"] = order;
		resp["vehicleAmmo"] = ammo;
		resp["vehicleCoop"] = vcoop; // [coopBase, coopCraft, coopCraftType] per vehicle, aligned with `order`
		resp["spaceUsed"] = craft->getSpaceUsed();
		resp["spaceAvailable"] = craft->getSpaceAvailable();
		resp["customDeployment"] = craft->hasCustomDeployment();
		resp["ok"] = true;
		return;
	}
	if (op == "craft_deployment") // one craft type's generic deployment on THIS machine (read-only)
	{
		const std::string ctype = req.get("craft_type", "").asString();
		const RuleCraft* rule = game->getMod()->getCraft(ctype, false);
		if (!rule) { resp["error"] = "base_screen_op: craft type not found"; return; }
		// <player>: read that player's profile instead, from the Separate campaign's saved form (what a save holds)
		const std::string player = req.get("player", "").asString();
		std::map<std::string, std::vector<std::vector<int> > > stored;
		if (!player.empty())
		{
			bool found = false;
			YAML::YamlRootNodeWriter writer;
			sg->getSeparateCampaign().save(writer);
			YAML::YamlString yaml = writer.emit();
			YAML::YamlRootNodeReader reader(yaml, "craftDeploymentHarness", false);
			for (const auto& p : reader["players"].children())
				if (p["name"].readVal<std::string>("") == player)
				{
					found = true;
					p.tryRead("customRuleCraftDeployments", stored);
				}
			resp["player"] = player;
			resp["playerFound"] = found;
		}
		const auto& data = player.empty() ? sg->getCustomRuleCraftDeployments() : stored;
		const auto it = data.find(ctype);
		Json::Value positions(Json::arrayValue), crafts(Json::arrayValue);
		if (it != data.end())
			for (const auto& v : it->second)
			{
				Json::Value row(Json::arrayValue);
				for (int c : v) row.append(c);
				positions.append(row);
			}
		for (auto* b : *sg->getBases())
			for (auto* c : *b->getCrafts())
				if (c->getRules() == rule)
				{
					Json::Value e(Json::objectValue);
					e["id"] = c->getId();
					e["customDeployment"] = c->hasCustomDeployment();
					e["base"] = b->getName();
					e["owner"] = b->getOwnerPlayerName();
					crafts.append(e);
				}
		resp["saved"] = it != data.end();
		resp["positions"] = positions;
		resp["crafts"] = crafts;
		resp["ok"] = true;
		return;
	}
	InventoryState* invState = topState<InventoryState>(game);
	SavedBattleGame* bg = sg->getSavedBattle();
	if (op != "select" && op != "rename")
		resp["error"] = "base_screen_op: unknown op " + op;
	else if (!invState || !bg)
		resp["error"] = "base_screen_op: no base inventory screen on top (soldiers_inventory / craft_inventory first)";
	else if (bg->getBattleState() != nullptr)
		resp["error"] = "base_screen_op: base screens only - a battle's inventory uses inventory_click";
	if (resp.isMember("error")) return;
	const std::string who = req.get("name", "").asString();
	Soldier* s = nullptr;
	for (size_t i = 0; i <= bg->getUnits()->size() && !s; ++i)
	{
		if (i > 0) invState->btnNextClick(nullptr); // the next-soldier button's own handler
		BattleUnit* u = bg->getSelectedUnit();
		Soldier* gs = u ? u->getGeoscapeSoldier() : nullptr;
		if (gs && gs->getName().find(who) != std::string::npos) s = gs;
	}
	if (!s) { resp["error"] = "base_screen_op: no unit matching name: " + who; return; }
	resp["selected"] = s->getName();
	resp["id"] = s->getId();
	if (op == "rename")
	{
		TextEdit* field = nullptr;
		for (auto* surf : invState->getSurfaces())
			if (auto* t = dynamic_cast<TextEdit*>(surf))
				if (t->getWidth() == 210) { field = t; break; }
		if (!field) { resp["error"] = "base_screen_op: no 210-px name field"; return; }
		field->setText(req.get("text", "").asString());
		invState->edtSoldierChange(nullptr); // the name field's onChange handler (IS :197)
		resp["soldierName"] = s->getName();
	}
	resp["ok"] = true;
}

// TEST-ONLY open_select_destination on ONE
// machine, never forwarded, never read by game logic. Pushes the REAL destination picker for one own craft and LEAVES IT OPEN: the push
// GeoscapeCraftState::btnTargetClick makes after it pops itself (SelectDestinationState({craft}, the geoscape's globe)); no other test command
// opens it (craft_order drives ConfirmDestinationState directly). {craft_id, craft_type (default STR_SKYRANGER)} -> {ok, depth}.
static void coopTestOpenSelectDestination(Game* game, const Json::Value& req, Json::Value& resp)
{
	SavedGame* sg = game->getSavedGame();
	GeoscapeState* geo = topState<GeoscapeState>(game);
	const int craftId = req.get("craft_id", -1).asInt();
	const std::string craftType = req.get("craft_type", "STR_SKYRANGER").asString();
	Craft* craft = nullptr;
	if (sg)
		for (auto* b : *sg->getBases())
			for (auto* c : *b->getCrafts())
				if (!craft && !c->coop && c->getId() == craftId && c->getRules()->getType() == craftType)
					craft = c;
	if (!sg)
		resp["error"] = "open_select_destination: no save loaded";
	else if (!geo)
		resp["error"] = "open_select_destination: no GeoscapeState on top";
	else if (!craft)
		resp["error"] = "open_select_destination: no matching own craft";
	else
	{
		game->pushState(new SelectDestinationState(std::vector<Craft*>{ craft }, geo->getGlobe()));
		resp["depth"] = (int)game->getStates().size();
		resp["ok"] = true;
	}
}

bool TestServer::executeIntrospect13(const std::string& cmd, const Json::Value& req, Json::Value& resp)
{
	// the join-check hooks ride this dispatcher so execute()'s own chain does not grow
	if (executeJoinChecks14(cmd, req, resp))
		return true;
	if (executeCursorColours(cmd, req, resp))
		return true;
	if (executeClockRule(cmd, req, resp))
		return true;
	if (executeVoteRule(cmd, req, resp))
		return true;
	if (executeOrderLine(cmd, req, resp))
		return true;
	if (executePeerMarks(cmd, req, resp))
		return true;
	if (executeSeats(cmd, req, resp))
		return true;
	if (executeGeoCursors(cmd, req, resp))
		return true;
	if (executeGeoCursorMarks(cmd, req, resp))
		return true;
	if (executeMissionLinks(cmd, req, resp))
		return true;
	if (executeCampaignRoster(cmd, req, resp))
		return true;
	if (executeSiteWatch(cmd, req, resp))
		return true;
	if (executeTopScreen(cmd, req, resp))
		return true;
	if (executeTexts(cmd, req, resp))
		return true;
	if (executeBattleScriptValues(cmd, req, resp))
		return true;
	if (executeBattleEvents(cmd, req, resp))
		return true;
	// coop: desync and crash report hooks (report_show, report_notice, report_raise, report_set_mode,
	// report_click_notice, report_state)
	if (cmd.compare(0, 7, "report_") == 0 && CoopReport::executeTestCommand(_game, cmd, req, resp))
		return true;
	// coop: bug report and feature request hooks (feedback_state, feedback_set, feedback_add_shot_file,
	// feedback_remove_shot, feedback_send, feedback_clear, feedback_image_limit, feedback_open, feedback_form_state)
	if (cmd.compare(0, 9, "feedback_") == 0 && CoopFeedback::executeTestCommand(_game, cmd, req, resp))
		return true;
	// coop: the text box screen (textarea_open, textarea_state, textarea_set, textarea_close)
	if (cmd.compare(0, 9, "textarea_") == 0 && CoopTextAreaTest::executeTestCommand(_game, cmd, req, resp))
		return true;
	// open_craft_info takes two request shapes: {craftId, craftType[, base]} is answered below, {base, craft_id}
	// (a named base, which may be the other player's) by executeShared10.
	if (cmd == "open_craft_info" && !req.isMember("craftId") && !req.isMember("craftType"))
		return false;
	if (cmd != "event_log" && cmd != "event_state" && cmd != "hash_now"
		&& cmd != "corrupt_bucket" && cmd != "corrupt_next_blob" && cmd != "force_send_failure"
		&& cmd != "force_server_error" // coop (TEST-ONLY hook)
		&& cmd != "hold_blob_ack"
		&& cmd != "hold_battle_accept" && cmd != "hold_save_reply" // coop (TEST-ONLY hooks)
		&& cmd != "throw_next_rx" // coop (TEST-ONLY hook)
		&& cmd != "open_transformation" && cmd != "set_soldier_dead" && cmd != "transform_probe" && cmd != "voice_probe"
		&& cmd != "battle_intent" && cmd != "inject_ev"
		&& cmd != "reveal_state" && cmd != "reveal_drop" && cmd != "reveal_base"
		&& cmd != "reveal_hostile_pass"
		&& cmd != "defer_intents"
		&& cmd != "set_soldier_training" && cmd != "soldier_training_probe"
		&& cmd != "soldier_fx_probe" && cmd != "set_soldier_dogfight_xp"
		&& cmd != "battle_halt_walk" && cmd != "battle_halt_walk_before_step"
		&& cmd != "battle_reserve"
		&& cmd != "open_craft_pilots" && cmd != "craft_pilots_probe" && cmd != "set_craft_pilots"
		&& cmd != "omit_turn_mode"
		&& cmd != "battle_teleport_unit" && cmd != "battle_teleport_all"
		&& cmd != "battle_set_unit_state"
		&& cmd != "battle_set_tile" && cmd != "delta_drop_next" && cmd != "hash_timing"
		&& cmd != "light_census" && cmd != "light_recompute" && cmd != "light_probe_reset"
		&& cmd != "battle_strip_unit"
		&& cmd != "open_soldier_info" && cmd != "set_soldier_rank" && cmd != "soldier_attr_probe"
		&& cmd != "open_alloc_screen" && cmd != "alloc_screen_probe" && cmd != "set_soldier_recovery"
		&& cmd != "synced_options_state" && cmd != "synced_option_request" && cmd != "options_save" && cmd != "synced_apply_hold"
		&& cmd != "option_values" && cmd != "shared_update_defer"
		&& cmd != "battle_end_turn_ready"
		&& cmd != "screen_rows" && cmd != "screen_set_amount" && cmd != "screen_pick_base"
		&& cmd != "followup_state"
		&& cmd != "mission_stats_pad"
		&& cmd != "prod_fx_probe"
		&& cmd != "prodwin_probe"
		&& cmd != "battle_visibility_rule"
		&& cmd != "screen_pixels"
		&& cmd != "battle_camera_center"
		&& cmd != "path_probe"
		&& cmd != "research_probe"
		&& cmd != "field_poke" && cmd != "synced_census" // (TEST-ONLY, read-only)
		&& cmd != "set_touch_modifiers" && cmd != "forget_research"
		&& cmd != "research_check" && cmd != "can_use_weapon" && cmd != "set_research_sync"
		&& cmd != "clear_warning"
		&& cmd != "toggle_probe" && cmd != "set_toggle_state" && cmd != "open_craft_info"
		&& cmd != "dismiss_arm" && cmd != "dismiss_arm_state"
		&& cmd != "slow_top"
		&& cmd != "display_rules" && cmd != "debrief_state"
		&& cmd != "geo_event_probe"
		&& cmd != "sel_state" && cmd != "set_autosell"
		&& cmd != "screen_push"
		&& cmd != "inventory_move" && cmd != "inventory_unload"
		&& cmd != "soldier_layouts"
		&& cmd != "base_screen_op"
		&& cmd != "open_select_destination"
		&& cmd != "soldier_record" && cmd != "coop_file_info")
	{
		return false;
	}

	if (cmd == "event_log")
	{
		const std::uint32_t tailCount = req.get("tail", 50u).asUInt();
		const std::size_t held = CoopEventLog::size();
		const std::size_t want = std::min<std::size_t>(held, tailCount);
		Json::Value events(Json::arrayValue);
		for (std::size_t i = held - want; i < held; ++i)
		{
			const CoopEventLog::Entry& e = CoopEventLog::at(i);
			Json::Value je;
			je["seq"] = e.seq;
			je["actionId"] = e.actionId;
			je["kind"] = std::string(e.kind);
			je["h"] = e.hasHash;
			events.append(je);
		}
		resp["events"] = events;
		resp["ok"] = true;
	}
	else if (cmd == "event_state")
	{
		BattleAuthority& a = coopBattleAuthority();
		resp["lastSeqEmitted"] = CoopEmit::lastSeqEmitted();
		resp["lastSeqApplied"] = CoopPump::lastSeqApplied();
		resp["queueDepth"] = CoopPump::queueDepth();
		resp["phase"] = coopTestPhaseName(a.phase.load());
		resp["hostSim"] = a.hostSim.load();
		resp["localSeat"] = a.localSeat.load();
		resp["battleId"] = a.battleId.load();
		// The client intent tracker's own state (ClientIntentState.
		// lastDeny) - the {iseq,reason} object from the most recent
		// bt_deny this machine received this battle, or null if none yet.
		resp["lastDeny"] = CoopArbiter::lastDeny();
		resp["desyncSeen"] = a.desyncFrozen.load() || coopDesyncSeenLatched(); // coop: a repaired desync stays seen
		// How
		// many times coopBlockLocalExecution() has refused a LOCAL execution in
		// BattlescapeGame::primaryAction on this machine. Test introspection
		// only - never read by game logic.
		//
		// It exists so "a client ground-click mints NOTHING" is PROVABLE rather
		// than inferable. Every other observable of that assertion is an
		// ABSENCE (no BState, no TU change, buckets still EQUAL), and an absence
		// is equally consistent with a click that never reached primaryAction at
		// all - a broken injection recipe, a modal swallowing the event, the
		// wrong viewport. This counter says the click ARRIVED and was refused.
		resp["coopLocalExecBlocked"] = coopLocalExecutionBlocks();
		// The thin-client tripwire: the second player's
		// "never simulates" probes (BattleAuthority.h). Battle-scoped - reset
		// by resetBattleAuthority(). test_thin_client_tripwire.py reads them;
		// coopClientBStateTripwire() / coopSkipClientPanic() are their only writers.
		// coopClientBStateLastSite is "<site>:<dynamic type name>" of the last
		// refused push ("<site>:endTurnRequest" for the null end-turn marker),
		// "" before any refusal.
		resp["coopClientBStatePushes"] = coopClientBStatePushes();
		resp["coopClientBStateLastSite"] = coopClientBStateLastSite();
		resp["coopClientPanicSkipped"] = coopClientPanicSkipped();
		// The
		// delta core's probes (CoopDelta.h), battle-scoped, reset by
		// resetBattleAuthority(). Written by the delta core (host:
		// seed/attach/absorb/flushSync; client: CoopApply::applyDelta).
		// Timings are this machine's own measurements, never on the wire.
		{
			const CoopDelta::Probes dp = CoopDelta::probes();
			resp["deltaArmed"] = dp.armed;
			resp["deltaSeeds"] = dp.seeds;
			resp["deltaEvsEmitted"] = dp.evsEmitted;
			resp["deltaEvsApplied"] = dp.evsApplied;
			resp["deltaFieldsApplied"] = dp.fieldsApplied;
			resp["deltaUnresolved"] = dp.unresolved;
			resp["deltaAddExisting"] = dp.addExisting;
			resp["deltaRemoveMissing"] = dp.removeMissing;
			resp["deltaUnsupported"] = dp.unsupported;
			resp["deltaAbsorbed"] = dp.absorbed;
			resp["deltaDropped"] = dp.dropped;
			resp["lastDelta"] = CoopDelta::lastDelta();
			resp["deltaDiffUsLast"] = dp.diffUsLast;
			resp["deltaDiffUsMax"] = dp.diffUsMax;
			resp["deltaBytesLast"] = dp.bytesLast;
			resp["deltaBytesMax"] = dp.bytesMax;
			resp["hashUsLast"] = dp.hashUsLast;
			resp["hashUsMax"] = dp.hashUsMax;
			resp["deltaApplyUsLast"] = dp.applyUsLast;
			resp["deltaApplyUsMax"] = dp.applyUsMax;
			resp["syncEvsEmitted"] = dp.syncEvsEmitted;
			resp["syncEvsApplied"] = dp.syncEvsApplied;
			resp["sightEvsEmitted"] = dp.sightEvsEmitted;
			resp["sightEvsApplied"] = dp.sightEvsApplied;
			// The client delta applier's light
			// recomputes (CoopDelta.h), battle-scoped, same reset.
			resp["lightLocalCalls"] = dp.lightLocalCalls;
			resp["lightWholeCalls"] = dp.lightWholeCalls;
			resp["lightUsMax"] = dp.lightUsMax;
			resp["lastLight"] = CoopDelta::lastLight();
			// The host-local combat context count
			// (host) and the cue probes (host emitted / client applied),
			// battle-scoped, same reset. The contexts, cue hooks and client cue-kind
			// branch write them.
			resp["hostCombatContexts"] = dp.hostCombatContexts;
			resp["cueCounts"] = CoopDelta::cueCounts();
			resp["lastCue"] = CoopDelta::lastCue();
			// Quiescences the arming guard
			// deferred (host).
			resp["armingDeferrals"] = dp.armingDeferrals;
			// The hash-
			// coverage probes, battle-scoped, same reset. Client: how often
			// CoopHashCheck::verify compared each bucket, and the last verify's
			// bucket list; host / client: the saveBlob timings.
			resp["hashVerifyCounts"] = CoopDelta::hashVerifyCounts();
			resp["lastHashVerify"] = CoopDelta::lastHashVerify();
			resp["saveBlobUsLast"] = dp.saveBlobUsLast;
			resp["saveBlobUsMax"] = dp.saveBlobUsMax;
			resp["saveBlobVerifyUsLast"] = dp.saveBlobVerifyUsLast;
			resp["saveBlobVerifyUsMax"] = dp.saveBlobVerifyUsMax;
			// The host's action-context probes,
			// battle-scoped, same reset (a client reports its own empty values).
			// The context begin and close paths write them.
			// contextsClosedAtEndTurn is a diagnostic.
			resp["contextsOpened"] = CoopDelta::contextsOpened();
			resp["closedContexts"] = CoopDelta::closedContexts();
			resp["contextsClosedAtEndTurn"] = dp.contextsClosedAtEndTurn;
			resp["contextBeginRefused"] = dp.contextBeginRefused;
			// The host's ring of the last 32
			// attached deltas by seq, each with its added/removed ids per class
			// (a client reports its own empty ring). Same reset.
			resp["deltaRing"] = CoopDelta::deltaRing();
			// The SESSION-LIFETIME battleEnd record (CoopDelta.h) -
			// cleared only by initBattleAuthority(), so it survives the disconnect
			// resets of a skirmish end. The host hook, client applier and pump
			// consumer write it.
			resp["battleEnd"] = CoopDelta::battleEndRecord();
			// The SESSION-LIFETIME stage record (CoopDelta.h), both
			// machines, never reset. The host stage hook and client applier write it.
			resp["stage"] = CoopDelta::stageRecord();
			// The fatal-wounds vote's session-lifetime probe record
			// (CoopArbiter.h), both machines; cleared only by initBattleAuthority().
			resp["fatalVote"] = coopFatalVoteProbe();
			// The abort vote's session-lifetime probe record (CoopArbiter.h), both machines; cleared only by
			// initBattleAuthority().
			resp["abortVote"] = coopAbortVoteProbe();
		}
		// The CLIENT's order-feedback bookkeeping. `inFlight` null after a
		// timeout is the observable proof the one-slot intent lock was RELEASED
		// (without the timeout, a lost intent would lock its unit for the rest of
		// the battle), and `lateAnswersIgnored` is what makes "a late ack/deny
		// changes nothing" a DELIVERED-then-ignored assertion instead of an
		// absence - the same non-vacuity rule the coopLocalExecBlocked counter
		// follows.
		resp["inFlight"] = CoopArbiter::inFlightIntent();
		resp["intentTimeouts"] = CoopArbiter::intentTimeouts();
		resp["lastTimedOutIseq"] = CoopArbiter::lastTimedOutIseq();
		resp["lateAnswersIgnored"] = CoopArbiter::lateAnswersIgnored();
		// The combat-intent probes (CoopArbiter.h), battle-scoped.
		resp["coopIntentsSent"] = CoopArbiter::intentsSent();
		resp["intentsReceived"] = CoopArbiter::intentsReceived();
		resp["lastActionHalt"] = CoopArbiter::lastActionHalt();
		resp["lastAftermath"] = CoopArbiter::lastAftermath();
		// The in-battle inventory probes (CoopArbiter.h), battle-scoped.
		resp["invLocalWrites"] = CoopArbiter::invLocalWrites();
		resp["invLastWarning"] = CoopArbiter::invLastWarning();
		resp["invGuard"] = CoopArbiter::invGuard();
		// The host's own-inventory sync latch and the client's inventory force-close (CoopDelta.h; reset
		// only by initBattleAuthority(), so they survive the client's battle_end teardown), and the count of texts
		// put on the inventory's own message line (battle-scoped with the probes above). The latch, pump consumer
		// and force-close write the first two.
		resp["invHostDirty"] = CoopDelta::hostInventoryLatchProbe();
		resp["invForcedCloses"] = CoopDelta::inventoryForceCloseProbe();
		resp["invWarningWrites"] = CoopDelta::invWarningWrites();
		// The HOST's covered-battle driver and host screen check probes (CoopDelta.h; zeroed and reset with the
		// inventory probes above by initBattleAuthority() only).
		resp["hostCovered"] = CoopDelta::hostCoveredProbe();
		resp["hostScreens"] = CoopDelta::hostScreensProbe();
		// The rename order's probe (CoopArbiter.h; zeroed and reset with the probes above). The client send and
		// host apply write it.
		resp["renames"] = CoopArbiter::renamesProbe();
		resp["armKey"] = g_armKey; // TEST-ONLY battle_arm_key's record
		// The pre-battle equip phase's state and counters (CoopDelta.h equipProbe; the state resets with the battle,
		// the counters only in initBattleAuthority()).
		resp["equip"] = CoopDelta::equipProbe();
		// HOST - the envelopes onIntent
		// took into its checks, {iseq, kind, actorId, skill} (the wire `skill` field).
		resp["intentsReceivedLog"] = CoopArbiter::intentsReceivedLog();
		// The seat this machine believes owns the host's execution slot right now
		// (-1 = idle / cannot attribute) - the input to the seat-attributed wait
		// banner, exposed so a test can prove the ATTRIBUTION, not just the text.
		resp["busyOwnerSeat"] = CoopArbiter::busyOwnerSeat();
		// HOST: the seats whose order waits, longest waiting first (three or more players).
		resp["orderLine"] = CoopArbiter::orderLine();
		// The CLIENT's new-contact count
		// (CoopArbiter::visibleHostileCount) - a pure read (the cancel policy's toggle-3 basis).
		resp["visibleHostileCount"] = CoopArbiter::visibleHostileCount();
		// THIS BATTLE's turn mode - the live
		// BattleAuthority mirror, i.e. what the host stamped on battle_offer and
		// the client mirrored. Reported so a test can prove the TRANSPORT (host
		// stamps -> client mirrors) rather than inferring it from behaviour.
		resp["turnMode"] = coopTurnModeName(coopBattleAuthority().turnMode);
		// ...and this machine's own remembered preference, which on a CLIENT is
		// deliberately IRRELEVANT - asserting that the two can differ is
		// how the mirror is proven to come off the wire.
		resp["optionTurnMode"] = Options::CoopTurnMode;
		// Walk-atom
		// introspection.
		//
		// `lastWalk` is the ONLY window a test has onto the walk's per-step
		// PAYLOAD - CoopEventLog is a fixed POD ring and deliberately carries
		// none (BattlePump.h), so `event_log` can prove the KINDS and the seq
		// order but never that stepIndex increases or that the completion
		// restate's path matches the steps. Populated on BOTH machines (host at
		// emit, client at apply), so a test compares the two views of the SAME
		// walk instead of trusting one.
		resp["lastWalk"] = CoopArbiter::lastWalk();
		resp["recentWalks"] = CoopArbiter::recentWalks();
		// The two walk-arm counters. `coopWalkArmEntered` is the DELIVERY PROOF
		// a test needs now that a client ground click can legitimately
		// be FORWARDED instead of refused (so coopLocalExecBlocked above no longer
		// moves for it), and `coopWalkIntentsSent` separates "the click became an
		// ORDER" from "the click reached the arm and the pathfinder found no route".
		resp["coopWalkArmEntered"] = coopWalkArmEntries();
		resp["coopWalkIntentsSent"] = coopWalkIntentsFromClick();
		// this CLIENT's own reserve rule. Without these two the step-1
		// case could only be asserted as an ABSENCE ("nothing left the client"),
		// which any unrelated failure also produces.
		resp["coopWalkReserveRefusals"] = CoopArbiter::walkReserveRefusals();
		resp["coopWalkCostRefusals"] = CoopArbiter::walkCostRefusals(); // the first step's TU / energy check
		resp["coopWalkReserveTruncations"] = CoopArbiter::walkReserveTruncations();
		// The door atom's three counters. Emitted and
		// applied are what turn "the door is open on both machines" from a
		// coincidence into a DELIVERY proof (a door that never crossed the wire
		// and a door that did both end with the same tile_info reading if the
		// client happened to open it locally - which is exactly the hybrid-
		// authority bug class the host-authoritative battle prevents).
		// `coopDoorInTurnUnsupported` is a RETIRED fallback's counter, kept as a
		// tripwire and asserted at zero.
		resp["coopDoorEvsEmitted"] = coopDoorEvsEmitted();
		resp["coopDoorEvsApplied"] = coopDoorEvsApplied();
		resp["coopDoorInTurnUnsupported"] = coopDoorInTurnUnsupported();
		// The door TU-reserve fairness waive
		// counter - the positive control that the host's own reserve was
		// neutralised for a CLIENT-ORIGIN door open, not just coincidentally
		// absent.
		resp["coopDoorReserveWaived"] = coopDoorReserveWaived();
		// The spot atom's payload window and its two
		// delivery counters, exactly the lastWalk / door-counter precedents
		// above. `lastSpot` is the only place `seen` and `haltStep` are visible
		// at all (CoopEventLog is a payload-free POD ring), and the counters are
		// what separate "the client APPLIED a spot ev" from "the client happened
		// to compute the same set itself" - a client still runs its own
		// calculateUnitsInFOV (only its TILE half is suppressed), so the set
		// alone proves nothing. MEASURED with a control build, not argued.
		resp["lastSpot"] = CoopArbiter::lastSpot();
		resp["coopSpotEvsEmitted"] = coopSpotEvsEmitted();
		resp["coopSpotEvsApplied"] = coopSpotEvsApplied();
		// the last carried coopItemIdCtr value THIS
		// machine's coopLoadItemIdCtr actually stored (0 if the adopt hook
		// never ran - SP, no key, or not a coop battle), and how many times it
		// refused to lower the counter (must be 0 in a clean two-machine run).
		resp["itemIdCtrAdopted"] = coopItemIdCtrAdopted();
		resp["itemIdCtrRefused"] = coopItemIdCtrRefused();
		// The host input freeze's delivery-proof counter and the
		// turn-counter mirror's tripwire counter. Both battle-scoped, both zero outside a
		// coop battle in flight.
		resp["coopHostInputFrozenRefusals"] = CoopBattleUi::coopHostInputFrozenRefusals();
		resp["turnMirrorFired"] = CoopHandshake::coopTurnMirrorFired();
		// Ghost stepper: display-only replay counters. `ghostEnqueued`/
		// `ghostCompleted` are the DELIVERY proof (an ev applied -> a ghost
		// queued -> it ran its interpolation to completion) rather than an
		// absence any unrelated failure could also produce; `ghostQueueDepth`
		// is how many units have a ghost mid-sweep RIGHT NOW. All three are
		// read-only test introspection, never fed back into game logic.
		resp["ghostEnqueued"] = (int)CoopGhost::enqueuedCount();
		resp["ghostCompleted"] = (int)CoopGhost::completedCount();
		resp["ghostQueueDepth"] = (int)CoopGhost::queueDepth();
		// CoopPump::reset() calls by the thread that ran them (BattlePump.h).
		resp["battleResets"]["onMain"] = CoopPump::resetsOnMain();
		resp["battleResets"]["offMain"] = CoopPump::resetsOffMain();
		// The last ghost this machine enqueued - kind/
		// frames/fixed-duration/owning-seat, proving the per-seat pacing
		// derivation delivered
		// rather than only that a ghost ran, which the counters above prove.
		{
			const CoopGhost::GhostLastView gl = CoopGhost::lastGhost();
			Json::Value ghostLastJ(Json::objectValue);
			ghostLastJ["kind"] = gl.kind;
			ghostLastJ["frames"] = gl.frames;
			ghostLastJ["ms"] = (int)gl.ms;
			ghostLastJ["seat"] = gl.seat;
			resp["ghostLast"] = ghostLastJ;
		}
		// The combat
		// display probes. combatGhost (both machines), derivedPaths (CLIENT:
		// the probe-only path re-derivation of each applied `shot`), rngSeed (the sim RNG state, read only),
		// shotTrajectories (HOST: the last 16 shots' trajectory length and speed).
		resp["combatGhost"] = CoopGhost::combatProbe();
		// The `turn` ghost ends (counts + ring), both machines.
		resp["turnGhost"] = CoopGhost::turnGhostProbe();
		// The death ghost probe (
		// counts, queue depth and records), both machines.
		resp["displayTwo"] = CoopGhost::displayTwoProbe();
		// The battle-message probe - counts, queueDepth, the decided-message ring and the CLIENT's `seen` list (applied
		// message cues with the top state), both machines (CoopBattleUi.h messagesProbe()).
		resp["messages"] = CoopBattleUi::messagesProbe();
		// The camera probe - this machine's live camera offset, view level and follow flag, the
		// CLIENT's camera-move records and the HOST's guard counters, both machines (CoopGhost.h cameraProbe()).
		resp["camera"] = CoopGhost::cameraProbe();
		resp["walkSounds"] = coopWalkSoundProbe(); // TEST-ONLY walk-sound probe (CoopArbiter.h)
		// The hit-log mirror probe - the HOST's noted / sent / pending entries, the CLIENT's applied
		// and locally suppressed ones, the last 32 {seq, t, f, k}, both machines (CoopDelta.h
		// coopHitLogMirrorProbe()).
		resp["hitLogMirror"] = coopHitLogMirrorProbe();
		resp["derivedPaths"] = CoopGhost::derivedPaths();
		resp["rngSeed"] = Json::Value::Int64((int64_t)RNG::getSeed());
		resp["shotTrajectories"] = coopShotTrajectories();
		// The HOST's own death steps, each animated death's poses in ms from its first think (CoopDelta.h).
		resp["deathSteps"] = coopDeathSteps();
		// The HOST's skipped projectile flights (CoopDelta.h).
		resp["projectileSkips"] = coopProjectileSkips();
		// The TEST-ONLY draw probe (CoopDelta.h).
		resp["drawProbe"] = coopDrawProbe();
		resp["sideChangeReveal"] = coopSideChangeRevealProbe(); // the TEST-ONLY side-change reveal probe (CoopDelta.h)
		resp["walkPace"] = coopWalkPace(); // the TEST-ONLY walk-pace probe (CoopDelta.h)
		resp["walkTiming"] = coopWalkTiming(); // the TEST-ONLY walk-timing probe (CoopDelta.h)
		// Per-seat animation-pacing introspection. `local`
		// is this machine's own raw dials; `seats` is this machine's current
		// view of the table (connected+valid seats only); `floor` is the
		// slowest-wins fallback (null outside a coop battle, since floor()
		// would be meaningless there); `lastRead` proves WHICH dial the most
		// recent speedFor() call actually used and for whom (the delivery
		// proof, the coopWalkArmEntered precedent).
		{
			auto whichName = [](int w) -> const char*
			{
				switch (w)
				{
				case (int)CoopSpeed::Alien: return "alien";
				case (int)CoopSpeed::Fire: return "fire";
				default: return "xcom";
				}
			};
			Json::Value speed(Json::objectValue);
			const CoopSpeed::Triple local = CoopSpeed::localTriple();
			Json::Value localJ(Json::objectValue);
			localJ["xcom"] = local.xcom;
			localJ["alien"] = local.alien;
			localJ["fire"] = local.fire;
			speed["local"] = localJ;
			Json::Value seatsJ(Json::arrayValue);
			for (int s = 0; s < CoopSpeed::kMaxSeats; ++s)
			{
				if (!CoopSpeed::seatValid(s))
					continue;
				const CoopSpeed::Triple t = CoopSpeed::seatTriple(s);
				Json::Value entry(Json::objectValue);
				entry["seat"] = s;
				entry["xcom"] = t.xcom;
				entry["alien"] = t.alien;
				entry["fire"] = t.fire;
				seatsJ.append(entry);
			}
			speed["seats"] = seatsJ;
			if (isCoopBattle())
			{
				const CoopSpeed::Triple f = CoopSpeed::floor();
				Json::Value floorJ(Json::objectValue);
				floorJ["xcom"] = f.xcom;
				floorJ["alien"] = f.alien;
				floorJ["fire"] = f.fire;
				speed["floor"] = floorJ;
			}
			else
			{
				speed["floor"] = Json::Value();
			}
			speed["seq"] = CoopSpeed::seq();
			speed["synced"] = CoopSpeed::synced();
			const CoopSpeed::LastRead lr = CoopSpeed::lastRead();
			Json::Value lastReadJ(Json::objectValue);
			lastReadJ["which"] = whichName(lr.which);
			lastReadJ["value"] = lr.value;
			lastReadJ["seat"] = lr.seat;
			speed["lastRead"] = lastReadJ;
			speed["reportsSent"] = (int)CoopSpeed::reportsSent();
			speed["tablesRecv"] = (int)CoopSpeed::tablesRecv();
			speed["quickModeIgnored"] = (int)CoopSpeed::quickModeIgnored();
			resp["speed"] = speed;
		}
		// This machine's own (machine-local, saveBlob-EXCLUDED) reserve settings -
		// per-machine values, which the client
		// enforces for itself.
		{
			SavedGame* sgR = _game->getSavedGame();
			SavedBattleGame* bgR = sgR ? sgR->getSavedBattle() : nullptr;
			resp["tuReserved"] = bgR ? (int)bgR->getTUReserved() : -1;
			resp["kneelReserved"] = bgR ? bgR->getKneelReserved() : false;
		}
		// The readiness
		// tally. The raw side-phase counter is reported SEPARATELY from the
		// last APPLIED-or-EMITTED tally's own `turn` - the latter stays
		// frozen through the two INERT phases of a full cycle (hostile,
		// neutral in the classic fixture), so a test's "3 vs 1" and
		// "the tally-applied counter advances exactly once per cycle"
		// assertions both need to tell the two apart.
		// `coopEndTurnTalliesSeen` is the "+1" a test asserts on a genuine
		// (non-inert) tally application; it does NOT move on an inert
		// boundary.
		resp["coopEndTurnPhaseCounter"] = CoopEndTurn::phaseCounter();
		{
			Json::Value tally(Json::objectValue);
			tally["turn"] = CoopEndTurn::tallyTurn();
			tally["side"] = CoopEndTurn::tallySide();
			tally["count"] = CoopEndTurn::tallyCount();
			tally["needed"] = CoopEndTurn::tallyNeeded();
			Json::Value readySeats(Json::arrayValue);
			for (int s : CoopEndTurn::tallyReadySeats())
				readySeats.append(s);
			tally["ready"] = readySeats;
			// The last tally
			// MESSAGE's own activeSeat field (the wire echo) - distinct from
			// the top-level coopActiveSeat below (the "honoured" mirror).
			tally["activeSeat"] = CoopEndTurn::tallyActiveSeat();
			resp["coopEndTurnTally"] = tally;
		}
		resp["coopEndTurnTalliesSeen"] = CoopEndTurn::talliesSeen();
		// the traditional baton's HONOURED
		// value on BattleAuthority - the same field coopMayCommand() reads
		// and nothing else. NOT the wire echo of the last tally that
		// arrived: applyTallySnapshot() writes this only when a tally's
		// `turn` matches this machine's own last APPLIED side_transition
		// counter, so a stale-turn tally leaves it untouched and a test
		// reading it here always sees the honoured value, not the last
		// thing that arrived. -1 = no baton (parallel mode, or before the
		// first tally of a side); reads the same way on both machines.
		resp["coopActiveSeat"] = coopBattleAuthority().activeSeat.load();
		// the ONE pending tally's turn, or -1
		// when nothing is buffered - the lifecycle of the buffer that makes
		// the honoured value deterministic across a side boundary. Read-only,
		// test-only, never forwarded on the wire.
		resp["coopPendingTallyTurn"] = coopBattleAuthority().pendingTallyTurn.load();
		// The guest-roster
		// census vacuity guard - proof the battle_roster_contrib roster
		// actually travelled, not just an absence any unrelated failure could
		// also produce. `sent` is THIS machine's own last-computed census
		// count (client: >= 1 once it has a guest seated on a peer craft;
		// host/SHARED: 0, nothing to contribute). `soldiers[seat]` is the
		// HOST's per-seat stored count (coopGuestContribStoredCount());
		// `recvSeats` lists which seats currently have a non-empty store.
		{
			Json::Value guestContrib(Json::objectValue);
			guestContrib["sent"] = coopGuestContribLastSentCount();
			Json::Value recvSeats(Json::arrayValue);
			Json::Value perSeatCounts(Json::arrayValue);
			for (int s = 0; s < 4; ++s)
			{
				int n = coopGuestContribStoredCount(s);
				perSeatCounts.append(n);
				if (n > 0)
					recvSeats.append(s);
			}
			guestContrib["recvSeats"] = recvSeats;
			guestContrib["soldiers"] = perSeatCounts;
			// THIS machine's last census count of its own parked tanks, and the HOST's stored count per seat.
			guestContrib["vehSent"] = coopGuestContribLastSentVehicles();
			Json::Value perSeatVehicles(Json::arrayValue);
			for (int s = 0; s < 4; ++s)
				perSeatVehicles.append(coopGuestContribStoredVehicles(s));
			guestContrib["vehicles"] = perSeatVehicles;
			resp["guestContrib"] = guestContrib;
		}
		// THIS machine's research-mode inputs and the per-seat research store.
		// `separate` = coopResearchSeparate(); `liveCount` = the live world's
		// discovered-topic count (-1 when there is no world: event_state
		// answers before one exists); `seats[s]` for s 0..3 =
		// {seat, stored, count, unknown} (coopSeatResearchStored/Count/Unknown).
		// Read-only, test-only.
		{
			connectionTCP* coopRM = _game->getCoopMod();
			SavedGame* sgRM = _game->getSavedGame();
			Json::Value researchMode(Json::objectValue);
			researchMode["campaign"] = coopRM->getCoopCampaign();
			researchMode["shared"] = coopRM->isSharedCampaign();
			researchMode["sync"] = coopRM->_enable_research_sync;
			researchMode["coopBattle"] = isCoopBattle();
			researchMode["separate"] = coopResearchSeparate(_game);
			researchMode["liveCount"] = sgRM ? (int)sgRM->getDiscoveredResearch().size() : -1;
			Json::Value seatsRM(Json::arrayValue);
			for (int s = 0; s < 4; ++s)
			{
				Json::Value e(Json::objectValue);
				e["seat"] = s;
				e["stored"] = coopSeatResearchStored(s);
				e["count"] = coopSeatResearchCount(s);
				e["unknown"] = coopSeatResearchUnknown(s);
				seatsRM.append(e);
			}
			researchMode["seats"] = seatsRM;
			resp["researchMode"] = researchMode;
		}
		resp["ok"] = true;
	}
	else if (cmd == "hash_now")
	{
		SavedGame* sg = _game->getSavedGame();
		SavedBattleGame* bg = sg ? sg->getSavedBattle() : nullptr;
		if (!bg)
		{
			resp["error"] = "hash_now: no live battle";
		}
		else
		{
			const bool full = req.get("full", false).asBool();
			std::set<std::string> want;
			if (full)
			{
				for (int i = 0; i < SharedEcon::BATTLE_HASH_BUCKETS; ++i)
					want.insert(SharedEcon::battleHashBucketName(i));
				want.insert("saveBlob");
				// The ninth (fog) bucket. The
				// bucket is asked for unconditionally here and OMITTED below when
				// there is no coop hostile storage to hash (SP, non-coop battle,
				// unallocated) - key ABSENT, never a zero.
				want.insert("revealHostile");
			}
			else if (req.isMember("buckets") && req["buckets"].isArray())
			{
				for (const auto& b : req["buckets"])
					want.insert(b.asString());
			}

			Json::Value h(Json::objectValue);

			bool needCore = false;
			for (int i = 0; i < SharedEcon::BATTLE_HASH_BUCKETS && !needCore; ++i)
				needCore = (want.count(SharedEcon::battleHashBucketName(i)) != 0);

			if (needCore)
			{
				SharedEcon::BattleHashSet hs;
				if (SharedEcon::computeBattleHashes(bg, hs))
				{
					for (int i = 0; i < SharedEcon::BATTLE_HASH_BUCKETS; ++i)
					{
						const char* name = SharedEcon::battleHashBucketName(i);
						if (want.count(name))
							h[name] = coopTestHex64(SharedEcon::battleHashBucketValue(hs, i));
					}
				}
			}
			if (want.count("saveBlob"))
			{
				std::uint64_t sb = 0;
				if (SharedEcon::computeSaveBlobHash(bg, sb))
					h["saveBlob"] = coopTestHex64(sb);
			}
			if (want.count("revealHostile"))
			{
				// Computed OUT OF BAND because
				// its source is CoopMod storage, not the battle document, so
				// computeBattleHashes() cannot see it. computeHash() returns false
				// exactly when there is nothing allocated - SP, any non-coop
				// battle, or a coop battle that has not reached phase Active - and
				// the key is then simply absent.
				std::uint64_t rh = 0;
				if (CoopFog::computeHash(rh))
					h["revealHostile"] = coopTestHex64(rh);
			}

			resp["h"] = h;
			resp["ok"] = true;
		}
	}
	else if (cmd == "corrupt_bucket")
	{
		SavedGame* sg = _game->getSavedGame();
		SavedBattleGame* bg = sg ? sg->getSavedBattle() : nullptr;
		std::string name = req.get("name", "").asString();
		if (!bg)
			resp["error"] = "corrupt_bucket: no live battle";
		else if (!coopCorruptBucket(bg, name))
			resp["error"] = "corrupt_bucket: unknown bucket, or nothing to corrupt: '" + name + "'";
		else
			resp["ok"] = true;
	}
	else if (cmd == "corrupt_next_blob" || cmd == "force_send_failure" || cmd == "force_server_error") // coop: one branch, no new nesting level (C1061)
	{
		// test-only, one-shot; consumed by the NEXT offerBattle() call
		// on the HOST machine (CoopHandshake.h's own doc comment). Harmless
		// (silently cleared at the next teardown) if called with no offer ever
		// following, or on a client (there is no outgoing blob there).
		if (cmd == "force_send_failure")
		{
			// coop (TEST-ONLY, HOST): the host TCP thread's next send to the partner takes its real send-failure
			// branch (onConnect -3, the partner's socket closed). One-shot; inert unless armed. Response {ok, armed}.
			coopTestForceSendFailureArm(req.get("seat", 0).asInt());
			Log(LOG_INFO) << "[coop-test] force_send_failure: armed";
			resp["armed"] = true;
		}
		else if (cmd == "force_server_error")
		{
			// coop (TEST-ONLY, HOST): onConnect -3 from the main thread with the partner's socket still open (a message
			// handler's exception, without the re-queue); updateCoopTask's -3 campaign arm runs at the next pump. Response {ok}.
			coopTestForceServerError();
			Log(LOG_INFO) << "[coop-test] force_server_error: onConnect -3 (main thread)";
		}
		else
			CoopHandshake::requestCorruptNextBlob();
		resp["ok"] = true;
	}
	else if (cmd == "hold_blob_ack")
	{
		// TEST-ONLY, CLIENT.
		// {on: true} arms it: while a battle-handshake blob is awaited the client withholds its per-chunk WAIT_MAP_SENDER
		// ack, so the host's streamer waits after that chunk. {on: false} disarms it and, if an ack was withheld, sends ONE
		// from here (the host's streamer waits for one ack per chunk). Without `on` it only reports. Response {ok, armed,
		// held (acks withheld, not yet released), sent (this call released one)}. Inert unless armed.
		bool sent = false;
		if (req.isMember("on"))
		{
			const bool on = req.get("on", false).asBool();
			// coop: {on: true, scope: "blob" | "base" | "upload" | "world"} (default
			// "blob", as before; an unknown name is "blob"). {on: false} resets the scope to "blob".
			const std::string scope = req.get("scope", "blob").asString();
			// coop: scope "upload" (3): on the host, every world chunk's ack. Scope "world" (4): on the client, the same.
			coopTestHoldBlobAckSetScope(!on ? 0 : scope == "base" ? 1 : scope == "upload" ? 3 : scope == "world" ? 4 : 0);
			const int cleared = coopTestHoldBlobAckArm(on);
			// {on: false, forget: true} sends nothing: the partner the acks were for is gone.
			if (!on && cleared > 0 && !req.get("forget", false).asBool())
			{
				_game->getCoopMod()->sendTCPPacketData("{\"state\" : \"WAIT_MAP_SENDER\"}");
				sent = true;
				Log(LOG_INFO) << "[coop-test] hold_blob_ack: released - one WAIT_MAP_SENDER ack sent (" << cleared
					<< " withheld)";
			}
			else
			{
				Log(LOG_INFO) << "[coop-test] hold_blob_ack: " << (on ? "armed" : "released (nothing withheld)");
			}
		}
		resp["armed"] = coopTestHoldBlobAckArmed();
		resp["held"] = coopTestHoldBlobAckHeld();
		resp["scope"] = coopTestHoldBlobAckScope(); // coop
		resp["sent"] = sent;
		resp["ok"] = true;
	}
	else if (cmd == "hold_battle_accept")
	{
		// coop: TEST-ONLY, CLIENT. {on: true} arms it: the
		// client's onOffer then stashes its battle_accept instead of sending it. {on: false} disarms it and sends the stash, if any, from
		// here. Without `on` it only reports. Response {ok, armed, held (a stash waits), sent (this call sent one)}. Inert unless armed.
		bool sent = false;
		if (req.isMember("on"))
		{
			const bool on = req.get("on", false).asBool();
			coopTestHoldBattleAcceptArm(on);
			Json::Value stash;
			if (!on && coopTestHoldBattleAcceptTake(stash))
			{
				CoopEmit::sendBattle(stash);
				sent = true;
				Log(LOG_INFO) << "[coop-test] hold_battle_accept: released - battle_accept sent (battleId="
					<< stash.get("battleId", 0u).asUInt() << ")";
			}
		}
		resp["armed"] = coopTestHoldBattleAcceptArmed();
		resp["held"] = coopTestHoldBattleAcceptHeld();
		resp["sent"] = sent;
		resp["ok"] = true;
	}
	else if (cmd == "hold_save_reply")
	{
		// coop: TEST-ONLY, HOST. {on: true} arms it: the
		// host keeps its SEND_FILE_HOST_SAVE_PROGRESS go-ahead for the partner's save-progress stream. {on: false} disarms it and sends the
		// held go-ahead, if any, from here. Without `on` it only reports. Response {ok, armed, held, sent}. Inert unless armed.
		bool sent = false;
		if (req.isMember("on"))
		{
			const bool on = req.get("on", false).asBool();
			if (coopTestHoldSaveReplyArm(on))
			{
				Json::Value reply;
				reply["state"] = "SEND_FILE_HOST_SAVE_PROGRESS";
				_game->getCoopMod()->sendTCPPacketData(reply.toStyledString());
				sent = true;
				Log(LOG_INFO) << "[coop-test] hold_save_reply: released - SEND_FILE_HOST_SAVE_PROGRESS sent";
			}
		}
		resp["armed"] = coopTestHoldSaveReplyArmed();
		resp["held"] = coopTestHoldSaveReplyHeld();
		resp["sent"] = sent;
		resp["ok"] = true;
	}
	else if (cmd == "battle_intent")
	{
		const std::string kind = req.get("kind", "").asString();
		const int actor = req.get("actor", -1).asInt();
		const int toDir = req.get("toDir", -1).asInt();
		const bool turret = req.get("turret", false).asBool();
		const bool kneel = req.get("kneel", false).asBool();
		const int tuBasisOverride = req.isMember("tuBasisOverride") ? req["tuBasisOverride"].asInt() : -1;

		// The WALK
		// plan. `dest` is the tile the ordering seat would have clicked; `path` is
		// an OPTIONAL explicit override that ships a literal plan the client would
		// never build itself - the only way to drive the walk's `path_changed` deny
		// (a path through an occupied tile). The three movement-mode bools ride the
		// intent exactly as the real UI path's do.
		CoopWalkIntentArgs walkArgs;
		if (req.isMember("dest"))
		{
			walkArgs.dest = Position(req["dest"].get("x", 0).asInt(),
				req["dest"].get("y", 0).asInt(), req["dest"].get("z", 0).asInt());
		}
		walkArgs.run = req.get("run", false).asBool();
		walkArgs.strafe = req.get("strafe", false).asBool();
		walkArgs.sneak = req.get("sneak", false).asBool();
		walkArgs.ignoreSpotted = req.get("ignoreSpotted", false).asBool();
		if (req.isMember("path") && req["path"].isArray())
		{
			for (const Json::Value& t : req["path"])
			{
				walkArgs.pathOverride.push_back(Position(t.get("x", 0).asInt(),
					t.get("y", 0).asInt(), t.get("z", 0).asInt()));
			}
		}

		// The COMBAT plan - `plan` {action, weapon, ammo, target,
		// targetUnit, targetPos?, forceFire} passed through verbatim (a literal
		// forceFire, never this machine's keys); tuBasis is computed by
		// sendClientIntent() exactly as for the real UI unless tuBasisOverride
		// is given.
		// The plan of EVERY combat kind,
		// passed through under its frozen payload names - `item` (throw, prime,
		// use_item, medikit) or `weapon`; `action` (shoot, psi, medikit); `hand` and
		// `ctrl` (reaction_hands); `fuse` and `unprime` (prime); `terrainPart`
		// (melee); `bodypart` (medikit); `waypoints` (a launch, tiles) and `spray`
		// (a spray, voxels) as [{x,y,z}...]; `skill` (the `skill` kind's row, or a
		// follow-up's skill). `reload` has none. The `skill` kind's wire `action`
		// (its target mode) is read off the skill by sendClientIntent().
		const bool combatKind = kind == "shoot" || kind == "throw" || kind == "prime"
			|| kind == "melee" || kind == "psi" || kind == "use_item" || kind == "medikit"
			|| kind == "reload" || kind == "reaction_hands" || kind == "skill"
			|| kind == "inv_move"
			|| kind == "rename"
			|| kind == "gift"; // the gift order's target seat
		CoopCombatIntentArgs combatArgs;
		if (req.isMember("plan") && req["plan"].isObject())
		{
			const Json::Value& pl = req["plan"];
			combatArgs.action = pl.get("action", "").asString();
			combatArgs.weapon = pl.get("weapon", -1).asInt();
			if (pl.isMember("item"))
				combatArgs.weapon = pl["item"].asInt();
			combatArgs.ammo = pl.get("ammo", -1).asInt();
			combatArgs.target = Position(pl["target"].get("x", 0).asInt(),
				pl["target"].get("y", 0).asInt(), pl["target"].get("z", 0).asInt());
			combatArgs.targetUnit = pl.get("targetUnit", -1).asInt();
			combatArgs.targetPos = combatArgs.target; // no targetPos given: the clicked tile
			if (pl.isMember("targetPos"))
			{
				combatArgs.targetPos = Position(pl["targetPos"].get("x", 0).asInt(),
					pl["targetPos"].get("y", 0).asInt(), pl["targetPos"].get("z", 0).asInt());
			}
			combatArgs.forceFire = pl.get("forceFire", false).asBool();
			if (pl.isMember("hand"))
				combatArgs.action = pl["hand"].asString(); // reaction_hands: the hand rides `action`
			combatArgs.ctrl = pl.get("ctrl", false).asBool();
			combatArgs.fuse = pl.get("fuse", -1).asInt();
			combatArgs.unprime = pl.get("unprime", false).asBool();
			combatArgs.terrainPart = pl.get("terrainPart", 0).asInt();
			combatArgs.bodypart = pl.get("bodypart", -1).asInt();
			combatArgs.skill = pl.get("skill", "").asString();
			// the
			// `inv_move` plan {op, item, to {slot, x, y}, weapon, swap}: `action` =
			// op, `weapon` = item (the `item` override above), the target section and
			// cell, the load's weapon read separately, the Shift quick-swap flag.
			if (kind == "inv_move")
			{
				combatArgs.action = pl.get("op", "").asString();
				if (pl.isMember("to") && pl["to"].isObject())
				{
					combatArgs.invSlot = pl["to"].get("slot", "").asString();
					combatArgs.invX = pl["to"].get("x", 0).asInt();
					combatArgs.invY = pl["to"].get("y", 0).asInt();
				}
				combatArgs.invWeapon = pl.get("weapon", -1).asInt();
				combatArgs.invSwap = pl.get("swap", false).asBool();
				combatArgs.voice = pl.get("voice", "").asString(); // op `voice`
			}
			if (pl["waypoints"].isArray())
			{
				for (const Json::Value& t : pl["waypoints"])
				{
					combatArgs.waypoints.push_back(Position(t.get("x", 0).asInt(),
						t.get("y", 0).asInt(), t.get("z", 0).asInt()));
				}
			}
			if (pl["spray"].isArray())
			{
				for (const Json::Value& v : pl["spray"])
				{
					combatArgs.spray.push_back(Position(v.get("x", 0).asInt(),
						v.get("y", 0).asInt(), v.get("z", 0).asInt()));
				}
			}
		}

		// The `rename` order's new name, the request's top-level `name`.
		if (kind == "rename")
			combatArgs.name = req.get("name", "").asString();
		// The `gift` order's target seat, the request's top-level `target`.
		if (kind == "gift")
			combatArgs.giftSeat = req.get("target", -1).asInt();

		const std::uint32_t iseq = CoopArbiter::sendClientIntent(
			kind.c_str(), actor, toDir, turret, kneel, tuBasisOverride,
			kind == "walk" ? &walkArgs : nullptr,
			combatKind ? &combatArgs : nullptr);
		if (iseq == 0u)
		{
			resp["error"] = "battle_intent: not sent (see log - outside an active coop "
				"battle, actorId does not resolve on this machine, or unknown kind)";
		}
		else
		{
			resp["ok"] = true;
			resp["iseq"] = iseq;
		}
	}
	else if (cmd == "inject_ev")
	{
		// HOST-side test command. actionId 0 (never a
		// minted actionId, so 0 doubles as "not part of any action chain") -
		// correct here, since a synthetic spot/etc. ev is not admitted through
		// CoopArbiter and belongs to no turn/kneel action context. This is
		// legal: the client applies an unknown ev kind as
		// a state-no-op (seq consumed, UNSUPPORTED logged) precisely
		// because inject_ev's test payloads are state-less.
		if (!isCoopBattle())
		{
			resp["error"] = "inject_ev: not in an active coop battle";
		}
		else
		{
			// `payload` / `delta` (objects, sent as they are) stand in for a host that sends wrong values; `count`
			// repeats the ev.
			const std::string kind = req.get("kind", "spot").asString();
			for (int n = req.get("count", 1).asInt(); n > 0; --n)
			{
				Json::Value ev = CoopWire::makeEv(0u, 0u, kind.c_str());
				if (req.isMember("payload"))
					ev["payload"] = req["payload"];
				if (req.isMember("delta"))
					ev["delta"] = req["delta"];
				if (req.isMember("unit"))
					ev["payload"]["unit"] = req["unit"].asInt();
				CoopEmit::sendEv(ev); // stamps + mints the real next seq
			}
			resp["ok"] = true;
			resp["seq"] = CoopEmit::lastSeqEmitted(); // the seq sendEv() just minted
		}
	}
	else if (cmd == "battle_halt_walk_before_step")
	{
		// TEST-ONLY. HOST test command: arm a ONE-SHOT latch
		// consumed BEFORE the next walk's first step, so the walk executes ZERO
		// steps. battle_halt_walk below cannot do this - it is consumed at a
		// COMPLETED step - and a zero-step walk is the one case in which no
		// `bt_ev` carries the actor, so the client cannot resolve
		// bt_action_end's `final` and silently drops it.
		CoopArbiter::requestHaltWalkBeforeStep();
		resp["ok"] = true;
	}
	else if (cmd == "battle_halt_walk")
	{
		// TEST-ONLY (minimal, deterministic).
		// HOST test command: arm a ONE-SHOT latch consumed at the next completed walk
		// step, halting the walk through vanilla's own cancel path. Without it a
		// mid-walk halt is not drivable at all - walk-core's fixtures are door-
		// and contact-free by construction and its own TU/energy halts
		// need a unit engineered to run out mid-path.
		CoopArbiter::requestHaltWalk();
		resp["ok"] = true;
	}
	else if (cmd == "battle_teleport_unit")
	{
		// TEST-ONLY (same family as corrupt_bucket /
		// newbattle_seat_soldier / battle_halt_walk). Applied by the HARNESS to
		// EACH machine separately with the SAME absolute arguments; it never
		// forwards anything to the peer - no wire message, nothing emitted. It
		// MOVES a 1x1 unit to an absolute tile+facing so a repro can build a
		// deterministic situation (e.g. a soldier standing in front of a UFO
		// door) with no coop network traffic; the harness proves determinism
		// afterwards with hash_now{full:true}. Never call from product code.
		//
		// Mirrors EXACTLY the setter sequence vanilla's own walk-step
		// completion uses: UnitWalkBState.cpp:155 calls
		// BattleUnit::keepWalking(), which at BattleUnit.cpp:1183 sets the
		// position (`_pos = _destination` - the same field setPosition(),
		// BattleUnit.cpp:939/BattleUnit.h:254, writes) and at BattleUnit.cpp:1188
		// calls setTile(destTile, save) (BattleUnit.h:472). setTile()'s own body
		// (BattleUnit.cpp:3427-3441/3454-3465) already clears the OLD tile's
		// Tile::_unit and links the NEW tile's, so the explicit
		// oldTile->setUnit(nullptr) below is belt-and-braces, not load-bearing.
		//
		// It never recomputes FOV/LOS: on the CLIENT the FOV suppression
		// stays untouched, and on the HOST this test command does not call
		// calculateFOV either - the fixture's first real action recomputes FOV
		// through the normal hooked path.
		SavedGame* sgTU = _game->getSavedGame();
		SavedBattleGame* bgTU = sgTU ? sgTU->getSavedBattle() : nullptr;
		if (!bgTU)
		{
			resp["error"] = "battle_teleport_unit: no live battle";
		}
		else
		{
			const int unitId = req.get("unit", -1).asInt();
			BattleUnit* unit = nullptr;
			for (auto* u : *bgTU->getUnits())
			{
				if (u->getId() == unitId) { unit = u; break; }
			}
			if (!unit)
			{
				resp["error"] = "battle_teleport_unit: no such unit id " + std::to_string(unitId);
			}
			else if (unit->isOut())
			{
				resp["error"] = "battle_teleport_unit: unit " + std::to_string(unitId) + " is out (dead/unconscious)";
			}
			else if (unit->getStatus() != STATUS_STANDING)
			{
				// This test command cannot "set _status to STATUS_STANDING":
				// BattleUnit exposes no public status setter (verified:
				// BattleUnit.h has none besides markAsResummonedFakeCivilian's
				// inline one-off, BattleUnit.h:892). This test command runs at fixture
				// SETUP, before any BState chain has run, so a live unit that is
				// not already STANDING is mid-animation/mid-panic - refusing
				// (change nothing) is the minimal answer rather than
				// reaching into private state to force it.
				resp["error"] = "battle_teleport_unit: unit " + std::to_string(unitId) + " is not STATUS_STANDING";
			}
			else
			{
				const Position pos(req.get("x", -1).asInt(), req.get("y", -1).asInt(), req.get("z", -1).asInt());
				const int size = unit->getArmor()->getSize();
				if (!bgTU->getTile(pos))
				{
					resp["error"] = "battle_teleport_unit: destination tile out of bounds";
				}
				else if (!bgTU->setUnitPosition(unit, pos, /*testOnly=*/true))
				{
					// vanilla's own placement validator, footprint-aware (SavedBattleGame.cpp:2697):
					// every tile of a size x size footprint must exist, be free of OTHER units, not block
					// movement, have a floor (non-flyers), not be a big wall; large units also pass the
					// diagonal-block test. Refused => nothing changed.
					resp["error"] = "battle_teleport_unit: destination footprint not placeable for a size-"
						+ std::to_string(size) + " unit (SavedBattleGame::setUnitPosition testOnly)";
				}
				else
				{
					const Position from = unit->getPosition();
					bgTU->setUnitPosition(unit, pos);   // setTile clears the old footprint, marks the new one
					if (req.isMember("dir")) unit->setDirection(req["dir"].asInt());
					CoopDelta::absorbUnit(unit); // a test write never rides a delta
					resp["ok"] = true; resp["unit"] = unit->getId(); resp["size"] = size;
					const Position to = unit->getPosition();
					Json::Value fromJ, toJ;
					fromJ["x"] = from.x; fromJ["y"] = from.y; fromJ["z"] = from.z;
					toJ["x"] = to.x; toJ["y"] = to.y; toJ["z"] = to.z;
					resp["from"] = fromJ;
					resp["to"] = toJ;
					resp["dir"] = unit->getDirection();
					Log(LOG_INFO) << "[coop-test] battle_teleport_unit unit=" << unit->getId()
						<< " from=(" << from.x << "," << from.y << "," << from.z << ")"
						<< " to=(" << to.x << "," << to.y << "," << to.z << ")"
						<< " dir=" << unit->getDirection();
				}
			}
		}
	}
	else if (cmd == "battle_teleport_all")
	{
		// TEST-ONLY (see battle_teleport_unit above - same "applied per-machine,
		// no wire traffic, never call from product code" contract). Moves EVERY
		// live unit of <faction> onto free standable tiles scanned inward from
		// <corner>, in the order below, all facing <facing>. Refuses (change
		// NOTHING) if there are fewer free standable tiles than units to move -
		// "never partially moves one"; the test then re-picks a different
		// generated map.
		SavedGame* sgTA = _game->getSavedGame();
		SavedBattleGame* bgTA = sgTA ? sgTA->getSavedBattle() : nullptr;
		if (!bgTA)
		{
			resp["error"] = "battle_teleport_all: no live battle";
		}
		else
		{
			const std::string facStr = req.get("faction", "").asString();
			UnitFaction fac = FACTION_HOSTILE;
			bool badFaction = false;
			if (facStr == "player") fac = FACTION_PLAYER;
			else if (facStr == "hostile") fac = FACTION_HOSTILE;
			else if (facStr == "neutral") fac = FACTION_NEUTRAL;
			else badFaction = true;

			// This test command OWNS both ends of "corner" - no wire/protocol depends
			// on the mapping, so it is a private convention, stated once:
			// NW=(low x,low y), NE=(high x,low y), SW=(low x,high y),
			// SE=(high x,high y); "scanning inward" walks RINGS of growing
			// Chebyshev distance FROM that corner, never rows.
			const std::string cornerStr = req.get("corner", "").asString();
			bool xDescending = false, yDescending = false, badCorner = false;
			if (cornerStr == "NW") { xDescending = false; yDescending = false; }
			else if (cornerStr == "NE") { xDescending = true;  yDescending = false; }
			else if (cornerStr == "SW") { xDescending = false; yDescending = true;  }
			else if (cornerStr == "SE") { xDescending = true;  yDescending = true;  }
			else badCorner = true;

			if (badFaction)
			{
				resp["error"] = "battle_teleport_all: unknown faction '" + facStr + "'";
			}
			else if (badCorner)
			{
				resp["error"] = "battle_teleport_all: unknown corner '" + cornerStr + "'";
			}
			else
			{
				const int facing = req.get("facing", 0).asInt();

				std::vector<BattleUnit*> movers;
				for (auto* u : *bgTA->getUnits())
				{
					if (u->getFaction() != fac || u->isOut()) continue;
					movers.push_back(u);
				}
				// Big units go
				// FIRST, so the corner's open space goes to them - armor size
				// DESCENDING, then id ASCENDING (a deterministic order)
				// among movers of the same size.
				std::sort(movers.begin(), movers.end(),
					[](const BattleUnit* a, const BattleUnit* b)
					{
						const int sa = a->getArmor()->getSize(), sb = b->getArmor()->getSize();
						if (sa != sb) return sa > sb;
						return a->getId() < b->getId();
					});

				if (movers.empty())
				{
					resp["error"] = "battle_teleport_all: faction '" + facStr + "' has no live units to move";
				}
				else
				{
					const int mx = bgTA->getMapSizeX();
					const int my = bgTA->getMapSizeY();
					const int mz = bgTA->getMapSizeZ();

					// rings of growing Chebyshev distance from the corner -
					// the test command PACKS into the corner ("inward"); row-major
					// spread units along an edge (2x2 reapers 30 tiles west on urban
					// maps).
					std::vector<Position> candidates;
					candidates.reserve((std::size_t)mx * (std::size_t)my * (std::size_t)mz);
					const int maxRing = std::max(mx - 1, my - 1);
					for (int z = 0; z < mz; ++z)
					{
						for (int d = 0; d <= maxRing; ++d)
						{
							// yi < d: the only in-ring xi is d itself (max(xi,yi)==d).
							if (d <= mx - 1)
							{
								for (int yi = 0; yi < d && yi <= my - 1; ++yi)
								{
									const int y = yDescending ? (my - 1 - yi) : yi;
									const int x = xDescending ? (mx - 1 - d) : d;
									candidates.push_back(Position(x, y, z));
								}
							}
							// yi == d: xi ascending from 0 up to min(d, mx - 1).
							if (d <= my - 1)
							{
								const int y = yDescending ? (my - 1 - d) : d;
								const int xiMax = std::min(d, mx - 1);
								for (int xi = 0; xi <= xiMax; ++xi)
								{
									const int x = xDescending ? (mx - 1 - xi) : xi;
									candidates.push_back(Position(x, y, z));
								}
							}
						}
					}

					// PLAN pass: "never partially moves" - every
					// mover's footprint is proven placeable, against a
					// reserved-tile set that grows as each mover is planned,
					// BEFORE anything actually moves. Reserved tiles are
					// tracked as linear indices (Position has no operator<).
					std::set<long long> reserved;
					std::vector<BattleUnit*> plannedUnit;
					std::vector<Position> plannedPos;
					std::string planError;
					for (BattleUnit* unit : movers)
					{
						const int size = unit->getArmor()->getSize();
						bool placed = false;
						for (const Position& p : candidates)
						{
							if (!bgTA->setUnitPosition(unit, p, /*testOnly=*/true))
								continue;
							bool footprintFree = true;
							for (int dx = 0; dx < size && footprintFree; ++dx)
								for (int dy = 0; dy < size && footprintFree; ++dy)
									if (reserved.count((long long)(p.z) * mx * my + (long long)(p.y + dy) * mx + (p.x + dx)))
										footprintFree = false;
							if (!footprintFree)
								continue;
							for (int dx = 0; dx < size; ++dx)
								for (int dy = 0; dy < size; ++dy)
									reserved.insert((long long)(p.z) * mx * my + (long long)(p.y + dy) * mx + (p.x + dx));
							plannedUnit.push_back(unit);
							plannedPos.push_back(p);
							placed = true;
							break;
						}
						if (!placed)
						{
							planError = "battle_teleport_all: no placeable footprint near corner '" + cornerStr
								+ "' for unit " + std::to_string(unit->getId()) + " (size " + std::to_string(size)
								+ "); nothing moved";
							break;
						}
					}

					if (!planError.empty())
					{
						resp["error"] = planError;
					}
					else
					{
						// APPLY pass: every planned mover was already proven
						// placeable above.
						Json::Value moves(Json::arrayValue);
						for (std::size_t i = 0; i < plannedUnit.size(); ++i)
						{
							BattleUnit* unit = plannedUnit[i];
							const Position from = unit->getPosition();
							bgTA->setUnitPosition(unit, plannedPos[i]);   // setTile clears the old footprint, marks the new one
							unit->setDirection(facing);
							CoopDelta::absorbUnit(unit);
							const Position to = unit->getPosition();
							Json::Value mv;
							mv["unit"] = unit->getId();
							Json::Value fromJ, toJ;
							fromJ["x"] = from.x; fromJ["y"] = from.y; fromJ["z"] = from.z;
							toJ["x"] = to.x; toJ["y"] = to.y; toJ["z"] = to.z;
							mv["from"] = fromJ;
							mv["to"] = toJ;
							mv["dir"] = unit->getDirection();
							mv["size"] = unit->getArmor()->getSize();
							moves.append(mv);
							Log(LOG_INFO) << "[coop-test] battle_teleport_all faction=" << facStr
								<< " unit=" << unit->getId()
								<< " to=(" << to.x << "," << to.y << "," << to.z << ")"
								<< " dir=" << facing;
						}
						resp["ok"] = true;
						resp["moves"] = moves;
						resp["count"] = (int)plannedUnit.size();
					}
				}
			}
		}
	}
	else if (cmd == "battle_set_unit_state")
	{
		// TEST-ONLY (same
		// family as battle_teleport_unit/battle_teleport_all above: applied by
		// the HARNESS to EACH machine separately with the SAME absolute
		// arguments; it never forwards anything to the peer - no wire message,
		// nothing emitted. Never call from product code.
		//
		// Fields - each optional, applied in this order, all reported back:
		//  * `tu` - writes
		//    through BattleUnit::setTimeUnits(int), the SAME absolute setter
		//    the side_transition applier uses for the restate's
		//    `perUnit.tu` field (`_tu = Clamp(tu, 0, (int)_stats.tu);`) -
		//    reports `tu` back after the write.
		//  * `status` - an int UnitStatus, written through the existing
		//    BattleUnit::coopSetStatus() (the side_transition restate's own
		//    absolute setter); reported back as `status`. A value outside
		//    STATUS_STANDING..STATUS_IGNORE_ME is refused and nothing changes.
		//  * `panicPending` - `true` calls the live BattlescapeGame's
		//    public init(), whose only effect is `_playerPanicHandled = false`
		//    on the player side from turn 2 on, so the NEXT think() runs the
		//    start-of-turn panic check (handlePanickingPlayer()) again. The
		//    BattlescapeGame is found the way the battle_state probe finds it
		//    (getBattleState() ? getBattleGame() : nullptr - the
		//    SavedBattleGame::getBattleGame() deref guard); when there is none
		//    the call is refused with "no live BattlescapeGame" BEFORE anything
		//    is written. Reported back as `panicPending` (= !getPanicHandled()
		//    after the call) whenever a live BattlescapeGame exists.
		// test_thin_client_tripwire.py applies `status` to BOTH
		// machines and `panicPending` to the CLIENT only (its panic case).
		//  * `health` / `stun` - written through the
		//    existing absolute setters BattleUnit::coopSetHealth() /
		//    coopSetStunlevel() (the side_transition restate's own); reported
		//    back as `health` / `stun`. Applied to BOTH machines by the harness.
		//  * `specab` - an int SpecialAbility written through
		//    BattleUnit::coopSetSpecialAbility() (test command only; _specab is
		//    otherwise derived from the armor). A value outside
		//    SPECAB_NONE..SPECAB_BURN_AND_EXPLODE is refused and nothing changes.
		//    Reported back as `specab`. Applied to BOTH machines by the harness
		//    (test_delta_core.py's burning-floor walker, specab 2).
		//  * `spawnUnit` / `spawnUnitFaction` / `respawn` - the conversion
		//    staging: `spawnUnit` a unit type string ("" clears) written
		//    through BattleUnit::setSpawnUnit(mod->getUnit(type)), an unknown
		//    type is refused; `spawnUnitFaction` an int UnitFaction 0-2 through
		//    setSpawnUnitFaction(), out of range refused; `respawn` a bool
		//    through setRespawn(). Every refusal happens before anything is
		//    written. Reported back as `spawnUnit` (type or ""),
		//    `spawnUnitFaction` (int) and `respawn`. Applied to BOTH machines by
		//    the harness (client first) and absorbed like every field here.
		//  * `morale` - an int 0-100 written through the existing absolute setter
		//    BattleUnit::coopSetMorale() (the side_transition restate's own; plain
		//    assignment, no bravery maths); out of range is refused before
		//    anything is written. Reported back as `morale`. The panic
		//    staging: morale 0 before the END TURN makes the player side start's
		//    BattleUnit::prepareMorale() roll a panic. Applied to BOTH
		//    machines by the harness (client first) and absorbed like every
		//    field here.
		//  * `fatalWounds` - an array of
		//    exactly BODYPART_MAX (6) ints in UnitBodyPart order (head, torso,
		//    right arm, left arm, right leg, left leg), each 0..
		//    UnitStats::BaseStatLimit, written per part through vanilla's own
		//    absolute setter BattleUnit::setFatalWound(wound, part) (the setter
		//    the delta applier uses). A wrong shape or a value out of range is
		//    refused before anything is written. Reported back as `fatalWounds`
		//    (the same 6-int array). The medikit staging (a fatal wound for
		//    the heal button to treat). Wounds are carried by the delta and
		//    hashed in unitsStats, so no field_poke row is needed. Applied to
		//    BOTH machines by the harness (client first) and absorbed like
		//    every field here.
		SavedGame* sgTS = _game->getSavedGame();
		SavedBattleGame* bgTS = sgTS ? sgTS->getSavedBattle() : nullptr;
		if (!bgTS)
		{
			resp["error"] = "battle_set_unit_state: no live battle";
		}
		else
		{
			const int unitId = req.get("unit", -1).asInt();
			BattleUnit* unit = nullptr;
			for (auto* u : *bgTS->getUnits())
			{
				if (u->getId() == unitId) { unit = u; break; }
			}
			if (!unit)
			{
				resp["error"] = "battle_set_unit_state: no such unit id " + std::to_string(unitId);
			}
			else
			{
				BattlescapeGame* bgameTS = connectionTCP::isBattlescapeStateLive(bgTS->getBattleState())
					? bgTS->getBattleGame() : nullptr; // a screen still on the state stack only
				const bool wantPanic = req.get("panicPending", false).asBool();
				const bool hasStatus = req.isMember("status");
				const int statusArg = req.get("status", 0).asInt();
				const bool hasSpecab = req.isMember("specab");
				const int specabArg = req.get("specab", 0).asInt();
				// the conversion staging fields.
				const bool hasSpawnUnit = req.isMember("spawnUnit");
				const std::string spawnUnitArg = req.get("spawnUnit", "").asString();
				const Unit* spawnRule = (hasSpawnUnit && !spawnUnitArg.empty())
					? _game->getMod()->getUnit(spawnUnitArg) : nullptr;
				const bool hasSpawnFaction = req.isMember("spawnUnitFaction");
				const int spawnFactionArg = req.get("spawnUnitFaction", 0).asInt();
				// the morale staging field.
				const bool hasMorale = req.isMember("morale");
				const int moraleArg = req.get("morale", 0).asInt();
				// the fatal-wound staging field.
				const bool hasWounds = req.isMember("fatalWounds");
				std::string woundsErr;
				int woundsArg[BODYPART_MAX] = {};
				if (hasWounds)
				{
					const Json::Value& jw = req["fatalWounds"];
					if (!jw.isArray() || jw.size() != (Json::ArrayIndex)BODYPART_MAX)
					{
						woundsErr = "fatalWounds must be an array of " + std::to_string((int)BODYPART_MAX) + " ints";
					}
					else
					{
						for (int part = 0; part < (int)BODYPART_MAX && woundsErr.empty(); ++part)
						{
							const Json::Value& w = jw[(Json::ArrayIndex)part];
							if (!w.isInt() || w.asInt() < 0 || w.asInt() > UnitStats::BaseStatLimit)
								woundsErr = "fatalWounds[" + std::to_string(part) + "] out of range";
							else
								woundsArg[part] = w.asInt();
						}
					}
				}
				if (wantPanic && !bgameTS)
				{
					resp["error"] = "battle_set_unit_state: no live BattlescapeGame";
				}
				else if (hasSpawnUnit && !spawnUnitArg.empty() && !spawnRule)
				{
					resp["error"] = "battle_set_unit_state: spawnUnit '" + spawnUnitArg + "' is not a unit type";
				}
				else if (hasSpawnFaction
					&& (spawnFactionArg < (int)FACTION_PLAYER || spawnFactionArg > (int)FACTION_NEUTRAL))
				{
					resp["error"] = "battle_set_unit_state: spawnUnitFaction out of range "
						+ std::to_string(spawnFactionArg);
				}
				else if (hasStatus && (statusArg < (int)STATUS_STANDING || statusArg > (int)STATUS_IGNORE_ME))
				{
					resp["error"] = "battle_set_unit_state: status out of range " + std::to_string(statusArg);
				}
				else if (hasSpecab && (specabArg < (int)SPECAB_NONE || specabArg > (int)SPECAB_BURN_AND_EXPLODE))
				{
					resp["error"] = "battle_set_unit_state: specab out of range " + std::to_string(specabArg);
				}
				else if (hasMorale && (moraleArg < 0 || moraleArg > 100))
				{
					resp["error"] = "battle_set_unit_state: morale out of range " + std::to_string(moraleArg);
				}
				else if (!woundsErr.empty())
				{
					resp["error"] = "battle_set_unit_state: " + woundsErr;
				}
				else
				{
					if (req.isMember("tu"))
						unit->setTimeUnits(req["tu"].asInt());
					if (hasStatus)
						unit->coopSetStatus((UnitStatus)statusArg);
					if (req.isMember("health"))
						unit->coopSetHealth(req["health"].asInt());
					if (req.isMember("stun"))
						unit->coopSetStunlevel(req["stun"].asInt());
					if (hasSpecab)
						unit->coopSetSpecialAbility(specabArg);
					if (hasSpawnUnit)
						unit->setSpawnUnit(spawnRule); // "" clears (nullptr)
					if (hasSpawnFaction)
						unit->setSpawnUnitFaction((UnitFaction)spawnFactionArg);
					if (req.isMember("respawn"))
						unit->setRespawn(req["respawn"].asBool());
					if (hasMorale)
						unit->coopSetMorale(moraleArg); // the panic staging
					if (hasWounds)
					{
						for (int part = 0; part < (int)BODYPART_MAX; ++part)
							unit->setFatalWound(woundsArg[part], (UnitBodyPart)part); // the medikit staging
					}
					if (req.isMember("motionPoints") && req["motionPoints"].asInt() >= 0)
						unit->coopSetMotionPoints(req["motionPoints"].asInt()); // TEST-ONLY motion-scan staging (BOTH machines)
					if (wantPanic)
						bgameTS->init();
					CoopDelta::absorbUnit(unit); // a test write never rides a delta
					resp["ok"] = true;
					resp["unit"] = unit->getId();
					resp["tu"] = unit->getTimeUnits();
					resp["status"] = (int)unit->getStatus();
					resp["health"] = unit->getHealth();
					resp["stun"] = unit->getStunlevel();
					resp["specab"] = unit->getSpecialAbility();
					resp["spawnUnit"] = unit->getSpawnUnit() ? unit->getSpawnUnit()->getType() : std::string();
					resp["spawnUnitFaction"] = (int)unit->getSpawnUnitFaction();
					resp["respawn"] = unit->getRespawn();
					resp["morale"] = unit->getMorale();
					{
						Json::Value jw(Json::arrayValue);
						for (int part = 0; part < (int)BODYPART_MAX; ++part)
							jw.append(unit->getFatalWound((UnitBodyPart)part));
						resp["fatalWounds"] = jw;
					}
					if (bgameTS)
						resp["panicPending"] = !bgameTS->getPanicHandled();
					Log(LOG_INFO) << "[coop-test] battle_set_unit_state unit=" << unit->getId()
						<< " tu=" << unit->getTimeUnits()
						<< " status=" << (int)unit->getStatus()
						<< " health=" << unit->getHealth()
						<< " stun=" << unit->getStunlevel()
						<< " specab=" << unit->getSpecialAbility()
						<< " spawnUnit=" << (unit->getSpawnUnit() ? unit->getSpawnUnit()->getType() : std::string("-"))
						<< " spawnUnitFaction=" << (int)unit->getSpawnUnitFaction()
						<< " respawn=" << (unit->getRespawn() ? 1 : 0)
						<< " morale=" << unit->getMorale()
						<< " fatalWounds=" << unit->getFatalWounds()
						<< " panicPending=" << (bgameTS ? (bgameTS->getPanicHandled() ? 0 : 1) : -1);
				}
			}
		}
	}
	else if (cmd == "battle_set_tile")
	{
		// TEST-ONLY (same family as battle_set_unit_state above):
		// applied by the HARNESS to EACH machine separately with the SAME
		// absolute arguments; it never forwards anything to the peer - no wire
		// message, nothing emitted. Never call from product code.
		//
		// {x, y, z, fire?, smoke?}: each optional field is written through the
		// existing RNG-free absolute setters Tile::coopSetTileFireAbsolute() /
		// coopSetSmokeAbsolute() (the side_transition perTile applier's own;
		// vanilla setFire()/setSmoke() roll RNG for the animation offset), and
		// both are reported back after the write.
		SavedGame* sgST = _game->getSavedGame();
		SavedBattleGame* bgST = sgST ? sgST->getSavedBattle() : nullptr;
		if (!bgST)
		{
			resp["error"] = "battle_set_tile: no live battle";
		}
		else
		{
			const Position pos(req.get("x", -1).asInt(), req.get("y", -1).asInt(), req.get("z", -1).asInt());
			Tile* t = bgST->getTile(pos);
			if (!t)
			{
				resp["error"] = "battle_set_tile: no such tile";
			}
			else
			{
				if (req.isMember("fire"))
					t->coopSetTileFireAbsolute(req["fire"].asInt());
				if (req.isMember("smoke"))
					t->coopSetSmokeAbsolute(req["smoke"].asInt());
				CoopDelta::absorbTile(t); // the host absorbs its own test write
				resp["ok"] = true;
				resp["x"] = pos.x;
				resp["y"] = pos.y;
				resp["z"] = pos.z;
				resp["fire"] = t->getFire();
				resp["smoke"] = t->getSmoke();
				Log(LOG_INFO) << "[coop-test] battle_set_tile (" << pos.x << "," << pos.y << "," << pos.z
					<< ") fire=" << t->getFire() << " smoke=" << t->getSmoke();
			}
		}
	}
	else if (cmd == "delta_drop_next")
	{
		// TEST-ONLY one-shot (the reveal_drop pattern): the
		// HOST's next delta attach computes and commits its delta but does not
		// attach it, so the client is permanently missing those values - a
		// hash-visible divergence. Harmless (cleared at teardown) if nothing
		// follows, or on a client. Consumed by the next CoopDelta::attach()
		// whose delta is non-empty.
		// Optional {class}: a delta class name (the delta's top-level key,
		// e.g. "tiles") - the one-shot is then consumed only by the next delta
		// carrying at least one entry of that class. Absent = as above.
		const std::string dropClass = req.get("class", "").asString();
		static const char* const kDeltaClasses[] = { "units", "unitsAdded", "tiles", "nodes",
			"items", "itemsAdded", "itemsRemoved", "battle" };
		bool knownClass = dropClass.empty();
		for (const char* c : kDeltaClasses)
			knownClass = knownClass || dropClass == c;
		if (!knownClass)
		{
			resp["error"] = "delta_drop_next: unknown class '" + dropClass + "'";
		}
		else
		{
			CoopDelta::requestDropNext(dropClass);
			resp["ok"] = true;
			resp["class"] = dropClass.empty() ? std::string("any") : dropClass;
		}
	}
	else if (cmd == "hash_timing")
	{
		// TEST-ONLY, read-only:
		// times SharedEcon::computeBattleHashes() (the 7-bucket structured
		// sweep) and SharedEcon::computeSaveBlobHash() `reps` times each on
		// THIS machine and reports {sweepUs:{mean,max}, saveBlobUs:{mean,max},
		// mapSizeXYZ, units, items}. Changes no state.
		SavedGame* sgHT = _game->getSavedGame();
		SavedBattleGame* bgHT = sgHT ? sgHT->getSavedBattle() : nullptr;
		if (!bgHT)
		{
			resp["error"] = "hash_timing: no live battle";
		}
		else
		{
			using HtClock = std::chrono::steady_clock;
			const int reps = std::max(1, std::min(1000, req.get("reps", 10).asInt()));
			long long sweepSum = 0, sweepMax = 0, blobSum = 0, blobMax = 0;
			bool computedAll = true;
			for (int i = 0; i < reps; ++i)
			{
				SharedEcon::BattleHashSet hs;
				const HtClock::time_point t0 = HtClock::now();
				const bool sweepOk = SharedEcon::computeBattleHashes(bgHT, hs);
				const HtClock::time_point t1 = HtClock::now();
				std::uint64_t sb = 0;
				const bool blobOk = SharedEcon::computeSaveBlobHash(bgHT, sb);
				const HtClock::time_point t2 = HtClock::now();
				computedAll = computedAll && sweepOk && blobOk;
				const long long sweepUs = std::chrono::duration_cast<std::chrono::microseconds>(t1 - t0).count();
				const long long blobUs = std::chrono::duration_cast<std::chrono::microseconds>(t2 - t1).count();
				sweepSum += sweepUs;
				blobSum += blobUs;
				sweepMax = std::max(sweepMax, sweepUs);
				blobMax = std::max(blobMax, blobUs);
			}
			if (!computedAll)
			{
				resp["error"] = "hash_timing: a hash computation returned false";
			}
			else
			{
				Json::Value sweepJ(Json::objectValue);
				sweepJ["mean"] = (double)sweepSum / reps;
				sweepJ["max"] = (Json::Int64)sweepMax;
				Json::Value blobJ(Json::objectValue);
				blobJ["mean"] = (double)blobSum / reps;
				blobJ["max"] = (Json::Int64)blobMax;
				resp["sweepUs"] = sweepJ;
				resp["saveBlobUs"] = blobJ;
				resp["reps"] = reps;
				resp["mapSizeXYZ"] = bgHT->getMapSizeXYZ();
				resp["units"] = (int)bgHT->getUnits()->size();
				resp["items"] = (int)bgHT->getItems()->size();
				resp["ok"] = true;
			}
		}
	}
	else if (cmd == "light_census")
	{
		// TEST-ONLY, read-only: THIS machine's
		// light, whole map. Light is in no hash bucket and no serializer,
		// so nothing else can see it. Per layer
		// (ambient/fire/items/units) the sum over tiles of FNV(index, value)
		// for value > 0, the same over Tile::getShade(), the non-zero count per
		// layer, and with {dump:true} base64 of LL_MAX bytes per tile in tile
		// index order (SavedBattleGame::getTileIndex). Changes no state; never
		// derefs the battle's BattlescapeState.
		SavedGame* sgLC = _game->getSavedGame();
		SavedBattleGame* bgLC = sgLC ? sgLC->getSavedBattle() : nullptr;
		if (!bgLC)
		{
			resp["error"] = "light_census: no live battle";
		}
		else
		{
			const int n = bgLC->getMapSizeXYZ();
			const bool wantDump = req.get("dump", false).asBool();
			auto fnv = [](int index, int value)
			{
				std::uint64_t h = 1469598103934665603ULL;
				h = (h ^ (std::uint64_t)(std::uint32_t)index) * 1099511628211ULL;
				h = (h ^ (std::uint64_t)(std::uint32_t)value) * 1099511628211ULL;
				return h;
			};
			auto hex = [](std::uint64_t v)
			{
				char buf[17];
				std::snprintf(buf, sizeof(buf), "%016llx", (unsigned long long)v);
				return std::string(buf);
			};
			std::uint64_t layerSum[LL_MAX] = {};
			int nonZero[LL_MAX] = {};
			std::uint64_t shadeSum = 0;
			std::vector<std::uint8_t> bytes;
			if (wantDump)
				bytes.reserve((std::size_t)n * LL_MAX);
			for (int i = 0; i < n; ++i)
			{
				const Tile* t = bgLC->getTile(i);
				for (int l = 0; l < LL_MAX; ++l)
				{
					const int v = t->getLight((LightLayers)l);
					if (v > 0)
					{
						layerSum[l] += fnv(i, v);
						++nonZero[l];
					}
					if (wantDump)
						bytes.push_back((std::uint8_t)v);
				}
				const int s = t->getShade();
				if (s > 0)
					shadeSum += fnv(i, s);
			}
			static const char* const kLayerNames[LL_MAX] = { "ambient", "fire", "items", "units" };
			Json::Value layers(Json::objectValue);
			Json::Value nz(Json::objectValue);
			for (int l = 0; l < LL_MAX; ++l)
			{
				layers[kLayerNames[l]] = hex(layerSum[l]);
				nz[kLayerNames[l]] = nonZero[l];
			}
			resp["mapSizeXYZ"] = n;
			resp["mapSizeX"] = bgLC->getMapSizeX();
			resp["mapSizeY"] = bgLC->getMapSizeY();
			resp["mapSizeZ"] = bgLC->getMapSizeZ();
			resp["personalLight"] = bgLC->getTogglePersonalLight();
			resp["globalShade"] = bgLC->getGlobalShade();
			resp["layers"] = layers;
			resp["shade"] = hex(shadeSum);
			resp["nonZero"] = nz;
			if (wantDump)
			{
				static const char kB64[] = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
				std::string out;
				out.reserve(((bytes.size() + 2u) / 3u) * 4u);
				std::size_t i = 0;
				for (; i + 3u <= bytes.size(); i += 3u)
				{
					const std::uint32_t v = ((std::uint32_t)bytes[i] << 16) | ((std::uint32_t)bytes[i + 1] << 8) | bytes[i + 2];
					out += kB64[(v >> 18) & 63]; out += kB64[(v >> 12) & 63];
					out += kB64[(v >> 6) & 63];  out += kB64[v & 63];
				}
				if (i + 1u == bytes.size())
				{
					const std::uint32_t v = (std::uint32_t)bytes[i] << 16;
					out += kB64[(v >> 18) & 63]; out += kB64[(v >> 12) & 63]; out += "==";
				}
				else if (i + 2u == bytes.size())
				{
					const std::uint32_t v = ((std::uint32_t)bytes[i] << 16) | ((std::uint32_t)bytes[i + 1] << 8);
					out += kB64[(v >> 18) & 63]; out += kB64[(v >> 12) & 63];
					out += kB64[(v >> 6) & 63];  out += '=';
				}
				resp["dump"] = out;
			}
			resp["ok"] = true;
		}
	}
	else if (cmd == "light_recompute")
	{
		// TEST COMMAND: display state only. Applied by
		// the HARNESS to each machine it wants recomputed; never forwards
		// anything to the peer. Test commands never recompute light, so a
		// light scenario stages both machines to exact light with the default:
		// ONE TileEngine::calculateLighting(LL_AMBIENT, invalid, 0, true), the
		// whole map. With a shape {layer (0-3 or ambient/fire/items/units),
		// x, y, z, radius, terrain} and {reps} it runs that call `reps` times and
		// reports the time per call. Never derefs the
		// battle's BattlescapeState.
		SavedGame* sgLR = _game->getSavedGame();
		SavedBattleGame* bgLR = sgLR ? sgLR->getSavedBattle() : nullptr;
		TileEngine* teLR = bgLR ? bgLR->getTileEngine() : nullptr;
		int layer = (int)LL_AMBIENT;
		bool layerOk = true;
		if (req.isMember("layer"))
		{
			const Json::Value& lj = req["layer"];
			if (lj.isString())
			{
				const std::string ls = lj.asString();
				if (ls == "ambient") layer = (int)LL_AMBIENT;
				else if (ls == "fire") layer = (int)LL_FIRE;
				else if (ls == "items") layer = (int)LL_ITEMS;
				else if (ls == "units") layer = (int)LL_UNITS;
				else layerOk = false;
			}
			else if (lj.isIntegral())
			{
				layer = lj.asInt();
				layerOk = layer >= (int)LL_AMBIENT && layer < (int)LL_MAX;
			}
			else
			{
				layerOk = false;
			}
		}
		const bool hasPos = req.isMember("x") || req.isMember("y") || req.isMember("z");
		const Position pos = hasPos
			? Position(req.get("x", -1).asInt(), req.get("y", -1).asInt(), req.get("z", -1).asInt())
			: TileEngine::invalid;
		const int radius = req.get("radius", 0).asInt();
		const bool terrain = req.get("terrain", true).asBool();
		const int reps = std::max(1, std::min(1000, req.get("reps", 1).asInt()));
		if (!teLR)
		{
			resp["error"] = "light_recompute: no live battle";
		}
		else if (!layerOk)
		{
			resp["error"] = "light_recompute: bad layer";
		}
		else if (hasPos && !bgLR->getTile(pos))
		{
			resp["error"] = "light_recompute: no such tile";
		}
		else if (radius < 0)
		{
			resp["error"] = "light_recompute: negative radius";
		}
		else
		{
			using LrClock = std::chrono::steady_clock;
			long long sum = 0, mx = 0;
			for (int i = 0; i < reps; ++i)
			{
				const LrClock::time_point t0 = LrClock::now();
				teLR->calculateLighting((LightLayers)layer, pos, radius, terrain);
				const long long us = std::chrono::duration_cast<std::chrono::microseconds>(LrClock::now() - t0).count();
				sum += us;
				mx = std::max(mx, us);
			}
			Json::Value usJ(Json::objectValue);
			usJ["mean"] = (double)sum / reps;
			usJ["max"] = (Json::Int64)mx;
			resp["us"] = usJ;
			resp["layer"] = layer;
			resp["x"] = pos.x;
			resp["y"] = pos.y;
			resp["z"] = pos.z;
			resp["radius"] = radius;
			resp["terrain"] = terrain;
			resp["whole"] = !hasPos;
			resp["reps"] = reps;
			resp["mapSizeXYZ"] = bgLR->getMapSizeXYZ();
			resp["ok"] = true;
		}
	}
	else if (cmd == "light_probe_reset")
	{
		// TEST COMMAND: zero THIS machine's
		// `lightUsMax` and `deltaApplyUsMax` windows, so a scenario reads the
		// maxima of its own action only. Nothing else changes.
		CoopDelta::resetLightWindow();
		const CoopDelta::Probes dp = CoopDelta::probes();
		resp["lightUsMax"] = dp.lightUsMax;
		resp["deltaApplyUsMax"] = dp.applyUsMax;
		resp["ok"] = true;
	}
	else if (cmd == "battle_strip_unit")
	{
		// TEST-ONLY (same
		// family as battle_teleport_unit/battle_set_unit_state above): applied
		// by the HARNESS to EACH machine separately with the SAME absolute
		// arguments; it never forwards anything to the peer - no wire message,
		// nothing emitted. Never call from product code.
		//
		// Removes and deletes every BattleItem in the given unit's inventory,
		// on THIS machine only, and reports the deleted item ids so the
		// harness can assert both machines agree. The single removal API used
		// is SavedBattleGame::removeItem (SavedBattleGame.cpp:1930): it
		// detaches the item from its owner/tile (moveToOwner(nullptr)) and
		// hands it to deleteList() for end-of-game cleanup, and it also purges
		// each ammo slot's own ammo item the same way. It REFUSES special
		// weapons by design (item->isSpecialWeapon() early-returns,
		// SavedBattleGame.cpp:1946-1951) - those ids are reported separately
		// under skippedSpecial and are NOT a failure of this test command.
		//
		// itemIdCtr is untouched: this arm never reads or writes it, and
		// SavedBattleGame::removeItem does not touch it either.
		SavedGame* sgSU = _game->getSavedGame();
		SavedBattleGame* bgSU = sgSU ? sgSU->getSavedBattle() : nullptr;
		if (!bgSU)
		{
			resp["error"] = "battle_strip_unit: no live battle";
		}
		else
		{
			const int unitId = req.get("unit", -1).asInt();
			BattleUnit* unit = nullptr;
			for (auto* u : *bgSU->getUnits())
			{
				if (u->getId() == unitId) { unit = u; break; }
			}
			if (!unit)
			{
				resp["error"] = "battle_strip_unit: no such unit id " + std::to_string(unitId);
			}
			else
			{
				// SNAPSHOT first - never iterate the live inventory while removing from it.
				std::vector<BattleItem*> inv(unit->getInventory()->begin(), unit->getInventory()->end());
				Json::Value deleted(Json::arrayValue);
				Json::Value skippedSpecial(Json::arrayValue);
				for (BattleItem* bi : inv)
				{
					const int biId = bi->getId();
					if (bi->isSpecialWeapon())
					{
						skippedSpecial.append(biId);
						continue;
					}
					const std::vector<int> goneIds = coopLeverRemovalIds(bi);
					bgSU->removeItem(bi);
					deleted.append(biId);
					coopLeverItemsRemoved(goneIds); // incl. its ammo ids
				}
				// the battle counters as this test command left
				// them (the removed item ids are absorbed per item above).
				CoopDelta::absorbBattle(bgSU);
				resp["ok"] = true;
				resp["unit"] = unit->getId();
				resp["deleted"] = deleted;
				resp["skippedSpecial"] = skippedSpecial;
				resp["remaining"] = (int)unit->getInventory()->size();
				Log(LOG_INFO) << "[coop-test] battle_strip_unit unit=" << unit->getId()
					<< " deleted=" << deleted.size()
					<< " skippedSpecial=" << skippedSpecial.size()
					<< " remaining=" << unit->getInventory()->size();
			}
		}
	}
	else if (cmd == "battle_end_turn_ready")
	{
		// TEST-ONLY (
		// same family as battle_teleport_unit/battle_set_unit_state above):
		// ships the bt_end_turn_ready message with THIS machine's own
		// seat and the GIVEN `turn` - touching no local readiness state
		// itself, so the harness can CONSTRUCT a stale press deterministically
		// (a `turn` one behind the current side-phase counter) instead of
		// racing for one. Never forwarded, nothing emitted beyond the one
		// message, never called from product code.
		const int turnArg = req.get("turn", 0).asInt();
		const bool readyArg = req.get("ready", false).asBool();
		CoopEndTurn::testSendReady(turnArg, readyArg);
		resp["ok"] = true;
	}
	else if (cmd == "battle_visibility_rule")
	{
		// TEST-ONLY (
		// same family as battle_teleport_unit / battle_set_unit_state /
		// battle_strip_unit / battle_end_turn_ready above): flips THIS machine's
		// own-side visibility rule. Applied by the harness to EACH machine with
		// the SAME argument, never forwarded, nothing emitted, never called from
		// product code. coopUnitVisibleHere() is its only reader.
		const bool on = req.get("on", true).asBool();
		coopBattleAuthority().visibilityRuleOn = on;
		resp["on"] = coopBattleAuthority().visibilityRuleOn.load();
		resp["ok"] = true;
	}
	else if (cmd == "battle_reserve")
	{
		// TEST-ONLY. Sets THIS machine's own TU
		// reserve, which is PER-MACHINE (tuReserved/kneelReserved
		// are saveBlob-EXCLUDED); the client enforces its own.
		// A test needs it on BOTH machines: on the client to drive the
		// step-1 refusal and the k-1 truncation, and on the HOST to prove the same
		// client-built prefix is admitted IDENTICALLY under two different host
		// reserve settings.
		SavedGame* sgR = _game->getSavedGame();
		SavedBattleGame* bgR = sgR ? sgR->getSavedBattle() : nullptr;
		if (!bgR)
		{
			resp["error"] = "battle_reserve: no live battle";
		}
		else
		{
			bool bad = false;
			const std::string mode = req.get("mode", "").asString();
			if (!mode.empty())
			{
				BattleActionType t = BA_NONE;
				if (mode == "none")        t = BA_NONE;
				else if (mode == "snap")   t = BA_SNAPSHOT;
				else if (mode == "auto")   t = BA_AUTOSHOT;
				else if (mode == "aimed")  t = BA_AIMEDSHOT;
				else                       bad = true;
				if (!bad)
					bgR->setTUReserved(t);
			}
			if (bad)
			{
				resp["error"] = "battle_reserve: unknown mode '" + mode + "'";
			}
			else
			{
				if (req.isMember("kneel"))
					bgR->setKneelReserved(req["kneel"].asBool());
				resp["tuReserved"] = (int)bgR->getTUReserved();
				resp["kneelReserved"] = bgR->getKneelReserved();
				resp["ok"] = true;
			}
		}
	}
	else if (cmd == "omit_turn_mode")
	{
		// TEST-ONLY STOPGAP (delete when an older-protocol peer can be simulated
		// another way). HOST test command: build the next battle_offer WITHOUT the
		// `turnMode` key.
		//
		// It exists so the degrade rule - "an ABSENT key means parallel" - is proven
		// OVER THE REAL WIRE rather than by unit-testing the parser. A current host
		// ALWAYS sends the key; the only real producer of an absent key is a peer
		// from before the key existed, which nothing in this repo can be.
		CoopHandshake::requestOmitTurnMode(req.get("on", true).asBool());
		resp["ok"] = true;
	}
	else if (cmd == "set_touch_modifiers")
	{
		// TEST command on the machine it is sent to - a plain setter for THIS
		// machine's Game touch-button modifier flags, the _ctrl/_alt/_shift that
		// Game::isCtrlPressed(true)/isAltPressed(true)/isShiftPressed(true) OR in
		// (the flags BattlescapeState's touch buttons toggle). Each flag is
		// written only when its key is given; the reply carries all three. No
		// product code changes: tests reach them through the hand Ctrl, force-fire
		// and Ctrl+Shift spray-start paths.
		if (req.isMember("ctrl"))
			_game->setCtrlPressedFlag(req["ctrl"].asBool());
		if (req.isMember("alt"))
			_game->setAltPressedFlag(req["alt"].asBool());
		if (req.isMember("shift"))
			_game->setShiftPressedFlag(req["shift"].asBool());
		resp["ctrl"] = _game->getCtrlPressedFlag();
		resp["alt"] = _game->getAltPressedFlag();
		resp["shift"] = _game->getShiftPressedFlag();
		resp["ok"] = true;
	}
	else if (cmd == "forget_research")
	{
		// HOST-only TEST command, the mirror
		// of discover_research - remove <topic> from THIS machine's discovered
		// list through vanilla SavedGame::removeDiscoveredResearch. Research sits
		// in no battle hash bucket, so the host alone can lose a topic mid-battle:
		// the only way an honest client's order reaches the host's
		// `not_researched` deny. Refused on a co-op client.
		// In a battle the client's live world is the host's
		// adopted one; the client's own list travels on battle_accept instead.
		SavedGame* sg = _game->getSavedGame();
		RuleResearch* rule = _game->getMod()->getResearch(req.get("topic", "").asString(), false);
		if (isCoopBattle() && !coopBattleAuthority().hostSim)
			resp["error"] = "forget_research: host-only (a client's live world in a battle is the host's copy)";
		else if (!sg || !rule)
			resp["error"] = "forget_research: no world / unknown research";
		else
		{
			sg->removeDiscoveredResearch(rule);
			resp["topic"] = rule->getName();
			resp["researched"] = sg->isResearched(rule, false);
			resp["ok"] = true;
		}
	}
	else if (cmd == "research_check")
	{
		// For
		// {topic}, what the product answers for a unit of each seat on THIS
		// machine - coopSeatIsResearched(game, seat, {rule}) for seats
		// 0..seatCount()-1 - plus whether a list is stored for the seat and
		// whether the research-separate mode holds. Read-only, test-only.
		SavedGame* sgRC = _game->getSavedGame();
		RuleResearch* ruleRC = _game->getMod()->getResearch(req.get("topic", "").asString(), false);
		if (!sgRC || !ruleRC)
		{
			resp["error"] = "research_check: no world / unknown research";
		}
		else
		{
			const std::vector<const RuleResearch*> reqRC{ ruleRC };
			Json::Value seatsRC(Json::arrayValue);
			const int nRC = connectionTCP::seatCount();
			for (int s = 0; s < nRC; ++s)
			{
				Json::Value e(Json::objectValue);
				e["seat"] = s;
				e["stored"] = coopSeatResearchStored(s);
				e["researched"] = coopSeatIsResearched(_game, s, reqRC);
				seatsRC.append(e);
			}
			resp["topic"] = ruleRC->getName();
			resp["separate"] = coopResearchSeparate(_game);
			resp["seats"] = seatsRC;
			resp["ok"] = true;
		}
	}
	else if (cmd == "can_use_weapon")
	{
		// The live SavedBattleGame::canUseWeapon(item,
		// unit, berserk, type, &message) on THIS machine - the exact call
		// reaction fire (TileEngine determineReactionType / tryReaction),
		// berserk (UnitPanicBState) and the AI (AIModule) make. {unit, item,
		// action: snap|auto|aimed|hit|none, berserk}. Read-only, test-only;
		// refused without a live BattlescapeState (the getBattleState() guard:
		// canUseWeapon reads _battleState).
		SavedGame* sgCU = _game->getSavedGame();
		SavedBattleGame* bgCU = sgCU ? sgCU->getSavedBattle() : nullptr;
		const std::string actCU = req.get("action", "snap").asString();
		BattleActionType typeCU = BA_NONE;
		bool actOkCU = true;
		if (actCU == "snap") typeCU = BA_SNAPSHOT;
		else if (actCU == "auto") typeCU = BA_AUTOSHOT;
		else if (actCU == "aimed") typeCU = BA_AIMEDSHOT;
		else if (actCU == "hit") typeCU = BA_HIT;
		else if (actCU == "none") typeCU = BA_NONE;
		else actOkCU = false;
		if (!bgCU || !connectionTCP::isBattlescapeStateLive(bgCU->getBattleState())) // a live screen only
		{
			resp["error"] = "can_use_weapon: no live battle";
		}
		else if (!actOkCU)
		{
			resp["error"] = "can_use_weapon: unknown action " + actCU;
		}
		else
		{
			const int unitIdCU = req.get("unit", -1).asInt();
			const int itemIdCU = req.get("item", -1).asInt();
			BattleUnit* unitCU = nullptr;
			for (auto* u : *bgCU->getUnits())
				if (u->getId() == unitIdCU) { unitCU = u; break; }
			BattleItem* itemCU = nullptr;
			for (auto* i : *bgCU->getItems())
				if (i->getId() == itemIdCU) { itemCU = i; break; }
			if (!unitCU || !itemCU)
			{
				resp["error"] = "can_use_weapon: unit or item not found";
			}
			else
			{
				std::string msgCU;
				resp["canUse"] = bgCU->canUseWeapon(itemCU, unitCU, req.get("berserk", false).asBool(), typeCU, &msgCU);
				resp["message"] = msgCU;
				resp["ok"] = true;
			}
		}
	}
	else if (cmd == "set_research_sync")
	{
		// TEST command - write THIS machine's
		// connectionTCP::_enable_research_sync (the session flag the host sends
		// at COOP_READY). It stands in for #185's in-session writer.
		// Sent to BOTH machines, client first. Reply
		// {ok, sync}.
		connectionTCP* coopRS = _game->getCoopMod();
		if (!req.isMember("enabled"))
		{
			resp["error"] = "set_research_sync: missing enabled";
		}
		else
		{
			coopRS->_enable_research_sync = req["enabled"].asBool();
			resp["sync"] = coopRS->_enable_research_sync;
			resp["ok"] = true;
		}
	}
	else if (cmd == "synced_options_state")
	{
		// read-only - the
		// synced-options layer on THIS machine: {active, role, localName, localSeat, version, values:{15},
		// own:{15}|null, pending, inFlight, applied (last 16), noops, rejected, requestsSent, clicksDiverted,
		// clicksIgnoredInFlight, tablesApplied, setsApplied, lastTableFrom, holdArmed, chatMenuExists,
		// chat:[last 8 {time, player, text}], advanced}.
		CoopSyncedOptions::stateView(resp);
		connectionTCP* coopSO = _game->getCoopMod();
		const CoopRole roleSO = connectionTCP::session.role;
		resp["role"] = roleSO == CoopRole::Host ? "Host" : (roleSO == CoopRole::Client ? "Client" : "None");
		resp["localName"] = coopSO ? coopSO->getHostName() : std::string();
		resp["localSeat"] = connectionTCP::localSeat();
		ChatMenu* chatSO = coopSO ? coopSO->getChatMenu() : nullptr;
		resp["chatMenuExists"] = (chatSO != nullptr);
		resp["chat"] = Json::Value(Json::arrayValue);
		if (chatSO)
		{
			for (const ChatMessage& m : chatSO->getMessages())
			{
				Json::Value jm;
				jm["time"] = m.time;
				jm["player"] = m.player;
				jm["text"] = m.text;
				resp["chat"].append(jm);
			}
		}
		coopSyncedAdvancedView(_game, resp); // the Advanced-screen view
		resp["ok"] = true;
	}
	else if (cmd == "synced_option_request")
	{
		// TEST command - {id, value: bool|int} through the SAME submit the
		// Advanced-screen click uses. Reply {ok, consumed}.
		if (!req.isMember("id") || !req.isMember("value"))
		{
			resp["error"] = "synced_option_request: needs id and value";
		}
		else
		{
			const Json::Value& vSO = req["value"];
			const int valueSO = vSO.isBool() ? (vSO.asBool() ? 1 : 0) : vSO.asInt();
			resp["consumed"] = CoopSyncedOptions::submit(req["id"].asString(), valueSO);
			resp["ok"] = true;
		}
	}
	else if (cmd == "options_save")
	{
		// TEST command - a plain call of vanilla Options::save() (proves the save guard
		// without the OK path's restart). Reply {ok, saved}.
		resp["saved"] = Options::save();
		resp["ok"] = true;
	}
	else if (cmd == "synced_apply_hold")
	{
		// TEST command - {on} holds the host's synced-option apply latch (the
		// hold_battle_ready precedent). Reply {ok, holdArmed}.
		CoopSyncedOptions::setHoldArmed(req.get("on", false).asBool());
		resp["holdArmed"] = CoopSyncedOptions::holdArmed();
		resp["ok"] = true;
	}
	else if (cmd == "option_values")
	{
		// READ-ONLY test command - the raw Options globals on THIS machine for each
		// id in {ids:[...]}, independent of the synced table (so a test has a negative control and the
		// per-player controls are readable). Reply {ok, values:{id: bool|int|string|null (unknown id)}}; a key option
		// reads as its SDLKey number.
		Json::Value valsOV(Json::objectValue);
		const Json::Value& idsOV = req["ids"];
		for (Json::ArrayIndex iOV = 0; iOV < idsOV.size(); ++iOV)
		{
			const std::string idOV = idsOV[iOV].asString();
			const OptionInfo* infoOV = nullptr;
			for (const OptionInfo& info : Options::getOptionInfo())
				if (info.id() == idOV) { infoOV = &info; break; }
			if (infoOV && infoOV->type() == OPTION_BOOL)
				valsOV[idOV] = *infoOV->asBool();
			else if (infoOV && infoOV->type() == OPTION_INT)
				valsOV[idOV] = *infoOV->asInt();
			else if (infoOV && infoOV->type() == OPTION_STRING)
				valsOV[idOV] = *infoOV->asString();
			else if (infoOV && infoOV->type() == OPTION_KEY)
				valsOV[idOV] = (int)*infoOV->asKey();
			else
				valsOV[idOV] = Json::Value(Json::nullValue);
		}
		resp["values"] = valsOV;
		resp["ok"] = true;
	}
	else if (cmd == "set_soldier_training")
	{
		// TEST-ONLY STAGING test command on THIS machine (call it on both, client first). {soldierId,
		// psiTraining?, training?, rtwh?, psiSkill?, psiStrength?, healthMissing?, manaMissing?}: finds the soldier as the
		// soldier_rename test command does (real bases only), writes each key present through the existing setters, recomputes the
		// stat string as vanilla does after a stat write. Reply {ok, soldier: the soldier_training_probe record (read back)}.
		SavedGame* sgST = _game->getSavedGame();
		const int idST = req.get("soldierId", -1).asInt();
		Soldier* sST = nullptr;
		if (sgST)
			for (auto* base : *sgST->getBases())
			{
				if (base->_isForeignBase || base->_coopIcon) continue;
				for (auto* s : *base->getSoldiers())
					if (s->getId() == idST) { sST = s; break; }
				if (sST) break;
			}
		if (!sST)
			resp["error"] = "set_soldier_training: soldier not found";
		else
		{
			if (req.isMember("psiTraining")) sST->setPsiTraining(req["psiTraining"].asBool());
			if (req.isMember("training")) sST->setTraining(req["training"].asBool());
			if (req.isMember("rtwh")) sST->setReturnToTrainingWhenHealed(req["rtwh"].asBool());
			if (req.isMember("psiSkill")) sST->getCurrentStatsEditable()->psiSkill = (UnitStats::Type)req["psiSkill"].asInt();
			if (req.isMember("psiStrength")) sST->getCurrentStatsEditable()->psiStrength = (UnitStats::Type)req["psiStrength"].asInt();
			if (req.isMember("healthMissing")) sST->setHealthMissing(req["healthMissing"].asInt());
			if (req.isMember("manaMissing")) sST->setManaMissing(req["manaMissing"].asInt());
			const Mod* modST = _game->getMod();
			sST->calcStatString(modST->getStatStrings(), Options::psiStrengthEval && sgST->isResearched(modST->getPsiRequirements()));
			Json::Value probeReqST(Json::objectValue), probeRespST(Json::objectValue);
			probeReqST["ids"].append(idST);
			executeIntrospect13("soldier_training_probe", probeReqST, probeRespST);
			resp["soldier"] = probeRespST["soldiers"][0u];
			resp["ok"] = true;
		}
	}
	else if (cmd == "soldier_training_probe")
	{
		// TEST INTROSPECTION ONLY - read-only. {ids?}: `bases` [{index, name, psiLabs, freePsiLabs,
		// training, freeTraining, healthRecovery, manaRecovery}] for every real base (not _isForeignBase / _coopIcon); `soldiers`
		// [{id, found, baseIndex, psiTraining, training, rtwh, improvement, psiStrImprovement, healthMissing, manaMissing,
		// recovery, stats {the 12 UnitStats fields}}] for each id of {ids} (every real-base soldier without it). Reply {ok}.
		SavedGame* sgTP = _game->getSavedGame();
		if (!sgTP)
			resp["error"] = "soldier_training_probe: no saved game";
		else
		{
			Json::Value basesTP(Json::arrayValue), soldiersTP(Json::arrayValue);
			std::vector<std::pair<Soldier*, int> > realTP;
			int biTP = 0;
			for (auto* b : *sgTP->getBases())
			{
				if (!b->_isForeignBase && !b->_coopIcon)
				{
					const BaseSumDailyRecovery recTP = b->getSumRecoveryPerDay();
					Json::Value jb(Json::objectValue);
					jb["index"] = biTP; jb["name"] = b->getName();
					jb["psiLabs"] = b->getAvailablePsiLabs(); jb["freePsiLabs"] = b->getFreePsiLabs();
					jb["training"] = b->getAvailableTraining(); jb["freeTraining"] = b->getFreeTrainingSpace();
					jb["healthRecovery"] = recTP.HealthRecovery; jb["manaRecovery"] = recTP.ManaRecovery;
					basesTP.append(jb);
					for (auto* s : *b->getSoldiers()) realTP.push_back(std::make_pair(s, biTP));
				}
				++biTP;
			}
			auto recordTP = [](Soldier* s, int bi) {
				Json::Value r(Json::objectValue), st(Json::objectValue);
				const UnitStats* u = s->getCurrentStats();
				st["tu"] = u->tu; st["stamina"] = u->stamina; st["health"] = u->health; st["bravery"] = u->bravery;
				st["reactions"] = u->reactions; st["firing"] = u->firing; st["throwing"] = u->throwing;
				st["strength"] = u->strength; st["psiStrength"] = u->psiStrength; st["psiSkill"] = u->psiSkill;
				st["melee"] = u->melee; st["mana"] = u->mana;
				r["id"] = s->getId(); r["found"] = true; r["baseIndex"] = bi;
				r["psiTraining"] = s->isInPsiTraining(); r["training"] = s->isInTraining();
				r["rtwh"] = s->getReturnToTrainingWhenHealed(); r["improvement"] = s->getImprovement();
				r["psiStrImprovement"] = s->getPsiStrImprovement(); r["healthMissing"] = s->getHealthMissing();
				r["manaMissing"] = s->getManaMissing(); r["recovery"] = s->getWoundRecoveryInt(); r["stats"] = st;
				return r;
			};
			if (req.isMember("ids"))
			{
				const Json::Value& idsTP = req["ids"];
				for (Json::ArrayIndex k = 0; k < idsTP.size(); ++k)
				{
					Json::Value r(Json::objectValue);
					r["id"] = idsTP[k].asInt(); r["found"] = false;
					for (const auto& p : realTP)
						if (p.first->getId() == idsTP[k].asInt()) { r = recordTP(p.first, p.second); break; }
					soldiersTP.append(r);
				}
			}
			else
				for (const auto& p : realTP) soldiersTP.append(recordTP(p.first, p.second));
			resp["bases"] = basesTP;
			resp["soldiers"] = soldiersTP;
			resp["ok"] = true;
		}
	}
	else if (cmd == "soldier_fx_probe")
	{
		// TEST INTROSPECTION ONLY - read-only. {ids?}: `bases` [{index, name, sickBayAbs, sickBayRel
		// (getSumRecoveryPerDay), crafts [{id, type}]}] for every real base (not _isForeignBase / _coopIcon); `soldiers` [{id, found,
		// baseIndex, craftId (-1 none), owner, recovery (getWoundRecoveryInt), recoveryExact (the soldier's own YAML `recovery`,
		// 0 when absent), daysToHeal (getNeededRecoveryTime of its base's sums), firing, reactions, bravery (current stats),
		// dogfightXp {firing, reactions, bravery} (getDailyDogfightExperienceCache)}] for each id of {ids} (every real-base
		// soldier without it). Reply {ok}.
		SavedGame* sgFX = _game->getSavedGame();
		if (!sgFX)
			resp["error"] = "soldier_fx_probe: no saved game";
		else
		{
			Json::Value basesFX(Json::arrayValue), soldiersFX(Json::arrayValue);
			std::vector<std::pair<Soldier*, std::pair<Base*, int> > > realFX;
			int biFX = 0;
			for (auto* b : *sgFX->getBases())
			{
				if (!b->_isForeignBase && !b->_coopIcon)
				{
					const BaseSumDailyRecovery recFX = b->getSumRecoveryPerDay();
					Json::Value jb(Json::objectValue), jc(Json::arrayValue);
					jb["index"] = biFX; jb["name"] = b->getName();
					jb["sickBayAbs"] = (double)recFX.SickBayAbsoluteBonus; jb["sickBayRel"] = (double)recFX.SickBayRelativeBonus;
					for (auto* c : *b->getCrafts())
						{ Json::Value o(Json::objectValue); o["id"] = c->getId(); o["type"] = c->getRules()->getType(); jc.append(o); }
					jb["crafts"] = jc;
					basesFX.append(jb);
					for (auto* s : *b->getSoldiers()) realFX.push_back(std::make_pair(s, std::make_pair(b, biFX)));
				}
				++biFX;
			}
			const ScriptGlobal* globalFX = _game->getMod()->getScriptGlobal();
			auto recordFX = [globalFX](Soldier* s, Base* b, int bi) {
				Json::Value r(Json::objectValue), xp(Json::objectValue);
				YAML::YamlRootNodeWriter w; w.setAsMap();
				s->save(w["soldier"], globalFX);
				YAML::YamlRootNodeReader rd(w.emit(), "soldier_fx_probe");
				float exactFX = 0.0f;
				rd["soldier"].tryRead("recovery", exactFX);
				const UnitStats* u = s->getCurrentStats();
				const UnitStats* c = s->getDailyDogfightExperienceCache();
				r["id"] = s->getId(); r["found"] = true; r["baseIndex"] = bi;
				r["craftId"] = s->getCraft() ? s->getCraft()->getId() : -1; r["owner"] = s->getOwnerPlayerId();
				r["recovery"] = s->getWoundRecoveryInt(); r["recoveryExact"] = (double)exactFX;
				r["daysToHeal"] = s->getNeededRecoveryTime(b->getSumRecoveryPerDay());
				r["firing"] = u->firing; r["reactions"] = u->reactions; r["bravery"] = u->bravery;
				xp["firing"] = c->firing; xp["reactions"] = c->reactions; xp["bravery"] = c->bravery;
				r["dogfightXp"] = xp;
				return r;
			};
			if (req.isMember("ids"))
			{
				const Json::Value& idsFX = req["ids"];
				for (Json::ArrayIndex k = 0; k < idsFX.size(); ++k)
				{
					Json::Value r(Json::objectValue);
					r["id"] = idsFX[k].asInt(); r["found"] = false;
					for (const auto& p : realFX)
						if (p.first->getId() == idsFX[k].asInt()) { r = recordFX(p.first, p.second.first, p.second.second); break; }
					soldiersFX.append(r);
				}
			}
			else
				for (const auto& p : realFX) soldiersFX.append(recordFX(p.first, p.second.first, p.second.second));
			resp["bases"] = basesFX; resp["soldiers"] = soldiersFX; resp["ok"] = true;
		}
	}
	else if (cmd == "set_soldier_dogfight_xp")
	{
		// TEST command - STAGING on THIS machine only (both machines, client first). {soldierId, firing?,
		// reactions?, bravery?}: the soldier found as set_soldier_training finds it (real bases); writes each present field of
		// getDailyDogfightExperienceCache(). Reply {ok, dogfightXp {firing, reactions, bravery}} (read back).
		SavedGame* sgDX = _game->getSavedGame();
		const int idDX = req.get("soldierId", -1).asInt();
		Soldier* sDX = nullptr;
		if (sgDX)
			for (auto* base : *sgDX->getBases())
				for (auto* s : *base->getSoldiers())
					if (!sDX && !base->_isForeignBase && !base->_coopIcon && s->getId() == idDX) sDX = s;
		if (!sDX)
			resp["error"] = "set_soldier_dogfight_xp: soldier not found";
		else
		{
			UnitStats* cDX = sDX->getDailyDogfightExperienceCache();
			if (req.isMember("firing")) cDX->firing = (UnitStats::Type)req["firing"].asInt();
			if (req.isMember("reactions")) cDX->reactions = (UnitStats::Type)req["reactions"].asInt();
			if (req.isMember("bravery")) cDX->bravery = (UnitStats::Type)req["bravery"].asInt();
			resp["dogfightXp"]["firing"] = cDX->firing; resp["dogfightXp"]["reactions"] = cDX->reactions;
			resp["dogfightXp"]["bravery"] = cDX->bravery; resp["ok"] = true;
		}
	}
	else if (cmd == "shared_update_defer")
	{
		// TEST command - {on} defers THIS machine's per-frame SharedEcon
		// drain (CoopSyncedOptions::testSharedUpdateDeferred gates the one updateCoopTask call), so an arrived
		// shared_apply stays queued until the funnel's set-time drain or the release; the replica ordering
		// window becomes deterministic. Inert unless armed. Reply {ok, deferred}.
		CoopSyncedOptions::setTestSharedUpdateDeferred(req.get("on", false).asBool());
		resp["deferred"] = CoopSyncedOptions::testSharedUpdateDeferred();
		resp["ok"] = true;
	}
	else if (cmd == "open_craft_pilots")
	{
		// TEST command - push the REAL CraftPilotsState (CraftInfoState's call): craft {craftId} (+ optional
		// {craftType}) at the base open_screen finds ({base} name, else the first non-mirror base). Reply {ok, baseIndex, index}.
		const std::string baseOP = req.get("base", "").asString(), typeOP = req.get("craftType", "").asString();
		Base* bOP = nullptr; Craft* cOP = nullptr; size_t ciOP = 0; int biOP = -1, idOP = req.get("craftId", -1).asInt();
		for (size_t b = 0; _game->getSavedGame() && !bOP && b < _game->getSavedGame()->getBases()->size(); ++b)
		{
			Base* base = _game->getSavedGame()->getBases()->at(b);
			if (baseOP.empty() ? (!base->_isForeignBase && !base->_coopIcon) : base->getName() == baseOP) { bOP = base; biOP = (int)b; }
		}
		for (size_t i = 0; bOP && !cOP && i < bOP->getCrafts()->size(); ++i)
			if (bOP->getCrafts()->at(i)->getId() == idOP
				&& (typeOP.empty() || bOP->getCrafts()->at(i)->getRules()->getType() == typeOP)) { cOP = bOP->getCrafts()->at(i); ciOP = i; }
		if (!cOP)
			resp["error"] = "open_craft_pilots: craft not found";
		else
		{
			_game->pushState(new CraftPilotsState(bOP, ciOP));
			resp["baseIndex"] = biOP; resp["index"] = (Json::Int)ciOP; resp["ok"] = true;
		}
	}
	else if (cmd == "set_craft_pilots")
	{
		// TEST command - STAGING on THIS machine only (both machines, client first): craft {craftId} (+ optional
		// {craftType}, first non-mirror base): removeAllPilots, then addPilot({pilots}) in order. Reply {ok, pilots} (read as the probe).
		const std::string typeSP = req.get("craftType", "").asString();
		Craft* cSP = nullptr;
		if (_game->getSavedGame())
			for (auto* base : *_game->getSavedGame()->getBases())
				for (auto* c : *base->getCrafts())
					if (!cSP && !base->_isForeignBase && !base->_coopIcon && c->getId() == req.get("craftId", -1).asInt()
						&& (typeSP.empty() || c->getRules()->getType() == typeSP)) cSP = c;
		if (!cSP)
			resp["error"] = "set_craft_pilots: craft not found";
		else
		{
			cSP->removeAllPilots();
			for (const auto& id : req["pilots"]) cSP->addPilot(id.asInt());
			YAML::YamlRootNodeWriter w;
			w.setAsMap();
			cSP->save(w["craft"], _game->getMod()->getScriptGlobal());
			YAML::YamlRootNodeReader rd(w.emit(), "set_craft_pilots");
			std::vector<int> ids;
			rd["craft"].tryRead("pilots", ids);
			resp["pilots"] = Json::Value(Json::arrayValue);
			for (int id : ids) resp["pilots"].append(id);
			resp["ok"] = true;
		}
	}
	else if (cmd == "craft_pilots_probe")
	{
		// TEST INTROSPECTION ONLY, read-only; the craft as open_craft_pilots finds it. {required, pilots
		// (in order, read via Craft::save: getPilotList / arePilotsOnboard rewrite it), crew [{id, owner}] aboard, top; top
		// CraftPilots(Select)State: rows [{row, name, wx, wy}] of its first TextList (soldier_attr_probe), buttons [{text, visible, hidden}]}.
		const std::string baseCP = req.get("base", "").asString(), typeCP = req.get("craftType", "").asString();
		Base* bCP = nullptr; Craft* cCP = nullptr;
		if (_game->getSavedGame())
			for (auto* base : *_game->getSavedGame()->getBases())
				if (!bCP && (baseCP.empty() ? (!base->_isForeignBase && !base->_coopIcon) : base->getName() == baseCP)) bCP = base;
		for (size_t i = 0; bCP && !cCP && i < bCP->getCrafts()->size(); ++i)
			if (bCP->getCrafts()->at(i)->getId() == req.get("craftId", -1).asInt()
				&& (typeCP.empty() || bCP->getCrafts()->at(i)->getRules()->getType() == typeCP)) cCP = bCP->getCrafts()->at(i);
		State* topCP = _game->getStates().empty() ? nullptr : _game->getStates().back();
		resp["top"] = topCP ? typeid(*topCP).name() : "none";
		if (!cCP)
			resp["error"] = "craft_pilots_probe: craft not found";
		else
		{
			YAML::YamlRootNodeWriter w;
			w.setAsMap();
			cCP->save(w["craft"], _game->getMod()->getScriptGlobal());
			YAML::YamlRootNodeReader rd(w.emit(), "craft_pilots_probe");
			std::vector<int> ids;
			rd["craft"].tryRead("pilots", ids);
			Json::Value pilotsCP(Json::arrayValue), crewCP(Json::arrayValue), rowsCP(Json::arrayValue), btnCP(Json::arrayValue);
			for (int id : ids) pilotsCP.append(id);
			for (auto* s : *bCP->getSoldiers())
				if (s->getCraft() == cCP)
				{
					Json::Value e(Json::objectValue); e["id"] = s->getId(); e["owner"] = s->getOwnerPlayerId(); crewCP.append(e);
				}
			if (topCP && (dynamic_cast<CraftPilotsState*>(topCP) || dynamic_cast<CraftPilotSelectState*>(topCP)))
			{
				TextList* lstCP = nullptr;
				for (auto* srf : topCP->getSurfaces())
				{
					if (!lstCP) lstCP = dynamic_cast<TextList*>(srf);
					if (auto* tb = dynamic_cast<TextButton*>(srf))
					{
						Json::Value e(Json::objectValue); e["text"] = tb->getText(); e["visible"] = tb->getVisible();
						e["hidden"] = tb->getHidden(); btnCP.append(e);
					}
				}
				Screen* scr = _game->getScreen();
				int line = 0;
				for (int r = 0; lstCP && r <= lstCP->getLastRowIndex(); ++r)
				{
					const int numLines = lstCP->getNumTextLines((size_t)r);
					Json::Value row(Json::objectValue);
					row["row"] = r; row["name"] = lstCP->getCellText((size_t)r, 0);
					if ((size_t)line >= lstCP->getScroll() && (size_t)line < lstCP->getScroll() + lstCP->getVisibleRows())
					{
						double bx = lstCP->getX() + lstCP->getWidth() / 2.0;
						double by = (double)lstCP->getRowY((size_t)r)
							+ 0.5 * ((double)lstCP->getTextHeight((size_t)r) / (double)(numLines > 0 ? numLines : 1));
						row["wx"] = (int)(bx * scr->getXScale() + scr->getCursorLeftBlackBand());
						row["wy"] = (int)(by * scr->getYScale() + scr->getCursorTopBlackBand());
					}
					rowsCP.append(row);
					line += (numLines > 0 ? numLines : 1);
				}
			}
			resp["required"] = cCP->getRules()->getPilots(); resp["pilots"] = pilotsCP; resp["crew"] = crewCP;
			resp["rows"] = rowsCP; resp["buttons"] = btnCP; resp["ok"] = true;
		}
	}
	else if (cmd == "dismiss_arm")
	{
		// TEST-ONLY hook (see the comment above pump()). {type = "LoadGameState", fire = dismiss_popup |
		// close_screens | pop_state | geo_run (default dismiss_popup), timeoutMs = 10000}. Reply {ok, armed}.
		const std::string fireDA = req.get("fire", "dismiss_popup").asString();
		if (fireDA != "dismiss_popup" && fireDA != "close_screens" && fireDA != "pop_state" && fireDA != "geo_run"
			&& fireDA != "coop_dialog_back")
		{
			resp["error"] = "dismiss_arm: fire must be dismiss_popup, close_screens, pop_state, geo_run or coop_dialog_back";
			return true;
		}
		g_u7Arm = Json::Value(Json::objectValue);
		g_u7Arm["armed"] = true;
		g_u7Arm["fired"] = false;
		g_u7Arm["expired"] = false;
		g_u7Arm["type"] = g_u7ArmType = req.get("type", "LoadGameState").asString();
		g_u7Arm["fire"] = g_u7ArmFire = fireDA;
		g_u7ArmDeadline = SDL_GetTicks() + (Uint32)req.get("timeoutMs", 10000).asInt();
		g_u7ArmArmed = true;
		resp["armed"] = true;
		resp["ok"] = true;
	}
	else if (cmd == "dismiss_arm_state")
	{
		// TEST-ONLY. Reply {ok, arm: {armed, fired, expired, type, fire, topBefore, topAfter,
		// pendingAtFire, firedTicks, response (the fired command's raw JSON reply)}}.
		resp["arm"] = g_u7Arm;
		resp["ok"] = true;
	}
	else if (cmd == "slow_top")
	{
		// TEST-ONLY hook (see the comment above pump()). {type, ms = 30 (1..100), timeoutMs = 60000} arms it;
		// {off: true} disarms; neither only reports. Reply {ok, slow: {armed, expired, type, ms, slowedPasses, firstTicks, lastTicks}}.
		if (req.get("off", false).asBool())
		{
			g_u7cSlowArmed = false;
			g_u7cSlow["armed"] = false;
		}
		else if (req.isMember("type"))
		{
			const std::string typeST = req["type"].asString();
			const int msST = req.get("ms", 30).asInt();
			if (typeST.empty() || msST < 1 || msST > 100)
			{
				resp["error"] = "slow_top: type must name a state and ms must be 1..100";
				return true;
			}
			g_u7cSlow = Json::Value(Json::objectValue);
			g_u7cSlow["armed"] = true;
			g_u7cSlow["expired"] = false;
			g_u7cSlow["type"] = g_u7cSlowType = typeST;
			g_u7cSlow["ms"] = msST;
			g_u7cSlow["slowedPasses"] = 0;
			g_u7cSlowMs = (Uint32)msST;
			g_u7cSlowDeadline = SDL_GetTicks() + (Uint32)req.get("timeoutMs", 60000).asInt();
			g_u7cSlowArmed = true;
		}
		resp["slow"] = g_u7cSlow;
		resp["ok"] = true;
	}
	else if (cmd == "clear_warning")
	{
		// TEST command - clear the vanilla
		// battlescape warning text on THIS machine through the public
		// BattlescapeState::warningRaw("") (display only; the text stays set
		// after a refusal, so a second identical refusal cannot show as a
		// change without this). Reply {ok, warningText}.
		BattlescapeState* bsCW = nullptr;
		for (auto* s : _game->getStates())
			if (auto* bs = dynamic_cast<BattlescapeState*>(s)) bsCW = bs;
		if (!bsCW)
		{
			resp["error"] = "clear_warning: no BattlescapeState";
		}
		else
		{
			bsCW->warningRaw("");
			resp["warningText"] = bsCW->getWarningText();
			resp["ok"] = true;
		}
	}
	else if (cmd == "display_rules")
	{
		// READ-ONLY test command - the display
		// rules of each item type in <types> from THIS machine's LOADED Mod, so a test computes a ghost's
		// expected frames, timing and sound ids from loaded data (mod-correct), plus the Mod constants.
		// Sound fields are read from the raw vectors (the first id, -1 = none; `soundLists` = every id):
		// RuleItem::getFireSound() and its siblings pick with RNG::generate, the sim RNG this test command must
		// never draw. Reply {ok, items: {type: {...} | null (unknown type)}, constants: {...}}.
		const Json::Value& types = req["types"];
		if (!types.isArray())
		{
			resp["error"] = "display_rules: <types> must be a list of item type names";
			return true;
		}
		auto firstOf = [](const std::vector<int>& v) { return v.empty() ? (int)Mod::NO_SOUND : v.front(); };
		auto listOf = [](const std::vector<int>& v)
		{
			Json::Value a(Json::arrayValue);
			for (int x : v)
				a.append(x);
			return a;
		};
		Json::Value items(Json::objectValue);
		for (Json::ArrayIndex i = 0; i < types.size(); ++i)
		{
			const std::string type = types[i].asString();
			const RuleItem* r = _game->getMod()->getItem(type, false);
			if (!r)
			{
				items[type] = Json::Value();
				continue;
			}
			Json::Value o(Json::objectValue);
			o["bulletSprite"] = r->getBulletSprite();
			o["fireSound"] = firstOf(r->getFireSoundRaw());
			o["hitSound"] = firstOf(r->getHitSoundRaw());
			o["hitAnimation"] = r->getHitAnimation();
			o["hitAnimationFrames"] = r->getHitAnimationFrames();
			o["hitMissSound"] = firstOf(r->getHitMissSoundRaw());
			o["hitMissAnimation"] = r->getHitMissAnimation();
			o["explosionSpeed"] = r->getExplosionSpeed();
			o["powerForAnimation"] = r->getPowerForAnimation();
			o["explosionHitSound"] = firstOf(r->getExplosionHitSoundRaw());
			o["bulletSpeed"] = r->getBulletSpeed();
			o["shotgunPellets"] = r->getShotgunPellets();
			// The melee and
			// psi display rules ExplosionBState's hit branch reads (plain getters, no RNG).
			o["meleeAnimation"] = r->getMeleeAnimation();
			o["meleeAnimationFrames"] = r->getMeleeAnimationFrames();
			o["meleeMissAnimation"] = r->getMeleeMissAnimation();
			o["meleeMissAnimationFrames"] = r->getMeleeMissAnimationFrames();
			o["psiAnimation"] = r->getPsiAnimation();
			o["psiAnimationFrames"] = r->getPsiAnimationFrames();
			o["psiMissAnimation"] = r->getPsiMissAnimation();
			o["psiMissAnimationFrames"] = r->getPsiMissAnimationFrames();
			Json::Value lists(Json::objectValue);
			lists["fireSound"] = listOf(r->getFireSoundRaw());
			lists["hitSound"] = listOf(r->getHitSoundRaw());
			lists["hitMissSound"] = listOf(r->getHitMissSoundRaw());
			lists["explosionHitSound"] = listOf(r->getExplosionHitSoundRaw());
			// the melee / psi / prime sound lists, raw (never the RNG getters).
			lists["meleeSound"] = listOf(r->getMeleeSoundRaw());
			lists["meleeMissSound"] = listOf(r->getMeleeMissSoundRaw());
			lists["meleeHitSound"] = listOf(r->getMeleeHitSoundRaw());
			lists["psiSound"] = listOf(r->getPsiSoundRaw());
			lists["psiMissSound"] = listOf(r->getPsiMissSoundRaw());
			lists["primeSound"] = listOf(r->getPrimeSoundRaw());
			lists["unprimeSound"] = listOf(r->getUnprimeSoundRaw());
			o["soundLists"] = lists;
			items[type] = o;
		}
		Json::Value k(Json::objectValue);
		k["EXPLOSION_OFFSET"] = Mod::EXPLOSION_OFFSET;
		k["SMALL_EXPLOSION"] = Mod::SMALL_EXPLOSION;
		k["LARGE_EXPLOSION"] = Mod::LARGE_EXPLOSION;
		k["ITEM_THROW"] = Mod::ITEM_THROW;
		k["ITEM_DROP"] = Mod::ITEM_DROP;
		k["HIT_FRAMES"] = Explosion::HIT_FRAMES; // a melee / psi sprite's default frames
		resp["items"] = items;
		resp["constants"] = k;
		resp["ok"] = true;
	}
	else if (cmd == "screen_rows" || cmd == "screen_set_amount")
	{
		// TEST ONLY, public API only. The
		// TOP state when it is a SellState / TransferItemsState (its widgets exist once its init() ran - poll screen_rows
		// first). screen_rows (READ-ONLY): its first TextList's rows as stripped cells (4 columns; debrief_state's
		// strip plus leading/trailing spaces - ammo rows are indented), each row's `item` (the item type whose tr() equals
		// the stripped name, "" if none), every TextButton {text, visible}, every Text, `state`. {autosell: [types]} adds
		// autosell {type: bool} (SavedGame::getAutosell); {recovered: [types]} adds recovered {type: int} = the topmost
		// DebriefingState's getRecoveredItemCount (page 3's remaining count - the debriefing's own list is drawn once);
		// both work with no screen open. screen_set_amount {item | row, amount}: row = `row`, or the one whose
		// stripped column 0 equals tr(item); harnessSelectRow(row), then the screen's own change function by the delta
		// (SellState changeByValue(|d|, sign); TransferItemsState increaseByValue(d) / decreaseByValue(-d)).
		// Reply {ok, row, name, before, after, okVisible, topAfter}.
		// also a top ManageAlienContainmentState - 5 columns (the amount is column 3,
		// ManageAlienContainmentState::updateStrings), its OK is its SECOND TextButton (_btnSell is added first, :97-98),
		// change functions increaseByValue(d) / decreaseByValue(-d) after harnessSelectRow(row).
		// Also a top PurchaseState (name, cost, stock, amount = column 3; OK = its first
		// TextButton; "buyMenu"); its rows exist from the constructor, so `screen` does not prove its init() ran.
		// screen_rows {marks: true} adds to each row in view `marks` and to each text item `seats`: the seats whose colour
		// is drawn in the row's name cell / in the text, left to right, read from the drawn pixels.
		// screen_rows {show: <item type>} scrolls the list until that item's row is the top one (or the list ends).
		State* topSR = _game->getStates().empty() ? nullptr : _game->getStates().back();
		SellState* sellSR = dynamic_cast<SellState*>(topSR);
		TransferItemsState* xferSR = dynamic_cast<TransferItemsState*>(topSR);
		ManageAlienContainmentState* macSR = dynamic_cast<ManageAlienContainmentState*>(topSR);
		PurchaseState* buySR = dynamic_cast<PurchaseState*>(topSR);
		const size_t colsSR = macSR ? 5 : 4, amountColSR = (macSR || buySR) ? 3 : 2;
		std::vector<TextButton*> tbsSR;
		auto classSR = [](State* s) { return s ? SharedEcon::reportScreenName(s) : std::string("none"); };
		auto stripSR = [](const std::string& in) {
			std::string out;
			for (char c : in)
			{
				if (c != Unicode::TOK_COLOR_FLIP && c != Unicode::TOK_NL_SMALL) out.push_back(c);
			}
			const size_t a = out.find_first_not_of(". ");
			return a == std::string::npos ? std::string() : out.substr(a, out.find_last_not_of(". ") - a + 1);
		};
		resp["state"] = classSR(topSR);
		TextList* listSR = nullptr;
		TextButton* okSR = nullptr;
		Json::Value buttonsSR(Json::arrayValue), textsSR(Json::arrayValue), rowsSR(Json::arrayValue);
		Json::Value textItemsSR(Json::arrayValue); // every Text {text, visible}
		if (sellSR || xferSR || macSR || buySR)
		{
			for (auto* s : topSR->getSurfaces())
			{
				if (auto* tb = dynamic_cast<TextButton*>(s))
				{
					tbsSR.push_back(tb);
					if (!okSR) okSR = tb; // both screens add their OK first (SellState :121, TransferItemsState :93)
					Json::Value b(Json::objectValue);
					b["text"] = tb->getText();
					b["visible"] = tb->getVisible();
					buttonsSR.append(b);
				}
				else if (auto* tl = dynamic_cast<TextList*>(s))
				{
					if (!listSR) listSR = tl;
				}
				else if (auto* tx = dynamic_cast<Text*>(s))
				{
					textsSR.append(stripSR(tx->getText()));
					Json::Value ti(Json::objectValue);
					ti["text"] = stripSR(tx->getText());
					ti["visible"] = tx->getVisible();
					if (req.get("marks", false).asBool()) ti["seats"] = seatsDrawnIn(topSR, tx, 0, 0, tx->getWidth(), tx->getHeight());
					textItemsSR.append(ti);
				}
			}
			if (macSR && tbsSR.size() > 1) okSR = tbsSR[1];
		}
		std::map<std::string, std::string> trToTypeSR;
		for (const auto& t : _game->getMod()->getItemsList())
		{
			const std::string n = _game->getLanguage()->getString(t);
			if (!trToTypeSR.count(n)) trToTypeSR[n] = t;
		}
		if (buySR) // Purchase's soldier, staff and craft rows (after the items)
		{
			std::vector<std::string> moreSR = _game->getMod()->getSoldiersList();
			moreSR.insert(moreSR.end(), { "STR_SCIENTIST", "STR_ENGINEER" });
			moreSR.insert(moreSR.end(), _game->getMod()->getCraftsList().begin(), _game->getMod()->getCraftsList().end());
			for (const auto& t : moreSR) { const std::string n = _game->getLanguage()->getString(t); trToTypeSR.emplace(n, t); }
		}
		const size_t nRowsSR = listSR ? listSR->getTexts() : 0;
		for (size_t r = 0; r < nRowsSR; ++r)
		{
			Json::Value row(Json::objectValue), cells(Json::arrayValue);
			for (size_t c = 0; c < colsSR; ++c)
			{
				cells.append(stripSR(listSR->getCellText(r, c)));
			}
			row["cells"] = cells;
			const auto it = trToTypeSR.find(cells[0u].asString());
			row["item"] = it == trToTypeSR.end() ? std::string() : it->second;
			row["color"] = (int)listSR->harnessCellColor(r, 0); // the row's drawn colour
			if (req.isMember("show") && row["item"].asString() == req["show"].asString())
				listSR->scrollTo(r);
			if (req.get("marks", false).asBool() && r >= listSR->getScroll() && r < listSR->getScroll() + listSR->getVisibleRows())
				row["marks"] = seatsDrawnIn(topSR, listSR, 0, listSR->getRowY(r) - listSR->getY(),
					listSR->getColumnX(1) - listSR->getX(), listSR->getTextHeight(r));
			rowsSR.append(row);
		}
		if (cmd == "screen_set_amount")
		{
			int rowSA = req.get("row", -1).asInt();
			if (req.isMember("item"))
			{
				const std::string want = _game->getLanguage()->getString(req["item"].asString());
				rowSA = -1;
				for (size_t r = 0; r < nRowsSR && rowSA < 0; ++r)
				{
					if (stripSR(listSR->getCellText(r, 0)) == want) rowSA = (int)r;
				}
			}
			if (!listSR)
			{
				resp["error"] = "screen_set_amount: no initialised SellState / TransferItemsState / ManageAlienContainmentState on top";
				return true;
			}
			if (rowSA < 0 || rowSA >= (int)nRowsSR)
			{
				resp["error"] = "screen_set_amount: no such row";
				return true;
			}
			auto amountSA = [&]() { return std::atoi(stripSR(listSR->getCellText((size_t)rowSA, amountColSR)).c_str()); };
			const int beforeSA = amountSA();
			const int dSA = req.get("amount", 0).asInt() - beforeSA;
			if (buySR) // Purchase's change functions, then the same reply
			{
				buySR->harnessSelectRow((size_t)rowSA);
				if (dSA > 0) buySR->increaseByValue(dSA);
				if (dSA < 0) buySR->decreaseByValue(-dSA);
				resp["row"] = rowSA; resp["name"] = stripSR(listSR->getCellText((size_t)rowSA, 0)); resp["before"] = beforeSA;
				resp["after"] = amountSA(); resp["okVisible"] = okSR != nullptr && okSR->getVisible();
				resp["topAfter"] = classSR(_game->getStates().back()); resp["ok"] = true;
				return true;
			}
			if (sellSR)
			{
				sellSR->harnessSelectRow((size_t)rowSA);
				if (dSA != 0) sellSR->changeByValue(std::abs(dSA), dSA > 0 ? 1 : -1);
			}
			else if (macSR)
			{
				macSR->harnessSelectRow((size_t)rowSA);
				if (dSA > 0) macSR->increaseByValue(dSA);
				else if (dSA < 0) macSR->decreaseByValue(-dSA);
			}
			else
			{
				xferSR->harnessSelectRow((size_t)rowSA);
				if (dSA > 0) xferSR->increaseByValue(dSA);
				else if (dSA < 0) xferSR->decreaseByValue(-dSA);
			}
			resp["row"] = rowSA;
			resp["name"] = stripSR(listSR->getCellText((size_t)rowSA, 0));
			resp["before"] = beforeSA;
			resp["after"] = amountSA();
			resp["okVisible"] = okSR != nullptr && okSR->getVisible();
			resp["topAfter"] = classSR(_game->getStates().back());
			resp["ok"] = true;
			return true;
		}
		if (req["autosell"].isArray())
		{
			Json::Value as(Json::objectValue);
			for (const auto& t : req["autosell"])
			{
				const RuleItem* ri = _game->getMod()->getItem(t.asString(), false);
				as[t.asString()] = (ri && _game->getSavedGame()) ? Json::Value(_game->getSavedGame()->getAutosell(ri)) : Json::Value();
			}
			resp["autosell"] = as;
		}
		if (req["recovered"].isArray())
		{
			DebriefingState* dbSR = nullptr;
			for (auto it = _game->getStates().rbegin(); it != _game->getStates().rend() && !dbSR; ++it)
			{
				dbSR = dynamic_cast<DebriefingState*>(*it);
			}
			Json::Value rc(Json::objectValue);
			for (const auto& t : req["recovered"])
			{
				const RuleItem* ri = _game->getMod()->getItem(t.asString(), false);
				rc[t.asString()] = (ri && dbSR) ? Json::Value(dbSR->getRecoveredItemCount(ri)) : Json::Value();
			}
			resp["recovered"] = rc;
		}
		resp["screen"] = listSR != nullptr;
		resp["rows"] = rowsSR;
		resp["buttons"] = buttonsSR;
		resp["texts"] = textsSR;
		// textItems, the list's secondary colour (vanilla's "amount > 0"
		// row colour) and the top screen's own interface button2 colour (the colour a row another player edited is drawn in).
		resp["textItems"] = textItemsSR;
		resp["secondaryColor"] = listSR ? Json::Value((int)listSR->getSecondaryColor()) : Json::Value();
		const char* catSR = sellSR ? "sellMenu" : xferSR ? "transferMenu" : macSR ? "manageContainment" : buySR ? "buyMenu" : nullptr;
		const RuleInterface* riSR = catSR ? _game->getMod()->getInterface(catSR, false) : nullptr;
		const Element* b2SR = riSR ? riSR->getElementOptional("button2") : nullptr;
		resp["highlightColor"] = b2SR ? Json::Value(b2SR->color) : Json::Value();
		resp["ok"] = true;
	}
	else if (cmd == "screen_pick_base")
	{
		// TEST command. On a top TransferBaseState, TransferBaseState :162's own body:
		// push new TransferItemsState(bases[from], bases[to], <the DebriefingState directly below it, else null>).
		// Reply {ok, from, to, debrief}.
		const auto& stPB = _game->getStates();
		TransferBaseState* tbPB = stPB.empty() ? nullptr : dynamic_cast<TransferBaseState*>(stPB.back());
		SavedGame* sgPB = _game->getSavedGame();
		const int fromPB = req.get("from", -1).asInt();
		const int toPB = req.get("to", -1).asInt();
		const int nPB = sgPB ? (int)sgPB->getBases()->size() : 0;
		if (!tbPB)
		{
			resp["error"] = "screen_pick_base: no TransferBaseState on top";
		}
		else if (fromPB < 0 || toPB < 0 || fromPB >= nPB || toPB >= nPB || fromPB == toPB)
		{
			resp["error"] = "screen_pick_base: bad base index";
		}
		else
		{
			DebriefingState* dbPB = stPB.size() >= 2 ? dynamic_cast<DebriefingState*>(*std::prev(stPB.end(), 2)) : nullptr;
			_game->pushState(new TransferItemsState((*sgPB->getBases())[fromPB], (*sgPB->getBases())[toPB], dbPB));
			resp["from"] = fromPB;
			resp["to"] = toPB;
			resp["debrief"] = dbPB != nullptr;
			resp["ok"] = true;
		}
	}
	else if (cmd == "research_probe")
	{
		// TEST INTROSPECTION ONLY - read-only,
		// public API only. {names[], tail}: `diary` {size, tail [{name, sourceType (int: 0 BASE, 1 FREE_FROM, 2 FREE_AFTER,
		// 3 MISSION, 4 EVENT), sourceName, date [y, m, d]}]} (the last `tail` entries, default 12), `researched` per name
		// (isResearchedByName(name, false)), `ids` (the custom counters, getAllIds()), `ending` (int). Reply {ok, ...}.
		SavedGame* sgRP = _game->getSavedGame();
		if (!sgRP)
		{
			resp["error"] = "research_probe: no world";
		}
		else
		{
			Json::Value diaryRP(Json::objectValue), tailRP(Json::arrayValue), resRP(Json::objectValue), idsRP(Json::objectValue);
			const auto& diRP = sgRP->getResearchDiary();
			const size_t wantRP = (size_t)std::max(0, req.get("tail", 12).asInt());
			for (size_t i = diRP.size() > wantRP ? diRP.size() - wantRP : 0; i < diRP.size(); ++i)
			{
				const ResearchDiaryEntry* e = diRP[i];
				Json::Value je(Json::objectValue), dateRP(Json::arrayValue);
				je["name"] = e->research ? e->research->getName() : std::string();
				je["sourceType"] = (int)e->source.type;
				je["sourceName"] = e->source.name;
				dateRP.append((int)e->year); dateRP.append((int)e->month); dateRP.append((int)e->day);
				je["date"] = dateRP;
				tailRP.append(je);
			}
			diaryRP["size"] = (int)diRP.size();
			diaryRP["tail"] = tailRP;
			resp["diary"] = diaryRP;
			for (const auto& n : req["names"])
				resRP[n.asString()] = sgRP->isResearchedByName(n.asString(), false);
			resp["researched"] = resRP;
			for (const auto& kv : sgRP->getAllIds())
				idsRP[kv.first] = kv.second;
			resp["ids"] = idsRP;
			resp["ending"] = (int)sgRP->getEnding();
			resp["monthsPassed"] = sgRP->getMonthsPassed(); // the month / day counters and the relay latch
			resp["daysPassed"] = sgRP->getDaysPassed();
			resp["allowCutscene"] = _game->getCoopMod()->allow_cutscene;
			resp["ok"] = true;
		}
	}
	else if (cmd == "debrief_state")
	{
		// TEST INTROSPECTION ONLY - read-only, public API only, no
		// vanilla accessor. What the topmost DebriefingState on this machine's stack
		// DISPLAYS, read from its widgets in DebriefingState.cpp's fixed add() order
		// (:144-174): texts[0] title, texts[4] recovery header, texts[5] rating;
		// lists[0] stats, [1] recovery, [2] total, [3] soldier stats, [4] recovered
		// items; buttons[0] OK, [1] STATS, [2] SELL, [3] TRANSFER. Vector indices and
		// row counts are bounds-checked; the column indices read are the ones
		// vanilla's own addRow calls create for each list (3, 3, 2, 13, 2) - TextList
		// has no public column-count getter. Both machines' answers are compared for
		// "the same debrief". strip() drops the colour-flip and
		// small-font tokens, then trims the leading and trailing '.' runs (every
		// debrief list is setDot(true), and TextList::addRow pads every column but
		// the last with '.', TextList.cpp :347-364 - layout, not content);
		// num() parses the whole stripped cell as base 10 ("+N"
		// and "-N" accepted), "" is 0 only where empty means "no gain" (page 2).
		DebriefingState* db = nullptr;
		const auto& dbStates = _game->getStates();
		for (auto it = dbStates.rbegin(); it != dbStates.rend() && !db; ++it)
		{
			db = dynamic_cast<DebriefingState*>(*it);
		}
		const State* dbTop = dbStates.empty() ? nullptr : dbStates.back();
		std::vector<Text*> dbTexts;
		std::vector<TextList*> dbLists;
		std::vector<TextButton*> dbButtons;
		if (db)
		{
			for (auto* s : db->getSurfaces())
			{
				if (auto* tx = dynamic_cast<Text*>(s)) dbTexts.push_back(tx);
				else if (auto* tl = dynamic_cast<TextList*>(s)) dbLists.push_back(tl);
				else if (auto* tb = dynamic_cast<TextButton*>(s)) dbButtons.push_back(tb);
			}
		}
		int parseErrors = 0;
		auto strip = [](const std::string& in) {
			std::string out;
			out.reserve(in.size());
			for (char c : in)
			{
				if (c != Unicode::TOK_COLOR_FLIP && c != Unicode::TOK_NL_SMALL) out.push_back(c);
			}
			const size_t first = out.find_first_not_of('.');
			if (first == std::string::npos)
			{
				return std::string();
			}
			const size_t last = out.find_last_not_of('.');
			return out.substr(first, last - first + 1);
		};
		auto num = [&](const std::string& in, bool emptyIsZero) -> int {
			const std::string s = strip(in);
			if (s.empty())
			{
				if (!emptyIsZero) parseErrors += 1;
				return 0;
			}
			char* endp = nullptr;
			const long v = std::strtol(s.c_str(), &endp, 10);
			if (endp == s.c_str() || *endp != '\0')
			{
				parseErrors += 1;
				return 0;
			}
			return (int)v;
		};
		auto textAt = [&](size_t i) { return i < dbTexts.size() ? strip(dbTexts[i]->getText()) : std::string(); };
		auto listVisible = [&](size_t i) { return i < dbLists.size() && dbLists[i]->getVisible(); };
		auto rowsOf = [&](size_t i) -> size_t { return i < dbLists.size() ? dbLists[i]->getTexts() : 0; };
		auto cell = [&](size_t i, size_t row, size_t col) { return dbLists[i]->getCellText(row, col); };

		resp["shown"] = (db != nullptr);
		resp["onTop"] = (db != nullptr && db == dbTop);
		resp["displayOnly"] = CoopDelta::debriefIsDisplayOnly(db);
		Json::Value widgets(Json::objectValue);
		widgets["texts"] = (int)dbTexts.size();
		widgets["lists"] = (int)dbLists.size();
		widgets["buttons"] = (int)dbButtons.size();
		resp["widgets"] = widgets;
		resp["page"] = listVisible(0) ? 0 : listVisible(3) ? 1 : listVisible(4) ? 2 : -1;
		resp["sellVisible"] = dbButtons.size() > 2 && dbButtons[2]->getVisible();
		resp["transferVisible"] = dbButtons.size() > 3 && dbButtons[3]->getVisible();
		resp["title"] = textAt(0);
		resp["recoveryHeader"] = textAt(4);
		resp["rating"] = textAt(5);
		Json::Value rows(Json::arrayValue);
		for (size_t li = 0; li <= 1; ++li)
		{
			for (size_t r = 0; r < rowsOf(li); ++r)
			{
				Json::Value row(Json::objectValue);
				row["item"] = strip(cell(li, r, 0));
				row["qty"] = num(cell(li, r, 1), false);
				row["score"] = num(cell(li, r, 2), false);
				row["recovery"] = (li == 1);
				rows.append(row);
			}
		}
		resp["rows"] = rows;
		resp["total"] = rowsOf(2) > 0 ? Json::Value(num(cell(2, 0, 1), false)) : Json::Value();
		Json::Value soldiers(Json::arrayValue);
		for (size_t r = 0; r < rowsOf(3); ++r)
		{
			Json::Value sol(Json::objectValue);
			sol["name"] = strip(cell(3, r, 0));
			Json::Value deltas(Json::arrayValue);
			for (size_t c = 1; c <= 11; ++c)
			{
				deltas.append(num(cell(3, r, c), true));
			}
			sol["deltas"] = deltas;
			soldiers.append(sol);
		}
		resp["soldiers"] = soldiers;
		Json::Value recovered(Json::arrayValue);
		for (size_t r = 0; r < rowsOf(4); ++r)
		{
			Json::Value it(Json::objectValue);
			it["item"] = strip(cell(4, r, 0));
			it["qty"] = num(cell(4, r, 1), false);
			recovered.append(it);
		}
		resp["recovered"] = recovered;
		resp["parseErrors"] = parseErrors;
		resp["ok"] = true;
	}
	else if (cmd == "open_soldier_info")
	{
		// TEST command - push the REAL SoldierInfoState for soldier {soldierId} on THIS machine; base and index
		// found exactly as the soldier_rename test command finds them (skip _isForeignBase / _coopIcon bases; optional {base} name). The
		// screen inits on the next frame. Reply {ok, baseIndex, index}. {foreign:true} also searches the other player's bases,
		// as a visitor opens its own soldier there.
		const int idOS = req.get("soldierId", -1).asInt();
		const std::string baseOS = req.get("base", "").asString();
		const bool foreignOS = req.get("foreign", false).asBool();
		Base* targetOS = nullptr;
		size_t idxOS = 0;
		int biOS = -1;
		if (_game->getSavedGame())
			for (size_t b = 0; b < _game->getSavedGame()->getBases()->size() && !targetOS; ++b)
			{
				Base* base = _game->getSavedGame()->getBases()->at(b);
				if ((base->_isForeignBase && !foreignOS) || base->_coopIcon) continue;
				if (!baseOS.empty() && base->getName() != baseOS) continue;
				auto* sols = base->getSoldiers();
				for (size_t i = 0; i < sols->size(); ++i)
					if (sols->at(i)->getId() == idOS) { targetOS = base; idxOS = i; biOS = (int)b; break; }
			}
		if (!targetOS)
			resp["error"] = "open_soldier_info: soldier not found";
		else
		{
			_game->pushState(new SoldierInfoState(targetOS, idxOS));
			resp["baseIndex"] = biOS; resp["index"] = (Json::Int)idxOS; resp["ok"] = true;
		}
	}
	else if (cmd == "set_soldier_rank")
	{
		// TEST command - STAGING on THIS machine only (call it on both machines, client first): soldier
		// {soldierId} (every base, index order) -> setRank({rank}). No command, no relay. Reply {ok, rank} (read back).
		const int idSR = req.get("soldierId", -1).asInt(), rankSR = req.get("rank", -1).asInt();
		Soldier* sSR = nullptr;
		if (_game->getSavedGame())
			for (auto* base : *_game->getSavedGame()->getBases())
				for (auto* s : *base->getSoldiers())
					if (!sSR && s->getId() == idSR) sSR = s;
		if (!sSR)
			resp["error"] = "set_soldier_rank: soldier not found";
		else if (rankSR < (int)RANK_ROOKIE || rankSR > (int)RANK_COMMANDER)
			resp["error"] = "set_soldier_rank: rank out of range";
		else
		{
			sSR->setRank((SoldierRank)rankSR);
			resp["rank"] = (int)sSR->getRank(); resp["ok"] = true;
		}
	}
	else if (cmd == "soldier_attr_probe")
	{
		// TEST INTROSPECTION ONLY - read-only. {id}: `top` (typeid of the top state); `soldier` {id, owner,
		// baseIndex, rank, rankString, nationality} (every base, index order) or null; `openings` {sergeant, captain, colonel,
		// commander} = PromotionOpenings(SharedEcon::promotionSoldiers(soldier), mod) on this world (the rank screen's); `rankScreen` {open (the top state is a
		// SoldierRankState), rows [{row, name (cell 0), openings (cell 1), rank (= row: SRS adds the rows in rank order),
		// allowed (isManualPromotionPossible(soldier, rank) on this world), wx, wy (the row centre in window pixels, the
		// coopSyncedAdvancedView conversion; visible rows only)}]}.
		SavedGame* sgSA = _game->getSavedGame();
		const int idSA = req.get("id", -1).asInt();
		State* topSA = _game->getStates().empty() ? nullptr : _game->getStates().back();
		resp["top"] = topSA ? typeid(*topSA).name() : "none";
		Soldier* sSA = nullptr;
		int biSA = -1, bSA = 0;
		if (sgSA)
			for (auto* base : *sgSA->getBases())
			{
				for (auto* s : *base->getSoldiers())
					if (!sSA && s->getId() == idSA) { sSA = s; biSA = bSA; }
				++bSA;
			}
		Json::Value solSA; // null when not found
		if (sSA)
		{
			solSA["id"] = sSA->getId(); solSA["owner"] = sSA->getOwnerPlayerId(); solSA["baseIndex"] = biSA;
			solSA["rank"] = (int)sSA->getRank(); solSA["rankString"] = sSA->getRankString();
			solSA["nationality"] = sSA->getNationality();
		}
		resp["soldier"] = solSA;
		Json::Value opSA(Json::objectValue), rsSA(Json::objectValue);
		rsSA["open"] = (topSA != nullptr && dynamic_cast<SoldierRankState*>(topSA) != nullptr);
		rsSA["rows"] = Json::Value(Json::arrayValue);
		if (sgSA)
		{
			PromotionOpenings poSA(SharedEcon::promotionSoldiers(_game, sSA), _game->getMod());
			opSA["sergeant"] = poSA[RANK_SERGEANT]; opSA["captain"] = poSA[RANK_CAPTAIN];
			opSA["colonel"] = poSA[RANK_COLONEL]; opSA["commander"] = poSA[RANK_COMMANDER];
			TextList* lstSA = nullptr;
			if (rsSA["open"].asBool())
				for (auto* srf : topSA->getSurfaces())
					if (auto* tl = dynamic_cast<TextList*>(srf)) { lstSA = tl; break; }
			Screen* scr = _game->getScreen();
			int line = 0;
			for (int r = 0; lstSA && r <= lstSA->getLastRowIndex(); ++r)
			{
				const int numLines = lstSA->getNumTextLines((size_t)r);
				Json::Value row(Json::objectValue);
				row["row"] = r; row["rank"] = r;
				row["name"] = lstSA->getCellText((size_t)r, 0); row["openings"] = lstSA->getCellText((size_t)r, 1);
				row["allowed"] = (sSA != nullptr && r <= (int)RANK_COMMANDER && poSA.isManualPromotionPossible(sSA, (SoldierRank)r));
				if ((size_t)line >= lstSA->getScroll() && (size_t)line < lstSA->getScroll() + lstSA->getVisibleRows())
				{
					double bx = lstSA->getX() + lstSA->getWidth() / 2.0;
					double by = (double)lstSA->getRowY((size_t)r)
						+ 0.5 * ((double)lstSA->getTextHeight((size_t)r) / (double)(numLines > 0 ? numLines : 1));
					row["wx"] = (int)(bx * scr->getXScale() + scr->getCursorLeftBlackBand());
					row["wy"] = (int)(by * scr->getYScale() + scr->getCursorTopBlackBand());
				}
				rsSA["rows"].append(row);
				line += (numLines > 0 ? numLines : 1);
			}
		}
		resp["openings"] = opSA; resp["rankScreen"] = rsSA; resp["ok"] = true;
	}
	else if (cmd == "open_transformation")
	{
		// TEST command - push the REAL SoldierTransformationState on THIS machine, exactly as the direct
		// route does (SoldierTransformState :258: no list, so the arrows stay hidden). {rule, soldierId, dead?, base?}: the base
		// as open_screen finds it (by name, else the first base with _isForeignBase and _coopIcon false); the soldier by id from the
		// save's dead list when {dead}, else from that base's roster; the rule by getSoldierTransformation(rule, false). The
		// screen is not a popup. Reply {ok, baseIndex}; an unknown base / rule / soldier -> error.
		SavedGame* sgOT = _game->getSavedGame();
		const std::string baseOT = req.get("base", "").asString();
		const int idOT = req.get("soldierId", -1).asInt();
		Base* targetOT = nullptr;
		int biOT = -1;
		if (sgOT)
			for (size_t b = 0; b < sgOT->getBases()->size() && !targetOT; ++b)
			{
				Base* base = sgOT->getBases()->at(b);
				if (baseOT.empty() ? (!base->_isForeignBase && !base->_coopIcon) : base->getName() == baseOT)
				{ targetOT = base; biOT = (int)b; }
			}
		RuleSoldierTransformation* ruleOT = _game->getMod()->getSoldierTransformation(req.get("rule", "").asString(), false);
		Soldier* sOT = nullptr;
		if (targetOT)
		{
			std::vector<Soldier*>* listOT = req.get("dead", false).asBool() ? sgOT->getDeadSoldiers() : targetOT->getSoldiers();
			for (auto* s : *listOT)
				if (!sOT && s->getId() == idOT) sOT = s;
		}
		if (!targetOT)
			resp["error"] = "open_transformation: base not found";
		else if (!ruleOT)
			resp["error"] = "open_transformation: unknown rule";
		else if (!sOT)
			resp["error"] = "open_transformation: soldier not found";
		else
		{
			_game->pushState(new SoldierTransformationState(ruleOT, targetOT, sOT, nullptr));
			resp["baseIndex"] = biOT; resp["ok"] = true;
		}
	}
	else if (cmd == "set_soldier_dead")
	{
		// TEST command - STAGING on THIS machine only (call it on both machines, client first): soldier
		// {soldierId} (every base, index order, as set_soldier_rank finds it) -> vanilla's SavedGame::killSoldier(true, s,
		// nullptr) (default armor, unseated, missing in action). No command, no relay. Reply {ok, dead} (read back from the
		// dead list).
		SavedGame* sgSD = _game->getSavedGame();
		const int idSD = req.get("soldierId", -1).asInt();
		Soldier* sSD = nullptr;
		if (sgSD)
			for (auto* base : *sgSD->getBases())
				for (auto* s : *base->getSoldiers())
					if (!sSD && s->getId() == idSD) sSD = s;
		if (!sSD)
			resp["error"] = "set_soldier_dead: soldier not found";
		else
		{
			sgSD->killSoldier(true, sSD, nullptr);
			bool deadSD = false;
			for (auto* s : *sgSD->getDeadSoldiers())
				if (s == sSD && s->getDeath() != nullptr) deadSD = true;
			resp["dead"] = deadSD; resp["ok"] = true;
		}
	}
	else if (cmd == "transform_probe")
	{
		// TEST INTROSPECTION ONLY - read-only. {base?} (found as open_transformation finds it): funds;
		// soldierCounter (getAllIds "STR_SOLDIER", 0 when absent); transformations (the names getAvailableTransformations
		// offers at the base); stores (the base's whole store map); transfers [{hours, kind soldier|item|other, soldierId,
		// item, qty}] in list order; soldiers [{id, where base|transfer|dead, type (rule type), owner, name, nationality,
		// rank, armor, recovery, craftId, stats (the soldier_record currentStats keys), history (getPreviousTransformations)}]
		// over the base's roster, its transfers and the dead list; top (typeid); buttons [{text, visible}] of the top state's
		// TextButtons; rows [{row, c0, c1, c2}] = the first TextList of the top state's surfaces, cells 0-2, read only on the
		// two transformation screens (SoldierTransformationListState: name, materials, eligible soldiers; and
		// SoldierTransformationState), whose every row has three cells (TextList::getCellText has no column bound).
		// shownStats: the cells of the "current stats" row of a SoldierTransformationState on top (time units first).
		SavedGame* sgTP = _game->getSavedGame();
		const std::string baseTP = req.get("base", "").asString();
		Base* targetTP = nullptr;
		if (sgTP)
			for (auto* base : *sgTP->getBases())
				if (!targetTP && (baseTP.empty() ? (!base->_isForeignBase && !base->_coopIcon) : base->getName() == baseTP))
					targetTP = base;
		State* topTP = _game->getStates().empty() ? nullptr : _game->getStates().back();
		const std::string topNameTP = topTP ? typeid(*topTP).name() : "none";
		resp["top"] = topNameTP;
		Json::Value buttonsTP(Json::arrayValue), rowsTP(Json::arrayValue);
		TextList *listTP = nullptr, *statsTP = nullptr;
		if (topTP)
			for (auto* srf : topTP->getSurfaces())
			{
				if (auto* tb = dynamic_cast<TextButton*>(srf))
				{
					Json::Value b(Json::objectValue);
					b["text"] = tb->getText(); b["visible"] = tb->getVisible();
					buttonsTP.append(b);
				}
				else if (auto* tl = dynamic_cast<TextList*>(srf))
					(listTP ? statsTP : listTP) = tl;
			}
		if (statsTP && dynamic_cast<SoldierTransformationState*>(topTP) && statsTP->getTexts() > 1)
			for (size_t c = 1; c < 12; ++c) resp["shownStats"].append(statsTP->getCellText(1, c));
		if (listTP && topNameTP.find("SoldierTransformation") != std::string::npos)
			for (size_t r = 0; r < listTP->getTexts(); ++r)
			{
				Json::Value row(Json::objectValue);
				row["row"] = (int)r;
				row["c0"] = listTP->getCellText(r, 0); row["c1"] = listTP->getCellText(r, 1); row["c2"] = listTP->getCellText(r, 2);
				rowsTP.append(row);
			}
		resp["buttons"] = buttonsTP; resp["rows"] = rowsTP;
		if (!sgTP || !targetTP)
			resp["error"] = "transform_probe: no saved game or base";
		else
		{
			resp["funds"] = Json::Value::Int64(sgTP->getFunds());
			const auto& idsTP = sgTP->getAllIds();
			const auto counterTP = idsTP.find("STR_SOLDIER");
			resp["soldierCounter"] = counterTP == idsTP.end() ? 0 : counterTP->second;
			Json::Value trTP(Json::arrayValue);
			std::vector<RuleSoldierTransformation*> availTP;
			sgTP->getAvailableTransformations(availTP, _game->getMod(), targetTP);
			for (auto* rule : availTP) trTP.append(rule->getName());
			resp["transformations"] = trTP;
			Json::Value storesTP(Json::objectValue);
			for (const auto& kv : *targetTP->getStorageItems()->getContents()) storesTP[kv.first->getType()] = kv.second;
			resp["stores"] = storesTP;
			Json::Value solsTP(Json::arrayValue), transfersTP(Json::arrayValue);
			auto addTP = [&](Soldier* s, const char* where) {
				if (!s) return;
				const UnitStats* u = s->getCurrentStats();
				Json::Value o(Json::objectValue), st(Json::objectValue), hist(Json::objectValue);
				o["id"] = s->getId(); o["where"] = where; o["type"] = s->getRules()->getType(); o["owner"] = s->getOwnerPlayerId();
				o["name"] = s->getName(); o["nationality"] = s->getNationality(); o["rank"] = (int)s->getRank();
				o["armor"] = s->getArmor() ? s->getArmor()->getType() : std::string(); o["recovery"] = s->getWoundRecoveryInt();
				o["craftId"] = s->getCraft() ? s->getCraft()->getId() : -1;
				st["tu"] = u->tu; st["stamina"] = u->stamina; st["health"] = u->health; st["bravery"] = u->bravery;
				st["reactions"] = u->reactions; st["firing"] = u->firing; st["throwing"] = u->throwing;
				st["strength"] = u->strength; st["psiStrength"] = u->psiStrength; st["psiSkill"] = u->psiSkill;
				st["melee"] = u->melee; st["mana"] = u->mana;
				o["stats"] = st;
				for (const auto& kv : s->getPreviousTransformations()) hist[kv.first] = kv.second;
				o["history"] = hist;
				solsTP.append(o);
			};
			for (auto* s : *targetTP->getSoldiers()) addTP(s, "base");
			for (auto* t : *targetTP->getTransfers())
			{
				Json::Value o(Json::objectValue);
				const TransferType k = t->getType();
				o["hours"] = t->getHours();
				o["kind"] = k == TRANSFER_SOLDIER ? "soldier" : (k == TRANSFER_ITEM ? "item" : "other");
				o["soldierId"] = (k == TRANSFER_SOLDIER && t->getSoldier()) ? t->getSoldier()->getId() : -1;
				o["item"] = (k == TRANSFER_ITEM && t->getItems()) ? t->getItems()->getType() : std::string();
				o["qty"] = t->getQuantity();
				transfersTP.append(o);
				if (k == TRANSFER_SOLDIER) addTP(t->getSoldier(), "transfer");
			}
			for (auto* s : *sgTP->getDeadSoldiers()) addTP(s, "dead");
			resp["transfers"] = transfersTP; resp["soldiers"] = solsTP;
			resp["ok"] = true;
		}
	}
	else if (cmd == "voice_probe")
	{
		// TEST INTROSPECTION ONLY - read-only. soldiers [{id, owner, base, voice}] over every base's roster (getVoiceSetType,
		// "" = none yet); when the save holds a battle (a real one or a base equipment screen's): battle {baseInventory,
		// selectedUnit, selectedSoldier} and units [{id, soldierId (-1 = none), voice (getUnitVoiceSet type, "")}];
		// top (typeid); voiceScreen {open (the top state is SoldierVoiceState), rows [{row, name (cell 0), wx, wy (the
		// row centre in window pixels; visible rows only)}]}.
		SavedGame* sgVP = _game->getSavedGame();
		State* topVP = _game->getStates().empty() ? nullptr : _game->getStates().back();
		const std::string topNameVP = topVP ? typeid(*topVP).name() : "none";
		resp["top"] = topNameVP;
		Json::Value solsVP(Json::arrayValue);
		if (sgVP)
			for (auto* base : *sgVP->getBases())
				for (auto* s : *base->getSoldiers())
				{
					Json::Value o(Json::objectValue);
					o["id"] = s->getId(); o["owner"] = s->getOwnerPlayerId(); o["base"] = base->getName();
					o["voice"] = s->getVoiceSetType();
					solsVP.append(o);
				}
		resp["soldiers"] = solsVP;
		SavedBattleGame* sbVP = sgVP ? sgVP->getSavedBattle() : nullptr;
		if (sbVP)
		{
			Json::Value bVP(Json::objectValue), unitsVP(Json::arrayValue);
			BattleUnit* selVP = sbVP->getSelectedUnit();
			bVP["baseInventory"] = sbVP->isBaseCraftInventory();
			bVP["selectedUnit"] = selVP ? selVP->getId() : -1;
			bVP["selectedSoldier"] = (selVP && selVP->getGeoscapeSoldier()) ? selVP->getGeoscapeSoldier()->getId() : -1;
			for (auto* u : *sbVP->getUnits())
			{
				Json::Value o(Json::objectValue);
				o["id"] = u->getId();
				o["soldierId"] = u->getGeoscapeSoldier() ? u->getGeoscapeSoldier()->getId() : -1;
				o["voice"] = u->getUnitVoiceSet() ? u->getUnitVoiceSet()->getType() : std::string();
				unitsVP.append(o);
			}
			resp["battle"] = bVP; resp["units"] = unitsVP;
		}
		Json::Value vsVP(Json::objectValue);
		vsVP["open"] = topNameVP.find("SoldierVoiceState") != std::string::npos;
		vsVP["rows"] = Json::Value(Json::arrayValue);
		TextList* lstVP = nullptr;
		if (vsVP["open"].asBool())
			for (auto* srf : topVP->getSurfaces())
				if (auto* tl = dynamic_cast<TextList*>(srf)) { lstVP = tl; break; }
		Screen* scrVP = _game->getScreen();
		int lineVP = 0;
		for (int r = 0; lstVP && r <= lstVP->getLastRowIndex(); ++r)
		{
			const int numLines = lstVP->getNumTextLines((size_t)r);
			Json::Value row(Json::objectValue);
			row["row"] = r; row["name"] = lstVP->getCellText((size_t)r, 0);
			if ((size_t)lineVP >= lstVP->getScroll() && (size_t)lineVP < lstVP->getScroll() + lstVP->getVisibleRows())
			{
				double bx = lstVP->getX() + lstVP->getWidth() / 2.0;
				double by = (double)lstVP->getRowY((size_t)r)
					+ 0.5 * ((double)lstVP->getTextHeight((size_t)r) / (double)(numLines > 0 ? numLines : 1));
				row["wx"] = (int)(bx * scrVP->getXScale() + scrVP->getCursorLeftBlackBand());
				row["wy"] = (int)(by * scrVP->getYScale() + scrVP->getCursorTopBlackBand());
			}
			vsVP["rows"].append(row);
			lineVP += (numLines > 0 ? numLines : 1);
		}
		resp["voiceScreen"] = vsVP; resp["ok"] = true;
	}
	else if (cmd == "followup_state")
	{
		// TEST INTROSPECTION
		// ONLY - read-only, public API only. The topmost PromotionsState / CommendationState / CommendationLateState /
		// CannotReequipState on this machine's stack: its first TextList's rows (columns 3 / 2 / 3 / 3, the counts each
		// vanilla setColumns call creates - TextList has no public column-count getter), every cell stripped as
		// debrief_state does plus leading/trailing spaces (CommendationState indents names, :117). CannotReequipState
		// fills its rows in init() (:110-124), the other three in their ctors: read rows only while `isTop`.
		// Reply {ok, state ("" = none), isTop, rows [[cells]], stack [class names, bottom to top]}.
		const auto& statesFU = _game->getStates();
		auto classFU = [](State* s) { return s ? SharedEcon::reportScreenName(s) : std::string("none"); };
		auto stripFU = [](const std::string& in) {
			std::string out;
			for (char c : in)
			{
				if (c != Unicode::TOK_COLOR_FLIP && c != Unicode::TOK_NL_SMALL) out.push_back(c);
			}
			const size_t a = out.find_first_not_of(". ");
			return a == std::string::npos ? std::string() : out.substr(a, out.find_last_not_of(". ") - a + 1);
		};
		State* fu = nullptr;
		size_t colsFU = 0;
		for (auto it = statesFU.rbegin(); it != statesFU.rend() && !fu; ++it)
		{
			if (dynamic_cast<PromotionsState*>(*it)) { fu = *it; colsFU = 3; }
			else if (dynamic_cast<CommendationState*>(*it)) { fu = *it; colsFU = 2; }
			else if (dynamic_cast<CommendationLateState*>(*it)) { fu = *it; colsFU = 3; }
			else if (dynamic_cast<CannotReequipState*>(*it)) { fu = *it; colsFU = 3; }
		}
		Json::Value stackFU(Json::arrayValue), rowsFU(Json::arrayValue);
		for (auto* s : statesFU)
		{
			stackFU.append(classFU(s));
		}
		TextList* listFU = nullptr;
		if (fu)
		{
			for (auto* s : fu->getSurfaces())
			{
				if (auto* tl = dynamic_cast<TextList*>(s))
				{
					listFU = tl;
					break;
				}
			}
		}
		const size_t nRowsFU = listFU ? listFU->getTexts() : 0;
		for (size_t r = 0; r < nRowsFU; ++r)
		{
			Json::Value row(Json::arrayValue);
			for (size_t c = 0; c < colsFU; ++c)
			{
				row.append(stripFU(listFU->getCellText(r, c)));
			}
			rowsFU.append(row);
		}
		resp["state"] = fu ? classFU(fu) : std::string();
		resp["isTop"] = fu != nullptr && !statesFU.empty() && fu == statesFU.back();
		resp["rows"] = rowsFU;
		resp["stack"] = stackFU;
		resp["ok"] = true;
	}
	else if (cmd == "mission_stats_pad")
	{
		// TEST COMMAND ONLY - append {count}
		// (default 1) MissionStatistics to THIS machine's world (id = the list's size, vanilla's rule DebriefingState :607; type
		// "coop_test_pad") and, with {soldierId}, append each new id to that base soldier's diary. Reply {ok, ids, size}.
		SavedGame* sgMP = _game->getSavedGame();
		Soldier* sMP = nullptr;
		if (sgMP)
			for (auto* b : *sgMP->getBases())
				for (auto* s : *b->getSoldiers())
					if (s->getId() == req.get("soldierId", -1).asInt()) sMP = s;
		const int countMP = req.get("count", 1).asInt();
		if (!sgMP)
			resp["error"] = "mission_stats_pad: no saved game";
		else if (countMP < 1 || (req.isMember("soldierId") && !sMP))
			resp["error"] = "mission_stats_pad: bad count or soldier not found";
		else
		{
			Json::Value idsMP(Json::arrayValue);
			for (int i = 0; i < countMP; ++i)
			{
				MissionStatistics* msMP = new MissionStatistics();
				msMP->id = (int)sgMP->getMissionStatistics()->size();
				msMP->type = "coop_test_pad";
				msMP->time = *sgMP->getTime(); // a real date: the diary shows its month by name
				sgMP->getMissionStatistics()->push_back(msMP);
				if (sMP) sMP->getDiary()->getMissionIdList().push_back(msMP->id);
				idsMP.append(msMP->id);
			}
			resp["ids"] = idsMP;
			resp["size"] = (int)sgMP->getMissionStatistics()->size();
			resp["ok"] = true;
		}
	}
	else if (cmd == "prod_fx_probe")
	{
		// TEST INTROSPECTION ONLY - read-only. {base?} (found as open_screen finds it: by name, else
		// the first base with _isForeignBase and _coopIcon false): funds; score (getResearchScores().back(), 0 when empty); ids (the
		// whole getAllIds() map); engineers (getEngineers()), availableEngineers, scientists; stores (the base's whole store
		// map); crafts [{id, type}] in list order; transfers [{hours, kind item|craft|soldier|scientist|engineer, item, qty,
		// soldierId, soldierOwner, soldierName, soldierType, craftType, craftId}] in list order; productions [{name, assigned,
		// amount, timeSpent, produced (getAmountProduced), infinite, fallback, sell}]; top (typeid of the top state).
		SavedGame* sgPF = _game->getSavedGame();
		const std::string basePF = req.get("base", "").asString();
		Base* targetPF = nullptr;
		if (sgPF)
			for (auto* base : *sgPF->getBases())
				if (!targetPF && (basePF.empty() ? (!base->_isForeignBase && !base->_coopIcon) : base->getName() == basePF))
					targetPF = base;
		State* topPF = _game->getStates().empty() ? nullptr : _game->getStates().back();
		resp["top"] = topPF ? typeid(*topPF).name() : "none";
		if (!sgPF || !targetPF)
			resp["error"] = "prod_fx_probe: no saved game or base";
		else
		{
			resp["funds"] = Json::Value::Int64(sgPF->getFunds());
			resp["score"] = sgPF->getResearchScores().empty() ? 0 : sgPF->getResearchScores().back();
			Json::Value idsPF(Json::objectValue), storesPF(Json::objectValue);
			Json::Value craftsPF(Json::arrayValue), transfersPF(Json::arrayValue), prodsPF(Json::arrayValue);
			for (const auto& kv : sgPF->getAllIds()) idsPF[kv.first] = kv.second;
			resp["ids"] = idsPF;
			resp["engineers"] = targetPF->getEngineers();
			resp["availableEngineers"] = targetPF->getAvailableEngineers();
			resp["scientists"] = targetPF->getScientists();
			for (const auto& kv : *targetPF->getStorageItems()->getContents()) storesPF[kv.first->getType()] = kv.second;
			resp["stores"] = storesPF;
			for (auto* c : *targetPF->getCrafts())
			{
				Json::Value o(Json::objectValue);
				o["id"] = c->getId(); o["type"] = c->getRules()->getType();
				craftsPF.append(o);
			}
			resp["crafts"] = craftsPF;
			static const char* const kindsPF[] = { "item", "craft", "soldier", "scientist", "engineer" }; // TransferType order
			for (auto* t : *targetPF->getTransfers())
			{
				Json::Value o(Json::objectValue);
				const TransferType k = t->getType();
				Soldier* s = k == TRANSFER_SOLDIER ? t->getSoldier() : nullptr;
				Craft* c = k == TRANSFER_CRAFT ? t->getCraft() : nullptr;
				o["hours"] = t->getHours();
				o["kind"] = (k >= TRANSFER_ITEM && k <= TRANSFER_ENGINEER) ? kindsPF[(int)k] : "unknown";
				o["item"] = (k == TRANSFER_ITEM && t->getItems()) ? t->getItems()->getType() : std::string();
				o["qty"] = t->getQuantity();
				o["soldierId"] = s ? s->getId() : -1; o["soldierOwner"] = s ? s->getOwnerPlayerId() : -1;
				o["soldierName"] = s ? s->getName() : std::string(); o["soldierType"] = s ? s->getRules()->getType() : std::string();
				o["craftType"] = c ? c->getRules()->getType() : std::string(); o["craftId"] = c ? c->getId() : -1;
				transfersPF.append(o);
			}
			resp["transfers"] = transfersPF;
			for (auto* p : targetPF->getProductions())
			{
				Json::Value o(Json::objectValue);
				o["name"] = p->getRules()->getName(); o["assigned"] = p->getAssignedEngineers(); o["amount"] = p->getAmountTotal();
				o["timeSpent"] = p->getTimeSpent(); o["produced"] = p->getAmountProduced(); o["infinite"] = p->getInfiniteAmount();
				o["fallback"] = p->isFallback(); o["sell"] = p->getSellItems();
				prodsPF.append(o);
			}
			resp["productions"] = prodsPF;
			resp["ok"] = true;
		}
	}
	else if (cmd == "prodwin_probe")
	{
		// TEST INTROSPECTION ONLY - read-only. The top state, if it is a ProductionCompleteState: open;
		// listVisible / listHidden (its one TextList); rows [{name (column 0), qty (column 1), item (the type whose name in this machine's
		// language is column 0, "" if none), cx, cy (row centre in WINDOW pixels, as click_widget)}]; buttons [{text, visible, hidden, cx, cy}]; top.
		State* topPW = _game->getStates().empty() ? nullptr : _game->getStates().back();
		auto* winPW = dynamic_cast<ProductionCompleteState*>(topPW);
		resp["top"] = topPW ? typeid(*topPW).name() : "none";
		resp["open"] = winPW != nullptr;
		Json::Value rowsPW(Json::arrayValue), buttonsPW(Json::arrayValue);
		if (winPW)
		{
			Screen* scrPW = _game->getScreen();
			auto wxPW = [&](double bx) { return (int)(bx * scrPW->getXScale() + scrPW->getCursorLeftBlackBand()); };
			auto wyPW = [&](double by) { return (int)(by * scrPW->getYScale() + scrPW->getCursorTopBlackBand()); };
			std::map<std::string, std::string> typeOfPW;
			for (const auto& t : _game->getMod()->getItemsList())
			{
				const std::string n = _game->getLanguage()->getString(t);
				typeOfPW.emplace(n, t);
			}
			for (auto* s : winPW->getSurfaces())
			{
				if (auto* tb = dynamic_cast<TextButton*>(s))
				{
					Json::Value b(Json::objectValue);
					b["text"] = tb->getText(); b["visible"] = tb->getVisible(); b["hidden"] = tb->getHidden();
					b["cx"] = wxPW(tb->getX() + tb->getWidth() / 2.0); b["cy"] = wyPW(tb->getY() + tb->getHeight() / 2.0);
					buttonsPW.append(b);
				}
				else if (auto* tl = dynamic_cast<TextList*>(s))
				{
					resp["listVisible"] = tl->getVisible(); resp["listHidden"] = tl->getHidden();
					for (size_t r = 0; r < tl->getTexts(); ++r)
					{
						Json::Value o(Json::objectValue);
						const std::string n = tl->getCellText(r, 0);
						const auto it = typeOfPW.find(n);
						o["name"] = n; o["qty"] = std::atoi(tl->getCellText(r, 1).c_str());
						o["item"] = it == typeOfPW.end() ? std::string() : it->second;
						o["cx"] = wxPW(tl->getX() + tl->getWidth() / 2.0); o["cy"] = wyPW(tl->getRowY(r) + tl->getTextHeight(r) / 2.0);
						rowsPW.append(o);
					}
				}
			}
		}
		resp["rows"] = rowsPW;
		resp["buttons"] = buttonsPW;
		resp["ok"] = true;
	}
	else if (cmd == "open_alloc_screen")
	{
		// TEST command - push the REAL AllocateTrainingState {kind: martial} / AllocatePsiTrainingState {psi}
		// on THIS machine; the base as open_screen finds it. The screen inits on the next frame. Reply {ok, baseIndex}.
		const std::string kindOA = req.get("kind", "").asString(), nameOA = req.get("base", "").asString();
		Base* baseOA = nullptr; int biOA = 0;
		if (_game->getSavedGame())
			for (auto* b : *_game->getSavedGame()->getBases())
			{
				if (nameOA.empty() ? (!b->_isForeignBase && !b->_coopIcon) : b->getName() == nameOA) { baseOA = b; break; }
				++biOA;
			}
		if (!baseOA)
			resp["error"] = "open_alloc_screen: base not found";
		else if (kindOA != "martial" && kindOA != "psi")
			resp["error"] = "open_alloc_screen: unknown kind";
		else
		{
			if (kindOA == "martial") _game->pushState(new AllocateTrainingState(baseOA));
			else _game->pushState(new AllocatePsiTrainingState(baseOA));
			resp["baseIndex"] = biOA; resp["ok"] = true;
		}
	}
	else if (cmd == "alloc_screen_probe")
	{
		// TEST INTROSPECTION ONLY - read-only. {base?} (open_screen's rule). `top`; `kind` martial |
		// psi | craft_armor | craft_soldiers | none; `baseIndex`; `rows` [{row, soldierId, status (cell 8 / 3 / 1 / 2), wx, wy
		// (window pixels, the soldier_attr_probe conversion, visible rows)}] of the top state's first TextList. soldierId: the
		// craft screens' harnessDisplayedSoldierIds; martial / psi: the roster's ids if the row count is its size (`listing`
		// roster), else visibleSoldiers' if it is that size (own), else an error reply (0 rows: no error).
		const std::string nameAP = req.get("base", "").asString();
		Base* baseAP = nullptr; int biAP = 0;
		if (_game->getSavedGame())
			for (auto* b : *_game->getSavedGame()->getBases())
			{
				if (nameAP.empty() ? (!b->_isForeignBase && !b->_coopIcon) : b->getName() == nameAP) { baseAP = b; break; }
				++biAP;
			}
		State* topAP = _game->getStates().empty() ? nullptr : _game->getStates().back();
		resp["top"] = topAP ? typeid(*topAP).name() : "none";
		std::string kindAP = "none";
		size_t colAP = 0;
		std::vector<int> idsAP;
		if (auto* caAP = dynamic_cast<CraftArmorState*>(topAP)) { kindAP = "craft_armor"; colAP = 1; idsAP = caAP->harnessDisplayedSoldierIds(); }
		else if (auto* csAP = dynamic_cast<CraftSoldiersState*>(topAP)) { kindAP = "craft_soldiers"; colAP = 2; idsAP = csAP->harnessDisplayedSoldierIds(); }
		else if (dynamic_cast<AllocateTrainingState*>(topAP)) { kindAP = "martial"; colAP = 8; }
		else if (dynamic_cast<AllocatePsiTrainingState*>(topAP)) { kindAP = "psi"; colAP = 3; }
		TextList* lstAP = nullptr;
		if (kindAP != "none")
			for (auto* srf : topAP->getSurfaces())
				if (auto* tl = dynamic_cast<TextList*>(srf)) { lstAP = tl; break; }
		const size_t nAP = lstAP ? lstAP->getTexts() : 0;
		resp["kind"] = kindAP;
		resp["baseIndex"] = baseAP ? biAP : -1;
		bool matchAP = true;
		if ((kindAP == "martial" || kindAP == "psi") && nAP > 0)
		{
			std::vector<Soldier*> listAP;
			if (baseAP && nAP == baseAP->getSoldiers()->size()) { listAP = *baseAP->getSoldiers(); resp["listing"] = "roster"; }
			else if (baseAP && nAP == SharedEcon::visibleSoldiers(_game, baseAP).size()) { listAP = SharedEcon::visibleSoldiers(_game, baseAP); resp["listing"] = "own"; }
			else matchAP = false;
			for (auto* s : listAP) idsAP.push_back(s->getId());
		}
		Json::Value rowsAP(Json::arrayValue);
		Screen* scrAP = _game->getScreen();
		int lineAP = 0;
		for (size_t r = 0; r < nAP; ++r)
		{
			const int numLines = lstAP->getNumTextLines(r);
			Json::Value row(Json::objectValue);
			row["row"] = (Json::Int)r; row["soldierId"] = r < idsAP.size() ? idsAP[r] : -1;
			row["status"] = lstAP->getCellText(r, colAP);
			if ((size_t)lineAP >= lstAP->getScroll() && (size_t)lineAP < lstAP->getScroll() + lstAP->getVisibleRows())
			{
				double bx = lstAP->getX() + lstAP->getWidth() / 2.0;
				double by = (double)lstAP->getRowY(r) + 0.5 * ((double)lstAP->getTextHeight(r) / (double)(numLines > 0 ? numLines : 1));
				row["wx"] = (int)(bx * scrAP->getXScale() + scrAP->getCursorLeftBlackBand());
				row["wy"] = (int)(by * scrAP->getYScale() + scrAP->getCursorTopBlackBand());
			}
			rowsAP.append(row);
			lineAP += (numLines > 0 ? numLines : 1);
		}
		resp["rows"] = rowsAP;
		if (!matchAP) resp["error"] = "rows match neither list"; else resp["ok"] = true;
	}
	else if (cmd == "set_soldier_recovery")
	{
		// TEST command - STAGING on THIS machine only (both machines, client first): soldier {soldierId}
		// (every base, index order) -> setWoundRecovery({days}) (isWounded for days > 0). Reply {ok, recovery} (read back).
		const int idWR = req.get("soldierId", -1).asInt();
		Soldier* sWR = nullptr;
		if (_game->getSavedGame())
			for (auto* base : *_game->getSavedGame()->getBases())
				for (auto* s : *base->getSoldiers())
					if (!sWR && s->getId() == idWR) sWR = s;
		if (!sWR)
			resp["error"] = "set_soldier_recovery: soldier not found";
		else
		{
			sWR->setWoundRecovery(req.get("days", 0).asInt());
			resp["recovery"] = sWR->getWoundRecoveryInt(); resp["ok"] = true;
		}
	}
	else if (cmd == "soldier_record")
	{
		// TEST INTROSPECTION
		// ONLY - read-only. Every soldier of this machine's world whose id == {id} (or, without `id`, whose raw name ==
		// {name}), searched in the bases in index order, their incoming transfers, then the dead list. Response {ok, count,
		// records: [{where base|transfer|dead, baseIndex (-1 dead), id, name, coopName, owner, coop, craftId, coopCraft,
		// coopCraftType, rank, rankString, missions, kills, stuns, recovery, healthMissing, manaMissing, improvement,
		// psiStrImprovement, currentStats, initialStats, dead, death null | {year, month, day, hour, minute, cause},
		// diary {missionIdList, missions [{id, found, type, region, success}] (each id resolved against this world's
		// mission statistics), killList [{mission, turn, rank, race, weapon, status, faction}], commendations [{type,
		// noun, level, isNew}]}}]}.
		SavedGame* sgSR = _game->getSavedGame();
		const bool byId = req.isMember("id");
		const int wantId = req.get("id", -1).asInt();
		const std::string wantName = req.get("name", "").asString();
		if (!sgSR)
			resp["error"] = "soldier_record: no saved game";
		else if (!byId && wantName.empty())
			resp["error"] = "soldier_record: give id or name";
		else
		{
			auto stats = [](const UnitStats* u) {
				Json::Value o(Json::objectValue);
				o["tu"] = u->tu; o["stamina"] = u->stamina; o["health"] = u->health; o["bravery"] = u->bravery;
				o["reactions"] = u->reactions; o["firing"] = u->firing; o["throwing"] = u->throwing;
				o["strength"] = u->strength; o["psiStrength"] = u->psiStrength; o["psiSkill"] = u->psiSkill;
				o["melee"] = u->melee; o["mana"] = u->mana;
				return o;
			};
			Json::Value records(Json::arrayValue);
			auto add = [&](Soldier* s, const char* where, int baseIndex) {
				if (!s || (byId ? s->getId() != wantId : s->getName() != wantName))
					return;
				Json::Value r(Json::objectValue);
				r["where"] = where; r["baseIndex"] = baseIndex; r["id"] = s->getId(); r["name"] = s->getName();
				r["coopName"] = s->getCoopName(); r["owner"] = s->getOwnerPlayerId(); r["coop"] = s->getCoop();
				r["craftId"] = s->getCraft() ? s->getCraft()->getId() : -1;
				r["coopCraft"] = s->getCoopCraft(); r["coopCraftType"] = s->getCoopCraftType();
				r["rank"] = (int)s->getRank(); r["rankString"] = s->getRankString();
				r["missions"] = s->getMissions(); r["kills"] = s->getKills(); r["stuns"] = s->getStuns();
				r["recovery"] = s->getWoundRecoveryInt(); r["healthMissing"] = s->getHealthMissing();
				r["manaMissing"] = s->getManaMissing(); r["improvement"] = s->getImprovement();
				r["psiStrImprovement"] = s->getPsiStrImprovement();
				r["currentStats"] = stats(s->getCurrentStats()); r["initialStats"] = stats(s->getInitStats());
				r["dead"] = (s->getDeath() != nullptr);
				r["armor"] = s->getArmor() ? s->getArmor()->getType() : "";
				// coop: the soldier's mod script tags {name: value as saved}, read
				// back from its own Soldier::save YAML (`tags`; absent when every tag is 0 -> {}). TEST INTROSPECTION, read-only.
				Json::Value tagsSR(Json::objectValue);
				{
					YAML::YamlRootNodeWriter twSR;
					twSR.setAsMap();
					s->save(twSR["soldier"], _game->getMod()->getScriptGlobal());
					YAML::YamlRootNodeReader trSR(twSR.emit(), "soldier_record_tags");
					if (const YAML::YamlNodeReader& tSR = trSR["soldier"]["tags"])
						for (const YAML::YamlNodeReader& tag : tSR.children())
							tagsSR[tag.readKey<std::string>()] = tag.readVal<std::string>();
				}
				r["tags"] = tagsSR;
				Json::Value death;
				if (const SoldierDeath* d = s->getDeath())
				{
					const GameTime* t = d->getTime();
					death["year"] = t->getYear(); death["month"] = t->getMonth(); death["day"] = t->getDay();
					death["hour"] = t->getHour(); death["minute"] = t->getMinute(); death["cause"] = (d->getCause() != nullptr);
				}
				r["death"] = death;
				Json::Value diary(Json::objectValue), ids(Json::arrayValue), missions(Json::arrayValue);
				Json::Value kills(Json::arrayValue), comms(Json::arrayValue);
				for (int mid : s->getDiary()->getMissionIdList())
				{
					ids.append(mid);
					Json::Value m(Json::objectValue);
					m["id"] = mid; m["found"] = false;
					for (const MissionStatistics* ms : *sgSR->getMissionStatistics())
						if (ms->id == mid)
						{ m["found"] = true; m["type"] = ms->type; m["region"] = ms->region; m["success"] = ms->success; break; }
					missions.append(m);
				}
				for (const BattleUnitKills* k : s->getDiary()->getKills())
				{
					Json::Value kj(Json::objectValue);
					kj["mission"] = k->mission; kj["turn"] = k->turn; kj["rank"] = k->rank; kj["race"] = k->race;
					kj["weapon"] = k->weapon; kj["status"] = (int)k->status; kj["faction"] = (int)k->faction;
					kills.append(kj);
				}
				for (const SoldierCommendations* c : *s->getDiary()->getSoldierCommendations())
				{
					Json::Value cj(Json::objectValue);
					cj["type"] = c->getType(); cj["noun"] = c->getNoun(); cj["level"] = c->getDecorationLevelInt();
					cj["isNew"] = c->isNew();
					comms.append(cj);
				}
				diary["missionIdList"] = ids; diary["missions"] = missions; diary["killList"] = kills;
				diary["commendations"] = comms;
				diary["ufosShotDown"] = s->getDiary()->getUfosShotDown();
				diary["ufosDamage"] = s->getDiary()->getUfosDamage();
				diary["monthsService"] = s->getDiary()->getMonthsService();
				r["diary"] = diary;
				records.append(r);
			};
			int bi = 0;
			for (auto* b : *sgSR->getBases())
			{
				for (auto* s : *b->getSoldiers()) add(s, "base", bi);
				for (auto* t : *b->getTransfers()) add(t->getSoldier(), "transfer", bi);
				++bi;
			}
			for (auto* s : *sgSR->getDeadSoldiers()) add(s, "dead", -1);
			resp["count"] = (int)records.size();
			resp["records"] = records;
			resp["ok"] = true;
		}
	}
	else if (cmd == "sel_state")
	{
		// TEST INTROSPECTION ONLY -
		// read-only. THIS machine's shared selection store (the host's truth / a replica's mirror):
		// {ok, localSeat, keys: {"<screen>|<variant>|<baseIdx>|<extra>": {rows, editors, edits, rev, viewers}}}.
		resp["localSeat"] = connectionTCP::localSeat();
		resp["keys"] = SharedEcon::selectionSnapshot();
		resp["ok"] = true;
	}
	else if (cmd == "set_autosell")
	{
		// TEST-ONLY world write on THIS machine - SavedGame::setAutosell(item,
		// on), the mark vanilla's page-3 Sell pre-fills from (SellState :279). Run it on both machines, client first, so the
		// two worlds stay equal. Reply {ok, item, autosell: getAutosell(item)} (false while the local oxceAutoSell is off).
		const std::string itemAS = req.get("item", "").asString();
		const RuleItem* ruleAS = _game->getMod()->getItem(itemAS, false);
		if (!_game->getSavedGame())
		{
			resp["error"] = "set_autosell: no saved game";
		}
		else if (!ruleAS)
		{
			resp["error"] = "set_autosell: unknown item " + itemAS;
		}
		else
		{
			_game->getSavedGame()->setAutosell(ruleAS, req.get("on", false).asBool());
			resp["item"] = itemAS;
			resp["autosell"] = _game->getSavedGame()->getAutosell(ruleAS);
			resp["ok"] = true;
		}
	}
	else if (cmd == "screen_push")
	{
		// TEST command. Pushes the REAL
		// screen a player opens from the basescape, so its init() runs on the next frame (ScreenRefresh and the shared
		// selection bind there, unlike the sell / containment / shared_transfer test commands): {screen: "transfer_base"} =
		// BasescapeState :686's new TransferBaseState(base, nullptr) (then screen_pick_base); {screen: "containment"} =
		// BasescapeState :904's new ManageAlienContainmentState(base, prisonType, OPT_GEOSCAPE) (a facility tile, no
		// caption). {base: index, default 0; prisonType: default 0}. Reply {ok, screen, base, prisonType}.
		SavedGame* sgSP = _game->getSavedGame();
		const std::string screenSP = req.get("screen", "").asString();
		const int baseSP = req.get("base", 0).asInt();
		const int prisonSP = req.get("prisonType", 0).asInt();
		const int nSP = sgSP ? (int)sgSP->getBases()->size() : 0;
		if (!sgSP)
			resp["error"] = "screen_push: no saved game";
		else if (baseSP < 0 || baseSP >= nSP)
			resp["error"] = "screen_push: bad base index";
		else if (screenSP == "transfer_base")
			_game->pushState(new TransferBaseState((*sgSP->getBases())[baseSP], nullptr));
		else if (screenSP == "containment")
			_game->pushState(new ManageAlienContainmentState((*sgSP->getBases())[baseSP], prisonSP, OPT_GEOSCAPE));
		else
			resp["error"] = "screen_push: unknown screen " + screenSP;
		// {screen: "cannot_reequip", base, missing: [{item, qty, craft}]} = vanilla's own
		// push (CraftEquipmentState :1230): new CannotReequipState(missing sorted by listOrder, base); rows fill in its init().
		if (screenSP == "cannot_reequip" && sgSP && baseSP >= 0 && baseSP < nSP)
		{
			std::vector<ReequipStat> missingSP;
			for (const auto& m : req["missing"])
			{
				const RuleItem* riSP = _game->getMod()->getItem(m.get("item", "").asString(), false);
				missingSP.push_back({ m.get("item", "").asString(), m.get("qty", 0).asInt(), m.get("craft", "").asString(), riSP ? riSP->getListOrder() : 0 });
			}
			std::sort(missingSP.begin(), missingSP.end(), [](const ReequipStat& a, const ReequipStat& b) { return a.listOrder < b.listOrder; });
			resp.removeMember("error"); _game->pushState(new CannotReequipState(missingSP, (*sgSP->getBases())[baseSP]));
		}
		if (!resp.isMember("error"))
		{
			resp["screen"] = screenSP;
			resp["base"] = baseSP;
			resp["prisonType"] = prisonSP;
			resp["ok"] = true;
		}
	}
	else if (cmd == "geo_event_probe")
	{
		// TEST INTROSPECTION ONLY - read-only. {names[], items[], tail}: `eventStates` (count on the
		// stack), `event` (the top-most GeoscapeEventState or null: `picks` = coopPicks, `texts` = coopTexts, `place` = what
		// THIS machine renders from the picks), then the world parts an event touches.
		SavedGame* sgGE = _game->getSavedGame();
		Language* langGE = _game->getLanguage();
		int countGE = 0; GeoscapeEventState* topGE = nullptr;
		for (auto* st : _game->getStates())
			if (auto* g = dynamic_cast<GeoscapeEventState*>(st)) { ++countGE; topGE = g; }
		resp["eventStates"] = countGE; resp["event"] = Json::Value(Json::nullValue);
		resp["pendingWindows"] = SharedEcon::pendingEventWindows(); // the replica's queued windows
		if (topGE)
		{
			const CoopEventPicks pk = topGE->coopPicks();
			const std::vector<std::string> tx = topGE->coopTexts();
			Json::Value ev(Json::objectValue), picks(Json::objectValue), texts(Json::objectValue), prows(Json::arrayValue), trows(Json::arrayValue);
			for (const auto& r : pk.rows) { Json::Value a(Json::arrayValue); a.append(r.first); a.append(r.second); prows.append(a); }
			picks["region"] = pk.region; picks["city"] = pk.city; picks["rows"] = prows; picks["research"] = pk.research; picks["bonus"] = pk.bonus;
			texts["title"] = tx.size() > 0 ? tx[0] : std::string(); texts["message"] = tx.size() > 1 ? tx[1] : std::string();
			for (size_t i = 2; i + 1 < tx.size(); i += 2) { Json::Value a(Json::arrayValue); a.append(tx[i]); a.append(tx[i + 1]); trows.append(a); }
			texts["rows"] = trows;
			RuleRegion* rrGE = pk.region.empty() ? nullptr : _game->getMod()->getRegion(pk.region, false);
			const bool cityGE = rrGE && pk.city >= 0 && pk.city < (int)rrGE->getCities()->size();
			ev["place"] = cityGE ? rrGE->getCities()->at(pk.city)->getName(langGE) : (pk.region.empty() ? std::string() : std::string(langGE->getString(pk.region)));
			ev["picks"] = picks; ev["texts"] = texts;
			resp["event"] = ev;
		}
		if (!sgGE || sgGE->getBases()->empty())
			resp["error"] = "geo_event_probe: no world";
		else
		{
			Base* hqGE = sgGE->getBases()->front();
			Json::Value hq(Json::objectValue), trs(Json::arrayValue), crs(Json::arrayValue), craftItems(Json::objectValue), stores(Json::objectValue);
			for (auto* t : *hqGE->getTransfers())
			{
				Soldier* s = t->getType() == TRANSFER_SOLDIER ? t->getSoldier() : nullptr;
				Craft* c = t->getType() == TRANSFER_CRAFT ? t->getCraft() : nullptr;
				Json::Value j(Json::objectValue);
				j["type"] = (int)t->getType(); j["rule"] = transferRuleName(t); j["qty"] = t->getQuantity(); j["hours"] = t->getHours();
				j["soldierId"] = s ? s->getId() : -1; j["soldierName"] = s ? s->getName() : std::string(); j["craftId"] = c ? c->getId() : -1;
				trs.append(j);
			}
			for (auto* c : *hqGE->getCrafts())
			{ Json::Value j(Json::objectValue); j["id"] = c->getId(); j["type"] = c->getRules()->getType(); j["status"] = c->getStatus(); crs.append(j); }
			hq["transfers"] = trs; hq["crafts"] = crs; resp["hq"] = hq;
			for (auto* b : *sgGE->getBases())
			{
				for (const auto& it : req["items"]) stores[b->getName(langGE)][it.asString()] = b->getStorageItems()->getItem(it.asString());
				for (auto* c : *b->getCrafts())
					for (const auto& it : req["items"]) craftItems[c->getRules()->getType() + "#" + std::to_string(c->getId())][it.asString()] = c->getItems()->getItem(it.asString());
			}
			resp["craftItems"] = craftItems; resp["stores"] = stores;
			Json::Value resGE(Json::objectValue), diary(Json::objectValue), dtail(Json::arrayValue), regs(Json::objectValue), ids(Json::objectValue);
			for (const auto& n : req["names"])
			{
				const RuleResearch* rr = _game->getMod()->getResearch(n.asString(), false);
				Json::Value& e = resGE[n.asString()];
				e["researched"] = sgGE->isResearchedByName(n.asString(), false); e["status"] = sgGE->getResearchRuleStatus(n.asString());
				e["popped"] = rr ? sgGE->wasResearchPopped(rr) : false;
			}
			resp["research"] = resGE;
			const auto& di = sgGE->getResearchDiary();
			const size_t tailGE = (size_t)std::max(0, req.get("tail", 8).asInt());
			for (size_t i = di.size() > tailGE ? di.size() - tailGE : 0; i < di.size(); ++i)
			{
				Json::Value e(Json::objectValue);
				e["name"] = di[i]->research ? di[i]->research->getName() : std::string();
				e["sourceType"] = (int)di[i]->source.type; e["sourceName"] = di[i]->source.name;
				dtail.append(e);
			}
			diary["size"] = (int)di.size(); diary["tail"] = dtail; resp["diary"] = diary;
			for (auto* rg : *sgGE->getRegions())
				regs[rg->getRules()->getType()] = rg->getActivityXcom().empty() ? 0 : rg->getActivityXcom().back();
			resp["regions"] = regs;
			resp["researchScore"] = sgGE->getResearchScores().empty() ? 0 : sgGE->getResearchScores().back();
			{ Json::Value rsGE(Json::arrayValue); for (int v : sgGE->getResearchScores()) rsGE.append(v); resp["researchScores"] = rsGE; } // every month, oldest first
			for (const auto& kv : sgGE->getAllIds()) ids[kv.first] = kv.second;
			resp["ids"] = ids;
			resp["ok"] = true;
		}
	}
	else if (cmd == "coop_file_info")
	{
		// (has_coop_file reports presence only.) TEST INTROSPECTION
		// ONLY - read-only. One in-memory coop blob in the map hasCoopFile() reads (the host's map on the host, the
		// client's on a client): {key}.
		// Response {ok, key, present, bytes, fnv1a64 (16 hex digits of the blob's FNV-1a 64 hash; "" when absent)}.
		std::string key = req.get("key", "").asString();
		if (key.empty())
			resp["error"] = "coop_file_info: give key";
		else
		{
			bool present = false;
			std::uint64_t h = 1469598103934665603ULL;
			std::size_t bytes = 0;
			{
				std::lock_guard<std::mutex> lock(connectionTCP::coopFilesMutex);
				const auto& files = connectionTCP::getServerOwner() ? connectionTCP::coopFilesHost : connectionTCP::coopFilesClient;
				auto it = files.find(key);
				if (it != files.end())
				{
					present = true;
					bytes = it->second.size();
					for (unsigned char ch : it->second) { h ^= ch; h *= 1099511628211ULL; }
				}
			}
			char hex[17];
			snprintf(hex, sizeof(hex), "%016llx", (unsigned long long)h);
			resp["key"] = key;
			resp["present"] = present;
			resp["bytes"] = (Json::UInt64)bytes;
			resp["fnv1a64"] = present ? std::string(hex) : std::string();
			resp["ok"] = true;
		}
	}
	else if (cmd == "defer_intents")
	{
		// TEST-ONLY STOPGAP (delete once real network
		// latency/loss can be injected another way). HOST test command: hold the next {count} incoming bt_intent
		// messages for {ms} before dispatching them normally.
		//
		// This is the ONLY way to make the client's intent timeout deterministic. It
		// produces a genuinely UNANSWERED intent (so the client's 10 s timer really
		// runs out), and then a genuinely LATE answer on the wire afterwards - so
		// the "a late bt_ack/bt_deny is PERMANENTLY IGNORED while a late
		// bt_action_end still applies" half of the rule is testable too, rather
		// than asserted against a message that was never sent.
		if (!isCoopBattle())
		{
			resp["error"] = "defer_intents: not in an active coop battle";
		}
		else
		{
			const std::uint32_t ms = req.get("ms", 0u).asUInt();
			const int count = req.get("count", 1).asInt();
			CoopArbiter::requestDeferIntents(ms, count);
			resp["ok"] = true;
			resp["ms"] = ms;
			resp["count"] = count;
		}
	}
	// ----- reveal (fog of war) probes -----
	else if (cmd == "reveal_state")
	{
		// Read-only: how many tiles this machine currently has discovered per
		// part, plus (host only) whether anything is still unpublished. The
		// per-part counts are what a joint reveal-parity assert compares;
		// `unpublished` is what proves the quiescent flush is idempotent
		// (false once it has run, without having to infer it from seq numbers).
		SavedGame* sg = _game->getSavedGame();
		SavedBattleGame* bg = sg ? sg->getSavedBattle() : nullptr;
		if (!bg)
		{
			resp["error"] = "reveal_state: no live battle";
		}
		else
		{
			int floor = 0, west = 0, north = 0;
			int discoveredVoid = 0;
			const int n = bg->getMapSizeXYZ();
			for (int i = 0; i < n; ++i)
			{
				Tile* t = bg->getTile(i);
				if (!t) continue;
				const bool f = t->isDiscovered(O_FLOOR);
				const bool w = t->isDiscovered(O_WESTWALL);
				const bool nw = t->isDiscovered(O_NORTHWALL);
				if (f) ++floor;
				if (w) ++west;
				if (nw) ++north;
				// THE MEASUREMENT. Player-side
				// fog on a tile that is Tile::isVoid() on BOTH machines is hashed
				// by NOTHING: SavedBattleGame::save skips void tiles
				// (SavedBattleGame.cpp:568-579) so those bits never reach binTiles
				// and therefore never reach the saveBlob bucket, and no other
				// bucket hashes fog at all. Whether that hole is POPULATED in a
				// live battle could not be settled from source; this counter
				// settles it, and it is why assert_reveal_parity's aggregate
				// census exists and must never be deleted as "redundant with the
				// hash".
				if ((f || w || nw) && t->isVoid()) ++discoveredVoid;
			}
			resp["mapSizeXYZ"] = n;
			// Unchanged top-level keys: the PLAYER-side set, read from the RAW
			// vanilla bits. This probe must keep
			// reporting the raw bits and must never be routed through the fog
			// read-switch, or it could no longer prove "both sides sets equal".
			resp["floor"] = floor;
			resp["westwall"] = west;
			resp["northwall"] = north;
			resp["discoveredVoid"] = discoveredVoid;
			// TEST-ONLY, read-only:
			// {bits: true} adds the PLAYER-side explored map as hex, two characters per tile in linear
			// tile-index order (1 = west wall, 2 = north wall, 4 = floor: CoopFog.h's byte), so a
			// hotseat test compares the two players' maps tile by tile.
			if (req.get("bits", false).asBool())
			{
				static const char hexDigits[] = "0123456789abcdef";
				std::string bitsHex;
				bitsHex.reserve((size_t)n * 2);
				for (int i = 0; i < n; ++i)
				{
					Tile* t = bg->getTile(i);
					const int b = !t ? 0 : ((t->isDiscovered(O_WESTWALL) ? 1 : 0)
						| (t->isDiscovered(O_NORTHWALL) ? 2 : 0) | (t->isDiscovered(O_FLOOR) ? 4 : 0));
					bitsHex.push_back(hexDigits[(b >> 4) & 15]);
					bitsHex.push_back(hexDigits[b & 15]);
				}
				resp["playerBits"] = bitsHex;
			}

			// The same census PER SIDE, so a test can
			// assert both machines hold the SAME two sets rather than one merged
			// number. `player` mirrors the three keys above by construction.
			Json::Value player(Json::objectValue);
			player["floor"] = floor;
			player["westwall"] = west;
			player["northwall"] = north;
			resp["player"] = player;

			int hf = 0, hw = 0, hn = 0;
			CoopFog::census(hf, hw, hn);
			Json::Value hostile(Json::objectValue);
			hostile["allocated"] = CoopFog::allocated();
			hostile["size"] = CoopFog::size();
			hostile["floor"] = hf;
			hostile["westwall"] = hw;
			hostile["northwall"] = hn;
			resp["hostile"] = hostile;

			// The POLARITY of the selection-FOV gate on THIS
			// machine, reported so a test can prove the guard directly instead of
			// only inferring it from behaviour. TRUE inside an active co-op battle
			// (a selection change authors no shared fog); FALSE in single player,
			// which is what "SP stays bit-identical" means concretely.
			resp["coopSuppressSelectionFov"] = coopSuppressSelectionTileFov();

			const bool hostSim = coopBattleAuthority().hostSim.load();
			resp["hostSim"] = hostSim;
			// Host-only concept: the published bitmaps exist solely on the
			// authoring side. Reporting them on a client would just say "true"
			// forever (its mirrors are empty by construction). `unpublished` now
			// means EITHER side; the two per-side keys break it down.
			resp["unpublished"] = hostSim ? CoopReveal::hasUnpublished(bg) : false;
			resp["unpublishedPlayer"] = hostSim
				? CoopReveal::hasUnpublishedSide(bg, CoopFog::Side::Player) : false;
			resp["unpublishedHostile"] = hostSim
				? CoopReveal::hasUnpublishedSide(bg, CoopFog::Side::Hostile) : false;
			resp["ok"] = true;
		}
	}
	else if (cmd == "reveal_drop")
	{
		// TEST-ONLY one-shot: the HOST computes and PUBLISHES its next reveal delta
		// but does not attach it, so the client is permanently missing those
		// bits. With the binTiles fog mask removed (SharedEcon.cpp) that is a
		// real, hash-visible divergence - which is the whole point of the
		// unmask. Harmless (silently cleared at teardown) if nothing follows.
		CoopReveal::requestDropNextDelta();
		resp["ok"] = true;
	}
	else if (cmd == "reveal_base")
	{
		// TEST-ONLY one-shot: the HOST's next quiescent flush ships an ABSOLUTE
		// `base` restate instead of a sparse `add`. With
		// {"bad_n":true} it advertises a deliberately wrong n, which the client
		// must treat as a DESYNC - freeze + bt_desync + bundle + banner - and
		// never partially apply.
		// {"side":"hostile"} restates the OTHER set. An absent
		// side, or "player", keeps the player-side behaviour byte for byte.
		CoopFog::Side side = CoopFog::Side::Player;
		if (!CoopFog::sideFromString(req.get("side", "").asString(), side))
		{
			resp["error"] = "reveal_base: unknown side";
			return true;
		}
		CoopReveal::requestBaseRestate(req.get("bad_n", false).asBool(), side);
		resp["side"] = CoopFog::sideName(side);
		resp["ok"] = true;
	}
	else if (cmd == "reveal_hostile_pass")
	{
		// TEST-ONLY: force the coop-only HOSTILE-side FOV pass on
		// the HOST, right now. The pass is otherwise dirty-tracked - it only
		// re-sweeps an alien that moved or turned - so without this test command a
		// fixture that never runs an alien turn could not make the hostile set
		// grow at a chosen moment, and a proof that "an action reveals for BOTH
		// sides" would have no way to arrange its premise.
		// {"force":false} exercises the dirty-tracked path instead.
		SavedGame* sg = _game->getSavedGame();
		SavedBattleGame* bg = sg ? sg->getSavedBattle() : nullptr;
		if (!bg)
		{
			resp["error"] = "reveal_hostile_pass: no live battle";
		}
		else if (req.get("holdUntilSideChange", false).asBool())
		{
			CoopFog::holdSweepsUntilSideChange(); // unforced hostile sweeps wait for the next side change
			resp["held"] = true;
			resp["ok"] = true;
		}
		else if (req.get("arm", false).asBool() || req.get("republish", false).asBool())
		{
			// Deferred forms, both consumed by the NEXT emit rather than now, so
			// that an ACTION's own envelope is what carries the result:
			//   arm       - run a FORCED hostile sweep at the emit choke;
			//   republish - forget what the hostile side has already published, so
			//               its whole live set is pending again.
			// `republish` is the one a fixture with no alien turn needs: there is
			// no way to make an alien MOVE, so a forced re-sweep
			// of an unmoved alien discovers nothing new and the delta would be
			// empty. Forgetting the published mirror changes no live state on
			// either machine (reveal is monotone - the client re-applies bits it
			// already holds) and leaves every hash bucket exactly where it was.
			if (req.get("arm", false).asBool())
				CoopFog::armForcedPass();
			if (req.get("republish", false).asBool())
				CoopReveal::armRepublish(CoopFog::Side::Hostile);
			resp["armed"] = req.get("arm", false).asBool();
			resp["republished"] = req.get("republish", false).asBool();
			resp["ok"] = true;
		}
		else
		{
			resp["discovered"] = CoopFog::authorHostilePass(bg, req.get("force", true).asBool());
			int hu = 0, hc = 0, hs = 0;
			CoopFog::lastPassStats(hu, hc, hs);
			resp["hostileUnits"] = hu;
			resp["candidates"] = hc;
			resp["swept"] = hs;
			int hf = 0, hw = 0, hn = 0;
			CoopFog::census(hf, hw, hn);
			resp["floor"] = hf;
			resp["westwall"] = hw;
			resp["northwall"] = hn;
			resp["unpublishedHostile"] =
				CoopReveal::hasUnpublishedSide(bg, CoopFog::Side::Hostile);
			resp["ok"] = true;
		}
	}
	else if (cmd == "toggle_probe")
	{
		// TEST INTROSPECTION ONLY - read-only. `bases` = every base in list order: {index, name, detectionChance,
		// facilities [{x, y, type, buildTime, mind (isMindShield), disabled}], crafts [{id, type, status, weapons [{slot, type,
		// disabled, ammo, ammoMax, rearming (isRearming)}]}]}; an empty weapon slot is type "". Reply {ok, bases}.
		Json::Value basesTP(Json::arrayValue);
		if (_game->getSavedGame())
			for (size_t b = 0; b < _game->getSavedGame()->getBases()->size(); ++b)
			{
				Base* base = _game->getSavedGame()->getBases()->at(b);
				Json::Value jb, facsTP(Json::arrayValue), craftsTP(Json::arrayValue);
				jb["index"] = (Json::Int)b; jb["name"] = base->getName();
				jb["detectionChance"] = (Json::UInt)base->getDetectionChance();
				for (auto* f : *base->getFacilities())
				{
					Json::Value jf;
					jf["x"] = f->getX(); jf["y"] = f->getY(); jf["type"] = f->getRules()->getType();
					jf["buildTime"] = f->getBuildTime(); jf["mind"] = f->getRules()->isMindShield(); jf["disabled"] = f->getDisabled();
					facsTP.append(jf);
				}
				for (auto* c : *base->getCrafts())
				{
					Json::Value jc, wsTP(Json::arrayValue);
					jc["id"] = c->getId(); jc["type"] = c->getRules()->getType(); jc["status"] = c->getStatus();
					for (size_t s = 0; s < c->getWeapons()->size(); ++s)
					{
						CraftWeapon* w = c->getWeapons()->at(s);
						Json::Value jw;
						jw["slot"] = (Json::Int)s; jw["type"] = w ? w->getRules()->getType() : std::string();
						jw["disabled"] = w && w->isDisabled(); jw["ammo"] = w ? w->getAmmo() : 0;
						jw["ammoMax"] = w ? w->getRules()->getAmmoMax() : 0; jw["rearming"] = w && w->isRearming();
						wsTP.append(jw);
					}
					jc["weapons"] = wsTP;
					craftsTP.append(jc);
				}
				jb["facilities"] = facsTP; jb["crafts"] = craftsTP;
				basesTP.append(jb);
			}
		resp["bases"] = basesTP;
		resp["ok"] = true;
	}
	else if (cmd == "set_toggle_state")
	{
		// TEST command - STAGING on THIS machine only (both machines, client first); the flag only (no checkup,
		// no command). {kind: "facility", x, y, disabled, base?} (the base as open_screen finds it; the facility at (x, y)) or
		// {kind: "weapon", craftId, craftType, slot, disabled} (the craft by (type, id) over every base). Reply {ok, disabled}.
		const std::string kindTS = req.get("kind", "").asString(), baseTS = req.get("base", "").asString();
		const bool disTS = req.get("disabled", false).asBool();
		SavedGame* sgTS = _game->getSavedGame();
		BaseFacility* facTS = nullptr; CraftWeapon* wTS = nullptr;
		if (sgTS && kindTS == "facility")
		{
			Base* targetTS = nullptr;
			for (auto* base : *sgTS->getBases())
				if (baseTS.empty() ? (!base->_isForeignBase && !base->_coopIcon) : base->getName() == baseTS) { targetTS = base; break; }
			if (targetTS)
				for (auto* f : *targetTS->getFacilities())
					if (f->getX() == req.get("x", -1).asInt() && f->getY() == req.get("y", -1).asInt()) { facTS = f; break; }
		}
		else if (sgTS && kindTS == "weapon")
		{
			const int idTS = req.get("craftId", -1).asInt(), slotTS = req.get("slot", -1).asInt();
			const std::string typeTS = req.get("craftType", "").asString();
			for (auto* base : *sgTS->getBases())
				for (auto* c : *base->getCrafts())
					if (!wTS && c->getId() == idTS && c->getRules()->getType() == typeTS
						&& slotTS >= 0 && slotTS < (int)c->getWeapons()->size())
						wTS = c->getWeapons()->at(slotTS);
		}
		if (kindTS != "facility" && kindTS != "weapon")
			resp["error"] = "set_toggle_state: unknown kind";
		else if (facTS)
		{
			facTS->setDisabled(disTS);
			resp["disabled"] = facTS->getDisabled(); resp["ok"] = true;
		}
		else if (wTS)
		{
			wTS->setDisabled(disTS);
			resp["disabled"] = wTS->isDisabled(); resp["ok"] = true;
		}
		else
			resp["error"] = "set_toggle_state: " + kindTS + " not found";
	}
	else if (cmd == "open_craft_info")
	{
		// TEST command - push the REAL CraftInfoState for the craft {craftId, craftType} on THIS machine (at the
		// named {base}, else every base in order; _isForeignBase / _coopIcon bases skipped). The screen inits on the next frame and
		// is a POPUP window: wait until list_widgets shows its icons not hidden before a click. Reply {ok, baseIndex, index}.
		const int idOC = req.get("craftId", -1).asInt();
		const std::string typeOC = req.get("craftType", "").asString(), baseOC = req.get("base", "").asString();
		Base* targetOC = nullptr; size_t idxOC = 0; int biOC = -1;
		if (_game->getSavedGame())
			for (size_t b = 0; b < _game->getSavedGame()->getBases()->size() && !targetOC; ++b)
			{
				Base* base = _game->getSavedGame()->getBases()->at(b);
				if (base->_isForeignBase || base->_coopIcon) continue;
				if (!baseOC.empty() && base->getName() != baseOC) continue;
				auto* crafts = base->getCrafts();
				for (size_t i = 0; i < crafts->size(); ++i)
					if (crafts->at(i)->getId() == idOC && crafts->at(i)->getRules()->getType() == typeOC)
					{ targetOC = base; idxOC = i; biOC = (int)b; break; }
			}
		if (!targetOC)
			resp["error"] = "open_craft_info: craft not found";
		else
		{
			_game->pushState(new CraftInfoState(targetOC, idxOC));
			resp["baseIndex"] = biOC; resp["index"] = (Json::Int)idxOC; resp["ok"] = true;
		}
	}
	else if (cmd == "screen_pixels")
	{
		// Test-only,
		// read-only, never forwarded. Placed here rather than beside
		// "screenshot" in execute() - that function is at MSVC's C1061
		// nesting limit. Reads the back buffer's 8-bit palette indices for
		// the requested rect, row-major, clipped to the surface, plus the
		// mode the LAST EXECUTED CoopBattleUi::coopGrayBottomBar() pass
		// stored (the pump runs at the top of the frame loop and
		// reads the previously completed frame, so `mode` and `pixels`
		// describe the same frame). Safe against a machine parked in
		// BriefingState or any other pre-battle state - it touches only
		// _game->getScreen(), never the battle/battlescape state.
		SDL_Surface* surface = _game->getScreen()->getSurface();
		if (!surface)
		{
			resp["error"] = "screen_pixels: no live screen surface";
		}
		else
		{
			const int rx = req.get("x", 0).asInt();
			const int ry = req.get("y", 0).asInt();
			const int rw = req.get("w", 0).asInt();
			const int rh = req.get("h", 0).asInt();
			const int x0 = std::max(0, rx);
			const int y0 = std::max(0, ry);
			const int x1 = std::min((int)surface->w, rx + rw);
			const int y1 = std::min((int)surface->h, ry + rh);

			Json::Value pixels(Json::arrayValue);
			if (surface->format->BitsPerPixel == 8 && x1 > x0 && y1 > y0)
			{
				const bool mustLock = SDL_MUSTLOCK(surface) != 0;
				if (mustLock)
					SDL_LockSurface(surface);
				const Uint8* base = static_cast<const Uint8*>(surface->pixels);
				for (int py = y0; py < y1; ++py)
				{
					const Uint8* row = base + (std::size_t)py * surface->pitch;
					for (int px = x0; px < x1; ++px)
						pixels.append(row[px]);
				}
				if (mustLock)
					SDL_UnlockSurface(surface);
			}
			resp["pixels"] = pixels;
			resp["mode"] = CoopBattleUi::coopGrayBottomBarMode();
			resp["ok"] = true;
		}
	}
	else if (cmd == "battle_camera_center")
	{
		// Test-only, camera-only,
		// read by the harness on THIS machine, never forwarded, nothing emitted.
		// Centres this machine's battlescape camera on tile {x,y,z} through
		// vanilla's own Camera::centerOnPosition(pos, false) - the same call
		// map_tile_click_pos makes when it re-centres - which also sets the view
		// level to z (Camera.cpp: _mapOffset.z = _center.z). No game state is
		// touched. Reports the camera centre and view level after the call, and
		// the base screen and icon-panel sizes the click probe searches within
		// (read-only). A tile outside the map is refused and nothing changes.
		SavedGame* sgCC = _game->getSavedGame();
		SavedBattleGame* bgCC = sgCC ? sgCC->getSavedBattle() : nullptr;
		BattlescapeState* bsCC = (bgCC && connectionTCP::isBattlescapeStateLive(bgCC->getBattleState()))
			? bgCC->getBattleState() : nullptr; // a screen still on the state stack only
		const Position posCC(req.get("x", -1).asInt(), req.get("y", -1).asInt(), req.get("z", -1).asInt());
		if (!bsCC)
		{
			resp["error"] = "battle_camera_center: no BattlescapeState";
		}
		else if (!bgCC->getTile(posCC))
		{
			resp["error"] = "battle_camera_center: tile out of bounds";
		}
		else
		{
			Camera* camCC = bsCC->getMap()->getCamera();
			camCC->centerOnPosition(posCC, false);
			const Position cCC = camCC->getCenterPosition();
			resp["centerX"] = cCC.x;
			resp["centerY"] = cCC.y;
			resp["centerZ"] = cCC.z;
			resp["viewLevel"] = camCC->getViewLevel();
			resp["baseW"] = Options::baseXResolution;
			resp["baseH"] = Options::baseYResolution;
			resp["iconW"] = bsCC->getMap()->getIconWidth();
			resp["iconH"] = bsCC->getMap()->getIconHeight();
			resp["ok"] = true;
		}
	}
	else if (cmd == "path_probe")
	{
		// Test-only, READ-ONLY, answered by
		// THIS machine to the harness, never forwarded, nothing emitted. Runs
		// vanilla's Pathfinding::calculate for unit {unit} from its current
		// tile to tile {x,y,z} with BAM_NORMAL (the plain walk click's own move
		// type, BattlescapeGame.cpp:2138) and reports {reachable, steps,
		// tuCost} plus the tile the path ends on (calculate may lower or raise
		// the requested z; `reachable` = a non-empty path that ends ON the
		// requested tile). The search runs on a PRIVATE Pathfinding instance
		// built on this battle, so the live pathfinder's path, preview and
		// unit pointer are never touched; the private path is then cleared
		// (abortPath) and the instance dropped. Pathfinding::calculate /
		// bresenhamPath / aStarPath / getTUCost only READ the unit (getters)
		// and the tiles (getTile / isBlocked); they write only the private
		// instance's own _path, _nodes, _totalTUCost, _unit and _strafeMove,
		// and Pathfinding.cpp has no RNG call - so no unit, tile or map state
		// changes and no RNG draw.
		SavedGame* sgPP = _game->getSavedGame();
		SavedBattleGame* bgPP = sgPP ? sgPP->getSavedBattle() : nullptr;
		const int unitIdPP = req.get("unit", -1).asInt();
		const Position posPP(req.get("x", -1).asInt(), req.get("y", -1).asInt(), req.get("z", -1).asInt());
		BattleUnit* unitPP = nullptr;
		if (bgPP)
		{
			for (auto* u : *bgPP->getUnits())
			{
				if (u->getId() == unitIdPP) { unitPP = u; break; }
			}
		}
		if (!bgPP)
		{
			resp["error"] = "path_probe: no live battle";
		}
		else if (!unitPP || unitPP->isOut())
		{
			resp["error"] = "path_probe: no live unit id " + std::to_string(unitIdPP);
		}
		else if (!bgPP->getTile(posPP))
		{
			resp["error"] = "path_probe: tile out of bounds";
		}
		else
		{
			Pathfinding probePP(bgPP);
			probePP.calculate(unitPP, posPP, BAM_NORMAL);
			const std::vector<int>& pathPP = probePP.getPath();
			Position endPP = unitPP->getPosition();
			for (int dirPP : pathPP)
			{
				Position stepPP;
				Pathfinding::directionToVector(dirPP, &stepPP);
				endPP = endPP + stepPP;
			}
			const int stepsPP = (int)pathPP.size();
			resp["steps"] = stepsPP;
			resp["tuCost"] = probePP.getTotalTUCost();
			resp["endX"] = endPP.x;
			resp["endY"] = endPP.y;
			resp["endZ"] = endPP.z;
			resp["reachable"] = stepsPP > 0 && endPP == posPP;
			probePP.abortPath();
			resp["ok"] = true;
		}
	}
	else if (cmd == "field_poke" || cmd == "synced_census") // one branch, no new arm (C1061; the corrupt_next_blob branch's shape)
	{
		// See coopFieldPoke() above.
		SavedGame* sgFP = _game->getSavedGame();
		SavedBattleGame* bgFP = sgFP ? sgFP->getSavedBattle() : nullptr;
		if (!bgFP)
			resp["error"] = "field_poke: no live battle";
		else if (cmd == "synced_census")
			coopSyncedCensus(_game->getMod(), bgFP, resp); // (TEST-ONLY, read-only)
		else
			coopFieldPoke(_game->getMod(), bgFP, req, resp);
	}
	else if (cmd == "inventory_move")
	{
		// The base-screen test command; see coopTestBaseInventoryMove() above.
		coopTestBaseInventoryMove(_game, req, resp);
	}
	else if (cmd == "inventory_unload")
	{
		// The base-screen test command; see coopTestBaseInventoryUnload() above.
		coopTestBaseInventoryUnload(_game, req, resp);
	}
	else if (cmd == "soldier_layouts")
	{
		// TEST-ONLY, read-only - every
		// soldier of a base (`base` = its name; default the first own base) in roster order with its whole gear record:
		// the equipment layout, the personal layout and the personal layout's armor ("" = none). Each layout item
		// {type, slot, x, y, fuse, fixed, ammo: [the loaded ammo types]} in stored order (the equip_layouts shape).
		auto layoutJson = [](const std::vector<EquipmentLayoutItem*>& layout)
		{
			Json::Value arr(Json::arrayValue);
			for (const auto* li : layout)
			{
				Json::Value j(Json::objectValue);
				j["type"] = li->getItemType() ? li->getItemType()->getType() : std::string();
				j["slot"] = li->getSlot() ? li->getSlot()->getId() : std::string();
				j["x"] = li->getSlotX();
				j["y"] = li->getSlotY();
				j["fuse"] = li->getFuseTimer();
				j["fixed"] = li->isFixed();
				Json::Value am(Json::arrayValue);
				for (int s = 0; s < RuleItem::AmmoSlotMax; ++s)
					if (const RuleItem* a = li->getAmmoItemForSlot(s)) am.append(a->getType());
				j["ammo"] = am;
				arr.append(j);
			}
			return arr;
		};
		const std::string slBase = req.get("base", "").asString();
		Base* slTarget = nullptr;
		if (_game->getSavedGame())
			for (auto* b : *_game->getSavedGame()->getBases())
				if (slBase.empty() ? (!b->_isForeignBase && !b->_coopIcon) : b->getName() == slBase) { slTarget = b; break; }
		if (!slTarget)
		{
			resp["error"] = "soldier_layouts: base not found";
			return true;
		}
		Json::Value slSoldiers(Json::arrayValue);
		for (auto* s : *slTarget->getSoldiers())
		{
			Json::Value j(Json::objectValue);
			j["id"] = s->getId();
			j["name"] = s->getName();
			j["owner"] = s->getOwnerPlayerId();
			j["craftId"] = s->getCraft() ? s->getCraft()->getId() : -1;
			j["layout"] = layoutJson(*s->getEquipmentLayout());
			j["personal"] = layoutJson(*s->getPersonalEquipmentLayout());
			j["personalArmor"] = s->getPersonalEquipmentArmor() ? s->getPersonalEquipmentArmor()->getType() : std::string();
			slSoldiers.append(j);
		}
		resp["base"] = slTarget->getName();
		resp["soldiers"] = slSoldiers;
		resp["ok"] = true;
	}
	else if (cmd == "base_screen_op") { coopTestBaseScreenOp(_game, req, resp); }
	else if (cmd == "open_select_destination") { coopTestOpenSelectDestination(_game, req, resp); }
	else if (cmd == "throw_next_rx") // coop: TEST-ONLY, either machine
	{
		// {state ("" = any), backHidden (default false)}: the next message the receive loop handles is marked and throws in the
		// loop's try, and so does every retry of it. One-shot arm; inert unless armed. Response {ok, armed}.
		const std::string rxState = req.get("state", "").asString();
		const bool rxBackHidden = req.get("backHidden", false).asBool();
		coopTestThrowNextRxArm(rxState, rxBackHidden, req.get("seat", 0).asInt());
		Log(LOG_INFO) << "[coop-test] throw_next_rx: armed (state '" << rxState << "', backHidden " << (rxBackHidden ? 1 : 0) << ")";
		resp["armed"] = true;
		resp["ok"] = true;
	}

	return true;
}

/**
 * The saved equipment templates of @a save: every soldier layout slot and
 * craft loadout slot that holds anything, with its name, armor, item counts
 * and (layouts) one "type@slot:x,y" entry per item with its ammo, fuse and
 * fixed flag, so two sets can be compared exactly.
 */
static void describeEquipmentTemplates(SavedGame* save, Json::Value& out)
{
	Json::Value layouts(Json::arrayValue);
	for (int j = 0; j < Options::oxceMaxEquipmentLayoutTemplates; ++j)
	{
		const std::vector<EquipmentLayoutItem*>* items = save->getGlobalEquipmentLayout(j);
		const std::string& name = save->getGlobalEquipmentLayoutName(j);
		const std::string& armor = save->getGlobalEquipmentLayoutArmor(j);
		if (items->empty() && name.empty() && armor.empty())
			continue;
		Json::Value slot;
		slot["index"] = j;
		slot["name"] = name;
		slot["armor"] = armor;
		Json::Value counts(Json::objectValue);
		std::vector<std::string> entries;
		for (const EquipmentLayoutItem* item : *items)
		{
			const std::string type = item->getItemType()->getType();
			counts[type] = counts.get(type, 0).asInt() + 1;
			std::string entry = type + "@" + item->getSlot()->getId() + ":"
				+ std::to_string(item->getSlotX()) + "," + std::to_string(item->getSlotY());
			for (int a = 0; a < RuleItem::AmmoSlotMax; ++a)
				if (item->getAmmoItemForSlot(a))
					entry += "+" + std::to_string(a) + ":" + item->getAmmoItemForSlot(a)->getType();
			if (item->getFuseTimer() >= 0)
				entry += " fuse " + std::to_string(item->getFuseTimer());
			if (item->isFixed())
				entry += " fixed";
			entries.push_back(entry);
		}
		std::sort(entries.begin(), entries.end());
		Json::Value list(Json::arrayValue);
		for (const std::string& entry : entries)
			list.append(entry);
		slot["items"] = counts;
		slot["entries"] = list;
		layouts.append(slot);
	}
	Json::Value crafts(Json::arrayValue);
	for (int j = 0; j < SavedGame::MAX_CRAFT_LOADOUT_TEMPLATES; ++j)
	{
		const ItemContainer* contents = save->getGlobalCraftLoadout(j);
		const std::string& name = save->getGlobalCraftLoadoutName(j);
		Json::Value counts(Json::objectValue);
		for (const auto& entry : *contents->getContents())
			if (entry.first && entry.second > 0)
				counts[entry.first->getType()] = entry.second;
		if (counts.empty() && name.empty())
			continue;
		Json::Value slot;
		slot["index"] = j;
		slot["name"] = name;
		slot["items"] = counts;
		crafts.append(slot);
	}
	out["layouts"] = layouts;
	out["crafts"] = crafts;
}

/**
 * Own-cursor colour hooks, a further sub-dispatcher for the same C1061 reason as the others. TEST-ONLY.
 *  cursor_colours  read-only: whether a partner is connected, this machine's seat, the palette the top screen set
 *                  (matched against the standard palettes; positions 224-239 are a screen's own background block and
 *                  are not compared), the four outline colours the cursor has drawn and its last pixel, and the
 *                  FPS counter's colour.
 *  open_graphs     pushes the Graphs screen.
 *  open_article    {id} pushes that Ufopaedia article through Ufopaedia::openArticle (only an available one opens).
 *  month_scores    read-only: this machine's score points of every month it keeps, oldest month first: the research
 *                  scores, the X-COM and alien activity of every region and country, each player's own faction scores.
 *                  globeScore is the number the debug display shows instead of the funds, averageRating the one the
 *                  Statistics screen shows.
 * Returns true if @a cmd was one of ours.
 */
bool TestServer::executeCursorColours(const std::string& cmd, const Json::Value& req, Json::Value& resp)
{
	if (cmd == "cursor_colours")
	{
		const CoopRole role = connectionTCP::session.role;
		const bool host = role == CoopRole::Host;
		const bool client = role == CoopRole::Client;
		resp["role"] = host ? "host" : client ? "client" : "none";
		resp["clientInLobby"] = connectionTCP::session.clientInLobby;
		resp["coopStatic"] = connectionTCP::getCoopStatic();
		// a partner is connected: the host has an attached client, a client is connected to its host
		resp["live"] = CoopPlayerColours::sessionLive();
		resp["localSeat"] = connectionTCP::localSeat();

		State* top = _game->getStates().empty() ? nullptr : _game->getStates().back();
		resp["top"] = top ? typeid(*top).name() : "";
		std::string family = "custom";
		if (top)
		{
			const char* names[] = { "PAL_GEOSCAPE", "PAL_BASESCAPE", "PAL_GRAPHS", "PAL_UFOPAEDIA", "PAL_BATTLEPEDIA",
				"PAL_BATTLESCAPE" };
			const SDL_Color* own = top->getPalette();
			for (const char* name : names)
			{
				const SDL_Color* standard = _game->getMod()->getPalette(name)->getColors();
				bool same = true;
				for (int i = 0; i < 256 && same; ++i)
				{
					if (i >= Palette::backPos && i < Palette::backPos + 16)
						continue;
					same = own[i].r == standard[i].r && own[i].g == standard[i].g && own[i].b == standard[i].b;
				}
				if (same)
				{
					family = name;
					break;
				}
			}
		}
		resp["family"] = family;

		// Cursor::draw draws outline i from (i, 2 * i) down and along the diagonal, so that pixel holds the outline's
		// colour; the pixel at (4, 8) is drawn last.
		Cursor* cursor = _game->getCursor();
		Json::Value shades(Json::arrayValue);
		for (int i = 0; i < 4; ++i)
			shades.append((int)cursor->getPixel(i, 2 * i));
		resp["shades"] = shades;
		resp["lastPixel"] = (int)cursor->getPixel(4, 8);
		resp["fpsColor"] = (int)_game->getFpsCounter()->getColor();
		resp["ok"] = true;
		return true;
	}
	if (cmd == "open_graphs")
	{
		_game->pushState(new GraphsState());
		resp["ok"] = true;
		return true;
	}
	if (cmd == "month_scores")
	{
		SavedGame* save = _game->getSavedGame();
		if (!save)
		{
			resp["error"] = "no save loaded";
			return true;
		}
		auto list = [](const std::vector<int>& values)
		{
			Json::Value out(Json::arrayValue);
			for (int v : values) out.append(v);
			return out;
		};
		auto sum = [](const std::vector<int>& values)
		{
			int total = 0;
			for (int v : values) total += v;
			return total;
		};
		Json::Value regions(Json::objectValue), countries(Json::objectValue), factions(Json::objectValue);
		int total = sum(save->getResearchScores());
		for (auto* region : *save->getRegions())
		{
			Json::Value& r = regions[region->getRules()->getType()];
			r["xcom"] = list(region->getActivityXcom());
			r["alien"] = list(region->getActivityAlien());
			total += sum(region->getActivityXcom()) - sum(region->getActivityAlien());
		}
		for (auto* country : *save->getCountries())
		{
			Json::Value& c = countries[country->getRules()->getType()];
			c["xcom"] = list(country->getActivityXcom());
			c["alien"] = list(country->getActivityAlien());
		}
		for (const auto& player : save->getSeparateCampaign().getPlayers())
			factions[player.first] = list(player.second.factionScores);
		resp["monthsPassed"] = save->getMonthsPassed();
		resp["month"] = save->getTime()->getMonth();
		resp["day"] = save->getTime()->getDay();
		resp["hour"] = save->getTime()->getHour();
		resp["minute"] = save->getTime()->getMinute();
		resp["research"] = list(save->getResearchScores());
		resp["regions"] = regions;
		resp["countries"] = countries;
		resp["factions"] = factions;
		resp["globeScore"] = save->getCurrentScore(save->getMonthsPassed() + 1);
		resp["averageRating"] = save->getResearchScores().empty() ? 0 : total / (int)save->getResearchScores().size();
		resp["ok"] = true;
		return true;
	}
	if (cmd == "open_article")
	{
		const std::string id = req.get("id", "").asString();
		const size_t before = _game->getStates().size();
		if (!_game->getSavedGame())
			resp["error"] = "no save loaded";
		else
		{
			Ufopaedia::openArticle(_game, id);
			if (_game->getStates().size() > before)
				resp["ok"] = true;
			else
				resp["error"] = "article not available: " + id;
		}
		return true;
	}
	return false;
}

/**
 * Geoscape ally-marker hook, a further sub-dispatcher for the same C1061 reason as the others. TEST-ONLY.
 *  peer_marks  read-only: for each of the twelve buttons with '+' markers of the geoscape on the stack (the six speed
 *              buttons, 5 Secs to 1 Day, then the six toolbar buttons, Intercept to Funding) the text of its marks, whether
 *              they are visible and every colour in their drawn surfaces, shownSeats = the players whose marks stand there
 *              and seatColours = the colours of each one's mark; the partner's reported speed button and screen, how long ago its last
 *              time packet came, and this machine's own selected speed.
 * Returns true if @a cmd was ours.
 */
bool TestServer::executePeerMarks(const std::string& cmd, const Json::Value& req, Json::Value& resp)
{
	if (cmd != "peer_marks")
		return false;
	GeoscapeState* geo = findState<GeoscapeState>(_game);
	State* top = _game->getStates().empty() ? nullptr : _game->getStates().back();
	resp["top"] = top ? typeid(*top).name() : "";
	if (!geo)
	{
		resp["error"] = "peer_marks: no GeoscapeState on the stack";
		return true;
	}
	Json::Value marks(Json::arrayValue);
	for (int i = 0; i < 12; ++i)
	{
		Json::Value m(Json::objectValue);
		m["index"] = i;
		m["button"] = i < 6 ? "speed" : "screen";
		m["shownSeats"] = Json::Value(Json::arrayValue);
		for (int seat : CoopPlayers::others())
			if (geo->getPeerButton(seat) == i)
				m["shownSeats"].append(seat);
		std::string text;
		bool visible = true;
		bool used[256] = {};
		m["seatColours"] = Json::Value(Json::arrayValue);
		for (Text* mark : geo->getPeerMarkers(i))
		{
			bool usedHere[256] = {};
			text += mark->getText();
			visible = visible && mark->getVisible();
			for (int y = 0; y < mark->getHeight(); ++y)
				for (int x = 0; x < mark->getWidth(); ++x)
					used[mark->getPixel(x, y)] = usedHere[mark->getPixel(x, y)] = true;
			Json::Value colours(Json::arrayValue);
			for (int c = 1; c < 256; ++c)
				if (usedHere[c])
					colours.append(c);
			m["seatColours"].append(colours);
		}
		m["text"] = text;
		m["visible"] = visible;
		Json::Value positions(Json::arrayValue);
		for (int c = 1; c < 256; ++c)
			if (used[c])
				positions.append(c);
		m["positions"] = positions;
		marks.append(m);
	}
	resp["marks"] = marks;
	connectionTCP* coop = _game->getCoopMod();
	resp["peerSpeed"] = coop ? coop->peerTimeSpeedId : std::string();
	resp["peerScreen"] = coop ? coop->peerFocusScreen.load() : -1;
	resp["peerAgeMs"] = coop ? (Json::UInt)(SDL_GetTicks() - coop->lastPeerTimePacketMs.load()) : 0u;
	resp["speedIndex"] = geo->getTimeSpeedIndex();
	resp["ok"] = true;
	return true;
}

/// coop: what the answers of several players add up to (vote_rule), without a vote.
/// rows: [{rule: "firstYes" | "allYes" | "majority", answers: [-1 none, 0 NO, 1 YES, one per player]}]
bool TestServer::executeVoteRule(const std::string& cmd, const Json::Value& req, Json::Value& resp)
{
	if (cmd != "vote_rule")
		return false;
	Json::Value results(Json::arrayValue);
	for (const Json::Value& row : req["rows"])
	{
		const std::string name = row.get("rule", "").asString();
		const CoopVoteRule::Rule rule = name == "firstYes" ? CoopVoteRule::Rule::FirstYes
			: name == "allYes" ? CoopVoteRule::Rule::AllYes : CoopVoteRule::Rule::Majority;
		CoopVoteRule::Ballot ballot;
		for (const Json::Value& answer : row["answers"])
			ballot.voters.push_back(CoopVoteRule::Voter{ static_cast<int>(ballot.voters.size()), answer.asInt() });
		const CoopVoteRule::Result result = ballot.result(rule);
		results.append(result == CoopVoteRule::Result::Yes ? "yes" : result == CoopVoteRule::Result::No ? "no" : "open");
	}
	resp["results"] = results;
	resp["ok"] = true;
	return true;
}

/// coop: the line of the players who wait to order (order_line), without a battle.
/// steps: [["wait", seat] | ["leave", seat] | ["pass", free, ms] | ["may", seat]], results: the line after a wait or leave,
/// the seat whose turn begins after a pass (-1 = none begins), true or false after a may.
bool TestServer::executeOrderLine(const std::string& cmd, const Json::Value& req, Json::Value& resp)
{
	if (cmd != "order_line")
		return false;
	CoopOrderLine line;
	Json::Value results(Json::arrayValue);
	for (const Json::Value& step : req["steps"])
	{
		const std::string what = step[0u].asString();
		if (what == "pass")
			results.append(line.pass(step[1u].asBool(), step[2u].asUInt()) ? line.first() : -1);
		else if (what == "may")
			results.append(line.mayOrder(step[1u].asInt()));
		else
		{
			if (what == "wait")
				line.wait(step[1u].asInt());
			else
				line.leave(step[1u].asInt());
			Json::Value seats(Json::arrayValue);
			for (int seat : line.seats())
				seats.append(seat);
			results.append(seats);
		}
	}
	resp["results"] = results;
	resp["ok"] = true;
	return true;
}

/**
 * Geoscape clock rule hook, a further sub-dispatcher for the same C1061 reason as the others. TEST-ONLY.
 *  clock_rule_players  read-only, needs no game: how many 5 second steps the clock moves for each row of "rows". A row holds the
 *              host's speed button (host, 0 to 5) and the other players (players: speed, screen, away, hold, dogfightStops,
 *              ageMs, as in CoopClockRule::Player; what is left out is a player on the geoscape who was heard from just
 *              now). Returns steps, one number per row.
 *  month_players_model  read-only, needs no game: players P1, P2, ... of the "factions" given. "finished": the players
 *              whose faction has won ("waiting": the others then wait for their finale). Returns asked, for each of
 *              "months" the players whose conditions the scripts read, in order. With "actor", the player who ran a
 *              mission, got an event and a marker: history, what each player's scripts then count (runs, event,
 *              othersMarkers) and whether the actor's mission is that player's too (mission).
 * Returns true if @a cmd was ours.
 */
bool TestServer::executeClockRule(const std::string& cmd, const Json::Value& req, Json::Value& resp)
{
	if (cmd == "month_players_model")
	{
		SeparateEcon::CampaignData model;
		std::vector<std::string> names;
		for (const Json::Value& faction : req["factions"])
		{
			names.push_back("P" + std::to_string(names.size() + 1));
			model.ensurePlayers(names);
			model.setFaction(names.back(), faction.asString());
		}
		for (const Json::Value& seat : req["finished"])
			model.completePlayerFaction(names.at(seat.asUInt()));
		if (req.get("waiting", false).asBool())
			model.queueUnfinishedFactionRechecks(names);
		resp["asked"] = Json::Value(Json::arrayValue);
		for (int month = 0; month < req.get("months", 1).asInt(); ++month)
		{
			Json::Value asked(Json::arrayValue);
			for (const std::string& name : model.monthPlayers(names))
				asked.append(name);
			resp["asked"].append(asked);
		}
		if (req.isMember("actor"))
		{
			const std::string actor = names.at(req["actor"].asUInt());
			model.addMissionRun(actor, "RUN");
			model.addGeneratedEvent(actor, "EVENT");
			model.addMissionMarker(actor, "MARKER");
			for (const std::string& name : names)
			{
				Json::Value& seen = resp["history"][name];
				seen["runs"] = model.getMissionRuns(name, "RUN");
				seen["event"] = model.wasEventGenerated(name, "EVENT");
				seen["othersMarkers"] = model.getOtherPlayersMissionMarkers(name, "MARKER");
				seen["mission"] = model.isSameFaction(name, actor);
			}
		}
		resp["ok"] = true;
		return true;
	}
	if (cmd != "clock_rule_players")
		return false;
	Json::Value steps(Json::arrayValue);
	for (const Json::Value& row : req["rows"])
	{
		std::vector<CoopClockRule::Player> players;
		for (const Json::Value& p : row["players"])
		{
			CoopClockRule::Player player;
			player.speed = p.get("speed", -1).asInt();
			player.screen = p.get("screen", -1).asInt();
			player.away = p.get("away", false).asBool();
			player.hold = p.get("hold", false).asBool();
			player.dogfightStops = p.get("dogfightStops", false).asBool();
			player.ageMs = p.get("ageMs", 0).asUInt();
			players.push_back(player);
		}
		steps.append(CoopClockRule::step(row.get("host", 0).asInt(), players));
	}
	resp["steps"] = steps;
	resp["ok"] = true;
	return true;
}

/**
 * Campaign player list hook, a further sub-dispatcher for the same C1061 reason as the others. TEST-ONLY.
 *  campaign_roster {names}  this machine's campaign lists these players from now on, the host first, as a campaign with
 *                           that many players does. In a Separate campaign a new player gets a profile and a wallet. The
 *                           added players have no game of their own: nobody answers for them. Send it to every machine.
 *                           Without names a pure read.
 * Returns true if @a cmd was ours.
 */
bool TestServer::executeCampaignRoster(const std::string& cmd, const Json::Value& req, Json::Value& resp)
{
	if (cmd != "campaign_roster")
		return false;
	SavedGame* save = _game->getSavedGame();
	if (!save || !save->isCoopSave())
	{
		resp["error"] = "campaign_roster: no co-op campaign";
		return true;
	}
	if (req.isMember("names"))
	{
		std::vector<std::string> names;
		for (const Json::Value& name : req["names"])
			names.push_back(name.asString());
		save->setCoopPlayers(names);
	}
	resp["names"] = Json::Value(Json::arrayValue);
	for (const std::string& name : save->getCoopPlayers())
		resp["names"].append(name);
	resp["localSeat"] = connectionTCP::localSeat();
	resp["ok"] = true;
	return true;
}

namespace
{

/// The alien missions of a world, the mission of each UFO, and what is wrong with them.
Json::Value missionLinks(SavedGame& save)
{
	Json::Value links(Json::objectValue), missions(Json::arrayValue), ufos(Json::arrayValue), faults(Json::arrayValue);
	std::map<int, int> numbers;
	for (const AlienMission* mission : save.getAlienMissions())
	{
		Json::Value m;
		m["id"] = mission->getId();
		m["type"] = mission->getRules().getType();
		missions.append(m);
		if (++numbers[mission->getId()] == 2)
			faults.append("several missions have the number " + std::to_string(mission->getId()));
	}
	for (const Ufo* ufo : *save.getUfos())
	{
		Json::Value u;
		u["uniqueId"] = ufo->getUniqueId();
		u["type"] = ufo->getRules()->getType();
		const AlienMission* mission = ufo->getMission();
		const auto& all = save.getAlienMissions();
		if (mission && std::find(all.begin(), all.end(), mission) == all.end()) // it is gone: do not look into it
			faults.append("the mission of UFO " + std::to_string(ufo->getUniqueId()) + " is not in the list");
		else if (mission)
		{
			u["mission"] = mission->getId();
			u["missionType"] = mission->getRules().getType();
		}
		ufos.append(u);
	}
	links["missions"] = missions;
	links["ufos"] = ufos;
	links["faults"] = faults;
	return links;
}

}

/**
 * Alien mission report, a further sub-dispatcher for the same C1061 reason as the others. TEST-ONLY.
 *  mission_links  read-only: missions [{id, type}], ufos [{uniqueId, type, mission, missionType}] and faults: two missions
 *                 with one number, a UFO whose mission is not in the list. With a file name in @a saved: the world is saved
 *                 there, and "loaded" is the same report of that file, loaded into a world that is thrown away.
 * Returns true if @a cmd was ours.
 */
bool TestServer::executeMissionLinks(const std::string& cmd, const Json::Value& req, Json::Value& resp)
{
	if (cmd != "mission_links")
		return false;
	SavedGame* save = _game->getSavedGame();
	if (!save)
	{
		resp["error"] = "mission_links: no world";
		return true;
	}
	resp = missionLinks(*save);
	const std::string file = req.get("saved", "").asString();
	if (!file.empty())
	{
		save->save(file, _game->getMod());
		SavedGame loaded;
		loaded.load(file, _game->getMod(), _game->getLanguage());
		resp["loaded"] = missionLinks(loaded);
	}
	resp["ok"] = true;
	return true;
}

/**
 * Geoscape cursor hook, a further sub-dispatcher for the same C1061 reason as the others. TEST-ONLY.
 *  geo_cursors  read-only: the cursor snapshots this machine sent, received and dropped; the last one sent; per partner
 *               seat the newest one received and its age in ms; what this machine's own mouse maps to now (the
 *               sender's own mapping), with the mouse, the window scale and the globe and side panel rects it was
 *               measured in.
 * Returns true if @a cmd was ours.
 */
bool TestServer::executeGeoCursors(const std::string& cmd, const Json::Value& req, Json::Value& resp)
{
	if (cmd != "geo_cursors")
		return false;
	const Json::Value probe = CoopGeoCursor::probe(_game);
	for (const std::string& key : probe.getMemberNames())
		resp[key] = probe[key];
	return true;
}

/**
 * Partner geoscape cursor drawing hook, a further sub-dispatcher for the same C1061 reason as the others. TEST-ONLY.
 *  geo_cursor_marks  read-only: what this machine drew for each partner seat's cursor in the last frame of its globe
 *                    screens (none, the point with its circle, the far-side arrow, the off-planet arrow or the arrow at
 *                    the globe area's edge; where; the name; the palette positions of each element), with the globe's
 *                    view it was drawn from.
 * Returns true if @a cmd was ours.
 */
bool TestServer::executeGeoCursorMarks(const std::string& cmd, const Json::Value& req, Json::Value& resp)
{
	if (cmd != "geo_cursor_marks")
		return false;
	const Json::Value probe = CoopGeoCursor::drawProbe(_game);
	for (const std::string& key : probe.getMemberNames())
		resp[key] = probe[key];
	return true;
}

/**
 * First base placement hook, a further sub-dispatcher for the same C1061 reason as the others. TEST-ONLY.
 *  site_watch  read-only: what this machine shows while the first base of a new campaign is placed. top: the top
 *              screen's class. watch: the second player's watch screen (CoopSiteWatchState) on the stack: open, and the
 *              text of its strip. popup: the top screen when it holds a text field, as the base name pop-up does: open,
 *              its class, its title, the field's text and rect, whether the field has the keyboard focus, and whether
 *              an OK button shows (okVisible: a visible TextButton). hover: the geoscape globe's new-base radar circles:
 *              on, lon, lat (radians). radarLines: the globe radar lines option. monthsPassed, funds: the world this
 *              machine holds, as geo_state reports them, read in the same frame as the watch strip (a world load
 *              replaces the world and closes the watch screen in one frame, so separate geo_state and site_watch
 *              calls can straddle it).
 * Returns true if @a cmd was ours.
 */
bool TestServer::executeSiteWatch(const std::string& cmd, const Json::Value& req, Json::Value& resp)
{
	if (cmd != "site_watch")
		return false;
	const std::list<State*>& states = _game->getStates();
	State* top = states.empty() ? nullptr : states.back();
	resp["top"] = top ? typeid(*top).name() : "";

	Json::Value watch(Json::objectValue);
	watch["open"] = false;
	for (State* state : states)
	{
		if (!dynamic_cast<CoopSiteWatchState*>(state))
			continue;
		watch["open"] = true;
		for (Surface* surface : state->getSurfaces())
		{
			if (Text* text = dynamic_cast<Text*>(surface))
			{
				watch["text"] = text->getText();
				break;
			}
		}
	}
	resp["watch"] = watch;

	Json::Value popup(Json::objectValue);
	popup["open"] = false;
	TextEdit* field = nullptr;
	Text* title = nullptr;
	bool okVisible = false;
	if (top)
	{
		for (Surface* surface : top->getSurfaces())
		{
			if (TextEdit* edit = dynamic_cast<TextEdit*>(surface))
			{
				if (!field)
					field = edit;
			}
			else if (Text* text = dynamic_cast<Text*>(surface))
			{
				if (!title)
					title = text;
			}
			else if (TextButton* button = dynamic_cast<TextButton*>(surface))
			{
				okVisible = okVisible || button->getVisible();
			}
		}
	}
	if (field)
	{
		popup["open"] = true;
		popup["state"] = typeid(*top).name();
		popup["title"] = title ? title->getText() : std::string();
		popup["field"] = field->getText();
		popup["focused"] = field->isFocused();
		popup["okVisible"] = okVisible;
		Json::Value rect(Json::objectValue);
		rect["x"] = field->getX();
		rect["y"] = field->getY();
		rect["w"] = field->getWidth();
		rect["h"] = field->getHeight();
		popup["fieldRect"] = rect;
	}
	resp["popup"] = popup;

	Json::Value hover(Json::objectValue);
	if (GeoscapeState* geo = findState<GeoscapeState>(_game))
	{
		double lon = 0.0, lat = 0.0;
		geo->getGlobe()->getNewBaseHoverPos(&lon, &lat);
		hover["on"] = geo->getGlobe()->getNewBaseHover();
		hover["lon"] = lon;
		hover["lat"] = lat;
	}
	resp["hover"] = hover;
	resp["radarLines"] = Options::globeRadarLines;
	if (SavedGame* save = _game->getSavedGame())
	{
		resp["monthsPassed"] = save->getMonthsPassed();
		resp["funds"] = Json::Value::Int64(save->getFunds());
	}
	resp["ok"] = true;
	return true;
}

/**
 * Generic hooks for the top screen. Same C1061 reason as the dispatchers above.
 *  top_lists      read-only: {state, lists: [{visible, rows: [[cell text]]}]} of every TextList of the top screen, in the
 *                 order they were added to it.
 *  set_text_edit  {nth, text}: puts the text into the nth VISIBLE TextEdit of the top screen, as typing it would.
 * Returns true if @a cmd was ours.
 */
bool TestServer::executeTopScreen(const std::string& cmd, const Json::Value& req, Json::Value& resp)
{
	if (cmd != "top_lists" && cmd != "set_text_edit")
		return false;
	State* top = _game->getStates().empty() ? nullptr : _game->getStates().back();
	resp["state"] = top ? typeid(*top).name() : "none";
	Json::Value lists(Json::arrayValue);
	TextEdit* edit = nullptr;
	int nth = req.get("nth", 0).asInt();
	if (top)
	{
		for (Surface* surface : top->getSurfaces())
		{
			if (TextList* list = dynamic_cast<TextList*>(surface))
			{
				Json::Value one(Json::objectValue), rows(Json::arrayValue);
				for (size_t r = 0; r < list->getTexts(); ++r)
				{
					Json::Value cells(Json::arrayValue);
					for (size_t c = 0; c < list->getCellCount(r); ++c)
						cells.append(list->getCellText(r, c));
					rows.append(cells);
				}
				one["visible"] = list->getVisible();
				one["rows"] = rows;
				lists.append(one);
			}
			TextEdit* field = dynamic_cast<TextEdit*>(surface);
			if (field && field->getVisible() && nth-- == 0)
				edit = field;
		}
	}
	if (cmd == "top_lists")
	{
		resp["lists"] = lists;
	}
	else if (!edit)
	{
		resp["error"] = "set_text_edit: the top screen has no such text field";
		return true;
	}
	else
	{
		edit->setText(req.get("text", "").asString());
	}
	resp["ok"] = true;
	return true;
}

/**
 * Text hooks. Same C1061 reason as the dispatchers above.
 *  player_row  host only: a player without a game in the table of players, see below.
 *  name_list  {names: [..]} or {seats: [..]}: the text that windows and messages show for a list of players.
 *  top_texts  read-only: {state, texts: [{text, visible, x, y, w, h, textW, textH, lines}]} of every Text of the top
 *             screen, in the order they were added to it. w and h are the field, textW and textH the space the text needs.
 * Returns true if @a cmd was ours.
 */
bool TestServer::executeTexts(const std::string& cmd, const Json::Value& req, Json::Value& resp)
{
	if (cmd == "name_list")
	{
		std::vector<std::string> names;
		std::vector<int> seats;
		for (const auto& name : req["names"])
			names.push_back(name.asString());
		for (const auto& seat : req["seats"])
			seats.push_back(seat.asInt());
		resp["text"] = req.isMember("seats") ? CoopNames::ofSeats(_game->getLanguage(), seats)
			: CoopNames::list(_game->getLanguage(), names);
		resp["ok"] = true;
		return true;
	}
	// names_window {names, code, value[, left][, loading]}: opens the co-op window @a code as it waits for these players.
	// names_window {names, title, question}: opens the vote window with these voters.
	// names_window {names, error}: opens the error window of the base screens with the text @a error about these players.
	// names_window {players: [{seat, name, state}], seat, code}: the window finds the names itself, in this table of players
	// as the client at @a seat has it.
	// names_window {close}: the game's own names again, and the window is gone.
	if (cmd == "names_window")
	{
		std::vector<std::string> names;
		for (const auto& name : req["names"])
			names.push_back(name.asString());
		if (req.get("close", false).asBool())
			_game->popState();
		CoopState::harnessWaitedPlayers = req.isMember("code") ? names : std::vector<std::string>();
		connectionTCP::session.clientInLobby = req.get("loading", false).asBool();
		coopBattleAuthority().peerLeftByChoice = req.get("left", false).asBool();
		if (req.get("close", false).asBool())
			CoopPlayersKeeper::end();
		else if (req.isMember("players") && !CoopPlayersKeeper::startClient(req))
			return true; // no ok: a client has seat 1 to 3
		if (req.isMember("code"))
			_game->pushState(new CoopState(req["code"].asInt(), req.get("value", 0).asInt()));
		else if (req.isMember("title"))
		{
			std::vector<int> voters;
			for (int seat = 0; seat < (int)names.size(); ++seat)
				voters.push_back(seat);
			_game->pushState(new VoteMenu(1, "harness", req["title"].asString(), req["question"].asString(),
				voters, (int)names.size(), names, 60000));
		}
		else if (req.isMember("error"))
			_game->pushState(new ErrorMessageState(_game->getLanguage()->getString(req["error"].asString())
				.arg(CoopNames::list(_game->getLanguage(), names)), _game->getStates().back()->getPalette(),
				_game->getMod()->getInterface("transferMenu")->getElement("errorMessage")->color, "BACK13.SCR",
				_game->getMod()->getInterface("transferMenu")->getElement("errorPalette")->color));
		resp["ok"] = true;
		return true;
	}
	// player_row {name, state[, byChoice][, repair]}: gives a player who has no game of its own a place in the host's table and
	// takes it to this state the way the connection code does, so the clients hear of it. state "free" takes the place away.
	if (cmd == "player_row")
	{
		const std::string name = req["name"].asString();
		const std::string state = req["state"].asString();
		if (!connectionTCP::getServerOwner() || CoopPlayers::mySeat() != 0)
		{
			resp["error"] = "player_row: only on the host of a session";
			return true;
		}
		int seat = CoopPlayers::seatOf(name);
		if (state == "gone" || state == "free")
		{
			CoopPlayersKeeper::setStarted(state == "gone");
			if (state == "free" && !CoopPlayers::isConnected(seat))
				CoopPlayersKeeper::admit(name); // only a player who is here can give the place back
			CoopPlayersKeeper::left(seat, req.get("byChoice", false).asBool());
		}
		else
		{
			if (seat < 0)
				CoopPlayersKeeper::setStarted(false); // a running game takes nobody new
			if (!CoopPlayers::isConnected(seat))
				seat = CoopPlayersKeeper::admit(name);
			if (CoopPlayers::player(seat).repairing)
				CoopPlayersKeeper::endRepair(seat, state == "playing");
			else if (req.get("repair", false).asBool())
				CoopPlayersKeeper::beginRepair(seat);
			else
				CoopPlayersKeeper::setState({ seat }, state == "joining" ? CoopPlayerState::Joining
					: state == "loading" ? CoopPlayerState::Loading : CoopPlayerState::Playing);
		}
		CoopPlayersKeeper::setStarted(true);
		if (state == "playing") // what the host does when a player confirms the world
			connectionTCP::session.resumeAck = CoopPlayers::allPlaying();
		resp["seat"] = seat;
		resp["ok"] = true;
		return true;
	}
	if (cmd != "top_texts")
		return false;
	State* top = _game->getStates().empty() ? nullptr : _game->getStates().back();
	Json::Value texts(Json::arrayValue);
	if (top)
	{
		for (Surface* surface : top->getSurfaces())
		{
			Text* text = dynamic_cast<Text*>(surface);
			if (!text)
				continue;
			Json::Value one(Json::objectValue);
			one["text"] = text->getText();
			one["visible"] = text->getVisible();
			one["x"] = text->getX();
			one["y"] = text->getY();
			one["w"] = text->getWidth();
			one["h"] = text->getHeight();
			one["textW"] = text->getTextWidth();
			one["textH"] = text->getTextHeight();
			one["lines"] = text->getNumLines();
			texts.append(one);
		}
	}
	resp["state"] = top ? typeid(*top).name() : "none";
	resp["texts"] = texts;
	resp["ok"] = true;
	return true;
}

/**
 * battle_script_values, read-only: the battle values that only mod scripts change during a battle, as this machine holds
 * them. Same C1061 reason as the dispatchers above.
 *  units  id -> stats (the 12 maximum stats in UnitStats field order), moveType, moveCost (base, fly, climb, normal, each
 *         as time then energy), armorMax (per side), noIndicators.
 *  items  id -> type, invCost (the inventory move cost percent as the item's saved record holds it; a record without one
 *         means the item type's own percent).
 *  battle alienItemLevel, reinfItemLevel.
 *  bars   the bars of the top screen in the order they were added to it, each as [maximum, value]. The battle screen's are
 *         time units, energy, health, morale and mana.
 * Returns true if @a cmd was ours.
 */
bool TestServer::executeBattleScriptValues(const std::string& cmd, const Json::Value& /*req*/, Json::Value& resp)
{
	if (cmd != "battle_script_values")
		return false;
	SavedGame* save = _game->getSavedGame();
	SavedBattleGame* battle = save ? save->getSavedBattle() : nullptr;
	if (!battle)
	{
		resp["error"] = "no battle";
		return true;
	}
	Json::Value units(Json::objectValue);
	for (const BattleUnit* unit : *battle->getUnits())
	{
		Json::Value u(Json::objectValue);
		Json::Value stats(Json::arrayValue);
		const UnitStats* base = unit->getBaseStats();
		UnitStats::fieldLoop([&](UnitStats::Ptr stat) { stats.append((int)(base->*stat)); });
		u["stats"] = stats;
		u["moveType"] = (int)unit->getMovementType();
		Json::Value moveCost(Json::arrayValue);
		for (const ArmorMoveCost& cost : { unit->getMoveCostBase(), unit->getMoveCostBaseFly(), unit->getMoveCostBaseClimb(),
			unit->getMoveCostBaseNormal() })
		{
			moveCost.append(cost.TimePercent);
			moveCost.append(cost.EnergyPercent);
		}
		u["moveCost"] = moveCost;
		Json::Value armorMax(Json::arrayValue);
		for (int side = 0; side < (int)SIDE_MAX; ++side)
			armorMax.append(unit->getMaxArmor((UnitSide)side));
		u["armorMax"] = armorMax;
		u["noIndicators"] = !unit->indicatorsAreEnabled();
		units[std::to_string(unit->getId())] = u;
	}
	resp["units"] = units;

	Json::Value items(Json::objectValue);
	for (const BattleItem* item : *battle->getItems())
	{
		YAML::YamlRootNodeWriter writer;
		item->save(writer.toBase(), _game->getMod()->getScriptGlobal());
		YAML::YamlRootNodeReader record(writer.emit(), "battle_script_values");
		Json::Value i(Json::objectValue);
		i["type"] = item->getRules()->getType();
		i["invCost"] = record["inventoryMoveCost"]["basePercent"].readVal(item->getRules()->getInventoryMoveCostPercent());
		items[std::to_string(item->getId())] = i;
	}
	resp["items"] = items;

	resp["battle"]["alienItemLevel"] = battle->getAlienItemLevel();
	resp["battle"]["reinfItemLevel"] = battle->getReinforcementsItemLevel();

	Json::Value bars(Json::arrayValue);
	const std::list<State*>& states = _game->getStates();
	if (!states.empty())
	{
		for (Surface* surface : states.back()->getSurfaces())
		{
			if (const Bar* bar = dynamic_cast<Bar*>(surface))
			{
				Json::Value b(Json::arrayValue);
				b.append(bar->getMax());
				b.append(bar->getValue());
				bars.append(b);
			}
		}
	}
	resp["bars"] = bars;
	resp["ok"] = true;
	return true;
}

/**
 * Battle event queue hook, its own dispatcher for the same C1061 reason as the others.
 * hold_battle_events {on: true[, after_ending_ms: 0]} on the client keeps every battle event queued until {on: false}, or
 * until the campaign's ending has been on this machine for after_ending_ms (0 = the pass that brought the ending).
 * Returns true if @a cmd was ours.
 */
bool TestServer::executeBattleEvents(const std::string& cmd, const Json::Value& req, Json::Value& resp)
{
	if (cmd != "hold_battle_events")
		return false;
	coopTestHoldBattleEventsArm(req.get("on", false).asBool(), req.get("after_ending_ms", 0).asInt());
	resp["ok"] = true;
	return true;
}

/**
 * Join-check test hooks (server browser rows, the incompatible-mods screen, the
 * reported build version and mod list), a further sub-dispatcher for the same
 * C1061 reason as the others. Returns true if @a cmd was one of ours.
 */
bool TestServer::executeJoinChecks14(const std::string& cmd, const Json::Value& req, Json::Value& resp)
{
	// the side probes ride this dispatcher so execute()'s own chain does not grow
	if (executeSides15(cmd, req, resp))
		return true;
	connectionTCP* coop = _game->getCoopMod();
	if (cmd == "server_list_rows")
	{
		// The server browser's listed rows, in row order.
		ServerList* browser = findState<ServerList>(_game);
		if (!browser)
		{
			resp["error"] = "no ServerList in state stack";
		}
		else
		{
			Json::Value rows(Json::arrayValue);
			for (const ServerInfo& s : browser->getServers())
			{
				Json::Value r;
				r["id"] = s.id;
				r["name"] = s.name;
				r["player"] = s.player;
				r["players"] = std::to_string(s.currentPlayers) + "/" + std::to_string(s.maxPlayers);
				r["isUDP"] = s.isUDP;
				r["added"] = s.added;
				r["passwordRequired"] = s.passwordRequired;
				r["region"] = s.region;
				r["isCampaign"] = s.isCampaign;
				r["modHash"] = s.modHash;
				r["port"] = (Json::UInt)s.lanPort;
				rows.append(r);
			}
			resp["rows"] = rows;
			resp["notice"] = browser->getNotice();
			resp["ownMods"] = getReportedModList(_game->getMod()->getCoopModList()); // a room with other mods is not joined
			resp["ok"] = true;
		}
	}
	else if (cmd == "set_edit_text")
	{
		// Puts "text" into the text field with index "idx" (as list_widgets numbers it) of the top state.
		State* top = _game->getStates().empty() ? nullptr : _game->getStates().back();
		const int idx = req.get("idx", -1).asInt();
		TextEdit* edit = (top && idx >= 0 && idx < (int)top->getSurfaces().size())
			? dynamic_cast<TextEdit*>(top->getSurfaces()[idx]) : nullptr;
		if (!edit)
		{
			resp["error"] = "set_edit_text: no text field with this index on top";
		}
		else
		{
			edit->setText(req.get("text", "").asString());
			resp["ok"] = true;
		}
	}
	else if (cmd == "server_list_refresh")
	{
		// Press REFRESH in the server browser.
		ServerList* browser = topState<ServerList>(_game);
		if (!browser)
		{
			resp["error"] = "no ServerList on top";
		}
		else
		{
			browser->btnRefreshClick(nullptr);
			resp["ok"] = true;
		}
	}
	else if (cmd == "server_list_join")
	{
		// Left-click the browser row whose room id is "room", as a player joins a listed game.
		ServerList* browser = topState<ServerList>(_game);
		std::string room = req.get("room", "").asString();
		if (!browser)
		{
			resp["error"] = "no ServerList on top";
		}
		else
		{
			int row = -1;
			const std::vector<ServerInfo>& servers = browser->getServers();
			for (size_t i = 0; i < servers.size(); ++i)
			{
				if (servers[i].id == room)
				{
					row = static_cast<int>(i);
					break;
				}
			}
			if (row < 0)
			{
				resp["error"] = "server_list_join: no row for room '" + room + "'";
			}
			else
			{
				std::string player = req.get("player", "").asString();
				if (!player.empty())
				{
					coop->setHostName(player);
				}
				coop->setCoopSession(false);
				coop->setPlayerTurn(3);
				browser->joinServer(row);
				resp["row"] = row;
				resp["ok"] = true;
			}
		}
	}
	else if (cmd == "mod_check_info")
	{
		// The incompatible-mods screen: whether it is up (and on top), its title and rows.
		ModCheckMenu* menu = findState<ModCheckMenu>(_game);
		resp["present"] = menu != nullptr;
		resp["top"] = topState<ModCheckMenu>(_game) != nullptr;
		if (menu)
		{
			resp["title"] = menu->getTitle();
			resp["buildLine"] = menu->getBuildLine();
			resp["modHash"] = menu->getModHash();
			Json::Value rows(Json::arrayValue);
			for (const ModInfoCoop& m : menu->getRows())
			{
				Json::Value r;
				r["name"] = m.modName;
				r["status"] = m.modRequired;
				rows.append(r);
			}
			resp["rows"] = rows;
		}
		resp["ok"] = true;
	}
	else if (cmd == "mods_menu")
	{
		// The Mods screen (main menu > Mods): the base games its dropdown lists, the dropdown's
		// selected one, the base game marked active in Options::mods (what OK saves) and the one
		// this run loaded. {pick: "<id>"} first selects that base game the way a click on its
		// dropdown row does (ComboBox::handle sets the row, then calls the change handler), which
		// may push the engine-version confirmation on top.
		ModListState* menu = findState<ModListState>(_game);
		resp["present"] = menu != nullptr;
		resp["top"] = topState<ModListState>(_game) != nullptr;
		const std::string pick = req.get("pick", "").asString();
		if (menu)
		{
			const std::vector<const ModInfo*>& masters = menu->getMasters();
			if (!pick.empty())
			{
				size_t idx = masters.size();
				for (size_t i = 0; i < masters.size(); ++i)
				{
					if (masters[i]->getId() == pick) idx = i;
				}
				if (!topState<ModListState>(_game))
				{
					resp["error"] = "mods_menu: ModListState not on top";
				}
				else if (idx == masters.size())
				{
					resp["error"] = "mods_menu: no base game " + pick;
				}
				else
				{
					menu->getMasterCombo()->setSelected(idx);
					menu->cbxMasterChange(nullptr);
					resp["picked"] = pick;
				}
			}
			Json::Value list(Json::arrayValue);
			for (const ModInfo* m : masters)
			{
				Json::Value e;
				e["id"] = m->getId();
				e["name"] = m->getName();
				e["engineOk"] = m->isEngineOk();
				e["requiredEngine"] = m->getRequiredExtendedEngine();
				e["requiredVersion"] = m->getRequiredExtendedVersion();
				list.append(e);
			}
			resp["masters"] = list;
			const size_t sel = menu->getMasterCombo()->getSelected();
			resp["selected"] = sel < masters.size() ? masters[sel]->getId() : "";
		}
		else if (!pick.empty())
		{
			resp["error"] = "mods_menu: no ModListState";
		}
		Json::Value active(Json::arrayValue);
		const std::map<std::string, ModInfo>& infos = Options::getModInfos();
		for (const auto& pair : Options::mods)
		{
			auto it = infos.find(pair.first);
			if (pair.second && it != infos.end() && it->second.isMaster()) active.append(pair.first);
		}
		resp["activeMasters"] = active;
		resp["loadedMaster"] = Options::getActiveMaster();
		resp["ok"] = !resp.isMember("error");
	}
	else if (cmd == "mod_check_close")
	{
		// Press CANCEL on the incompatible-mods screen.
		ModCheckMenu* menu = topState<ModCheckMenu>(_game);
		if (!menu)
		{
			resp["error"] = "no ModCheckMenu on top";
		}
		else
		{
			menu->btnCancelClick(nullptr);
			resp["ok"] = true;
		}
	}
	else if (cmd == "hold_udp_start")
	{
		// TEST-ONLY {ms}: this game's next UDP transport already receives while the game takes that much longer to go on.
		coopTestHoldUdpStartArm(req.get("ms", 0).asInt());
		resp["ok"] = true;
	}
	else if (cmd == "hold_host_thread")
	{
		// TEST-ONLY {on: true}: the network thread that START HOST starts waits until {on: false}. The lobby that
		// START HOST opens is then built before that thread has done anything.
		coopTestHoldHostThreadArm(req.get("on", false).asBool());
		resp["ok"] = true;
	}
	else if (cmd == "host_offline_limit")
	{
		// TEST-ONLY {ms}: how long a waiting host goes on without its matchmaking server. 0 = the real value again.
		RoomService::setHostOfflineMsForTest(req.get("ms", 0).asUInt());
		resp["ok"] = true;
	}
	else if (cmd == "hold_opened_room")
	{
		// TEST-ONLY {ms}: the next room that the room service opens for this host is held until the host cancels, by
		// DISCONNECT or by closing the game, and goes on just after that. At most ms. The log says when it is held.
		RoomService::holdOpenedRoomForTest(req.get("ms", 0).asUInt());
		resp["ok"] = true;
	}
	else if (cmd == "hold_arrived_player")
	{
		// TEST-ONLY {ms}: the same for the next player who arrives through the room service (HOST), and for this game's own
		// next join (CLIENT). The connection to the other player starts just after that.
		RoomService::holdArrivedPlayerForTest(req.get("ms", 0).asUInt());
		resp["ok"] = true;
	}
	else if (cmd == "hold_join_connect")
	{
		// TEST-ONLY {ms}: the connect call of the next TCP join takes that much longer, as to an address that never answers.
		coopTestHoldJoinConnectArm(req.get("ms", 0).asInt());
		resp["ok"] = true;
	}
	else if (cmd == "set_reported_identity")
	{
		// Replace the build version and/or mod list this game reports when it hosts or
		// joins: "version" (a string, may be empty), "mods" ([[id, version], ...], may be
		// empty). "clear": true puts both back to the real ones first.
		if (req.get("clear", false).asBool())
		{
			clearReportedIdentityForTest();
		}
		if (req.isMember("version"))
		{
			setReportedGameVersionForTest(req["version"].asString());
		}
		if (req.isMember("mods"))
		{
			std::vector<std::pair<std::string, std::string>> mods;
			for (const Json::Value& m : req["mods"])
			{
				mods.push_back(std::make_pair(m[0].asString(), m[1].asString()));
			}
			setReportedModsForTest(mods);
		}
		resp["version"] = getReportedGameVersion();
		Json::Value mods(Json::arrayValue);
		for (const auto& m : getReportedMods(_game->getMod()->getCoopModList()))
		{
			Json::Value e(Json::arrayValue);
			e.append(m.first);
			e.append(m.second);
			mods.append(e);
		}
		resp["mods"] = mods;
		resp["ok"] = true;
	}
	else
	{
		return false;
	}
	return true;
}

/**
 * PvP side probes. coop_sides is a pure read. Same C1061 reason as the dispatchers above. Returns true if @a cmd
 * was one of ours.
 */
bool TestServer::executeSides15(const std::string& cmd, const Json::Value& req, Json::Value& resp)
{
	if (executeBaseDefense20(cmd, req, resp))
		return true;
	if (executeHostAliensBattle19(cmd, req, resp))
		return true;
	if (executeAlienScreens17(cmd, req, resp))
		return true;
	if (executeAlienGlobe16(cmd, req, resp))
		return true;
	if (executePvpWorld16(cmd, req, resp))
		return true;
	if (cmd == "coop_sides_message")
	{
		// The session takes the game mode and the sides from a message, as from the other machine's, and writes its own.
		CoopSide::readMessage(req["message"]);
		Json::Value sent(Json::objectValue);
		CoopSide::writeMessage(sent, nullptr);
		resp["ok"] = true;
		resp["message"] = sent;
		const CoopSide::SeatSides list = CoopSide::sides(nullptr);
		for (int seat = 0; seat < CoopSide::MAX_SEATS; ++seat)
			resp["sessionSides"].append(CoopSide::sideName(list.of(seat)));
		return true;
	}
	if (cmd == "coop_sides")
	{
		connectionTCP* coop = _game->getCoopMod();
		SavedGame* save = _game->getSavedGame();
		const int mode = CoopSide::gamemode(save);
		resp["ok"] = true;
		resp["gamemode"] = mode;
		resp["sessionGamemode"] = connectionTCP::getCoopGamemode();
		resp["worldGamemode"] = save ? save->getWorldGamemode() : 0;
		resp["pvp"] = CoopSide::isPvpMode(mode);
		resp["hostPlaysAliens"] = CoopSide::hostPlaysAliens(mode);
		resp["playsAliens"] = CoopSide::thisMachinePlaysAliens(save);
		resp["peerPlaysAliens"] = CoopSide::peerPlaysAliens(save);
		resp["oneWorld"] = CoopSide::pvpOneWorld(save);
		resp["separateCampaign"] = coop->isSeparateCampaign();
		resp["separateEconomy"] = coop->isSeparateEconomy();
		resp["separateSingleWorld"] = save != nullptr && save->isSeparateSingleWorld();
		resp["mySide"] = CoopSide::sideName(CoopSide::mySide(save));
		resp["waitingForFirstXcomBase"] = CoopSide::waitingForFirstXcomBase(save);
		resp["xcomReplicaOnOneWorld"] = CoopSide::xcomReplicaOnOneWorld(save);
		// The side of all four seats: of the world in hand, and of the session.
		const CoopSide::SeatSides worldList = CoopSide::sides(save), sessionList = CoopSide::sides(nullptr);
		resp["sides"] = Json::Value(Json::arrayValue);
		resp["sessionSides"] = Json::Value(Json::arrayValue);
		for (int seat = 0; seat < CoopSide::MAX_SEATS; ++seat)
		{
			resp["sides"].append(CoopSide::sideName(worldList.of(seat)));
			resp["sessionSides"].append(CoopSide::sideName(sessionList.of(seat)));
		}
		Json::Value seats(Json::arrayValue);
		if (save)
		{
			for (const std::string& name : save->getCoopPlayers())
			{
				Json::Value row;
				row["name"] = name;
				row["playsAliens"] = CoopSide::playerPlaysAliens(save, name);
				seats.append(row);
			}
		}
		resp["seats"] = seats;
		return true;
	}
	return false;
}


/**
 * The alien player's Geoscape in a PvP campaign. globe_view is a pure read of what this machine's globe draws
 * and of the open UFO or intercept window. The others are TEST-ONLY inputs: alien_view shows this machine's
 * Geoscape as the alien player sees it (any campaign) and sets each rule's switch; xcom_base_found sets an
 * X-COM base's retaliation-target flag as a UFO that finds the base does; place_craft parks an X-COM craft in
 * flight at a point; xcom_detect_ufo is the outcome of X-COM's radar detecting a UFO on the machine that runs
 * the world (the flag and the window, as GeoscapeState::ufoDetection does). Same C1061 reason as above.
 * Returns true if @a cmd was one of ours.
 */
bool TestServer::executeAlienGlobe16(const std::string& cmd, const Json::Value& req, Json::Value& resp)
{
	SavedGame* save = _game->getSavedGame();
	if (cmd == "globe_view")
	{
		GeoscapeState* geo = findState<GeoscapeState>(_game);
		if (!save || !geo)
		{
			resp["error"] = "no geoscape";
			return true;
		}
		Globe* globe = geo->getGlobe();
		resp["alienView"] = CoopAlienView::active(save);
		resp["forced"] = CoopAlienView::forced();
		resp["ruleAlienActivity"] = CoopAlienView::rule(CoopAlienView::ALIEN_ACTIVITY);
		resp["ruleXcomSightings"] = CoopAlienView::rule(CoopAlienView::XCOM_SIGHTINGS);
		resp["ruleAlienBases"] = CoopAlienView::rule(CoopAlienView::ALIEN_BASES);
		Json::Value ufos(Json::arrayValue);
		for (Ufo* u : *save->getUfos())
		{
			Json::Value j;
			j["id"] = u->getId();
			j["uniqueId"] = u->getUniqueId();
			j["type"] = u->getRules()->getType();
			j["lon"] = u->getLongitude();
			j["lat"] = u->getLatitude();
			j["status"] = (int)u->getStatus();
			j["detected"] = u->getDetected();
			j["hyperDetected"] = u->getHyperDetected();
			j["radarRange"] = u->getCraftStats().radarRange;
			j["drawn"] = u->getStatus() != Ufo::IGNORE_ME && globe->markerFor(u) != -1;
			j["details"] = CoopAlienView::showsUfoDetails(save, u);
			ufos.append(j);
		}
		resp["ufos"] = ufos;
		Json::Value sites(Json::arrayValue);
		for (MissionSite* s : *save->getMissionSites())
		{
			Json::Value j;
			j["id"] = s->getId();
			j["lon"] = s->getLongitude();
			j["lat"] = s->getLatitude();
			j["detected"] = s->getDetected();
			j["drawn"] = globe->markerFor(s) != -1;
			sites.append(j);
		}
		resp["sites"] = sites;
		Json::Value alienBases(Json::arrayValue);
		for (AlienBase* ab : *save->getAlienBases())
		{
			Json::Value j;
			j["id"] = ab->getId();
			j["lon"] = ab->getLongitude();
			j["lat"] = ab->getLatitude();
			j["discovered"] = ab->isDiscovered();
			j["detectionRange"] = ab->getDeployment()->getBaseDetectionRange();
			j["drawn"] = globe->markerFor(ab) != -1;
			alienBases.append(j);
		}
		resp["alienBases"] = alienBases;
		Json::Value bases(Json::arrayValue);
		Json::Value crafts(Json::arrayValue);
		for (Base* b : *save->getBases())
		{
			Json::Value j;
			j["name"] = b->getName();
			j["owner"] = b->getOwnerPlayerName();
			j["lon"] = b->getLongitude();
			j["lat"] = b->getLatitude();
			j["retaliationTarget"] = b->getRetaliationTarget();
			j["drawn"] = globe->markerFor(b) != -1;
			bases.append(j);
			for (Craft* c : *b->getCrafts())
			{
				Json::Value k;
				k["id"] = c->getId();
				k["type"] = c->getRules()->getType();
				k["base"] = b->getName();
				k["status"] = c->getStatus();
				k["lon"] = c->getLongitude();
				k["lat"] = c->getLatitude();
				k["drawn"] = globe->markerFor(c) != -1;
				k["sighting"] = CoopAlienView::craftSighting(save, c);
				k["routeDrawn"] = c->getStatus() == "STR_OUT" && c->getDestination() != nullptr && globe->isCraftFlightVisible(c);
				crafts.append(k);
			}
		}
		resp["xcomBases"] = bases;
		resp["crafts"] = crafts;
		Json::Value win;
		win["state"] = "";
		if (UfoDetectedState* ud = findState<UfoDetectedState>(_game))
		{
			win["state"] = "ufo";
			win["hyperwave"] = ud->harnessHyperwave();
			// found by pointer in this world's list; the window's pointer is never dereferenced
			for (Ufo* u : *save->getUfos())
			{
				if (u != ud->coopHeldUfo())
					continue;
				win["ufoId"] = u->getId();
				win["ufoUniqueId"] = u->getUniqueId();
				win["ufoLon"] = u->getLongitude();
				win["ufoLat"] = u->getLatitude();
			}
		}
		else if (InterceptState* is = findState<InterceptState>(_game))
		{
			win["state"] = "intercept";
			win["gotoBase"] = is->harnessGotoBaseVisible();
			win["crafts"] = (int)is->harnessListedCrafts().size();
		}
		resp["window"] = win;
		resp["ok"] = true;
		return true;
	}
	if (cmd == "alien_view")
	{
		if (req.isMember("on"))
			CoopAlienView::setForced(req["on"].asBool());
		if (req.isMember("alienActivity"))
			CoopAlienView::setRule(CoopAlienView::ALIEN_ACTIVITY, req["alienActivity"].asBool());
		if (req.isMember("xcomSightings"))
			CoopAlienView::setRule(CoopAlienView::XCOM_SIGHTINGS, req["xcomSightings"].asBool());
		if (req.isMember("alienBases"))
			CoopAlienView::setRule(CoopAlienView::ALIEN_BASES, req["alienBases"].asBool());
		resp["forced"] = CoopAlienView::forced();
		resp["alienView"] = CoopAlienView::active(save);
		resp["ok"] = true;
		return true;
	}
	if (cmd == "xcom_base_found" || cmd == "place_craft")
	{
		const std::string name = req.get("base", "").asString();
		Base* base = nullptr;
		if (save)
			for (Base* b : *save->getBases())
				if (b->getName() == name)
					base = b;
		if (!base)
		{
			resp["error"] = "base not found";
			return true;
		}
		if (cmd == "xcom_base_found")
		{
			base->setRetaliationTarget(req.get("on", true).asBool());
			resp["ok"] = true;
			return true;
		}
		Craft* craft = nullptr;
		const std::string craftType = req.get("craft_type", "").asString();
		for (Craft* c : *base->getCrafts())
			if (c->getId() == req.get("craft_id", -1).asInt() && (craftType.empty() || c->getRules()->getType() == craftType))
				craft = c;
		if (!craft)
		{
			resp["error"] = "craft not found";
			return true;
		}
		// in flight with no destination: it holds its position, as a craft on patrol does
		craft->setDestination(nullptr);
		craft->setStatus("STR_OUT");
		craft->setLongitude(req.get("lon", 0.0).asDouble());
		craft->setLatitude(req.get("lat", 0.0).asDouble());
		resp["ok"] = true;
		return true;
	}
	if (cmd == "xcom_detect_ufo")
	{
		GeoscapeState* geo = findState<GeoscapeState>(_game);
		Ufo* ufo = nullptr;
		if (save)
			for (Ufo* u : *save->getUfos())
				if (u->getUniqueId() == req.get("unique_id", -1).asInt())
					ufo = u;
		if (!geo || !ufo)
		{
			resp["error"] = "no geoscape or ufo";
			return true;
		}
		ufo->setDetected(true);
		geo->popup(new UfoDetectedState(ufo, geo, true, ufo->getHyperDetected()));
		resp["ok"] = true;
		return true;
	}
	return false;
}

/**
 * The alien player's information screens. alien_screens is a pure read: every Ufopaedia article this machine lists
 * (each section as UfopaediaSelectState builds it), the starting set (articles needing no research), for each
 * requested id whether it is listed and whether the world's research releases it, what a tech tree viewer built
 * now marks as available (built off the stack and deleted, never shown), and the rows of the top screen's lists.
 * Same C1061 reason as above. Returns true if @a cmd was one of ours.
 */
bool TestServer::executeAlienScreens17(const std::string& cmd, const Json::Value& req, Json::Value& resp)
{
	if (executeOwnerScreens(cmd, req, resp))
		return true;
	if (executeHostAliens18(cmd, req, resp))
		return true;
	if (cmd != "alien_screens")
		return false;
	SavedGame* save = _game->getSavedGame();
	if (!save)
	{
		resp["error"] = "no saved game";
		return true;
	}
	Mod* mod = _game->getMod();
	std::vector<std::string> sections;
	int startingSet = 0;
	for (const auto& id : mod->getUfopaediaList())
	{
		ArticleDefinition* a = mod->getUfopaediaArticle(id, false);
		if (!a)
			continue;
		if (std::find(sections.begin(), sections.end(), a->section) == sections.end())
			sections.push_back(a->section);
		if (a->section != UFOPAEDIA_NOT_AVAILABLE && a->_requires.empty() && !Ufopaedia::isCommendationArticleInvisible(save, a))
			++startingSet;
	}
	Json::Value listed(Json::arrayValue);
	Json::Value perSection(Json::objectValue);
	std::set<std::string> listedIds;
	int needsResearch = 0;
	for (const auto& section : sections)
	{
		ArticleDefinitionList data;
		Ufopaedia::list(save, mod, section, data);
		perSection[section] = (int)data.size();
		for (ArticleDefinition* a : data)
		{
			listed.append(a->id);
			listedIds.insert(a->id);
			if (!a->_requires.empty())
				++needsResearch;
		}
	}
	Json::Value ids(Json::objectValue);
	for (const auto& idV : req["ids"])
	{
		Json::Value e(Json::objectValue);
		ArticleDefinition* a = mod->getUfopaediaArticle(idV.asString(), false);
		if (!a)
			e["error"] = "no article";
		else
		{
			e["listed"] = listedIds.count(a->id) > 0;
			e["worldReleases"] = Ufopaedia::isArticleAvailable(save, a);
			e["section"] = a->section;
			const std::string sectionText = _game->getLanguage()->getString(a->section);
			e["sectionText"] = sectionText;
			Json::Value needs(Json::arrayValue);
			for (const RuleResearch* r : a->_requires)
				if (r)
					needs.append(r->getName());
			e["requires"] = needs;
		}
		ids[idV.asString()] = e;
	}
	TechTreeViewerState* tree = new TechTreeViewerState();
	Json::Value techTree(Json::objectValue);
	techTree["research"] = tree->harnessResearchCount();
	techTree["manufacture"] = tree->harnessManufactureCount();
	techTree["facilities"] = tree->harnessFacilityCount();
	techTree["items"] = tree->harnessItemCount();
	techTree["crafts"] = tree->harnessCraftCount();
	techTree["disabledByOption"] = Options::oxceDisableTechTreeViewer;
	delete tree;
	// the top screen's lists, first two cells of each row (FundingState: country and funding)
	State* top = _game->getStates().empty() ? nullptr : _game->getStates().back();
	Json::Value topRows(Json::arrayValue);
	if (top)
	{
		for (auto* s : top->getSurfaces())
		{
			auto* tl = dynamic_cast<TextList*>(s);
			if (!tl)
				continue;
			for (size_t r = 0; r < tl->getTexts(); ++r)
				topRows.append(tl->getCellText(r, 0) + "|" + tl->getCellText(r, 1));
		}
	}
	resp["top"] = top ? typeid(*top).name() : "";
	resp["topRows"] = topRows;
	resp["alienView"] = CoopAlienView::active(save);
	resp["articles"] = listed;
	resp["articlesPerSection"] = perSection;
	resp["listedNeedingResearch"] = needsResearch;
	resp["startingSet"] = startingSet;
	resp["ids"] = ids;
	resp["techTree"] = techTree;
	resp["ok"] = true;
	return true;
}

/**
 * Whose base a screen works on, and what a list offers. screen_base: {state, base, owner} of the top screen (base "" when
 * the top screen is none of these). top_list: the top state's first visible list, {state, rows: [{row, text (the first
 * cell), wx, wy (the row's centre in window pixels, only while the row is scrolled into view)}]}. Read-only.
 * executeAlienScreens17 tries it first. True = @a cmd was handled here.
 */
bool TestServer::executeOwnerScreens(const std::string& cmd, const Json::Value& req, Json::Value& resp)
{
	if (executeCrews(cmd, req, resp))
		return true;
	if (cmd != "screen_base" && cmd != "top_list")
		return false;
	State* top = _game->getStates().empty() ? nullptr : _game->getStates().back();
	resp["state"] = top ? SharedEcon::reportScreenName(top) : std::string("none");
	resp["ok"] = true;
	if (cmd == "screen_base")
	{
		Base* base = nullptr;
		if (auto* research = dynamic_cast<ResearchState*>(top)) base = research->harnessBase();
		else if (auto* manufacture = dynamic_cast<ManufactureState*>(top)) base = manufacture->harnessBase();
		else if (auto* purchase = dynamic_cast<PurchaseState*>(top)) base = purchase->harnessBase();
		else if (auto* prison = dynamic_cast<ManageAlienContainmentState*>(top)) base = prison->harnessBase();
		else if (auto* sell = dynamic_cast<SellState*>(top)) base = sell->harnessBase();
		else if (auto* view = dynamic_cast<BasescapeState*>(top))
		{
			for (Base* b : *_game->getSavedGame()->getBases())
				if (b->getName() == view->harnessBaseName()) base = b;
		}
		resp["base"] = base ? base->getName() : std::string();
		resp["owner"] = base ? base->getOwnerPlayerName() : std::string();
		return true;
	}
	Json::Value rows(Json::arrayValue);
	TextList* list = nullptr;
	if (top)
		for (auto* s : top->getSurfaces())
			if (auto* tl = dynamic_cast<TextList*>(s))
				if (tl->getVisible()) { list = tl; break; }
	const size_t count = list ? list->getTexts() : 0;
	Screen* scr = _game->getScreen();
	for (size_t r = 0; r < count; ++r)
	{
		Json::Value row(Json::objectValue);
		row["row"] = (Json::Int)r;
		row["text"] = list->getCellText(r, 0);
		if (r >= list->getScroll() && r < list->getScroll() + list->getVisibleRows())
		{
			row["wx"] = (int)((list->getX() + list->getWidth() / 3.0) * scr->getXScale() + scr->getCursorLeftBlackBand());
			row["wy"] = (int)((list->getRowY(r) + 4.0) * scr->getYScale() + scr->getCursorTopBlackBand());
		}
		rows.append(row);
	}
	resp["rows"] = rows;
	return true;
}

/**
 * Month-zero probe (month_zero_runs): how many times this process ran month zero. executeAlienScreens17 tries it
 * first. True = @a cmd was handled here.
 */
bool TestServer::executeHostAliens18(const std::string& cmd, const Json::Value& req, Json::Value& resp)
{
	(void)req;
	if (cmd != "month_zero_runs")
		return false;
	resp["runs"] = GeoscapeState::harnessMonthZeroRuns();
	resp["ok"] = true;
	return true;
}

/**
 * Battle staging where the host plays the aliens. remove_mission_site is TEST-ONLY: it erases the mission site with
 * id <id> from this machine's world and deletes it (every craft that follows it heads home, Target::~Target). Same
 * C1061 reason as the dispatchers above. executeSides15 tries it first. True = @a cmd was handled here.
 */
bool TestServer::executeHostAliensBattle19(const std::string& cmd, const Json::Value& req, Json::Value& resp)
{
	if (executeHostResults21(cmd, req, resp))
		return true;
	if (cmd != "remove_mission_site")
		return false;
	SavedGame* sg = _game->getSavedGame();
	const int id = req.get("id", -1).asInt();
	if (sg)
	{
		std::vector<MissionSite*>* sites = sg->getMissionSites();
		for (auto it = sites->begin(); it != sites->end(); ++it)
		{
			if ((*it)->getId() != id)
				continue;
			MissionSite* site = *it;
			sites->erase(it);
			delete site;
			resp["removed"] = id;
			resp["ok"] = true;
			return true;
		}
	}
	resp["error"] = "no mission site id";
	return true;
}

/**
 * Results the host works out alone. lose_craft (host) removes the craft {base, craft_id, craft_type} of a campaign and
 * reports the loss to the other player, as the geoscape step does for a craft that was shot down (an empty craft: nobody
 * escapes or dies). lost_crafts (any machine) reads how many such results wait for the geoscape. send_to_alien_base
 * (host) puts that craft on its way to the alien base with the co-op id {coopId}, from {lon, lat}.
 * Same C1061 reason as the dispatchers above. executeHostAliensBattle19 tries it first. True = @a cmd was handled here.
 */
bool TestServer::executeHostResults21(const std::string& cmd, const Json::Value& req, Json::Value& resp)
{
	if (cmd == "lost_crafts")
	{
		resp["pending"] = SharedEcon::pendingLostCrafts();
		resp["ok"] = true;
		return true;
	}
	if (cmd != "lose_craft" && cmd != "send_to_alien_base")
		return false;
	SavedGame* sg = _game->getSavedGame();
	Base* base = nullptr;
	Craft* craft = nullptr;
	if (sg)
		for (Base* b : *sg->getBases())
			if (b->getName() == req.get("base", "").asString())
				for (Craft* c : *b->getCrafts())
					if (c->getId() == req.get("craft_id", -1).asInt()
						&& c->getRules()->getType() == req.get("craft_type", "").asString())
					{
						base = b;
						craft = c;
					}
	if (!craft)
	{
		resp["error"] = "no such craft";
		return true;
	}
	if (cmd == "lose_craft")
	{
		const Json::Value mark = SharedEcon::craftLostMark(_game, base, craft);
		sg->stopHuntingXcomCraft(craft);
		base->removeCraft(craft, false);
		SharedEcon::hostCraftLost(_game, base, craft, mark);
		delete craft;
		resp["ok"] = true;
		return true;
	}
	for (AlienBase* ab : *sg->getAlienBases())
		if (ab->_coop_alienbase_id == req.get("coopId", 0).asInt())
		{
			craft->setLongitude(req.get("lon", 0.0).asDouble());
			craft->setLatitude(req.get("lat", 0.0).asDouble());
			craft->setStatus("STR_OUT");
			craft->setFuel(craft->getFuelMax());
			craft->setDestination(ab);
			craft->setSpeed(1); // it must still be on its way when the base is gone
			resp["ok"] = true;
			return true;
		}
	resp["error"] = "no alien base with that coopId";
	return true;
}

/**
 * The base-defence window probe. base_defense_view is a pure read on any machine: the last BaseDefenseState on the
 * stack ("found"; "top" when it is the top state), each of its TextButtons as caption -> visible ("buttons"), the text
 * of each visible Text ("texts", in surface order) and the rows of its list, each row the text of its cells ("rows").
 * Same C1061 reason as the dispatchers above. executeSides15 tries it first. True = @a cmd was handled here.
 */
bool TestServer::executeBaseDefense20(const std::string& cmd, const Json::Value& /*req*/, Json::Value& resp)
{
	if (cmd != "base_defense_view")
		return false;
	BaseDefenseState* bds = nullptr;
	for (State* s : _game->getStates())
	{
		if (auto* found = dynamic_cast<BaseDefenseState*>(s))
			bds = found;
	}
	resp["found"] = bds != nullptr;
	resp["top"] = bds != nullptr && !_game->getStates().empty() && _game->getStates().back() == bds;
	resp["ok"] = true;
	if (!bds)
		return true;
	Json::Value buttons(Json::objectValue), texts(Json::arrayValue), rows(Json::arrayValue);
	for (Surface* s : bds->getSurfaces())
	{
		if (!s)
			continue;
		if (auto* tb = dynamic_cast<TextButton*>(s))
			buttons[tb->getText()] = tb->getVisible();
		else if (auto* tx = dynamic_cast<Text*>(s))
		{
			if (tx->getVisible())
				texts.append(tx->getText());
		}
		else if (auto* tl = dynamic_cast<TextList*>(s))
		{
			for (size_t r = 0; r < tl->getTexts(); ++r)
			{
				Json::Value row(Json::arrayValue);
				for (size_t c = 0; c < tl->getCellCount(r); ++c)
					row.append(tl->getCellText(r, c));
				rows.append(row);
			}
		}
	}
	resp["buttons"] = buttons;
	resp["texts"] = texts;
	resp["rows"] = rows;
	// The co-op fields: both players see the window, this machine chooses, the host's result
	resp["shared"] = bds->coopShared();
	if (bds->coopShared())
	{
		const BaseDefenseView& v = bds->coopView();
		resp["chooser"] = bds->coopChooser();
		resp["rolled"] = v.rolled;
		resp["skipped"] = v.skipped;
		resp["destroyed"] = v.destroyed;
		resp["attack"] = v.attack;
		Json::Value shots(Json::arrayValue);
		for (const BaseDefenseShot& shot : v.shots)
		{
			Json::Value one(Json::arrayValue);
			one.append(shot.result);
			one.append(shot.shieldDown);
			shots.append(one);
		}
		resp["shots"] = shots;
	}
	return true;
}

/**
 * PvP one-world probes. pvp_funds_shown and pvp_bases_found are pure reads. send_peer_message is TEST-ONLY: it sends
 * <message> (an object with a "state") to the other machine as this machine's own packet. Same C1061 reason as the
 * dispatchers above. Returns true if @a cmd was one of ours.
 */
bool TestServer::executePvpWorld16(const std::string& cmd, const Json::Value& req, Json::Value& resp)
{
	if (cmd == "pvp_funds_shown")
	{
		SavedGame* save = _game->getSavedGame();
		if (!save)
		{
			resp["error"] = "no saved game";
			return true;
		}
		resp["funds"] = Json::Value::Int64(save->getFunds());
		resp["fundsShown"] = Json::Value::Int64(save->getFundsShown());
		// the finance graph's balance line: the funds history and what each month is shown as
		Json::Value history(Json::arrayValue), shown(Json::arrayValue);
		for (size_t i = 0; i < save->getFundsList().size(); ++i)
		{
			history.append(Json::Value::Int64(save->getFundsList().at(i)));
			shown.append(Json::Value::Int64(save->getFundsHistoryShown(i)));
		}
		resp["fundsList"] = history;
		resp["fundsListShown"] = shown;
		resp["alienHere"] = save->pvpOneWorldAlienHere();
		resp["alienPeer"] = save->pvpOneWorldAlienPeer();
		resp["ok"] = true;
		return true;
	}
	if (cmd == "send_peer_message")
	{
		const Json::Value& message = req["message"];
		if (!message.isObject() || !message.isMember("state"))
		{
			resp["error"] = "send_peer_message needs message.state";
			return true;
		}
		// {seat: 1..3} on the host: to this player alone
		const int seat = faultSeat(cmd, req, resp);
		if (seat > 0)
			resp["ok"] = CoopNet::sendTo(seat, message);
		else if (seat == 0)
		{
			CoopNet::sendToHost(message);
			resp["ok"] = true;
		}
		return true;
	}
	if (cmd == "base_set_raw")
	{
		// TEST-ONLY: writes the base at list index <base> directly, with no screen and no order: "name" (may be empty, as
		// an older save can hold it), "lon" / "lat" (0 and 0: a base that was never placed). Answers the values now.
		SavedGame* save = _game->getSavedGame();
		const int index = req.get("base", 0).asInt();
		if (!save || index < 0 || index >= (int)save->getBases()->size())
		{
			resp["error"] = "base_set_raw: no such base";
			return true;
		}
		Base* base = save->getBases()->at(index);
		if (req.isMember("name")) base->setName(req["name"].asString());
		if (req.isMember("lon")) base->setLongitude(req["lon"].asDouble());
		if (req.isMember("lat")) base->setLatitude(req["lat"].asDouble());
		resp["name"] = base->getName();
		resp["lon"] = base->getLongitude();
		resp["lat"] = base->getLatitude();
		resp["ok"] = true;
		return true;
	}
	if (cmd == "send_peer_text")
	{
		// Sends {text} to the partner as it is: a message no game would send.
		_game->getCoopMod()->sendTCPPacketData(req["text"].asString());
		resp["ok"] = true;
		return true;
	}
	if (cmd == "lobby_row_click")
	{
		// A real click on the row of player {name} in the lobby on top. {button}: "left" (the side) or "right" (nothing).
		TextList* rows = nullptr;
		if (LobbyMenu* lobby = topState<LobbyMenu>(_game))
			for (auto* s : lobby->getSurfaces())
				if (auto* list = dynamic_cast<TextList*>(s))
					rows = list;
		size_t row = 0;
		while (rows && row < rows->getTexts() && rows->getCellText(row, 0) != req["name"].asString())
			++row;
		if (!rows || row >= rows->getTexts())
		{
			resp["error"] = "no LobbyMenu on top with that player";
			return true;
		}
		Screen* scr = _game->getScreen();
		const double x = rows->getX() + rows->getWidth() / 2.0;
		const double y = rows->getRowY(row) + rows->getTextHeight(row) / 2.0;
		SDL_Event ev;
		memset(&ev, 0, sizeof(ev));
		ev.type = SDL_MOUSEMOTION;
		ev.motion.x = (Uint16)(x * scr->getXScale() + scr->getCursorLeftBlackBand());
		ev.motion.y = (Uint16)(y * scr->getYScale() + scr->getCursorTopBlackBand());
		const Uint16 wx = ev.motion.x, wy = ev.motion.y;
		SDL_PushEvent(&ev);
		for (int press = 1; press >= 0; --press)
		{
			memset(&ev, 0, sizeof(ev));
			ev.type = press ? SDL_MOUSEBUTTONDOWN : SDL_MOUSEBUTTONUP;
			ev.button.button = req.get("button", "left").asString() == "right" ? SDL_BUTTON_RIGHT : SDL_BUTTON_LEFT;
			ev.button.state = press ? SDL_PRESSED : SDL_RELEASED;
			ev.button.x = wx;
			ev.button.y = wy;
			SDL_PushEvent(&ev);
		}
		resp["row"] = (int)row;
		resp["ok"] = true;
		return true;
	}
	if (cmd == "pvp_bases_found")
	{
		// Pure read: each base of this machine's world and whether a UFO has found it (retaliation target).
		SavedGame* save = _game->getSavedGame();
		Json::Value bases(Json::arrayValue);
		if (save)
		{
			for (Base* xbase : *save->getBases())
			{
				Json::Value row;
				row["name"] = xbase->getName(_game->getLanguage());
				row["coopBaseId"] = xbase->_coop_base_id;
				row["found"] = xbase->getRetaliationTarget();
				bases.append(row);
			}
		}
		resp["bases"] = bases;
		resp["ok"] = true;
		return true;
	}
	return false;
}

/**
 * Base and roster screen test hooks, a further sub-dispatcher. execute()'s command chain hit
 * MSVC's C1061 nested-block limit once these commands joined it. Returns true
 * if @a cmd was one of ours (and @a resp was filled).
 */
bool TestServer::executeBaseScreens(const std::string& cmd, const Json::Value& req, Json::Value& resp)
{
	connectionTCP* coop = _game->getCoopMod();
	(void)coop;
	if (cmd == "craft_record")
	{
		// TEST command - READ-ONLY: the craft {craftId, craftType} at the base named {base} (either player's) as THIS
		// machine's world holds it. Reply {ok, name (the typed one, "" = none), skin, pilots, weapons [{type, disabled}],
		// items {type: count}}.
		Craft* craft = nullptr;
		if (_game->getSavedGame())
			for (auto* b : *_game->getSavedGame()->getBases())
				for (auto* c : *b->getCrafts())
					if (!craft && b->getName() == req.get("base", "").asString() && c->getId() == req.get("craftId", -1).asInt()
						&& c->getRules()->getType() == req.get("craftType", "").asString()) craft = c;
		if (!craft) { resp["error"] = "craft_record: craft not found"; return true; }
		YAML::YamlRootNodeWriter w;
		w.setAsMap();
		craft->save(w["craft"], _game->getMod()->getScriptGlobal());
		YAML::YamlRootNodeReader rd(w.emit(), "craft_record");
		std::string name;
		std::vector<int> pilots;
		rd["craft"].tryRead("name", name);
		rd["craft"].tryRead("pilots", pilots);
		resp["name"] = name;
		resp["skin"] = craft->getSkinIndex();
		resp["pilots"] = Json::Value(Json::arrayValue);
		for (int id : pilots) resp["pilots"].append(id);
		resp["weapons"] = Json::Value(Json::arrayValue);
		for (auto* cw : *craft->getWeapons())
		{
			Json::Value jw;
			jw["type"] = cw ? cw->getRules()->getType() : "";
			jw["disabled"] = cw && cw->isDisabled();
			resp["weapons"].append(jw);
		}
		resp["items"] = Json::Value(Json::objectValue);
		for (const auto& it : *craft->getItems()->getContents()) resp["items"][it.first->getType()] = it.second;
		resp["ok"] = true;
		return true;
	}
	if (cmd == "roster_record")
	{
		// TEST command - READ-ONLY: the soldiers of the base named {base} (either player's) in roster order, as THIS
		// machine's world holds them. Reply {ok, soldiers [{id, owner, name, gender, look, lookVariant, rank, armor}]}.
		for (auto* b : *_game->getSavedGame()->getBases())
		{
			if (b->getName() != req.get("base", "").asString()) continue;
			resp["soldiers"] = Json::Value(Json::arrayValue);
			for (auto* s : *b->getSoldiers())
			{
				Json::Value js;
				js["id"] = s->getId(); js["owner"] = s->getOwnerPlayerId(); js["name"] = s->getName();
				js["gender"] = (int)s->getGender(); js["look"] = (int)s->getLook(); js["lookVariant"] = s->getLookVariant();
				js["rank"] = (int)s->getRank(); js["armor"] = s->getArmor()->getType();
				resp["soldiers"].append(js);
			}
			resp["ok"] = true;
			return true;
		}
		resp["error"] = "roster_record: base not found";
		return true;
	}
	if (cmd == "target_names" || cmd == "open_target_info")
	{
		// TEST commands on THIS machine's mission sites ("site"), alien bases ("abase") and waypoints ("waypoint").
		// target_names, READ-ONLY: {ok, targets [{kind, id, marker, name (the typed one, "" = none)}]}.
		// open_target_info {kind, id}: push the REAL TargetInfoState for that target.
		SavedGame* sg = _game->getSavedGame();
		std::vector<std::pair<std::string, Target*>> all;
		for (auto* t : *sg->getMissionSites()) all.push_back({ "site", t });
		for (auto* t : *sg->getAlienBases()) all.push_back({ "abase", t });
		for (auto* t : *sg->getWaypoints()) all.push_back({ "waypoint", t });
		resp["targets"] = Json::Value(Json::arrayValue);
		Target* wanted = nullptr;
		for (const auto& entry : all)
		{
			Json::Value jt;
			jt["kind"] = entry.first; jt["id"] = entry.second->getId(); jt["marker"] = entry.second->getType();
			const std::string shown = entry.second->getName(_game->getLanguage());
			jt["name"] = shown == entry.second->getDefaultName(_game->getLanguage()) ? "" : shown;
			resp["targets"].append(jt);
			if (entry.first == req.get("kind", "").asString() && entry.second->getId() == req.get("id", -1).asInt())
				wanted = entry.second;
		}
		GeoscapeState* gs = findState<GeoscapeState>(_game);
		if (cmd == "open_target_info" && (!wanted || !gs)) { resp["error"] = "open_target_info: target not found"; return true; }
		if (cmd == "open_target_info") _game->pushState(new TargetInfoState(wanted, gs->getGlobe()));
		resp["ok"] = true;
		return true;
	}
	if (cmd == "craft_deassign")
	{
		// The Select Squad screen's de-assign buttons, through the real handlers:
		// all:true = "de-assign all soldiers at the base", else the craft's crew.
		// Params: base (name), craft_id, craft_type. In a one-world campaign the
		// unseats go to the host (async: poll the craft afterwards).
		const std::string daBase = req.get("base", "").asString();
		const int daId = req.get("craft_id", -1).asInt();
		const std::string daType = req.get("craft_type", "STR_SKYRANGER").asString();
		Base* base = nullptr;
		size_t craftIdx = 0;
		if (_game->getSavedGame())
			for (auto* b : *_game->getSavedGame()->getBases())
			{
				if (b->getName() != daBase) continue;
				for (size_t i = 0; i < b->getCrafts()->size(); ++i)
					if (b->getCrafts()->at(i)->getId() == daId
						&& b->getCrafts()->at(i)->getRules()->getType() == daType)
					{ base = b; craftIdx = i; }
			}
		if (!base)
			resp["error"] = "craft not found at that base";
		else
		{
			CraftSoldiersState* st = new CraftSoldiersState(base, craftIdx);
			if (req.get("all", false).asBool()) st->btnDeassignAllSoldiersClick(nullptr);
			else st->btnDeassignCraftSoldiersClick(nullptr);
			delete st;
			resp["ok"] = true;
		}
	}
	else if (cmd == "craft_loadout" || cmd == "craft_armor_seat")
	{
		// craft_loadout: the craft equipment templates (the global loadout
		// hotkeys). op "set" writes slot <index> on THIS machine (items:
		// {type: qty}); op "load" runs the real CraftEquipmentState template
		// load on the base's craft (only_add = the "add on top" variant) and
		// reports the listed item types it considered and any dialog it
		// opened (then closed).
		// craft_armor_seat: the craft armor screen's ctrl-click on soldier
		// <soldier_id> (seat / unseat on that craft), through its real body.
		// Both take base (name), craft_id, craft_type ("load" and the seat).
		const std::string clOp = req.get("op", "load").asString();
		const int clIndex = req.get("index", 0).asInt();
		const std::string clBase = req.get("base", "").asString();
		const int clId = req.get("craft_id", -1).asInt();
		const std::string clType = req.get("craft_type", "STR_SKYRANGER").asString();
		Base* base = nullptr;
		size_t craftIdx = 0;
		if (_game->getSavedGame())
			for (auto* b : *_game->getSavedGame()->getBases())
			{
				if (b->getName() != clBase) continue;
				for (size_t i = 0; i < b->getCrafts()->size(); ++i)
					if (b->getCrafts()->at(i)->getId() == clId
						&& b->getCrafts()->at(i)->getRules()->getType() == clType)
					{ base = b; craftIdx = i; }
			}
		if (cmd == "craft_loadout" && clOp == "set")
		{
			if (!_game->getSavedGame() || clIndex < 0
				|| clIndex >= SavedGame::MAX_CRAFT_LOADOUT_TEMPLATES)
				resp["error"] = "no save or bad template index";
			else
			{
				ItemContainer* tmpl = _game->getSavedGame()->getGlobalCraftLoadout(clIndex);
				tmpl->clear();
				const Json::Value& items = req["items"];
				std::string bad;
				for (const auto& type : items.getMemberNames())
				{
					const RuleItem* rule = _game->getMod()->getItem(type, false);
					if (!rule) { bad = type; continue; }
					if (items[type].asInt() > 0) tmpl->addItem(rule, items[type].asInt());
				}
				_game->getSavedGame()->setGlobalCraftLoadoutName(clIndex,
					req.get("name", "Harness template").asString());
				if (!bad.empty()) resp["error"] = "unknown item " + bad;
				else resp["ok"] = true;
			}
		}
		else if (!base)
			resp["error"] = "craft not found at that base";
		else if (cmd == "craft_loadout")
		{
			const size_t depth = _game->getStates().size();
			CraftEquipmentState* ces = new CraftEquipmentState(base, craftIdx);
			_game->pushState(ces);
			ces->loadGlobalLoadout(clIndex, req.get("only_add", false).asBool());
			Json::Value listed(Json::arrayValue);
			for (const auto& type : ces->harnessListedItems()) listed.append(type);
			resp["listed"] = listed;
			Json::Value dialogs(Json::arrayValue);
			size_t at = 0;
			for (State* s : _game->getStates())
				if (at++ > depth) dialogs.append(typeid(*s).name());
			resp["dialogs"] = dialogs;
			while (_game->getStates().size() > depth) _game->popState();
			resp["ok"] = true;
		}
		else
		{
			const int sid = req.get("soldier_id", -1).asInt();
			CraftArmorState* cas = new CraftArmorState(base, craftIdx);
			const bool clicked = cas->harnessCtrlClick(sid);
			delete cas;
			resp["clicked"] = clicked;
			if (clicked) resp["ok"] = true;
			else resp["error"] = "soldier not on the craft armor list (or its craft is out)";
		}
	}
	else if (cmd == "soldiers_reorder")
	{
		// Drive the open SoldiersState's real reorder handlers: action
		// "move_up" / "move_down" (row = displayed row; max, default true, moves
		// it to the top / bottom like a right-click, false moves one place like
		// a left-click) or "sort" (sort = combobox index; 2 = name).
		SoldiersState* st = findState<SoldiersState>(_game);
		std::string action = req.get("action", "").asString();
		const bool max = req.get("max", true).asBool();
		if (!st)
			resp["error"] = "no SoldiersState in state stack";
		else if (action == "move_up")
		{
			st->moveSoldierUp(nullptr, (unsigned int)req.get("row", 1).asInt(), max);
			resp["ok"] = true;
		}
		else if (action == "move_down")
		{
			st->moveSoldierDown(nullptr, (unsigned int)req.get("row", 0).asInt(), max);
			resp["ok"] = true;
		}
		else if (action == "sort")
		{
			st->harnessSort((size_t)req.get("sort", 2).asInt());
			resp["ok"] = true;
		}
		else
			resp["error"] = "soldiers_reorder: unknown action";
	}
	else if (cmd == "roster_screen")
	{
		// Drive the TOP roster screen's real sort / reorder handlers: the
		// martial or psi training list, crew armor or craft crew. action
		// "sort" (sort = combobox index), "move_up" / "move_down" (row = shown
		// row, moved to the top / bottom like a right-click; max false: one place
		// like a left-click) or "view" (only report). Replies
		// with the screen and the soldier ids it shows, in its order.
		State* top = _game->getStates().empty() ? nullptr : _game->getStates().back();
		const std::string action = req.get("action", "view").asString();
		const size_t sortIdx = (size_t)req.get("sort", 2).asInt();
		const unsigned int row = (unsigned int)req.get("row", 1).asInt();
		const bool max = req.get("max", true).asBool();
		std::vector<int> shown;
		bool known = true;
		auto drive = [&](auto* st, const char* name)
		{
			resp["screen"] = name;
			if (action == "sort") st->harnessSort(sortIdx);
			else if (action == "move_up") st->moveSoldierUp(nullptr, row, max);
			else if (action == "move_down") st->moveSoldierDown(nullptr, row, max);
			else if (action != "view") known = false;
			shown = st->harnessDisplayedSoldierIds();
		};
		// "toggle" (soldier_id) / "assign_all" / "deassign_all": the training
		// screens' real click and assign-all / de-assign-all key handlers.
		const bool trainingAction = action == "toggle" || action == "assign_all"
			|| action == "deassign_all";
		const int soldierId = req.get("soldier_id", -1).asInt();
		if (trainingAction && dynamic_cast<AllocateTrainingState*>(top))
		{
			auto* t = dynamic_cast<AllocateTrainingState*>(top);
			resp["screen"] = "training";
			known = t->harnessTraining(action, soldierId);
			shown = t->harnessDisplayedSoldierIds();
			if (!known) resp["error"] = "soldier not on the training screen";
		}
		else if (trainingAction && dynamic_cast<AllocatePsiTrainingState*>(top))
		{
			auto* p = dynamic_cast<AllocatePsiTrainingState*>(top);
			resp["screen"] = "psi_training";
			known = p->harnessTraining(action, soldierId);
			shown = p->harnessDisplayedSoldierIds();
			if (!known) resp["error"] = "soldier not on the psi training screen";
		}
		else if (trainingAction)
		{
			resp["error"] = "no training screen on top";
			known = false;
		}
		else if (auto* t = dynamic_cast<AllocateTrainingState*>(top)) drive(t, "training");
		else if (auto* p = dynamic_cast<AllocatePsiTrainingState*>(top)) drive(p, "psi_training");
		else if (auto* a = dynamic_cast<CraftArmorState*>(top)) drive(a, "craft_armor");
		else if (auto* c = dynamic_cast<CraftSoldiersState*>(top)) drive(c, "craft_soldiers");
		else
		{
			resp["error"] = "no roster screen on top";
			known = false;
		}
		if (known)
		{
			Json::Value ids(Json::arrayValue);
			for (int id : shown) ids.append(id);
			resp["displayed"] = ids;
			resp["ok"] = true;
		}
		else if (!resp.isMember("error"))
			resp["error"] = "roster_screen: unknown action";
	}
	else if (cmd == "soldiers_view")
	{
		// Pick the open SoldiersState's screen action (a soldier
		// transformation name, or STR_SOLDIER_INFO) through its real handler
		// and report the soldier ids the list then shows.
		SoldiersState* st = findState<SoldiersState>(_game);
		const std::string action = req.get("action", "STR_SOLDIER_INFO").asString();
		if (!st)
			resp["error"] = "no SoldiersState in state stack";
		else if (!st->harnessSelectAction(action))
			resp["error"] = "screen action not offered: " + action;
		else
		{
			Json::Value ids(Json::arrayValue);
			for (int id : st->harnessDisplayedSoldierIds()) ids.append(id);
			resp["ids"] = ids;
			resp["ok"] = true;
		}
	}
	else if (cmd == "craft_error_messages")
	{
		// The message of every CraftErrorState on the state stack, bottom
		// first (the economy warning and the other host notices use it).
		Json::Value messages(Json::arrayValue);
		for (auto* s : _game->getStates())
			if (auto* ce = dynamic_cast<CraftErrorState*>(s))
				messages.append(ce->getMessage());
		resp["messages"] = messages;
		resp["ok"] = true;
	}
	else if (cmd == "production_complete_sell")
	{
		// Sell <count> of <item> at <base> through the random production
		// summary of the real ProductionCompleteState (its right-click sell).
		const std::string baseName = req.get("base", "").asString();
		const std::string item = req.get("item", "").asString();
		Base* target = nullptr;
		if (_game->getSavedGame())
			for (auto* b : *_game->getSavedGame()->getBases())
				if (b->getName() == baseName) { target = b; break; }
		GeoscapeState* geo = findState<GeoscapeState>(_game);
		if (!target)
			resp["error"] = "base not found: " + baseName;
		else if (!geo)
			resp["error"] = "no GeoscapeState in state stack";
		else if (!_game->getMod()->getItem(item, false))
			resp["error"] = "unknown item: " + item;
		else
		{
			ProductionCompleteState* pc = new ProductionCompleteState(target, item, geo);
			pc->harnessSellSummaryRow(item, req.get("count", 1).asInt());
			delete pc;
			resp["ok"] = true;
		}
	}
	else if (cmd == "soldier_carry")
	{
		// Every base soldier's state that the host's day step writes, on THIS
		// machine: all current stats, the exact wound recovery, missing health and
		// mana, the training flags, the psi improvement scores and the daily
		// dogfight-XP cache. action "set_wounds" instead sets recovery (whole
		// days), healthMissing and manaMissing of soldier <id> (owner <owner>) at
		// <base> on THIS machine only; call it on both machines for a fixture.
		const std::string action = req.get("action", "get").asString();
		SavedGame* sg = _game->getSavedGame();
		auto statsJson = [](const UnitStats& st)
		{
			Json::Value j;
			j["tu"] = st.tu; j["stamina"] = st.stamina; j["health"] = st.health;
			j["bravery"] = st.bravery; j["reactions"] = st.reactions; j["firing"] = st.firing;
			j["throwing"] = st.throwing; j["strength"] = st.strength;
			j["psiStrength"] = st.psiStrength; j["psiSkill"] = st.psiSkill;
			j["melee"] = st.melee; j["mana"] = st.mana;
			return j;
		};
		if (!sg)
			resp["error"] = "no saved game";
		else if (action == "get")
		{
			Json::Value arr(Json::arrayValue);
			for (auto* b : *sg->getBases())
				for (auto* s : *b->getSoldiers())
				{
					Json::Value j;
					j["base"] = b->getName();
					j["id"] = s->getId();
					j["owner"] = s->getOwnerPlayerId();
					j["stats"] = statsJson(*s->getCurrentStats());
					j["recovery"] = (double)s->getWoundRecoveryExact();
					j["healthMissing"] = s->getHealthMissing();
					j["manaMissing"] = s->getManaMissing();
					j["training"] = s->isInTraining();
					j["psiTraining"] = s->isInPsiTraining();
					j["trainingQueued"] = s->getReturnToTrainingWhenHealed();
					j["improvement"] = s->getImprovement();
					j["psiStrImprovement"] = s->getPsiStrImprovement();
					j["dogfight"] = statsJson(*s->getDailyDogfightExperienceCache());
					arr.append(j);
				}
			resp["soldiers"] = arr;
			resp["ok"] = true;
		}
		else if (action == "set_wounds")
		{
			const std::string baseName = req.get("base", "").asString();
			const int id = req.get("id", -1).asInt();
			const int owner = req.get("owner", -1).asInt();
			Soldier* soldier = nullptr;
			for (auto* b : *sg->getBases())
				if (b->getName() == baseName)
					for (auto* s : *b->getSoldiers())
						if (s->getId() == id && (owner < 0 || s->getOwnerPlayerId() == owner))
						{ soldier = s; break; }
			if (!soldier)
				resp["error"] = "soldier not found";
			else
			{
				soldier->setWoundRecovery(req.get("recovery", 0).asInt());
				soldier->setHealthMissing(req.get("healthMissing", 0).asInt());
				soldier->setManaMissing(req.get("manaMissing", 0).asInt());
				resp["ok"] = true;
			}
		}
		else
			resp["error"] = "unknown action: " + action;
	}
	else if (cmd == "template_save")
	{
		// The equipment template save dialogs, through their Save button body.
		// kind "layout": the open inventory (base or pre-battle) selects the
		// soldier whose name contains <unit> (optional; else the selected one)
		// and saves its layout into slot <index> as <name> (<armor> true = the
		// "save with armor" button). kind "craft": the craft equipment screen
		// of craft <craft_id>/<craft_type> at <base> saves into loadout slot
		// <index> as <name>. Both dialogs close as they do for a player.
		const std::string kind = req.get("kind", "layout").asString();
		const int index = req.get("index", 0).asInt();
		const std::string name = req.get("name", "").asString();
		const size_t depth = _game->getStates().size();
		if (kind == "layout")
		{
			InventoryState* inv = findState<InventoryState>(_game);
			SavedGame* sg = _game->getSavedGame();
			SavedBattleGame* bg = sg ? sg->getSavedBattle() : nullptr;
			Inventory* inventory = inv ? inv->getInventoryForTest() : nullptr;
			const std::string who = req.get("unit", "").asString();
			BattleUnit* unit = nullptr;
			if (bg && !who.empty())
				for (auto* u : *bg->getUnits())
				{
					Soldier* gs = u->getGeoscapeSoldier();
					if (u->getFaction() == FACTION_PLAYER && gs
						&& gs->getName().find(who) != std::string::npos)
					{ unit = u; break; }
				}
			if (!inv || !bg || !inventory)
				resp["error"] = "no open inventory";
			else if (index < 0 || index >= Options::oxceMaxEquipmentLayoutTemplates)
				resp["error"] = "bad layout slot";
			else if (!who.empty() && !unit)
				resp["error"] = "no player unit matching name: " + who;
			else
			{
				if (unit)
				{
					bg->setSelectedUnit(unit);
					inventory->setSelectedUnit(unit, true);
				}
				BattleUnit* selected = bg->getSelectedUnit();
				InventorySaveState* dialog = new InventorySaveState(inv);
				_game->pushState(dialog);
				dialog->harnessSave(index, name, req.get("armor", false).asBool());
				while (_game->getStates().size() > depth) _game->popState();
				resp["unit"] = selected && selected->getGeoscapeSoldier()
					? selected->getGeoscapeSoldier()->getName() : std::string();
				resp["ok"] = true;
			}
		}
		else if (kind == "craft")
		{
			const std::string baseName = req.get("base", "").asString();
			const int craftId = req.get("craft_id", -1).asInt();
			const std::string craftType = req.get("craft_type", "STR_SKYRANGER").asString();
			Base* base = nullptr;
			size_t craftIdx = 0;
			if (_game->getSavedGame())
				for (auto* b : *_game->getSavedGame()->getBases())
				{
					if (b->getName() != baseName) continue;
					for (size_t i = 0; i < b->getCrafts()->size(); ++i)
						if (b->getCrafts()->at(i)->getId() == craftId
							&& b->getCrafts()->at(i)->getRules()->getType() == craftType)
						{ base = b; craftIdx = i; }
				}
			if (!base)
				resp["error"] = "craft not found at that base";
			else if (index < 0 || index >= SavedGame::MAX_CRAFT_LOADOUT_TEMPLATES)
				resp["error"] = "bad craft loadout slot";
			else
			{
				CraftEquipmentState* screen = new CraftEquipmentState(base, craftIdx);
				_game->pushState(screen);
				// The open screen shows its list before the player presses Save.
				screen->harnessBuildList();
				CraftEquipmentSaveState* dialog = new CraftEquipmentSaveState(screen);
				_game->pushState(dialog);
				dialog->harnessSave(index, name);
				while (_game->getStates().size() > depth) _game->popState();
				resp["ok"] = true;
			}
		}
		else
			resp["error"] = "unknown kind: " + kind;
	}
	else if (cmd == "equipment_templates")
	{
		// This machine's saved equipment templates (describeEquipmentTemplates)
		// and, in a Separate campaign, the sets kept in each player's profile,
		// read back from the profile's saved form.
		SavedGame* sg = _game->getSavedGame();
		if (!sg)
			resp["error"] = "no world";
		else
		{
			describeEquipmentTemplates(sg, resp);
			Json::Value players(Json::objectValue);
			if (sg->isCoopSave() && sg->getCampaignType() == CoopCampaignType::Separate)
			{
				YAML::YamlRootNodeWriter writer;
				sg->getSeparateCampaign().save(writer);
				YAML::YamlString yaml = writer.emit();
				YAML::YamlRootNodeReader reader(yaml, "separateTemplatesHarness", false);
				for (const auto& player : reader["players"].children())
				{
					const std::string playerName = player["name"].readVal<std::string>("");
					SavedGame stored;
					if (const auto& node = player["equipmentTemplates"])
						stored.loadTemplates(node, _game->getMod());
					Json::Value set;
					describeEquipmentTemplates(&stored, set);
					players[playerName] = set;
				}
			}
			resp["players"] = players;
			resp["world"] = Json::Value::UInt64(reinterpret_cast<uintptr_t>(sg));
			resp["ok"] = true;
		}
	}
	else if (cmd == "close_inventory")
	{
		InventoryState* inv = findState<InventoryState>(_game);
		if (!inv) resp["error"] = "no InventoryState in state stack";
		else
		{
			inv->btnOkClick(nullptr);
			resp["ok"] = true;
		}
	}
	else if (cmd == "separate_faction_mission_state")
	{
		SavedGame* sg = _game->getSavedGame();
		if (!sg)
			resp["error"] = "no save";
		else
		{
			resp["monthsPassed"] = sg->getMonthsPassed();
			resp["ending"] = static_cast<int>(sg->getEnding());
			Json::Value players(Json::arrayValue);
			for (const auto& entry : sg->getSeparateCampaign().getPlayers())
			{
				Json::Value player;
				player["name"] = entry.first;
				player["faction"] = entry.second.faction;
				Json::Value factionResearch(Json::arrayValue);
				for (const auto& topic : entry.second.factionResearch)
					factionResearch.append(topic);
				player["factionResearch"] = factionResearch;
				Json::Value completed(Json::arrayValue);
				for (const auto& topic : entry.second.completedResearch)
					completed.append(topic);
				player["completedResearch"] = completed;
				players.append(player);
			}
			resp["players"] = players;
			Json::Value missions(Json::arrayValue);
			for (const AlienMission* mission : sg->getAlienMissions())
			{
				Json::Value item;
				item["id"] = mission->getId();
				item["type"] = mission->getRules().getType();
				item["ownerPlayerName"] = mission->getOwnerPlayerName();
				missions.append(item);
			}
			resp["alienMissions"] = missions;
			Json::Value sites(Json::arrayValue);
			for (const MissionSite* site : *sg->getMissionSites())
			{
				Json::Value item;
				item["id"] = site->getId();
				item["type"] = site->getRules()->getType();
				item["ownerPlayerName"] = site->getOwnerPlayerName();
				sites.append(item);
			}
			resp["missionSites"] = sites;
			Json::Value bases(Json::arrayValue);
			for (const AlienBase* base : *sg->getAlienBases())
			{
				Json::Value item;
				item["id"] = base->getId();
				item["type"] = base->getDeployment()->getType();
				item["ownerPlayerName"] = base->getOwnerPlayerName();
				item["discovered"] = base->isDiscovered();
				bases.append(item);
			}
			resp["alienBases"] = bases;
			resp["ok"] = true;
		}
	}
	else if (cmd == "probe_replicated_event_article")
	{
		// Runtime regression for Separate event rewards: press the real
		// GeoscapeEventState OK handler and require it to push ArticleState.
		// RuleEvent is intentionally retained for the lifetime of this short
		// harness process because GeoscapeEventState stores it by reference.
		const auto& articles = _game->getMod()->getUfopaediaList();
		if (articles.empty())
			resp["error"] = "mod has no Ufopaedia articles";
		else
		{
			const std::string article = req.get("article", articles.front()).asString();
			RuleEvent* eventRule = new RuleEvent("STR_COOP_EVENT_ARTICLE_PROBE");
			GeoscapeEventState* eventState = new GeoscapeEventState(*eventRule);
			eventState->setReplicatedResearchNames(article, "");
			_game->pushState(eventState);
			resp["article"] = article;
			resp["researchName"] = eventState->getResearchName();
			resp["ok"] = true;
		}
	}
	else if (cmd == "force_transfer_arrivals")
	{
		// Deterministically drive the authoritative host's real arrival path
		// without waiting several in-game days. Do not run this independently on
		// a replica: hostTransferArrived must be what delivers and removes the
		// matching Transfer there, just as it is during normal campaign time.
		std::string baseName = req.get("base", "").asString();
		Base* target = nullptr;
		if (_game->getSavedGame())
			for (Base* base : *_game->getSavedGame()->getBases())
				if (baseName.empty() || base->getName() == baseName)
				{ target = base; break; }
		GeoscapeState* geo = _game->getGeoscapeState();
		if (!connectionTCP::getServerOwner()) resp["error"] = "host only";
		else if (!target) resp["error"] = "base not found";
		else if (!geo) resp["error"] = "no GeoscapeState";
		else
		{
			int advanced = 0;
			Json::Value arrived(Json::arrayValue);
			for (Transfer* transfer : *target->getTransfers())
			{
				do // one advance() delivers a transfer of 0 hours too
				{
					transfer->advance(target);
					advanced++;
				} while (transfer->getHours() > 0);
				arrived.append(SharedEcon::arrivedTransfer(transfer));
			}
			SharedEcon::hostTransferArrived(
				_game, SharedEcon::baseIndex(_game, target), arrived);
			ItemsArrivingState* popup = new ItemsArrivingState(geo);
			Json::Value rowsJson(Json::arrayValue);
			for (const auto& row : popup->getAllRows())
			{
				Json::Value j;
				j["type"] = row.type;
				j["name"] = row.name;
				j["qty"] = row.qty;
				j["base"] = row.base;
				j["baseIdx"] = row.baseIdx;
				j["ownerSeat"] = row.ownerSeat;
				j["ownerPlayerName"] = row.ownerPlayerName;
				rowsJson.append(j);
			}
			resp["rows"] = (int)popup->getRows().size();
			if (!rowsJson.empty())
				SharedEcon::hostAlert(_game, "ItemsArrivingState", "", nullptr,
					-1, {}, {}, false, rowsJson);
			if (popup->getRows().empty())
			{
				delete popup;
			}
			else
			{
				geo->popup(popup);
			}
			resp["remaining"] = (int)target->getTransfers()->size();
			resp["advanced"] = advanced;
			resp["ok"] = true;
		}
	}
	else if (cmd == "sell_open_item")
	{
		// Exercise the SellState that is already open (for example a routed
		// Separate storage-overflow dialog), preserving its original Base*.
		SellState* ss = topState<SellState>(_game);
		if (!ss)
			resp["error"] = "sell state is not open";
		else
		{
			const std::string itemType = req.get("item", "").asString();
			const int count = req.get("count", 1).asInt();
			const bool ok = ss->harnessSellItem(itemType, count);
			resp["sent"] = ok;
			resp["ok"] = ok;
			if (!ok) resp["error"] = "no sellable row for item: " + itemType;
		}
	}
	else
	{
		return false;
	}
	return true;
}

namespace
{
// TEST-ONLY raise_error, below: one function per way an error can start or end a run.
struct ErrorBase { virtual ~ErrorBase() {} };
struct ErrorDerived : public ErrorBase { int value = 0; };

struct PureBase
{
	PureBase() { callIt(); }
	virtual ~PureBase() {}
	void callIt() { pure(); }
	virtual void pure() = 0;
};
struct PureDerived : public PureBase { void pure() override {} };

volatile int g_errorSink = 0;

void errorTypeCheck()
{
	// the type check of an object whose memory is gone: the C++ runtime catches the memory error itself and throws
	void* gone[4] = { (void*)0x10010, nullptr, nullptr, nullptr };
	ErrorDerived* d = dynamic_cast<ErrorDerived*>(reinterpret_cast<ErrorBase*>(gone));
	g_errorSink = d ? 1 : 0;
}

std::string errorHandledMemory()
{
	try
	{
		errorTypeCheck();
	}
	catch (const std::exception& e)
	{
		return e.what();
	}
	return std::string();
}

void errorMemory()
{
	volatile int* boom = nullptr;
	*boom = 0xE11;
}

void (*volatile g_errorCall)() = errorMemory; // a call the compiler cannot see into: it may throw

bool errorCaught()
{
#ifdef _MSC_VER
	__try
	{
		g_errorCall();
	}
	__except (EXCEPTION_EXECUTE_HANDLER)
	{
		return true;
	}
#endif
	return false;
}

void errorMemoryNoexcept() noexcept
{
	g_errorCall();
	g_errorSink = 2;
}

void errorMemoryTerminate()
{
#ifdef _MSC_VER
	__try
	{
		errorMemory();
	}
	__except (std::terminate(), 0)
	{
	}
#endif
}

void errorMemoryTwice()
{
	std::atomic<int> ready(0);
	auto fail = [&ready]() { ++ready; while (ready < 2) {} errorMemory(); };
	std::thread one(fail), two(fail);
	one.join();
	two.join();
}

#ifdef _MSC_VER
#pragma warning(push)
#pragma warning(disable : 4717) // it recurses on purpose
#endif
int errorStack(int depth)
{
	volatile char room[512];
	room[depth % 512] = (char)depth;
	return errorStack(depth + 1) + room[(depth + 1) % 512];
}
#ifdef _MSC_VER
#pragma warning(pop)
#endif
} // namespace

namespace
{
std::vector<std::string> g_atLoad; // TEST-ONLY inject_at_load: the inject_input requests that wait for the loading screen
Uint32 g_atLoadSeen = 0;           // when the loading screen was first seen with requests waiting; 0 = not yet
} // namespace

/**
 * TEST-ONLY inject_at_load: hands the waiting requests to inject_input once the loading screen has been up for 200 ms.
 */
void TestServer::injectAtLoad()
{
	if (g_atLoad.empty())
		return;
	const Uint32 now = SDL_GetTicks();
	if (g_atLoadSeen == 0)
		g_atLoadSeen = now;
	if (now - g_atLoadSeen < 200)
		return;
	const std::vector<std::string> lines = std::move(g_atLoad);
	g_atLoad.clear();
	g_atLoadSeen = 0;
	Log(LOG_INFO) << "[test] input while the data loads: " << lines.size();
	for (const std::string& line : lines)
		execute(line);
}

/**
 * TEST-ONLY commands for the loading screen and for pictures. Returns false for any other command.
 * inject_at_load {events: [{kind, key, x, y, ...}]}: no command runs while the loading screen is up. The events (fields as
 * for inject_input) wait here and are pushed during the next load of the data.
 * load_pictures {times, file}: loads the letters of the loading screen (they are part of the program), or the
 * picture <file> of an active mod, <times> times in a row on the main thread. The other threads go on meanwhile.
 * Response {loaded, failed, error}: the text of the last failure.
 */
bool TestServer::executeLoading(const std::string& cmd, const Json::Value& req, Json::Value& resp)
{
	if (cmd == "inject_at_load")
	{
		Json::FastWriter w;
		for (Json::Value event : req["events"])
		{
			event["cmd"] = "inject_input";
			g_atLoad.push_back(w.write(event));
		}
		g_atLoadSeen = 0;
		resp["waiting"] = (int)g_atLoad.size();
		resp["ok"] = true;
		return true;
	}
	if (cmd != "load_pictures")
		return false;
	const int times = req.get("times", 1).asInt();
	const std::string file = req.get("file", "").asString();
	int loaded = 0, failed = 0;
	std::string error;
	for (int i = 0; i < times; ++i)
	{
		try
		{
			if (file.empty())
			{
				Font font;
				font.loadTerminal();
			}
			else
			{
				Surface picture(1, 1);
				picture.loadImage(file);
			}
			++loaded;
		}
		catch (const std::exception& e)
		{
			++failed;
			error = e.what();
		}
	}
	resp["loaded"] = loaded;
	resp["failed"] = failed;
	resp["error"] = error;
	resp["ok"] = true;
	return true;
}

// raise_error {kind: step | step_memory}
static Uint32 g_errorStepUntil = 0; // 0 = not armed
static bool g_errorStepMemory = false;
static int g_errorStepCount = 0;

void coopTestStepError()
{
	if (g_errorStepUntil == 0)
		return;
	if (SDL_GetTicks() >= g_errorStepUntil)
	{
		g_errorStepUntil = 0;
		return;
	}
	++g_errorStepCount;
	if (g_errorStepMemory)
		errorTypeCheck();
	throw std::runtime_error("raise_error step");
}

/**
 * TEST-ONLY raise_error {kind}: a real error of the named kind in this process (Windows builds).
 * handled: a memory error that the C++ runtime catches and turns into an ordinary C++ error, which is caught here: the
 * game runs on and "text" answers that error's text. caught: the memory error of memory_noexcept, caught as it is; the
 * game runs on. Every other kind ends the game and has no answer: memory (on the
 * main thread), memory_noexcept (below a function that may not throw), memory_terminate (the C++ runtime ends the game
 * while the memory error is still being handled), memory_thread and cpp_thread (on a thread of
 * their own), memory_twice (on two threads at the same moment), cpp (a C++ error that nobody catches on the main thread), divide (a whole number divided by zero), abort,
 * pure_call, heap (damaged heap memory), stack (no stack left).
 * step and step_memory {ms}: an error that comes back in every frame. Each network step of the main loop fails for ms
 * milliseconds, with a C++ error or with the memory error of "handled". The game runs on. "count" answers how often the
 * step failed since the last such command (kind step_count only asks).
 */
bool TestServer::executeErrors(const std::string& cmd, const Json::Value& req, Json::Value& resp)
{
	if (cmd != "raise_error")
		return false;
	const std::string kind = req.get("kind", "").asString();
	Log(LOG_INFO) << "[coop-test] raise_error " << kind;
	if (kind == "handled")
	{
		resp["text"] = errorHandledMemory();
		resp["ok"] = !resp["text"].asString().empty();
	}
	else if (kind == "caught")
		resp["ok"] = errorCaught();
	else if (kind == "step" || kind == "step_memory" || kind == "step_count")
	{
		resp["count"] = g_errorStepCount;
		if (kind != "step_count")
		{
			g_errorStepMemory = kind == "step_memory";
			g_errorStepUntil = SDL_GetTicks() + req.get("ms", 1000u).asUInt();
			g_errorStepCount = 0;
		}
		resp["ok"] = true;
	}
	else if (kind == "memory")
		errorMemory();
	else if (kind == "memory_noexcept")
		errorMemoryNoexcept();
	else if (kind == "memory_thread")
		std::thread([]() { errorMemory(); }).join();
	else if (kind == "memory_terminate")
		errorMemoryTerminate();
	else if (kind == "memory_twice")
		errorMemoryTwice();
	else if (kind == "cpp_thread")
		std::thread([]() { throw std::runtime_error("raise_error cpp_thread"); }).join();
	else if (kind == "cpp")
	{
		g_errorThrowInPump = true;
		resp["ok"] = true;
	}
	else if (kind == "divide")
	{
		volatile int zero = 0;
		g_errorSink = 7 / zero;
	}
	else if (kind == "abort")
		std::abort();
	else if (kind == "pure_call")
		PureDerived();
#ifdef _WIN32
	else if (kind == "heap")
	{
		char* block = (char*)HeapAlloc(GetProcessHeap(), 0, 64);
		HeapFree(GetProcessHeap(), 0, block);
		HeapFree(GetProcessHeap(), 0, block);
		resp["error"] = "raise_error: the damaged heap was not noticed";
	}
#endif
	else if (kind == "stack")
		g_errorSink = errorStack(1);
	else
		resp["error"] = "raise_error: unknown kind";
	return true;
}

/**
 * Open base window hooks: window_open leaves one of the windows that hold a live object of a base open, as a player does
 * who has not answered it yet; window_craft names the craft that the open crew armor screen works on.
 * window_open {window: production | research (item: rule name, a new one unless running: true, people: how many to
 * assign) | dismantle (x, y) | craft_info | craft_weapons (weapon) | craft_armor | craft_pilots (craft_type, craft_id),
 * base: index, default 0}.
 */
bool TestServer::executeOpenWindows(const std::string& cmd, const Json::Value& req, Json::Value& resp)
{
	SavedGame* save = _game->getSavedGame();
	if (cmd == "auto_ready")
	{
		// {on}: this machine presses READY by itself in every lobby, also when a window lies over it
		CoopLobby::testAutoReady(req.get("on", true).asBool());
		resp["ok"] = true;
		return true;
	}
	if (cmd == "press_ready")
	{
		// {on}: this player's READY button in the lobby
		CoopLobby::press(_game, req.get("on", true).asBool());
		resp["ready"] = CoopLobby::ready(CoopPlayers::mySeat());
		resp["ok"] = true;
		return true;
	}
	if (cmd == "chat_lines" || cmd == "chat_open")
	{
		// chat_open {on}: the chat window. Both answer with the lines of this machine, each with the seat of its writer, and
		// with the place of each line in the open window ("drawn"). To write a line: chat_say.
		ChatMenu* chat = _game->getCoopMod()->getChatMenu();
		if (!chat)
		{
			resp["error"] = "no chat on this machine";
			return true;
		}
		if (cmd == "chat_open")
			chat->setActive(req.get("on", true).asBool());
		for (size_t i = 0; i < chat->getDrawnLines().size(); ++i)
		{
			Json::Value line;
			line["y"] = chat->getDrawnLines()[i].first;
			line["h"] = chat->getDrawnLines()[i].second;
			for (const std::string& row : chat->getDrawnRows()[i])
				line["rows"].append(row);
			resp["drawn"].append(line);
		}
		resp["lines"] = Json::arrayValue;
		for (const ChatMessage& line : chat->getMessages())
		{
			Json::Value shown;
			shown["player"] = line.player;
			shown["text"] = line.text;
			shown["seat"] = line.seat; // -1 = the game itself
			resp["lines"].append(shown);
		}
		resp["ok"] = true;
		return true;
	}
	if (cmd == "window_craft")
	{
		CraftArmorState* armor = findState<CraftArmorState>(_game);
		const int baseId = req.get("base", 0).asInt();
		if (!armor || !save || baseId < 0 || baseId >= (int)save->getBases()->size())
		{
			resp["error"] = "window_craft: no crew armor screen, or a bad base index";
			return true;
		}
		const auto& crafts = *save->getBases()->at(baseId)->getCrafts();
		const size_t index = armor->harnessCraftIndex();
		resp["index"] = (int)index;
		resp["craftId"] = index < crafts.size() ? crafts[index]->getId() : -1;
		resp["craftType"] = index < crafts.size() ? crafts[index]->getRules()->getType() : "";
		resp["ok"] = true;
		return true;
	}
	if (cmd != "window_open")
		return false;
	const std::string window = req.get("window", "").asString();
	const std::string item = req.get("item", "").asString();
	const bool running = req.get("running", false).asBool();
	const int people = req.get("people", 0).asInt();
	const int baseId = req.get("base", 0).asInt();
	resp["error"] = "window_open: nothing to open for " + window;
	if (!save || baseId < 0 || baseId >= (int)save->getBases()->size())
		return true;
	Base* base = save->getBases()->at(baseId);
	State* opened = nullptr;
	if (window == "production")
	{
		ManufactureInfoState* info = nullptr;
		if (running)
		{
			for (auto* p : base->getProductions())
				if (p->getRules()->getName() == item) info = new ManufactureInfoState(base, p);
		}
		else if (RuleManufacture* rule = _game->getMod()->getManufacture(item, false))
		{
			_game->pushState(new ManufactureState(base)); // a new production closes the window under it too
			info = new ManufactureInfoState(base, rule);
		}
		if (info && people > 0) info->harnessAssign(people);
		opened = info;
	}
	else if (window == "research")
	{
		ResearchInfoState* info = nullptr;
		if (running)
		{
			for (auto* p : base->getResearch())
				if (p->getRules()->getName() == item) info = new ResearchInfoState(base, p);
		}
		else if (RuleResearch* rule = _game->getMod()->getResearch(item, false))
			info = new ResearchInfoState(base, rule);
		if (info && people > 0) info->harnessAssign(people);
		opened = info;
	}
	else if (window == "dismantle")
	{
		for (auto* f : *base->getFacilities())
			if (f->getX() == req.get("x", -1).asInt() && f->getY() == req.get("y", -1).asInt())
				opened = new DismantleFacilityState(base, nullptr, f); // the view is for the campaigns that apply it here
	}
	else
	{
		for (size_t i = 0; i < base->getCrafts()->size(); ++i)
		{
			const Craft* c = base->getCrafts()->at(i);
			if (c->getId() != req.get("craft_id", -1).asInt() || c->getRules()->getType() != req.get("craft_type", "").asString()) continue;
			if (window == "craft_info") opened = new CraftInfoState(base, i);
			else if (window == "craft_weapons") opened = new CraftWeaponsState(base, i, req.get("weapon", 0).asUInt());
			else if (window == "craft_armor") opened = new CraftArmorState(base, i);
			else if (window == "craft_pilots") opened = new CraftPilotsState(base, i);
		}
	}
	if (!opened)
		return true;
	_game->pushState(opened);
	resp.removeMember("error");
	resp["window"] = window;
	resp["ok"] = true;
	return true;
}

std::string TestServer::execute(const std::string& line)
{
	Json::Value req;
	Json::Value resp;
	resp["ok"] = false;

	Json::CharReaderBuilder rb;
	std::unique_ptr<Json::CharReader> reader(rb.newCharReader());
	std::string errs;
	if (!reader->parse(line.data(), line.data() + line.size(), &req, &errs))
	{
		resp["error"] = "bad json: " + errs;
	}
	else
	{
		std::string cmd = req.get("cmd", "").asString();
		connectionTCP* coop = _game->getCoopMod();

		if (executeBattle12(cmd, req, resp))
		{
			// handled by the battlescape item/fire dispatcher (issue #74)
		}
		else if (executeIntrospect13(cmd, req, resp))
		{
			// handled by the battle-lane introspection dispatcher
		}
		else if (executeShared10(cmd, req, resp))
		{
			// handled by the dispatcher above
		}
		else if (cmd == "ping")
		{
			resp["ok"] = true;
			resp["pong"] = true;
		}
		else if (cmd == "coop_stats")
		{
			// Repro readout: TX-queue drop count (the "TX queue full" bug) plus
			// the last measured coop ping. txDropCount > 0 means the geoscape
			// heartbeat flood overran the send thread on this instance.
			resp["ok"] = true;
			resp["txDropCount"] = Json::UInt64(CoopLines::dropped());
			std::string p = coop ? coop->getPing() : std::string();
			resp["ping"] = p.empty() ? std::string("0") : p;
			resp["coopStatic"] = connectionTCP::getCoopStatic();
		}
		else if (cmd == "quit")
		{
			_game->quit();
			resp["ok"] = true;
		}
		else if (cmd == "get_state")
		{
			Json::Value states(Json::arrayValue);
			// Left inline - dumps every state's name into a container, not a find
			for (auto* s : _game->getStates())
			{
				states.append(typeid(*s).name());
			}
			resp["states"] = states;
			// True while the top state is a main menu whose init() has not run yet (or the GoToMainMenuState that
			// pushes one). The game loop pumps test commands BEFORE it inits a newly pushed state, so a join sent now would be
			// wiped by MainMenuState::init's disconnectTCP + resetSession. The harness waits for false before every join.
			const State* topGS = _game->getStates().empty() ? nullptr : _game->getStates().back();
			const MainMenuState* menuGS = dynamic_cast<const MainMenuState*>(topGS);
			resp["mainMenuInitPending"] = (menuGS && !menuGS->coopInitDone()) || dynamic_cast<const GoToMainMenuState*>(topGS) != nullptr;
			resp["ok"] = true;
		}
		else if (cmd == "pedia_state")
		{
			// THIS machine's Ufopaedia screens (kind,
			// depth, nerds, article id, a top SelectState's TextList rows), the viewer's seat and mode,
			// and per requested id {live: vanilla, seat: coopSeatArticleAvailable}. Read-only, test-only.
			const auto& stPS = _game->getStates();
			State* topPS = stPS.empty() ? nullptr : stPS.back();
			int depthPS = 0, nerdsPS = 0;
			std::string articlePS;
			for (auto* s : stPS)
			{
				if (auto* as = dynamic_cast<ArticleState*>(s)) { ++depthPS; articlePS = as->getId(); }
				else if (dynamic_cast<StatsForNerdsState*>(s)) { ++depthPS; ++nerdsPS; }
				else if (dynamic_cast<UfopaediaStartState*>(s) || dynamic_cast<UfopaediaSelectState*>(s)) ++depthPS;
			}
			resp["top"] = topPS ? typeid(*topPS).name() : "";
			resp["kind"] = dynamic_cast<UfopaediaStartState*>(topPS) ? "start"
				: dynamic_cast<UfopaediaSelectState*>(topPS) ? "select"
				: dynamic_cast<ArticleState*>(topPS) ? "article"
				: dynamic_cast<StatsForNerdsState*>(topPS) ? "nerds" : "none";
			resp["depth"] = depthPS;
			resp["nerds"] = nerdsPS;
			resp["article"] = articlePS;
			Json::Value rowsPS(Json::arrayValue), rowYPS(Json::arrayValue), rowHPS(Json::arrayValue);
			std::vector<TextList*> listsPS;
			if (auto* sel = dynamic_cast<UfopaediaSelectState*>(topPS))
				for (auto* s : sel->getSurfaces())
					if (auto* tl = dynamic_cast<TextList*>(s)) listsPS.push_back(tl);
			resp["lists"] = (int)listsPS.size();
			if (listsPS.size() == 1)
			{
				TextList* tl = listsPS[0];
				for (size_t r = 0; r < tl->getTexts(); ++r)
				{
					rowsPS.append(tl->getCellText(r, 0));
					rowYPS.append(tl->getRowY(r));
					rowHPS.append(tl->getTextHeight(r));
				}
				Json::Value rect(Json::arrayValue);
				rect.append(tl->getX()); rect.append(tl->getY()); rect.append(tl->getWidth()); rect.append(tl->getHeight());
				resp["listRect"] = rect;
				resp["scroll"] = (int)tl->getScroll();
			}
			resp["rows"] = rowsPS; resp["rowY"] = rowYPS; resp["rowH"] = rowHPS;
			const int seatPS = coopBattleAuthority().localSeat.load();
			resp["localSeat"] = seatPS;
			resp["separate"] = coopResearchSeparate(_game);
			SavedGame* livePS = _game->getSavedGame();
			Json::Value availPS(Json::objectValue);
			for (const auto& idV : req["ids"])
			{
				Json::Value e(Json::objectValue);
				ArticleDefinition* def = _game->getMod()->getUfopaediaArticle(idV.asString(), false);
				if (!def) e["error"] = "no article";
				else if (!livePS) e["error"] = "no save";
				else
				{
					e["live"] = Ufopaedia::isArticleAvailable(livePS, def);
					e["seat"] = coopSeatArticleAvailable(_game, seatPS, def);
				}
				availPS[idV.asString()] = e;
			}
			resp["avail"] = availPS;
			resp["ok"] = true;
		}
		else if (cmd == "world_state")
		{
			// issue #82: the invariant the battlescape-palette bug violated - at the main
			// menu there is no world at all. Asserting this beats asserting palette bytes:
			// it catches an exit point that skipped the GoToMainMenuState teardown even
			// when nothing on screen visibly changes colour.
			SavedGame* save = _game->getSavedGame();
			resp["has_save"] = (save != 0);
			resp["has_battle"] = (save != 0 && save->getSavedBattle() != 0);
			resp["ok"] = true;
		}
		else if (cmd == "open_load_menu")
		{
			// issue #82: the LOAD GAME list is where a leaked battlescape palette is
			// visible. Pushed with OPT_MENU because that is the reported repro - the
			// list opened from the main menu, with no battle anywhere in sight.
			_game->pushState(new ListLoadState(OPT_MENU));
			resp["ok"] = true;
		}
		else if (cmd == "pop_state")
		{
			// Pop the top state, whatever it is (the load list has no dedicated hook).
			if (_game->getStates().size() < 2)
			{
				resp["error"] = "refusing to pop the last state";
			}
			else if (testServerRestreamOwned(_game->getStates().back()))
			{
				// a world load or its hold closes itself; a raw pop loses the world
				resp["error"] = "pop_state: restream-owned state (closes itself; not popped)";
				resp["refused"] = "restream";
				resp["wait"] = true;
			}
			else
			{
				_game->popState();
				resp["ok"] = true;
			}
		}
		else if (cmd == "open_server_browser")
		{
			// Push the coop Server Browser so its rendezvous-server combobox can
			// be inspected. Requires a SavedGame (the ctor reads getCountries());
			// drivers bootstrap one via open_new_game/place_first_base first.
			if (!_game->getSavedGame())
			{
				resp["ok"] = false;
				resp["error"] = "no SavedGame; bootstrap a game before opening the browser";
			}
			else
			{
				_game->pushState(new ServerList());
				resp["ok"] = true;
			}
		}
		else if (cmd == "newbattle_ok")
		{
			// OK on the skirmish setup screen: for a co-op host this is the real
			// START (it releases the client from the lobby and generates the map).
			NewBattleState* nb = findState<NewBattleState>(_game);
			if (!nb)
			{
				resp["error"] = "no NewBattleState in state stack";
			}
			else
			{
				nb->btnOkClick(nullptr);
				resp["ok"] = true;
			}
		}
		else if (cmd == "newbattle_hotseat")
		{
			// issue #136: arm/disarm local hotseat from the New Battle screen,
			// then let newbattle_ok START the battle with the flag honored.
			NewBattleState* nb = findState<NewBattleState>(_game);
			if (!nb)
			{
				resp["error"] = "no NewBattleState in state stack";
			}
			else
			{
				nb->harnessSetHotseat(req.get("on", true).asBool());
				resp["hotseat"] = connectionTCP::_isHotseatActive;
				resp["ok"] = true;
			}
		}
		else if (cmd == "newbattle_seat_soldier")
		{
			// Stamp one soldier
			// assigned to the New Battle screen's currently selected craft
			// with a coop seat, BEFORE newbattle_ok generates the battle -
			// see NewBattleState::harnessSeatOneSoldier()'s own doc comment
			// for why a plain classic skirmish otherwise leaves every
			// soldier at seat 0 (host). Optional "index" (default 0)
			// selects the Nth soldier on the craft, so a second call with a
			// different index stamps a SECOND, different soldier to the
			// same seat.
			NewBattleState* nb = findState<NewBattleState>(_game);
			if (!nb)
			{
				resp["error"] = "no NewBattleState in state stack";
			}
			else
			{
				const int seat = req.get("seat", 1).asInt();
				const int index = req.get("index", 0).asInt();
				const int soldierId = nb->harnessSeatOneSoldier(seat, index);
				if (soldierId < 0)
				{
					resp["error"] = "newbattle_seat_soldier: craft has no soldier at that index";
				}
				else
				{
					resp["soldierId"] = soldierId;
					resp["ok"] = true;
				}
			}
		}
		else if (cmd == "newbattle_mission")
		{
			// Test-only: pick the NEW BATTLE
			// screen's mission by ruleset name before newbattle_ok generates
			// the battle. The door atom's fixture must CONTAIN a door, and with
			// the default selection that is a property of the map ROLL, not of
			// the fixture (measured: 2/7/11 doors, none of them ufo doors, over
			// three boots). With no "type" the command just REPORTS the list,
			// so a test can choose one this build actually offers.
			NewBattleState* nb = findState<NewBattleState>(_game);
			if (!nb)
			{
				resp["error"] = "no NewBattleState in state stack";
			}
			else
			{
				Json::Value types(Json::arrayValue);
				for (const std::string& t : nb->harnessMissionTypes())
					types.append(t);
				resp["missionTypes"] = types;
				resp["before"] = nb->settingsKey();
				if (req.isMember("type"))
				{
					const std::string want = req["type"].asString();
					if (!nb->harnessSelectMission(want))
						resp["error"] = "newbattle_mission: this build does not offer '" + want + "'";
					else
					{
						resp["selected"] = want;
						resp["ok"] = true;
					}
				}
				else
				{
					resp["ok"] = true;
				}
			}
		}
		else if (cmd == "newbattle_craft")
		{
			// Pin the skirmish craft by ruleset name before
			// newbattle_ok generates the battle - the Lightning-contact fixtures
			// need a craft whose own map data carries a known door (LIGHTNIN.MCD
			// record 40, the only UFO_Door tile). With no "type" the command just
			// REPORTS the list, mirroring newbattle_mission above.
			NewBattleState* nb = findState<NewBattleState>(_game);
			if (!nb)
			{
				resp["error"] = "no NewBattleState in state stack";
			}
			else
			{
				Json::Value crafts(Json::arrayValue);
				for (const std::string& t : nb->harnessCrafts())
					crafts.append(t);
				resp["crafts"] = crafts;
				if (req.isMember("type"))
				{
					const std::string want = req["type"].asString();
					if (!nb->harnessSelectCraft(want))
						resp["error"] = "newbattle_craft: this build does not offer '" + want + "'";
					else
					{
						resp["selected"] = want;
						resp["ok"] = true;
					}
				}
				else
				{
					resp["ok"] = true;
				}
			}
		}
		else if (cmd == "newbattle_race")
		{
			// Pin the alien race by ruleset name from the list
			// cbxMissionChange built for the CURRENT mission - MUST be called after
			// newbattle_mission (that handler rebuilds _alienRaces; picking a race
			// first would select from the wrong list). With no "race" the command
			// just REPORTS the list, mirroring newbattle_mission above.
			NewBattleState* nb = findState<NewBattleState>(_game);
			if (!nb)
			{
				resp["error"] = "no NewBattleState in state stack";
			}
			else
			{
				Json::Value races(Json::arrayValue);
				for (const std::string& t : nb->harnessAlienRaces())
					races.append(t);
				resp["alienRaces"] = races;
				if (req.isMember("race"))
				{
					const std::string want = req["race"].asString();
					if (!nb->harnessSelectAlienRace(want))
						resp["error"] = "newbattle_race: this build does not offer '" + want + "'";
					else
					{
						resp["selected"] = want;
						resp["ok"] = true;
					}
				}
				else
				{
					resp["ok"] = true;
				}
			}
		}
		else if (cmd == "coop_connecting_dialogs")
		{
			// Count "Connecting..." wait dialogs (CoopState 15) ANYWHERE in the
			// stack. coop_dialog_info only reports the top one, but the bug this
			// guards is precisely a dialog left lurking UNDERNEATH something.
			int count = 0;
			for (State* st : _game->getStates())
			{
				CoopState* cs = dynamic_cast<CoopState*>(st);
				if (cs && cs->getStateCode() == 15)
				{
					count++;
				}
			}
			resp["count"] = count;
			resp["ok"] = true;
		}
		else if (cmd == "server_list_direct_connect")
		{
			// Press "Direct Connect" in the server browser -> DirectConnect menu.
			ServerList* browser = findState<ServerList>(_game);
			if (!browser)
			{
				resp["error"] = "no ServerList in state stack";
			}
			else
			{
				browser->btnDirectConnectClick(nullptr);
				resp["ok"] = true;
			}
		}
		else if (cmd == "direct_connect_join")
		{
			// Drive the real Direct Connect window: type the host's address and port, pick the
			// network ("tcp" or "udp") and press JOIN.
			DirectConnect* dc = topState<DirectConnect>(_game);
			if (!dc)
			{
				resp["error"] = "no DirectConnect on top";
			}
			else
			{
				// the joiner's player name lives in the coop state, not in this window
				if (req.isMember("player"))
				{
					coop->setHostName(req["player"].asString());
				}
				dc->testJoinWithFields(req.get("ip", "127.0.0.1").asString(), req.get("port", "").asString(),
									   req.get("network", "udp").asString() == "udp");
				resp["ok"] = true;
			}
		}
		else if (cmd == "server_list_add_server")
		{
			// Press "Add Server" in the server browser -> AddServerMenu.
			ServerList* browser = findState<ServerList>(_game);
			if (!browser)
			{
				resp["error"] = "no ServerList in state stack";
			}
			else
			{
				browser->btnAddServerClick(nullptr);
				resp["ok"] = true;
			}
		}
		else if (cmd == "server_list_host")
		{
			// Press "Host" in the server browser -> HostMenu. This is the real
			// route into the skirmish lobby (NEW BATTLE > COOP opens the browser,
			// see connectionTCP::createCoopMenu).
			ServerList* browser = findState<ServerList>(_game);
			if (!browser)
			{
				resp["error"] = "no ServerList in state stack";
			}
			else
			{
				browser->btnHostClick(nullptr);
				resp["ok"] = true;
			}
		}
		else if (cmd == "server_combo")
		{
			// Dump the rendezvous-server combobox state for assertions.
			ServerList* browser = findState<ServerList>(_game);

			if (!browser)
			{
				resp["ok"] = false;
				resp["error"] = "ServerList not on the state stack";
			}
			else
			{
				DisableableComboBox* combo = browser->getServerCombo();
				resp["visible"] = combo->getVisible();
				resp["selected"] = static_cast<Json::UInt>(combo->getSelected());

				Json::Value options(Json::arrayValue);
				for (size_t i = 0; i < combo->getOptionCount(); ++i)
				{
					Json::Value o;
					o["label"] = combo->getOptionLabel(i);
					o["enabled"] = combo->isEnabled(i);
					options.append(o);
				}
				resp["options"] = options;
				resp["ok"] = true;
			}
		}
		else if (cmd == "combo_open")
		{
			// Open the rendezvous-server dropdown so the disabled/greyed rows are
			// visible for a screenshot.
			ServerList* browser = findState<ServerList>(_game);
			if (!browser)
			{
				resp["ok"] = false;
				resp["error"] = "ServerList not on the state stack";
			}
			else
			{
				browser->getServerCombo()->toggle(false, false);
				resp["ok"] = true;
			}
		}
		else if (cmd == "screenshot")
		{
			// Save the current frame to a PNG for visual inspection.
			std::string path = req.get("path", "").asString();
			if (path.empty())
			{
				resp["ok"] = false;
				resp["error"] = "screenshot requires a path";
			}
			else
			{
				_game->getScreen()->screenshot(path);
				resp["ok"] = true;
				resp["path"] = path;
			}
		}
		else if (cmd == "geo_clock")
		{
			// coop (TEST-ONLY, read-only): THIS machine's geoscape clock to the second, the co-op clock counters
			// and the top state in one light call, so a test can sample both machines every few ms.
			SavedGame* sgGC = _game->getSavedGame();
			const auto& stGC = _game->getStates();
			resp["top"] = stGC.empty() ? std::string() : std::string(typeid(*stGC.back()).name());
			if (!sgGC || !sgGC->getTime())
				resp["error"] = "no saved game";
			else
			{
				const GameTime* tGC = sgGC->getTime();
				resp["year"] = tGC->getYear();
				resp["month"] = tGC->getMonth();
				resp["day"] = tGC->getDay();
				resp["hour"] = tGC->getHour();
				resp["minute"] = tGC->getMinute();
				resp["second"] = tGC->getSecond();
				connectionTCP* coopGC = _game->getCoopMod();
				resp["stepped"] = Json::Int64(connectionTCP::_geoTicksStepped);
				resp["hostTicks"] = Json::Int64(connectionTCP::_hostGeoTicks);
				resp["applied"] = Json::Int64(connectionTCP::_appliedHostGeoTicks);
				resp["pending"] = coopGC ? coopGC->coopClientPendingGeoTicks() : -1;
				resp["peerAgeMs"] = coopGC ? (Json::UInt)(SDL_GetTicks() - coopGC->lastPeerTimePacketMs.load()) : 0u;
				resp["peerSpeed"] = coopGC ? coopGC->peerTimeSpeedId : std::string();
				resp["ok"] = true;
			}
		}
		else if (cmd == "geo_state")
		{
			// Read-only geoscape snapshot for the autonomous play driver:
			// date/funds plus this player's bases, crafts, research, and the
			// UFOs / mission sites visible on the globe. No coop side effects.
			SavedGame* sg = _game->getSavedGame();
			if (!sg)
			{
				resp["error"] = "no saved game";
			}
			else
			{
				GameTime* t = sg->getTime();
				Json::Value time;
				time["year"] = t->getYear();
				time["month"] = t->getMonth();
				time["day"] = t->getDay();
				time["hour"] = t->getHour();
				time["minute"] = t->getMinute();
				resp["time"] = time;
				resp["funds"] = Json::Value::Int64(sg->getFunds());
				// the world's own funds: funds above is what this machine's player sees
				resp["worldFunds"] = Json::Value::Int64(sg->getFundsList().empty() ? 0 : sg->getFundsList().back());
				// the base the geoscape BASES button opens (SavedGame::_selectedBase)
				resp["selectedBase"] = sg->getBases()->empty() ? std::string() : sg->getSelectedBase()->getName(_game->getLanguage());
				resp["monthsPassed"] = sg->getMonthsPassed();
				resp["difficulty"] = static_cast<int>(sg->getDifficulty()); // coop: a client can only have it from the host's world
				resp["craftLostDogfight"] = sg->getCraftLostDogfight(); // the Statistics screen's crafts lost in dogfights
				// Campaign model + discovered tech, so ONE geo_state call is a
				// self-contained world dump for the shared_fixture equality helper (both
				// are world-checksum fields; the helper must not need a second command).
				resp["campaignType"] = static_cast<int>(sg->getCampaignType());
				resp["missionStatistics"] = Json::UInt(sg->getMissionStatistics()->size());
				{
					std::vector<std::string> techs;
					for (auto* r : sg->getDiscoveredResearch())
						techs.push_back(r->getName());
					std::sort(techs.begin(), techs.end());
					Json::Value jt(Json::arrayValue);
					for (const auto& t : techs)
						jt.append(t);
					resp["discoveredResearch"] = jt;
				}
				// Monthly settlement tails, so a SHARED month-end sync test
				// can assert the replica's funds/maintenance equal the host's. The
				// just-ended month's maintenance lives at [size-2] after the roll.
				{
					auto& maint = sg->getMaintenances();
					int64_t maintTail = maint.empty() ? 0
						: (maint.size() >= 2 ? maint[maint.size() - 2] : maint.back());
					resp["maintenanceTail"] = Json::Value::Int64(maintTail);
					resp["incomeTail"] = Json::Value::Int64(sg->getIncomes().empty() ? 0 : sg->getIncomes().back());
					resp["expenditureTail"] = Json::Value::Int64(sg->getExpenditures().empty() ? 0 : sg->getExpenditures().back());
				}

				Json::Value bases(Json::arrayValue);
				for (auto* b : *sg->getBases())
				{
					Json::Value jb;
					jb["name"] = b->getName(_game->getLanguage());
					// Coordinates + mirror flag, so a SHARED bootstrap/resume
					// test can assert the client replica holds the SAME real base
					// (not a _isForeignBase/_coopIcon mirror).
					jb["lon"] = b->getLongitude();
					jb["lat"] = b->getLatitude();
					jb["coopBase"] = b->_isForeignBase;
					jb["coopIcon"] = b->_coopIcon;
					// The base's coop id. In SHARED, base_new mints it host-side
					// and it rides the payload, so it must be EQUAL on every machine -
					// unlike SEPARATE, where each side rolls its own.
					jb["coopBaseId"] = b->_coop_base_id;
					jb["ownerPlayerName"] = b->getOwnerPlayerName();
					jb["radarRangeCoop"] = b->_radar_range_coop; // PvP mirror radar
					Json::Value crafts(Json::arrayValue);
					for (auto* c : *b->getCrafts())
					{
						Json::Value jc;
						jc["id"] = c->getId();
						jc["coopBaseId"] = b->_coop_base_id;
						jc["coop"] = c->coop;
						jc["type"] = c->getRules()->getType();
						jc["name"] = c->getName(_game->getLanguage()); // the name the geoscape craft window shows (read-only)
						jc["status"] = c->getStatus();
						jc["speed"] = c->getSpeed();
						jc["speedMax"] = c->getCraftStats().speedMax;
						jc["lon"] = c->getLongitude();
						jc["lat"] = c->getLatitude();
						jc["weapons"] = (int)c->getWeapons()->size();
						// The actual mounted craft-weapon types ("" for
						// an empty slot), so a base-screen arm/rearm converges visibly.
						{
							Json::Value wl(Json::arrayValue);
							for (auto* cw : *c->getWeapons())
								wl.append(cw ? cw->getRules()->getType() : std::string(""));
							jc["weaponLoadout"] = wl;
						}
						jc["fuel"] = c->getFuel();
						jc["damage"] = c->getDamage();
						jc["lowFuel"] = c->getLowFuel();
						jc["mission"] = c->getMissionComplete();
						jc["inDogfight"] = c->isInDogfight();
						// destination classification (owner side only; a peer's
						// craft has no replicated destination)
						std::string destKind = "none";
						int destId = -1;
						std::string destType; // a site's marker name (site ids are counted per marker name)
						if (Target* d = c->getDestination())
						{
							if (d == (Target*)c->getBase()) { destKind = "base"; }
							else if (auto* u = dynamic_cast<Ufo*>(d)) { destKind = "ufo"; destId = u->getId(); }
							else if (auto* ms = dynamic_cast<MissionSite*>(d)) { destKind = "site"; destId = ms->getId(); destType = ms->getType(); }
							else { destKind = "other"; }
						}
						jc["destKind"] = destKind;
						jc["destId"] = destId;
						jc["destType"] = destType;
						// TEST-ONLY, pure reads: the destination craft's
						// identity, so a row tells a partner's craft mirror from the player's own craft of the same type and id
						if (auto* dc = dynamic_cast<Craft*>(c->getDestination()))
						{
							Json::Value jd;
							jd["type"] = dc->getRules()->getType();
							jd["id"] = dc->getId();
							jd["coop"] = dc->coop;
							jd["self"] = (dc == c);
							jd["coopBaseId"] = dc->getBase() ? dc->getBase()->_coop_base_id : -1;
							jd["coopIcon"] = dc->getBase() ? dc->getBase()->_coopIcon : false;
							jc["destCraft"] = jd;
						}
						// the exact string the geoscape UI would show (shared code
						// path -> host and client must match)
						jc["displayStatus"] = c->getDisplayStatus(_game->getLanguage());
						Json::Value vehicles(Json::arrayValue); // the tanks aboard, each with its player
						for (const Vehicle* vehicle : *c->getVehicles())
						{
							Json::Value row(Json::arrayValue);
							row.append(vehicle->getRules()->getType());
							row.append(vehicle->getCoop());
							row.append(vehicle->getOwnerPlayerName());
							vehicles.append(row);
						}
						jc["vehicles"] = vehicles;
						crafts.append(jc);
					}
					jb["crafts"] = crafts;
					Json::Value research(Json::arrayValue);
					for (auto* rp : b->getResearch())
					{
						Json::Value jr;
						jr["name"] = rp->getRules()->getName();
						jr["spent"] = rp->getSpent();
						jr["cost"] = rp->getCost();
						jr["assigned"] = rp->getAssigned();
						research.append(jr);
					}
					jb["research"] = research;
					// Running productions (engineers/qty/progress) so a SHARED
					// research/manufacture test can assert host and replica agree.
					Json::Value productions(Json::arrayValue);
					for (auto* prod : b->getProductions())
					{
						Json::Value jp;
						jp["item"] = prod->getRules()->getName();
						jp["engineers"] = prod->getAssignedEngineers();
						jp["amount"] = prod->getAmountTotal();
						jp["infinite"] = prod->getInfiniteAmount();
						jp["sell"] = prod->getSellItems();
						jp["timeSpent"] = prod->getTimeSpent();
						jp["produced"] = prod->getAmountProduced();
						productions.append(jp);
					}
					jb["productions"] = productions;
					// Facilities (buildTime + grid position) so a SHARED
					// replica-freeze test can prove construction days-left change only
					// via fac_done, never locally.
					Json::Value facilities(Json::arrayValue);
					for (auto* f : *b->getFacilities())
					{
						Json::Value jf;
						jf["type"] = f->getRules()->getType();
						jf["x"] = f->getX();
						jf["y"] = f->getY();
						jf["sizeX"] = f->getRules()->getSizeX();
						jf["sizeY"] = f->getRules()->getSizeY();
						jf["buildTime"] = f->getBuildTime();
						facilities.append(jf);
					}
					jb["facilities"] = facilities;
					// Base stores + the full pending-transfer list. Neither is a
					// world-checksum field (the checksum is funds + base count + tech
					// count), so drift here is invisible to the automatic repair - which is
					// exactly why the fixture's equality helper has to read them.
					// `incoming_transfers` only aggregates items by type for one base; the
					// helper needs every base, every transfer kind, with hours left.
					Json::Value items(Json::objectValue);
					for (const auto& pair : *b->getStorageItems()->getContents())
						items[pair.first->getType()] = pair.second;
					jb["items"] = items;
					Json::Value transfers(Json::arrayValue);
					for (auto* t : *b->getTransfers())
					{
						Json::Value jt;
						jt["type"] = (int)t->getType();
						jt["qty"] = t->getQuantity();
						jt["hours"] = t->getHours();
						jt["rule"] = transferRuleName(t);
						transfers.append(jt);
					}
					jb["transfers"] = transfers;
					jb["freeScientists"] = b->getScientists();
					jb["freeEngineers"] = b->getEngineers();
					jb["freeLab"] = b->getFreeLaboratories();
					jb["freeWorkshop"] = b->getFreeWorkshops();
					jb["soldiers"] = (int)b->getSoldiers()->size();
					bases.append(jb);
				}
				resp["bases"] = bases;

				Json::Value ufos(Json::arrayValue);
				for (auto* u : *sg->getUfos())
				{
					Json::Value ju;
					ju["id"] = u->getId();
					ju["uniqueId"] = u->getUniqueId();
					ju["coopId"] = u->getCoopUfoId();
					ju["type"] = u->getRules()->getType();
					ju["altitude"] = u->getAltitude();
					ju["detected"] = u->getDetected();
					// whether a hyper-wave decoder decoded this UFO (its UFO window shows
					// type, race, mission and zone), so a test can compare the flag on a
					// replica with the host's
					ju["hyperDetected"] = u->getHyperDetected();
					ju["status"] = (int)u->getStatus();
					ju["lon"] = u->getLongitude();
					ju["lat"] = u->getLatitude();
					ju["coop"] = u->getCoop();
					ju["crashId"] = u->getCrashId();
					ju["damage"] = u->getDamage();
					ju["speed"] = u->getSpeed();
					ju["escapeCountdown"] = u->getEscapeCountdown(); // dogfight steps until it breaks off at full speed
					ufos.append(ju);
				}
				resp["ufos"] = ufos;

				Json::Value sites(Json::arrayValue);
				for (auto* ms : *sg->getMissionSites())
				{
					Json::Value jm;
					jm["id"] = ms->getId();
					jm["type"] = ms->getType();
					jm["race"] = ms->getAlienRace();
					jm["city"] = ms->getCity();
					jm["deployment"] = ms->getDeployment() ? ms->getDeployment()->getType() : "";
					jm["mission"] = ms->getRules() ? ms->getRules()->getType() : "";
					jm["lon"] = ms->getLongitude();
					jm["lat"] = ms->getLatitude();
					jm["detected"] = ms->getDetected();
					jm["coop"] = ms->getCoop();
					// Exposes the replica's 100000000 pin for lifecycle-parity tests.
					jm["secondsRemaining"] = (Json::UInt64)ms->getSecondsRemaining();
					sites.append(jm);
				}
				resp["missionSites"] = sites;

				// Waypoint markers (the geoscape flag dots). A craft that reached its
				// patrol waypoint must drop it: on a SHARED replica the frozen sim never
				// pruned it, so this list is how the waypoint-cleanup fix is asserted.
				Json::Value waypoints(Json::arrayValue);
				for (auto* wp : *sg->getWaypoints())
				{
					Json::Value jw;
					jw["id"] = wp->getId();
					jw["lon"] = wp->getLongitude();
					jw["lat"] = wp->getLatitude();
					jw["followers"] = (int)wp->getFollowers()->size();
					waypoints.append(jw);
				}
				resp["waypoints"] = waypoints;
				// the selected geoscape time-speed, resolved through a window
				// on top via the SAME findState<GeoscapeState> the geo_set_speed handler
				// uses, so settle can assert the speed took without sampling the clock.
				// No GeoscapeState on the stack (e.g. in battle) -> -1 / "".
				{
					GeoscapeState* geoSpd = findState<GeoscapeState>(_game);
					int spdIdx = geoSpd ? geoSpd->getTimeSpeedIndex() : -1;
					static const char* const kSpeedNames[6] = {
						"_btn5Secs", "_btn1Min", "_btn5Mins", "_btn30Mins", "_btn1Hour", "_btn1Day"};
					resp["timeSpeedIndex"] = spdIdx;
					resp["timeSpeedName"] = (spdIdx >= 0 && spdIdx < 6) ? kSpeedNames[spdIdx] : "";
				}
				resp["ok"] = true;
			}
		}
		else if (cmd == "month_report")
		{
			// End-of-month score + per-country funding/activity, read from the
			// SavedGame (valid whether or not MonthlyReportState is on screen).
			// Used to cross-validate that host and client agree on the shared
			// monthly outcome (score, funding changes) even though each player's
			// absolute funds are independent.
			SavedGame* sg = _game->getSavedGame();
			if (!sg)
			{
				resp["error"] = "no saved game";
			}
			else
			{
				int mp = sg->getMonthsPassed();
				resp["monthsPassed"] = mp;
				resp["score"] = sg->getCurrentScore(mp);
				resp["funds"] = Json::Value::Int64(sg->getFunds());
				// Separate keeps country funding and the authoritative ledger whole,
				// but each seat sees its equal share on the Monthly Report Income row.
				const int countryFunding = sg->getCountryFunding();
				resp["countryFunding"] = countryFunding;
				resp["monthlyIncomeDisplay"] = countryFunding;
				Json::Value playerFunds(Json::objectValue);
				for (const auto& player : sg->getSeparateCampaign().getPlayers())
					playerFunds[player.first] = Json::Value::Int64(
						player.second.funds.empty() ? 0 : player.second.funds.back());
				resp["playerFunds"] = playerFunds;
				resp["warned"] = sg->getWarned();
				resp["worldMaintenance"] = sg->getBaseMaintenance();
				resp["monthlyMaintenanceActual"] = SeparateEcon::localPlayerMaintenance(_game);
				resp["monthlyMaintenanceDisplay"] = SeparateEcon::localPlayerMaintenance(_game);
				resp["monthlyPlayerCosts"] = Json::Value::Int64(sg->getSeparatePlayerCosts());
				Json::Value countries(Json::arrayValue);
				for (auto* c : *sg->getCountries())
				{
					Json::Value jc;
					jc["name"] = c->getRules()->getType();
					std::vector<int>& fund = c->getFunding();
					jc["funding"] = fund.empty() ? 0 : fund.back();
					jc["fundingChange"] = fund.size() >= 2 ? (fund.back() - fund[fund.size() - 2]) : 0;
					std::vector<int>& ax = c->getActivityXcom();
					std::vector<int>& aa = c->getActivityAlien();
					jc["activityXcom"] = ax.empty() ? 0 : ax.back();
					jc["activityAlien"] = aa.empty() ? 0 : aa.back();
					countries.append(jc);
				}
				resp["countries"] = countries;
				resp["ok"] = true;
			}
		}
		else if (cmd == "geo_set_speed")
		{
			// Select a geoscape time-speed (0=5s..5=1day). In coop, time only
			// advances fast when BOTH players pick the SAME speed; the driver
			// calls this on host+client together, then lets the real timers run.
			int idx = req.get("idx", 0).asInt();
			GeoscapeState* gs = findState<GeoscapeState>(_game);
			if (!gs)
				resp["error"] = "no GeoscapeState on stack (in a popup/battle?)";
			else
			{
				gs->setTimeSpeedIndex(idx);
				resp["ok"] = true;
			}
		}
		else if (cmd == "craft_dispatch")
		{
			// Assign up to N soldiers to the own base's first ready craft and
			// send it to the mission site with the given id. Geoscape flight +
			// arrival (ConfirmLandingState) happen as time advances.
			int siteId = req.get("site_id", -1).asInt();
			int nsol = req.get("soldiers", 2).asInt();
			SavedGame* sg = _game->getSavedGame();
			Base* base = nullptr; Craft* craft = nullptr;
			if (sg)
			{
				for (auto* b : *sg->getBases())
				{
					if (!b->getCrafts()->empty() && !b->getSoldiers()->empty())
					{
						base = b; craft = b->getCrafts()->front(); break;
					}
				}
			}
			MissionSite* site = nullptr;
			if (sg)
				for (auto* ms : *sg->getMissionSites())
					if (ms->getId() == siteId) site = ms;
			if (!craft)
				resp["error"] = "no base craft with soldiers";
			else if (!site)
				resp["error"] = "no mission site id";
			else
			{
				int assigned = 0;
				for (auto* s : *base->getSoldiers())
				{
					if (assigned >= nsol) break;
					if (s->getCraft() == craft) { assigned++; continue; }
					if (s->getCraft() == nullptr && craft->getSpaceAvailable() > 0)
					{
						s->setCraft(craft);
						assigned++;
					}
				}
				craft->setDestination(site);
				resp["assigned"] = assigned;
				resp["craft"] = craft->getRules()->getType();
				resp["ok"] = true;
			}
		}
		else if (cmd == "set_soldier_owner")
		{
			// Scaffolding: stamp a soldier's ownerPlayerId (seat) by id.
			// Call on BOTH machines to build a deterministic mixed-owner squad
			// (the shared world stays byte-identical), standing in for a real hire
			// until a SHARED battle exercises ownership end to end.
			// transit:true takes a soldier on the way to a base instead.
			int sid = req.get("soldier_id", -1).asInt();
			int owner = req.get("owner", 999).asInt();
			const std::string ownerBase = req.get("base", "").asString();
			const bool ownerTransit = req.get("transit", false).asBool();
			bool found = false;
			if (_game->getSavedGame())
				for (auto* b : *_game->getSavedGame()->getBases())
				{
					if (!ownerBase.empty() && b->getName() != ownerBase) continue;
					if (ownerTransit)
					{
						for (auto* t : *b->getTransfers())
							if (t->getSoldier() && t->getSoldier()->getId() == sid)
							{
								t->getSoldier()->setOwnerPlayerId(owner);
								found = true;
							}
						continue;
					}
					for (auto* s : *b->getSoldiers())
						if (s->getId() == sid)
						{
							s->setOwnerPlayerId(owner);
							s->setCoop(owner);
							found = true;
							break;
						}
					if (found) break;
				}
			resp["ok"] = found;
			if (!found) resp["error"] = "soldier id not found";
			if (!found) // a miss says who is where - the answer's diag and one host log line
			{
				const std::string diag = coopSoldierRosterDiag(_game->getSavedGame(), sid);
				resp["diag"] = diag;
				Log(LOG_INFO) << "[coop-test] set_soldier_owner: soldier " << sid << " not found - " << diag;
			}
		}
		else if (cmd == "craft_assign")
		{
			// Mixed-owner squad assembly. Toggle a soldier (host's OR
			// client's, by stable id) on/off a base craft via the REAL
			// CraftSoldiersState path. In SHARED this submits craft_assign (shared
			// world); the caller then verifies both machines agree after apply.
			int soldierId = req.get("soldier_id", -1).asInt();
			int craftId = req.get("craft_id", -1).asInt();
			// Craft ids are unique per craft TYPE, not per world, so an own base and
			// a VISITED peer base can both hold a "Skyranger 1". Optional base (name)
			// / coop:true narrow the search to one base (the base_report selector).
			std::string caBase = req.get("base", "").asString();
			bool caCoop = req.get("coop", false).asBool();
			// Ids also repeat across craft TYPES at one base (Skyranger 1 and
			// Interceptor 1). Optional craft_type picks the type; without it the
			// id must name one craft at the base that carries soldiers, otherwise
			// the request is an error.
			const std::string caType = req.get("craft_type", "").asString();
			SavedGame* sg = _game->getSavedGame();
			Base* base = nullptr;
			size_t craftIdx = 0;
			bool found = false;
			int caMatches = 0;
			if (sg)
			{
				for (auto* b : *sg->getBases())
				{
					if (caCoop && !b->_isForeignBase) continue;
					if (!caBase.empty() && b->getName() != caBase) continue;
					for (size_t i = 0; i < b->getCrafts()->size(); ++i)
					{
						const Craft* c = b->getCrafts()->at(i);
						if (c->getId() != craftId
							|| (!caType.empty() && c->getRules()->getType() != caType)
							|| (caType.empty() && c->getRules()->getMaxUnits() <= 0))
							continue;
						if (caMatches++ == 0) { base = b; craftIdx = i; found = true; }
					}
					if (found) break;
				}
			}
			// In SHARED the host's machine seats any soldier at the base, each one as
			// its owner's order (mixed-owner squads are built from one machine); the
			// host refuses the client's order for another player's soldier. Separate
			// Campaign gates on the local seat, as its host validator does.
			const bool caOwnerGated = coop && coop->isSeparateCampaign();
			Soldier* sol = nullptr;
			if (base)
				for (auto* s : *base->getSoldiers())
					if (s->getId() == soldierId
						&& (!caOwnerGated || SharedEcon::ownsSoldier(_game, s)))
					{ sol = s; break; }
			if (!found)
				resp["error"] = "craft id not found";
			else if (caMatches > 1)
				resp["error"] = "ambiguous craft id " + std::to_string(craftId)
					+ ": more than one craft type at the base uses it, pass craft_type";
			else if (!sol)
				resp["error"] = "soldier id not on craft's base";
			else
			{
				// Idempotent: only drive the (toggle) UI path if the current
				// assignment differs from the desired "on" state, so the test is
				// deterministic regardless of the soldier's starting assignment.
				bool want = req.get("on", true).asBool();
				bool cur = (sol->getCraft() == base->getCrafts()->at(craftIdx));
				if (cur != want)
				{
					CraftSoldiersState* st = new CraftSoldiersState(base, craftIdx);
					st->harnessToggle(soldierId);
					delete st;
				}
				// Report what ACTUALLY happened: harnessToggle silently declines a
				// seat the craft will not accept (no room, soldier not fit), so a
				// caller that trusts ok=true can end up asserting against a soldier
				// that was never seated. In SHARED the toggle is a shared_cmd that
				// the host applies and broadcasts, so the local state only catches
				// up a moment later - report it as async and let the caller poll.
				bool shared = coop && (coop->isSharedCampaign() || coop->isSeparateCampaign());
				resp["craftId"] = sol->getCraft() ? sol->getCraft()->getId() : -1;
				resp["seated"] = (sol->getCraft() == base->getCrafts()->at(craftIdx));
				resp["async"] = shared;
				resp["ok"] = shared || (resp["seated"].asBool() == want);
				if (!resp["ok"].asBool())
					resp["error"] = want ? "craft refused the soldier" : "soldier could not be unseated";
			}
		}
		else if (executeBaseScreens(cmd, req, resp) || executeOpenWindows(cmd, req, resp) || executeErrors(cmd, req, resp) || executeLoading(cmd, req, resp))
		{
			// handled by the base-screen sub-dispatcher (executeBaseScreens), split off to
			// stay under MSVC's C1061 nested-block limit (same reason as executeShared10).
		}
		else if (cmd == "confirm_landing")
		{
			ConfirmLandingState* cl = findState<ConfirmLandingState>(_game);
			if (!cl)
				resp["error"] = "no ConfirmLandingState on stack";
			else
			{
				cl->btnYesClick(nullptr);
				resp["ok"] = true;
			}
		}
		else if (cmd == "open_cydonia")
		{
			// Exercise the real final-mission confirmation state without requiring a
			// months-long research setup. The requested craft still supplies the real
			// campaign roster, equipment and BattlescapeGenerator input.
			// Craft ids are numbered per craft type, so a world can hold an
			// interceptor and a transport with the same id: "craft_type" picks one.
			int craftId = req.get("craft_id", -1).asInt();
			const std::string craftType = req.get("craft_type", "").asString();
			Craft* craft = nullptr;
			SavedGame* sg = _game->getSavedGame();
			if (sg)
			{
				for (auto* base : *sg->getBases())
				{
					for (auto* candidate : *base->getCrafts())
					{
						if (candidate->getId() == craftId
							&& (craftType.empty() || candidate->getRules()->getType() == craftType))
						{
							craft = candidate;
							break;
						}
					}
					if (craft) break;
				}
			}
			if (!craft)
				resp["error"] = "craft id not found";
			else
			{
				_game->pushState(new ConfirmCydoniaState(craft));
				resp["ok"] = true;
			}
		}
		else if (cmd == "confirm_cydonia")
		{
			ConfirmCydoniaState* cc = findState<ConfirmCydoniaState>(_game);
			if (!cc)
				resp["error"] = "no ConfirmCydoniaState on stack";
			else
			{
				cc->btnYesClick(nullptr);
				resp["ok"] = true;
			}
		}
		else if (cmd == "coop_mission_start")
		{
			// Campaign co-op battle entry (SEPARATE or
			// SHARED alike) - the host confirms the pending coop landing.
			// The campaign's one world already holds both players' soldiers,
			// so none is merged onto the craft here. Under its own
			// `if (coopLanding)` block, ConfirmLandingState::btnYesClick
			// stamps every seated soldier's coop
			// seat from ownerPlayerId (coopStampCraftSeats()) BEFORE
			// calling vanilla bgen.run(). This is the SEPARATE and SHARED
			// analog of the skirmish confirm_landing path alike; it reports
			// the host stage right after the click so a test can gate on
			// entry.
			ConfirmLandingState* cl = findState<ConfirmLandingState>(_game);
			if (!cl)
			{
				resp["error"] = "no ConfirmLandingState on stack";
			}
			else
			{
				cl->btnYesClick(nullptr);
				State* top = _game->getStates().empty() ? nullptr : _game->getStates().back();
				resp["top"] = top ? typeid(*top).name() : "none";
				SavedBattleGame* bg = _game->getSavedGame() ? _game->getSavedGame()->getSavedBattle() : nullptr;
				resp["inBattle"] = (bg != nullptr);
				resp["ok"] = true;
			}
		}
		else if (cmd == "battle_inventory")
		{
			// Pre-battle coop inventory (soldiers spawn unarmed, weapons on the
			// ground). action=autoequip_all cycles units auto-equipping each from
			// the ground pile; action=ok closes it and starts the tactical turn.
			InventoryState* inv = findState<InventoryState>(_game);
			if (!inv)
			{
				resp["error"] = "no InventoryState on stack";
			}
			else
			{
				std::string act = req.get("action", "").asString();
				if (act == "autoequip_all")
				{
					int n = req.get("times", 8).asInt();
					for (int i = 0; i < n; i++)
					{
						inv->onAutoequip(nullptr);
						inv->btnNextClick(nullptr);
					}
					resp["ok"] = true;
				}
				else if (act == "previous")
				{
					inv->btnPrevClick(nullptr);
					resp["inventoryOpen"] =
						(findState<InventoryState>(_game) != nullptr);
					resp["ok"] = true;
				}
				else if (act == "ok")
				{
					// On the pre-battle screen with the equip phase open, OK is a ready TOGGLE, so
					// this test command only SETS ready: a press when this seat is not ready, nothing when it is (noop). Any
					// other screen (no equip phase): vanilla btnOkClick as before. preBattle = the first case applied.
					const bool preBattle = coopEquipOpen() && CoopDelta::equipIsScreen(inv);
					if (preBattle && coopEquipLocalReady())
						resp["noop"] = true;
					else
						inv->btnOkClick(nullptr);
					resp["preBattle"] = preBattle;
					resp["ok"] = true;
				}
				else if (act == "unready")
				{
					// the other half - one OK press takes this seat's ready back when it is
					// ready on the pre-battle screen with the equip phase open; otherwise nothing (noop).
					const bool preBattle = coopEquipOpen() && CoopDelta::equipIsScreen(inv);
					if (preBattle && coopEquipLocalReady())
						inv->btnOkClick(nullptr);
					else
						resp["noop"] = true;
					resp["preBattle"] = preBattle;
					resp["ok"] = true;
				}
				else
					resp["error"] = "unknown inventory action";
			}
		}
		else if (cmd == "hold_battle_ready")
		{
			// TEST-ONLY, CLIENT. {on: true} arms it: the client's handshake then stashes its
			// battle_ready instead of sending it, so the host stays in phase Handshake (the host-closes-its-briefing-
			// before-battle_ready window, made deterministic). {on: false} disarms it and sends the stash, if any, from
			// here. Without `on` it only reports. Response: {ok, armed, held (a stash waits), sent (the release sent
			// one)}. Inert unless armed.
			if (req.isMember("on"))
			{
				const bool on = req.get("on", false).asBool();
				coopTestHoldBattleReadyArm(on);
				if (!on)
				{
					Json::Value stash;
					const bool had = coopTestHoldBattleReadyTake(stash);
					if (had)
					{
						CoopEmit::sendBattle(stash);
						Log(LOG_INFO) << "[coop-test] hold_battle_ready: released - battle_ready sent (battleId="
							<< stash.get("battleId", 0u).asUInt() << ")";
					}
					resp["sent"] = had;
				}
			}
			resp["armed"] = coopTestHoldBattleReadyArmed();
			resp["held"] = coopTestHoldBattleReadyHeld();
			resp["ok"] = true;
		}
		else if (cmd == "hold_world_stream" || cmd == "hold_world_adopt" || cmd == "hold_world_load" || cmd == "hold_stream_end")
		{
			// TEST-ONLY, one branch for
			// the four test commands (C1061: execute() gains one nesting level). hold_world_stream (HOST) {on: true} arms it: the
			// world streamer then waits before its final MAP_RESULT_LOAD_PROGRESS send (10 ms sleeps, 60 s safety cap;
			// the host log says "[coop-test] hold_world_stream: holding" while it waits). {seat: 1..3} = only that player's
			// copy, the others go on. hold_world_adopt (CLIENT)
			// {on: true} arms the hold the pump's adoption step reads, hold_world_load (CLIENT) the one LoadGameState reads:
			// a restreamed world then waits unloaded. hold_stream_end (HOST) {on: true}: the streamer waits between the two
			// steps that end a stream; `holding` = it waits there now, `busy` = this host still counts as sending and turns
			// a resync request away. {on: false} disarms (a parked stream then completes).
			// Without `on` it only reports. Response {ok, armed, holding, busy}. Inert unless armed.
			const bool stream = (cmd == "hold_world_stream"), load = (cmd == "hold_world_load"), end = (cmd == "hold_stream_end");
			if (req.isMember("on"))
			{
				const bool on = req.get("on", false).asBool();
				if (stream) coopTestHoldWorldStreamArm(on, req.get("seat", 0).asInt()); else if (load) coopTestHoldWorldLoadArm(on);
				else if (end) coopTestHoldStreamEndArm(on); else coopTestHoldWorldAdoptArm(on);
				Log(LOG_INFO) << "[coop-test] " << cmd << ": " << (on ? "armed" : "released");
			}
			resp["armed"] = stream ? coopTestHoldWorldStreamArmed()
				: load ? coopTestHoldWorldLoadArmed() : end ? coopTestHoldStreamEndArmed() : coopTestHoldWorldAdoptArmed();
			if (end) resp["holding"] = coopTestHoldStreamEndHolding();
			if (end) resp["busy"] = CoopStreams::anyBusy();
			resp["ok"] = true;
		}
		else if (cmd == "close_briefing")
		{
			BriefingState* br = findState<BriefingState>(_game);
			if (!br)
				resp["error"] = "no BriefingState on stack";
			else
			{
				br->btnOkClick(nullptr);
				resp["ok"] = true;
			}
		}
		else if (cmd == "battle_state")
		{
			SavedGame* sg = _game->getSavedGame();
			SavedBattleGame* bg = sg ? sg->getSavedBattle() : nullptr;
			// Phase + authority, reported in both branches below beside the
			// older fields (nothing there was removed).
			{
				BattleAuthority& a = coopBattleAuthority();
				resp["phase"] = coopTestPhaseName(a.phase.load());
				Json::Value authority(Json::objectValue);
				authority["hostSim"] = a.hostSim.load();
				authority["localSeat"] = a.localSeat.load();
				authority["battleId"] = a.battleId.load();
				authority["desyncFrozen"] = a.desyncFrozen.load() || coopDesyncSeenLatched(); // coop; the live flag: resync_state.frozen
				// Latched on a mid-
				// Active-battle peer leave that spared the authority reset
				// (see connectionTCP::disconnectTCP), so a test can assert
				// "paused, not torn down" without inferring it from the
				// dialog alone.
				authority["peerAbsent"] = a.peerAbsent.load();
				// True when the CURRENT
				// pause was entered via a graceful battle_leave rather than
				// a bare liveness/socket-loss detection (BattleAuthority.h).
				authority["peerLeftByChoice"] = a.peerLeftByChoice.load();
				resp["authority"] = authority;
				resp["queueDepth"] = CoopPump::queueDepth();
						// The deferred mid-battle
				// coop save latch (armed by SaveGameState::think() when a
				// save was requested while the battle was not quiescent) so
				// a test can prove a save was requested busy and written
				// only at quiescence.
				resp["coopSavePending"] = coopDeferredBattleSavePending();
				// The battle-
				// scoped deferral record, so a test proves "requested busy,
				// written after the walk ended" without racing the latch's
				// own window (BattleAuthority.h).
				resp["coopSaveDeferrals"] = coopSaveDeferrals();
				resp["coopSaveDeferredAt"] = (Json::UInt)coopSaveDeferredAt();
				resp["coopSaveDeferredWrittenAt"] = (Json::UInt)coopSaveDeferredWrittenAt();
			}
			if (!bg)
			{
				resp["inBattle"] = false;
				// PvP win/lose verdict survives the battle (reset only at the next
				// battle start), so a test can read it after both machines leave
				// the battlescape into Debriefing.
				resp["pvpWin"] = _game->getCoopMod()->_coopPVPwin;
				resp["coopGamemode"] = connectionTCP::getCoopGamemode();
				resp["ok"] = true;
			}
			else
			{
				resp["inBattle"] = true;
				resp["turn"] = bg->getTurn();
				resp["side"] = (int)bg->getSide();
				// the
				// battle's hit log as this machine renders it, read-only - the Ctrl-H text (HitLog::getHitLogText) and the
				// Ctrl-Alt-H turn diary (HitLog::getTurnDiary). Neither is serialized nor hashed.
				{
					const HitLog* hl = bg->getHitLog();
					Json::Value jh(Json::objectValue);
					jh["text"] = hl ? hl->getHitLogText() : std::string();
					Json::Value diary(Json::arrayValue);
					if (hl)
					{
						for (const std::string& d : hl->getTurnDiary())
							diary.append(d);
					}
					jh["diary"] = diary;
					resp["hitLog"] = jh;
				}
				resp["missionType"] = bg->getMissionType();
				// Mission IDENTITY, added
				// ADDITIVELY - the branch reported missionType but neither display
				// label, so "do the two machines agree on what mission this is?" was
				// undrivable. strTarget/strCraftOrBase are the two BriefingState labels
				// (saveBlob-hash-EXCLUDED, SharedEcon.cpp:3974) - on the HOST they are
				// what CoopHandshake::mintMissionLabels() minted before the offer, on a
				// CLIENT what battle_offer.missionLabel carried. `deployment` is the
				// RESOLVED AlienDeployment type the offer carried (a thin client has no
				// Craft/Ufo to re-derive it from). All three are plain getters - safe
				// under a machine parked in BriefingState, which is where the
				// client parks; the getBattleGame() hazard is guarded separately below.
				resp["strTarget"] = bg->getMissionTarget();
				resp["strCraftOrBase"] = bg->getMissionCraftOrBase();
				resp["deployment"] = CoopHandshake::carriedDeploymentType();
				// Map fingerprint: a cheap content hash + object-tile count so a test can
				// tell whether host and client loaded the SAME battle map (e.g. whether the
				// player's craft mapblock actually spawned on both).
				{
					long long fp = 0; int objTiles = 0; int discFloor = 0;
					int n = bg->getMapSizeXYZ();
					const TilePart parts[4] = { O_FLOOR, O_WESTWALL, O_NORTHWALL, O_OBJECT };
					for (int i = 0; i < n; ++i)
					{
						Tile* t = bg->getTile(i);
						if (!t) continue;
						if (t->isDiscovered(O_FLOOR)) ++discFloor;
						for (int p = 0; p < 4; ++p)
						{
							int did = -1, dsid = -1;
							t->getMapData(&did, &dsid, parts[p]);
							if (did >= 0)
							{
								fp = fp * 131 + (long long)(did + 1) * 17 + (dsid + 1);
								if (parts[p] == O_OBJECT) ++objTiles;
							}
						}
					}
					resp["mapFingerprint"] = (double)fp;
					resp["mapObjTiles"] = objTiles;
					resp["mapDiscoveredFloor"] = discFloor;
					resp["mapSizeXYZ"] = n;
				}
				// Stub: BattlescapeGame has no isYourTurn (vanilla has none).
				// Field kept for response-shape stability.
				resp["coopTurn"] = -1;
				// This machine's battle role: host controls coop==0 units, client coop==1
				// (BattlescapeGame.cpp select gate). Exposed so a test can prove the two
				// machines control DISJOINT unit sets - the real "both command same team"
				// symptom is invisible to a coop-value-only check.
				resp["host"] = _game->getCoopMod()->getHost();
				// Coop turn-init flags: isSelectable() only splits control when the coop
				// battle actually initialized. If _battleInit is false the gate falls
				// through to vanilla "all player units selectable" on BOTH machines.
				resp["battleInit"] = connectionTCP::_battleInit;
				resp["coopSession"] = _game->getCoopMod()->isCoopSession();
				resp["coopStatic"] = connectionTCP::getCoopStatic();
				resp["coopInventory"] = connectionTCP::coopInventory;
				resp["playerTurn"] = _game->getCoopMod()->getPlayerTurn();
				// Which machine currently OWNS the simulation: the coop battle
				// states only ship a packet when this is true, so a test that
				// drives a unit has to drive it from this side or the action
				// simply never reaches the peer.
				resp["activeSync"] = _game->getCoopMod()->_isActivePlayerSync;
				resp["coopGamemode"] = connectionTCP::getCoopGamemode();
				// PvP win/lose verdict (0=unset, 1=xcom, 2=alien/ufo).
				resp["pvpWin"] = _game->getCoopMod()->_coopPVPwin;
				// Skirmish diagnosis: the coop-init gate also depends on the campaign
				// flag and on the WAIT_BATTLESCAPE_* handshake having been exchanged.
				resp["coopCampaign"] = _game->getCoopMod()->getCoopCampaign();
				resp["waitBC"] = _game->getCoopMod()->_waitBC;
				resp["waitBH"] = _game->getCoopMod()->_waitBH;
				// Sub-conditions of the coop-init gate (BattlescapeState.cpp:1284) so a
				// test can see exactly which one blocks _battleInit from ever being set.
				// SavedBattleGame::getBattleGame()
				// dereferences _battleState UNCONDITIONALLY
				// (SavedBattleGame.cpp:1724-1727), so the `? :` guards this line
				// used to carry never ran - the crash happened INSIDE the
				// condition. A host parked in BriefingState (battle generated,
				// BattlescapeState not yet pushed) has _battleState == nullptr,
				// and one `battle_state` probe there hard-killed the process.
				// The null check belongs on getBattleState(), which really does
				// return the pointer.
				// and only a screen still on the state stack - a popped one is freed memory
				// (connectionTCP::isBattlescapeStateLive). Every BattlescapeState / BattlescapeGame read below uses bsLive.
				BattlescapeState* bsLive = connectionTCP::isBattlescapeStateLive(bg->getBattleState()) ? bg->getBattleState() : nullptr;
				BattlescapeGame* bgame = bsLive ? bg->getBattleGame() : nullptr;
				resp["isBusy"] = bgame ? bgame->isBusy() : false;
				resp["pendingStates"] = bgame ? (int)bgame->getStates().size() : 0; // settle proof (test-only probe)
				resp["panicHandled"] = bgame ? bgame->getPanicHandled() : false;
				resp["isPreview"] = bg->isPreview();
				// SavedBattleGame::_beforeGame - the pre-inventory flag nextStage()/
				// resetTurnCounter() raises and startFirstTurn()/resetUnitTiles() clears.
				// While it is true TileEngine::calculateLineVoxel excludes every unit from
				// line-of-sight, so this machine can spot nothing at all - a "sees no
				// aliens" desync is invisible in a unit census and only readable here.
				resp["beforeGame"] = bg->isBeforeGame();
				resp["clientPanicHandle"] = _game->getCoopMod()->_clientPanicHandle;
				resp["serverOwner"] = connectionTCP::getServerOwner();
				resp["saveOwnerId"] = connectionTCP::coop_save_owner_player_id;
				resp["battleOwnerPlayerName"] = bg->getBattleOwnerPlayerName();
				Base* selectedBase = sg->getBases()->empty() ? nullptr : sg->getSelectedBase();
				resp["selectedBase"] = selectedBase ? selectedBase->getName() : "";
				const BattleUnit* sel = bg->getSelectedUnit();
				resp["selectedId"] = sel ? sel->getId() : -1;
				// The actor of THIS machine's current
				// battle action (BattlescapeGame::_currentAction.actor), -1 for null,
				// beside selectedId - vanilla pairs the two on every player-driven
				// selection change (BattlescapeState::selectNextPlayerUnit), and the
				// client's co-op selection writers are what this reads. A pure read;
				// bgame is null while no BattlescapeState is wired (BriefingState).
				{
					BattleAction* curAction = bgame ? bgame->getCurrentAction() : nullptr;
					resp["currentActionActorId"] = (curAction && curAction->actor) ? curAction->actor->getId() : -1;
					// whether this machine is aiming, and the waypoints placed so far (a launch, a spray). Pure reads.
					resp["currentActionTargeting"] = curAction ? curAction->targeting : false;
					resp["currentActionWaypoints"] = curAction ? (int)curAction->waypoints.size() : -1;
				}
				// the two conditions BattlescapeState::mapClick checks
				// BEFORE it ever calls primaryAction (:1102, :1106). Without them
				// a swallowed map click is indistinguishable from a click that
				// reached primaryAction and was correctly refused - which is the
				// difference a gate test turns on.
				{
					BattlescapeState* bsForInput = bsLive;
					resp["mouseOverIcons"] = bsForInput ? bsForInput->getMouseOverIcons() : false;
					resp["cursorType"] = bsForInput ? (int)bsForInput->getMap()->getCursorType() : -1;
					// the mouse pointer's visibility on
					// THIS machine - the Game::getCursor() flag vanilla's popState() sets back with setVisible(true) beside
					// setupCursor(). A pure read, test-only: no game state, nothing on the wire.
					resp["cursorVisible"] = (_game && _game->getCursor()) ? _game->getCursor()->getVisible() : false;
					// The Map::draw hidden-movement gate's
					// own value on THIS machine. TRUE => the terrain is drawn; FALSE =>
					// the HIDDEN MOVEMENT message is blitted instead. Read-only.
					resp["hiddenMovementShown"] = bsForInput ? bsForInput->getMap()->hiddenMovementShown() : false;
					// The live Map surface's SDL lock count on THIS machine (-1 with no live battle screen). Above 0 between
					// frames, SDL refuses every blit of the map, so the map area stays black. Read-only.
					resp["mapSurfaceLocked"] = (bsForInput && bsForInput->getMap()->getSurface()) ? bsForInput->getMap()->getSurface()->locked : -1;
					// The path preview on THIS machine: Pathfinding's previewed flag and every tile that carries a
					// preview arrow or a TU marker, as [x, y, z, arrow, tu, colour]. Read-only.
					{
						Json::Value pv(Json::arrayValue);
						for (int i = 0; i < bg->getMapSizeXYZ(); ++i)
						{
							Tile* pt = bg->getTile(i);
							if (!pt || (pt->getPreview() == -1 && pt->getTUMarker() == -1))
								continue;
							Json::Value e(Json::arrayValue);
							e.append(pt->getPosition().x); e.append(pt->getPosition().y); e.append(pt->getPosition().z);
							e.append(pt->getPreview()); e.append(pt->getTUMarker()); e.append(pt->getMarkerColor());
							pv.append(e);
						}
						resp["previewTiles"] = pv;
						resp["pathPreviewed"] = bg->getPathfinding() ? bg->getPathfinding()->isPathPreviewed() : false;
					}
					// The HIDDEN MOVEMENT screen's AI progress bar on THIS machine: its value
					// and colour (0 until Map::refreshAIProgress ran). Read-only.
					resp["aiProgress"] = bsForInput ? bsForInput->getMap()->getAIProgressValue() : -1;
					resp["aiProgressColor"] = bsForInput ? bsForInput->getMap()->getAIProgressColor() : -1;
				}
				// The _txtCoopWait deny/cancel/desync banner's current
				// text (empty = hidden) - test introspection only, proves
				// "banner shown" for the forced-mismatch repro (CoopBattleUi::
				// showDesyncHalted() -> BattlescapeState::setCoopWaitText()).
				{
					BattlescapeState* bsForBanner = bsLive;
					resp["coopWaitText"] = bsForBanner ? bsForBanner->getCoopWaitText() : "";
					// The crosshair's accuracy display switch, as Map's draw reads it.
					resp["showInfoOnCursor"] = (bsForBanner && bsForBanner->getMap()) ? bsForBanner->getMap()->showInfoOnCursor() : false;
					// The END-TURN surface of older versions; the readiness tally drives it. Hidden
					// (empty) means no stray widget on the map strip.
					resp["coopEndTurnText"] = bsForBanner ? bsForBanner->getCoopEndTurnText() : "";
					// The button-inversion
					// probe - this machine's OWN seat armed per
					// the last applied tally, the same value the repaint
					// feeds BattlescapeState::setCoopEndTurnArmed().
					resp["coopEndTurnArmed"] = bsForBanner ? bsForBanner->getCoopEndTurnArmed() : false;
					// The tally text's colour index, its not-ready bit, whether the END TURN
					// button shows the pressed sprite, and a checksum of the button's pixels.
					resp["coopEndTurnTextColor"] = bsForBanner ? bsForBanner->getCoopEndTurnTextColor() : -1;
					resp["coopEndTurnNotReady"] = bsForBanner ? bsForBanner->getCoopEndTurnNotReady() : false;
					resp["coopEndTurnPressedShown"] = bsForBanner ? bsForBanner->getCoopEndTurnPressedShown() : false;
					resp["coopEndTurnButtonCrc"] = bsForBanner ? (Json::UInt)bsForBanner->getCoopEndTurnButtonCrc() : 0u;
					// The off-baton
					// gray-bottom-bar gate, model-side - the secondary check
					// beside the screen_pixels pixel read.
					resp["coopOffBatonGray"] = bsForBanner ? CoopBattleUi::coopOffBatonGrayActive() : false;
					// The readied order lock (parallel mode: this machine pressed END TURN).
					resp["coopReadyLock"] = bsForBanner ? CoopEndTurn::localSeatReadied() : false;
					// The VANILLA warning surface's text.
					// Every CO-OP message stays off _warning, so this asks a
					// different question from coopWaitText above - for example the LOCAL
					// VANILLA reserve refusal shown when a client's own TU reserve stops a
					// walk at step 1 ("Time Units reserved for Snap Shot").
					resp["warningText"] = bsForBanner ? bsForBanner->getWarningText() : "";
					// The visible-unit indicator buttons now
					// shown (BattlescapeState::coopHudUnits; test introspection only).
					if (bsForBanner)
					{
						std::vector<int> hudIds;
						int hudDirect = 0, hudEnemies = 0, hudWounded = 0;
						bsForBanner->coopHudUnits(hudIds, hudDirect, hudEnemies, hudWounded);
						Json::Value hud(Json::objectValue);
						Json::Value hudArr(Json::arrayValue);
						for (int id : hudIds)
							hudArr.append(id);
						hud["ids"] = hudArr;
						hud["direct"] = hudDirect;
						hud["enemies"] = hudEnemies;
						hud["wounded"] = hudWounded;
						resp["hudUnits"] = hud;
					}
					// The PAINTED HUD numbers, so a client-HUD-refresh test asserts what is
					// on the map strip rather than what the model holds - the two disagree
					// when a thin client does not repaint them from the apply path.
					if (bsForBanner)
					{
						int hTu = -1, hEn = -1, hHp = -1, hMo = -1;
						bsForBanner->getHudNumbers(hTu, hEn, hHp, hMo);
						Json::Value hud(Json::objectValue);
						hud["tu"] = hTu;
						hud["energy"] = hEn;
						hud["health"] = hHp;
						hud["morale"] = hMo;
						resp["hud"] = hud;
					}
				}
				// The CLIENT's held (busy-denied, awaiting auto-resubmit)
				// intent as {kind, actorId, iseq}, or null when nothing is
				// pending. Test introspection only - it makes "pending" an
				// observable state rather than something a test has to infer
				// from the banner text (which the busy DENY and the PENDING
				// hold deliberately share).
				resp["coopPendingIntent"] = CoopArbiter::pendingIntent();
				// Is the co-op chat overlay capturing the keyboard right
				// now? Game::run() feeds keys to ChatMenu AND still calls
				// _states.back()->handle(), so BattlescapeState::allowButtons()
				// carries a chat guard (legacy parity). Without this
				// probe a test could only observe the guard's EFFECT and could not
				// prove the chat was ever open - i.e. it could pass vacuously.
				{
					ChatMenu* chatUi = coop ? coop->getChatMenu() : nullptr;
					resp["chatActive"] = (chatUi != nullptr && chatUi->isActive());
					resp["chatMenuExists"] = (chatUi != nullptr);
					// the two OptionInfo-backed keys a gate test has to
					// PRESS. Reported rather than hardcoded in the test, because a
					// wrong constant would make a gate assertion fail for a reason
					// that has nothing to do with the gate.
					resp["keyChat"] = (int)Options::keyChat;
					resp["keyQuickLoad"] = (int)Options::keyQuickLoad;
				}
				const BattleUnit* giftSel = coop->getGiftSelectedBattleUnit();
				resp["giftSelectedId"] = giftSel ? giftSel->getId() : -1;
				Json::Value units(Json::arrayValue);
				// count of units whose health was driven <=0 that still
				// carry a non-null AIModule - should be 0 on both machines once the
				// generator releases gen-killed units' modules (BattlescapeGenerator::
				// releaseAIModulesOfUnitsKilledDuringGeneration).
				int unitsDeadWithAI = 0;
				// Each unit's `specialWeapons` = the ids
				// of the _items entries with isSpecialWeapon() it owns, in _items
				// order (a pure read).
				std::map<int, Json::Value> specialIdsByOwner;
				for (const BattleItem* it : *bg->getItems())
				{
					if (it && it->isSpecialWeapon())
					{
						Json::Value& ids = specialIdsByOwner[it->getOwner()->getId()];
						if (!ids.isArray())
							ids = Json::Value(Json::arrayValue);
						ids.append(it->getId());
					}
				}
				for (auto* u : *bg->getUnits())
				{
					Json::Value ju;
					ju["id"] = u->getId();
					ju["faction"] = (int)u->getFaction();
					ju["status"] = (int)u->getStatus();
					ju["isOut"] = u->isOut();
					ju["health"] = u->getHealth();
					ju["tu"] = u->getTimeUnits();
					ju["stun"] = u->getStunlevel();
					// Morale, whether the unit stands
					// on a tile (false for a dead/unconscious unit taken off the
					// map), and the UNIT's own on-fire turns (not the tile's).
					ju["morale"] = u->getMorale();
					ju["onTile"] = (u->getTile() != nullptr);
					ju["unitFire"] = u->getFire();
					// The unit's rules type (a pure read).
					ju["type"] = u->getType();
					// the conversion fields and the special
					// built-in weapons, pure reads. psiWeapon = getSpecialWeapon(BT_PSIAMP)'s
					// id, -1 when none.
					ju["originalFaction"] = (int)u->getOriginalFaction();
					ju["hasAI"] = (u->getAIModule() != nullptr); // a pure read
					ju["woundable"] = u->isWoundable(); // a pure read - whether the unit takes fatal wounds (BattleUnit::isWoundable)
					// Pure reads - vanilla's own visible flag, the
					// presentation predicate THIS machine's map and minimap draw a unit by, and the unit's own visible list.
					ju["visible"] = u->getVisible();
					ju["visibleHere"] = coopUnitVisibleHere(u);
					ju["customMarker"] = u->getCustomMarker(); // a pure read (machine-local, hash-excluded)
					{
						Json::Value seenIds(Json::arrayValue);
						for (const BattleUnit* v : *u->getVisibleUnits())
							if (v) seenIds.append(v->getId());
						ju["visibleUnits"] = seenIds;
					}
					ju["spawnUnit"] = u->getSpawnUnit() ? u->getSpawnUnit()->getType() : std::string();
					ju["respawn"] = u->getRespawn();
					{
						std::map<int, Json::Value>::const_iterator sw = specialIdsByOwner.find(u->getId());
						ju["specialWeapons"] = sw != specialIdsByOwner.end() ? sw->second : Json::Value(Json::arrayValue);
						const BattleItem* psi = u->getSpecialWeapon(BT_PSIAMP);
						ju["psiWeapon"] = psi ? psi->getId() : -1;
					}
					ju["name"] = u->getName(_game->getLanguage());
					// Pure reads of the two names the rename order ships and hashes. `_name` = the unit's own stored name (getName with no
					// language returns it for every unit type; `name` above translates a non-soldier's type);
					// `rawName` = the geoscape Soldier's raw name (Soldier::getName(false); "" without one).
					ju["_name"] = u->getName(nullptr);
					ju["rawName"] = u->getGeoscapeSoldier() ? u->getGeoscapeSoldier()->getName(false) : std::string();
					ju["isPlayerSoldier"] = (u->getGeoscapeSoldier() != nullptr);
					// In-battle control split. _coop 0 = host-controlled,
					// 1 = client-controlled; in SHARED it is derived from the owning
					// soldier's ownerPlayerId (seat) at mission start.
					ju["coop"] = (int)u->getCoopSeat();
					// Plain vanilla isSelectable(FACTION_PLAYER, ...) - no coop gating at
					// all. The real per-seat control gate is BattleAuthority::commandsUnit().
					ju["selectable"] = u->isSelectable(FACTION_PLAYER, false, false);
					// Mind-control markers for the PvP psi convergence test.
					ju["mindControllerId"] = u->getMindControllerId();
					// Mind control is derived, not stored (there is no stored flag).
					// Vanilla's own save-condition treats
					// mindControllerID 0 as "no controller" (BattleUnit.cpp save()),
					// so derive the boolean the same way rather than re-adding a field.
					ju["mindControlled"] = (u->getMindControllerId() != 0);
					ju["soldierId"] = u->getGeoscapeSoldier() ? u->getGeoscapeSoldier()->getId() : -1;
					ju["owner"] = u->getGeoscapeSoldier() ? u->getGeoscapeSoldier()->getOwnerPlayerId() : -1;
					ju["guestTank"] = u->getCoopGuestTank(); // a SEPARATE partner's tank on the host's craft ("" = none)
					BattleItem* w = u->getMainHandWeapon(false);
					ju["weapon"] = w ? w->getRules()->getType() : "";
					// The ARMOR TYPE (Armor::getType(), the
					// armors.rul `type:` key - e.g. STR_FLYING_SUIT_UC - NOT the storeItem).
					// The up/down gate's fixture seeds a flying suit with seed_soldier_armor
					// and must assert it landed on BOTH machines; no other reported field
					// exposes it.
					ju["armor"] = u->getArmor() ? u->getArmor()->getType() : "";
					// kill attribution (for coop outcome cross-validation)
					ju["murdererId"] = u->getMurdererId();
					ju["killedBy"] = (int)u->killedBy();
					ju["direction"] = u->getDirection();
					// The walk ev's `enAfter`, and the HASHED
					// `motionPoints` (the unitsStats member that
					// BattleUnit::keepWalking() bumps at every completed step).
					// Both are plain getters; without them a walk test could only
					// assert TU and would be blind to the two fields most likely
					// to drift on a mirrored step.
					ju["energy"] = u->getEnergy();
					ju["motionPoints"] = u->getMotionPoints();
					ju["scannedTurn"] = u->getScannedTurn(); // a pure read (machine-local, never saved or hashed)
					// The TURRET facing, additively alongside the
					// body facing above. Serialized per unit
					// (BattleUnit.cpp:717) but read by NO structured hash bucket
					// and not excluded from saveBlob, so it was only ever
					// observable through the saveBlob catch-all - a repro
					// asserting host/client turret parity needs it directly.
					ju["directionTurret"] = u->getTurretDirection();
					// The kneel atom's own observable.
					ju["kneeled"] = u->isKneeled();
					// Two plain getters, both needed by
					// the spot fixture and neither derivable from anything already
					// reported:
					//  * `reactions` is the numerator of
					//    BattleUnit::getReactionScore() (reactions * TU / maxTU),
					//    which TileEngine::getSpottingUnits() compares against the
					//    WALKER's own score before a unit may reaction-fire at all.
					//    repro_atom_spot pins its fixture by zeroing it on every
					//    non-player unit, and a pin that cannot be READ BACK is not
					//    a pin - a spot repro has to prove
					//    reaction fire was IMPOSSIBLE, not merely absent.
					//  * `spottedThisTurn` is BattleUnit::_unitsSpottedThisTurn, the
					//    very set the `spot` ev's `seen` list carries. It is in no
					//    hash bucket and in no serializer, so it is otherwise
					//    completely invisible to a test. It is what the fixture
					//    rule pins ("this actor has spotted nothing yet, on BOTH
					//    machines") and what the vanilla-oracle TRIPWIRE reads
					//    ("the set GREW, so the walk MUST have reported `spot`").
					//    Stated honestly: comparing the two machines' sets is a
					//    CONSISTENCY check and NOT a delivery proof, because the
					//    targeted per-ev calculateFOV(unit) recomputes the same set
					//    locally on a client - measured with a control build, see
					//    repro_atom_spot.py's "ONE HONEST LIMIT".
					ju["reactions"] = u->getBaseStats()->reactions;
					// The armor flag the ZERO-STEP spot
					// fix DEPENDS ON. `coopNoteWalkSpot` is emitted at the TOP of
					// vanilla's turning-site spot branch so its h:{unitsStats}
					// predates the `_preMovementCost` spend below it - but the
					// OTHER spend in that block,
					// `if (getTurnBeforeFirstStep()) spendTimeUnits(getTurnCost())`,
					// fires before `unitSpotted` is even computed and no hook
					// placement can precede it. It is unreachable only because
					// Armor::_turnBeforeFirstStep defaults false (Armor.cpp:39)
					// and no loaded ruleset sets it. Exposed so repro_atom_spot
					// can ASSERT that premise instead of trusting a comment - a
					// mod that sets it would silently reintroduce the desync.
					ju["turnBeforeFirstStep"] = u->getArmor()->getTurnBeforeFirstStep();
					// The placement test command's own 1x1 refusal
					// check (`getArmor()->getSize() == 1`), exposed so a test can
					// verify the SAME predicate rather than trusting the test command's
					// error string.
					ju["armorSize"] = u->getArmor()->getSize();
					// TEST-ONLY, pure reads: the two fields
					// the rules constructor derives from the ORIGINAL faction and never saves (the dark-vision distance, the
					// maximum armor), the saved current armor, and the AI pick-up flag.
					ju["darkVision"] = u->getMaxViewDistanceAtDark(nullptr);
					{
						Json::Value armorCur(Json::arrayValue), armorMax(Json::arrayValue);
						for (int side = 0; side < (int)SIDE_MAX; ++side)
						{
							armorCur.append(u->getArmor((UnitSide)side));
							armorMax.append(u->getMaxArmor((UnitSide)side));
						}
						ju["armorCur"] = armorCur;
						ju["armorMax"] = armorMax;
					}
					ju["pickUpActively"] = u->getPickUpWeaponsMoreActively();
					// On request only (`reloadProbe`): what a document load builds for this unit - its own record
					// read back exactly as SavedBattleGame::load's unit pass 1 builds a unit not linked to a geoscape soldier
					// (the rules constructor with the record's original faction and this save's difficulty, then
					// BattleUnit::load) into a throwaway unit that is never linked, registered or kept.
					if (req.get("reloadProbe", false).asBool() && !u->getGeoscapeSoldier())
					{
						Mod* modR = _game->getMod();
						YAML::YamlRootNodeWriter wR;
						wR.setAsMap();
						u->save(wR["unit"], modR->getScriptGlobal());
						YAML::YamlRootNodeReader rR(wR.emit(), "reload_probe");
						const YAML::YamlNodeReader& r = rR["unit"];
						const std::string typeR = r["genUnitType"].readVal<std::string>("");
						const std::string armorTypeR = r["genUnitArmor"].readVal<std::string>("");
						const UnitFaction factionR = r["faction"].readVal<UnitFaction>();
						const UnitFaction originalR = r["originalFaction"].readVal(factionR);
						if (modR->getUnit(typeR) && modR->getArmor(armorTypeR))
						{
							// MINT-WHITELIST-BEGIN: a test-only throwaway, deleted below, never in the battle
							BattleUnit* t = new BattleUnit(modR, modR->getUnit(typeR), originalR, u->getId(), nullptr,
								modR->getArmor(armorTypeR), modR->getStatAdjustment(sg->getDifficulty()), bg->getDepth(), nullptr);
							// MINT-WHITELIST-END
							t->load(r, modR, modR->getScriptGlobal());
							Json::Value maxR(Json::arrayValue), curR(Json::arrayValue);
							for (int side = 0; side < (int)SIDE_MAX; ++side)
							{
								maxR.append(t->getMaxArmor((UnitSide)side));
								curR.append(t->getArmor((UnitSide)side));
							}
							ju["reloadDarkVision"] = t->getMaxViewDistanceAtDark(nullptr);
							ju["reloadArmorMax"] = maxR;
							ju["reloadArmorCur"] = curR;
							delete t;
						}
					}
					if (u->getHealth() <= 0 && u->getAIModule() != nullptr) ++unitsDeadWithAI; // health<=0 = vanilla prepareHealth rule; meaningful pre/post the STATUS_DEAD flip
					{
						Json::Value spottedIds(Json::arrayValue);
						for (const BattleUnit* sp : u->getUnitsSpottedThisTurn())
							if (sp) spottedIds.append(sp->getId());
						ju["spottedThisTurn"] = spottedIds;
					}
					// The reaction-hand state btn{Left,Right}HandItemClick's
					// right-click branch writes. Serialized (BattleUnit.cpp:791-796)
					// and NOT on saveBlobExcludedUnitKey's list, so a client toggle
					// diverges the saveBlob bucket - but saveBlob only ever reports
					// "the document differs" without naming a field. These three
					// name it, the same reason directionTurret above is exposed.
					ju["reactOffLeft"] = u->isLeftHandDisabledForReactions();
					ju["reactOffRight"] = u->isRightHandDisabledForReactions();
					ju["reactPrefLeft"] = u->isLeftHandPreferredForReactions();
					ju["reactPrefRight"] = u->isRightHandPreferredForReactions();
					// The fatal wounds per body part
					// (BODYPART_MAX = 6, UnitBodyPart order), read-only - carried by
					// the delta and hashed in unitsStats.
					{
						Json::Value wounds(Json::arrayValue);
						for (int part = 0; part < (int)BODYPART_MAX; ++part)
							wounds.append(u->getFatalWound((UnitBodyPart)part));
						ju["wounds"] = wounds;
					}
					// The death display inputs, read-only - the overkill the
					// sprite's burn fade reads (getOverKillDamage(), derived from the synced health), the fall
					// phase, the armour's death frames, the unit's death sounds, and the panic / berserk lists
					// BattlescapeGame::handlePanickingUnit selects (the unit rules, else the geoscape
					// soldier's gender lists, else none).
					ju["overKill"] = u->getOverKillDamage();
					ju["fallPhase"] = u->getFallingPhase();
					ju["deathFrames"] = u->getArmor()->getDeathFrames();
					{
						auto soundList = [](const std::vector<int>& v)
						{
							Json::Value a(Json::arrayValue);
							for (int s : v)
								a.append(s);
							return a;
						};
						ju["deathSounds"] = soundList(u->getDeathSounds());
						Json::Value panicSounds(Json::arrayValue);
						Json::Value berserkSounds(Json::arrayValue);
						if (u->getUnitRules())
						{
							panicSounds = soundList(u->getUnitRules()->getPanicSounds());
							berserkSounds = soundList(u->getUnitRules()->getBerserkSounds());
						}
						else if (u->getGeoscapeSoldier())
						{
							const RuleSoldier* soldierRules = u->getGeoscapeSoldier()->getRules();
							const bool male = u->getGeoscapeSoldier()->getGender() == GENDER_MALE;
							panicSounds = soundList(male ? soldierRules->getMalePanicSounds()
							                             : soldierRules->getFemalePanicSounds());
							berserkSounds = soundList(male ? soldierRules->getMaleBerserkSounds()
							                               : soldierRules->getFemaleBerserkSounds());
						}
						ju["panicSounds"] = panicSounds;
						ju["berserkSounds"] = berserkSounds;
					}
					Position p = u->getPosition();
					ju["x"] = p.x; ju["y"] = p.y; ju["z"] = p.z;
					units.append(ju);
				}
				resp["units"] = units;
				resp["unitsDeadWithAI"] = unitsDeadWithAI; // positive control
				// Spotted hostiles: union of what all player units currently see.
				// The tactical driver targets only these (no omniscient wall-shots).
				std::set<int> spotted;
				for (auto* u : *bg->getUnits())
				{
					if (u->getFaction() != FACTION_PLAYER || u->isOut()) continue;
					for (auto* v : *u->getVisibleUnits())
						if (v->getFaction() == FACTION_HOSTILE) spotted.insert(v->getId());
				}
				Json::Value sp(Json::arrayValue);
				for (int id : spotted) sp.append(id);
				resp["spotted"] = sp;
				resp["ok"] = true;
			}
		}
		else if (cmd == "battle_gift_select")
		{
			SavedGame* sg = _game->getSavedGame();
			SavedBattleGame* bg = sg ? sg->getSavedBattle() : nullptr;
			const int unitId = req.get("unit_id", -1).asInt();

			BattleUnit* found = nullptr;
			if (bg)
			{
				for (BattleUnit* unit : *bg->getUnits())
				{
					if (unit->getId() == unitId)
					{
						found = unit;
						break;
					}
				}
			}

			if (!bg)
			{
				resp["error"] = "not in battlescape";
			}
			else if (!found)
			{
				resp["error"] = "battle unit not found";
			}
			else if (!coop->canGiftBattleUnit(found))
			{
				resp["error"] = "local player does not own a giftable live unit";
			}
			else
			{
				const BattleUnit* normalSelectedBefore = bg->getSelectedUnit();
				coop->setGiftSelectedBattleUnit(found);
				const BattleUnit* normalSelectedAfter = bg->getSelectedUnit();
				const BattleUnit* giftSelected = coop->getGiftSelectedBattleUnit();
				resp["selectedBeforeId"] = normalSelectedBefore ? normalSelectedBefore->getId() : -1;
				resp["selectedAfterId"] = normalSelectedAfter ? normalSelectedAfter->getId() : -1;
				resp["giftSelectedId"] = giftSelected ? giftSelected->getId() : -1;
				// Stub: BattlescapeGame has no isYourTurn (vanilla has none).
				resp["coopTurn"] = -1;
				resp["ok"] = true;
			}
		}
		else if (cmd == "open_battle_gift_dialog")
		{
			// Open the same GiftSoldierMenu used by the real give-unit key path.
			// This regression hook proves that a Custom Battle BattleUnit opens a
			// target-selection dialog instead of being transferred immediately.
			SavedGame* sg = _game->getSavedGame();
			SavedBattleGame* bg = sg ? sg->getSavedBattle() : nullptr;
			BattleUnit* found = coop->getGiftSelectedBattleUnit();

			if (!bg)
			{
				resp["error"] = "not in battlescape";
			}
			else if (!found || !coop->canGiftBattleUnit(found))
			{
				resp["error"] = "no valid local gift selection";
			}
			else
			{
				GiftSoldierMenu* menu = new GiftSoldierMenu(found, (int)found->getCoopSeat());
				_game->pushState(menu);

				Json::Value targets(Json::arrayValue);
				for (int targetId : menu->getTargetIds())
				{
					targets.append(targetId);
				}

				resp["battleUnitGift"] = menu->isBattleUnitGift();
				resp["unitId"] = menu->getBattleUnitId();
				resp["title"] = menu->getTitleText();
				resp["targets"] = targets;
				resp["ok"] = true;
			}
		}
		else if (cmd == "battle_gift")
		{
			SavedGame* sg = _game->getSavedGame();
			SavedBattleGame* bg = sg ? sg->getSavedBattle() : nullptr;
			const bool useGiftSelection = !req.isMember("unit_id");
			const int unitId = req.get("unit_id", -1).asInt();
			const int newOwner = req.get("owner", -1).asInt();
			const bool execute = req.get("execute", true).asBool();

			BattleUnit* found = useGiftSelection ? coop->getGiftSelectedBattleUnit() : nullptr;
			if (bg && !useGiftSelection)
			{
				for (BattleUnit* unit : *bg->getUnits())
				{
					if (unit->getId() == unitId)
					{
						found = unit;
						break;
					}
				}
			}

			if (!bg)
			{
				resp["error"] = "not in battlescape";
			}
			else if (!found)
			{
				resp["error"] = useGiftSelection
					? "no valid local gift selection"
					: "battle unit not found";
			}
			else
			{
				resp["unitId"] = found->getId();
				resp["soldierId"] = found->getGeoscapeSoldier()
					? found->getGeoscapeSoldier()->getId() : -1;
				resp["name"] = found->getName(_game->getLanguage());
				resp["beforeOwner"] = (int)found->getCoopSeat();
				resp["localSeat"] = connectionTCP::localSeat();
				// Stub: BattlescapeGame has no isYourTurn (vanilla has none).
				resp["coopTurn"] = -1;
				resp["canGift"] = coop->canGiftBattleUnit(found);

				if (execute)
				{
					if (!coop->canGiftBattleUnit(found))
					{
						resp["error"] = "local player does not own a giftable live unit";
					}
					else if (newOwner < 0 || newOwner >= connectionTCP::seatCount()
						|| newOwner == connectionTCP::localSeat())
					{
						resp["error"] = "invalid target owner";
					}
					else
					{
						coop->giftBattleUnit(found, newOwner, true);
						resp["afterOwner"] = (int)found->getCoopSeat();
						resp["playerTurnAfter"] = coop->getPlayerTurn();
						resp["ok"] = true;
					}
				}
				else
				{
					resp["ok"] = true;
				}
			}
		}
		else if (cmd == "battle_action")
		{
			// Unified battlescape action driver. action = select|move|shoot|
			// end_turn|abort. Reaches the BattlescapeGame via the top
			// BattlescapeState. All ops are on the main thread (race-free).
			// Actions are valid only while the tactical map itself is on top. During
			// a multi-stage transition SavedBattleGame::_battleState and lower stack
			// entries can still refer to the stage being deleted; never dereference
			// either of those transitional pointers.
			// The turn screen and the vote menu are modal overlays of the live
			// battlescape directly below them, never of a transitional stage, so
			// reach through them: the abort-vote tests act
			// while the turn-1 screen is still up, and repeat ABORT while the
			// abandon-mission vote is open. The in-battle gift notice is the same
			// kind of overlay, so reach through it too.
			BattlescapeState* bstate = nullptr;
			for (auto it = _game->getStates().rbegin(); it != _game->getStates().rend(); ++it)
			{
				if (dynamic_cast<NextTurnState*>(*it) || dynamic_cast<VoteMenu*>(*it)
					|| dynamic_cast<GiftNoticeState*>(*it))
					continue;
				bstate = dynamic_cast<BattlescapeState*>(*it);
				break;
			}
			BattlescapeGame* bg = bstate ? bstate->getBattleGame() : nullptr;
			SavedBattleGame* sbg = bg ? bg->getSave() : nullptr;
			std::string act = req.get("action", "").asString();
			if (!bg || !sbg)
			{
				resp["error"] = "not in battlescape";
			}
			else if (act == "end_turn")
			{
				bg->requestEndTurn(false);
				resp["ok"] = true;
			}
			else if (act == "end_turn_button")
			{
				if (bstate)
				{
					bstate->btnEndTurnClick(nullptr);
					resp["ok"] = true;
				}
				else
					resp["error"] = "no BattlescapeState";
			}
			else if (act == "abort")
			{
				// Proper abort: open the confirm dialog (AbortMissionState). The
				// driver then confirms it via dismiss_popup -> btnOkClick ->
				// finishBattle (recovers living units in the exit/craft zone).
				// (setAborted+requestEndTurn alone never ends the mission.)
				if (bstate)
				{
					bstate->btnAbortClick(nullptr);
					resp["ok"] = true;
				}
				else
					resp["error"] = "no BattlescapeState";
			}
			else if (act == "finish_victory")
			{
				// Drive the real BattlescapeState victory path. Final missions may
				// advance to another stage; callers repeat this after each real stage.
				if (bstate)
				{
					bstate->finishBattle(false, 1);
					resp["ok"] = true;
				}
				else
					resp["error"] = "no BattlescapeState";
			}
			else if (act == "kill_unit")
			{
				// Harness-only deterministic elimination for the PvP win/lose
				// gate. Kills a single unit ("unit" id), every living combatant
				// on a coop side ("coop_side": 0=host-side, 1=client-side) or every
				// living unit of a faction ("faction").
				// A coop side is NOT filtered by faction: the per-machine PvP remap makes the
				// enemy side FACTION_HOSTILE locally, so a coop-side wipe must key
				// on getCoop() alone and skip only neutrals. Apply on the machine
				// whose end-turn scan reads the result (the executor).
				int coopSide = req.get("coop_side", -1).asInt();
				int killId = req.get("unit", -1).asInt();
				int killFaction = req.get("faction", -1).asInt();
				Json::Value killed(Json::arrayValue);
				for (auto* u : *sbg->getUnits())
				{
					if (u->isOut() || u->getFaction() == FACTION_NEUTRAL) continue;
					bool match = (coopSide >= 0 && (int)u->getCoopSeat() == coopSide)
						|| (killId >= 0 && u->getId() == killId)
						|| (killFaction >= 0 && (int)u->getFaction() == killFaction);
					if (match)
					{
						u->instaKill();
						killed.append(u->getId());
					}
				}
				resp["killed"] = killed;
				resp["ok"] = true;
			}
			else if (act == "kill_unit_real")
			{
				// FAITHFUL lethal path (unlike kill_unit's instaKill): apply
				// overkill damage then run casualty processing so UnitDieBState
				// actually fires - dropping the dead unit's inventory to the
				// tile, spawning a corpse item, sending coop death packets and
				// checking autoEndBattle. These real-combat side effects are the
				// suspected source of the auto-end teardown heap corruption.
				// Apply on the AUTHORITATIVE machine only (host); the peer learns
				// of the deaths through the coop sync, same as real play.
				// Matches by "unit" id, "coop_side", or "faction".
				int coopSide = req.get("coop_side", -1).asInt();
				int killId = req.get("unit", -1).asInt();
				int killFaction = req.get("faction", -1).asInt();
				const bool stun = req.get("stun", false).asBool(); // vanilla's debug stun (BattlescapeState :3423)
				const RuleDamageType* dt = _game->getMod()->getDamageType(stun ? DT_STUN : DT_AP);
				// TEST-ONLY: {afterTickMs} holds the kill (a bounded wait on the main thread, at most 250 ms) until the
				// battle's state timer has run that many ms since its last tick, so the deaths are pushed at a known
				// timer phase; the answer's `tickMs` is the phase at the kill.
				const int afterTickMs = req.get("afterTickMs", -1).asInt();
				if (afterTickMs >= 0)
				{
					const Uint32 until = SDL_GetTicks() + 250;
					while ((int)bstate->coopStateTimerElapsed() < afterTickMs && SDL_GetTicks() < until)
					{
					}
					resp["tickMs"] = (int)bstate->coopStateTimerElapsed();
				}
				Json::Value killed(Json::arrayValue);
				for (auto* u : *sbg->getUnits())
				{
					if (u->isOut() || u->getFaction() == FACTION_NEUTRAL) continue;
					bool match = (coopSide >= 0 && (int)u->getCoopSeat() == coopSide)
						|| (killId >= 0 && u->getId() == killId)
						|| (killFaction >= 0 && (int)u->getFaction() == killFaction);
					if (match)
					{
						u->damage(Position(0, 0, 0), stun ? 1000 : u->getHealth() + 1000, dt, sbg, BattleActionAttack{});
						killed.append(u->getId());
					}
				}
				// spawn the death states (UnitDieBState) + trigger autoEnd
				bg->checkForCasualties(dt, BattleActionAttack{}, false, false);
				resp["killed"] = killed;
				resp["ok"] = true;
			}
			else if (act == "kill_units_real")
			{
				// TEST-ONLY batch form of kill_unit_real. {units: [id, ...], stun?} -> {ok, killed}.
				// For each id in list order: the same overkill damage kill_unit_real applies, with its skip of out and
				// neutral units (an id repeated in the list is applied once). Then ONE checkForCasualties, as
				// kill_unit_real runs when several units match: every death starts in this host frame, like one
				// explosion killing several. Same gating as kill_unit_real (in battlescape; send it to the host).
				const Json::Value& ids = req["units"];
				if (!ids.isArray())
				{
					resp["error"] = "units must be an array of unit ids";
				}
				else
				{
					const bool stun = req.get("stun", false).asBool();
					const RuleDamageType* dt = _game->getMod()->getDamageType(stun ? DT_STUN : DT_AP);
					Json::Value killed(Json::arrayValue);
					std::set<int> applied;
					for (const auto& value : ids)
					{
						const int killId = value.asInt();
						if (!applied.insert(killId).second) continue;
						for (auto* u : *sbg->getUnits())
						{
							if (u->getId() != killId) continue;
							if (!u->isOut() && u->getFaction() != FACTION_NEUTRAL)
							{
								u->damage(Position(0, 0, 0), stun ? 1000 : u->getHealth() + 1000, dt, sbg, BattleActionAttack{});
								killed.append(u->getId());
							}
							break;
						}
					}
					// spawn the death states (UnitDieBState) + trigger autoEnd, once for the whole list
					bg->checkForCasualties(dt, BattleActionAttack{}, false, false);
					resp["killed"] = killed;
					resp["ok"] = true;
				}
			}
			else if (act == "death_apply_hold")
			{
				// TEST-ONLY hook, sent to the CLIENT. {on: true|false}
				// -> {ok, on}. While on, the client's watcher runs ONE death-queue advance before a `death`
				// enqueue when the queue head has not started (CoopGhost::setDeathApplyHold), so a two-victim
				// burst's second death is enqueued behind a started head in every run. Battle-scoped.
				resp["on"] = CoopGhost::setDeathApplyHold(req.get("on", false).asBool());
				resp["ok"] = true;
			}
			else
			{
				// actions needing a unit
				int uid = req.get("unit", -1).asInt();
				BattleUnit* unit = nullptr;
				for (auto* u : *sbg->getUnits())
					if (u->getId() == uid) unit = u;
				if (!unit)
					resp["error"] = "no unit id";
				else if (act == "select")
				{
					sbg->setSelectedUnit(unit);
					resp["ok"] = true;
				}
				else if (act == "move")
				{
					Position dest(req.get("x", 0).asInt(), req.get("y", 0).asInt(), req.get("z", 0).asInt());
					sbg->setSelectedUnit(unit);
					BattleAction* a = bg->getCurrentAction();
					a->actor = unit; a->target = dest; a->type = BA_WALK;
					a->targeting = false; a->run = false; a->strafe = false;
					bg->getPathfinding()->calculate(a->actor, a->target, a->getMoveType());
					if (bg->getPathfinding()->getStartDirection() == -1)
						resp["error"] = "no path to target";
					else
					{
						bg->statePushBack(new UnitWalkBState(bg, *a));
						resp["ok"] = true;
					}
				}
				else if (act == "shoot")
				{
					int tid = req.get("target", -1).asInt();
					BattleUnit* tgt = nullptr;
					for (auto* u : *sbg->getUnits())
						if (u->getId() == tid) tgt = u;
					BattleItem* w = unit->getMainHandWeapon(false);
					if (!tgt)
						resp["error"] = "no target id";
					else if (!w)
						resp["error"] = "actor has no weapon in hand";
					else
					{
						std::string mode = req.get("mode", "snap").asString();
						BattleActionType bt = BA_SNAPSHOT;
						if (mode == "aimed") bt = BA_AIMEDSHOT;
						else if (mode == "auto") bt = BA_AUTOSHOT;
						sbg->setSelectedUnit(unit);
						BattleAction* a = bg->getCurrentAction();
						a->actor = unit; a->weapon = w; a->type = bt;
						a->targeting = true; a->target = tgt->getPosition();
						a->updateTU();
						resp["tuCost"] = a->Time;
						resp["tuHave"] = unit->getTimeUnits();
						bg->statePushBack(new UnitTurnBState(bg, *a));
						bg->statePushBack(new ProjectileFlyBState(bg, *a));
						resp["ok"] = true;
					}
				}
				else if (act == "psi_attack")
				{
					// Originate a REAL cross-machine mind-control the same way
					// primaryAction does (statePushBack(new PsiAttackBState), see
					// BattlescapeGame.cpp:1211). On the ACTIVE machine (activeSync==true)
					// PsiAttackBState::init takes its ORIGINATOR branch: it fires the
					// psi_attack animation packet, then ExplosionBState ->
					// TileEngine::psiAttack rolls the MC and psiAttackMessage flips
					// getCoop()/faction and sends the authoritative psi_result packet.
					// The old code called the receiver-side decoder (bstate->psi_attack),
					// which only REPLAYS a received attack locally - no flip, no send.
					int tid = req.get("target", -1).asInt();
					BattleUnit* tgt = nullptr;
					for (auto* u : *sbg->getUnits())
						if (u->getId() == tid) tgt = u;
					BattleItem* w = nullptr;
					int wid = req.get("weapon_id", -1).asInt();
					if (wid >= 0)
						for (auto* i : *unit->getInventory())
							if (i && i->getId() == wid) { w = i; break; }
					if (!w) w = unit->getMainHandWeapon(false);
					if (!w) w = unit->getLeftHandWeapon();
					if (!tgt)
						resp["error"] = "no target id";
					else if (!w)
						resp["error"] = "no psi-amp equipped";
					else
					{
						sbg->setSelectedUnit(unit);
						BattleAction* a = bg->getCurrentAction();
						a->actor = unit;
						a->weapon = w;
						a->type = (req.get("mode", "mc").asString() == "panic")
							? BA_PANIC : BA_MINDCONTROL;
						a->targeting = true;
						a->target = tgt->getPosition();
						a->updateTU();
						resp["tuCost"] = a->Time;
						resp["tuHave"] = unit->getTimeUnits();
						resp["activeSync"] = _game->getCoopMod()->_isActivePlayerSync;
						resp["targetVisible"] = tgt->getVisible();
						bg->statePushBack(new PsiAttackBState(bg, *a));  // == primaryAction:1211
						resp["ok"] = true;
					}
				}
				else if (act == "set_stat")
				{
					// Determinism helper: force psi capability so the MC roll
					// (TileEngine::psiAttackCalculate) is a near-certain success, and
					// optionally force a unit visible - the psiAttackMessage send guard
					// (BattlescapeGame.cpp:3162) requires victim->getVisible()==true.
					// getBaseStats() drives getPsiAccuracy's multiplier AND the psiSkill>0
					// usability gate; a geoscape soldier current stats drive
					// isNaturallyPsiCapable. Both surfaces are set. Apply on BOTH machines
					// - each one independently simulates the battle.
					UnitStats* bs = unit->getBaseStats();
					Soldier* gs = unit->getGeoscapeSoldier();
					UnitStats* cs = gs ? gs->getCurrentStatsEditable() : nullptr;
					auto setStat = [&](const std::string& name, int v)
					{
						if (name == "psiSkill")         { bs->psiSkill = v;    if (cs) cs->psiSkill = v; }
						else if (name == "psiStrength") { bs->psiStrength = v; if (cs) cs->psiStrength = v; }
						else if (name == "firing")      { bs->firing = v;      if (cs) cs->firing = v; }
						else if (name == "tu")          { bs->tu = v;          if (cs) cs->tu = v; }
						// the spot fixture's reaction-fire pin. A unit whose
						// `reactions` stat is 0 scores 0 in
						// BattleUnit::getReactionScore() and is therefore dropped by
						// TileEngine::getSpottingUnits()'s
						// `bu->getReactionScore() >= threshold` test for any walker
						// with a positive score - i.e. it cannot reaction-fire AT
						// ALL, before determineReactionType() is ever consulted.
						// `currStats` IS serialized (BattleUnit.cpp's
						// writer.write("currStats", _stats)) and is NOT on
						// saveBlobExcludedUnitKey's list, so it rides the saveBlob
						// bucket: like every other stat here it MUST be applied on
						// BOTH machines, and the fixture asserts all buckets EQUAL
						// immediately afterwards to prove it was.
						else if (name == "reactions")   { bs->reactions = v;   if (cs) cs->reactions = v; }
					};
					if (req.isMember("psiSkill"))    setStat("psiSkill", req["psiSkill"].asInt());
					if (req.isMember("psiStrength")) setStat("psiStrength", req["psiStrength"].asInt());
					if (req.isMember("stat"))        setStat(req["stat"].asString(), req.get("value", 0).asInt());
					if (req.isMember("visible"))     unit->setVisible(req["visible"].asBool());
					if (req.get("refill", false).asBool())
						unit->setTimeUnits(bs->tu);
					CoopDelta::absorbUnit(unit); // `refill` writes TU
					resp["psiSkill"] = bs->psiSkill;
					resp["psiStrength"] = bs->psiStrength;
					resp["visible"] = unit->getVisible();
					resp["tu"] = unit->getTimeUnits();
					resp["ok"] = true;
				}
				else if (act == "door")
				{
					// Right-click door open. Pushes a UnitTurnBState with BA_NONE.
					// Accepts (x,y,z) target coordinates or computes one tile ahead
					// in the unit's facing direction. Direction=0 is North, clockwise.
					BattleAction a;
					a.actor = unit;
					a.type = BA_NONE;
					a.targeting = false;
					if (req.isMember("x") && req.isMember("y") && req.isMember("z"))
					{
						a.target = Position(req["x"].asInt(), req["y"].asInt(), req["z"].asInt());
					}
					else
					{
						// Direction 0=North, clockwise
						static const int dx[8] = {0, 1, 1, 1, 0, -1, -1, -1};
						static const int dy[8] = {-1, -1, 0, 1, 1, 1, 0, -1};
						int d = unit->getDirection();
						a.target = Position(unit->getPosition().x + dx[d],
										   unit->getPosition().y + dy[d],
										   unit->getPosition().z);
					}
					// Optional `hostClick`: open the host's coop action context first, as the host's own
					// right-click does (BattlescapeGame.cpp, "turn to or open door"), so the open ends
					// with its bt_action_end. On the alien side this is an alien's door open that ends
					// with that envelope.
					if (req.get("hostClick", false).asBool())
						CoopArbiter::beginHostLocalTurn(unit, false);
					bg->statePushBack(new UnitTurnBState(bg, a));
					resp["ok"] = true;
				}
				else if (act == "turn")
				{
					// Pure 1/8 turn (one direction step clockwise). Pushes a
					// UnitTurnBState with BA_TURN targeting one step clockwise
					// from the unit's current facing direction. XCOM soldiers
					// cost exactly 1 TU per 1/8 turn.
					int newDir = (unit->getDirection() + 1) % 8;
					static const int dx[8] = {0, 1, 1, 1, 0, -1, -1, -1};
					static const int dy[8] = {-1, -1, 0, 1, 1, 1, 0, -1};
					Position target(unit->getPosition().x + dx[newDir],
									unit->getPosition().y + dy[newDir],
									unit->getPosition().z);
					BattleAction a;
					a.actor = unit;
					a.target = target;
					a.type = BA_TURN;
					a.targeting = false;
					bg->statePushBack(new UnitTurnBState(bg, a));
					resp["ok"] = true;
				}
				else
					resp["error"] = "unknown battle action";
			}
		}
		else if (cmd == "inject_input")
		{
			// FAITHFUL input replay: push a real SDL event into the queue so it
			// flows through Game::run's event loop (pre-dispatch work + per-event
			// state re-init at Game.cpp:426) exactly like a player's key/click -
			// NOT a direct handler call. Runs on the main thread (pump()), so
			// SDL_PushEvent is safe. kind=key (default, sym via "key", default
			// keyOk) or kind=click (at x/y) or kind=modstate (latch/clear the
			// modifier only, push nothing). Optional "mod" latches SDL's modifier
			// state first (see the block below for why it is not restored).
			std::string kind = req.get("kind", "key").asString();
			// optional MODIFIER state ("ctrl"|"shift"|"alt"|"none"). The
			// battlescape's ctrl-chords read Game::isCtrlPressed(), which is
			// SDL_GetModState() (Game.cpp:845-852) - SDL's own latched modifier
			// state, which SDL_PushEvent does NOT update, so a pushed KEYDOWN alone
			// can never drive ctrl-B (a ctrl-B test on the
			// client). SDL_SetModState LATCHES: the pushed events are
			// consumed later, on Game::run's next SDL_PollEvent pass, so the state
			// deliberately is NOT restored here - the caller clears it with a
			// follow-up {"mod":"none"} once the chord has been consumed.
			if (req.isMember("mod"))
			{
				const std::string modName = req.get("mod", "none").asString();
				int mods = KMOD_NONE;
				if (modName == "ctrl") mods = KMOD_LCTRL;
				else if (modName == "shift") mods = KMOD_LSHIFT;
				else if (modName == "alt") mods = KMOD_LALT;
				SDL_SetModState((SDLMod)mods);
				resp["modState"] = modName;
			}
			SDL_Event ev;
			memset(&ev, 0, sizeof(ev));
			if (kind == "key")
			{
				testServerPushKey(req.get("key", (int)Options::keyOk).asInt(), req.get("unicode", -1).asInt()); // shared with battle_arm_key
				resp["ok"] = true;
			}
			else if (kind == "keydown" || kind == "keyup")
			{
				// coop: TEST-ONLY - one half of a key press: "keydown" pushes the press alone (sent twice it is a held
				// key's repeat), "keyup" the release alone. `key`, `unicode` and `mod` as for "key".
				const int sym = req.get("key", (int)Options::keyOk).asInt();
				const bool down = kind == "keydown";
				ev.type = down ? SDL_KEYDOWN : SDL_KEYUP;
				ev.key.state = down ? SDL_PRESSED : SDL_RELEASED;
				ev.key.keysym.sym = (SDLKey)sym;
				ev.key.keysym.mod = SDL_GetModState();
				if (down)
				{
					const int unicode = req.get("unicode", -1).asInt();
					ev.key.keysym.unicode = unicode >= 0 ? (Uint16)unicode : (sym < 128) ? (Uint16)sym : 0;
				}
				SDL_PushEvent(&ev);
				resp["ok"] = true;
			}
			else if (kind == "click")
			{
				int x = req.get("x", 160).asInt();
				int y = req.get("y", 100).asInt();
				// optional "button" (default "left") - "right"
				// drives SDL_BUTTON_RIGHT, needed by the secondaryAction
				// intercept's faithful-UI repro variant (right-click = turn/door
				// in vanilla battlescape input). The older versions' body
				// this extends was left-only.
				// "middle" added (additively) - the NEXT-STOP button's
				// by-DISTANCE variant (BattlescapeState::btnNextStopMClick ->
				// SavedBattleGame::selectNextPlayerUnitByDistance) is bound to
				// SDL_BUTTON_MIDDLE, and it is one of the three selection paths
				// a test must drive through real input.
				// "wheelup" / "wheeldown" turn the mouse wheel: SDL 1.2 reports a
				// wheel step as a press and release of button 4 / 5 at the
				// pointer, which is the event pair pushed below.
				std::string buttonName = req.get("button", "left").asString();
				Uint8 button = (buttonName == "right") ? SDL_BUTTON_RIGHT
					: (buttonName == "middle") ? SDL_BUTTON_MIDDLE
					: (buttonName == "wheelup") ? SDL_BUTTON_WHEELUP
					: (buttonName == "wheeldown") ? SDL_BUTTON_WHEELDOWN : SDL_BUTTON_LEFT;
				ev.type = SDL_MOUSEBUTTONDOWN;
				ev.button.button = button;
				ev.button.state = SDL_PRESSED;
				ev.button.x = (Uint16)x; ev.button.y = (Uint16)y;
				SDL_PushEvent(&ev);
				memset(&ev, 0, sizeof(ev));
				ev.type = SDL_MOUSEBUTTONUP;
				ev.button.button = button;
				ev.button.state = SDL_RELEASED;
				ev.button.x = (Uint16)x; ev.button.y = (Uint16)y;
				SDL_PushEvent(&ev);
				resp["ok"] = true;
			}
			else if (kind == "down" || kind == "up")
			{
				// coop: TEST-ONLY - one half of a click at window pixel (x, y): "down" presses the mouse button and
				// keeps it held (a button under it draws pressed), "up" lets it go. Let go over the same control
				// it is a click; anywhere else the control is released without one. `button` as for "click".
				const std::string buttonName = req.get("button", "left").asString();
				const Uint8 button = (buttonName == "right") ? SDL_BUTTON_RIGHT
					: (buttonName == "middle") ? SDL_BUTTON_MIDDLE : SDL_BUTTON_LEFT;
				const bool down = kind == "down";
				ev.type = down ? SDL_MOUSEBUTTONDOWN : SDL_MOUSEBUTTONUP;
				ev.button.button = button;
				ev.button.state = down ? SDL_PRESSED : SDL_RELEASED;
				ev.button.x = (Uint16)req.get("x", 160).asInt();
				ev.button.y = (Uint16)req.get("y", 100).asInt();
				SDL_PushEvent(&ev);
				resp["ok"] = true;
			}
			else if (kind == "modstate")
			{
				// latch/clear the modifier ONLY, push no event. The CLEARING
				// call must not push a key, or it lands on whatever state the chord
				// just opened - an ESC clearing the ctrl latch closed the very
				// BriefingState ctrl-B had just pushed (observed 2026-09-02).
				resp["ok"] = true;
			}
			else if (kind == "motion")
			{
				// coop: TEST-ONLY - ONE real SDL mouse-motion event at
				// window pixel (x, y), consumed by Game::run like the click above: the game's Cursor and the top state's surfaces
				// see a player's mouse move (no button held; xrel / yrel 0).
				ev.type = SDL_MOUSEMOTION;
				ev.motion.state = 0;
				ev.motion.x = (Uint16)req.get("x", 160).asInt();
				ev.motion.y = (Uint16)req.get("y", 100).asInt();
				ev.motion.xrel = 0;
				ev.motion.yrel = 0;
				SDL_PushEvent(&ev);
				resp["ok"] = true;
			}
			else
			{
				resp["error"] = "inject_input: unknown kind";
			}
		}
		else if (cmd == "cursor_pos")
		{
			// coop: TEST-ONLY, read-only - the game Cursor's position in logical screen pixels (what a player's
			// mouse moved last), and the top state's first Inventory surface's top-left (-1 with none).
			resp["x"] = _game->getCursor() ? _game->getCursor()->getX() : -1;
			resp["y"] = _game->getCursor() ? _game->getCursor()->getY() : -1;
			int invX = -1, invY = -1;
			if (!_game->getStates().empty())
			{
				for (auto* s : _game->getStates().back()->getSurfaces())
				{
					if (auto* i = dynamic_cast<Inventory*>(s)) { invX = i->getX(); invY = i->getY(); break; }
				}
			}
			resp["invX"] = invX;
			resp["invY"] = invY;
			resp["ok"] = true;
		}
		else if (cmd == "list_widgets")
		{
			// Introspection: dump the top state's child surfaces (type, rect,
			// visibility, and TextButton caption) so a semantic test can map a
			// role/caption to a widget instead of hardcoding pixel coords.
			// coop: "state" (a class name, e.g. "GeoscapeState") lists the topmost state of that class on the stack instead,
			// so a test can find a control of a screen that another screen covers.
			State* top = _game->getStates().empty() ? nullptr : _game->getStates().back();
			const std::string wantState = req.get("state", "").asString();
			if (!wantState.empty())
			{
				top = nullptr;
				for (auto it = _game->getStates().rbegin(); it != _game->getStates().rend() && !top; ++it)
				{
					if (SharedEcon::reportScreenName(*it) == wantState)
						top = *it;
				}
			}
			Json::Value arr(Json::arrayValue);
			if (top)
			{
				int idx = 0;
				for (auto* s : top->getSurfaces())
				{
					if (!s) { idx++; continue; }
					Json::Value e;
					e["idx"] = idx++;
					e["type"] = typeid(*s).name();
					e["interactive"] = (dynamic_cast<InteractiveSurface*>(s) != nullptr);
					e["visible"] = s->getVisible();
					e["x"] = s->getX(); e["y"] = s->getY();
					e["w"] = s->getWidth(); e["h"] = s->getHeight();
					// read-only - a POPUP window's state hides every surface until its popup ends
					// (Window::think -> State::hideAll) and a hidden InteractiveSurface ignores input; `visible` does not show it.
					e["hidden"] = s->getHidden();
					if (auto* tb = dynamic_cast<TextButton*>(s)) e["text"] = tb->getText();
					// plain Text captions too (additive - a TextButton IS not a
					// Text, the two dynamic_casts are disjoint). Needed to read what a
					// BriefingState actually rendered, e.g. the carried mission labels
					// after ctrl-B on a thin client.
					else if (auto* tx = dynamic_cast<Text*>(s)) e["text"] = tx->getText();
					// a text field: what it shows and whether it has the keyboard
					else if (auto* te = dynamic_cast<TextEdit*>(s))
					{
						e["editText"] = te->getText();
						e["focused"] = te->isFocused();
					}
					// the row a drop-down list shows
					else if (auto* cb = dynamic_cast<ComboBox*>(s)) e["selected"] = (Json::UInt)cb->getSelected();
					// a list: how many rows it has, and the text of every cell, row by row
					else if (auto* tl = dynamic_cast<TextList*>(s))
					{
						e["rowCount"] = (int)tl->getTexts();
						e["rows"] = Json::Value(Json::arrayValue);
						for (size_t r = 0; r < tl->getTexts(); ++r)
						{
							Json::Value row(Json::arrayValue);
							for (size_t c = 0; c < tl->getCellCount(r); ++c)
								row.append(tl->getCellText(r, c));
							e["rows"].append(row);
						}
					}
					// a report button's icon: its name, its box on the screen, the colour of its last draw, its
					// pixels read back from the button ('X' where the pixel has that colour), the count of
					// pixels of that colour in the label's area (inside the button's frame, right of the icon),
					// and whether the last draw showed the button pressed
					if (auto* ib = dynamic_cast<FeedbackIconButton*>(s))
					{
						const int ix = ib->getIconX(), iy = ib->getIconY(), n = FeedbackIconButton::ICON_SIZE;
						const Uint8 ic = ib->getIconColor();
						e["icon"] = ib->getIconName();
						e["iconRect"]["x"] = ib->getX() + ix;
						e["iconRect"]["y"] = ib->getY() + iy;
						e["iconRect"]["w"] = n;
						e["iconRect"]["h"] = n;
						e["iconColor"] = (int)ic;
						Json::Value rows(Json::arrayValue);
						for (int r = 0; r < n; ++r)
						{
							std::string row;
							for (int c = 0; c < n; ++c)
								row += ib->getPixel(ix + c, iy + r) == ic ? 'X' : '.';
							rows.append(row);
						}
						e["iconRows"] = rows;
						int labelPixels = 0;
						for (int y = 2; y < ib->getHeight() - 2; ++y)
							for (int x = ix + n + 1; x < ib->getWidth() - 2; ++x)
								labelPixels += ib->getPixel(x, y) == ic ? 1 : 0;
						e["iconLabelPixels"] = labelPixels;
						e["pressed"] = ib->wasDrawnPressed();
					}
					arr.append(e);
				}
			}
			resp["ok"] = true;
			resp["state"] = top ? typeid(*top).name() : "none";
			resp["widgets"] = arr;
		}
		else if (cmd == "click_widget")
		{
			// SEMANTIC input: locate a widget in the top state and push a REAL SDL
			// click at its rect centre - through Game::run's event loop, exactly
			// like inject_input, but resolution/layout independent (no hardcoded
			// pixel coords). Selection: match = case-insensitive substring of a
			// TextButton caption; nth disambiguates multiple matches (default 0).
			// With no match, nth selects among the state's visible
			// InteractiveSurfaces in add()-order.
			State* top = _game->getStates().empty() ? nullptr : _game->getStates().back();
			if (!top)
			{
				resp["error"] = "click_widget: no state";
			}
			else
			{
				std::string match = req.get("match", "").asString();
				std::string lc = match; for (auto& c : lc) c = (char)tolower((unsigned char)c);
				int nth = req.get("nth", 0).asInt();
				Surface* chosen = nullptr;
				std::string chosenText;
				int seen = 0;
				for (auto* s : top->getSurfaces())
				{
					if (!s || !s->getVisible()) continue;
					if (!dynamic_cast<InteractiveSurface*>(s)) continue;
					if (!match.empty())
					{
						auto* tb = dynamic_cast<TextButton*>(s);
						if (!tb) continue;
						std::string t = tb->getText();
						std::string tlc = t; for (auto& c : tlc) c = (char)tolower((unsigned char)c);
						if (tlc.find(lc) == std::string::npos) continue;
					}
					if (seen++ < nth) continue;
					chosen = s;
					if (auto* tb = dynamic_cast<TextButton*>(s)) chosenText = tb->getText();
					break;
				}
				if (!chosen)
				{
					resp["error"] = "click_widget: no match";
					resp["match"] = match;
				}
				else
				{
					double bx = chosen->getX() + chosen->getWidth() / 2.0;
					double by = chosen->getY() + chosen->getHeight() / 2.0;
					Screen* scr = _game->getScreen();
					int wx = (int)(bx * scr->getXScale() + scr->getCursorLeftBlackBand());
					int wy = (int)(by * scr->getYScale() + scr->getCursorTopBlackBand());
					// optional "button" (default "left"), same three names
					// inject_input takes. The battlescape icon row binds three
					// DIFFERENT handlers to the one NEXT-STOP button - left, middle
					// (by distance) and right (undo) - and two of them are selection
					// paths a test must drive through real input. It belongs HERE
					// rather than on inject_input because click_widget is the call
					// that already converts a widget's BASE rect into WINDOW pixels
					// (Screen::getXScale() is 2 in the harness's 640x400 window), and
					// a raw base-coordinate click simply lands somewhere else.
					const std::string cwButtonName = req.get("button", "left").asString();
					const Uint8 cwButton = (cwButtonName == "right") ? SDL_BUTTON_RIGHT
						: (cwButtonName == "middle") ? SDL_BUTTON_MIDDLE : SDL_BUTTON_LEFT;
					SDL_Event ev; memset(&ev, 0, sizeof(ev));
					ev.type = SDL_MOUSEBUTTONDOWN; ev.button.button = cwButton;
					ev.button.state = SDL_PRESSED; ev.button.x = (Uint16)wx; ev.button.y = (Uint16)wy;
					SDL_PushEvent(&ev);
					memset(&ev, 0, sizeof(ev));
					ev.type = SDL_MOUSEBUTTONUP; ev.button.button = cwButton;
					ev.button.state = SDL_RELEASED; ev.button.x = (Uint16)wx; ev.button.y = (Uint16)wy;
					SDL_PushEvent(&ev);
					resp["ok"] = true;
					resp["button"] = cwButtonName;
					resp["text"] = chosenText;
					resp["baseX"] = (int)bx; resp["baseY"] = (int)by;
					resp["winX"] = wx; resp["winY"] = wy;
				}
			}
		}
		else if (cmd == "close_nextturn")
		{
			// Invoke the REAL end-of-turn close (NextTurnState::close), which the
			// auto-end path routes into BattlescapeState::finishBattle. NOTE:
			// dismiss_popup merely _game->popState()s a NextTurnState WITHOUT
			// running close(), so the auto-end teardown never fires that way -
			// which is why the auto-end crash never reproduced through it.
			if (auto* nts = topState<NextTurnState>(_game))
			{
				nts->close();
				resp["ok"] = true;
				resp["handled"] = "NextTurnState::close";
			}
			else
			{
				resp["error"] = "no NextTurnState on top";
			}
		}
		else if (cmd == "battle_autoend")
		{
			// Deterministically drive the all-aliens-dead crash site into finishBattle.
			// In a SHARED mission-start the BattlescapeState is wired as the save's
			// battle state (setBattleState) but never pushed - the players sit on the
			// Briefing - so its state machine never ticks and the empty-battle auto-end
			// that would push the first-turn overlay only lands as a race. Replicate
			// exactly what BattlescapeGame::endTurn does (BattlescapeGame.cpp:1494):
			// push NextTurnState(_save, bs). close_nextturn then routes into
			// finishBattle (the crash site). No-op if no battle is wired.
			SavedBattleGame* sbg = _game->getSavedGame()
				? _game->getSavedGame()->getSavedBattle() : nullptr;
			BattlescapeState* bstate = sbg ? sbg->getBattleState() : nullptr;
			if (!sbg || !bstate)
			{
				resp["error"] = "no wired battlescape state";
			}
			else
			{
				BattlescapeTally before = bstate->getBattleGame()->tallyUnits();
				_game->pushState(new NextTurnState(sbg, bstate));
				resp["ok"] = true;
				resp["liveAliens"] = before.liveAliens;
				resp["pushed"] = "NextTurnState";
			}
		}
		else if (cmd == "dismiss_popup")
		{
			// Confirm/close the top geoscape popup (event intro, etc.). Handled
			// types grow as the play driver discovers them. Reports the type so
			// unknown popups surface instead of silently hanging.
			State* top = topState<State>(_game);
			resp["type"] = top ? typeid(*top).name() : "none";
			// TEST-ONLY read: which site a mission-site alert shows (site ids are counted per marker name)
			if (auto* mdTop = dynamic_cast<MissionDetectedState*>(top))
				if (MissionSite* held = mdTop->coopHeldSite())
				{
					resp["siteId"] = held->getId();
					resp["siteType"] = held->getType();
				}
			// Atomic "keep" list. If the caller is waiting for
			// this popup, do NOT pop it - report it instead. Checked FIRST so no
			// dismiss branch below can ever eat a state the harness wants to inspect.
			if (top && req.isMember("keep") && req["keep"].isArray())
			{
				const std::string topName = typeid(*top).name();
				for (const auto& k : req["keep"])
				{
					if (k.isString() && !k.asString().empty() && topName.find(k.asString()) != std::string::npos)
					{
						resp["kept"] = true;
						resp["handled"] = "kept";
						resp["ok"] = true;
						break;
					}
				}
			}
			if (resp.isMember("kept"))
			{
				// kept: the existing dismiss chain below is skipped entirely
			}
			else if (auto* rc = dynamic_cast<ResearchCompleteState*>(top))
			{
				// Research-complete popup: OK by default. view_reports presses the real
				// VIEW REPORTS button instead, which opens the topic and bonus articles
				// as ArticleState tops (their ids are reported as they are dismissed).
				if (req.get("view_reports", false).asBool())
					rc->btnReportClick(nullptr);
				else
					rc->btnOkClick(nullptr);
				resp["handled"] = "ResearchCompleteState";
				resp["ok"] = true;
			}
			else if (auto* ev = dynamic_cast<GeoscapeEventState*>(top))
			{
				ev->btnOkClick(nullptr);
				resp["handled"] = "GeoscapeEventState";
				resp["ok"] = true;
			}
			else if (auto* art = dynamic_cast<ArticleState*>(top))
			{
				// Ufopaedia article (event reward / intro). Press the real OK
				// button via the testConfirm forwarder (ArticleState::btnOkClick is
				// protected); it is the exact handler _btnOk fires. For an article
				// btnOkClick is itself only _game->popState(), but we route through
				// the real control for faithfulness/consistency.
				resp["article"] = art->getId();
				art->testConfirm();
				resp["handled"] = "ArticleState->btnOkClick";
				resp["ok"] = true;
			}
			else if (auto* mr = dynamic_cast<MonthlyReportState*>(top))
			{
				mr->btnOkClick(nullptr);
				resp["handled"] = "MonthlyReportState";
				resp["ok"] = true;
			}
			else if (auto* md = dynamic_cast<MissionDetectedState*>(top))
			{
				// New mission-site alert. Default action = skip (cancel); the
				// site stays on the globe. The play driver decides per site type
				// whether to instead dispatch a craft (engage) separately.
				md->btnCancelClick(nullptr);
				resp["handled"] = "MissionDetectedState";
				resp["ok"] = true;
			}
			else if (auto* ud = dynamic_cast<UfoDetectedState*>(top))
			{
				// New UFO alert. Cancel (not Intercept) = acknowledge and close;
				// the UFO stays on the globe. btnCancelClick sets the acknowledged
				// flag so it does not immediately re-alert.
				ud->btnCancelClick(nullptr);
				resp["handled"] = "UfoDetectedState";
				resp["ok"] = true;
			}
			else if (auto* nt = dynamic_cast<NextTurnState*>(top))
			{
				// "Turn N" screen. Press the real close handler a player triggers
				// (any key/click -> NextTurnState::close, public in vanilla,
				// so call it directly). close() runs the full turn-close - unit
				// tally, finishBattle/recenter - not a raw pop, so it reaches the
				// tactical map exactly as a player would.
				nt->close();
				resp["handled"] = "NextTurnState->close";
				resp["ok"] = true;
			}
			else if (auto* ab = dynamic_cast<AbortMissionState*>(top))
			{
				ab->btnOkClick(nullptr);
				resp["handled"] = "AbortMissionState";
				resp["ok"] = true;
			}
			else if (auto* ac = dynamic_cast<AliensCrashState*>(top))
			{
				// "All aliens killed in the crash" instant-win popup (0 live
				// aliens at generation, e.g. a crashed scout whose power source
				// wiped the crew). OK -> popState + new DebriefingState. This is
				// the no-combat auto-end path: load -> begin mission -> click OK.
				ac->btnOkClick(nullptr);
				resp["handled"] = "AliensCrashState";
				resp["ok"] = true;
			}
			else if (auto* db = dynamic_cast<DebriefingState*>(top))
			{
				db->btnOkClick(nullptr);
				resp["handled"] = "DebriefingState";
				resp["ok"] = true;
			}
			else if (auto* bd = dynamic_cast<BaseDestroyedState*>(top))
			{
				// A full loss removes the base only in the real OK handler; a raw
				// pop would leave the destroyed base in the world.
				bd->btnOkClick(nullptr);
				resp["handled"] = "BaseDestroyedState";
				resp["ok"] = true;
			}
			else if (auto* cp = dynamic_cast<CraftPatrolState*>(top))
			{
				// "Craft reached destination / now patrolling" alert. Press the real
				// OK button via the testConfirm forwarder (same handler _btnOk fires,
				// CraftPatrolState::btnOkClick); for this alert OK is itself only
				// _game->popState(), routed through the real control for consistency.
				cp->testConfirm();
				resp["handled"] = "CraftPatrolState->btnOkClick";
				resp["ok"] = true;
			}
			else if (!top || dynamic_cast<GeoscapeState*>(top))
			{
				// Geoscape itself on top: nothing to dismiss.
				resp["handled"] = "none";
				resp["ok"] = true;
			}
			else if (auto* cs = dynamic_cast<CoopState*>(top))
			{
				// CoopState dialog.  In a skirmish (lobbyMode 0) a DROPPED connection
				// strands the peer on a terminal "Server connection lost" dialog
				// (client code 21 / host code 20, both pushed only on onConnect==-2)
				// with no host signal ever coming - the abort-vote flow leaves the
				// client there after the host quits (test_pvp_skirmish_abort).  Press
				// the real Back button (CoopState::previous) on only those - the same
				// handler _btnBack fires - so the harness does not hang and leaves
				// exactly as a player clicking Back would.
				//
				// Every OTHER CoopState here is a TRANSIENT load/stream wait the coop
				// network thread (loopData/onTCPMessage) is actively resolving - e.g.
				// the skirmish battle stream parks the client on codes 1/4 while it
				// downloads the battle.  Tearing the stack down with setState() while
				// that thread is mid pushState/popState races the two unsynchronized
				// _states mutations and can empty the stack, so Game::run reaches
				// _states.back()->init() on an empty vector (Game.cpp:209, 0xC0000005).
				// The connection-lost codes never appear while a stream is live (they
				// require onConnect==-2), so gating on them is race-free.  Never nuke a
				// transient wait: report it and let the caller keep polling until the
				// battle/world lands (the pre-#93 behaviour).  Campaign holds
				// (lobbyMode != 0) still auto-close normally.
				const int coopCode = cs->getStateCode();
				if (connectionTCP::session.lobbyMode == 0
					&& (coopCode == 21 || coopCode == 20))
				{
					// Press the real Back button: CoopState::previous is the exact
					// handler _btnBack fires (CoopState.cpp onMouseClick &previous).
					// For codes 21/20 previous() runs setState(GoToMainMenuState(false))
					// plus the issue-#82 chokepoint guard, so the harness leaves exactly
					// as a player clicking Back would. Still race-free: 20/21 exist only
					// on onConnect==-2, when nothing is streaming. previous(nullptr) is
					// null-Action-safe (it never dereferences its Action* argument).
					cs->previous(nullptr);
					resp["handled"] = "CoopState->previous";
					resp["ok"] = true;
				}
				else
				{
					resp["wait"] = true;
					resp["error"] = "coop wait dialog (auto-closes; not dismissable)";
				}
			}
			else if (dynamic_cast<VoteMenu*>(top))
			{
				// A vote is a decision, not a dismissable popup. Popping it would
				// strand the active vote, and the NEXT generic pop would take the
				// battlescape itself. Drivers answer via vote_cast or wait for the
				// host's vote_result.
				resp["wait"] = true;
				resp["error"] = "VoteMenu (answer via vote_cast; not dismissable)";
			}
			else if (dynamic_cast<BattlescapeState*>(top))
			{
				// The battle map itself is never a popup. Popping it raw shreds the
				// state stack while SavedBattleGame stays live underneath (the
				// pre-#87 CI client crashes came exactly from this).
				resp["handled"] = "none";
				resp["ok"] = true;
			}
			else if (testServerRestreamOwned(top))
			{
				// a world (re)stream's LoadGameState adopts the world and pops itself after ~10 frames;
				// a raw pop loses it. Report a self-closing wait (CoopState 68 is refused by the CoopState branch above).
				resp["wait"] = true;
				resp["refused"] = "restream";
				resp["error"] = "restream-owned state (a world load in flight; closes itself; not dismissable)";
			}
			else if (_game->getStates().size() <= 1)
			{
				// The last screen is never popped: with no screen left the engine
				// crashes on its next frame. Answer an error and leave it on top.
				resp["refused"] = "last";
				resp["error"] = "the last screen (never popped)";
			}
			else
			{
				// Unknown geoscape popup: generically close it so "skip all
				// dialogs" stays robust as new popups appear. Reported as
				// "generic" + the typeid so new dialog types can be reviewed and
				// given explicit handling if the raw pop is ever wrong.
				_game->popState();
				resp["handled"] = "generic";
				resp["ok"] = true;
			}
		}
		else if (cmd == "get_coop")
		{
			resp["coopStatic"] = coop->getCoopStatic();
			resp["coopCampaign"] = coop->getCoopCampaign();
			resp["host"] = connectionTCP::getHost();
			resp["serverOwner"] = connectionTCP::getServerOwner();
			resp["onConnect"] = coop->isConnected();
			// which transport carries the session (UDP peer up; rendezvous flow owned).
			resp["udpActive"] = isConnectionUDPActive();
			resp["rendezvousActive"] = isRendezvousConnectionActive();
			resp["sessionLocked"] = connectionTCP::session.sessionLocked;
			resp["lobbyClosed"] = connectionTCP::session.lobbyClosed;
			resp["lobbyFileStatus"] = connectionTCP::LobbyFileStatus;
			resp["lobbyMode"] = connectionTCP::session.lobbyMode;
			resp["customBattleResumePending"] = connectionTCP::session.customBattleResumePending;
			resp["resumeAck"] = connectionTCP::session.resumeAck;
			resp["coopSession"] = coop->isCoopSession();
			resp["hasSave"] = _game->getSavedGame() != nullptr;
			resp["inBattle"] = _game->getSavedGame() && _game->getSavedGame()->getSavedBattle();
			// issue #136: local hotseat mode (single machine, no network).
			resp["hotseat"] = connectionTCP::_isHotseatActive;
			resp["hotseatReactionFire"] = connectionTCP::_isHotseatReactionFireEnabled;
			resp["hostName"] = coop->getHostName();
			// {seat}: the host tells that player's name
			resp["clientName"] = connectionTCP::getServerOwner() && req.isMember("seat")
				? CoopPlayers::name(req["seat"].asInt()) : coop->getCurrentClientName();
			resp["insideCoopBase"] = coop->playerInsideCoopBase;
			// this machine's SHARED seat - the value Soldier::getOwnerPlayerId() is
			// compared against, so a test can pick a soldier this player owns.
			resp["localSeat"] = connectionTCP::localSeat();
			resp["saveID"] = Json::Value::Int64(connectionTCP::saveID);
			// Replica role, single-world rules and the finale.
			resp["saveOwnerId"] = connectionTCP::coop_save_owner_player_id;
			resp["campaignReplica"] = coop->isCampaignReplica();
			resp["separateWorld"] = _game->getSavedGame() != nullptr
				&& _game->getSavedGame()->isSeparateCoopCampaign();
			resp["factionFinale"] = coop->factionFinaleStateForTest();
			resp["rxBufferBytes"] = (Json::UInt64)CoopStreams::receivedBytes(); // coop: TEST INTROSPECTION, a pure read
			// Post-battle / mission-lifecycle introspection.
			resp["coopMissionEnd"] = coop->coopMissionEnd;
			resp["readyCoopBattle"] = coop->ready_coop_battle;
			resp["isLoadProgress"] = coop->_isLoadProgress;
			resp["shared"] = coop->isSharedCampaign();
			resp["gamemode"] = connectionTCP::getCoopGamemode();
			{
				CoopState* top = findState<CoopState>(_game);
				resp["coopDialog"] = top ? top->getStateCode() : -1;
			}
			// the chat overlay on any screen (battle_state reports it inside a battle only)
			resp["chatActive"] = coop->getChatMenu() != nullptr && coop->getChatMenu()->isActive();
			resp["keyChat"] = (int)Options::keyChat;
			resp["ok"] = true;
		}
		else if (cmd == "load_save")
		{
			std::string file = req.get("file", "").asString();
			SavedGame* s = new SavedGame();
			s->load(file, _game->getMod(), _game->getLanguage());
			coop->resetGiftSessionState();
			_game->setSavedGame(s);
			coopHotseatAdopt(s);
			_game->setState(new GeoscapeState);
			resp["ok"] = true;
		}
		else if (cmd == "host_tcp")
		{
			std::string server = req.get("server", "TestServer").asString();
			std::string port = req.get("port", "3000").asString();
			std::string player = req.get("player", "HostPlayer").asString();

			// campaign when a real campaign save is loaded (same check as HostMenu)
			bool campaign = req.isMember("campaign")
				? req["campaign"].asBool()
				: (_game->getSavedGame() && !_game->getSavedGame()->getCountries()->empty());

			// Legacy-save migration: an empty host slot is unclaimed - the
			// re-hosting player claims it (mirrors HostMenu::hostTCPGame)
			if (campaign
				&& !_game->getSavedGame()->getCoopPlayers().empty()
				&& _game->getSavedGame()->getCoopPlayers()[0].empty())
			{
				std::vector<std::string> players = _game->getSavedGame()->getCoopPlayers();
				players[0] = player;
				_game->getSavedGame()->setCoopPlayers(players);
				Log(LOG_INFO) << "[coop-migrate] locked legacy roster host slot to '" << player << "'";
			}

			// Solo campaigns can never be hosted as co-op
			if (campaign && !_game->getSavedGame()->isCoopSave())
			{
				resp["error"] = "solo campaign cannot be hosted (D1)";
			}
			// The host identity is locked to the save
			else if (campaign
				&& !_game->getSavedGame()->getCoopPlayers().empty()
				&& _game->getSavedGame()->getCoopPlayers()[0] != player)
			{
				resp["error"] = "campaign can only be hosted by " + _game->getSavedGame()->getCoopPlayers()[0] + " (D4)";
			}
			else
			{
				// same lobby-mode derivation as HostMenu::hostTCPGame
				if (campaign)
				{
					connectionTCP::session.lobbyMode = _game->getSavedGame()->getCoopPlayers().empty() ? 1 : 2;
				}
				// optional room password (default: open server, like an empty UI box)
				connectionTCP::password = req.get("password", "").asString();
				connectionTCP::isPasswordRequired = !connectionTCP::password.empty();
				// Preserve the gamemode from a loaded save (resume lobbies
				// need the original PvP/PvE mode).  Only default to PVE
				// when starting a fresh campaign.
				if (campaign && _game->getSavedGame() && _game->getSavedGame()->isCoopSave() && connectionTCP::_coopGamemode != 0)
				{
					// keep the gamemode from the loaded save. 0 = none yet: a new campaign is PVE, as from the host window
				}
				else
				{
					connectionTCP::_coopGamemode = 1; // PVE
				}
				// Ephemeral coop host port (port "0"): bind an OS-assigned TCP
				// port and report it back so the peer's join_tcp dials the right
				// one. A concrete port still works (manual debugging).
				if (port == "0")
				{
					int p = probeEphemeralPort(SOCK_STREAM);
					if (p > 0) port = std::to_string(p);
				}
				coop->setCoopSession(false);
				coop->setPlayerTurn(3);
				coop->setHostName(player);
				coop->setCoopCampaign(campaign);
				coop->hostTCPServer(server, port);
				coop->setServerOwner(true);
				if (campaign)
				{
					// replace an open HostMenu with the lobby (the UI path
					// does this via hostTCPGame)
					if (topState<HostMenu>(_game))
					{
						_game->popState();
					}
					_game->pushState(new LobbyMenu());
				}
				resp["campaign"] = campaign;
				resp["port"] = port;
				resp["ok"] = true;
			}
		}
		else if (cmd == "host_udp")
		{
			// UDP twin of host_tcp: bring up the REAL direct-LAN UDP transport on
			// 127.0.0.1 (no rendezvous). Lets a test opt into the UDP path via the
			// harness transport selector. Session derives from a shared password.
			std::string port = req.get("port", "3000").asString();
			std::string player = req.get("player", "HostPlayer").asString();
			std::string password = req.get("password", "lan").asString();
			bool campaign = req.isMember("campaign")
				? req["campaign"].asBool()
				: (_game->getSavedGame() && !_game->getSavedGame()->getCountries()->empty());
			if (campaign)
			{
				connectionTCP::session.lobbyMode = _game->getSavedGame()->getCoopPlayers().empty() ? 1 : 2;
			}
			connectionTCP::password = password;
			connectionTCP::isPasswordRequired = !password.empty();
			// a saved PvP campaign keeps its mode and its sides, as in HostMenu::hostTCPGame
			const SavedGame *udpWorld = campaign && connectionTCP::session.lobbyMode == 2 ? _game->getSavedGame() : nullptr;
			if (udpWorld && CoopSide::isPvpMode(udpWorld->getWorldGamemode()))
				CoopSide::setSession(udpWorld->getWorldGamemode(), udpWorld->getWorldSides());
			else
				connectionTCP::_coopGamemode = 1; // PVE
			// Ephemeral coop host port (port "0"): bind an OS-assigned UDP port
			// and report it so the peer's join_udp dials the right one.
			if (port == "0")
			{
				int p = probeEphemeralPort(SOCK_DGRAM);
				if (p > 0) port = std::to_string(p);
			}
			coop->setCoopSession(false);
			coop->setPlayerTurn(3);
			coop->setHostName(player);
			coop->setCoopCampaign(campaign);
			coop->hostDirectLanUDP(port, player, password);
			coop->setServerOwner(true);
			// "lobby": also for a custom battle. The server list under its host window opens the lobby itself.
			if (campaign || req.get("lobby", false).asBool())
			{
				if (topState<HostMenu>(_game))
				{
					_game->popState();
				}
				if (campaign)
					_game->pushState(new LobbyMenu());
			}
			resp["campaign"] = campaign;
			resp["port"] = port;
			resp["ok"] = true;
		}
		else if (cmd == "host_menu_host")
		{
			// drive the real host window: pick a connection type
			// (0 TCP, 1 UDP private, 2 UDP public, 3 hotseat) and START HOST
			HostMenu* hm = topState<HostMenu>(_game);
			if (!hm)
			{
				resp["error"] = "no HostMenu on top";
			}
			else
			{
				// the host window reads the local player name from the coop
				// state, not from a field of its own
				if (req.isMember("player"))
				{
					coop->setHostName(req["player"].asString());
				}
				// server/port/password are optional: omitted means "leave the
				// window's own defaults alone" (old callers behave unchanged).
				int visibility = req.get("visibility", 0).asInt();
				std::string hmPort = req.get("port", "").asString();
				// Ephemeral coop host port (port "0"): bind an OS-assigned port of
				// the right kind (0=TCP, 1/2=UDP; 3 hotseat has no socket) and
				// report it so the peer's join dials the right one.
				if (hmPort == "0" && visibility != 3)
				{
					int p = probeEphemeralPort(visibility == 0 ? SOCK_STREAM : SOCK_DGRAM);
					if (p > 0) hmPort = std::to_string(p);
				}
				if (hmPort == "0" && visibility != 3)
				{
					resp["error"] = "the system gave no free port to host on";
				}
				else
				{
					hm->testHostWithFields(visibility,
										   req.get("server", "").asString(),
										   hmPort,
										   req.get("password", "").asString());
					if (!hmPort.empty())
					{
						resp["port"] = hmPort;
					}
					resp["ok"] = true;
				}
			}
		}
		else if (cmd == "host_menu_state")
		{
			HostMenu* hm = findState<HostMenu>(_game);
			resp["open"] = (hm != nullptr);
			resp["controlsVisible"] = hm ? hm->hostControlsVisible() : false;
			// the connection-type combo: every option it offers and the picked one
			Json::Value hmOptions(Json::arrayValue);
			if (hm)
			{
				for (const auto& o : hm->harnessVisibilityOptions())
					hmOptions.append(o);
				resp["visibilitySelected"] = (Json::UInt)hm->harnessVisibilitySelected();
			}
			resp["visibilityOptions"] = hmOptions;
			resp["ok"] = true;
		}
		else if (cmd == "host_menu_visibility")
		{
			// pick a connection-type option by its label through the combo's own
			// change handler (the dropdown pick a player makes)
			HostMenu* hm = topState<HostMenu>(_game);
			const std::string label = req.get("label", "").asString();
			if (!hm)
			{
				resp["error"] = "no HostMenu on top";
			}
			else if (!hm->harnessSelectVisibility(label))
			{
				resp["error"] = "the HOST window offers no option '" + label + "'";
			}
			else
			{
				resp["selected"] = (Json::UInt)hm->harnessVisibilitySelected();
				resp["ok"] = true;
			}
		}
		else if (cmd == "host_menu_cancel")
		{
			HostMenu* hm = topState<HostMenu>(_game);
			if (!hm)
			{
				resp["error"] = "no HostMenu on top";
			}
			else
			{
				hm->btnCancelClick(nullptr);
				resp["ok"] = true;
			}
		}
		// --- NEW BATTLE (skirmish) co-op entry points -------------------------
		// The skirmish lobby (session.lobbyMode 0) is reachable ONLY from
		// Main Menu > NEW BATTLE > COOP; the New Game dropdown always yields a
		// campaign lobby. These drive that real UI path.
		else if (cmd == "open_new_battle")
		{
			_game->pushState(new NewBattleState);
			resp["ok"] = true;
		}
		else if (cmd == "newbattle_equip")
		{
			// host EQUIP CRAFT entry: in a coop custom battle this first opens
			// the confirm-equip-craft CoopState (answer with coop_dialog_yes).
			NewBattleState* nb = findState<NewBattleState>(_game);
			if (!nb)
			{
				resp["error"] = "no NewBattleState in state stack";
			}
			else
			{
				nb->btnEquipClick(nullptr);
				resp["ok"] = true;
			}
		}
		else if (cmd == "newbattle_coop")
		{
			// "top": only as a player can press it, with no other window over the screen
			NewBattleState* nb = req.get("top", false).asBool() ? topState<NewBattleState>(_game) : findState<NewBattleState>(_game);
			if (!nb)
			{
				resp["error"] = "no NewBattleState in state stack";
			}
			else
			{
				nb->btnCoopClick(nullptr);
				resp["ok"] = true;
			}
		}
		else if (cmd == "lobby_disconnect")
		{
			LobbyMenu* lobby = topState<LobbyMenu>(_game);
			if (!lobby)
			{
				resp["error"] = "no LobbyMenu on top";
			}
			else
			{
				lobby->btnDisconnectClick(nullptr);
				resp["ok"] = true;
			}
		}
		else if (cmd == "disconnect_to_menu")
		{
			// Return this instance to the main menu the way the in-game "abandon
			// to main menu" path does: drop the transport and reset the session.
			// MainMenuState::init() also calls resetSession(), so this exercises
			// the real teardown that must return the process to a pristine coop
			// identity (saveID 0, blob maps empty) for a second campaign.
			coop->disconnectTCP(true);
			coop->setServerOwner(false);
			connectionTCP::session.resetSession();
			_game->setState(new GoToMainMenuState(false));
			resp["ok"] = true;
		}
		else if (cmd == "coop_dialog_info")
		{
			// introspect the topmost CoopState dialog anywhere on the stack:
			// its code, title text, back-button text + visibility. Used by the
			// harness to assert dialog wording/scaling and to catch a lingering
			// "Connecting..." (code 15) buried under the lobby.
			CoopState* cs = findState<CoopState>(_game);
			// the host's wait for the players ended without a click; {taken: true} ends the report of it,
			// {keepWaiting: true} puts that end off until {keepWaiting: false}
			resp["wentOnByItself"] = CoopState::wentOnByItself;
			if (req.get("taken", false).asBool())
				CoopState::wentOnByItself = false;
			if (req.isMember("keepWaiting"))
				CoopState::harnessKeepsWaiting = req["keepWaiting"].asBool();
			resp["keepWaiting"] = CoopState::harnessKeepsWaiting;
			resp["everybodyBack"] = cs && cs->getStateCode() == COOP_DLG_WAIT_PLAYERS && cs->waitSatisfied();
			if (!cs)
			{
				resp["present"] = false;
			}
			else
			{
				resp["present"] = true;
				resp["code"] = cs->getStateCode();
				resp["title"] = cs->getTitleText();
				resp["backText"] = cs->getBackText();
				resp["backVisible"] = cs->isBackVisible();
				resp["windowHeight"] = cs->getWindowHeight();
				// issues #79/#81: the host's escape hatch out of a campaign wait
				resp["saveQuitText"] = cs->getSaveQuitText();
				resp["saveQuitVisible"] = cs->isSaveQuitVisible();
				resp["abandonText"] = cs->getAbandonText();
				resp["abandonVisible"] = cs->isAbandonVisible();
			}
			resp["ok"] = true;
		}
		else if (cmd == "coop_dialog_count")
		{
			// How many CoopState dialogs with the given code sit ANYWHERE in
			// the stack. Issue #79 asserts a ZERO here for the freeze dialog
			// after a post-defeat drop, which the top-only coop_dialog_info
			// cannot express (the freeze dialog lands OVER the statistics
			// screen, so "not on top" is not the same as "not there").
			int want = req.get("code", -1).asInt();
			int count = 0;
			for (State* st : _game->getStates())
			{
				CoopState* cs = dynamic_cast<CoopState*>(st);
				if (cs && (want < 0 || cs->getStateCode() == want))
				{
					count++;
				}
			}
			resp["count"] = count;
			resp["ok"] = true;
		}
		else if (cmd == "coop_dialog_save_quit")
		{
			// issue #81: click SAVE & QUIT on the top CoopState wait dialog.
			CoopState* cs = topState<CoopState>(_game);
			if (!cs)
			{
				resp["error"] = "no CoopState on top";
			}
			else if (!cs->isSaveQuitVisible())
			{
				resp["error"] = "SAVE & QUIT not offered on this dialog";
			}
			else
			{
				cs->btnSaveQuitClick(nullptr);
				resp["ok"] = true;
			}
		}
		else if (cmd == "coop_dialog_abandon")
		{
			// issue #81: click ABANDON GAME on the top CoopState wait dialog.
			CoopState* cs = topState<CoopState>(_game);
			if (!cs)
			{
				resp["error"] = "no CoopState on top";
			}
			else if (!cs->isAbandonVisible())
			{
				resp["error"] = "ABANDON GAME not offered on this dialog";
			}
			else
			{
				cs->btnAbandonClick(nullptr);
				resp["ok"] = true;
			}
		}
		else if (cmd == "list_save_confirm")
		{
			// Drive the real save-slot list: type a name into the NEW SAVE row
			// and press SAVE GAME. Used by the "save and quit" flow tests, which
			// must go through ListSaveState -> SaveGameState exactly as a player
			// does (save_game_ui only exposes the auto/quick types).
			ListSaveState* ls = topState<ListSaveState>(_game);
			if (!ls)
			{
				resp["error"] = "no ListSaveState on top";
			}
			else
			{
				ls->harnessSaveAs(req.get("name", "harness").asString());
				resp["ok"] = true;
			}
		}
		else if (cmd == "coop_push_connecting")
		{
			// Mirror the real join UI (ServerList/DirectConnect), which pushes a
			// "Connecting..." wait dialog (CoopState 15) before kicking off the
			// async connect. join_tcp bypasses that UI, so tests that need the
			// connecting-dialog scenario (e.g. the lingering-window bug) push it
			// explicitly right before join_tcp.
			_game->pushState(new CoopState(15));
			resp["ok"] = true;
		}
		else if (cmd == "password_join")
		{
			// fill the PasswordCheckMenu password box and click JOIN, like a
			// player answering the host's password challenge
			PasswordCheckMenu* pw = topState<PasswordCheckMenu>(_game);
			if (!pw)
			{
				resp["error"] = "no PasswordCheckMenu on top";
			}
			else
			{
				pw->submitPassword(req.get("password", "").asString());
				resp["ok"] = true;
			}
		}
		else if (cmd == "coop_dialog_yes")
		{
			// click the YES button of the top CoopState dialog (e.g. the
			// Custom Battle confirm-equip-craft gate)
			CoopState* cs = topState<CoopState>(_game);
			if (!cs)
			{
				resp["error"] = "no CoopState on top";
			}
			else
			{
				cs->btnYesClick(nullptr);
				resp["ok"] = true;
			}
		}
		else if (cmd == "coop_dialog_back")
		{
			// click the back/RESUME/OK button of the top CoopState dialog
			CoopState* cs = topState<CoopState>(_game);
			if (!cs)
			{
				resp["error"] = "no CoopState on top";
			}
			else if (!cs->isBackVisible()
				&& (testServerRestreamOwned(cs) || cs->getStateCode() == COOP_DLG_CLIENT_HOLD))
			{
				// a no-button client hold - 68 (a world (re)stream's resume hold) or 65 (the base-placement hold)
				// - closes itself when the host releases it; previous() would disconnect (68) or pop it (65), which no player can
				// do. 68's OK after the issue #91 give-up is visible and stays pressable.
				resp["error"] = "coop_dialog_back: a no-button hold (it closes itself when the host releases it)";
				resp["refused"] = "hold";
				resp["wait"] = true;
				resp["code"] = cs->getStateCode();
			}
			else if ((cs->getStateCode() == COOP_DLG_BATTLE_DOWNLOAD || cs->getStateCode() == COOP_DLG_CAMPAIGN_RETURN)
				&& !req.get("force", false).asBool())
			{
				// a loading dialog - the battle arriving (73) or the campaign debriefing's OK waiting for the host's world
				// (74) - closes itself once the load is over. Its only button is Disconnect, which a player presses to give
				// up, never to move on: a caller draining dialogs waits for it. {force: true} presses it on purpose.
				resp["error"] = "coop_dialog_back: a loading dialog (it closes itself once the load is over)";
				resp["refused"] = "loading";
				resp["wait"] = true;
				resp["code"] = cs->getStateCode();
				Log(LOG_INFO) << "[coop-test] coop_dialog_back: refused loading code " << cs->getStateCode();
			}
			else if (!cs->isBackVisible())
			{
				// any other co-op dialog whose back button is not shown (the host's BEGIN 60 / RESUME 62
				// before waitSatisfied() shows it, CoopState.cpp :1199-1213) - no player can press it; the caller waits for it.
				resp["error"] = "coop_dialog_back: the button is not shown (wait until coop_dialog_info.backVisible)";
				resp["refused"] = "hidden";
				resp["wait"] = true;
				resp["code"] = cs->getStateCode();
				Log(LOG_INFO) << "[coop-test] coop_dialog_back: refused hidden code " << cs->getStateCode();
			}
			else
			{
				resp["code"] = cs->getStateCode(); // read before previous() may pop the dialog
				resp["backVisible"] = cs->isBackVisible();
				Log(LOG_INFO) << "[coop-test] coop_dialog_back: code " << cs->getStateCode()
					<< " backVisible " << (cs->isBackVisible() ? 1 : 0);
				cs->previous(nullptr);
				resp["ok"] = true;
			}
		}
		else if (cmd == "join_tcp")
		{
			std::string ipaddr = req.get("ip", "127.0.0.1").asString();
			std::string port = req.get("port", "3000").asString();
			std::string player = req.get("player", "ClientPlayer").asString();

			coop->setCoopSession(false);
			coop->setPlayerTurn(3);
			coop->setHostName(player);
			bool campaign = req.isMember("campaign")
				? req["campaign"].asBool()
				: (_game->getSavedGame() && !_game->getSavedGame()->getCountries()->empty());
			coop->setCoopCampaign(campaign);
			coop->connectTCPServer(ipaddr, port);
			resp["ok"] = true;
		}
		else if (cmd == "join_udp")
		{
			// UDP twin of join_tcp: dial the host directly over UDP (127.0.0.1).
			// remote "port" = host UDP port; "localport" = this client's UDP port
			// (must differ from the host's on the same loopback host).
			std::string ipaddr = req.get("ip", "127.0.0.1").asString();
			std::string port = req.get("port", "3000").asString();
			std::string localport = req.get("localport", "3001").asString();
			// an ephemeral local port ("0", as the harness passes it) binds an OS-assigned UDP port, as host_udp
			// does for its port; the transport's own fallback for 0 is a fixed 3001, which two concurrent harness lanes share
			if (localport == "0")
			{
				int p = probeEphemeralPort(SOCK_DGRAM);
				if (p > 0) localport = std::to_string(p);
			}
			std::string player = req.get("player", "ClientPlayer").asString();
			std::string password = req.get("password", "lan").asString();
			connectionTCP::password = password;
			connectionTCP::isPasswordRequired = !password.empty();
			coop->setCoopSession(false);
			coop->setPlayerTurn(3);
			coop->setHostName(player);
			bool campaign = req.isMember("campaign")
				? req["campaign"].asBool()
				: (_game->getSavedGame() && !_game->getSavedGame()->getCountries()->empty());
			coop->setCoopCampaign(campaign);
			coop->joinDirectLanUDP(ipaddr, port, localport, player, password);
			resp["ok"] = true;
		}
		else if (cmd == "join_rendezvous")
		{
			// join a listed rendezvous room by id exactly as
			// ServerList::lstServerPress's listed-room branch does: join_tcp's own setup,
			// the seven connection flags, the CoopState(15) connecting popup, async join.
			std::string room = req.get("room", "").asString();
			std::string player = req.get("player", "ClientPlayer").asString();
			std::string password = req.get("password", "").asString();
			coop->setCoopSession(false);
			coop->setPlayerTurn(3);
			coop->setHostName(player);
			bool campaign = _game->getSavedGame() && !_game->getSavedGame()->getCountries()->empty();
			coop->setCoopCampaign(campaign);
			coop->_waitBC = false;
			coop->_waitBH = false;
			coop->_battleWindow = false;
			coop->_battleInit = false;
			coop->coopInventory = false;
			coop->coopMissionEnd = false;
			coop->inventory_battle_window = true;
			connectionTCP::forceCloseCoopStateMenu = false;
			connectionTCP::forceClosePasswordCheckMenu = false;
			_game->pushState(new CoopState(15));
			joinListedViaRendezvousAsync(room, password, player, getReportedModList(_game->getMod()->getCoopModList()), 0);
			resp["ok"] = true;
		}
		else if (cmd == "crashlog_probe")
		{
			// issue #124: write a probe crash log through the same CrashHandler::log
			// path a real crash uses, so the harness can assert the header now records
			// the active mod list. Returns the directory the log landed in.
			std::string note = req.get("note",
				"harness crashlog probe (issue #124 modlist verify)").asString();
			CrashHandler::log(note);
			resp["dir"] = CrashHandler::logDirectory();
			resp["ok"] = true;
		}
		else if (cmd == "force_crash")
		{
			// Test-only: deliberately fault so the harness can verify a crash now
			// produces a .dmp (and a .log recording the mod list). issue #124. The
			// coop VEH captures the dump in-thread before the process unwinds, so a
			// crash_*.dmp exists on disk by the time the socket drops. The response
			// below never reaches the client - the null write faults first.
			resp["ok"] = true;
			volatile int* boom = nullptr;
			*boom = 0xC0DE; // -> access violation (0xC0000005)
		}
		else if (cmd == "profile_ok")
		{
			// {top: true} presses only a Profile that is the top state, the one a player's click can reach. Without it a
			// state pushed over the Profile in the same frame (the arriving world's LoadGameState) would be the one popped.
			Profile* profile = findState<Profile>(_game);
			if (profile && req.get("top", false).asBool() && _game->getStates().back() != profile)
			{
				resp["error"] = "the Profile is not the top state";
			}
			else if (profile)
			{
				profile->buttonOK(nullptr);
				resp["ok"] = true;
			}
			else
			{
				resp["error"] = "no Profile in state stack";
			}
		}
		else if (cmd == "open_new_game")
		{
			// mode: "solo" (default), "coop"/"coop_separate" or
			// "coop_shared"/"shared" - mirrors the New Game dropdown.
			std::string mode = req.get("mode", "solo").asString();
			bool coop = (mode == "coop" || mode == "coop_separate"
				|| mode == "coop_shared" || mode == "shared");
			CoopCampaignType ct = (mode == "coop_shared" || mode == "shared")
				? CoopCampaignType::Shared : CoopCampaignType::Separate;
			_game->pushState(new NewGameState(coop, ct));
			resp["ok"] = true;
		}
		else if (cmd == "newgame_ok")
		{
			NewGameState* ng = findState<NewGameState>(_game);
			if (ng)
			{
				if (req.isMember("difficulty"))
					ng->harnessSelectDifficulty(req["difficulty"].asInt());
				ng->btnOkClick(nullptr);
				resp["ok"] = true;
			}
			else
			{
				resp["error"] = "no NewGameState in state stack";
			}
		}
		else if (cmd == "place_first_base")
		{
			double lon = req.get("lon", 0.0).asDouble();
			double lat = req.get("lat", 0.0).asDouble();
			std::string name = req.get("name", "TestBase").asString();

			BuildNewBaseState* build = findState<BuildNewBaseState>(_game);
			if (!build)
			{
				resp["error"] = "no BuildNewBaseState in state stack";
			}
			else if (!build->placeAt(lon, lat))
			{
				resp["error"] = "coordinates not on land";
			}
			else
			{
				// placeAt pushed BaseNameState (first base); confirm the name.
				// "confirm": false leaves the naming window open, so a test can type the name and press OK through the
				// event loop as a player does (the screen under it then thinks once before its init()).
				BaseNameState* nameState = findState<BaseNameState>(_game);
				if (nameState)
				{
					if (req.get("confirm", true).asBool())
						nameState->setNameAndConfirm(name);
					resp["ok"] = true;
				}
				else
				{
					resp["error"] = "BaseNameState not pushed after placement";
				}
			}
		}
		else if (cmd == "get_soldiers")
		{
			if (!_game->getSavedGame())
			{
				resp["error"] = "no save loaded";
			}
			else
			{
				Json::Value bases(Json::arrayValue);
				for (auto* base : *_game->getSavedGame()->getBases())
				{
					Json::Value b;
					b["name"] = base->getName();
					b["coopBaseFlag"] = base->_isForeignBase;
					b["coopIcon"] = base->_coopIcon;
					b["coopBaseId"] = base->_coop_base_id;
					b["ownerPlayerName"] = base->getOwnerPlayerName();
					Json::Value soldiers(Json::arrayValue);
					for (auto* s : *base->getSoldiers())
					{
						soldiers.append(soldierToJson(s));
					}
					b["soldiers"] = soldiers;
					bases.append(b);
				}
				resp["bases"] = bases;
				resp["ok"] = true;
			}
		}
		else if (cmd == "get_mirror_soldiers")
		{
			// What the mirror-base visit view would list: soldiers in THIS
			// machine's save stationed at the given coop base id (the exact
			// source used to deep-copy a downloaded peer base here).
			int coopBaseId = req.get("coopBaseId", -1).asInt();
			if (!_game->getSavedGame())
			{
				resp["error"] = "no save loaded";
			}
			else
			{
				Json::Value soldiers(Json::arrayValue);
				for (auto* base : *_game->getSavedGame()->getBases())
				{
					for (auto* s : *base->getSoldiers())
					{
						if (s->getCoopBase() == coopBaseId)
						{
							soldiers.append(soldierToJson(s));
						}
					}
				}
				resp["soldiers"] = soldiers;
				resp["ok"] = true;
			}
		}
		else if (cmd == "open_soldiers")
		{
			std::string baseName = req.get("base", "").asString();
			Base* target = nullptr;
			if (_game->getSavedGame())
			{
				for (auto* base : *_game->getSavedGame()->getBases())
				{
					if (baseName.empty() ? (base->_isForeignBase == false && base->_coopIcon == false) : base->getName() == baseName)
					{
						target = base;
						break;
					}
				}
			}
			if (target)
			{
				_game->pushState(new SoldiersState(target));
				resp["ok"] = true;
			}
			else
			{
				resp["error"] = "base not found: " + baseName;
			}
		}
		else if (cmd == "soldiers_ok")
		{
			SoldiersState* st = findState<SoldiersState>(_game);
			if (st)
			{
				st->btnOkClick(nullptr);
				resp["ok"] = true;
			}
			else
			{
				resp["error"] = "no SoldiersState in state stack";
			}
		}
		else if (cmd == "base_report")
		{
			// Read-only snapshot of a base's equipment pool + its soldiers'
			// reserved (equipment-layout) items. Proves issue #33: a visited
			// coop base must not expose items reserved by the peer's soldiers'
			// loadouts. Match: coop=true -> first visited coop base; else base
			// name if given; else the local own base.
			std::string reportBase = req.get("base", "").asString();
			bool wantCoop = req.get("coop", false).asBool();
			Base* target = nullptr;
			if (_game->getSavedGame())
			{
				for (auto* base : *_game->getSavedGame()->getBases())
				{
					bool match;
					if (wantCoop)
						match = base->_isForeignBase;
					else if (!reportBase.empty())
						match = (base->getName() == reportBase);
					else
						match = (base->_isForeignBase == false && base->_coopIcon == false);
					if (match) { target = base; break; }
				}
			}
			if (!target)
			{
				resp["error"] = "base not found";
			}
			else
			{
				resp["name"] = target->getName();
				resp["coopBaseFlag"] = target->_isForeignBase;
				resp["coopBaseId"] = target->_coop_base_id;
				resp["ownerPlayerName"] = target->getOwnerPlayerName();

				// Living-quarters accounting. A TRANSFERRED soldier keeps its owner
				// (only a GIFT changes that), so it never joins the receiver's
				// roster - but it does live at the receiving base, so it must still
				// consume that base's quarters.
				resp["usedQuarters"] = target->getUsedQuarters();
				resp["availableQuarters"] = target->getAvailableQuarters();
				resp["usedHangars"] = target->getUsedHangars();
				resp["availableHangars"] = target->getAvailableHangars();
				resp["residentSoldiers"] = static_cast<int>(target->getSoldiers()->size());
				// General-stores accounting (read-only). Personnel hires need ZERO
				// store space, so a full store must never block a scientist/engineer/
				// soldier recruit while quarters are free - a test can assert both
				// preconditions (usedStores > availableStores, quarters free) here.
				resp["usedStores"] = target->getUsedStores();
				resp["availableStores"] = target->getAvailableStores();
				resp["totalSoldiers"] = target->getTotalSoldiers();
				resp["monthlyMaintenance"] = target->getMonthlyMaintenace();
				resp["personnelMaintenance"] = target->getPersonnelMaintenance();
				resp["localPlayerMaintenance"] = SeparateEcon::localPlayerMaintenance(_game);
				resp["ownerPlayerMaintenance"] = target->getOwnerPlayerName().empty()
					? SeparateEcon::localPlayerMaintenance(_game)
					: SeparateEcon::playerMaintenance(_game, target->getOwnerPlayerName());
				resp["ownerFunds"] = target->getOwnerPlayerName().empty()
					? _game->getSavedGame()->getFunds()
					: _game->getSavedGame()->getSeparatePlayerFunds(target->getOwnerPlayerName());
				resp["coopQuarters"] = target->coop_quarters;
				resp["coopSoldiers"] = target->coop_soldiers;
				// our own soldiers stationed at a PEER base (getCoopBase() != -1)
				{
					int away = 0;
					for (auto* s : *target->getSoldiers())
						if (s->getCoopBase() != -1) away++;
					resp["guestsAway"] = away;
				}

				Json::Value storage(Json::objectValue);
				for (const auto& pair : *target->getStorageItems()->getContents())
					storage[pair.first->getType()] = pair.second;
				resp["storage"] = storage;

				// the base's crafts (id + type + what each holds), so a test can
				// address one for open_craft_equipment / craft_assign - including
				// at a VISITED peer base, which geo_state does not enumerate.
				Json::Value crafts(Json::arrayValue);
				for (auto* c : *target->getCrafts())
				{
					Json::Value cj(Json::objectValue);
					cj["id"] = c->getId();
					cj["type"] = c->getRules()->getType();
					cj["status"] = c->getStatus();
					cj["soldiers"] = c->getNumTotalSoldiers();
					Json::Value citems(Json::objectValue);
					for (const auto& pair : *c->getItems()->getContents())
						citems[pair.first->getType()] = pair.second;
					cj["items"] = citems;
					Json::Value vehicles(Json::objectValue);
					Json::Value vehicleSeats(Json::objectValue);
					Json::Value vehicleOwners(Json::objectValue);
					for (const Vehicle* vehicle : *c->getVehicles())
						if (vehicle && vehicle->getRules())
						{
							vehicles[vehicle->getRules()->getType()] =
								vehicles.get(vehicle->getRules()->getType(), 0).asInt() + 1;
							Json::Value& seats = vehicleSeats[vehicle->getRules()->getType()];
							if (!seats.isArray())
							{
								seats = Json::Value(Json::arrayValue);
								seats.append(0);
								seats.append(0);
							}
							const int vehicleSeat = std::max(0, vehicle->getCoop());
							while ((int)seats.size() <= vehicleSeat)
								seats.append(0);
							seats[vehicleSeat] = seats[vehicleSeat].asInt() + 1;
							Json::Value& owners = vehicleOwners[vehicle->getRules()->getType()];
							if (!owners.isArray()) owners = Json::Value(Json::arrayValue);
							owners.append(vehicle->getOwnerPlayerName());
						}
					cj["vehicles"] = vehicles;
					cj["vehicleSeats"] = vehicleSeats;
					cj["vehicleOwners"] = vehicleOwners;
					// the co-op item manifest. BattlescapeGenerator::placeItemByLayout
					// refuses to auto-place any base-inventory item matching an entry
					// here, so a colliding entry silently strips a soldier's weapon
					// from the equip screen.
					Json::Value cci(Json::arrayValue);
					for (const auto& ci : c->getCoopItems())
					{
						Json::Value e(Json::objectValue);
						e["id"] = ci.id;
						e["type"] = ci.type;
						e["owner"] = ci.owner;
						cci.append(e);
					}
					cj["coopItems"] = cci;
					crafts.append(cj);
				}
				resp["crafts"] = crafts;

				Json::Value reserved(Json::objectValue);
				Json::Value soldiers(Json::arrayValue);
				for (auto* s : *target->getSoldiers())
				{
					Json::Value js;
					js["name"] = s->getName();
					js["owner"] = s->getOwnerPlayerId();
					js["coopBase"] = s->getCoopBase();
					// the PERSISTED guest craft seat. CoopState/BasescapeState re-seat a
					// guest from this when a co-op base is (re)built, so a stale value
					// silently re-assigns a soldier the player just took off the craft.
					js["coopCraft"] = s->getCoopCraft();
					js["coopCraftType"] = s->getCoopCraftType();
					js["craft"] = s->getCraft() ? s->getCraft()->getId() : -1;
					js["id"] = s->getId();
					js["type"] = s->getRules()->getType();
					// a compact stats fingerprint so a hire test can assert
					// the host-generated soldier is byte-identical on the replica
					// (reconstructed from the serialized YAML, never re-rolled).
					{
						const UnitStats* st = s->getCurrentStats();
						Json::Value stats(Json::objectValue);
						stats["tu"] = st->tu;
						stats["stamina"] = st->stamina;
						stats["health"] = st->health;
						stats["bravery"] = st->bravery;
						stats["reactions"] = st->reactions;
						stats["firing"] = st->firing;
						stats["throwing"] = st->throwing;
						stats["strength"] = st->strength;
						stats["psiStrength"] = st->psiStrength;
						stats["psiSkill"] = st->psiSkill;
						stats["melee"] = st->melee;
						js["stats"] = stats;
					}
					Json::Value layout(Json::arrayValue);
					for (auto* eli : *s->getEquipmentLayout())
					{
						const RuleItem* it = eli->getItemType();
						if (it)
						{
							layout.append(it->getType());
							reserved[it->getType()] = reserved.get(it->getType(), 0).asInt() + 1;
						}
						for (int a = 0; a < RuleItem::AmmoSlotMax; ++a)
						{
							const RuleItem* am = eli->getAmmoItemForSlot(a);
							if (am)
								reserved[am->getType()] = reserved.get(am->getType(), 0).asInt() + 1;
						}
					}
					js["layout"] = layout;
					soldiers.append(js);
				}
				resp["soldiers"] = soldiers;
				resp["reserved"] = reserved;
				resp["ok"] = true;
			}
		}
		else if (cmd == "soldiers_inventory")
		{
			// Replicate the right-click "equip soldier at base" action: opens the
			// base inventory (runInventory) for the top SoldiersState's base. The
			// InventoryState ground then holds the items the player sees in the
			// bottom pane (read via inventory_ground).
			SoldiersState* st = findState<SoldiersState>(_game);
			if (!st)
			{
				resp["error"] = "no SoldiersState in state stack";
			}
			else
			{
				st->btnInventoryClick(nullptr);
				resp["opened"] = (findState<InventoryState>(_game) != nullptr);
				resp["ok"] = true;
			}
		}
		else if (cmd == "inventory_ground")
		{
			// Read-only: the items on the base-inventory ground tile = the
			// "bottom pane" the player sees. Requires an open base inventory
			// (soldiers_inventory first).
			SavedGame* invSg = _game->getSavedGame();
			SavedBattleGame* bg = invSg ? invSg->getSavedBattle() : nullptr;
			if (!bg)
			{
				resp["error"] = "no battle/inventory active";
			}
			else
			{
				Tile* ground = bg->getTile(0);
				Json::Value items(Json::objectValue);
				int total = 0;
				if (ground)
				{
					for (auto* bi : *ground->getInventory())
					{
						std::string t = bi->getRules()->getType();
						items[t] = items.get(t, 0).asInt() + 1;
						total++;
					}
				}
				// items carried by player units (on soldiers), to check
				// conservation: ground + carried should equal what storage had.
				// `soldiers` additionally breaks the carried pile down PER UNIT and
				// PER SLOT, so a test can assert that the base soldier-equip screen
				// and the craft-equip screen put the very same items in the very
				// same slots on the very same soldier (not merely the same totals).
				Json::Value carried(Json::objectValue);
				Json::Value soldierDetail(Json::arrayValue);
				int carriedTotal = 0, units = 0;
				for (auto* u : *bg->getUnits())
				{
					if (u->getFaction() != FACTION_PLAYER) continue;
					units++;
					Json::Value uj(Json::objectValue);
					Soldier* gs = u->getGeoscapeSoldier();
					uj["name"] = gs ? gs->getName() : std::string("");
					uj["id"] = u->getId();
					Json::Value slots(Json::objectValue);
					for (auto* bi : *u->getInventory())
					{
						std::string t = bi->getRules()->getType();
						carried[t] = carried.get(t, 0).asInt() + 1;
						carriedTotal++;
						std::string slotId = bi->getSlot() ? bi->getSlot()->getId() : std::string("?");
						Json::Value entry(Json::objectValue);
						entry["item"] = t;
						entry["x"] = bi->getSlotX();
						entry["y"] = bi->getSlotY();
						Json::Value ammo(Json::arrayValue);
						for (int a = 0; a < RuleItem::AmmoSlotMax; ++a)
						{
							const BattleItem* am = bi->getAmmoForSlot(a);
							if (am && am != bi) ammo.append(am->getRules()->getType());
						}
						entry["ammo"] = ammo;
						slots[slotId].append(entry);
					}
					uj["slots"] = slots;
					soldierDetail.append(uj);
				}
				// Every BattleItem instance in the inventory battle (ground +
				// carried + loaded-into-weapon ammo), to detect true duplication
				// independent of how items are distributed across soldiers.
				Json::Value all(Json::objectValue);
				int allTotal = 0;
				for (auto* bi : *bg->getItems())
				{
					std::string t = bi->getRules()->getType();
					all[t] = all.get(t, 0).asInt() + 1;
					allTotal++;
				}
				resp["items"] = items;
				resp["total"] = total;
				resp["carried"] = carried;
				resp["carriedTotal"] = carriedTotal;
				resp["units"] = units;
				resp["soldiers"] = soldierDetail;
				resp["all"] = all;
				resp["allTotal"] = allTotal;
				resp["ok"] = true;
			}
		}
		else if (cmd == "incoming_transfers")
		{
			// Read a base's pending incoming transfers (item type -> total qty and
			// soldier count), so a transfer can be checked as "en route" without
			// advancing game time.
			std::string tbase = req.get("base", "").asString();
			Base* target = nullptr;
			if (_game->getSavedGame())
			{
				for (auto* base : *_game->getSavedGame()->getBases())
				{
					if (tbase.empty() ? (base->_isForeignBase == false && base->_coopIcon == false) : base->getName() == tbase)
					{ target = base; break; }
				}
			}
			if (!target)
				resp["error"] = "base not found";
			else
			{
				Json::Value items(Json::objectValue);
				int soldiers = 0;
				Json::Value soldierOwners(Json::arrayValue); int scientists = 0, engineers = 0;
				int crafts = 0;
				// Each soldier on the way, as get_soldiers shows a stationed one.
				Json::Value soldierRows(Json::arrayValue);
				for (auto* t : *target->getTransfers())
				{
					if (t->getType() == TRANSFER_ITEM && t->getItems())
						items[t->getItems()->getType()] = items.get(t->getItems()->getType(), 0).asInt() + t->getQuantity();
					else if (t->getType() == TRANSFER_SOLDIER)
					{
						soldiers++;
						if (t->getSoldier()) soldierRows.append(soldierToJson(t->getSoldier()));
					}
					else if (t->getType() == TRANSFER_CRAFT)
						crafts++;
					if (t->getSoldier()) soldierOwners.append(t->getSoldier()->getOwnerPlayerId()); // owners in list order
					scientists += t->getScientists(); engineers += t->getEngineers();
				}
				resp["items"] = items;
				resp["soldiers"] = soldiers;
				resp["soldierOwners"] = soldierOwners; resp["scientists"] = scientists; resp["engineers"] = engineers;
				resp["soldierRows"] = soldierRows;
				resp["crafts"] = crafts;
				resp["ok"] = true;
			}
		}
		else if (cmd == "buy")
		{
			// Drive a purchase through the real PurchaseState OK path.
			// <item> = item ruleset type, <count> = quantity, <base> = target base
			// name (default: first real, non-mirror base). In a SHARED campaign this
			// emits a shared_cmd (client) or queues a local command (host); nothing
			// is applied until the shared_apply round-trip completes.
			std::string itemType = req.get("item", "").asString();
			int count = req.get("count", 1).asInt();
			std::string baseName = req.get("base", "").asString();
			Base* target = nullptr;
			if (_game->getSavedGame())
			{
				for (auto* base : *_game->getSavedGame()->getBases())
				{
					if (baseName.empty() ? (base->_isForeignBase == false && base->_coopIcon == false)
					                     : base->getName() == baseName)
					{ target = base; break; }
				}
			}
			// <kind> "item" (default) or "soldier": hires spend shared funds
			// and the host generates + serializes the soldier into shared_apply.
			std::string kind = req.get("kind", "item").asString();
			if (!target)
				resp["error"] = "base not found";
			else
			{
				PurchaseState* ps = new PurchaseState(target);
				_game->pushState(ps);
				bool ok = (kind == "soldier")
					? ps->harnessBuySoldier(itemType, count)
					: ps->harnessBuyItem(itemType, count); // calls btnOkClick -> popState
				resp["sent"] = ok;
				resp["ok"] = ok;
				if (!ok) resp["error"] = "no purchasable row for " + kind + ": " + itemType;
			}
		}
		else if (cmd == "sell")
		{
			// Drive a SELL of <count> of ITEM <item> through the real
			// SellState OK path. In SHARED this emits a "sell" shared_cmd (nothing is
			// removed until the shared_apply round-trip). <base> optional.
			std::string itemType = req.get("item", "").asString();
			int count = req.get("count", 1).asInt();
			std::string baseName = req.get("base", "").asString();
			Base* target = nullptr;
			if (_game->getSavedGame())
				for (auto* base : *_game->getSavedGame()->getBases())
					if (baseName.empty() ? (base->_isForeignBase == false && base->_coopIcon == false)
					                     : base->getName() == baseName)
					{ target = base; break; }
			if (!target)
				resp["error"] = "base not found";
			else
			{
				SellState* ss = new SellState(target, nullptr, OPT_GEOSCAPE);
				_game->pushState(ss);
				bool ok = ss->harnessSellItem(itemType, count); // btnOkClick -> popState
				resp["sent"] = ok;
				resp["ok"] = ok;
				if (!ok) resp["error"] = "no sellable row for item: " + itemType;
			}
		}
		else if (cmd == "shared_transfer")
		{
			// Drive a base->base transfer of <count> of ITEM <item> from
			// <fromBase> to <toBase> through TransferItemsState -> submitSharedTransfer
			// (the SHARED "transfer" shared_cmd). Bases matched by name.
			std::string itemType = req.get("item", "").asString();
			int count = req.get("count", 1).asInt();
			std::string fromName = req.get("fromBase", "").asString();
			std::string toName = req.get("toBase", "").asString();
			Base* from = nullptr; Base* to = nullptr;
			if (_game->getSavedGame())
				for (auto* base : *_game->getSavedGame()->getBases())
				{
					if (from == nullptr && (fromName.empty()
						? (base->_isForeignBase == false && base->_coopIcon == false)
						: base->getName() == fromName)) from = base;
					else if (!toName.empty() && base->getName() == toName) to = base;
				}
			const int transferCraftId = req.get("craft_id", -1).asInt();
			// Optional soldier_id: transfer that soldier (stationed at fromBase)
			// through the screen's own soldier row instead of an item.
			const int transferSoldierId = req.get("soldier_id", -1).asInt();
			Soldier* transferSoldier = nullptr;
			if (from && transferSoldierId >= 0)
				for (auto* s : *from->getSoldiers())
					if (s->getId() == transferSoldierId) { transferSoldier = s; break; }
			if (!from || !to)
				resp["error"] = "from/to base not found";
			else if (transferSoldierId >= 0 && !transferSoldier)
				resp["error"] = "soldier not at fromBase";
			else
			{
				TransferItemsState* st = new TransferItemsState(from, to, nullptr);
				bool ok = transferSoldier ? st->transferSoldierNow(transferSoldier)
					: transferCraftId >= 0
					? st->harnessTransferCraft(transferCraftId)
					: st->harnessTransferItem(itemType, count); // submitSharedTransfer
				delete st;
				resp["sent"] = ok;
				resp["ok"] = ok;
				if (!ok) resp["error"] = transferSoldier
					? "no transferable row for soldier id"
					: transferCraftId >= 0
					? "no transferable row for craft id"
					: "no transferable row for item: " + itemType;
			}
		}
		else if (cmd == "containment")
		{
			// Remove <count> live aliens of type <item> from a base's
			// containment via the real ManageAlienContainmentState path (SHARED ->
			// "containment" shared_cmd). <sell>=true sells, false executes.
			std::string alienType = req.get("item", "").asString();
			int count = req.get("count", 1).asInt();
			bool sell = req.get("sell", true).asBool();
			std::string baseName = req.get("base", "").asString();
			Base* target = nullptr;
			if (_game->getSavedGame())
				for (auto* base : *_game->getSavedGame()->getBases())
					if (baseName.empty() ? (base->_isForeignBase == false && base->_coopIcon == false)
					                     : base->getName() == baseName)
					{ target = base; break; }
			RuleItem* alien = _game->getMod()->getItem(alienType, false);
			if (!target)
				resp["error"] = "base not found";
			else if (!alien)
				resp["error"] = "unknown alien item: " + alienType;
			else
			{
				ManageAlienContainmentState* ms =
					new ManageAlienContainmentState(target, alien->getPrisonType(), OPT_GEOSCAPE);
				_game->pushState(ms);
				bool ok = ms->harnessRemovePrisoner(alienType, count, sell); // dealWith -> popState
				resp["sent"] = ok;
				resp["ok"] = ok;
				if (!ok) resp["error"] = "no containment row for alien: " + alienType;
			}
		}
		else if (cmd == "give_items")
		{
			// Test helper: add <count> of ITEM <item> directly to a base's
			// stores on THIS machine. Deterministic (no RNG); call on host AND
			// client identically to set up an equal shared world for a sell /
			// containment test.
			std::string itemType = req.get("item", "").asString();
			int count = req.get("count", 1).asInt();
			std::string baseName = req.get("base", "").asString();
			Base* target = nullptr;
			if (_game->getSavedGame())
				for (auto* base : *_game->getSavedGame()->getBases())
					if (baseName.empty() ? (base->_isForeignBase == false && base->_coopIcon == false)
					                     : base->getName() == baseName)
					{ target = base; break; }
			RuleItem* rule = _game->getMod()->getItem(itemType, false);
			if (!target)
				resp["error"] = "base not found";
			else if (!rule)
				resp["error"] = "unknown item: " + itemType;
			else
			{
				// <transit_hours>: on the way to the base instead of in its stores
				if (const int transit = req.get("transit_hours", 0).asInt())
				{
					Transfer* onTheWay = new Transfer(transit);
					onTheWay->setItems(rule, count);
					target->getTransfers()->push_back(onTheWay);
				}
				else
					target->getStorageItems()->addItem(rule, count);
				resp["stored"] = target->getStorageItems()->getItem(rule);
				resp["ok"] = true;
			}
		}
		else if (cmd == "add_base")
		{
			// Test helper: append a minimal empty base (name + coords only,
			// no facilities) to THIS machine's world. Call on host AND client
			// identically so both hold the same base list in the same order
			// (baseId = index resolves equally). Stands in for proper
			// shared_apply base creation - test scaffolding only; a SHARED test that
			// wants a REAL shared base must use `build_new_base` (base_new).
			//
			// <coopbaseid> is forced to a fixed default because Base's ctor
			// ROLLS A RANDOM _coop_base_id when it is 0 (Base.cpp ~:71-80). Calling
			// this on two machines therefore produced two DIFFERENT coop ids - the
			// one thing about this helper that was never deterministic, despite the
			// comment that used to claim it was. Harmless until the world-equality
			// helper started comparing coopBaseId, which it must: base_new's whole
			// point is that the host MINTS the id and it rides the payload.
			SavedGame* sg = _game->getSavedGame();
			if (!sg)
				resp["error"] = "no save";
			else
			{
				Base* b = new Base(_game->getMod());
				b->setName(req.get("name", "Base B").asString());
				b->setLongitude(req.get("lon", 1.0).asDouble());
				b->setLatitude(req.get("lat", 0.3).asDouble());
				b->_coop_base_id = req.get("coopbaseid", 424242).asInt();
				std::string owner = req.get("ownerPlayerName", "").asString();
				if (!owner.empty())
				{
					b->setOwnerPlayerName(owner);
					b->_isForeignBase = !b->isOwnedByPlayer(
						connectionTCP::seatName(connectionTCP::localSeat()));
				}
				// optional finished facilities [{type, x, y}], for a test that needs room at the base
				for (const auto& f : req["facilities"])
					if (RuleBaseFacility* facRule = _game->getMod()->getBaseFacility(f.get("type", "").asString(), false))
					{
						BaseFacility* fac = new BaseFacility(facRule, b);
						fac->setX(f.get("x", 0).asInt());
						fac->setY(f.get("y", 0).asInt());
						b->getFacilities()->push_back(fac);
					}
				sg->getBases()->push_back(b);
				resp["coopBaseId"] = b->_coop_base_id;
				resp["baseCount"] = (int)sg->getBases()->size();
				resp["ok"] = true;
			}
		}
		else if (cmd == "fac_build")
		{
			// Drive a facility build through the REAL PlaceFacilityState
			// viewClick path at grid (<x>,<y>). In SHARED this emits a fac_build
			// shared_cmd (nothing applied until shared_apply); solo/SEPARATE builds
			// locally. <facility> = ruleset type, <base> = name (default first real).
			std::string facType = req.get("facility", "").asString();
			int x = req.get("x", -1).asInt();
			int y = req.get("y", -1).asInt();
			std::string baseName = req.get("base", "").asString();
			Base* target = nullptr;
			if (_game->getSavedGame())
				for (auto* base : *_game->getSavedGame()->getBases())
					if (baseName.empty() ? (base->_isForeignBase == false && base->_coopIcon == false)
					                     : base->getName() == baseName)
					{ target = base; break; }
			RuleBaseFacility* rule = _game->getMod()->getBaseFacility(facType, false);
			if (!target)
				resp["error"] = "base not found";
			else if (!rule)
				resp["error"] = "unknown facility: " + facType;
			else
			{
				PlaceFacilityState* pf = new PlaceFacilityState(target, rule);
				_game->pushState(pf);
				// "shift": the click with Shift held, which keeps the screen open for the next one
				const SDLMod modsBefore = SDL_GetModState();
				if (req.get("shift", false).asBool()) SDL_SetModState((SDLMod)(modsBefore | KMOD_LSHIFT));
				pf->harnessBuild(x, y); // real viewClick -> SHARED fac_build + popState
				SDL_SetModState(modsBefore);
				resp["ok"] = true;
			}
		}
		else if (cmd == "fac_dismantle")
		{
			// Drive a dismantle through the REAL DismantleFacilityState OK
			// path for the facility at grid (<x>,<y>). SHARED-only harness lane: the
			// SHARED branch emits fac_dismantle + pops before ever touching the view
			// (passed null here; the SEPARATE/solo path needs a live BaseView).
			int x = req.get("x", -1).asInt();
			int y = req.get("y", -1).asInt();
			std::string baseName = req.get("base", "").asString();
			Base* target = nullptr;
			if (_game->getSavedGame())
				for (auto* base : *_game->getSavedGame()->getBases())
					if (baseName.empty() ? (base->_isForeignBase == false && base->_coopIcon == false)
					                     : base->getName() == baseName)
					{ target = base; break; }
			BaseFacility* fac = nullptr;
			if (target)
				for (auto* f : *target->getFacilities())
					if (f->getX() == x && f->getY() == y) { fac = f; break; }
			if (!target)
				resp["error"] = "base not found";
			else if (!fac)
				resp["error"] = "no facility at grid";
			else if (!_game->getCoopMod()->isSharedCampaign())
				resp["error"] = "fac_dismantle hook is SHARED-only";
			else
			{
				DismantleFacilityState* ds = new DismantleFacilityState(target, nullptr, fac);
				_game->pushState(ds);
				ds->harnessDismantle(); // real btnOkClick -> SHARED fac_dismantle + popState
				resp["ok"] = true;
			}
		}
		else if (cmd == "sack")
		{
			// Drive a sack through the REAL SackSoldierState OK path.
			// <soldierId> = the soldier's stable getId() (resolved to a roster index
			// here). In a one-world campaign this emits a sack command, which the host
			// refuses for another player's soldier; solo runs the vanilla local path.
			int soldierId = req.get("soldierId", -1).asInt();
			std::string baseName = req.get("base", "").asString();
			Base* target = nullptr;
			if (_game->getSavedGame())
				for (auto* base : *_game->getSavedGame()->getBases())
					if (baseName.empty() ? (base->_isForeignBase == false && base->_coopIcon == false)
					                     : base->getName() == baseName)
					{ target = base; break; }
			int idx = -1;
			if (target)
				for (size_t i = 0; i < target->getSoldiers()->size(); ++i)
					if (target->getSoldiers()->at(i)->getId() == soldierId) { idx = (int)i; break; }
			if (!target)
				resp["error"] = "base not found";
			else if (idx < 0)
				resp["error"] = "soldier not found";
			else
			{
				SackSoldierState* ss = new SackSoldierState(target, (size_t)idx);
				_game->pushState(ss);
				ss->harnessSack(); // real btnOkClick -> SHARED sack + popState
				resp["ok"] = true;
			}
		}
		else if (cmd == "base_rename")
		{
			// Rename a base through the REAL BasescapeState edtBaseChange
			// path (SHARED -> base_rename shared_cmd; SEPARATE -> changeBaseName).
			// The state is constructed transiently (never pushed; the handler does
			// not pop), matching the TransferItemsState harness idiom.
			std::string baseName = req.get("base", "").asString();
			std::string newName = req.get("name", "").asString();
			Base* target = nullptr;
			if (_game->getSavedGame())
				for (auto* base : *_game->getSavedGame()->getBases())
					if (baseName.empty() ? (base->_isForeignBase == false && base->_coopIcon == false)
					                     : base->getName() == baseName)
					{ target = base; break; }
			if (!target)
				resp["error"] = "base not found";
			else if (newName.empty())
				resp["error"] = "empty name";
			else
			{
				BasescapeState* bs = new BasescapeState(target, nullptr);
				bs->harnessRename(newName);
				delete bs;
				resp["ok"] = true;
			}
		}
		else if (cmd == "soldier_rename")
		{
			// Drive a soldier rename through the REAL SoldierInfoState
			// edtSoldierChange path. In SHARED this emits soldier_rename (nothing
			// authoritative until shared_apply); solo/SEPARATE renames locally.
			// <soldierId> = Soldier::getId(), <name> = new name, <base> optional.
			int id = req.get("soldierId", -1).asInt();
			std::string newName = req.get("name", "").asString();
			std::string baseName = req.get("base", "").asString();
			Base* target = nullptr;
			size_t idx = 0;
			if (_game->getSavedGame())
				for (auto* base : *_game->getSavedGame()->getBases())
				{
					// A named base may be another player's (a visitor renaming
					// their own soldier stationed there); unnamed = own bases.
					if (baseName.empty() && (base->_isForeignBase || base->_coopIcon)) continue;
					if (!baseName.empty() && base->getName() != baseName) continue;
					auto* sols = base->getSoldiers();
					for (size_t i = 0; i < sols->size(); ++i)
						if (sols->at(i)->getId() == id) { target = base; idx = i; break; }
					if (target) break;
				}
			if (!target)
				resp["error"] = "soldier not found";
			else if (newName.empty())
				resp["error"] = "empty name";
			else
			{
				SoldierInfoState* si = new SoldierInfoState(target, idx);
				si->init();               // sets _soldier + _edtSoldier from the roster
				si->harnessRename(newName); // real edtSoldierChange -> SHARED soldier_rename
				delete si;
				resp["ok"] = true;
			}
		}
		else if (executeShared11(cmd, req, resp))
		{
			// handled by the second sub-dispatcher (executeShared11), split off to
			// stay under MSVC's C1061 nested-block limit (same reason as executeShared10).
		}
		else if (cmd == "upgrade_detect")
		{
			// Classify a save file with the real SchemaDetector (Phase A). Drives the
			// load-gate decision without any UI.
			std::string file = req.get("file", "").asString();
			if (file.empty())
			{
				resp["error"] = "need file";
			}
			else
			{
				SaveUpgrade::DetectedSchema d = SaveUpgrade::SchemaDetector::detect(file);
				const char* kind = "solo";
				switch (d.kind)
				{
				case SaveUpgrade::DetectedSchema::Current:       kind = "current"; break;
				case SaveUpgrade::DetectedSchema::Solo:          kind = "solo"; break;
				case SaveUpgrade::DetectedSchema::Legacy:        kind = "legacy"; break;
				case SaveUpgrade::DetectedSchema::UnknownFuture: kind = "unknown_future"; break;
				case SaveUpgrade::DetectedSchema::Malformed:     kind = "malformed"; break;
				}
				const char* variant = "none";
				switch (d.variant)
				{
				case SaveUpgrade::SchemaVariant::None:    variant = "none"; break;
				case SaveUpgrade::SchemaVariant::Embed:   variant = "embed"; break;
				case SaveUpgrade::SchemaVariant::Sidecar: variant = "sidecar"; break;
				case SaveUpgrade::SchemaVariant::Dual:    variant = "dual"; break;
				}
				resp["kind"] = kind;
				resp["variant"] = variant;
				resp["schema"] = d.schema;
				resp["needsUpgrade"] = d.needsUpgrade();
				resp["ok"] = true;
			}
		}
		else if (cmd == "load_raw")
		{
			// Debug: invoke SavedGame::load DIRECTLY, bypassing the LoadGameState
			// schema gate, to exercise the defensive throw in load() (the safety net
			// for a legacy save that reaches load without the gate). Reports whether it
			// threw and the message. Loads into a throwaway SavedGame, not the running
			// game. Intended for a legacy fixture (which throws early, before any global
			// coop state is touched).
			std::string file = req.get("file", "").asString();
			if (file.empty())
			{
				resp["error"] = "need file";
			}
			else
			{
				SavedGame probe;
				try
				{
					probe.load(file, _game->getMod(), _game->getLanguage());
					resp["threw"] = false;
				}
				catch (const std::exception& e)
				{
					resp["threw"] = true;
					resp["message"] = std::string(e.what());
				}
				resp["ok"] = true;
			}
		}
		else if (cmd == "upgrade_run")
		{
			// Drive the real UpgradeRunner (preflight + execute) headless. Mirrors
			// SaveUpgradeUI::beginUpgrade: blocking errors refuse the run; warnings are
			// reported but do not stop execute (execute re-validates, blocks on errors).
			std::string host = req.get("host", "").asString();
			if (host.empty())
			{
				resp["error"] = "need host";
			}
			else
			{
				SaveUpgrade::UpgradeInputs in;
				in.clientSaveFileName = req.get("client", "").asString();
				in.clientName = req.get("clientName", "").asString();
				in.hostName = req.get("hostName", "").asString();
				in.skipClient = req.get("skip", false).asBool();

				SaveUpgrade::UpgradeRunner runner(host);
				SaveUpgrade::DetectedSchema d = runner.detect();
				resp["needsUpgrade"] = d.needsUpgrade();
				resp["variant"] = (int)d.variant;

				SaveUpgrade::PreflightResult pf = runner.preflight(in);
				// errors / warnings / report: the language keys; errorTexts / warningTexts / reportTexts: what the player reads
				auto messages = [&](const char* keys, const char* texts, const std::vector<SaveUpgrade::UpgradeMessage>& list)
				{
					resp[keys] = resp[texts] = Json::Value(Json::arrayValue);
					for (const auto& m : list)
					{
						resp[keys].append(m.key);
						resp[texts].append(SaveUpgradeUI::messageText(_game->getLanguage(), m));
					}
				};
				messages("errors", "errorTexts", pf.errors);
				messages("warnings", "warningTexts", pf.warnings);

				if (!pf.ok())
				{
					// Correctly refused: the command itself ran fine.
					resp["success"] = false;
					resp["ok"] = true;
				}
				else
				{
					SaveUpgrade::ExecuteResult r = runner.execute(in);
					resp["success"] = r.success;
					resp["upgradedPath"] = r.upgradedPath;
					resp["errorMessage"] = r.errorMessage;
					if (!r.success)
						messages("errors", "errorTexts", r.errors);
					messages("report", "reportTexts", r.reportLines);
					// the names and numbers of each line
					resp["reportArgs"] = Json::Value(Json::arrayValue);
					for (const auto& l : r.reportLines)
					{
						Json::Value args(Json::arrayValue);
						for (const auto& a : l.args) args.append(a);
						resp["reportArgs"].append(args);
					}
					resp["ok"] = true;
				}
			}
		}
		else if (cmd == "upgrade_selftest")
		{
			// Run the disk-less self-test (detector + 1->2 transform + post-flight).
			std::vector<std::string> selftestLog;
			bool pass = SaveUpgrade::runSelfTest(selftestLog);
			Json::Value jlog(Json::arrayValue);
			for (const auto& l : selftestLog) jlog.append(l);
			resp["log"] = jlog;
			resp["pass"] = pass;
			resp["ok"] = true;
		}
		else if (cmd == "pop_state")
		{
			// Debug-only: pop the top state (screenshot scenarios use this to reset
			// between synthetic dialog pushes). Never pops the last state.
			if (_game->getStates().size() > 1)
			{
				_game->popState();
				resp["ok"] = true;
			}
			else
			{
				resp["ok"] = false;
				resp["error"] = "refusing to pop the last state";
			}
		}
		else if (cmd == "upgrade_show")
		{
			// Debug-only (visual QA): push one Save-Upgrader UI state with realistic
			// sample data so its layout can be screenshotted without driving the whole
			// load flow. Mirrors the constructor args the real flow (SaveUpgradeUI /
			// LoadGameState gate) passes. 'origin':battlescape exercises the themed
			// variant (applyBattlescapeTheme, no live battle required).
			std::string which = req.get("state", "dialog").asString();
			std::string host = req.get("host", "dual_host.sav").asString();
			OptionsOrigin origin = (req.get("origin", "menu").asString() == "battlescape") ? OPT_BATTLESCAPE : OPT_MENU;
			Language* lang = _game->getLanguage();
			if (which == "dialog")
			{
				SaveUpgrade::DetectedSchema d = SaveUpgrade::SchemaDetector::detect(host);
				_game->pushState(new SaveUpgradeDialogState(origin, host, d));
				resp["ok"] = true;
			}
			else if (which == "client")
			{
				// clientName/hostName prefill the TextEdits: they draw nothing while
				// empty, so a screenshot of this state needs them populated.
				SaveUpgradeClientState* st = new SaveUpgradeClientState(origin, host);
				std::string clientName = req.get("clientName", "").asString();
				std::string hostName = req.get("hostName", "").asString();
				if (!clientName.empty() || !hostName.empty())
				{
					st->prefillNames(clientName, hostName);
				}
				_game->pushState(st);
				resp["ok"] = true;
			}
			else if (which == "info")
			{
				// A representative blocking-refusal INFO dialog (multi-line wrapped body).
				std::vector<std::string> lines;
				lines.push_back("This is a mid-battle save. Finish the mission and save from the Geoscape using the old version first, then upgrade.");
				_game->pushState(new SaveUpgradeMessageState(origin, lang->getString("STR_SAVE_UPGRADE_BLOCKED"), lines));
				resp["ok"] = true;
			}
			else if (which == "confirm")
			{
				// A plausible non-blocking warnings CONFIRM (time-divergence + mod-list).
				SaveUpgrade::UpgradeInputs in;
				in.clientSaveFileName = "dual_client.sav";
				in.clientName = "ClientPlayer";
				in.hostName = "HostPlayer";
				in.skipClient = false;
				std::vector<std::string> warns;
				warns.push_back("The host and client saves are more than 24 in-game hours apart; the client world may resurrect rolled-back state.");
				warns.push_back("The mod lists differ between the host and client saves.");
				_game->pushState(new SaveUpgradeMessageState(origin, host, in, lang->getString("STR_SAVE_UPGRADE_WARN_INTRO"), warns));
				resp["ok"] = true;
			}
			else if (which == "summary")
			{
				// Run the REAL runner on the staged dual pair so the report + backup name
				// shown are exactly what a live upgrade produces.
				SaveUpgrade::UpgradeInputs in;
				in.clientSaveFileName = req.get("client", "dual_client.sav").asString();
				in.clientName = req.get("clientName", "ClientPlayer").asString();
				in.hostName = req.get("hostName", "HostPlayer").asString();
				in.skipClient = req.get("skip", false).asBool();
				SaveUpgrade::UpgradeRunner runner(host);
				SaveUpgrade::ExecuteResult r = runner.execute(in);
				if (!r.success)
				{
					resp["ok"] = false;
					resp["error"] = "execute failed: " + r.errorMessage;
				}
				else
				{
					_game->pushState(new SaveUpgradeSummaryState(origin, host, in, r));
					resp["ok"] = true;
				}
			}
			else
			{
				resp["ok"] = false;
				resp["error"] = "unknown upgrade_show state: " + which;
			}
		}
		else
		{
			resp["error"] = "unknown cmd: " + cmd;
		}
	}

	// Correlate control requests with their responses. Heavy total conversions
	// can stall the game thread long enough for an old response to arrive after
	// the Python harness has moved on; echoing the id lets it discard that stale
	// response instead of treating it as the result of the next command.
	if (req.isMember("_requestId"))
	{
		resp["_requestId"] = req["_requestId"];
	}

	Json::FastWriter w;
	std::string out = w.write(resp);
	if (!out.empty() && out.back() == '\n')
	{
		out.pop_back();
	}
	return out;
}

}
