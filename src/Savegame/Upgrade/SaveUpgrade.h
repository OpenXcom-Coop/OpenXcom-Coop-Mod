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

// In-game Save Upgrader - PUBLIC API (Phase A: core engine).
//
// This header is the surface the load-gate / dialog / picker UI (Phase B) drives.
// It intentionally does NOT expose rapidyaml: the transform internals live in
// SaveUpgradeTypes.h, which only the upgrade .cpp files include.
//
// Typical UI flow:
//   UpgradeRunner runner(fileName);
//   DetectedSchema d = runner.detect();
//   if (d.needsUpgrade()) {
//       auto inputs = runner.requiredInputs();        // ask UI to fill these
//       UpgradeInputs collected = ...;                // from dialog/picker
//       PreflightResult pf = runner.preflight(collected);
//       if (pf.ok() && userConfirmed) {
//           ExecuteResult r = runner.execute(collected);   // backs up + writes
//       }
//   }

#include <string>
#include <vector>

#include "../../version.h" // SAVE_SCHEMA_CURRENT
#include "../../CoopMod/CoopSide.h" // CoopSide::isPvpMode

namespace OpenXcom
{

namespace YAML
{
class YamlNodeReader;
}

namespace SaveUpgrade
{

/// The schema a save of the given game mode is written at, and the schema an
/// upgrade of such a save ends at. The cooperative Separate campaign is one
/// world at SAVE_SCHEMA_SEPARATE. A PvP campaign (game mode 2 or 3) is one world
/// at SAVE_SCHEMA_PVP. Solo and SHARED saves stay at SAVE_SCHEMA_OTHER_MODES.
/// coop is the header "coop" flag, campaignType the header coopCampaignType
/// (0 Separate, 1 SHARED) and gamemode the body coop_gamemode.
inline int schemaForMode(bool coop, int campaignType, int gamemode)
{
	const bool separateType = coop && campaignType == 0;
	if (separateType && (gamemode == 2 || gamemode == 3))
		return CoopSide::isPvpMode(gamemode) ? SAVE_SCHEMA_PVP : SAVE_SCHEMA_OTHER_MODES;
	return separateType ? SAVE_SCHEMA_SEPARATE : SAVE_SCHEMA_OTHER_MODES;
}

/// The schema a save with this many players in its list is written at. More than
/// two get a schema of their own: a build for two players would wait for the third
/// one forever, and refuses the save instead.
inline int schemaForSave(bool coop, int campaignType, int gamemode, size_t players)
{
	return coop && players > 2 ? SAVE_SCHEMA_MANY_PLAYERS : schemaForMode(coop, campaignType, gamemode);
}

/// Which schema-1 sub-variant a legacy save is - i.e. WHERE the client world
/// comes from. All three feed the same 1->2 transform; only ingestion differs.
enum class SchemaVariant
{
	None,    // not a legacy variant (current / solo)
	Embed,   // client world base64-embedded in the host body (coopClientSaveBlob)
	Sidecar, // client world on host disk as host_<saveID>_<name>.data files
	Dual     // client world is a separate standalone .sav on the client's machine
};

/// Result of classifying a save file cheaply, before any SavedGame construction.
struct DetectedSchema
{
	enum Kind
	{
		Current,        // at its game mode's schema or SAVE_SCHEMA_CURRENT (stamped, or unstamped coop:true)
		Solo,           // ordinary single-player save, no co-op trace - loads normally
		Legacy,         // an older co-op schema that must be upgraded to play
		UnknownFuture,  // saveSchema > SAVE_SCHEMA_CURRENT (made by a newer build)
		Malformed       // could not parse as a two-document save
	};

	Kind kind = Solo;
	int schema = SAVE_SCHEMA_CURRENT;              // detected schema number
	int target = SAVE_SCHEMA_CURRENT;              // schema of the save's game mode; an upgrade ends here
	SchemaVariant variant = SchemaVariant::None;   // meaningful when kind == Legacy
	int gamemode = 0;                              // body coop_gamemode (2/3 = PvP)

	/// True when this build can upgrade the save straight away (a chain exists and
	/// the variant is known). Only a positively-detected legacy co-op save ever
	/// gates; solo saves are never touched (detector v2.3).
	bool needsUpgrade() const { return kind == Legacy; }
	/// True when the save cannot be loaded OR upgraded by this build.
	bool isBlocking() const { return kind == UnknownFuture || kind == Malformed; }
	/// True when the save can be handed straight to SavedGame::load with no gate.
	bool loadsDirectly() const { return kind == Current || kind == Solo; }
};

/// Classifies save files. Callable cheaply from load paths (header-first probe).
class SchemaDetector
{
public:
	/// Reads fileName from the master user folder and classifies it.
	static DetectedSchema detect(const std::string& fileName);

	/// Classifies from already-parsed header/body readers (avoids re-parsing on
	/// the load path). masterUserFolder is used only for the sidecar probe.
	static DetectedSchema detectFromReaders(const YAML::YamlNodeReader& header,
											const YAML::YamlNodeReader& body,
											const std::string& masterUserFolder);
};

/// An input the UI must collect before an upgrade can run (dual variant only today).
struct InputRequest
{
	enum Type
	{
		ClientSaveFile, // pick the other player's .sav from the saves folder
		ClientName,     // roster[1] - must exactly match the connect name
		HostName        // roster[0] - the host's own player name
	};

	Type type;
	bool required;
	std::string id;     // stable identifier
	std::string prompt; // human hint / STR key suggestion for Phase B
};

/// The values the UI collects for the requested inputs.
struct UpgradeInputs
{
	std::string clientSaveFileName; // dual: filename of the picked client .sav
	std::string clientName;         // roster[1]
	std::string hostName;           // roster[0]
	bool skipClient = false;        // dual escape hatch: proceed with no client world
};

/// A warning, an error or a line of the summary for the player: a key of the language files, and the names and numbers that go into its text.
struct UpgradeMessage
{
	std::string key;
	std::vector<std::string> args; // for {0}, {1} ...

	UpgradeMessage(const char* k, const std::vector<std::string>& a = std::vector<std::string>()) : key(k), args(a) {}
};

/// Blocking errors and non-blocking warnings from a preflight check.
struct PreflightResult
{
	std::vector<UpgradeMessage> errors;   // blocking - upgrade must not run
	std::vector<UpgradeMessage> warnings; // non-blocking (some warrant an explicit confirm)

	bool ok() const { return errors.empty(); }
};

/// Outcome of an execute(). On failure the original file is untouched.
struct ExecuteResult
{
	bool success = false;
	std::string upgradedPath;            // full path of the NEW upgraded file (original untouched)
	std::string clientName;              // the other player's name in the upgraded save (roster[1])
	std::vector<UpgradeMessage> reportLines; // what was changed, for the summary
	std::vector<UpgradeMessage> errors;  // set when success == false
	std::string errorMessage;            // the same for the log, with details
};

/// Drives detect -> requiredInputs -> preflight -> execute for one save file.
/// Steps operate on raw YAML document trees; a SavedGame object is never built.
class UpgradeRunner
{
public:
	/// fileName is relative to Options::getMasterUserFolder().
	explicit UpgradeRunner(const std::string& fileName);

	const std::string& fileName() const { return _fileName; }

	/// Classify the save (cached after first call).
	DetectedSchema detect();

	/// The inputs the UI must collect before preflight/execute can run.
	std::vector<InputRequest> requiredInputs();

	/// Ingest + validate without writing anything. Safe to call repeatedly.
	PreflightResult preflight(const UpgradeInputs& in);

	/// Run the migration chain in memory, then write the result to a new file
	/// ("<stem>_upgraded.sav"); the original save is never modified. The write is
	/// the last step, so any earlier failure leaves the original intact.
	ExecuteResult execute(const UpgradeInputs& in);

private:
	std::string _fileName;
	DetectedSchema _detected;
	bool _detectedValid = false;

	DetectedSchema& ensureDetected();
};

/// Debug self-test: builds a synthetic schema-1 "embed" save pair in memory,
/// runs the detector and the 1->2 transform, and verifies the result. Touches
/// no disk. Returns true on pass; appends human-readable steps to log.
bool runSelfTest(std::vector<std::string>& log);

} // namespace SaveUpgrade

} // namespace OpenXcom
