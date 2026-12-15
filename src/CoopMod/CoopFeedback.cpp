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
#include "CoopFeedback.h"
#include <algorithm>
#include <cctype>
#include <chrono>
#include <cstring>
#include <ctime>
#include <deque>
#include <list>
#include <mutex>
#include <sstream>
#include <thread>
#include <tuple>
#include <utility>
#include <SDL.h>
#include "../lodepng.h"
#include "../Engine/CrossPlatform.h"
#include "../Engine/Game.h"
#include "../Engine/Language.h"
#include "../Engine/Logger.h"
#include "../Engine/Options.h"
#include "../Engine/Screen.h"
#include "../Engine/State.h"
#include "../Engine/Unicode.h"
#include "../Interface/Cursor.h"
#include "../Interface/Text.h"
#include "../Menu/PauseState.h"
#include "../Mod/Mod.h"
#include "ChatMenu.h"
#include "CoopReport.h"
#include "CoopReportUpload.h"
#include "FeedbackState.h"
#include "SharedEcon.h"
#include "connectionTCP.h"

namespace OpenXcom
{

namespace CoopFeedback
{

namespace
{

/// The draft format this game writes and reads.
const int DRAFT_VERSION = 1;
/// A changed text is written to disk this long after the first unsaved change.
const Uint32 DRAFT_SAVE_MS = 1000;

struct KindState
{
	bool loaded = false;
	std::string dir;          ///< the folder the draft was read from
	Draft draft;
	bool dirty = false;       ///< the texts changed since the last write
	Uint32 dirtySince = 0;
	bool sending = false;
	Status status = Status::Idle;
	Reason reason = Reason::None;
	int http = 0;
};

KindState g_kinds[2];
/// A lower image limit set by a test (feedback_image_limit); 0 when none is set.
long long g_imageLimitOverride = 0;

/// The last screenshot the screenshot key took, for the test probe.
struct Capture
{
	bool taken = false;
	std::string screen;   ///< the top screen it shows
	std::string result;   ///< what addShot answered ("added", "too_large", ...)
	int width = 0, height = 0;
	int frameBpp = 0;     ///< the frame's bits per pixel
	int depth = 0;        ///< the PNG's bits per pixel
	long long bytes = 0;
	double encodeMs = 0;  ///< copying the frame and encoding the PNG
	double totalMs = 0;   ///< and adding it to the draft (the file and draft.json written)
};

/// Screenshot mode (beginShotMode).
struct ShotMode
{
	bool active = false;
	Kind kind = Kind::Bug;
	bool capturePending = false;  ///< the key was pressed: the next drawn frame is captured
	bool reopenPending = false;   ///< the form opens again in the next think()
	Kind reopenKind = Kind::Bug;
	SDLKey latch = SDLK_UNKNOWN;  ///< the key whose repeats and release are taken until its release
	Capture last;
	bool tooLarge = false;        ///< the last capture was refused for the image limit and the form has not said so
	Kind tooLargeKind = Kind::Bug;
	// the reminder's lines, laid out for one frame width, key and language
	std::vector<Text *> lines;
	int linesWidth = 0;
	SDLKey linesKey = SDLK_UNKNOWN;
	Language *linesLang = nullptr;
	SDL_Rect linesBox = {0, 0, 0, 0};  ///< the lines' letters, 2 pixels larger on every side, from the lines' top
	SDL_Rect linesRect = {0, 0, 0, 0}; ///< linesBox where the last frame put the lines
	int chatBottom = 0;                ///< the row under the co-op chat's lowest line in the last frame, 0 with none
	bool reminderShown = false;        ///< the last frame drew the lines (the mouse was not on them)
};

ShotMode g_mode;

KindState &kindState(Kind kind)
{
	return g_kinds[kind == Kind::Feature ? 1 : 0];
}

const char *kindName(Kind kind)
{
	return kind == Kind::Feature ? "feature" : "bug";
}

// ---- finished sends: written by the worker thread, read by think() -------------------------------

struct Finished
{
	Kind kind = Kind::Bug;
	CoopReport::UploadResult result;
	std::vector<std::string> files; ///< deleted when the send succeeded: the sent screenshots and draft.json
};

std::mutex &doneMutex()
{
	static std::mutex *m = new std::mutex(); // never freed: a worker may still finish during exit
	return *m;
}

std::deque<Finished> &doneQueue()
{
	static std::deque<Finished> *q = new std::deque<Finished>();
	return *q;
}

// ---- files -----------------------------------------------------------------------------------------------

std::string localTime(const char *format)
{
	std::time_t t = std::time(nullptr);
	std::tm local{};
	if (const std::tm *p = std::localtime(&t))
		local = *p;
	char buf[40] = {0};
	if (std::strftime(buf, sizeof(buf), format, &local) == 0)
		return "unknown";
	return buf;
}

/// A whole file's bytes; false when it is missing or cannot be read.
bool readBytes(const std::string &path, std::string &out)
{
	out.clear();
	if (!CrossPlatform::fileExists(path))
		return false;
	try
	{
		RawData raw = CrossPlatform::readFileRaw(path);
		out.assign((const char *)raw.data(), raw.size());
		return true;
	}
	catch (...)
	{
		return false;
	}
}

/// Creates <master user folder>/feedback/ and the kind's folder in it.
bool ensureFolder(const std::string &dir)
{
	if (CrossPlatform::folderExists(dir))
		return true;
	std::string parent = dir.substr(0, dir.size() - 1);
	parent = parent.substr(0, parent.find_last_of('/') + 1);
	if (!CrossPlatform::folderExists(parent))
		CrossPlatform::createFolder(parent);
	CrossPlatform::createFolder(dir);
	if (CrossPlatform::folderExists(dir))
		return true;
	Log(LOG_ERROR) << "[coop-feedback] cannot create " << dir;
	return false;
}

/// A screenshot's file name as a draft lists it: "shot-<digits>.png", nothing else (no folders).
bool isShotName(const std::string &name)
{
	const std::string head = "shot-", tail = ".png";
	if (name.size() <= head.size() + tail.size() || name.compare(0, head.size(), head) != 0
		|| name.compare(name.size() - tail.size(), tail.size(), tail) != 0)
		return false;
	for (size_t i = head.size(); i < name.size() - tail.size(); ++i)
	{
		if (name[i] < '0' || name[i] > '9')
			return false;
	}
	return true;
}

/// A new screenshot name from the wall clock in milliseconds, one that no file and no listed shot has.
std::string newShotName(const KindState &ks)
{
	long long ms = (long long)std::chrono::duration_cast<std::chrono::milliseconds>(
		std::chrono::system_clock::now().time_since_epoch()).count();
	for (;; ++ms)
	{
		const std::string name = "shot-" + std::to_string(ms) + ".png";
		bool listed = false;
		for (const Shot &s : ks.draft.shots)
			listed = listed || s.file == name;
		if (!listed && !CrossPlatform::fileExists(ks.dir + name))
			return name;
	}
}

std::string cutCodePoints(const std::string &text, size_t max)
{
	return Unicode::codePointLengthUTF8(text) > max ? Unicode::codePointSubstrUTF8(text, 0, max) : text;
}

/// True when the text has no character but white space (as the relay counts white space).
bool isBlank(const std::string &text)
{
	for (UCode c : Unicode::convUtf8ToUtf32(text))
	{
		const bool space = (c >= 0x09 && c <= 0x0D) || c == 0x20 || c == 0xA0 || c == 0x1680 || (c >= 0x2000 && c <= 0x200A)
			|| c == 0x2028 || c == 0x2029 || c == 0x202F || c == 0x205F || c == 0x3000 || c == 0xFEFF;
		if (!space)
			return false;
	}
	return true;
}

std::string compactJson(const Json::Value &v, const char *indentation)
{
	Json::StreamWriterBuilder b;
	b["indentation"] = indentation;
	b["emitUTF8"] = true; // non-ASCII text as UTF-8, not \u escapes
	return Json::writeString(b, v);
}

bool writeDraft(KindState &ks, Kind kind)
{
	if (ks.sending)
		return false;
	const std::string path = ks.dir + "draft.json";
	const Draft &d = ks.draft;
	if (d.description.empty() && d.contact.empty() && d.shots.empty() && !CrossPlatform::fileExists(path))
	{
		ks.dirty = false;
		return true;
	}
	if (!ensureFolder(ks.dir))
		return false;
	Json::Value root(Json::objectValue);
	root["version"] = DRAFT_VERSION;
	root["description"] = d.description;
	root["contact"] = d.contact;
	Json::Value shots(Json::arrayValue);
	for (const Shot &s : d.shots)
	{
		Json::Value e(Json::objectValue);
		e["file"] = s.file;
		e["screen"] = s.screen;
		e["taken"] = s.taken;
		shots.append(e);
	}
	root["shots"] = shots;
	const std::string tmp = path + ".tmp";
	if (!CrossPlatform::writeFile(tmp, compactJson(root, "\t") + "\n") || !CrossPlatform::moveFile(tmp, path))
	{
		Log(LOG_ERROR) << "[coop-feedback] cannot write the " << kindName(kind) << " draft " << path;
		return false;
	}
	ks.dirty = false;
	return true;
}

/// Reads the kind's draft from its folder on first use (and again if the master mod, so the folder, changed).
/// A draft.json that does not parse or has an unknown version is renamed draft-unreadable-<time>.json and the draft
/// starts empty. After a good parse, PNGs the draft does not list and a leftover draft.json.tmp are deleted, and
/// listed files that are missing are dropped.
void load(Kind kind)
{
	KindState &ks = kindState(kind);
	const std::string dir = folder(kind);
	if (ks.sending || (ks.loaded && ks.dir == dir))
		return;
	if (ks.loaded && ks.dirty)
		writeDraft(ks, kind);
	ks.loaded = true;
	ks.dir = dir;
	ks.draft = Draft();
	ks.dirty = false;
	ks.status = Status::Idle;
	ks.reason = Reason::None;
	ks.http = 0;
	const std::string path = dir + "draft.json";
	if (!CrossPlatform::fileExists(path))
		return;
	std::string text;
	Json::Value root;
	bool good = readBytes(path, text);
	if (good)
	{
		Json::CharReaderBuilder b;
		std::string errs;
		std::istringstream in(text);
		good = Json::parseFromStream(b, in, &root, &errs) && root.isObject() && root["version"].isInt()
			&& root["version"].asInt() == DRAFT_VERSION;
	}
	if (!good)
	{
		const std::string stamp = localTime("%Y%m%d-%H%M%S");
		std::string aside = dir + "draft-unreadable-" + stamp + ".json";
		for (int n = 2; CrossPlatform::fileExists(aside); ++n)
			aside = dir + "draft-unreadable-" + stamp + "-" + std::to_string(n) + ".json";
		const bool moved = CrossPlatform::moveFile(path, aside);
		Log(LOG_WARNING) << "[coop-feedback] the " << kindName(kind) << " draft cannot be read; "
						 << (moved ? "kept as " + aside : std::string("it stays as ") + path) << "; starting an empty one";
		return;
	}
	Draft &d = ks.draft;
	d.description = cutCodePoints(root["description"].isString() ? root["description"].asString() : std::string(), MAX_DESCRIPTION);
	d.contact = cutCodePoints(root["contact"].isString() ? root["contact"].asString() : std::string(), MAX_CONTACT);
	bool dropped = false;
	const Json::Value &list = root["shots"];
	for (Json::ArrayIndex i = 0; list.isArray() && i < list.size(); ++i)
	{
		const Json::Value &e = list[i];
		Shot s;
		s.file = e.isObject() && e["file"].isString() ? e["file"].asString() : std::string();
		bool listed = false;
		for (const Shot &other : d.shots)
			listed = listed || other.file == s.file;
		std::string bytes;
		if (d.shots.size() >= MAX_SHOTS || listed || !isShotName(s.file) || !readBytes(dir + s.file, bytes))
		{
			dropped = true;
			continue;
		}
		s.screen = e["screen"].isString() ? e["screen"].asString() : std::string();
		s.taken = e["taken"].isString() ? e["taken"].asString() : std::string();
		s.bytes = (long long)bytes.size();
		d.shots.push_back(s);
	}
	try
	{
		for (const auto &f : CrossPlatform::getFolderContents(dir, "png"))
		{
			const std::string &name = std::get<0>(f);
			bool listed = false;
			for (const Shot &s : d.shots)
				listed = listed || s.file == name;
			if (!std::get<1>(f) && !listed && CrossPlatform::deleteFile(dir + name))
				Log(LOG_INFO) << "[coop-feedback] deleted " << dir + name << ": the " << kindName(kind) << " draft does not list it";
		}
	}
	catch (...)
	{
	}
	if (CrossPlatform::fileExists(path + ".tmp"))
		CrossPlatform::deleteFile(path + ".tmp");
	if (dropped)
		writeDraft(ks, kind);
	Log(LOG_INFO) << "[coop-feedback] " << kindName(kind) << " draft read: " << d.shots.size() << " screenshots";
}

/// The screen a report is about: the top screen that is neither a report form (or one of its dialogs) nor the pause
/// menu.
std::string sessionScreen(Game *game)
{
	if (!game)
		return std::string();
	const std::list<State *> &states = game->getStates();
	for (auto it = states.rbegin(); it != states.rend(); ++it)
	{
		if (dynamic_cast<PauseState *>(*it) == nullptr && !FeedbackState::isFormScreen(*it))
			return SharedEcon::reportScreenName(*it);
	}
	return std::string();
}

} // namespace

// ---- the draft ------------------------------------------------------------------------------------------------

std::string folder(Kind kind)
{
	return Options::getMasterUserFolder() + "feedback/" + kindName(kind) + "/";
}

const Draft &draft(Kind kind)
{
	load(kind);
	return kindState(kind).draft;
}

bool setText(Kind kind, const std::string &description, const std::string &contact)
{
	load(kind);
	KindState &ks = kindState(kind);
	if (ks.sending)
		return false;
	const std::string desc = cutCodePoints(description, MAX_DESCRIPTION);
	const std::string cont = cutCodePoints(contact, MAX_CONTACT);
	if (desc == ks.draft.description && cont == ks.draft.contact)
		return true;
	ks.draft.description = desc;
	ks.draft.contact = cont;
	if (!ks.dirty)
	{
		ks.dirty = true;
		ks.dirtySince = SDL_GetTicks();
	}
	ks.status = Status::Idle;
	return true;
}

AddResult addShot(Kind kind, const std::string &png, const std::string &screen)
{
	load(kind);
	KindState &ks = kindState(kind);
	if (ks.sending)
		return AddResult::Sending;
	if (ks.draft.shots.size() >= MAX_SHOTS)
		return AddResult::Full;
	unsigned w = 0, h = 0;
	lodepng::State png_state;
	if (png.empty() || lodepng_inspect(&w, &h, &png_state, (const unsigned char *)png.data(), png.size()) != 0)
		return AddResult::NotPng;
	if (imageBytes(kind) + (long long)png.size() > imageLimit())
	{
		ks.status = Status::TooLarge;
		Log(LOG_INFO) << "[coop-feedback] " << kindName(kind) << " screenshot refused: " << imageBytes(kind) << " + "
					  << png.size() << " bytes would pass the limit of " << imageLimit();
		return AddResult::TooLarge;
	}
	if (!ensureFolder(ks.dir))
		return AddResult::WriteFailed;
	Shot s;
	s.file = newShotName(ks);
	s.screen = screen;
	s.taken = localTime("%Y-%m-%d %H:%M:%S");
	s.bytes = (long long)png.size();
	if (!CrossPlatform::writeFile(ks.dir + s.file, png))
		return AddResult::WriteFailed;
	ks.draft.shots.push_back(s);
	ks.status = Status::Idle;
	writeDraft(ks, kind);
	Log(LOG_INFO) << "[coop-feedback] " << kindName(kind) << " screenshot added: " << s.file << " (" << s.screen << ", "
				  << s.bytes << " bytes)";
	return AddResult::Added;
}

bool removeShot(Kind kind, std::size_t index)
{
	load(kind);
	KindState &ks = kindState(kind);
	if (ks.sending || index >= ks.draft.shots.size())
		return false;
	CrossPlatform::deleteFile(ks.dir + ks.draft.shots[index].file);
	ks.draft.shots.erase(ks.draft.shots.begin() + index);
	ks.status = Status::Idle;
	writeDraft(ks, kind);
	return true;
}

bool clear(Kind kind)
{
	load(kind);
	KindState &ks = kindState(kind);
	if (ks.sending)
		return false;
	for (const Shot &s : ks.draft.shots)
		CrossPlatform::deleteFile(ks.dir + s.file);
	if (CrossPlatform::fileExists(ks.dir + "draft.json"))
		CrossPlatform::deleteFile(ks.dir + "draft.json");
	ks.draft = Draft();
	ks.dirty = false;
	ks.status = Status::Idle;
	Log(LOG_INFO) << "[coop-feedback] " << kindName(kind) << " draft cleared";
	return true;
}

bool saveDraft(Kind kind)
{
	load(kind);
	KindState &ks = kindState(kind);
	return writeDraft(ks, kind);
}

long long imageBytes(Kind kind)
{
	long long total = 0;
	for (const Shot &s : draft(kind).shots)
		total += s.bytes;
	return total;
}

long long imageLimit()
{
	return g_imageLimitOverride > 0 ? g_imageLimitOverride : IMAGE_LIMIT_BYTES;
}

bool isSending(Kind kind)
{
	return kindState(kind).sending;
}

Status status(Kind kind)
{
	return kindState(kind).status;
}

Reason reason(Kind kind)
{
	return kindState(kind).reason;
}

int httpStatus(Kind kind)
{
	return kindState(kind).http;
}

std::string statusText(Kind kind, Language *lang)
{
	if (!lang)
		return std::string();
	const KindState &ks = kindState(kind);
	switch (ks.status)
	{
	case Status::Sent:
		return lang->getString(kind == Kind::Feature ? "STR_COOP_FEEDBACK_THANKS_FEATURE" : "STR_COOP_FEEDBACK_THANKS_BUG");
	case Status::TooLarge:
		return lang->getString("STR_COOP_FEEDBACK_TOO_LARGE");
	case Status::Failed:
	{
		std::string why;
		if (ks.reason == Reason::Busy)
			why = lang->getString("STR_COOP_FEEDBACK_REASON_BUSY");
		else if (ks.reason == Reason::Refused)
			why = lang->getString("STR_COOP_FEEDBACK_REASON_REFUSED").arg(ks.http);
		else
			why = lang->getString("STR_COOP_FEEDBACK_REASON_OFFLINE");
		return lang->getString("STR_COOP_FEEDBACK_FAILED").arg(why);
	}
	default:
		return std::string();
	}
}

bool hasDescription(Kind kind)
{
	return !isBlank(draft(kind).description);
}

// ---- sending ------------------------------------------------------------------------------------------------------

SendResult send(Game *game, Kind kind)
{
	load(kind);
	KindState &ks = kindState(kind);
	if (ks.sending)
		return SendResult::Sending;
	if (isBlank(ks.draft.description))
		return SendResult::Blank;

	// the snapshot: every screenshot's bytes (a file gone from disk leaves the draft)
	std::vector<SharedEcon::FeedbackShot> shots;
	std::vector<std::string> files;
	long long total = 0;
	bool dropped = false;
	for (auto it = ks.draft.shots.begin(); it != ks.draft.shots.end();)
	{
		SharedEcon::FeedbackShot shot;
		if (!readBytes(ks.dir + it->file, shot.png) || shot.png.empty())
		{
			Log(LOG_WARNING) << "[coop-feedback] " << kindName(kind) << " screenshot " << it->file << " is gone; dropped";
			it = ks.draft.shots.erase(it);
			dropped = true;
			continue;
		}
		shot.screen = it->screen;
		shot.taken = it->taken;
		total += (long long)shot.png.size();
		files.push_back(ks.dir + it->file);
		shots.push_back(std::move(shot));
		++it;
	}
	if (dropped || ks.dirty)
		writeDraft(ks, kind);
	if (shots.size() > MAX_SHOTS || total > imageLimit())
	{
		ks.status = Status::TooLarge;
		return SendResult::TooLarge;
	}
	const std::string zip = SharedEcon::writeFeedbackBundle(kindName(kind), ks.draft.description, ks.draft.contact, shots,
		sessionScreen(game));
	if (zip.empty())
		return SendResult::BundleFailed;

	Json::Value meta(Json::objectValue);
	meta["description"] = ks.draft.description;
	meta["contact"] = ks.draft.contact;
	Json::Value screens(Json::arrayValue);
	for (const SharedEcon::FeedbackShot &s : shots)
		screens.append(s.screen);
	meta["screens"] = screens;
	std::string body = compactJson(meta, "");
	std::string parts = "meta:" + std::to_string(body.size());
	for (const SharedEcon::FeedbackShot &s : shots)
	{
		parts += ",png:" + std::to_string(s.png.size());
		body += s.png;
	}
	parts += ",zip:" + std::to_string(zip.size());
	body += zip;
	shots.clear();
	files.push_back(ks.dir + "draft.json");

	const std::string url = CoopReport::relayUrl();
	const std::string version = CoopReport::reportVersion();
	ks.sending = true;
	ks.status = Status::Sending;
	ks.reason = Reason::None;
	ks.http = 0;
	Log(LOG_INFO) << "[coop-feedback] send " << kindName(kind) << ": " << parts << " to "
				  << (url.empty() ? std::string("(none: test harness)") : url);
	const std::string header = kindName(kind);
	std::thread([kind, url, version, header, parts, files, body = std::move(body)]() {
		Finished done;
		done.kind = kind;
		done.files = files;
		if (url.empty())
		{
			done.result.error = "no report URL (test harness)";
		}
		else
		{
			std::vector<std::pair<std::string, std::string> > headers;
			headers.push_back(std::make_pair("X-Report-Kind", header));
			headers.push_back(std::make_pair("X-Game-Version", version));
			headers.push_back(std::make_pair("X-Report-Parts", parts));
			done.result = CoopReport::httpPost(url, "application/x-oxc-feedback", headers, body);
		}
		std::lock_guard<std::mutex> lock(doneMutex());
		doneQueue().push_back(done);
	}).detach();
	return SendResult::Started;
}

void think(Game *game)
{
	std::deque<Finished> done;
	{
		std::lock_guard<std::mutex> lock(doneMutex());
		done.swap(doneQueue());
	}
	for (const Finished &f : done)
	{
		KindState &ks = kindState(f.kind);
		ks.sending = false;
		ks.http = f.result.status;
		const bool bug = f.kind == Kind::Bug;
		std::string line;
		if (f.result.ok)
		{
			for (const std::string &path : f.files)
			{
				if (CrossPlatform::fileExists(path))
					CrossPlatform::deleteFile(path);
			}
			ks.draft = Draft();
			ks.dirty = false;
			ks.status = Status::Sent;
			ks.reason = Reason::None;
			Log(LOG_INFO) << "[coop-feedback] sent " << kindName(f.kind) << " http=" << f.result.status;
			if (game && game->getLanguage())
				line = game->getLanguage()->getString(bug ? "STR_COOP_FEEDBACK_NOTICE_SENT_BUG" : "STR_COOP_FEEDBACK_NOTICE_SENT_FEATURE");
		}
		else
		{
			ks.status = Status::Failed;
			ks.reason = f.result.status == 0 ? Reason::Offline : (f.result.status == 429 ? Reason::Busy : Reason::Refused);
			Log(LOG_WARNING) << "[coop-feedback] send failed " << kindName(f.kind) << " http=" << f.result.status << ": "
							 << f.result.error;
			if (game && game->getLanguage())
				line = game->getLanguage()->getString(bug ? "STR_COOP_FEEDBACK_NOTICE_FAILED_BUG" : "STR_COOP_FEEDBACK_NOTICE_FAILED_FEATURE");
		}
		// the kind's open form shows the result itself; without one a corner notice gives it
		if (!line.empty() && FeedbackState::find(game, f.kind) == nullptr)
			CoopReport::showFeedbackNotice(game, bug ? 0 : 1, line, !f.result.ok);
	}
	for (Kind kind : {Kind::Bug, Kind::Feature})
	{
		KindState &ks = kindState(kind);
		if (ks.loaded && ks.dirty && !ks.sending && SDL_GetTicks() - ks.dirtySince >= DRAFT_SAVE_MS)
			writeDraft(ks, kind);
	}
	// screenshot mode ended by the key: the form opens again over the screen the player is on
	if (g_mode.reopenPending && game)
	{
		g_mode.reopenPending = false;
		FeedbackState::open(game, g_mode.reopenKind);
	}
}

// ---- screenshot mode ----------------------------------------------------------------------------------------------

namespace
{

/// Deletes the reminder's laid-out lines.
void clearShotLines()
{
	for (Text *t : g_mode.lines)
		delete t;
	g_mode.lines.clear();
	g_mode.linesWidth = 0;
	g_mode.linesKey = SDLK_UNKNOWN;
	g_mode.linesLang = nullptr;
	g_mode.linesBox = {0, 0, 0, 0};
	g_mode.linesRect = {0, 0, 0, 0};
	g_mode.chatBottom = 0;
	g_mode.reminderShown = false;
}

/// The box round the letters of a text drawn with color 0 (the font's shades 1-3), from its top-left corner; w 0 when
/// it has none.
SDL_Rect letterBox(Text *text)
{
	SDL_Rect box = {0, 0, 0, 0};
	SDL_Surface *s = text->getSurface();
	if (!s)
		return box;
	int x0 = s->w, y0 = s->h, x1 = -1, y1 = -1;
	for (int y = 0; y < s->h; ++y)
	{
		const Uint8 *row = (const Uint8 *)s->pixels + y * s->pitch;
		for (int x = 0; x < s->w; ++x)
		{
			if (row[x] >= 1 && row[x] <= 3)
			{
				x0 = std::min(x0, x);
				x1 = std::max(x1, x);
				y0 = std::min(y0, y);
				y1 = std::max(y1, y);
			}
		}
	}
	if (x1 >= 0)
		box = {(Sint16)x0, (Sint16)y0, (Uint16)(x1 - x0 + 1), (Uint16)(y1 - y0 + 1)};
	return box;
}

/// The frame's pixels as a PNG: an 8-bit frame with @a palette as a palette PNG, a 32-bit frame as a 24-bit RGB PNG.
/// Rows are read through the frame's pitch. Empty for any other depth or when encoding fails.
std::string encodeFrame(SDL_Surface *frame, const SDL_Color *palette)
{
	const int w = frame->w, h = frame->h;
	const int bytes = frame->format->BytesPerPixel;
	if (w <= 0 || h <= 0 || (bytes != 1 && bytes != 4) || (bytes == 1 && !palette))
		return std::string();
	std::vector<unsigned char> raw;
	lodepng::State state;
	state.encoder.auto_convert = 0; // the colour type below, whatever the pixels hold
	if (SDL_MUSTLOCK(frame)) SDL_LockSurface(frame);
	if (bytes == 1)
	{
		raw.resize((size_t)w * h);
		for (int y = 0; y < h; ++y)
			memcpy(&raw[(size_t)y * w], (const Uint8 *)frame->pixels + (size_t)y * frame->pitch, (size_t)w);
		for (int i = 0; i < 256; ++i)
		{
			lodepng_palette_add(&state.info_png.color, palette[i].r, palette[i].g, palette[i].b, 255);
			lodepng_palette_add(&state.info_raw, palette[i].r, palette[i].g, palette[i].b, 255);
		}
		state.info_png.color.colortype = LCT_PALETTE;
		state.info_raw.colortype = LCT_PALETTE;
	}
	else
	{
		const SDL_PixelFormat *f = frame->format;
		raw.resize((size_t)w * h * 3);
		unsigned char *out = raw.data();
		for (int y = 0; y < h; ++y)
		{
			const Uint32 *row = (const Uint32 *)((const Uint8 *)frame->pixels + (size_t)y * frame->pitch);
			for (int x = 0; x < w; ++x)
			{
				const Uint32 p = row[x];
				*out++ = (unsigned char)(((p & f->Rmask) >> f->Rshift) << f->Rloss);
				*out++ = (unsigned char)(((p & f->Gmask) >> f->Gshift) << f->Gloss);
				*out++ = (unsigned char)(((p & f->Bmask) >> f->Bshift) << f->Bloss);
			}
		}
		state.info_png.color.colortype = LCT_RGB;
		state.info_raw.colortype = LCT_RGB;
	}
	if (SDL_MUSTLOCK(frame)) SDL_UnlockSurface(frame);
	state.info_png.color.bitdepth = 8;
	state.info_raw.bitdepth = 8;
	std::vector<unsigned char> png;
	const unsigned error = lodepng::encode(png, raw, (unsigned)w, (unsigned)h, state);
	if (error)
	{
		Log(LOG_ERROR) << "[coop-feedback] screenshot not encoded: " << lodepng_error_text(error);
		return std::string();
	}
	return std::string(png.begin(), png.end());
}

double msSince(const std::chrono::steady_clock::time_point &t0)
{
	return std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - t0).count();
}

} // namespace

void beginShotMode(Kind kind)
{
	g_mode.active = true;
	g_mode.kind = kind;
	g_mode.capturePending = false;
	g_mode.reopenPending = false;
	g_mode.tooLarge = false;
	Log(LOG_INFO) << "[coop-feedback] screenshot mode on (" << kindName(kind) << ")";
}

void endShotMode()
{
	if (g_mode.active)
		Log(LOG_INFO) << "[coop-feedback] screenshot mode off";
	g_mode.active = false;
	g_mode.capturePending = false;
	g_mode.reopenPending = false;
	clearShotLines();
}

bool shotModeActive()
{
	return g_mode.active;
}

bool takeShotTooLarge(Kind kind)
{
	if (!g_mode.tooLarge || g_mode.tooLargeKind != kind)
		return false;
	g_mode.tooLarge = false;
	return true;
}

bool handleShotKey(const SDL_Event &ev)
{
	if (ev.type != SDL_KEYDOWN && ev.type != SDL_KEYUP)
		return false;
	const SDLKey sym = ev.key.keysym.sym;
	// the rest of a press the mode took: its repeats and its release
	if (g_mode.latch != SDLK_UNKNOWN && sym == g_mode.latch)
	{
		if (ev.type == SDL_KEYUP)
			g_mode.latch = SDLK_UNKNOWN;
		return true;
	}
	if (!g_mode.active || ev.type != SDL_KEYDOWN || sym == SDLK_UNKNOWN || sym != Options::keyScreenshot)
		return false;
	g_mode.latch = sym;
	if (ev.key.keysym.mod & KMOD_SHIFT)
	{
		// back to the report without a screenshot
		const Kind kind = g_mode.kind;
		endShotMode();
		g_mode.reopenKind = kind;
		g_mode.reopenPending = true;
	}
	else
	{
		g_mode.capturePending = true;
	}
	return true;
}

void captureShot(Game *game, SDL_Surface *frame)
{
	if (!g_mode.active || !g_mode.capturePending || !game || !frame)
		return;
	const auto t0 = std::chrono::steady_clock::now();
	const Kind kind = g_mode.kind;
	const std::list<State *> &states = game->getStates();
	Capture c;
	c.taken = true;
	c.screen = states.empty() ? std::string() : SharedEcon::reportScreenName(states.back());
	c.width = frame->w;
	c.height = frame->h;
	c.frameBpp = frame->format->BitsPerPixel;
	const std::string png = encodeFrame(frame, game->getScreen() ? game->getScreen()->getPalette() : nullptr);
	c.encodeMs = msSince(t0);
	c.bytes = (long long)png.size();
	c.depth = png.empty() ? 0 : (frame->format->BytesPerPixel == 1 ? 8 : 24);
	if (png.empty())
	{
		c.result = "not_encoded";
	}
	else
	{
		switch (addShot(kind, png, c.screen))
		{
		case AddResult::Added: c.result = "added"; break;
		case AddResult::Sending: c.result = "sending"; break;
		case AddResult::Full: c.result = "full"; break;
		case AddResult::TooLarge:
			c.result = "too_large";
			g_mode.tooLarge = true;
			g_mode.tooLargeKind = kind;
			break;
		case AddResult::NotPng: c.result = "not_png"; break;
		default: c.result = "write_failed"; break;
		}
	}
	c.totalMs = msSince(t0);
	g_mode.last = c;
	Log(LOG_INFO) << "[coop-feedback] screenshot of " << c.screen << " " << c.width << "x" << c.height << " at "
				  << c.frameBpp << " bits: " << c.bytes << " bytes, encoded in " << (int)c.encodeMs << " ms, " << c.result;
	endShotMode();
	g_mode.reopenKind = kind;
	g_mode.reopenPending = true;
}

void drawShotMode(Game *game, SDL_Surface *frame)
{
	if (!g_mode.active || !game || !frame || frame->w < 8 || frame->h < 8)
		return;
	const int bytes = frame->format->BytesPerPixel;
	if (bytes != 1 && bytes != 4)
		return;
	const SDLKey key = Options::keyScreenshot;
	Language *lang = game->getLanguage();
	const int pad = 3;
	const int textW = frame->w - 2 * (2 + pad);
	if (g_mode.lines.empty() || g_mode.linesWidth != textW || g_mode.linesKey != key || g_mode.linesLang != lang)
	{
		clearShotLines();
		Font *big = game->getMod()->getFont("FONT_BIG");
		Font *small = game->getMod()->getFont("FONT_SMALL");
		const std::string name = keyName(key);
		const std::string texts[2] = {lang->getString("STR_COOP_FEEDBACK_MODE_TITLE"),
			lang->getString("STR_COOP_FEEDBACK_MODE_KEYS").arg(name).arg("Shift+" + name)};
		int x0 = frame->w, y0 = frame->h, x1 = -1, y1 = -1, lineY = 0;
		for (const std::string &s : texts)
		{
			Text *t = new Text(textW, 40, 0, 0);
			t->initText(big, small, lang);
			t->setSmall();
			t->setColor(0);
			t->setWordWrap(true);
			t->setAlign(ALIGN_CENTER);
			t->setText(s);
			t->draw();
			g_mode.lines.push_back(t);
			const SDL_Rect b = letterBox(t);
			if (b.w > 0)
			{
				x0 = std::min(x0, 2 + pad + b.x);
				x1 = std::max(x1, 2 + pad + b.x + b.w - 1);
				y0 = std::min(y0, lineY + b.y);
				y1 = std::max(y1, lineY + b.y + b.h - 1);
			}
			lineY += t->getTextHeight() + 1;
		}
		if (x1 >= 0)
			g_mode.linesBox = {(Sint16)(x0 - 2), (Sint16)(y0 - 2), (Uint16)(x1 - x0 + 5), (Uint16)(y1 - y0 + 5)};
		g_mode.linesWidth = textW;
		g_mode.linesKey = key;
		g_mode.linesLang = lang;
	}
	const Uint32 red = SDL_MapRGB(frame->format, 255, 0, 0);
	const Uint32 outline = SDL_MapRGB(frame->format, 0, 0, 0);
	// the red frame, 2 pixels round the screen
	SDL_Rect edges[4] = {
		{0, 0, (Uint16)frame->w, 2},
		{0, (Sint16)(frame->h - 2), (Uint16)frame->w, 2},
		{0, 0, 2, (Uint16)frame->h},
		{(Sint16)(frame->w - 2), 0, 2, (Uint16)frame->h}};
	for (SDL_Rect &r : edges)
		SDL_FillRect(frame, &r, red);
	// the reminder along the top edge: red letters with a 1-pixel outline in the darkest colour and nothing behind
	// them, so the screen shows through; below the co-op chat's lines while they show at the top left, so they stay
	// readable; not drawn while the mouse is on it, so the player can see what it covers
	ChatMenu *chat = game->getCoopMod() ? game->getCoopMod()->getChatMenu() : nullptr;
	g_mode.chatBottom = chat ? chat->getDrawnBottom() : 0;
	const int top = std::max(2 + pad, g_mode.chatBottom > 0 ? g_mode.chatBottom + 2 : 0);
	g_mode.linesRect = g_mode.linesBox;
	g_mode.linesRect.y = (Sint16)(g_mode.linesBox.y + top);
	const Cursor *cursor = game->getCursor();
	const SDL_Rect &r = g_mode.linesRect;
	g_mode.reminderShown = !(cursor && cursor->getX() >= r.x && cursor->getY() >= r.y && cursor->getX() < r.x + r.w
		&& cursor->getY() < r.y + r.h);
	if (!g_mode.reminderShown)
		return;
	for (int pass = 0; pass < 2; ++pass)
	{
		// every line's outline first, then the letters, so no outline covers a letter of the other line
		int y = top;
		for (Text *t : g_mode.lines)
		{
			if (pass == 0)
			{
				for (int dy = -1; dy <= 1; ++dy)
					for (int dx = -1; dx <= 1; ++dx)
						if (dx != 0 || dy != 0)
							CoopReport::copyTextFlat(t, frame, 2 + pad + dx, y + dy, outline);
			}
			else
			{
				CoopReport::copyTextFlat(t, frame, 2 + pad, y, red);
			}
			y += t->getTextHeight() + 1;
		}
	}
}

std::string keyName(SDLKey key)
{
	std::string n = SDL_GetKeyName(key);
	if (n.size() >= 3 && n.front() == '[' && n.back() == ']')
		n = n.substr(1, n.size() - 2); // SDL names the keypad keys "[1]"
	bool start = true;
	for (char &c : n)
	{
		if (start)
			c = (char)std::toupper((unsigned char)c);
		start = (c == ' ');
	}
	return n;
}

// ---- test hooks -------------------------------------------------------------------------------------------------

namespace
{

bool kindFromRequest(const Json::Value &req, Kind &kind, Json::Value &resp)
{
	const std::string k = req.get("kind", "").asString();
	if (k == "bug")
		kind = Kind::Bug;
	else if (k == "feature")
		kind = Kind::Feature;
	else
	{
		resp["error"] = "kind must be bug or feature";
		return false;
	}
	return true;
}

const char *statusName(Status s)
{
	switch (s)
	{
	case Status::Sending: return "sending";
	case Status::Sent: return "sent";
	case Status::Failed: return "failed";
	case Status::TooLarge: return "too_large";
	default: return "idle";
	}
}

const char *reasonName(Reason r)
{
	switch (r)
	{
	case Reason::Offline: return "offline";
	case Reason::Refused: return "refused";
	case Reason::Busy: return "busy";
	default: return "none";
	}
}

const char *addResultName(AddResult r)
{
	switch (r)
	{
	case AddResult::Added: return "added";
	case AddResult::Sending: return "sending";
	case AddResult::Full: return "full";
	case AddResult::TooLarge: return "too_large";
	case AddResult::NotPng: return "not_png";
	default: return "write_failed";
	}
}

const char *sendResultName(SendResult r)
{
	switch (r)
	{
	case SendResult::Started: return "started";
	case SendResult::Sending: return "sending";
	case SendResult::Blank: return "blank";
	case SendResult::TooLarge: return "too_large";
	default: return "bundle_failed";
	}
}

/// A screenshot as the probe reports it: the file's size, the PNG's width, height and bits per pixel, and its four
/// corner colours (top left, top right, bottom left, bottom right) as [r, g, b].
Json::Value describeShot(const std::string &dir, const Shot &s)
{
	Json::Value e(Json::objectValue);
	e["file"] = s.file;
	e["screen"] = s.screen;
	e["taken"] = s.taken;
	e["bytes"] = (Json::Int64)s.bytes;
	std::string png;
	if (!readBytes(dir + s.file, png))
	{
		e["error"] = "cannot read the file";
		return e;
	}
	unsigned w = 0, h = 0;
	lodepng::State png_state;
	if (lodepng_inspect(&w, &h, &png_state, (const unsigned char *)png.data(), png.size()) == 0)
		e["depth"] = lodepng_get_bpp(&png_state.info_png.color);
	std::vector<unsigned char> rgb;
	if (lodepng::decode(rgb, w, h, (const unsigned char *)png.data(), png.size(), LCT_RGB, 8) != 0 || w == 0 || h == 0)
	{
		e["error"] = "cannot decode the PNG";
		return e;
	}
	e["width"] = w;
	e["height"] = h;
	Json::Value corners(Json::arrayValue);
	const unsigned at[4][2] = {{0, 0}, {w - 1, 0}, {0, h - 1}, {w - 1, h - 1}};
	for (const auto &p : at)
	{
		const size_t i = ((size_t)p[1] * w + p[0]) * 3;
		Json::Value c(Json::arrayValue);
		c.append(rgb[i]);
		c.append(rgb[i + 1]);
		c.append(rgb[i + 2]);
		corners.append(c);
	}
	e["corners"] = corners;
	return e;
}

} // namespace

bool executeTestCommand(Game *game, const std::string &cmd, const Json::Value &req, Json::Value &resp)
{
	if (cmd == "feedback_open" || cmd == "feedback_form_state")
		return FeedbackState::executeTestCommand(game, cmd, req, resp);
	if (cmd == "feedback_image_limit")
	{
		// A lower image limit for tests; bytes 0 restores IMAGE_LIMIT_BYTES.
		const Json::Int64 bytes = req.get("bytes", 0).asInt64();
		g_imageLimitOverride = bytes > 0 ? (long long)bytes : 0;
		resp["imageLimit"] = (Json::Int64)imageLimit();
		resp["default"] = (Json::Int64)IMAGE_LIMIT_BYTES;
		resp["ok"] = true;
		return true;
	}
	if (cmd != "feedback_state" && cmd != "feedback_set" && cmd != "feedback_add_shot_file" && cmd != "feedback_remove_shot"
		&& cmd != "feedback_send" && cmd != "feedback_clear")
		return false;
	Kind kind = Kind::Bug;
	if (!kindFromRequest(req, kind, resp))
		return true;
	const Draft &d = draft(kind);
	const KindState &ks = kindState(kind);
	if (cmd == "feedback_state")
	{
		resp["kind"] = kindName(kind);
		resp["folder"] = ks.dir;
		resp["description"] = d.description;
		resp["contact"] = d.contact;
		Json::Value shots(Json::arrayValue);
		for (const Shot &s : d.shots)
			shots.append(describeShot(ks.dir, s));
		resp["shots"] = shots;
		resp["imageBytes"] = (Json::Int64)imageBytes(kind);
		resp["imageLimit"] = (Json::Int64)imageLimit();
		resp["sending"] = ks.sending;
		resp["status"] = statusName(ks.status);
		resp["reason"] = reasonName(ks.reason);
		resp["http"] = ks.http;
		resp["statusText"] = statusText(kind, game->getLanguage());
		resp["mode"]["active"] = g_mode.active;
		resp["mode"]["kind"] = kindName(g_mode.kind);
		resp["mode"]["pending"] = g_mode.capturePending;
		resp["mode"]["reopen"] = g_mode.reopenPending;
		resp["mode"]["latch"] = (int)g_mode.latch;
		resp["mode"]["reminder"]["shown"] = g_mode.active && g_mode.reminderShown;
		resp["mode"]["reminder"]["rect"]["x"] = g_mode.linesRect.x;
		resp["mode"]["reminder"]["rect"]["y"] = g_mode.linesRect.y;
		resp["mode"]["reminder"]["rect"]["w"] = g_mode.linesRect.w;
		resp["mode"]["reminder"]["rect"]["h"] = g_mode.linesRect.h;
		resp["mode"]["chatBottom"] = g_mode.chatBottom;
		if (g_mode.last.taken)
		{
			const Capture &c = g_mode.last;
			Json::Value &lc = resp["mode"]["lastCapture"];
			lc["screen"] = c.screen;
			lc["result"] = c.result;
			lc["width"] = c.width;
			lc["height"] = c.height;
			lc["frameBpp"] = c.frameBpp;
			lc["depth"] = c.depth;
			lc["bytes"] = (Json::Int64)c.bytes;
			lc["encodeMs"] = c.encodeMs;
			lc["totalMs"] = c.totalMs;
		}
		SDL_Surface *frame = game->getScreen() ? game->getScreen()->getSurface() : nullptr;
		if (frame)
		{
			resp["frame"]["w"] = frame->w;
			resp["frame"]["h"] = frame->h;
			resp["frame"]["bpp"] = frame->format->BitsPerPixel;
		}
		resp["ok"] = true;
	}
	else if (cmd == "feedback_set")
	{
		// The draft's texts (either may be left out to keep it), written to disk at once.
		const std::string description = req.isMember("description") ? req["description"].asString() : d.description;
		const std::string contact = req.isMember("contact") ? req["contact"].asString() : d.contact;
		if (!setText(kind, description, contact))
		{
			resp["error"] = "the report is being sent";
		}
		else
		{
			saveDraft(kind);
			resp["ok"] = true;
		}
	}
	else if (cmd == "feedback_add_shot_file")
	{
		// Adds an existing PNG file as a screenshot of the top screen (or of `screen`).
		std::string png;
		const std::string path = req.get("path", "").asString();
		const std::list<State *> &states = game->getStates();
		const std::string screen = req.isMember("screen") ? req["screen"].asString()
			: (states.empty() ? std::string() : SharedEcon::reportScreenName(states.back()));
		if (!readBytes(path, png))
		{
			resp["error"] = "cannot read " + path;
		}
		else
		{
			const AddResult r = addShot(kind, png, screen);
			resp["result"] = addResultName(r);
			if (r == AddResult::Added)
			{
				resp["file"] = d.shots.back().file;
				resp["ok"] = true;
			}
			else
			{
				resp["error"] = std::string("screenshot not added: ") + addResultName(r);
			}
		}
	}
	else if (cmd == "feedback_remove_shot")
	{
		if (removeShot(kind, (std::size_t)req.get("index", -1).asInt()))
			resp["ok"] = true;
		else
			resp["error"] = ks.sending ? "the report is being sent" : "no screenshot at that index";
	}
	else if (cmd == "feedback_send")
	{
		const SendResult r = send(game, kind);
		resp["result"] = sendResultName(r);
		if (r == SendResult::Started)
			resp["ok"] = true;
		else
			resp["error"] = std::string("not sent: ") + sendResultName(r);
	}
	else if (cmd == "feedback_clear")
	{
		if (clear(kind))
			resp["ok"] = true;
		else
			resp["error"] = "the report is being sent";
	}
	return true;
}

} // namespace CoopFeedback

}
