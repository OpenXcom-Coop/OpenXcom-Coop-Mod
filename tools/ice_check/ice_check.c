// Checks libs/libjuice on this machine: two agents connect to each other, once
// directly and once through a relay that this program runs itself, and pass
// packets of the size the game sends. Nothing leaves the machine.
//
//   ice_check             uses 127.0.0.1, so it needs no network
//   ice_check --network   uses the machine's own network addresses
//
// macOS has no 127.0.0.2 until `sudo ifconfig lo0 alias 127.0.0.2` is run.
//
// Prints one PASS or FAIL line per row. Exit status 0 when both pass.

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

// The relay passes on only what comes from the addresses it was told about. With
// its own address different from the agents', no direct path can be found through it.
#define RELAY_ADDRESS "127.0.0.2"

#define PACKET_SIZE 1200
#define PACKETS 50
#define STEP_MS 10
#define LIMIT_MS 15000

typedef struct peer {
	const char *name;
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

static int create(peer_t *peer, const char *name, char expected, const char *address,
                  juice_turn_server_t *relay) {
	memset(peer, 0, sizeof(*peer));
	peer->name = name;
	peer->expected = expected;

	juice_config_t config;
	memset(&config, 0, sizeof(config));
	config.bind_address = address;
	config.turn_servers = relay;
	config.turn_servers_count = relay ? 1 : 0;
	config.cb_gathering_done = on_gathering_done;
	config.cb_recv = on_recv;
	config.user_ptr = peer;
	peer->agent = juice_create(&config);
	return peer->agent != NULL;
}

// Copies a description without the addresses that are not the relay's.
static void keep_relayed(char *description) {
	char *out = description;
	for (char *line = description; *line;) {
		char *next = strchr(line, '\n');
		size_t length = next ? (size_t)(next + 1 - line) : strlen(line);
		char *type = strstr(line, " typ ");
		int address = strncmp(line, "a=candidate:", 12) == 0;
		int relayed = type && type < line + length && strncmp(type, " typ relay", 10) == 0;
		if (!address || relayed) {
			memmove(out, line, length);
			out += length;
		}
		line += length;
	}
	*out = '\0';
}

static int connected(const peer_t *peer) {
	juice_state_t state = juice_get_state(peer->agent);
	return state == JUICE_STATE_CONNECTED || state == JUICE_STATE_COMPLETED;
}

// Collects this side's addresses and writes its description.
static const char *describe(peer_t *peer, char *description, size_t size, int through_relay) {
	if (juice_gather_candidates(peer->agent))
		return "the addresses could not be gathered";
	for (int waited = 0; !peer->gathered; waited += STEP_MS) {
		if (waited > LIMIT_MS)
			return "the addresses were not gathered in time";
		sleep_ms(STEP_MS);
	}
	if (juice_get_local_description(peer->agent, description, size))
		return "no local description";
	if (through_relay)
		keep_relayed(description);
	if (!strstr(description, "a=candidate:"))
		return through_relay ? "the relay gave no address" : "no address to offer";
	return NULL;
}

// The joiner "a" offers and the host "b" answers, as in the game.
static const char *run(peer_t *a, peer_t *b, int through_relay) {
	char offer[JUICE_MAX_SDP_STRING_LEN], answer[JUICE_MAX_SDP_STRING_LEN];
	const char *problem = describe(a, offer, sizeof(offer), through_relay);
	if (problem)
		return problem;
	if (juice_set_remote_description(b->agent, offer))
		return "the offer was refused";
	problem = describe(b, answer, sizeof(answer), through_relay);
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

static int check(const char *title, const char *address, int through_relay) {
	juice_server_t *server = NULL;
	juice_turn_server_t relay;
	memset(&relay, 0, sizeof(relay));
	const char *problem = NULL;
	if (through_relay) {
		juice_server_credentials_t credentials;
		memset(&credentials, 0, sizeof(credentials));
		credentials.username = "check";
		credentials.password = "check-password";
		juice_server_config_t config;
		memset(&config, 0, sizeof(config));
		config.credentials = &credentials;
		config.credentials_count = 1;
		config.bind_address = RELAY_ADDRESS;
		config.realm = "ice_check";
		server = juice_server_create(&config);
		relay.host = RELAY_ADDRESS;
		relay.port = server ? juice_server_get_port(server) : 0;
		relay.username = credentials.username;
		relay.password = credentials.password;
		if (!relay.port)
			problem = "the relay did not start";
	}

	peer_t a, b;
	memset(&a, 0, sizeof(a));
	memset(&b, 0, sizeof(b));
	char local[JUICE_MAX_CANDIDATE_SDP_STRING_LEN] = "", remote[JUICE_MAX_CANDIDATE_SDP_STRING_LEN] = "";
	if (!problem) {
		juice_turn_server_t *use = through_relay ? &relay : NULL;
		if (!create(&a, "a", 'b', address, use) || !create(&b, "b", 'a', address, use))
			problem = "an agent could not be created";
		else
			problem = run(&a, &b, through_relay);
	}
	if (a.agent)
		juice_get_selected_candidates(a.agent, local, sizeof(local), remote, sizeof(remote));
	if (!problem && through_relay && (!strstr(local, " typ relay") || !strstr(remote, " typ relay")))
		problem = "the packets did not go through the relay";

	printf("%s %s", problem ? "FAIL" : "PASS", title);
	if (problem)
		printf(": %s", problem);
	printf(" (packets %d and %d)\n  from %s\n  to   %s\n", a.received, b.received, local, remote);
	fflush(stdout);

	if (a.agent)
		juice_destroy(a.agent);
	if (b.agent)
		juice_destroy(b.agent);
	if (server)
		juice_server_destroy(server);
	return !problem;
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

	int direct = check("direct", address, 0);
	int relayed = check("through a relay", address, 1);
	printf("ice_check: %d of 2 rows passed\n", direct + relayed);
	return direct && relayed ? 0 : 1;
}
