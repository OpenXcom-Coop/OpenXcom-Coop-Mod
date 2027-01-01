// Checks libs/libjuice on this machine: two agents connect to each other and
// pass packets of the size the game sends. Then three agents of a host share
// one UDP port, each with its own joiner: all pass packets, one joiner leaves
// and one vanishes while the others go on, and one comes back. Last, an agent
// whose own questions ("are you still there?") get no answer for longer than
// 30 seconds has to go on sending: on a full line they are lost by chance, and
// the game decides itself when a player is gone. Nothing leaves the machine.
//
//   ice_check             uses 127.0.0.1, so it needs no network
//   ice_check --network   uses the machine's own network addresses
//
// Takes about 35 seconds. Prints a PASS or FAIL line for each of the three. Exit
// status 0 when all pass.

#include "juice/juice.h"

#include <stdio.h>
#include <string.h>

#ifdef _WIN32
#include <winsock2.h>
#include <windows.h>
#define sleep_ms(ms) Sleep(ms)
#else
#include <arpa/inet.h>
#include <netinet/in.h>
#include <sys/socket.h>
#include <unistd.h>
#define sleep_ms(ms) usleep((ms) * 1000)
#define SOCKET int
#define INVALID_SOCKET (-1)
#define closesocket close
#endif

#define PACKET_SIZE 1200
#define PACKETS 50
#define STEP_MS 10
#define LIMIT_MS 15000
#define SHARED 3
#define UNANSWERED_MS 33000
#ifndef SHARED_MODE
#define SHARED_MODE JUICE_CONCURRENCY_MODE_MUX
#endif

typedef struct peer {
	juice_agent_t *agent;
	char expected; // what every byte of the other side's packets holds
	volatile int gathered;
	volatile int received;
	volatile int damaged;
} peer_t;

static void on_gathering_done(juice_agent_t *agent, void *user) {
	(void)agent;
	((peer_t *)user)->gathered = 1;
}

static void on_recv(juice_agent_t *agent, const char *data, size_t size, void *user) {
	peer_t *peer = user;
	(void)agent;
	int good = size == PACKET_SIZE;
	for (size_t i = 0; good && i < size; ++i)
		good = data[i] == peer->expected;
	if (good)
		++peer->received;
	else
		++peer->damaged;
}

static void on_log(juice_log_level_t level, const char *message) {
	printf("  libjuice (%d): %s\n", (int)level, message);
	fflush(stdout);
}

// With a port, the agent shares it with the others that got the same one.
static int create_on(peer_t *peer, char expected, const char *address, uint16_t port) {
	memset(peer, 0, sizeof(*peer));
	peer->expected = expected;

	juice_config_t config;
	memset(&config, 0, sizeof(config));
	config.bind_address = address;
	config.cb_gathering_done = on_gathering_done;
	config.cb_recv = on_recv;
	config.user_ptr = peer;
	if (port) {
		config.concurrency_mode = SHARED_MODE;
		config.local_port_range_begin = config.local_port_range_end = port;
	}
	peer->agent = juice_create(&config);
	return peer->agent != NULL;
}

static int create(peer_t *peer, char expected, const char *address) {
	return create_on(peer, expected, address, 0);
}

static void destroy(peer_t *peer) {
	if (peer->agent)
		juice_destroy(peer->agent);
	peer->agent = NULL;
}

static int connected(const peer_t *peer) {
	juice_state_t state = juice_get_state(peer->agent);
	return state == JUICE_STATE_CONNECTED || state == JUICE_STATE_COMPLETED;
}

// Collects this side's addresses and writes its description.
static const char *describe(peer_t *peer, char *description, size_t size) {
	if (juice_gather_candidates(peer->agent))
		return "the addresses could not be gathered";
	for (int waited = 0; !peer->gathered; waited += STEP_MS) {
		if (waited > LIMIT_MS)
			return "the addresses were not gathered in time";
		sleep_ms(STEP_MS);
	}
	if (juice_get_local_description(peer->agent, description, size))
		return "no local description";
	if (!strstr(description, "a=candidate:"))
		return "no address to offer";
	return NULL;
}

// The joiner "a" offers and the host "b" answers, as in the game.
static const char *connect_pair(peer_t *a, peer_t *b) {
	char offer[JUICE_MAX_SDP_STRING_LEN], answer[JUICE_MAX_SDP_STRING_LEN];
	const char *problem = describe(a, offer, sizeof(offer));
	if (problem)
		return problem;
	if (juice_set_remote_description(b->agent, offer))
		return "the offer was refused";
	problem = describe(b, answer, sizeof(answer));
	if (problem)
		return problem;
	if (juice_set_remote_description(a->agent, answer))
		return "the answer was refused";

	return NULL;
}

static void send_packet(peer_t *from, const peer_t *to) {
	char packet[PACKET_SIZE];
	memset(packet, to->expected, sizeof(packet));
	juice_send(from->agent, packet, sizeof(packet));
}

// Waits until the pairs are connected and PACKETS more packets have arrived on
// each side. A pair whose joiner is gone is left out, but its host goes on
// sending to it, as the game does until it notices.
static const char *pass_packets(peer_t *joiners, peer_t *hosts, int pairs) {
	int before_joiner[SHARED], before_host[SHARED];
	int i, waited, waiting = 1;
	for (waited = 0; waiting; waited += STEP_MS) {
		if (waited > LIMIT_MS)
			return "no connection in time";
		waiting = 0;
		for (i = 0; i < pairs; ++i)
			waiting = waiting || (joiners[i].agent && (!connected(&joiners[i]) || !connected(&hosts[i])));
		sleep_ms(STEP_MS);
	}
	for (i = 0; i < pairs; ++i) {
		before_joiner[i] = joiners[i].received;
		before_host[i] = hosts[i].received;
	}
	waiting = 1;
	for (waited = 0; waiting; waited += STEP_MS) {
		if (waited > LIMIT_MS)
			return "too few packets arrived";
		waiting = 0;
		for (i = 0; i < pairs; ++i) {
			if (joiners[i].agent)
				send_packet(&joiners[i], &hosts[i]);
			if (hosts[i].agent)
				send_packet(&hosts[i], &joiners[i]);
			waiting = waiting || (joiners[i].agent && (joiners[i].received - before_joiner[i] < PACKETS ||
			                                           hosts[i].received - before_host[i] < PACKETS));
		}
		sleep_ms(STEP_MS);
	}
	for (i = 0; i < pairs; ++i) {
		if (joiners[i].damaged || hosts[i].damaged)
			return "a packet arrived damaged";
	}
	return NULL;
}

static const char *run(peer_t *a, peer_t *b) {
	const char *problem = connect_pair(a, b);
	return problem ? problem : pass_packets(a, b, 1);
}

// The port of the first address in a description.
static int port_of(const char *description) {
	const char *candidate = strstr(description, "a=candidate:");
	int port = 0;
	if (!candidate || sscanf(candidate, "a=candidate:%*s %*d %*s %*u %*s %d", &port) != 1)
		return 0;
	return port;
}

// Each pair has letters of its own, so a packet that reaches the wrong agent
// counts as damaged.
static int create_shared_pair(peer_t *joiner, peer_t *host, int number, const char *address, uint16_t port) {
	const int joined = create(joiner, (char)('a' + number), address);
	return create_on(host, (char)('A' + number), address, port) && joined;
}

static const char *run_shared(peer_t *joiners, peer_t *hosts, const char *address, uint16_t port) {
	const char *problem;
	int i;
	for (i = 0; i < SHARED; ++i) {
		if (!create_shared_pair(&joiners[i], &hosts[i], i, address, port))
			return "an agent for the shared port could not be created";
	}
	for (i = 0; i < SHARED; ++i) { // all of them before the first one is connected
		problem = connect_pair(&joiners[i], &hosts[i]);
		if (problem)
			return problem;
	}
	for (i = 0; i < SHARED; ++i) {
		char description[JUICE_MAX_SDP_STRING_LEN];
		if (juice_get_local_description(hosts[i].agent, description, sizeof(description)) || port_of(description) != port)
			return "an agent does not use the shared port";
	}
	problem = pass_packets(joiners, hosts, SHARED);
	if (problem)
		return problem;

	destroy(&hosts[0]); // the first one leaves, and it opened the port
	destroy(&joiners[0]);
	problem = pass_packets(joiners, hosts, SHARED);
	if (problem)
		return "after one left";

	destroy(&joiners[1]); // the second one vanishes, and its host does not know
	problem = pass_packets(joiners, hosts, SHARED);
	if (problem)
		return "after one vanished";

	if (!create_shared_pair(&joiners[0], &hosts[0], 0, address, port))
		return "the agent for the one that comes back could not be created";
	problem = connect_pair(&joiners[0], &hosts[0]);
	if (!problem)
		problem = pass_packets(joiners, hosts, SHARED);
	if (problem)
		return "after one came back";
	return NULL;
}

static int check_shared(const char *address) {
	peer_t joiners[SHARED], hosts[SHARED];
	memset(joiners, 0, sizeof(joiners));
	memset(hosts, 0, sizeof(hosts));
	// A free port: the system chooses one for an agent that closes again.
	char description[JUICE_MAX_SDP_STRING_LEN] = "";
	peer_t first;
	const char *problem = create(&first, 0, address) ? describe(&first, description, sizeof(description))
	                                                 : "an agent could not be created";
	destroy(&first);
	const int port = port_of(description);
	if (!problem)
		problem = port ? run_shared(joiners, hosts, address, (uint16_t)port) : "no port in the description";
	printf("%s %d agents on port %d%s%s (packets", problem ? "FAIL" : "PASS", SHARED, port, problem ? ": " : "",
	       problem ? problem : "");
	for (int i = 0; i < SHARED; ++i)
		printf(" %d and %d%s", joiners[i].received, hosts[i].received, i + 1 < SHARED ? "," : ")\n");
	for (int i = 0; i < SHARED; ++i) {
		destroy(&joiners[i]);
		destroy(&hosts[i]);
	}
	return problem != NULL;
}

// Takes what has arrived. Returns how many packets of the agent's own sender
// were in it.
static int take_packets(SOCKET listener, char expected) {
	char data[2048];
	int packets = 0;
	for (;;) {
		struct timeval no_wait = {0, 0};
		fd_set waiting;
		FD_ZERO(&waiting);
		FD_SET(listener, &waiting);
		if (select((int)listener + 1, &waiting, NULL, NULL, &no_wait) <= 0)
			return packets;
		if (recv(listener, data, sizeof(data), 0) == PACKET_SIZE && data[0] == expected)
			++packets;
	}
}

// The other side of `a` is replaced by a plain socket on the same port. It takes
// the packets and answers nothing.
static const char *run_unanswered(peer_t *a, peer_t *b, const char *address, int *packets) {
	char description[JUICE_MAX_SDP_STRING_LEN] = "";
	const char *problem = run(a, b);
	if (problem)
		return problem;
	juice_get_local_description(b->agent, description, sizeof(description));
	struct sockaddr_in to;
	memset(&to, 0, sizeof(to));
	to.sin_family = AF_INET;
	to.sin_port = htons((uint16_t)port_of(description));
	to.sin_addr.s_addr = htonl(address ? INADDR_LOOPBACK : INADDR_ANY);
	destroy(b);
	const SOCKET listener = socket(AF_INET, SOCK_DGRAM, 0);
	if (listener == INVALID_SOCKET)
		return "no socket";
	for (int waited = 0; bind(listener, (struct sockaddr *)&to, sizeof(to)); waited += STEP_MS) {
		if (waited > 2000) {
			problem = "the port of the other side could not be taken over";
			break;
		}
		sleep_ms(STEP_MS);
	}
	for (int waited = 0; !problem && waited < UNANSWERED_MS; waited += 100) {
		send_packet(a, b);
		sleep_ms(100);
		const int arrived = take_packets(listener, b->expected);
		if (waited >= UNANSWERED_MS - 1000)
			*packets += arrived;
	}
	closesocket(listener);
	if (!problem && *packets == 0)
		problem = "the agent sends nothing any more";
	return problem;
}

static int check_unanswered(const char *address) {
	peer_t a, b;
	int packets = 0;
	const int created = create(&a, 'b', address);
	const char *problem = create(&b, 'a', address) && created ? run_unanswered(&a, &b, address, &packets)
	                                                          : "an agent could not be created";
	printf("%s %d s without an answer%s%s (packets in the last second %d)\n", problem ? "FAIL" : "PASS",
	       UNANSWERED_MS / 1000, problem ? ": " : "", problem ? problem : "", packets);
	destroy(&a);
	destroy(&b);
	return problem != NULL;
}

int main(int argc, char **argv) {
	const char *address = "127.0.0.1";
	int verbose = 0;
	for (int i = 1; i < argc; ++i) {
		if (strcmp(argv[i], "--network") == 0)
			address = NULL;
		else if (strcmp(argv[i], "--verbose") == 0)
			verbose = 1;
		else {
			fprintf(stderr, "usage: ice_check [--network] [--verbose]\n");
			return 2;
		}
	}
	juice_set_log_handler(on_log);
	juice_set_log_level(verbose ? JUICE_LOG_LEVEL_DEBUG : JUICE_LOG_LEVEL_WARN);

	peer_t a, b;
	char local[JUICE_MAX_CANDIDATE_SDP_STRING_LEN] = "", remote[JUICE_MAX_CANDIDATE_SDP_STRING_LEN] = "";
	int created = create(&a, 'b', address);
	created = create(&b, 'a', address) && created; // sets up b even when a failed
	const char *problem = created ? run(&a, &b) : "an agent could not be created";
	if (a.agent)
		juice_get_selected_candidates(a.agent, local, sizeof(local), remote, sizeof(remote));

	printf("%s direct%s%s (packets %d and %d)\n  from %s\n  to   %s\n", problem ? "FAIL" : "PASS",
	       problem ? ": " : "", problem ? problem : "", a.received, b.received, local, remote);
	destroy(&a);
	destroy(&b);
	const int shared = check_shared(address);
	return check_unanswered(address) || shared || problem != NULL;
}
