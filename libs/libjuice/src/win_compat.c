/**
 * Not part of libjuice: added for OpenXcom Coop. See README.md in libs/libjuice.
 *
 * This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at https://mozilla.org/MPL/2.0/.
 */

#ifdef _WIN32

#include "socket.h"
//
#include "win_compat.h"

#undef getaddrinfo // the real one, not juice_getaddrinfo()

int juice_poll(struct pollfd *fds, ULONG nfds, int timeout) {
	fd_set readable, writable, failed;
	FD_ZERO(&readable);
	FD_ZERO(&writable);
	FD_ZERO(&failed);

	ULONG used = 0;
	for (ULONG i = 0; i < nfds; ++i) {
		fds[i].revents = 0;
		if (fds[i].fd == INVALID_SOCKET)
			continue;

		if (++used > FD_SETSIZE) {
			WSASetLastError(WSAEINVAL);
			return SOCKET_ERROR;
		}
		if (fds[i].events & POLLIN)
			FD_SET(fds[i].fd, &readable);
		if (fds[i].events & POLLOUT)
			FD_SET(fds[i].fd, &writable);
		FD_SET(fds[i].fd, &failed);
	}

	if (used == 0) { // select() refuses to wait for nothing
		Sleep(timeout < 0 ? INFINITE : (DWORD)timeout);
		return 0;
	}

	struct timeval tv;
	tv.tv_sec = timeout / 1000;
	tv.tv_usec = (timeout % 1000) * 1000;
	int ret = select(0, &readable, &writable, &failed, timeout < 0 ? NULL : &tv);
	if (ret <= 0)
		return ret;

	int ready = 0;
	for (ULONG i = 0; i < nfds; ++i) {
		if (fds[i].fd == INVALID_SOCKET)
			continue;

		if (FD_ISSET(fds[i].fd, &readable))
			fds[i].revents |= POLLIN & fds[i].events;
		if (FD_ISSET(fds[i].fd, &writable))
			fds[i].revents |= POLLOUT;
		if (FD_ISSET(fds[i].fd, &failed))
			fds[i].revents |= POLLERR;
		if (fds[i].revents)
			++ready;
	}
	return ready;
}

int juice_getaddrinfo(const char *node, const char *service, const struct addrinfo *hints,
                      struct addrinfo **res) {
	int ret = getaddrinfo(node, service, hints, res);
	const int newer = AI_ADDRCONFIG | AI_NUMERICSERV;
	if (ret == EAI_BADFLAGS && hints && (hints->ai_flags & newer)) {
		struct addrinfo known = *hints;
		known.ai_flags &= ~newer;
		ret = getaddrinfo(node, service, &known, res);
	}
	return ret;
}

#endif // _WIN32
