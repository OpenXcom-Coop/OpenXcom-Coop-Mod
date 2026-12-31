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
#include "MonthlyReportState.h"
#include <climits>
#include <sstream>
#include "../Engine/Game.h"
#include "../Mod/Mod.h"
#include "../Engine/LocalizedText.h"
#include "../Interface/TextButton.h"
#include "../Interface/Window.h"
#include "../Interface/Text.h"
#include "../Savegame/SavedGame.h"
#include "../Savegame/Base.h"
#include "../Savegame/GameTime.h"
#include "PsiTrainingState.h"
#include "../Savegame/Region.h"
#include "../Savegame/Country.h"
#include "../Mod/RuleCountry.h"
#include "Globe.h"
#include "../Engine/Options.h"
#include "../Engine/Unicode.h"
#include "../Menu/CutsceneState.h"
#include "../Battlescape/CommendationState.h"
#include "../Savegame/SoldierDiary.h"
#include "../Menu/SaveGameState.h"
#include "../Mod/RuleInterface.h"
#include "../Mod/RuleVideo.h"
#include "../CoopMod/SeparateEcon.h"
#include "../CoopMod/SharedEcon.h"

#include "../Mod/RuleRegion.h"

namespace OpenXcom
{
/**
 * Initializes all the elements in the Monthly Report screen.
 * @param game Pointer to the core game.
 * @param psi Show psi training afterwards?
 * @param globe Pointer to the globe.
 */
MonthlyReportState::MonthlyReportState(Globe *globe) : _gameOver(0), _ratingTotal(0), _fundingDiff(0), _lastMonthsRating(0), _happyList(0), _sadList(0), _pactList(0), _cancelPactList(0)
{
	_globe = globe;
	// Create objects
	_window = new Window(this, 320, 200, 0, 0);
	_btnOk = new TextButton(50, 12, 135, 180);
	_btnBigOk = new TextButton(120, 18, 100, 174);
	_txtTitle = new Text(300, 17, 16, 8);
	_txtMonth = new Text(130, 9, 16, 24);
	_txtRating = new Text(160, 9, 146, 24);
	_txtIncome = new Text(300, 9, 16, 32);
	_txtMaintenance = new Text(130, 9, 16, 40);
	_txtBalance = new Text(160, 9, 146, 40);
	_txtBonus = new Text(300, 9, 16, 48);
	_txtPlayerCosts = new Text(300, 9, 16, 48);
	_txtDesc = new Text(280, 116, 16, 56);
	_txtFailure = new Text(290, 160, 15, 10);

	// Set palette
	setInterface("monthlyReport");

	add(_window, "window", "monthlyReport");
	add(_btnOk, "button", "monthlyReport");
	add(_btnBigOk, "button", "monthlyReport");
	add(_txtTitle, "text1", "monthlyReport");
	add(_txtMonth, "text1", "monthlyReport");
	add(_txtRating, "text1", "monthlyReport");
	add(_txtIncome, "text1", "monthlyReport");
	add(_txtMaintenance, "text1", "monthlyReport");
	add(_txtBalance, "text1", "monthlyReport");
	add(_txtBonus, "text1", "monthlyReport");
	add(_txtPlayerCosts, "text1", "monthlyReport");
	add(_txtDesc, "text2", "monthlyReport");
	add(_txtFailure, "text2", "monthlyReport");

	centerAllSurfaces();

	// Set up objects
	setWindowBackground(_window, "monthlyReport");

	_btnOk->setText(tr("STR_OK"));
	_btnOk->onMouseClick((ActionHandler)&MonthlyReportState::btnOkClick);
	_btnOk->onKeyboardPress((ActionHandler)&MonthlyReportState::btnOkClick, Options::keyOk);
	_btnOk->onKeyboardPress((ActionHandler)&MonthlyReportState::btnOkClick, Options::keyCancel);

	_btnBigOk->setText(tr("STR_OK"));
	_btnBigOk->onMouseClick((ActionHandler)&MonthlyReportState::btnOkClick);
	_btnBigOk->onKeyboardPress((ActionHandler)&MonthlyReportState::btnOkClick, Options::keyOk);
	_btnBigOk->onKeyboardPress((ActionHandler)&MonthlyReportState::btnOkClick, Options::keyCancel);
	_btnBigOk->setVisible(false);

	_txtTitle->setBig();
	_txtTitle->setText(tr("STR_XCOM_PROJECT_MONTHLY_REPORT"));

	_txtFailure->setBig();
	_txtFailure->setAlign(ALIGN_CENTER);
	_txtFailure->setVerticalAlign(ALIGN_MIDDLE);
	_txtFailure->setWordWrap(true);
	_txtFailure->setText(tr("STR_YOU_HAVE_FAILED"));
	_txtFailure->setVisible(false);

	// coop
	if (!_game->getCoopMod()->getCoopStatic() || _game->getCoopMod()->getServerOwner())
	{
		calculateChanges();
	}
	else
	{

		_ratingTotal = _game->getCoopMod()->ratingTotalCoop;
		_fundingDiff = _game->getCoopMod()->fundingDiffCoop;
		_lastMonthsRating = _game->getCoopMod()->lastMonthsRatingCoop;

		_happyList = _game->getCoopMod()->_happyListCoop;
		_sadList = _game->getCoopMod()->_sadListCoop;
		_pactList = _game->getCoopMod()->_pactListCoop;
		_cancelPactList = _game->getCoopMod()->_cancelPactListCoop;

		_separateDebt = _game->getCoopMod()->separateMonthlyDebt;
		_separateWasWarned = _game->getCoopMod()->separateMonthlyWarned;
	}

	int month = _game->getSavedGame()->getTime()->getMonth() - 1, year = _game->getSavedGame()->getTime()->getYear();
	if (month == 0)
	{
		month = 12;
		year--;
	}
	std::string m;
	switch (month)
	{
	case 1: m = "STR_JAN"; break;
	case 2: m = "STR_FEB"; break;
	case 3: m = "STR_MAR"; break;
	case 4: m = "STR_APR"; break;
	case 5: m = "STR_MAY"; break;
	case 6: m = "STR_JUN"; break;
	case 7: m = "STR_JUL"; break;
	case 8: m = "STR_AUG"; break;
	case 9: m = "STR_SEP"; break;
	case 10: m = "STR_OCT"; break;
	case 11: m = "STR_NOV"; break;
	case 12: m = "STR_DEC"; break;
	default: m = "";
	}
	_txtMonth->setText(tr("STR_MONTH").arg(tr(m)).arg(year));

	// Faction-owned events are private only when Separate players selected
	// different factions. Show the local player's effective score while keeping
	// council funding and game-over decisions on the common campaign score.
	int displayedRatingTotal = _ratingTotal;
	if (_game->getCoopMod() && _game->getCoopMod()->isSeparateEconomy())
	{
		const size_t scoreCount = _game->getSavedGame()->getResearchScores().size();
		const size_t scoreIndex = scoreCount > 1 ? scoreCount - 2 : 0;
		displayedRatingTotal += SeparateEcon::localFactionScore(_game, scoreIndex);
	}

	// Calculate rating
	int difficulty_threshold = _game->getMod()->getDefeatScore() + 100 * _game->getSavedGame()->getDifficultyCoefficient();
	{
		int diff = _game->getSavedGame()->getDifficulty();
		auto& custom = _game->getMod()->getMonthlyRatingThresholds();
		if (custom.size() > (size_t)diff)
		{
			// only negative values are allowed!
			if (custom[diff] < 0)
			{
				difficulty_threshold = custom[diff];
			}
		}
	}
	std::string rating = tr("STR_RATING_TERRIBLE");
	if (displayedRatingTotal > difficulty_threshold - 300)
	{
		rating = tr("STR_RATING_POOR");
	}
	if (displayedRatingTotal > difficulty_threshold)
	{
		rating = tr("STR_RATING_OK");
	}
	if (displayedRatingTotal > 0)
	{
		rating = tr("STR_RATING_GOOD");
	}
	if (displayedRatingTotal > 500)
	{
		rating = tr("STR_RATING_EXCELLENT");
	}

	if (!_game->getMod()->getMonthlyRatings()->empty())
	{
		rating = "";
		int temp = INT_MIN;
		for (auto& pair : *_game->getMod()->getMonthlyRatings())
		{
			if (pair.first > temp && pair.first <= displayedRatingTotal)
			{
				temp = pair.first;
				rating = tr(pair.second);
			}
		}
	}

	_txtRating->setText(tr("STR_MONTHLY_RATING").arg(displayedRatingTotal).arg(rating));

	std::ostringstream ss;
	ss << tr("STR_INCOME") << "> " << Unicode::TOK_COLOR_FLIP << Unicode::formatFunding(
		_game->getSavedGame()->getCountryFunding());
	ss << " (";
	if (_fundingDiff > 0)
		ss << '+';
	ss << Unicode::formatFunding(_fundingDiff) << ")";
	_txtIncome->setText(ss.str());

	std::ostringstream ss2;
	ss2 << tr("STR_MAINTENANCE") << "> " << Unicode::TOK_COLOR_FLIP
		<< Unicode::formatFunding(SeparateEcon::localPlayerMaintenance(_game));
	_txtMaintenance->setText(ss2.str());

	const bool economy = _game->getCoopMod() && _game->getCoopMod()->isSeparateEconomy();
	// coop: an alien player has no wallet. Its report shows X-COM as a whole: the income, the upkeep of all bases and
	// the whole bonus.
	const bool separate = economy && !_game->getSavedGame()->pvpOneWorldAlienHere();
	if (separate)
	{
		std::ostringstream playerCosts;
		playerCosts << tr("STR_PLAYERS_COSTS") << "> " << Unicode::TOK_COLOR_FLIP
			<< Unicode::formatFunding(_game->getSavedGame()->getSeparatePlayerCosts());
		_txtPlayerCosts->setText(playerCosts.str());
		_txtPlayerCosts->setY(49);
	}
	else
	{
		_txtPlayerCosts->setVisible(false);
	}

	int performanceBonus = _game->getMod()->getPerformanceBonus(_ratingTotal);
	if (separate && performanceBonus > 0)
	{
		// The host already credited every wallet with its share (settleSeparateMonth)
		// and the client adopted those wallets. Show this player's share only.
		const size_t players = std::max<size_t>(1, _game->getSavedGame()->economyPlayers().size());
		performanceBonus = performanceBonus / static_cast<int>(players);
	}
	if (performanceBonus > 0)
	{
		// increase funds by performance bonus
		if (!economy)
			_game->getSavedGame()->setFunds(_game->getSavedGame()->getFunds() + performanceBonus);
		// display
		std::ostringstream ss4;
		ss4 << tr("STR_PERFORMANCE_BONUS") << "> " << Unicode::TOK_COLOR_FLIP << Unicode::formatFunding(performanceBonus);
		_txtBonus->setText(ss4.str());
		if (separate)
		{
			_txtBonus->setY(57);
			_txtDesc->setY(65);
			_txtDesc->setHeight(105);
		}
		else
		{
			// shuffle the fields a bit for the vanilla overview
			int upper = _txtMaintenance->getY();
			int lower = _txtBonus->getY();
			_txtMaintenance->setY(lower);
			_txtBalance->setY(lower);
			_txtBonus->setY(upper);
		}
	}
	else
	{
		_txtBonus->setVisible(false);
		if (separate)
		{
			_txtDesc->setY(57);
			_txtDesc->setHeight(115);
		}
		else
		{
			_txtDesc->setY(_txtBonus->getY());
		}
	}

	std::ostringstream ss3;
	ss3 << tr("STR_BALANCE") << "> " << Unicode::TOK_COLOR_FLIP << Unicode::formatFunding(_game->getSavedGame()->getFundsShown());
	_txtBalance->setText(ss3.str());

	_txtDesc->setWordWrap(true);
	_txtDesc->setScrollable(true);

	// calculate satisfaction
	std::ostringstream ss5;
	std::string satisFactionString = tr("STR_COUNCIL_IS_DISSATISFIED");
	bool resetWarning = true;
	if (_ratingTotal > difficulty_threshold)
	{
		satisFactionString = tr("STR_COUNCIL_IS_GENERALLY_SATISFIED");
	}
	if (_ratingTotal > 500)
	{
		satisFactionString = tr("STR_COUNCIL_IS_VERY_PLEASED");
	}
	if (_lastMonthsRating <= difficulty_threshold && _ratingTotal <= difficulty_threshold)
	{
		satisFactionString = tr("STR_YOU_HAVE_NOT_SUCCEEDED");
		_pactList.erase(_pactList.begin(), _pactList.end());
		_cancelPactList.erase(_cancelPactList.begin(), _cancelPactList.end());
		_happyList.erase(_happyList.begin(), _happyList.end());
		_sadList.erase(_sadList.begin(), _sadList.end());
		_gameOver = 1;
	}

	ss5 << satisFactionString;

	if (!_gameOver)
	{
		// Separate judges the players' combined funds once, on the host, and both
		// machines apply that verdict. Everyone else checks the local funds.
		const bool inDebt = economy ? _separateDebt
			: _game->getSavedGame()->getFunds() <= _game->getMod()->getDefeatFunds();
		const bool wasWarned = economy ? _separateWasWarned : _game->getSavedGame()->getWarned();
		// coop: the alien player of a PvP campaign is not told X-COM's balance. Its report keeps the verdict (the
		// warning, the end of the campaign) without the debt words; X-COM's player ends the campaign for both.
		const bool showsDebt = SeparateEcon::showsHostNotices(_game);
		if (inDebt)
		{
			if (wasWarned)
			{
				if (showsDebt)
				{
					ss5.str("");
					ss5 << tr("STR_YOU_HAVE_NOT_SUCCEEDED");
					_pactList.erase(_pactList.begin(), _pactList.end());
					_cancelPactList.erase(_cancelPactList.begin(), _cancelPactList.end());
					_happyList.erase(_happyList.begin(), _happyList.end());
					_sadList.erase(_sadList.begin(), _sadList.end());
				}
				_gameOver = 2;
			}
			else
			{
				if (showsDebt)
					ss5 << "\n\n" << tr("STR_COUNCIL_REDUCE_DEBTS");
				_game->getSavedGame()->setWarned(true);
				resetWarning = false;
			}
		}
	}
	if (resetWarning && _game->getSavedGame()->getWarned())
	{
		_game->getSavedGame()->setWarned(false);
	}

	ss5 << countryList(_happyList, "STR_COUNTRY_IS_PARTICULARLY_PLEASED", "STR_COUNTRIES_ARE_PARTICULARLY_HAPPY");
	ss5 << countryList(_sadList, "STR_COUNTRY_IS_UNHAPPY_WITH_YOUR_ABILITY", "STR_COUNTRIES_ARE_UNHAPPY_WITH_YOUR_ABILITY");
	ss5 << countryList(_pactList, "STR_COUNTRY_HAS_SIGNED_A_SECRET_PACT", "STR_COUNTRIES_HAVE_SIGNED_A_SECRET_PACT");
	ss5 << countryList(_cancelPactList, "STR_COUNTRY_HAS_CANCELLED_A_SECRET_PACT", "STR_COUNTRIES_HAVE_CANCELLED_A_SECRET_PACT");

	_txtDesc->setText(ss5.str());

	// Give modders some handles on political situation
	// coop: a campaign replica only displays the report. The host spawns these
	// events (their countdown is an RNG roll) and its world_extras result carries
	// them to the replica. A report that ends the campaign spawns none: vanilla empties its lists first, and the alien
	// player's report keeps them on screen.
	const bool spawnPactEvents = !_game->getCoopMod()->isCampaignReplica() && !_gameOver;
	for (const auto& traitorName : _pactList)
	{
		auto traitor = _game->getMod()->getCountry(traitorName, false);
		if (traitor && spawnPactEvents)
		{
			_game->getSavedGame()->spawnEvent(traitor->getSignedPactEvent());
		}
	}
	for (const auto& exTraitorName : _cancelPactList)
	{
		auto exTraitor = _game->getMod()->getCountry(exTraitorName, false);
		if (exTraitor && spawnPactEvents)
		{
			_game->getSavedGame()->spawnEvent(exTraitor->getRejoinedXcomEvent());
		}
	}
}

/**
 *
 */
MonthlyReportState::~MonthlyReportState()
{
}

/**
 * Returns to the previous screen.
 * @param action Pointer to an action.
 */
void MonthlyReportState::btnOkClick(Action *)
{
	if (!_gameOver)
	{
		_game->popState();
		// Award medals for service time
		// Iterate through all your bases
		for (auto* xbase : *_game->getSavedGame()->getBases())
		{
			// Iterate through all your soldiers
			for (auto* soldier : *xbase->getSoldiers())
			{
				// Award medals to eligible soldiers
				soldier->getDiary()->addMonthlyService();
				if (soldier->getDiary()->manageCommendations(_game->getMod(), _game->getSavedGame(), soldier))
				{
					_soldiersMedalled.push_back(soldier);
				}
			}
		}
		SharedEcon::monthReportClosed(_game); // coop
		// coop: the medals are earned in the world either way; the alien player of a PvP campaign is not shown
		// X-COM's soldiers
		if (!_soldiersMedalled.empty() && SeparateEcon::showsHostNotices(_game))
		{
			_game->pushState(new CommendationState(_soldiersMedalled));
		}
		else
		{
			// coop: the X-COM player's own report shows them; they are not new again after its next battle
			CommendationState::coopMarkShown(_soldiersMedalled);
		}

		bool psi = false;
		for (auto* xbase : *_game->getSavedGame()->getBases())
		{
			psi = psi || (xbase->getAvailablePsiLabs() && SeparateEcon::trainsAtBase(_game, xbase)); // coop
		}
		// coop: nor X-COM's psi labs
		if (psi && !Options::anytimePsiTraining && SeparateEcon::showsHostNotices(_game))
		{
			_game->pushState(new PsiTrainingState);
		}
		// Autosave (the coop client-side gate in SaveGameState swallows these)
		if (_game->getSavedGame()->isIronman())
		{
			_game->pushState(new SaveGameState(OPT_GEOSCAPE, SAVE_IRONMAN, _palette));
		}
		else if (Options::autosave)
		{
			_game->pushState(new SaveGameState(OPT_GEOSCAPE, SAVE_AUTO_GEOSCAPE, _palette));
		}
	}
	else if (_gameOver == 2 && !SeparateEcon::showsHostNotices(_game))
	{
		// coop: the alien player of a PvP campaign gets no debt failure screen. Its globe waits under X-COM's player's
		// report, whose failure screen plays the ending for both machines.
		_game->popState();
	}
	else
	{
		if (_txtFailure->getVisible())
		{
			_game->popState(); // in case the cutscene is not marked as "game over" (by accident or not) let's return to the geoscape

			std::string cutsceneId;
			if (_gameOver == 1)
				cutsceneId = _game->getMod()->getLoseRatingCutscene();
			else
				cutsceneId = _game->getMod()->getLoseMoneyCutscene();

			const RuleVideo *videoRule = _game->getMod()->getVideo(cutsceneId, true);
			if (videoRule->getLoseGame())
			{
				_game->getSavedGame()->setEnding(END_LOSE);
			}

			// coop: as GeoscapeEventState - both SHARED machines show this report and play a video without an ending at their own OK
			if (_game->getCoopMod()->getCoopStatic() == true && _game->getCoopMod()->isSharedCampaign() && _game->getSavedGame()->getEnding() == END_NONE) // coop
				_game->getCoopMod()->allow_cutscene = false; // coop: CutsceneState::init skips the relay; GeoscapeState::init re-arms the latch
			_game->pushState(new CutsceneState(cutsceneId));
			if (_game->getSavedGame()->isIronman())
			{
				_game->pushState(new SaveGameState(OPT_GEOSCAPE, SAVE_IRONMAN, _palette));
			}
		}
		else
		{
			_window->setColor(_game->getMod()->getInterface("monthlyReport")->getElement("window")->color2);
			_txtTitle->setVisible(false);
			_txtMonth->setVisible(false);
			_txtRating->setVisible(false);
			_txtIncome->setVisible(false);
			_txtMaintenance->setVisible(false);
			_txtBalance->setVisible(false);
			_txtBonus->setVisible(false);
			_txtDesc->setVisible(false);
			_btnOk->setVisible(false);
			_btnBigOk->setVisible(true);
			_txtFailure->setVisible(true);
			_game->getMod()->playMusic("GMLOSE");
		}
	}
}

/**
 * Update all our activity counters, gather all our scores,
 * get our countries to make sign pacts, adjust their fundings,
 * assess their satisfaction, and finally calculate our overall
 * total score, with thanks to Volutar for the formulas.
 */
void MonthlyReportState::calculateChanges()
{
	// initialize all our variables.
	int globalFundingDiff = 0;
	_lastMonthsRating = 0;
	int xcomSubTotal = 0;
	int xcomTotal = 0;
	int alienTotal = 0;
	int monthOffset = _game->getSavedGame()->getFundsList().size() - 2;
	int lastMonthOffset = _game->getSavedGame()->getFundsList().size() - 3;
	if (lastMonthOffset < 0)
		lastMonthOffset += 2;
	// update activity meters, calculate a total score based on regional activity
	// and gather last month's score
	for (auto* region : *_game->getSavedGame()->getRegions())
	{
		region->newMonth();
		if (region->getActivityXcom().size() > 2)
			_lastMonthsRating += region->getActivityXcom().at(lastMonthOffset) - region->getActivityAlien().at(lastMonthOffset);
		xcomSubTotal += region->getActivityXcom().at(monthOffset);
		alienTotal += region->getActivityAlien().at(monthOffset);
	}

	// apply research bonus AFTER calculating our total, because this bonus applies to the council ONLY,
	// and shouldn't influence each country's decision.

	// the council is more lenient after the first month
	if (_game->getSavedGame()->getMonthsPassed() > 1)
		_game->getSavedGame()->getResearchScores().at(monthOffset) += 400;

	xcomTotal = _game->getSavedGame()->getResearchScores().at(monthOffset) + xcomSubTotal;

	if (_game->getSavedGame()->getResearchScores().size() > 2)
		_lastMonthsRating += _game->getSavedGame()->getResearchScores().at(lastMonthOffset);

	// now that we have our totals we can send the relevant info to the countries
	// and have them make their decisions weighted on the council's perspective.
	const RuleAlienMission *infiltration = _game->getMod()->getRandomMission(OBJECTIVE_INFILTRATION, _game->getSavedGame()->getMonthsPassed());
	int pactScore = 0;
	if (infiltration)
	{
		pactScore = infiltration->getPoints();
	}
	int averageFunding = _game->getSavedGame()->getCountryFunding() / _game->getSavedGame()->getCountries()->size() / 1000 * 1000;
	for (auto* country : *_game->getSavedGame()->getCountries())
	{
		// check pact status before and after, because scripting can arbitrarily form/break pacts
		bool wasInPact = country->getPact();

		// determine satisfaction level, sign pacts, adjust funding
		// and update activity meters,
		country->newMonth(xcomTotal, alienTotal, pactScore, averageFunding, _game->getSavedGame());
		// and after they've made their decisions, calculate the difference, and add
		// them to the appropriate lists.
		_fundingDiff += country->getFunding().back() - country->getFunding().at(country->getFunding().size()-2);

		bool isInPact = country->getPact();
		if (!wasInPact && isInPact) // signed a new pact this month
		{
			_pactList.push_back(country->getRules()->getType());
		}
		else if (wasInPact && !isInPact) // renounced a pact this month
		{
			_cancelPactList.push_back(country->getRules()->getType());
		}

		switch(country->getSatisfaction())
		{
		case Country::Satisfaction::UNHAPPY:
			_sadList.push_back(country->getRules()->getType());
			break;
		case Country::Satisfaction::HAPPY:
			_happyList.push_back(country->getRules()->getType());
			break;
		default:
			break;
		}
	}

	globalFundingDiff = _fundingDiff;

	//calculate total.
	_ratingTotal = xcomTotal - alienTotal;

	// Separate: settle the bonus and the debt verdict before the monthly packet,
	// so the client adopts the same wallets and the same verdict.
	if (_game->getCoopMod()->isSeparateEconomy() && _game->getCoopMod()->getServerOwner())
	{
		settleSeparateMonth();
	}

	// coop
	if (_game->getCoopMod()->getCoopStatic() && _game->getCoopMod()->getServerOwner())
	{

		Json::Value root;

		root["state"] = "monthly_report";
		root["monthsPassed"] = _game->getSavedGame()->getMonthsPassed();

		// countries
		Json::Value countries(Json::arrayValue);

		for (auto* country : *_game->getSavedGame()->getCountries())
		{

			Json::Value c;

			c["type"] = country->getRules()->getType();

			Json::Value funding(Json::arrayValue);

			for (int f : country->getFunding())
				funding.append(f);

			c["funding"] = funding;

			// activityXcom
			Json::Value activityXcom(Json::arrayValue);

			for (int x : country->getActivityXcom())
				activityXcom.append(x);

			c["activityXcom"] = activityXcom;

			// activityAlien
			Json::Value activityAlien(Json::arrayValue);

			for (int a : country->getActivityAlien())
				activityAlien.append(a);

			c["activityAlien"] = activityAlien;

			countries.append(c);

		}

		root["countries"] = countries;

		// regions
		Json::Value regions(Json::arrayValue);

		for (auto* region : *_game->getSavedGame()->getRegions())
		{

			Json::Value r;

			r["type"] = region->getRules()->getType();

			// activityXcom
			Json::Value activityXcom(Json::arrayValue);

			for (int x : region->getActivityXcom())
				activityXcom.append(x);

			r["activityXcom"] = activityXcom;

			// activityAlien
			Json::Value activityAlien(Json::arrayValue);

			for (int a : region->getActivityAlien())
				activityAlien.append(a);

			r["activityAlien"] = activityAlien;

			regions.append(r);
		}

		root["regions"] = regions;

		// month
		root["month"] = _game->getSavedGame()->getTime()->getMonth();
		// year
		root["year"] = _game->getSavedGame()->getTime()->getYear();

		root["fundingDiff"] = _fundingDiff;
		root["globalFundingDiff"] = globalFundingDiff;
		root["ratingTotal"] = _ratingTotal;
		root["lastMonthsRating"] = _lastMonthsRating;

		root["happyList"] = Json::Value(Json::arrayValue);
		for (const auto& s : _happyList)
			root["happyList"].append(s);

		root["sadList"] = Json::Value(Json::arrayValue);
		for (const auto& s : _sadList)
			root["sadList"].append(s);

		root["pactList"] = Json::Value(Json::arrayValue);
		for (const auto& s : _pactList)
			root["pactList"].append(s);

		root["cancelPactList"] = Json::Value(Json::arrayValue);
		for (const auto& s : _cancelPactList)
			root["cancelPactList"].append(s);

		// In SHARED, carry the host's authoritative monthly settlement so
		// the replica overwrites its own recomputed tails and never drifts. This
		// state is constructed AFTER SavedGame::monthlyFunding(), so getFunds() is
		// the settled value and getBaseMaintenance()/getCountryFunding() equal the
		// just-ended month's expenditure/income (bases/countries unchanged since).
		if ((_game->getCoopMod()->isSharedCampaign() || _game->getCoopMod()->isSeparateCampaign()))
		{
			root["sharedFunds"] = Json::Value::Int64(_game->getSavedGame()->getFunds());
			root["sharedMaintenance"] = Json::Value::Int64(_game->getSavedGame()->getBaseMaintenance());
			// Send the host's ACTUAL just-settled series values, because that is
			// exactly what the replica overwrites (_incomes.back()/_expenditures.back()).
			// getCountryFunding() is NOT that number: calculateChanges() above already ran
			// country->newMonth(), so it is NEXT month's funding, and whenever a country's
			// funding actually changed this month the replica adopted a value the host
			// never had (intermittent Graphs->Finance drift). Likewise expenditures are not
			// just base maintenance once anything is purchased.
			const auto& hostIncomes = _game->getSavedGame()->getIncomes();
			const auto& hostExpenditures = _game->getSavedGame()->getExpenditures();
			root["sharedIncome"] = Json::Value::Int64(
				hostIncomes.empty() ? 0 : hostIncomes.back());
			root["sharedExpenditure"] = Json::Value::Int64(
				hostExpenditures.empty() ? 0 : hostExpenditures.back());
			root["sharedResearchScore"] = 0; // new month starts at 0 (matches the roll)
			if (_game->getCoopMod()->isSeparateEconomy())
			{
				Json::Value playerFunds(Json::objectValue);
				Json::Value playerCosts(Json::objectValue);
				for (const auto& player : _game->getSavedGame()->getSeparateCampaign().getPlayers())
				{
					Json::Value history(Json::arrayValue);
					for (int64_t funds : player.second.funds)
						history.append(Json::Value::Int64(funds));
					playerFunds[player.first] = history;
					playerCosts[player.first] = Json::Value::Int64(
						_game->getSavedGame()->getSeparatePlayerCosts(player.first));
				}
				root["separatePlayerFunds"] = playerFunds;
				root["separatePlayerCosts"] = playerCosts;
				root["separateDebt"] = _separateDebt;
				root["separateWarned"] = _separateWasWarned;
			}
			const auto& h17cScores = _game->getSavedGame()->getResearchScores(); // coop: the month just ended
			root["sharedResearchScoreEnded"] = h17cScores.size() >= 2 ? h17cScores[h17cScores.size() - 2] : 0; // coop (council bonus, arcs)
		}

		_game->getCoopMod()->sendTCPPacketData(root.toStyledString());
	}


}

/**
 * Separate host: each player's wallet gets an equal share of the performance
 * bonus, like country funding. The campaign is in debt when the SUM of
 * all players' funds is at or below the mod's defeat threshold; one
 * player may stay negative while the combined total is above it.
 */
void MonthlyReportState::settleSeparateMonth()
{
	SavedGame* save = _game->getSavedGame();
	const std::vector<std::string>& players = save->economyPlayers();
	const int performanceBonus = _game->getMod()->getPerformanceBonus(_ratingTotal);
	if (performanceBonus > 0 && !players.empty())
	{
		const int64_t share = performanceBonus / static_cast<int64_t>(players.size());
		for (const std::string& playerName : players)
		{
			SeparateFundsScope wallet(save, playerName);
			save->setFunds(save->getFunds() + share);
		}
	}
	int64_t combined = 0;
	for (const std::string& playerName : players)
		combined += save->getSeparatePlayerFunds(playerName);
	if (players.empty())
		combined = save->getFunds();
	_separateDebt = combined <= _game->getMod()->getDefeatFunds();
	_separateWasWarned = save->getWarned();
}

/**
 * Builds a sentence from a list of countries, adding the appropriate
 * separators and pluralization.
 * @param countries List of country string IDs.
 * @param singular String ID to append at the end if the list is singular.
 * @param plural String ID to append at the end if the list is plural.
 */
std::string MonthlyReportState::countryList(const std::vector<std::string> &countries, const std::string &singular, const std::string &plural)
{
	std::ostringstream ss;
	if (!countries.empty())
	{
		ss << "\n\n";
		if (countries.size() == 1)
		{
			ss << tr(singular).arg(tr(countries.front()));
		}
		else
		{
			LocalizedText list = tr(countries.front());
			std::vector<std::string>::const_iterator i;
			for (i = countries.begin() + 1; i < countries.end() - 1; ++i)
			{
				list = tr("STR_COUNTRIES_COMMA").arg(list).arg(tr(*i));
			}
			list = tr("STR_COUNTRIES_AND").arg(list).arg(tr(*i));
			ss << tr(plural).arg(list);
		}
	}
	return ss.str();
}

}
