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
// Winsock must precede any windows.h a later header pulls in
#ifdef _WIN32
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <winsock2.h>
#include <ws2tcpip.h>
#pragma comment(lib, "ws2_32.lib")
#else
#include <cerrno>
#include <fcntl.h>
#include <netdb.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <poll.h>
#include <sys/socket.h>
#include <unistd.h>
#endif
#include <algorithm>
#include <cstring>
#include "CoopSocket.h"

namespace OpenXcom
{

namespace
{

const std::intptr_t CLOSED = -1;

#ifdef _WIN32
typedef SOCKET Handle;
typedef int Length;
int lastError() { return WSAGetLastError(); }
bool wouldBlock(int code) { return code == WSAEWOULDBLOCK || code == WSAEINPROGRESS; }
void closeHandle(Handle s) { closesocket(s); }
const int SEND_FLAGS = 0;
#else
typedef int Handle;
typedef socklen_t Length;
int lastError() { return errno; }
bool wouldBlock(int code) { return code == EWOULDBLOCK || code == EAGAIN || code == EINPROGRESS || code == EINTR; }
void closeHandle(Handle s) { ::close(s); }
#ifdef MSG_NOSIGNAL
const int SEND_FLAGS = MSG_NOSIGNAL; // a connection that has ended is an error here, not the end of the program
#else
const int SEND_FLAGS = 0;
#endif
#endif

/// The system counts these calls, and each socket has its own.
bool startNetwork()
{
#ifdef _WIN32
	WSADATA wsa;
	return WSAStartup(MAKEWORD(2, 2), &wsa) == 0;
#else
	return true;
#endif
}

void stopNetwork()
{
#ifdef _WIN32
	WSACleanup();
#endif
}

sockaddr_in makeAddress(uint32_t addrNetworkOrder, uint16_t port)
{
	sockaddr_in address;
	memset(&address, 0, sizeof(address));
	address.sin_family = AF_INET;
	address.sin_addr.s_addr = addrNetworkOrder;
	address.sin_port = htons(port);
	return address;
}

}

CoopSocket::CoopSocket() : _handle(CLOSED)
{
	startNetwork();
}

CoopSocket::~CoopSocket()
{
	close();
	stopNetwork();
}

CoopSocket::CoopSocket(CoopSocket&& other) : _handle(CLOSED)
{
	startNetwork();
	std::swap(_handle, other._handle);
}

CoopSocket& CoopSocket::operator=(CoopSocket&& other)
{
	std::swap(_handle, other._handle);
	return *this;
}

bool CoopSocket::isOpen() const
{
	return _handle != CLOSED;
}

void CoopSocket::close()
{
	if (_handle != CLOSED)
		closeHandle((Handle)_handle);
	_handle = CLOSED;
}

/// Owns a new socket from now on, and makes it one that never blocks.
bool CoopSocket::take(std::intptr_t handle)
{
	close();
	_handle = handle;
	if (_handle == CLOSED)
		return false;
	const Handle s = (Handle)_handle;
	int on = 1;
	setsockopt(s, IPPROTO_TCP, TCP_NODELAY, (const char*)&on, sizeof(on));
#ifdef _WIN32
	u_long nonBlocking = 1;
	return ioctlsocket(s, FIONBIO, &nonBlocking) == 0;
#else
	return fcntl(s, F_SETFL, fcntl(s, F_GETFL, 0) | O_NONBLOCK) == 0;
#endif
}

int CoopSocket::listenOn(uint16_t port)
{
	if (!take((std::intptr_t)socket(AF_INET, SOCK_STREAM, 0)))
		return lastError();
	const Handle s = (Handle)_handle;
#ifndef _WIN32
	// a port whose last game has just ended is free at once (Windows needs nothing for that, and shares the port with this)
	int on = 1;
	setsockopt(s, SOL_SOCKET, SO_REUSEADDR, (const char*)&on, sizeof(on));
#endif
	const sockaddr_in address = makeAddress(htonl(INADDR_ANY), port);
	if (bind(s, (const sockaddr*)&address, sizeof(address)) == 0 && listen(s, 8) == 0)
		return 0;
	const int code = lastError();
	close();
	return code;
}

bool CoopSocket::accept(CoopSocket& connection)
{
	return isOpen() && connection.take((std::intptr_t)::accept((Handle)_handle, nullptr, nullptr));
}

int CoopSocket::connectTo(uint32_t addrNetworkOrder, uint16_t port, int timeoutMs)
{
	if (!take((std::intptr_t)socket(AF_INET, SOCK_STREAM, 0)))
		return lastError();
	const Handle s = (Handle)_handle;
	const sockaddr_in address = makeAddress(addrNetworkOrder, port);
	if (connect(s, (const sockaddr*)&address, sizeof(address)) == 0)
		return 0;
	int code = lastError();
	if (wouldBlock(code))
	{
#ifdef _WIN32
		fd_set writeSet, exceptSet; // a refusal lands in the except set
		FD_ZERO(&writeSet);
		FD_ZERO(&exceptSet);
		FD_SET(s, &writeSet);
		FD_SET(s, &exceptSet);
		timeval time;
		time.tv_sec = timeoutMs / 1000;
		time.tv_usec = (timeoutMs % 1000) * 1000;
		const int ready = select(0, nullptr, &writeSet, &exceptSet, &time);
		const int timedOut = WSAETIMEDOUT;
#else
		pollfd entry = {s, POLLOUT, 0};
		const int ready = poll(&entry, 1, timeoutMs);
		const int timedOut = ETIMEDOUT;
#endif
		if (ready > 0)
		{
			Length length = sizeof(code);
			if (getsockopt(s, SOL_SOCKET, SO_ERROR, (char*)&code, &length) != 0)
				code = lastError();
		}
		else
			code = ready == 0 ? timedOut : lastError();
	}
	if (code != 0)
		close();
	return code;
}

int CoopSocket::send(const char* data, size_t size)
{
	const int part = (int)std::min<size_t>(size, 256 * 1024);
	const int sent = (int)::send((Handle)_handle, data, part, SEND_FLAGS);
	if (sent >= 0)
		return sent;
	return wouldBlock(lastError()) ? 0 : -1;
}

int CoopSocket::receive(char* data, size_t size)
{
	const int bytes = (int)::recv((Handle)_handle, data, (int)size, 0);
	if (bytes > 0)
		return bytes;
	return bytes < 0 && wouldBlock(lastError()) ? 0 : -1;
}

bool CoopSocket::wait(int ms)
{
#ifdef _WIN32
	fd_set readSet;
	FD_ZERO(&readSet);
	FD_SET((Handle)_handle, &readSet);
	timeval time;
	time.tv_sec = ms / 1000;
	time.tv_usec = (ms % 1000) * 1000;
	return select(0, &readSet, nullptr, nullptr, &time) > 0;
#else
	pollfd entry = {(Handle)_handle, POLLIN, 0};
	return poll(&entry, 1, ms) > 0;
#endif
}

bool coopResolveHost(const std::string& host, uint32_t& addrNetworkOrder)
{
	if (!startNetwork())
		return false;
	addrinfo hints;
	memset(&hints, 0, sizeof(hints));
	hints.ai_family = AF_INET;
	hints.ai_socktype = SOCK_STREAM;
	addrinfo* found = nullptr;
	const bool ok = getaddrinfo(host.c_str(), nullptr, &hints, &found) == 0 && found;
	if (ok)
		addrNetworkOrder = ((const sockaddr_in*)found->ai_addr)->sin_addr.s_addr;
	if (found)
		freeaddrinfo(found);
	stopNetwork();
	return ok;
}

}
