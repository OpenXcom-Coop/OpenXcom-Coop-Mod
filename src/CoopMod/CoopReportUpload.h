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
#include <string>
#include <utility>
#include <vector>

namespace OpenXcom
{
namespace CoopReport
{

struct UploadResult
{
	bool ok = false;     ///< the server answered 2xx
	int status = 0;      ///< the HTTP status, 0 when no answer came
	std::string error;   ///< why it failed, for the log
};

/// One HTTPS (or HTTP) POST of @a body. Blocking: call it from a worker thread only. Windows uses
/// WinHTTP; other systems load libcurl at run time, so a system without it fails the upload instead
/// of failing to start the game. Never throws.
UploadResult httpPost(const std::string& url, const std::string& contentType,
	const std::vector<std::pair<std::string, std::string> >& headers, const std::string& body);

}
}
