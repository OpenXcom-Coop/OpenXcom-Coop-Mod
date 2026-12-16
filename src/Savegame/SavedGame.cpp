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
#include "SavedGame.h"
#include <sstream>
#include <set>
#include <map>
#include <deque>
#include <iomanip>
#include <algorithm>
#include <functional>
#include <ctime>
#include "../Engine/Yaml.h"
#include "../version.h"
#include "../Engine/Logger.h"
#include "../Mod/Mod.h"
#include "../Engine/RNG.h"
#include "../Engine/Exception.h"
#include "../Engine/Options.h"
#include "../Engine/CrossPlatform.h"
#include "../Engine/ScriptBind.h"
#include "SavedBattleGame.h"
#include "SerializationHelper.h"
#include "GameTime.h"
#include "Country.h"
#include "Base.h"
#include "Craft.h"
#include "EquipmentLayoutItem.h"
#include "Region.h"
#include "Ufo.h"
#include "Waypoint.h"
#include "../Mod/RuleResearch.h"
#include "ResearchProject.h"
#include "ItemContainer.h"
#include "Soldier.h"
#include "Transfer.h"
#include "../Mod/RuleManufacture.h"
#include "../Mod/RuleBaseFacility.h"
#include "../Mod/RuleCraft.h"
#include "../Mod/RuleSoldierTransformation.h"
#include "Production.h"
#include "MissionSite.h"
#include "AlienBase.h"
#include "AlienStrategy.h"
#include "AlienMission.h"
#include "GeoscapeEvent.h"
#include "../Mod/RuleCountry.h"
#include "../Mod/RuleRegion.h"
#include "../Mod/RuleSoldier.h"
#include "../Mod/SoldierNamePool.h"
#include "BaseFacility.h"
#include "MissionStatistics.h"
#include "SoldierDeath.h"
#include "BattleUnitStatistics.h" // BattleUnitKills fields in the [coop-roster] killSoldier log line
#include "SoldierDiary.h"
#include "ResearchDiary.h"
#include "../Mod/AlienRace.h"
#include "RankCount.h"

#include "../CoopMod/connectionTCP.h"
#include "../CoopMod/BattleAuthority.h"
#include "../CoopMod/CoopScriptOwner.h" // coop: battle mod scripts read the script owner's research
#include "../CoopMod/CoopSharedStart.h" // coop: the world streamed at START CAMPAIGN
#include "Upgrade/SaveUpgrade.h"
#include "../version.h" // SAVE_SCHEMA_CURRENT

namespace OpenXcom
{

const std::string SavedGame::AUTOSAVE_GEOSCAPE = "_autogeo_.asav",
				  SavedGame::AUTOSAVE_BATTLESCAPE = "_autobattle_.asav",
				  SavedGame::QUICKSAVE = "_quick_.asav";

namespace
{

bool researchLess(const RuleResearch *a, const RuleResearch *b)
{
	return std::less<const RuleResearch *>{}(a, b);
}

template<typename T>
void sortReserchVector(std::vector<T> &vec)
{
	std::sort(vec.begin(), vec.end(), researchLess);
}

bool haveReserchVector(const std::vector<const RuleResearch*> &vec, const RuleResearch *res)
{
	auto find = std::lower_bound(vec.begin(), vec.end(), res, researchLess);
	return find != vec.end() && *find == res;
}

bool haveReserchVector(const std::vector<const RuleResearch*> &vec,  const std::string &res)
{
	auto find = std::find_if(vec.begin(), vec.end(), [&](const RuleResearch* r){ return r->getName() == res; });
	return find != vec.end();
}

/// The saveSchema stamp for a world of this game mode. Only a cooperative
/// Separate campaign is written at the newest schema; solo, SHARED, PvP and
/// skirmish worlds keep the schema the previous release reads.
int saveSchemaStamp(const SavedGame& save)
{
	return SaveUpgrade::schemaForMode(save.isCoopSave(),
		static_cast<int>(save.getCampaignType()), connectionTCP::_coopGamemode);
}

}

/**
 * Initializes a brand new saved game according to the specified difficulty.
 */
SavedGame::SavedGame() :
	_difficulty(DIFF_BEGINNER), _end(END_NONE), _ironman(false), _coop(false), _campaignType(CoopCampaignType::Separate), _globeLon(0.0), _globeLat(0.0), _globeZoom(0),
	_battleGame(0), _previewBase(nullptr), _debug(false), _warned(false),
	_togglePersonalLight(true), _toggleNightVision(false), _toggleBrightness(0),
	_monthsPassed(-1), _daysPassed(0), _vehiclesLost(0), _craftLostDogfight(0), _craftLostMission(0),
	_selectedBase(0), _autosales(), _disableSoldierEquipment(false), _alienContainmentChecked(false)
{
	_time = new GameTime(6, 1, 1, 1999, 12, 0, 0);
	_alienStrategy = new AlienStrategy();
	_funds.push_back(0);
	_maintenance.push_back(0);
	_researchScores.push_back(0);
	_incomes.push_back(0);
	_expenditures.push_back(0);
	_lastselectedArmor="STR_NONE_UC";

	for (int j = 0; j < MAX_CRAFT_LOADOUT_TEMPLATES; ++j)
	{
		_globalCraftLoadout[j] = new ItemContainer();
	}
}

/**
 * Deletes the game content from memory.
 */
SavedGame::~SavedGame()
{
	delete _time;
	for (auto* country : _countries)
	{
		delete country;
	}
	for (auto* region : _regions)
	{
		delete region;
	}
	for (auto* xbase : _bases)
	{
		delete xbase;
	}
	delete _previewBase;
	for (auto* ufo : _ufos)
	{
		delete ufo;
	}
	for (auto* wp : _waypoints)
	{
		delete wp;
	}
	for (auto* site : _missionSites)
	{
		delete site;
	}
	for (auto* ab : _alienBases)
	{
		delete ab;
	}
	delete _alienStrategy;
	for (auto* am : _activeMissions)
	{
		delete am;
	}
	for (auto* ge : _geoscapeEvents)
	{
		delete ge;
	}
	for (auto* soldier : _deadSoldiers)
	{
		delete soldier;
	}
	for (int j = 0; j < Options::oxceMaxEquipmentLayoutTemplates; ++j)
	{
		for (auto* entry : _globalEquipmentLayout[j])
		{
			delete entry;
		}
	}
	for (int j = 0; j < MAX_CRAFT_LOADOUT_TEMPLATES; ++j)
	{
		delete _globalCraftLoadout[j];
	}
	for (auto* ms : _missionStatistics)
	{
		delete ms;
	}
	for (auto* rde : _researchDiary)
	{
		delete rde;
	}

	delete _battleGame;
}

/**
 * Removes version number from a mod name, if any.
 * @param name Mod id from a savegame.
 * @return Sanitized mod name.
 */
std::string SavedGame::sanitizeModName(const std::string &name)
{
	size_t versionInfoBreakPoint = name.find(" ver: ");
	if (versionInfoBreakPoint == std::string::npos)
	{
		return name;
	}
	else
	{
		return name.substr(0, versionInfoBreakPoint);
	}
}

static bool _isCurrentGameType(const SaveInfo &saveInfo, const std::string &curMaster)
{
	bool matchMasterMod = false;
	if (saveInfo.mods.empty())
	{
		// if no mods listed in the savegame, this is an old-style
		// savegame.  assume "xcom1" as the game type.
		matchMasterMod = (curMaster == "xcom1");
	}
	else
	{
		for (const auto& modName : saveInfo.mods)
		{
			std::string name = SavedGame::sanitizeModName(modName);
			if (name == curMaster)
			{
				matchMasterMod = true;
				break;
			}
		}
	}

	if (!matchMasterMod)
	{
		Log(LOG_DEBUG) << "skipping save from inactive master: " << saveInfo.fileName;
	}

	return matchMasterMod;
}

/**
 * Gets all the info of the saves found in the user folder.
 * @param lang Loaded language.
 * @param autoquick Include autosaves and quicksaves.
 * @return List of saves info.
 */
std::vector<SaveInfo> SavedGame::getList(Language *lang, bool autoquick)
{
	std::vector<SaveInfo> info;
	std::string curMaster = Options::getActiveMaster();
	auto saves = CrossPlatform::getFolderContents(Options::getMasterUserFolder(), "sav");

	if (autoquick)
	{
		auto asaves = CrossPlatform::getFolderContents(Options::getMasterUserFolder(), "asav");
		saves.insert(saves.begin(), asaves.begin(), asaves.end());
	}
	for (const auto& tuple : saves)
	{
		const auto& filename = std::get<0>(tuple);
		try
		{
			SaveInfo saveInfo = getSaveInfo(filename, lang);
			if (!_isCurrentGameType(saveInfo, curMaster))
			{
				continue;
			}
			info.push_back(saveInfo);
		}
		catch (Exception &e)
		{
			Log(LOG_ERROR) << filename << ": " << e.what();
			continue;
		}
		catch (YAML::Exception& e)
		{
			Log(LOG_ERROR) << filename << ": " << e.what();
			continue;
		}
	}

	return info;
}

void SavedGame::loadCoopSaveFromMemory(const std::string& filename, Mod* mod, Language* lang, const std::string& key)
{

	std::string blobCopy;
	{
		std::lock_guard<std::mutex> lock(connectionTCP::coopFilesMutex);

		const auto& coopFiles = connectionTCP::getServerOwner()
									? connectionTCP::coopFilesHost
									: connectionTCP::coopFilesClient;

		auto it = coopFiles.find(key);
		if (it == coopFiles.end())
		{
			DebugLog("Error reading from hash map with key: " + key);
			return;
		}
		blobCopy = it->second;
	}

	YAML::YamlRootNodeReader documents(
		YAML::YamlString{blobCopy},
		"<memory>",
		false);

	// Get brief save info
	const auto& header = documents[0];
	_time->load(header["time"]);
	header.readNode("name", _name, filename);
	header.tryRead("ironman", _ironman);
	header.tryRead("coop", _coop);
	header.tryRead("coopPlayers", _coopPlayers);
	// SHARED/SEPARATE economy model (int). Beside coop; SEPARATE default.
	{
		int coopCampaignTypeInt = 0;
		header.tryRead("coopCampaignType", coopCampaignTypeInt);
		_campaignType = static_cast<CoopCampaignType>(coopCampaignTypeInt);
	}

	// Get full save data
	const auto& reader = documents[1].useIndex();
	reader.tryRead("difficulty", _difficulty);
	_separateCampaign.load(reader["separateCampaign"]);
	reader.tryRead("end", _end);
	if (reader["rng"] && (_ironman || !Options::newSeedOnLoad))
		RNG::setSeed(reader["rng"].readVal<uint64_t>());
	reader.tryRead("monthsPassed", _monthsPassed);

	// coop
	{
		long long blobSaveId = connectionTCP::saveID;
		reader.tryRead("saveID", blobSaveId);
		// coop: a "client_" key is
		// this machine's own world (connectionTCP::pvpClientWorldKey; only a client loads one): the world the host serves at a rejoin or a resume
		// (MAP_RESULT_LOAD_PROGRESS -> LoadGameState), the battle-entry snapshot, the guest-craft sync, a SHARED adoption. The host may serve a stored world whose saveID
		// is older than the one it sent at the join (the host's stored copy after a drop during a host save; a resumed save's embedded world); taking
		// it made this machine's next upload move the host's saveID back and erase the key a later rejoin looks up, and the partner got a new
		// campaign. The id the host sent stays; with no id yet (0) the blob's is taken, as before.
		if (key.compare(0, 7, "client_") == 0 && connectionTCP::saveID != 0)
		{
			if (blobSaveId != connectionTCP::saveID)
				Log(LOG_INFO) << "[coop] own world \"" << key << "\" loaded - saveID stays " << connectionTCP::saveID
					<< " (the blob's is " << blobSaveId << ")";
		}
		else
			connectionTCP::saveID = blobSaveId;
	}
	reader.tryRead("coop_gamemode", connectionTCP::_coopGamemode);
	{
		int storedOwnerId = connectionTCP::coop_save_owner_player_id;
		reader.tryRead("coop_save_owner_player_id", storedOwnerId);
		connectionTCP::coop_save_owner_player_id = connectionTCP::loadedSaveOwnerId(
			storedOwnerId, _coop && (_campaignType == CoopCampaignType::Shared
				|| isSeparateCoopCampaign()));
	}
	// Player profiles are the one-world Separate model; PvP keeps none.
	if (isSeparateCoopCampaign())
	{
		_separateCampaign.reconcilePlayerNames(_coopPlayers);
		_separateCampaign.ensurePlayers(_coopPlayers);
	}
	if (connectionTCP::getServerOwner() == false)
	{
		// coop: a client's PvP alien-side flag is its
		// machine's role, not the loaded world's - the gm2 client is the alien side, every other client is not. Read from
		// the blob, the gm2 alien client took the host world's false at a battle's blob load, wrote it into its own-world
		// snapshot and came back from the battle with its own geoscape sim running.
		connectionTCP::no_bases = (connectionTCP::_coopGamemode == 2);
	}

	reader.tryRead("daysPassed", _daysPassed);
	reader.tryRead("vehiclesLost", _vehiclesLost);
	reader.tryRead("craftLostDogfight", _craftLostDogfight);
	reader.tryRead("craftLostMission", _craftLostMission);
	reader.tryRead("graphRegionToggles", _graphRegionToggles);
	reader.tryRead("graphCountryToggles", _graphCountryToggles);
	reader.tryRead("graphFinanceToggles", _graphFinanceToggles);
	reader.tryRead("funds", _funds);
	if (isSeparateCoopCampaign())
		_separateCampaign.ensurePlayerFunds(_coopPlayers, _funds);
	reader.tryRead("maintenance", _maintenance);
	reader.tryRead("userNotes", _userNotes);
	reader.tryRead("geoscapeDebugLog", _geoscapeDebugLog);
	reader.tryRead("researchScores", _researchScores);
	reader.tryRead("incomes", _incomes);
	reader.tryRead("expenditures", _expenditures);
	reader.tryRead("warned", _warned);
	reader.tryRead("togglePersonalLight", _togglePersonalLight);
	reader.tryRead("toggleNightVision", _toggleNightVision);
	reader.tryRead("toggleBrightness", _toggleBrightness);
	reader.tryRead("globeLon", _globeLon);
	reader.tryRead("globeLat", _globeLat);
	reader.tryRead("globeZoom", _globeZoom);
	reader.tryRead("ids", _ids);

	for (const auto& country : reader["countries"].children())
	{
		std::string type = country["type"].readVal<std::string>();
		if (mod->getCountry(type))
		{
			Country* c = new Country(mod->getCountry(type), false);
			c->load(country, mod->getScriptGlobal());
			_countries.push_back(c);
		}
		else
		{
			Log(LOG_ERROR) << "Failed to load country " << type;
		}
	}

	for (const auto& region : reader["regions"].children())
	{
		std::string type = region["type"].readVal<std::string>();
		if (mod->getRegion(type))
		{
			Region* r = new Region(mod->getRegion(type));
			r->load(region);
			_regions.push_back(r);
		}
		else
		{
			Log(LOG_ERROR) << "Failed to load region " << type;
		}
	}

	// Alien bases must be loaded before alien missions
	for (const auto& alienBase : reader["alienBases"].children())
	{
		std::string deployment = alienBase["deployment"].readVal<std::string>("STR_ALIEN_BASE_ASSAULT");
		if (mod->getDeployment(deployment))
		{
			AlienBase* b = new AlienBase(mod->getDeployment(deployment), 0);
			b->load(alienBase);
			_alienBases.push_back(b);
		}
		else
		{
			Log(LOG_ERROR) << "Failed to load deployment for alien base " << deployment;
		}
	}

	// Missions must be loaded before UFOs.
	for (const auto& alienMission : reader["alienMissions"].children())
	{
		std::string missionType = alienMission["type"].readVal<std::string>();
		if (mod->getAlienMission(missionType))
		{
			const RuleAlienMission& mRule = *mod->getAlienMission(missionType);
			AlienMission* mission = new AlienMission(mRule);
			mission->load(alienMission, *this, mod);
			_activeMissions.push_back(mission);
		}
		else
		{
			Log(LOG_ERROR) << "Failed to load mission " << missionType;
		}
	}

	for (const auto& ufo : reader["ufos"].children())
	{
		std::string type = ufo["type"].readVal<std::string>();
		if (mod->getUfo(type))
		{
			Ufo* u = new Ufo(mod->getUfo(type), 0);
			u->load(ufo, mod->getScriptGlobal(), *mod, *this);
			_ufos.push_back(u);
		}
		else
		{
			Log(LOG_ERROR) << "Failed to load UFO " << type;
		}
	}

	for (const auto& geoEvent : reader["geoscapeEvents"].children())
	{
		std::string eventName = geoEvent["name"].readVal<std::string>();
		if (mod->getEvent(eventName))
		{
			const RuleEvent& eventRule = *mod->getEvent(eventName);
			GeoscapeEvent* event = new GeoscapeEvent(eventRule);
			event->load(geoEvent);
			_geoscapeEvents.push_back(event);
		}
		else
		{
			Log(LOG_ERROR) << "Failed to load geoscape event " << eventName;
		}
	}

	for (const auto& waypoint : reader["waypoints"].children())
	{
		Waypoint* w = new Waypoint();
		w->load(waypoint);
		_waypoints.push_back(w);
	}

	// Backwards compatibility
	for (const auto& terrorSite : reader["terrorSites"].children())
	{
		std::string type = "STR_ALIEN_TERROR";
		std::string deployment = "STR_TERROR_MISSION";
		if (mod->getAlienMission(type) && mod->getDeployment(deployment))
		{
			MissionSite* m = new MissionSite(mod->getAlienMission(type), mod->getDeployment(deployment), nullptr);
			m->load(terrorSite);
			_missionSites.push_back(m);
		}
		else
		{
			Log(LOG_ERROR) << "Failed to load mission " << type << " deployment " << deployment;
		}
	}

	for (const auto& missionSite : reader["missionSites"].children())
	{
		std::string type = missionSite["type"].readVal<std::string>();
		std::string deployment = missionSite["deployment"].readVal<std::string>("STR_TERROR_MISSION");
		std::string alienWeaponDeploy = missionSite["missionCustomDeploy"].readVal<std::string>("");
		if (mod->getAlienMission(type) && mod->getDeployment(deployment))
		{
			MissionSite* m = new MissionSite(mod->getAlienMission(type), mod->getDeployment(deployment), mod->getDeployment(alienWeaponDeploy));
			m->load(missionSite);
			_missionSites.push_back(m);
			// link with UFO
			if (m->getUfoUniqueId() > 0)
			{
				Ufo* ufo = nullptr;
				for (auto* u : _ufos)
				{
					if (u->getUniqueId() == m->getUfoUniqueId())
					{
						ufo = u;
						break;
					}
				}
				if (ufo)
				{
					m->setUfo(ufo);
				}
			}
		}
		else
		{
			Log(LOG_ERROR) << "Failed to load mission " << type << " deployment " << deployment;
		}
	}

	// Discovered Techs Should be loaded before Bases (e.g. for PSI evaluation)
	for (const auto& discovery : reader["discovered"].children())
	{
		std::string research = discovery.readVal<std::string>();
		if (RuleResearch* researchRule = mod->getResearch(research))
		{
			_discovered.push_back(researchRule);
		}
		else
		{
			Log(LOG_ERROR) << "Failed to load research " << research;
		}
	}
	sortReserchVector(_discovered);
	if (isSeparateCoopCampaign() && !_separateCampaign.wasLoadedFromSave())
	{
		std::vector<std::string> legacyResearch;
		for (const auto* research : _discovered)
			if (research) legacyResearch.push_back(research->getName());
		_separateCampaign.migrateLegacyResearch(_coopPlayers, legacyResearch);
	}

	// Research Diary
	{
		std::string name;
		for (const auto& researchDiaryEntryReader : reader["researchDiary"].children())
		{
			researchDiaryEntryReader.readNode("name", name);
			// only valid topics are loaded
			if (RuleResearch* research = mod->getResearch(name, false))
			{
				ResearchDiaryEntry* entry = new ResearchDiaryEntry(research);
				entry->load(researchDiaryEntryReader, mod);
				_researchDiary.push_back(entry);
			}
		}
	}

	reader.tryRead("generatedEvents", _generatedEvents);
	loadUfopediaRuleStatus(reader["ufopediaRuleStatus"]);
	if (isSeparateCoopCampaign())
		_separateCampaign.migrateLegacyUfopediaStatus(_coopPlayers, _ufopediaRuleStatus);
	reader.tryRead("manufactureRuleStatus", _manufactureRuleStatus);
	reader.tryRead("researchRuleStatus", _researchRuleStatus);
	reader.tryRead("monthlyPurchaseLimitLog", _monthlyPurchaseLimitLog);
	reader.tryRead("hiddenPurchaseItems", _hiddenPurchaseItemsMap);
	reader.tryRead("customRuleCraftDeployments", _customRuleCraftDeployments);

	for (const auto& base : reader["bases"].children())
	{
		Base* b = new Base(mod);
		b->load(base, this, false);
		_bases.push_back(b);
	}

	// Finish loading crafts after bases (more specifically after all crafts) are loaded, because of references between crafts (i.e. friendly escorts)
	for (size_t i = 0; i < _bases.size(); ++i)
		_bases[i]->finishLoading(reader["bases"][i], this);

	// Split any soldier still left unowned (999) between the two seats,
	// so a SHARED save - including one created before the ownership split existed - is
	// not left with the whole roster co-owned in battle. No-op outside SHARED.
	migrateSharedSoldierOwnership();

	// Finish loading UFOs after all craft and all other UFOs are loaded
	for (const auto& ufoReader : reader["ufos"].children())
	{
		int uniqueUfoId = ufoReader["uniqueId"].readVal(0);
		if (uniqueUfoId > 0)
		{
			Ufo* ufo = 0;
			for (auto* u : _ufos)
			{
				if (u->getUniqueId() == uniqueUfoId)
				{
					ufo = u;
					break;
				}
			}
			if (ufo)
			{
				ufo->finishLoading(ufoReader, *this);
			}
		}
	}

	for (const auto& popped : reader["poppedResearch"].children())
	{
		std::string id = popped.readVal<std::string>();
		if (mod->getResearch(id))
		{
			_poppedResearch.push_back(mod->getResearch(id));
		}
		else
		{
			Log(LOG_ERROR) << "Failed to load popped research " << id;
		}
	}
	_alienStrategy->load(reader["alienStrategy"], mod);

	for (const auto& weHardlyKnewYe : reader["deadSoldiers"].children())
	{
		std::string type = weHardlyKnewYe["type"].readVal(mod->getSoldiersList().front());
		if (mod->getSoldier(type))
		{
			Soldier* soldier = new Soldier(mod->getSoldier(type), nullptr, 0 /*nationality*/);
			soldier->load(weHardlyKnewYe, mod, this, mod->getScriptGlobal());
			_deadSoldiers.push_back(soldier);
		}
		else
		{
			Log(LOG_ERROR) << "Failed to load dead soldier " << type;
		}
	}

	// Separate: every player keeps their own saved templates and craft type
	// deployments. The world's template slots and deployment map are the host's
	// own; a client takes its set from its player profile (LoadGameState carries
	// a client's set over instead when it already holds a campaign world).
	if (isSeparateCoopCampaign() && !connectionTCP::getServerOwner())
	{
		const int seat = connectionTCP::localSeat();
		const SeparateEcon::CampaignData::PlayerState* profile =
			(seat >= 0 && static_cast<size_t>(seat) < _coopPlayers.size())
			? _separateCampaign.getPlayer(_coopPlayers[seat]) : nullptr;
		setTemplates(profile ? profile->equipmentTemplates : SeparateEcon::EquipmentTemplates(), mod);
		_customRuleCraftDeployments = profile ? profile->craftDeployments : std::map<std::string, RuleCraftDeployment>();
	}
	else
	{
		loadTemplates(reader, mod);
	}

	for (const auto& missionStats : reader["missionStatistics"].children())
	{
		MissionStatistics* ms = new MissionStatistics();
		ms->load(missionStats);
		_missionStatistics.push_back(ms);
	}

	for (const auto& autoSale : reader["autoSales"].children())
	{
		std::string itype = autoSale.readVal<std::string>();
		if (mod->getItem(itype))
		{
			_autosales.insert(mod->getItem(itype));
		}
	}

	if (const YAML::YamlNodeReader& battle = reader["battleGame"])
	{
		_battleGame = new SavedBattleGame(mod, lang);
		_battleGame->load(battle, mod, this);
	}

	_scriptValues.load(reader, mod->getScriptGlobal());
}

/**
 * Gets the info of a specific save file.
 * @param file Save filename.
 * @param lang Loaded language.
 */
SaveInfo SavedGame::getSaveInfo(const std::string &file, Language *lang)
{
	std::string fullname = Options::getMasterUserFolder() + file;
	YAML::YamlRootNodeReader reader(fullname, true);
	SaveInfo save;

	save.fileName = file;

	if (save.fileName == QUICKSAVE)
	{
		save.displayName = lang->getString("STR_QUICK_SAVE_SLOT");
		save.reserved = true;
	}
	else if (save.fileName == AUTOSAVE_GEOSCAPE)
	{
		save.displayName = lang->getString("STR_AUTO_SAVE_GEOSCAPE_SLOT");
		save.reserved = true;
	}
	else if (save.fileName.find(AUTOSAVE_GEOSCAPE) != std::string::npos)
	{
		GameTime time = GameTime(6, 1, 1, 1999, 12, 0, 0);
		if (reader["time"])
			time.load(reader["time"]);
		save.displayName = lang->getString("STR_AUTO_SAVE_GEOSCAPE_SLOT_WITH_NUMBER").arg(time.getDayString(lang));
		save.reserved = true;
	}
	else if (save.fileName == AUTOSAVE_BATTLESCAPE)
	{
		save.displayName = lang->getString("STR_AUTO_SAVE_BATTLESCAPE_SLOT");
		save.reserved = true;
	}
	else if (save.fileName.find(AUTOSAVE_BATTLESCAPE) != std::string::npos)
	{
		int turn = reader["turn"].readVal(0);
		save.displayName = lang->getString("STR_AUTO_SAVE_BATTLESCAPE_SLOT_WITH_NUMBER").arg(turn);
		save.reserved = true;
	}
	else
	{
		if (!reader.tryRead("name", save.displayName))
			save.displayName = CrossPlatform::noExt(file);
		save.reserved = false;
	}

	save.timestamp = CrossPlatform::getDateModified(fullname);
	std::pair<std::string, std::string> str = CrossPlatform::timeToString(save.timestamp);
	save.isoDate = str.first;
	save.isoTime = str.second;
	reader.tryRead("mods", save.mods);

	std::ostringstream details;
	if (reader["turn"])
	{
		details << lang->getString("STR_BATTLESCAPE") << ": " << lang->getString(reader["mission"].readVal<std::string>()) << ", ";
		details << lang->getString("STR_TURN").arg(reader["turn"].readVal<int>());
	}
	else
	{
		GameTime time = GameTime(6, 1, 1, 1999, 12, 0, 0);
		time.load(reader["time"]);
		details << lang->getString("STR_GEOSCAPE") << ": ";
		details << time.getDayString(lang) << " " << lang->getString(time.getMonthString()) << " " << time.getYear() << ", ";
		details << time.getHour() << ":" << std::setfill('0') << std::setw(2) << time.getMinute();
	}
	if (reader["ironman"].readVal(false))
	{
		details << " (" << lang->getString("STR_IRONMAN") << ")";
	}
	save.details = details.str();

	// co-op campaigns are marked in the list so players know the save
	// demands a session
	save.coop = reader["coop"].readVal(false);
	if (save.coop)
	{
		save.details = "Co-op - " + save.details;
	}

	return save;
}

// coop
void SavedGame::setMonthsPassed(int months)
{
	_monthsPassed = months;
}

void SavedGame::setDaysPassed(int days)
{
	_daysPassed = days;
}

/**
 * Add a ResearchProject to the list of already discovered ResearchProject
 * @param research The newly found ResearchProject
 */
void SavedGame::addFinishedResearchSimple(const RuleResearch* research)
{
	_discovered.push_back(research);
	sortReserchVector(_discovered);
}

/**
 * Loads a saved game's contents from a YAML file.
/**
 * Give every still-unowned soldier (ownerPlayerId 999) a seat, so a
 * SHARED battle splits control by owner instead of leaving the whole roster
 * host-controlled / co-owned. Deterministic by soldier id so the host and every
 * replica agree; a no-op outside SHARED and for soldiers already owned (hires, or a
 * roster the creation-time split already handled).
 */
void SavedGame::migrateSharedSoldierOwnership()
{
	if (_campaignType != CoopCampaignType::Shared)
	{
		return;
	}
	for (auto* base : _bases)
	{
		for (auto* soldier : *base->getSoldiers())
		{
			if (soldier->getOwnerPlayerId() == 999)
			{
				soldier->setOwnerPlayerId(soldier->getId() % 2);
			}
		}
	}
}

/**
 * @note Assumes the saved game is blank.
 * @param filename YAML filename.
 * @param mod Mod for the saved game.
 * @param lang Loaded language.
 */
void SavedGame::load(const std::string &filename, Mod *mod, Language *lang)
{

	std::string filepath = Options::getMasterUserFolder() + filename;
	YAML::YamlRootNodeReader documents(filepath, false, false);

	// Get brief save info
	const auto& header = documents[0];
	_time->load(header["time"]);
	header.readNode("name", _name, filename);
	header.tryRead("ironman", _ironman);
	header.tryRead("coop", _coop);
	header.tryRead("coopPlayers", _coopPlayers);
	// SHARED/SEPARATE economy model (int). Beside coop; SEPARATE default.
	{
		int coopCampaignTypeInt = 0;
		header.tryRead("coopCampaignType", coopCampaignTypeInt);
		_campaignType = static_cast<CoopCampaignType>(coopCampaignTypeInt);
	}

	// coop: a save the gm3 alien host wrote while it borrowed the X-COM player's world for a
	// battle - the borrow's record, kept for the RESUME (connectionTCP::coopPvpResumeBorrow). Every menu load resets it first.
	connectionTCP::coopPvpLoadedBorrow = Json::Value();
	if (_coop && header["coopPvpBorrowed"])
	{
		const auto& borrowedReader = header["coopPvpBorrowed"];
		std::string kind, craftType, targetKind;
		int craftId = -1, targetCoopId = 0;
		bool targetMirror = false;
		borrowedReader.tryRead("kind", kind);
		borrowedReader.tryRead("craftType", craftType);
		borrowedReader.tryRead("craftId", craftId);
		borrowedReader.tryRead("targetKind", targetKind);
		borrowedReader.tryRead("targetCoopId", targetCoopId);
		borrowedReader.tryRead("targetMirror", targetMirror);
		Json::Value rec(Json::objectValue);
		rec["kind"] = kind; rec["craftType"] = craftType; rec["craftId"] = craftId;
		rec["targetKind"] = targetKind; rec["targetCoopId"] = targetCoopId; rec["targetMirror"] = targetMirror;
		connectionTCP::coopPvpLoadedBorrow = rec;
	}

	// A mid-battle coop save is
	// stamped with the wire protocol it was written under (coopBattleProtocol,
	// save()'s header write). A DIFFERENT BUILD (a full host restart on a
	// newer/older version) resuming a save whose body carries a battle
	// refuses HERE, before the schema gate below even finishes classifying
	// the rest of the document - the same "classify before you build more of
	// the SavedGame" discipline. `header["turn"]` is battle-only (written
	// only when _battleGame != 0 in save(); it is getSaveInfo()'s own
	// battle-vs-geoscape discriminator too), so a geoscape coop save or a
	// solo save - which never carry coopBattleProtocol at all - are
	// UNAFFECTED and stay byte-identical. This is a MENU load only
	// (loadCoopSaveFromMemory(), the coop-orchestrated blob load, is a
	// SEPARATE function and never reaches this gate - same discipline as the
	// schema gate immediately below, which is menu-load-only too).
	// coop: an UNSTAMPED mid-battle co-op save
	// was made by an older version (older versions never write coopBattleProtocol). One whose game mode the conversion
	// handles loads on and is converted once its battle is loaded (the hook after the battleGame block below); any other
	// unstamped one, and every stamp other than 1, still refuses.
	bool coopOlderBattle = false;
	if (_coop && header["turn"])
	{
		int coopBattleProtocol = -1;
		const bool coopStamped = header.tryRead("coopBattleProtocol", coopBattleProtocol);
		int coopOlderGamemode = 0;
		documents[1].tryRead("coop_gamemode", coopOlderGamemode);
		if (!coopStamped && coopOlderBattleConvertible(coopOlderGamemode))
		{
			coopOlderBattle = true;
		}
		else if (!coopStamped || coopBattleProtocol != 1)
		{
			// coop: an UNSTAMPED gm3 PvP campaign
			// battle save (an older version's: it holds no world of the alien player, so it is never converted) refuses with where to ask
			// for a repair. Every other refusal here keeps the text below.
			if (!coopStamped && coopOlderGamemode == 3)
			{
				throw Exception("This mid-battle co-op save was made by a different version of the mod and cannot be resumed. Finish or abandon the battle on the version that saved it, or ask the developers to repair your save by opening an issue at https://github.com/OpenXcom-Coop/OpenXcom-Coop-Mod/issues");
			}
			throw Exception("This mid-battle co-op save was made by a different version of the mod and cannot be resumed. Finish or abandon the battle on the version that saved it.");
		}
	}

	// Get full save data
	const auto& reader = documents[1].useIndex();

	// Schema gate (Phase A, defensive form): classify the raw documents before we
	// build any more of the SavedGame. Current and solo saves load normally; a save
	// carrying an older co-op schema - or one made by a newer build - is refused
	// here with a clear message instead of silently mis-loading. Phase B replaces
	// this throw with the in-game upgrade dialog + runner (src/Savegame/Upgrade/).
	// The old ad-hoc in-place v1.8.4 migration that used to live here (and again
	// below) has been removed; its ingestion knowledge now lives in a framework step.
	{
		SaveUpgrade::DetectedSchema detected =
			SaveUpgrade::SchemaDetector::detectFromReaders(header, reader, Options::getMasterUserFolder());
		if (detected.kind == SaveUpgrade::DetectedSchema::Legacy)
		{
			throw Exception("This save was made by an older version of the X-COM Co-op Mod and must be upgraded before it can be played. A future build will offer to upgrade it automatically; for now, keep using the version that created it.");
		}
		if (detected.kind == SaveUpgrade::DetectedSchema::UnknownFuture)
		{
			throw Exception("This save was made by a newer version of the X-COM Co-op Mod (save schema " + std::to_string(detected.schema) + ") and cannot be loaded by this build. Please update the mod.");
		}
		// Current or Solo: fall through and load normally.
	}

	reader.tryRead("difficulty", _difficulty);
	_separateCampaign.load(reader["separateCampaign"]);
	reader.tryRead("end", _end);
	if (reader["rng"] && (_ironman || !Options::newSeedOnLoad))
		RNG::setSeed(reader["rng"].readVal<uint64_t>());
	reader.tryRead("monthsPassed", _monthsPassed);

	// coop
	// Default to 0 first: a solo/legacy save has no saveID key, and tryRead
	// leaves the global untouched on a miss - which would let a prior coop
	// session's saveID leak into this loaded game.
	connectionTCP::saveID = 0;
	reader.tryRead("saveID", connectionTCP::saveID);
	reader.tryRead("coop_gamemode", connectionTCP::_coopGamemode);
	// coop: the mode this save was played in, kept on the save itself - the host window resets the live
	// mode of every resume that is not PvP to 1 (HostMenu::hostTCPGame), so LobbyMenu::resumeCampaign reads this, never the global.
	reader.tryRead("coop_gamemode", _coopLoadedGamemode);
	{
		int storedOwnerId = connectionTCP::coop_save_owner_player_id;
		reader.tryRead("coop_save_owner_player_id", storedOwnerId);
		connectionTCP::coop_save_owner_player_id = connectionTCP::loadedSaveOwnerId(
			storedOwnerId, _coop && (_campaignType == CoopCampaignType::Shared
				|| isSeparateCoopCampaign()));
	}
	// Player profiles are the one-world Separate model; PvP keeps none.
	if (isSeparateCoopCampaign())
	{
		_separateCampaign.reconcilePlayerNames(_coopPlayers);
		_separateCampaign.ensurePlayers(_coopPlayers);
	}
	// Only adversarial PvP keeps distinct player worlds. Shared and Separate
	// campaigns always load one authoritative host world and never restore
	// player-world blobs.
	// Single-authority: a PvP host save embeds every client-world blob captured
	// at save time. Restore them as the served copies (memory only - the
	// reconnect flow streams from these), so a rolled-back save rolls every
	// client back too. The load defines the full served set: stale host blobs
	// from another campaign/session are dropped first, so a solo or different
	// save never serves (or re-embeds) a foreign client world.
	if (connectionTCP::_coopGamemode == 2 || connectionTCP::_coopGamemode == 3)
	{
		std::lock_guard<std::mutex> lock(connectionTCP::coopFilesMutex);
		for (auto it = connectionTCP::coopFilesHost.begin(); it != connectionTCP::coopFilesHost.end();)
		{
			if (it->first.compare(0, 5, "host_") == 0)
				it = connectionTCP::coopFilesHost.erase(it);
			else
				++it;
		}
		if (reader["coopClientSaves"])
		{
			for (const auto& entry : reader["coopClientSaves"].children())
			{
				std::string key;
				entry.tryRead("key", key);
				if (key.empty() || !entry["blob"])
					continue;
				std::vector<char> blob = entry["blob"].readValBase64();
				connectionTCP::coopFilesHost[key] = std::string(blob.begin(), blob.end());
				Log(LOG_INFO) << "[coop-transfer] restored embedded client blob '" << key << "' (" << blob.size() << " bytes)";
			}
		}
	}
	if (connectionTCP::getServerOwner() == false)
	{
		reader.tryRead("no_bases", connectionTCP::no_bases);
	}

	reader.tryRead("daysPassed", _daysPassed);
	reader.tryRead("vehiclesLost", _vehiclesLost);
	reader.tryRead("craftLostDogfight", _craftLostDogfight);
	reader.tryRead("craftLostMission", _craftLostMission);
	reader.tryRead("graphRegionToggles", _graphRegionToggles);
	reader.tryRead("graphCountryToggles", _graphCountryToggles);
	reader.tryRead("graphFinanceToggles", _graphFinanceToggles);
	reader.tryRead("funds", _funds);
	if (isSeparateCoopCampaign())
		_separateCampaign.ensurePlayerFunds(_coopPlayers, _funds);
	reader.tryRead("maintenance", _maintenance);
	reader.tryRead("userNotes", _userNotes);
	reader.tryRead("geoscapeDebugLog", _geoscapeDebugLog);
	reader.tryRead("researchScores", _researchScores);
	reader.tryRead("incomes", _incomes);
	reader.tryRead("expenditures", _expenditures);
	reader.tryRead("warned", _warned);
	reader.tryRead("togglePersonalLight", _togglePersonalLight);
	reader.tryRead("toggleNightVision", _toggleNightVision);
	reader.tryRead("toggleBrightness", _toggleBrightness);
	reader.tryRead("globeLon", _globeLon);
	reader.tryRead("globeLat", _globeLat);
	reader.tryRead("globeZoom", _globeZoom);
	reader.tryRead("ids", _ids);

	for (const auto& country : reader["countries"].children())
	{
		std::string type = country["type"].readVal<std::string>();
		if (mod->getCountry(type))
		{
			Country *c = new Country(mod->getCountry(type), false);
			c->load(country, mod->getScriptGlobal());
			_countries.push_back(c);
		}
		else
		{
			Log(LOG_ERROR) << "Failed to load country " << type;
		}
	}

	for (const auto& region : reader["regions"].children())
	{
		std::string type = region["type"].readVal<std::string>();
		if (mod->getRegion(type))
		{
			Region *r = new Region(mod->getRegion(type));
			r->load(region);
			_regions.push_back(r);
		}
		else
		{
			Log(LOG_ERROR) << "Failed to load region " << type;
		}
	}

	// Alien bases must be loaded before alien missions
	for (const auto& alienBase : reader["alienBases"].children())
	{
		std::string deployment = alienBase["deployment"].readVal<std::string>("STR_ALIEN_BASE_ASSAULT");
		if (mod->getDeployment(deployment))
		{
			AlienBase *b = new AlienBase(mod->getDeployment(deployment), 0);
			b->load(alienBase);
			_alienBases.push_back(b);
		}
		else
		{
			Log(LOG_ERROR) << "Failed to load deployment for alien base " << deployment;
		}
	}

	// Missions must be loaded before UFOs.
	for (const auto& alienMission : reader["alienMissions"].children())
	{
		std::string missionType = alienMission["type"].readVal<std::string>();
		if (mod->getAlienMission(missionType))
		{
			const RuleAlienMission &mRule = *mod->getAlienMission(missionType);
			AlienMission *mission = new AlienMission(mRule);
			mission->load(alienMission, *this, mod);
			_activeMissions.push_back(mission);
		}
		else
		{
			Log(LOG_ERROR) << "Failed to load mission " << missionType;
		}
	}

	for (const auto& ufo : reader["ufos"].children())
	{
		std::string type = ufo["type"].readVal<std::string>();
		if (mod->getUfo(type))
		{
			Ufo *u = new Ufo(mod->getUfo(type), 0);
			u->load(ufo, mod->getScriptGlobal(), *mod, *this);
			_ufos.push_back(u);
		}
		else
		{
			Log(LOG_ERROR) << "Failed to load UFO " << type;
		}
	}

	for (const auto& geoEvent : reader["geoscapeEvents"].children())
	{
		std::string eventName = geoEvent["name"].readVal<std::string>();
		if (mod->getEvent(eventName))
		{
			const RuleEvent &eventRule = *mod->getEvent(eventName);
			GeoscapeEvent *event = new GeoscapeEvent(eventRule);
			event->load(geoEvent);
			_geoscapeEvents.push_back(event);
		}
		else
		{
			Log(LOG_ERROR) << "Failed to load geoscape event " << eventName;
		}
	}

	for (const auto& waypoint : reader["waypoints"].children())
	{
		Waypoint *w = new Waypoint();
		w->load(waypoint);
		_waypoints.push_back(w);
	}

	// Backwards compatibility
	for (const auto& terrorSite : reader["terrorSites"].children())
	{
		std::string type = "STR_ALIEN_TERROR";
		std::string deployment = "STR_TERROR_MISSION";
		if (mod->getAlienMission(type) && mod->getDeployment(deployment))
		{
			MissionSite *m = new MissionSite(mod->getAlienMission(type), mod->getDeployment(deployment), nullptr);
			m->load(terrorSite);
			_missionSites.push_back(m);
		}
		else
		{
			Log(LOG_ERROR) << "Failed to load mission " << type << " deployment " << deployment;
		}
	}

	for (const auto& missionSite : reader["missionSites"].children())
	{
		std::string type = missionSite["type"].readVal<std::string>();
		std::string deployment = missionSite["deployment"].readVal<std::string>("STR_TERROR_MISSION");
		std::string alienWeaponDeploy = missionSite["missionCustomDeploy"].readVal<std::string>("");
		if (mod->getAlienMission(type) && mod->getDeployment(deployment))
		{
			MissionSite *m = new MissionSite(mod->getAlienMission(type), mod->getDeployment(deployment), mod->getDeployment(alienWeaponDeploy));
			m->load(missionSite);
			_missionSites.push_back(m);
			// link with UFO
			if (m->getUfoUniqueId() > 0)
			{
				Ufo* ufo = nullptr;
				for (auto* u : _ufos)
				{
					if (u->getUniqueId() == m->getUfoUniqueId())
					{
						ufo = u;
						break;
					}
				}
				if (ufo)
				{
					m->setUfo(ufo);
				}
			}
		}
		else
		{
			Log(LOG_ERROR) << "Failed to load mission " << type << " deployment " << deployment;
		}
	}

	// Discovered Techs Should be loaded before Bases (e.g. for PSI evaluation)
	for (const auto& discovery : reader["discovered"].children())
	{
		std::string research = discovery.readVal<std::string>();
		if (RuleResearch* researchRule = mod->getResearch(research))
		{
			_discovered.push_back(researchRule);
		}
		else
		{
			Log(LOG_ERROR) << "Failed to load research " << research;
		}
	}
	sortReserchVector(_discovered);
	if (isSeparateCoopCampaign() && !_separateCampaign.wasLoadedFromSave())
	{
		std::vector<std::string> legacyResearch;
		for (const auto* research : _discovered)
			if (research) legacyResearch.push_back(research->getName());
		_separateCampaign.migrateLegacyResearch(_coopPlayers, legacyResearch);
	}

	// Research Diary
	{
		std::string name;
		for (const auto& researchDiaryEntryReader : reader["researchDiary"].children())
		{
			researchDiaryEntryReader.readNode("name", name);
			// only valid topics are loaded
			if (RuleResearch* research = mod->getResearch(name, false))
			{
				ResearchDiaryEntry* entry = new ResearchDiaryEntry(research);
				entry->load(researchDiaryEntryReader, mod);
				_researchDiary.push_back(entry);
			}
		}
	}

	reader.tryRead("generatedEvents", _generatedEvents);
	loadUfopediaRuleStatus(reader["ufopediaRuleStatus"]);
	if (isSeparateCoopCampaign())
		_separateCampaign.migrateLegacyUfopediaStatus(_coopPlayers, _ufopediaRuleStatus);
	reader.tryRead("manufactureRuleStatus", _manufactureRuleStatus);
	reader.tryRead("researchRuleStatus", _researchRuleStatus);
	reader.tryRead("monthlyPurchaseLimitLog", _monthlyPurchaseLimitLog);
	reader.tryRead("hiddenPurchaseItems", _hiddenPurchaseItemsMap);
	reader.tryRead("customRuleCraftDeployments", _customRuleCraftDeployments);

	for (const auto& base : reader["bases"].children())
	{
		Base *b = new Base(mod);
		b->load(base, this, false);
		_bases.push_back(b);
	}

	// Finish loading crafts after bases (more specifically after all crafts) are loaded, because of references between crafts (i.e. friendly escorts)
	for (size_t i = 0; i < _bases.size(); ++i)
		_bases[i]->finishLoading(reader["bases"][i], this);

	// Split any soldier still left unowned (999) between the two seats,
	// so a SHARED save - including one created before the ownership split existed - is
	// not left with the whole roster co-owned in battle. No-op outside SHARED.
	migrateSharedSoldierOwnership();

	// Finish loading UFOs after all craft and all other UFOs are loaded
	for (const auto& ufoReader : reader["ufos"].children())
	{
		int uniqueUfoId = ufoReader["uniqueId"].readVal(0);
		if (uniqueUfoId > 0)
		{
			Ufo *ufo = 0;
			for (auto* u : _ufos)
			{
				if (u->getUniqueId() == uniqueUfoId)
				{
					ufo = u;
					break;
				}
			}
			if (ufo)
			{
				ufo->finishLoading(ufoReader, *this);
			}
		}
	}

	for (const auto& popped : reader["poppedResearch"].children())
	{
		std::string id = popped.readVal<std::string>();
		if (mod->getResearch(id))
		{
			_poppedResearch.push_back(mod->getResearch(id));
		}
		else
		{
			Log(LOG_ERROR) << "Failed to load popped research " << id;
		}
	}
	_alienStrategy->load(reader["alienStrategy"], mod);

	for (const auto& weHardlyKnewYe : reader["deadSoldiers"].children())
	{
		std::string type = weHardlyKnewYe["type"].readVal(mod->getSoldiersList().front());
		if (mod->getSoldier(type))
		{
			Soldier *soldier = new Soldier(mod->getSoldier(type), nullptr, 0 /*nationality*/);
			soldier->load(weHardlyKnewYe, mod, this, mod->getScriptGlobal());
			_deadSoldiers.push_back(soldier);
		}
		else
		{
			Log(LOG_ERROR) << "Failed to load dead soldier " << type;
		}
	}

	loadTemplates(reader, mod);

	for (const auto& missionStats : reader["missionStatistics"].children())
	{
		MissionStatistics *ms = new MissionStatistics();
		ms->load(missionStats);
		_missionStatistics.push_back(ms);
	}

	for (const auto& autoSale : reader["autoSales"].children())
	{
		std::string itype = autoSale.readVal<std::string>();
		if (mod->getItem(itype))
		{
			_autosales.insert(mod->getItem(itype));
		}
	}

	if (const YAML::YamlNodeReader& battle = reader["battleGame"])
	{
		_battleGame = new SavedBattleGame(mod, lang);
		_battleGame->load(battle, mod, this);
	}

	// coop: a co-op Custom Battle saved
	// mid-battle by an older version carries no header `coop`, so the gate above never sees it. It is converted the same way
	// (seat tags, the turn mode it was played in, the mission deployment), so CONTINUE BATTLE resumes it with each player
	// commanding its own soldiers and nobody the aliens. A save this build wrote is never converted (BattleAuthority.h).
	if (!_coop && _battleGame && coopOlderCustomBattleSave(reader))
	{
		Log(LOG_INFO) << "[coop-convert] an older version's co-op Custom Battle save - converted as a classic co-op battle";
		coopOlderBattle = true;
	}

	// coop: an older version's mid-battle co-op save (the gate above) - convert its battle, the
	// partner worlds this load restored and the battle mirrors (BattleAuthority.h).
	if (coopOlderBattle && _battleGame)
	{
		coopConvertOlderBattleSave(this, mod, reader);
	}

	_scriptValues.load(reader, mod->getScriptGlobal());

}

void SavedGame::loadTemplates(const YAML::YamlNodeReader& reader, const Mod* mod)
{
	for (int j = 0; j < Options::oxceMaxEquipmentLayoutTemplates; ++j)
	{
		for (const auto& layout : reader[ryml::to_csubstr("globalEquipmentLayout" + std::to_string(j))].children())
		{
			try
			{
				_globalEquipmentLayout[j].push_back(new EquipmentLayoutItem(layout, mod));
			}
			catch (Exception& ex)
			{
				Log(LOG_ERROR) << "Error loading Layout: " << ex.what();
			}
		}
		if (const auto& layoutName = reader[ryml::to_csubstr("globalEquipmentLayoutName" + std::to_string(j))])
			_globalEquipmentLayoutName[j] = layoutName.readVal<std::string>();
		if (const auto& layoutArmor = reader[ryml::to_csubstr("globalEquipmentLayoutArmor" + std::to_string(j))])
			_globalEquipmentLayoutArmor[j] = layoutArmor.readVal<std::string>();
	}

	for (int j = 0; j < MAX_CRAFT_LOADOUT_TEMPLATES; ++j)
	{
		if (const auto& loadout = reader[ryml::to_csubstr("globalCraftLoadout" + std::to_string(j))])
			_globalCraftLoadout[j]->load(loadout, mod);
		if (const auto& loadoutName = reader[ryml::to_csubstr("globalCraftLoadoutName" + std::to_string(j))])
			_globalCraftLoadoutName[j] = loadoutName.readVal<std::string>();
	}
}

void SavedGame::clearTemplates()
{
	for (int j = 0; j < Options::oxceMaxEquipmentLayoutTemplates; ++j)
	{
		for (auto* entry : _globalEquipmentLayout[j])
		{
			delete entry;
		}
		_globalEquipmentLayout[j].clear();
		_globalEquipmentLayoutName[j].clear();
		_globalEquipmentLayoutArmor[j].clear();
	}
	for (int j = 0; j < MAX_CRAFT_LOADOUT_TEMPLATES; ++j)
	{
		_globalCraftLoadout[j]->clear();
		_globalCraftLoadoutName[j].clear();
	}
}

void SavedGame::copyTemplatesFrom(const SavedGame& other)
{
	clearTemplates();
	for (int j = 0; j < Options::oxceMaxEquipmentLayoutTemplates; ++j)
	{
		for (const auto* entry : other._globalEquipmentLayout[j])
		{
			_globalEquipmentLayout[j].push_back(new EquipmentLayoutItem(*entry));
		}
		_globalEquipmentLayoutName[j] = other._globalEquipmentLayoutName[j];
		_globalEquipmentLayoutArmor[j] = other._globalEquipmentLayoutArmor[j];
	}
	for (int j = 0; j < MAX_CRAFT_LOADOUT_TEMPLATES; ++j)
	{
		*_globalCraftLoadout[j] = *other._globalCraftLoadout[j];
		_globalCraftLoadoutName[j] = other._globalCraftLoadoutName[j];
	}
}

void SavedGame::setTemplates(const SeparateEcon::EquipmentTemplates& templates, const Mod* mod)
{
	clearTemplates();
	if (templates.empty())
		return;
	// The profile set is kept in the same keys as the world's own slots, so
	// loadTemplates reads it, with the same handling of unknown types.
	YAML::YamlRootNodeWriter writer;
	templates.save(writer);
	const YAML::YamlRootNodeReader reader(writer.emit(), "(player templates)", false);
	loadTemplates(reader, mod);
}

const std::map<std::string, RuleCraftDeployment>& SavedGame::getCraftDeploymentsOf(const Craft* craft) const
{
	// Separate: the world's own map is this machine's player's; another
	// player's craft uses the deployments kept in that player's profile.
	if (craft && craft->getBase() && craft->getBase()->_isForeignBase && isSeparateCoopCampaign())
	{
		static const std::map<std::string, RuleCraftDeployment> none;
		const SeparateEcon::CampaignData::PlayerState* profile =
			_separateCampaign.getPlayer(craft->getBase()->getOwnerPlayerName());
		return profile ? profile->craftDeployments : none;
	}
	return _customRuleCraftDeployments;
}

void SavedGame::loadUfopediaRuleStatus(const YAML::YamlNodeReader& reader)
{
	reader.tryReadVal(_ufopediaRuleStatus);
}

template <typename T, typename... Args>
void saveVector(YAML::YamlNodeWriter& writer, const std::vector<T*>& vector, const ryml::csubstr& key, Args... args)
{
	if (vector.empty())
		return;
	YAML::YamlNodeWriter sequenceWriter = writer[key];
	sequenceWriter.setAsSeq();
	for (const T* item : vector)
		item->save(sequenceWriter.write(), args...);
}

// coop
template <typename T, typename Pred, typename... Args>
void saveVectorIf(YAML::YamlNodeWriter& writer,
				  const std::vector<T*>& vec,
				  const ryml::csubstr& key,
				  Pred&& keep,
				  Args&&... args)
{
	if (vec.empty())
		return;
	auto seq = writer[key];
	seq.setAsSeq();
	for (const T* item : vec)
	{
		if (!keep(item))
			continue; // filtering here
		item->save(seq.write(), std::forward<Args>(args)...);
	}
}

void SavedGame::saveCoopToMemory(const std::string& filename, Mod* mod, const std::string& key) const
{
	YAML::YamlRootNodeWriter headerWriter;
	headerWriter.setAsMap();
	// Saves the brief game info used in the saves list

	headerWriter.write("name", _name);
	headerWriter.write("version", OPENXCOM_VERSION_SHORT);
	headerWriter.write("engine", OPENXCOM_VERSION_ENGINE);
	std::string git_sha = OPENXCOM_VERSION_GIT;
	if (!git_sha.empty() && git_sha[0] == '.')
		git_sha.erase(0, 1);
	headerWriter.write("build", git_sha);
	// Schema stamp: every save (the host .sav AND every embedded client blob, which
	// are full 2-doc saves) carries its game mode's save schema so the load gate
	// can classify old saves. Unstamped schema-2 saves gain this on their next save.
	// See src/Savegame/Upgrade/.
	headerWriter.write("saveSchema", saveSchemaStamp(*this));
	_time->save(headerWriter["time"]);
	// coop: a preview battle (the Ufopaedia craft deployment, the base preview) is not part of the world - vanilla never
	// saves one, and a peer loading it null-derefs the Ufopaedia's stand-in soldiers (ids -1..-n, in no base), the crash buildCoopStub
	// avoids below: a co-op blob carries neither the preview battle nor its header markers.
	const bool coopSaveBattle = _battleGame != 0 && !_battleGame->isPreview();
	if (coopSaveBattle)
	{
		headerWriter.write("mission", _battleGame->getMissionType());
		headerWriter.write("target", _battleGame->getMissionTarget());
		headerWriter.write("craftOrBase", _battleGame->getMissionCraftOrBase()).setAsQuotedAndEscaped();
		headerWriter.write("turn", _battleGame->getTurn());
	}

	// only save mods that work with the current master
	std::vector<std::string> modsList;
	for (const auto* modInfo : Options::getActiveMods())
		modsList.push_back(modInfo->getId() + " ver: " + modInfo->getVersion());
	headerWriter.write("mods", modsList);

	if (_ironman)
		headerWriter.write("ironman", _ironman);

	// coop campaign markers (kept in blob headers too, so client worlds
	// loaded from memory carry the same campaign identity)
	if (_coop)
	{
		headerWriter.write("coop", _coop);
		headerWriter.write("coopPlayers", _coopPlayers);
		// Economy model beside coop (int); mirror of the load read.
		headerWriter.write("coopCampaignType", static_cast<int>(_campaignType));
	}

	// Saves the full game data to the save
	YAML::YamlRootNodeWriter writer(1000000); // 1MB starting buffer
	writer.setAsMap();
	writer.write("difficulty", _difficulty);
	writer.write("end", _end);
	if (isSeparateCoopCampaign())
		_separateCampaign.save(writer["separateCampaign"]);

	// coop
	// Only a coop save carries a saveID; a solo save must not (the load gate
	// throws on !_coop && saveID != 0). Same condition as the "coop" header
	// marker above, so the two can never disagree.
	if (_coop)
		writer.write("saveID", connectionTCP::saveID);
	writer.write("coop_gamemode", connectionTCP::_coopGamemode);
	writer.write("coop_save_owner_player_id", connectionTCP::coop_save_owner_player_id);
	writer.write("no_bases", connectionTCP::no_bases);

	writer.write("monthsPassed", _monthsPassed);
	writer.write("daysPassed", _daysPassed);
	writer.write("vehiclesLost", _vehiclesLost);
	writer.write("craftLostDogfight", _craftLostDogfight);
	writer.write("craftLostMission", _craftLostMission);
	writer.write("graphRegionToggles", _graphRegionToggles);
	writer.write("graphCountryToggles", _graphCountryToggles);
	writer.write("graphFinanceToggles", _graphFinanceToggles);
	writer.write("rng", RNG::getSeed());
	writer.write("funds", _funds);
	writer.write("maintenance", _maintenance);
	writer.write("userNotes", _userNotes);
	if (Options::oxceGeoscapeDebugLogMaxEntries > 0 && _geoscapeDebugLog.size() > 0)
	{
		auto geoDebugLog = writer["geoscapeDebugLog"];
		geoDebugLog.setAsSeq();
		size_t lastEntriesToWrite = std::min(_geoscapeDebugLog.size(), (size_t)Options::oxceGeoscapeDebugLogMaxEntries);
		for (size_t j = _geoscapeDebugLog.size() - lastEntriesToWrite; j < _geoscapeDebugLog.size(); ++j)
			geoDebugLog.write(_geoscapeDebugLog[j]);
	}

	writer.write("researchScores", _researchScores);
	writer.write("incomes", _incomes);
	writer.write("expenditures", _expenditures);
	writer.write("warned", _warned);
	writer.write("togglePersonalLight", _togglePersonalLight);
	writer.write("toggleNightVision", _toggleNightVision);
	writer.write("toggleBrightness", _toggleBrightness);
	writer.write("globeLon", _globeLon);
	writer.write("globeLat", _globeLat);
	writer.write("globeZoom", _globeZoom);
	writer.write("ids", _ids);

	saveVector(writer, _countries, "countries", mod->getScriptGlobal());
	saveVector(writer, _regions, "regions");

	bool error = false;
	bool found = false;

	for (auto& base : _bases)
	{
		// coop: a partner-base mirror is never
		// written (the "bases" filter below), so its name cannot make this world invalid. A mirror built while the partner was still naming
		// its base has the name "": it refused every save of this world and a visit then reloaded an older snapshot over the live world.
		if (base->_coopIcon)
		{
			continue;
		}

		// Every named-owner base is real in schema-3 Separate. _isForeignBase is only
		// the current seat's foreign-base UI flag and may still reflect the seat
		// used while the disk save was loaded, before hosting/joining starts.
		if (base->_isForeignBase == false
			|| (isSeparateCoopCampaign()
				&& !base->getOwnerPlayerName().empty()))
		{
			found = true;
		}

		// coop: the world a new Shared campaign streams to the second player while the host places and names its first
		// base (at START CAMPAIGN, or to a second player that joins later) holds that base unnamed. That write alone
		// lets the unnamed base through; every other write of this world still refuses it.
		if ((base->getName().empty() || (base->getLongitude() == 0 && base->getLatitude() == 0))
			&& !(CoopSharedStart::writingEarlyWorld() && CoopSharedStart::firstBaseUnnamed(this)))
		{
			error = true;
			break;
		}
	}

	if ((error == true || found == false) && connectionTCP::no_bases == false && connectionTCP::_coopCampaign == true)
	{
		connectionTCP::saveError = true;
		return;
	}

	// coop
	saveVectorIf(writer, _bases, "bases",
				 [](const Base* b)
				 { return !b->_coopIcon; });

	saveVector(writer, _waypoints, "waypoints");

	// coop
	saveVectorIf(writer, _missionSites, "missionSites",
				 [](const MissionSite* ms)
				 { return !ms->_coop; });

	// Alien bases must be saved before alien missions.
	// coop
	saveVectorIf(writer, _alienBases, "alienBases",
				 [](const AlienBase* ab)
				 { return !ab->_coop; });

	// Missions must be saved before UFOs, but after alien bases.
	// coop
	saveVectorIf(writer, _activeMissions, "alienMissions",
				 [](const AlienMission* am)
				 { return !am->_coop; });
	// UFOs must be after missions
	// coop
	const bool isNewGame = (getMonthsPassed() == -1);

	saveVectorIf(
		writer, _ufos, "ufos",
		[](const Ufo* u)
		{ return !u->_coop; },
		mod->getScriptGlobal(), isNewGame);

	saveVector(writer, _geoscapeEvents, "geoscapeEvents");
	if (!_discovered.empty())
	{
		auto discoveredWriter = writer["discovered"];
		discoveredWriter.setAsSeq();
		{
			auto discoveredCopy = _discovered;
			std::sort(discoveredCopy.begin(), discoveredCopy.end(), [&](const RuleResearch* a, const RuleResearch* b)
					  { return a->getName().compare(b->getName()) < 0; });
			for (const auto* research : discoveredCopy)
			{
				discoveredWriter.write(research->getName());
			}
		}
	}
	saveVector(writer, _researchDiary, "researchDiary");
	writer.write("poppedResearch", _poppedResearch,
				 [](YAML::YamlNodeWriter& w, const RuleResearch* r)
				 { w.write(r->getName()); });
	writer.write("generatedEvents", _generatedEvents);
	writer.write("ufopediaRuleStatus", _ufopediaRuleStatus);
	writer.write("manufactureRuleStatus", _manufactureRuleStatus);
	writer.write("researchRuleStatus", _researchRuleStatus);
	writer.write("monthlyPurchaseLimitLog", _monthlyPurchaseLimitLog);
	writer.write("hiddenPurchaseItems", _hiddenPurchaseItemsMap);
	writer.write("customRuleCraftDeployments", _customRuleCraftDeployments);
	_alienStrategy->save(writer["alienStrategy"]);

	saveVector(writer, _deadSoldiers, "deadSoldiers", mod->getScriptGlobal());
	for (int j = 0; j < Options::oxceMaxEquipmentLayoutTemplates; ++j)
	{
		if (!_globalEquipmentLayout[j].empty())
			saveVector(writer, _globalEquipmentLayout[j], writer.saveString("globalEquipmentLayout" + std::to_string(j)));
		if (!_globalEquipmentLayoutName[j].empty())
			writer.write(writer.saveString("globalEquipmentLayoutName" + std::to_string(j)), _globalEquipmentLayoutName[j]);
		if (!_globalEquipmentLayoutArmor[j].empty())
			writer.write(writer.saveString("globalEquipmentLayoutArmor" + std::to_string(j)), _globalEquipmentLayoutArmor[j]);
	}
	for (int j = 0; j < MAX_CRAFT_LOADOUT_TEMPLATES; ++j)
	{
		if (!_globalCraftLoadout[j]->getContents()->empty())
			_globalCraftLoadout[j]->save(writer[writer.saveString("globalCraftLoadout" + std::to_string(j))]);
		if (!_globalCraftLoadoutName[j].empty())
			writer.write(writer.saveString("globalCraftLoadoutName" + std::to_string(j)), _globalCraftLoadoutName[j]);
	}
	if (Options::soldierDiaries)
		saveVector(writer, _missionStatistics, "missionStatistics");

	if (!_autosales.empty())
	{
		auto autoSales = writer["autoSales"];
		autoSales.setAsSeq();
		{
			std::vector<const RuleItem*> autosalesVector(_autosales.begin(), _autosales.end());
			std::sort(autosalesVector.begin(), autosalesVector.end(), [&](const RuleItem* a, const RuleItem* b)
					  { return a->getType().compare(b->getType()) < 0; });
			for (const auto* sale : autosalesVector)
			{
				autoSales.write(sale->getType());
			}
		}
	}
	// snapshot of the user options (just for debugging purposes)
	auto optionsWriter = writer["options"];
	optionsWriter.setAsMap();
	for (const auto& optionInfo : Options::getOptionInfo())
		optionInfo.save(optionsWriter);

	if (coopSaveBattle)
		_battleGame->save(writer["battleGame"]);
	_scriptValues.save(writer.toBase(), mod->getScriptGlobal());

	// concatenate header + separator + body
	// per yaml standard, "bare documents" in a yaml "stream" can be separated by either a "document end" or "directives end" marker line
	YAML::YamlString headerString = headerWriter.emit();
	std::string directivesEndMarker = "---\n";
	YAML::YamlString bodyString = writer.emit();
	std::string finalString;
	finalString.reserve(headerString.yaml.size() + directivesEndMarker.size() + bodyString.yaml.size());
	finalString += headerString.yaml;
	finalString += directivesEndMarker;
	finalString += bodyString.yaml;

	// Save to memory
	{
		std::lock_guard<std::mutex> lock(connectionTCP::coopFilesMutex);
		if (connectionTCP::getServerOwner() == true)
		{
			connectionTCP::coopFilesHost[key] = std::move(finalString);
		}
		else
		{
			connectionTCP::coopFilesClient[key] = std::move(finalString);
		}
	}

}

// coop (PvP): build a minimal "no_bases" client stub blob for a gm2 alien
// client whose own world never reaches the host. Mirrors saveCoopToMemory's
// two-doc shape (so the save-list/loader classify it identically) and copies the
// campaign identity scalars faithfully, with three deliberate differences:
//   * no_bases is written literally true (never reads/flips the global flag),
//   * the base-validation guard is skipped,
//   * "bases" is exactly ONE unplaced/unnamed EMPTY base (never the host's
//     placed, named bases) and deadSoldiers is empty, so the client never
//     inherits the host's bases or roster, and
//   * NO battleGame is written - the stub is a pure geoscape world; a mid-battle
//     resume streams the real battle on top in phase two.
// A single base (never zero) is emitted on purpose: a 0-base world hits
// unguarded getBases()->front() derefs at runtime. Pure builder: it stores into
// no coop map and takes no lock, so calling it while coopFilesMutex is already
// held (the SavedGame::save embed loop) cannot deadlock.
std::string SavedGame::buildCoopStub(Mod* mod) const
{
	YAML::YamlRootNodeWriter headerWriter;
	headerWriter.setAsMap();
	// Saves the brief game info used in the saves list

	headerWriter.write("name", _name);
	headerWriter.write("version", OPENXCOM_VERSION_SHORT);
	headerWriter.write("engine", OPENXCOM_VERSION_ENGINE);
	std::string git_sha = OPENXCOM_VERSION_GIT;
	if (!git_sha.empty() && git_sha[0] == '.')
		git_sha.erase(0, 1);
	headerWriter.write("build", git_sha);
	headerWriter.write("saveSchema", saveSchemaStamp(*this));
	_time->save(headerWriter["time"]);
	// The stub is a pure GEOSCAPE world - never a battle. A mid-battle resume
	// loads this stub as its phase-one geoscape and streams the real battle on top
	// in phase two (SEND_FILE_CLIENT_SAVE), so the stub carries no battleGame (nor
	// its header markers). Emitting the battle here made the client's phase-one
	// load run SavedBattleGame::load, whose soldier BattleUnits null-deref an empty
	// roster - the exact crash this omission avoids.

	std::vector<std::string> modsList;
	for (const auto* modInfo : Options::getActiveMods())
		modsList.push_back(modInfo->getId() + " ver: " + modInfo->getVersion());
	headerWriter.write("mods", modsList);

	if (_ironman)
		headerWriter.write("ironman", _ironman);

	if (_coop)
	{
		headerWriter.write("coop", _coop);
		headerWriter.write("coopPlayers", _coopPlayers);
		headerWriter.write("coopCampaignType", static_cast<int>(_campaignType));
	}

	YAML::YamlRootNodeWriter writer(1000000); // 1MB starting buffer
	writer.setAsMap();
	writer.write("difficulty", _difficulty);
	writer.write("end", _end);
	if (isSeparateCoopCampaign())
		_separateCampaign.save(writer["separateCampaign"]);

	if (_coop)
		writer.write("saveID", connectionTCP::saveID);
	writer.write("coop_gamemode", connectionTCP::_coopGamemode);
	writer.write("coop_save_owner_player_id", connectionTCP::coop_save_owner_player_id);
	// Literal true - the client that loads this stub must run in no_bases
	// mode. We do NOT read/flip the process-global connectionTCP::no_bases.
	writer.write("no_bases", true);

	writer.write("monthsPassed", _monthsPassed);
	writer.write("daysPassed", _daysPassed);
	writer.write("vehiclesLost", _vehiclesLost);
	writer.write("craftLostDogfight", _craftLostDogfight);
	writer.write("craftLostMission", _craftLostMission);
	writer.write("graphRegionToggles", _graphRegionToggles);
	writer.write("graphCountryToggles", _graphCountryToggles);
	writer.write("graphFinanceToggles", _graphFinanceToggles);
	writer.write("rng", RNG::getSeed());
	writer.write("funds", _funds);
	writer.write("maintenance", _maintenance);
	writer.write("userNotes", _userNotes);
	if (Options::oxceGeoscapeDebugLogMaxEntries > 0 && _geoscapeDebugLog.size() > 0)
	{
		auto geoDebugLog = writer["geoscapeDebugLog"];
		geoDebugLog.setAsSeq();
		size_t lastEntriesToWrite = std::min(_geoscapeDebugLog.size(), (size_t)Options::oxceGeoscapeDebugLogMaxEntries);
		for (size_t j = _geoscapeDebugLog.size() - lastEntriesToWrite; j < _geoscapeDebugLog.size(); ++j)
			geoDebugLog.write(_geoscapeDebugLog[j]);
	}

	writer.write("researchScores", _researchScores);
	writer.write("incomes", _incomes);
	writer.write("expenditures", _expenditures);
	writer.write("warned", _warned);
	writer.write("togglePersonalLight", _togglePersonalLight);
	writer.write("toggleNightVision", _toggleNightVision);
	writer.write("toggleBrightness", _toggleBrightness);
	writer.write("globeLon", _globeLon);
	writer.write("globeLat", _globeLat);
	writer.write("globeZoom", _globeZoom);
	writer.write("ids", _ids);

	saveVector(writer, _countries, "countries", mod->getScriptGlobal());
	saveVector(writer, _regions, "regions");

	// Skip the base-validation guard entirely (a no_bases stub has no placed
	// base by design) and emit exactly ONE minimal unplaced/unnamed EMPTY base -
	// the native no_bases geoscape shape - instead of this host's real bases, so
	// the client never inherits the host's PLACED, NAMED bases (the duplicate-base
	// / base-identity leak this stub removes). The default Base ctor yields lon/lat 0
	// and an empty name, so it can never be mistaken for a placed base and carries
	// no soldiers, crafts or facilities. The empty roster is safe precisely because
	// the stub is battle-free (see the header note): a mid-battle resume never runs
	// SavedBattleGame::load against this world - the battle arrives fresh in phase
	// two on top of it.
	{
		Base stubBase(mod);
		auto seq = writer["bases"];
		seq.setAsSeq();
		stubBase.save(seq.write());
	}

	saveVector(writer, _waypoints, "waypoints");

	saveVectorIf(writer, _missionSites, "missionSites",
				 [](const MissionSite* ms)
				 { return !ms->_coop; });

	saveVectorIf(writer, _alienBases, "alienBases",
				 [](const AlienBase* ab)
				 { return !ab->_coop; });

	saveVectorIf(writer, _activeMissions, "alienMissions",
				 [](const AlienMission* am)
				 { return !am->_coop; });

	const bool isNewGame = (getMonthsPassed() == -1);

	saveVectorIf(
		writer, _ufos, "ufos",
		[](const Ufo* u)
		{ return !u->_coop; },
		mod->getScriptGlobal(), isNewGame);

	saveVector(writer, _geoscapeEvents, "geoscapeEvents");
	if (!_discovered.empty())
	{
		auto discoveredWriter = writer["discovered"];
		discoveredWriter.setAsSeq();
		{
			auto discoveredCopy = _discovered;
			std::sort(discoveredCopy.begin(), discoveredCopy.end(), [&](const RuleResearch* a, const RuleResearch* b)
					  { return a->getName().compare(b->getName()) < 0; });
			for (const auto* research : discoveredCopy)
			{
				discoveredWriter.write(research->getName());
			}
		}
	}
	saveVector(writer, _researchDiary, "researchDiary");
	writer.write("poppedResearch", _poppedResearch,
				 [](YAML::YamlNodeWriter& w, const RuleResearch* r)
				 { w.write(r->getName()); });
	writer.write("generatedEvents", _generatedEvents);
	writer.write("ufopediaRuleStatus", _ufopediaRuleStatus);
	writer.write("manufactureRuleStatus", _manufactureRuleStatus);
	writer.write("researchRuleStatus", _researchRuleStatus);
	writer.write("monthlyPurchaseLimitLog", _monthlyPurchaseLimitLog);
	writer.write("hiddenPurchaseItems", _hiddenPurchaseItemsMap);
	writer.write("customRuleCraftDeployments", _customRuleCraftDeployments);
	_alienStrategy->save(writer["alienStrategy"]);

	// Empty deadSoldiers - no host roster of any kind leaks into the stub.

	for (int j = 0; j < Options::oxceMaxEquipmentLayoutTemplates; ++j)
	{
		if (!_globalEquipmentLayout[j].empty())
			saveVector(writer, _globalEquipmentLayout[j], writer.saveString("globalEquipmentLayout" + std::to_string(j)));
		if (!_globalEquipmentLayoutName[j].empty())
			writer.write(writer.saveString("globalEquipmentLayoutName" + std::to_string(j)), _globalEquipmentLayoutName[j]);
		if (!_globalEquipmentLayoutArmor[j].empty())
			writer.write(writer.saveString("globalEquipmentLayoutArmor" + std::to_string(j)), _globalEquipmentLayoutArmor[j]);
	}
	for (int j = 0; j < MAX_CRAFT_LOADOUT_TEMPLATES; ++j)
	{
		if (!_globalCraftLoadout[j]->getContents()->empty())
			_globalCraftLoadout[j]->save(writer[writer.saveString("globalCraftLoadout" + std::to_string(j))]);
		if (!_globalCraftLoadoutName[j].empty())
			writer.write(writer.saveString("globalCraftLoadoutName" + std::to_string(j)), _globalCraftLoadoutName[j]);
	}
	if (Options::soldierDiaries)
		saveVector(writer, _missionStatistics, "missionStatistics");

	if (!_autosales.empty())
	{
		auto autoSales = writer["autoSales"];
		autoSales.setAsSeq();
		{
			std::vector<const RuleItem*> autosalesVector(_autosales.begin(), _autosales.end());
			std::sort(autosalesVector.begin(), autosalesVector.end(), [&](const RuleItem* a, const RuleItem* b)
					  { return a->getType().compare(b->getType()) < 0; });
			for (const auto* sale : autosalesVector)
			{
				autoSales.write(sale->getType());
			}
		}
	}
	// snapshot of the user options (just for debugging purposes)
	auto optionsWriter = writer["options"];
	optionsWriter.setAsMap();
	for (const auto& optionInfo : Options::getOptionInfo())
		optionInfo.save(optionsWriter);

	// No battleGame - the stub is geoscape-only (see the header note above).
	_scriptValues.save(writer.toBase(), mod->getScriptGlobal());

	// concatenate header + separator + body (identical framing to saveCoopToMemory)
	YAML::YamlString headerString = headerWriter.emit();
	std::string directivesEndMarker = "---\n";
	YAML::YamlString bodyString = writer.emit();
	std::string finalString;
	finalString.reserve(headerString.yaml.size() + directivesEndMarker.size() + bodyString.yaml.size());
	finalString += headerString.yaml;
	finalString += directivesEndMarker;
	finalString += bodyString.yaml;
	return finalString;
}

/**
 * Saves a saved game's contents to a YAML file.
 * @param filename YAML filename.
 */
void SavedGame::save(const std::string &filename, Mod *mod) const
{

	YAML::YamlRootNodeWriter headerWriter;
	headerWriter.setAsMap();
	// Saves the brief game info used in the saves list

	headerWriter.write("name", _name);
	headerWriter.write("version", OPENXCOM_VERSION_SHORT);
	headerWriter.write("engine", OPENXCOM_VERSION_ENGINE);
	std::string git_sha = OPENXCOM_VERSION_GIT;
	if (!git_sha.empty() && git_sha[0] == '.')
		git_sha.erase(0, 1);
	headerWriter.write("build", git_sha);
	// Schema stamp: every save (the host .sav AND every embedded client blob, which
	// are full 2-doc saves) carries its game mode's save schema so the load gate
	// can classify old saves. Unstamped schema-2 saves gain this on their next save.
	// See src/Savegame/Upgrade/.
	headerWriter.write("saveSchema", saveSchemaStamp(*this));
	_time->save(headerWriter["time"]);
	if (_battleGame != 0)
	{
		headerWriter.write("mission", _battleGame->getMissionType());
		headerWriter.write("target", _battleGame->getMissionTarget());
		headerWriter.write("craftOrBase", _battleGame->getMissionCraftOrBase()).setAsQuotedAndEscaped();
		headerWriter.write("turn", _battleGame->getTurn());
	}

	// only save mods that work with the current master
	std::vector<std::string> modsList;
	for (const auto* modInfo : Options::getActiveMods())
		modsList.push_back(modInfo->getId() + " ver: " + modInfo->getVersion());
	headerWriter.write("mods", modsList);

	if (_ironman)
		headerWriter.write("ironman", _ironman);

	// coop campaign markers live in the header so the save list and load
	// routing can read them without parsing the body
	if (_coop)
	{
		headerWriter.write("coop", _coop);
		headerWriter.write("coopPlayers", _coopPlayers);
		// Economy model beside coop (int); mirror of the load read.
		headerWriter.write("coopCampaignType", static_cast<int>(_campaignType));
	}

	// coop: the gm3 alien host's save while it borrows the X-COM player's world
	// for a battle (connectionTCP::coopPvpSaveWorld writes this world, the host's own, as the body): the borrow's record for the RESUME,
	// and the battle's save-list keys and version stamp as every mid-battle co-op save carries them (the battle itself rides in the X-COM
	// player's embedded world, coopClientSaves).
	if (_coop && connectionTCP::coopPvpSaveMarker.isObject())
	{
		const Json::Value& m = connectionTCP::coopPvpSaveMarker;
		auto borrowedWriter = headerWriter["coopPvpBorrowed"];
		borrowedWriter.setAsMap();
		borrowedWriter.write("kind", m.get("kind", "").asString());
		borrowedWriter.write("craftType", m.get("craftType", "").asString());
		borrowedWriter.write("craftId", m.get("craftId", -1).asInt());
		borrowedWriter.write("targetKind", m.get("targetKind", "").asString());
		borrowedWriter.write("targetCoopId", m.get("targetCoopId", 0).asInt());
		borrowedWriter.write("targetMirror", m.get("targetMirror", false).asBool());
		headerWriter.write("mission", m.get("mission", "").asString());
		headerWriter.write("target", m.get("target", "").asString());
		headerWriter.write("craftOrBase", m.get("craftOrBase", "").asString()).setAsQuotedAndEscaped();
		headerWriter.write("turn", m.get("turn", 0).asInt());
		headerWriter.write("coopBattleProtocol", 1);
		headerWriter.write("coopBattleId", m.get("battleId", 0).asInt());
	}

	// A mid-battle coop save is
	// resumed by a DIFFERENT process (a full host restart) that must reject
	// an incompatible wire protocol before it ever tries to rebuild the
	// battle authority/seat store from this file's body - so the stamp
	// lives in the HEADER, read by SavedGame::load() BEFORE the body is
	// touched, the same "classify before you build more of the SavedGame"
	// discipline the schema gate above uses. `coopBattleProtocol` is the
	// wire `protocolVersion` (the integer 1, connectionTCP.cpp's
	// offerBattle()/offerRejoinBattle()) - NOT the save schema
	// (SAVE_SCHEMA_CURRENT), which gates the whole save format and is
	// unrelated. `coopBattleId` is purely informational (a resume mints a
	// fresh one) and is never read back. GATED on a LIVE battle only, so a
	// geoscape coop save and a solo save stay byte-identical - the key is
	// simply ABSENT there.
	if (_coop && _battleGame != 0)
	{
		headerWriter.write("coopBattleProtocol", 1);
		headerWriter.write("coopBattleId", (int)coopBattleAuthority().battleId.load());
	}

	// Saves the full game data to the save
	YAML::YamlRootNodeWriter writer(1000000); //1MB starting buffer
	writer.setAsMap();
	writer.write("difficulty", _difficulty);
	writer.write("end", _end);
	if (isSeparateCoopCampaign())
		_separateCampaign.save(writer["separateCampaign"]);

	// coop
	// Only a coop save carries a saveID; a solo save must not (the load gate
	// throws on !_coop && saveID != 0). Same condition as the "coop" header
	// marker above, so the two can never disagree.
	if (_coop)
		writer.write("saveID", connectionTCP::saveID);
	writer.write("coop_gamemode", connectionTCP::_coopGamemode);
	writer.write("coop_save_owner_player_id", connectionTCP::coop_save_owner_player_id);
	writer.write("no_bases", connectionTCP::no_bases);
	// PvP still owns distinct player worlds. Campaign modes do not embed client
	// worlds: their single host save already contains every base and roster.
	bool isSidecarWrite = filename.size() >= 5 && filename.compare(filename.size() - 5, 5, ".data") == 0;
	if (_coop && connectionTCP::saveID != 0 && !isSidecarWrite
		&& (connectionTCP::_coopGamemode == 2 || connectionTCP::_coopGamemode == 3))
	{
		// Blob identity comes from the locked roster (host at [0], clients after),
		// NOT from reverse-parsing map keys: each client's world lives under
		// pvpHostWorldKey(name) at the current saveID (the store keeps one entry per
		// client and the saveID is stable within a session). This
		// removes the fragile filename find/substr + lexicographic-id selection
		// that could pick the wrong blob. Keyed by exact name, so player
		// "Bob" can never collide with "Super_Bob".
		std::lock_guard<std::mutex> lock(connectionTCP::coopFilesMutex);
		std::vector<std::pair<std::string, const std::string*>> toEmbed; // (key, blob)
		// PvP: stubs generated below must OUTLIVE toEmbed (which stores const
		// std::string*). A deque never reallocates its elements, so every &back()
		// stays valid; a std::vector could move them and dangle. Grows at most
		// once per gm2 client.
		std::deque<std::string> stubStore;
		for (size_t i = 1; i < _coopPlayers.size(); ++i)
		{
			// blob matched by exact roster name (any saveID); the embedded key is
			// normalized to the CURRENT saveID so the reconnect flow finds it
			// after this save is loaded.
			const std::string* blob = connectionTCP::findPvpClientWorld(_coopPlayers[i]);
			if (blob && !blob->empty())
				toEmbed.emplace_back(connectionTCP::pvpHostWorldKey(_coopPlayers[i]), blob);
			else if (connectionTCP::_coopGamemode == 2)
			{
				// PvP: the gm2 alien client has no host-side world blob (its own
				// coopFilesClient world never reaches the host). Embed a minimal
				// no_bases stub so a later rejoin restores its native shape without
				// leaking host bases/roster. buildCoopStub touches no coop map, so
				// calling it here under coopFilesMutex cannot deadlock.
				stubStore.push_back(buildCoopStub(mod));
				toEmbed.emplace_back(connectionTCP::pvpHostWorldKey(_coopPlayers[i]), &stubStore.back());
			}
		}
		if (!toEmbed.empty())
		{
			auto seq = writer["coopClientSaves"];
			seq.setAsSeq();
			for (const auto& kb : toEmbed)
			{
				auto e = seq.write();
				e.setAsMap();
				e.write("key", kb.first);
				e.writeBase64("blob", const_cast<char*>(kb.second->data()), kb.second->size());
			}
		}
	}

	writer.write("monthsPassed", _monthsPassed);
	writer.write("daysPassed", _daysPassed);
	writer.write("vehiclesLost", _vehiclesLost);
	writer.write("craftLostDogfight", _craftLostDogfight);
	writer.write("craftLostMission", _craftLostMission);
	writer.write("graphRegionToggles", _graphRegionToggles);
	writer.write("graphCountryToggles", _graphCountryToggles);
	writer.write("graphFinanceToggles", _graphFinanceToggles);
	writer.write("rng", RNG::getSeed());
	writer.write("funds", _funds);
	writer.write("maintenance", _maintenance);
	writer.write("userNotes", _userNotes);
	if (Options::oxceGeoscapeDebugLogMaxEntries > 0 && _geoscapeDebugLog.size() > 0)
	{
		auto geoDebugLog = writer["geoscapeDebugLog"];
		geoDebugLog.setAsSeq();
		size_t lastEntriesToWrite = std::min(_geoscapeDebugLog.size(), (size_t)Options::oxceGeoscapeDebugLogMaxEntries);
		for (size_t j = _geoscapeDebugLog.size() - lastEntriesToWrite; j < _geoscapeDebugLog.size(); ++j)
			geoDebugLog.write(_geoscapeDebugLog[j]);
	}

	writer.write("researchScores", _researchScores);
	writer.write("incomes", _incomes);
	writer.write("expenditures", _expenditures);
	writer.write("warned", _warned);
	writer.write("togglePersonalLight", _togglePersonalLight);
	writer.write("toggleNightVision", _toggleNightVision);
	writer.write("toggleBrightness", _toggleBrightness);
	writer.write("globeLon", _globeLon);
	writer.write("globeLat", _globeLat);
	writer.write("globeZoom", _globeZoom);
	writer.write("ids", _ids);

	saveVector(writer, _countries, "countries", mod->getScriptGlobal());
	saveVector(writer, _regions, "regions");

	// coop
	saveVectorIf(writer, _bases, "bases",
				 [](const Base* b)
				 { return !b->_coopIcon; });
	
	saveVector(writer, _waypoints, "waypoints");

	// coop
	saveVectorIf(writer, _missionSites, "missionSites",
				[](const MissionSite* ms)
				{ return !ms->_coop; });

	// Alien bases must be saved before alien missions.
	// coop
	saveVectorIf(writer, _alienBases, "alienBases",
				 [](const AlienBase* ab)
				 { return !ab->_coop; });

	// Missions must be saved before UFOs, but after alien bases.
	// coop
	saveVectorIf(writer, _activeMissions, "alienMissions",
				 [](const AlienMission* am)
				 { return !am->_coop; });
	// UFOs must be after missions
	// coop
	const bool isNewGame = (getMonthsPassed() == -1);

	saveVectorIf(
		writer, _ufos, "ufos",
		[](const Ufo* u)
		{ return !u->_coop; },
		mod->getScriptGlobal(), isNewGame);

	saveVector(writer, _geoscapeEvents, "geoscapeEvents");
	if (!_discovered.empty())
	{
		auto discoveredWriter = writer["discovered"];
		discoveredWriter.setAsSeq();
		{
			auto discoveredCopy = _discovered;
			std::sort(discoveredCopy.begin(), discoveredCopy.end(), [&](const RuleResearch* a, const RuleResearch* b)
					  { return a->getName().compare(b->getName()) < 0; });
			for (const auto* research : discoveredCopy)
			{
				discoveredWriter.write(research->getName());
			}
		}
	}
	saveVector(writer, _researchDiary, "researchDiary");
	writer.write("poppedResearch", _poppedResearch,
		[](YAML::YamlNodeWriter& w, const RuleResearch* r)
		{ w.write(r->getName()); });
	writer.write("generatedEvents", _generatedEvents);
	writer.write("ufopediaRuleStatus", _ufopediaRuleStatus);
	writer.write("manufactureRuleStatus", _manufactureRuleStatus);
	writer.write("researchRuleStatus", _researchRuleStatus);
	writer.write("monthlyPurchaseLimitLog", _monthlyPurchaseLimitLog);
	writer.write("hiddenPurchaseItems", _hiddenPurchaseItemsMap);
	writer.write("customRuleCraftDeployments", _customRuleCraftDeployments);
	_alienStrategy->save(writer["alienStrategy"]);

	saveVector(writer, _deadSoldiers, "deadSoldiers", mod->getScriptGlobal());
	for (int j = 0; j < Options::oxceMaxEquipmentLayoutTemplates; ++j)
	{
		if (!_globalEquipmentLayout[j].empty())
			saveVector(writer, _globalEquipmentLayout[j], writer.saveString("globalEquipmentLayout" + std::to_string(j)));
		if (!_globalEquipmentLayoutName[j].empty())
			writer.write(writer.saveString("globalEquipmentLayoutName" + std::to_string(j)), _globalEquipmentLayoutName[j]);
		if (!_globalEquipmentLayoutArmor[j].empty())
			writer.write(writer.saveString("globalEquipmentLayoutArmor" + std::to_string(j)), _globalEquipmentLayoutArmor[j]);
	}
	for (int j = 0; j < MAX_CRAFT_LOADOUT_TEMPLATES; ++j)
	{
		if (!_globalCraftLoadout[j]->getContents()->empty())
			_globalCraftLoadout[j]->save(writer[writer.saveString("globalCraftLoadout" + std::to_string(j))]);
		if (!_globalCraftLoadoutName[j].empty())
			writer.write(writer.saveString("globalCraftLoadoutName" + std::to_string(j)), _globalCraftLoadoutName[j]);
	}
	if (Options::soldierDiaries)
		saveVector(writer, _missionStatistics, "missionStatistics");

	if (!_autosales.empty())
	{
		auto autoSales = writer["autoSales"];
		autoSales.setAsSeq();
		{
			std::vector<const RuleItem*> autosalesVector(_autosales.begin(), _autosales.end());
			std::sort(autosalesVector.begin(), autosalesVector.end(), [&](const RuleItem* a, const RuleItem* b)
				{ return a->getType().compare(b->getType()) < 0; });
			for (const auto* sale : autosalesVector)
			{
				autoSales.write(sale->getType());
			}
		}
	}
	// snapshot of the user options (just for debugging purposes)
	auto optionsWriter = writer["options"];
	optionsWriter.setAsMap();
	for (const auto& optionInfo : Options::getOptionInfo())
		optionInfo.save(optionsWriter);

	if (_battleGame)
		_battleGame->save(writer["battleGame"]);
	_scriptValues.save(writer.toBase(), mod->getScriptGlobal());

	// concatenate header + separator + body
	// per yaml standard, "bare documents" in a yaml "stream" can be separated by either a "document end" or "directives end" marker line
	YAML::YamlString headerString = headerWriter.emit();
	std::string directivesEndMarker = "---\n";
	YAML::YamlString bodyString = writer.emit();
	std::string finalString;
	finalString.reserve(headerString.yaml.size() + directivesEndMarker.size() + bodyString.yaml.size());
	finalString += headerString.yaml;
	finalString	+= directivesEndMarker;
	finalString += bodyString.yaml;

	std::string filepath = Options::getMasterUserFolder() + filename;
	if (!CrossPlatform::writeFile(filepath, finalString))
	{
		throw Exception("Failed to save " + filepath);
	}

}

/**
 * Returns the game's name shown in Save screens.
 * @return Save name.
 */
std::string SavedGame::getName() const
{
	return _name;
}

/**
 * Changes the game's name shown in Save screens.
 * @param name New name.
 */
void SavedGame::setName(const std::string &name)
{
	_name = name;
}

/**
 * Returns the game's difficulty level.
 * @return Difficulty level.
 */
GameDifficulty SavedGame::getDifficulty() const
{
	return _difficulty;
}

/**
 * Changes the game's difficulty to a new level.
 * @param difficulty New difficulty.
 */
void SavedGame::setDifficulty(GameDifficulty difficulty)
{
	_difficulty = difficulty;
}

/**
 * Returns the game's difficulty coefficient based
 * on the current level.
 * @return Difficulty coefficient.
 */
int SavedGame::getDifficultyCoefficient() const
{
	return Mod::DIFFICULTY_COEFFICIENT[std::min((int)_difficulty, 4)];
}

/**
 * Returns the game's sell price coefficient based
 * on the current difficulty level.
 * @return Sell price coefficient.
 */
int SavedGame::getSellPriceCoefficient() const
{
	return Mod::SELL_PRICE_COEFFICIENT[std::min((int)_difficulty, 4)];
}

/**
 * Returns the game's buy price coefficient based
 * on the current difficulty level.
 * @return Buy price coefficient.
 */
int SavedGame::getBuyPriceCoefficient() const
{
	return Mod::BUY_PRICE_COEFFICIENT[std::min((int)_difficulty, 4)];
}

/**
 * Returns the game's current ending.
 * @return Ending state.
 */
GameEnding SavedGame::getEnding() const
{
	return _end;
}

/**
 * Changes the game's current ending.
 * @param end New ending.
 */
void SavedGame::setEnding(GameEnding end)
{
	_end = end;
}

/**
 * Returns if the game is set to ironman mode.
 * Ironman games cannot be manually saved.
 * @return Tony Stark
 */
bool SavedGame::isIronman() const
{
	return _ironman;
}

/**
 * Changes if the game is set to ironman mode.
 * Ironman games cannot be manually saved.
 * @param ironman Tony Stark
 */
void SavedGame::setIronman(bool ironman)
{
	_ironman = ironman;
}

/**
 * Returns the player's current funds.
 * @return Current funds.
 */
int64_t SavedGame::getFunds() const
{

	// coop
	if (connectionTCP::no_bases == true)
	{
		return 1000;
	}

	if (isSeparateCoopCampaign())
	{
		const std::string playerName = getSeparateFundsContextPlayer();
		const std::vector<int64_t>* playerFunds = _separateCampaign.getPlayerFunds(playerName);
		if (playerFunds && !playerFunds->empty()) return playerFunds->back();
	}
	return _funds.back();
}

bool SavedGame::isSeparateCoopCampaign() const
{
	// PvP (game mode 2/3) is stored with the Separate type but keeps the
	// two-world rules: one wallet, global research, no named-owner profiles.
	return _coop && _campaignType == CoopCampaignType::Separate
		&& connectionTCP::_coopGamemode != 2 && connectionTCP::_coopGamemode != 3;
}

std::string SavedGame::getSeparateFundsContextPlayer() const
{
	if (!_separateFundsContext.empty()) return _separateFundsContext;
	std::string playerName = connectionTCP::seatName(connectionTCP::localSeat());
	if (!playerName.empty()) return playerName;
	int seat = connectionTCP::coop_save_owner_player_id;
	if (seat >= 0 && seat < static_cast<int>(_coopPlayers.size()))
		return _coopPlayers[seat];
	return _coopPlayers.empty() ? std::string() : _coopPlayers.front();
}

bool SavedGame::usesSeparatePrivateResearch() const
{
	// The single place that decides whether research is private. PvP (coop
	// game modes 2 and 3) keeps its two worlds and the global list.
	if (!_coop || _campaignType != CoopCampaignType::Separate)
		return false;
	if (connectionTCP::getCoopGamemode() == 2 || connectionTCP::getCoopGamemode() == 3)
		return false;
	return !_separateCampaign.isResearchSharingEnabled();
}

std::string SavedGame::getSeparateResearchContextPlayer() const
{
	if (!_separateResearchContext.empty()) return _separateResearchContext;
	return getSeparateFundsContextPlayer();
}

bool SavedGame::isResearchedByAnyPlayer(const std::string &research) const
{
	if (!usesSeparatePrivateResearch())
		return isResearchedByName(research, false);
	for (const auto& player : _separateCampaign.getPlayers())
		if (_separateCampaign.hasCompletedResearch(player.first, research))
			return true;
	return false;
}

bool SavedGame::isResearchedByAnyPlayer(const RuleResearch *research) const
{
	return research && isResearchedByAnyPlayer(research->getName());
}

std::vector<const RuleResearch*> SavedGame::getResearchedTopics(const Mod *mod) const
{
	if (!usesSeparatePrivateResearch() || !mod)
		return _discovered;
	std::vector<const RuleResearch*> topics;
	if (const auto* player = _separateCampaign.getPlayer(getSeparateResearchContextPlayer()))
		for (const auto& name : player->completedResearch)
			if (const RuleResearch* rule = mod->getResearch(name, false))
				topics.push_back(rule);
	return topics;
}

int64_t SavedGame::getSeparatePlayerFunds(const std::string& playerName) const
{
	const std::vector<int64_t>* funds = _separateCampaign.getPlayerFunds(playerName);
	return funds && !funds->empty() ? funds->back() : (_funds.empty() ? 0 : _funds.back());
}

int64_t SavedGame::getSeparatePlayerCosts() const
{
	if (!isSeparateCoopCampaign()) return 0;
	return getSeparatePlayerCosts(getSeparateFundsContextPlayer());
}

int64_t SavedGame::getSeparatePlayerCosts(const std::string& playerName) const
{
	auto it = _separatePlayerCosts.find(playerName);
	return it == _separatePlayerCosts.end() ? 0 : it->second;
}

void SavedGame::setSeparatePlayerCosts(const std::string& playerName, int64_t costs)
{
	if (!playerName.empty()) _separatePlayerCosts[playerName] = costs;
}

/**
 * Returns the player's funds for the last 12 months.
 * @return funds.
 */
std::vector<int64_t> &SavedGame::getFundsList()
{
	if (isSeparateCoopCampaign())
	{
		std::vector<int64_t>* playerFunds = _separateCampaign.getPlayerFunds(
			getSeparateFundsContextPlayer());
		if (playerFunds && !playerFunds->empty()) return *playerFunds;
	}
	return _funds;
}

/**
 * Changes the player's funds to a new value.
 * @param funds New funds.
 */
void SavedGame::setFunds(int64_t funds)
{
	std::vector<int64_t>* target = &_funds;
	if (isSeparateCoopCampaign())
	{
		std::vector<int64_t>* playerFunds = _separateCampaign.getPlayerFunds(
			getSeparateFundsContextPlayer());
		if (playerFunds && !playerFunds->empty()) target = playerFunds;
	}
	if (target->back() > funds)
	{
		_expenditures.back() += target->back() - funds;
	}
	else
	{
		_incomes.back() += funds - target->back();
	}
	target->back() = funds;
}

/**
 * Changes the player's funds WITHOUT booking the delta into the income/
 * expenditure graph series.
 * setFunds() infers income-vs-expenditure from the net delta, which is correct
 * for a single local transaction but WRONG for a SHARED replica adopting the
 * host's authoritative funds once per shared_apply: the host reached that value
 * through many gross income AND expenditure events, so net-inference on the
 * replica drifts the Graphs->Finance series. The SHARED apply layer calls
 * this and then copies the host's authoritative _incomes/_expenditures tails
 * verbatim, keeping the replica's series exactly the host's. A SEPARATE apply
 * uses the same raw adoption while a temporary player context routes the value
 * into the command initiator's private wallet.
 * @param funds New funds.
 */
void SavedGame::setFundsRaw(int64_t funds)
{
	if (isSeparateCoopCampaign())
	{
		std::vector<int64_t>* playerFunds = _separateCampaign.getPlayerFunds(
			getSeparateFundsContextPlayer());
		if (playerFunds && !playerFunds->empty())
		{
			playerFunds->back() = funds;
			return;
		}
	}
	_funds.back() = funds;
}

/**
 * Returns the current longitude of the Geoscape globe.
 * @return Longitude.
 */
double SavedGame::getGlobeLongitude() const
{
	return _globeLon;
}

/**
 * Changes the current longitude of the Geoscape globe.
 * @param lon Longitude.
 */
void SavedGame::setGlobeLongitude(double lon)
{
	_globeLon = lon;
}

/**
 * Returns the current latitude of the Geoscape globe.
 * @return Latitude.
 */
double SavedGame::getGlobeLatitude() const
{
	return _globeLat;
}

/**
 * Changes the current latitude of the Geoscape globe.
 * @param lat Latitude.
 */
void SavedGame::setGlobeLatitude(double lat)
{
	_globeLat = lat;
}

/**
 * Returns the current zoom level of the Geoscape globe.
 * @return Zoom level.
 */
int SavedGame::getGlobeZoom() const
{
	return _globeZoom;
}

/**
 * Changes the current zoom level of the Geoscape globe.
 * @param zoom Zoom level.
 */
void SavedGame::setGlobeZoom(int zoom)
{
	_globeZoom = zoom;
}

/**
 * Gives the player his monthly funds, taking in account
 * all maintenance and profit costs.
 */
void SavedGame::monthlyFunding()
{
	int64_t countryFunding = getCountryFunding();
	if (isSeparateCoopCampaign() && !_coopPlayers.empty())
	{
		_separateCampaign.ensurePlayerFunds(_coopPlayers, _funds);
		int totalMaintenance = 0;
		int64_t totalBalanceDelta = 0;
		int64_t totalPlayerCosts = 0;
		for (const std::string& playerName : _coopPlayers)
		{
			int playerMaintenance = 0;
			for (Base* base : _bases)
				// An ownerless (legacy) base came from the host world: bill it once,
				// to the host, never to every player.
				if (base && (base->getOwnerPlayerName().empty()
					? playerName == _coopPlayers.front()
					: base->isOwnedByPlayer(playerName)))
					playerMaintenance += base->getMonthlyMaintenace();
			totalMaintenance += playerMaintenance;

			SeparateEcon::CampaignData::PlayerState* player = _separateCampaign.getPlayer(playerName);
			if (!player || player->funds.empty()) continue;
			const int64_t normalNet = countryFunding - playerMaintenance;
			const int64_t balanceDelta = normalNet / static_cast<int64_t>(_coopPlayers.size());
			const int64_t playerCosts = normalNet - balanceDelta;
			_separatePlayerCosts[playerName] = playerCosts;
			totalBalanceDelta += balanceDelta;
			totalPlayerCosts += playerCosts;
			std::vector<int64_t>* playerFunds = &player->funds;
			playerFunds->back() += balanceDelta;
			playerFunds->push_back(playerFunds->back());
			if (playerFunds->size() > 12) playerFunds->erase(playerFunds->begin());
		}

		// Keep the legacy/global finance series as the sum of the independently
		// settled player economies. Player-facing balances come from PlayerState.
		const int64_t pooledIncome = countryFunding * static_cast<int64_t>(_coopPlayers.size());
		_funds.back() += totalBalanceDelta;
		_funds.push_back(_funds.back());
		_maintenance.back() = totalMaintenance;
		_maintenance.push_back(0);
		_incomes.push_back(pooledIncome);
		_expenditures.push_back(totalMaintenance + totalPlayerCosts);
		_researchScores.push_back(0);
		_separateCampaign.newFactionScoreMonth(
			_coopPlayers, std::min<size_t>(_researchScores.size(), 12));

		if (_incomes.size() > 12) _incomes.erase(_incomes.begin());
		if (_expenditures.size() > 12) _expenditures.erase(_expenditures.begin());
		if (_researchScores.size() > 12) _researchScores.erase(_researchScores.begin());
		if (_funds.size() > 12) _funds.erase(_funds.begin());
		if (_maintenance.size() > 12) _maintenance.erase(_maintenance.begin());
		return;
	}
	int baseMaintenance = getBaseMaintenance();
	_funds.back() += (countryFunding - baseMaintenance);
	_funds.push_back(_funds.back());
	_maintenance.back() = baseMaintenance;
	_maintenance.push_back(0);
	_incomes.push_back(countryFunding);
	_expenditures.push_back(baseMaintenance);
	_researchScores.push_back(0);

	if (_incomes.size() > 12)
		_incomes.erase(_incomes.begin());
	if (_expenditures.size() > 12)
		_expenditures.erase(_expenditures.begin());
	if (_researchScores.size() > 12)
		_researchScores.erase(_researchScores.begin());
	if (_funds.size() > 12)
		_funds.erase(_funds.begin());
	if (_maintenance.size() > 12)
		_maintenance.erase(_maintenance.begin());
}

/**
 * Returns the current time of the game.
 * @return Pointer to the game time.
 */
GameTime *SavedGame::getTime() const
{
	return _time;
}

/**
 * Changes the current time of the game.
 * @param time Game time.
 */
void SavedGame::setTime(const GameTime& time)
{
	_time = new GameTime(time);
}

/**
 * Returns the latest ID for the specified object
 * and increases it.
 * @param name Object name.
 * @return Latest ID number.
 */
int SavedGame::getId(const std::string &name)
{
	auto i = _ids.find(name);
	if (i != _ids.end())
	{
		return i->second++;
	}
	else
	{
		_ids[name] = 1;
		return _ids[name]++;
	}
}

/**
 * Returns the last used ID for the specified object.
 * @param name Object name.
 * @return Last used ID number.
 */
int SavedGame::getLastId(const std::string& name)
{
	auto i = _ids.find(name);
	if (i != _ids.end())
	{
		return std::max(1, i->second - 1);
	}
	else
	{
		return 0;
	}
}

/**
 * Increase a custom counter.
 * @param name Counter name.
 */
void SavedGame::increaseCustomCounter(const std::string& name)
{
	if (!name.empty())
	{
		auto i = _ids.find(name);
		if (i != _ids.end())
		{
			i->second++;
		}
		else
		{
			_ids[name] = 2; // not a typo
		}
	}
}

/**
 * Decrease a custom counter.
 * @param name Counter name.
 */
void SavedGame::decreaseCustomCounter(const std::string& name)
{
	if (!name.empty())
	{
		auto i = _ids.find(name);
		if (i != _ids.end())
		{
			// don't go below "zero" (which is saved as one)
			if (i->second > 1)
			{
				i->second--;
			}
		}
		else
		{
			_ids[name] = 1; // not a typo
		}
	}
}

/**
* Resets the list of unique object IDs.
* @param ids New ID list.
*/
const std::map<std::string, int> &SavedGame::getAllIds() const
{
	return _ids;
}

/**
 * Resets the list of unique object IDs.
 * @param ids New ID list.
 */
void SavedGame::setAllIds(const std::map<std::string, int> &ids)
{
	_ids = ids;
}

/**
 * Returns the list of countries in the game world.
 * @return Pointer to country list.
 */
std::vector<Country*> *SavedGame::getCountries()
{
	return &_countries;
}

/**
 * Adds up the monthly funding of all the countries.
 * @return Total funding.
 */
int SavedGame::getCountryFunding() const
{
	int total = 0;
	for (auto* country : _countries)
	{
		total += country->getFunding().back();
	}
	return total;
}

/**
 * Returns the list of world regions.
 * @return Pointer to region list.
 */
std::vector<Region*> *SavedGame::getRegions()
{
	return &_regions;
}

/**
 * Returns the list of player bases.
 * @return Pointer to base list.
 */
std::vector<Base*> *SavedGame::getBases()
{
	return &_bases;
}

/**
 * Returns the last selected player base.
 * @return Pointer to base.
 */
Base *SavedGame::getSelectedBase()
{
	// in case a base was destroyed or something...
	if (_selectedBase < _bases.size())
	{
		return _bases.at(_selectedBase);
	}
	else
	{
		return _bases.front();
	}
}

/**
 * Sets the last selected player base.
 * @param base number of the base.
 */
void SavedGame::setSelectedBase(size_t base)
{
	_selectedBase = base;
}

/**
 * Returns an immutable list of player bases.
 * @return Pointer to base list.
 */
const std::vector<Base*> *SavedGame::getBases() const
{
	return &_bases;
}

/**
 * coop: the base
 * the game treats as the player's HQ, vanilla's first base. A SEPARATE or PvP world lists the partner's base copies (_isForeignBase and
 * _coopIcon true, never saved) after the bases it loaded, so after a player loses its first base the first base can be a copy; an
 * event's rewards, its stores check and the research cascades then went there and were lost. Returns the first own base (both flags
 * false); else the first base, as before (a partner's view world, where every base is _isForeignBase); nullptr with no base. SHARED, single
 * player and skirmish worlds hold no copy, so this is their first base, as before.
 * @return Pointer to the HQ base, or nullptr.
 */
Base *SavedGame::getCoopHqBase()
{
	for (Base* coopHqCandidate : _bases)
	{
		if (coopHqCandidate->_isForeignBase == false && coopHqCandidate->_coopIcon == false)
		{
			return coopHqCandidate;
		}
	}
	return _bases.empty() ? nullptr : _bases.front();
}

/**
 * Adds up the monthly maintenance of all the bases.
 * @return Total maintenance.
 */
int SavedGame::getBaseMaintenance() const
{
	int total = 0;
	for (const auto* xbase : _bases)
	{
		// Old ownerless mirror/PvP bases are display copies and must not be billed.
		// A unified Separate base has a persistent owner name and is part of the
		// host's one real economy even when it is foreign in this seat's UI.
		if (connectionTCP::getCoopStatic() == true
			&& connectionTCP::isSharedCampaignStatic() == false
			&& xbase->_isForeignBase == true
			&& xbase->getOwnerPlayerName().empty())
		{
			continue;
		}
		total += xbase->getMonthlyMaintenace();
	}
	return total;
}

/**
 * Returns the list of alien UFOs.
 * @return Pointer to UFO list.
 */
std::vector<Ufo*> *SavedGame::getUfos()
{
	return &_ufos;
}

/**
 * Returns the list of alien UFOs.
 * @return Pointer to UFO list.
 */
const std::vector<Ufo*> *SavedGame::getUfos() const
{
	return &_ufos;
}

/**
 * Returns the list of craft waypoints.
 * @return Pointer to waypoint list.
 */
std::vector<Waypoint*> *SavedGame::getWaypoints()
{
	return &_waypoints;
}

/**
 * Returns the list of mission sites.
 * @return Pointer to mission site list.
 */
std::vector<MissionSite*> *SavedGame::getMissionSites()
{
	return &_missionSites;
}

/**
 * Get pointer to the battleGame object.
 * @return Pointer to the battleGame object.
 */
SavedBattleGame *SavedGame::getSavedBattle()
{
	return _battleGame;
}

/**
 * Set battleGame object.
 * @param battleGame Pointer to the battleGame object.
 */
void SavedGame::setBattleGame(SavedBattleGame *battleGame)
{
	delete _battleGame;
	_battleGame = battleGame;
}

/**
 * coop: is the battle a real one - neither a preview nor a base equipment screen's practice battle?
 * @return True when a battle exists and it is neither.
 */
bool SavedGame::coopHasRealBattle() const
{
	return _battleGame != 0 && !_battleGame->isPreview() && !_battleGame->isBaseCraftInventory();
}

/**
 * coop: hides a practice battle and the base / craft battlescape marks a practice screen set, for a co-op write.
 * @param save The world; with no battle or a real one nothing is hidden.
 */
CoopPracticeBattleHidden::CoopPracticeBattleHidden(SavedGame *save) : _save(save), _battle(0)
{
	if (!_save || !_save->getSavedBattle() || _save->coopHasRealBattle())
		return;
	_battle = _save->detachBattleGame();
	for (auto* base : *_save->getBases())
	{
		if (base->isInBattlescape())
		{
			_bases.push_back(base);
			base->setInBattlescape(false);
		}
		for (auto* craft : *base->getCrafts())
		{
			if (craft->isInBattlescape())
			{
				_crafts.push_back(craft);
				craft->setInBattlescape(false);
			}
		}
	}
}

/**
 * coop: puts the hidden practice battle and the marks back.
 */
CoopPracticeBattleHidden::~CoopPracticeBattleHidden()
{
	if (!_battle)
		return;
	for (auto* base : _bases)
		base->setInBattlescape(true);
	for (auto* craft : _crafts)
		craft->setInBattlescape(true);
	_save->reattachBattleGame(_battle);
}

/**
 * Sets the status of a ufopedia rule
 * @param ufopediaRule The rule ID
 * @param newStatus Status to be set
 */
void SavedGame::setUfopediaRuleStatus(const std::string &ufopediaRule, int newStatus)
{
	if (isSeparateCoopCampaign())
	{
		_separateCampaign.setUfopediaRuleStatus(
			getSeparateFundsContextPlayer(), ufopediaRule, newStatus);
		return;
	}
	_ufopediaRuleStatus[ufopediaRule] = newStatus;
}

/**
 * Sets the status of a manufacture rule
 * @param manufactureRule The rule ID
 * @param newStatus Status to be set
 */
void SavedGame::setManufactureRuleStatus(const std::string &manufactureRule, int newStatus)
{
	_manufactureRuleStatus[manufactureRule] = newStatus;
}

/**
* Sets the status of a research rule
* @param researchRule The rule ID
* @param newStatus Status to be set
*/
void SavedGame::setResearchRuleStatus(const std::string &researchRule, int newStatus)
{
	_researchRuleStatus[researchRule] = newStatus;
}

/**
 * Sets the hidden status of a purchase item
 * @param purchase item name
 * @param hidden
 */
void SavedGame::setHiddenPurchaseItemsStatus(const std::string &itemName, bool hidden)
{
	_hiddenPurchaseItemsMap[itemName] = hidden;
}

/**
 * Get the map of hidden items
 * @return map
 */
const std::map<std::string, bool> &SavedGame::getHiddenPurchaseItems()
{
	return _hiddenPurchaseItemsMap;
}

/*
 * Selects a "getOneFree" topic for the given research rule.
 * @param research Pointer to the given research rule.
 * @return Pointer to the selected getOneFree topic. Nullptr, if nothing was selected.
 */
const RuleResearch* SavedGame::selectGetOneFree(const RuleResearch* research, const Base* base)
{
	const std::string researchOwner = (base && isSeparateCoopCampaign()
		&& !_separateCampaign.isResearchSharingEnabled())
		? base->getOwnerPlayerName() : std::string();
	// Disabled-topic checks below read the same player's private tree.
	SeparateResearchScope researchScope(this, researchOwner);
	auto researched = [&](const RuleResearch* topic)
	{
		return researchOwner.empty() ? isResearched(topic, false)
			: isResearchedForPlayer(topic->getName(), researchOwner, false);
	};
	if (!research->getGetOneFree().empty() || !research->getGetOneFreeProtected().empty())
	{
		std::vector<const RuleResearch*> possibilities;
		for (auto* free : research->getGetOneFree())
		{
			if (isResearchRuleStatusDisabled(free->getName()))
			{
				continue; // skip disabled topics
			}
			if (!researched(free))
			{
				possibilities.push_back(free);
			}
		}
		for (auto& pair : research->getGetOneFreeProtected())
		{
			if (researched(pair.first))
			{
				for (auto* res : pair.second)
				{
					if (isResearchRuleStatusDisabled(res->getName()))
					{
						continue; // skip disabled topics
					}
					if (!researched(res))
					{
						possibilities.push_back(res);
					}
				}
			}
		}
		if (!possibilities.empty())
		{
			size_t pick = 0;
			if (!research->sequentialGetOneFree())
			{
				pick = RNG::generate(0, possibilities.size() - 1);
			}
			auto* ret = possibilities.at(pick);
			return ret;
		}
	}
	return nullptr;
}

/*
 * Checks for and removes a research project from the "already discovered" list
 * @param research is the project we are checking for and removing, if necessary.
 */
void SavedGame::removeDiscoveredResearch(const RuleResearch * research)
{
	auto r = std::find(_discovered.begin(), _discovered.end(), research);
	if (r != _discovered.end())
	{
		_discovered.erase(r);
	}
}

/**
 * Make all research discovered (used in New Battle)
 * @param mod the game Mod
 */
void SavedGame::makeAllResearchDiscovered(const Mod* mod)
{
	for (auto& pair : mod->getResearchMap())
	{
		_discovered.push_back(pair.second);
	}
	sortReserchVector(_discovered);
}

/**
 * Add a ResearchProject to the list of already discovered ResearchProject
 * @param research The newly found ResearchProject
 * @param mod the game Mod
 * @param base the base, in which the project was finished
 * @param score should the score be awarded or not?
 */
void SavedGame::addFinishedResearch(const RuleResearch * research, const Mod * mod, Base * base, bool score)
{
	const std::string researchOwner = (base && isSeparateCoopCampaign()
		&& !_separateCampaign.isResearchSharingEnabled())
		? base->getOwnerPlayerName() : std::string();
	const bool playerScoped = !researchOwner.empty();
	// Private research disables topics per player. A completion for another
	// player's base (a replica applying the host player's research) must check
	// that player's disabled topics, never the local player's, so the check
	// waits for the owner's scope below.
	if (!playerScoped && isResearchRuleStatusDisabled(research->getName()))
	{
		return;
	}
	// Every research check below (disabled topics included) is this player's.
	SeparateResearchScope researchScope(this, researchOwner);
	if (playerScoped && isResearchRuleStatusDisabled(research->getName()))
	{
		return;
	}
	auto researched = [&](const RuleResearch* topic)
	{
		return playerScoped ? isResearchedForPlayer(topic->getName(), researchOwner, false)
			: isResearched(topic, false);
	};
	auto hasPlayerGetOneFree = [&](const RuleResearch* topic)
	{
		for (const auto* free : topic->getGetOneFree())
			if (!isResearchRuleStatusDisabled(free->getName()) && !researched(free))
				return true;
		for (const auto& group : topic->getGetOneFreeProtected())
			for (const auto* free : group.second)
				if (!isResearchRuleStatusDisabled(free->getName()) && !researched(free))
					return true;
		return false;
	};
	auto hasPlayerProtectedUnlock = [&](const RuleResearch* topic)
	{
		for (const auto* unlock : topic->getUnlocked())
			if (!isResearchRuleStatusDisabled(unlock->getName())
				&& !unlock->getRequirements().empty() && !researched(unlock))
				return true;
		return false;
	};

	// Not really a queue in C++ terminology (we don't need or want pop_front())
	std::vector<const RuleResearch *> queue;
	queue.push_back(research);

	size_t currentQueueIndex = 0;
	while (queue.size() > currentQueueIndex)
	{
		const RuleResearch *currentQueueItem = queue.at(currentQueueIndex);

		// 1. Find out and remember if the currentQueueItem has any undiscovered non-disabled "protected unlocks" or "getOneFree"
		bool hasUndiscoveredProtectedUnlocks = playerScoped
			? hasPlayerProtectedUnlock(currentQueueItem) : hasUndiscoveredProtectedUnlock(currentQueueItem);
		bool hasAnyUndiscoveredGetOneFrees = playerScoped
			? hasPlayerGetOneFree(currentQueueItem) : hasUndiscoveredGetOneFree(currentQueueItem, false);

		// 2. If the currentQueueItem was *not* already discovered before, add it to discovered research
		bool checkRelatedZeroCostTopics = true;
		if (!researched(currentQueueItem))
		{
			if (!research->isRepeatable())
			{
				if (playerScoped)
					_separateCampaign.completeResearch(researchOwner, currentQueueItem->getName());
				else
				{
					_discovered.push_back(currentQueueItem);
					sortReserchVector(_discovered);
				}
			}

			if (currentQueueItem != research)
			{
				ResearchDiaryEntry* entry = new ResearchDiaryEntry(currentQueueItem);
				entry->setDate(_time);
				entry->source.type = DiscoverySourceType::FREE_AFTER;
				entry->source.research = research;
				entry->source.name = research->getName();
				addResearchDiaryEntry(entry);
			}

			if (!hasUndiscoveredProtectedUnlocks && !hasAnyUndiscoveredGetOneFrees)
			{
				// If the currentQueueItem can't tell you anything anymore, remove it from popped research
				// Note: this is for optimisation purposes only, functionally it is *not* required...
				// ... removing it prematurely leads to bugs, maybe we should not do it at all?
				removePoppedResearch(currentQueueItem);
			}
			if (score)
			{
				addResearchScore(currentQueueItem->getPoints());
			}
			// process "disables"
			for (const auto* dis : currentQueueItem->getDisabled())
			{
				if (playerScoped)
				{
					// Private research: one player's branch choice disables the
					// topic for that player only.
					_separateCampaign.removeCompletedResearch(researchOwner, dis->getName());
					_separateCampaign.disableResearch(researchOwner, dis->getName());
					continue;
				}
				removeDiscoveredResearch(dis); // unresearch
				setResearchRuleStatus(dis->getName(), RuleResearch::RESEARCH_STATUS_DISABLED); // mark as permanently disabled
			}
		}
		else
		{
			// If the currentQueueItem *was* already discovered before, check if it has any undiscovered "protected unlocks".
			// If not, all zero-cost topics have already been processed before (during the first discovery)
			// and we can basically terminate here (i.e. skip step 3.).
			if (!hasUndiscoveredProtectedUnlocks)
			{
				checkRelatedZeroCostTopics = false;
			}
		}

		// process "re-enables": https://openxcom.org/forum/index.php?topic=12071.0
		for (const auto* ree : currentQueueItem->getReenabled())
		{
			if (playerScoped && _separateCampaign.enableResearch(researchOwner, ree->getName()))
			{
				continue; // re-enabled for this player only
			}
			if (isResearchRuleStatusDisabled(ree->getName()))
			{
				setResearchRuleStatus(ree->getName(), RuleResearch::RESEARCH_STATUS_NEW); // reset status
			}
		}

		// 3. If currentQueueItem is completed for the *first* time, or if it has any undiscovered "protected unlocks",
		// process all related zero-cost topics
		if (checkRelatedZeroCostTopics)
		{
			// 3a. Gather all available research projects
			std::vector<RuleResearch *> availableResearch;
			if (base)
			{
				// Note: even if two different but related projects are finished in two different bases at the same time,
				// the algorithm is robust enough to treat them *sequentially* (i.e. as if one was researched first and the other second),
				// thus calling this method for *one* base only is enough
				getAvailableResearchProjects(availableResearch, mod, base);
			}
			else
			{
				// Used in vanilla save converter only
				getAvailableResearchProjects(availableResearch, mod, 0);
			}

			// 3b. Iterate through all available projects and add zero-cost projects to the processing queue
			for (const RuleResearch* projectToTest : availableResearch)
			{
				// We are only interested in zero-cost projects!
				if (projectToTest->getCost() == 0)
				{
					// We are only interested in *new* projects (i.e. not processed or scheduled for processing yet)
					bool isAlreadyInTheQueue = false;
					for (const RuleResearch* res : queue)
					{
						if (res->getName() == projectToTest->getName())
						{
							isAlreadyInTheQueue = true;
							break;
						}
					}

					if (!isAlreadyInTheQueue)
					{
						if (projectToTest->getRequirements().empty())
						{
							// no additional checks for "unprotected" topics
							queue.push_back(projectToTest);
						}
						else
						{
							// for "protected" topics, we need to check if the currentQueueItem can unlock it or not
							for (const auto* unl : currentQueueItem->getUnlocked())
							{
								if (projectToTest == unl)
								{
									queue.push_back(projectToTest);
									break;
								}
							}
						}
					}
				}
			}
		}

		// 4. process remaining items in the queue
		++currentQueueIndex;
	}
}

void SavedGame::addResearchDiaryEntry(ResearchDiaryEntry* entry)
{
	_researchDiary.push_back(entry);
}

/**
 *  Returns the list of already discovered ResearchProject
 * @return the list of already discovered ResearchProject
 */
const std::vector<const RuleResearch *> & SavedGame::getDiscoveredResearch() const
{
	return _discovered;
}

/**
 * Does this item correspond to at least one research topic that can be researched now or in the future?
 */
bool SavedGame::isResearchable(const RuleItem* item, const Mod* mod) const
{
	for (const auto& pair : mod->getResearchMap())
	{
		if (pair.second->needItem() && pair.second->getNeededItem() == item)
		{
			// This research topic is "permanently" disabled, ignore it!
			if (isResearchRuleStatusDisabled(pair.first))
			{
				continue;
			}

			if (isResearched(pair.second, false))
			{
				if (hasUndiscoveredGetOneFree(pair.second, false))
				{
					// This research topic still has some more undiscovered non-disabled "getOneFree" topics, keep it!
					return true;
				}
				else if (hasUndiscoveredProtectedUnlock(pair.second))
				{
					// This research topic still has one or more undiscovered non-disabled "protected unlocks", keep it!
					return true;
				}
				else
				{
					// This topic can't give you anything else anymore, ignore it!
					continue;
				}
			}
			else
			{
				// This research topic is not yet researched, keep it!
				return true;
			}
		}
	}

	return false;
}

/**
 * Get the list of RuleResearch which can be researched in a Base.
 * @param projects the list of ResearchProject which are available.
 * @param mod the game Mod
 * @param base a pointer to a Base
 * @param considerDebugMode Should debug mode be considered or not.
 */
void SavedGame::getAvailableResearchProjects(std::vector<RuleResearch *> &projects, const Mod *mod, Base *base, bool considerDebugMode) const
{
	const bool sharedSeparateResearch = isSeparateCoopCampaign()
		&& _separateCampaign.isResearchSharingEnabled();
	const std::string researchOwner = (base && isSeparateCoopCampaign()
		&& !_separateCampaign.isResearchSharingEnabled())
		? base->getOwnerPlayerName() : std::string();
	const bool playerScoped = !researchOwner.empty();
	SeparateResearchScope researchScope(this, researchOwner);
	auto researched = [&](const RuleResearch* topic, bool debug)
	{
		if (!topic)
			return false;
		return playerScoped ? isResearchedForPlayer(topic, researchOwner, debug)
			: isResearched(topic, debug);
	};
	auto allResearchRules = [&](const std::vector<const RuleResearch*>& topics,
		bool debug, bool skipDisabled)
	{
		for (const auto* topic : topics)
		{
			if (!topic || (skipDisabled && isResearchRuleStatusDisabled(topic->getName())))
				continue;
			if (!researched(topic, debug))
				return false;
		}
		return true;
	};
	auto hasPlayerGetOneFree = [&](const RuleResearch* topic, bool onlyAvailable)
	{
		if (!allResearchRules(topic->getGetOneFree(), false, true))
			return true;
		for (const auto& group : topic->getGetOneFreeProtected())
			if ((!onlyAvailable || (group.first && researched(group.first, false)))
				&& !allResearchRules(group.second, false, true))
				return true;
		return false;
	};
	auto hasPlayerProtectedUnlock = [&](const RuleResearch* topic)
	{
		for (const auto* unlock : topic->getUnlocked())
			if (!isResearchRuleStatusDisabled(unlock->getName())
				&& !unlock->getRequirements().empty()
				&& !researched(unlock, false))
				return true;
		return false;
	};

	// This list is used for topics that can be researched even if *not all* dependencies have been discovered yet (e.g. STR_ALIEN_ORIGINS)
	// Note: all requirements of such topics *have to* be discovered though! This will be handled elsewhere.
	std::vector<const RuleResearch *> unlocked;
	std::vector<const RuleResearch*> discoverySources;
	if (playerScoped)
	{
		if (const auto* player = _separateCampaign.getPlayer(researchOwner))
			for (const auto& topic : player->completedResearch)
				if (const auto* rule = mod->getResearch(topic, false))
					discoverySources.push_back(rule);
	}
	else
	{
		discoverySources = _discovered;
	}
	for (const auto* research : discoverySources)
	{
		for (const auto* unl : research->getUnlocked())
		{
			unlocked.push_back(unl);
		}
		sortReserchVector(unlocked);
	}

	// Create a list of research topics available for research in the given base
	for (const auto& pair : mod->getResearchMap())
	{
		// This research topic is permanently disabled, ignore it!
		if (isResearchRuleStatusDisabled(pair.first))
		{
			continue;
		}

		RuleResearch *research = pair.second;

		if ((considerDebugMode && _debug) || haveReserchVector(unlocked, research))
		{
			// Empty, these research topics are on the "unlocked list", *don't* check the dependencies!
		}
		else
		{
			// These items are not on the "unlocked list", we must check if "dependencies" are satisfied!
			if (!allResearchRules(research->getDependencies(), considerDebugMode, false))
			{
				continue;
			}
		}

		// Check if "requires" are satisfied
		// IMPORTANT: research topics with "requires" will NEVER be directly visible to the player anyway
		//   - there is an additional filter in NewResearchListState::fillProjectList(), see comments there for more info
		//   - there is an additional filter in NewPossibleResearchState::NewPossibleResearchState()
		//   - we do this check for other functionality using this method, namely SavedGame::addFinishedResearch()
		//     - Note: when called from there, parameter considerDebugMode = false
		if (!allResearchRules(research->getRequirements(), considerDebugMode, false))
		{
			continue;
		}

		// Remove the already researched topics from the list *UNLESS* they can still give you something more
		if (researched(research, false))
		{
			if (playerScoped ? hasPlayerGetOneFree(research, true) : hasUndiscoveredGetOneFree(research, true))
			{
				// This research topic still has some more undiscovered non-disabled and *AVAILABLE* "getOneFree" topics, keep it!
			}
			else if (playerScoped ? hasPlayerProtectedUnlock(research) : hasUndiscoveredProtectedUnlock(research))
			{
				// This research topic still has one or more undiscovered non-disabled "protected unlocks", keep it!
			}
			else
			{
				// This topic can't give you anything else anymore, ignore it!
				continue;
			}
		}

		if (base)
		{
			// Shared Research is one campaign-wide tree.  Unlike Shared Campaign,
			// Separate keeps physical bases player-owned, so checking only the open
			// base would make the two seats see different projects.  Treat ongoing
			// work and prerequisites as world-wide while sharing is enabled.
			bool found = false;
			const std::vector<Base*> basesToCheck = sharedSeparateResearch
				? _bases : std::vector<Base*>{base};
			for (Base* researchBase : basesToCheck)
			{
				for (auto* ongoing : researchBase->getResearch())
				{
					if (ongoing->getRules() == research)
					{
						found = true;
						break;
					}
				}
				if (found) break;
			}
			if (found)
			{
				continue;
			}

			// In shared Separate research, an item in either player's base unlocks
			// the common tree.  The authoritative start command consumes it from the
			// actual source base (SeparateEcon::consumeSharedResearchItem).
			bool hasNeededItem = !research->needItem();
			if (research->needItem())
				for (Base* researchBase : basesToCheck)
					if (researchBase->getStorageItems()->getItem(research->getNeededItem()) > 0)
					{
						hasNeededItem = true;
						break;
					}
			if (!hasNeededItem)
			{
				continue;
			}

			bool hasRequiredFunctions = false;
			for (Base* researchBase : basesToCheck)
				if ((~researchBase->getProvidedBaseFunc({}) & research->getRequireBaseFunc()).none())
				{
					hasRequiredFunctions = true;
					break;
				}
			if (!hasRequiredFunctions)
			{
				continue;
			}
		}
		else
		{
			// Used in vanilla save converter only
			if (research->needItem() && research->getCost() == 0)
			{
				continue;
			}
		}

		// Hallelujah, all checks passed, add the research topic to the list
		projects.push_back(research);
	}
}

/**
 * Get the list of newly available research projects once a ResearchProject has been completed.
 * @param before the list of available RuleResearch before completing new research.
 * @param after the list of available RuleResearch after completing new research.
 * @param diff the list of newly available RuleResearch after completing new research (after - before).
 */
void SavedGame::getNewlyAvailableResearchProjects(std::vector<RuleResearch *> & before, std::vector<RuleResearch *> & after, std::vector<RuleResearch *> & diff) const
{
	// History lesson:
	// Completely rewritten the original recursive algorithm, because it was inefficient, unreadable and wrong
	// a/ inefficient: it could call SavedGame::getAvailableResearchProjects() way too many times
	// b/ unreadable: because of recursion
	// c/ wrong: could end in an endless loop! in two different ways! (not in vanilla, but in mods)

	// Note:
	// We could move the sorting of "before" vector right after its creation to optimize a little bit more.
	// But sorting a short list is negligible compared to other operations we had to do to get to this point.
	// So I decided to leave it here, so that it's 100% clear what's going on.
	sortReserchVector(before);
	sortReserchVector(after);
	std::set_difference(after.begin(), after.end(), before.begin(), before.end(), std::inserter(diff, diff.begin()), researchLess);
}

/**
 * Get the list of RuleManufacture which can be manufacture in a Base.
 * @param productions the list of Productions which are available.
 * @param mod the Game Mod
 * @param base a pointer to a Base
 */
void SavedGame::getAvailableProductions (std::vector<RuleManufacture *> & productions, const Mod * mod, Base * base, ManufacturingFilterType filter) const
{
	const auto& baseProductions = base->getProductions();
	RuleBaseFacilityFunctions baseFunc = base->getProvidedBaseFunc({});
	const std::string researchOwner = (isSeparateCoopCampaign()
		&& !_separateCampaign.isResearchSharingEnabled())
		? base->getOwnerPlayerName() : std::string();
	SeparateResearchScope researchScope(this, researchOwner);
	auto requirementsResearched = [&](const std::vector<const RuleResearch*>& requirements)
	{
		if (researchOwner.empty()) return isResearched(requirements);
		for (const RuleResearch* requirement : requirements)
			if (requirement && !isResearchedForPlayer(requirement->getName(), researchOwner, false))
				return false;
		return true;
	};

	for (const auto& manuf : mod->getManufactureList())
	{
		RuleManufacture *m = mod->getManufacture(manuf);
		if (!requirementsResearched(m->getRequirements()))
		{
			continue;
		}
		bool found = false;
		for (auto* ongoing : baseProductions)
		{
			if (ongoing->getRules() == m)
			{
				found = true;
				break;
			}
		}
		if (found)
		{
			continue;
		}
		if ((~baseFunc & m->getRequireBaseFunc()).any())
		{
			if (filter != MANU_FILTER_FACILITY_REQUIRED)
				continue;
		}
		else
		{
			if (filter == MANU_FILTER_FACILITY_REQUIRED)
				continue;
		}

		productions.push_back(m);
	}
}

/**
 * Get the list of newly available manufacture projects once a ResearchProject has been completed. This function check for fake ResearchProject.
 * @param dependables the list of RuleManufacture which are now available.
 * @param research The RuleResearch which has just been discovered
 * @param mod the Game Mod
 * @param base a pointer to a Base
 */
void SavedGame::getDependableManufacture (std::vector<RuleManufacture *> & dependables, const RuleResearch *research, const Mod * mod, Base *base) const
{
	const std::string researchOwner = (base && isSeparateCoopCampaign()
		&& !_separateCampaign.isResearchSharingEnabled())
		? base->getOwnerPlayerName() : std::string();
	auto requirementsResearched = [&](const std::vector<const RuleResearch*>& requirements)
	{
		if (researchOwner.empty()) return isResearched(requirements);
		for (const RuleResearch* requirement : requirements)
			if (requirement && !isResearchedForPlayer(requirement->getName(), researchOwner, false))
				return false;
		return true;
	};
	for (const auto& manuf : mod->getManufactureList())
	{
		// don't show previously unlocked (and seen!) manufacturing topics
		auto i = _manufactureRuleStatus.find(manuf);
		if (i != _manufactureRuleStatus.end())
		{
			if (i->second != RuleManufacture::MANU_STATUS_NEW)
				continue;
		}

		RuleManufacture *m = mod->getManufacture(manuf);
		const auto& reqs = m->getRequirements();
		if (requirementsResearched(reqs) && std::find(reqs.begin(), reqs.end(), research) != reqs.end())
		{
			dependables.push_back(m);
		}
	}
}

/**
 * Get the list of RuleSoldierTransformation which can occur at a base.
 * @param transformations the list of Transformations which are available.
 * @param mod the Game Mod
 * @param base a pointer to a Base
 */
void SavedGame::getAvailableTransformations (std::vector<RuleSoldierTransformation *> & transformations, const Mod * mod, Base * base) const
{
	auto& list = mod->getSoldierTransformationList();
	if (list.empty())
	{
		return;
	}

	RuleBaseFacilityFunctions baseFunc = base->getProvidedBaseFunc({});
	SeparateResearchScope researchScope(this, base->getOwnerPlayerName());

	for (const auto& transformType : list)
	{
		RuleSoldierTransformation *m = mod->getSoldierTransformation(transformType);
		if (!isResearched(m->getRequiredResearch()))
		{
			continue;
		}
		if ((~baseFunc & m->getRequiredBaseFuncs()).any())
		{
			continue;
		}

		transformations.push_back(m);
	}
}

/**
 * Get the list of newly available items to purchase once a ResearchProject has been completed.
 * @param dependables the list of RuleItem which are now available.
 * @param research The RuleResearch which has just been discovered
 * @param mod the Game Mod
 */
void SavedGame::getDependablePurchase(std::vector<RuleItem *> & dependables, const RuleResearch *research, const Mod * mod) const
{
	for (const auto& itemType : mod->getItemsList())
	{
		RuleItem *item = mod->getItem(itemType);
		if (item->getBuyCost() != 0)
		{
			const auto& reqs = item->getRequirements();
			bool found = std::find(reqs.begin(), reqs.end(), research) != reqs.end();
			const auto& reqsBuy = item->getBuyRequirements();
			bool foundBuy = std::find(reqsBuy.begin(), reqsBuy.end(), research) != reqsBuy.end();
			if (found || foundBuy)
			{
				if (isResearched(item->getBuyRequirements()) && isResearched(item->getRequirements()))
				{
					dependables.push_back(item);
				}
			}
		}
	}
}

/**
 * Get the list of newly available craft to purchase/rent once a ResearchProject has been completed.
 * @param dependables the list of RuleCraft which are now available.
 * @param research The RuleResearch which has just been discovered
 * @param mod the Game Mod
 */
void SavedGame::getDependableCraft(std::vector<RuleCraft *> & dependables, const RuleResearch *research, const Mod * mod) const
{
	for (const auto& craftType : mod->getCraftsList())
	{
		RuleCraft *craftItem = mod->getCraft(craftType);
		if (craftItem->getBuyCost() != 0)
		{
			const auto& reqs = craftItem->getRequirements();
			if (std::find(reqs.begin(), reqs.end(), research) != reqs.end())
			{
				if (isResearched(reqs))
				{
					dependables.push_back(craftItem);
				}
			}
		}
	}
}

/**
 * Get the list of newly available facilities to build once a ResearchProject has been completed.
 * @param dependables the list of RuleBaseFacility which are now available.
 * @param research The RuleResearch which has just been discovered
 * @param mod the Game Mod
 */
void SavedGame::getDependableFacilities(std::vector<RuleBaseFacility *> & dependables, const RuleResearch *research, const Mod * mod) const
{
	for (const auto& facType : mod->getBaseFacilitiesList())
	{
		RuleBaseFacility *facilityItem = mod->getBaseFacility(facType);
		const auto& reqs = facilityItem->getRequirements();
		if (std::find(reqs.begin(), reqs.end(), research) != reqs.end())
		{
			if (isResearched(reqs))
			{
				dependables.push_back(facilityItem);
			}
		}
	}
}

/**
 * Gets the status of a ufopedia rule.
 * @param ufopediaRule Ufopedia rule ID.
 * @return Status (0=new, 1=normal).
 */
int SavedGame::getUfopediaRuleStatus(const std::string &ufopediaRule)
{
	if (isSeparateCoopCampaign())
	{
		int status = 0;
		if (_separateCampaign.getUfopediaRuleStatus(
			getSeparateFundsContextPlayer(), ufopediaRule, status))
			return status;
		// Rule-defined hidden entries are common policy. Legacy NORMAL entries,
		// however, are host read marks and must not make the client see them read.
		auto legacy = _ufopediaRuleStatus.find(ufopediaRule);
		return legacy != _ufopediaRuleStatus.end() && legacy->second == 2
			? legacy->second : 0;
	}
	return _ufopediaRuleStatus[ufopediaRule];
}

/**
 * Gets the status of a manufacture rule.
 * @param manufactureRule Manufacture rule ID.
 * @return Status (0=new, 1=normal, 2=hidden).
 */
int SavedGame::getManufactureRuleStatus(const std::string &manufactureRule)
{
	return _manufactureRuleStatus[manufactureRule];
}

/**
 * Gets the status of a research rule.
 * @param researchRule Research rule ID.
 * @return Status (0=new, 1=normal, 2=disabled, 3=hidden).
 */
int SavedGame::getResearchRuleStatus(const std::string &researchRule) const
{
	if (usesSeparatePrivateResearch()
		&& _separateCampaign.isResearchDisabled(getSeparateResearchContextPlayer(), researchRule))
	{
		return RuleResearch::RESEARCH_STATUS_DISABLED;
	}
	auto it = _researchRuleStatus.find(researchRule);
	if (it != _researchRuleStatus.end())
	{
		return it->second;
	}
	return RuleResearch::RESEARCH_STATUS_NEW; // no status = new
}

/**
 * Is the research permanently disabled?
 * @param researchRule Research rule ID.
 * @return True, if the research rule status is disabled.
 */
bool SavedGame::isResearchRuleStatusDisabled(const std::string &researchRule) const
{
	auto it = _researchRuleStatus.find(researchRule);
	if (it != _researchRuleStatus.end())
	{
		if (it->second == RuleResearch::RESEARCH_STATUS_DISABLED)
		{
			return true;
		}
	}
	// Private research: a topic the research context player's own discoveries disabled.
	if (usesSeparatePrivateResearch())
	{
		return _separateCampaign.isResearchDisabled(getSeparateResearchContextPlayer(), researchRule);
	}
	return false;
}

/**
 * Returns if a research still has undiscovered non-disabled "getOneFree".
 * @param r Research to check.
 * @param checkOnlyAvailableTopics Check only available topics (=topics with discovered prerequisite) or all topics?
 * @return Whether it has any undiscovered non-disabled "getOneFree" or not.
 */
bool SavedGame::hasUndiscoveredGetOneFree(const RuleResearch * r, bool checkOnlyAvailableTopics) const
{
	if (!isResearched(r->getGetOneFree(), false, true))
	{
		return true; // found something undiscovered (and NOT disabled) already, no need to search further
	}
	else
	{
		// search through getOneFreeProtected topics too
		for (const auto& pair : r->getGetOneFreeProtected())
		{
			if (checkOnlyAvailableTopics && !isResearched(pair.first, false))
			{
				// skip this group, its prerequisite has not been discovered yet
			}
			else
			{
				if (!isResearched(pair.second, false, true))
				{
					return true; // found something undiscovered (and NOT disabled) already, no need to search further
				}
			}
		}
	}
	return false;
}

/**
 * Returns if a research still has undiscovered non-disabled "protected unlocks".
 * @param r Research to check.
 * @return Whether it has any undiscovered non-disabled "protected unlocks" or not.
 */
bool SavedGame::hasUndiscoveredProtectedUnlock(const RuleResearch * r) const
{
	// Note: checking for not yet discovered unlocks protected by "requires" (which also implies cost = 0)
	for (const auto* unlock : r->getUnlocked())
	{
		if (isResearchRuleStatusDisabled(unlock->getName()))
		{
			// ignore all disabled topics (as if they didn't exist)
			continue;
		}
		if (!unlock->getRequirements().empty())
		{
			if (!isResearched(unlock, false))
			{
				return true;
			}
		}
	}
	return false;
}

/**
 * Returns if a certain research topic has been completed.
 * @param research Research ID.
 * @param considerDebugMode Should debug mode be considered or not.
 * @return Whether it's researched or not.
 */
bool SavedGame::isResearched(const RuleResearch *research, bool considerDebugMode) const
{
	//if (research.empty())
	//	return true;
	if (considerDebugMode && _debug)
		return true;
	if (usesSeparatePrivateResearch())
		return research && _separateCampaign.hasCompletedResearch(
			getSeparateResearchContextPlayer(), research->getName());

	return haveReserchVector(_discovered, research);
}

/**
 * Returns if a research topic, given by its name, has been completed.
 * An unknown name answers false.
 * @param research Research ID.
 * @param considerDebugMode Should debug mode be considered or not.
 * @return Whether it's researched or not.
 */
bool SavedGame::isResearchedByName(const std::string &research, bool considerDebugMode) const
{
	//if (research.empty())
	//	return true;
	if (considerDebugMode && _debug)
		return true;
	if (usesSeparatePrivateResearch())
		return _separateCampaign.hasCompletedResearch(getSeparateResearchContextPlayer(), research);

	return haveReserchVector(_discovered, research);
}

bool SavedGame::isResearchedForPlayer(const std::string &research,
	const std::string &playerName, bool considerDebugMode) const
{
	if (considerDebugMode && _debug)
		return true;
	if (!isSeparateCoopCampaign() || playerName.empty()
		|| _separateCampaign.isResearchSharingEnabled())
		return isResearchedByName(research, false);
	return _separateCampaign.hasCompletedResearch(playerName, research);
}

bool SavedGame::isResearchedForPlayer(const RuleResearch *research,
	const std::string &playerName, bool considerDebugMode) const
{
	// A missing rule is not researched.
	return research && isResearchedForPlayer(research->getName(), playerName, considerDebugMode);
}

void SavedGame::setSeparateResearchSharingEnabled(bool enabled, const Mod *mod)
{
	if (!isSeparateCoopCampaign())
		return;

	_separateCampaign.ensurePlayers(_coopPlayers);
	// The mode is saved with the campaign. Loads and option syncs re-apply the
	// session value; only a real switch (or the first mode of a new campaign)
	// moves research between the global list and the player profiles.
	if (_separateCampaign.isResearchModeKnown()
		&& _separateCampaign.isResearchSharingEnabled() == enabled)
		return;
	if (enabled)
	{
		// Shared Research has one canonical store. Preserve every discovery made
		// privately before the option was enabled by promoting the union.
		if (mod)
		{
			for (const auto& player : _separateCampaign.getPlayers())
				for (const auto& name : player.second.completedResearch)
					if (RuleResearch* rule = mod->getResearch(name, false))
						if (!haveReserchVector(_discovered, rule))
							_discovered.push_back(rule);
			// A topic a private discovery disabled stays disabled in the one tree.
			for (const auto& player : _separateCampaign.getPlayers())
				for (const auto& name : player.second.disabledResearch)
				{
					if (RuleResearch* rule = mod->getResearch(name, false))
						removeDiscoveredResearch(rule);
					setResearchRuleStatus(name, RuleResearch::RESEARCH_STATUS_DISABLED);
				}
		}
		sortReserchVector(_discovered);
	}
	else
	{
		// Disabling sharing (or starting a new private campaign) starts every
		// private tree with everything in the global list.
		for (const auto* rule : _discovered)
			if (rule)
				for (const auto& player : _separateCampaign.getPlayers())
					_separateCampaign.addCompletedResearch(player.first, rule->getName());
	}
	_separateCampaign.setResearchSharingEnabled(enabled);
}

bool SavedGame::isResearchedForPlayer(const std::vector<std::string> &research,
	const std::string &playerName, bool considerDebugMode) const
{
	if (research.empty())
		return true;
	if (considerDebugMode && _debug)
		return true;
	for (const auto& topic : research)
		if (!isResearchedForPlayer(topic, playerName, false))
			return false;
	return true;
}

bool SavedGame::isResearchedForPlayer(const std::vector<const RuleResearch *> &research,
	const std::string &playerName, bool considerDebugMode) const
{
	if (research.empty())
		return true;
	if (considerDebugMode && _debug)
		return true;
	for (const auto* topic : research)
		if (!isResearchedForPlayer(topic, playerName, false))
			return false;
	return true;
}

bool SavedGame::isResearchedForBase(const std::string &research, const Base *base,
	bool considerDebugMode) const
{
	return isResearchedForPlayer(research,
		base ? base->getOwnerPlayerName() : std::string(), considerDebugMode);
}

bool SavedGame::isResearchedForBase(const RuleResearch *research, const Base *base,
	bool considerDebugMode) const
{
	return research && isResearchedForBase(research->getName(), base, considerDebugMode);
}

/**
 * Returns if a certain list of research topics has been completed.
 * @param research List of research IDs.
 * @param considerDebugMode Should debug mode be considered or not.
 * @param skipDisabled Should permanently disabled topics be considered or not.
 * @return Whether it's researched or not.
 */
bool SavedGame::isResearched(const std::vector<const RuleResearch *> &research, bool considerDebugMode, bool skipDisabled) const
{
	if (research.empty())
		return true;
	if (considerDebugMode && _debug)
		return true;

	for (const auto* res : research)
	{
		if (skipDisabled)
		{
			// ignore all disabled topics (as if they didn't exist)
			if (isResearchRuleStatusDisabled(res->getName()))
			{
				continue;
			}
		}
		if (!isResearched(res, false))
		{
			return false;
		}
	}

	return true;
}

/**
 * Returns if a certain item has been obtained, i.e. is present in the base stores or on a craft.
 * Items in transfer, worn by soldiers, etc. are ignored!!
 * @param itemType Item ID.
 * @return Whether it's obtained or not.
 */
bool SavedGame::isItemObtained(const std::string &itemType, const Mod* mod) const
{
	const RuleItem* item = mod->getItem(itemType);
	if (item)
	{
		for (auto* xbase : _bases)
		{
			if (xbase->getStorageItems()->getItem(item) > 0)
				return true;

			for (auto* xcraft : *xbase->getCrafts())
			{
				if (xcraft->getItems()->getItem(item) > 0)
					return true;
			}
		}
	}
	return false;
}
/**
 * Returns if a certain facility has been built in any base.
 * @param facilityType facility ID.
 * @return Whether it's been built or not. If false, the facility has not been built in any base.
 */
bool SavedGame::isFacilityBuilt(const std::string &facilityType) const
{
	for (auto* xbase : _bases)
	{
		for (auto* fac : *xbase->getFacilities())
		{
			if (fac->getBuildTime() == 0 && fac->getRules()->getType() == facilityType)
			{
				return true;
			}
		}
	}
	return false;
}

/**
 * Returns if a certain soldier type has been hired in any base.
 * @param soldierType soldier type ID.
 * @return Whether it's been hired (and arrived already) or not.
 */
bool SavedGame::isSoldierTypeHired(const std::string& soldierType) const
{
	for (auto* xbase : _bases)
	{
		for (auto* soldier : *xbase->getSoldiers())
		{
			if (soldier->getRules()->getType() == soldierType)
			{
				return true;
			}
		}
	}
	return false;
}

/**
 * Returns pointer to the Soldier given it's unique ID.
 * @param id A soldier's unique id.
 * @return Pointer to Soldier.
 */
Soldier *SavedGame::getSoldier(int id) const
{
	for (auto* xbase : _bases)
	{
		for (auto* soldier : *xbase->getSoldiers())
		{
			if (soldier->getId() == id)
			{
				return soldier;
			}
		}
	}
	for (auto* soldier : _deadSoldiers)
	{
		if (soldier->getId() == id)
		{
			return soldier;
		}
	}
	return 0;
}

/**
 * Handles the higher promotions (not the rookie-squaddie ones).
 * @param participants a list of soldiers that were actually present at the battle.
 * @param mod the Game Mod
 * @return Whether or not some promotions happened - to show the promotions screen.
 */
bool SavedGame::handlePromotions(std::vector<Soldier*> &participants, const Mod *mod)
{
	// coop, Separate campaign: each player's army is its own. The openings count only that player's
	// soldiers, and only the players with a soldier in the battle promote.
	if (isSeparateCoopCampaign())
	{
		std::set<int> owners;
		for (const auto* participant : participants)
			owners.insert(participant->getOwnerPlayerId());
		const std::vector<Soldier*> all = getAllActiveSoldiers();
		bool promoted = false;
		for (int owner : owners)
		{
			std::vector<Soldier*> own;
			for (auto* soldier : all)
				if (soldier->getOwnerPlayerId() == owner)
					own.push_back(soldier);
			promoted = handlePromotions(own, participants, mod) || promoted;
		}
		return promoted;
	}
	std::vector<Soldier*> soldiers = getAllActiveSoldiers();
	return handlePromotions(soldiers, participants, mod);
}

/**
 * Handles the higher promotions among the given soldiers.
 * @param soldiers the live soldiers whose ranks are counted and who may be promoted.
 * @param participants a list of soldiers that were actually present at the battle.
 * @param mod the Game Mod
 * @return Whether or not some promotions happened.
 */
bool SavedGame::handlePromotions(std::vector<Soldier*> &soldiers, std::vector<Soldier*> &participants, const Mod *mod)
{
	int soldiersPromoted = 0;
	Soldier *highestRanked = 0;
	RankCount rankCounts = RankCount(soldiers);

	int totalSoldiers = rankCounts.getTotalSoldiers();

	if (rankCounts[RANK_COMMANDER] == 0 && totalSoldiers >= mod->getSoldiersPerRank(RANK_COMMANDER))
	{
		highestRanked = inspectSoldiers(soldiers, participants, RANK_COLONEL);
		if (highestRanked)
		{
			// only promote one colonel to commander
			highestRanked->promoteRank();
			soldiersPromoted++;
			rankCounts[RANK_COMMANDER]++;
			rankCounts[RANK_COLONEL]--;
		}
	}

	for (SoldierRank rank : { RANK_COLONEL, RANK_CAPTAIN, RANK_SERGEANT })
	{
		while ((totalSoldiers / mod->getSoldiersPerRank(rank)) > rankCounts[rank])
		{
			highestRanked = inspectSoldiers(soldiers, participants, rank - 1);
			if (highestRanked)
			{
				highestRanked->promoteRank();
				soldiersPromoted++;
				rankCounts[rank]++;
				rankCounts[(SoldierRank)(rank - 1)]--;
			}
			else
			{
				break;
			}
		}
	}

	return (soldiersPromoted > 0);
}

/**
 * Checks how many soldiers of a rank exist and which one has the highest score.
 * @param soldiers full list of live soldiers.
 * @param participants list of participants on this mission.
 * @param rank Rank to inspect.
 * @return the highest ranked soldier
 */
Soldier *SavedGame::inspectSoldiers(std::vector<Soldier*> &soldiers, std::vector<Soldier*> &participants, int rank)
{
	int highestScore = 0;
	Soldier *highestRanked = 0;
	for (auto* soldier : soldiers)
	{
		const auto& rankStrings = soldier->getRules()->getRankStrings();
		bool rankIsMatching = (soldier->getRank() == rank);
		if (!rankStrings.empty())
		{
			// if rank is matching, but there are no more higher ranks defined for this soldier type, skip this soldier
			if (rankIsMatching && (rank >= (int)rankStrings.size() - 1))
			{
				rankIsMatching = false;
			}
		}
		if (rankIsMatching)
		{
			int score = getSoldierScore(soldier);
			if (score > highestScore && (!Options::fieldPromotions || std::find(participants.begin(), participants.end(), soldier) != participants.end()))
			{
				highestScore = score;
				highestRanked = soldier;
			}
		}
	}
	return highestRanked;
}

/**
 * Gets the (approximate) number of idle days since the soldier's last mission.
 */
int SavedGame::getSoldierIdleDays(const Soldier *soldier)
{
	int lastMissionId = -1;
	int idleDays = 999;

	if (!soldier->getDiary()->getMissionIdList().empty())
	{
		lastMissionId = soldier->getDiary()->getMissionIdList().back();
	}

	if (lastMissionId == -1)
		return idleDays;

	for (const auto* missionInfo : _missionStatistics)
	{
		if (missionInfo->id == lastMissionId)
		{
			idleDays = 0;
			idleDays += (_time->getYear() - missionInfo->time.getYear()) * 365;
			idleDays += (_time->getMonth() - missionInfo->time.getMonth()) * 30;
			idleDays += (_time->getDay() - missionInfo->time.getDay()) * 1;
			break;
		}
	}

	if (idleDays > 999)
		idleDays = 999;

	return idleDays;
}

/**
 * Evaluate the score of a soldier based on all of his stats, missions and kills.
 * @param soldier the soldier to get a score for.
 * @return this soldier's score.
 */
int SavedGame::getSoldierScore(Soldier *soldier)
{
	const UnitStats *s = soldier->getCurrentStats();
	int v1 = 2 * s->health + 2 * s->stamina + 4 * s->reactions + 4 * s->bravery;
	int v2 = v1 + 3*( s->tu + 2*( s->firing ) );
	int v3 = v2 + s->melee + s->throwing + s->strength;
	if (s->psiSkill > 0) v3 += s->psiStrength + 2 * s->psiSkill;
	return v3 + 10 * ( soldier->getMissions() + soldier->getKills() );
}

/**
  * Returns the list of alien bases.
  * @return Pointer to alien base list.
  */
std::vector<AlienBase*> *SavedGame::getAlienBases()
{
	return &_alienBases;
}

/**
 * Toggles debug mode.
 */
void SavedGame::setDebugMode()
{
	_debug = !_debug;
}

/**
 * Gets the current debug mode.
 * @return Debug mode.
 */
bool SavedGame::getDebugMode() const
{
	return _debug;
}

/**
 * Find a mission type in the active alien missions.
 * @param region The region string ID.
 * @param objective The active mission objective.
 * @param race The alien race used for more specific search (by type instead of objective). Optional.
 * @return A pointer to the mission, or 0 if no mission matched.
 */
AlienMission *SavedGame::findAlienMission(const std::string &region, MissionObjective objective, AlienRace* race) const
{
	if (race)
	{
		auto* retalWeights = race->retaliationMissionWeights(_monthsPassed);
		if (retalWeights)
		{
			auto retalNames = retalWeights->getNames();
			if (!retalNames.empty())
			{
				// if we made it this far, search by type and region
				for (const auto& missionType : retalNames)
				{
					for (auto* mission : _activeMissions)
					{
						if (mission->getRules().getType() == missionType && mission->getRegion() == region)
						{
							return mission;
						}
					}
				}
				return 0;
			}
		}
	}

	for (auto* mission : _activeMissions)
	{
		if (mission->getRules().getObjective() == objective && mission->getRegion() == region)
		{
			return mission;
		}
	}
	return 0;
}

/**
 * return the list of monthly maintenance costs
 * @return list of maintenances.
 */
std::vector<int64_t> &SavedGame::getMaintenances()
{
	return _maintenance;
}

/**
 * adds to this month's research score
 * @param score the amount to add.
 */
void SavedGame::addResearchScore(int score)
{
	_researchScores.back() += score;
}

/**
 * return the list of research scores
 * @return list of research scores.
 */
std::vector<int> &SavedGame::getResearchScores()
{
	return _researchScores;
}

/**
 * return the list of income scores
 * @return list of income scores.
 */
std::vector<int64_t> &SavedGame::getIncomes()
{
	return _incomes;
}

/**
 * return the list of expenditures scores
 * @return list of expenditures scores.
 */
std::vector<int64_t> &SavedGame::getExpenditures()
{
	return _expenditures;
}

/**
 * return if the player has been
 * warned about poor performance.
 * @return true or false.
 */
bool SavedGame::getWarned() const
{
	return _warned;
}

/**
 * sets the player's "warned" status.
 * @param warned set "warned" to this.
 */
void SavedGame::setWarned(bool warned)
{
	_warned = warned;
}

/**
 * Find the region containing this location.
 * @param lon The longitude.
 * @param lat The latitude.
 * @return Pointer to the region, or 0.
 */
Region *SavedGame::locateRegion(double lon, double lat) const
{
	Region* found = nullptr;
	for (auto* region : _regions)
	{
		if (region->getRules()->insideRegion(lon, lat))
		{
			found = region;
			break;
		}
	}
	if (found)
	{
		return found;
	}
	Log(LOG_ERROR) << "Failed to find a region at location [" << lon << ", " << lat << "].";
	return 0;
}

/**
 * Find the region containing this target.
 * @param target The target to locate.
 * @return Pointer to the region, or 0.
 */
Region *SavedGame::locateRegion(const Target &target) const
{
	return locateRegion(target.getLongitude(), target.getLatitude());
}

/**
 * Find the country containing this location.
 * @param lon The longitude.
 * @param lat The latitude.
 * @return Pointer to the country, or 0.
 */
Country* SavedGame::locateCountry(double lon, double lat) const
{
	Country* found = nullptr;
	for (auto* country : _countries)
	{
		if (country->getRules()->insideCountry(lon, lat))
		{
			found = country;
			break;
		}
	}
	if (found)
	{
		return found;
	}
	//Log(LOG_DEBUG) << "Failed to find a country at location [" << lon << ", " << lat << "].";
	return 0;
}

/**
 * Find the country containing this target.
 * @param target The target to locate.
 * @return Pointer to the country, or 0.
 */
Country* SavedGame::locateCountry(const Target& target) const
{
	return locateCountry(target.getLongitude(), target.getLatitude());
}

/**
 * Select a soldier nationality based on mod rules and location on the globe.
 */
int SavedGame::selectSoldierNationalityByLocation(const Mod* mod, const RuleSoldier* rule, const Target* target) const
{
	if (!target)
	{
		return -1;
	}

	if (mod->getHireByCountryOdds() > 0 && RNG::percent(mod->getHireByCountryOdds()))
	{
		Country* country = locateCountry(*target);
		if (country)
		{
			int nationality = 0;
			for (auto* namepool : rule->getNames())
			{
				// we assume there is only one such name pool (or none), thus we stop searching on the first hit
				if (country->getRules()->getType() == namepool->getCountry())
				{
					return nationality;
				}
				++nationality;
			}
		}
	}

	if (mod->getHireByRegionOdds() > 0 && RNG::percent(mod->getHireByRegionOdds()))
	{
		Region* region = locateRegion(*target);
		if (region)
		{
			// build a new name pool collection, filtered by the region
			std::vector<std::pair<SoldierNamePool*, int> > filteredNames;
			int totalFilteredNamePoolWeight = 0;
			int nationality = 0;
			for (auto* namepool : rule->getNames())
			{
				if (region->getRules()->getType() == namepool->getRegion())
				{
					filteredNames.push_back(std::make_pair(namepool, nationality));
					totalFilteredNamePoolWeight += namepool->getGlobalWeight();
				}
				++nationality;
			}

			// the modder wants to have regional name pools, but didn't provide any, sigh
			if (totalFilteredNamePoolWeight < 1)
			{
				return -1; // let's just ignore the modder's unfulfillable wish
			}

			// select the nationality from the filtered pool, by weight
			int tmp = RNG::generate(1, totalFilteredNamePoolWeight);
			for (const auto& namepoolPair : filteredNames)
			{
				if (tmp <= namepoolPair.first->getGlobalWeight())
				{
					return namepoolPair.second;
				}
				tmp -= namepoolPair.first->getGlobalWeight();
			}
		}
	}

	return -1;
}

/*
 * @return the month counter.
 */
int SavedGame::getMonthsPassed() const
{
	return _monthsPassed;
}

/*
 * @return the GraphRegionToggles.
 */
const std::string &SavedGame::getGraphRegionToggles() const
{
	return _graphRegionToggles;
}

/*
 * @return the GraphCountryToggles.
 */
const std::string &SavedGame::getGraphCountryToggles() const
{
	return _graphCountryToggles;
}

/*
 * @return the GraphFinanceToggles.
 */
const std::string &SavedGame::getGraphFinanceToggles() const
{
	return _graphFinanceToggles;
}

/**
 * Sets the GraphRegionToggles.
 * @param value The new value for GraphRegionToggles.
 */
void SavedGame::setGraphRegionToggles(const std::string &value)
{
	_graphRegionToggles = value;
}

/**
 * Sets the GraphCountryToggles.
 * @param value The new value for GraphCountryToggles.
 */
void SavedGame::setGraphCountryToggles(const std::string &value)
{
	_graphCountryToggles = value;
}

/**
 * Sets the GraphFinanceToggles.
 * @param value The new value for GraphFinanceToggles.
 */
void SavedGame::setGraphFinanceToggles(const std::string &value)
{
	_graphFinanceToggles = value;
}

/*
 * Increment the month counter.
 */
void SavedGame::addMonth()
{
	++_monthsPassed;

	_monthlyPurchaseLimitLog.clear();
}

/*
 * marks a research topic as having already come up as "we can now research"
 * @param research is the project we want to add to the vector
 */
void SavedGame::addPoppedResearch(const RuleResearch* research)
{
	if (!wasResearchPopped(research))
		_poppedResearch.push_back(research);
}

/*
 * checks if an unresearched topic has previously been popped up.
 * @param research is the project we are checking for
 * @return whether or not it has been popped up.
 */
bool SavedGame::wasResearchPopped(const RuleResearch* research)
{
	return (std::find(_poppedResearch.begin(), _poppedResearch.end(), research) != _poppedResearch.end());
}

/*
 * checks for and removes a research project from the "has been popped up" array
 * @param research is the project we are checking for and removing, if necessary.
 */
void SavedGame::removePoppedResearch(const RuleResearch* research)
{
	auto r = std::find(_poppedResearch.begin(), _poppedResearch.end(), research);
	if (r != _poppedResearch.end())
	{
		_poppedResearch.erase(r);
	}
}

/*
 * remembers that this event has been generated
 * @param event is the event we want to remember
 */
void SavedGame::addGeneratedEvent(const RuleEvent* event)
{
	_generatedEvents[event->getName()] += 1;
}

/*
 * checks if an event has been generated previously
 * @param eventName is the event we are checking for
 * @return whether or not it has been generated previously
 */
bool SavedGame::wasEventGenerated(const std::string& eventName)
{
	return (_generatedEvents.find(eventName) != _generatedEvents.end());
}

/**
 * Returns the list of dead soldiers.
 * @return Pointer to soldier list.
 */
std::vector<Soldier*> *SavedGame::getDeadSoldiers()
{
	return &_deadSoldiers;
}

/**
 * Calculates and returns a list of all active soldiers.
 * @return All active soldiers.
*/
std::vector<Soldier*> SavedGame::getAllActiveSoldiers() const
{
	std::vector<Soldier*> soldiers;
	for (auto* xbase : _bases)
	{
		std::vector<Soldier*> baseSoldiers = *xbase->getSoldiers();
		soldiers.insert(soldiers.end(), baseSoldiers.begin(), baseSoldiers.end());

		for (auto* transfer : *xbase->getTransfers())
		{
			if (transfer->getType() == TRANSFER_SOLDIER)
			{
				soldiers.push_back(transfer->getSoldier());
			}
		}
	}

	return soldiers;
}

/**
 * Sets the last selected armor.
 * @param value The new value for last selected armor - Armor type string.
 */

void SavedGame::setLastSelectedArmor(const std::string &value)
{
	_lastselectedArmor = value;
}

/**
 * Gets the last selected armor
 * @return last used armor type string
 */
std::string SavedGame::getLastSelectedArmor() const
{
	return _lastselectedArmor;
}

/**
* Returns the global equipment layout at specified index.
* @return Pointer to the EquipmentLayoutItem list.
*/
std::vector<EquipmentLayoutItem*> *SavedGame::getGlobalEquipmentLayout(int index)
{
	return &_globalEquipmentLayout[index];
}

/**
* Returns the name of a global equipment layout at specified index.
* @return A name.
*/
const std::string &SavedGame::getGlobalEquipmentLayoutName(int index) const
{
	return _globalEquipmentLayoutName[index];
}

/**
* Sets the name of a global equipment layout at specified index.
* @param index Array index.
* @param name New name.
*/
void SavedGame::setGlobalEquipmentLayoutName(int index, const std::string &name)
{
	_globalEquipmentLayoutName[index] = name;
}

/**
 * Returns the armor type of a global equipment layout at specified index.
 * @return Armor type.
 */
const std::string& SavedGame::getGlobalEquipmentLayoutArmor(int index) const
{
	return _globalEquipmentLayoutArmor[index];
}

/**
 * Sets the armor type of a global equipment layout at specified index.
 * @param index Array index.
 * @param armorType New armor type.
 */
void SavedGame::setGlobalEquipmentLayoutArmor(int index, const std::string& armorType)
{
	_globalEquipmentLayoutArmor[index] = armorType;
}

/**
* Returns the global craft loadout at specified index.
* @return Pointer to the ItemContainer list.
*/
ItemContainer *SavedGame::getGlobalCraftLoadout(int index)
{
	return _globalCraftLoadout[index];
}

/**
* Returns the name of a global craft loadout at specified index.
* @return A name.
*/
const std::string &SavedGame::getGlobalCraftLoadoutName(int index) const
{
	return _globalCraftLoadoutName[index];
}

/**
* Sets the name of a global craft loadout at specified index.
* @param index Array index.
* @param name New name.
*/
void SavedGame::setGlobalCraftLoadoutName(int index, const std::string &name)
{
	_globalCraftLoadoutName[index] = name;
}

/**
 * Returns the list of mission statistics.
 * @return Pointer to statistics list.
 */
std::vector<MissionStatistics*> *SavedGame::getMissionStatistics()
{
	return &_missionStatistics;
}

/**
* Adds a UFO to the ignore list.
* @param ufoId Ufo ID.
*/
void SavedGame::addUfoToIgnoreList(int ufoId)
{
	if (ufoId != 0)
	{
		_ignoredUfos.insert(ufoId);
	}
}

/**
* Checks if a UFO is on the ignore list.
* @param ufoId Ufo ID.
*/
bool SavedGame::isUfoOnIgnoreList(int ufoId)
{
	return _ignoredUfos.find(ufoId) != _ignoredUfos.end();
}

// one co-op log line per SavedGame::killSoldier call - the soldier and its owner, the base
// roster it was removed from (or none), the cause and the battle turn/side. OXCE erases a dead soldier from its
// base silently. Logging only: reads its arguments, writes nothing.
static void coopLogKillSoldier(const Soldier* soldier, const Base* base, int baseIndex, bool resetArmor, const BattleUnitKills* cause, const SavedBattleGame* battle)
{
	std::ostringstream ss;
	ss << "[coop-roster] killSoldier: soldier " << (soldier ? soldier->getId() : -1) << " '" << (soldier ? soldier->getName() : std::string())
	   << "' owner " << (soldier ? soldier->getOwnerPlayerId() : -1);
	if (base)
		ss << " removed from base " << baseIndex << " '" << base->getName() << "' (coopBase " << (base->_isForeignBase ? 1 : 0) << ")";
	else
		ss << " is on no base roster - nothing removed";
	ss << "; resetArmor " << (resetArmor ? 1 : 0);
	if (cause)
		ss << "; cause kill: killer '" << (!cause->type.empty() ? cause->type : cause->name) << "' faction " << (int)cause->faction
		   << " weapon " << cause->weapon << " ammo " << cause->weaponAmmo;
	else
		ss << "; cause none (missing in action, debriefing re-check or craft lost)";
	if (battle)
		ss << "; battle turn " << battle->getTurn() << " side " << (int)battle->getSide();
	else
		ss << "; battle none";
	Log(LOG_INFO) << ss.str();
}

/**
 * Registers a soldier's death in the memorial.
 * @param soldier Pointer to dead soldier.
 * @param cause Pointer to cause of death, NULL if missing in action.
 */
std::vector<Soldier*>::iterator SavedGame::killSoldier(bool resetArmor, Soldier *soldier, BattleUnitKills *cause)
{
	if (resetArmor)
	{
		// OXCE: soldiers are buried in their default armor (...nicer stats in the Memorial GUI; no free armor if resurrected)
		soldier->setArmor(soldier->getRules()->getDefaultArmor());
		soldier->setReplacedArmor(0);
		soldier->setTransformedArmor(0);
	}
	else
	{
		// IMPORTANT: don't change the geoscape armor during the ongoing battle!
		// battlescape armor would reset to geoscape armor after save and reload
	}

	std::vector<Soldier*>::iterator soldierIt;
	for (auto* xbase : _bases)
	{
		for (soldierIt = xbase->getSoldiers()->begin(); soldierIt != xbase->getSoldiers()->end(); ++soldierIt)
		{
			if ((*soldierIt) == soldier)
			{
				soldier->die(new SoldierDeath(*_time, cause));
				_deadSoldiers.push_back(soldier);
				if (connectionTCP::getCoopStatic() || isCoopSave())
					coopLogKillSoldier(soldier, xbase, (int)(std::find(_bases.begin(), _bases.end(), xbase) - _bases.begin()), resetArmor, cause, _battleGame);
				return xbase->getSoldiers()->erase(soldierIt);
			}
		}
	}
	if (connectionTCP::getCoopStatic() || isCoopSave())
		coopLogKillSoldier(soldier, nullptr, -1, resetArmor, cause, _battleGame);
	return soldierIt;
}

/**
 * enables/disables autosell for an item type
 */
void SavedGame::setAutosell(const RuleItem *itype, const bool enabled)
{
	if (enabled)
	{
		_autosales.insert(itype);
	}
	else
	{
		_autosales.erase(itype);
	}
}
/**
 * get autosell state for an item type
 */
bool SavedGame::getAutosell(const RuleItem *itype) const
{
	if (!Options::oxceAutoSell)
	{
		return false;
	}
	return _autosales.find(itype) != _autosales.end();
}

/**
 * Removes all soldiers from a given craft.
 */
void SavedGame::removeAllSoldiersFromXcomCraft(Craft *craft)
{
	for (auto* xbase : _bases)
	{
		for (auto* soldier : *xbase->getSoldiers())
		{
			if (soldier->getCraft() == craft)
			{
				soldier->setCraft(0);
			}
		}
	}
}

/**
 * Stop hunting the given xcom craft.
 */
void SavedGame::stopHuntingXcomCraft(Craft *target)
{
	for (auto* ufo : _ufos)
	{
		ufo->resetOriginalDestination(target);
	}
}

/**
 * Stop hunting all xcom craft from a given xcom base.
 */
void SavedGame::stopHuntingXcomCrafts(Base *base)
{
	for (auto* xcraft : *base->getCrafts())
	{
		for (auto* ufo : _ufos)
		{
			ufo->resetOriginalDestination(xcraft);
		}
	}
}

/**
 * Should all xcom soldiers have completely empty starting inventory when doing base equipment?
 */
bool SavedGame::getDisableSoldierEquipment() const
{
	return _disableSoldierEquipment;
}

/**
 * Sets the corresponding flag.
 */
void SavedGame::setDisableSoldierEquipment(bool disableSoldierEquipment)
{
	_disableSoldierEquipment = disableSoldierEquipment;
}

/**
 * Is the mana feature already unlocked?
 */
bool SavedGame::isManaUnlocked(Mod *mod) const
{
	if (!mod->getManaUnlockResearch() || isResearched(mod->getManaUnlockResearch()))
	{
		return true;
	}
	return false;
}

/**
 * Gets the current score based on research score and xcom/alien activity in regions.
 */
/*
int SavedGame::getCurrentScore(int monthsPassed) const
{
	size_t invertedEntry = _funds.size() - 1;
	int scoreTotal = _researchScores.at(invertedEntry);
	if (monthsPassed > 1)
		scoreTotal += 400;
	for (auto* region : _regions)
	{
		scoreTotal += region->getActivityXcom().at(invertedEntry) - region->getActivityAlien().at(invertedEntry);
	}
	return scoreTotal;
}
*/

/**
 * Gets the current score based on research score and xcom/alien activity in regions.
 */
int SavedGame::getCurrentScore(int monthsPassed) const
{
	if (_funds.empty())
		return 0;

	size_t invertedEntry = _funds.size() - 1;

	if (_researchScores.size() <= invertedEntry)
		return 0;

	int scoreTotal = _researchScores[invertedEntry];

	if (monthsPassed > 1)
		scoreTotal += 400;

	for (auto* region : _regions)
	{
		const auto& xcom = region->getActivityXcom();
		const auto& alien = region->getActivityAlien();

		if (xcom.size() <= invertedEntry || alien.size() <= invertedEntry)
			continue;

		scoreTotal += xcom[invertedEntry] - alien[invertedEntry];
	}

	return scoreTotal;
}

/**
 * Clear links for the given alien base. Use this before deleting the alien base.
 */
void SavedGame::clearLinksForAlienBase(AlienBase* alienBase, const Mod* mod)
{
	// Take care to remove supply missions for this base.
	for (auto* am : _activeMissions)
	{
		if (am->getAlienBase() == alienBase)
		{
			am->setAlienBase(0);

			// if this is an Earth-based operation, losing the base means mission cannot continue anymore
			if (am->getRules().getOperationType() != AMOT_SPACE)
			{
				am->setInterrupted(true);
			}
		}
	}
	// If there was a pact with this base, cancel it?
	if (mod->getAllowCountriesToCancelAlienPact() && !alienBase->getPactCountry().empty())
	{
		for (auto* country : _countries)
		{
			if (country->getRules()->getType() == alienBase->getPactCountry())
			{
				country->setCancelPact();
				break;
			}
		}
	}
}

/**
 * Delete the given retaliation mission.
 */
void SavedGame::deleteRetaliationMission(AlienMission* am, Base* base)
{
	for (auto iter = _ufos.begin(); iter != _ufos.end();)
	{
		Ufo* ufo = (*iter);
		if (ufo->getMission() == am)
		{
			delete ufo;
			iter = _ufos.erase(iter);
		}
		else
		{
			++iter;
		}
	}
	for (auto iter = _activeMissions.begin(); iter != _activeMissions.end(); ++iter)
	{
		AlienMission* alienMission = (*iter);
		if (alienMission == am)
		{
			delete alienMission;
			_activeMissions.erase(iter);
			break;
		}
	}
	if (base)
	{
		base->setRetaliationMission(nullptr);
	}
}

/**
 * Spawn a Geoscape event from the event rules.
 * @return True if successful.
 */
bool SavedGame::spawnEvent(const RuleEvent* eventRules, const std::string& ownerPlayerName)
{
	if (!eventRules)
	{
		return false;
	}

	GeoscapeEvent* newEvent = new GeoscapeEvent(*eventRules);
	newEvent->setOwnerPlayerName(ownerPlayerName);
	int minutes = (eventRules->getTimer() + (RNG::generate(0, eventRules->getTimerRandom()))) / 30 * 30;
	if (minutes < 60) minutes = 60; // just in case
	newEvent->setSpawnCountdown(minutes);
	_geoscapeEvents.push_back(newEvent);

	// Faction events with identical rule IDs must remain independently available
	// to each faction. Common and same-faction campaigns retain vanilla history.
	if (isSeparateCoopCampaign()
		&& !ownerPlayerName.empty() && _separateCampaign.haveDifferentFactions())
		_separateCampaign.addGeneratedEvent(ownerPlayerName, eventRules->getName());
	else
		addGeneratedEvent(eventRules);

	if (Options::oxceGeoscapeDebugLogMaxEntries > 0)
	{
		std::ostringstream ss;
		ss << "gameTime: " << _time->getFullString();
		ss << " eventSpawn: " << newEvent->getRules().getName();
		ss << " days/hours: " << (minutes / 60) / 24 << "/" << (minutes / 60) % 24;
		_geoscapeDebugLog.push_back(ss.str());
	}

	return true;
}

/**
 * Checks if an instant Geoscape event can be spawned.
 */
bool SavedGame::canSpawnInstantEvent(const RuleEvent* eventRules, const std::string& ownerPlayerName)
{
	if (!eventRules)
	{
		return false;
	}

	bool interrupted = false;
	if (eventRules->getInterruptResearch())
	{
		SeparateResearchScope researchScope(this, ownerPlayerName);
		if (ownerPlayerName.empty() && usesSeparatePrivateResearch()
			? isResearchedByAnyPlayer(eventRules->getInterruptResearch())
			: isResearched(eventRules->getInterruptResearch(), false))
		{
			interrupted = true;
		}
	}

	if (!interrupted)
	{
		addGeneratedEvent(eventRules);
		return true;
	}

	return false;
}

/**
 * Handles research unlocked by successful/failed missions and despawned mission sites.
 * 1. Adds the research topic to finished research list. Silently.
 * 2. Adds also getOneFree bonus and possible lookup(s). Also silently.
 * 3. Handles alien mission interruption.
 */
bool SavedGame::handleResearchUnlockedByMissions(const RuleResearch* research, const Mod* mod, const AlienDeployment* deployment, const RuleResearch** bonusOut,
	const std::string& ownerPlayerName, const RuleResearch* const* forcedBonus)
{
	if (!research)
	{
		return false;
	}
	if (_bases.empty())
	{
		return false; // all bases lost, game over
	}
	Base* base = getCoopHqBase(); // coop: a mission topic's cascade runs at the first own base, never a partner's base copy

	// Private Separate research: the topics belong to the mission owner (every
	// player when the mission has no owner). addFinishedResearch credits the
	// owner of the base it is given, so use one base per receiving player.
	std::vector<Base*> researchBases{ base };
	if (usesSeparatePrivateResearch())
	{
		researchBases.clear();
		for (const std::string& player : _coopPlayers)
		{
			if (!ownerPlayerName.empty() && player != ownerPlayerName)
				continue;
			for (Base* candidate : _bases)
				if (candidate && candidate->isOwnedByPlayer(player))
				{
					researchBases.push_back(candidate);
					break;
				}
		}
		if (researchBases.empty())
			return false; // the owner has no base left
		base = researchBases.front();
	}
	SeparateResearchScope researchScope(this, base->getOwnerPlayerName());
	auto addFinishedResearchForOwners = [&](const RuleResearch* topic)
	{
		for (Base* researchBase : researchBases)
			addFinishedResearch(topic, mod, researchBase, true);
	};

	auto addResearchDiaryEntryForMission = [&](const RuleResearch* discoveredResearch, DiscoverySourceType sourceType, const AlienDeployment* sourceMission, const RuleResearch* sourceResearch)
	{
		if (!isResearched(discoveredResearch, false) && !isResearchRuleStatusDisabled(discoveredResearch->getName()))
		{
			ResearchDiaryEntry* entry = new ResearchDiaryEntry(discoveredResearch);
			entry->setDate(_time);
			entry->source.type = sourceType;
			if (sourceType == DiscoverySourceType::MISSION)
			{
				entry->source.mission = sourceMission;
				entry->source.name = sourceMission->getType();
			}
			else // sourceType == DiscoverySourceType::FREE_FROM
			{
				entry->source.research = sourceResearch;
				entry->source.name = sourceResearch->getName();
			}
			addResearchDiaryEntry(entry);
		}
	};

	std::vector<const RuleResearch*> researchVec;
	researchVec.push_back(research);
	addResearchDiaryEntryForMission(research, DiscoverySourceType::MISSION, deployment, nullptr);
	addFinishedResearchForOwners(research);
	if (research->getLookup())
	{
		researchVec.push_back(research->getLookup());
		addResearchDiaryEntryForMission(researchVec.back(), DiscoverySourceType::MISSION, deployment, nullptr);
		addFinishedResearchForOwners(researchVec.back());
	}

	if (auto* bonus = forcedBonus ? *forcedBonus : selectGetOneFree(research, base))
	{
		if (bonusOut)
			*bonusOut = bonus; // coop: research sync mirrors the same bonus
		researchVec.push_back(bonus);
		addResearchDiaryEntryForMission(bonus, DiscoverySourceType::FREE_FROM, nullptr, research);
		addFinishedResearchForOwners(bonus);
		if (bonus->getLookup())
		{
			researchVec.push_back(bonus->getLookup());
			addResearchDiaryEntryForMission(researchVec.back(), DiscoverySourceType::FREE_FROM, nullptr, research);
			addFinishedResearchForOwners(researchVec.back());
		}
	}

	// check and interrupt alien missions if necessary (based on unlocked research)
	for (auto* am : _activeMissions)
	{
		const auto& interruptResearchName = am->getRules().getInterruptResearch();
		if (!interruptResearchName.empty())
		{
			auto* interruptResearch = mod->getResearch(interruptResearchName, true);
			if (std::find(researchVec.begin(), researchVec.end(), interruptResearch) != researchVec.end())
			{
				am->setInterrupted(true);
			}
		}
	}

	return true;
}

/**
 * Handles research side effects for primary research sources.
 */
void SavedGame::handlePrimaryResearchSideEffects(const std::vector<const RuleResearch*> &topicsToCheck, const Mod* mod, Base* base, bool spawnItems)
{
	const std::string researchOwner = (base && isSeparateCoopCampaign()
		&& !_separateCampaign.isResearchSharingEnabled())
		? base->getOwnerPlayerName() : std::string();
	const bool playerScoped = !researchOwner.empty();
	SeparateResearchScope researchScope(this, researchOwner);
	auto researched = [&](const RuleResearch* topic)
	{
		return playerScoped ? isResearchedForPlayer(topic->getName(), researchOwner, false)
			: isResearched(topic, false);
	};
	auto hasRemainingGetOneFree = [&](const RuleResearch* topic)
	{
		for (const RuleResearch* free : topic->getGetOneFree())
			if (free && !isResearchRuleStatusDisabled(free->getName()) && !researched(free))
				return true;
		for (const auto& group : topic->getGetOneFreeProtected())
			if (group.first && researched(group.first))
				for (const RuleResearch* free : group.second)
					if (free && !isResearchRuleStatusDisabled(free->getName()) && !researched(free))
						return true;
		return false;
	};
	auto hasRemainingProtectedUnlock = [&](const RuleResearch* topic)
	{
		for (const RuleResearch* unlock : topic->getUnlocked())
			if (unlock && !unlock->getRequirements().empty()
				&& !isResearchRuleStatusDisabled(unlock->getName()) && !researched(unlock))
				return true;
		return false;
	};

	for (auto* myResearchRule : topicsToCheck)
	{
		// 3j. now iterate through all the bases and remove this project from their labs (unless it can still yield more stuff!)
		for (Base* otherBase : _bases)
		{
			// A private Separate discovery must never cancel the same project in
			// another player's laboratory. Both bases live in one authoritative
			// world, so the original campaign-wide loop needs an ownership fence.
			if (playerScoped && !otherBase->isOwnedByPlayer(researchOwner))
				continue;
			for (ResearchProject* otherProject : otherBase->getResearch())
			{
				if (myResearchRule == otherProject->getRules())
				{
					if (playerScoped ? hasRemainingGetOneFree(myResearchRule)
						: hasUndiscoveredGetOneFree(myResearchRule, true))
					{
						// This research topic still has some more undiscovered non-disabled and *AVAILABLE* "getOneFree" topics, keep it!
					}
					else if (playerScoped ? hasRemainingProtectedUnlock(myResearchRule)
						: hasUndiscoveredProtectedUnlock(myResearchRule))
					{
						// This research topic still has one or more undiscovered non-disabled "protected unlocks", keep it!
					}
					else
					{
						// This topic can't give you anything else anymore, remove it!
						otherBase->removeResearch(otherProject);
						break;
					}
				}
			}
		}
		// 3k. handle spawned items (coop: not for a peer's mirrored discovery - the
		// item goes only to the player who did the research)
		RuleItem* spawnedItem = spawnItems ? mod->getItem(myResearchRule->getSpawnedItem()) : nullptr;
		if (spawnedItem)
		{
			Transfer* t = new Transfer(1);
			t->setOwnerPlayerName(researchOwner);
			t->setItems(spawnedItem, std::max(1, myResearchRule->getSpawnedItemCount()));
			base->getTransfers()->push_back(t);
		}
		for (const auto& spawnedItemName2 : myResearchRule->getSpawnedItemList())
		{
			RuleItem* spawnedItem2 = spawnItems ? mod->getItem(spawnedItemName2) : nullptr;
			if (spawnedItem2)
			{
				Transfer* t = new Transfer(1);
				t->setOwnerPlayerName(researchOwner);
				t->setItems(spawnedItem2);
				base->getTransfers()->push_back(t);
			}
		}
		// 3l. handle spawned events
		RuleEvent* spawnedEventRule = mod->getEvent(myResearchRule->getSpawnedEvent());
		// coop SEPARATE, shared research: the event has no owner; its rewards go to the player whose base finished it
		if (spawnEvent(spawnedEventRule, researchOwner) && !playerScoped && base && isSeparateCoopCampaign())
			_geoscapeEvents.back()->setRewardPlayerName(base->getOwnerPlayerName());
		// try also the weighted list of events, it's the modder's responsibility to use only one or the other
		{
			const std::string choice = myResearchRule->chooseEvent();
			if (!choice.empty())
			{
				RuleEvent* eventToSpawn = mod->getEvent(choice, false);
				// coop: the same owner and reward player as the single spawned event above
				if (eventToSpawn && spawnEvent(eventToSpawn, researchOwner) && !playerScoped && base && isSeparateCoopCampaign())
					_geoscapeEvents.back()->setRewardPlayerName(base->getOwnerPlayerName());
			}
		}
		// 3m. handle counters
		for (auto& inc : myResearchRule->getIncreaseCounter())
		{
			increaseCustomCounter(inc);
		}
		for (auto& dec : myResearchRule->getDecreaseCounter())
		{
			decreaseCustomCounter(dec);
		}
	}
}

////////////////////////////////////////////////////////////
//					Script binding
////////////////////////////////////////////////////////////

namespace
{

void getRandomScript(SavedGame* sg, RNG::RandomState*& r)
{
	if (sg)
	{
		r = &RNG::globalRandomState();
	}
	else
	{
		r = nullptr;
	}
}

void getTimeScript(const SavedGame* sg, const GameTime*& r)
{
	if (sg)
	{
		r = sg->getTime();
	}
	else
	{
		r = nullptr;
	}
}

void randomChanceScript(RNG::RandomState* rs, int& val)
{
	if (rs)
	{
		val = rs->generate(0, 99) < val;
	}
	else
	{
		val = 0;
	}
}

void randomRangeScript(RNG::RandomState* rs, int& val, int min, int max)
{
	if (rs && max >= min)
	{
		val = rs->generate(min, max);
	}
	else
	{
		val = 0;
	}
}

void randomRangeSymmetricScript(RNG::RandomState* rs, int& val, int max)
{
	if (rs && max >= 0)
	{
		val = rs->generate(-max, max);
	}
	else
	{
		val = 0;
	}
}

void difficultyLevelScript(const SavedGame* sg, int& val)
{
	if (sg)
	{
		val = sg->getDifficulty();
	}
	else
	{
		val = 0;
	}
}

void getDaysPastEpochScript(const GameTime* p, int& val)
{
	if (p)
	{
		std::tm time = {  };
		time.tm_year = p->getYear() - 1900;
		time.tm_mon = p->getMonth() - 1;
		time.tm_mday = p->getDay();
		time.tm_hour = p->getHour();
		time.tm_min = p->getMinute();
		time.tm_sec = p->getSecond();
		val = (int)(std::mktime(&time) / (60 * 60 * 24));
	}
	else
	{
		val = 0;
	}
}

void getSecondsPastMidnightScript(const GameTime* p, int& val)
{
	if (p)
	{
		val = p->getSecond() +
			60 * p->getMinute() +
			60 * 60 * p->getHour();
	}
	else
	{
		val = 0;
	}
}

std::string debugDisplayScript(const RNG::RandomState* p)
{
	if (p)
	{
		std::string s;
		s += "RandomState";
		s += "(seed: \"";
		s += std::to_string(p->getSeed());
		s += "\")";
		return s;
	}
	else
	{
		return "null";
	}
}

std::string debugDisplayScript(const GameTime* p)
{
	if (p)
	{
		auto zeroPrefix = [](int i)
		{
			if (i < 10)
			{
				return "0" + std::to_string(i);
			}
			else
			{
				return std::to_string(i);
			}
		};

		std::string s;
		s += "Time";
		s += "(\"";
		s += std::to_string(p->getYear());
		s += "-";
		s += zeroPrefix(p->getMonth());
		s += "-";
		s += zeroPrefix(p->getDay());
		s += " ";
		s += zeroPrefix(p->getHour());
		s += ":";
		s += zeroPrefix(p->getMinute());
		s += ":";
		s += zeroPrefix(p->getSecond());
		s += "\")";
		return s;
	}
	else
	{
		return "null";
	}
}

void isResearchedScript(const SavedGame* sg, int& val, const RuleResearch* name)
{
	if (sg)
	{
		// coop: in a co-op battle with separate research a battle script run
		// for a unit (CoopScriptOwner) answers from that unit's owner's research; -1 = not routed (vanilla below).
		const int coopRouted = coopScriptIsResearched(sg, name);
		if (coopRouted >= 0)
		{
			val = coopRouted;
			return;
		}
		if (sg->isResearched(name, false))
		{
			val = 1;
			return;
		}
	}
	val = 0;
}

bool filterCountryConstScript(const SavedGame*, const Country*)
{
	return true;
}

bool filterCountryScript(SavedGame*, Country*)
{
	return true;
}

std::string debugDisplayScript(const SavedGame* p)
{
	if (p)
	{
		std::string s;
		s += SavedGame::ScriptName;
		s += "(fileName: \"";
		s += p->getName();
		s += "\" time: ";
		s += debugDisplayScript(p->getTime());
		s += ")";
		return s;
	}
	else
	{
		return "null";
	}
}

}

/**
 * Register SavedGame in script parser.
 * @param parser Script parser.
 */
void SavedGame::ScriptRegister(ScriptParserBase* parser)
{
	parser->registerPointerType<Country>();

	{
		const auto name = std::string{ "RandomState" };
		parser->registerRawPointerType<RNG::RandomState>(name);
		Bind<RNG::RandomState> rs = { parser, name };

		rs.add<&randomChanceScript>("randomChance", "Change value from range 0-100 to 0-1 based on probability");
		rs.add<&randomRangeScript>("randomRange", "Return random value from defined range");
		rs.add<&randomRangeSymmetricScript>("randomRangeSymmetric", "Return random value from negative to positive of given max value");

		rs.addDebugDisplay<&debugDisplayScript>();
	}

	{
		const auto name = std::string{ "Time" };
		parser->registerRawPointerType<GameTime>(name);
		Bind<GameTime> t = { parser, name };

		t.add<&GameTime::getSecond>("getSecond");
		t.add<&GameTime::getMinute>("getMinute");
		t.add<&GameTime::getHour>("getHour");
		t.add<&GameTime::getDay>("getDay");
		t.add<&GameTime::getMonth>("getMonth");
		t.add<&GameTime::getYear>("getYear");
		t.add<&getDaysPastEpochScript>("getDaysPastEpoch", "Days past 1970-01-01");
		t.add<&getSecondsPastMidnightScript>("getSecondsPastMidnight", "Seconds past 00:00");

		t.addDebugDisplay<&debugDisplayScript>();
	}

	Bind<SavedGame> sgg = { parser };

	sgg.add<&getTimeScript>("getTime", "Get global time that is Greenwich Mean Time");
	sgg.add<&getRandomScript>("getRandomState");

	sgg.add<&difficultyLevelScript>("difficultyLevel", "Get difficulty level");
	sgg.add<&SavedGame::getMonthsPassed>("getMonthsPassed", "Number of months passed from start");
	sgg.add<&SavedGame::getDaysPassed>("getDaysPassed", "Number of days passed from start");

	sgg.addList<&filterCountryConstScript, &SavedGame::_countries>("getCountries");
	sgg.addList<&filterCountryScript, &SavedGame::_countries>("getCountries");

	sgg.add<&isResearchedScript>("isResearched");

	sgg.addScriptValue<&SavedGame::_scriptValues>();

	sgg.addDebugDisplay<&debugDisplayScript>();
}

}
