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
 * along with OpenXcom.  If not, see <http://www.gnu.org/licenses/>.
 */
#include <map>
#include <vector>
#include <set>
#include <string>
#include <time.h>
#include <stdint.h>
#include "GameTime.h"
#include "../Mod/RuleAlienMission.h"
#include "../Mod/RuleEvent.h"
#include "../Savegame/Craft.h"
#include "../Mod/RuleManufacture.h"
#include "../Mod/RuleBaseFacility.h"
#include "../Mod/RuleCraft.h"
#include "../Engine/Script.h"
#include "ResearchDiary.h"
#include "../CoopMod/SeparateEcon.h"
#include "../CoopMod/CoopHotseat.h"
#include "../CoopMod/CoopSide.h"

namespace OpenXcom
{

class Mod;
class GameTime;
class Country;
class Base;
class Region;
class Ufo;
class Waypoint;
class SavedBattleGame;
class TextList;
class Language;
class RuleResearch;
class ResearchProject;
class Soldier;
class RuleManufacture;
class RuleItem;
class ArticleDefinition;
class MissionSite;
class AlienBase;
class AlienStrategy;
class AlienMission;
class GeoscapeEvent;
class Target;
class Soldier;
class Craft;
class EquipmentLayoutItem;
class ItemContainer;
class RuleSoldierTransformation;
class AlienRace;
struct MissionStatistics;
struct BattleUnitKills;

/**
 * Enumerator containing all the possible game difficulties.
 */
enum GameDifficulty : int { DIFF_BEGINNER = 0, DIFF_EXPERIENCED, DIFF_VETERAN, DIFF_GENIUS, DIFF_SUPERHUMAN };

/**
 * Enumerator for the various save types.
 */
enum SaveType { SAVE_DEFAULT, SAVE_INSTA, SAVE_QUICK, SAVE_AUTO_GEOSCAPE, SAVE_AUTO_BATTLESCAPE, SAVE_IRONMAN, SAVE_IRONMAN_END };

/**
 * Enumerator for the current game ending.
 */
enum GameEnding { END_NONE, END_WIN, END_LOSE };

/**
 * Co-op campaign economy model, chosen at campaign creation and immutable
 * afterwards. Separate = today's two mirrored economies; Shared =
 * one host-authoritative shared world. Serialized as int key coopCampaignType.
 */
enum class CoopCampaignType : int { Separate = 0, Shared = 1 };

/**
 * Container for savegame info displayed on listings.
 */
struct SaveInfo
{
	std::string fileName;
	std::string displayName;
	time_t timestamp;
	std::string isoDate, isoTime;
	std::string details;
	std::vector<std::string> mods;
	bool reserved;
	bool coop = false;
};

struct ModInfoCoop
{
	std::string modName;
	std::string modRequired;
	bool reserved;
};

struct ServerInfo
{
	std::string id;
	std::string name;
	std::string player;
	uint32_t maxPlayers;
	uint32_t currentPlayers;
	std::string region;
	bool reserved;
	bool isUDP;
	std::string passwordRequired;
	bool isLanDiscovery;
	std::string lanHost;
	uint16_t lanPort;
	std::string modHash;
	bool added;
	bool isCampaign;
	int savedIndex; // an added server's place in servers.json
};

struct playerInfo
{
	int id;
	std::string name;
	std::string latency;
	bool reserved;
	std::string team; // 0 = xcom, 1 = alien
	std::string details; // stats
};

/**
 * The game data that gets written to disk when the game is saved.
 * A saved game holds all the variable info in a game like funds,
 * game time, current bases and contents, world activities, score, etc.
 */
class SavedGame
{
public:
	Country *debugCountry = nullptr;
	Region *debugRegion = nullptr;
	int debugType = 0;
	size_t debugZone = 0;
	size_t debugArea = 0;

	/// Name of class used in script.
	static constexpr const char *ScriptName = "GeoscapeGame";
	/// Register all useful function used by script.
	static void ScriptRegister(ScriptParserBase* parser);


	static const int MAX_EQUIPMENT_LAYOUT_TEMPLATES = 50;
	static const int MAX_CRAFT_LOADOUT_TEMPLATES = 10;

private:
	std::string _name;
	GameDifficulty _difficulty;
	GameEnding _end;
	bool _ironman;
	// coop campaign markers: set at campaign start, immutable afterwards.
	// _coop permanently distinguishes co-op campaigns from solo; _coopPlayers
	// is the locked player list (host first).
	bool _coop;
	// coop: the game mode this loaded save was played in (its body's coop_gamemode, read by SavedGame::load); 0 for a world
	// this process created or was served. Never written to a save.
	int _coopLoadedGamemode = 0;
	// coop: the game mode this world is played in, set when it is created, loaded from a file or adopted from the
	// host (0 when unknown). Not a save key of its own: the body's coop_gamemode is written from CoopSide::gamemode().
	int _worldGamemode = 0;
	// coop: the side of every seat of this world, kept only when the game mode above does not say it all (save key coopSides)
	CoopSide::SeatSides _worldSides;
	// coop: what this save says about the local hotseat mode (coopHotseatAdopt)
	CoopHotseatSaved _hotseatSaved;
	bool _coopPlayedHere = false; // not saved
	// SHARED vs SEPARATE economy model; immutable after campaign start.
	CoopCampaignType _campaignType;
	std::vector<std::string> _coopPlayers;
	SeparateEcon::CampaignData _separateCampaign;
	// Transient Monthly Report explanation. The actual reduction is already
	// persisted in each player's funds history, so this display value is not saved.
	std::map<std::string, int64_t> _separatePlayerCosts;
	// Transient command-authority override. Empty means the local seat's wallet;
	// host validation sets this to the command initiator before touching funds.
	std::string _separateFundsContext;
	// Transient research-authority override for private Separate research. Empty
	// means the funds context, then the local seat. Mutable so const research
	// queries can scope it to the player they are evaluating.
	mutable std::string _separateResearchContext;
	GameTime *_time;
	std::vector<std::string> _userNotes;
	std::vector<std::string> _geoscapeDebugLog;
	std::vector<int> _researchScores;
	std::vector<int64_t> _funds, _maintenance, _incomes, _expenditures;
	double _globeLon, _globeLat;
	int _globeZoom;
	std::map<std::string, int> _ids;
	std::vector<Country*> _countries;
	std::vector<Region*> _regions;
	std::vector<Base*> _bases;
	std::vector<Ufo*> _ufos;
	std::vector<Waypoint*> _waypoints;
	std::vector<MissionSite*> _missionSites;
	std::vector<AlienBase*> _alienBases;
	AlienStrategy *_alienStrategy;
	SavedBattleGame *_battleGame;
	std::vector<const RuleResearch*> _discovered;
	std::vector<ResearchDiaryEntry*> _researchDiary;
	std::map<std::string, int> _generatedEvents;
	std::map<std::string, int> _ufopediaRuleStatus;
	std::map<std::string, int> _manufactureRuleStatus;
	std::map<std::string, int> _researchRuleStatus;
	std::map<std::string, int> _monthlyPurchaseLimitLog;
	std::map<std::string, bool> _hiddenPurchaseItemsMap;
	std::map<std::string, RuleCraftDeployment> _customRuleCraftDeployments;
	Base* _previewBase;
	std::vector<AlienMission*> _activeMissions;
	std::vector<GeoscapeEvent*> _geoscapeEvents;
	bool _debug, _warned;
	bool _togglePersonalLight, _toggleNightVision;
	int _toggleBrightness;
	int _monthsPassed;
	int _daysPassed;
	int _vehiclesLost, _craftLostDogfight, _craftLostMission;
	std::string _graphRegionToggles;
	std::string _graphCountryToggles;
	std::string _graphFinanceToggles;
	std::vector<const RuleResearch*> _poppedResearch;
	std::vector<Soldier*> _deadSoldiers;
	size_t _selectedBase;
	std::string _lastselectedArmor; //contains the last selected armor
	std::string _globalEquipmentLayoutName[MAX_EQUIPMENT_LAYOUT_TEMPLATES];
	std::string _globalEquipmentLayoutArmor[MAX_EQUIPMENT_LAYOUT_TEMPLATES];
	std::vector<EquipmentLayoutItem*> _globalEquipmentLayout[MAX_EQUIPMENT_LAYOUT_TEMPLATES];
	std::string _globalCraftLoadoutName[MAX_CRAFT_LOADOUT_TEMPLATES];
	ItemContainer *_globalCraftLoadout[MAX_CRAFT_LOADOUT_TEMPLATES];
	std::vector<MissionStatistics*> _missionStatistics;
	std::set<int> _ignoredUfos;
	std::set<const RuleItem *> _autosales;
	bool _disableSoldierEquipment;
	bool _alienContainmentChecked;
	ScriptValues<SavedGame> _scriptValues;

	static SaveInfo getSaveInfo(const std::string &file, Language *lang);
  public:
	// coop
	void setMonthsPassed(int months);
	void setDaysPassed(int days);
	static const std::string AUTOSAVE_GEOSCAPE, AUTOSAVE_BATTLESCAPE, QUICKSAVE;
	/// Creates a new saved game.
	SavedGame();
	/// Cleans up the saved game.
	~SavedGame();
	/// Sanitizes a mod name in a save.
	static std::string sanitizeModName(const std::string &name);
	/// Gets list of saves in the user directory.
	static std::vector<SaveInfo> getList(Language *lang, bool autoquick);
	void loadCoopSaveFromMemory(const std::string& filename, Mod* mod, Language* lang, const std::string& key);
	/// Loads a saved game from YAML.
	void load(const std::string &filename, Mod *mod, Language *lang);
	void loadTemplates(const YAML::YamlNodeReader& reader, const Mod* mod);
	/// Empties every saved soldier layout and craft loadout slot.
	void clearTemplates();
	/// Replaces every saved soldier layout and craft loadout slot with a copy
	/// of @a other's.
	void copyTemplatesFrom(const SavedGame& other);
	/// Replaces every saved soldier layout and craft loadout slot with a
	/// player's profile set.
	void setTemplates(const SeparateEcon::EquipmentTemplates& templates, const Mod* mod);
	void loadUfopediaRuleStatus(const YAML::YamlNodeReader& reader);
	/// Saves a saved game to YAML.
	void saveCoopToMemory(const std::string& filename, Mod* mod, const std::string& key) const;
	void save(const std::string &filename, Mod *mod) const;
	/// Gets the game name.
	std::string getName() const;
	/// Sets the game name.
	void setName(const std::string &name);
	/// Gets the game difficulty.
	GameDifficulty getDifficulty() const;
	/// Sets the game difficulty.
	void setDifficulty(GameDifficulty difficulty);
	/// Gets the game difficulty coefficient.
	int getDifficultyCoefficient() const;
	/// Gets the sell price coefficient.
	int getSellPriceCoefficient() const;
	/// Gets the buy price coefficient.
	int getBuyPriceCoefficient() const;
	/// Gets the game ending.
	GameEnding getEnding() const;
	/// Sets the game ending.
	void setEnding(GameEnding end);
	/// Gets if the game is in ironman mode.
	bool isIronman() const;
	/// Sets if the game is in ironman mode.
	void setIronman(bool ironman);
	/// Is this a co-op campaign save (permanent solo/co-op distinction)?
	bool isCoopSave() const { return _coop; }
	void setCoopSave(bool coop) { _coop = coop; }
	/// coop: the game mode this save was played in, as SavedGame::load read it (0 for a new or served world).
	int getCoopLoadedGamemode() const { return _coopLoadedGamemode; }
	/// coop: the game mode this world is played in (0 when unknown); CoopSide::gamemode() reads it.
	int getWorldGamemode() const { return _worldGamemode; }
	CoopHotseatSaved& getHotseatSaved() { return _hotseatSaved; }
	const CoopHotseatSaved& getHotseatSaved() const { return _hotseatSaved; }
	/// Did the host start or resume this co-op campaign since it was created or loaded? Then leaving can lose progress.
	bool wasCoopPlayedHere() const { return _coopPlayedHere; }
	void setCoopPlayedHere() { _coopPlayedHere = true; }
	void setWorldGamemode(int gamemode, const CoopSide::SeatSides& sides) { _worldGamemode = gamemode; _worldSides = sides; }
	/// coop: the side of every seat of this world, empty when the game mode says it all; CoopSide::sides() reads it.
	const CoopSide::SeatSides& getWorldSides() const { return _worldSides; }
	/// SHARED/SEPARATE campaign economy model. Immutable after start.
	CoopCampaignType getCampaignType() const { return _campaignType; }
	void setCampaignType(CoopCampaignType t) { _campaignType = t; }
	/// True for a one-world SEPARATE campaign with a wallet, a research profile and
	/// a score per player: every cooperative one, and a PvP campaign (game mode
	/// 2/3, stored with the Separate type too) with at least two X-COM players. A
	/// PvP campaign with one X-COM player keeps one wallet and global research, so
	/// every rule about a player's own money or research must test this, never the
	/// campaign type alone. economyPlayers() names the players.
	bool isSeparateCoopCampaign() const;
	/// A Separate campaign on the host's one world: isSeparateCoopCampaign(), or a PvP campaign whose game mode plays
	/// on one world. Ownership-by-name and single-world rules test this; the per-player economy tests isSeparateCoopCampaign().
	bool isSeparateSingleWorld() const;
	/// In a SHARED campaign every soldier needs an explicit owner (seat).
	/// Any soldier still left UNOWNED (ownerPlayerId 999) - the starting roster of a
	/// fresh game, or a save created before the split existed - is assigned a seat by
	/// a deterministic, machine-consistent rule (getSeatOfUnhiredSoldier). No-op outside SHARED and
	/// for already-owned soldiers, so it is safe to call at creation and on every load.
	void migrateSharedSoldierOwnership();
	/// Deals the starting soldiers of a new SHARED campaign among the players of the locked list. The new game was
	/// made before anybody knew how many players there are, and dealt them to two.
	void dealSharedStartingSoldiers();
	/// The seat of a soldier that no player hired (a starting soldier, one from an event, a rescued civilian) in a
	/// SHARED campaign: its number decides among all players of this game.
	int getSeatOfUnhiredSoldier(int soldierId) const;
	/// The same for @a players players. Three and more are dealt to in turn, the host first: 8 soldiers are 3, 3 and 2.
	/// Two keep the split that their campaigns have always had: even numbers are the host's, odd ones the other's.
	static int getSeatOfUnhiredSoldier(int soldierId, int players);
	/// Locked co-op player list (host first), set at campaign start.
	const std::vector<std::string> &getCoopPlayers() const { return _coopPlayers; }
	/// coop: the players who have money, crews and research of their own in a Separate campaign, in the order of their
	/// seats. Every loop over those players and every equal share between them uses this list. A seat is a place in
	/// getCoopPlayers(), not in this list. In a PvP campaign with several X-COM players those are the X-COM players: an
	/// alien player has no wallet, no profile and no share. In every other campaign it is the whole list.
	std::vector<std::string> economyPlayers() const;
	/// True when at least two players of the list play X-COM.
	bool hasSeveralXcomPlayers() const;
	void setCoopPlayers(const std::vector<std::string> &players)
	{
		_coopPlayers = players;
		// Player profiles and wallets are the one-world Separate model only;
		// SHARED and a PvP campaign with one X-COM player keep a single wallet.
		if (!isSeparateCoopCampaign())
			return;
		const std::vector<std::string> owners = economyPlayers();
		_separateCampaign.reconcilePlayerNames(owners);
		_separateCampaign.ensurePlayers(owners);
		_separateCampaign.ensurePlayerFunds(owners, _funds);
	}
	void addCoopPlayer(const std::string &name)
	{
		for (const auto &p : _coopPlayers)
			if (p == name)
				return;
		std::vector<std::string> players = _coopPlayers;
		players.push_back(name);
		setCoopPlayers(players);
	}
	SeparateEcon::CampaignData& getSeparateCampaign() { return _separateCampaign; }
	const SeparateEcon::CampaignData& getSeparateCampaign() const { return _separateCampaign; }
	/// Switch Separate between private player profiles and the ordinary global
	/// research list without losing discoveries made before the switch.
	void setSeparateResearchSharingEnabled(bool enabled, const Mod *mod);
	/// True in a one-world Separate campaign with private research: not PvP and
	/// not Shared Research. The isResearched family then reads the research
	/// context player's profile instead of the global list.
	bool usesSeparatePrivateResearch() const;
	/// The player whose private research the isResearched family reads: the
	/// research context, else the funds context, else the local seat.
	std::string getSeparateResearchContextPlayer() const;
	void setSeparateResearchContext(const std::string& playerName) const { _separateResearchContext = playerName; }
	const std::string& getSeparateResearchContext() const { return _separateResearchContext; }
	/// Has any campaign player researched the topic (private research), or is it
	/// researched (every other mode)?
	bool isResearchedByAnyPlayer(const std::string &research) const;
	/// The same for a rule. A null rule is not researched.
	bool isResearchedByAnyPlayer(const RuleResearch *research) const;
	/// The researched topics the isResearched family sees: the research context
	/// player's profile with private research, else the global list.
	std::vector<const RuleResearch*> getResearchedTopics(const Mod *mod) const;
	/// Gets the current funds.
	int64_t getFunds() const;
	/// Returns the funds this machine's player is shown (a fixed 1,000 for the alien player of a PvP campaign on one world).
	int64_t getFundsShown() const;
	/// Returns the balance this machine's player is shown for one month of the funds history (the finance graph).
	int64_t getFundsHistoryShown(size_t month) const;
	/// coop: this machine's player is the alien player of a PvP campaign on the host's one world.
	bool pvpOneWorldAlienHere() const;
	/// coop: the other player is the alien player of a PvP campaign on the host's one world.
	bool pvpOneWorldAlienPeer() const;
	/// coop: True when the player in @a seat plays the aliens of a PvP campaign on one world.
	bool pvpOneWorldAlienSeat(int seat) const;
	/// Select the Separate player wallet used during an authoritative command.
	void setSeparateFundsContext(const std::string& playerName) { _separateFundsContext = playerName; }
	void clearSeparateFundsContext() { _separateFundsContext.clear(); }
	/// The explicitly selected wallet, or empty when the local seat's wallet is used.
	const std::string& getSeparateFundsContext() const { return _separateFundsContext; }
	std::string getSeparateFundsContextPlayer() const;
	int64_t getSeparatePlayerFunds(const std::string& playerName) const;
	/// Latest player-count scaling expense shown on Separate's Monthly Report.
	int64_t getSeparatePlayerCosts() const;
	int64_t getSeparatePlayerCosts(const std::string& playerName) const;
	void setSeparatePlayerCosts(const std::string& playerName, int64_t costs);
	/// Gets the list of funds from previous months.
	std::vector<int64_t> &getFundsList();
	/// Sets new funds.
	void setFunds(int64_t funds);
	/// Sets new funds WITHOUT booking the delta into the income/expenditure
	/// graph series (SHARED replica adopts host-authoritative funds + series
	/// separately; see SharedEcon processApply). HOST/SEPARATE unaffected.
	void setFundsRaw(int64_t funds);
	/// Gets the current globe longitude.
	double getGlobeLongitude() const;
	/// Sets the new globe longitude.
	void setGlobeLongitude(double lon);
	/// Gets the current globe latitude.
	double getGlobeLatitude() const;
	/// Sets the new globe latitude.
	void setGlobeLatitude(double lat);
	/// Gets the current globe zoom.
	int getGlobeZoom() const;
	/// Sets the new globe zoom.
	void setGlobeZoom(int zoom);
	/// Handles monthly funding.
	void monthlyFunding();
	/// Gets the current game time.
	GameTime *getTime() const;
	/// Sets the current game time.
	void setTime(const GameTime& time);
	/// Gets the current ID for an object.
	int getId(const std::string &name);
	/// Gets the last ID for an object.
	int getLastId(const std::string& name);
	/// Increase a custom counter.
	void increaseCustomCounter(const std::string& name);
	/// Decrease a custom counter.
	void decreaseCustomCounter(const std::string& name);
	/// Resets the list of object IDs.
	const std::map<std::string, int> &getAllIds() const;
	/// Resets the list of object IDs.
	void setAllIds(const std::map<std::string, int> &ids);
	/// Gets the list of countries.
	std::vector<Country*> *getCountries();
	/// Gets the total country funding.
	int getCountryFunding() const;
	/// Gets the list of regions.
	std::vector<Region*> *getRegions();
	/// Gets the list of bases.
	std::vector<Base*> *getBases();
	/// Gets the list of bases.
	const std::vector<Base*> *getBases() const;
	/// coop: the game's HQ, the first own base (never a partner's
	/// base copy); else the first base; nullptr with no base.
	Base *getCoopHqBase();
	/// Gets the total base maintenance.
	int getBaseMaintenance() const;
	/// Gets the list of UFOs.
	std::vector<Ufo*> *getUfos();
	/// Gets the list of UFOs.
	const std::vector<Ufo*> *getUfos() const;
	/// Gets the list of waypoints.
	std::vector<Waypoint*> *getWaypoints();
	/// Gets the list of mission sites.
	std::vector<MissionSite*> *getMissionSites();
	/// Gets the current battle game.
	SavedBattleGame *getSavedBattle();
	/// Sets the current battle game.
	void setBattleGame(SavedBattleGame *battleGame);
	/// Detach the battle WITHOUT deleting it (serialize a geoscape-only
	/// coop snapshot). Returns the detached pointer; pair with reattachBattleGame.
	SavedBattleGame *detachBattleGame() { SavedBattleGame *b = _battleGame; _battleGame = 0; return b; }
	/// Reattach a battle previously detached (does not delete any current pointer).
	void reattachBattleGame(SavedBattleGame *battleGame) { _battleGame = battleGame; }
	/// coop: is the battle a real one - neither a preview (the Ufopaedia craft deployment, the base defence or craft
	/// soldiers preview) nor a base equipment screen's practice battle? Co-op paths asking "is a mission running" use this.
	bool coopHasRealBattle() const;
	/// Sets the status of a ufopedia rule
	void setUfopediaRuleStatus(const std::string &ufopediaRule, int newStatus);
	/// Sets the status of a manufacture rule
	void setManufactureRuleStatus(const std::string &manufactureRule, int newStatus);
	/// Sets the status of a research rule
	void setResearchRuleStatus(const std::string &researchRule, int newStatus);
	/// Sets the item as hidden or unhidden
	void setHiddenPurchaseItemsStatus(const std::string &itemName, bool hidden);
	/// Selects a "getOneFree" topic for the given research rule.
	const RuleResearch* selectGetOneFree(const RuleResearch* research, const Base* base = nullptr);
	/// Remove a research from the "already discovered" list
	void removeDiscoveredResearch(const RuleResearch *research);
	/// Add a finished ResearchProject
	void addFinishedResearchSimple(const RuleResearch* research);
	/// Make all research discovered (used in New Battle)
	void makeAllResearchDiscovered(const Mod* mod);
	/// Add a finished ResearchProject
	void addFinishedResearch(const RuleResearch *research, const Mod *mod, Base *base, bool score = true);
	/// Add a new record to the research diary
	void addResearchDiaryEntry(ResearchDiaryEntry* entry);
	/// coop: Removes every research diary entry after the first @a size ones.
	void cutResearchDiary(size_t size);
	/// Gets the research diary.
	const std::vector<ResearchDiaryEntry*> & getResearchDiary() const { return _researchDiary; }
	/// Get the list of already discovered research projects
	const std::vector<const RuleResearch*> & getDiscoveredResearch() const;
	/// Does this item correspond to at least one research topic that can be researched now or in the future?
	bool isResearchable(const RuleItem* item, const Mod* mod) const;
	/// Get the list of ResearchProject which can be researched in a Base
	void getAvailableResearchProjects(std::vector<RuleResearch*> & projects, const Mod *mod, Base *base, bool considerDebugMode = false) const;
	/// Get the list of newly available research projects once a research has been completed.
	void getNewlyAvailableResearchProjects(std::vector<RuleResearch*> & before, std::vector<RuleResearch*> & after, std::vector<RuleResearch*> & diff) const;
	/// Get the list of Productions which can be manufactured in a Base
	void getAvailableProductions(std::vector<RuleManufacture*> & productions, const Mod *mod, Base *base, ManufacturingFilterType filter = MANU_FILTER_DEFAULT) const;
	/// Get the list of newly available manufacture projects once a research has been completed.
	void getDependableManufacture(std::vector<RuleManufacture*> & dependables, const RuleResearch *research, const Mod *mod, Base *base) const;
	/// Get the list of Soldier Transformations that can occur at a base
	void getAvailableTransformations(std::vector<RuleSoldierTransformation*> & transformations, const Mod *mod, Base *base) const;
	/// Get the list of newly available items to purchase once a research has been completed.
	void getDependablePurchase(std::vector<RuleItem*> & dependables, const RuleResearch *research, const Mod *mod) const;
	/// Get the list of newly available craft to purchase/rent once a research has been completed.
	void getDependableCraft(std::vector<RuleCraft*> & dependables, const RuleResearch *research, const Mod *mod) const;
	/// Get the list of newly available facilities to build once a research has been completed.
	void getDependableFacilities(std::vector<RuleBaseFacility*> & dependables, const RuleResearch *research, const Mod *mod) const;
	/// Gets the status of a ufopedia rule.
	int getUfopediaRuleStatus(const std::string &ufopediaRule);
	/// Gets the log of monthly purchase limits
	std::map<std::string, int>& getMonthlyPurchaseLimitLog() { return _monthlyPurchaseLimitLog; }
	/// Gets the list of hidden items
	const std::map<std::string, bool> &getHiddenPurchaseItems();
	/// Gets the list of player-defined save-specific RuleCraft '_deployment' overrides
	std::map<std::string, RuleCraftDeployment>& getCustomRuleCraftDeployments() { return _customRuleCraftDeployments; }
	/// Gets the RuleCraft '_deployment' overrides that apply to @a craft: its owner's in a Separate campaign.
	const std::map<std::string, RuleCraftDeployment>& getCraftDeploymentsOf(const Craft* craft) const;
	/// Gets the preview base.
	Base* getPreviewBase() { return _previewBase; }
	/// Sets the preview base.
	void setPreviewBase(Base* previewBase) { _previewBase = previewBase; }
	/// Gets the status of a manufacture rule.
	int getManufactureRuleStatus(const std::string &manufactureRule);
	/// Gets all the research rule status info.
	const std::map<std::string, int> &getResearchRuleStatusRaw() const { return _researchRuleStatus; }
	/// Gets the status of a research rule.
	int getResearchRuleStatus(const std::string &researchRule) const;
	/// Is the research permanently disabled?
	bool isResearchRuleStatusDisabled(const std::string &researchRule) const;
	/// Gets if a research still has undiscovered non-disabled "getOneFree".
	bool hasUndiscoveredGetOneFree(const RuleResearch * r, bool checkOnlyAvailableTopics) const;
	/// Gets if a research still has undiscovered non-disabled "protected unlocks".
	bool hasUndiscoveredProtectedUnlock(const RuleResearch * r) const;
	/// Gets if a certain research has been completed.
	bool isResearched(const RuleResearch *research, bool considerDebugMode = true) const;
	/// Gets if a certain list of research topics has been completed.
	bool isResearched(const std::vector<const RuleResearch *> &research, bool considerDebugMode = true, bool skipDisabled = false) const;
	/// Gets if a research topic, given by its name, has been completed. An unknown name answers false.
	bool isResearchedByName(const std::string &research, bool considerDebugMode = true) const;
	/// Player-scoped research query for a one-world Separate campaign. Other
	/// campaign types retain the ordinary global research semantics.
	/// A null rule is not researched.
	bool isResearchedForPlayer(const std::string &research, const std::string &playerName,
		bool considerDebugMode = true) const;
	bool isResearchedForPlayer(const RuleResearch *research, const std::string &playerName,
		bool considerDebugMode = true) const;
	bool isResearchedForPlayer(const std::vector<std::string> &research,
		const std::string &playerName, bool considerDebugMode = true) const;
	bool isResearchedForPlayer(const std::vector<const RuleResearch *> &research,
		const std::string &playerName, bool considerDebugMode = true) const;
	/// Convenience wrapper using Base::ownerPlayerName as the research owner.
	bool isResearchedForBase(const std::string &research, const Base *base,
		bool considerDebugMode = true) const;
	bool isResearchedForBase(const RuleResearch *research, const Base *base,
		bool considerDebugMode = true) const;
	/// Gets if a certain item has been obtained.
	bool isItemObtained(const std::string &itemType, const Mod* mod) const;
	/// Gets if a certain facility has been built.
	bool isFacilityBuilt(const std::string &facilityType) const;
	/// Gets if a certain soldier type has been hired.
	bool isSoldierTypeHired(const std::string& soldierType) const;
	/// Gets the soldier matching this ID.
	Soldier *getSoldier(int id) const;
	/// Handles the higher promotions.
	bool handlePromotions(std::vector<Soldier*> &participants, const Mod *mod);
	/// Handles the higher promotions among the given soldiers only.
	bool handlePromotions(std::vector<Soldier*> &soldiers, std::vector<Soldier*> &participants, const Mod *mod);
	/// Checks how many soldiers of a rank exist and which one has the highest score.
	Soldier *inspectSoldiers(std::vector<Soldier*> &soldiers, std::vector<Soldier*> &participants, int rank);
	/// Gets the (approximate) number of idle days since the soldier's last mission.
	int getSoldierIdleDays(const Soldier *soldier);
	///  Returns the list of alien bases.
	std::vector<AlienBase*> *getAlienBases();
	/// Sets debug mode.
	void setDebugMode();
	/// Gets debug mode.
	bool getDebugMode() const;
	/// return a list of maintenance costs
	std::vector<int64_t> &getMaintenances();
	/// sets the research score for the month
	void addResearchScore(int score);
	/// gets the list of research scores
	std::vector<int> &getResearchScores();
	/// gets the list of incomes.
	std::vector<int64_t> &getIncomes();
	/// gets the list of expenditures.
	std::vector<int64_t> &getExpenditures();
	/// gets whether or not the player has been warned
	bool getWarned() const;
	/// sets whether or not the player has been warned
	void setWarned(bool warned);

	/// gets personal light toggle
	bool getTogglePersonalLight() const { return _togglePersonalLight; }
	/// sets personal light toggle
	void setTogglePersonalLight(bool togglePersonalLight) { _togglePersonalLight = togglePersonalLight; }
	/// gets night vision toggle
	bool getToggleNightVision() const { return _toggleNightVision; }
	/// sets night vision toggle
	void setToggleNightVision(bool toggleNightVision) { _toggleNightVision = toggleNightVision; }
	/// gets brightness toggle
	int getToggleBrightness() const { return _toggleBrightness; }
	/// sets brightness toggle
	void setToggleBrightness(int toggleBrightness) { _toggleBrightness = toggleBrightness; }

	/// Full access to the alien strategy data.
	AlienStrategy &getAlienStrategy() { return *_alienStrategy; }
	/// Read-only access to the alien strategy data.
	const AlienStrategy &getAlienStrategy() const { return *_alienStrategy; }
	/// Full access to the current alien missions.
	std::vector<AlienMission*> &getAlienMissions() { return _activeMissions; }
	/// Read-only access to the current alien missions.
	const std::vector<AlienMission*> &getAlienMissions() const { return _activeMissions; }
	/// Finds a mission by region and objective.
	AlienMission *findAlienMission(const std::string &region, MissionObjective objective, AlienRace* race = nullptr) const;
	/// Full access to the current geoscape events.
	std::vector<GeoscapeEvent*> &getGeoscapeEvents() { return _geoscapeEvents; }
	/// Read-only access to the current geoscape events.
	const std::vector<GeoscapeEvent*> &getGeoscapeEvents() const { return _geoscapeEvents; }
	/// Locate a region containing a position.
	Region *locateRegion(double lon, double lat) const;
	/// Locate a region containing a Target.
	Region *locateRegion(const Target &target) const;
	/// Locate a country containing a position.
	Country* locateCountry(double lon, double lat) const;
	/// Locate a country containing a Target.
	Country* locateCountry(const Target& target) const;
	/// Select a soldier nationality based on mod rules and location on the globe.
	int selectSoldierNationalityByLocation(const Mod* mod, const RuleSoldier* rule, const Target* target) const;
	/// Return the month counter.
	int getMonthsPassed() const;
	/// Return the day counter.
	int getDaysPassed() const { return _daysPassed; }
	void increaseDaysPassed() { _daysPassed++; }
	/// Return the vehicles lost counter.
	int getVehiclesLost() const { return _vehiclesLost; }
	void increaseVehiclesLost() { _vehiclesLost++; }
	/// Return the craft lost in dogfight counter.
	int getCraftLostDogfight() const { return _craftLostDogfight; }
	void increaseCraftLostDogfight() { _craftLostDogfight++; }
	void setCraftLostDogfight(int value) { _craftLostDogfight = value; } // coop: the replica takes the host's total
	/// Return the craft lost in mission counter.
	int getCraftLostMission() const { return _craftLostMission; }
	void increaseCraftLostMission() { _craftLostMission++; }
	/// Return the GraphRegionToggles.
	const std::string &getGraphRegionToggles() const;
	/// Return the GraphCountryToggles.
	const std::string &getGraphCountryToggles() const;
	/// Return the GraphFinanceToggles.
	const std::string &getGraphFinanceToggles() const;
	/// Sets the GraphRegionToggles.
	void setGraphRegionToggles(const std::string &value);
	/// Sets the GraphCountryToggles.
	void setGraphCountryToggles(const std::string &value);
	/// Sets the GraphFinanceToggles.
	void setGraphFinanceToggles(const std::string &value);
	/// Increment the month counter.
	void addMonth();
	/// add a research to the "popped up" array
	void addPoppedResearch(const RuleResearch* research);
	/// check if a research is on the "popped up" array
	bool wasResearchPopped(const RuleResearch* research);
	/// remove a research from the "popped up" array
	void removePoppedResearch(const RuleResearch* research);
	/// remembers that this event has been generated
	void addGeneratedEvent(const RuleEvent* event);
	/// checks if an event has been generated previously
	bool wasEventGenerated(const std::string& eventName);
	/// Gets the list of dead soldiers.
	std::vector<Soldier*> *getDeadSoldiers();
	/// Gets a list of all active soldiers.
	std::vector<Soldier*> getAllActiveSoldiers() const;
	/// Gets the last selected player base.
	Base *getSelectedBase();
	/// Set the last selected player base.
	void setSelectedBase(size_t base);
	/// Evaluate the score of a soldier based on all of his stats, missions and kills.
	int getSoldierScore(Soldier *soldier);
	/// Sets the last selected armor
	void setLastSelectedArmor(const std::string &value);
	/// Gets the last selected armor
	std::string getLastSelectedArmor() const;
	/// Gets the name of a global equipment layout at specified index.
	const std::string &getGlobalEquipmentLayoutName(int index) const;
	/// Sets the name of a global equipment layout at specified index.
	void setGlobalEquipmentLayoutName(int index, const std::string &name);
	/// Gets the armor type of a global equipment layout at specified index.
	const std::string& getGlobalEquipmentLayoutArmor(int index) const;
	/// Sets the armor type of a global equipment layout at specified index.
	void setGlobalEquipmentLayoutArmor(int index, const std::string& armorType);
	/// Gets the global equipment layout at specified index.
	std::vector<EquipmentLayoutItem*> *getGlobalEquipmentLayout(int index);
	/// Gets the name of a global craft loadout at specified index.
	const std::string &getGlobalCraftLoadoutName(int index) const;
	/// Sets the name of a global craft loadout at specified index.
	void setGlobalCraftLoadoutName(int index, const std::string &name);
	/// Gets the global craft loadout at specified index.
	ItemContainer *getGlobalCraftLoadout(int index);
	/// Gets the list of missions statistics
	std::vector<MissionStatistics*> *getMissionStatistics();
	/// Adds a UFO to the ignore list.
	void addUfoToIgnoreList(int ufoId);
	/// Checks if a UFO is on the ignore list.
	bool isUfoOnIgnoreList(int ufoId);
	/// Handles a soldier's death.
	std::vector<Soldier*>::iterator killSoldier(bool resetArmor, Soldier *soldier, BattleUnitKills *cause = 0);
	/// enables/disables autosell for an item type
	void setAutosell(const RuleItem *itype, const bool enabled);
	/// get autosell state for an item type
	bool getAutosell(const RuleItem *) const;
	/// Removes all soldiers from a given craft.
	void removeAllSoldiersFromXcomCraft(Craft *craft);
	/// Stop hunting the given xcom craft.
	void stopHuntingXcomCraft(Craft *target);
	/// Stop hunting all xcom craft from a given xcom base.
	void stopHuntingXcomCrafts(Base *base);
	/// Should all xcom soldiers have completely empty starting inventory when doing base equipment?
	bool getDisableSoldierEquipment() const;
	/// Sets the corresponding flag.
	void setDisableSoldierEquipment(bool disableSoldierEquipment);
	/// Is alien containment check finished?
	bool getAlienContainmentChecked() const { return _alienContainmentChecked; }
	/// Sets the corresponding flag.
	void setAlienContainmentChecked(bool alienContainmentChecked) { _alienContainmentChecked = alienContainmentChecked; }
	/// Is the mana feature already unlocked?
	bool isManaUnlocked(Mod *mod) const;
	/// Gets the current score based on research score and xcom/alien activity in regions.
	int getCurrentScore(int monthsPassed) const;
	/// Clear links for the given alien base. Use this before deleting the alien base.
	void clearLinksForAlienBase(AlienBase* alienBase, const Mod* mod);
	/// Delete the given retaliation mission.
	void deleteRetaliationMission(AlienMission* am, Base* base);
	/// Spawn a Geoscape event from the event rules.
	bool spawnEvent(const RuleEvent* eventRules,
		const std::string& ownerPlayerName = std::string());
	/// Checks if an instant Geoscape event can be spawned. With private Separate
	/// research the interrupt topic is checked against the event owner's research.
	bool canSpawnInstantEvent(const RuleEvent* eventRules,
		const std::string& ownerPlayerName = std::string());
	/// Handles research unlocked by successful/failed missions and despawned mission sites.
	/// With private Separate research the topics go to ownerPlayerName only (every
	/// player when it is empty). A non-null forcedBonus replaces the getOneFree roll
	/// (a replica applies the host's choice).
	bool handleResearchUnlockedByMissions(const RuleResearch* research, const Mod* mod, const AlienDeployment* deployment, const RuleResearch** bonusOut = nullptr,
		const std::string& ownerPlayerName = std::string(), const RuleResearch* const* forcedBonus = nullptr);
	/// Handles research side effects for primary research sources.
	void handlePrimaryResearchSideEffects(const std::vector<const RuleResearch*> &topicsToCheck, const Mod* mod, Base* base, bool spawnItems = true);
	/// Gets the list of user notes.
	std::vector<std::string>& getUserNotes() { return _userNotes; }
	/// Gets the list of geoscape debug log entries.
	std::vector<std::string>& getGeoscapeDebugLog() { return _geoscapeDebugLog; }
};

/// coop: while alive, the world reads as vanilla holds it once every practice screen is closed (the preview end in
/// BattlescapeState, CraftEquipmentState / SoldiersState init): no practice battle, no base or craft marked in the battlescape.
/// The destructor puts both back for the screen still showing them. A real battle, or none, is left untouched. Co-op writers only.
class CoopPracticeBattleHidden
{
	SavedGame *_save;
	SavedBattleGame *_battle;
	std::vector<Base*> _bases;
	std::vector<Craft*> _crafts;
public:
	explicit CoopPracticeBattleHidden(SavedGame *save);
	~CoopPracticeBattleHidden();
};

/// Scopes the Separate research context to one player (see
/// SavedGame::setSeparateResearchContext) and restores the previous context.
class SeparateResearchScope
{
	const SavedGame* _save;
	std::string _previous;
public:
	SeparateResearchScope(const SavedGame* save, const std::string& playerName)
		: _save(save), _previous(save ? save->getSeparateResearchContext() : std::string())
	{
		if (_save) _save->setSeparateResearchContext(playerName);
	}
	~SeparateResearchScope()
	{
		if (_save) _save->setSeparateResearchContext(_previous);
	}
	SeparateResearchScope(const SeparateResearchScope&) = delete;
	SeparateResearchScope& operator=(const SeparateResearchScope&) = delete;
};

/**
 * Selects one Separate player's wallet for host simulation code that has no
 * command initiator (hourly production, events, monthly bonus). An empty name
 * keeps the current wallet. The previous selection is restored on exit.
 */
class SeparateFundsScope
{
	SavedGame* _save;
	std::string _previous;
	bool _active;
public:
	SeparateFundsScope(SavedGame* save, const std::string& playerName)
		: _save(save), _active(save && !playerName.empty())
	{
		if (!_active) return;
		_previous = _save->getSeparateFundsContext();
		_save->setSeparateFundsContext(playerName);
	}
	~SeparateFundsScope()
	{
		if (!_active) return;
		if (_previous.empty()) _save->clearSeparateFundsContext();
		else _save->setSeparateFundsContext(_previous);
	}
	SeparateFundsScope(const SeparateFundsScope&) = delete;
	SeparateFundsScope& operator=(const SeparateFundsScope&) = delete;
};

}
