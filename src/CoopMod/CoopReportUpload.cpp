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
namespace CoopReport
{

namespace
{
const char* const USER_AGENT = "OpenXcom-Coop-report";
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

} // namespace

UploadResult httpPost(const std::string& url, const std::string& contentType,
	const std::vector<std::pair<std::string, std::string> >& headers, const std::string& body)
{
	UploadResult res;
	const std::wstring wurl = widen(url);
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
	Handle session(WinHttpOpen(widen(USER_AGENT).c_str(), WINHTTP_ACCESS_TYPE_DEFAULT_PROXY,
		WINHTTP_NO_PROXY_NAME, WINHTTP_NO_PROXY_BYPASS, 0));
	if (!session.h)
	{
		res.error = lastError("WinHttpOpen");
		return res;
	}
	// resolve, connect: 10 s; each send / receive step: 60 s
	WinHttpSetTimeouts(session.h, 10000, 10000, 60000, 60000);
	Handle connect(WinHttpConnect(session.h, host, uc.nPort, 0));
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
	std::string hdr = "Content-Type: " + contentType + "\r\n";
	for (const auto& h : headers)
		hdr += h.first + ": " + h.second + "\r\n";
	const std::wstring whdr = widen(hdr);
	if (!WinHttpSendRequest(request.h, whdr.c_str(), (DWORD)-1L, (LPVOID)body.data(), (DWORD)body.size(),
		(DWORD)body.size(), 0))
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
	// the answer's first bytes say why a refusal happened
	std::string answer;
	for (;;)
	{
		char buf[512];
		DWORD got = 0;
		if (!WinHttpReadData(request.h, buf, sizeof(buf), &got) || got == 0)
			break;
		answer.append(buf, got);
		if (answer.size() > 400)
			break;
	}
	res.ok = res.status >= 200 && res.status < 300;
	if (!res.ok)
		res.error = "HTTP " + std::to_string(res.status) + (answer.empty() ? std::string() : ": " + answer.substr(0, 200));
	return res;
}

#else

namespace
{

// The few libcurl entry points and constants used here (curl.h, stable since libcurl 7.x).
typedef void CURL;
struct curl_slist;
typedef int CURLcode;
typedef CURL* (*fn_easy_init)();
typedef CURLcode (*fn_easy_setopt)(CURL*, int, ...);
typedef CURLcode (*fn_easy_perform)(CURL*);
typedef CURLcode (*fn_easy_getinfo)(CURL*, int, ...);
typedef void (*fn_easy_cleanup)(CURL*);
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
const int OPT_TIMEOUT = 13;
const int OPT_POST = 47;
const int OPT_CONNECTTIMEOUT = 78;
const int OPT_NOSIGNAL = 99;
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
	fn_easy_cleanup easy_cleanup = nullptr;
	fn_slist_append slist_append = nullptr;
	fn_slist_free_all slist_free_all = nullptr;
	fn_easy_strerror easy_strerror = nullptr;
	bool ready = false;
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
	c->easy_cleanup = (fn_easy_cleanup)dlsym(c->lib, "curl_easy_cleanup");
	c->slist_append = (fn_slist_append)dlsym(c->lib, "curl_slist_append");
	c->slist_free_all = (fn_slist_free_all)dlsym(c->lib, "curl_slist_free_all");
	c->easy_strerror = (fn_easy_strerror)dlsym(c->lib, "curl_easy_strerror");
	fn_global_init global_init = (fn_global_init)dlsym(c->lib, "curl_global_init");
	c->ready = c->easy_init && c->easy_setopt && c->easy_perform && c->easy_getinfo && c->easy_cleanup
		&& c->slist_append && c->slist_free_all && c->easy_strerror && global_init && global_init(GLOBAL_DEFAULT) == 0;
	return *c;
}

size_t collect(char* data, size_t size, size_t count, void* user)
{
	std::string* out = static_cast<std::string*>(user);
	if (out->size() < 400)
		out->append(data, size * count);
	return size * count;
}

/// One upload at a time: libcurl's global state is set up once and the easy handles are not shared.
std::mutex& uploadMutex()
{
	static std::mutex* m = new std::mutex();
	return *m;
}

} // namespace

UploadResult httpPost(const std::string& url, const std::string& contentType,
	const std::vector<std::pair<std::string, std::string> >& headers, const std::string& body)
{
	UploadResult res;
	std::lock_guard<std::mutex> lock(uploadMutex());
	Curl& c = curl();
	if (!c.ready)
	{
		res.error = "libcurl not found";
		return res;
	}
	CURL* h = c.easy_init();
	if (!h)
	{
		res.error = "curl_easy_init failed";
		return res;
	}
	curl_slist* list = nullptr;
	list = c.slist_append(list, ("Content-Type: " + contentType).c_str());
	list = c.slist_append(list, "Expect:");
	for (const auto& hd : headers)
		list = c.slist_append(list, (hd.first + ": " + hd.second).c_str());
	std::string answer;
	c.easy_setopt(h, OPT_URL, url.c_str());
	c.easy_setopt(h, OPT_USERAGENT, USER_AGENT);
	c.easy_setopt(h, OPT_NOSIGNAL, 1L);
	c.easy_setopt(h, OPT_POST, 1L);
	c.easy_setopt(h, OPT_POSTFIELDS, body.data());
	c.easy_setopt(h, OPT_POSTFIELDSIZE_LARGE, (long long)body.size());
	c.easy_setopt(h, OPT_HTTPHEADER, list);
	c.easy_setopt(h, OPT_CONNECTTIMEOUT, 10L);
	c.easy_setopt(h, OPT_TIMEOUT, 300L);
	c.easy_setopt(h, OPT_WRITEFUNCTION, &collect);
	c.easy_setopt(h, OPT_WRITEDATA, &answer);
	const CURLcode rc = c.easy_perform(h);
	long status = 0;
	c.easy_getinfo(h, INFO_RESPONSE_CODE, &status);
	c.easy_cleanup(h);
	c.slist_free_all(list);
	res.status = (int)status;
	if (rc != 0)
	{
		res.error = std::string("curl: ") + c.easy_strerror(rc);
		return res;
	}
	res.ok = res.status >= 200 && res.status < 300;
	if (!res.ok)
		res.error = "HTTP " + std::to_string(res.status) + (answer.empty() ? std::string() : ": " + answer.substr(0, 200));
	return res;
}

#endif

}
}
