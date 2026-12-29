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
#include "CoopHttp.h"
#include <algorithm>
#include <sstream>

#ifdef _WIN32
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#include <winhttp.h>
#ifdef _MSC_VER
#pragma comment(lib, "winhttp.lib")
#endif
#else
#include <dlfcn.h>
#include <mutex>
#endif

namespace OpenXcom
{
namespace CoopHttp
{

namespace
{

void addUpTo(std::string& answer, size_t limit, const char* data, size_t size)
{
	if (answer.size() < limit)
		answer.append(data, std::min(size, limit - answer.size()));
}

}

#ifdef _WIN32

namespace
{

std::wstring widen(const std::string& s)
{
	if (s.empty())
		return std::wstring();
	const int n = MultiByteToWideChar(CP_UTF8, 0, s.c_str(), (int)s.size(), nullptr, 0);
	std::wstring w(n, L'\0');
	MultiByteToWideChar(CP_UTF8, 0, s.c_str(), (int)s.size(), &w[0], n);
	return w;
}

std::string lastError(const char* what)
{
	std::ostringstream ss;
	ss << what << " failed (error " << GetLastError() << ")";
	return ss.str();
}

struct Handle
{
	HINTERNET h;
	explicit Handle(HINTERNET handle) : h(handle) {}
	~Handle() { if (h) WinHttpCloseHandle(h); }
};

/// The session keeps the connections open between calls. It lives until the game ends.
HINTERNET session()
{
	static HINTERNET s = []() {
		HINTERNET opened = WinHttpOpen(L"OpenXcom-Coop", WINHTTP_ACCESS_TYPE_DEFAULT_PROXY,
			WINHTTP_NO_PROXY_NAME, WINHTTP_NO_PROXY_BYPASS, 0);
		// Windows 7 offers TLS 1.2 only when asked. Where the option is not known the default stays.
		DWORD tls12and13 = 0x00000800 | 0x00002000;
		DWORD tls12 = 0x00000800;
		if (opened && !WinHttpSetOption(opened, WINHTTP_OPTION_SECURE_PROTOCOLS, &tls12and13, sizeof(tls12and13)))
			WinHttpSetOption(opened, WINHTTP_OPTION_SECURE_PROTOCOLS, &tls12, sizeof(tls12));
		return opened;
	}();
	return s;
}

}

Answer post(const Request& req)
{
	Answer res;
	const std::wstring wurl = widen(req.url);
	wchar_t host[256] = {0};
	wchar_t path[2048] = {0};
	URL_COMPONENTS uc;
	ZeroMemory(&uc, sizeof(uc));
	uc.dwStructSize = sizeof(uc);
	uc.lpszHostName = host;
	uc.dwHostNameLength = sizeof(host) / sizeof(host[0]);
	uc.lpszUrlPath = path;
	uc.dwUrlPathLength = sizeof(path) / sizeof(path[0]);
	if (!WinHttpCrackUrl(wurl.c_str(), 0, 0, &uc))
	{
		res.error = lastError("WinHttpCrackUrl");
		return res;
	}
	if (!session())
	{
		res.error = "WinHttpOpen failed";
		return res;
	}
	Handle connect(WinHttpConnect(session(), host, uc.nPort, 0));
	if (!connect.h)
	{
		res.error = lastError("WinHttpConnect");
		return res;
	}
	const DWORD flags = (uc.nScheme == INTERNET_SCHEME_HTTPS) ? WINHTTP_FLAG_SECURE : 0;
	Handle request(WinHttpOpenRequest(connect.h, L"POST", path, nullptr, WINHTTP_NO_REFERER,
		WINHTTP_DEFAULT_ACCEPT_TYPES, flags));
	if (!request.h)
	{
		res.error = lastError("WinHttpOpenRequest");
		return res;
	}
	WinHttpSetTimeouts(request.h, req.connectMs, req.connectMs, req.answerMs, req.answerMs);
	std::string hdr = "User-Agent: " + req.userAgent + "\r\nContent-Type: " + req.contentType + "\r\n";
	for (const auto& h : req.headers)
		hdr += h.first + ": " + h.second + "\r\n";
	const std::wstring whdr = widen(hdr);
	WinHttpAddRequestHeaders(request.h, whdr.c_str(), (DWORD)-1L, WINHTTP_ADDREQ_FLAG_ADD | WINHTTP_ADDREQ_FLAG_REPLACE);
	if (!WinHttpSendRequest(request.h, WINHTTP_NO_ADDITIONAL_HEADERS, 0, (LPVOID)req.body.data(), (DWORD)req.body.size(),
		(DWORD)req.body.size(), 0))
	{
		res.error = lastError("WinHttpSendRequest");
		return res;
	}
	if (!WinHttpReceiveResponse(request.h, nullptr))
	{
		res.error = lastError("WinHttpReceiveResponse");
		return res;
	}
	DWORD status = 0;
	DWORD len = sizeof(status);
	if (WinHttpQueryHeaders(request.h, WINHTTP_QUERY_STATUS_CODE | WINHTTP_QUERY_FLAG_NUMBER,
		WINHTTP_HEADER_NAME_BY_INDEX, &status, &len, WINHTTP_NO_HEADER_INDEX))
		res.status = (int)status;
	// The connection can be used again only after the whole answer was read.
	for (;;)
	{
		char buf[8192];
		DWORD got = 0;
		if (!WinHttpReadData(request.h, buf, sizeof(buf), &got))
		{
			res.error = lastError("WinHttpReadData");
			break;
		}
		if (got == 0)
			break;
		addUpTo(res.body, req.maxAnswer, buf, got);
	}
	return res;
}

bool canUseHttps()
{
	OSVERSIONINFOEXW vista;
	ZeroMemory(&vista, sizeof(vista));
	vista.dwOSVersionInfoSize = sizeof(vista);
	vista.dwMajorVersion = 6;
	return VerifyVersionInfoW(&vista, VER_MAJORVERSION, VerSetConditionMask(0, VER_MAJORVERSION, VER_GREATER_EQUAL)) != 0;
}

#else

namespace
{

// The few libcurl entry points and constants used here (curl.h, stable since libcurl 7.16.2).
typedef void CURL;
struct curl_slist;
typedef int CURLcode;
typedef CURL* (*fn_easy_init)();
typedef CURLcode (*fn_easy_setopt)(CURL*, int, ...);
typedef CURLcode (*fn_easy_perform)(CURL*);
typedef CURLcode (*fn_easy_getinfo)(CURL*, int, ...);
typedef void (*fn_easy_reset)(CURL*);
typedef curl_slist* (*fn_slist_append)(curl_slist*, const char*);
typedef void (*fn_slist_free_all)(curl_slist*);
typedef const char* (*fn_easy_strerror)(CURLcode);
typedef CURLcode (*fn_global_init)(long);

const int OPT_WRITEDATA = 10001;
const int OPT_URL = 10002;
const int OPT_POSTFIELDS = 10015;
const int OPT_USERAGENT = 10018;
const int OPT_HTTPHEADER = 10023;
const int OPT_WRITEFUNCTION = 20011;
const int OPT_POST = 47;
const int OPT_NOSIGNAL = 99;
const int OPT_TIMEOUT_MS = 155;
const int OPT_CONNECTTIMEOUT_MS = 156;
const int OPT_POSTFIELDSIZE_LARGE = 30120;
const int INFO_RESPONSE_CODE = 0x200000 + 2;
const long GLOBAL_DEFAULT = 3;

struct Curl
{
	void* lib = nullptr;
	fn_easy_init easy_init = nullptr;
	fn_easy_setopt easy_setopt = nullptr;
	fn_easy_perform easy_perform = nullptr;
	fn_easy_getinfo easy_getinfo = nullptr;
	fn_easy_reset easy_reset = nullptr;
	fn_slist_append slist_append = nullptr;
	fn_slist_free_all slist_free_all = nullptr;
	fn_easy_strerror easy_strerror = nullptr;
	bool ready = false;

	/// Handles without a call. Each keeps its connection open for the next one.
	std::mutex idleMutex;
	std::vector<CURL*> idle;
};

/// Loads libcurl once; later calls reuse it (or its absence).
Curl& curl()
{
	static Curl* c = nullptr;
	static std::mutex m;
	std::lock_guard<std::mutex> lock(m);
	if (c)
		return *c;
	c = new Curl();
	const char* names[] = {"libcurl.so.4", "libcurl-gnutls.so.4", "libcurl-nss.so.4", "libcurl.so",
		"libcurl.4.dylib", "/usr/lib/libcurl.4.dylib", nullptr};
	for (int i = 0; names[i] && !c->lib; ++i)
		c->lib = dlopen(names[i], RTLD_NOW | RTLD_LOCAL);
	if (!c->lib)
		return *c;
	c->easy_init = (fn_easy_init)dlsym(c->lib, "curl_easy_init");
	c->easy_setopt = (fn_easy_setopt)dlsym(c->lib, "curl_easy_setopt");
	c->easy_perform = (fn_easy_perform)dlsym(c->lib, "curl_easy_perform");
	c->easy_getinfo = (fn_easy_getinfo)dlsym(c->lib, "curl_easy_getinfo");
	c->easy_reset = (fn_easy_reset)dlsym(c->lib, "curl_easy_reset");
	c->slist_append = (fn_slist_append)dlsym(c->lib, "curl_slist_append");
	c->slist_free_all = (fn_slist_free_all)dlsym(c->lib, "curl_slist_free_all");
	c->easy_strerror = (fn_easy_strerror)dlsym(c->lib, "curl_easy_strerror");
	fn_global_init global_init = (fn_global_init)dlsym(c->lib, "curl_global_init");
	c->ready = c->easy_init && c->easy_setopt && c->easy_perform && c->easy_getinfo && c->easy_reset
		&& c->slist_append && c->slist_free_all && c->easy_strerror && global_init && global_init(GLOBAL_DEFAULT) == 0;
	return *c;
}

struct Collected
{
	std::string* answer;
	size_t limit;
};

size_t collect(char* data, size_t size, size_t count, void* user)
{
	Collected* out = static_cast<Collected*>(user);
	addUpTo(*out->answer, out->limit, data, size * count);
	return size * count;
}

}

Answer post(const Request& req)
{
	Answer res;
	Curl& c = curl();
	if (!c.ready)
	{
		res.error = "libcurl not found";
		return res;
	}
	CURL* h = nullptr;
	{
		std::lock_guard<std::mutex> lock(c.idleMutex);
		if (!c.idle.empty())
		{
			h = c.idle.back();
			c.idle.pop_back();
		}
	}
	if (h)
		c.easy_reset(h);
	else
		h = c.easy_init();
	if (!h)
	{
		res.error = "curl_easy_init failed";
		return res;
	}
	curl_slist* list = nullptr;
	list = c.slist_append(list, ("Content-Type: " + req.contentType).c_str());
	list = c.slist_append(list, "Expect:");
	for (const auto& hd : req.headers)
		list = c.slist_append(list, (hd.first + ": " + hd.second).c_str());
	Collected out = {&res.body, req.maxAnswer};
	c.easy_setopt(h, OPT_URL, req.url.c_str());
	c.easy_setopt(h, OPT_USERAGENT, req.userAgent.c_str());
	c.easy_setopt(h, OPT_NOSIGNAL, 1L);
	c.easy_setopt(h, OPT_POST, 1L);
	c.easy_setopt(h, OPT_POSTFIELDS, req.body.data());
	c.easy_setopt(h, OPT_POSTFIELDSIZE_LARGE, (long long)req.body.size());
	c.easy_setopt(h, OPT_HTTPHEADER, list);
	c.easy_setopt(h, OPT_CONNECTTIMEOUT_MS, (long)req.connectMs);
	c.easy_setopt(h, OPT_TIMEOUT_MS, (long)req.answerMs);
	c.easy_setopt(h, OPT_WRITEFUNCTION, &collect);
	c.easy_setopt(h, OPT_WRITEDATA, &out);
	const CURLcode rc = c.easy_perform(h);
	long status = 0;
	c.easy_getinfo(h, INFO_RESPONSE_CODE, &status);
	c.slist_free_all(list);
	if (rc == 0)
		res.status = (int)status;
	else
		res.error = std::string("curl: ") + c.easy_strerror(rc);
	std::lock_guard<std::mutex> lock(c.idleMutex);
	c.idle.push_back(h);
	return res;
}

bool canUseHttps()
{
	return true;
}

#endif

}
}
