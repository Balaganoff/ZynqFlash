#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <gpiod.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/un.h>
#include <time.h>
#include <unistd.h>

#define SOCK_PATH "/run/led-controller.sock"
#define GPIO_CHIP "/dev/gpiochip0"
#define CLIENT_PORT_HEX ":1F89" /* TCP/8073 */

enum event { EV_READY, EV_STARTING, EV_RUNNING, EV_NO_ADC, EV_PROCESSING,
	EV_WARNING, EV_ERROR, EV_OFF };

static volatile sig_atomic_t stopping;
static struct gpiod_line *line_d2, *line_red, *line_green;
static enum event state = EV_READY;
static int disabled, last_d2 = -1, last_red = -1, last_green = -1;
static unsigned long client_until_ms;

static unsigned long now_ms(void)
{
	struct timespec t;
	clock_gettime(CLOCK_MONOTONIC, &t);
	return (unsigned long)t.tv_sec * 1000 + t.tv_nsec / 1000000;
}

static void on_signal(int sig) { (void)sig; stopping = 1; }

static const char *event_name(enum event e)
{
	static const char *names[] = { "system_ready", "websdr_starting",
		"websdr_running", "no_adc", "sdr_processing", "warning", "error", "off" };
	return names[e];
}

static int parse_event(const char *s, enum event *e)
{
	int i;
	for (i = EV_READY; i <= EV_OFF; i++)
		if (!strcmp(s, event_name((enum event)i))) { *e = (enum event)i; return 0; }
	return -1;
}

static int send_event(const char *s)
{
	struct sockaddr_un addr = { .sun_family = AF_UNIX };
	int fd = socket(AF_UNIX, SOCK_DGRAM, 0), ret;
	if (fd < 0) return -1;
	strncpy(addr.sun_path, SOCK_PATH, sizeof(addr.sun_path) - 1);
	ret = sendto(fd, s, strlen(s), 0, (struct sockaddr *)&addr, sizeof(addr));
	close(fd);
	return ret < 0 ? -1 : 0;
}

static int tcp_clients_file(const char *path)
{
	FILE *f = fopen(path, "r");
	char line[512];
	int n = 0;
	if (!f) return 0;
	fgets(line, sizeof(line), f);
	while (fgets(line, sizeof(line), f)) {
		char local[80], remote[80], state_hex[8];
		if (sscanf(line, "%*s %79s %79s %7s", local, remote, state_hex) == 3 &&
		    strstr(local, CLIENT_PORT_HEX) && !strcmp(state_hex, "01")) n++;
	}
	fclose(f);
	return n;
}

static int tcp_clients(void)
{
	return tcp_clients_file("/proc/net/tcp") + tcp_clients_file("/proc/net/tcp6");
}

static void set_lines(int d2, int red, int green)
{
	if (d2 != last_d2) {
		if (gpiod_line_set_value(line_d2, d2) == 0) last_d2 = d2;
		else perror("set D2 GPIO");
	}
	if (red != last_red) {
		if (gpiod_line_set_value(line_red, red) == 0) last_red = red;
		else perror("set D3 red GPIO");
	}
	if (green != last_green) {
		if (gpiod_line_set_value(line_green, green) == 0) last_green = green;
		else perror("set D3 green GPIO");
	}
}

static void render(unsigned long ms, int clients)
{
	int d2 = 0, red = 0, green = 0;
	unsigned long phase;
	if (disabled || state == EV_OFF) { set_lines(0, 0, 0); return; }
	if (clients > 0 && state != EV_ERROR && state != EV_WARNING) {
		/* Two brief green flashes on client arrival; repeat only while active. */
		phase = ms % 1200;
		green = phase < 110 || (phase >= 220 && phase < 330);
		set_lines(0, 0, green);
		return;
	}
	switch (state) {
	case EV_READY: d2 = 1; break;
	case EV_STARTING: d2 = ((ms / 250) & 1) == 0; break;
	case EV_RUNNING: green = 1; break;
	case EV_NO_ADC: red = (ms % 1400) < 140; break;
	case EV_PROCESSING: green = (ms % 300) < 100; break;
	case EV_WARNING: red = (ms % 1600) < 180; break;
	case EV_ERROR: red = ((ms / 250) & 1) == 0; break;
	case EV_OFF: break;
	}
	set_lines(d2, red, green);
}

static int request_line(struct gpiod_chip *chip, unsigned int off, int active_low,
	const char *name, struct gpiod_line **out)
{
	int flags = active_low ? GPIOD_LINE_REQUEST_FLAG_ACTIVE_LOW : 0;
	struct gpiod_line *line = gpiod_chip_get_line(chip, off);
	if (!line || !gpiod_line_is_free(line)) { errno = EBUSY; return -1; }
	if (gpiod_line_request_output_flags(line, name, flags, 0) < 0) return -1;
	*out = line;
	return 0;
}

static int daemon_main(void)
{
	struct gpiod_chip *chip = gpiod_chip_open(GPIO_CHIP);
	struct sockaddr_un addr = { .sun_family = AF_UNIX };
	char msg[64];
	int fd = -1, rc = 1, prev_clients = 0, current_clients = 0;
	unsigned long next_client_check = 0;
	struct timespec tick = { .tv_sec = 0, .tv_nsec = 100000000L };
	if (!chip) { perror("gpiod_chip_open"); return 1; }
	if (request_line(chip, 15, 1, "websdr-led-D2", &line_d2) ||
	    request_line(chip, 37, 0, "websdr-led-D3-red", &line_red) ||
	    request_line(chip, 38, 0, "websdr-led-D3-green", &line_green)) {
		perror("request LED GPIO (line busy or unavailable)"); goto out;
	}
	fd = socket(AF_UNIX, SOCK_DGRAM, 0);
	if (fd < 0) { perror("socket"); goto out; }
	unlink(SOCK_PATH);
	strncpy(addr.sun_path, SOCK_PATH, sizeof(addr.sun_path) - 1);
	if (bind(fd, (struct sockaddr *)&addr, sizeof(addr)) < 0) { perror("bind"); goto out; }
	chmod(SOCK_PATH, 0660);
	signal(SIGTERM, on_signal); signal(SIGINT, on_signal);
	printf("led-controller ready: D2=MIO15 active-low, D3 R=MIO37/G=MIO38 active-high\n");
	fflush(stdout);
	rc = 0;
	while (!stopping) {
		ssize_t n = recv(fd, msg, sizeof(msg) - 1, MSG_DONTWAIT);
		if (n > 0) {
			enum event e;
			msg[n] = 0;
			if (!strcmp(msg, "disable")) disabled = 1;
			else if (!strcmp(msg, "enable")) { disabled = 0; state = EV_READY; }
			else if (!strcmp(msg, "client_connected")) {
				client_until_ms = now_ms() + 1800;
				printf("event=client_connected\n"); fflush(stdout);
			}
			else if (!strcmp(msg, "client_disconnected")) {
				client_until_ms = 0;
				printf("event=client_disconnected\n"); fflush(stdout);
			}
			else if (!parse_event(msg, &e)) {
				if (e == EV_OFF) disabled = 1;
				else state = e;
				printf("event=%s\n", msg); fflush(stdout);
			}
		}
		unsigned long ms = now_ms();
		if (ms >= next_client_check) {
			current_clients = tcp_clients();
			if (current_clients > 0 && prev_clients == 0) {
				client_until_ms = ms + 1800;
				printf("event=client_connected tcp_sessions=%d\n", current_clients); fflush(stdout);
			}
			if (current_clients == 0 && prev_clients > 0) {
				printf("event=client_disconnected\n"); fflush(stdout);
			}
			prev_clients = current_clients > 0;
			next_client_check = ms + 250;
		}
		int client_pulse = current_clients > 0 || ms < client_until_ms;
		render(ms, client_pulse);
		nanosleep(&tick, NULL);
	}
	set_lines(0, 0, 0);
out:
	if (fd >= 0) close(fd);
	unlink(SOCK_PATH);
	if (line_d2) gpiod_line_release(line_d2);
	if (line_red) gpiod_line_release(line_red);
	if (line_green) gpiod_line_release(line_green);
	if (chip) gpiod_chip_close(chip);
	return rc;
}

int main(int argc, char **argv)
{
	if (argc == 2 && !strcmp(argv[1], "daemon")) return daemon_main();
	if (argc == 3 && !strcmp(argv[1], "event")) {
		enum event e;
		int client_event = !strcmp(argv[2], "client_connected") ||
			!strcmp(argv[2], "client_disconnected");
		if (strcmp(argv[2], "disable") && strcmp(argv[2], "enable") &&
		    !client_event && parse_event(argv[2], &e)) {
			fprintf(stderr, "unknown LED event: %s\n", argv[2]); return 2;
		}
		if (send_event(argv[2]) < 0) { perror("send LED event"); return 1; }
		return 0;
	}
	fprintf(stderr, "Usage: %s daemon | event {system_ready|websdr_starting|websdr_running|client_connected|client_disconnected|sdr_processing|no_adc|warning|error|off|enable|disable}\n", argv[0]);
	return 2;
}
