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
#include "CoopReport.h"
#include "CoopReportUpload.h"
#include "CoopThread.h"
#include <algorithm>
#include <cstring>
#include <atomic>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <random>
#include <cstdlib>
#include <deque>
#include <fstream>
#include <map>
#include <mutex>
#include <thread>
#include <utility>
#include "../Engine/Action.h"
#include "../Engine/CrossPlatform.h"
#include "../Engine/Game.h"
#include "../Engine/Language.h"
#include "../Engine/Logger.h"
#include "../Engine/Options.h"
#include "../Engine/Screen.h"
#include "../Battlescape/BattlescapeState.h"
#include "../Geoscape/GeoscapeState.h"
#include "../Menu/MainMenuState.h"
#include "../Menu/StartState.h"
#include "../Interface/Text.h"
#include "../Interface/TextButton.h"
#include "../Interface/Window.h"
#include "../Mod/Mod.h"
#include "../Engine/Palette.h"
#include "../Savegame/SavedGame.h"
#include "../version.h"
#include "FeedbackState.h"
#include "OptionsMultiplayer.h"
#include "SharedEcon.h"

namespace OpenXcom
{

namespace CoopReport
{

namespace
{

/// The relay that passes reports on to the developers' Discord channel (tools/report_relay).
const char* const RELAY_URL = "https://oxc-coop-reports.openxcom-coop.workers.dev/report";
/// How long the corner notice stays up.
const Uint32 NOTICE_MS = 5000;

} // namespace

/// Where uploads go. OXC_REPORT_URL overrides it; under the test harness (OXC_TEST_PORT) nothing is
/// sent unless a test names its own URL, so a test run never posts to the real channel.
std::string relayUrl()
{
	const char* over = std::getenv("OXC_REPORT_URL");
	if (over && *over)
		return over;
	const char* testPort = std::getenv("OXC_TEST_PORT");
	if (testPort && *testPort)
		return std::string();
	return RELAY_URL;
}

/// The version the relay prints, e.g. "2.0.290.0-nightly" (only [0-9A-Za-z._+-], as the relay accepts).
std::string reportVersion()
{
	return std::string(OPENXCOM_VERSION_LONG) + "-" + OPENXCOM_VERSION_CHANNEL;
}

namespace
{

const char* kindHeader(Kind kind)
{
	switch (kind)
	{
	case Kind::Crash: return "crash";
	case Kind::WorldDesync: return "campaign-desync";
	default: return "desync";
	}
}

const char* kindName(Kind kind)
{
	switch (kind)
	{
	case Kind::Crash: return "crash";
	case Kind::WorldDesync: return "world";
	default: return "battle";
	}
}

const char* outcomeName(Outcome o)
{
	switch (o)
	{
	case Outcome::Pending: return "pending";
	case Outcome::Sending: return "sending";
	case Outcome::Sent: return "sent";
	case Outcome::Failed: return "failed";
	default: return "not_sent";
	}
}

// ---- finished uploads: written by the worker thread, read by think() ----------------------------

struct Finished
{
	Report report;
	UploadResult result;
};

std::mutex& doneMutex()
{
	static std::mutex* m = new std::mutex(); // never freed: a worker may still finish during exit
	return *m;
}

std::deque<Finished>& doneQueue()
{
	static std::deque<Finished>* q = new std::deque<Finished>();
	return *q;
}

std::atomic<int> g_inFlight(0);

// ---- desync reports whose repair has not finished: set and settled from any thread, raised by think() -----

struct PendingSlot
{
	Report report;
	std::function<bool()> over;
	int settled = -1;        ///< -1 not yet, 0 not repaired, 1 repaired
	bool overSeen = false;   ///< over() has held since overSince
	Uint32 overSince = 0;
};

std::mutex& pendingMutex()
{
	static std::mutex* m = new std::mutex();
	return *m;
}

/// The pending reports by kind and by the seat of the player whose copy was wrong (under pendingMutex()).
typedef std::map<std::pair<Kind, int>, PendingSlot> PendingSlots;

PendingSlots& pendingSlots()
{
	static PendingSlots* m = new PendingSlots();
	return *m;
}

bool pendingMatches(const PendingSlots::value_type& entry, Kind kind, int seat)
{
	return entry.first.first == kind && (seat == EVERY_SEAT || entry.first.second == seat);
}

/// How long a pending report's battle or campaign must stay over before it is raised as not repaired.
const Uint32 PENDING_OVER_MS = 2000;

/// Test introspection: the reports raised this process, and the last one (main thread).
int g_raiseCount = 0;
Report g_lastRaised;
int g_lastRaisedMode = -1;

// ---- the corner notice ----------------------------------------------------------------------------

struct NoticeLine
{
	Text* text = nullptr;
	Uint32 color = 0; ///< in the frame's pixel format
	int y = 0;
};

struct Notice
{
	bool visible = false;
	Uint32 shownAt = 0;
	Report report;
	std::vector<std::pair<std::string, int> > lines; ///< text, style (0 normal, 1 warning, 2 hint)
	std::vector<NoticeLine> drawn;
	const SDL_Color* builtFor = nullptr; ///< the palette the colors were picked from (none on a 32-bit frame)
	int builtBpp = 0;                    ///< the frame's bits per pixel the colors were picked for
	SDL_Rect rect = {0, 0, 0, 0};
	int textX = 0;                       ///< where the lines' texts go, from the rect's left edge
	bool swallowUp = false;
	int feedback = -1;                   ///< a bug report's (0) or feature request's (1) notice; -1 for the others
};

Notice g_notice;

void clearDrawn()
{
	for (auto& l : g_notice.drawn)
		delete l.text;
	g_notice.drawn.clear();
	g_notice.builtFor = nullptr;
	g_notice.builtBpp = 0;
}

} // namespace

/// Copies the text's letters onto @a dst (an 8-bit or a 32-bit frame) in one flat color, so the notice reads on
/// any palette. The text is drawn with color 0, so each pixel holds the font's own shade: 1-3 are the letter, 4-5
/// its dark edge (dropped).
void copyTextFlat(Text* text, SDL_Surface* dst, int dx, int dy, Uint32 color)
{
	SDL_Surface* src = text->getSurface();
	if (!src || !dst)
		return;
	const int bytes = dst->format->BytesPerPixel;
	if (bytes != 1 && bytes != 4)
		return;
	if (SDL_MUSTLOCK(dst)) SDL_LockSurface(dst);
	for (int y = 0; y < src->h; ++y)
	{
		const int ty = dy + y;
		if (ty < 0 || ty >= dst->h)
			continue;
		const Uint8* row = (const Uint8*)src->pixels + y * src->pitch;
		Uint8* out = (Uint8*)dst->pixels + ty * dst->pitch;
		for (int x = 0; x < src->w; ++x)
		{
			const int tx = dx + x;
			if (row[x] >= 1 && row[x] <= 3 && tx >= 0 && tx < dst->w)
			{
				if (bytes == 1)
					out[tx] = (Uint8)color;
				else
					((Uint32*)out)[tx] = color;
			}
		}
	}
	if (SDL_MUSTLOCK(dst)) SDL_UnlockSurface(dst);
}

namespace
{

/// The first and last columns of a text's letters as copyTextFlat draws them (the font's shades 1-3); -1, -1 with none.
std::pair<int, int> letterColumns(Text* text)
{
	std::pair<int, int> cols(-1, -1);
	SDL_Surface* s = text->getSurface();
	if (!s)
		return cols;
	for (int y = 0; y < s->h; ++y)
	{
		const Uint8* row = (const Uint8*)s->pixels + y * s->pitch;
		for (int x = 0; x < s->w; ++x)
		{
			if (row[x] >= 1 && row[x] <= 3)
			{
				if (cols.first < 0 || x < cols.first)
					cols.first = x;
				cols.second = std::max(cols.second, x);
			}
		}
	}
	return cols;
}

/// Lays the notice's lines out for @a screen's palette (the nearest palette entries to fixed colors). The box holds
/// its letters with the same clear space on the left and on the right.
void buildNotice(Game* game, SDL_Surface* screen)
{
	clearDrawn();
	const int maxTextW = 180;
	const int pad = 3;
	Font* big = game->getMod()->getFont("FONT_BIG");
	Font* small = game->getMod()->getFont("FONT_SMALL");
	int y = pad;
	int widest = 0;
	int firstColumn = -1, lastColumn = -1;
	for (const auto& line : g_notice.lines)
	{
		NoticeLine nl;
		nl.text = new Text(maxTextW, 40, 0, 0);
		nl.text->initText(big, small, game->getLanguage());
		nl.text->setSmall();
		nl.text->setColor(0);
		nl.text->setWordWrap(true);
		nl.text->setText(line.first);
		nl.text->draw();
		widest = std::max(widest, nl.text->getTextWidth(-1)); // the widest of the lines its word wrap made
		const std::pair<int, int> cols = letterColumns(nl.text);
		if (cols.first >= 0)
		{
			firstColumn = firstColumn < 0 ? cols.first : std::min(firstColumn, cols.first);
			lastColumn = std::max(lastColumn, cols.second);
		}
		switch (line.second)
		{
		case 1: nl.color = SDL_MapRGB(screen->format, 255, 190, 70); break;
		case 2: nl.color = SDL_MapRGB(screen->format, 150, 160, 175); break;
		default: nl.color = SDL_MapRGB(screen->format, 245, 245, 245); break;
		}
		nl.y = y;
		y += nl.text->getTextHeight() + 1;
		g_notice.drawn.push_back(nl);
	}
	g_notice.rect.x = 2;
	g_notice.rect.y = 2;
	if (lastColumn >= 0)
	{
		// a 1-pixel border, pad clear pixels, the letters, pad clear pixels, the border
		g_notice.rect.w = (Uint16)(lastColumn - firstColumn + 1 + 2 * pad + 2);
		g_notice.textX = 1 + pad - firstColumn;
	}
	else
	{
		g_notice.rect.w = (Uint16)(std::min(widest, maxTextW) + 2 * pad + 1);
		g_notice.textX = 1 + pad;
	}
	g_notice.rect.h = (Uint16)(y + pad - 1);
	g_notice.builtFor = screen->format->palette ? screen->format->palette->colors : nullptr;
	g_notice.builtBpp = screen->format->BitsPerPixel;
}

} // namespace

// ---- the setting -------------------------------------------------------------------------------------

Mode mode()
{
	const int m = Options::coopAutoReport;
	return (m >= MODE_ASK && m < MODE_COUNT) ? (Mode)m : MODE_ASK;
}

void setMode(Mode m)
{
	if (Options::coopAutoReport == (int)m)
		return;
	Options::coopAutoReport = (int)m;
	Options::save();
	Log(LOG_INFO) << "[coop-report] setting: " << modeShortKey(m);
}

const char* modeShortKey(Mode m)
{
	switch (m)
	{
	case MODE_ALWAYS: return "STR_COOP_REPORT_MODE_ALWAYS";
	case MODE_NEVER: return "STR_COOP_REPORT_MODE_NEVER";
	default: return "STR_COOP_REPORT_MODE_ASK";
	}
}

// ---- the flow ------------------------------------------------------------------------------------------

void raise(Game* game, const Report& report)
{
	if (!game || report.zipPath.empty())
		return;
	Report r = report;
	const Mode m = mode();
	++g_raiseCount;
	g_lastRaised = r;
	g_lastRaisedMode = (int)m;
	Log(LOG_INFO) << "[coop-report] raise " << kindName(r.kind) << " id=" << r.reportId << " repaired=" << r.repaired
				  << " mode=" << (int)m << " zip=" << r.zipPath;
	if (m == MODE_ALWAYS)
	{
		send(game, r);
	}
	else if (m == MODE_NEVER)
	{
		r.outcome = Outcome::NotSent;
		showNotice(game, r);
	}
	else
	{
		r.outcome = Outcome::Pending;
		game->pushState(new CoopReportState(r));
	}
}

void send(Game* game, const Report& report)
{
	Report r = report;
	r.outcome = Outcome::Sending;
	const std::string url = relayUrl();
	const std::string version = reportVersion();
	const std::string kind = kindHeader(r.kind);
	Log(LOG_INFO) << "[coop-report] send " << kindName(r.kind) << " id=" << r.reportId << " to "
				  << (url.empty() ? std::string("(none: test harness)") : url);
	++g_inFlight;
	coopStartDetached([r, url, version, kind]() {
		Finished done;
		done.report = r;
		if (url.empty())
		{
			done.result.error = "no report URL (test harness)";
		}
		else
		{
			std::ifstream in = CrossPlatform::openInput(r.zipPath);
			std::string body;
			if (in)
			{
				in.seekg(0, std::ios::end);
				const long long size = (long long)in.tellg();
				if (size > MAX_REPORT_BYTES)
				{
					done.result.error = "report larger than 20 MiB";
				}
				else if (size > 0)
				{
					body.resize((size_t)size);
					in.seekg(0, std::ios::beg);
					in.read(&body[0], size);
					if (!in)
						body.clear();
				}
			}
			if (body.empty() && done.result.error.empty())
				done.result.error = "cannot read the report file";
			if (done.result.error.empty())
			{
				std::vector<std::pair<std::string, std::string> > headers;
				headers.push_back(std::make_pair("X-Report-Kind", kind));
				headers.push_back(std::make_pair("X-Game-Version", version));
				if (!r.reportId.empty())
					headers.push_back(std::make_pair("X-Report-Id", r.reportId));
				done.result = httpPost(url, "application/zip", headers, body);
			}
		}
		{
			std::lock_guard<std::mutex> lock(doneMutex());
			doneQueue().push_back(done);
		}
		--g_inFlight;
	});
}

/// The pending report think() may raise now, one at a time: a settled one once the geoscape, a battle or the main menu is
/// on top (never over a loading or waiting screen), an unsettled one once its battle or campaign has stayed over
/// for PENDING_OVER_MS with the geoscape or the main menu on top.
static void thinkPending(Game* game)
{
	State* top = game->getStates().empty() ? nullptr : game->getStates().back();
	const bool homeTop = dynamic_cast<GeoscapeState*>(top) != nullptr || dynamic_cast<MainMenuState*>(top) != nullptr;
	const bool calmTop = homeTop || dynamic_cast<BattlescapeState*>(top) != nullptr;
	Report due;
	bool found = false;
	{
		std::lock_guard<std::mutex> lock(pendingMutex());
		PendingSlots& slots = pendingSlots();
		for (PendingSlots::iterator it = slots.begin(); it != slots.end() && !found; ++it)
		{
			PendingSlot& p = it->second;
			if (p.settled >= 0)
			{
				if (!calmTop)
					continue;
				due = p.report;
				due.repaired = p.settled == 1;
				found = true;
			}
			else if (homeTop && p.over && p.over())
			{
				if (!p.overSeen)
				{
					p.overSeen = true;
					p.overSince = SDL_GetTicks();
				}
				else if (SDL_GetTicks() - p.overSince >= PENDING_OVER_MS)
				{
					Log(LOG_WARNING) << "[coop-report] pending " << kindName(p.report.kind) << " id=" << p.report.reportId
									 << ": its game ended without a repair";
					due = p.report;
					due.repaired = false;
					found = true;
				}
			}
			else
			{
				p.overSeen = false;
			}
			if (found)
			{
				slots.erase(it);
				break;
			}
		}
	}
	if (found)
		raise(game, due);
}

bool dataLoads(Game* game)
{
	for (State* s : game->getStates())
	{
		if (dynamic_cast<StartState*>(s) || dynamic_cast<GoToMainMenuState*>(s))
			return true;
	}
	return false;
}

void think(Game* game)
{
	if (dataLoads(game))
	{
		// what arrives waits in its queue; a notice that is up comes back on the main menu with its full time and is laid
		// out again there, with the new fonts
		clearDrawn();
		g_notice.shownAt = SDL_GetTicks();
		return;
	}
	thinkPending(game);
	std::deque<Finished> done;
	{
		std::lock_guard<std::mutex> lock(doneMutex());
		done.swap(doneQueue());
	}
	for (auto& f : done)
	{
		Report r = f.report;
		r.outcome = f.result.ok ? Outcome::Sent : Outcome::Failed;
		if (f.result.ok)
			Log(LOG_INFO) << "[coop-report] sent " << kindName(r.kind) << " id=" << r.reportId << " http=" << f.result.status;
		else
			Log(LOG_WARNING) << "[coop-report] send failed " << kindName(r.kind) << " id=" << r.reportId << " http="
							 << f.result.status << ": " << f.result.error;
		showNotice(game, r);
	}
	if (g_notice.visible && SDL_GetTicks() - g_notice.shownAt > NOTICE_MS)
	{
		g_notice.visible = false;
		clearDrawn();
	}
}

// ---- pending desync reports -------------------------------------------------------------------------------

void setPending(const Report& report, std::function<bool()> over)
{
	if (report.zipPath.empty())
		return;
	std::lock_guard<std::mutex> lock(pendingMutex());
	PendingSlots& slots = pendingSlots();
	const std::pair<Kind, int> key(report.kind, report.seat);
	const PendingSlots::iterator old = slots.find(key);
	if (old != slots.end())
		Log(LOG_WARNING) << "[coop-report] pending " << kindName(report.kind) << " id=" << old->second.report.reportId
						 << " replaced by a newer report (its zip stays on disk)";
	PendingSlot& p = slots[key];
	p = PendingSlot();
	p.report = report;
	p.report.outcome = Outcome::Pending;
	p.over = over;
	Log(LOG_INFO) << "[coop-report] pending " << kindName(report.kind) << " seat=" << report.seat << " id=" << report.reportId
				  << " zip=" << report.zipPath;
}

bool raisePending(Game* game, Kind kind, bool repaired, int seat)
{
	Report due;
	{
		std::lock_guard<std::mutex> lock(pendingMutex());
		PendingSlots& slots = pendingSlots();
		PendingSlots::iterator first = slots.begin();
		while (first != slots.end() && !pendingMatches(*first, kind, seat))
			++first;
		if (first == slots.end())
			return false;
		due = first->second.report;
		slots.erase(first);
	}
	settlePending(kind, repaired, seat);
	due.repaired = repaired;
	raise(game, due);
	return true;
}

void settlePending(Kind kind, bool repaired, int seat)
{
	std::lock_guard<std::mutex> lock(pendingMutex());
	for (PendingSlots::value_type& entry : pendingSlots())
	{
		PendingSlot& p = entry.second;
		if (!pendingMatches(entry, kind, seat) || p.settled >= 0)
			continue;
		p.settled = repaired ? 1 : 0;
		Log(LOG_INFO) << "[coop-report] pending " << kindName(kind) << " id=" << p.report.reportId << " settled: "
					  << (repaired ? "repaired" : "not repaired");
	}
}

std::string newReportId()
{
	std::random_device rd;
	std::uint64_t v = ((std::uint64_t)rd() << 32) ^ (std::uint64_t)rd();
	v ^= (std::uint64_t)std::chrono::steady_clock::now().time_since_epoch().count() * 0x9E3779B97F4A7C15ULL;
	char buf[17];
	std::snprintf(buf, sizeof(buf), "%016llx", (unsigned long long)v);
	return buf;
}

std::string cleanReportId(const std::string& id)
{
	std::string out;
	for (char c : id)
	{
		if (out.size() >= 32)
			break;
		if ((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f'))
			out += c;
		else if (c >= 'A' && c <= 'F')
			out += (char)(c - 'A' + 'a');
		else
			return std::string(); // not an id
	}
	return out.size() >= 8 ? out : std::string();
}

// ---- the corner notice -----------------------------------------------------------------------------------

void showNotice(Game* game, const Report& report)
{
	if (!game || !game->getLanguage())
		return;
	Language* lang = game->getLanguage();
	const bool crash = report.kind == Kind::Crash;
	g_notice.lines.clear();
	switch (report.outcome)
	{
	case Outcome::Sent:
		if (report.sentByPlayer)
			g_notice.lines.push_back(std::make_pair((std::string)lang->getString(crash ? "STR_COOP_REPORT_NOTICE_CRASH_SENT_ONCE"
				: "STR_COOP_REPORT_NOTICE_DESYNC_SENT_ONCE"), 0));
		else
			g_notice.lines.push_back(std::make_pair((std::string)lang->getString(crash ? "STR_COOP_REPORT_NOTICE_CRASH_SENT"
				: "STR_COOP_REPORT_NOTICE_DESYNC_SENT"), 0));
		break;
	case Outcome::Failed:
		g_notice.lines.push_back(std::make_pair((std::string)lang->getString(crash ? "STR_COOP_REPORT_NOTICE_CRASH"
			: "STR_COOP_REPORT_NOTICE_DESYNC"), 0));
		g_notice.lines.push_back(std::make_pair((std::string)lang->getString("STR_COOP_REPORT_NOTICE_FAILED"), 1));
		break;
	default:
		g_notice.lines.push_back(std::make_pair((std::string)lang->getString(crash ? "STR_COOP_REPORT_NOTICE_CRASH"
			: (report.repaired ? "STR_COOP_REPORT_NOTICE_DESYNC_REPAIRED" : "STR_COOP_REPORT_NOTICE_DESYNC")), 0));
		break;
	}
	g_notice.lines.push_back(std::make_pair((std::string)lang->getString("STR_COOP_REPORT_NOTICE_CLICK"), 2));
	g_notice.report = report;
	g_notice.feedback = -1;
	g_notice.visible = true;
	g_notice.shownAt = SDL_GetTicks();
	clearDrawn();
	Log(LOG_INFO) << "[coop-report] notice " << kindName(report.kind) << " " << outcomeName(report.outcome)
				  << ": " << g_notice.lines.front().first;
}

void showFeedbackNotice(Game* game, int feedbackKind, const std::string& line, bool warning)
{
	if (!game || line.empty())
		return;
	g_notice.lines.clear();
	g_notice.lines.push_back(std::make_pair(line, warning ? 1 : 0));
	g_notice.report = Report();
	g_notice.feedback = feedbackKind;
	g_notice.visible = true;
	g_notice.shownAt = SDL_GetTicks();
	clearDrawn();
	Log(LOG_INFO) << "[coop-report] notice " << (feedbackKind == 1 ? "feature" : "bug") << ": " << line;
}

/// The report window is on top: the notice waits under it (its timer still runs).
bool windowOnTop(Game* game)
{
	return !game->getStates().empty() && dynamic_cast<CoopReportState*>(game->getStates().back()) != nullptr;
}

void drawNotice(Game* game, SDL_Surface* screen)
{
	if (!g_notice.visible || !game || !screen || windowOnTop(game) || dataLoads(game))
		return;
	const SDL_Color* pal = screen->format->palette ? screen->format->palette->colors : nullptr;
	if (g_notice.drawn.empty() || g_notice.builtFor != pal || g_notice.builtBpp != screen->format->BitsPerPixel)
		buildNotice(game, screen);
	const Uint32 bg = SDL_MapRGB(screen->format, 18, 22, 34);
	const Uint32 border = SDL_MapRGB(screen->format, 130, 145, 175);
	SDL_Rect r = g_notice.rect;
	SDL_FillRect(screen, &r, border);
	SDL_Rect inner = {(Sint16)(r.x + 1), (Sint16)(r.y + 1), (Uint16)(r.w - 2), (Uint16)(r.h - 2)};
	SDL_FillRect(screen, &inner, bg);
	for (const auto& l : g_notice.drawn)
		copyTextFlat(l.text, screen, r.x + g_notice.textX, r.y + l.y, l.color);
}

bool handleNotice(Game* game, Action* action)
{
	if (!game || !action)
		return false;
	const SDL_Event* ev = action->getDetails();
	if (ev->type == SDL_MOUSEBUTTONUP && ev->button.button == SDL_BUTTON_LEFT && g_notice.swallowUp)
	{
		g_notice.swallowUp = false;
		return true; // the release of the click that opened the window
	}
	if (!g_notice.visible || ev->type != SDL_MOUSEBUTTONDOWN || ev->button.button != SDL_BUTTON_LEFT || windowOnTop(game)
		|| dataLoads(game))
		return false;
	Screen* screen = game->getScreen();
	const int x = (int)((ev->button.x - screen->getCursorLeftBlackBand()) / screen->getXScale());
	const int y = (int)((ev->button.y - screen->getCursorTopBlackBand()) / screen->getYScale());
	const SDL_Rect& r = g_notice.rect;
	if (x < r.x || y < r.y || x >= r.x + r.w || y >= r.y + r.h)
		return false;
	g_notice.visible = false;
	g_notice.swallowUp = true;
	if (g_notice.feedback >= 0)
	{
		// a bug report's or feature request's notice opens that kind's form
		const CoopFeedback::Kind kind = g_notice.feedback == 1 ? CoopFeedback::Kind::Feature : CoopFeedback::Kind::Bug;
		clearDrawn();
		Log(LOG_INFO) << "[coop-report] notice clicked: " << (g_notice.feedback == 1 ? "feature" : "bug") << " form";
		FeedbackState::open(game, kind);
		return true;
	}
	const Report report = g_notice.report;
	clearDrawn();
	Log(LOG_INFO) << "[coop-report] notice clicked: " << kindName(report.kind) << " " << outcomeName(report.outcome);
	game->pushState(new CoopReportState(report));
	return true;
}

int noticeBottom()
{
	return g_notice.visible ? g_notice.rect.y + g_notice.rect.h : 0;
}

// ---- test hooks ----------------------------------------------------------------------------------------

namespace
{

Kind kindFromName(const std::string& s)
{
	if (s == "crash") return Kind::Crash;
	if (s == "world" || s == "campaign") return Kind::WorldDesync;
	return Kind::BattleDesync;
}

Outcome outcomeFromName(const std::string& s)
{
	if (s == "sending") return Outcome::Sending;
	if (s == "sent" || s == "sent_once") return Outcome::Sent;
	if (s == "failed") return Outcome::Failed;
	if (s == "not_sent") return Outcome::NotSent;
	return Outcome::Pending;
}

Report reportFromRequest(const Json::Value& req)
{
	Report r;
	r.kind = kindFromName(req.get("kind", "battle").asString());
	r.outcome = outcomeFromName(req.get("outcome", "pending").asString());
	r.sentByPlayer = req.get("outcome", "").asString() == "sent_once";
	r.repaired = req.get("repaired", true).asBool();
	r.player = req.get("player", "").asString();
	r.seat = req.get("seat", -1).asInt();
	r.reportId = req.get("reportId", r.kind == Kind::Crash ? "" : "3f9c2a71").asString();
	r.zipPath = req.get("zipPath", Options::getUserFolder() + (r.kind == Kind::Crash ? "crash-reports/crash-test.zip"
		: "desync-reports/desync-test.zip")).asString();
	r.githubUrl = req.get("githubUrl", "https://github.com/OpenXcom-Coop/OpenXcom-Coop-Mod/issues/new").asString();
	return r;
}

} // namespace

bool executeTestCommand(Game* game, const std::string& cmd, const Json::Value& req, Json::Value& resp)
{
	if (cmd == "report_show")
	{
		// Opens the report window as a real report moment would (kind battle|world|crash,
		// outcome pending|sent|sent_once|failed|not_sent, repaired, player: the name in the host's window).
		game->pushState(new CoopReportState(reportFromRequest(req)));
		resp["ok"] = true;
	}
	else if (cmd == "report_notice")
	{
		showNotice(game, reportFromRequest(req));
		resp["ok"] = true;
	}
	else if (cmd == "report_raise")
	{
		// The full flow for a report zip on disk, by the current setting.
		raise(game, reportFromRequest(req));
		resp["ok"] = true;
	}
	else if (cmd == "report_pending")
	{
		// A report whose repair runs ({seat, player, kind, reportId}), or, with settle: true, the end of the repair of that
		// player's copy, `repaired` or not. report_state lists what is pending.
		const Report report = reportFromRequest(req);
		if (req.get("settle", false).asBool())
			settlePending(report.kind, report.repaired, report.seat);
		else
			setPending(report, [] { return false; });
		resp["ok"] = true;
	}
	else if (cmd == "report_set_mode")
	{
		const int m = req.get("mode", 0).asInt();
		if (m < MODE_ASK || m >= MODE_COUNT)
		{
			resp["error"] = "mode must be 0 (ask), 1 (always) or 2 (never)";
		}
		else
		{
			setMode((Mode)m);
			resp["ok"] = true;
		}
	}
	else if (cmd == "report_open_options")
	{
		// The Multiplayer options screen, where the report setting's row is.
		game->pushState(new OptionsMultiplayerState(OPT_MENU));
		resp["ok"] = true;
	}
	else if (cmd == "report_write")
	{
		// Writes `count` desync reports, desync texts and campaign desync reports directly after each other.
		const int count = req.get("count", 1).asInt();
		Json::Value paths(Json::arrayValue);
		for (int i = 0; i < count; ++i)
		{
			paths.append(SharedEcon::writeDesyncBundle("test", "a", "b", (std::uint32_t)i, "test"));
			paths.append(SharedEcon::writeDesyncText("host-test.yaml", "text " + std::to_string(i)));
			Json::Value sums(Json::objectValue);
			sums["test"] = i;
			SharedEcon::reportWorldDesync(game, sums, "client", std::string(), -1);
		}
		resp["paths"] = paths;
		resp["ok"] = true;
	}
	else if (cmd == "report_hide_notice")
	{
		g_notice.visible = false;
		clearDrawn();
		resp["ok"] = true;
	}
	else if (cmd == "report_click_notice")
	{
		// A left click in the middle of the corner notice, through the real input path.
		if (!g_notice.visible)
		{
			resp["error"] = "no corner notice";
		}
		else
		{
			if (g_notice.drawn.empty())
				buildNotice(game, game->getScreen()->getSurface());
			Screen* screen = game->getScreen();
			SDL_Event ev;
			ev.type = SDL_MOUSEBUTTONDOWN;
			ev.button.button = SDL_BUTTON_LEFT;
			ev.button.x = (Uint16)((g_notice.rect.x + g_notice.rect.w / 2) * screen->getXScale() + screen->getCursorLeftBlackBand());
			ev.button.y = (Uint16)((g_notice.rect.y + g_notice.rect.h / 2) * screen->getYScale() + screen->getCursorTopBlackBand());
			Action down(&ev, screen->getXScale(), screen->getYScale(), screen->getCursorTopBlackBand(), screen->getCursorLeftBlackBand());
			resp["handled"] = handleNotice(game, &down);
			g_notice.swallowUp = false; // no real release follows
			resp["ok"] = true;
		}
	}
	else if (cmd == "report_state")
	{
		resp["ok"] = true;
		resp["mode"] = (int)mode();
		resp["inFlight"] = g_inFlight.load();
		Json::Value n(Json::objectValue);
		n["visible"] = g_notice.visible;
		Json::Value lines(Json::arrayValue);
		for (const auto& l : g_notice.lines)
			lines.append(l.first);
		n["lines"] = lines;
		n["kind"] = kindName(g_notice.report.kind);
		n["outcome"] = outcomeName(g_notice.report.outcome);
		n["feedback"] = g_notice.feedback == 1 ? "feature" : (g_notice.feedback == 0 ? "bug" : "");
		n["rect"]["x"] = g_notice.rect.x;
		n["rect"]["y"] = g_notice.rect.y;
		n["rect"]["w"] = g_notice.rect.w;
		n["rect"]["h"] = g_notice.rect.h;
		resp["notice"] = n;
		resp["windowOpenCount"] = CoopReportState::s_openCount;
		resp["raiseCount"] = g_raiseCount;
		if (g_raiseCount > 0)
		{
			Json::Value l(Json::objectValue);
			l["kind"] = kindName(g_lastRaised.kind);
			l["reportId"] = g_lastRaised.reportId;
			l["zipPath"] = g_lastRaised.zipPath;
			l["repaired"] = g_lastRaised.repaired;
			l["player"] = g_lastRaised.player;
			l["githubUrl"] = g_lastRaised.githubUrl;
			l["mode"] = g_lastRaisedMode;
			resp["last"] = l;
		}
		{
			std::lock_guard<std::mutex> lock(pendingMutex());
			for (const PendingSlots::value_type& entry : pendingSlots())
			{
				const PendingSlot& p = entry.second;
				Json::Value e(Json::objectValue);
				e["kind"] = kindName(p.report.kind);
				e["seat"] = p.report.seat;
				e["reportId"] = p.report.reportId;
				e["zipPath"] = p.report.zipPath;
				e["settled"] = p.settled;
				resp["pending"].append(e);
			}
		}
		State* top = game->getStates().empty() ? nullptr : game->getStates().back();
		if (CoopReportState* w = dynamic_cast<CoopReportState*>(top))
			resp["window"] = w->describe();
	}
	else
	{
		return false;
	}
	return true;
}

} // namespace CoopReport

// ---- CoopReportState ---------------------------------------------------------------------------------------

int CoopReportState::s_openCount = 0;

CoopReportState::CoopReportState(const CoopReport::Report& report) : _report(report), _modeGroup(nullptr)
{
	++s_openCount;
	_modeOnOpen = (int)CoopReport::mode();
	buildLayout();
}

CoopReportState::~CoopReportState()
{
}

void CoopReportState::buildLayout()
{
	using namespace CoopReport;
	_screen = false;

	_window = new Window(this, 320, 200, 0, 0, POPUP_BOTH);
	_txtTitle = new Text(300, 17, 10, 9);
	_txtStatus = new Text(296, 28, 12, 28);
	_txtSendState = new Text(296, 18, 12, 59);
	_txtContents = new Text(296, 36, 12, 80);
	_txtFuture = new Text(296, 9, 12, 119);
	for (int i = 0; i < MODE_COUNT; ++i)
		_btnMode[i] = new TextButton(94, 14, 12 + i * 101, 129);
	_btnSend = new TextButton(145, 16, 12, 152);
	_btnClose = new TextButton(145, 16, 163, 152);
	_btnOpenFolder = new TextButton(145, 16, 12, 173);
	_btnGithub = new TextButton(145, 16, 163, 173);

	// The color set follows the screen underneath: the battle's (the co-op lobby's combination: geoscape interface
	// with alterPal, saveMenus colors, battle palette), the geoscape's, a base screen's, else the main menu's.
	std::string category = "mainMenu";
	std::string textElement = "text";
	std::string sendElement = "text";
	const bool inBattle = _game->getSavedGame() && _game->getSavedGame()->getSavedBattle();
	if (inBattle)
	{
		setInterface("geoscape", true, _game->getSavedGame()->getSavedBattle());
		category = "saveMenus";
	}
	else
	{
		State* context = nullptr;
		for (auto it = _game->getStates().rbegin(); it != _game->getStates().rend(); ++it)
		{
			if (dynamic_cast<CoopReportState*>(*it) == nullptr)
			{
				context = *it;
				break;
			}
		}
		if (context)
		{
			setStatePalette(context->getPalette());
			const Palette* basePal = _game->getMod()->getPalette("PAL_BASESCAPE", false);
			if (dynamic_cast<GeoscapeState*>(context))
			{
				category = "geoManufactureComplete";
				textElement = "text1";
				sendElement = "text2";
			}
			else if (basePal && context->getPalette() && memcmp(basePal->getColors(), context->getPalette(), 16 * sizeof(SDL_Color)) == 0)
			{
				category = "sackSoldier"; // a base screen's palette
			}
		}
	}

	add(_window, "window", category);
	add(_txtTitle, textElement, category);
	add(_txtStatus, textElement, category);
	add(_txtSendState, sendElement, category);
	add(_txtContents, textElement, category);
	add(_txtFuture, textElement, category);
	for (int i = 0; i < MODE_COUNT; ++i)
		add(_btnMode[i], "button", category);
	add(_btnSend, "button", category);
	add(_btnClose, "button", category);
	add(_btnOpenFolder, "button", category);
	add(_btnGithub, "button", category);

	centerAllSurfaces();
	setWindowBackground(_window, category);
	if (inBattle)
		applyBattlescapeTheme(category);

	const bool crash = _report.kind == Kind::Crash;
	_txtTitle->setBig();
	_txtTitle->setAlign(ALIGN_CENTER);
	_txtTitle->setText(tr(crash ? "STR_COOP_REPORT_TITLE_CRASH" : "STR_COOP_REPORT_TITLE_DESYNC"));

	std::string status;
	if (crash)
		status = tr("STR_COOP_REPORT_STATUS_CRASH");
	else
	{
		std::string id = _report.kind == Kind::WorldDesync ? "STR_COOP_REPORT_STATUS_WORLD" : "STR_COOP_REPORT_STATUS_BATTLE";
		id += _report.repaired ? "_REPAIRED" : "_NOT_REPAIRED";
		status = _report.player.empty() ? tr(id) : tr(id + "_HOST").arg(_report.player);
	}
	_txtStatus->setAlign(ALIGN_CENTER);
	_txtStatus->setWordWrap(true);
	_txtStatus->setText(status);

	_txtSendState->setAlign(ALIGN_CENTER);
	_txtSendState->setWordWrap(true);
	// the send line stands out: the set's second text color, else the buttons' color
	if (sendElement == textElement)
		_txtSendState->setColor(_txtSendState->getSecondaryColor() ? _txtSendState->getSecondaryColor() : _btnSend->getColor());

	std::string contents;
	if (crash)
		contents = tr("STR_COOP_REPORT_CONTENTS_CRASH");
	else
		contents = tr(_report.kind == Kind::WorldDesync ? "STR_COOP_REPORT_CONTENTS_WORLD" : "STR_COOP_REPORT_CONTENTS_BATTLE");
	_txtContents->setAlign(ALIGN_CENTER);
	_txtContents->setWordWrap(true);
	_txtContents->setText(contents);

	_txtFuture->setAlign(ALIGN_CENTER);
	_txtFuture->setText(tr("STR_COOP_REPORT_FUTURE"));

	const char* modeKeys[MODE_COUNT] = {"STR_COOP_REPORT_BUTTON_ASK", "STR_COOP_REPORT_BUTTON_ALWAYS", "STR_COOP_REPORT_BUTTON_NEVER"};
	_modeGroup = _btnMode[mode()];
	for (int i = 0; i < MODE_COUNT; ++i)
	{
		_btnMode[i]->setText(tr(modeKeys[i]));
		_btnMode[i]->setGroup(&_modeGroup);
		_btnMode[i]->onMousePress((ActionHandler)&CoopReportState::btnModeClick, SDL_BUTTON_LEFT);
	}

	_btnSend->setText(tr("STR_COOP_REPORT_SEND_ONCE"));
	_btnSend->onMouseClick((ActionHandler)&CoopReportState::btnSendClick);

	_btnClose->onMouseClick((ActionHandler)&CoopReportState::btnCloseClick);
	_btnClose->onKeyboardPress((ActionHandler)&CoopReportState::btnCloseClick, Options::keyCancel);

	_btnOpenFolder->setText(tr("STR_COOP_DESYNC_OPEN_FOLDER"));
	_btnOpenFolder->onMouseClick((ActionHandler)&CoopReportState::btnOpenFolderClick);

	_btnGithub->setText(tr("STR_COOP_DESYNC_REPORT_GITHUB"));
	_btnGithub->onMouseClick((ActionHandler)&CoopReportState::btnGithubClick);

	refreshSendState();
}

/// The send line and the buttons that follow where the report stands.
void CoopReportState::refreshSendState()
{
	using namespace CoopReport;
	const char* key = "STR_COOP_REPORT_SEND_QUESTION";
	bool canSend = true;
	switch (_report.outcome)
	{
	case Outcome::Sending: key = "STR_COOP_REPORT_SENDING"; canSend = false; break;
	case Outcome::Sent: key = "STR_COOP_REPORT_SENT"; canSend = false; break;
	case Outcome::Failed: key = "STR_COOP_REPORT_FAILED"; break;
	case Outcome::NotSent: key = "STR_COOP_REPORT_NOT_SENT"; break;
	default: break;
	}
	_txtSendState->setText(tr(key));
	_btnSend->setVisible(canSend);
	if (_report.outcome == Outcome::Pending)
	{
		_btnClose->setText(tr("STR_COOP_REPORT_DONT_SEND"));
		_btnClose->setX(_btnSend->getX() + 151);
	}
	else
	{
		_btnClose->setText(tr("STR_OK"));
		// alone in its row when there is nothing to send
		_btnClose->setX(canSend ? _btnSend->getX() + 151 : _window->getX() + (320 - _btnClose->getWidth()) / 2);
	}
	if (_report.outcome != Outcome::Pending)
		_btnClose->onKeyboardPress((ActionHandler)&CoopReportState::btnCloseClick, Options::keyOk);
}

Json::Value CoopReportState::describe() const
{
	Json::Value d(Json::objectValue);
	d["kind"] = _report.kind == CoopReport::Kind::Crash ? "crash" : (_report.kind == CoopReport::Kind::WorldDesync ? "world" : "battle");
	d["repaired"] = _report.repaired;
	d["reportId"] = _report.reportId;
	d["zipPath"] = _report.zipPath;
	d["githubUrl"] = _report.githubUrl;
	d["outcome"] = (int)_report.outcome;
	d["title"] = _txtTitle->getText();
	d["status"] = _txtStatus->getText();
	d["sendState"] = _txtSendState->getText();
	d["contents"] = _txtContents->getText();
	d["mode"] = (int)CoopReport::mode();
	Json::Value btns(Json::arrayValue);
	const TextButton* all[] = {_btnMode[0], _btnMode[1], _btnMode[2], _btnSend, _btnClose, _btnOpenFolder, _btnGithub};
	for (const TextButton* b : all)
	{
		if (!b->getVisible())
			continue;
		Json::Value e(Json::objectValue);
		e["text"] = b->getText();
		e["x"] = b->getX();
		e["y"] = b->getY();
		e["w"] = b->getWidth();
		e["h"] = b->getHeight();
		e["pressed"] = (b == _modeGroup);
		btns.append(e);
	}
	d["buttons"] = btns;
	return d;
}

void CoopReportState::btnModeClick(Action* action)
{
	for (int i = 0; i < CoopReport::MODE_COUNT; ++i)
	{
		if (action->getSender() == _btnMode[i])
		{
			Options::coopAutoReport = i; // saved when the window closes
			Log(LOG_INFO) << "[coop-report] window: future reports -> " << CoopReport::modeShortKey((CoopReport::Mode)i);
		}
	}
}

void CoopReportState::closeWindow()
{
	if (Options::coopAutoReport != _modeOnOpen)
		Options::save();
	_game->popState();
}

void CoopReportState::btnSendClick(Action*)
{
	CoopReport::Report r = _report;
	r.sentByPlayer = true;
	Log(LOG_INFO) << "[coop-report] window: SEND ONCE";
	CoopReport::send(_game, r);
	closeWindow();
}

void CoopReportState::btnCloseClick(Action*)
{
	if (_report.outcome == CoopReport::Outcome::Pending)
		Log(LOG_INFO) << "[coop-report] window: DON'T SEND";
	closeWindow();
}

void CoopReportState::btnOpenFolderClick(Action*)
{
	if (_report.zipPath.empty())
		return;
	if (CrossPlatform::showFileInFolder(_report.zipPath))
		return;
	const size_t slash = _report.zipPath.find_last_of("/\\");
	if (slash != std::string::npos)
		CrossPlatform::openExplorer(_report.zipPath.substr(0, slash));
}

void CoopReportState::btnGithubClick(Action*)
{
	if (!_report.githubUrl.empty())
		CrossPlatform::openExplorer(_report.githubUrl);
}

// ---- CoopReportLift ----------------------------------------------------------------------------------------

size_t CoopReportLift::blockSize(Game* game)
{
	size_t n = 0;
	if (!game)
		return n;
	const std::list<State*>& states = game->getStates();
	for (auto it = states.rbegin(); it != states.rend() && dynamic_cast<CoopReportState*>(*it) != nullptr; ++it)
		++n;
	return n;
}

CoopReportLift::CoopReportLift(Game* game) : _game(game)
{
	const size_t block = blockSize(game);
	if (block == 0)
		return;
	const std::list<State*>& states = game->getStates();
	for (auto it = std::prev(states.end(), (std::ptrdiff_t)block); it != states.end(); ++it)
	{
		const CoopReportState* w = static_cast<const CoopReportState*>(*it);
		_reopen.push_back({w->_report, w->_modeOnOpen});
	}
	for (size_t i = 0; i < block; ++i)
		game->popState();
	Log(LOG_INFO) << "[coop-report] window closed while the screens under it close";
}

CoopReportLift::~CoopReportLift()
{
	if (_reopen.empty())
		return;
	for (const Reopen& r : _reopen)
	{
		CoopReportState* w = new CoopReportState(r.report);
		w->_modeOnOpen = r.modeOnOpen; // a setting changed before the lift is still saved when the window closes
		_game->pushState(w);
	}
	Log(LOG_INFO) << "[coop-report] window opened again on top";
}

}
