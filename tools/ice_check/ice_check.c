// Checks libs/libjuice on this machine: two agents connect to each other and
// pass packets of the size the game sends. Nothing leaves the machine.
//
//   ice_check             uses 127.0.0.1, so it needs no network
//   ice_check --network   uses the machine's own network addresses
//
// Prints one PASS or FAIL line. Exit status 0 when it passes.

#include "juice/juice.h"

#include <stdio.h>
#include <string.h>

#ifdef _WIN32
#include <windows.h>
#define sleep_ms(ms) Sleep(ms)
#else
#include <unistd.h>
#define sleep_ms(ms) usleep((ms) * 1000)
#endif

#define PACKET_SIZE 1200
#define PACKETS 50
#define STEP_MS 10
#define LIMIT_MS 15000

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

static int create(peer_t *peer, char expected, const char *address) {
	memset(peer, 0, sizeof(*peer));
	peer->expected = expected;

	juice_config_t config;
	memset(&config, 0, sizeof(config));
	config.bind_address = address;
	config.cb_gathering_done = on_gathering_done;
	config.cb_recv = on_recv;
	config.user_ptr = peer;
	peer->agent = juice_create(&config);
	return peer->agent != NULL;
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
static const char *run(peer_t *a, peer_t *b) {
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

	int waited;
	for (waited = 0; !connected(a) || !connected(b); waited += STEP_MS) {
		if (waited > LIMIT_MS)
			return "no connection in time";
		sleep_ms(STEP_MS);
	}

	char packet_a[PACKET_SIZE], packet_b[PACKET_SIZE];
	memset(packet_a, b->expected, sizeof(packet_a));
	memset(packet_b, a->expected, sizeof(packet_b));
	for (waited = 0; a->received < PACKETS || b->received < PACKETS; waited += STEP_MS) {
		if (waited > LIMIT_MS)
			return "too few packets arrived";
		juice_send(a->agent, packet_a, sizeof(packet_a));
		juice_send(b->agent, packet_b, sizeof(packet_b));
		sleep_ms(STEP_MS);
	}
	if (a->damaged || b->damaged)
		return "a packet arrived damaged";
	return NULL;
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
	if (a.agent)
		juice_destroy(a.agent);
	if (b.agent)
		juice_destroy(b.agent);
	return problem != NULL;
}
