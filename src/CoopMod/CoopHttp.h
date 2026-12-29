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
#include <utility>
#include <vector>

namespace OpenXcom
{
namespace CoopHttp
{

struct Request
{
	std::string url; ///< http:// or https://
	std::string contentType;
	std::string userAgent;
	std::vector<std::pair<std::string, std::string> > headers;
	std::string body;
	int connectMs = 10000; ///< longest wait for the connection
	int answerMs = 10000;  ///< longest wait for each step after that (Windows) or for the whole call (other systems)
	size_t maxAnswer = 0;  ///< the rest of a longer answer is dropped
};

struct Answer
{
	int status = 0; ///< the HTTP status, 0 when no answer came
	std::string body;
	std::string error; ///< why no answer came, for the log
};

/// One POST. Blocking: call it from a worker thread only, from several at once if needed. The
/// connection stays open for the next call to the same server. Windows uses WinHTTP; other systems
/// load libcurl at run time, so a system without it fails the call instead of failing to start the
/// game. Never throws.
Answer post(const Request& request);

/// False on Windows XP, whose secure connections are too old for today's servers.
bool canUseHttps();

}
}
