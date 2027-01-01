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

#include "SaveUpgradeTypes.h"

#include <iterator>
#include <string>
#include <tuple>
#include <c4/base64.hpp>

#include "../../version.h"
#include "../../Engine/Options.h"
#include "../../Engine/CrossPlatform.h"
#include "../../Engine/Exception.h"
#include "../../Engine/Logger.h"

namespace OpenXcom
{

namespace SaveUpgrade
{

////////////////////////////////////////////////////////////
//  ryml helpers
////////////////////////////////////////////////////////////

namespace yamlutil
{

ryml::NodeRef mapChild(ryml::NodeRef map, ryml::csubstr key)
{
	if (!map.is_map())
		map |= ryml::MAP;
	ryml::NodeRef c = map.find_child(key);
	if (!c.invalid())
		return c;
	c = map.append_child();
	c.set_key(map.tree()->to_arena(key));
	return c;
}

void setStr(ryml::NodeRef map, ryml::csubstr key, const std::string& val)
{
	ryml::NodeRef c = mapChild(map, key);
	c.set_val(c.tree()->to_arena(ryml::to_csubstr(val)));
}

void setBool(ryml::NodeRef map, ryml::csubstr key, bool value)
{
	setStr(map, key, value ? "true" : "false");
}

void setInt(ryml::NodeRef map, ryml::csubstr key, long long value)
{
	ryml::NodeRef c = mapChild(map, key);
	c.set_val_serialized(value);
}

bool hasKey(ryml::ConstNodeRef map, ryml::csubstr key)
{
	if (map.invalid() || !map.is_map())
		return false;
	return !map.find_child(key).invalid();
}

std::string getStr(ryml::ConstNodeRef map, ryml::csubstr key, const std::string& def)
{
	if (map.invalid() || !map.is_map())
		return def;
	ryml::ConstNodeRef c = map.find_child(key);
	if (c.invalid() || !c.has_val() || c.val_is_null())
		return def;
	ryml::csubstr v = c.val();
	return std::string(v.str, v.len);
}

long long getInt(ryml::ConstNodeRef map, ryml::csubstr key, long long def)
{
	std::string s = getStr(map, key, std::string());
	if (s.empty())
		return def;
	try
	{
		return std::stoll(s);
	}
	catch (...)
	{
		return def;
	}
}

bool getBool(ryml::ConstNodeRef map, ryml::csubstr key, bool def)
{
	std::string s = getStr(map, key, std::string());
	if (s.empty())
		return def;
	return s == "true" || s == "True" || s == "1" || s == "yes";
}

void removeKey(ryml::NodeRef map, ryml::csubstr key)
{
	if (map.invalid() || !map.is_map())
		return;
	if (!map.find_child(key).invalid())
		map.remove_child(key);
}

bool splitStream(const std::string& text, std::string& header, std::string& body)
{
	const size_t n = text.size();
	size_t pos = 0;
	while (pos < n)
	{
		size_t nl = text.find('\n', pos);
		size_t lineEnd = (nl == std::string::npos) ? n : nl;
		size_t e = lineEnd;
		if (e > pos && text[e - 1] == '\r')
			--e;
		// Is this line exactly "---" (tolerating trailing whitespace)?
		bool isSep = false;
		if (e - pos >= 3 && text.compare(pos, 3, "---") == 0)
		{
			isSep = true;
			for (size_t i = pos + 3; i < e; ++i)
			{
				if (text[i] != ' ' && text[i] != '\t')
				{
					isSep = false;
					break;
				}
			}
		}
		if (isSep)
		{
			header.assign(text, 0, pos);
			if (nl == std::string::npos)
				body.clear();
			else
				body.assign(text, nl + 1, n - (nl + 1));
			return true;
		}
		if (nl == std::string::npos)
			break;
		pos = nl + 1;
	}
	return false;
}

std::shared_ptr<ryml::Tree> parseMap(const std::string& text)
{
	auto tree = std::make_shared<ryml::Tree>();
	ryml::parse_in_arena(ryml::to_csubstr(text), tree.get());
	return tree;
}

std::string emitNode(ryml::ConstNodeRef node)
{
	return ryml::emitrs_yaml<std::string>(node);
}

std::string base64DecodeToString(ryml::csubstr encoded)
{
	if (encoded.len == 0)
		return std::string();
	// Allocate a safe upper bound (4 base64 chars -> at most 3 bytes) and let
	// base64_decode report the exact number of bytes it wrote.
	std::string out;
	out.resize((encoded.len / 4 + 1) * 3);
	size_t actual = c4::base64_decode(encoded, ryml::blob(static_cast<void*>(&out[0]), out.size()));
	out.resize(actual <= out.size() ? actual : 0);
	return out;
}

} // namespace yamlutil

////////////////////////////////////////////////////////////
//  SaveWorld
////////////////////////////////////////////////////////////

void SaveWorld::ingestStream(const std::string& stream)
{
	std::string h, b;
	if (!yamlutil::splitStream(stream, h, b))
		throw Exception("save stream is not a two-document YAML stream");
	headerTree = yamlutil::parseMap(h);
	bodyTree = yamlutil::parseMap(b);
}

std::string SaveWorld::emit() const
{
	std::string out = yamlutil::emitNode(header());
	if (out.empty() || out.back() != '\n')
		out.push_back('\n');
	out += "---\n";
	out += yamlutil::emitNode(body());
	return out;
}

std::string legacyHostBlobKey(long long saveID, const std::string& clientName)
{
	return "host_" + std::to_string(saveID) + "_" + clientName + ".data";
}

////////////////////////////////////////////////////////////
//  file-local helpers
////////////////////////////////////////////////////////////

namespace
{

std::string readFileText(const std::string& fileName)
{
	std::string full = Options::getMasterUserFolder() + fileName;
	auto in = CrossPlatform::readFile(full);
	if (!in)
		throw Exception("could not read " + full);
	return std::string((std::istreambuf_iterator<char>(*in)), std::istreambuf_iterator<char>());
}

// host_<saveID>_<name>.data -> <name> (schema-2 upgrade input only)
std::string clientNameFromKey(const std::string& key)
{
	const std::string prefix = "host_";
	const std::string ext = ".data";
	if (key.size() < prefix.size() + ext.size() || key.compare(0, prefix.size(), prefix) != 0)
		return std::string();
	size_t idEnd = key.find('_', prefix.size());
	if (idEnd == std::string::npos)
		return std::string();
	size_t nameStart = idEnd + 1;
	size_t nameEnd = key.size();
	if (key.size() >= ext.size() && key.compare(key.size() - ext.size(), ext.size(), ext) == 0)
		nameEnd = key.size() - ext.size();
	if (nameEnd <= nameStart)
		return std::string();
	return key.substr(nameStart, nameEnd - nameStart);
}

bool sidecarPresent(const std::string& folder, long long saveID)
{
	if (folder.empty()) // runSelfTest() works without a disk
		return false;
	const std::string prefix = "host_" + std::to_string(saveID) + "_";
	for (const auto& item : CrossPlatform::getFolderContents(folder, "data"))
	{
		const std::string& e = std::get<0>(item);
		if (e.size() > prefix.size() && e.compare(0, prefix.size(), prefix) == 0)
			return true;
	}
	return false;
}

// Messages as one line for the log: "KEY; KEY (argument)".
std::string joinMessages(const std::vector<UpgradeMessage>& v)
{
	std::string out;
	for (const UpgradeMessage& m : v)
	{
		if (!out.empty())
			out += "; ";
		out += m.key;
		for (const std::string& a : m.args)
			out += " (" + a + ")";
	}
	return out;
}

// An error with a message for the player. what() is the detail for the log.
class UpgradeError : public Exception
{
public:
	UpgradeError(const UpgradeMessage& m, const std::string& detail) : Exception(detail), message(m) {}

	UpgradeMessage message;
};

// The steps from schema `from` up to `target`, the schema of the save's game mode.
std::vector<const SchemaStep*> buildChain(int from, int target)
{
	std::vector<const SchemaStep*> chain;
	int cur = from;
	// Guard against a malformed registry that could otherwise loop forever.
	for (int guard = 0; cur < target && guard < 64; ++guard)
	{
		const SchemaStep* next = nullptr;
		for (const SchemaStep* s : getSchemaSteps())
		{
			if (s->fromSchema() == cur)
			{
				next = s;
				break;
			}
		}
		if (!next)
			break; // missing link
		chain.push_back(next);
		cur = next->toSchema();
	}
	return chain;
}

// The part of ingestSaveSet that decodes the client worlds.
void ingestClients(SaveSet& set, const DetectedSchema& d, const UpgradeInputs& in)
{
	switch (d.variant)
	{
	case SchemaVariant::Embed:
	{
		ryml::ConstNodeRef body = set.host.body();
		// Schema 2 stores every client world in a sequence.  Older schema 1
		// embed saves used the singular key/blob pair below.
		ryml::ConstNodeRef clients = body.find_child("coopClientSaves");
		if (!clients.invalid() && clients.is_seq())
		{
			for (ryml::ConstNodeRef entry : clients.children())
			{
				std::string key = yamlutil::getStr(entry, "key", std::string());
				ryml::ConstNodeRef blobNode = entry.find_child("blob");
				if (blobNode.invalid() || !blobNode.has_val())
					continue;
				std::string clientStream = yamlutil::base64DecodeToString(blobNode.val());
				if (clientStream.empty())
					continue;
				ClientWorld cw;
				cw.name = clientNameFromKey(key);
				cw.world.ingestStream(clientStream);
				set.clients.push_back(std::move(cw));
			}
			break;
		}
		std::string key = yamlutil::getStr(body, "coopClientSaveKey", std::string());
		ryml::ConstNodeRef blobNode = body.invalid() ? body : body.find_child("coopClientSaveBlob");
		if (!blobNode.invalid() && blobNode.has_val())
		{
			std::string clientStream = yamlutil::base64DecodeToString(blobNode.val());
			if (!clientStream.empty())
			{
				ClientWorld cw;
				cw.name = clientNameFromKey(key);
				cw.world.ingestStream(clientStream);
				set.clients.push_back(std::move(cw));
			}
		}
		break;
	}
	case SchemaVariant::Sidecar:
	{
		const std::string prefix = "host_" + std::to_string(set.saveID) + "_";
		const std::string ext = ".data";
		for (const auto& item : CrossPlatform::getFolderContents(Options::getMasterUserFolder(), "data"))
		{
			const std::string& e = std::get<0>(item);
			if (e.size() <= prefix.size() + ext.size() || e.compare(0, prefix.size(), prefix) != 0)
				continue;
			std::string content = readFileText(e);
			if (content.empty())
				continue;
			ClientWorld cw;
			cw.name = e.substr(prefix.size(), e.size() - prefix.size() - ext.size());
			cw.world.ingestStream(content);
			set.clients.push_back(std::move(cw));
		}
		break;
	}
	case SchemaVariant::Dual:
	{
		if (!in.skipClient && !in.clientSaveFileName.empty())
		{
			ClientWorld cw;
			cw.name = in.clientName;
			cw.world.ingestStream(readFileText(in.clientSaveFileName));
			set.clients.push_back(std::move(cw));
		}
		break;
	}
	default:
		break;
	}
}

// Framework ingestion: decode the host + every client world into the
// SaveSet according to the detected variant. Never routes through SavedGame.
void ingestSaveSet(SaveSet& set, const DetectedSchema& d, const UpgradeInputs& in, const std::string& fileName)
{
	set.schema = d.schema;
	set.variant = d.variant;

	set.host.ingestStream(readFileText(fileName));
	set.saveID = yamlutil::getInt(set.host.body(), "saveID", 0);
	set.gamemode = static_cast<int>(yamlutil::getInt(set.host.body(), "coop_gamemode", 0));

	try
	{
		ingestClients(set, d, in);
	}
	catch (const std::exception& e)
	{
		throw UpgradeError("STR_SAVE_UPGRADE_ERR_OTHER_UNREADABLE", std::string("the other player's world: ") + e.what());
	}
}

// Emit: re-embed every client world as a base64 coopClientSaves entry,
// then serialize the host stream. Encoding is confined here so future steps
// transform nested worlds automatically.
std::string emitHostStream(SaveSet& set)
{
	ryml::NodeRef hostBody = set.host.body();
	yamlutil::removeKey(hostBody, "coopClientSaves");
	if (!set.clients.empty())
	{
		ryml::NodeRef seq = yamlutil::mapChild(hostBody, "coopClientSaves");
		seq |= ryml::SEQ;
		for (ClientWorld& c : set.clients)
		{
			std::string clientStream = c.world.emit();
			ryml::NodeRef e = seq.append_child();
			e |= ryml::MAP;
			yamlutil::setStr(e, "key", legacyHostBlobKey(set.saveID, c.name));
			ryml::NodeRef blob = yamlutil::mapChild(e, "blob");
			blob.set_val_serialized(c4::fmt::base64(ryml::csubstr(clientStream.data(), clientStream.size())));
		}
	}
	return set.host.emit();
}

// Post-flight: re-parse the emitted stream and assert the upgraded shape.
bool postflightVerify(const std::string& stream, std::string& why)
{
	try
	{
		std::string h, b;
		if (!yamlutil::splitStream(stream, h, b))
		{
			why = "not a two-document stream";
			return false;
		}
		auto ht = yamlutil::parseMap(h);
		auto bt = yamlutil::parseMap(b);
		ryml::ConstNodeRef header = ht->crootref();
		ryml::ConstNodeRef body = bt->crootref();
		if (!yamlutil::getBool(header, "coop", false))
		{
			why = "host header missing coop:true";
			return false;
		}
		if (!yamlutil::hasKey(header, "coopPlayers"))
		{
			why = "host header missing coopPlayers";
			return false;
		}
		const long long campaignType = yamlutil::getInt(header, "coopCampaignType", -1);
		if (campaignType != 0 && campaignType != 1)
		{
			why = "host header has an invalid coopCampaignType";
			return false;
		}
		const long long gamemode = yamlutil::getInt(body, "coop_gamemode", 0);
		// Every world in the save carries its game mode's schema: 3 for a
		// Separate campaign, 4 for a PvP campaign kept as one world, 2 for SHARED
		// and for a PvP campaign kept as one world per player and its embedded
		// worlds.
		const int modeSchema = schemaForMode(true, static_cast<int>(campaignType), static_cast<int>(gamemode));
		if (yamlutil::getInt(header, "saveSchema", 0) != modeSchema)
		{
			why = "host header saveSchema is not the schema of its game mode";
			return false;
		}
		if (yamlutil::getInt(body, "coop_save_owner_player_id", -1) != 0)
		{
			why = "host body owner id is not 0";
			return false;
		}
		if (!yamlutil::hasKey(body, "saveID"))
		{
			why = "host body missing saveID";
			return false;
		}
		ryml::ConstNodeRef seq = body.find_child("coopClientSaves");
		const bool separateWorld = campaignType == 0 && gamemode != 2 && gamemode != 3;
		if (separateWorld && !seq.invalid() && seq.num_children() != 0)
		{
			why = "schema-3 SEPARATE save still contains client-world blobs";
			return false;
		}
		if (separateWorld)
		{
			ryml::ConstNodeRef bases = body.find_child("bases");
			if (bases.invalid() || !bases.is_seq() || bases.num_children() == 0)
			{
				why = "unified SEPARATE save has an invalid base count";
				return false;
			}
			for (ryml::ConstNodeRef base : bases.children())
			{
				if (yamlutil::getStr(base, "ownerplayername", std::string()).empty())
				{
					why = "unified SEPARATE base is missing ownerplayername";
					return false;
				}
			}
		}
		// A PvP campaign kept as one world: the X-COM player's world only, every
		// base owned by that player by name.
		const bool pvpOneWorldSave = campaignType == 0 && (gamemode == 2 || gamemode == 3)
			&& modeSchema == SAVE_SCHEMA_PVP;
		if (pvpOneWorldSave)
		{
			if (!seq.invalid() && seq.num_children() != 0)
			{
				why = "one-world PvP save still contains player-world blobs";
				return false;
			}
			if (yamlutil::hasKey(header, "coopPvpBorrowed"))
			{
				why = "one-world PvP save still carries a borrowed-battle record";
				return false;
			}
			ryml::ConstNodeRef roster = header.find_child("coopPlayers");
			const size_t xcomSeat = gamemode == 2 ? 0 : 1;
			std::string xcomName;
			if (!roster.invalid() && roster.is_seq() && roster.num_children() > xcomSeat
				&& roster.child(xcomSeat).has_val())
				xcomName = std::string(roster.child(xcomSeat).val().str, roster.child(xcomSeat).val().len);
			if (xcomName.empty())
			{
				why = "one-world PvP save has no X-COM player name";
				return false;
			}
			ryml::ConstNodeRef bases = body.find_child("bases");
			const bool hasBases = !bases.invalid() && bases.is_seq() && bases.num_children() != 0;
			// The host plays the aliens and the X-COM player has not placed its
			// first base yet: the world waits for it at month -1.
			const bool firstBasePending = gamemode == 3 && yamlutil::getInt(body, "monthsPassed", 0) == -1;
			if (!hasBases && !firstBasePending)
			{
				why = "one-world PvP save has no base";
				return false;
			}
			if (hasBases)
				for (ryml::ConstNodeRef base : bases.children())
					if (yamlutil::getStr(base, "ownerplayername", std::string()) != xcomName)
					{
						why = "a base of the one-world PvP save is not the X-COM player's";
						return false;
					}
		}
		if (!seq.invalid())
		{
			for (ryml::ConstNodeRef e : seq.children())
			{
				ryml::ConstNodeRef blob = e.find_child("blob");
				if (blob.invalid() || !blob.has_val())
				{
					why = "embedded client blob missing";
					return false;
				}
				std::string cs = yamlutil::base64DecodeToString(blob.val());
				std::string ch, cb;
				if (!yamlutil::splitStream(cs, ch, cb))
				{
					why = "client blob is not a two-document stream";
					return false;
				}
				auto cht = yamlutil::parseMap(ch);
				auto cbt = yamlutil::parseMap(cb);
				if (yamlutil::getInt(cht->crootref(), "saveSchema", 0) != modeSchema)
				{
					why = "client header saveSchema is not the schema of its game mode";
					return false;
				}
				if (yamlutil::getInt(cht->crootref(), "coopCampaignType", -1) != 0)
				{
					why = "client header coopCampaignType is not SEPARATE (0)";
					return false;
				}
				if (yamlutil::getInt(cbt->crootref(), "coop_save_owner_player_id", -1) != 1)
				{
					why = "client body owner id is not 1";
					return false;
				}
			}
		}
		// The detector must now classify the emitted stream as current.
		YAML::YamlRootNodeReader reader(YAML::YamlString{stream}, "<postflight>", false);
		DetectedSchema d2 = SchemaDetector::detectFromReaders(reader[0], reader[1].useIndex(), Options::getMasterUserFolder());
		if (d2.kind != DetectedSchema::Current)
		{
			why = "detector does not report current after upgrade";
			return false;
		}
		return true;
	}
	catch (const std::exception& e)
	{
		why = e.what();
		return false;
	}
}

// The upgraded save is written to a NEW file so the original is never modified
// (it stays byte-identical on disk). "<stem>_upgraded.sav", no-clobber (-2/-3...).
std::string chooseUpgradedName(const std::string& fileName)
{
	std::string base = CrossPlatform::noExt(fileName) + "_upgraded";
	std::string candidate = base + ".sav";
	int n = 2;
	while (CrossPlatform::fileExists(Options::getMasterUserFolder() + candidate))
	{
		candidate = base + "-" + std::to_string(n) + ".sav";
		++n;
	}
	return candidate;
}

////////////////////////////////////////////////////////////
//  Deep body scan for legacy co-op markers (detector v2.3)
////////////////////////////////////////////////////////////

// The distributed fork build wrote a large set of "coop" keys into EVERY save,
// solo or not: coop_gamemode/coop_save_owner_player_id/no_bases; per-soldier
// coop/coopbase/coopcraft/coopcrafttype/coopname/ownerplayerid; a RANDOM 1-100000
// coopbaseid on every base; a RANDOM 1-100000 coopUfoId on every ufo; a RANDOM
// 1-100000 coopMissionId on every mission site. Their mere presence proves
// nothing, and the random per-object ids in particular fire on a pure solo save
// the instant a UFO or mission site is on the geoscape - the worst false positive.
//
// So the scan looks ONLY for genuinely co-op-only, NON-DEFAULT per-object values -
// the ones a build can only write once a real cross-instance link is formed:
//   - a soldier/vehicle bound to a PEER base/craft: coop != 0, coopbase != -1,
//     coopcraft != -1, or a non-empty coopcrafttype;
//   - a craft carrying a peer-item cache (non-empty coopItems);
//   - a craft targeting a shared UFO/mission: coopDestUfoId/coopDestMissionId != 0
//     (Craft.cpp only writes these when the destination itself is co-op).
// coopUfoId/coopMissionId/coopbaseid are deliberately NOT scanned: they are random
// per-object noise present in solo saves too. If any strong marker is found the
// save is a real legacy co-op campaign; otherwise it is solo and loads untouched.
//
// The relevant objects live at many depths (bases[].soldiers[], deadSoldiers[],
// bases[].crafts[], transfers[], top-level ufos[]/missionSites[]), so we walk the
// whole body tree and test each map node's own keys. Returns true on the first
// strong marker; keeps the bounded recursion depth guard.
//
// The field set below is the CANONICAL co-op link taxonomy documented in
// SaveUpgradeTypes.h - keep it in sync with resetStaleLinks (SchemaStep1to2.cpp).
bool scanReaderForStrongMarker(const YAML::YamlNodeReader& node, int depth)
{
	if (!node || depth > 64)
		return false;

	if (node.isMap())
	{
		for (const YAML::YamlNodeReader& child : node.children())
		{
			std::string_view k = child.key();

			if (k == "coop")
			{
				if (child.readVal<int>(0) != 0)
					return true;
			}
			else if (k == "coopbase")
			{
				if (child.readVal<int>(-1) != -1)
					return true;
			}
			else if (k == "coopcraft")
			{
				if (child.readVal<int>(-1) != -1)
					return true;
			}
			else if (k == "coopcrafttype")
			{
				if (child.hasVal() && !child.val().empty())
					return true;
			}
			else if (k == "coopItems")
			{
				if (child.isSeq() && child.childrenCount() > 0)
					return true;
			}
			else if (k == "coopDestUfoId" || k == "coopDestMissionId")
			{
				if (child.readVal<int>(0) != 0)
					return true;
			}

			// Recurse into nested containers (soldiers, crafts, ...).
			if ((child.isMap() || child.isSeq()) && scanReaderForStrongMarker(child, depth + 1))
				return true;
		}
	}
	else if (node.isSeq())
	{
		for (const YAML::YamlNodeReader& child : node.children())
		{
			if (scanReaderForStrongMarker(child, depth + 1))
				return true;
		}
	}

	return false;
}

// Atomic write: temp then rename over the target (rename is the last step).
void atomicWriteFile(const std::string& fileName, const std::string& content)
{
	const std::string folder = Options::getMasterUserFolder();
	const std::string tmp = fileName + ".upgrade_tmp";
	if (!CrossPlatform::writeFile(folder + tmp, content))
		throw UpgradeError(UpgradeMessage("STR_SAVE_UPGRADE_ERR_WRITE", {fileName}), "failed to write temp file " + tmp);
	if (!CrossPlatform::moveFile(folder + tmp, folder + fileName))
	{
		CrossPlatform::deleteFile(folder + tmp);
		throw UpgradeError(UpgradeMessage("STR_SAVE_UPGRADE_ERR_WRITE", {fileName}), "failed to replace " + fileName);
	}
}

} // namespace (file-local)

////////////////////////////////////////////////////////////
//  SchemaDetector
////////////////////////////////////////////////////////////

DetectedSchema SchemaDetector::detectFromReaders(const YAML::YamlNodeReader& header,
												 const YAML::YamlNodeReader& body,
												 const std::string& masterUserFolder)
{
	DetectedSchema d;
	d.gamemode = body["coop_gamemode"].readVal<int>(0);
	// The schema an upgrade of this save ends at. Only a co-op save is ever
	// upgraded (every Legacy kind below is co-op by its own signal), so the
	// target is the co-op mode's schema (schemaForMode).
	d.target = schemaForMode(true, header["coopCampaignType"].readVal<int>(0), d.gamemode);
	// A PvP campaign (game mode 2 or 3 in a Separate-type save) that this build
	// plays as one world ends at SAVE_SCHEMA_PVP. A file that still holds the
	// other player's world, or the record of a battle the alien host played in
	// the X-COM player's world, keeps one world per player whatever its stamp.
	// A PvP campaign save: a co-op campaign (header "coop"; a Custom Battle
	// save carries none) of game mode 2 or 3 in a Separate-type save.
	const bool pvpSave = header["coop"].readVal(false)
		&& header["coopCampaignType"].readVal<int>(0) == 0
		&& (d.gamemode == 2 || d.gamemode == 3);
	const bool pvpToOneWorld = pvpSave && d.target == SAVE_SCHEMA_PVP;
	bool pvpTwoWorldContent = static_cast<bool>(header["coopPvpBorrowed"]);
	{
		YAML::YamlNodeReader worlds = body["coopClientSaves"];
		if (worlds && worlds.isSeq())
			for (const YAML::YamlNodeReader& entry : worlds.children())
				if (entry["blob"])
					pvpTwoWorldContent = true;
	}

	// A mid-battle save of a campaign whose host plays the aliens that this
	// build's load refuses (made by an older version, or under another battle
	// protocol) is never upgraded: the load refuses it with its own message.
	if (pvpToOneWorld && d.gamemode == 3 && header["turn"]
		&& header["coopBattleProtocol"].readVal<int>(-1) != 1)
	{
		d.kind = DetectedSchema::Current;
		d.schema = header["saveSchema"].readVal<int>(0);
		return d;
	}

	// Detector v2.3: a save is CO-OP iff a POSITIVE signal holds. There is
	// no ambiguous/weak tier and no bare coop_gamemode/saveID rule - the fork build
	// wrote those (and random per-object ids) into pure solo saves too. Anything with
	// no positive signal is Solo and must load untouched. Order matters.

	// 1. saveSchema stamp is authoritative when present.
	bool stampedOld = false;
	YAML::YamlNodeReader schemaNode = header["saveSchema"];
	if (schemaNode)
	{
		int s = schemaNode.readVal<int>(0);
		d.schema = s;
		if (s > SAVE_SCHEMA_CURRENT)
		{
			d.kind = DetectedSchema::UnknownFuture;
			return d;
		}
		// More than two players: only ever written by a build that keeps every
		// campaign as one world, so there is nothing to upgrade.
		if (s == SAVE_SCHEMA_MANY_PLAYERS)
		{
			d.kind = DetectedSchema::Current;
			return d;
		}
		// A one-world PvP save on a build that still plays its game mode as
		// one world per player.
		if (pvpSave && s > d.target)
		{
			d.kind = DetectedSchema::UnknownFuture;
			return d;
		}
		if (pvpToOneWorld)
		{
			if (s == SAVE_SCHEMA_PVP && !pvpTwoWorldContent)
			{
				d.kind = DetectedSchema::Current;
				return d;
			}
			// Every older PvP save is the host's world plus, at most, the other
			// player's world embedded in it: never the separate-file picker.
			d.kind = DetectedSchema::Legacy;
			d.variant = SchemaVariant::Embed;
			d.schema = s >= SAVE_SCHEMA_SEPARATE ? SAVE_SCHEMA_SEPARATE : 2;
			return d;
		}
		if (s == SAVE_SCHEMA_PVP || s == SAVE_SCHEMA_SEPARATE)
		{
			d.kind = DetectedSchema::Current;
			return d;
		}
		stampedOld = true; // s < CURRENT: an older stamped schema, resolve variant below
		// A PvP save of a game mode this build still plays as one world per player:
		// schema 2 is that layout, coopClientSaves included, and 2->3 only unifies
		// the cooperative Separate campaign. Load it as it is.
		const int gamemode = body["coop_gamemode"].readVal<int>(0);
		if (s == 2 && (gamemode == 2 || gamemode == 3))
		{
			d.kind = DetectedSchema::Current;
			return d;
		}
		// SHARED already is one world and is still written at schema 2. A
		// schema-2 SHARED save loads straight to the host window, so it must
		// not stop at the upgrade dialog.
		if (s == 2 && header["coopCampaignType"].readVal<int>(0) == 1)
		{
			d.kind = DetectedSchema::Current;
			return d;
		}
		// Solo games are written at schema 2 by this build and the previous
		// release alike, and every stamped co-op save carries coop:true. A
		// schema-2 save without it is a solo game and loads as it is.
		if (s == 2 && !header["coop"].readVal(false))
		{
			d.kind = DetectedSchema::Solo;
			return d;
		}
	}
	// 2. Schema-2 embedded-world save. This intermediate Separate format already
	// has coop:true and a locked roster, but still stores each client world in the
	// coopClientSaves sequence. Some builds stamped these saves as schema 2 while
	// others left them unstamped, so the sequence itself is authoritative for this
	// variant. Detect it before both the strong-marker legacy scan and the generic
	// unstamped host-authoritative rule; otherwise a stamped save can be mistaken
	// for a schema-1 dual save and incorrectly request a separate client file.
	YAML::YamlNodeReader embeddedWorlds = body["coopClientSaves"];
	if (embeddedWorlds && embeddedWorlds.isSeq())
	{
		for (const YAML::YamlNodeReader& entry : embeddedWorlds.children())
		{
			if (entry["blob"])
			{
				d.schema = 2;
				// A PvP save of a game mode this build still plays as one world
				// per player is at its own layout, so there is nothing to upgrade.
				if (d.schema >= d.target)
				{
					d.kind = DetectedSchema::Current;
					return d;
				}
				d.kind = DetectedSchema::Legacy;
				d.variant = SchemaVariant::Embed;
				return d;
			}
		}
	}

	// An unstamped PvP save of a game mode this build plays as one world.
	if (!schemaNode && pvpToOneWorld && header["coop"].readVal(false))
	{
		d.kind = DetectedSchema::Legacy;
		d.variant = SchemaVariant::Embed;
		d.schema = 2;
		return d;
	}

	// 3. Unstamped host-authoritative save: current, re-stamped on next save.
	if (!schemaNode && header["coop"].readVal(false))
	{
		d.kind = DetectedSchema::Current;
		d.schema = SAVE_SCHEMA_SEPARATE;
		return d;
	}

	// 4. Legacy embed: the client world is base64-embedded in the host body. Key on
	//    the BLOB (the actual world ingest decodes), not coopClientSaveKey (the name
	//    label): a save with a stray key but no blob has no recoverable client world,
	//    so it must NOT be classified Embed (that dead-ended in a client-name prompt
	//    the embed flow can never satisfy). Without a blob it falls through to the
	//    strong-marker scan / Solo below.
	if (static_cast<bool>(body["coopClientSaveBlob"]))
	{
		d.kind = DetectedSchema::Legacy;
		d.schema = 1;
		d.variant = SchemaVariant::Embed;
		return d;
	}

	// 5. Legacy sidecar: a non-zero saveID WITH a matching host_<saveID>_*.data file
	//    on disk. saveID alone (no sidecar) is NOT a co-op signal - it is only the
	//    input to this lookup.
	long long saveID = 0;
	body.tryRead("saveID", saveID);
	if (saveID != 0 && sidecarPresent(masterUserFolder, saveID))
	{
		d.kind = DetectedSchema::Legacy;
		d.schema = 1;
		d.variant = SchemaVariant::Sidecar;
		return d;
	}

	// 6. A genuine coop-only, non-default per-object link anywhere in the body -> a
	//    real legacy co-op campaign (the case the fork's silent-solo trap missed).
	if (scanReaderForStrongMarker(body, 0))
	{
		d.kind = DetectedSchema::Legacy;
		d.schema = 1;
		d.variant = SchemaVariant::Dual;
		return d;
	}

	// 7. A stamped older-schema save with no recognizable variant. Currently
	//    UNREACHABLE: no build ever stamped a schema < CURRENT. Kept for the
	//    framework's sake. NOTE: when a future schema step affects solo saves, this
	//    branch must NOT force the dual client-picker onto a solo save - route
	//    stamped-older solo saves to a silent/generic upgrade instead.
	if (stampedOld)
	{
		// Every save carries the schema stamp, including solo campaigns.  A
		// schema-2 solo save needs no co-op world merge and must never be routed
		// to the client-file picker merely because CURRENT advanced to 3.
		if (!header["coop"].readVal(false))
		{
			d.kind = DetectedSchema::Solo;
			d.schema = SAVE_SCHEMA_SEPARATE;
			d.variant = SchemaVariant::None;
			return d;
		}
		d.kind = DetectedSchema::Legacy;
		// Schema 2 is already host-authoritative: its client worlds are embedded
		// when SEPARATE and intentionally absent when SHARED. It never needs the
		// legacy dual-file/name prompts; 2->3 validates a missing required embed.
		d.variant = SchemaVariant::Embed;
		return d;
	}

	// 8. No co-op trace at all: an ordinary solo save (gains the stamp on next save).
	d.kind = DetectedSchema::Solo;
	d.schema = SAVE_SCHEMA_SEPARATE;
	return d;
}

DetectedSchema SchemaDetector::detect(const std::string& fileName)
{
	DetectedSchema d;
	std::string full = Options::getMasterUserFolder() + fileName;
	try
	{
		YAML::YamlRootNodeReader reader(full, false, false);
		YAML::YamlNodeReader header = reader[0];
		YAML::YamlNodeReader body = reader[1].useIndex();
		if (!header || !body)
		{
			d.kind = DetectedSchema::Malformed;
			return d;
		}
		return detectFromReaders(header, body, Options::getMasterUserFolder());
	}
	catch (...)
	{
		d.kind = DetectedSchema::Malformed;
		return d;
	}
}

////////////////////////////////////////////////////////////
//  Step registry
////////////////////////////////////////////////////////////

const std::vector<const SchemaStep*>& getSchemaSteps()
{
	static const std::vector<const SchemaStep*> steps = {
		step_1_to_2(),
		step_2_to_3(),
		step_3_to_4(),
	};
	return steps;
}

////////////////////////////////////////////////////////////
//  UpgradeRunner
////////////////////////////////////////////////////////////

UpgradeRunner::UpgradeRunner(const std::string& fileName) : _fileName(fileName)
{
}

DetectedSchema& UpgradeRunner::ensureDetected()
{
	if (!_detectedValid)
	{
		_detected = SchemaDetector::detect(_fileName);
		_detectedValid = true;
	}
	return _detected;
}

DetectedSchema UpgradeRunner::detect()
{
	return ensureDetected();
}

std::vector<InputRequest> UpgradeRunner::requiredInputs()
{
	std::vector<InputRequest> reqs;
	DetectedSchema d = ensureDetected();
	if (!d.needsUpgrade())
		return reqs;

	// A minimal set carrying the detected variant is enough for a step to decide
	// its inputs; the client world (if any) is not needed to answer this.
	SaveSet probe;
	probe.schema = d.schema;
	probe.variant = d.variant;
	probe.gamemode = d.gamemode;
	for (const SchemaStep* step : buildChain(d.schema, d.target))
	{
		std::vector<InputRequest> si = step->requiredInputs(probe);
		reqs.insert(reqs.end(), si.begin(), si.end());
	}
	return reqs;
}

PreflightResult UpgradeRunner::preflight(const UpgradeInputs& in)
{
	PreflightResult r;
	DetectedSchema d = ensureDetected();

	if (d.kind == DetectedSchema::Malformed)
	{
		r.errors.push_back("STR_SAVE_UPGRADE_ERR_UNREADABLE");
		return r;
	}
	if (d.kind == DetectedSchema::UnknownFuture)
	{
		r.errors.push_back(UpgradeMessage("STR_SAVE_UPGRADE_FUTURE", {std::to_string(d.schema)}));
		return r;
	}
	if (!d.needsUpgrade())
		return r; // current / solo: nothing to do

	std::vector<const SchemaStep*> chain = buildChain(d.schema, d.target);
	if (chain.empty() || chain.back()->toSchema() != d.target)
	{
		r.errors.push_back(UpgradeMessage("STR_SAVE_UPGRADE_ERR_NO_PATH", {std::to_string(d.schema)}));
		return r;
	}

	try
	{
		SaveSet set;
		ingestSaveSet(set, d, in, _fileName);
		for (const SchemaStep* step : chain)
		{
			step->validate(set, in, r);
			if (!r.ok())
				break;
			step->apply(set, in); // advance so later steps validate the right shape
		}
	}
	catch (const UpgradeError& e)
	{
		Log(LOG_ERROR) << "[save-upgrade] " << _fileName << " preflight failed: " << e.what();
		r.errors.push_back(e.message);
	}
	catch (const std::exception& e)
	{
		Log(LOG_ERROR) << "[save-upgrade] " << _fileName << " preflight failed: " << e.what();
		r.errors.push_back(UpgradeMessage("STR_SAVE_UPGRADE_ERR_UNEXPECTED", {e.what()}));
	}
	return r;
}

ExecuteResult UpgradeRunner::execute(const UpgradeInputs& in)
{
	ExecuteResult res;
	DetectedSchema d = ensureDetected();

	if (!d.needsUpgrade())
	{
		res.errors.push_back("STR_SAVE_UPGRADE_ERR_NOT_NEEDED");
		res.errorMessage = "Save does not need upgrading.";
		return res;
	}
	std::vector<const SchemaStep*> chain = buildChain(d.schema, d.target);
	if (chain.empty() || chain.back()->toSchema() != d.target)
	{
		res.errors.push_back(UpgradeMessage("STR_SAVE_UPGRADE_ERR_NO_PATH", {std::to_string(d.schema)}));
		res.errorMessage = "This build cannot upgrade schema " + std::to_string(d.schema) + ".";
		return res;
	}

	try
	{
		// 1. Validate the whole chain on a throwaway copy (no writes yet).
		{
			PreflightResult pf;
			SaveSet check;
			ingestSaveSet(check, d, in, _fileName);
			for (const SchemaStep* step : chain)
			{
				step->validate(check, in, pf);
				if (!pf.ok())
					break;
				step->apply(check, in);
			}
			if (!pf.ok())
			{
				res.errors = pf.errors;
				res.errorMessage = "Upgrade blocked: " + joinMessages(pf.errors);
				return res;
			}
		}

		// 2. Run the migration chain in memory. The original file is NEVER modified -
		//    the upgraded content is written to a new file (step 4), so the original
		//    stays byte-identical on disk; there is no separate backup.
		SaveSet set;
		ingestSaveSet(set, d, in, _fileName);
		for (const SchemaStep* step : chain)
			step->apply(set, in);
		res.reportLines.insert(res.reportLines.end(), set.report.begin(), set.report.end());
		{
			ryml::ConstNodeRef roster = set.host.header().find_child("coopPlayers");
			if (!roster.invalid() && roster.is_seq() && roster.num_children() > 1 && roster.child(1).has_val())
				res.clientName = std::string(roster.child(1).val().str, roster.child(1).val().len);
		}

		// 3. Distinguish the new save in the load list, then emit + post-flight verify.
		{
			std::string origName = yamlutil::getStr(set.host.header(), "name", CrossPlatform::noExt(_fileName));
			// Suffix carries the build version the save was upgraded to (same
			// identity the main menu shows, minus the "OpenXcom " prefix), e.g.
			// "name (upgraded to Extended 8.4.2 (v2025-10-06))".
			yamlutil::setStr(set.host.header(), "name", origName + " (upgraded to " OPENXCOM_VERSION_SHORT OPENXCOM_VERSION_GIT ")");
		}
		std::string upgraded = emitHostStream(set);
		std::string why;
		if (!postflightVerify(upgraded, why))
		{
			res.errors.push_back("STR_SAVE_UPGRADE_ERR_CHECK");
			res.errorMessage = "Post-flight verification failed: " + why + " (original untouched)";
			return res;
		}

		// 4. Write the upgraded content to a NEW file; the original is left untouched.
		std::string upgradedName = chooseUpgradedName(_fileName);
		atomicWriteFile(upgradedName, upgraded);
		res.upgradedPath = Options::getMasterUserFolder() + upgradedName;
		res.reportLines.push_back(UpgradeMessage("STR_SAVE_UPGRADE_BACKUP_LABEL", {upgradedName}));
		res.reportLines.push_back("STR_SAVE_UPGRADE_ORIGINAL_UNTOUCHED");
		res.success = true;
	}
	catch (const UpgradeError& e)
	{
		res.errors.push_back(e.message);
		res.errorMessage = std::string("Upgrade failed: ") + e.what();
		res.success = false;
	}
	catch (const std::exception& e)
	{
		res.errors.push_back(UpgradeMessage("STR_SAVE_UPGRADE_ERR_UNEXPECTED", {e.what()}));
		res.errorMessage = std::string("Upgrade failed: ") + e.what();
		res.success = false;
	}

	if (res.success)
		Log(LOG_INFO) << "[save-upgrade] " << _fileName << " -> " << res.upgradedPath << " (original untouched)";
	else
		Log(LOG_ERROR) << "[save-upgrade] " << _fileName << " failed: " << res.errorMessage;
	return res;
}

////////////////////////////////////////////////////////////
//  Debug self-test (disk-less)
////////////////////////////////////////////////////////////

bool runSelfTest(std::vector<std::string>& log)
{
	YAML::setGlobalErrorHandler();

	static const char* HOST_FIXTURE =
		"name: TestCoop\n"
		"version: Extended 8.4.2\n"
		"time:\n"
		"  year: 1999\n"
		"  month: 1\n"
		"  day: 1\n"
		"  hour: 12\n"
		"  minute: 0\n"
		"  second: 0\n"
		"  weekday: 6\n"
		"mods:\n"
		"  - xcom1 ver: 1.0\n"
		"---\n"
		"difficulty: 0\n"
		"coop_gamemode: 0\n"
		"saveID: 12340000\n"
		"coopClientSaveKey: host_12340000_Bob.data\n"
		"bases:\n"
		"  - name: Alpha\n"
		"    soldiers:\n"
		"      - type: STR_SOLDIER\n"
		"        id: 1\n"
		"        name: Alice\n"
		"        coopbase: 5\n"   // strong marker (coopbase != -1) on a REAL soldier (coop 0,
		"        coopname: \"\"\n"; //   so it is not a droppable peer mirror)

	static const char* CLIENT_FIXTURE =
		"name: TestCoop-client\n"
		"version: Extended 8.4.2\n"
		"time:\n"
		"  year: 1999\n"
		"  month: 1\n"
		"  day: 1\n"
		"  hour: 12\n"
		"  minute: 0\n"
		"  second: 0\n"
		"  weekday: 6\n"
		"mods:\n"
		"  - xcom1 ver: 1.0\n"
		"---\n"
		"difficulty: 0\n"
		"coop_gamemode: 0\n"
		"saveID: 12340000\n"
		"bases:\n"
		"  - name: BobBase\n"
		"    soldiers:\n"
		"      - type: STR_SOLDIER\n"
		"        id: 5\n"
		"        name: Bob\n";

	try
	{
		// 1. Detector recognizes a schema-1 legacy co-op host via its strong marker
		//    (the soldier's coop:1 peer-link). saveID alone / coopClientSaveKey alone
		//    are NOT co-op signals (detector v2.3); a genuine per-object link is.
		{
			YAML::YamlRootNodeReader r(YAML::YamlString{std::string(HOST_FIXTURE)}, "<selftest-host>", false);
			DetectedSchema d = SchemaDetector::detectFromReaders(r[0], r[1].useIndex(), std::string());
			if (d.kind != DetectedSchema::Legacy)
			{
				log.push_back("FAIL: detector did not classify schema-1 legacy co-op host");
				return false;
			}
			log.push_back("OK: detector classified schema-1 legacy co-op host (strong marker)");
		}

		// 2. Run the 1->2 transform directly on a SaveSet.
		SaveSet set;
		set.schema = 1;
		set.variant = SchemaVariant::Embed;
		set.host.ingestStream(std::string(HOST_FIXTURE));
		set.saveID = yamlutil::getInt(set.host.body(), "saveID", 0);
		set.gamemode = static_cast<int>(yamlutil::getInt(set.host.body(), "coop_gamemode", 0));
		{
			ClientWorld cw;
			cw.name = "Bob";
			cw.world.ingestStream(std::string(CLIENT_FIXTURE));
			set.clients.push_back(std::move(cw));
		}
		UpgradeInputs in;
		in.hostName = "Host";
		in.clientName = "Bob";
		step_1_to_2()->apply(set, in);

		if (!yamlutil::getBool(set.host.header(), "coop", false))
		{
			log.push_back("FAIL: host header coop not set");
			return false;
		}
		if (yamlutil::getInt(set.host.header(), "saveSchema", 0) != 2)
		{
			log.push_back("FAIL: 1->2 did not stamp schema 2");
			return false;
		}
		if (yamlutil::getInt(set.host.body(), "coop_save_owner_player_id", -1) != 0)
		{
			log.push_back("FAIL: host owner id not 0");
			return false;
		}
		if (yamlutil::hasKey(set.host.body(), "coopClientSaveKey"))
		{
			log.push_back("FAIL: coopClientSaveKey not removed");
			return false;
		}
		if (set.roster.size() != 2 || set.roster[0] != "Host" || set.roster[1] != "Bob")
		{
			log.push_back("FAIL: roster not [\"Host\", \"Bob\"]");
			return false;
		}
		if (set.saveID < 10000000000000LL)
		{
			log.push_back("FAIL: saveID not minted as YYYYMMDDHHMMSS");
			return false;
		}
		// host soldier tagged + coopname filled
		{
			ryml::ConstNodeRef s = set.host.body().find_child("bases").child(0).find_child("soldiers").child(0);
			if (yamlutil::getInt(s, "ownerplayerid", -1) != 0)
			{
				log.push_back("FAIL: host soldier ownerplayerid not 0");
				return false;
			}
			if (yamlutil::getStr(s, "coopname", "") != "Alice")
			{
				log.push_back("FAIL: host soldier coopname not filled");
				return false;
			}
		}
		// client tagged owner 1
		if (set.clients.size() != 1 || yamlutil::getInt(set.clients[0].world.body(), "coop_save_owner_player_id", -1) != 1)
		{
			log.push_back("FAIL: client owner id not 1");
			return false;
		}
		log.push_back("OK: 1->2 transform tagged host/client and minted identity");

		// 3. Merge the schema-2 client world into the authoritative host world.
		step_2_to_3()->apply(set, in);
		if (yamlutil::getInt(set.host.header(), "saveSchema", 0) != SAVE_SCHEMA_SEPARATE
			|| !set.clients.empty())
		{
			log.push_back("FAIL: 2->3 did not stamp current schema and remove client worlds");
			return false;
		}
		ryml::ConstNodeRef mergedBases = set.host.body().find_child("bases");
		if (mergedBases.invalid() || mergedBases.num_children() != 2
			|| yamlutil::getStr(mergedBases.child(0), "ownerplayername", "") != "Host"
			|| yamlutil::getStr(mergedBases.child(1), "ownerplayername", "") != "Bob")
		{
			log.push_back("FAIL: 2->3 did not merge owner-tagged bases");
			return false;
		}
		log.push_back("OK: 2->3 merged client base into the host world");

		// 4. Emit + post-flight verify (no blobs, detector reports current).
		std::string emitted = emitHostStream(set);
		std::string why;
		if (!postflightVerify(emitted, why))
		{
			log.push_back("FAIL: post-flight - " + why);
			return false;
		}
		log.push_back("OK: emit + post-flight verified");
		return true;
	}
	catch (const std::exception& e)
	{
		log.push_back(std::string("EXCEPTION: ") + e.what());
		return false;
	}
}

} // namespace SaveUpgrade

} // namespace OpenXcom
