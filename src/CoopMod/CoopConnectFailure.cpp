/*
 * Copyright 2010-2016 OpenXcom Developers.
 * Copyright 2023-2026 XComCoopTeam (https://www.moddb.com/mods/openxcom-coop-mod)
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
// Winsock must precede any windows.h a later header pulls in (the TestServer.cpp pattern):
// WIN32_LEAN_AND_MEAN keeps windows.h from including the legacy winsock.h, NOMINMAX its min/max macros.
#ifdef _WIN32
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <winsock2.h>
#pragma comment(lib, "ws2_32.lib")
#else
#include <cerrno>
#include <fcntl.h>
#include <netinet/in.h>
#include <sys/select.h>
#include <sys/socket.h>
#include <unistd.h>
#endif
#include <cstdint>
#include <cstring>
#include <mutex>
#include "CoopConnectFailure.h"
#include "../Engine/Logger.h"

namespace OpenXcom
{

// Written by the network threads at their failure sites, read by the main thread's failure dialogs.
static std::mutex g_connectFailureMutex;
static std::string g_connectFailure;
static std::string g_connectionEnd;

void coopNoteConnectFailure(const std::string& reason)
{
	Log(LOG_WARNING) << "[coop-net] " << reason;
	std::lock_guard<std::mutex> lock(g_connectFailureMutex);
	g_connectFailure = reason;
}

std::string coopTakeConnectFailure()
{
	std::lock_guard<std::mutex> lock(g_connectFailureMutex);
	std::string reason;
	reason.swap(g_connectFailure);
	return reason;
}

void coopNoteConnectionEnd(const std::string& reason)
{
	if (!reason.empty())
		Log(LOG_WARNING) << "[coop-net] the connection was ended: " << reason;
	std::lock_guard<std::mutex> lock(g_connectFailureMutex);
	g_connectionEnd = reason;
}

std::string coopConnectionEnd()
{
	std::lock_guard<std::mutex> lock(g_connectFailureMutex);
	return g_connectionEnd;
}

std::string coopSocketErrorText(int code)
{
	std::string text;
#ifdef _WIN32
	switch (code)
	{
	case WSAEADDRINUSE: text = "already in use"; break;
	case WSAEACCES: text = "access denied"; break;
	case WSAEADDRNOTAVAIL: text = "address not available"; break;
	case WSAECONNREFUSED: text = "connection refused"; break;
	case WSAETIMEDOUT: text = "timed out"; break;
	case WSAEHOSTUNREACH: text = "host unreachable"; break;
	case WSAENETUNREACH: text = "network unreachable"; break;
	default: text = "socket error"; break;
	}
#else
	switch (code)
	{
	case EADDRINUSE: text = "already in use"; break;
	case EACCES: text = "access denied"; break;
	case EADDRNOTAVAIL: text = "address not available"; break;
	case ECONNREFUSED: text = "connection refused"; break;
	case ETIMEDOUT: text = "timed out"; break;
	case EHOSTUNREACH: text = "host unreachable"; break;
	case ENETUNREACH: text = "network unreachable"; break;
	default: text = "socket error"; break;
	}
#endif
	return text + " (" + std::to_string(code) + ")";
}

int coopConnectProbeError(uint32_t addrNetworkOrder, int port, int timeoutMs)
{
	sockaddr_in addr;
	memset(&addr, 0, sizeof(addr));
	addr.sin_family = AF_INET;
	addr.sin_addr.s_addr = addrNetworkOrder;
	addr.sin_port = htons((uint16_t)port);
	timeval tv;
	tv.tv_sec = timeoutMs / 1000;
	tv.tv_usec = (timeoutMs % 1000) * 1000;
	int code = 0;
#ifdef _WIN32
	WSADATA wsa;
	if (WSAStartup(MAKEWORD(2, 2), &wsa) != 0)
		return 0;
	SOCKET s = socket(AF_INET, SOCK_STREAM, 0);
	if (s == INVALID_SOCKET)
	{
		WSACleanup();
		return 0;
	}
	u_long nonBlocking = 1;
	ioctlsocket(s, FIONBIO, &nonBlocking);
	if (connect(s, (sockaddr*)&addr, sizeof(addr)) == SOCKET_ERROR)
	{
		code = WSAGetLastError();
		if (code == WSAEWOULDBLOCK)
		{
			// a refusal lands in the except set (Windows retries a refused SYN for about a second first)
			fd_set writeSet, exceptSet;
			FD_ZERO(&writeSet);
			FD_ZERO(&exceptSet);
			FD_SET(s, &writeSet);
			FD_SET(s, &exceptSet);
			const int ready = select(0, nullptr, &writeSet, &exceptSet, &tv);
			if (ready == 0)
				code = WSAETIMEDOUT;
			else if (ready < 0)
				code = WSAGetLastError();
			else if (FD_ISSET(s, &exceptSet))
			{
				int soError = 0;
				int len = sizeof(soError);
				getsockopt(s, SOL_SOCKET, SO_ERROR, (char*)&soError, &len);
				code = soError;
			}
			else
				code = 0; // connected now: something listens there again
		}
	}
	closesocket(s);
	WSACleanup();
#else
	int s = socket(AF_INET, SOCK_STREAM, 0);
	if (s < 0)
		return 0;
	fcntl(s, F_SETFL, fcntl(s, F_GETFL, 0) | O_NONBLOCK);
	if (connect(s, (sockaddr*)&addr, sizeof(addr)) != 0)
	{
		code = errno;
		if (code == EINPROGRESS)
		{
			fd_set writeSet;
			FD_ZERO(&writeSet);
			FD_SET(s, &writeSet);
			const int ready = select(s + 1, nullptr, &writeSet, nullptr, &tv);
			if (ready == 0)
				code = ETIMEDOUT;
			else if (ready < 0)
				code = errno;
			else
			{
				int soError = 0;
				socklen_t len = sizeof(soError);
				getsockopt(s, SOL_SOCKET, SO_ERROR, &soError, &len);
				code = soError;
			}
		}
	}
	close(s);
#endif
	return code;
}

std::string coopConnectFailureText(const std::string& where, int osError)
{
#ifdef _WIN32
	const bool refused = osError == WSAECONNREFUSED;
#else
	const bool refused = osError == ECONNREFUSED;
#endif
	if (refused)
		return "No game is hosted at " + where + ". The machine answered, but nothing listens on that port."
			" Check the port, and that the host has pressed START HOST.";
	return "No answer from " + where + (osError ? " (" + coopSocketErrorText(osError) + ")" : std::string()) + "."
		" Check the IP address and port. A firewall, or a router that does not forward the port, can also block"
		" the connection.";
}

std::string coopListenFailureText(int port, bool udp, bool* usedByOther)
{
	if (usedByOther)
		*usedByOther = false;
	if (port <= 0 || port > 65535)
		return ""; // 0 lets the OS pick a free port
	const std::string what = "Port " + std::to_string(port) + (udp ? " (UDP)" : " (TCP)");
	int code = 0;
#ifdef _WIN32
	// WSAStartup / WSACleanup are reference counted and thread safe (SDLNet_Init's own count is not)
	WSADATA wsa;
	if (WSAStartup(MAKEWORD(2, 2), &wsa) != 0)
		return "";
	SOCKET s = socket(AF_INET, udp ? SOCK_DGRAM : SOCK_STREAM, 0);
	if (s == INVALID_SOCKET)
	{
		WSACleanup();
		return "";
	}
	sockaddr_in addr;
	memset(&addr, 0, sizeof(addr));
	addr.sin_family = AF_INET;
	addr.sin_addr.s_addr = htonl(INADDR_ANY);
	addr.sin_port = htons((u_short)port);
	if (bind(s, (sockaddr*)&addr, sizeof(addr)) == SOCKET_ERROR || (!udp && listen(s, 1) == SOCKET_ERROR))
		code = WSAGetLastError();
	closesocket(s);
	WSACleanup();
	const bool inUse = code == WSAEADDRINUSE;
	const bool blocked = code == WSAEACCES; // a range Windows reserves (Hyper-V, WSL, Docker)
#else
	int s = socket(AF_INET, udp ? SOCK_DGRAM : SOCK_STREAM, 0);
	if (s < 0)
		return "";
	sockaddr_in addr;
	memset(&addr, 0, sizeof(addr));
	addr.sin_family = AF_INET;
	addr.sin_addr.s_addr = htonl(INADDR_ANY);
	addr.sin_port = htons((uint16_t)port);
	if (bind(s, (sockaddr*)&addr, sizeof(addr)) != 0 || (!udp && listen(s, 1) != 0))
		code = errno;
	close(s);
	const bool inUse = code == EADDRINUSE;
	const bool blocked = code == EACCES; // below 1024 without administrator rights
#endif
	if (code == 0)
		return "";
	if (usedByOther)
		*usedByOther = inUse;
	if (inUse)
		return what + " is already in use by another program on this machine. Close that program, or choose another port.";
	if (blocked)
		return what + " is blocked on this machine. Choose another port.";
	return what + " cannot be opened: " + coopSocketErrorText(code) + ". Choose another port.";
}

}
