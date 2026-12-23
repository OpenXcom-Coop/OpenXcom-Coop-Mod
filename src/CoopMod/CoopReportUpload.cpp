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
#include "CoopReportUpload.h"
#include "CoopHttp.h"

namespace OpenXcom
{
namespace CoopReport
{

UploadResult httpPost(const std::string& url, const std::string& contentType,
	const std::vector<std::pair<std::string, std::string> >& headers, const std::string& body)
{
	CoopHttp::Request req;
	req.url = url;
	req.contentType = contentType;
	req.userAgent = "OpenXcom-Coop-report";
	req.headers = headers;
	req.body = body;
#ifdef _WIN32
	req.answerMs = 60000;
#else
	req.answerMs = 300000;
#endif
	req.maxAnswer = 400; // the answer's first bytes say why a refusal happened

	const CoopHttp::Answer answer = CoopHttp::post(req);

	UploadResult res;
	res.status = answer.status;
	res.ok = res.status >= 200 && res.status < 300;
	if (res.status == 0)
		res.error = answer.error;
	else if (!res.ok)
		res.error = "HTTP " + std::to_string(res.status) + (answer.body.empty() ? std::string() : ": " + answer.body.substr(0, 200));
	return res;
}

}
}
