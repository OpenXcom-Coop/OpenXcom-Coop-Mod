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
#include <cstddef>
#include <string>
#include <vector>
#include <json/json.h>

namespace OpenXcom
{

class Game;
class Language;

/**
 * coop: bug reports and feature requests the player writes in the game.
 *
 * Each kind has one draft on disk, <master user folder>/feedback/<bug|feature>/: draft.json (the texts and the
 * list of screenshots) plus the screenshots as PNG files. A draft stays until it is sent or cleared, across
 * closing the form, loading saves and restarting the game. A send takes a snapshot on the main thread (the texts,
 * every screenshot's bytes and the report zip, SharedEcon::writeFeedbackBundle) and uploads it to the report relay
 * on a worker thread, so it never blocks the game; while it runs that kind's draft cannot change. The result comes
 * back through think(): a sent draft is deleted, a failed one is kept, and a corner notice tells the player.
 */
namespace CoopFeedback
{

enum class Kind { Bug, Feature };

/// At most this many screenshots in one report.
const std::size_t MAX_SHOTS = 10;
/// The longest description and contact, in Unicode code points (the relay refuses longer ones).
const std::size_t MAX_DESCRIPTION = 4000;
const std::size_t MAX_CONTACT = 100;
/// The most bytes the screenshots of one report may take together. The report zip holds a copy of each and must
/// stay within the relay's 20 MiB per file, so this is 20 MiB less 512 KiB for the rest of the zip.
const long long IMAGE_LIMIT_BYTES = 20447232;

struct Shot
{
	std::string file;    ///< the PNG's name in the draft folder, "shot-<milliseconds>.png"
	std::string screen;  ///< the screen it shows, e.g. "GeoscapeState"
	std::string taken;   ///< local time, "2026-12-15 10:15:00"
	long long bytes = 0;
};

struct Draft
{
	std::string description; ///< UTF-8
	std::string contact;     ///< UTF-8, optional
	std::vector<Shot> shots;
};

/// What the form's status line says about a kind's draft.
enum class Status
{
	Idle,     ///< nothing to say
	Sending,  ///< the upload is running; the draft cannot change
	Sent,     ///< the last send succeeded and the draft was deleted
	Failed,   ///< the last send failed (reason()); the draft is kept
	TooLarge  ///< the last screenshot was refused: the screenshots would pass the image limit
};

/// Why a send failed.
enum class Reason { None, Offline, Refused, Busy };

enum class AddResult { Added, Sending, Full, TooLarge, NotPng, WriteFailed };
enum class SendResult { Started, Sending, Blank, TooLarge, BundleFailed };

/// The kind's draft, read from disk on first use.
const Draft &draft(Kind kind);
/// The kind's draft folder, <master user folder>/feedback/<bug|feature>/.
std::string folder(Kind kind);
/// Replaces the texts, each cut to its limit, and saves them within a second (think()). False while the kind is
/// sending.
bool setText(Kind kind, const std::string &description, const std::string &contact);
/// Adds a screenshot (a PNG file's bytes) taken of @a screen and saves the draft. Refused while the kind is sending,
/// at MAX_SHOTS, and when it would take the screenshots past imageLimit() (the status becomes TooLarge).
AddResult addShot(Kind kind, const std::string &png, const std::string &screen);
/// Removes the screenshot at @a index and deletes its file. False while sending or for a bad index.
bool removeShot(Kind kind, std::size_t index);
/// Empties the draft and deletes its files. False while the kind is sending.
bool clear(Kind kind);
/// Writes the draft to disk now (draft.json.tmp, then moved over draft.json). Never while the kind is sending.
bool saveDraft(Kind kind);
/// The draft's screenshots together, in bytes.
long long imageBytes(Kind kind);
/// IMAGE_LIMIT_BYTES, or a lower limit set by a test.
long long imageLimit();
bool isSending(Kind kind);
Status status(Kind kind);
Reason reason(Kind kind);
/// The HTTP status of the last answer, 0 when none came.
int httpStatus(Kind kind);
/// The status line's text for the kind (empty for Idle and Sending).
std::string statusText(Kind kind, Language *lang);

/// Sends the kind's draft: refused while it is sending, when the description is blank, and when the screenshots
/// pass the image limit. The report's screen is the top screen that is neither a report form nor the pause menu.
SendResult send(Game *game, Kind kind);

/// Per frame (Game::run): delivers finished sends and writes changed drafts.
void think(Game *game);

/// Test hooks (TestServer): feedback_state, feedback_set, feedback_add_shot_file, feedback_remove_shot,
/// feedback_send, feedback_clear, feedback_image_limit, and the form's feedback_open and feedback_form_state.
/// True when @a cmd was one of them and @a resp is filled.
bool executeTestCommand(Game *game, const std::string &cmd, const Json::Value &req, Json::Value &resp);

} // namespace CoopFeedback

}
