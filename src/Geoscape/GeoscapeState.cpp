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
#include "GeoscapeState.h"
#include <set>
#include <sstream>
#include <iomanip>
#include <algorithm>
#include <climits>
#include <functional>
#include <typeinfo>
#include "../Engine/RNG.h"
#include "../Engine/Game.h"
#include "../Engine/Action.h"
#include "../Mod/Mod.h"
#include "../Engine/LocalizedText.h"
#include "../Engine/Screen.h"
#include "../Engine/Sound.h"
#include "../Engine/Surface.h"
#include "../Engine/Options.h"
#include "../Engine/Collections.h"
#include "../Engine/Unicode.h"
#include "Globe.h"
#include "../Interface/ComboBox.h"
#include "../Interface/Text.h"
#include "../Engine/Palette.h"
#include "../Interface/TextButton.h"
#include "../Engine/Timer.h"
#include "../Savegame/GameTime.h"
#include "../Savegame/SavedGame.h"
#include "../Savegame/Base.h"
#include "../Savegame/BaseFacility.h"
#include "../Mod/RuleBaseFacility.h"
#include "../Savegame/Craft.h"
#include "../Mod/RuleCraft.h"
#include "../Savegame/Ufo.h"
#include "../Mod/RuleUfo.h"
#include "../Mod/RuleArcScript.h"
#include "../Mod/RuleEventScript.h"
#include "../Mod/RuleEvent.h"
#include "../Mod/RuleMissionScript.h"
#include "../Savegame/Waypoint.h"
#include "../Savegame/Transfer.h"
#include "../Savegame/Soldier.h"
#include "../Savegame/Vehicle.h"
#include "../Mod/RuleSoldier.h"
#include "../Savegame/SoldierDiary.h"
#include "../Menu/PauseState.h"
#include "SelectMusicTrackState.h"
#include "UfoTrackerState.h"
#include "InterceptState.h"
#include "../Basescape/BasescapeState.h"
#include "../Basescape/SellState.h"
#include "../Basescape/ManageAlienContainmentState.h"
#include "../Basescape/TechTreeViewerState.h"
#include "../Basescape/GlobalManufactureState.h"
#include "../Basescape/GlobalResearchState.h"
#include "../Basescape/GlobalAlienContainmentState.h"
#include "../Menu/CutsceneState.h"
#include "../Menu/ErrorMessageState.h"
#include "GraphsState.h"
#include "FundingState.h"
#include "ExtendedGeoscapeLinksState.h"
#include "MonthlyReportState.h"
#include "ProductionCompleteState.h"
#include "UfoDetectedState.h"
#include "GeoscapeCraftState.h"
#include "DogfightState.h"
#include "UfoLostState.h"
#include "CraftPatrolState.h"
#include "LowFuelState.h"
#include "MultipleTargetsState.h"
#include "ConfirmLandingState.h"
#include "ItemsArrivingState.h"
#include "CraftErrorState.h"
#include "DogfightErrorState.h"
#include "DogfightExperienceState.h"
#include "../Ufopaedia/Ufopaedia.h"
#include "../Savegame/ResearchProject.h"
#include "ResearchCompleteState.h"
#include "../Mod/RuleResearch.h"
#include "../Savegame/ResearchDiary.h"
#include "ResearchRequiredState.h"
#include "NewPossibleResearchState.h"
#include "NewPossibleManufactureState.h"
#include "NewPossiblePurchaseState.h"
#include "NewPossibleCraftState.h"
#include "NewPossibleFacilityState.h"
#include "TrainingFinishedState.h"
#include "../Savegame/Production.h"
#include "../Mod/RuleManufacture.h"
#include "../Savegame/ItemContainer.h"
#include "../Savegame/MissionSite.h"
#include "../Savegame/AlienBase.h"
#include "../Mod/RuleRegion.h"
#include "MissionDetectedState.h"
#include "TargetInfoState.h" // coop: GeoscapeState::coopHeldTargets
#include "ConfirmDestinationState.h" // coop
#include "SelectDestinationState.h" // coop: GeoscapeState::coopHeldCrafts
#include "ConfirmCydoniaState.h" // coop
#include "CraftNotEnoughPilotsState.h" // coop
#include "AlienBaseState.h"
#include "../Savegame/Region.h"
#include "../Savegame/Country.h"
#include "../Mod/RuleCountry.h"
#include "../Mod/RuleAlienMission.h"
#include "../Savegame/AlienStrategy.h"
#include "../Savegame/AlienMission.h"
#include "../Savegame/GeoscapeEvent.h"
#include "GeoscapeEventState.h"
#include "../Savegame/SavedBattleGame.h"
#include "../Battlescape/BattlescapeGenerator.h"
#include "../Battlescape/BriefingState.h"
#include "../Mod/UfoTrajectory.h"
#include "../Mod/Armor.h"
#include "BaseDefenseState.h"
#include "BaseDestroyedState.h"
#include "../Menu/LoadGameState.h"
#include "../Menu/SaveGameState.h"
#include "../Menu/ListSaveState.h"
#include "../Mod/RuleGlobe.h"
#include "../Engine/Exception.h"
#include "../Mod/AlienDeployment.h"
#include "../Mod/AlienRace.h"
#include "../Mod/RuleInterface.h"
#include "../Mod/RuleSoldier.h"
#include "../Mod/RuleVideo.h"
#include "../Mod/Texture.h"
#include "../fmath.h"
#include "../fallthrough.h"

#include "../CoopMod/CoopState.h"
#include "../CoopMod/CoopHandshake.h"
#include "../CoopMod/SharedEcon.h"
#include "../CoopMod/CoopBattleSetup.h"
#include "../CoopMod/SeparateEcon.h"
#include "../CoopMod/CoopNet.h"
#include "../CoopMod/CoopSide.h"
#include "../CoopMod/CoopClockRule.h"
#include "../CoopMod/CoopPlayers.h"
#include "../CoopMod/CoopPlayerText.h"
#include "../CoopMod/CoopGeoCursorLayer.h"
#include "../CoopMod/CoopSharedStart.h"
#include "../CoopMod/CoopSiteWatchState.h"
#include "../Savegame/CraftWeapon.h"
#include "../Savegame/MissionStatistics.h"
#include "../Mod/RuleCraftWeapon.h"
#include "../CoopMod/CoopAlienView.h"

namespace OpenXcom
{

// ---- SHARED alert replication helpers ---------------------------------------
// In SHARED only the host runs the geoscape sim, so every informational popup it raises is
// invisible to the frozen replicas. Each popup below is mirrored with one generic
// SharedEcon::hostAlert(); these map the dialog's rule/soldier arguments to the ids and
// names the replica-side factory (alertApply) needs to rebuild it.
static std::vector<std::string> sharedAlertNames(const std::vector<RuleResearch*>& v)
{ std::vector<std::string> o; for (auto* r : v) if (r) o.push_back(r->getName()); return o; }
static std::vector<std::string> sharedAlertNames(const std::vector<RuleManufacture*>& v)
{ std::vector<std::string> o; for (auto* r : v) if (r) o.push_back(r->getName()); return o; }
static std::vector<std::string> sharedAlertNames(const std::vector<RuleItem*>& v)
{ std::vector<std::string> o; for (auto* r : v) if (r) o.push_back(r->getType()); return o; }
static std::vector<std::string> sharedAlertNames(const std::vector<RuleCraft*>& v)
{ std::vector<std::string> o; for (auto* r : v) if (r) o.push_back(r->getType()); return o; }
static std::vector<std::string> sharedAlertNames(const std::vector<RuleBaseFacility*>& v)
{ std::vector<std::string> o; for (auto* r : v) if (r) o.push_back(r->getType()); return o; }
static std::vector<int> sharedAlertSoldierIds(const std::vector<Soldier*>& v)
{ std::vector<int> o; for (auto* s : v) if (s) o.push_back(s->getId()); return o; }


// coop: base-defense parameters captured when an attacking UFO arms a coop base
// defense (handleBaseDefense). The coop battle start is DEFERRED across a
// host<->client handshake, during which the attacking Ufo is freed (confirmed:
// the armed UFO is deleted before startCoopMission runs). Holding a raw Ufo*
// across that gap was a use-after-free ("save crashes on month end"), so we
// snapshot exactly the fields the deferred startCoopMission needs and never
// dereference the (possibly freed) UFO later.
namespace
{
// coop: an unchanged geoscape snapshot goes again after this long, so a partner that missed one (it was loading the
// world) catches up. A dogfight frame repeats sooner: a replica drops the frames that arrive before the fight's window list.
const Uint32 COOP_POSITIONS_KEEPALIVE_MS = 1000;
const Uint32 COOP_DOGFIGHT_KEEPALIVE_MS = 100;

struct CoopBaseDefense
{
	bool pending = false;   // a coop base defense is armed, not yet consumed
	bool coop = false;      // ufo->getCoop() at arm time
	double lon = 0.0;
	double lat = 0.0;
	int damagePercentage = 0;
	std::string missionCustomDeploy;
	std::string alienRace;
};
CoopBaseDefense g_coopBaseDefense;

// coop (test-harness counter): how many times this process ran month zero (the first month's start in init()); read
// by TestServer "month_zero_runs".
int g_coopMonthZeroRuns = 0;
}

int GeoscapeState::harnessMonthZeroRuns()
{
	return g_coopMonthZeroRuns;
}

/**
 * Initializes all the elements in the Geoscape screen.
 * @param game Pointer to the core game.
 */
GeoscapeState::GeoscapeState() : _pause(false), _zoomInEffectDone(false), _zoomOutEffectDone(false), _minimizedDogfights(0), _slowdownCounter(0)
{
	int screenWidth = Options::baseXGeoscape;
	int screenHeight = Options::baseYGeoscape;

	// Create objects
	Surface *hd = _game->getMod()->getSurface("ALTGEOBORD.SCR");
	_bg = new Surface(hd->getWidth(), hd->getHeight(), 0, 0);
	_sideLine = new Surface(64, screenHeight, screenWidth - 64, 0);
	_sidebar = new Surface(64, 200, screenWidth - 64, screenHeight / 2 - 100);

	_globe = new Globe(_game, (screenWidth-64)/2, screenHeight/2, screenWidth-64, screenHeight, 0, 0);
	_bg->setX((_globe->getWidth() - _bg->getWidth()) / 2);
	_bg->setY((_globe->getHeight() - _bg->getHeight()) / 2);

	_btnIntercept = new TextButton(63, 11, screenWidth-63, screenHeight/2-100);
	_btnBases = new TextButton(63, 11, screenWidth-63, screenHeight/2-88);
	_btnGraphs = new TextButton(63, 11, screenWidth-63, screenHeight/2-76);
	_btnUfopaedia = new TextButton(63, 11, screenWidth-63, screenHeight/2-64);
	_btnOptions = new TextButton(63, 11, screenWidth-63, screenHeight/2-52);
	_btnFunding = new TextButton(63, 11, screenWidth-63, screenHeight/2-40);

	_btn5Secs = new TextButton(31, 13, screenWidth-63, screenHeight/2+12);
	_btn1Min = new TextButton(31, 13, screenWidth-31, screenHeight/2+12);
	_btn5Mins = new TextButton(31, 13, screenWidth-63, screenHeight/2+26);
	_btn30Mins = new TextButton(31, 13, screenWidth-31, screenHeight/2+26);
	_btn1Hour = new TextButton(31, 13, screenWidth-63, screenHeight/2+40);
	_btn1Day = new TextButton(31, 13, screenWidth-31, screenHeight/2+40);

	_btnRotateLeft = new InteractiveSurface(12, 10, screenWidth-61, screenHeight/2+76);
	_btnRotateRight = new InteractiveSurface(12, 10, screenWidth-37, screenHeight/2+76);
	_btnRotateUp = new InteractiveSurface(13, 12, screenWidth-49, screenHeight/2+62);
	_btnRotateDown = new InteractiveSurface(13, 12, screenWidth-49, screenHeight/2+87);
	_btnZoomIn = new InteractiveSurface(23, 23, screenWidth-25, screenHeight/2+56);
	_btnZoomOut = new InteractiveSurface(13, 17, screenWidth-20, screenHeight/2+82);

	int height = (screenHeight - Screen::ORIGINAL_HEIGHT) / 2 + 10;
	_sideTop = new TextButton(63, height, screenWidth-63, _sidebar->getY() - height - 1);
	_sideBottom = new TextButton(63, height, screenWidth-63, _sidebar->getY() + _sidebar->getHeight() + 1);

	_txtHour = new Text(20, 16, screenWidth-61, screenHeight/2-26);
	_txtHourSep = new Text(4, 16, screenWidth-41, screenHeight/2-26);
	_txtMin = new Text(20, 16, screenWidth-37, screenHeight/2-26);
	_txtMinSep = new Text(4, 16, screenWidth-17, screenHeight/2-26);
	_txtSec = new Text(11, 8, screenWidth-13, screenHeight/2-20);
	_txtWeekday = new Text(59, 8, screenWidth-61, screenHeight/2-13);
	_txtDay = new Text(29, 8, screenWidth-61, screenHeight/2-6);
	_txtMonth = new Text(29, 8, screenWidth-32, screenHeight/2-6);
	_txtYear = new Text(59, 8, screenWidth-61, screenHeight/2+1);
	_txtFunds = new Text(59, 8, screenWidth-61, screenHeight/2-27);

	int slackingIndicatorOffset = _game->getMod()->getInterface("geoscape")->getElement("slackingIndicator")->custom;
	_txtSlacking = new Text(59, 17, screenWidth - 61, screenHeight / 2 - 100 + slackingIndicatorOffset);
	int trainingIndicatorOffset = _game->getMod()->getInterface("geoscape")->getElement("trainingIndicator")->custom;
	_txtTraining = new Text(59, 17, screenWidth - 61, screenHeight / 2 + 100 + trainingIndicatorOffset);

	_timeSpeed = _btn5Secs;
	_gameTimer = new Timer(Options::geoClockSpeed);

	_zoomInEffectTimer = new Timer(Options::dogfightSpeed);
	_zoomOutEffectTimer = new Timer(Options::dogfightSpeed);
	_dogfightStartTimer = new Timer(Options::dogfightSpeed);
	_dogfightTimer = new Timer(Options::dogfightSpeed);

	_txtDebug = new Text(254, 32, 0, 0);
	_cbxRegion = new ComboBox(this, 150, 16, 0, 36);
	_cbxZone = new ComboBox(this, 48, 16, 154, 36);
	_cbxArea = new ComboBox(this, 48, 16, 206, 36);
	_cbxCountry = new ComboBox(this, 150, 16, 0, 36);

	// Set palette
	setInterface("geoscape");

	add(_bg);
	add(_sideLine);
	add(_sidebar);
	add(_globe);

	add(_btnIntercept, "button", "geoscape");
	add(_btnBases, "button", "geoscape");
	add(_btnGraphs, "button", "geoscape");
	add(_btnUfopaedia, "button", "geoscape");
	add(_btnOptions, "button", "geoscape");
	add(_btnFunding, "button", "geoscape");

	add(_btn5Secs, "button", "geoscape");
	add(_btn1Min, "button", "geoscape");
	add(_btn5Mins, "button", "geoscape");
	add(_btn30Mins, "button", "geoscape");
	add(_btn1Hour, "button", "geoscape");
	add(_btn1Day, "button", "geoscape");

	add(_btnRotateLeft);
	add(_btnRotateRight);
	add(_btnRotateUp);
	add(_btnRotateDown);
	add(_btnZoomIn);
	add(_btnZoomOut);

	add(_sideTop, "button", "geoscape");
	add(_sideBottom, "button", "geoscape");

	add(_txtFunds, "text", "geoscape");
	add(_txtHour, "text", "geoscape");
	add(_txtHourSep, "text", "geoscape");
	add(_txtMin, "text", "geoscape");
	add(_txtMinSep, "text", "geoscape");
	add(_txtSec, "text", "geoscape");
	add(_txtWeekday, "text", "geoscape");
	add(_txtDay, "text", "geoscape");
	add(_txtMonth, "text", "geoscape");
	add(_txtYear, "text", "geoscape");
	add(_txtSlacking, "slackingIndicator", "geoscape");
	add(_txtTraining, "trainingIndicator", "geoscape");

	add(_txtDebug, "text", "geoscape");
	add(_cbxRegion, "button", "geoscape");
	add(_cbxZone, "button", "geoscape");
	add(_cbxArea, "button", "geoscape");
	add(_cbxCountry, "button", "geoscape");

	// Set up objects
	Surface *geobord = _game->getMod()->getSurface("GEOBORD.SCR");
	geobord->setX(_sidebar->getX() - geobord->getWidth() + _sidebar->getWidth());
	geobord->setY(_sidebar->getY());
	_sidebar->copy(geobord);
	_game->getMod()->getSurface("ALTGEOBORD.SCR")->blitNShade(_bg, 0, 0);

	_sideLine->drawRect(0, 0, _sideLine->getWidth(), _sideLine->getHeight(), 15);

	_btnIntercept->initText(_game->getMod()->getFont("FONT_GEO_BIG"), _game->getMod()->getFont("FONT_GEO_SMALL"), _game->getLanguage());
	_btnIntercept->setText(tr("STR_INTERCEPT"));
	_btnIntercept->onMouseClick((ActionHandler)&GeoscapeState::btnInterceptClick);
	_btnIntercept->onKeyboardPress((ActionHandler)&GeoscapeState::btnInterceptClick, Options::keyGeoIntercept);
	_btnIntercept->onKeyboardPress((ActionHandler)&GeoscapeState::btnUfoTrackerClick, Options::keyGeoUfoTracker);
	_btnIntercept->onKeyboardPress((ActionHandler)&GeoscapeState::btnTechTreeViewerClick, Options::keyGeoTechTreeViewer);
	_btnIntercept->onKeyboardPress((ActionHandler)&GeoscapeState::btnSelectMusicTrackClick, Options::keySelectMusicTrack);
	_btnIntercept->onKeyboardPress((ActionHandler)&GeoscapeState::btnGlobalProductionClick, Options::keyGeoGlobalProduction);
	_btnIntercept->onKeyboardPress((ActionHandler)&GeoscapeState::btnGlobalResearchClick, Options::keyGeoGlobalResearch);
	_btnIntercept->onKeyboardPress((ActionHandler)&GeoscapeState::btnGlobalAlienContainmentClick, Options::keyGeoGlobalAlienContainment);
	_btnIntercept->onKeyboardPress((ActionHandler)&GeoscapeState::btnDogfightExperienceClick, Options::keyGeoDailyPilotExperience);
	_btnIntercept->setGeoscapeButton(true);

	_btnBases->initText(_game->getMod()->getFont("FONT_GEO_BIG"), _game->getMod()->getFont("FONT_GEO_SMALL"), _game->getLanguage());
	_btnBases->setText(tr("STR_BASES"));
	_btnBases->onMouseClick((ActionHandler)&GeoscapeState::btnBasesClick);
	_btnBases->onKeyboardPress((ActionHandler)&GeoscapeState::btnBasesClick, Options::keyGeoBases);
	_btnBases->setGeoscapeButton(true);

	_btnGraphs->initText(_game->getMod()->getFont("FONT_GEO_BIG"), _game->getMod()->getFont("FONT_GEO_SMALL"), _game->getLanguage());
	_btnGraphs->setText(tr("STR_GRAPHS"));
	_btnGraphs->onMouseClick((ActionHandler)&GeoscapeState::btnGraphsClick);
	_btnGraphs->onKeyboardPress((ActionHandler)&GeoscapeState::btnGraphsClick, Options::keyGeoGraphs);
	_btnGraphs->setGeoscapeButton(true);

	_btnUfopaedia->initText(_game->getMod()->getFont("FONT_GEO_BIG"), _game->getMod()->getFont("FONT_GEO_SMALL"), _game->getLanguage());
	_btnUfopaedia->setText(tr("STR_UFOPAEDIA_UC"));
	_btnUfopaedia->onMouseClick((ActionHandler)&GeoscapeState::btnUfopaediaClick);
	_btnUfopaedia->onKeyboardPress((ActionHandler)&GeoscapeState::btnUfopaediaClick, Options::keyGeoUfopedia);
	_btnUfopaedia->setGeoscapeButton(true);

	_btnOptions->initText(_game->getMod()->getFont("FONT_GEO_BIG"), _game->getMod()->getFont("FONT_GEO_SMALL"), _game->getLanguage());
	_btnOptions->setText(tr("STR_OPTIONS_UC"));
	_btnOptions->onMouseClick((ActionHandler)&GeoscapeState::btnOptionsClick);
	_btnOptions->onKeyboardPress((ActionHandler)&GeoscapeState::btnOptionsClick, Options::keyGeoOptions);
	_btnOptions->setGeoscapeButton(true);

	_btnFunding->initText(_game->getMod()->getFont("FONT_GEO_BIG"), _game->getMod()->getFont("FONT_GEO_SMALL"), _game->getLanguage());
	_btnFunding->setText(Options::oxceLinks ? tr("STR_EXTENDED_UC") : tr("STR_FUNDING_UC"));
	_btnFunding->onMouseClick((ActionHandler)&GeoscapeState::btnFundingClick);
	_btnFunding->onKeyboardPress((ActionHandler)&GeoscapeState::btnFundingClick, Options::keyGeoFunding);
	_btnFunding->setGeoscapeButton(true);

	_btn5Secs->initText(_game->getMod()->getFont("FONT_GEO_BIG"), _game->getMod()->getFont("FONT_GEO_SMALL"), _game->getLanguage());
	_btn5Secs->setBig();
	_btn5Secs->setText(tr("STR_5_SECONDS"));
	_btn5Secs->setGroup(&_timeSpeed);
	_btn5Secs->onKeyboardPress((ActionHandler)&GeoscapeState::btnTimerClick, Options::keyGeoSpeed1);
	_btn5Secs->setGeoscapeButton(true);

	_btn1Min->initText(_game->getMod()->getFont("FONT_GEO_BIG"), _game->getMod()->getFont("FONT_GEO_SMALL"), _game->getLanguage());
	_btn1Min->setBig();
	_btn1Min->setText(tr("STR_1_MINUTE"));
	_btn1Min->setGroup(&_timeSpeed);
	_btn1Min->onKeyboardPress((ActionHandler)&GeoscapeState::btnTimerClick, Options::keyGeoSpeed2);
	_btn1Min->setGeoscapeButton(true);

	_btn5Mins->initText(_game->getMod()->getFont("FONT_GEO_BIG"), _game->getMod()->getFont("FONT_GEO_SMALL"), _game->getLanguage());
	_btn5Mins->setBig();
	_btn5Mins->setText(tr("STR_5_MINUTES"));
	_btn5Mins->setGroup(&_timeSpeed);
	_btn5Mins->onKeyboardPress((ActionHandler)&GeoscapeState::btnTimerClick, Options::keyGeoSpeed3);
	_btn5Mins->setGeoscapeButton(true);

	_btn30Mins->initText(_game->getMod()->getFont("FONT_GEO_BIG"), _game->getMod()->getFont("FONT_GEO_SMALL"), _game->getLanguage());
	_btn30Mins->setBig();
	_btn30Mins->setText(tr("STR_30_MINUTES"));
	_btn30Mins->setGroup(&_timeSpeed);
	_btn30Mins->onKeyboardPress((ActionHandler)&GeoscapeState::btnTimerClick, Options::keyGeoSpeed4);
	_btn30Mins->setGeoscapeButton(true);

	_btn1Hour->initText(_game->getMod()->getFont("FONT_GEO_BIG"), _game->getMod()->getFont("FONT_GEO_SMALL"), _game->getLanguage());
	_btn1Hour->setBig();
	_btn1Hour->setText(tr("STR_1_HOUR"));
	_btn1Hour->setGroup(&_timeSpeed);
	_btn1Hour->onKeyboardPress((ActionHandler)&GeoscapeState::btnTimerClick, Options::keyGeoSpeed5);
	_btn1Hour->setGeoscapeButton(true);

	_btn1Day->initText(_game->getMod()->getFont("FONT_GEO_BIG"), _game->getMod()->getFont("FONT_GEO_SMALL"), _game->getLanguage());
	_btn1Day->setBig();
	_btn1Day->setText(tr("STR_1_DAY"));
	_btn1Day->setGroup(&_timeSpeed);
	_btn1Day->onKeyboardPress((ActionHandler)&GeoscapeState::btnTimerClick, Options::keyGeoSpeed6);
	_btn1Day->setGeoscapeButton(true);

	// coop: ally-location markers. A '+' is drawn, right-justified, in the top-right
	// corner of a button for every OTHER player currently "there":
	//  - their selected speed button while they are on the geoscape, or
	//  - the toolbar button (Intercept/Bases/Graphs/Ufopaedia/Options/Funding)
	//    they have navigated into. Two allies on the same button -> "++", each in its own colour.
	// Colour/contrast are (re)applied every think() in updatePeerSpeedIndicators():
	// the ally's player colour for an active ally, yellow for a busy one. Added last
	// so they draw on top of the buttons.
	TextButton* peerButtons[12] = { _btn5Secs, _btn1Min, _btn5Mins, _btn30Mins, _btn1Hour, _btn1Day,
		_btnIntercept, _btnBases, _btnGraphs, _btnUfopaedia, _btnOptions, _btnFunding };
	for (int button = 0; button < 12; ++button)
	{
		for (int i = 0; i < COOP_MAX_SEATS - 1; ++i)
		{
			CoopPlayerText* m = _peerMarker[button][i] =
				new CoopPlayerText(peerButtons[button]->getWidth() - 2, 9, peerButtons[button]->getX(), peerButtons[button]->getY());
			add(m, "text", "geoscape");
			m->setSmall();
			m->setAlign(ALIGN_RIGHT);
			// Initial look; updatePeerSpeedIndicators() overrides colour/contrast each think.
			m->setColor(Palette::blockOffset(15) + 5);
			m->setHighContrast(true);
			m->setText("+");
			m->setWidth(m->getWidth() - i * m->getTextWidth()); // each further mark stands left of the one before
			m->setText("");
		}
	}

	_sideBottom->setGeoscapeButton(true);
	_sideTop->setGeoscapeButton(true);

	_btnRotateLeft->onMousePress((ActionHandler)&GeoscapeState::btnRotateLeftPress);
	_btnRotateLeft->onMouseRelease((ActionHandler)&GeoscapeState::btnRotateLeftRelease);
	_btnRotateLeft->onKeyboardPress((ActionHandler)&GeoscapeState::btnRotateLeftPress, Options::keyGeoLeft);
	_btnRotateLeft->onKeyboardRelease((ActionHandler)&GeoscapeState::btnRotateLeftRelease, Options::keyGeoLeft);

	_btnRotateRight->onMousePress((ActionHandler)&GeoscapeState::btnRotateRightPress);
	_btnRotateRight->onMouseRelease((ActionHandler)&GeoscapeState::btnRotateRightRelease);
	_btnRotateRight->onKeyboardPress((ActionHandler)&GeoscapeState::btnRotateRightPress, Options::keyGeoRight);
	_btnRotateRight->onKeyboardRelease((ActionHandler)&GeoscapeState::btnRotateRightRelease, Options::keyGeoRight);

	_btnRotateUp->onMousePress((ActionHandler)&GeoscapeState::btnRotateUpPress);
	_btnRotateUp->onMouseRelease((ActionHandler)&GeoscapeState::btnRotateUpRelease);
	_btnRotateUp->onKeyboardPress((ActionHandler)&GeoscapeState::btnRotateUpPress, Options::keyGeoUp);
	_btnRotateUp->onKeyboardRelease((ActionHandler)&GeoscapeState::btnRotateUpRelease, Options::keyGeoUp);

	_btnRotateDown->onMousePress((ActionHandler)&GeoscapeState::btnRotateDownPress);
	_btnRotateDown->onMouseRelease((ActionHandler)&GeoscapeState::btnRotateDownRelease);
	_btnRotateDown->onKeyboardPress((ActionHandler)&GeoscapeState::btnRotateDownPress, Options::keyGeoDown);
	_btnRotateDown->onKeyboardRelease((ActionHandler)&GeoscapeState::btnRotateDownRelease, Options::keyGeoDown);

	_btnZoomIn->onMouseClick((ActionHandler)&GeoscapeState::btnZoomInLeftClick, SDL_BUTTON_LEFT);
	_btnZoomIn->onMouseClick((ActionHandler)&GeoscapeState::btnZoomInRightClick, SDL_BUTTON_RIGHT);
	_btnZoomIn->onKeyboardPress((ActionHandler)&GeoscapeState::btnZoomInLeftClick, Options::keyGeoZoomIn);

	_btnZoomOut->onMouseClick((ActionHandler)&GeoscapeState::btnZoomOutLeftClick, SDL_BUTTON_LEFT);
	_btnZoomOut->onMouseClick((ActionHandler)&GeoscapeState::btnZoomOutRightClick, SDL_BUTTON_RIGHT);
	_btnZoomOut->onKeyboardPress((ActionHandler)&GeoscapeState::btnZoomOutLeftClick, Options::keyGeoZoomOut);

	_txtFunds->setAlign(ALIGN_CENTER);
	_txtFunds->setVisible(Options::showFundsOnGeoscape);

	_txtHour->setBig();
	_txtHour->setAlign(ALIGN_RIGHT);

	_txtHourSep->setBig();
	_txtHourSep->setText(":");

	_txtMin->setBig();

	_txtMinSep->setBig();
	_txtMinSep->setText(":");

	_txtWeekday->setAlign(ALIGN_CENTER);

	_txtDay->setAlign(ALIGN_CENTER);

	_txtMonth->setAlign(ALIGN_CENTER);

	_txtYear->setAlign(ALIGN_CENTER);

	_txtSlacking->setAlign(ALIGN_RIGHT);
	_txtTraining->setAlign(ALIGN_RIGHT);

	if (Options::showFundsOnGeoscape)
	{
		_txtHour->setY(_txtHour->getY()+6);
		_txtHour->setSmall();
		_txtHourSep->setY(_txtHourSep->getY()+6);
		_txtHourSep->setSmall();
		_txtMin->setY(_txtMin->getY()+6);
		_txtMin->setSmall();
		_txtMinSep->setX(_txtMinSep->getX()-10);
		_txtMinSep->setY(_txtMinSep->getY()+6);
		_txtMinSep->setSmall();
		_txtSec->setX(_txtSec->getX()-10);
	}

	_gameTimer->onTimer((StateHandler)&GeoscapeState::timeAdvance);
	_gameTimer->start();

	_zoomInEffectTimer->onTimer((StateHandler)&GeoscapeState::zoomInEffect);
	_zoomOutEffectTimer->onTimer((StateHandler)&GeoscapeState::zoomOutEffect);
	_dogfightStartTimer->onTimer((StateHandler)&GeoscapeState::startDogfight);
	_dogfightTimer->onTimer((StateHandler)&GeoscapeState::handleDogfights);

	// debug helpers
	{
		std::vector<std::string> regionList;
		regionList.push_back("All regions");
		for (auto* r : *_game->getSavedGame()->getRegions())
		{
			regionList.push_back(r->getRules()->getType());
		}
		_cbxRegion->setOptions(regionList, false);
		_cbxRegion->setVisible(false);
		_cbxRegion->onChange((ActionHandler)&GeoscapeState::cbxRegionChange);

		std::vector<std::string> zoneList;
		zoneList.push_back("All zones");
		for (int z = 0; z < 20; ++z)
		{
			zoneList.push_back(std::to_string(z));
		}
		_cbxZone->setOptions(zoneList, false);
		_cbxZone->setVisible(false);
		_cbxZone->onChange((ActionHandler)&GeoscapeState::cbxZoneChange);

		std::vector<std::string> areaList;
		areaList.push_back("All areas");
		for (int z = 0; z < 100; ++z)
		{
			areaList.push_back(std::to_string(z));
		}
		_cbxArea->setOptions(areaList, false);
		_cbxArea->setVisible(false);
		_cbxArea->onChange((ActionHandler)&GeoscapeState::cbxAreaChange);

		std::vector<std::string> countryList;
		countryList.push_back("All countries");
		for (auto* c : *_game->getSavedGame()->getCountries())
		{
			countryList.push_back(tr(c->getRules()->getType()));
		}
		_cbxCountry->setOptions(countryList, false);
		_cbxCountry->setVisible(false);
		_cbxCountry->onChange((ActionHandler)&GeoscapeState::cbxCountryChange);
	}

	// coop: the partners' geoscape cursors over the whole screen, added last so they draw over the globe and the side
	// panel; the base-site and destination picks show it under them, and pop-ups cover it
	_partnerCursors = new CoopGeoCursorLayer(_game, this, _globe, _sidebar, screenWidth, screenHeight);
	add(_partnerCursors);

	// coop: a new globe holds no dogfight. After OK in Options the crafts are the old globe's, and one that was in a
	// dogfight there still says so, which kept every new dogfight away from it. The second player has to hear that the
	// old globe's dogfights are over.
	for (auto* xbase : *_game->getSavedGame()->getBases())
	{
		for (auto* xcraft : *xbase->getCrafts())
		{
			if (xcraft->isInDogfight())
			{
				xcraft->setInDogfight(false);
				xcraft->setInterceptionOrder(0);
				_dfSetUnsent = true;
			}
		}
	}

	timeDisplay();
}

/**
 * Deletes timers.
 */
GeoscapeState::~GeoscapeState()
{
	delete _gameTimer;
	delete _zoomInEffectTimer;
	delete _zoomOutEffectTimer;
	delete _dogfightStartTimer;
	delete _dogfightTimer;

	for (auto* dfs : _dogfights)
	{
		delete dfs;
	}
	_dogfights.clear();
	for (auto* dfs : _dogfightsToBeStarted)
	{
		delete dfs;
	}
	_dogfightsToBeStarted.clear();
}

void GeoscapeState::startCoopMission()
{
	// coop: consume the base-defense snapshot captured at arm time. NEVER
	// dereference the attacking UFO here - it has been freed during the deferred
	// host<->client handshake (see CoopBaseDefense above).
	if (g_coopBaseDefense.pending && g_coopBaseDefense.coop == false
		&& _game->getSavedGame() && _game->getSavedGame()->getSelectedBase())
	{
		g_coopBaseDefense.pending = false; // one-shot; never re-fire on a stale snapshot

		// Get the shade and texture for the globe at the location of the base, using the ufo position
		int texture, shade;
		double baseLon = g_coopBaseDefense.lon;
		double baseLat = g_coopBaseDefense.lat;
		_globe->getPolygonTextureAndShade(baseLon, baseLat, &texture, &shade);

		int ufoDamagePercentage = 0;
		if (_game->getMod()->getLessAliensDuringBaseDefense())
		{
			ufoDamagePercentage = g_coopBaseDefense.damagePercentage;
		}

		SavedBattleGame* bgame = new SavedBattleGame(_game->getMod(), _game->getLanguage());
		_game->getSavedGame()->setBattleGame(bgame);
		bgame->setMissionType("STR_BASE_DEFENSE");
		bgame->setBattleOwnerPlayerName(_game->getSavedGame()->getSelectedBase()->getOwnerPlayerName());
		BattlescapeGenerator bgen = BattlescapeGenerator(_game);
		bgen.setBase(_game->getSavedGame()->getSelectedBase());
		bgen.setAlienCustomDeploy(_game->getMod()->getDeployment(g_coopBaseDefense.missionCustomDeploy));
		bgen.setAlienRace(g_coopBaseDefense.alienRace);
		bgen.setWorldShade(shade);
		Texture* globeTexture = _game->getMod()->getGlobe()->getTexture(texture);
		bgen.setWorldTexture(globeTexture, globeTexture);
		bgen.setUfoDamagePercentage(ufoDamagePercentage);
		bgen.run();
		_pause = true;

		// The deferred base-defense battle rides the SAME
		// offer/accept/stream/ready handshake as the skirmish and mission-confirm
		// entry points. BriefingState is pushed exactly like vanilla SP immediately
		// after generation (see CoopHandshake.h's top doc comment for why this
		// push may never be deferred past this point); offerBattle() itself
		// never touches the state stack.
		// Labels + deployment BEFORE the offer builds its blob snapshot (the
		// ORDERING TRAP in CoopHandshake.h). The BASE-DEFENSE call site - base
		// defense still gets an operation-name target whenever the
		// loaded mod defines operationNames, so this is not a target-less path by
		// construction. One of FOUR identical call sites; no-op off the coop host.
		CoopHandshake::mintMissionLabels(_game, nullptr, _game->getSavedGame()->getSelectedBase());
		CoopHandshake::offerBattle(_game, connectionTCP::_coopGamemode);
		_game->pushState(new BriefingState(0, _game->getSavedGame()->getSelectedBase()));
	}



}

/**
 * coop: the partner's game was lost during the start of this host's co-op base defense, so the
 * attack waits for the partner. Puts back what the start took from the base - the stores the battle generator moved
 * into the battle (BattlescapeGenerator::deployXCOM keeps the pre-battle stores in getBaseStorageItems()) and the tanks
 * Base::setupDefenses rolled out (vanilla's reclaim, Base::cleanupDefenses) - clears the base's battle mark and
 * remembers the base; think() starts the defense again once the partner is back and RESUME is pressed. The unwind
 * (connectionTCP.cpp, coopUnwindFailedStart()) calls it before the battle is dropped.
 * @return The battle marks cleared (1: the base's; 0: no marked base).
 */
int GeoscapeState::coopRearmBaseDefense()
{
	SavedGame* save = _game->getSavedGame();
	SavedBattleGame* battle = save ? save->getSavedBattle() : nullptr;
	if (!battle)
		return 0;
	for (size_t i = 0; i < save->getBases()->size(); ++i)
	{
		Base* base = save->getBases()->at(i);
		if (!base->isInBattlescape())
			continue;
		for (const auto& pair : *battle->getBaseStorageItems()->getContents())
		{
			const int now = base->getStorageItems()->getItem(pair.first);
			if (pair.second > now)
			{
				base->getStorageItems()->addItem(pair.first, pair.second - now);
			}
		}
		base->cleanupDefenses(true);
		base->setInBattlescape(false);
		_coopRearmBase = (int)i;
		return 1;
	}
	return 0;
}

/**
 * coop: starts a co-op base defense that waited for the partner (coopRearmBaseDefense()) again,
 * the way the attack first started it: the arrival's Base::setupDefenses (when the base has a retaliation mission),
 * handleBaseDefense()'s co-op stamps, then the deferred start (startCoopMission()) on the snapshot the attack took.
 * Only on the host, with the partner back (its world acknowledged: RESUME's own condition) and no battle in flight;
 * otherwise the waiting attack is dropped.
 */
void GeoscapeState::coopStartRearmedBaseDefense()
{
	const int index = _coopRearmBase;
	_coopRearmBase = -1;
	SavedGame* save = _game->getSavedGame();
	if (!save || !connectionTCP::getServerOwner() || !connectionTCP::session.resumeAck || save->getSavedBattle()
		|| index < 0 || index >= (int)save->getBases()->size())
	{
		return;
	}
	Base* base = save->getBases()->at(index);
	if (AlienMission* am = base->getRetaliationMission())
	{
		base->setupDefenses(am);
	}
	save->setSelectedBase(index);
	_game->getCoopMod()->setGeoscapeState(this);
	_game->getCoopMod()->_isMainCampaignBaseDefense = true;
	_game->getCoopMod()->setHost(true);
	for (auto* s : *base->getSoldiers())
	{
		s->setCoop(coopSeatOfOwner(s->getOwnerPlayerId()));
		s->setCoopBase(-1);
	}
	for (auto* v : *base->getVehicles())
	{
		v->setCoop(0);
		v->setCoopBase(-1);
	}
	g_coopBaseDefense.pending = true;
	startCoopMission();
}

/**
 * Handle blitting of Geoscape and Dogfights.
 */
void GeoscapeState::blit()
{
	State::blit();
	for (auto* dfs : _dogfights)
	{
		if (dfs->isLocallyVisible())
			dfs->blit();
	}
}

/**
 * Handle key shortcuts.
 * @param action Pointer to an action.
 */
void GeoscapeState::handle(Action *action)
{
	size_t visibleOpen = 0;
	for (auto* dfs : _dogfights)
		if (dfs->isLocallyVisible())
		{
			if (!dfs->isMinimized()) ++visibleOpen;
		}
	if (visibleOpen == 0)
	{
		State::handle(action);
	}

	if (action->getDetails()->type == SDL_KEYDOWN)
	{
		if (visibleOpen > 0)
		{
			if (action->getDetails()->key.keysym.sym == SDLK_1)
			{
				Options::dogfightSpeed = 50;
				_dogfightTimer->setInterval(Options::dogfightSpeed);
			}
			else if (action->getDetails()->key.keysym.sym == SDLK_2)
			{
				Options::dogfightSpeed = 35;
				_dogfightTimer->setInterval(Options::dogfightSpeed);
			}
			else if (action->getDetails()->key.keysym.sym == SDLK_3)
			{
				Options::dogfightSpeed = 20;
				_dogfightTimer->setInterval(Options::dogfightSpeed);
			}
		}
		// "ctrl-d" - enable debug mode
		if (Options::debug && action->getDetails()->key.keysym.sym == SDLK_d && _game->isCtrlPressed())
		{
			btnDebugClick(nullptr);
		}
		if (Options::debug && _game->getSavedGame()->getDebugMode() && _game->isCtrlPressed())
		{
			// "ctrl-1"
			if (action->getDetails()->key.keysym.sym == SDLK_1)
			{
				_txtDebug->setText("I'M A BILLIONAIRE! ALMOST...");
				_game->getSavedGame()->setFunds(999999999);
			}
			// "ctrl-2"
			if (action->getDetails()->key.keysym.sym == SDLK_2)
			{
				_txtDebug->setText("ALL FACILITY CONSTRUCTION COMPLETED");
				for (auto* xbase : *_game->getSavedGame()->getBases())
				{
					for (auto* facility : *xbase->getFacilities())
					{
						facility->setBuildTime(0);
						facility->setIfHadPreviousFacility(false);
					}
				}
			}
			// "ctrl-3"
			if (action->getDetails()->key.keysym.sym == SDLK_3)
			{
				_txtDebug->setText("+50 SCIENTISTS/ENGINEERS");
				for (auto* xbase : *_game->getSavedGame()->getBases())
				{
					xbase->setScientists(xbase->getScientists() + 50);
					xbase->setEngineers(xbase->getEngineers() + 50);
				}
			}
			// "ctrl-4"
			if (action->getDetails()->key.keysym.sym == SDLK_4)
			{
				_txtDebug->setText("+2 ALL ITEMS");
				for (auto* xbase : *_game->getSavedGame()->getBases())
				{
					for (auto& itemType : _game->getMod()->getItemsList())
					{
						auto* item = _game->getMod()->getItem(itemType);
						if (item && item->isRecoverable() && !item->isAlien() && item->getSellCost() > 0)
						{
							xbase->getStorageItems()->addItem(item, 2);
						}
					}
				}
			}
			// "ctrl-5"
			if (action->getDetails()->key.keysym.sym == SDLK_5)
			{
				_txtDebug->setText("+2 ALL LIVE ALIENS");
				for (auto* xbase : *_game->getSavedGame()->getBases())
				{
					for (auto& itemType : _game->getMod()->getItemsList())
					{
						auto* item = _game->getMod()->getItem(itemType);
						if (item && item->isRecoverable() && item->isAlien() && item->getSellCost() > 0)
						{
							xbase->getStorageItems()->addItem(item, 2);
						}
					}
				}
			}
			// "ctrl-6"
			if (action->getDetails()->key.keysym.sym == SDLK_6)
			{
				_txtDebug->setText("XCOM/ALIEN ACTIVITY FOR THIS MONTH RESET");
				size_t invertedEntry = _game->getSavedGame()->getFundsList().size() - 1;
				for (auto* region : *_game->getSavedGame()->getRegions())
				{
					region->getActivityXcom().at(invertedEntry) = 0;
					region->getActivityAlien().at(invertedEntry) = 0;
				}
				for (auto* country : *_game->getSavedGame()->getCountries())
				{
					country->getActivityXcom().at(invertedEntry) = 0;
					country->getActivityAlien().at(invertedEntry) = 0;
				}
			}
			// "ctrl-7"
			if (action->getDetails()->key.keysym.sym == SDLK_7)
			{
				_txtDebug->setText("BIG BROTHER SEES ALL");
				for (auto* ufo : *_game->getSavedGame()->getUfos())
				{
					ufo->setDetected(true);
					ufo->setHyperDetected(true);
				}
				for (auto* ab : *_game->getSavedGame()->getAlienBases())
				{
					ab->setDiscovered(true);
				}
			}
			// "ctrl-a"
			if (action->getDetails()->key.keysym.sym == SDLK_a)
			{
				_txtDebug->setText("SOLDIER DIARIES DELETED");
				for (auto* xbase : *_game->getSavedGame()->getBases())
				{
					for (auto* soldier : *xbase->getSoldiers())
					{
						soldier->resetDiary();
					}
				}
			}
			// "ctrl-c"
			if (action->getDetails()->key.keysym.sym == SDLK_c)
			{
				_txtDebug->setText("SOLDIER COMMENDATIONS DELETED");
				for (auto* xbase : *_game->getSavedGame()->getBases())
				{
					for (auto* soldier : *xbase->getSoldiers())
					{
						for (auto* commendation : *soldier->getDiary()->getSoldierCommendations())
						{
							delete commendation;
						}
						soldier->getDiary()->getSoldierCommendations()->clear();
					}
				}
			}
		}
		// quick save and quick load
		if (!_game->getSavedGame()->isIronman())
		{
			if (action->getDetails()->key.keysym.sym == Options::keyQuickSave)
			{
				popup(new SaveGameState(OPT_GEOSCAPE, SAVE_QUICK, _palette));
			}
			else if (action->getDetails()->key.keysym.sym == Options::keyInstaSave)
			{
				popup(new SaveGameState(OPT_GEOSCAPE, SAVE_INSTA, _palette));
			}
			else if (action->getDetails()->key.keysym.sym == Options::keyQuickLoad)
			{
				// coop: no local load during a live session (client has no local
				// saves; host mid-session load would fork the world).
				if (_game->getCoopMod()->localLoadsAllowed())
				{
					popup(new LoadGameState(OPT_GEOSCAPE, SAVE_QUICK, _palette));
				}
			}
		}
	}
	if (!_dogfights.empty())
	{
		for (auto* dfs : _dogfights)
		{
			if (dfs->isLocallyVisible())
				dfs->handle(action);
		}
		_minimizedDogfights = minimizedDogfightsCount();
	}
}

/// coop: the player of each faction who gets the faction's starting research, which the others then copy. The owner of
/// the campaign's first base for the own faction, because the first day files its topics there, and the first seat for
/// every other faction. When the host plays the aliens, the first base is that of whoever builds first.
static std::map<std::string, std::string> coopFirstOfFaction(const SavedGame* save)
{
	std::map<std::string, std::string> first;
	const SeparateEcon::CampaignData& separate = save->getSeparateCampaign();
	std::vector<std::string> players = save->economyPlayers();
	if (!save->getBases()->empty())
	{
		const auto owner = std::find(players.begin(), players.end(), save->getBases()->front()->getOwnerPlayerName());
		if (owner != players.end())
			std::rotate(players.begin(), owner, owner + 1);
	}
	for (const std::string& player : players)
		if (separate.getPlayer(player))
			first.emplace(separate.getPlayerFaction(player), player);
	return first;
}

/**
 * Updates the timer display and resets the palette
 * since it's bound to change on other screens.
 */
void GeoscapeState::init()
{

	if (_game->getCoopMod()->getCoopStatic() == true && _game->getCoopMod()->_isLoadProgress == true)
	{

		Json::Value root;
		root["state"] = "close_load_progress";

		_game->getCoopMod()->_isLoadProgress = false;

		_game->getCoopMod()->sendTCPPacketData(root.toStyledString());

	}

	// missionStatistics
	if (_game->getSavedGame() && _game->getCoopMod()->coopMissionEnd == false && _game->getCoopMod()->getServerOwner() == true)
	{

		Json::Value& missionStatistics = _game->getCoopMod()->_missionStatisticsCoop;

		if (!missionStatistics.empty())
		{

			int id = missionStatistics["id"].asInt();
			std::string markerName = missionStatistics["markerName"].asString();
			int markerId = missionStatistics["markerId"].asInt();
			int time_second = missionStatistics["time"]["second"].asInt();
			int time_minute = missionStatistics["time"]["minute"].asInt();
			int time_hour = missionStatistics["time"]["hour"].asInt();
			int time_weekday = missionStatistics["time"]["weekday"].asInt();
			int time_day = missionStatistics["time"]["day"].asInt();
			int time_month = missionStatistics["time"]["month"].asInt();
			int time_year = missionStatistics["time"]["year"].asInt();
			std::string region = missionStatistics["region"].asString();
			std::string country = missionStatistics["country"].asString();
			std::string type = missionStatistics["type"].asString();
			std::string ufo = missionStatistics["ufo"].asString();
			bool success = missionStatistics["success"].asBool();
			std::string rating = missionStatistics["rating"].asString();
			int score = missionStatistics["score"].asInt();
			std::string alienRace = missionStatistics["alienRace"].asString();
			int daylight = missionStatistics["daylight"].asInt();
			std::map<int, int> injuryList;
			if (missionStatistics.isMember("injuryList"))
			{
				injuryList = _game->getCoopMod()->fromJson(missionStatistics["injuryList"]);
			}
			bool valiantCrux = missionStatistics["valiantCrux"].asBool();
			int lootValue = missionStatistics["lootValue"].asInt();

			MissionStatistics *createMissionStatistics = new MissionStatistics();
			createMissionStatistics->id = id;
			createMissionStatistics->markerName = markerName;
			createMissionStatistics->markerId = markerId;
			createMissionStatistics->time = GameTime(time_weekday, time_day, time_month, time_year, time_hour, time_minute, time_second);
			createMissionStatistics->region = region;
			createMissionStatistics->country = country;
			createMissionStatistics->type = type;
			createMissionStatistics->ufo = ufo;
			createMissionStatistics->success = success;
			createMissionStatistics->rating = rating;
			createMissionStatistics->score = score;
			createMissionStatistics->alienRace = alienRace;
			createMissionStatistics->daylight = daylight;
			createMissionStatistics->injuryList = injuryList;
			createMissionStatistics->valiantCrux = valiantCrux;
			createMissionStatistics->lootValue = lootValue;

			_game->getSavedGame()->getMissionStatistics()->push_back(createMissionStatistics);

			missionStatistics = Json::nullValue;

		}

	}

	// IF A CLIENT PLAYER IS INSIDE ANOTHER PLAYER'S BASE EVEN THOUGH A COOP MISSION SHOULD START (SPECIAL CASE)
	if (_game->getCoopMod()->getCoopStatic() == true && _game->getCoopMod()->getHost() == false && _game->getCoopMod()->ready_coop_battle == true)
	{

		CoopState *coopWindow = new CoopState(4);
		_game->pushState(coopWindow);

		_game->getCoopMod()->sendMissionFile();

		_game->getCoopMod()->ready_coop_battle = false;

	}

	// coop: complete queued in-battle soldier transfers before the cleanup
	// below deletes other-player soldiers (the queue still references them).
	if (_game->getCoopMod()->coopMissionEnd == true)
	{
		_game->getCoopMod()->processPendingSoldierGifts();
	}

	// HOST AFTER THE BATTLE
	// Make sure the other player's units aren't saved in single-player mode.
	if ((_game->getCoopMod()->getHost() == true || _game->getCoopMod()->getCoopStatic() == false) && _game->getCoopMod()->coopMissionEnd == true)
	{

		if (!_game->getCoopMod()->isSharedCampaign()) _game->getCoopMod()->coopRemoveGuestMemorialCopies(); // coop
		_game->getCoopMod()->coopMissionEnd = false;

		// SHARED single-world post-battle merge (the sledgehammer). Both
		// machines ran the lockstep battle + debriefing on the shared world, so the
		// HOST now holds the authoritative post-battle world (funds, recovered items,
		// casualties gone from the roster, wounds set). Restream it whole so the
		// replica is byte-identical and the frozen-replica relationship resumes -
		// same bootstrap channel as campaign start (streamSharedWorldToClient -> resume-blob
		// streamer -> MAP_RESULT_LOAD_PROGRESS -> LoadGameState).
		if ((_game->getCoopMod()->isSharedCampaign() || _game->getCoopMod()->isSeparateCampaign()) && _game->getCoopMod()->getServerOwner() == true
			&& !_game->getCoopMod()->coopTakePostBattleWorldSent()) // coop: skipped once the post-battle world went out at the debriefing
		{
			// The client's automatic resume-hold (pushed by LoadGameState whenever a
			// streamed world is adopted) is released by the resume_ack handler: after
			// a battle there is no BEGIN click to do it, and no wait dialog on this
			// host's stack for it to belong to (issue #91).
			_game->getCoopMod()->streamSharedWorldToClient();
		}

		// COOP FIX
		if (_game->getCoopMod()->getServerOwner() == false)
		{
			_game->getCoopMod()->setHost(false);
		}

	}

	// SHARED client post-battle. It keeps its lockstep post-battle world and waits for the host's authoritative
	// world restream (dispatched from the host block above) to reload it whole.
	if (_game->getCoopMod()->getHost() == false && _game->getCoopMod()->coopMissionEnd == true && (_game->getCoopMod()->isSharedCampaign() || _game->getCoopMod()->isSeparateCampaign()))
	{
		_game->getCoopMod()->coopMissionEnd = false;
		_game->getCoopMod()->_coopEnd = 1;
	}

	if (_game->getCoopMod()->getCoopStatic() == true)
	{

		// Delete all co-op UFOs and missions

		_game->getCoopMod()->allow_cutscene = true;

		_game->getCoopMod()->inventory_battle_window = true;

		_game->getCoopMod()->gamePaused = 0;

		_game->getCoopMod()->_battleWindow = false;
		_game->getCoopMod()->_battleInit = false;

		_game->getCoopMod()->_clientPanicHandle = false;

		_game->getCoopMod()->_isActiveAISync = false;

		_game->getCoopMod()->_isActivePlayerSync = false;

		_game->getCoopMod()->_onClickClose = false;

		_game->getCoopMod()->coopInventory = false;

		_game->getCoopMod()->setPlayerTurn(0);

	}

	State::init();
	SharedEcon::flushEventWindows(_game, this); // event windows that arrived while this machine was off the geoscape
	timeDisplay();
	updateSlackingIndicator();

	_globe->onMouseClick((ActionHandler)&GeoscapeState::globeClick);
	_globe->onMouseOver(0);
	_globe->rotateStop();
	_globe->setFocus(true);
	_globe->draw();

	// Pop up save screen if it's a new ironman game
	// coop: only a machine that may save is asked (a co-op client never
	// saves), and the init that raises the SHARED start hold below queues none: the hold's own close inits again and queues it, so a
	// SHARED host is asked twice, as solo and every other co-op host.
	const bool coopSharedStartHoldInit = _game->getSavedGame()->getMonthsPassed() == -1 && !_game->getSavedGame()->getBases()->empty()
		&& !_game->getSavedGame()->getBases()->front()->getName().empty() && _game->getCoopMod()->isSharedCampaign()
		&& _game->getCoopMod()->getServerOwner() && CoopSharedStart::firstMonthInSession(_game);
	if (_game->getSavedGame()->isIronman() && _game->getSavedGame()->getName().empty()
		&& _game->getCoopMod()->localSavesAllowed() && !coopSharedStartHoldInit)
	{
		popup(new ListSaveState(OPT_GEOSCAPE));
	}

	// Set music if it's not already playing
	if (_dogfights.empty() && !_dogfightStartTimer->isRunning())
	{
		if (_game->getSavedGame()->getMonthsPassed() == -1)
		{
			_game->getMod()->playMusic("GMGEO", 1);
		}
		else
		{
			_game->getMod()->playMusic("GMGEO");
		}
	}
	else
	{
		_game->getMod()->playMusic("GMINTER");
	}
	_globe->setNewBaseHover(false);

		// run once
	if (_game->getSavedGame()->getMonthsPassed() == -1 &&
		// as long as there's a base
		!_game->getSavedGame()->getBases()->empty() &&
		// and it has a name (THIS prevents it from running prior to the base being placed.)
		!_game->getSavedGame()->getBases()->front()->getName().empty() &&
		// coop: the second player of a Shared campaign holds the host's world from before its first month (it joined
		// again while the host builds the base): only the host's finished world brings the first month
		!CoopSharedStart::watchSitePick(_game) &&
		// coop: a PvP replica takes month zero from the host's stream; it never runs it itself
		!(CoopSide::pvpOneWorld(_game->getSavedGame()) && _game->getCoopMod()->isCampaignReplica()))
	{
		++g_coopMonthZeroRuns;
		_game->getSavedGame()->addMonth();
		_game->getSavedGame()->increaseDaysPassed();
		determineAlienMissions();
		SavedGame* save = _game->getSavedGame();
		Base* initialBase = save->getBases()->front();
		int initialMaintenance = save->getBaseMaintenance();
		if (_game->getCoopMod()->isSeparateEconomy())
		{
			// Each Separate player starts with an equal player-count share of their
			// own vanilla opening balance: (full starting funds - that player's
			// month-zero non-personnel base charge) / player count. Every later base
			// owned by that player shares the same player wallet.
			const std::vector<std::string> players = save->economyPlayers();
			const int64_t playerCount = static_cast<int64_t>(players.size());
			for (const std::string& playerName : players)
			{
				Base* playerBase = nullptr;
				for (Base* base : *save->getBases())
					if (base && base->isOwnedByPlayer(playerName))
					{
						playerBase = base;
						break;
					}
				if (!playerBase) continue;
				save->setSeparateFundsContext(playerName);
				const int64_t ownInitialCosts = playerBase->getMonthlyMaintenace()
					- playerBase->getPersonnelMaintenance();
				save->setFunds((save->getFunds() - ownInitialCosts) / playerCount);
			}
			save->clearSeparateFundsContext();
		}
		else
		{
			save->setFunds(save->getFunds()
				- (initialMaintenance - initialBase->getPersonnelMaintenance()));
		}

		// Private Separate research must still start identically for players who
		// selected the same faction. Month-zero arc scripts have only now settled
		// the real starting profile of the first base's owner: the host, or the first
		// X-COM player to build when the host plays the aliens. Copy that baseline
		// once, before the authoritative world is streamed; subsequent research
		// remains private.
		if (_game->getCoopMod()->isSeparateEconomy()
			&& !_game->getSavedGame()->getSeparateCampaign().isResearchSharingEnabled())
		{
			SeparateEcon::CampaignData& separate = _game->getSavedGame()->getSeparateCampaign();
			const std::vector<std::string> players = _game->getSavedGame()->economyPlayers();
			if (!players.empty())
			{
				const std::map<std::string, std::string> firstOfFaction = coopFirstOfFaction(_game->getSavedGame());
				for (const std::string& player : players)
				{
					SeparateEcon::CampaignData::PlayerState* peerProfile = separate.getPlayer(player);
					if (!peerProfile) continue;
					const std::string first = firstOfFaction.at(peerProfile->faction);
					if (first == player) continue;
					const SeparateEcon::CampaignData::PlayerState* firstProfile = separate.getPlayer(first);
					const std::set<std::string> research = firstProfile->completedResearch;
					separate.replaceCompletedResearch(player, research);
					// Private research keeps the topics a discovery disables per
					// player. The partner takes the first player's disabled topics too, or
					// its research menu would offer topics the shared starting
					// research already closed.
					peerProfile->disabledResearch = firstProfile->disabledResearch;
				}
			}
		}

		// Host-authoritative campaign start. The host's world is now
		// fully initialized (month advanced, start-of-game maintenance charged),
		// so serialize it and stream it to the waiting client as its replica.
		// Streaming HERE (not at base naming) means the replica adopts the SETTLED
		// funds: the client's own init sees monthsPassed==0 and never re-charges,
		// and the host's time-sync then agrees. Shared holds in
		// COOP_DLG_WAIT_PLAYERS until the client acks. Separate already showed its
		// one WAIT_BASES/BEGIN gate, so its adopted-world ack releases the client
		// automatically instead of showing a second wait/ready dialog to the host.
		// coop: a Shared campaign resumed from its START CAMPAIGN save gets here once its first base is placed, too.
		if ((_game->getCoopMod()->isSharedCampaign() || _game->getCoopMod()->isSeparateCampaign())
			&& _game->getCoopMod()->getServerOwner()
			&& CoopSharedStart::firstMonthInSession(_game))
		{
			connectionTCP::session.resumeAck = false;
			// coop: a Shared world streamed at START CAMPAIGN may still be on its way: this one follows it
			if (!CoopSharedStart::holdFinishedWorld(_game))
			{
				_game->getCoopMod()->streamSharedWorldToClient();
			}
			if (_game->getCoopMod()->isSharedCampaign())
			{
				_game->pushState(new CoopState(COOP_DLG_WAIT_PLAYERS));
			}
		}
	}

	// coop: the second player of a new Shared campaign holds the host's world before its first month: it watches the
	// host place, name and build the first base on this globe
	if (CoopSharedStart::watchSitePick(_game) && dynamic_cast<GeoscapeState*>(_game->getStates().back()) == this)
	{
		_game->pushState(new CoopSiteWatchState(_globe));
	}
}

/**
 * Is a dogfight window open on this machine? One that this player does not see or has minimized does not count.
 */
bool GeoscapeState::coopDogfightOpen() const
{
	for (auto* dfs : _dogfights)
		if (dfs->isLocallyVisible() && !dfs->isMinimized())
			return true;
	return false;
}

/**
 * The geoscape snapshots for the partner ("time", "target_positions") are built when something in them can have
 * changed: on the first pass on the geoscape, after a step of the host's clock, and when the speed, a popup or a dogfight
 * window changed, which the partner's clock must hear at once. Everything else in them waits for the next heartbeat, at
 * most REFRESH_MS later. The world only moves with the clock (every Options::geoClockSpeed ms), while think() runs
 * hundreds of times per second.
 */
bool GeoscapeState::coopSnapshotsDue()
{
	const Uint32 REFRESH_MS = 100;
	connectionTCP* coop = _game->getCoopMod();
	SavedGame* save = _game->getSavedGame();
	if (!coop->getCoopStatic() || !save || !save->getTime())
		return false;

	CoopSnapshotMark mark;
	mark.save = save;
	if (coop->getServerOwner()) // only the host's snapshots carry the clock
	{
		const GameTime* t = save->getTime();
		mark.clock = ((((t->getYear() * int64_t(12) + t->getMonth()) * 31 + t->getDay()) * 24 + t->getHour()) * 60
			+ t->getMinute()) * 60 + t->getSecond();
	}
	mark.speed = _timeSpeed;
	mark.popups = !_popups.empty();
	mark.popupHold = _coopPopupHold;
	mark.dogfight = coopDogfightOpen();
	mark.at = SDL_GetTicks();

	const CoopSnapshotMark& last = _coopSnapshotMark;
	if (coop->isCoopGeoHeartbeatLive() && mark.at - last.at < REFRESH_MS && mark.save == last.save
		&& mark.clock == last.clock && mark.speed == last.speed && mark.popups == last.popups
		&& mark.popupHold == last.popupHold && mark.dogfight == last.dogfight)
		return false;
	_coopSnapshotMark = mark;
	return true;
}

/**
 * Runs the game timer and handles popups.
 */
void GeoscapeState::think()
{
	State::think();
	// Covered Geoscape states continue receiving think calls. Finale readiness
	// must only be announced after debriefing, storage checks and network holds
	// have closed, otherwise a later dialog can replace an already-open vote.
	if (!_game->getStates().empty() && _game->getStates().back() == this)
		_game->getCoopMod()->factionFinaleGeoscapeReady();

	_zoomInEffectTimer->think(this, 0);
	_zoomOutEffectTimer->think(this, 0);
	_dogfightStartTimer->think(this, 0);

	// coop: one X-COM battle request that waited for this globe starts now (the X-COM player's drop clears the queue)
	if (!_xcomBattleRequests.empty() && !_game->getStates().empty() && _game->getStates().back() == this)
	{
		const XcomBattleRequest request = _xcomBattleRequests.front();
		_xcomBattleRequests.erase(_xcomBattleRequests.begin());
		if (request.cydonia)
			SeparateEcon::startXcomCydonia(_game, request.craft);
		else
			sharedLandingReply(request.craft, -1, request.yes, request.patrol); // the X-COM player's own craft
		return;
	}

	// coop: a base defence both players closed starts now that this globe is on top
	Base* bdBase = nullptr;
	Ufo* bdUfo = nullptr;
	if (!_game->getStates().empty() && _game->getStates().back() == this && SeparateEcon::takeBaseDefenseStart(_game, &bdBase, &bdUfo))
	{
		const bool battle = bdUfo->getRules()->getMissilePower() == 0
			&& (bdBase->getAvailableSoldiers(true, true) > 0 || !bdBase->getVehicles()->empty());
		handleBaseDefense(bdBase, bdUfo);
		if (!battle)
			SeparateEcon::closePartnerWait(_game);
		return;
	}

	// coop: a co-op base defense waiting for the partner starts again for both once the host's
	// RESUME made this the top state again (only the top state thinks; the wait dialog pops itself on RESUME).
	if (_coopRearmBase != -1)
	{
		coopStartRearmedBaseDefense();
		return;
	}

	// coop
	// research
	if (_game->getCoopMod()->getCoopStatic()
		&& _game->getCoopMod()->_enable_research_sync
		&& !_game->getCoopMod()->waitedResearch.empty())
	{

		// coop:
		// the base a partner's finished research is learned at. The selected base, unless it is a partner's base (_isForeignBase true: losing the
		// first base leaves the selected index on the partner's mirror after it, and no removal re-points it); then the first own base
		// (_isForeignBase false). With none (the partner's view world: every base _isForeignBase) the queue holds as before. The index is not moved.
		Base* coopResearchBase = _game->getSavedGame()->getBases()->empty() ? nullptr : _game->getSavedGame()->getSelectedBase();
		if (coopResearchBase != nullptr && coopResearchBase->_isForeignBase == true)
		{
			coopResearchBase = nullptr;
			for (Base* coopOwnCandidate : *_game->getSavedGame()->getBases())
			{
				if (coopOwnCandidate->_isForeignBase == false)
				{
					coopResearchBase = coopOwnCandidate;
					break;
				}
			}
		}
		if (coopResearchBase != nullptr) // coop
		{

			if (_game->getSavedGame()->getSelectedBase()->_isForeignBase == false)
			{

				for (Json::Value::ArrayIndex i = 0; i < _game->getCoopMod()->waitedResearch.size(); ++i)
				{

					auto& root_research = _game->getCoopMod()->waitedResearch[i];

					// new_research_name (the sender's article decision) is not read:
					// this player decides from what it already knew.
					std::string research_name = root_research["research_name"].asString();
					std::string bonus_name = root_research["bonus_name"].asString();

					double base_lat = root_research["base_lat"].asDouble();
					double base_lon = root_research["base_lon"].asDouble();

					Base* selected_base = coopResearchBase; // coop (a partner base at the sender's coordinates still wins below)

					for (auto &base : *_game->getSavedGame()->getBases())
					{

						if ((base->getLatitude() == base_lat && base->getLongitude() == base_lon) && base->_isForeignBase == true)
						{
							selected_base = base;
							break;
						}
					}

					RuleResearch* research = research_name.empty() ? nullptr : _game->getMod()->getResearch(research_name);

					if (selected_base && research)
					{
						// The peer's discovery is a discovery here too: apply it the way
						// time1Day applies a local one - the getOneFree bonus and the topic,
						// each with its lookup, then the vanilla side effects (obsolete
						// projects removed, spawned events, counters) - except spawned items,
						// which go only to the player who did the research.
						// The article to offer depends on what THIS player already knew,
						// as in time1Day.
						Mod* mod = _game->getMod();
						SavedGame* save = _game->getSavedGame();
						Base* ownBase = coopResearchBase; // coop: the topics are learned at an own base
						RuleResearch* bonus = bonus_name.empty() ? nullptr : mod->getResearch(bonus_name);

						const std::string& articleTopic = !research->getLookup() ? research->getName() : research->getLookup()->getName();
						const RuleResearch* newResearch = save->isResearchedByName(articleTopic, false) ? nullptr : research;

						bool learnedSomething = false;
						auto discover = [&](const RuleResearch* r)
						{
							if (!r)
								return;
							if (!save->isResearched(r, false))
								learnedSomething = true;
							save->addFinishedResearch(r, mod, ownBase);
						};
						if (bonus)
						{
							discover(bonus);
							if (bonus->getLookup())
								discover(bonus->getLookup());
						}
						discover(research);
						if (research->getLookup())
							discover(research->getLookup());

						std::vector<const RuleResearch*> topicsToCheck = { research };
						if (bonus)
							topicsToCheck.push_back(bonus);
						const size_t coopEventsBefore = save->getGeoscapeEvents().size(); // coop
						save->handlePrimaryResearchSideEffects(topicsToCheck, mod, ownBase, false);
						// coop: the sender's world spawned these topics' events too (a project or an event's research;
						// not a mission outcome), so each copy is a window both worlds hold
						GeoscapeEventState::coopMarkResearchEvents(_game, coopEventsBefore, root_research.get("sender_side_effects", false).asBool());

						// Nothing new to this player (e.g. its own copy of the project
						// finished after the peer's): no popup.
						if (learnedSomething)
						{
							popup(new ResearchCompleteState(newResearch, bonus, research, selected_base, true));
						}

					}


				}

				_game->getCoopMod()->waitedResearch.clear();
			}
		}
	}
	else if (!_game->getCoopMod()->_enable_research_sync
		&& !_game->getCoopMod()->waitedResearch.empty())
	{
		// Never let completions received before/while research sync was disabled
		// become active later if the option changes.
		_game->getCoopMod()->waitedResearch.clear();
	}

	// coop
	_game->getCoopMod()->setCoopCampaign(true);

	// coop
	if (_game->getCoopMod()->show_coop_monthly_report == true)
	{

		_game->getCoopMod()->show_coop_monthly_report = false;

		time1MonthCoop();

	}

	// coop: whether the partner gets this pass's snapshots, below
	bool coopSnapshots = false;

	// coop
	if (_game->getCoopMod()->getCoopStatic() == true)
	{

		if (_game->getSavedGame())
		{

			// issue #78: despawn replica mission sites absent from the host's
			// authoritative snapshot set. Deferred to here (geoscape on top, no
			// popup can hold a pointer to the dying site); ~Target() returns any
			// craft followers to base, exactly like the host's own expiry sweep.
			if (_game->getCoopMod()->isSharedReplica())
			{
				auto* coop = _game->getCoopMod();
				std::set<std::pair<std::string, int>> live; // marker name + id
				bool valid = false;
				{
					std::lock_guard<std::mutex> lk(coop->sharedLiveSiteIdsMutex);
					live = coop->sharedLiveSiteIds;
					valid = coop->sharedLiveSiteIdsValid;
				}
				if (valid)
				{
					auto* sites = _game->getSavedGame()->getMissionSites();
					for (auto it = sites->begin(); it != sites->end(); )
					{
						if (live.find({ (*it)->getType(), (*it)->getId() }) == live.end())
						{
							delete *it;
							it = sites->erase(it);
						}
						else
						{
							++it;
						}
					}
				}

				// issue #78 backstop: prune follower-less waypoints the shared
				// craft-order appliers missed (the vanilla sweep lives in
				// timeAdvance, which is frozen on a replica).
				auto* ways = _game->getSavedGame()->getWaypoints();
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

			// mission popup
			if (_game->getCoopMod()->show_coop_mission_popup != -1)
			{
				// issue #78: match the EXACT site the peer detected (SHARED shares
				// real ids), instead of popping the first detected site. Ids are
				// counted per marker name, so the marker name is matched too.
				int wantedId = _game->getCoopMod()->show_coop_mission_popup;
				std::string wantedType;
				{
					std::lock_guard<std::mutex> lk(_game->getCoopMod()->sharedLiveSiteIdsMutex);
					wantedType = _game->getCoopMod()->show_coop_mission_popup_type;
				}
				MissionSite* match = nullptr;
				for (auto &site : *_game->getSavedGame()->getMissionSites())
				{
					if (site->getId() == wantedId && site->getType() == wantedType) { match = site; break; }
				}
				if (match)
				{
					// The popup IS the host's detection event - mirror it on this
					// site now (the snapshot may not have flipped detected yet;
					// the host's think() is frozen behind its own dialog).
					match->setDetected(true);
					popup(new MissionDetectedState(match, this, true));
					_game->getCoopMod()->show_coop_mission_popup = -1;
				}
				// SHARED with no id match yet: keep the flag armed until the site
				// arrives (snapshot, or the mission_popup payload creates it).
			}

			//  ufo popup
			// Drain the pending peer alerts. Each entry is matched independently, so two
			// UFOs detected in the same window both raise their own dialog (the old
			// single type/race slot silently dropped one and could pop the wrong UFO).
			{
				auto& alerts = _game->getCoopMod()->coopUfoAlerts;
				for (auto it = alerts.begin(); it != alerts.end(); )
				{
					Ufo* match = nullptr;
					for (auto* ufo : *_game->getSavedGame()->getUfos())
					{
						if (!ufo->getDetected())
							continue;
						// Exact match on the peer's ufo id when it travelled (SHARED shares
						// one world, so ids are identical); otherwise fall back to the
						// legacy type+race match.
						if (it->ufoId >= 0)
						{
							if (ufo->getId() == it->ufoId) { match = ufo; break; }
						}
						else if (ufo->getAlienRace() == it->race
							&& ufo->getRules()->getType() == it->type)
						{
							match = ufo;
							break;
						}
					}
					if (match)
					{
						// issue #183: in a campaign world the alert carries the host's
						// hyperwave decode for this detection. The UFO's own flag is left
						// to the snapshot, which may already be newer than this alert.
						// For an older host, the UFO's flag decides.
						const bool hyperDetected = it->hyperDetected.has_value()
							? *it->hyperDetected : match->getHyperDetected();
						// The alien player of a PvP campaign on one world knows its own UFOs completely: its window
						// carries the hyper-wave details whatever X-COM's radar decoded.
						popup(new UfoDetectedState(match, this, true,
							hyperDetected || _game->getSavedGame()->pvpOneWorldAlienHere(), true));
						it = alerts.erase(it);
					}
					else
					{
						++it; // the UFO has not replicated yet - retry next think
					}
				}
				if (alerts.empty())
				{
					_game->getCoopMod()->show_coop_ufo_popup_race = "";
					_game->getCoopMod()->show_coop_ufo_popup_type = "";
				}
			}

			// Asked after the windows above: a window opened in this pass must reach the host's clock with this pass.
			coopSnapshots = coopSnapshotsDue();

			// SHARED position snapshot. Replicas are simulation-frozen, so
			// they never move crafts/UFOs themselves; the HOST mirrors the REAL
			// object positions (keyed by real id) so replicas
			// still SEE movement. Reuses the SNAP_GEO_POSITIONS conflation slot (can't
			// flood) + a FIFO resend on membership change (so spawns/despawns aren't
			// elided). The receiver applies it under the `shared` flag to real objects.
			if (coopSnapshots && _game->getCoopMod()->getServerOwner() && _game->getSavedGame())
			{
				Json::Value jroot;
				jroot["state"] = "target_positions";
				jroot["shared"] = true;

				Json::Value jcrafts(Json::arrayValue);
				auto& jbases = *_game->getSavedGame()->getBases();
				const bool separateWorld = _game->getCoopMod()->isSeparateCampaign();
				for (size_t bi = 0; bi < jbases.size(); ++bi)
				{
					for (auto* craft : *jbases[bi]->getCrafts())
					{
						Json::Value jc;
						jc["baseId"] = (int)bi;
						jc["id"] = craft->getId();
						jc["rule"] = craft->getRules()->getType();
						jc["lon"] = craft->getLongitude();
						jc["lat"] = craft->getLatitude();
						jc["status"] = craft->getStatus();
						jc["speed"] = craft->getSpeed();
						// Replica-visible craft condition (refuel/repair/rearm
						// progress) - the host simulates it, replicas render it.
						jc["fuel"] = craft->getFuel();
						jc["damage"] = craft->getDamage();
						jc["shield"] = craft->getShield();
						// Why the craft has to fly home: its window has no buttons for an order then.
						jc["lowFuel"] = craft->getLowFuel();
						jc["mission"] = craft->getMissionComplete();
						// Each weapon slot's ammo and rearming flag: the host's hourly rearm loads them. Replicas
						// show them, and refund the loaded clips from them when a weapon comes off the craft.
						Json::Value jweapons(Json::arrayValue);
						for (auto* cw : *craft->getWeapons())
						{
							Json::Value jw;
							jw["rule"] = cw ? cw->getRules()->getType() : std::string();
							jw["ammo"] = cw ? cw->getAmmo() : 0;
							jw["rearming"] = cw && cw->isRearming();
							jweapons.append(jw);
						}
						jc["weapons"] = jweapons;
						// The destination only the host's sim changes (a dogfight's return to base, an arrival).
						jc["dest"] = SharedEcon::craftDestJson(_game, craft);
						// Separate: the airborne status as a text node. The replica holds no
						// dogfight or fuel simulation to derive it from, and renders it in its
						// own language.
						if (separateWorld)
							jc["geoStatusText"] = SharedEcon::craftStatusText(_game, craft);
						jcrafts.append(jc);
					}
				}
				jroot["crafts"] = jcrafts;

				Json::Value jufos(Json::arrayValue);
				for (auto* ufo : *_game->getSavedGame()->getUfos())
				{
					if (!ufo->getMission()) continue;
					Json::Value ju;
					ju["id"] = ufo->getId();
					// Identity: the display id is 0 until detection and repeats
					// across undetected UFOs, so the replica matches by the unique
					// id and adopts the host's coop id instead of minting one.
					ju["uniqueId"] = ufo->getUniqueId();
					ju["coopId"] = ufo->getCoopUfoId();
					ju["ufo_rule"] = ufo->getRules()->getType();
					ju["mission_id"] = ufo->getMission()->getId();
					ju["mission_rule"] = ufo->getMission()->getRules().getType();
					ju["ownerPlayerName"] = ufo->getMission()->getOwnerPlayerName();
					ju["race"] = ufo->getMission()->getRace();
					ju["region"] = ufo->getMission()->getRegion();
					ju["lon"] = ufo->getLongitude();
					ju["lat"] = ufo->getLatitude();
					ju["status"] = _game->getCoopMod()->ufostatusToInt(ufo->getStatus());
					ju["detected"] = ufo->getDetected();
					// Hyperwave decode can be gained after detection and is cleared
					// on loss, so it travels with the rest of the UFO state.
					ju["hyperDetected"] = ufo->getHyperDetected();
					ju["altitude"] = ufo->getAltitude();
					ju["speed"] = ufo->getSpeed();
					// Hull damage mirrors so an initiator-simulated
					// dogfight starts from the authoritative UFO condition.
					ju["damage"] = ufo->getDamage();
					// Crash/land marker identity (ids travel by value).
					ju["crashId"] = ufo->getCrashId();
					ju["landId"] = ufo->getLandId();
					jufos.append(ju);
				}
				jroot["ufos"] = jufos;

				Json::Value jsites(Json::arrayValue);
				for (auto* site : *_game->getSavedGame()->getMissionSites())
				{
					Json::Value jm;
					jm["id"] = site->getId();
					// the marker name: ids are counted per marker name, so the replica
					// matches a site by both
					jm["type"] = site->getType();
					jm["deployment"] = site->getDeployment()->getType();
					jm["rules"] = site->getRules()->getType();
					jm["race"] = site->getAlienRace();
					jm["city"] = site->getCity();
					jm["ownerPlayerName"] = site->getOwnerPlayerName();
					jm["lon"] = site->getLongitude();
					jm["lat"] = site->getLatitude();
					// issue #78: the replica mirrors the host's detection state and
					// fuse instead of forcing detected + an immortal sentinel.
					jm["detected"] = site->getDetected();
					jm["time"] = (Json::UInt64)site->getSecondsRemaining();
					jsites.append(jm);
				}
				jroot["missions"] = jsites;

				// An alien player of a PvP campaign on one world is shown every alien base, found or not, so its
				// replica must hold each one. Other replicas get alien bases with the world stream and alien_base_found.
				if (_game->getSavedGame()->isSeparateSingleWorld() && CoopSide::pvpOneWorld(_game->getSavedGame()))
				{
					Json::Value jalien;
					jalien["state"] = "alien_world";
					Json::Value jalienBases(Json::arrayValue);
					for (auto* ab : *_game->getSavedGame()->getAlienBases())
					{
						Json::Value ja;
						ja["id"] = ab->getId();
						ja["coopId"] = ab->_coop_alienbase_id;
						ja["deployment"] = ab->getDeployment()->getType();
						ja["race"] = ab->getAlienRace();
						ja["pactCountry"] = ab->getPactCountry();
						ja["discovered"] = ab->isDiscovered();
						ja["lon"] = ab->getLongitude();
						ja["lat"] = ab->getLatitude();
						ja["startMonth"] = ab->getStartMonth();
						ja["ownerPlayerName"] = ab->getOwnerPlayerName();
						jalienBases.append(ja);
					}
					jalien["alienBases"] = jalienBases;

					// X-COM bases a UFO has found (vanilla's retaliation target): shown to the alien players.
					Json::Value jfound(Json::arrayValue);
					for (auto* xbase : *_game->getSavedGame()->getBases())
					{
						Json::Value jb;
						jb["coopBaseId"] = xbase->_coop_base_id;
						jb["found"] = xbase->getRetaliationTarget();
						jfound.append(jb);
					}
					jalien["basesFound"] = jfound;
					// again after a while without a change, for a world that the alien player got in the meantime
					const std::string alienWorld = jalien.toStyledString();
					if (alienWorld != _coopAlienWorldSent || SDL_GetTicks() - _coopAlienWorldSentAt >= COOP_POSITIONS_KEEPALIVE_MS)
					{
						CoopNet::sendToSide(FACTION_HOSTILE, jalien);
						_coopAlienWorldSent = alienWorld;
						_coopAlienWorldSentAt = SDL_GetTicks();
					}
				}

				_game->getCoopMod()->sendCoopSnapshotOnChange(SNAP_GEO_POSITIONS, jroot, COOP_POSITIONS_KEEPALIVE_MS);
				if (_game->getCoopMod()->geoMembershipChanged(jroot))
				{
					_game->getCoopMod()->sendTCPPacketData(jroot.toStyledString());
				}
			}

		}


	}

	// coop
	// TIME SYNCHRONIZATION SO THAT PLAYERS CAN PROGRESS IN THE GAME
	if (coopSnapshots)
	{

		GameTime* current_time = _game->getSavedGame()->getTime();

		Json::Value root;

		root["state"] = "time";

		if (_game->getCoopMod()->getServerOwner() == true)
		{
			root["weekday"] = current_time->getWeekday();
			root["day"] = current_time->getDay();
			root["month"] = current_time->getMonth();
			root["year"] = current_time->getYear();
			root["hour"] = current_time->getHour();
			root["minute"] = current_time->getMinute();
			root["second"] = current_time->getSecond();

			// new !!!
			root["monthsPassed"] = _game->getSavedGame()->getMonthsPassed();
			root["daysPassed"] = _game->getSavedGame()->getDaysPassed();
			// coop: the ticks this host's own loop has stepped, so a SEPARATE client runs exactly those, once each
			root["ticks"] = Json::Int64(connectionTCP::_geoTicksStepped);

			// Piggyback a lightweight world checksum (funds + base / tech /
			// item / soldier / transfer / production counts) on the periodic
			// time heartbeat. The replica logs a warning on mismatch; full desync
			// repair is a world resync. Separate stamps every player's wallet and
			// private research count instead of the host's own wallet.
			if (_game->getCoopMod()->isSharedCampaign() || _game->getCoopMod()->isSeparateCampaign())
			{
				SharedEcon::attachWorldChecksum(_game, root);
				// The replica never runs the event countdowns or a counter writer;
				// it adopts the host's pending events and custom counters.
				SharedEcon::hostWorldExtras(_game);
			}

		}

		root["time_speed"] = "";

		if (_timeSpeed == _btn5Secs)
		{
			root["time_speed"] = "_btn5Secs";
		}
		else if (_timeSpeed == _btn1Min)
		{
			root["time_speed"] = "_btn1Min";
		}
		else if (_timeSpeed == _btn5Mins)
		{
			root["time_speed"] = "_btn5Mins";
		}
		else if (_timeSpeed == _btn30Mins)
		{
			root["time_speed"] = "_btn30Mins";
		}
		else if (_timeSpeed == _btn1Hour)
		{
			root["time_speed"] = "_btn1Hour";
		}
		else if (_timeSpeed == _btn1Day)
		{
			root["time_speed"] = "_btn1Day";
		}

		// coop: report on-geoscape focus for the ally marker. -1 = normal geoscape
		// (marker on the speed button); 0 = an open dogfight window (marker -> Intercept).
		// Dogfights deliberately keep time running, so we report focus here rather than
		// freezing. Sub-screens stop these packets, so their dedicated geo_focus sticks.
		const bool inDogfight = coopDogfightOpen();
		root["geo_focus"] = inDogfight ? 0 : -1;
		// coop: a client with a popup queued or shown asks the host to hold the shared clock at once; the
		// host's 1000 ms grace stays the fallback for a lost heartbeat. A client whose own world walks the host's ticks (no
		// campaign client) keeps asking after the close until its geoscape has run a step (the catch-up). An open dogfight
		// window keeps time running, as above.
		if (_game->getCoopMod()->getServerOwner() == false)
			root["hold"] = !_popups.empty() || (_coopPopupHold && !inDogfight && _game->getCoopMod()->coopClientOwnClock());

		// time/focus heartbeat via the conflation slot (last-write-wins).
		_game->getCoopMod()->sendCoopGeoHeartbeat(root);
	}

	// coop: refresh the ally time-speed markers on the speed buttons.
	updatePeerSpeedIndicators();

	if (_popups.empty() && _dogfights.empty() && (!_zoomInEffectTimer->isRunning() || _zoomInEffectDone) && (!_zoomOutEffectTimer->isRunning() || _zoomOutEffectDone))
	{
		// Handle timers
		_gameTimer->think(this, 0);
	}
	else
	{
		if (!_dogfights.empty() || _minimizedDogfights != 0)
		{
			// If all dogfights are minimized rotate the globe, etc.
			// Dual-clock fix: on a SHARED replica the world clock is gated by
			// the HOST's authoritative "any non-minimized window" (_dfHostAnyOpen from
			// df_state), NOT this machine's local minimize - so a replica un-minimizing to
			// watch never desyncs its clock from the host. Host + solo keep the vanilla
			// "all local windows minimized" rule.
			bool sharedReplica = _game->getCoopMod() && _game->getCoopMod()->isSharedReplica();
			bool clockRuns = sharedReplica ? !_dfHostAnyOpen
			                              : (_dogfights.size() == _minimizedDogfights);
			if (clockRuns)
			{
				_pause = false;
				_gameTimer->think(this, 0);
			}
			_dogfightTimer->think(this, 0);
		}
		if (!_popups.empty())
		{
			// Handle popups
			_globe->rotateStop();
			// coop: move the ally marker to the toolbar button matching this popup
			// (UFO/mission/alien base -> Intercept, base/research events -> Bases,
			// monthly report -> Funding). Unmapped popups send nothing and let the
			// marker stay yellow (busy).
			int focus = coopFocusForPopup(_popups.front());
			if (focus >= 0)
				sendCoopFocus(focus);
			_game->pushState(_popups.front());
			_popups.erase(_popups.begin());
		}
	}

	// A modded Separate client owns a one-shot temporary faction world. Wait
	// until every month-zero popup has been answered before contributing it;
	// otherwise the hold dialog covers mandatory choices such as ROSIGMA's
	// Strategy Selection. Pushing the hold changes the top state immediately,
	// so this can run only once.
	if (_game->getCoopMod()->isSeparateCampaign()
		&& !_game->getCoopMod()->getServerOwner()
		&& _game->getCoopMod()->isInitialSeparateContributionWorld()
		&& connectionTCP::session.lobbyMode == 1
		&& (_game->getSavedGame()->getMonthsPassed() == 0
			// coop: a PvP X-COM player's temporary world runs no month zero; it sends its base once the base screens
			// are closed and the base is named
			|| (_game->getSavedGame()->getMonthsPassed() == -1 && CoopSide::pvpOneWorld(_game->getSavedGame())
				&& !_game->getSavedGame()->getBases()->empty()
				&& !_game->getSavedGame()->getBases()->front()->getName().empty()))
		&& _popups.empty()
		&& !_game->getStates().empty()
		&& _game->getStates().back() == this)
	{
		_game->getCoopMod()->sendInitialSeparateBaseToHost();

		Json::Value ack;
		ack["state"] = "resume_ack";
		_game->getCoopMod()->sendTCPPacketData(ack.toStyledString());
		_game->pushState(new CoopState(COOP_DLG_CLIENT_HOLD));
		return;
	}

	// Shared/replicated SHARED dogfights. HOST: publish the membership
	// set (df_open) + one per-tick render frame (df_state). REPLICA: reconcile
	// its render-only windows toward the latest df_open set (runs every think so
	// a window opens the moment its craft + UFO are replicated).
	if (_game->getCoopMod() && (_game->getCoopMod()->isSharedCampaign() || _game->getCoopMod()->isSeparateCampaign()))
	{
		if (_game->getCoopMod()->getServerOwner())
		{
			sharedBroadcastDogfights();
			SharedEcon::hostMonthScores(_game);
		}
		else
		{
			if (!_dfSetRequested && _game->getCoopMod()->getCoopStatic())
			{
				_dfSetRequested = true;
				SharedEcon::requestDogfightSet(_game);
			}
			sharedReconcileReplicaDogfights();
			SharedEcon::flushLostCrafts(_game, this); // coop: a replica removes a lost craft only from its own geoscape
			SharedEcon::flushGoneAlienBases(_game); // coop: and an alien base that is no more
			replicaRemoveDespawnedUfos();
		}
	}
}

/**
 * REPLICA: deletes the UFOs the host no longer lists. The position snapshot only
 * marks them (DESTROYED, no time left), because a screen above the geoscape may
 * still show one. Here the geoscape is the top screen and no popup waits to be
 * shown, as on the host when its time5Seconds deletes a dead UFO; a dogfight
 * window on that UFO closes first, as the host's does.
 */
void GeoscapeState::replicaRemoveDespawnedUfos()
{
	if (!_popups.empty() || !_game->getSavedGame()) return;
	auto onUfo = [](Ufo* ufo) { return [ufo](DogfightState* dogfight) { return dogfight->getUfo() == ufo; }; };
	Collections::deleteIf(*_game->getSavedGame()->getUfos(), _game->getSavedGame()->getUfos()->size(),
		[&](Ufo* ufo)
		{
			if (ufo->getStatus() != Ufo::DESTROYED || ufo->getSecondsRemaining() != 0)
				return false;
			Collections::deleteIf(_dogfights, _dogfights.size(), onUfo(ufo));
			Collections::deleteIf(_dogfightsToBeStarted, _dogfightsToBeStarted.size(), onUfo(ufo));
			return true;
		}
	);
}

/**
 * Updates the Geoscape clock with the latest
 * game time and date in human-readable format. (+Funds)
 */
void GeoscapeState::timeDisplay()
{
	if (Options::showFundsOnGeoscape)
	{
		if (Options::oxceGeoShowScoreInsteadOfFunds)
		{
			// it's a cheat (you're not supposed to see this info in real time), for debugging only
			_txtFunds->setText(std::to_string(_game->getSavedGame()->getCurrentScore(_game->getSavedGame()->getMonthsPassed() + 1)));
		}
		else
		{
			_txtFunds->setText(Unicode::formatFunding(_game->getSavedGame()->getFundsShown()));
		}
	}

	std::ostringstream ss;
	ss << std::setfill('0') << std::setw(2) << _game->getSavedGame()->getTime()->getSecond();
	_txtSec->setText(ss.str());

	std::ostringstream ss2;
	ss2 << std::setfill('0') << std::setw(2) << _game->getSavedGame()->getTime()->getMinute();
	_txtMin->setText(ss2.str());

	std::ostringstream ss3;
	ss3 << _game->getSavedGame()->getTime()->getHour();
	_txtHour->setText(ss3.str());

	std::ostringstream ss4;
	ss4 << _game->getSavedGame()->getTime()->getDayString(_game->getLanguage());
	_txtDay->setText(ss4.str());

	_txtWeekday->setText(tr(_game->getSavedGame()->getTime()->getWeekdayString()));

	_txtMonth->setText(tr(_game->getSavedGame()->getTime()->getMonthString()));

	std::ostringstream ss5;
	ss5 << _game->getSavedGame()->getTime()->getYear();
	_txtYear->setText(ss5.str());
}

/**
 * Updates the co-op ally-location markers: a right-justified '+' for every other
 * player, on their selected speed button while they are on the geoscape, or on
 * the toolbar button (Intercept/Bases/Graphs/Ufopaedia/Options/Funding) they are
 * looking at. Only shown during a co-op session with time sync active.
 */
void GeoscapeState::updatePeerSpeedIndicators()
{
	const Uint8 markerRed = Palette::blockOffset(15) + 5;     // active ally without a player colour ("red"/pink)
	const Uint8 markerYellow = Palette::blockOffset(15) + 10; // busy ally (renders yellow); tunable
	int used[12] = {};
	// A button's marks stand at its right end: from the last seat to the first they read from left to right in the order
	// of the seats.
	const std::vector<int> seats = CoopPlayers::others();
	for (auto seat = seats.rbegin(); seat != seats.rend(); ++seat)
	{
		const int button = getPeerButton(*seat);
		if (button < 0 || used[button] >= COOP_MAX_SEATS - 1)
			continue;
		CoopPlayerText* mark = _peerMarker[button][used[button]++];
		mark->setText("+");
		// Mark the ally "busy" (yellow) when they are away from the geoscape (no recent heartbeat) with no known
		// sub-screen: time is frozen and we don't know where they went. Same grace as the host's freeze gate, so the
		// marker turns yellow exactly when time stops.
		const Uint32 grace = 1000;
		const bool busy = button < 6 && SDL_GetTicks() - CoopPlayers::clock(*seat).heardAt > grace;
		// An active ally's mark is drawn in the ally's player colour on this screen's palette.
		Uint8 allyShades[CoopPlayerColours::SHADES];
		if (!busy && getPlayerShades(*seat, allyShades))
		{
			mark->setPlayerShades(allyShades);
			continue;
		}
		// Busy (yellow) markers use low contrast so the anti-aliased edge pixels stay close to the base colour instead of
		// jumping to the cyan palette entries that high contrast's wider shade spread lands on.
		mark->clearPlayerShades();
		mark->setColor(busy ? markerYellow : markerRed);
		mark->setHighContrast(!busy);
	}
	for (int button = 0; button < 12; ++button)
	{
		for (int i = used[button]; i < COOP_MAX_SEATS - 1; ++i)
			_peerMarker[button][i]->setText("");
	}
}

/**
 * The button of the geoscape that shows where another player is (co-op).
 * @param seat The player's seat.
 * @return 0-5 the speed buttons (5 Secs to 1 Day) for a player on the geoscape, 6-11 the toolbar buttons (Intercept to
 * Funding) for one who has navigated into that screen, -1 = nothing is known.
 */
int GeoscapeState::getPeerButton(int seat) const
{
	if (!_game->getCoopMod()->getCoopStatic())
		return -1;
	const CoopClock clock = CoopPlayers::clock(seat);
	return clock.screen >= 0 && clock.screen < 6 ? 6 + clock.screen : CoopClockRule::speedIndex(clock.speed);
}

/**
 * Notifies the other player (in co-op) which geoscape sub-screen this player has
 * navigated into, so their geoscape shows an ally marker on the matching toolbar
 * button. screen is the 0..5 toolbar index (Intercept/Bases/Graphs/Ufopaedia/
 * Options/Funding). Sent from the toolbar click handlers; if the click is
 * actually rejected the player stays on the geoscape, so the next "time"
 * heartbeat resets the peer's focus and a stray report self-corrects in a frame.
 */
void GeoscapeState::sendCoopFocus(int screen)
{
	_game->getCoopMod()->sendCoopFocus(screen);
}

/**
 * Maps an event popup about to be shown to the co-op ally-marker toolbar button:
 * 0 = Intercept (UFO / mission / alien base), 1 = Bases (base defense plus base
 * and research/production events), 5 = Funding (monthly report). Returns -1 for
 * popups with no meaningful mapping (errors, cutscenes, craft dialogs, random
 * events), so the ally marker stays yellow (busy) instead.
 */
int GeoscapeState::coopFocusForPopup(State* state)
{
	if (dynamic_cast<UfoDetectedState*>(state)
		|| dynamic_cast<MissionDetectedState*>(state)
		|| dynamic_cast<AlienBaseState*>(state))
		return 0; // INTERCEPT

	if (dynamic_cast<BaseDefenseState*>(state)
		|| dynamic_cast<ProductionCompleteState*>(state)
		|| dynamic_cast<ResearchCompleteState*>(state)
		|| dynamic_cast<ResearchRequiredState*>(state)
		|| dynamic_cast<NewPossibleResearchState*>(state)
		|| dynamic_cast<NewPossibleManufactureState*>(state)
		|| dynamic_cast<NewPossiblePurchaseState*>(state)
		|| dynamic_cast<NewPossibleCraftState*>(state)
		|| dynamic_cast<NewPossibleFacilityState*>(state)
		|| dynamic_cast<SellState*>(state)
		|| dynamic_cast<ManageAlienContainmentState*>(state)
		|| dynamic_cast<TrainingFinishedState*>(state)
		|| dynamic_cast<ItemsArrivingState*>(state))
		return 1; // BASES

	if (dynamic_cast<MonthlyReportState*>(state))
		return 5; // FUNDING

	return -1; // no meaningful mapping -> leave the marker yellow (busy)
}

/**
 * What the clock rule has to know about every other player (co-op).
 */
std::vector<CoopClockRule::Player> GeoscapeState::coopClockPlayers() const
{
	std::vector<CoopClockRule::Player> players;
	const bool separate = _game->getCoopMod()->isSeparateCampaign();
	for (int seat : CoopPlayers::others())
	{
		const CoopClock clock = CoopPlayers::clock(seat);
		CoopClockRule::Player player;
		player.speed = CoopClockRule::speedIndex(clock.speed);
		player.screen = clock.screen;
		player.away = clock.away;
		// A client's window push reports its screen on the reliable queue, while its last heartbeat (marked away, hold set)
		// rides the snapshot slot; the send thread can deliver them in either order. The hold is set in both orders, so it
		// keeps the clock stopped while the client's window is open. Only a client's heartbeat carries it.
		player.hold = clock.hold;
		// Separate: the client's own dogfight stops the clock until its window is minimised. In Shared, and for a client
		// that plays the aliens, time keeps running through an open dogfight window.
		player.dogfightStops = separate && CoopPlayers::player(seat).side != FACTION_HOSTILE;
		player.ageMs = SDL_GetTicks() - clock.heardAt;
		players.push_back(player);
	}
	return players;
}

/**
 * HOST: a craft's window went to its owner on another machine. As with a window of the host's own, the running step
 * of the clock ends here, and no other step follows before the owner has the window (co-op).
 */
void GeoscapeState::craftWindowSent()
{
	_pause = true;
	_craftWindowWait = true;
	_craftWindowAt = SDL_GetTicks();
}

/**
 * Advances the game timer according to
 * the timer speed set, and calls the respective
 * triggers. The timer always advances in "5 secs"
 * cycles, regardless of the speed, otherwise it might
 * skip important steps. Instead, it just keeps advancing
 * the timer until the next speed step (eg. the next day
 * on 1 Day speed) or until an event occurs, since updating
 * the screen on each step would become cumbersomely slow.
 */
void GeoscapeState::timeAdvance()
{
	int timeSpan = 0;

	if (_timeSpeed == _btn5Secs)
	{
		if (Options::oxceGeoSlowdownFactor > 1)
		{
			_slowdownCounter--;
			if (_slowdownCounter > 0)
			{
				// wait
				_globe->draw();
				return;
			}
			else
			{
				_slowdownCounter = Clamp(Options::oxceGeoSlowdownFactor, 2, 100);
			}
		}
		timeSpan = 1;
	}
	else if (_timeSpeed == _btn1Min)
	{
		timeSpan = 12;
	}
	else if (_timeSpeed == _btn5Mins)
	{
		timeSpan = 12 * 5;
	}
	else if (_timeSpeed == _btn30Mins)
	{
		timeSpan = 12 * 5 * 6;
	}
	else if (_timeSpeed == _btn1Hour)
	{
		timeSpan = 12 * 5 * 6 * 2;
	}
	else if (_timeSpeed == _btn1Day)
	{
		timeSpan = 12 * 5 * 6 * 2 * 24;
	}

	// coop
	if (_game->getCoopMod()->getCoopStatic() == true)
	{
		// The other player's speed button, as long as its messages come. With "only the host sets the speed" a client's
		// button follows the host's.
		const int hostSpeed = CoopClockRule::speedIndex(CoopPlayers::clockSpeed(0));
		if (hostSpeed >= 0 && connectionTCP::_enable_host_only_time_speed && !_game->getCoopMod()->getHost())
		{
			TextButton* const speedButtons[] = { _btn5Secs, _btn1Min, _btn5Mins, _btn30Mins, _btn1Hour, _btn1Day };
			_timeSpeed = speedButtons[hostSpeed];
		}

		// The slowest chosen speed counts, and time runs only while every player is on the geoscape. The host's own
		// screens stop it by themselves: its geoscape does not think under them. For the others the host goes by their
		// messages.
		timeSpan = CoopClockRule::step(getTimeSpeedIndex(), coopClockPlayers());

		// The window of a craft is on its way to the owner: the clock waits until it is open there.
		if (timeSpan == 0)
			_craftWindowWait = false;
		else if (_craftWindowWait)
		{
			if (SDL_GetTicks() - _craftWindowAt < CRAFT_WINDOW_WAIT_MS)
				timeSpan = 0;
			else
				_craftWindowWait = false;
		}

		// coop: a client whose own world walks the host's ticks (no campaign client) runs the ticks the HOST stepped - each once,
		// in order, as vanilla's 5-second walk below - instead of its own speed span from a clock the heartbeat moved.
		const int coopPendingTicks = _game->getCoopMod()->coopClientPendingGeoTicks();
		if (coopPendingTicks >= 0)
			timeSpan = coopPendingTicks;

	}

	// Shared and the rewritten Separate campaign both use one
	// host-authoritative world. A client only displays host snapshots and must
	// never advance craft movement, events, research or economy on its own. This
	// is deliberately outside getCoopStatic(): losing the host must keep the
	// remaining host-derived world frozen until it is discarded or reconnected.
	if (_game->getCoopMod()->isCampaignReplica())
		timeSpan = 0;

	if (_harnessClockSteps) // coop: harnessClockSteps() asks, and no step runs
	{
		*_harnessClockSteps = timeSpan;
		return;
	}

	const bool coopPausedIn = _pause; // coop
	for (int i = 0; i < timeSpan && !_pause; ++i)
	{
		TimeTrigger trigger;
		trigger = _game->getSavedGame()->getTime()->advance();
		_game->getCoopMod()->coopGeoTickDone(); // coop: the host counts its ticks; a SEPARATE client, the host ticks it ran
		switch (trigger)
		{
		case TIME_1MONTH:
			time1Month();
			FALLTHROUGH;
		case TIME_1DAY:
			time1Day();
			FALLTHROUGH;
		case TIME_1HOUR:
			time1Hour();
			FALLTHROUGH;
		case TIME_30MIN:
			time30Minutes();
			FALLTHROUGH;
		case TIME_10MIN:
			time10Minutes();
			FALLTHROUGH;
		case TIME_5SEC:
			time5Seconds();
		}
	}

	// coop: the popup hold ends with the first step that ran with no popup in the way (there a SEPARATE client
	// walks the host ticks it missed)
	if (!coopPausedIn && _popups.empty())
		_coopPopupHold = false;

	_pause = !_dogfightsToBeStarted.empty() || _zoomInEffectTimer->isRunning() || _zoomOutEffectTimer->isRunning();

	timeDisplay();
	_globe->draw();
}

/**
 * Update list of active crafts.
 * @return Const pointer to updated list.
 */
const std::vector<Craft*>* GeoscapeState::updateActiveCrafts()
{
	_activeCrafts.clear();
	for (auto* xbase : *_game->getSavedGame()->getBases())
	{
		for (auto* xcraft : *xbase->getCrafts())
		{
			if (xcraft->getStatus() == "STR_OUT" && !xcraft->isDestroyed())
			{
				_activeCrafts.push_back(xcraft);
			}
		}
	}
	return &_activeCrafts;
}

/**
 * Takes care of any game logic that has to
 * run every game second, like craft movement.
 */
void GeoscapeState::time5Seconds()
{

	// Replica simulation freeze. In SHARED only the host runs world
	// simulation; a replica's clock still advances (from the host "time" packet,
	// applied in updateCoopTask) and its globe still draws, but every timeXxx
	// handler that MUTATES world state must not run its body on a replica. The
	// results arrive as host broadcasts instead:
	//   time5Seconds  -> craft/UFO movement, dogfight spawns, mission spawns, base
	//                    defense (RNG, host-authoritative). Positions the replica
	//                    must still SEE ride the SHARED position snapshot
	//                    (target_positions, shared:true) applied in connectionTCP.
	//   time10Minutes -> fuel burn, base/HK detection, alien-base hunt missions.
	//   time30Minutes -> alien-mission countdowns, UFO detection, mission-site
	//                    processing, geoscape events.
	//   time1Hour     -> craft repair/rearm/refuel, transfer arrival (-> broadcast
	//                    transfer_arrived), production step (-> prod_done).
	//   time1Day      -> facility build (-> fac_done), research step (-> research
	//                    complete broadcast), soldier recovery/training (-> day_tick),
	//                    autosave (a replica never writes to disk).
	//   time1Month/   -> monthly funding settle -> replica adopts host funds/tails
	//   time1MonthCoop   from the extended monthly_report (NOT frozen: it IS the
	//                    replica's monthly apply path).
	if (_game->getCoopMod()->isCampaignReplica())
		return;

	// If in "slow mode", handle UFO hunting and escorting logic every 5 seconds, not only every 10 minutes
	if ((_timeSpeed == _btn5Secs || _timeSpeed == _btn1Min) && _game->getMod()->getHunterKillerFastRetarget())
	{
		ufoHuntingAndEscorting();
	}

	// coop
	auto bases = _game->getSavedGame()->getBases();
	const bool noNonCoopBases = std::none_of(bases->begin(), bases->end(),
											 [](const Base* b)
											 {
												 return b && !b->_isForeignBase;
											 });

	// Game over if there are no more bases. Separate is one world holding every
	// player's bases: the campaign is lost only when no player has a base left.
	// The host judges it; the lose cutscene carries the ending to the client.
	const bool separateWorld = _game->getCoopMod()->isSeparateCampaign();
	// coop: a host that plays the aliens has no base while it waits for the X-COM player's first one.
	if ((_game->getSavedGame()->getBases()->empty() && !CoopSide::waitingForFirstXcomBase(_game->getSavedGame())) || (!separateWorld && noNonCoopBases && _game->getCoopMod()->getCoopGamemode() != 2 && _game->getCoopMod()->getCoopGamemode() != 3))
	{
		_game->getSavedGame()->setEnding(END_LOSE);
	}
	if (_game->getSavedGame()->getEnding() == END_LOSE)
	{
		// coop: one lose cutscene per machine. Pushing it does not stop the walk, so the later steps of the same
		// frame come back here.
		if (_game->getCoopMod()->getCoopStatic() && _coopLossCutscenePushed)
			return;
		_coopLossCutscenePushed = true;
		_game->pushState(new CutsceneState(_game->getMod()->getLoseDefeatCutscene()));
		if (_game->getSavedGame()->isIronman())
		{
			_game->pushState(new SaveGameState(OPT_GEOSCAPE, SAVE_IRONMAN, _palette));
		}
		return;
	}

	auto* activeCrafts = updateActiveCrafts();

	// Handle UFO logic
	bool ufoIsAttacking = false;
	for (auto* ufo : *_game->getSavedGame()->getUfos())
	{
		switch (ufo->getStatus())
		{
		case Ufo::FLYING:
			ufo->think();
			if (ufo->reachedDestination() && !ufo->isEscorting())
			{
				Craft* c = dynamic_cast<Craft*>(ufo->getDestination());
				if (c != 0 && !c->isDestroyed() && ufo->isHunting())
				{
					// Check if some other HK already attacked before us (at the very same moment)
					int hkDogfights = 0;
					for (auto* f : _dogfights) if (f->isUfoAttacking()) { hkDogfights++; }
					for (auto* g : _dogfightsToBeStarted) if (g->isUfoAttacking()) { hkDogfights++; }

					// If yes, wait... not more than 1 HK interception allowed at a time.
					if (hkDogfights >= 1)
					{
						continue;
					}

					// If not, interrupt all other (regular) interceptions to prevent a dead-lock (and other possible side effects)
					for (auto* f : _dogfights) if (f->getCraft()) { f->getCraft()->setInDogfight(false); f->getCraft()->setInterceptionOrder(0); }
					for (auto* g : _dogfightsToBeStarted) if (g->getCraft()) { g->getCraft()->setInDogfight(false); g->getCraft()->setInterceptionOrder(0); }
					Collections::deleteAll(_dogfights);
					Collections::deleteAll(_dogfightsToBeStarted);
					_minimizedDogfights = 0;

					// Start the dogfight
					{
						// Main target
						_dogfightsToBeStarted.push_back(new DogfightState(this, c, ufo, true));

						// Start fighting escorts and other craft as well (if they are in escort range)
						if (_game->getMod()->getEscortsJoinFightAgainstHK())
						{
							int secondaryTargets = 0;
							for (auto* craft : *activeCrafts)
							{
								if (!craft->isIgnoredByHK() && craft != c)
								{
									// craft is close enough and has at least one loaded weapon
									if (craft->getNumWeapons(true) > 0 && craft->getDistance(c) < Nautical(_game->getMod()->getEscortRange()))
									{
										// only up to 4 dogfights = 1 main + 3 secondary
										if (secondaryTargets < 3)
										{
											// Note: push_front() is used so that main target is attacked first
											_dogfightsToBeStarted.push_front(new DogfightState(this, craft, ufo, true));
											secondaryTargets++;
										}
									}
								}
							}
						}

						if (!_dogfightStartTimer->isRunning())
						{
							_pause = true;
							timerReset();
							if (SeparateEcon::ownsCraft(_game, c))
								_globe->center(c->getLongitude(), c->getLatitude());
							startDogfight();
							_dogfightStartTimer->start();
						}
						if (SeparateEcon::ownsCraft(_game, c))
							_game->getMod()->playMusic("GMINTER");

						// Don't process certain craft logic (moving and reaching destination)
						ufoIsAttacking = true;
					}
					// Don't handle other logic for this UFO, just continue with the next one
					continue;
				}

				size_t count = _game->getSavedGame()->getMissionSites()->size();
				AlienMission *mission = ufo->getMission();
				bool detected = ufo->getDetected();
				mission->ufoReachedWaypoint(*ufo, *_game, *_globe);
				if (Options::oxceUfoLandingAlert && ufo->getStatus() == Ufo::LANDED && ufo->getDetected() && ufo->getLandId() != 0)
				{
					std::string msg = tr("STR_UFO_HAS_LANDED").arg(ufo->getName(_game->getLanguage()));
					popup(new CraftErrorState(this, msg, true, ufo));
					SharedEcon::hostAlertText(_game, "CraftErrorState", SharedEcon::textKey("STR_UFO_HAS_LANDED", {SharedEcon::textName(_game, ufo)})); // coop
				}
				if (detected != ufo->getDetected() && !ufo->getFollowers()->empty())
				{
					// coop
					if (!(ufo->getTrajectory().getID() == UfoTrajectory::RETALIATION_ASSAULT_RUN && ufo->getStatus() == Ufo::LANDED) && ufo->_coop == false)
					{
						popup(new UfoLostState(ufo->getName(_game->getLanguage())));
						SharedEcon::hostAlertText(_game, "UfoLostState", SharedEcon::textName(_game, ufo)); // coop
					}
				
				}
				if (count < _game->getSavedGame()->getMissionSites()->size())
				{
					MissionSite *site = _game->getSavedGame()->getMissionSites()->back();
					site->setDetected(true);
					popup(new MissionDetectedState(site, this));
				}
				// If UFO was destroyed, don't spawn missions
				if (ufo->getStatus() == Ufo::DESTROYED)
					return;

				// coop
				if (ufo->getCoop() == true)
					return;

				if (Base *base = dynamic_cast<Base*>(ufo->getDestination()))
				{
					mission->setWaveCountdown(30 * (RNG::generate(0, 400) + 48));
					ufo->setDestination(0);
					base->setupDefenses(mission);
					timerReset();
					// SHARED: the base under attack is the ONE shared base, but only the
					// host's sim reaches this handler, so tell every other seat. The
					// turret sequence itself stays host-only ON PURPOSE: its OK handler
					// runs handleBaseDefense + retaliation-mission RNG, so a replica copy
					// would double-apply the consequences. The client gets the alert, and
					// then the outcome - the battle (battlehost), base_damaged, or
					// base_destroyed - through its own replicated path.
					// In a PvP campaign on one world both players see the base-defence window, titled with the
					// same words, so there the alert is sent only when the window does not open.
					const bool windowOpens = !base->getDefenses()->empty() && !ufo->getMission()->getRules().ignoreBaseDefenses();
					if (!windowOpens || !SeparateEcon::baseDefenseShared(_game))
						SharedEcon::hostAlertText(_game, "CraftErrorState", // coop
							SharedEcon::textKey("STR_BASE_UNDER_ATTACK", {SharedEcon::textLiteral(base->getName())}), base); // coop
					if (windowOpens)
					{
						bool instaHyper = ufo->getRules()->isInstaHyper() || mission->getRules().isInstaHyper();
						popup(new BaseDefenseState(base, ufo, this, instaHyper, SeparateEcon::baseDefenseShared(_game)));
						return; // don't allow multiple simultaneous attacks in the same game tick
					}
					else
					{
						handleBaseDefense(base, ufo);
						return;
					}
				}
				
			}
			// Init UFO shields
			if (ufo->getShield() == -1)
			{
				ufo->setShield(ufo->getCraftStats().shieldCapacity);
			}
			// Recharge UFO shields
			else if (ufo->getShield() < ufo->getCraftStats().shieldCapacity)
			{
				int shieldRechargeInGeoscape = ufo->getCraftStats().shieldRechargeInGeoscape;
				if (shieldRechargeInGeoscape == -1)
				{
					ufo->setShield(ufo->getCraftStats().shieldCapacity);
				}
				else if (shieldRechargeInGeoscape > 0)
				{
					int total = shieldRechargeInGeoscape / 100;
					if (RNG::percent(shieldRechargeInGeoscape % 100))
						total++;
					ufo->setShield(ufo->getShield() + total);
				}
			}
			break;
		case Ufo::LANDED:
			ufo->think();
			if (ufo->getSecondsRemaining() == 0)
			{
				AlienMission *mission = ufo->getMission();
				bool detected = ufo->getDetected();
				mission->ufoLifting(*ufo, *_game->getSavedGame());
				// coop
				if (detected != ufo->getDetected() && !ufo->getFollowers()->empty() && ufo->_coop == false)
				{
					popup(new UfoLostState(ufo->getName(_game->getLanguage())));
					SharedEcon::hostAlertText(_game, "UfoLostState", SharedEcon::textName(_game, ufo)); // coop
				}
			}
			break;
		case Ufo::CRASHED:
			ufo->think();
			if (ufo->getSecondsRemaining() == 0)
			{
				ufo->setDetected(false);
				ufo->setStatus(Ufo::DESTROYED);
			}
			break;
		case Ufo::DESTROYED:
		case Ufo::IGNORE_ME:
			// Nothing to do
			break;
		}
	}

	// Handle craft logic
	for (auto* xbase : *_game->getSavedGame()->getBases())
	{
		for (auto craftIt = xbase->getCrafts()->begin(); craftIt != xbase->getCrafts()->end();)
		{
			Craft* xcraft = (*craftIt);
			if (xcraft->isDestroyed())
			{

				// coop
				if (!_game->getCoopMod()->getCoopStatic() || _game->getCoopMod()->getServerOwner())
				{
					for (auto* country : *_game->getSavedGame()->getCountries())
					{
						if (country->getRules()->insideCountry(xcraft->getLongitude(), xcraft->getLatitude()))
						{
							country->addActivityXcom(-xcraft->getRules()->getScore());
							break;
						}
					}
					for (auto* region : *_game->getSavedGame()->getRegions())
					{
						if (region->getRules()->insideRegion(xcraft->getLongitude(), xcraft->getLatitude()))
						{
							region->addActivityXcom(-xcraft->getRules()->getScore());
							break;
						}
					}
				}

				const Json::Value h18bCrew = SharedEcon::craftLostMark(_game, xbase, xcraft); // coop: the crew aboard before vanilla's evacuation
				//if (_ufoIsAttacking)
				{
					// Note: this was moved from DogfightState.cpp, as it was not 100% reliable there
					xcraft->evacuateCrew(_game->getMod());
				}
				// if a transport craft has been shot down, kill all the soldiers on board.
				if (xcraft->getRules()->getMaxUnitsLimit() > 0)
				{
					for (auto soldierIt = xbase->getSoldiers()->begin(); soldierIt != xbase->getSoldiers()->end();)
					{
						Soldier* soldier = (*soldierIt);
						if (soldier->getCraft() == xcraft)
						{
							soldierIt = _game->getSavedGame()->killSoldier(true, soldier);
						}
						else
						{
							++soldierIt;
						}
					}
				}
				_game->getSavedGame()->increaseCraftLostDogfight(); // coop: counted before hostCraftLost, which carries the new total
				SharedEcon::hostCraftLost(_game, xbase, xcraft, h18bCrew); // coop: the replica mirrors the lost craft and its crew
				_game->getSavedGame()->stopHuntingXcomCraft(xcraft); // craft destroyed in dogfight
				Craft *craft = *craftIt;
				craftIt = xbase->removeCraft(craft, false);
				delete craft;
				continue;
			}
			if (xcraft->getDestination() != 0)
			{
				Ufo* u = dynamic_cast<Ufo*>(xcraft->getDestination());
				if (u != 0)
				{
					// A skirmish/New-Battle UFO has monthsPassed==-1
					// and NO trajectory (Ufo::load skips the mission+trajectory block for -1), so
					// this campaign-only craft-chase block must not deref u->getTrajectory() on it.
					if (!u->getDetected() && _game->getSavedGame()->getMonthsPassed() != -1)
					{
						if (u->getTrajectory().getID() == UfoTrajectory::RETALIATION_ASSAULT_RUN && (u->getStatus() == Ufo::LANDED || u->getStatus() == Ufo::DESTROYED))
						{
							xcraft->returnToBase();
						}
						else
						{
							Waypoint *w = new Waypoint();
							w->setLongitude(u->getLongitude());
							w->setLatitude(u->getLatitude());
							w->setId(u->getId());
							xcraft->setDestination(0);
							if (SeparateEcon::ownsCraft(_game, xcraft))
								popup(new GeoscapeCraftState(xcraft, _globe, w, false));
							else // coop: Separate asks the craft's owner, on the owner's machine
							{
								SharedEcon::hostAskLostUfoCraft(_game, xcraft, w);
								delete w;
								craftWindowSent();
							}
						}
					}
					if (u->getStatus() == Ufo::LANDED && xcraft->isInDogfight())
					{
						xcraft->setInDogfight(false);
					}
					else if (u->getStatus() == Ufo::DESTROYED || u->getStatus() == Ufo::IGNORE_ME)
					{
						xcraft->returnToBase();
					}
				}
				else
				{
					if (xcraft->isInDogfight())
					{
						xcraft->setInDogfight(false);
					}
				}
			}

			if (!ufoIsAttacking)
			{
				bool returnedToBase = xcraft->think();
				if (returnedToBase)
				{
					_game->getSavedGame()->stopHuntingXcomCraft(xcraft); // hiding in the base is good enough, obviously
				}
			}

			// Handle craft shield recharge
			if (!ufoIsAttacking && xcraft->getShield() < xcraft->getCraftStats().shieldCapacity)
			{
				int shieldRechargeInGeoscape = xcraft->getCraftStats().shieldRechargeInGeoscape;
				if (shieldRechargeInGeoscape == -1)
				{
					xcraft->setShield(xcraft->getCraftStats().shieldCapacity);
				}
				else if (shieldRechargeInGeoscape > 0)
				{
					int total = xcraft->getCraftStats().shieldRechargeInGeoscape / 100;
					if (RNG::percent(xcraft->getCraftStats().shieldRechargeInGeoscape % 100))
						total++;
					xcraft->setShield(xcraft->getShield() + total);
				}
			}

			if (!ufoIsAttacking && xcraft->reachedDestination())
			{
				bool suppressLanding = Options::oxceGeoSuppressLandingWithoutEquipment && xcraft->getItems()->empty();
				Ufo* u = dynamic_cast<Ufo*>(xcraft->getDestination());
				Waypoint *w = dynamic_cast<Waypoint*>(xcraft->getDestination());
				MissionSite* m = dynamic_cast<MissionSite*>(xcraft->getDestination());
				AlienBase* b = dynamic_cast<AlienBase*>(xcraft->getDestination());
				Craft* x = dynamic_cast<Craft*>(xcraft->getDestination());
				if (u != 0)
				{
					switch (u->getStatus())
					{
					case Ufo::FLYING:
						// SHARED: the initiator model is gone. The host simulates
						// EVERY dogfight (it is the sole geoscape sim), so a craft that any
						// seat commanded and that reaches a flying UFO falls straight through
						// to the vanilla path below - the host opens its own DogfightState and
						// df_open/df_state replicate it to every player: there
						// is no exclusive "flyer" to route to.
						// Not more than 4 interceptions at a time... but hunter-killers are always allowed
						if (!u->isHunterKiller() && dogfightsBeside(xcraft) >= 4)
						{
							++craftIt;
							continue;
						}
						// Can we actually fight it
						if (!xcraft->isInDogfight() && u->getSpeed() <= xcraft->getCraftStats().speedMax)
						{
							if (u->isHunterKiller())
							{
								// Check if some other HK already attacked before us (at the very same moment)
								int hkDogfights = 0;
								for (auto* f : _dogfights) if (f->isUfoAttacking()) { hkDogfights++; }
								for (auto* g : _dogfightsToBeStarted) if (g->isUfoAttacking()) { hkDogfights++; }

								// If yes, wait... not more than 1 HK interception allowed at a time.
								if (hkDogfights >= 1)
								{
									++craftIt;
									continue;
								}

								// If not, interrupt all other (regular) interceptions to prevent a dead-lock (and other possible side effects)
								for (auto* f : _dogfights) if (f->getCraft()) { f->getCraft()->setInDogfight(false); f->getCraft()->setInterceptionOrder(0); }
								for (auto* g : _dogfightsToBeStarted) if (g->getCraft()) { g->getCraft()->setInDogfight(false); g->getCraft()->setInterceptionOrder(0); }
								Collections::deleteAll(_dogfights);
								Collections::deleteAll(_dogfightsToBeStarted);
								_minimizedDogfights = 0;

								// Don't process certain craft logic (moving and reaching destination)
								ufoIsAttacking = true;
							}

							// Main target
							DogfightState* dogfight = new DogfightState(this, xcraft, u, u->isHunterKiller());
							_dogfightsToBeStarted.push_back(dogfight);

							if (u->isHunterKiller() && _game->getMod()->getEscortsJoinFightAgainstHK())
							{
								// Start fighting escorts and other craft as well (if they are in escort range)
								int secondaryTargets = 0;
								for (auto* craft : *activeCrafts)
								{
									if (!craft->isIgnoredByHK() && craft != xcraft)
									{
										// craft is close enough and has at least one loaded weapon
										if (craft->getNumWeapons(true) > 0 && craft->getDistance(xcraft) < Nautical(_game->getMod()->getEscortRange()))
										{
											// only up to 4 dogfights = 1 main + 3 secondary
											if (secondaryTargets < 3)
											{
												// Note: push_front() is used so that main target is attacked first
												_dogfightsToBeStarted.push_front(new DogfightState(this, craft, u, u->isHunterKiller()));
												secondaryTargets++;
											}
										}
									}
								}
							}

							// Ignore these restrictions when fighting against a HK, otherwise it's very easy to avoid being attacked
							if (!u->isHunterKiller())
							{
								if (xcraft->getRules()->isWaterOnly() && u->getAltitudeInt() > xcraft->getRules()->getMaxAltitude())
								{
									if (dogfight->isLocallyVisible())
										popup(new DogfightErrorState(xcraft, tr("STR_UNABLE_TO_ENGAGE_DEPTH")));
									SharedEcon::hostAlertText(_game, "DogfightErrorState", SharedEcon::textKey("STR_UNABLE_TO_ENGAGE_DEPTH"), nullptr, xcraft->getId(), xcraft->getRules()->getType()); // coop
									dogfight->setMinimized(true);
									dogfight->setWaitForAltitude(true);
								}
								else if (xcraft->getRules()->isWaterOnly() && !_globe->insideLand(xcraft->getLongitude(), xcraft->getLatitude()))
								{
									if (dogfight->isLocallyVisible())
										popup(new DogfightErrorState(xcraft, tr("STR_UNABLE_TO_ENGAGE_AIRBORNE")));
									SharedEcon::hostAlertText(_game, "DogfightErrorState", SharedEcon::textKey("STR_UNABLE_TO_ENGAGE_AIRBORNE"), nullptr, xcraft->getId(), xcraft->getRules()->getType()); // coop
									dogfight->setMinimized(true);
									dogfight->setWaitForPoly(true);
								}
							}

							if (!_dogfightStartTimer->isRunning())
							{
								_pause = true;
								timerReset();
								if (dogfight->isLocallyVisible())
									_globe->center(xcraft->getLongitude(), xcraft->getLatitude());
								startDogfight();
								_dogfightStartTimer->start();
							}
							if (dogfight->isLocallyVisible())
								_game->getMod()->playMusic("GMINTER");
						}
						break;
					case Ufo::LANDED:
					case Ufo::CRASHED:
					case Ufo::DESTROYED: // Just before expiration
						if (xcraft->getNumTotalUnits() > 0 && xcraft->getRules()->getAllowLanding() && !suppressLanding)
						{
							if (!xcraft->isInDogfight())
							{
								// look up polygons texture
								int texture, shade;
								_globe->getPolygonTextureAndShade(u->getLongitude(), u->getLatitude(), &texture, &shade);
								timerReset();
								Texture* globeTexture = _game->getMod()->getGlobe()->getTexture(texture);
								// Landing broker: if another seat commanded this craft, ASK THAT
								// SEAT instead of popping the dialog here. Battle authority does not move.
								if (!brokerSharedLanding(xcraft, globeTexture, globeTexture, shade))
									popup(new ConfirmLandingState(xcraft, globeTexture, globeTexture, shade));
							}
						}
						else if (u->getStatus() != Ufo::LANDED)
						{
							xcraft->returnToBase();
						}
						break;
					case Ufo::IGNORE_ME:
						break;
					}
				}
				else if (w != 0)
				{
					// Separate: the craft owner gets the prompt (a client craft's
					// owner receives it through patrol_prompt below).
					if (!xcraft->getIsAutoPatrolling() && SeparateEcon::ownsCraft(_game, xcraft))
					{
						popup(new CraftPatrolState(xcraft, _globe));
					}
					// SHARED: the host runs the only geoscape sim, so the clients' frozen
					// time5Seconds never reaches this arrival handler - alert them so they
					// pop the same popup and clear the stale destination line + waypoint
					// marker (Bug: the "reached destination" alert and marker cleanup never
					// reached the clients). Redirect rides the existing craft_order lane.
					if ((_game->getCoopMod()->isSharedCampaign() || _game->getCoopMod()->isSeparateCampaign()) && _game->getCoopMod()->getServerOwner())
					{
						SharedEcon::hostPatrolPrompt(_game, xcraft);
						if (!xcraft->getIsAutoPatrolling() && !SeparateEcon::ownsCraft(_game, xcraft))
							craftWindowSent();
					}
					xcraft->setDestination(0);
				}
				else if (m != 0)
				{
					if (xcraft->getNumTotalUnits() > 0 && xcraft->getRules()->getAllowLanding() && !suppressLanding)
					{
						// look up polygons texture
						int texture, shade;
						_globe->getPolygonTextureAndShade(m->getLongitude(), m->getLatitude(), &texture, &shade);
						timerReset();
						Texture* globeTexture = _game->getMod()->getGlobe()->getTexture(texture);
						if (globeTexture->isCosmeticOcean())
						{
							// Unlike xcom bases, alien bases and ufo crash/land sites, mission sites can actually happen on ocean (=non-polygon part of the globe)
							// e.g. TFTD surface attacks
							// For backwards-compatibility, let's use texture = -1 instead of any cosmetic ocean texture
							globeTexture = _game->getMod()->getGlobe()->getTexture(-1);
						}
						Texture* missionTexture = _game->getMod()->getGlobe()->getTexture(m->getTexture());
						if (!missionTexture)
						{
							missionTexture = globeTexture;
						}
						// Landing broker: if another seat commanded this craft, ASK THAT
						// SEAT instead of popping the dialog here. Battle authority does not move.
						if (!brokerSharedLanding(xcraft, missionTexture, globeTexture, shade))
							popup(new ConfirmLandingState(xcraft, missionTexture, globeTexture, shade));
					}
					else
					{
						xcraft->returnToBase();
					}
				}
				else if (b != 0)
				{
					if (b->isDiscovered())
					{
						if (xcraft->getNumTotalUnits() > 0 && xcraft->getRules()->getAllowLanding() && !suppressLanding)
						{
							int texture, shade;
							_globe->getPolygonTextureAndShade(b->getLongitude(), b->getLatitude(), &texture, &shade);
							timerReset();
							Texture* globeTexture = _game->getMod()->getGlobe()->getTexture(texture);
							// Landing broker: if another seat commanded this craft, ASK THAT
							// SEAT instead of popping the dialog here. Battle authority does not move.
							if (!brokerSharedLanding(xcraft, globeTexture, globeTexture, shade))
								popup(new ConfirmLandingState(xcraft, globeTexture, globeTexture, shade));
						}
						else
						{
							xcraft->returnToBase();
						}
					}
				}
				else if (x != 0)
				{
					if (x->getStatus() != "STR_OUT" || x->isDestroyed())
					{
						xcraft->returnToBase();
					}
				}
			}
			 ++craftIt;
		}
	}

	// Clean up dead UFOs and end dogfights which were minimized.
	Collections::deleteIf(*_game->getSavedGame()->getUfos(), _game->getSavedGame()->getUfos()->size(),
		[&](Ufo* ufo)
		{
			if (ufo->getStatus() == Ufo::DESTROYED)
			{
				Collections::deleteIf(_dogfights, _dogfights.size(),
					[&](DogfightState* dogfight)
					{
						return dogfight->getUfo() == ufo;
					}
				);
				return true;
			}
			else
			{
				return false;
			}
		}
	);

	// Check any dogfights waiting to open
	for (auto* dfs : _dogfights)
	{
		if (dfs->isMinimized())
		{
			if ((dfs->getWaitForPoly() && _globe->insideLand(dfs->getUfo()->getLongitude(), dfs->getUfo()->getLatitude())) ||
				(dfs->getWaitForAltitude() && dfs->getUfo()->getAltitudeInt() <= dfs->getCraft()->getRules()->getMaxAltitude()))
			{
				_pause = true; // the USO reached the sea during this interval period, stop the timer and let handleDogfights() take it from there.
				timerReset();
			}
		}
	}

	// Clean up unused waypoints
	Collections::deleteIf(*_game->getSavedGame()->getWaypoints(), _game->getSavedGame()->getWaypoints()->size(),
		[&](Waypoint* way)
		{
			return way->getFollowers()->empty();
		}
	);
}

/**
 * Functor that attempt to detect an XCOM base.
 */
class DetectXCOMBase
{
public:
	/// Create a detector for the given base.
	DetectXCOMBase(const Base &base) : _base(base) { /* Empty by design.  */ }
	/// Attempt detection
	bool operator()(const Ufo *ufo) const;
private:
	const Base &_base;	//!< The target base.
};

/**
 * Only UFOs within detection range of the base have a chance to detect it.
 * @param ufo Pointer to the UFO attempting detection.
 * @return If the base is detected by @a ufo.
 */
bool DetectXCOMBase::operator()(const Ufo *ufo) const
{
	if (ufo->getTrajectoryPoint() <= 1) return false;
	if (ufo->getTrajectory().getZone(ufo->getTrajectoryPoint()) == 5) return false;
	if ((ufo->getMission()->getRules().getObjective() != OBJECTIVE_RETALIATION && !Options::aggressiveRetaliation) ||	// only UFOs on retaliation missions actively scan for bases
		ufo->getTrajectory().getID() == UfoTrajectory::RETALIATION_ASSAULT_RUN || 										// UFOs attacking a base don't detect!
		ufo->isCrashed() ||																								// Crashed UFOs don't detect!
		ufo->getStatus() == Ufo::IGNORE_ME ||
		_base.getDistance(ufo) >= Nautical(ufo->getCraftStats().sightRange))											// UFOs have a detection range of 80 XCOM units. - we use a great circle formula and nautical miles.
	{
		return false;
	}
	return RNG::percent(_base.getDetectionChance());
}

/**
 * Takes care of any game logic that has to
 * run every game ten minutes, like fuel consumption.
 */
void GeoscapeState::time10Minutes()
{

	// Replica simulation freeze (see time5Seconds). Fuel burn, base/HK
	// detection and alien-base hunt-mission generation are host-only.
	if (_game->getCoopMod()->isCampaignReplica())
		return;

	for (auto* xbase : *_game->getSavedGame()->getBases())
	{
		// Fuel consumption for XCOM craft.
		for (auto* xcraft : *xbase->getCrafts())
		{
			if (xcraft->getStatus() == "STR_OUT")
			{
				int escortSpeed = 0;
				{
					Craft *escortee = dynamic_cast<Craft*>(xcraft->getDestination());
					if (escortee != 0)
					{
						if (xcraft->getDistance(escortee) < Nautical(_game->getMod()->getEscortRange()))
						{
							escortSpeed = escortee->getSpeed();
						}
					}
				}
				xcraft->consumeFuel(escortSpeed);
				if (!xcraft->getLowFuel() && xcraft->getFuel() <= xcraft->getFuelLimit())
				{
					xcraft->setLowFuel(true);
					xcraft->returnToBase();
					if (!xcraft->getIsAutoPatrolling())
					{
						// coop: Separate shows the notice to the craft owner only (the relay
						// below reaches a client owner); Shared shows it on every machine.
						if (SeparateEcon::ownsCraft(_game, xcraft))
							popup(new LowFuelState(xcraft, this));
						else
							craftWindowSent(); // coop
						SharedEcon::hostAlert(_game, "LowFuelState", "", nullptr, xcraft->getId(), {}, {}, false,
							Json::Value(), Json::Value(), xcraft->getRules()->getType()); // coop: id + type name the craft
					}
				}

				if (xcraft->getDestination() == 0 && xcraft->getCraftStats().sightRange > 0)
				{
					double range = Nautical(xcraft->getCraftStats().sightRange);
					for (auto* ab : *_game->getSavedGame()->getAlienBases())
					{
						if (xcraft->getDistance(ab) <= range)
						{
							if (RNG::percent(50-(xcraft->getDistance(ab) / range) * 50) && !ab->isDiscovered())
							{
								ab->setDiscovered(true);
							}
						}
					}
				}
			}
		}
	}
	if (Options::aggressiveRetaliation)
	{
		// Detect as many bases as possible.
		for (auto* xbase : *_game->getSavedGame()->getBases())
		{
			// Find a UFO that detected this base, if any.
			auto uu = std::find_if (_game->getSavedGame()->getUfos()->begin(), _game->getSavedGame()->getUfos()->end(), DetectXCOMBase(*xbase));
			if (uu != _game->getSavedGame()->getUfos()->end())
			{
				// Base found
				xbase->setRetaliationTarget(true);
			}
		}
	}
	else
	{
		// Only remember last base in each region.
		std::map<const Region *, Base *> discovered;
		for (auto* xbase : *_game->getSavedGame()->getBases())
		{
			// Find a UFO that detected this base, if any.
			auto uu = std::find_if (_game->getSavedGame()->getUfos()->begin(), _game->getSavedGame()->getUfos()->end(), DetectXCOMBase(*xbase));
			if (uu != _game->getSavedGame()->getUfos()->end())
			{
				discovered[_game->getSavedGame()->locateRegion(*xbase)] = xbase;
			}
		}
		// Now mark the bases as discovered.
		for (auto& pair : discovered)
		{
			pair.second->setRetaliationTarget(true);
		}
	}

	// Handle alien bases detecting xcom craft and generating hunt missions
	baseHunting();

	// Handle UFO re-targeting (i.e. hunting and escorting) logic
	ufoHuntingAndEscorting();
}

void GeoscapeState::ufoHuntingAndEscorting()
{
	auto* activeCrafts = updateActiveCrafts();

	for (auto* ufo : *_game->getSavedGame()->getUfos())
	{
		if (ufo->isHunterKiller() && ufo->getStatus() == Ufo::FLYING)
		{
			// current target and attraction
			int newAttraction = INT_MAX;
			Craft *newTarget = 0;
			Craft *originalTarget = 0;
			if (ufo->isHunting())
			{
				originalTarget = ufo->getTargetedXcomCraft();
			}
			if (originalTarget && !originalTarget->isIgnoredByHK())
			{
				if (ufo->insideRadarRange(originalTarget))
				{
					newTarget = originalTarget;
					newAttraction = newTarget->getHunterKillerAttraction(ufo->getHuntMode());
				}
			}

			// look for more attractive target
			for (auto* craft : *activeCrafts)
			{
				if (!craft->isIgnoredByHK() && !craft->getRules()->isUndetectable())
				{
					int tmpAttraction = craft->getHunterKillerAttraction(ufo->getHuntMode());
					if (tmpAttraction < newAttraction && ufo->insideRadarRange(craft))
					{
						newTarget = craft;
						newAttraction = tmpAttraction;
					}
				}
			}

			if (newTarget)
			{
				if (newTarget != originalTarget)
				{
					// set new target
					ufo->setTargetedXcomCraft(newTarget);
					// TODO: rethink: always reveal the hunting UFO (even outside of radar range?)
					ufo->setDetected(true);
					if (ufo->getId() == 0)
					{
						ufo->setId(_game->getSavedGame()->getId("STR_UFO"));
					}
					// inform the player
					if (ufo->getRules()->getHuntAlertSound() != Mod::NO_SOUND)
					{
						_game->getMod()->getSound("GEO.CAT", ufo->getRules()->getHuntAlertSound())->play();
					}
					if (Options::oxceGeoSuppressRedundantHKAlert && newTarget->getDestination() == ufo)
					{
						// Empty by design
						// If the player sent an interceptor after the HK, the alert is redundant
					}
					else
					{
						std::string msg = tr("STR_UFO_STARTED_HUNTING")
							.arg(ufo->getName(_game->getLanguage()))
							.arg(newTarget->getName(_game->getLanguage()));
						popup(new CraftErrorState(this, msg));
						SharedEcon::hostAlertText(_game, "CraftErrorState", SharedEcon::textKey("STR_UFO_STARTED_HUNTING", {SharedEcon::textName(_game, ufo), SharedEcon::textName(_game, newTarget)})); // coop
					}
				}
			}
			else if (originalTarget)
			{
				// stop hunting
				ufo->resetOriginalDestination(originalTarget);
			}

			// If we are not preoccupied by hunting, let's see if there is still anyone left to escort
			if (ufo->isEscort() && !ufo->isHunting() && !ufo->isEscorting())
			{
				// Find a UFO to escort
				for (auto* ufoToBeEscorted : *_game->getSavedGame()->getUfos())
				{
					// From the same mission
					if (ufoToBeEscorted->getMission()->getId() == ufo->getMission()->getId())
					{
						// But not another hunter-killer, we escort only normal UFOs
						if (!ufoToBeEscorted->isHunterKiller())
						{
							ufo->setEscortedUfo(ufoToBeEscorted);
							break;
						}
					}
				}
			}
		}
	}
}

void GeoscapeState::baseHunting()
{
	auto* activeCrafts = updateActiveCrafts();

	for (auto* ab : *_game->getSavedGame()->getAlienBases())
	{
		if (ab->getDeployment()->getBaseDetectionRange() > 0)
		{
			// Increase counter by 10 minutes
			ab->setMinutesSinceLastHuntMissionGeneration(ab->getMinutesSinceLastHuntMissionGeneration() + 10);

			// Check counter
			if (ab->getMinutesSinceLastHuntMissionGeneration() >= ab->getDeployment()->getHuntMissionMaxFrequency())
			{
				// Look for nearby craft
				bool started = false;
				for (auto* craft : *activeCrafts)
				{
					// Craft is flying (i.e. not in base)
					if (craft->getStatus() == "STR_OUT" && !craft->isDestroyed() && !craft->getRules()->isUndetectable() && !craft->isIgnoredByHK())
					{
						// Craft is close enough and RNG is in our favour
						if (craft->getDistance(ab) < Nautical(ab->getDeployment()->getBaseDetectionRange()) && RNG::percent(ab->getDeployment()->getBaseDetectionChance()))
						{
							// Generate a hunt mission
							const std::string huntMission = ab->getDeployment()->generateHuntMission(_game->getSavedGame()->getMonthsPassed());
							if (_game->getMod()->getAlienMission(huntMission))
							{
								// Spawn hunt mission for this base.
								const RuleAlienMission &rule = *_game->getMod()->getAlienMission(huntMission);
								AlienMission *mission = new AlienMission(rule);
								mission->setRegion(_game->getSavedGame()->locateRegion(*ab)->getRules()->getType(), *_game->getMod());
								mission->setId(_game->getSavedGame()->getId("ALIEN_MISSIONS"));
								if (!ab->getDeployment()->isHuntMissionRaceFromAlienBase() && rule.hasRaceWeights())
								{
									mission->setRace(rule.generateRace(_game->getSavedGame()->getMonthsPassed()));
								}
								else
								{
									mission->setRace(ab->getAlienRace());
								}
								mission->setAlienBase(ab);
								int targetArea = -1;
								if (mission->getRules().getObjective() == OBJECTIVE_SITE)
								{
									int missionZone = mission->getRules().getSpawnZone();
									RuleRegion *regionRules = _game->getMod()->getRegion(mission->getRegion());
									const std::vector<MissionArea> areas = regionRules->getMissionZones().at(missionZone).areas;
									if (!areas.empty())
									{
										targetArea = RNG::generate(0, areas.size() - 1);
									}
								}
								mission->setMissionSiteZoneArea(targetArea);
								mission->start(*_game, *_globe);
								_game->getSavedGame()->getAlienMissions().push_back(mission);

								// Start immediately
								mission->think(*_game, *_globe);

								// Reset counter
								ab->setMinutesSinceLastHuntMissionGeneration(0);
								started = true;
								break;
							}
							else if (huntMission != "")
							{
								throw Exception("Alien Base tried to generate undefined hunt mission: " + huntMission);
							}
						}
					}
					if (started) break;
				}
			}
		}
	}
}

/** @brief Process a MissionSite.
 * This function object will count down towards expiring a MissionSite, and handle expired MissionSites.
 * @param ts Pointer to mission site.
 * @return Has mission site expired?
 */
bool GeoscapeState::processMissionSite(MissionSite *site)
{
	bool removeSite = site->getSecondsRemaining() < 30 * 60;
	if (!removeSite)
	{
		site->setSecondsRemaining(site->getSecondsRemaining() - 30 * 60);
	}
	else
	{
		bool noFollowers = site->getFollowers()->empty();
		if (site->getRules()->despawnEvenIfTargeted())
		{
			for (auto* follower : site->getCraftFollowers())
			{
				follower->returnToBase();
			}
			if (!noFollowers)
			{
				popup(new UfoLostState(site->getName(_game->getLanguage())));
				SharedEcon::hostAlertText(_game, "UfoLostState", SharedEcon::textName(_game, site)); // coop
			}
		}
		else
		{
			removeSite = noFollowers; // CHEEKY EXPLOIT
		}
	}
	if (removeSite)
	{
		const Json::Value h17cMark = SharedEcon::eventMark(_game); // coop: the despawn's research and counters, from here
		// Unlock research defined in alien deployment, if the mission site despawned
		const RuleResearch* research = _game->getMod()->getResearch(site->getDeployment()->getUnlockedResearchOnDespawn());
		const RuleResearch* bonus = nullptr;
		if (_game->getSavedGame()->handleResearchUnlockedByMissions(research, _game->getMod(), site->getDeployment(), &bonus,
			site->getOwnerPlayerName()))
		{
			// coop SEPARATE, shared research: the site lived in this world only; the
			// other player learns the same topic and bonus.
			_game->getCoopMod()->sendResearchSync(research, bonus, research, _game->getSavedGame()->getBases()->front());
			// Separate's one world: the replica applies the host's exact result.
			SeparateEcon::hostMissionResearch(_game, site->getDeployment(), research, bonus,
				site->getOwnerPlayerName());
		}

		// Increase counters
		_game->getSavedGame()->increaseCustomCounter(site->getDeployment()->getCounterDespawn());
		_game->getSavedGame()->increaseCustomCounter(site->getDeployment()->getCounterFailure()); // despawn is also a type of failure
		_game->getSavedGame()->increaseCustomCounter(site->getDeployment()->getCounterAll());
		// Decrease counters
		_game->getSavedGame()->decreaseCustomCounter(site->getDeployment()->getDecreaseCounterDespawn());
		_game->getSavedGame()->decreaseCustomCounter(site->getDeployment()->getDecreaseCounterFailure()); // despawn is also a type of failure
		_game->getSavedGame()->decreaseCustomCounter(site->getDeployment()->getDecreaseCounterAll());
		SharedEcon::hostResearchGrant(_game, h17cMark, "despawn", true); // coop: before the despawn event's geo_event

		// Generate a despawn event
		auto* eventRules = _game->getMod()->getEvent(site->getDeployment()->chooseDespawnEvent());
		bool canSpawn = _game->getSavedGame()->canSpawnInstantEvent(eventRules, site->getOwnerPlayerName());
		if (canSpawn)
		{
			timerReset();
			const Json::Value eventFxMark = SharedEcon::eventMark(_game); // coop: the world before the event's reward
			const std::string eventOwner = site->getOwnerPlayerName();
			GeoscapeEventState* eventState = new GeoscapeEventState(*eventRules, eventOwner);
			const std::string eventResearch = eventState->getResearchName();
			const std::string eventBonus = eventState->getBonusResearchName();
			const GeoscapeEventDisplay eventDisplay = eventState->getDisplay();
			// coop: an event with no owner is X-COM's; the alien player of a PvP campaign on one world is not shown it
			const bool eventShown = (eventOwner.empty() && SeparateEcon::showsHostNotices(_game))
				|| eventOwner == connectionTCP::seatName(connectionTCP::localSeat());
			if (eventShown)
				popup(eventState);
			if (_game->getCoopMod()->isSeparateCampaign())
			{
				SharedEcon::hostResearchGrant(_game, eventFxMark, "event", true); // coop: PvP has one research list
				SeparateEcon::hostGeoscapeEvent(_game, eventRules->getName(),
					eventResearch, eventBonus, eventOwner, &eventDisplay);
			}
			else
				SharedEcon::hostGeoEvent(_game, *eventRules, eventFxMark, eventState); // the reward's result rides geo_event
			if (!eventShown)
				delete eventState;
		}
	}

	int score = removeSite ? site->getDeployment()->getDespawnPenalty() : site->getDeployment()->getPoints();

	// coop
	if ((_game->getCoopMod()->getCoopStatic() && _game->getCoopMod()->getServerOwner() && !site->getCoop()) || !_game->getCoopMod()->getCoopStatic())
	{

		Region* region = _game->getSavedGame()->locateRegion(*site);
		if (region)
		{
			region->addActivityAlien(score);
		}
		for (auto* country : *_game->getSavedGame()->getCountries())
		{
			if (country->getRules()->insideCountry(site->getLongitude(), site->getLatitude()))
			{
				country->addActivityAlien(score);
				break;
			}
		}

	}

	Ufo* ufo = site->getUfo();
	if (removeSite && ufo)
	{
		// "reactivate" the corresponding Ufo
		site->setUfo(nullptr);
		ufo->getMission()->ufoLifting(*ufo, *_game->getSavedGame());
	}

	return removeSite;
}

/**
 * Takes care of any game logic that has to
 * run every game half hour, like UFO detection.
 */
void GeoscapeState::time30Minutes()
{

	// Replica simulation freeze (see time5Seconds). Alien-mission
	// countdowns, UFO detection, mission-site processing and geoscape events are
	// host-only; the replica sees them via snapshots / mirrored popups.
	if (_game->getCoopMod()->isCampaignReplica())
		return;

	// Decrease mission countdowns
	for (auto* am : _game->getSavedGame()->getAlienMissions())
	{
		size_t abCount = _game->getSavedGame()->getAlienBases()->size();

		am->think(*_game, *_globe);

		if (abCount < _game->getSavedGame()->getAlienBases()->size())
		{
			AlienBase* newAlienBase = _game->getSavedGame()->getAlienBases()->back();
			const bool ownedSeparateTarget = _game->getCoopMod()->isSeparateCampaign()
				&& !newAlienBase->getOwnerPlayerName().empty();
			if (!newAlienBase->isDiscovered()
				&& (am->getRules().showAlienBase() || ownedSeparateTarget))
			{
				newAlienBase->setDiscovered(true);
				popup(new AlienBaseState(newAlienBase, this));
				SharedEcon::hostAlienBaseFound(_game, newAlienBase);
			}
		}

		if (am->getRules().getObjective() == OBJECTIVE_RETALIATION && am->isOver())
		{
			for (auto* xcomBase : *_game->getSavedGame()->getBases())
			{
				if (xcomBase->getRetaliationMission() == am)
				{
					xcomBase->setRetaliationMission(nullptr);
				}
			}
		}
	}

	// Remove finished missions
	Collections::deleteIf(
		_game->getSavedGame()->getAlienMissions(),
		[](AlienMission* am)
		{
			return am->isOver();
		}
	);

	// Handle crashed UFOs expiration
	for (auto* ufo : *_game->getSavedGame()->getUfos())
	{
		if (ufo->getStatus() == Ufo::CRASHED)
		{
			if (ufo->getSecondsRemaining() >= 30 * 60)
			{
				ufo->setSecondsRemaining(ufo->getSecondsRemaining() - 30 * 60);
				continue;
			}
			// Marked expired UFOs for removal.
			ufo->setStatus(Ufo::DESTROYED);
		}
	}

	// coop: a refuel item comes out of the stores on the host only; replicas take the change from base_upkeep
	const Json::Value upkeepMark = SharedEcon::upkeepMark(_game);

	// Handle craft maintenance and alien base detection
	for (auto* xbase : *_game->getSavedGame()->getBases())
	{
		for (auto* xcraft : *xbase->getCrafts())
		{
			// coop fix
			if (xcraft->getStatus() == "STR_REFUELLING" && xcraft->coop == false)
			{
				std::string item = xcraft->refuel();

				if (item.empty())
				{
					// notification
					if (xcraft->getStatus() == "STR_READY" && xcraft->getRules()->notifyWhenRefueled())
					{
						std::string msg = tr("STR_CRAFT_IS_READY").arg(xcraft->getName(_game->getLanguage())).arg(xbase->getName());
						if (SeparateEcon::showBaseNotification(_game, xbase)) // coop
							popup(new CraftErrorState(this, msg));
						SharedEcon::hostAlert(_game, "CraftErrorState", msg, xbase, -1, {}, {}, true, Json::Value(), // coop
							SharedEcon::textKey("STR_CRAFT_IS_READY", {SharedEcon::textName(_game, xcraft), SharedEcon::textLiteral(xbase->getName())})); // coop
					}
					// auto-patrol
					if (xcraft->getStatus() == "STR_READY" && xcraft->getRules()->canAutoPatrol())
					{
						if (xcraft->getIsAutoPatrolling())
						{
							Waypoint *w = new Waypoint();
							w->setLongitude(xcraft->getLongitudeAuto());
							w->setLatitude(xcraft->getLatitudeAuto());
							if (w != 0 && w->getId() == 0)
							{
								w->setId(_game->getSavedGame()->getId("STR_WAY_POINT"));
								_game->getSavedGame()->getWaypoints()->push_back(w);
							}
							xcraft->setDestination(w);
							xcraft->setStatus("STR_OUT");
						}
					}
				}
				else
				{
					std::string msg = tr("STR_NOT_ENOUGH_ITEM_TO_REFUEL_CRAFT_AT_BASE")
										.arg(tr(item))
										.arg(xcraft->getName(_game->getLanguage()))
										.arg(xbase->getName());
					if (SeparateEcon::showBaseNotification(_game, xbase)) // coop
						popup(new CraftErrorState(this, msg));
					SharedEcon::hostAlert(_game, "CraftErrorState", msg, xbase, -1, {}, {}, true, Json::Value(), // coop
						SharedEcon::textKey("STR_NOT_ENOUGH_ITEM_TO_REFUEL_CRAFT_AT_BASE", {SharedEcon::textKey(item), SharedEcon::textName(_game, xcraft), SharedEcon::textLiteral(xbase->getName())})); // coop
				}
			}
		}
	}
	SharedEcon::hostUpkeep(_game, upkeepMark); // coop

	// can be updated by previous loop
	auto* activeCrafts = updateActiveCrafts();

	// Handle UFO detection and give aliens points
	for (auto* ufo : *_game->getSavedGame()->getUfos())
	{
		// instant retaliation missions are ignored (UFOs shouldn't be detected)
		if (ufo->getMission()->getRules().getObjective() == OBJECTIVE_INSTANT_RETALIATION)
		{
			continue;
		}

		int points = ufo->getRules()->getMissionScore(); //one point per UFO in-flight per half hour
		switch (ufo->getStatus())
		{
		case Ufo::LANDED:
			points *= 2;
			FALLTHROUGH;
		case Ufo::FLYING:

			// coop
			if ((_game->getCoopMod()->getCoopStatic() && _game->getCoopMod()->getServerOwner() && !ufo->getCoop()) || !_game->getCoopMod()->getCoopStatic())
			{
				// Get area
				for (auto* region : *_game->getSavedGame()->getRegions())
				{
					if (region->getRules()->insideRegion(ufo->getLongitude(), ufo->getLatitude()))
					{
						region->addActivityAlien(points);
						break;
					}
				}
				// Get country
				for (auto* country : *_game->getSavedGame()->getCountries())
				{
					if (country->getRules()->insideCountry(ufo->getLongitude(), ufo->getLatitude()))
					{
						country->addActivityAlien(points);
						break;
					}
				}
			}

			// Detection ufo state
			ufoDetection(ufo, activeCrafts);

			break;
		case Ufo::CRASHED:
		case Ufo::DESTROYED:
		case Ufo::IGNORE_ME:
			break;
		}
	}

	// Processes MissionSites
	Collections::deleteIf(
		*_game->getSavedGame()->getMissionSites(),
		[&](MissionSite* site)
		{
			return processMissionSite(site);
		}
	);

	// Decrease event countdowns and pop up if needed
	// coop SEPARATE: the client's copy of a shared certain event fires when the host's
	// copy does (connectionTCP::coopCertainEventFire), not on its own countdown - the
	// client clock can jump past 30-minute steps when the host time overwrites it.
	const bool holdSharedEvents = _game->getCoopMod()->getCoopStatic() && !_game->getCoopMod()->getServerOwner()
		&& !_game->getCoopMod()->isSharedCampaign() && !_game->getCoopMod()->isSeparateCampaign();
	for (auto* ge : _game->getSavedGame()->getGeoscapeEvents())
	{
		if (ge->isOver())
			continue; // already fired outside this loop (coopCertainEventFire)
		if (holdSharedEvents && ge->isCoopShared() && ge->getSpawnCountdown() <= 30)
			continue; // waits for the host's copy

		ge->think();

		if (ge->isOver())
		{
			fireGeoscapeEvent(ge);
		}
	}

	// Remove finished events
	Collections::deleteIf(
		_game->getSavedGame()->getGeoscapeEvents(),
		[](GeoscapeEvent *ge)
		{
			return ge->isOver();
		}
	);
}

/**
 * Plays a research-completion cutscene.
 * Separate: a win/lose ending is that player's faction finale result. A win
 * completes the faction and, while other factions remain, queues the continuation
 * vote; a loss (or the last faction's win) ends the campaign for every player.
 * A non-ending cutscene plays only for the research owner; the owner's replica
 * plays it from the research_done mirror (SharedEcon::researchDoneApply).
 */
static void playResearchCutscene(Game* game, GeoscapeState* gs, const RuleResearch* topic, Base* base)
{
	if (!topic || topic->getCutscene().empty())
		return;
	SavedGame* saveGame = game->getSavedGame();
	const std::string& cutscene = topic->getCutscene();
	const RuleVideo* videoRule = game->getMod()->getVideo(cutscene, true);
	const bool ending = videoRule->getWinGame() || videoRule->getLoseGame();
	if (!game->getCoopMod()->isSeparateCampaign())
	{
		gs->popup(new CutsceneState(cutscene));
		if (saveGame->getEnding() == END_NONE)
		{
			if (videoRule->getWinGame()) saveGame->setEnding(END_WIN);
			if (videoRule->getLoseGame()) saveGame->setEnding(END_LOSE);
		}
		return;
	}
	if (!ending)
	{
		if (SeparateEcon::showBaseNotification(game, base))
		{
			game->getCoopMod()->allow_cutscene = false; // never mirrored to the other player
			gs->popup(new CutsceneState(cutscene));
		}
		return;
	}
	if (saveGame->getEnding() != END_NONE)
		return;
	const std::string owner = base ? base->getOwnerPlayerName() : std::string();
	if (!SeparateEcon::resolveFactionFinalOutcome(game, owner, videoRule->getWinGame()))
	{
		// This faction won, other factions still play: no ending, offer the vote.
		game->getCoopMod()->queueFactionFinaleVote(owner);
		return;
	}
	// Campaign-wide ending: the same verdict packet a faction finale battle sends.
	game->getCoopMod()->allow_cutscene = false;
	gs->popup(new CutsceneState(cutscene));
	saveGame->setEnding(videoRule->getWinGame() ? END_WIN : END_LOSE);
	if (game->getCoopMod()->getServerOwner())
	{
		game->getCoopMod()->prepareLocalEndingFactionDisplayName();
		game->getCoopMod()->setEndingCutsceneId(cutscene);
		Json::Value endingMsg;
		endingMsg["state"] = "faction_campaign_end";
		endingMsg["cutscene"] = cutscene;
		endingMsg["victory"] = saveGame->getEnding() == END_WIN;
		game->getCoopMod()->sendTCPPacketData(endingMsg.toStyledString());
	}
}

/**
 * Pops up a geoscape event whose time has come, unless its interrupt research is
 * known (or, in PvP, this player is the alien side).
 * @param ge The event, already marked over.
 */
void GeoscapeState::fireGeoscapeEvent(GeoscapeEvent* ge)
{
	bool interrupted = false;
	if (ge->getRules().getInterruptResearch())
	{
		// Private Separate research: the event owner's research (any player's
		// for an event without an owner).
		SavedGame* save = _game->getSavedGame();
		SeparateResearchScope researchScope(save, ge->getOwnerPlayerName());
		if (ge->getOwnerPlayerName().empty() && save->usesSeparatePrivateResearch()
			? save->isResearchedByAnyPlayer(ge->getRules().getInterruptResearch())
			: save->isResearched(ge->getRules().getInterruptResearch(), false))
		{
			interrupted = true;
		}
	}

	if (!interrupted)
	{
		timerReset();
		const Json::Value eventFxMark = SharedEcon::eventMark(_game); // coop: the world before the event's reward
		const std::string eventOwner = ge->getOwnerPlayerName();
		GeoscapeEventState* eventState = new GeoscapeEventState(ge->getRules(), eventOwner, ge->isCoopShared(), nullptr,
			ge->getRewardPlayerName());
		const std::string eventResearch = eventState->getResearchName();
		const std::string eventBonus = eventState->getBonusResearchName();
		const GeoscapeEventDisplay eventDisplay = eventState->getDisplay();
		// coop: an event with no owner is X-COM's; the alien player of a PvP campaign on one world is not shown it
		const bool eventShown = (eventOwner.empty() && SeparateEcon::showsHostNotices(_game))
			|| eventOwner == connectionTCP::seatName(connectionTCP::localSeat());
		if (eventShown)
			popup(eventState);
		if (_game->getCoopMod()->isSeparateCampaign())
		{
			SharedEcon::hostResearchGrant(_game, eventFxMark, "event", true); // coop: PvP has one research list
			SeparateEcon::hostGeoscapeEvent(_game, ge->getRules().getName(),
				eventResearch, eventBonus, eventOwner, &eventDisplay);
		}
		else
			SharedEcon::hostGeoEvent(_game, ge->getRules(), eventFxMark, eventState); // the reward's result rides geo_event
		if (!eventShown)
			delete eventState;
	}

	// coop SEPARATE: the client's copy of a shared event fires with this one
	if (ge->isCoopShared())
	{
		// coop: the host's research pick rides the fire (its window, pushed above); none when this copy showed no window
		const GeoscapeEventState* coopWindow = interrupted || _popups.empty() ? nullptr : dynamic_cast<GeoscapeEventState*>(_popups.back());
		_game->getCoopMod()->sendCertainEventFire(ge, coopWindow != nullptr, coopWindow ? coopWindow->coopResearchPick() : std::pair<std::string, std::string>());
	}
}

/**
 * Logic responsible for detecting ufo and its tracking.
 * @param ufo
 */
void GeoscapeState::ufoDetection(Ufo* ufo, const std::vector<Craft*>* activeCrafts)
{
	auto maskTest = [](UfoDetection value, UfoDetection mask)
	{
		return (value & mask) == mask;
	};
	auto maskBitOr = [](UfoDetection value, UfoDetection mask)
	{
		return (UfoDetection)(value | mask);
	};

	auto detected = DETECTION_NONE;
	auto alreadyTracked = ufo->getDetected();
	auto save = _game->getSavedGame();

	for (auto* base : *_game->getSavedGame()->getBases())
	{
		detected = maskBitOr(detected, base->detect(ufo, save, alreadyTracked));
	}

	for (auto* craft : *activeCrafts)
	{
		detected = maskBitOr(detected, craft->detect(ufo, save, alreadyTracked));
	}

	if (!alreadyTracked)
	{
		if (maskTest(detected, DETECTION_RADAR))
		{
			if (maskTest(detected, DETECTION_HYPERWAVE))
			{
				ufo->setHyperDetected(true);
			}
			ufo->setDetected(true);
			// don't show if player said he doesn't want to see this UFO anymore
			if (!_game->getSavedGame()->isUfoOnIgnoreList(ufo->getId()) && ufo->getCoop() == false && !ufo->getRules()->isNoAlert())
			{
				popup(new UfoDetectedState(ufo, this, true, ufo->getHyperDetected()));
			}
		}
	}
	else
	{
		if (maskTest(detected, DETECTION_HYPERWAVE))
		{
			ufo->setHyperDetected(true);
		}
		// TODO: rethink: hunting UFOs stay visible even outside of radar range?
		if (!maskTest(detected, DETECTION_RADAR) && !ufo->isHunting())
		{
			ufo->setDetected(false);
			ufo->setHyperDetected(false);
			// coop
			if (!ufo->getFollowers()->empty() && ufo->_coop == false)
			{
				popup(new UfoLostState(ufo->getName(_game->getLanguage())));
				SharedEcon::hostAlertText(_game, "UfoLostState", SharedEcon::textName(_game, ufo)); // coop
			}
		}
	}
}

/**
 * Takes care of any game logic that has to
 * run every game hour, like transfers.
 */
void GeoscapeState::time1Hour()
{

	// Replica simulation freeze (see time5Seconds). Craft
	// repair/rearm/refuel, transfer arrival and production steps are host-only;
	// the host mirrors transfer arrivals (transfer_arrived), production
	// completions (prod_done) and the store change of craft and base defense
	// rearm (base_upkeep) to replicas below.
	if (_game->getCoopMod()->isCampaignReplica())
		return;

	// Index of a base in the shared list = the SHARED baseId (stable, the
	// replica holds the same ordered list). Used by the host sim-result broadcasts.
	auto sharedBaseId = [&](Base* b) -> int {
		auto& v = *_game->getSavedGame()->getBases();
		for (size_t i = 0; i < v.size(); ++i) if (v[i] == b) return (int)i;
		return -1;
	};

	// coop: craft and base defense rearm take items from the stores on the host only; replicas take the change from base_upkeep
	const Json::Value upkeepMark = SharedEcon::upkeepMark(_game);

	// Handle craft maintenance
	for (auto* xbase : *_game->getSavedGame()->getBases())
	{
		for (auto* xcraft : *xbase->getCrafts())
		{
			if (xcraft->getStatus() == "STR_REPAIRS")
			{
				xcraft->repair();
			}
			else if (xcraft->getStatus() == "STR_REARMING")
			{
				auto* ammo = xcraft->rearm();
				if (ammo)
				{
					std::string msg = tr("STR_NOT_ENOUGH_ITEM_TO_REARM_CRAFT_AT_BASE")
									   .arg(tr(ammo->getType()))
									   .arg(xcraft->getName(_game->getLanguage()))
									   .arg(xbase->getName());
					if (SeparateEcon::showBaseNotification(_game, xbase))
						popup(new CraftErrorState(this, msg));
					SharedEcon::hostAlert(_game, "CraftErrorState", msg, xbase, -1, {}, {}, true, Json::Value(),
						SharedEcon::textKey("STR_NOT_ENOUGH_ITEM_TO_REARM_CRAFT_AT_BASE", {SharedEcon::textKey(ammo->getType()), SharedEcon::textName(_game, xcraft), SharedEcon::textLiteral(xbase->getName())}));
				}
			}
			if (xcraft->getShieldCapacity() > 0 && xcraft->getStatus() != "STR_OUT")
			{
				// Recharge craft shields in parallel (no wait for repair/rearm/refuel)
				xcraft->setShield(xcraft->getShield() + xcraft->getRules()->getShieldRechargeAtBase());
			}
		}
	}

	// Handle base defenses maintenance
	for (auto* xbase : *_game->getSavedGame()->getBases())
	{
		for (auto* facility : *xbase->getFacilities())
		{
			auto* ammo = facility->rearm();
			if (ammo)
			{
				std::string msg = tr("STR_NOT_ENOUGH_ITEM_TO_REARM_FACILITY_AT_BASE")
					.arg(tr(ammo->getType()))
					.arg(tr(facility->getRules()->getType()))
					.arg(xbase->getName());
				if (SeparateEcon::showBaseNotification(_game, xbase))
					popup(new CraftErrorState(this, msg));
				SharedEcon::hostAlert(_game, "CraftErrorState", msg, xbase, -1, {}, {}, true, Json::Value(),
					SharedEcon::textKey("STR_NOT_ENOUGH_ITEM_TO_REARM_FACILITY_AT_BASE", {SharedEcon::textKey(ammo->getType()), SharedEcon::textKey(facility->getRules()->getType()), SharedEcon::textLiteral(xbase->getName())}));
			}
		}
	}
	SharedEcon::hostUpkeep(_game, upkeepMark); // coop

	// Handle transfers
	bool window = false;
	for (auto* xbase : *_game->getSavedGame()->getBases())
	{
		// Collect transfers that arrive THIS hour so the host can mirror
		// them to replicas (whose transfers show the hours left and never arrive on their own).
		Json::Value arrived(Json::arrayValue);
		for (auto* transfer : *xbase->getTransfers())
		{
			transfer->advance(xbase);
			if (transfer->getHours() <= 0)
			{
				if (!window)
				{
					window = true;
				}
				arrived.append(SharedEcon::arrivedTransfer(transfer));
			}
		}
		SharedEcon::hostTransferArrived(_game, sharedBaseId(xbase), arrived);
	}
	SharedEcon::hostTransfersCounted(_game); // coop: what is ordered from here on counts from this hour
	if (window)
	{
		ItemsArrivingState* ia = new ItemsArrivingState(this);
		Json::Value rowsJson(Json::arrayValue);
		for (const auto& r : ia->getAllRows())
		{
			Json::Value j;
			j["type"] = r.type;
			j["name"] = r.name;
			j["text"] = r.nameKey.empty() ? SharedEcon::textLiteral(r.name) : r.nameId < 0 ? SharedEcon::textKey(r.nameKey) // coop
				: SharedEcon::textKey("STR_CRAFTNAME", {SharedEcon::textKey(r.nameKey), Json::Value(r.nameId)}); // coop
			j["qty"] = r.qty;
			j["base"] = r.base;
			j["baseIdx"] = r.baseIdx;
			j["ownerSeat"] = r.ownerSeat;
			j["ownerPlayerName"] = r.ownerPlayerName;
			rowsJson.append(j);
		}
		if (!rowsJson.empty())
			SharedEcon::hostAlert(_game, "ItemsArrivingState", "", nullptr, -1, {}, {}, false, rowsJson);
		if (ia->getRows().empty()) delete ia;
		else popup(ia);
	}
	// Handle Production
	for (auto* xbase : *_game->getSavedGame()->getBases())
	{
		std::map<Production*, productionProgress_e> toRemove;
		{
			// Separate: unit costs, the money check and sale proceeds belong to
			// the base owner's wallet, not to the host seat's.
			SeparateFundsScope wallet(_game->getSavedGame(),
				SeparateEcon::baseWalletOwner(_game, xbase));
			for (auto* prod : xbase->getProductions())
			{
				const Json::Value fxMark = SharedEcon::productionFxMark(_game, xbase); // coop: the base before this production's hour
				toRemove[prod] = prod->step(xbase, _game->getSavedGame(), _game->getMod(), _game->getLanguage());
				SharedEcon::hostProductionFx(_game, xbase, prod->getRules()->getName(), fxMark); // coop: each unit reaches the replica in the hour it is made
			}
		}
		for (const auto& pair : toRemove)
		{
			if (pair.second > PROGRESS_NOT_COMPLETE)
			{
				if (SeparateEcon::showBaseNotification(_game, xbase))
					popup(new ProductionCompleteState(xbase, tr(pair.first->getRules()->getName()), this, pair.second, pair.first));
				SharedEcon::hostProductionDone(_game, sharedBaseId(xbase), pair.first->getRules()->getName(), pair.second); // coop
				xbase->removeProduction(pair.first);
			}
		}

		if (Options::storageLimitsEnforced)
		{
			if (xbase->storesOverfull())
			{
				if (_game->getCoopMod()->isSeparateCampaign())
				{
					// The host keeps simulating while a remote owner is in SellState.
					// Send/open this overflow only once until the base becomes valid again;
					// otherwise hourly ticks queue duplicate dialogs behind the first one.
					if (_separateStorageAlerts.insert(xbase).second)
					{
						SharedEcon::hostAlert(_game, "SeparateStorageExceeded", "", xbase);
						if (SeparateEcon::showBaseNotification(_game, xbase))
						{
							timerReset();
							popup(new ErrorMessageState(tr("STR_STORAGE_EXCEEDED").arg(xbase->getName()), _palette, _game->getMod()->getInterface("geoscape")->getElement("errorMessage")->color, "BACK13.SCR", _game->getMod()->getInterface("geoscape")->getElement("errorPalette")->color));
							popup(new SellState(xbase, 0));
						}
					}
				}
				else if (SeparateEcon::showBaseNotification(_game, xbase))
				{
					timerReset();
					popup(new ErrorMessageState(tr("STR_STORAGE_EXCEEDED").arg(xbase->getName()), _palette, _game->getMod()->getInterface("geoscape")->getElement("errorMessage")->color, "BACK13.SCR", _game->getMod()->getInterface("geoscape")->getElement("errorPalette")->color));
					popup(new SellState(xbase, 0));
				}
			}
			else
			{
				_separateStorageAlerts.erase(xbase);
			}
			if (!_game->getSavedGame()->getAlienContainmentChecked())
			{
				std::map<int, int> prisonTypes;
				for (const auto& item : *xbase->getStorageItems()->getContents())
				{
					const RuleItem* rule = item.first;
					if (rule->isAlien())
					{
						prisonTypes[rule->getPrisonType()] += 1;
					}
				}
				for (const auto& pair : prisonTypes)
				{
					int prisonType = pair.first;
					if (xbase->getUsedContainment(prisonType) > xbase->getAvailableContainment(prisonType))
					{
						if (!SeparateEcon::showsHostNotices(_game) || !SeparateEcon::showBaseNotification(_game, xbase))
						{
							// coop: the host plays the aliens, or this is the other player's base: the player who owns
							// the base gets the message and the screen
							SharedEcon::hostAlert(_game, "ContainmentExceeded", "", xbase, -1, {}, { prisonType });
							break;
						}
						timerReset();
						popup(new ErrorMessageState(
							trAlt("STR_CONTAINMENT_EXCEEDED", prisonType).arg(xbase->getName()),
							_palette,
							_game->getMod()->getInterface("geoscape")->getElement("errorMessage")->color,
							"BACK01.SCR",
							_game->getMod()->getInterface("geoscape")->getElement("errorPalette")->color));
						popup(new ManageAlienContainmentState(xbase, prisonType, OPT_GEOSCAPE));
						break;
					}
				}
			}
		}
	}
	_game->getSavedGame()->setAlienContainmentChecked(true); // check only once after reload

	bool postpone = false;
	for (auto* msite : *_game->getSavedGame()->getMissionSites())
	{
		if (!msite->getDetected())
		{
			postpone = true;
			msite->setDetected(true);
			if (msite->getSecondsRemaining() < 3600)
			{
				msite->setSecondsRemaining(3600); // minimum 1 hour since detection
			}
			popup(new MissionDetectedState(msite, this));
			break; // only one popup per hour!
		}
	}
	if (postpone)
	{
		for (auto* msite : *_game->getSavedGame()->getMissionSites())
		{
			if (!msite->getDetected())
			{
				msite->setSecondsRemaining(msite->getSecondsRemaining() + 3600); // +1 hour
			}
		}
	}

	updateSlackingIndicator();
}

/**
 * This class will attempt to generate a supply mission for a base.
 * Each alien base has a 6/101 chance to generate a supply mission.
 */
class GenerateSupplyMission
{
public:
	/// Store rules and game data references for later use.
	GenerateSupplyMission(Game &engine, const Globe &globe) : _engine(engine), _globe(globe) { /* Empty by design */ }
	/// Check and spawn mission.
	void operator()(AlienBase *base) const;
private:
	Game &_engine;
	const Globe &_globe;
};

/**
 * Check and create supply mission for the given base.
 * There is a 6/101 chance of the mission spawning.
 * @param base A pointer to the alien base.
 */
void GenerateSupplyMission::operator()(AlienBase *base) const
{
	const Mod &_mod = *_engine.getMod();
	SavedGame &_save = *_engine.getSavedGame();

	std::string missionName = base->getDeployment()->chooseGenMissionType();
	if (_mod.getAlienMission(missionName))
	{
		if (base->getGenMissionCount() < base->getDeployment()->getGenMissionLimit() && RNG::percent(base->getDeployment()->getGenMissionFrequency()))
		{
			//Spawn supply mission for this base.
			const RuleAlienMission &rule = *_mod.getAlienMission(missionName);
			AlienMission *mission = new AlienMission(rule);
			std::string targetRegion;
			if (RNG::percent(rule.getTargetBaseOdds()))
			{
				// 1. target a random xcom base region
				std::vector<std::string> regionsWithXcomBases;
				for (auto* xbase : *_save.getBases())
				{
					regionsWithXcomBases.push_back(_save.locateRegion(*xbase)->getRules()->getType());
				}
				targetRegion = regionsWithXcomBases[RNG::generate(0, regionsWithXcomBases.size() - 1)];
			}
			else if (rule.hasRegionWeights())
			{
				// 2. target one of the defined (weighted) regions
				targetRegion = rule.generateRegion(_save.getMonthsPassed());
			}
			else
			{
				// 3. target the region of the alien base (vanilla default)
				targetRegion = _save.locateRegion(*base)->getRules()->getType();
			}
			mission->setRegion(targetRegion, _mod);
			mission->setId(_save.getId("ALIEN_MISSIONS"));
			if (!base->getDeployment()->isGenMissionRaceFromAlienBase() && rule.hasRaceWeights())
			{
				mission->setRace(rule.generateRace(_save.getMonthsPassed()));
			}
			else
			{
				mission->setRace(base->getAlienRace());
			}
			mission->setAlienBase(base);
			int targetArea = -1;
			if (mission->getRules().getObjective() == OBJECTIVE_SITE)
			{
				int missionZone = mission->getRules().getSpawnZone();
				RuleRegion *regionRules = _mod.getRegion(mission->getRegion());
				const std::vector<MissionArea> areas = regionRules->getMissionZones().at(missionZone).areas;
				if (!areas.empty())
				{
					targetArea = RNG::generate(0, areas.size() - 1);
				}
			}
			mission->setMissionSiteZoneArea(targetArea);
			mission->start(_engine, _globe);
			base->setGenMissionCount(base->getGenMissionCount() + 1); // increase counter, used to check mission limit
			_save.getAlienMissions().push_back(mission);
		}
	}
	else if (!missionName.empty())
	{
		throw Exception("Alien Base tried to generate undefined mission: " + missionName);
	}
}

/**
 * Takes care of any game logic that has to
 * run every game day, like constructions.
 */
void GeoscapeState::time1Day()
{

	// Replica simulation freeze (see time5Seconds). Research/facility/
	// soldier daily progress and the autosave are host-only; the host mirrors
	// research completions, facility completions (fac_done) and soldier recovery
	// (day_tick) to replicas below. A replica NEVER autosaves (it holds no disk save).
	if (_game->getCoopMod()->isCampaignReplica())
		return;

	// coop host: snapshot the soldiers before the day step changes them, so
	// hostDayTick carries every change (kept when time1Month armed it).
	SharedEcon::hostSoldierStepBegin(_game, true);

	_game->getSavedGame()->increaseDaysPassed();

	SavedGame *saveGame = _game->getSavedGame();
	Mod *mod = _game->getMod();
	bool psiStrengthEval = (Options::psiStrengthEval && saveGame->isResearched(mod->getPsiRequirements()));

	// Index of a base in the shared list = the SHARED baseId; used by the
	// host sim-result broadcasts (research/facility/day_tick).
	auto sharedBaseId = [&](Base* b) -> int {
		auto& v = *_game->getSavedGame()->getBases();
		for (size_t i = 0; i < v.size(); ++i) if (v[i] == b) return (int)i;
		return -1;
	};

	auto addResearchDiaryEntryForBase = [&](const RuleResearch* discoveredResearch, DiscoverySourceType sourceType, const Base* sourceBase, const RuleResearch* sourceResearch)
	{
		if (!saveGame->isResearched(discoveredResearch) && !saveGame->isResearchRuleStatusDisabled(discoveredResearch->getName()))
		{
			ResearchDiaryEntry* entry = new ResearchDiaryEntry(discoveredResearch);
			entry->setDate(saveGame->getTime());
			entry->source.type = sourceType;
			if (sourceType == DiscoverySourceType::BASE)
			{
				entry->source.name = sourceBase->getName();
			}
			else // sourceType == DiscoverySourceType::FREE_FROM
			{
				entry->source.research = sourceResearch;
				entry->source.name = sourceResearch->getName();
			}
			saveGame->addResearchDiaryEntry(entry);
		}
	};

	for (auto* xbase : *_game->getSavedGame()->getBases())
	{
		// Private Separate research: every research check for this base is its owner's.
		SeparateResearchScope researchScope(saveGame, xbase->getOwnerPlayerName());
		// Handle facility construction
		std::map<const RuleBaseFacility*, int> finishedFacilities;
		for (auto* facility : *xbase->getFacilities())
		{
			if (facility->getBuildTime() > 0)
			{
				facility->build();
				if (facility->getBuildTime() == 0)
				{
					finishedFacilities[facility->getRules()] += 1;
					// Mirror the completed facility (by grid position) to
					// SHARED replicas, which set its buildTime to 0.
					SharedEcon::hostFacilityDone(_game, sharedBaseId(xbase),
						facility->getX(), facility->getY(), facility->getRules()->getType());
				}
			}
		}
		// Separate: only the base owner gets the completion popup (the owner's
		// replica raises its own from fac_done).
		for (const auto& pair : finishedFacilities)
		{
			if (!SeparateEcon::showBaseNotification(_game, xbase))
				break;
			if (pair.second > 1)
			{
				std::ostringstream ssf;
				ssf << tr(pair.first->getType()) << " (x" << pair.second << ")";
				popup(new ProductionCompleteState(xbase, ssf.str(), this, PROGRESS_CONSTRUCTION));
			}
			else
			{
				popup(new ProductionCompleteState(xbase, tr(pair.first->getType()), this, PROGRESS_CONSTRUCTION));
			}
		}

		// Handle science project
		// 1. gather finished research
		std::vector<ResearchProject*> finished;
		for (auto* proj : xbase->getResearch())
		{
			if (proj->step())
			{
				finished.push_back(proj);
			}
		}
		// 2. remember available research before adding new finished research
		std::vector<RuleResearch*> before;
		if (!finished.empty())
		{
			saveGame->getAvailableResearchProjects(before, mod, xbase);
			for (auto* fp : finished)
			{
				if (fp->getRules()->isRepeatable())
				{
					RuleResearch* nonconst = mod->getResearch(fp->getRules()->getName());
					before.push_back(nonconst);
				}
			}
		}
		const Json::Value h17Mark = SharedEcon::researchFxMark(_game, !finished.empty()); // coop: snapshot before 3a
		// 3. add finished research, including lookups and getonefrees (up to 4x)
		std::vector<const RuleResearch*> topicsToCheck;
		for (auto* project : finished)
		{
			const RuleResearch *bonus = 0;
			const RuleResearch *research = project->getRules();

			// 3a. remove finished research from the base where it was researched
			xbase->removeResearch(project);
			project = nullptr;

			// 3b. the corpse Base::removeResearch kept after an interrogation (same rule, stores untouched here)
			std::string keptCorpse; // coop: mirrored to the replica in research_done
			if (Options::retainCorpses && research->isHoldingNeededItem() && !research->returnItem() && research->destroyItem())
			{
				auto* ruleUnit = mod->getUnit(research->getName(), false); // don't use getNeededItem()
				if (ruleUnit)
				{
					auto* ruleCorpse = ruleUnit->getArmor()->getCorpseGeoscape();
					if (ruleCorpse && ruleCorpse->isRecoverable() && ruleCorpse->isCorpseRecoverable())
					{
						keptCorpse = ruleCorpse->getType();
					}
				}
			}
			// 3bb. add core research to research diary (before the getonefrees)
			addResearchDiaryEntryForBase(research, DiscoverySourceType::BASE, xbase, nullptr);
			if (const RuleResearch* lookupResearch = research->getLookup())
				addResearchDiaryEntryForBase(lookupResearch, DiscoverySourceType::BASE, xbase, nullptr);
			// 3c. handle getonefrees (topic+lookup)
			if ((bonus = saveGame->selectGetOneFree(research, xbase)))
			{
				addResearchDiaryEntryForBase(bonus, DiscoverySourceType::FREE_FROM, nullptr, research);
				saveGame->addFinishedResearch(bonus, mod, xbase);
				if (const RuleResearch* bonusLookup = bonus->getLookup())
				{
					addResearchDiaryEntryForBase(bonusLookup, DiscoverySourceType::FREE_FROM, nullptr, research);
					saveGame->addFinishedResearch(bonusLookup, mod, xbase);
				}
			}
			// 3d. determine and remember if the ufopedia article should pop up again or not
			// Note: because different topics may lead to the same lookup
			const RuleResearch *newResearch = research;
			const RuleResearch *article = research->getLookup() ? research->getLookup() : research;
			if (saveGame->isResearchedForBase(article->getName(), xbase, false))
			{
				newResearch = 0;
			}
			// 3e. handle core research (topic+lookup)
			saveGame->addFinishedResearch(research, mod, xbase);
			if (research->getLookup())
			{
				saveGame->addFinishedResearch(research->getLookup(), mod, xbase);
			}
			// 3e. handle cutscene
			playResearchCutscene(_game, this, research, xbase);
			playResearchCutscene(_game, this, bonus, xbase);
			// 3e. handle research complete popup + ufopedia article popups (topic+bonus)
			// In Separate the host simulates every base, but only the owner should
			// receive that base's completion dialog. The authoritative completion is
			// still mirrored below to the owner's replica.
			if (SeparateEcon::showResearchCompletion(_game, xbase))
				popup(new ResearchCompleteState(newResearch, bonus, research, xbase));
			// Mirror this completion to SHARED replicas. Carry the exact
			// discovered topic + the host-selected getOneFree + the popup topic, so
			// the replica removes the project (freeing scientists) and adds the SAME
			// tech deterministically (no RNG re-roll). The SEPARATE `research` packet
			// that ResearchCompleteState would emit is fenced off in SHARED.
			SharedEcon::hostResearchDone(_game, sharedBaseId(xbase), research->getName(),
				bonus ? bonus->getName() : std::string(),
				newResearch ? newResearch->getName() : std::string(), keptCorpse);
			// 3f. reset timer
			timerReset();
			const bool showLocalResearchAlerts = SeparateEcon::showResearchCompletion(_game, xbase);
			// 3g. warning if weapon is researched before its clip
			if (newResearch)
			{
				RuleItem *item = mod->getItem(newResearch->getName());
				if (item && item->getBattleType() == BT_FIREARM && !item->getPrimaryCompatibleAmmo()->empty())
				{
					RuleManufacture *man = mod->getManufacture(item->getType());
					if (man && !man->getRequirements().empty())
					{
						const auto& req = man->getRequirements();
						const RuleItem *ammo = item->getPrimaryCompatibleAmmo()->front();
						if (std::find_if(req.begin(), req.end(), [&](const RuleResearch* r){ return r->getName() == ammo->getType(); }) != req.end() && !saveGame->isResearched(req, true))
						{
							if (showLocalResearchAlerts)
								popup(new ResearchRequiredState(item));
							SharedEcon::hostAlert(_game, "ResearchRequiredState", item->getType());
						}
					}
				}
			}
			// 3h. inform about new possible research
			std::vector<RuleResearch *> after;
			saveGame->getAvailableResearchProjects(after, mod, xbase);
			std::vector<RuleResearch *> newPossibleResearch;
			saveGame->getNewlyAvailableResearchProjects(before, after, newPossibleResearch);
			if (!newPossibleResearch.empty())
			{
				if (showLocalResearchAlerts)
					popup(new NewPossibleResearchState(xbase, newPossibleResearch));
				SharedEcon::hostAlert(_game, "NewPossibleResearchState", "", xbase, -1, sharedAlertNames(newPossibleResearch));
			}
			// 3i. inform about new possible manufacture, purchase, craft and facilities
			std::vector<RuleManufacture *> newPossibleManufacture;
			saveGame->getDependableManufacture(newPossibleManufacture, research, mod, xbase);
			if (bonus)
			{
				saveGame->getDependableManufacture(newPossibleManufacture, bonus, mod, xbase);
			}
			if (!newPossibleManufacture.empty())
			{
				Collections::sortVector(newPossibleManufacture);
				Collections::sortVectorMakeUnique(newPossibleManufacture);
				if (showLocalResearchAlerts)
					popup(new NewPossibleManufactureState(xbase, newPossibleManufacture));
				SharedEcon::hostAlert(_game, "NewPossibleManufactureState", "", xbase, -1, sharedAlertNames(newPossibleManufacture));
			}
			std::vector<RuleItem *> newPossiblePurchase;
			_game->getSavedGame()->getDependablePurchase(newPossiblePurchase, research, _game->getMod());
			if (bonus)
			{
				_game->getSavedGame()->getDependablePurchase(newPossiblePurchase, bonus, _game->getMod());
			}
			if (!newPossiblePurchase.empty())
			{
				Collections::sortVector(newPossiblePurchase);
				Collections::sortVectorMakeUnique(newPossiblePurchase);
				if (showLocalResearchAlerts)
					popup(new NewPossiblePurchaseState(xbase, newPossiblePurchase));
				SharedEcon::hostAlert(_game, "NewPossiblePurchaseState", "", xbase, -1, sharedAlertNames(newPossiblePurchase));
			}
			std::vector<RuleCraft *> newPossibleCraft;
			_game->getSavedGame()->getDependableCraft(newPossibleCraft, research, _game->getMod());
			if (bonus)
			{
				_game->getSavedGame()->getDependableCraft(newPossibleCraft, bonus, _game->getMod());
			}
			if (!newPossibleCraft.empty())
			{
				Collections::sortVector(newPossibleCraft);
				Collections::sortVectorMakeUnique(newPossibleCraft);
				if (showLocalResearchAlerts)
					popup(new NewPossibleCraftState(xbase, newPossibleCraft));
				SharedEcon::hostAlert(_game, "NewPossibleCraftState", "", xbase, -1, sharedAlertNames(newPossibleCraft));
			}
			std::vector<RuleBaseFacility *> newPossibleFacilities;
			_game->getSavedGame()->getDependableFacilities(newPossibleFacilities, research, _game->getMod());
			if (bonus)
			{
				_game->getSavedGame()->getDependableFacilities(newPossibleFacilities, bonus, _game->getMod());
			}
			if (!newPossibleFacilities.empty())
			{
				Collections::sortVector(newPossibleFacilities);
				Collections::sortVectorMakeUnique(newPossibleFacilities);
				if (showLocalResearchAlerts)
					popup(new NewPossibleFacilityState(xbase, _globe, newPossibleFacilities));
				SharedEcon::hostAlert(_game, "NewPossibleFacilityState", "", xbase, -1, sharedAlertNames(newPossibleFacilities));
			}

			topicsToCheck.push_back(research);
			if (bonus)
			{
				topicsToCheck.push_back(bonus);
			}
		}
		if (!topicsToCheck.empty())
		{
			Collections::sortVector(topicsToCheck);
			Collections::sortVectorMakeUnique(topicsToCheck);
			// Side effects:
			// 1. remove obsolete research projects from all bases
			// 2. handle items spawned by research
			// 3. handle events spawned by research
			const size_t coopEventsBefore = saveGame->getGeoscapeEvents().size(); // coop
			if (_game->getCoopMod()->isSeparateCampaign())
			{
				// coop Separate: the host mirrors the removed projects and the
				// spawned items to the replica (research_effects).
				SharedEcon::hostResearchSideEffects(_game, topicsToCheck, xbase);
			}
			else
			{
				saveGame->handlePrimaryResearchSideEffects(topicsToCheck, _game->getMod(), xbase);
				SharedEcon::hostResearchFx(_game, sharedBaseId(xbase), h17Mark); // coop: corpse, refunds, obsolete projects, spawned items and counters reach the replica
			}
			GeoscapeEventState::coopMarkResearchEvents(_game, coopEventsBefore); // coop: ResearchCompleteState synced these topics, so the other world spawns the same events
		}

		// Handle soldier wounds and martial training
		BaseSumDailyRecovery recovery = xbase->getSumRecoveryPerDay();
		std::vector<Soldier *> trainingFinishedList;
		for (auto* soldier : *xbase->getSoldiers())
		{
			soldier->replenishStats(recovery);

			if (soldier->isInTraining())
			{
				soldier->trainPhys(_game->getMod()->getCustomTrainingFactor());
				soldier->calcStatString(_game->getMod()->getStatStrings(), psiStrengthEval);
				if (soldier->isFullyTrained())
				{
					soldier->setTraining(false);
					trainingFinishedList.push_back(soldier);
				}
			}
			else
			{
				if (soldier->getReturnToTrainingWhenHealed() && !soldier->isWounded())
				{
					if (!soldier->isFullyTrained() && xbase->getFreeTrainingSpace() > 0)
					{
						soldier->setTraining(true);
					}
					// only ever try to return once
					soldier->setReturnToTrainingWhenHealed(false);
				}
			}
		}
		if (!trainingFinishedList.empty())
		{
			if (SeparateEcon::showBaseNotification(_game, xbase))
				popup(new TrainingFinishedState(xbase, trainingFinishedList, false));
			SharedEcon::hostAlert(_game, "TrainingFinishedState", "", xbase, -1, {}, sharedAlertSoldierIds(trainingFinishedList), false);
		}
		// Handle psionic training
		if (xbase->getAvailablePsiLabs() > 0 && Options::anytimePsiTraining)
		{
			std::vector<Soldier*> psiTrainingFinishedList;
			for (auto* s : *xbase->getSoldiers())
			{
				s->trainPsi1Day();
				s->calcStatString(_game->getMod()->getStatStrings(), psiStrengthEval);
				if (s->isInPsiTraining() && s->isFullyPsiTrained())
				{
					s->setPsiTraining(false);
					psiTrainingFinishedList.push_back(s);
				}
			}
			if (!psiTrainingFinishedList.empty())
			{
				if (SeparateEcon::showBaseNotification(_game, xbase))
					popup(new TrainingFinishedState(xbase, psiTrainingFinishedList, true));
				SharedEcon::hostAlert(_game, "TrainingFinishedState", "", xbase, -1, {}, sharedAlertSoldierIds(psiTrainingFinishedList), true);
			}
		}
	}

	// check and remove disabled projects from ongoing research
	const Json::Value projectsBefore = SharedEcon::projectsMark(_game); // coop
	for (auto* xbase : *_game->getSavedGame()->getBases())
	{
		SeparateResearchScope researchScope(saveGame, xbase->getOwnerPlayerName());
		std::vector<ResearchProject*> obsolete;
		for (auto* proj : xbase->getResearch())
		{
			if (_game->getSavedGame()->isResearchRuleStatusDisabled(proj->getRules()->getName()))
			{
				obsolete.push_back(proj);
			}
		}
		for (auto* proj : obsolete)
		{
			xbase->removeResearch(proj);
		}
	}
	SharedEcon::hostProjectsRemoved(_game, projectsBefore); // coop

	// check and interrupt alien missions if necessary (based on discovered research)
	for (auto* am : saveGame->getAlienMissions())
	{
		auto& researchName = am->getRules().getInterruptResearch();
		if (!researchName.empty())
		{
			auto* research = mod->getResearch(researchName, true);
			// Private Separate research: the mission owner's research (any
			// player's for a mission without an owner).
			SeparateResearchScope researchScope(saveGame, am->getOwnerPlayerName());
			if (am->getOwnerPlayerName().empty() && saveGame->usesSeparatePrivateResearch()
				? saveGame->isResearchedByAnyPlayer(researchName)
				: saveGame->isResearched(research, false)) // ignore debug mode
			{
				am->setInterrupted(true);
			}
		}
	}

	// check and self-destruct alien bases if necessary (based on discovered research)
	const Json::Value alienBasesBefore = SharedEcon::alienBaseMark(_game); // coop
	auto abIt = saveGame->getAlienBases()->begin();
	while (abIt != saveGame->getAlienBases()->end())
	{
		AlienBase* ab = (*abIt);
		auto& selfDestructCode = ab->getDeployment()->getBaseSelfDestructCode();
		if (!selfDestructCode.empty())
		{
			auto* research = mod->getResearch(selfDestructCode, true);
			// Private Separate research: the alien base owner's research, or any
			// player's when the base has no owner.
			SeparateResearchScope researchScope(saveGame, ab->getOwnerPlayerName());
			if (ab->getOwnerPlayerName().empty() && saveGame->usesSeparatePrivateResearch()
				? saveGame->isResearchedByAnyPlayer(selfDestructCode)
				: saveGame->isResearched(research, false)) // ignore debug mode
			{
				saveGame->clearLinksForAlienBase(ab, _game->getMod());
				delete ab;
				abIt = saveGame->getAlienBases()->erase(abIt);
			}
			else
			{
				++abIt;
			}
		}
		else
		{
			++abIt;
		}
	}

	SharedEcon::hostAlienBasesChanged(_game, alienBasesBefore); // coop

	// handle regional and country points for alien bases
	// coop
	if (!_game->getCoopMod()->getCoopStatic() || _game->getCoopMod()->getServerOwner())
	{
		for (auto* ab : *saveGame->getAlienBases())
		{
			for (auto* region : *saveGame->getRegions())
			{
				if (region->getRules()->insideRegion(ab->getLongitude(), ab->getLatitude()))
				{
					region->addActivityAlien(ab->getDeployment()->getPoints());
					break;
				}
			}
			for (auto* country : *saveGame->getCountries())
			{
				if (country->getRules()->insideCountry(ab->getLongitude(), ab->getLatitude()))
				{
					country->addActivityAlien(ab->getDeployment()->getPoints());
					break;
				}
			}
		}

	}

	// Handle resupply of alien bases.
	std::for_each(saveGame->getAlienBases()->begin(), saveGame->getAlienBases()->end(),
			  GenerateSupplyMission(*_game, *_globe));

	// Handle alien base detection (by xcom base facilities).
	for (auto* alienBase : *_game->getSavedGame()->getAlienBases())
	{
		if (alienBase->isDiscovered()) continue;
		for (auto* xcomBase : *_game->getSavedGame()->getBases())
		{
			int distance = XcomDistance(xcomBase->getDistance(alienBase));
			for (auto* facility : *xcomBase->getFacilities())
			{
				if (facility->getBuildTime() == 0 && facility->getRules()->getSightRange() > distance)
				{
					int chanceToDetect = facility->getRules()->getSightChance(); // static % defined by the modder
					if (chanceToDetect == 0)
					{
						chanceToDetect = 50 - (distance * 50 / facility->getRules()->getSightRange()); // dynamic 0-50% based on relative distance
					}
					if (RNG::percent(chanceToDetect))
					{
						alienBase->setDiscovered(true);
						popup(new AlienBaseState(alienBase, this));
						// SHARED: host-only sim, so replicas need the discovery + dialog.
						SharedEcon::hostAlienBaseFound(_game, alienBase);
					}
				}
			}
		}
	}

	// clear the daily dogfight experience cache
	for (auto* xbase : *saveGame->getBases())
	{
		for (auto* soldier : *xbase->getSoldiers())
		{
			soldier->resetDailyDogfightExperienceCache();
		}
	}

	// Autosave 3 times a month
	bool performGeoAutosave = false;
	int day = saveGame->getTime()->getDay();
	if (Options::oxceGeoAutosaveFrequency == 0 && (day == 10 || day == 20))
	{
		// OXC backwards-compatibility
		performGeoAutosave = true;
	}
	else if (Options::oxceGeoAutosaveFrequency >= 1 && Options::oxceGeoAutosaveFrequency <= 10)
	{
		// every X-th day
		performGeoAutosave = (saveGame->getDaysPassed() % Options::oxceGeoAutosaveFrequency == 0);
	}
	if (performGeoAutosave)
	{
		if (saveGame->isIronman())
		{
			popup(new SaveGameState(OPT_GEOSCAPE, SAVE_IRONMAN, _palette));
		}
		else if (Options::autosave)
		{
			popup(new SaveGameState(OPT_GEOSCAPE, SAVE_AUTO_GEOSCAPE, _palette, saveGame->getDaysPassed()));
		}
	}
	else if (saveGame->getEnding() != END_NONE && saveGame->isIronman())
	{
		_game->pushState(new SaveGameState(OPT_GEOSCAPE, SAVE_IRONMAN, _palette));
	}

	// pay attention to your maintenance player!
	if (_game->getSavedGame()->getTime()->isLastDayOfMonth())
	{
		int month = _game->getSavedGame()->getMonthsPassed();
		int currentScore = _game->getSavedGame()->getCurrentScore(month + 1);
		int performanceBonus = mod->getPerformanceBonus(currentScore);
		if (performanceBonus < 0)
		{
			performanceBonus = 0; // bonus only, no malus
		}

		int64_t income = _game->getSavedGame()->getCountryFunding() + performanceBonus;
		auto economyWarning = [&](int64_t funds, int64_t maintenance, int64_t projection) -> std::string
		{
			projection = std::abs(projection);
			projection = ((projection / 100000) + 1) * 100000; // round up to 100k
			return tr("STR_ECONOMY_WARNING")
				.arg(Unicode::formatFunding(funds))
				.arg(Unicode::formatFunding(income))
				.arg(Unicode::formatFunding(maintenance))
				.arg(Unicode::formatFunding(projection));
		};
		// the same warning as a text node a peer renders in its own language
		auto economyWarningText = [&](int64_t funds, int64_t maintenance, int64_t projection) -> Json::Value
		{
			projection = std::abs(projection);
			projection = ((projection / 100000) + 1) * 100000; // round up to 100k
			return SharedEcon::textKey("STR_ECONOMY_WARNING", {SharedEcon::textLiteral(Unicode::formatFunding(funds)),
				SharedEcon::textLiteral(Unicode::formatFunding(income)), SharedEcon::textLiteral(Unicode::formatFunding(maintenance)),
				SharedEcon::textLiteral(Unicode::formatFunding(projection))});
		};
		const std::vector<std::string> players = _game->getSavedGame()->economyPlayers();
		if (_game->getCoopMod()->isSeparateEconomy() && !players.empty())
		{
			// Separate: each player's own wallet and maintenance, shown only to
			// that player. The month end credits every wallet with an equal share
			// of the income less that player's own maintenance (monthlyFunding,
			// settleSeparateMonth), so the projection uses the same share.
			const std::string localPlayer = connectionTCP::seatName(connectionTCP::localSeat());
			for (const std::string& player : players)
			{
				const int64_t funds = _game->getSavedGame()->getSeparatePlayerFunds(player);
				const int64_t maintenance = SeparateEcon::playerMaintenance(_game, player);
				const int64_t projection = funds
					+ (income - maintenance) / static_cast<int64_t>(players.size());
				if (projection >= 0) continue;
				if (player == localPlayer)
					popup(new CraftErrorState(this, economyWarning(funds, maintenance, projection), false));
				else
					SharedEcon::hostPlayerNotice(_game, player, economyWarningText(funds, maintenance, projection));
			}
		}
		else
		{
			int64_t funds = _game->getSavedGame()->getFunds();
			int64_t maintenance = _game->getSavedGame()->getBaseMaintenance();
			int64_t projection = funds + income - maintenance;
			if (projection < 0)
			{
				std::string msg = economyWarning(funds, maintenance, projection);
				popup(new CraftErrorState(this, msg, false));
				SharedEcon::hostAlert(_game, "CraftErrorState", msg, nullptr, -1, {}, {}, false, Json::Value(),
					economyWarningText(funds, maintenance, projection));
			}
		}
	}

	// Mirror the step's soldier changes (wounds, martial and psi
	// training, monthly psi training) to SHARED and Separate replicas, for
	// CHANGED soldiers only.
	SharedEcon::hostDayTick(_game);
}

/**
 * Takes care of any game logic that has to
 * run every game month, like funding.
 */
void GeoscapeState::time1Month()
{

	// Replica simulation freeze (see time5Seconds). A SHARED replica never
	// settles funding locally; it adopts the host's monthly result via the extended
	// monthly_report packet (applied in time1MonthCoop). Redundant with the coop
	// serverOwner gate below, but kept explicit.
	if (_game->getCoopMod()->isCampaignReplica())
		return;

	// coop
	if (!_game->getCoopMod()->getCoopStatic() || _game->getCoopMod()->getServerOwner())
	{
		// do nothing
	}
	else
	{
		return;
	}

	SharedEcon::hostMonthScores(_game); // coop: the last points of the month that ends here
	// coop host: snapshot the soldiers before the month's psi training; the
	// day step that follows (time1Day) carries the changes in its day_tick.
	SharedEcon::hostSoldierStepBegin(_game, false);

	_game->getSavedGame()->addMonth();

	// Determine alien mission for this month.
	determineAlienMissions();
	const Json::Value h18MonthMark = SharedEcon::soldierFxMark(_game); // coop

	// Handle Psi-Training and initiate a new retaliation mission, if applicable
	if (!Options::anytimePsiTraining)
	{
		bool psiStrengthEval = (Options::psiStrengthEval && _game->getSavedGame()->isResearched(_game->getMod()->getPsiRequirements()));
		for (auto* xbase : *_game->getSavedGame()->getBases())
		{
			if (xbase->getAvailablePsiLabs() > 0)
			{
				for (auto* soldier : *xbase->getSoldiers())
				{
					if (soldier->isInPsiTraining())
					{
						soldier->trainPsi();
						soldier->calcStatString(_game->getMod()->getStatStrings(), psiStrengthEval);
					}
				}
			}
		}
	}

	SharedEcon::hostSoldierFx(_game, h18MonthMark); // coop: the host's month-end psi results
	// Handle funding
	timerReset();

	_game->getSavedGame()->monthlyFunding();

	popup(new MonthlyReportState(_globe));

	// Handle Xcom Operatives discovering bases
	if (!_game->getSavedGame()->getAlienBases()->empty() && RNG::percent(_game->getMod()->getChanceToDetectAlienBaseEachMonth()))
	{
		for (auto* ab : *_game->getSavedGame()->getAlienBases())
		{
			if (!ab->isDiscovered())
			{
				ab->setDiscovered(true);
				popup(new AlienBaseState(ab, this));
				// SHARED: name the winner so replicas apply the SAME discovery instead of
				// rolling their own (shared-world mutation, not just an alert).
				SharedEcon::hostAlienBaseFound(_game, ab);
				break;
			}
		}
	}
}

void GeoscapeState::time1MonthCoop()
{
	_game->getSavedGame()->addMonth();
	// The time sync may already have copied the host's new monthsPassed, so the
	// addMonth() above can overshoot by one; roll with the host's exact month.
	if (_game->getCoopMod()->monthlyReportMonthsPassed >= 0)
	{
		_game->getSavedGame()->setMonthsPassed(_game->getCoopMod()->monthlyReportMonthsPassed);
		_game->getCoopMod()->monthlyReportMonthsPassed = -1;
	}

	// On a SHARED replica this is the monthly APPLY path (host's time1Month
	// settled funding and broadcast monthly_report). Skip the host-only alien
	// mission determination (RNG); missions ride the host's world. The replica's
	// own monthlyFunding() still rolls the graph vectors below, then the
	// authoritative funds/tails from the packet overwrite any drift.
	if (!_game->getCoopMod()->isSharedReplica())
	{
		// Determine alien mission for this month.
		determineAlienMissions();
	}

	// Handle Psi-Training and initiate a new retaliation mission, if applicable.
	// A campaign replica never trains: the host's month step rolled it, and the
	// results ride the host's day_tick.
	if (!Options::anytimePsiTraining && !_game->getCoopMod()->isCampaignReplica())
	{
		bool psiStrengthEval = (Options::psiStrengthEval && _game->getSavedGame()->isResearched(_game->getMod()->getPsiRequirements()));
		for (auto* xbase : *_game->getSavedGame()->getBases())
		{
			if (xbase->getAvailablePsiLabs() > 0)
			{
				for (auto* soldier : *xbase->getSoldiers())
				{
					if (soldier->isInPsiTraining())
					{
						soldier->trainPsi();
						soldier->calcStatString(_game->getMod()->getStatStrings(), psiStrengthEval);
					}
				}
			}
		}
	}

	// Handle funding
	timerReset();

	_game->getSavedGame()->monthlyFunding();

	// (alien-base discovery is deliberately NOT rolled here - see below)
	// Overwrite the just-rolled tail with the host's authoritative
	// settlement (carried on the extended monthly_report packet). setFundsRaw moves
	// ONLY _funds.back() (no net-inference nudge of the graph series); the income/
	// expenditure/maintenance tails are then set from the host's values directly, so
	// the replica's Graphs->Finance series match the host across the month boundary.
	// A PvP campaign on one world keeps one wallet as SHARED does, so its replica adopts the host's settlement the same way.
	if ((_game->getCoopMod()->isSharedCampaign()
		|| (_game->getCoopMod()->isSeparateCampaign() && !_game->getCoopMod()->isSeparateEconomy()))
		&& _game->getCoopMod()->isSharedReplica()
		&& _game->getCoopMod()->sharedMonthlyPending)
	{
		SavedGame* sg = _game->getSavedGame();
		sg->setFundsRaw(_game->getCoopMod()->sharedMonthlyFunds);
		// monthlyFunding() rolled a new (0) month onto each vector, so the
		// just-ended month's real values live at [size-2] for maintenance, and at
		// back() for incomes/expenditures. Overwrite them with the host's.
		auto& maint = sg->getMaintenances();
		if (maint.size() >= 2) maint[maint.size() - 2] = _game->getCoopMod()->sharedMonthlyMaintenance;
		else if (!maint.empty()) maint.back() = _game->getCoopMod()->sharedMonthlyMaintenance;
		if (!sg->getIncomes().empty())
			sg->getIncomes().back() = _game->getCoopMod()->sharedMonthlyIncome;
		if (!sg->getExpenditures().empty())
			sg->getExpenditures().back() = _game->getCoopMod()->sharedMonthlyExpenditure;
		if (!sg->getResearchScores().empty())
			sg->getResearchScores().back() = _game->getCoopMod()->sharedMonthlyResearchScore;
		if (sg->getResearchScores().size() >= 2) // coop: the month the host just ended, as the host settled it
			sg->getResearchScores()[sg->getResearchScores().size() - 2] = _game->getCoopMod()->sharedMonthlyResearchScoreEnded; // coop
		_game->getCoopMod()->sharedMonthlyPending = false;
	}
	else if (_game->getCoopMod()->isSeparateEconomy()
		&& !_game->getCoopMod()->getServerOwner()
		&& _game->getCoopMod()->separateMonthlyPending)
	{
		// The client may reach the month boundary before adopting the host's final
		// country funding changes. Replace every private wallet history with the
		// authoritative host result after the client's local roll.
		SavedGame* sg = _game->getSavedGame();
		const Json::Value& wallets = _game->getCoopMod()->separateMonthlyPlayerFunds;
		for (const std::string& playerName : sg->economyPlayers())
		{
			if (!wallets.isMember(playerName) || !wallets[playerName].isArray()) continue;
			SeparateEcon::CampaignData::PlayerState* player = sg->getSeparateCampaign().getPlayer(playerName);
			if (!player) continue;
			player->funds.clear();
			for (const Json::Value& value : wallets[playerName])
				player->funds.push_back(value.asInt64());
			const Json::Value& costs = _game->getCoopMod()->separateMonthlyPlayerCosts;
			if (costs.isMember(playerName))
				sg->setSeparatePlayerCosts(playerName, costs[playerName].asInt64());
		}
		auto& maint = sg->getMaintenances();
		if (maint.size() >= 2) maint[maint.size() - 2] = _game->getCoopMod()->sharedMonthlyMaintenance;
		else if (!maint.empty()) maint.back() = _game->getCoopMod()->sharedMonthlyMaintenance;
		if (!sg->getIncomes().empty())
			sg->getIncomes().back() = _game->getCoopMod()->sharedMonthlyIncome;
		if (!sg->getExpenditures().empty())
			sg->getExpenditures().back() = _game->getCoopMod()->sharedMonthlyExpenditure;
		if (!sg->getResearchScores().empty())
			sg->getResearchScores().back() = _game->getCoopMod()->sharedMonthlyResearchScore;
		if (sg->getResearchScores().size() >= 2) // the month the host just ended, its story arcs counted
			sg->getResearchScores()[sg->getResearchScores().size() - 2] = _game->getCoopMod()->sharedMonthlyResearchScoreEnded;
		_game->getCoopMod()->separateMonthlyPlayerFunds = Json::Value();
		_game->getCoopMod()->separateMonthlyPlayerCosts = Json::Value();
		_game->getCoopMod()->separateMonthlyPending = false;
		_game->getCoopMod()->sharedMonthlyPending = false;
	}
	SharedEcon::applyHeldMonthScores(_game);

	popup(new MonthlyReportState(_globe));

	// Handle Xcom Operatives discovering bases
	// SHARED: nobody rolls here. Discovering a base MUTATES the shared world
	// (setDiscovered), and this handler runs on whichever machine received the peer's
	// monthly_report - so the replica used to roll its OWN discovery (host/client could
	// disagree about which base was found) and the host would roll a SECOND time on top of
	// its authoritative roll in time1Month. The host rolls once in time1Month and names
	// the winner via alien_base_found; every SHARED machine applies that instead.
	if (!(_game->getCoopMod()->isSharedCampaign() || _game->getCoopMod()->isSeparateCampaign())
		&& !_game->getSavedGame()->getAlienBases()->empty()
		&& RNG::percent(_game->getMod()->getChanceToDetectAlienBaseEachMonth()))
	{
		for (auto* ab : *_game->getSavedGame()->getAlienBases())
		{
			if (!ab->isDiscovered())
			{
				ab->setDiscovered(true);
				popup(new AlienBaseState(ab, this));
				SharedEcon::hostAlienBaseFound(_game, ab);
				break;
			}
		}
	}
}

/**
 * Slows down the timer back to minimum speed,
 * for when important events occur.
 */
void GeoscapeState::timerReset()
{
	SDL_Event ev;
	ev.button.button = SDL_BUTTON_LEFT;
	Action act(&ev, _game->getScreen()->getXScale(), _game->getScreen()->getYScale(), _game->getScreen()->getCursorTopBlackBand(), _game->getScreen()->getCursorLeftBlackBand());
	_btn5Secs->mousePress(&act, this);
}

/**
 * coop: the targets a geoscape popup holds as raw pointers.
 * A co-op mirror (a partner's UFO, site, alien base, base or craft) can be deleted under them; the
 * pointers are copied here, never dereferenced.
 * @param state Any state.
 * @param out Receives every non-null pointer the popup holds.
 * @return true when @a state is one of the eight popups, even one that holds nothing.
 */
bool GeoscapeState::coopHeldTargets(State* state, std::vector<Target*>& out)
{
	if (auto* uds = dynamic_cast<UfoDetectedState*>(state))
	{
		if (uds->coopHeldUfo())
			out.push_back(uds->coopHeldUfo());
		return true;
	}
	if (auto* mds = dynamic_cast<MissionDetectedState*>(state))
	{
		if (mds->coopHeldSite())
			out.push_back(mds->coopHeldSite());
		return true;
	}
	if (auto* tis = dynamic_cast<TargetInfoState*>(state))
	{
		if (tis->coopHeldTarget())
			out.push_back(tis->coopHeldTarget());
		return true;
	}
	if (auto* ist = dynamic_cast<InterceptState*>(state))
	{
		if (ist->coopHeldTarget())
			out.push_back(ist->coopHeldTarget());
		return true;
	}
	if (auto* cds = dynamic_cast<ConfirmDestinationState*>(state))
	{
		if (cds->coopHeldTarget())
			out.push_back(cds->coopHeldTarget());
		return true;
	}
	if (auto* mts = dynamic_cast<MultipleTargetsState*>(state))
	{
		for (Target* t : mts->coopHeldTargets())
		{
			if (t)
				out.push_back(t);
		}
		return true;
	}
	if (auto* uts = dynamic_cast<UfoTrackerState*>(state))
	{
		for (Target* t : uts->coopHeldTargets())
		{
			if (t)
				out.push_back(t);
		}
		return true;
	}
	if (auto* gcs = dynamic_cast<GeoscapeCraftState*>(state))
	{
		if (gcs->coopHeldCraft())
			out.push_back(gcs->coopHeldCraft());
		return true;
	}
	return false;
}

/**
 * coop: the crafts a geoscape window or notice holds as raw pointers.
 * In SHARED they are the crafts of every base, and base_destroyed deletes a base's crafts under them;
 * coopCloseMirrorHolders reads them beside coopHeldTargets. The pointers are copied here, never dereferenced.
 * @param state Any state.
 * @param out Receives every non-null craft pointer the window holds.
 * @return true when @a state is one of the nine windows, even one that holds nothing.
 */
bool GeoscapeState::coopHeldCrafts(State* state, std::vector<Target*>& out)
{
	const std::vector<Craft*>* list = nullptr;
	Craft* craft = nullptr;
	if (auto* ist = dynamic_cast<InterceptState*>(state))
		list = &ist->harnessListedCrafts(); // its rows (_selCrafts is a subset of them)
	else if (auto* cds = dynamic_cast<ConfirmDestinationState*>(state))
		list = &cds->coopHeldCrafts();
	else if (auto* mts = dynamic_cast<MultipleTargetsState*>(state))
		list = &mts->coopHeldCrafts();
	else if (auto* sds = dynamic_cast<SelectDestinationState*>(state))
		list = &sds->coopHeldCrafts();
	else if (auto* cps = dynamic_cast<CraftPatrolState*>(state))
		craft = cps->coopHeldCraft();
	else if (auto* des = dynamic_cast<DogfightErrorState*>(state))
		craft = des->coopHeldCraft();
	else if (auto* cls = dynamic_cast<ConfirmLandingState*>(state))
		craft = cls->coopHeldCraft();
	else if (auto* ccs = dynamic_cast<ConfirmCydoniaState*>(state))
		craft = ccs->coopHeldCraft();
	else if (auto* nps = dynamic_cast<CraftNotEnoughPilotsState*>(state))
		craft = nps->coopHeldCraft();
	else
		return false;
	if (list)
	{
		for (Craft* c : *list)
		{
			if (c)
				out.push_back(c);
		}
	}
	if (craft)
		out.push_back(craft);
	return true;
}

/**
 * coop: drops every queued popup (not yet shown) that holds
 * one of @a doomed - co-op mirrors about to be deleted - so none opens later on a freed object. Pointers are compared, never
 * dereferenced; a queued popup was never pushed, so it is deleted here (TestServer's "ufo_popup" test command deletes one the same way).
 * @param doomed The objects about to be deleted.
 * @return The number of queued popups dropped.
 */
int GeoscapeState::coopDropQueuedPopupsHolding(const std::vector<Target*>& doomed)
{
	int dropped = 0;
	for (auto it = _popups.begin(); it != _popups.end();)
	{
		std::vector<Target*> held;
		coopHeldTargets(*it, held);
		coopHeldCrafts(*it, held); // coop: a queued patrol, dogfight or landing notice on a doomed craft
		bool hit = false;
		for (Target* t : held)
		{
			if (std::find(doomed.begin(), doomed.end(), t) != doomed.end())
			{
				hit = true;
				break;
			}
		}
		if (hit)
		{
			delete *it;
			it = _popups.erase(it);
			++dropped;
		}
		else
		{
			++it;
		}
	}
	return dropped;
}

namespace
{
// The windows the alien player's machine shows on one world: UFO and mission sightings, the monthly report, saves,
// the ending, and the two battle starts. X-COM's other notices (a found alien base, arrivals, events, craft messages)
// are not shown there. The window of an X-COM base its forces destroyed is its own (popup's forAlienSide).
bool alienSidePopupShown(Game* game, State* state)
{
	if (SeparateEcon::showsHostNotices(game))
		return true;
	return dynamic_cast<UfoDetectedState*>(state) || dynamic_cast<MissionDetectedState*>(state)
		|| dynamic_cast<MonthlyReportState*>(state) || dynamic_cast<SaveGameState*>(state)
		|| dynamic_cast<ListSaveState*>(state) || dynamic_cast<LoadGameState*>(state)
		|| dynamic_cast<CutsceneState*>(state) || dynamic_cast<BaseDefenseState*>(state)
		|| dynamic_cast<ConfirmLandingState*>(state);
}
}

/**
 * Adds a new popup window to the queue
 * (this prevents popups from overlapping)
 * and pauses the game timer respectively.
 * @param state Pointer to popup state.
 * @param forAlienSide coop: the alien player of a PvP campaign sees it too.
 */
void GeoscapeState::popup(State *state, bool forAlienSide)
{
	// coop: the alien player on one world sees only its own windows; X-COM's notices go to the X-COM player
	if (!forAlienSide && !alienSidePopupShown(_game, state))
	{
		Log(LOG_INFO) << "[coop] alien side: " << typeid(*state).name() << " not shown";
		delete state;
		return;
	}
	_pause = true;
	_coopPopupHold = true; // coop
	_popups.push_back(state);
}

/**
 * Returns a pointer to the Geoscape globe for
 * access by other substates.
 * @return Pointer to globe.
 */
Globe *GeoscapeState::getGlobe() const
{
	return _globe;
}

/**
 * Returns the side panel, the picture behind the toolbar
 * and speed buttons.
 * @return Pointer to the side panel.
 */
Surface *GeoscapeState::getSidePanel() const
{
	return _sidebar;
}

/**
 * Processes any left-clicks on globe markers,
 * or right-clicks to scroll the globe.
 * @param action Pointer to an action.
 */

void GeoscapeState::globeClick(Action *action)
{
	int mouseX = (int)floor(action->getAbsoluteXMouse()), mouseY = (int)floor(action->getAbsoluteYMouse());

	// Clicking markers on the globe
	if (action->getDetails()->button.button == SDL_BUTTON_LEFT)
	{
		std::vector<Target*> v = _globe->getTargets(mouseX, mouseY, false, 0);
		if (!v.empty())
			openGlobeTargets(v);
	}

	if (_game->getSavedGame()->getDebugMode())
	{
		double lon, lat;
		int texture, shade;
		_globe->cartToPolar(mouseX, mouseY, &lon, &lat);
		double lonDeg = lon / M_PI * 180, latDeg = lat / M_PI * 180;
		_globe->getPolygonTextureAndShade(lon, lat, &texture, &shade);
		std::ostringstream ss;
		ss << "rad: " << lon << ", " << lat << std::endl;
		ss << "deg: " << lonDeg << ", " << latDeg << std::endl;
		ss << "texture: " << texture << ", shade: " << shade << std::endl;

		_txtDebug->setText(ss.str());
	}
}

void GeoscapeState::openGlobeTargets(const std::vector<Target*>& targets)
{
	// A Separate foreign base is an explicit Basescape shortcut. Craft returning
	// to that base can temporarily occupy the same globe point; it must not turn
	// the click into a base/craft target chooser or expose the foreign craft menu.
	// The alien player's view never opens an X-COM base: its click reaches the intercept window.
	if (_game->getCoopMod()->isSeparateCampaign() && !CoopAlienView::active(_game->getSavedGame()))
	{
		for (Target* target : targets)
		{
			Base* base = dynamic_cast<Base*>(target);
			if (!base || !base->_isForeignBase) continue;
			auto* bases = _game->getSavedGame()->getBases();
			for (size_t i = 0; i < bases->size(); ++i)
				if (bases->at(i) == base)
				{
					_game->getSavedGame()->setSelectedBase(i);
					break;
				}
			sendCoopFocus(1); // BASES
			_game->pushState(new BasescapeState(base, _globe));
			return;
		}
	}

	sendCoopFocus(0); // INTERCEPT
	std::vector<Craft*> crafts;
	_game->pushState(new MultipleTargetsState(targets, crafts, this, true));
}

/**
 * Opens the Intercept window.
 * @param action Pointer to an action.
 */
void GeoscapeState::btnInterceptClick(Action *)
{
	// coop: the alien player's Intercept button does nothing. On one world it does not tell the ally either, so the
	// X-COM player's clock and ally marker never react to it.
	const bool alienSide = CoopSide::thisMachinePlaysAliens(_game->getSavedGame());
	if (!alienSide)
		sendCoopFocus(0); // coop: tell the ally we're looking at Intercept
	if (alienSide)
	{
		return;
	}

	if (buttonsDisabled())
	{
		return;
	}
	_game->pushState(new InterceptState(_globe, false));
}

/**
* Opens the UFO Tracker window.
* @param action Pointer to an action.
*/
void GeoscapeState::btnUfoTrackerClick(Action *)
{
	_game->pushState(new UfoTrackerState(this, _globe));
}

/**
* Opens the TechTreeViewer window.
* @param action Pointer to an action.
*/
void GeoscapeState::btnTechTreeViewerClick(Action *)
{
	_game->pushState(new TechTreeViewerState());
}

/**
 * Opens the jukebox.
 * @param action Pointer to an action.
 */
void GeoscapeState::btnSelectMusicTrackClick(Action *)
{
	_game->pushState(new SelectMusicTrackState(SMT_GEOSCAPE));
}

/**
 * Opens the Current Global Production.
 * @param action Pointer to an action.
 */
void GeoscapeState::btnGlobalProductionClick(Action *)
{
	// coop: the alien player of a PvP campaign opens none of X-COM's lists (as Intercept and Bases)
	if (CoopAlienView::active(_game->getSavedGame()))
		return;
	_game->pushState(new GlobalManufactureState(false));
}

/**
 * Opens the Current Global Research.
 * @param action Pointer to an action.
 */
void GeoscapeState::btnGlobalResearchClick(Action *)
{
	// coop: the alien player of a PvP campaign opens none of X-COM's lists (as Intercept and Bases)
	if (CoopAlienView::active(_game->getSavedGame()))
		return;
	_game->pushState(new GlobalResearchState(false));
}

/**
 * Opens the Global Alien Containment overview.
 * @param action Pointer to an action.
 */
void GeoscapeState::btnGlobalAlienContainmentClick(Action *)
{
	// coop: the alien player of a PvP campaign opens none of X-COM's lists (as Intercept and Bases)
	if (CoopAlienView::active(_game->getSavedGame()))
		return;
	_game->pushState(new GlobalAlienContainmentState(false));
}

/**
 * Opens the Dogfight Experience screen.
 * @param action Pointer to an action.
 */
void GeoscapeState::btnDogfightExperienceClick(Action *)
{
	// coop: the alien player of a PvP campaign opens none of X-COM's lists (as Intercept and Bases)
	if (CoopAlienView::active(_game->getSavedGame()))
		return;
	_game->pushState(new DogfightExperienceState());
}

/**
 * Toggles debug mode.
 * @param action Pointer to an action.
 */
void GeoscapeState::btnDebugClick(Action *)
{
	_game->getSavedGame()->setDebugMode();
	if (_game->getSavedGame()->getDebugMode())
	{
		_txtDebug->setText("DEBUG MODE");
	}
	else
	{
		_txtDebug->setText("");
	}
	_cbxRegion->setVisible(_game->getSavedGame()->getDebugMode() && _game->getSavedGame()->debugType >= 1);
	_cbxZone->setVisible(_game->getSavedGame()->getDebugMode() && _game->getSavedGame()->debugType == 2);
	_cbxArea->setVisible(_game->getSavedGame()->getDebugMode() && _game->getSavedGame()->debugType == 2);
	_cbxCountry->setVisible(_game->getSavedGame()->getDebugMode() && _game->getSavedGame()->debugType == 0);
}

/**
 * Goes to the Basescape screen.
 * @param action Pointer to an action.
 */
void GeoscapeState::btnBasesClick(Action *)
{
	// coop: the alien player's Bases button does nothing. On one world it does not tell the ally either, so the
	// X-COM player's clock and ally marker never react to it.
	const bool alienSide = CoopSide::thisMachinePlaysAliens(_game->getSavedGame());
	if (!alienSide)
		sendCoopFocus(1); // coop: tell the ally we're looking at Bases
	if (alienSide)
	{
		return;
	}

	if (buttonsDisabled())
	{
		return;
	}
	timerReset();
	if (!_game->getSavedGame()->getBases()->empty())
	{
		auto *bases = _game->getSavedGame()->getBases();
		std::vector<size_t> selectableBases;
		if (_game->getCoopMod()->isSeparateCampaign())
		{
			const std::string localName = connectionTCP::seatName(connectionTCP::localSeat());
			for (size_t i = 0; i < bases->size(); ++i)
				if (bases->at(i)->isOwnedByPlayer(localName))
					selectableBases.push_back(i);

			// A globe visit may have left the selected index on a foreign base.
			// BASES always returns to one of this player's own bases.
			if (!selectableBases.empty())
			{
				Base *selected = _game->getSavedGame()->getSelectedBase();
				if (!selected || !selected->isOwnedByPlayer(localName))
					_game->getSavedGame()->setSelectedBase(selectableBases.front());
			}
		}
		else
		{
			for (size_t i = 0; i < bases->size(); ++i)
				selectableBases.push_back(i);
		}

		if (Options::oxceGeoGoToNearestBase && !selectableBases.empty())
		{
			std::vector< std::pair<size_t, double> > xbaseSorting;
			for (size_t baseIdx : selectableBases)
			{
				auto *xbase = bases->at(baseIdx);
				double xdistance = xbase->getDistance(_game->getSavedGame()->getGlobeLongitude(), _game->getSavedGame()->getGlobeLatitude());
				xbaseSorting.push_back(std::make_pair(baseIdx, xdistance));
			}
			std::stable_sort(xbaseSorting.begin(), xbaseSorting.end(),
				[](const std::pair<size_t, double> &a, const std::pair<size_t, double> &b)
				{
					return a.second < b.second;
				}
			);
			_game->getSavedGame()->setSelectedBase(xbaseSorting.front().first);
		}
		// coop: BASES never opens
		// a partner's _coopIcon marker (BasescapeState shows it as a visit): the first own base opens instead. No campaign world
		// holds one - the partner's bases of a Separate or PvP campaign are real, and the list above leaves them out. With no own
		// base left nothing changes.
		if (_game->getSavedGame()->getSelectedBase()->_coopIcon == true)
		{
			std::vector<Base*>* coopBases = _game->getSavedGame()->getBases();
			for (size_t i = 0; i < coopBases->size(); ++i)
			{
				if (coopBases->at(i)->_coopIcon == false && coopBases->at(i)->_isForeignBase == false)
				{
					_game->getSavedGame()->setSelectedBase(i);
					break;
				}
			}
		}
		_game->pushState(new BasescapeState(_game->getSavedGame()->getSelectedBase(), _globe));
	}
	else
	{
		_game->pushState(new BasescapeState(0, _globe));
	}
}

/**
 * Goes to the Graphs screen.
 * @param action Pointer to an action.
 */
void GeoscapeState::btnGraphsClick(Action *)
{
	sendCoopFocus(2); // coop: tell the ally we're looking at Graphs
	if (buttonsDisabled())
	{
		return;
	}
	_game->pushState(new GraphsState);
}

/**
 * Goes to the Ufopaedia window.
 * @param action Pointer to an action.
 */
void GeoscapeState::btnUfopaediaClick(Action *)
{
	sendCoopFocus(3); // coop: tell the ally we're looking at Ufopaedia
	if (buttonsDisabled())
	{
		return;
	}
	Ufopaedia::open(_game);
}

/**
 * Opens the Options window.
 * @param action Pointer to an action.
 */
void GeoscapeState::btnOptionsClick(Action *)
{
	sendCoopFocus(4); // coop: tell the ally we're looking at Options
	if (buttonsDisabled())
	{
		return;
	}
	_game->pushState(new PauseState(OPT_GEOSCAPE));
}

/**
 * Goes to the Funding screen.
 * @param action Pointer to an action.
 */
void GeoscapeState::btnFundingClick(Action *)
{
	sendCoopFocus(5); // coop: tell the ally we're looking at Funding
	if (buttonsDisabled())
	{
		return;
	}
	if (Options::oxceLinks)
	{
		_game->pushState(new ExtendedGeoscapeLinksState(this));
	}
	else
	{
		_game->pushState(new FundingState);
	}
}

/**
 * Starts rotating the globe to the left.
 * @param action Pointer to an action.
 */
void GeoscapeState::btnRotateLeftPress(Action *)
{
	_globe->rotateLeft();
}

/**
 * Stops rotating the globe to the left.
 * @param action Pointer to an action.
 */
void GeoscapeState::btnRotateLeftRelease(Action *)
{
	_globe->rotateStopLon();
}

/**
 * Starts rotating the globe to the right.
 * @param action Pointer to an action.
 */
void GeoscapeState::btnRotateRightPress(Action *)
{
	_globe->rotateRight();
}

/**
 * Stops rotating the globe to the right.
 * @param action Pointer to an action.
 */
void GeoscapeState::btnRotateRightRelease(Action *)
{
	_globe->rotateStopLon();
}

/**
 * Starts rotating the globe upwards.
 * @param action Pointer to an action.
 */
void GeoscapeState::btnRotateUpPress(Action *)
{
	_globe->rotateUp();
}

/**
 * Stops rotating the globe upwards.
 * @param action Pointer to an action.
 */
void GeoscapeState::btnRotateUpRelease(Action *)
{
	_globe->rotateStopLat();
}

/**
 * Starts rotating the globe downwards.
 * @param action Pointer to an action.
 */
void GeoscapeState::btnRotateDownPress(Action *)
{
	_globe->rotateDown();
}

/**
 * Stops rotating the globe downwards.
 * @param action Pointer to an action.
 */
void GeoscapeState::btnRotateDownRelease(Action *)
{
	_globe->rotateStopLat();
}

/**
 * Zooms into the globe.
 * @param action Pointer to an action.
 */
void GeoscapeState::btnZoomInLeftClick(Action *)
{
	_globe->zoomIn();
}

/**
 * Zooms the globe maximum.
 * @param action Pointer to an action.
 */
void GeoscapeState::btnZoomInRightClick(Action *)
{
	_globe->zoomMax();
}

/**
 * Zooms out of the globe.
 * @param action Pointer to an action.
 */
void GeoscapeState::btnZoomOutLeftClick(Action *)
{
	_globe->zoomOut();
}

/**
 * Zooms the globe minimum.
 * @param action Pointer to an action.
 */
void GeoscapeState::btnZoomOutRightClick(Action *)
{
	_globe->zoomMin();
}

/**
 * Zoom in effect for dogfights.
 */
void GeoscapeState::zoomInEffect()
{
	if (_globe->zoomDogfightIn())
	{
		_zoomInEffectDone = true;
		_zoomInEffectTimer->stop();
	}
}

/**
 * Zoom out effect for dogfights.
 */
void GeoscapeState::zoomOutEffect()
{
	if (_globe->zoomDogfightOut())
	{
		_zoomOutEffectDone = true;
		_zoomOutEffectTimer->stop();
		init();
	}
}

// coop (test-harness counter): the dogfights handleDogfights()
// met whose UFO pointer was no longer in the saved game; process-wide, read by TestServer "dogfight_ufo_check".
static int g_coopDanglingDogfightsSeen = 0;

int GeoscapeState::harnessDanglingDogfightsSeen()
{
	return g_coopDanglingDogfightsSeen;
}

/**
 * coop test-harness: counts the dogfights (@a pending: those queued to start) whose UFO is not in the saved game's UFO
 * list. Pointers are compared, never dereferenced, so a freed UFO is safe to count.
 * @param pending true: _dogfightsToBeStarted; false: _dogfights.
 * @return The number of such dogfights.
 */
int GeoscapeState::harnessDanglingDogfights(bool pending) const
{
	SavedGame* save = _game->getSavedGame();
	if (!save)
		return 0;
	const std::vector<Ufo*>& ufos = *save->getUfos();
	int n = 0;
	for (auto* dfs : pending ? _dogfightsToBeStarted : _dogfights)
	{
		if (std::find(ufos.begin(), ufos.end(), dfs->getUfo()) == ufos.end())
			++n;
	}
	return n;
}

/**
 * coop: ends and deletes every dogfight - open,
 * minimized or still waiting to start - whose UFO is @a ufo, before co-op code deletes that UFO (a partner's mirror: the
 * partner's drop, connectionTCP::deleteAllCoopBases(), or the partner's position snapshot sweep). Vanilla does the same in
 * time5Seconds() for a destroyed UFO; without it the next handleDogfights() reads and writes the freed UFO.
 * The craft leaves the dogfight as in vanilla's interrupt (time5Seconds' hunter-killer start); the UFO's destructor then
 * sends it home (Target::~Target). The geoscape is left as handleDogfights() leaves it after its last dogfight.
 * @param ufo The UFO about to be deleted.
 */
void GeoscapeState::coopDropDogfightsFor(Ufo* ufo)
{
	if (!ufo)
		return;
	bool dropped = false;
	for (auto it = _dogfights.begin(); it != _dogfights.end();)
	{
		if ((*it)->getUfo() == ufo)
		{
			if (Craft* craft = (*it)->getCraft())
			{
				craft->setInDogfight(false);
				craft->setInterceptionOrder(0);
			}
			delete *it;
			it = _dogfights.erase(it);
			dropped = true;
		}
		else
		{
			++it;
		}
	}
	for (auto it = _dogfightsToBeStarted.begin(); it != _dogfightsToBeStarted.end();)
	{
		if ((*it)->getUfo() == ufo)
		{
			if (Craft* craft = (*it)->getCraft())
			{
				craft->setInDogfight(false);
				craft->setInterceptionOrder(0);
			}
			delete *it;
			it = _dogfightsToBeStarted.erase(it);
			dropped = true;
		}
		else
		{
			++it;
		}
	}
	if (!dropped)
		return;
	_minimizedDogfights = minimizedDogfightsCount();
	if (_dogfights.empty() && _dogfightsToBeStarted.empty())
	{
		// as handleDogfights() after the last dogfight: the dogfight timers stop and the globe zooms back out
		_dogfightStartTimer->stop();
		_zoomInEffectTimer->stop();
		_dogfightTimer->stop();
		_zoomOutEffectTimer->start();
	}
}

/**
 * Dogfight logic. Moved here to have the code clean.
 */
void GeoscapeState::handleDogfights()
{
	// Handle dogfights logic.
	// coop (test-harness counter): a dogfight whose UFO has left the saved game (pointer compare, no read).
	g_coopDanglingDogfightsSeen += harnessDanglingDogfights(false);
	_minimizedDogfights = 0;

	for (auto* dfs : _dogfights)
	{
		dfs->getUfo()->setInterceptionProcessed(false);
	}

	auto dfsIt = _dogfights.begin();
	while (dfsIt != _dogfights.end())
	{
		DogfightState* dfs = (*dfsIt);
		if (dfs->isMinimized())
		{
			if (dfs->getWaitForPoly() && _globe->insideLand(dfs->getUfo()->getLongitude(), dfs->getUfo()->getLatitude()))
			{
				dfs->setMinimized(false);
				dfs->setWaitForPoly(false);
			}
			else if (dfs->getWaitForAltitude() && dfs->getUfo()->getAltitudeInt() <= dfs->getCraft()->getRules()->getMaxAltitude())
			{
				dfs->setMinimized(false);
				dfs->setWaitForAltitude(false);
			}
			else
			{
				_minimizedDogfights++;
			}
		}
		else
		{
			_globe->rotateStop();
		}
		dfs->think();
		if (dfs->dogfightEnded())
		{
			if (dfs->isMinimized())
			{
				_minimizedDogfights--;
			}
			delete dfs;
			dfsIt = _dogfights.erase(dfsIt);
		}
		else
		{
			++dfsIt;
		}
	}
	if (_dogfights.empty())
	{
		_dogfightTimer->stop();
		_zoomOutEffectTimer->start();
	}
}

/**
 * Goes through all active dogfight instances and tries to perform the same action.
 * @param button Action to perform.
 */
void GeoscapeState::handleDogfightMultiAction(int button)
{
	for (auto* dfs : _dogfights)
	{
		// coop: the host's copy of another player's dogfight is not on this screen
		if (dfs->isMinimized() || !dfs->isLocallyVisible())
			continue;

		SDL_Event ev;
		ev.type = SDL_MOUSEBUTTONDOWN;
		ev.button.button = SDL_BUTTON_LEFT;
		Action a = Action(&ev, 0.0, 0.0, 0, 0);

		switch (button)
		{
		case 0:
			dfs->btnStandoffSimulateLeftPress(&a);
			break;
		case 1:
			dfs->btnCautiousSimulateLeftPress(&a);
			break;
		case 2:
			dfs->btnStandardSimulateLeftPress(&a);
			break;
		case 3:
			dfs->btnAggressiveSimulateLeftPress(&a);
			break;
		case 4:
			dfs->btnDisengageSimulateLeftPress(&a);
			break;
		default:
			break;
		}
	}
}

/**
 * Goes through all dogfight instances and tries to award pilot experience.
 * This is called each time any UFO takes any damage in dogfight... very ugly, but I couldn't find a better place for it.
 *
 * History lesson:
 * - this was in the DogfightState destructor before, but could lead to CTD when people reloaded a saved game while dogfights were still active
 * - both OXCE and vanilla OXC still access already deleted objects (_craft and _ufo) in the destructor... that doesn't seem to trigger CTD that often though
 */
void GeoscapeState::handleDogfightExperience()
{
	for (auto* dfs : _dogfights)
	{
		dfs->awardExperienceToPilots();
	}
	for (auto* dfs : _dogfightsToBeStarted)
	{
		dfs->awardExperienceToPilots();
	}
}

/**
 * Gets the number of minimized dogfights.
 * @return Number of minimized dogfights.
 */
int GeoscapeState::minimizedDogfightsCount()
{
	int minimizedDogfights = 0;
	for (auto* dfs : _dogfights)
	{
		if (dfs->isMinimized())
		{
			++minimizedDogfights;
		}
	}
	return minimizedDogfights;
}

/**
 * Starts a new dogfight.
 */
void GeoscapeState::startDogfight()
{
	bool hasVisibleFight = false;
	for (auto* dfs : _dogfights)
		if (dfs->isLocallyVisible()) { hasVisibleFight = true; break; }
	if (!hasVisibleFight)
		for (auto* dfs : _dogfightsToBeStarted)
			if (dfs->isLocallyVisible()) { hasVisibleFight = true; break; }

	if (hasVisibleFight && _globe->getZoom() < 3)
	{
		if (!_zoomInEffectTimer->isRunning())
		{
			_globe->saveZoomDogfight();
			_globe->rotateStop();
			_zoomInEffectTimer->start();
		}
	}
	else
	{
		_dogfightStartTimer->stop();
		_zoomInEffectTimer->stop();
		_dogfightTimer->start();
		timerReset();
		while (!_dogfightsToBeStarted.empty())
		{
			_dogfights.push_back(_dogfightsToBeStarted.back());
			_dogfightsToBeStarted.pop_back();
			_dogfights.back()->setFightNumber(getFirstFreeDogfightSlot(false));
			_dogfights.back()->setInterceptionNumber(getFirstFreeDogfightSlot(true));
		}
		// Set correct number of interceptions for every dogfight.
		const size_t onScreen = std::count_if(_dogfights.begin(), _dogfights.end(),
			[](const DogfightState* dfs) { return dfs->isLocallyVisible(); });
		for (auto* dfs : _dogfights)
		{
			dfs->setInterceptionsCount(onScreen);
		}
	}
}

/**
 * SHARED: opens the interactive dogfight UI on THIS machine for a
 * craft/UFO pair - the initiating player's side of a host-brokered engagement
 * (shared_apply{dogfight_start}). Mirrors the vanilla time5Seconds start block:
 * queue the DogfightState, zoom in, start the timers, switch the music.
 * @param craft The engaging (replica) craft.
 * @param ufo The engaged (replica) UFO.
 */
/**
 * Landing broker (HOST only). A craft reached a landable target. The host runs the only
 * geoscape sim, so it is the only machine that reaches this code. In SHARED every player
 * is asked, in SEPARATE the owner of the craft. The craft waits at its target until the
 * answers decide; the pending map is the "already asked" guard that stops
 * reachedDestination() re-prompting every tick.
 *
 * @return true if the prompt was brokered (the caller must not pop its own).
 */
bool GeoscapeState::brokerSharedLanding(Craft* craft, Texture* missionTexture, Texture* globeTexture, int shade)
{
	if (!(_game->getCoopMod()->isSharedCampaign() || _game->getCoopMod()->isSeparateCampaign()) || !_game->getCoopMod()->getServerOwner())
		return false;
	auto pending = _sharedLandingPending.find(craft);
	if (pending != _sharedLandingPending.end() && pending->second.target == craft->getDestination())
		return true; // already asked

	SharedLandingPrompt& prompt = _sharedLandingPending[craft];
	prompt = SharedLandingPrompt();
	prompt.missionTexture = missionTexture;
	prompt.globeTexture = globeTexture;
	prompt.shade = shade;
	prompt.target = craft->getDestination();
	askAboutLanding(craft, prompt);
	return true;
}

/**
 * HOST: asks the players who decide about this landing. In SHARED that is everybody. SEPARATE Campaign decisions belong
 * to the craft owner: the host still generates the battle, but only the owning player sees and answers the prompt.
 */
void GeoscapeState::askAboutLanding(Craft* craft, SharedLandingPrompt& prompt)
{
	std::vector<int> seats;
	if (_game->getCoopMod()->isSharedCampaign())
	{
		seats = CoopPlayers::seats();
	}
	else if (SeparateEcon::ownsCraft(_game, craft))
		seats.push_back(connectionTCP::localSeat());
	else
		seats.push_back(SeparateEcon::baseOwnerSeat(_game, craft->getBase()));
	prompt.answers = CoopVoteRule::Ballot(seats);
	prompt.number = ++_landingNumber;
	prompt.patrol = false;
	prompt.askAgain = false;

	const bool hostAsked = prompt.answers.asks(connectionTCP::localSeat());
	if (!hostAsked || seats.size() > 1)
		sendLandingQuestion(craft, prompt);
	if (ConfirmLandingState* open = landingWindow(craft))
		open->setQuestion(prompt.number);
	else if (hostAsked)
	{
		ConfirmLandingState* window = new ConfirmLandingState(craft, prompt.missionTexture, prompt.globeTexture, prompt.shade, true /*sharedBroker*/);
		window->setQuestion(prompt.number);
		popup(window);
	}
}

void GeoscapeState::sendLandingQuestion(Craft* craft, SharedLandingPrompt& prompt)
{
	prompt.sentTicks = SDL_GetTicks();
	const int seat = SharedEcon::lastCraftOrderSeat(craft);
	std::vector<int> answered = prompt.answers.seats(CoopVoteRule::ANSWER_NO);
	if (_game->getCoopMod()->isSharedCampaign())
		SharedEcon::hostLandingPrompt(_game, craft, seat, prompt.shade, prompt.number, answered);
	else
		SeparateEcon::hostLandingPrompt(_game, craft, seat, prompt.shade, prompt.number, answered);
}

/**
 * HOST: runs on every pass of the co-op loop, also while other screens cover the globe or the clock stands. A question
 * ends when its craft is gone or sent elsewhere. After a battle everybody is asked again. A player whose machine lost
 * the window (it loaded the world again, or it had not received the target yet) gets the question once more.
 */
void GeoscapeState::updateLandingQuestions()
{
	if (_sharedLandingPending.empty() || !_game->getSavedGame() || !_game->getCoopMod()->getServerOwner())
		return;
	if (_game->getSavedGame()->coopHasRealBattle())
	{
		for (auto& open : _sharedLandingPending)
			open.second.askAgain = true;
		return;
	}
	const State* top = _game->getStates().empty() ? nullptr : _game->getStates().back();
	const bool onGlobe = top == this || dynamic_cast<const ConfirmLandingState*>(top);
	for (auto it = _sharedLandingPending.begin(); it != _sharedLandingPending.end();)
	{
		Craft* craft = it->first;
		SharedLandingPrompt& prompt = it->second;
		bool alive = false;
		for (const auto* base : *_game->getSavedGame()->getBases())
			for (const auto* c : *base->getCrafts())
				alive = alive || c == craft;
		if (!alive || craft->getDestination() != prompt.target)
		{
			closeLandingWindows(craft);
			if (alive && _game->getCoopMod()->isSharedCampaign())
				SharedEcon::broadcastLandClose(_game, craft);
			else if (alive)
				SeparateEcon::broadcastLandClose(_game, craft);
			it = _sharedLandingPending.erase(it);
			continue;
		}
		++it;
		if (prompt.askAgain)
		{
			if (onGlobe)
				askAboutLanding(craft, prompt);
			continue;
		}
		// The messages of a player's globe stop while a window or a screen covers it, so a player who is heard and has
		// not answered has no question open.
		const Uint32 resendMs = 5000;
		std::vector<int> missing = prompt.answers.seats(CoopVoteRule::NO_ANSWER);
		missing.erase(std::remove(missing.begin(), missing.end(), connectionTCP::localSeat()), missing.end());
		if (missing.empty() || SDL_GetTicks() - prompt.sentTicks < resendMs)
			continue;
		for (const CoopClockRule::Player& player : coopClockPlayers())
		{
			if (!player.away && player.ageMs <= CoopClockRule::STOP_AGE_MS)
			{
				sendLandingQuestion(craft, prompt);
				break;
			}
		}
	}
}

ConfirmLandingState* GeoscapeState::landingWindow(const Craft* craft) const
{
	std::vector<State*> windows(_game->getStates().begin(), _game->getStates().end());
	windows.insert(windows.end(), _popups.begin(), _popups.end());
	for (State* state : windows)
	{
		ConfirmLandingState* window = dynamic_cast<ConfirmLandingState*>(state);
		if (window && window->isBrokered() && window->getCraft() == craft)
			return window;
	}
	return nullptr;
}

void GeoscapeState::closeLandingWindows(const Craft* craft)
{
	for (State* state : _game->getStates())
	{
		ConfirmLandingState* window = dynamic_cast<ConfirmLandingState*>(state);
		if (window && window->isBrokered() && window->getCraft() == craft)
			window->closeBrokered();
	}
	for (auto it = _popups.begin(); it != _popups.end();)
	{
		ConfirmLandingState* window = dynamic_cast<ConfirmLandingState*>(*it);
		if (window && window->isBrokered() && window->getCraft() == craft)
		{
			delete *it; // queued, so never shown
			it = _popups.erase(it);
		}
		else
			++it;
	}
}

Json::Value GeoscapeState::landingQuestions() const
{
	Json::Value out(Json::arrayValue);
	for (const auto& open : _sharedLandingPending)
	{
		Json::Value question;
		question["number"] = open.second.number;
		question["patrol"] = open.second.patrol;
		question["answers"] = Json::Value(Json::arrayValue);
		for (const CoopVoteRule::Voter& voter : open.second.answers.voters)
		{
			Json::Value answer;
			answer["seat"] = voter.seat;
			answer["answer"] = voter.answer;
			question["answers"].append(answer);
		}
		out.append(question);
	}
	return out;
}

/**
 * Landing broker (HOST only). The player in @a seat answered.
 */
void GeoscapeState::sharedLandingReply(Craft* craft, int seat, bool yes, bool patrol,
	bool hostDialogAnswered)
{
	auto it = _sharedLandingPending.find(craft);
	if (it == _sharedLandingPending.end())
	{
		if (yes)
			SeparateEcon::refuseXcomBattle(_game, "");
		return; // not ours / already answered (a duplicate reply is a no-op)
	}

	// coop: the other player's YES can be on its way while this host starts a battle, and only one battle runs at a
	// time. The craft stays among the open questions, so it is asked about again after that battle. Checked before
	// anything is closed.
	if (yes && _game->getSavedGame()->coopHasRealBattle())
	{
		Log(LOG_INFO) << "[coop] host: a landing waits, another battle is on";
		SeparateEcon::refuseXcomBattle(_game, "");
		return;
	}
	// The first YES lands. A NO only counts for the player who said it: the craft leaves when everybody has said NO.
	CoopVoteRule::Ballot& answers = it->second.answers;
	if (_game->getCoopMod()->isSeparateCampaign())
		seat = answers.voters.front().seat; // only the craft's owner was asked
	answers.cast(seat, yes);
	if (!yes && patrol)
		it->second.patrol = true;
	if (answers.result(CoopVoteRule::Rule::FirstYes) == CoopVoteRule::Result::Open)
	{
		Log(LOG_INFO) << "[coop] host: a landing was answered with NO by player " << seat << ", "
			<< answers.count(CoopVoteRule::NO_ANSWER) << " still to answer";
		return;
	}
	SharedLandingPrompt prompt = it->second;
	_sharedLandingPending.erase(it);

	// The craft can be sold/destroyed/transferred while the other seat reads the
	// dialog, and `craft` is only a key here - re-validate before dereferencing.
	bool alive = false;
	for (auto* base : *_game->getSavedGame()->getBases())
	{
		for (auto* c : *base->getCrafts())
			if (c == craft) { alive = true; break; }
		if (alive) break;
	}
	if (!alive)
	{
		if (yes)
			SeparateEcon::refuseXcomBattle(_game, "");
		return;
	}

	// The landing is decided. Close the prompts that are still open: the host's own copy
	// here, the others' by land_close.
	closeLandingWindows(craft);
	if (_game->getCoopMod()->isSharedCampaign())
		SharedEcon::broadcastLandClose(_game, craft);
	else
		SeparateEcon::broadcastLandClose(_game, craft);
	// Close the host's OWN broker copy synchronously if it is on top (a client just
	// answered). If the host answered its own dialog, that copy already popped itself.
	// Do it before generating the battle so the stale dialog is not left underneath.
	// Only this craft's dialog: the host may be asking about a different craft.
	if (!hostDialogAnswered && !_game->getStates().empty())
	{
		ConfirmLandingState* top = dynamic_cast<ConfirmLandingState*>(_game->getStates().back());
		if (top && top->getCraft() == craft)
			_game->popState();
	}

	if (!yes)
	{
		// mirror ConfirmLandingState::btnNoClick, applied host-side
		if (prompt.patrol)
			craft->setDestination(0);
		else
			craft->returnToBase();
		return;
	}

	// issue #78 audit: the destination can despawn (site expiry sweep,
	// despawnEvenIfTargeted) while the commanding seat reads the dialog -
	// re-validate it like the craft above before generating a battle from it.
	{
		Target* dest = craft->getDestination();
		bool destAlive = false;
		if (dest)
		{
			for (auto* ms : *_game->getSavedGame()->getMissionSites())
				if (ms == dest) { destAlive = true; break; }
			if (!destAlive)
				for (auto* u : *_game->getSavedGame()->getUfos())
					if (u == dest && u->getStatus() != Ufo::DESTROYED) { destAlive = true; break; }
			if (!destAlive)
				for (auto* ab : *_game->getSavedGame()->getAlienBases())
					if (ab == dest) { destAlive = true; break; }
		}
		if (!destAlive)
		{
			craft->returnToBase();
			SeparateEcon::refuseXcomBattle(_game, "");
			return;
		}
	}

	// coop: the partner's answer can arrive while the host is off its geoscape (its own copy of this prompt still
	// queued) with a practice battle open - a preview or a base equipment screen. setBattleGame below frees that battle under the
	// screen showing it, which the debriefing returns to; close the host's screens down to the geoscape first. A battle on the
	// host's world here is always a practice one: a YES during a real battle was turned away above.
	if (_game->getSavedGame()->getSavedBattle())
		while (!_game->getStates().empty() && _game->getStates().back() != this)
			_game->popState();

	// Yes: generate the battle exactly as the host's own dialog would. Drive the
	// REAL state rather than duplicating its logic - its SHARED branch stamps the
	// ownership split onto the geoscape soldiers, runs the generator and ships
	// "battlehost", then pops itself. It must be ON the stack first:
	// that self-pop is what removes it.
	ConfirmLandingState* cls = new ConfirmLandingState(craft, prompt.missionTexture,
		prompt.globeTexture, prompt.shade);
	_game->pushState(cls);
	cls->btnYesClick(nullptr);
}

void GeoscapeState::queueXcomBattleRequest(Craft* craft, bool cydonia, bool yes, bool patrol)
{
	for (const auto& waiting : _xcomBattleRequests)
		if (waiting.craft == craft && waiting.cydonia == cydonia)
			return;
	_xcomBattleRequests.push_back(XcomBattleRequest{ craft, cydonia, yes, patrol });
	Log(LOG_INFO) << "[coop] host: an X-COM battle request waits for the globe";
}

void GeoscapeState::clearXcomBattleRequests()
{
	if (!_xcomBattleRequests.empty())
		Log(LOG_INFO) << "[coop] host: an X-COM battle request was dropped (the X-COM player left)";
	_xcomBattleRequests.clear();
}

/**
 * SHARED replica: a craft reached its patrol waypoint on the host (patrol_prompt). The
 * client's frozen time5Seconds never ran the arrival handler, so replicate its effects
 * here: pop the "reached destination" alert and clear the stale destination line +
 * orphan waypoint marker (which would otherwise render forever on the client).
 */
void GeoscapeState::clientCraftReachedWaypoint(Craft* craft)
{
	if (!craft) return;
	Target* dest = craft->getDestination();
	Waypoint* wp = dynamic_cast<Waypoint*>(dest);
	// Pop the same alert the host shows. Its ctor reads the destination name, so pop
	// BEFORE clearing _dest; skip while auto-patrolling, matching the host's gate.
	// Separate: only the craft owner is prompted, never an alien player.
	if (dest && !craft->getIsAutoPatrolling() && SeparateEcon::ownsCraft(_game, craft) && SeparateEcon::showsHostNotices(_game))
		popup(new CraftPatrolState(craft, _globe));
	craft->setDestination(0);
	// Prune the now-orphan waypoint (its last follower just left), mirroring the host's
	// unused-waypoint sweep. Other en-route craft keep their still-followed waypoints.
	if (wp && wp->getFollowers()->empty())
	{
		SavedGame* save = _game->getSavedGame();
		for (auto it = save->getWaypoints()->begin(); it != save->getWaypoints()->end(); ++it)
		{
			if (*it == wp) { delete *it; save->getWaypoints()->erase(it); break; }
		}
	}
}

void GeoscapeState::startSharedDogfight(Craft* craft, Ufo* ufo, bool ufoIsAttacking,
	bool startMinimized, bool harnessHold)
{
	if (!craft || !ufo || craft->isInDogfight())
		return;
	// a render-only replica window - the DogfightState ctor sets
	// _isReplicaView from the coop role; it renders the host's df_state stream
	// and never sims. ufoIsAttacking (from df_open) lets the ctor derive the same
	// static-per-fight fields (disable flags, initial mode) the host derived.
	DogfightState* df = new DogfightState(this, craft, ufo, ufoIsAttacking);
	df->harnessSetHold(harnessHold);
	// Presentation policy: a non-commanding seat opens minimized (an
	// icon it can click to spectate/command); the commanding seat opens full. INITIAL
	// minimize only - a per-machine VIEW choice (4); the world clock is gated by the
	// host's authoritative hostAnyOpen, never by this local minimize state.
	if (startMinimized) df->setMinimized(true);
	_dogfightsToBeStarted.push_back(df);
	if (!_dogfightStartTimer->isRunning())
	{
		_pause = true;
		timerReset();
		_globe->center(craft->getLongitude(), craft->getLatitude());
		startDogfight();
		_dogfightStartTimer->start();
	}
	_game->getMod()->playMusic("GMINTER");
}

/**
 * Returns the first free dogfight slot.
 * @return free slot
 */
// ---- Shared/replicated dogfight transport --------------------------

// HOST: a stable signature of the live membership set { _dogfights U
// _dogfightsToBeStarted } as sorted (craftType#craftId:ufoId:hk) tuples, so pure
// ordering churn never bumps the epoch.
static std::string dfMembershipSignature(const std::list<DogfightState*>& a,
                                         const std::list<DogfightState*>& b)
{
	std::vector<std::string> keys;
	for (auto* df : a)
	{
		if (!df->getCraft() || !df->getUfo()) continue;
		std::ostringstream k;
		k << df->getCraft()->getBase()->getName() << '@'
		  << df->getCraft()->getRules()->getType() << '#' << df->getCraft()->getId()
		  << ':' << df->getUfo()->getId() << ':' << (df->isUfoAttacking() ? 1 : 0);
		keys.push_back(k.str());
	}
	for (auto* df : b)
	{
		if (!df->getCraft() || !df->getUfo()) continue;
		std::ostringstream k;
		k << df->getCraft()->getBase()->getName() << '@'
		  << df->getCraft()->getRules()->getType() << '#' << df->getCraft()->getId()
		  << ':' << df->getUfo()->getId() << ':' << (df->isUfoAttacking() ? 1 : 0);
		keys.push_back(k.str());
	}
	std::sort(keys.begin(), keys.end());
	std::string sig;
	for (auto& k : keys) { sig += k; sig += '|'; }
	return sig;
}

/**
 * HOST: publish this tick's dogfights. df_open (reliable FIFO
 * shared_apply lane) carries the FULL membership set + a monotonically increasing
 * epoch, emitted only on a change (a new fight, an HK reshuffle, a fight ending -
 * all collapse to one df_open with the new set). df_state (the SNAP_DOGFIGHT
 * conflation slot: last-write-wins, freshest-only, NEVER the reliable FIFO) carries
 * one combined per-tick render frame over every live fight. Replicas diff-reconcile
 * their render-only windows against the df_open set and render the df_state frames.
 */
/**
 * Test-harness: the dogfight membership epoch this machine holds. On the
 * HOST it is _dfEpoch (the epoch it stamps onto every df_open/df_state); on a
 * REPLICA it is _dfReplicaEpoch (the epoch of the last df_open it adopted, which
 * guards df_state against the reshuffle race). A convergence test asserts the two
 * are equal in lock-step after an HK interrupt-all-and-restart.
 */
int GeoscapeState::harnessDogfightEpoch() const
{
	connectionTCP* coop = _game->getCoopMod();
	return (coop && coop->getServerOwner()) ? _dfEpoch : _dfReplicaEpoch;
}

void GeoscapeState::sharedBroadcastDogfights()
{
	connectionTCP* coop = _game->getCoopMod();
	if (!coop || !(coop->isSharedCampaign() || coop->isSeparateCampaign()) || !coop->getServerOwner())
		return;

	// 1) df_open on a membership change (epoch++), and whenever the set is due.
	std::string sig = dfMembershipSignature(_dogfights, _dogfightsToBeStarted);
	if (_dfSetUnsent || sig != _dfMembershipSig)
	{
		_dfSetUnsent = false;
		_dfMembershipSig = sig;
		++_dfEpoch;
		Json::Value payload;
		payload["epoch"] = _dfEpoch;
		Json::Value arr(Json::arrayValue);
		for (auto* df : _dogfights)
		{
			if (!df->getCraft() || !df->getUfo()) continue;
			Json::Value d;
			d["craftId"] = df->getCraft()->getId();
			d["craftType"] = df->getCraft()->getRules()->getType();
			d["baseId"] = SeparateEcon::baseIndex(_game, df->getCraft()->getBase());
			d["ufoId"] = df->getUfo()->getId();
			d["ufoIsAttacking"] = df->isUfoAttacking();
			d["commandingSeat"] = SharedEcon::lastCraftOrderSeat(df->getCraft());
			arr.append(d);
		}
		for (auto* df : _dogfightsToBeStarted)
		{
			if (!df->getCraft() || !df->getUfo()) continue;
			Json::Value d;
			d["craftId"] = df->getCraft()->getId();
			d["craftType"] = df->getCraft()->getRules()->getType();
			d["baseId"] = SeparateEcon::baseIndex(_game, df->getCraft()->getBase());
			d["ufoId"] = df->getUfo()->getId();
			d["ufoIsAttacking"] = df->isUfoAttacking();
			d["commandingSeat"] = SharedEcon::lastCraftOrderSeat(df->getCraft());
			arr.append(d);
		}
		payload["dogfights"] = arr;
		SharedEcon::submitLocalCmd(_game, "df_open", -1, payload);
	}

	// 2) df_state: one combined full-set frame per change on the conflation slot.
	if (!_dogfights.empty())
	{
		Json::Value root;
		root["state"] = "df_state";
		root["epoch"] = _dfEpoch;
		// host-authoritative "any window non-minimized on the host" (the replica clock gate).
		root["hostAnyOpen"] = (_minimizedDogfights < _dogfights.size());
		Json::Value frames(Json::arrayValue);
		for (auto* df : _dogfights)
		{
			Json::Value frame;
			df->buildStateFrame(frame);
			frames.append(frame);
		}
		root["frames"] = frames;
		coop->sendCoopSnapshotOnChange(SNAP_DOGFIGHT, root, COOP_DOGFIGHT_KEEPALIVE_MS);
	}
}

/**
 * REPLICA: adopt a df_open membership set - store it + the epoch (the
 * df_state guard) and reconcile the render-only windows toward it.
 */
void GeoscapeState::sharedApplyDogfightMembership(const Json::Value& dogfights, int epoch)
{
	_dfReplicaEpoch = epoch;
	_dfDesired.clear();
	if (dogfights.isArray())
	{
		for (Json::ArrayIndex i = 0; i < dogfights.size(); ++i)
		{
			const Json::Value& d = dogfights[i];
			DfMember m;
			m.baseId = d.get("baseId", -1).asInt();
			m.craftId = d.get("craftId", -1).asInt();
			m.craftType = d.get("craftType", "").asString();
			m.ufoId = d.get("ufoId", -1).asInt();
			m.ufoIsAttacking = d.get("ufoIsAttacking", false).asBool();
			m.commandingSeat = d.get("commandingSeat", -1).asInt();
			_dfDesired.push_back(m);
		}
	}
	sharedReconcileReplicaDogfights();
}

/**
 * REPLICA: make the open render-only window set EQUAL _dfDesired. Opens
 * a window as soon as both the craft and the (flying) UFO are replicated here (the
 * UFO arrives via the geo position snapshot, the craft via the streamed world);
 * closes any window whose tuple left the set (a fight that ended / an HK reshuffle).
 * Runs every think() so a window opens the moment its objects materialize.
 */
void GeoscapeState::sharedReconcileReplicaDogfights()
{
	connectionTCP* coop = _game->getCoopMod();
	if (!coop || !(coop->isSharedCampaign() || coop->isSeparateCampaign()) || coop->getServerOwner())
		return;
	SavedGame* save = _game->getSavedGame();
	if (!save) return;

	auto inDesired = [&](Craft* c, Ufo* u) -> bool
	{
		if (!c || !u) return false;
		if (coop->isSeparateCampaign() && !SeparateEcon::ownsCraft(_game, c))
			return false;
		int baseId = SeparateEcon::baseIndex(_game, c->getBase());
		for (auto& m : _dfDesired)
			if (m.craftId == c->getId() && m.ufoId == u->getId()
				&& (m.baseId < 0 || m.baseId == baseId)
				&& m.craftType == c->getRules()->getType())
				return true;
		return false;
	};

	// Close live windows no longer desired (handleDogfights() erases them next tick).
	for (auto* df : _dogfights)
		if (df->isReplicaView() && !df->dogfightEnded()
			&& !inDesired(df->getCraft(), df->getUfo()))
			df->closeReplicaWindow();
	// Drop still-pending windows the diff removed before they started.
	for (auto it = _dogfightsToBeStarted.begin(); it != _dogfightsToBeStarted.end(); )
	{
		DogfightState* df = *it;
		if (df->isReplicaView() && !inDesired(df->getCraft(), df->getUfo()))
		{
			delete df;
			it = _dogfightsToBeStarted.erase(it);
		}
		else ++it;
	}

	// Open a window for each desired tuple not already open.
	for (auto& m : _dfDesired)
	{
		bool open = false;
		for (auto* df : _dogfights)
			if (df->getCraft() && df->getUfo()
				&& (m.baseId < 0 || SeparateEcon::baseIndex(_game, df->getCraft()->getBase()) == m.baseId)
				&& df->getCraft()->getId() == m.craftId
				&& df->getUfo()->getId() == m.ufoId
				&& df->getCraft()->getRules()->getType() == m.craftType)
			{ open = true; break; }
		if (!open)
			for (auto* df : _dogfightsToBeStarted)
				if (df->getCraft() && df->getUfo()
					&& (m.baseId < 0 || SeparateEcon::baseIndex(_game, df->getCraft()->getBase()) == m.baseId)
					&& df->getCraft()->getId() == m.craftId
					&& df->getUfo()->getId() == m.ufoId
					&& df->getCraft()->getRules()->getType() == m.craftType)
				{ open = true; break; }
		if (open) continue;

		Craft* craft = nullptr;
		for (size_t bi = 0; bi < save->getBases()->size(); ++bi)
		{
			auto* b = save->getBases()->at(bi);
			if (m.baseId >= 0 && static_cast<int>(bi) != m.baseId) continue;
			for (auto* c : *b->getCrafts())
				if (c->getId() == m.craftId && c->getRules()->getType() == m.craftType)
				{ craft = c; break; }
			if (craft) break;
		}
		if (craft && coop->isSeparateCampaign()
			&& !SeparateEcon::ownsCraft(_game, craft))
			continue;
		Ufo* ufo = nullptr;
		for (auto* u : *save->getUfos())
			if (u->getId() == m.ufoId) { ufo = u; break; }
		// Both objects present, UFO still flying, craft free: open the replica window.
		// Minimize unless THIS machine is the commanding seat. A host-
		// commanded / HK craft has commandingSeat <= 0 -> the host commands it, so every
		// client (seat >= 1) opens the minimized icon; the commanding client opens full.
		if (craft && ufo && ufo->getStatus() == Ufo::FLYING && !craft->isInDogfight())
		{
			// Playtest: EVERY player sees the dogfight window in FULL when the craft
			// reaches the UFO - not just the last seat to command the craft. The old
			// commandingSeat-based minimize hid the fight from other players and drove
			// the "dogfight broken for clients" confusion. Always open full.
			startSharedDogfight(craft, ufo, m.ufoIsAttacking, false /*startMinimized*/);
		}
	}
}

/**
 * REPLICA: adopt a df_state frame set. Epoch-guarded: a frame set that
 * predates the replica's current df_open membership is a stale full-set frame
 * racing a reshuffle and is dropped. Each surviving frame is
 * routed to the matching render-only window by (craftId, craftType, ufoId).
 */
void GeoscapeState::sharedApplyDogfightState(const Json::Value& root)
{
	int epoch = root.get("epoch", 0).asInt();
	if (epoch < _dfReplicaEpoch)
		return; // stale: predates the current membership
	// Dual-clock fix: adopt the host's authoritative "any non-minimized window
	// open on the host". On a replica this gates the world clock (think()), so a
	// replica's own local minimize never desyncs its clock from the host.
	_dfHostAnyOpen = root.get("hostAnyOpen", _dfHostAnyOpen).asBool();
	const Json::Value& frames = root["frames"];
	if (!frames.isArray()) return;
	for (Json::ArrayIndex i = 0; i < frames.size(); ++i)
	{
		const Json::Value& f = frames[i];
		int craftId = f.get("craftId", -1).asInt();
		int baseId = f.get("baseId", -1).asInt();
		int ufoId = f.get("ufoId", -1).asInt();
		std::string craftType = f.get("craftType", "").asString();
		for (auto* df : _dogfights)
			if (df->isReplicaView() && df->getCraft() && df->getUfo()
				&& (baseId < 0 || SeparateEcon::baseIndex(_game, df->getCraft()->getBase()) == baseId)
				&& df->getCraft()->getId() == craftId
				&& df->getUfo()->getId() == ufoId
				&& df->getCraft()->getRules()->getType() == craftType)
			{
				df->applyFrame(f);
				break;
			}
	}
}

/**
 * HOST: apply a replicated df_cmd. Finds the authoritative DogfightState for
 * (craftId,craftType,ufoId) and drives the action through the SAME lane the local UI
 * uses (hostApplyStance / hostToggleWeapon / hostSelfDestruct), so all vanilla side
 * effects fire identically. Called from the g_cmdQ drain in receive-order, so
 * concurrent commands resolve last-received-wins. Minimize is a per-machine VIEW action
 * (4) and is intentionally a no-op here. Returns false if the pair is no longer a live
 * fight (a stale pre-reshuffle command -> the caller drops it + logs once, epoch guard).
 */
bool GeoscapeState::sharedApplyDogfightCmd(int baseId, int craftId, int ufoId, const std::string& craftType,
                                          const std::string& action, int arg)
{
	DogfightState* target = nullptr;
	for (auto* df : _dogfights)
		if (df->getCraft() && df->getUfo()
			&& (baseId < 0 || SeparateEcon::baseIndex(_game, df->getCraft()->getBase()) == baseId)
			&& df->getCraft()->getId() == craftId
			&& df->getUfo()->getId() == ufoId
			&& df->getCraft()->getRules()->getType() == craftType)
		{ target = df; break; }
	if (!target)
		return false; // stale: the (craft,ufo) left the live membership (epoch guard 6)

	if      (action == "standoff")     target->hostApplyStance(0);
	else if (action == "cautious")     target->hostApplyStance(1);
	else if (action == "standard")     target->hostApplyStance(2);
	else if (action == "aggressive")   target->hostApplyStance(3);
	else if (action == "disengage")    target->hostApplyStance(4);
	else if (action == "weaponToggle") target->hostToggleWeapon(arg);
	else if (action == "selfDestruct") target->hostSelfDestruct();
	else if (action == "minimize" || action == "restore")
	{
		// SHARED: per-machine VIEW state (4), no host effect. Separate: the owner's
		// window is the only visible one, so the owner's minimize/restore drives the
		// host copy that the world clock counts.
		if (_game->getCoopMod()->isSeparateCampaign() && !target->isLocallyVisible())
		{
			if (action == "minimize") target->hostMinimize();
			else target->setMinimized(false);
			_minimizedDogfights = minimizedDogfightsCount();
		}
	}
	return true;
}

int GeoscapeState::getFirstFreeDogfightSlot(bool onScreen)
{
	std::set<int> taken;
	for (auto* dfs : _dogfights)
	{
		if (!onScreen)
			taken.insert(dfs->getFightNumber());
		else if (dfs->isLocallyVisible())
			taken.insert(dfs->getInterceptionNumber());
	}
	int slotNo = 1;
	while (taken.count(slotNo))
	{
		++slotNo;
	}
	return slotNo;
}

/**
 * All dogfights count, because every player sees every window. In a Separate campaign each player sees only the windows
 * of the own crafts, so only the dogfights of the player who owns this craft count.
 */
size_t GeoscapeState::dogfightsBeside(const Craft* craft) const
{
	const bool ownOnly = connectionTCP::getCoopStatic() && _game->getCoopMod()->isSeparateCampaign();
	size_t count = 0;
	for (const auto* fights : { &_dogfights, &_dogfightsToBeStarted })
		for (const auto* dfs : *fights)
			if (!ownOnly || (dfs->getCraft()
				&& dfs->getCraft()->getBase()->getOwnerPlayerName() == craft->getBase()->getOwnerPlayerName()))
				++count;
	return count;
}

/**
 * Handle base defense
 * @param base Base to defend.
 * @param ufo Ufo attacking base.
 */
void GeoscapeState::handleBaseDefense(Base *base, Ufo *ufo)
{
	// Get the shade and texture for the globe at the location of the base, using the ufo position
	int texture, shade;
	double baseLon = ufo->getLongitude();
	double baseLat = ufo->getLatitude();
	_globe->getPolygonTextureAndShade(baseLon, baseLat, &texture, &shade);

	int ufoDamagePercentage = 0;
	if (_game->getMod()->getLessAliensDuringBaseDefense())
	{
		ufoDamagePercentage = ufo->getDamagePercentage();
	}

	// Whatever happens in the base defense, the UFO has finished its duty
	ufo->setStatus(Ufo::DESTROYED);

	// instant retaliation mission only spawns one UFO and then ends
	if (ufo->getMission()->getRules().getObjective() == OBJECTIVE_INSTANT_RETALIATION)
	{
		ufo->getMission()->setInterrupted(true);
	}

	if (ufo->getRules()->getMissilePower() != 0)
	{
		if (ufo->getRules()->getMissilePower() < 0)
		{
			// It's a nuclear warhead... Skynet knows no mercy
			showBaseDestroyed(base, ufo, true);
		}
		else
		{
			// This is an overkill, since we may not lose any hangar/craft, but doing it properly requires tons of changes
			_game->getSavedGame()->stopHuntingXcomCrafts(base);

			// coop: the hangars' craft, also at a base this machine has never shown, and what the base holds now
			if (_game->getCoopMod()->getCoopStatic()) base->assignCraftsToHangars();
			const Json::Value baseBefore = SharedEcon::baseDamageMark(_game, base);

			// This can either damage facilities (=replace them with some other facilities); or also destroy facilities
			base->damageFacilities(ufo);

			// don't forget to reset pre-cached stuff
			base->cleanupDefenses(true);

			// let the player know that some facilities were destroyed, but the base survived
			// (Separate: the base owner; a client owner's replica shows it from base_damaged)
			if (SeparateEcon::showBaseNotification(_game, base))
				popup(new BaseDestroyedState(base, ufo, true, true));
			// The damage roll is host-only RNG. Send the absolute resulting layout, and what went
			// with the facilities, so that no Shared or Separate replica keeps what the host just lost.
			SharedEcon::hostBaseDamaged(_game, base, ufo, baseBefore);
		}

		// continue mayhem?
		if (ufo->getRules()->getMissileStopChance() > 0 && RNG::percent(ufo->getRules()->getMissileStopChance()))
		{
			ufo->getMission()->setInterrupted(true);
		}
	}
	else if (base->getAvailableSoldiers(true, true) > 0 || !base->getVehicles()->empty())
	{

		// coop base defense
		if (connectionTCP::getCoopStatic() == true)
		{

			// fix
			if (_game->getSavedGame() && ufo->getCoop() == false)
			{

				std::vector<Base*>* bases = _game->getSavedGame()->getBases();
				size_t index = std::find(bases->begin(), bases->end(), base) - bases->begin();
				_game->getSavedGame()->setSelectedBase(index);

				_game->getCoopMod()->setGeoscapeState(this);
				_game->getCoopMod()->_isMainCampaignBaseDefense = true;

				// coop: snapshot the attacking UFO's parameters NOW. The coop base
				// defense is started later in startCoopMission(), by when this Ufo
				// has been freed - so capture the fields, never keep the pointer.
				g_coopBaseDefense.pending = true;
				g_coopBaseDefense.coop = ufo->getCoop();
				g_coopBaseDefense.lon = ufo->getLongitude();
				g_coopBaseDefense.lat = ufo->getLatitude();
				g_coopBaseDefense.damagePercentage = ufo->getDamagePercentage();
				g_coopBaseDefense.missionCustomDeploy = ufo->getCraftStats().missionCustomDeploy;
				g_coopBaseDefense.alienRace = ufo->getAlienRace();

				// Campaign base defense. The garrison is the campaign's one
				// world's roster, and the HOST (the only machine whose sim reaches this
				// handler - the replica's time sim is frozen) is the
				// battle authority. Stamp the in-battle control split from soldier
				// ownership (each soldier obeys its owner's seat, an unowned one the host),
				// then generate the battle host-side and ship "battlehost" via the
				// existing startCoopMission() path. The roster already holds both
				// players' soldiers, so none is merged in first. Mirrors the co-op
				// branch of ConfirmLandingState::btnYesClick for normal craft landings.
				if ((_game->getCoopMod()->isSharedCampaign() || _game->getCoopMod()->isSeparateCampaign()))
				{
					_game->getCoopMod()->setHost(true);
					for (auto* s : *base->getSoldiers())
					{
						s->setCoop(coopSeatOfOwner(s->getOwnerPlayerId()));
						s->setCoopBase(-1);
					}
					for (auto* v : *base->getVehicles())
					{
						if (_game->getCoopMod()->isSharedCampaign())
							v->setCoop(0);
						v->setCoopBase(-1);
					}
					startCoopMission();
					return;
				}

				// Every campaign took the arm above. Any other co-op base defense rides the SAME host-builds-and-ships
				// handshake as every other battle entry (skirmish/mission/Cydonia). Only
				// the coop server owner (the immutable battle host) generates and offers
				// the battle; the peer must NOT generate a local copy (that would be a
				// divergent second battle) - it receives the host's offer via
				// CoopHandshake::onOffer and lands straight in BattlescapeState. The
				// attacked base already holds BOTH players' garrison soldiers, so the
				// host generates the full battle with no soldier-transfer step. The
				// legacy changeHost/craftSoldiers wire messages are quarantined, so no
				// CoopState(77) two-machine assembly runs.
				if (connectionTCP::getServerOwner() == true)
				{
					_game->getCoopMod()->setHost(true);
					for (auto* s : *base->getSoldiers())
					{
						s->setCoop(coopSeatOfOwner(s->getOwnerPlayerId()));
						s->setCoopBase(-1);
					}
					for (auto* v : *base->getVehicles())
					{
						v->setCoop(0);
						v->setCoopBase(-1);
					}
					startCoopMission();
				}
				else
				{
					// Peer: never build a local base-defense battle. Clear the
					// one-shot so the deferred startCoopMission() can never fire
					// here, and await the host's offer (onOffer -> BattlescapeState).
					g_coopBaseDefense.pending = false;
				}

			}

		}
		else
		{

			SavedBattleGame* bgame = new SavedBattleGame(_game->getMod(), _game->getLanguage());
			_game->getSavedGame()->setBattleGame(bgame);
			bgame->setMissionType("STR_BASE_DEFENSE");
			BattlescapeGenerator bgen = BattlescapeGenerator(_game);
			bgen.setBase(base);
			bgen.setAlienCustomDeploy(_game->getMod()->getDeployment(ufo->getCraftStats().missionCustomDeploy));
			bgen.setAlienRace(ufo->getAlienRace());
			bgen.setWorldShade(shade);
			Texture* globeTexture = _game->getMod()->getGlobe()->getTexture(texture);
			bgen.setWorldTexture(globeTexture, globeTexture);
			bgen.setUfoDamagePercentage(ufoDamagePercentage);
			bgen.run();
			_pause = true;
			_game->pushState(new BriefingState(0, base));

		}

	}
	else
	{
		// Please garrison your bases in future
		showBaseDestroyed(base, ufo, false);
	}
}

/**
 * A base was lost. Separate host: a base the host seat does not own is removed at
 * once (its owner's replica gets base_destroyed and shows the loss), so the loss
 * never waits for the host to click OK; the host gets the same notice a replica
 * shows. Everyone else gets the vanilla dialog, which removes the base on OK.
 * A host that plays the aliens owns no base, so it takes the first way: it is told
 * that its forces destroyed the base, and the ending after X-COM's last one opens
 * when it closes that window.
 */
void GeoscapeState::showBaseDestroyed(Base* base, Ufo* ufo, bool missiles)
{
	if (_game->getCoopMod()->getServerOwner() && !SeparateEcon::showBaseNotification(_game, base))
	{
		const std::string baseName = base->getName();
		BaseDestroyedState* destroyed = new BaseDestroyedState(base, ufo, missiles, false);
		destroyed->removeBase();
		delete destroyed;
		const RuleInterface* itf = _game->getMod()->getInterface("geoscape");
		SavedGame* save = _game->getSavedGame();
		const bool alienHere = save->pvpOneWorldAlienHere();
		popup(new ErrorMessageState(
			tr(SharedEcon::baseDestroyedText(_game, missiles)).arg(baseName),
			_palette, itf->getElement("genericWindow")->color, "BACK01.SCR",
			itf->getElement("palette")->color), alienHere);
		if (alienHere && save->getBases()->empty())
		{
			// The loss check in time5Seconds() runs on the clock, and the clock stands while the X-COM player still has a
			// window open. This player's ending depends on its own window only, so it is queued behind it here.
			save->setEnding(END_LOSE);
			_coopLossCutscenePushed = true;
			if (save->isIronman())
				popup(new SaveGameState(OPT_GEOSCAPE, SAVE_IRONMAN, _palette));
			popup(new CutsceneState(_game->getMod()->getLoseDefeatCutscene()));
		}
		return;
	}
	popup(new BaseDestroyedState(base, ufo, missiles, false));
}

/**
 * Determine the alien missions to start this month.
 */
void GeoscapeState::determineAlienMissions(bool isNewMonth, const RuleEvent* p_eventRules,
	const std::string& eventOwnerPlayerName)
{

	SavedGame *save = _game->getSavedGame();
	AlienStrategy &strategy = save->getAlienStrategy();
	Mod *mod = _game->getMod();
	// Arc scripts run before mission scripts and may grant research during this
	// same monthly pass. Preserve the profiles as they were when mission
	// selection began, otherwise a reward granted to multiple profiles can make
	// a faction finale look common and strip its owner.
	const auto initialSeparatePlayers = save->getSeparateCampaign().getPlayers();
	const bool differentFactions = save->getSeparateCampaign().haveDifferentFactions();
	// coop: the players whose conditions a script may read, in the order in which they are asked. A script counts when all its
	// conditions hold for one of them, and the first one is its player. One empty name: the whole campaign, as in a solo game.
	std::vector<std::string> scriptPlayers(1);
	std::vector<std::string> waitingFactions; // coop: the players whose faction waits for its finale
	if (_game->getCoopMod()->isSeparateEconomy())
	{
		// Owners are roster names: every consumer (event popups, mission access,
		// arrivals) compares them with seatName(). Profiles are reconciled to the
		// roster at load (CampaignData::reconcilePlayerNames), so a pending
		// faction owner keeps its profile under the roster name.
		std::vector<std::string> profileNames;
		for (const std::string& name : save->economyPlayers())
			if (!name.empty() && initialSeparatePlayers.count(name) != 0)
				profileNames.push_back(name);
		// Same rotation order as the profile map the cursor was saved against.
		std::sort(profileNames.begin(), profileNames.end());
		// An event's mission scripts belong to the event's owner. They take no turn
		// in the monthly order and never consume a pending faction recheck.
		if (p_eventRules)
			scriptPlayers.front() = eventOwnerPlayerName;
		else
		{
			waitingFactions = save->getSeparateCampaign().getPendingFactionRechecks();
			const std::vector<std::string> asked = save->getSeparateCampaign().monthPlayers(profileNames);
			if (!asked.empty()) scriptPlayers = asked;
		}
	}
	// coop: what the conditions below read. readFor() sets it to one player.
	std::string missionOwner;
	bool forcedFactionRecheck = false, playerFactionScripts = false;
	GameDifficulty missionDifficulty = save->getDifficulty();
	int currentScore = 0;
	int64_t currentFunds = 0;
	std::unordered_set<std::string> xcomBaseRegions;
	std::unordered_set<std::string> xcomBaseCountries;
	auto missionResearched = [&](const RuleResearch* topic)
	{
		// A missing rule is not researched.
		if (!topic)
			return false;
		return missionOwner.empty() ? save->isResearched(topic)
			: save->isResearchedForPlayer(topic, missionOwner, false);
	};
	int month = _game->getSavedGame()->getMonthsPassed();
	auto readFor = [&](const std::string& player)
	{
		missionOwner = player;
		playerFactionScripts = !missionOwner.empty() && differentFactions;
		forcedFactionRecheck = std::any_of(waitingFactions.begin(), waitingFactions.end(), [&](const std::string& waiting)
			{ return save->getSeparateCampaign().isSameFaction(waiting, player); });
		missionDifficulty = save->getDifficulty();
		if (_game->getCoopMod()->isSeparateEconomy())
			missionDifficulty = static_cast<GameDifficulty>(
				save->getSeparateCampaign().getFactionDifficulty(
					missionOwner, static_cast<int>(missionDifficulty)));
		currentScore = save->getCurrentScore(month); // _monthsPassed was already increased by 1
		if (playerFactionScripts)
		{
			save->getSeparateCampaign().ensureFactionScores(
				save->economyPlayers(), save->getResearchScores().size());
			const size_t scoreIndex = save->getResearchScores().empty()
				? 0 : save->getResearchScores().size() - 1;
			currentScore += save->getSeparateCampaign().getFactionScore(
				missionOwner, scoreIndex);
		}
		int performanceBonus = mod->getPerformanceBonus(currentScore);
		if (performanceBonus < 0)
		{
			performanceBonus = 0; // bonus only, no malus
		}
		currentFunds = save->getFunds();
		if (playerFactionScripts)
		{
			if (const auto* funds = save->getSeparateCampaign().getPlayerFunds(missionOwner))
				if (!funds->empty()) currentFunds = funds->back();
		}
		if (isNewMonth)
		{
			if (playerFactionScripts)
			{
				const int64_t normalNet = save->getCountryFunding()
					- SeparateEcon::playerMaintenance(_game, missionOwner);
				currentFunds += normalNet / static_cast<int64_t>(save->economyPlayers().size());
			}
			else
			{
				currentFunds += save->getCountryFunding() + performanceBonus
					- save->getBaseMaintenance(); // peek into the next month
			}
		}
		xcomBaseRegions.clear();
		xcomBaseCountries.clear();
		for (auto* xcomBase : *save->getBases())
		{
			if (playerFactionScripts && !xcomBase->isOwnedByPlayer(missionOwner)) continue;
			auto* region = save->locateRegion(*xcomBase);
			if (region)
			{
				xcomBaseRegions.insert(region->getRules()->getType());
			}
			auto* country = save->locateCountry(*xcomBase);
			if (country)
			{
				xcomBaseCountries.insert(country->getRules()->getType());
			}
		}
		return true;
	};
	auto missionRuns = [&](const std::string& name)
	{
		// A run is written to one place only: its owner's profile, or here when it belongs to every player. The limits
		// count both.
		return strategy.getMissionsRun(name) + (playerFactionScripts
			? save->getSeparateCampaign().getMissionRuns(missionOwner, name) : 0);
	};
	auto missionMarkers = [&](const std::string& name)
	{
		// Every site and alien base that got this marker, but for those of another faction's own missions.
		return save->getLastId(name) - (playerFactionScripts
			? save->getSeparateCampaign().getOtherPlayersMissionMarkers(missionOwner, name) : 0);
	};
	auto itemObtained = [&](const std::string& type)
	{
		if (!playerFactionScripts) return save->isItemObtained(type, mod);
		const RuleItem* item = mod->getItem(type);
		if (!item) return false;
		for (Base* base : *save->getBases())
			if (base && base->isOwnedByPlayer(missionOwner))
			{
				if (base->getStorageItems()->getItem(item) > 0) return true;
				for (Craft* craft : *base->getCrafts())
					if (craft->getItems()->getItem(item) > 0) return true;
			}
		return false;
	};
	auto facilityBuilt = [&](const std::string& type)
	{
		if (!playerFactionScripts) return save->isFacilityBuilt(type);
		for (Base* base : *save->getBases())
			if (base && base->isOwnedByPlayer(missionOwner))
				for (BaseFacility* facility : *base->getFacilities())
					if (facility->getBuildTime() == 0
						&& facility->getRules()->getType() == type) return true;
		return false;
	};
	auto soldierHired = [&](const std::string& type)
	{
		if (!playerFactionScripts) return save->isSoldierTypeHired(type);
		for (Base* base : *save->getBases())
			if (base && base->isOwnedByPlayer(missionOwner))
				for (Soldier* soldier : *base->getSoldiers())
					if (soldier->getRules()->getType() == type) return true;
		return false;
	};
	auto eventGenerated = [&](const std::string& name)
	{
		// the common events and those of the player's faction
		return save->wasEventGenerated(name) || (playerFactionScripts
			&& save->getSeparateCampaign().wasEventGenerated(missionOwner, name));
	};
	std::vector<RuleMissionScript*> availableMissions;
	std::map<const RuleMissionScript*, std::string> missionScriptOf; // coop: the player who fulfils it
	std::unordered_map<int, bool> conditions;

	std::unordered_set<std::string> pactCountries;
	for (auto* country : *save->getCountries())
	{
		if (country->getPact())
		{
			pactCountries.insert(country->getRules()->getType());
		}
	}

	// sorry to interrupt, but before we start determining the actual monthly missions, let's determine and/or adjust our overall game plan
	if (isNewMonth)
	{
		std::map<std::string, std::vector<RuleArcScript*> > arcScriptsOf; // coop: by player

		// coop: a story topic adds no mission, so with private research every player who fulfils a script gets its topics.
		// The first month of the campaign is one pass per faction: its first player's research is copied to the others.
		const bool privateArcs = !scriptPlayers.front().empty() && save->usesSeparatePrivateResearch();
		std::vector<std::string> arcPlayers = scriptPlayers;
		if (privateArcs && month == 0)
		{
			arcPlayers.clear();
			const std::map<std::string, std::string> firstOfFaction = coopFirstOfFaction(save);
			for (const std::string& name : save->economyPlayers())
			{
				const auto first = firstOfFaction.find(save->getSeparateCampaign().getPlayerFaction(name));
				if (first != firstOfFaction.end() && first->second == name
					&& std::find(scriptPlayers.begin(), scriptPlayers.end(), name) != scriptPlayers.end())
					arcPlayers.push_back(name);
			}
			// A second player with a faction of its own plays the first day in a world of its own first. Only its own
			// topics count there: a pass for the host would file the host's topics with the one base there is.
			if (_game->getCoopMod()->isInitialSeparateContributionWorld())
				arcPlayers.assign(1, connectionTCP::seatName(connectionTCP::localSeat()));
		}

		// first we need to build a list of "valid" commands
		for (auto& scriptName : *mod->getArcScriptList())
		{
			RuleArcScript* arcScript = mod->getArcScript(scriptName);

			// level one condition check: make sure we're within our time constraints
			for (const std::string& player : arcPlayers)
			if (readFor(player) && arcScript->getFirstMonth() <= month &&
				(arcScript->getLastMonth() >= month || arcScript->getLastMonth() == -1) &&
				// and make sure we satisfy the difficulty restrictions
				(month < 1 || arcScript->getMinScore() <= currentScore) &&
				(month < 1 || arcScript->getMaxScore() >= currentScore) &&
				(month < 1 || arcScript->getMinFunds() <= currentFunds) &&
				(month < 1 || arcScript->getMaxFunds() >= currentFunds) &&
				arcScript->getMinDifficulty() <= missionDifficulty &&
				arcScript->getMaxDifficulty() >= missionDifficulty)
			{
				// level two condition check: make sure we meet any research requirements, if any.
				bool triggerHappy = true;
				for (auto& trigger : arcScript->getResearchTriggers())
				{
					triggerHappy = (missionResearched(trigger.first) == trigger.second);
					if (!triggerHappy)
						break;
				}
				if (triggerHappy)
				{
					// check counters
					if (arcScript->getCounterMin() > 0)
					{
						if (!arcScript->getMissionVarName().empty() && arcScript->getCounterMin() > missionRuns(arcScript->getMissionVarName()))
						{
							triggerHappy = false;
						}
						if (!arcScript->getMissionMarkerName().empty() && arcScript->getCounterMin() > missionMarkers(arcScript->getMissionMarkerName()))
						{
							triggerHappy = false;
						}
					}
					if (triggerHappy && arcScript->getCounterMax() != -1)
					{
						if (!arcScript->getMissionVarName().empty() && arcScript->getCounterMax() < missionRuns(arcScript->getMissionVarName()))
						{
							triggerHappy = false;
						}
						if (!arcScript->getMissionMarkerName().empty() && arcScript->getCounterMax() < missionMarkers(arcScript->getMissionMarkerName()))
						{
							triggerHappy = false;
						}
					}
				}
				if (triggerHappy)
				{
					// item requirements
					for (auto& triggerItem : arcScript->getItemTriggers())
					{
						triggerHappy = (itemObtained(triggerItem.first) == triggerItem.second);
						if (!triggerHappy)
							break;
					}
				}
				if (triggerHappy)
				{
					// facility requirements
					for (auto& triggerFacility : arcScript->getFacilityTriggers())
					{
						triggerHappy = (facilityBuilt(triggerFacility.first) == triggerFacility.second);
						if (!triggerHappy)
							break;
					}
				}
				if (triggerHappy)
				{
					// soldier type requirements
					for (auto& triggerSoldierType : arcScript->getSoldierTypeTriggers())
					{
						triggerHappy = (soldierHired(triggerSoldierType.first) == triggerSoldierType.second);
						if (!triggerHappy)
							break;
					}
				}
				if (triggerHappy)
				{
					// xcom base requirements
					for (auto& triggerXcomBase : arcScript->getXcomBaseInRegionTriggers())
					{
						bool found = (xcomBaseRegions.find(triggerXcomBase.first) != xcomBaseRegions.end());
						triggerHappy = (found == triggerXcomBase.second);
						if (!triggerHappy)
							break;
					}
				}
				if (triggerHappy)
				{
					// xcom base requirements by country
					for (auto& triggerXcomBase2 : arcScript->getXcomBaseInCountryTriggers())
					{
						bool found = (xcomBaseCountries.find(triggerXcomBase2.first) != xcomBaseCountries.end());
						triggerHappy = (found == triggerXcomBase2.second);
						if (!triggerHappy)
							break;
					}
				}
				if (triggerHappy)
				{
					// country with pact
					for (auto& triggerPact : arcScript->getPactCountryTriggers())
					{
						bool found = (pactCountries.find(triggerPact.first) != pactCountries.end());
						triggerHappy = (found == triggerPact.second);
						if (!triggerHappy)
							break;
					}
				}
				// level three condition check: does random chance favour this command's execution?
				if (triggerHappy)
				{
					if (RNG::percent(arcScript->getExecutionOdds()))
						arcScriptsOf[player].push_back(arcScript);
					if (!privateArcs)
						break; // coop: one research list, one roll
				}
			}
		}

		const Json::Value h17cArcMark = save->getMonthsPassed() > 0 ? SharedEcon::eventMark(_game) : Json::Value(); // coop: month 0 rides the first world stream
		for (const std::string& player : arcPlayers)
		{
			readFor(player);
			// With private Separate research each player's topics belong to that
			// player, like an owned geoscape event. The host grants every player's
			// topics but opens an arc's Ufopaedia article only for its own player's. In the first month the topics, and so
			// the articles, are those of all players of the faction, but for one who knows the topic from its own first day.
			// Shared research, PvP,
			// SHARED and single-player campaigns open every arc article as before. The alien player of a PvP campaign on one
			// world opens none: they go to the X-COM player.
			std::vector<std::string> arcTopics; // coop: what this pass grants, in order
			// Notes a topic just before it is granted, and tells whether its article opens here.
			auto noteArcTopic = [&](const RuleResearch* topic)
			{
				if (!topic) return false;
				std::vector<std::string> readers; // none named: everybody
				if (privateArcs)
					for (const std::string& name : save->economyPlayers())
						if (name == player || (month == 0 && !save->isResearchedForPlayer(topic, name, false)
								&& save->getSeparateCampaign().isSameFaction(name, player)))
							readers.push_back(name);
				arcTopics.push_back(topic->getName());
				// the later months send the topics themselves below, and each machine opens its articles
				if (!h17cArcMark.isNull() || month == 0) SharedEcon::noteGrantArticle(_game, topic, readers);
				return (readers.empty() || std::find(readers.begin(), readers.end(),
					connectionTCP::seatName(connectionTCP::localSeat())) != readers.end())
					&& SeparateEcon::showsHostNotices(_game);
			};

			// coop: whose research an arc's topics go to. Factions and private research have their own arcs per player, so the
			// topics are that player's. The month-zero topics seed the research of the whole faction from the first base.
			Base* arcBase = save->getBases()->empty() ? nullptr : save->getBases()->front();
			if (playerFactionScripts || (privateArcs && month > 0))
			{
				Base* ownBase = nullptr;
				for (Base* base : *save->getBases())
					if (base && base->isOwnedByPlayer(missionOwner))
					{
						ownBase = base;
						break;
					}
				if (ownBase)
					arcBase = ownBase;
				else if (privateArcs)
					continue; // a player without a base has nowhere to file a topic: asked again next month
			}

			// start processing command array
			for (auto* arcCommand : arcScriptsOf[player])
			{
				// to remember stuff we can still enable
				std::vector<std::string> disabledSeqArcs;
				WeightedOptions disabledRngArcs;

				int arcsEnabled = 0;
				// level four condition check: check maxArcs (duplicates count, arcs enabled by other commands or in any other way count too!)
				{
					for (auto* seqArc : arcCommand->getSequentialArcs())
					{
						if (missionResearched(seqArc))
							++arcsEnabled;
						else
							disabledSeqArcs.push_back(seqArc->getName());
					}
					WeightedOptions tmp = arcCommand->getRandomArcs(); // copy for the iterator, because of getNames()
					disabledRngArcs = tmp; // copy for us to modify
					for (auto& rngArc : tmp.getNames())
					{
						auto* research = mod->getResearch(rngArc, true);
						if (missionResearched(research))
						{
							++arcsEnabled;
							disabledRngArcs.set(research->getName(), 0); // delete
						}
					}
				}
				Base* hq = arcBase;
				bool canAddOneMore = arcCommand->getMaxArcs() == -1 || arcCommand->getMaxArcs() > arcsEnabled;
				if (canAddOneMore && !disabledSeqArcs.empty())
				{
					auto* ruleResearchSeq = mod->getResearch(disabledSeqArcs.front(), true); // take first
					const bool showArcArticles = noteArcTopic(ruleResearchSeq); // coop: whose article vanilla opens below
					save->addFinishedResearch(ruleResearchSeq, mod, hq, true);
					++arcsEnabled;
					if (ruleResearchSeq)
					{
						if (ruleResearchSeq->getLookup())
						{
							save->addFinishedResearch(ruleResearchSeq->getLookup(), mod, hq, true);
							if (showArcArticles)
								Ufopaedia::openArticle(_game, ruleResearchSeq->getLookup()->getName());
						}
						else
						{
							if (showArcArticles)
								Ufopaedia::openArticle(_game, ruleResearchSeq->getName());
						}
					}
				}
				canAddOneMore = arcCommand->getMaxArcs() == -1 || arcCommand->getMaxArcs() > arcsEnabled;
				if (canAddOneMore && !disabledRngArcs.empty())
				{
					auto* ruleResearchRng = mod->getResearch(disabledRngArcs.choose(), true); // take random
					const bool showArcArticles = noteArcTopic(ruleResearchRng); // coop: whose article vanilla opens below
					save->addFinishedResearch(ruleResearchRng, mod, hq, true);
					++arcsEnabled; // for good measure :)
					if (ruleResearchRng)
					{
						if (ruleResearchRng->getLookup())
						{
							save->addFinishedResearch(ruleResearchRng->getLookup(), mod, hq, true);
							if (showArcArticles)
								Ufopaedia::openArticle(_game, ruleResearchRng->getLookup()->getName());
						}
						else
						{
							if (showArcArticles)
								Ufopaedia::openArticle(_game, ruleResearchRng->getName());
						}
					}
				}
			}
			if (h17cArcMark.isNull() && save->getMonthsPassed() > 0) SharedEcon::hostArcResearch(_game, arcBase, missionOwner, arcTopics);
		}
		SharedEcon::hostResearchGrant(_game, h17cArcMark, "arc", false); // coop: no score - the monthly roll carries the ended month
	}

	// well, here it is, ladies and gents, the nuts and bolts behind the geoscape mission scheduling.
	const std::vector<std::string>* scriptList = isNewMonth ? mod->getMissionScriptList() : mod->getAdhocScriptList();

	// first we need to build a list of "valid" commands
	for (auto& missionScriptName : *scriptList)
	{
		RuleMissionScript *command = isNewMonth ? mod->getMissionScript(missionScriptName) : mod->getAdhocScript(missionScriptName);
		bool completedFactionAlreadyRan = false;
		if (!scriptPlayers.front().empty() && differentFactions && command->getMaxRuns() > 0
			&& !command->getVarName().empty())
		{
			for (const auto& player : initialSeparatePlayers)
				if (save->getSeparateCampaign().isPlayerFactionCompleted(player.first)
					&& player.second.missionRuns.count(command->getVarName()) != 0
					&& player.second.missionRuns.at(command->getVarName()) >= command->getMaxRuns())
				{
					completedFactionAlreadyRan = true;
					break;
				}
		}
		// A completed faction's one-shot finale must not be generated again for
		// the next faction merely because both profiles now expose its research.
		if (completedFactionAlreadyRan) continue;

		// level zero condition check: filter adhoc mission scripts by tags
		if (!isNewMonth && p_eventRules)
		{
			bool matchFound = false;
			for (auto& atag : p_eventRules->getAdhocMissionScriptTags())
			{
				for (auto& btag : command->getAdhocMissionScriptTags())
				{
					if (atag == btag) matchFound = true;
					break;
				}
				if (matchFound) break;
			}
			if (!matchFound) continue;
		}

			// level one condition check: make sure we're within our time constraints
		for (const std::string& player : scriptPlayers)
		if (readFor(player) && command->getFirstMonth() <= month &&
			(command->getLastMonth() >= month || command->getLastMonth() == -1) &&
			// make sure we haven't hit our run limit, if we have one
			(command->getMaxRuns() == -1 ||	command->getMaxRuns() > missionRuns(command->getVarName())) &&
			// and make sure we satisfy the difficulty restrictions
			(month < 1 || command->getMinScore() <= currentScore) &&
			(month < 1 || command->getMaxScore() >= currentScore) &&
			(month < 1 || command->getMinFunds() <= currentFunds) &&
			(month < 1 || command->getMaxFunds() >= currentFunds) &&
			command->getMinDifficulty() <= missionDifficulty &&
			command->getMaxDifficulty() >= missionDifficulty)
		{
			// level two condition check: make sure we meet any research requirements, if any.
			bool triggerHappy = true;
			for (auto& triggerResearch : command->getResearchTriggers())
			{
				triggerHappy = (missionResearched(triggerResearch.first) == triggerResearch.second);
				if (!triggerHappy)
					break;
			}
			if (triggerHappy)
			{
				// check counters
				if (command->getCounterMin() > 0)
				{
					if (!command->getMissionVarName().empty() && command->getCounterMin() > missionRuns(command->getMissionVarName()))
					{
						triggerHappy = false;
					}
					if (!command->getMissionMarkerName().empty() && command->getCounterMin() > missionMarkers(command->getMissionMarkerName()))
					{
						triggerHappy = false;
					}
				}
				if (triggerHappy && command->getCounterMax() != -1)
				{
					if (!command->getMissionVarName().empty() && command->getCounterMax() < missionRuns(command->getMissionVarName()))
					{
						triggerHappy = false;
					}
					if (!command->getMissionMarkerName().empty() && command->getCounterMax() < missionMarkers(command->getMissionMarkerName()))
					{
						triggerHappy = false;
					}
				}
			}
			if (triggerHappy)
			{
				// item requirements
				for (auto& triggerItem : command->getItemTriggers())
				{
					triggerHappy = (itemObtained(triggerItem.first) == triggerItem.second);
					if (!triggerHappy)
						break;
				}
			}
			if (triggerHappy)
			{
				// facility requirements
				for (auto& triggerFacility : command->getFacilityTriggers())
				{
					triggerHappy = (facilityBuilt(triggerFacility.first) == triggerFacility.second);
					if (!triggerHappy)
						break;
				}
			}
			if (triggerHappy)
			{
				// soldier type requirements
				for (auto& triggerSoldierType : command->getSoldierTypeTriggers())
				{
					triggerHappy = (soldierHired(triggerSoldierType.first) == triggerSoldierType.second);
					if (!triggerHappy)
						break;
				}
			}
			if (triggerHappy)
			{
				// xcom base requirements
				for (auto& triggerXcomBase : command->getXcomBaseInRegionTriggers())
				{
					bool found = (xcomBaseRegions.find(triggerXcomBase.first) != xcomBaseRegions.end());
					triggerHappy = (found == triggerXcomBase.second);
					if (!triggerHappy)
						break;
				}
			}
			if (triggerHappy)
			{
				// xcom base requirements by country
				for (auto& triggerXcomBase2 : command->getXcomBaseInCountryTriggers())
				{
					bool found = (xcomBaseCountries.find(triggerXcomBase2.first) != xcomBaseCountries.end());
					triggerHappy = (found == triggerXcomBase2.second);
					if (!triggerHappy)
						break;
				}
			}
			if (triggerHappy)
			{
				// country with pact
				for (auto& triggerPact : command->getPactCountryTriggers())
				{
					bool found = (pactCountries.find(triggerPact.first) != pactCountries.end());
					triggerHappy = (found == triggerPact.second);
					if (!triggerHappy)
						break;
				}
			}
			// levels one and two passed: insert this command into the array.
			if (triggerHappy)
			{
				availableMissions.push_back(command);
				missionScriptOf[command] = player;
				break; // coop: one script runs once, also when several players fulfil it
			}
		}
	}

	// start processing command array.
	for (auto* command : availableMissions)
	{
		readFor(missionScriptOf[command]);
		bool process = true;
		bool success = false;
		// level three condition check: make sure our conditionals are met, if any. this list is dynamic, and must be checked here.
		for (int condition : command->getConditionals())
		{
			if (!process)
			{
				break; // loop finished
			}
			auto found = conditions.find(std::abs(condition));
			// just an FYI: if you add a 0 to your conditionals, this flag will never resolve to true, and your command will never run.
			process = (found == conditions.end() || (found->second == true && condition > 0) || (found->second == false && condition < 0));
		}
		if (command->getLabel() > 0 && conditions.find(command->getLabel()) != conditions.end())
		{
			std::ostringstream ss;
			ss << "Mission generator encountered an error: multiple commands: " << command->getType() << " and ";
			for (auto* command2 : availableMissions)
			{
				if (command->getLabel() == command2->getLabel() && command2 != command)
				{
					ss << command2->getType() << ", ";
				}
			}
			ss  << "are sharing the same label: " << command->getLabel();
			throw Exception(ss.str());
		}
		// level four condition check: does random chance favour this command's execution?
		if (process)
		{
			bool rngret = RNG::percent(command->getExecutionOdds());
			if (Options::verboseLogging && Options::oxceGeoscapeDebugLogMaxEntries > 0)
			{
				std::ostringstream ss;
				ss << "month: " << month;
				ss << " script: " << command->getType();
				ss << " odds: " << command->getExecutionOdds();
				ss << " rng: " << rngret;
				save->getGeoscapeDebugLog().push_back(ss.str());
			}
			if (rngret)
			{
				// good news, little command pointer! you're FDA approved! off to the main processing facility with you!
				std::string commandOwner;
				if (!missionOwner.empty()
					&& save->getSeparateCampaign().haveDifferentFactions())
				{
					// A normal mission remains common to both players. Ownership is
					// attached only when this script's difficulty range excludes at
					// least one configured faction (mods such as Rosigma/XCOM Files use
					// difficulty as their faction selector).
					bool factionRestricted = false;
					// The player profiles store topics by name.
					std::map<std::string, bool> researchTriggerNames;
					for (const auto& trigger : command->getResearchTriggers())
						researchTriggerNames[trigger.first ? trigger.first->getName() : std::string()] = trigger.second;
					for (const auto& playerEntry : initialSeparatePlayers)
					{
						const std::string& playerName = playerEntry.first;
						GameDifficulty playerDifficulty = static_cast<GameDifficulty>(
							save->getSeparateCampaign().getFactionDifficulty(
								playerName, static_cast<int>(save->getDifficulty())));
						if (command->getMinDifficulty() > playerDifficulty
							|| command->getMaxDifficulty() < playerDifficulty)
						{
							factionRestricted = true;
							break;
						}
						for (const auto& trigger : researchTriggerNames)
						{
							const bool initiallyResearched =
								playerEntry.second.completedResearch.count(trigger.first) != 0;
							if (initiallyResearched != trigger.second)
							{
								factionRestricted = true;
								break;
							}
						}
						if (factionRestricted) break;
					}
					if (!factionRestricted)
						for (const auto& trigger : researchTriggerNames)
						{
							bool first = true;
							bool expected = false;
							for (const auto& playerEntry : initialSeparatePlayers)
							{
								bool present = save->getSeparateCampaign().hasFactionResearch(
									playerEntry.first, trigger.first);
								if (first) { expected = present; first = false; }
								else if (present != expected) { factionRestricted = true; break; }
							}
							if (factionRestricted) break;
						}
					// Winning one faction queues an immediate recheck for every unfinished
					// faction.  Its one-shot research-gated finale remains owned by that
					// queued player even if a mod arc has copied the trigger topics into
					// another profile.  Ordinary repeatable/shared missions are unaffected.
					const bool queuedFactionFinale = forcedFactionRecheck
						&& command->getMaxRuns() > 0
						&& !command->getVarName().empty()
						&& !command->getResearchTriggers().empty();
					if (factionRestricted || queuedFactionFinale) commandOwner = missionOwner;
				}
				success = processCommand(command, commandOwner);
			}

		}
		if (command->getLabel() > 0)
		{
			// tsk, tsk. you really should be careful with these unique labels, they're supposed to be unique.
			if (conditions.find(command->getLabel()) != conditions.end())
			{
				throw Exception("Error in mission scripts: " + command->getType() + ". Two or more commands sharing the same label. That's bad, Mmmkay?");
			}
			// keep track of what happened to this command, so others may reference it.
			conditions[command->getLabel()] = success;
		}
	}

	// after the mission scripts, it's time for the event scripts
	if (isNewMonth)
	{
		std::vector<std::pair<RuleEventScript*, std::string> > relevantEventScripts; // coop: with the player who fulfils it

		// first we need to build a list of "valid" commands
		for (auto& scriptName : *mod->getEventScriptList())
		{
			RuleEventScript *eventScript = mod->getEventScript(scriptName);

			// level one condition check: make sure we're within our time constraints
			for (const std::string& player : scriptPlayers)
			if (readFor(player) && eventScript->getFirstMonth() <= month &&
				(eventScript->getLastMonth() >= month || eventScript->getLastMonth() == -1) &&
				// and make sure we satisfy the difficulty restrictions
				(month < 1 || eventScript->getMinScore() <= currentScore) &&
				(month < 1 || eventScript->getMaxScore() >= currentScore) &&
				(month < 1 || eventScript->getMinFunds() <= currentFunds) &&
				(month < 1 || eventScript->getMaxFunds() >= currentFunds) &&
				eventScript->getMinDifficulty() <= missionDifficulty &&
				eventScript->getMaxDifficulty() >= missionDifficulty)
			{
				// level two condition check: make sure we meet any research requirements, if any.
				bool triggerHappy = true;
				for (auto& trigger : eventScript->getResearchTriggers())
				{
					triggerHappy = (missionResearched(trigger.first) == trigger.second);
					if (!triggerHappy)
						break;
				}
				if (triggerHappy)
				{
					// check counters
					if (eventScript->getCounterMin() > 0)
					{
						if (!eventScript->getMissionVarName().empty() && eventScript->getCounterMin() > missionRuns(eventScript->getMissionVarName()))
						{
							triggerHappy = false;
						}
						if (!eventScript->getMissionMarkerName().empty() && eventScript->getCounterMin() > missionMarkers(eventScript->getMissionMarkerName()))
						{
							triggerHappy = false;
						}
					}
					if (triggerHappy && eventScript->getCounterMax() != -1)
					{
						if (!eventScript->getMissionVarName().empty() && eventScript->getCounterMax() < missionRuns(eventScript->getMissionVarName()))
						{
							triggerHappy = false;
						}
						if (!eventScript->getMissionMarkerName().empty() && eventScript->getCounterMax() < missionMarkers(eventScript->getMissionMarkerName()))
						{
							triggerHappy = false;
						}
					}
				}
				if (triggerHappy)
				{
					// item requirements
					for (auto& triggerItem : eventScript->getItemTriggers())
					{
						triggerHappy = (itemObtained(triggerItem.first) == triggerItem.second);
						if (!triggerHappy)
							break;
					}
				}
				if (triggerHappy)
				{
					// facility requirements
					for (auto& triggerFacility : eventScript->getFacilityTriggers())
					{
						triggerHappy = (facilityBuilt(triggerFacility.first) == triggerFacility.second);
						if (!triggerHappy)
							break;
					}
				}
				if (triggerHappy)
				{
					// soldier type requirements
					for (auto& triggerSoldierType : eventScript->getSoldierTypeTriggers())
					{
						triggerHappy = (soldierHired(triggerSoldierType.first) == triggerSoldierType.second);
						if (!triggerHappy)
							break;
					}
				}
				if (triggerHappy)
				{
					// xcom base requirements
					for (auto& triggerXcomBase : eventScript->getXcomBaseInRegionTriggers())
					{
						bool found = (xcomBaseRegions.find(triggerXcomBase.first) != xcomBaseRegions.end());
						triggerHappy = (found == triggerXcomBase.second);
						if (!triggerHappy)
							break;
					}
				}
				if (triggerHappy)
				{
					// xcom base requirements by country
					for (auto& triggerXcomBase2 : eventScript->getXcomBaseInCountryTriggers())
					{
						bool found = (xcomBaseCountries.find(triggerXcomBase2.first) != xcomBaseCountries.end());
						triggerHappy = (found == triggerXcomBase2.second);
						if (!triggerHappy)
							break;
					}
				}
				if (triggerHappy)
				{
					// country with pact
					for (auto& triggerPact : eventScript->getPactCountryTriggers())
					{
						bool found = (pactCountries.find(triggerPact.first) != pactCountries.end());
						triggerHappy = (found == triggerPact.second);
						if (!triggerHappy)
							break;
					}
				}
				// level three condition check: does random chance favour this command's execution?
				if (triggerHappy)
				{
					if (RNG::percent(eventScript->getExecutionOdds()))
						relevantEventScripts.emplace_back(eventScript, player);
					break; // coop: one script runs once, also when several players fulfil it
				}
			}
		}

		// now, let's process the relevant event scripts
		for (auto& relevantEvent : relevantEventScripts)
		{
			RuleEventScript* eventCommand = relevantEvent.first;
			readFor(relevantEvent.second);
			std::vector<const RuleEvent*> toBeGenerated;
			// coop SEPARATE: which of them are certain (odds 100, one possible event), so
			// both players' copies can share one timer (connectionTCP::coopCertainEventSpawned)
			std::vector<bool> certain;
			const bool sure = eventCommand->getExecutionOdds() >= 100;

			// 1. sequentially generated one-time events (cannot repeat)
			{
				std::vector<std::string> possibleSeqEvents;
				for (auto& seqEvent : eventCommand->getOneTimeSequentialEvents())
				{
					if (!eventGenerated(seqEvent))
						possibleSeqEvents.push_back(seqEvent); // insert
				}
				if (!possibleSeqEvents.empty())
				{
					auto* eventRules = mod->getEvent(possibleSeqEvents.front(), true); // take first
					toBeGenerated.push_back(eventRules);
					certain.push_back(sure);
				}
			}

			// 2. randomly generated one-time events (cannot repeat)
			{
				WeightedOptions possibleRngEvents;
				WeightedOptions tmp = eventCommand->getOneTimeRandomEvents(); // copy for the iterator, because of getNames()
				possibleRngEvents = tmp; // copy for us to modify
				for (const auto& rngEvent : tmp.getNames())
				{
					if (eventGenerated(rngEvent))
						possibleRngEvents.set(rngEvent, 0); // delete
				}
				if (!possibleRngEvents.empty())
				{
					auto* eventRules = mod->getEvent(possibleRngEvents.choose(), true); // take random
					toBeGenerated.push_back(eventRules);
					certain.push_back(sure && tmp.getNames().size() == 1);
				}
			}

			// 3. randomly generated repeatable events
			{
				auto* eventRules = mod->getEvent(eventCommand->generate(save->getMonthsPassed()), false);
				if (eventRules)
				{
					toBeGenerated.push_back(eventRules);
					WeightedOptions weights = *eventCommand->getEventWeights(save->getMonthsPassed()); // copy, because of getNames()
					certain.push_back(sure && weights.getNames().size() == 1);
				}
			}

			// 4. generate
			for (size_t i = 0; i < toBeGenerated.size(); ++i)
			{
				if (save->spawnEvent(toBeGenerated[i], missionOwner) && certain[i])
				{
					_game->getCoopMod()->coopCertainEventSpawned(save->getGeoscapeEvents().back());
				}
			}
		}
	}

	// Alien base upgrades happen only AFTER the first game month
	const Json::Value alienBasesBefore = SharedEcon::alienBaseMark(_game); // coop
	if (isNewMonth && month > 0)
	{
		for (auto* alienBase : *save->getAlienBases())
		{
			int baseAgeInMonths = month - alienBase->getStartMonth();
			const std::string upgradeId = alienBase->getDeployment()->generateAlienBaseUpgrade(baseAgeInMonths);
			AlienDeployment* upgrade = mod->getDeployment(upgradeId, false);
			if (upgrade && upgrade != alienBase->getDeployment())
			{
				std::ostringstream ss;
				ss << "month: " << month;
				ss << " baseId: " << alienBase->getId();
				ss << " baseType: " << alienBase->getType();
				if (alienBase->getDeployment()->resetAlienBaseAgeAfterUpgrade() || upgrade->resetAlienBaseAge())
				{
					// reset base age to zero
					alienBase->setStartMonth(month);
					ss << "; base age was reset;";
				}
				ss << " old deployment: " << alienBase->getDeployment()->getType();
				alienBase->setDeployment(upgrade);
				ss << " new deployment: " << alienBase->getDeployment()->getType();
				auto* upgradeRace = mod->getAlienRace(upgrade->getUpgradeRace(), false);
				if (upgradeRace)
				{
					ss << " old race: " << alienBase->getAlienRace();
					alienBase->setAlienRace(upgradeRace->getId());
					ss << " new race: " << alienBase->getAlienRace();
				}
				if (Options::oxceGeoscapeDebugLogMaxEntries > 0)
				{
					save->getGeoscapeDebugLog().push_back(ss.str());
				}
			}
		}
	}

	// Alien race evolution
	if (isNewMonth && month > 0)
	{
		for (auto* alienBase : *save->getAlienBases())
		{
			if (!alienBase->getDeployment()->getAlienRaceEvolution().empty())
			{
				std::ostringstream ss;
				ss << "month: " << month;
				ss << " baseId: " << alienBase->getId();
				ss << " baseType: " << alienBase->getType();
				ss << " deployment: " << alienBase->getDeployment()->getType();
				ss << " old race: " << alienBase->getAlienRace();
				int tries = 0;
				while (attemptAlienRaceEvolution(month, alienBase))
				{
					ss << " new race: " << alienBase->getAlienRace();
					if (++tries >= 100)
					{
						throw Exception("Alien race evolution: endless loop detected. It's not my fault. Crashing now!");
					}
				}
				ss << " end.";
				if (Options::oxceGeoscapeDebugLogMaxEntries > 0)
				{
					save->getGeoscapeDebugLog().push_back(ss.str());
				}
			}
		}
	}
	SharedEcon::hostAlienBasesChanged(_game, alienBasesBefore); // coop
}

/**
 * Try to perform alien race evolution.
 * @return whether the attempt was successful or not.
 */
bool GeoscapeState::attemptAlienRaceEvolution(int month, AlienBase* ab) const
{
	for (const auto& tuple : ab->getDeployment()->getAlienRaceEvolution())
	{
		if ((int)std::get<0>(tuple) <= month && std::get<1>(tuple) == ab->getAlienRace())
		{
			auto* newRace = _game->getMod()->getAlienRace(std::get<2>(tuple), false);
			if (newRace)
			{
				ab->setAlienRace(newRace->getId());
				return true;
			}
		}
	}
	return false;
}

/**
 * Processes a directive to start up a mission, if possible.
 * @param command the directive from which to read information.
 * @return whether the command successfully produced a new mission.
 */
bool GeoscapeState::processCommand(RuleMissionScript *command, const std::string& ownerPlayerName)
{
	SavedGame *save = _game->getSavedGame();
	if (!SeparateEcon::allowsFactionScript(_game, ownerPlayerName)) return false;
	AlienStrategy &strategy = save->getAlienStrategy();
	Mod *mod = _game->getMod();
	int month = _game->getSavedGame()->getMonthsPassed();
	std::string targetRegion;
	const RuleAlienMission *missionRules;
	std::string missionType;
	std::string missionRace;
	int targetZoneNumber = -1;
	int targetAreaNumber = -1;

	// terror mission type deal? this will require special handling.
	if (command->getSiteType())
	{
		// we know for a fact that this command has mission weights defined, otherwise this flag could not be set.
		missionType = command->generate(month, GEN_MISSION);
		std::vector<std::string> missions = command->getMissionTypes(month);
		int maxMissions = missions.size();
		bool targetBase = RNG::percent(command->getTargetBaseOdds());
		int currPos = 0;
		for (; currPos != maxMissions; ++currPos)
		{
			if (missions[currPos] == missionType)
			{
				break;
			}
		}

		// let's build a list of regions with spawn zones to pick from
		std::vector<std::pair<std::string, int> > validAreas;

		// this is actually a bit of a cheat, we ARE using the mission weights as defined, but we'll try them all if the one we pick first isn't valid.
		for (int h = 0; h != maxMissions; ++h)
		{
			// we'll use the regions listed in the command, if any, otherwise check all the regions in the ruleset looking for matches
			std::vector<std::string> regions = (command->hasRegionWeights()) ? command->getRegions(month) : mod->getRegionsList();
			missionRules = mod->getAlienMission(missionType, true);
			targetZoneNumber = missionRules->getSpawnZone();

			if (targetBase)
			{
				std::vector<std::string> regionsToKeep;
				//if we're targetting a base, we ignore regions that don't contain bases, simple.
				for (auto* xbase : *save->getBases())
				{
					if (!ownerPlayerName.empty() && !xbase->isOwnedByPlayer(ownerPlayerName)) continue;
					regionsToKeep.push_back(save->locateRegion(xbase->getLongitude(), xbase->getLatitude())->getRules()->getType());
				}
				for (auto regionNameIt = regions.begin(); regionNameIt != regions.end();)
				{
					if (std::find(regionsToKeep.begin(), regionsToKeep.end(), (*regionNameIt)) == regionsToKeep.end())
					{
						regionNameIt = regions.erase(regionNameIt);
					}
					else
					{
						++regionNameIt;
					}
				}
			}

			// -----------------------------------------------------------
			// Summary of mission site spawning algorithms (objective: 3)
			// -----------------------------------------------------------

			// Type 1:
			// - no UFOs involved
			// - only 1 wave
			// - the wave specifies the alien deployment directly (e.g. `ufo: STR_ARTIFACT_SITE_P1 # spawn this site directly`)
			// - example (1): STR_ALIEN_ARTIFACT (TFTD)
			// Support for non-point areas: yes, without any additional ruleset changes required
			const MissionWave& wave = missionRules->getWave(0);
			bool spawnMissionSiteDirectly = (mod->getDeployment(wave.ufoType) && !mod->getUfo(wave.ufoType) && !mod->getDeployment(wave.ufoType)->getMarkerName().empty());

			// Type 2:
			// - no UFOs involved
			// - only 1 wave
			// - the wave does NOT specify the alien deployment directly (e.g. `ufo: dummy #don't spawn a ufo, we only want the site`)
			//   -> option A: alien deployment is chosen randomly = from the area's texture definition
			//   -> option B: alien deployment is specified by the mission's `siteType` (overrides option A if both are defined)
			// - example (2A): STR_ALIEN_SHIP_ATTACK (TFTD)
			// - example (2B): none in vanilla, only mods
			// Support for non-point areas: yes, without any additional ruleset changes required
			// bool spawnMissionSiteByTexture = area.texture < 0
			// bool spawnMissionSiteBySiteType = !missionRules->getSiteType().empty();

			// Type 3:
			// - with UFOs waves
			// - only 1 wave with `objective: true`
			// - the wave does NOT specify the alien deployment (because it already specifies the UFO type)
			//   -> option A: alien deployment is chosen randomly = from the area's texture definition
			//   -> option B: alien deployment is specified by the mission's `siteType` (overrides option A if both are defined)
			// - example (3A): STR_ALIEN_SURFACE_ATTACK (TFTD)
			// - example (3B): none in vanilla, only mods
			// Support for non-point areas: yes, but it is recommended to use one more wave attribute: `objectiveOnTheLandingSite: true`
			//   -> false: UFO always lands in the top-left corner of the area; site spawns randomly inside the area
			//   ->  true: UFO lands randomly inside the area; site spawns exactly on the UFO landing site
			// bool spawnMissionSiteByTexture = area.texture < 0
			bool spawnMissionSiteBySiteType = !missionRules->getSiteType().empty();

			// -----------------------------------------------
			// End of the summary
			// -----------------------------------------------

			for (auto regionNameIt = regions.begin(); regionNameIt != regions.end();)
			{
				// we don't want the same mission running in any given region twice simultaneously, so prune the list as needed.
				bool processThisRegion = true;
				for (auto* am : save->getAlienMissions())
				{
					if (am->getRules().getType() == missionRules->getType() && am->getRegion() == (*regionNameIt))
					{
						processThisRegion = false;
						break;
					}
				}
				if (!processThisRegion)
				{
					regionNameIt = regions.erase(regionNameIt);
					continue;
				}
				// ok, we found a region that doesn't have our mission in it, let's see if it has an appropriate landing zone.
				// if it does, let's add it to our list of valid areas, taking note of which mission area(s) matched.
				RuleRegion *region = mod->getRegion((*regionNameIt), true);
				if ((int)(region->getMissionZones().size()) > targetZoneNumber)
				{
					if (targetZoneNumber < 0)
					{
						throw Exception("Cannot spawn mission site, invalid spawn zone! Command: " + command->getType() + "; mission: " + missionRules->getType());
					}
					std::vector<MissionArea> areas = region->getMissionZones()[targetZoneNumber].areas;
					int counter = 0;
					for (const auto& area : areas)
					{
						// validMissionLocation checks to make sure this city/whatever hasn't been used by the last n missions using this varName
						// this prevents the same location getting hit more than once every n missions.
						if (area.isPoint() && strategy.validMissionLocation(command->getVarName(), region->getType(), counter))
						{
							validAreas.push_back(std::make_pair(region->getType(), counter));
						}
						else if (!area.isPoint() && (area.texture < 0 || spawnMissionSiteBySiteType || spawnMissionSiteDirectly))
						{
							validAreas.push_back(std::make_pair(region->getType(), counter));
						}
						counter++;
					}
				}
				++regionNameIt;
			}

			// oh bother, we couldn't find anything valid, this mission won't run this month.
			if (validAreas.empty())
			{
				if (maxMissions > 1 && ++currPos == maxMissions)
				{
					currPos = 0;
				}
				missionType = missions[currPos];
			}
			else
			{
				break;
			}
		}

		if (validAreas.empty())
		{
			// now we're in real trouble, we've managed to make it out of the loop and we still don't have any valid choices
			// this command cannot run this month, we have failed, forgive us senpai.
			return false;
		}

		// everything went according to plan: we can now pick a city/whatever to attack.
		while (targetAreaNumber == -1)
		{
			if (command->hasRegionWeights())
			{
				// if we have a weighted region list, we know we have at least one valid choice for this mission
				targetRegion = command->generate(month, GEN_REGION);
			}
			else
			{
				// if we don't have a weighted list, we'll select a region at random from the ruleset,
				// validate that it's in our list, and pick one of its cities at random
				// this will give us an even distribution between regions regardless of the number of cities.
				targetRegion = mod->getRegionsList().at(RNG::generate(0, mod->getRegionsList().size() - 1));
			}

			// we need to know the range of the region within our vector, in order to randomly select a city from it
			int min = -1;
			int max = -1;
			int curr = 0;
			for (const auto& pair : validAreas)
			{
				if (pair.first == targetRegion)
				{
					if (min == -1)
					{
						min = curr;
					}
					max = curr;
				}
				else if (min > -1)
				{
					// if we've stopped detecting matches, we're done looking.
					break;
				}
				++curr;
			}
			if (min != -1)
			{
				// we have our random range, we can make a selection, and we're done.
				targetAreaNumber = validAreas[RNG::generate(min, max)].second;
			}
		}
		// now add that city to the list of sites we've hit, store the array, etc.
		strategy.addMissionLocation(command->getVarName(), targetRegion, targetAreaNumber, command->getRepeatAvoidance());
	}
	else if (RNG::percent(command->getTargetBaseOdds()))
	{
		// build a list of the mission types we're dealing with, if any
		std::vector<std::string> types = command->getMissionTypes(month);
		// now build a list of regions with bases in.
		std::vector<std::string> regionsMaster;
		for (auto* xbase : *save->getBases())
		{
			if (!ownerPlayerName.empty() && !xbase->isOwnedByPlayer(ownerPlayerName)) continue;
			regionsMaster.push_back(save->locateRegion(*xbase)->getRules()->getType());
		}
		// no defined mission types? then we'll prune the region list to ensure we only have a region that can generate a mission.
		if (types.empty())
		{
			for (auto regionNameIt = regionsMaster.begin(); regionNameIt != regionsMaster.end();)
			{
				if (!strategy.validMissionRegion((*regionNameIt)))
				{
					regionNameIt = regionsMaster.erase(regionNameIt);
					continue;
				}
				++regionNameIt;
			}
			// no valid missions in any base regions? oh dear, i guess we failed.
			if (regionsMaster.empty())
			{
				return false;
			}
			// pick a random region from our list
			targetRegion = regionsMaster[RNG::generate(0, regionsMaster.size()-1)];
		}
		else
		{
			// we don't care about regional mission distributions, we're targetting a base with whatever mission we pick, so let's pick now
			// we'll iterate the mission list, starting at a random point, and wrapping around to the beginning
			int max = types.size();
			int entry = RNG::generate(0,  max - 1);
			std::vector<std::string> regions;

			for (int i = 0; i != max; ++i)
			{
				regions = regionsMaster;
				for (auto* am : save->getAlienMissions())
				{
					// if the mission types match
					if (types[entry] == am->getRules().getType())
					{
						for (auto regionNameIt = regions.begin(); regionNameIt != regions.end();)
						{
							// and the regions match
							if ((*regionNameIt) == am->getRegion())
							{
								// prune the entry from the list
								regionNameIt = regions.erase(regionNameIt);
								continue;
							}
							++regionNameIt;
						}
					}
				}

				// we have a valid list of regions containing bases, pick one.
				if (!regions.empty())
				{
					missionType = types[entry];
					targetRegion = regions[RNG::generate(0, regions.size()-1)];
					break;
				}
				// otherwise, try the next mission in the list.
				if (max > 1 && ++entry == max)
				{
					entry = 0;
				}
			}
		}
	}
	// now the easy stuff
	else if (!command->hasRegionWeights())
	{
		// no regionWeights means we pick from the table
		targetRegion = strategy.chooseRandomRegion(mod);
	}
	else
	{
		// otherwise, let the command dictate the region.
		targetRegion = command->generate(month, GEN_REGION);
	}

	if (targetRegion.empty())
	{
		// something went horribly wrong, we should have had at LEAST a region by now.
		return false;
	}

	// we're bound to end up with typos, so let's throw an exception instead of simply returning false
	// that way, the modder can fix their mistake
	if (mod->getRegion(targetRegion) == 0)
	{
		throw Exception("Error processing mission script named: " + command->getType() + ", region named: " + targetRegion + " is not defined");
	}

	if (missionType.empty()) // ie: not a terror mission, not targetting a base, or otherwise not already chosen
	{
		if (!command->hasMissionWeights())
		{
			// no weights means let the strategy pick
			missionType = strategy.chooseRandomMission(targetRegion);
		}
		else
		{
			// otherwise the command gives us the weights.
			missionType = command->generate(month, GEN_MISSION);
		}
	}

	if (missionType.empty())
	{
		// something went horribly wrong, we didn't manage to choose a mission type
		return false;
	}

	missionRules = mod->getAlienMission(missionType);

	// we're bound to end up with typos, so let's throw an exception instead of simply returning false
	// that way, the modder can fix their mistake
	if (missionRules == 0)
	{
		throw Exception("Error processing mission script named: " + command->getType() + ", mission type: " + missionType + " is not defined");
	}

	// do i really need to comment this? shouldn't it be obvious what's happening here?
	if (!command->hasRaceWeights())
	{
		missionRace = missionRules->generateRace(month);
	}
	else
	{
		missionRace = command->generate(month, GEN_RACE);
	}

	if (missionRace.empty())
	{
		throw Exception("Error processing mission script named: " + command->getType() + ", mission type: " + missionType + " has no available races");
	}

	// we're bound to end up with typos, so let's throw an exception instead of simply returning false
	// that way, the modder can fix their mistake
	if (mod->getAlienRace(missionRace) == 0)
	{
		throw Exception("Error processing mission script named: " + command->getType() + ", race: " + missionRace + " is not defined");
	}

	// ok, we've derived all the variables we need to start up our mission, let's do magic to turn those values into a mission
	AlienMission *mission = new AlienMission(*missionRules);
	mission->setOwnerPlayerName(ownerPlayerName);
	mission->setRace(missionRace);
	mission->setId(_game->getSavedGame()->getId("ALIEN_MISSIONS"));
	mission->setRegion(targetRegion, *_game->getMod());
	mission->setMissionSiteZoneArea(targetAreaNumber);
	if (!ownerPlayerName.empty() && save->getSeparateCampaign().haveDifferentFactions())
	{
		save->getSeparateCampaign().addMissionRun(ownerPlayerName, command->getVarName());
	}
	else
	{
		strategy.addMissionRun(command->getVarName());
	}
	mission->start(*_game, *_globe, command->getDelay());
	_game->getSavedGame()->getAlienMissions().push_back(mission);
	// if this flag is set, we want to delete it from the table so it won't show up again until the schedule resets.
	if (command->getUseTable())
	{
		strategy.removeMission(targetRegion, missionType);
	}

	if (Options::oxceGeoscapeDebugLogMaxEntries > 0)
	{
		std::ostringstream ss;
		ss << "month: " << month;
		ss << " script: " << command->getType();
		ss << " id: " << mission->getId();
		ss << " type: " << mission->getRules().getType();
		ss << " race: " << mission->getRace();
		ss << " region: " << targetRegion; /* << " / " << mission->getRegion() */
		ss << " targetZone: " << targetZoneNumber;
		ss << " targetArea: " << targetAreaNumber;
		save->getGeoscapeDebugLog().push_back(ss.str());
	}

	// we did it, we can go home now.
	return true;

}

/**
 * Handler for clicking on a timer button.
 * @param action pointer to the mouse action.
 */
void GeoscapeState::btnTimerClick(Action *action)
{
	SDL_Event ev;
	ev.type = SDL_MOUSEBUTTONDOWN;
	ev.button.button = SDL_BUTTON_LEFT;
	Action a = Action(&ev, 0.0, 0.0, 0, 0);
	action->getSender()->mousePress(&a, this);
}

/**
 * Selects a time-speed button programmatically (test harness). Mirrors a real
 * click on the button so the radio group + redraw + coop speed broadcast (via
 * think()) all behave exactly as a user click would.
 */
void GeoscapeState::setTimeSpeedIndex(int idx)
{
	TextButton* btns[6] = {_btn5Secs, _btn1Min, _btn5Mins, _btn30Mins, _btn1Hour, _btn1Day};
	if (idx < 0 || idx > 5)
		return;
	SDL_Event ev;
	ev.type = SDL_MOUSEBUTTONDOWN;
	ev.button.button = SDL_BUTTON_LEFT;
	Action a = Action(&ev, 0.0, 0.0, 0, 0);
	btns[idx]->mousePress(&a, this);
}

/**
 * The index of the currently selected time-speed button, in the same
 * {5s,1min,5min,30min,1hr,1day} order setTimeSpeedIndex uses, or -1 if none
 * matches. lets the test harness read the selected speed back
 * instead of sampling the clock. No behaviour change.
 * @return index 0..5, or -1.
 */
int GeoscapeState::getTimeSpeedIndex() const
{
	TextButton* btns[6] = {_btn5Secs, _btn1Min, _btn5Mins, _btn30Mins, _btn1Hour, _btn1Day};
	for (int i = 0; i < 6; ++i)
		if (_timeSpeed == btns[i])
			return i;
	return -1;
}

/**
 * How many 5-second steps timeAdvance() would run now with the selected speed. No step runs. For the test harness.
 */
int GeoscapeState::harnessClockSteps()
{
	int steps = -1;
	_harnessClockSteps = &steps;
	timeAdvance();
	_harnessClockSteps = nullptr;
	return steps;
}

/**
 * Gets the co-op ally markers of a button, from left to right. For the test harness.
 * @param button As getPeerButton() counts them.
 * @return The markers that are in use.
 */
std::vector<Text*> GeoscapeState::getPeerMarkers(int button) const
{
	std::vector<Text*> marks;
	if (button >= 0 && button < 12)
	{
		for (int i = COOP_MAX_SEATS - 2; i >= 0; --i)
		{
			if (!_peerMarker[button][i]->getText().empty())
				marks.push_back(_peerMarker[button][i]);
		}
	}
	return marks;
}

/**
 * Updates the scale.
 * @param dX delta of X;
 * @param dY delta of Y;
 */
void GeoscapeState::resize(int &dX, int &dY)
{
	if (_game->getSavedGame()->getSavedBattle())
		return;
	dX = Options::baseXResolution;
	dY = Options::baseYResolution;
	int divisor = 1;
	double pixelRatioY = 1.0;

	if (Options::nonSquarePixelRatio)
	{
		pixelRatioY = 1.2;
	}
	switch (Options::geoscapeScale)
	{
	case SCALE_SCREEN_DIV_10:
		divisor = 10;
		break;
	case SCALE_SCREEN_DIV_8:
		divisor = 8;
		break;
	case SCALE_SCREEN_DIV_6:
		divisor = 6;
		break;
	case SCALE_SCREEN_DIV_5:
		divisor = 5;
		break;
	case SCALE_SCREEN_DIV_4:
		divisor = 4;
		break;
	case SCALE_SCREEN_DIV_3:
		divisor = 3;
		break;
	case SCALE_SCREEN_DIV_2:
		divisor = 2;
		break;
	case SCALE_SCREEN:
		break;
	default:
		dX = 0;
		dY = 0;
		return;
	}

	Options::baseXResolution = std::max(Screen::ORIGINAL_WIDTH, Options::displayWidth / divisor);
	Options::baseYResolution = std::max(Screen::ORIGINAL_HEIGHT, (int)(Options::displayHeight / pixelRatioY / divisor));

	dX = Options::baseXResolution - dX;
	dY = Options::baseYResolution - dY;

	_globe->resize();

	for (auto* surface : _surfaces)
	{
		if (surface != _globe && surface != _partnerCursors)
		{
			surface->setX(surface->getX() + dX);
			surface->setY(surface->getY() + dY/2);
		}
	}
	// coop: the partners' cursors keep covering the whole screen
	_partnerCursors->setWidth(_sideLine->getX() + _sideLine->getWidth());
	_partnerCursors->setHeight(Options::baseYResolution);

	_bg->setX((_globe->getWidth() - _bg->getWidth()) / 2);
	_bg->setY((_globe->getHeight() - _bg->getHeight()) / 2);

	int height = (Options::baseYResolution - Screen::ORIGINAL_HEIGHT) / 2 + 10;
	_sideTop->setHeight(height);
	_sideTop->setY(_sidebar->getY() - height - 1);
	_sideBottom->setHeight(height);
	_sideBottom->setY(_sidebar->getY() + _sidebar->getHeight() + 1);

	_sideLine->setHeight(Options::baseYResolution);
	_sideLine->setY(0);
	_sideLine->drawRect(0, 0, _sideLine->getWidth(), _sideLine->getHeight(), 15);
}
bool GeoscapeState::buttonsDisabled()
{
	return _zoomInEffectTimer->isRunning() || _zoomOutEffectTimer->isRunning();
}

void GeoscapeState::updateSlackingIndicator()
{
	if (Options::oxceGeoEnableTrainingIndicator)
	{
		int freeGym = 0;
		int freePsi = 0;
		for (auto* xcomBase : *_game->getSavedGame()->getBases())
		{
			int facilityGym = xcomBase->getFreeTrainingSpace();
			if (facilityGym > 0)
			{
				int soldGym = 0;
				for (auto* soldier : *xcomBase->getSoldiers())
				{
					bool isTraining = soldier->isInTraining();
					bool isQueued = !isTraining && soldier->getReturnToTrainingWhenHealed();
					bool isDone = soldier->isFullyTrained();

					if (isTraining || isQueued || isDone)
					{
						// ignore this guy
					}
					else
					{
						// can train, or can be queued for training
						soldGym++;
					}
					if (soldGym >= facilityGym) break;
				}
				freeGym += soldGym;
			}

			int facilityPsi = xcomBase->getFreePsiLabs();
			if (facilityPsi > 0)
			{
				int soldPsi = 0;
				for (auto* soldier : *xcomBase->getSoldiers())
				{
					bool isTraining = soldier->isInPsiTraining();
					bool isDone = soldier->isFullyPsiTrained();
					bool isNotEligible = soldier->getRules()->getTrainingStatCaps().psiSkill <= 0;

					if (isTraining || isDone || isNotEligible)
					{
						// ignore this guy
					}
					else
					{
						// can train
						soldPsi++;
					}
					if (soldPsi >= facilityPsi) break;
				}
				freePsi += soldPsi;
			}
		}
		if (freeGym > 0 || freePsi > 0)
		{
			_txtTraining->setText(tr("STR_TRAINING_INDICATOR").arg(freePsi).arg(freeGym));
		}
		else
		{
			_txtTraining->setText("");
		}
	}

	if (!Options::oxceEnableSlackingIndicator)
		return;

	int scientistsSlacking = 0;
	int engineersSlacking = 0;
	for (auto* xcomBase : *_game->getSavedGame()->getBases())
	{
		scientistsSlacking += xcomBase->getAvailableScientists();
		engineersSlacking += xcomBase->getAvailableEngineers();
	}
	if (scientistsSlacking > 0 || engineersSlacking > 0)
	{
		_txtSlacking->setText(tr("STR_SLACKING_INDICATOR").arg(scientistsSlacking).arg(engineersSlacking));
	}
	else
	{
		_txtSlacking->setText("");
	}
}

void GeoscapeState::cbxRegionChange(Action *)
{
	int index = _cbxRegion->getSelected();
	if (index < 1)
	{
		_game->getSavedGame()->debugRegion = nullptr;
	}
	else
	{
		_game->getSavedGame()->debugRegion = (*_game->getSavedGame()->getRegions())[index-1];
	}
	updateZoneInfo();
}

void GeoscapeState::cbxZoneChange(Action *)
{
	_game->getSavedGame()->debugZone = _cbxZone->getSelected();
	updateZoneInfo();
}

void GeoscapeState::cbxAreaChange(Action *)
{
	_game->getSavedGame()->debugArea = _cbxArea->getSelected();
	updateZoneInfo();
}

void GeoscapeState::updateZoneInfo()
{
	std::ostringstream ss;
	auto* save = _game->getSavedGame();
	if (save->debugRegion)
	{
		auto* regionRule = save->debugRegion->getRules();
		if (save->debugType >= 1)
		{
			ss << "region: " << tr(regionRule->getType()) << " [" << regionRule->getType() << "]" << std::endl;
		}
		if (save->debugType == 2)
		{
			if (save->debugZone > 0 && save->debugZone <= regionRule->getMissionZones().size())
			{
				auto& selectedZone = regionRule->getMissionZones().at(save->debugZone - 1);
				ss << "zone: " << save->debugZone - 1 << std::endl;
				if (save->debugArea > 0 && save->debugArea <= selectedZone.areas.size())
				{
					auto& selectedArea = selectedZone.areas.at(save->debugArea - 1);
					ss << "area: " << save->debugArea - 1;
					ss << ", texture: " << selectedArea.texture;
					ss << ", name: " << tr(selectedArea.name) << " [" << selectedArea.name << "]" << std::endl;
					if (selectedArea.isPoint())
					{
						ss << "point = [" << selectedArea.lonMin / M_PI * 180 << ", " << selectedArea.latMin / M_PI * 180 << "]";
						int texture, shade;
						_globe->getPolygonTextureAndShade(selectedArea.lonMin, selectedArea.latMin, &texture, &shade);
						ss << ", globe texture: " << texture;
					}
					else
					{
						ss << "rect = [" << selectedArea.lonMin / M_PI * 180 << ", " << selectedArea.lonMax / M_PI * 180;
						ss << ", " << selectedArea.latMin / M_PI * 180 << ", " << selectedArea.latMax / M_PI * 180 << "]";
					}
				}
				else
				{
					ss << "total areas: " << selectedZone.areas.size() << std::endl;
				}
			}
			else
			{
				ss << "total zones: " << regionRule->getMissionZones().size() << std::endl;
			}
		}
	}
	_txtDebug->setText(ss.str());
}

void GeoscapeState::cbxCountryChange(Action *)
{
	int index = _cbxCountry->getSelected();
	if (index < 1)
	{
		_game->getSavedGame()->debugCountry = nullptr;
	}
	else
	{
		_game->getSavedGame()->debugCountry = (*_game->getSavedGame()->getCountries())[index - 1];
	}

	std::ostringstream ss;
	auto* save = _game->getSavedGame();
	if (save->debugCountry)
	{
		auto* countryRule = save->debugCountry->getRules();
		if (save->debugType == 0)
		{
			ss << "country: " << tr(countryRule->getType()) << " [" << countryRule->getType() << "]" << std::endl;
		}
	}
	_txtDebug->setText(ss.str());
}

}
