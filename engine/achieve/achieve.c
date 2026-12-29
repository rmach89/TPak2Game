/* SPDX-License-Identifier: GPL-2.0-or-later
 * achieve.so: RetroAchievements for games that TPak2Game runs in Mupen64Plus, which has none of its own.
 *
 * To the emulator this is an input plugin. It passes everything on to the real one, and looks at the game's memory once per
 * screen refresh with RetroAchievements' own library (rcheevos). It says who it is, so the site only counts casual unlocks.
 *
 * TPAK_ACHIEVE names a file with key=value lines: input, rom, user, token, agent, log, sound, host. It's deleted once read. */
#include <dlfcn.h>
#include <pthread.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

#define M64P_PLUGIN_PROTOTYPES 1
#include "m64p_common.h"
#include "m64p_plugin.h"
#include "m64p_types.h"
#include "rc_client.h"
#include "rc_consoles.h"
#include "rc_hash.h"

#define RDRAM_SIZE 0x800000
#define WARNING_IDS 101000000            /* from here on the "achievements" are messages from the site */

static char *c_input, *c_rom, *c_user, *c_token, *c_agent, *c_log, *c_sound, *c_host;
static void *l_real;                     /* the input plugin behind this one */
static rc_client_t *l_client;
static const unsigned char *l_memory;
static void *(*l_getMemory)(int);
static void (*l_onEachVi)(void (*)(void));

/* ---------------------------------------------------------------- the settings, and what's told to the app */
static void say(const char *format, ...)
{
	va_list args;
	FILE *f = c_log ? fopen(c_log, "a") : NULL;

	if (!f)
		return;
	va_start(args, format);
	vfprintf(f, format, args);
	va_end(args);
	fputc('\n', f);
	fclose(f);
}

static void readSettings(void)
{
	const char *path = getenv("TPAK_ACHIEVE");
	char line[4096], *value;
	FILE *f = path ? fopen(path, "r") : NULL;

	if (!f)
		return;
	while (fgets(line, sizeof(line), f)) {
		line[strcspn(line, "\r\n")] = 0;
		if (!(value = strchr(line, '=')))
			continue;
		*value++ = 0;
#define TAKE(name) if (!strcmp(line, #name)) { free(c_##name); c_##name = strdup(value); }
		TAKE(input) TAKE(rom) TAKE(user) TAKE(token) TAKE(agent) TAKE(log) TAKE(sound) TAKE(host)
#undef TAKE
	}
	fclose(f);
	unlink(path);
	unsetenv("TPAK_ACHIEVE");
}

/* ---------------------------------------------------------------- a sound, through the SDL that the emulator has loaded */
struct spec { int freq; unsigned short format; unsigned char channels, silence; unsigned short samples, padding; unsigned int size; void *callback, *userdata; };

static void playSound(void)
{
	static unsigned char *data;
	static unsigned int length, device;
	static struct spec spec;
	void *(*rwFromFile)(const char *, const char *) = dlsym(RTLD_DEFAULT, "SDL_RWFromFile");
	struct spec *(*loadWav)(void *, int, struct spec *, unsigned char **, unsigned int *) = dlsym(RTLD_DEFAULT, "SDL_LoadWAV_RW");
	unsigned int (*open)(const char *, int, const struct spec *, struct spec *, int) = dlsym(RTLD_DEFAULT, "SDL_OpenAudioDevice");
	int (*queue)(unsigned int, const void *, unsigned int) = dlsym(RTLD_DEFAULT, "SDL_QueueAudio");
	void (*pause)(unsigned int, int) = dlsym(RTLD_DEFAULT, "SDL_PauseAudioDevice");
	int (*init)(unsigned int) = dlsym(RTLD_DEFAULT, "SDL_InitSubSystem");
	void *file;

	if (!c_sound || !*c_sound || !rwFromFile || !loadWav || !open || !queue || !pause || !init)
		return;
	if (!device) {
		if (init(0x10) || !(file = rwFromFile(c_sound, "rb")) || !loadWav(file, 1, &spec, &data, &length))
			return;
		spec.callback = NULL;
		if (!(device = open(NULL, 0, &spec, NULL, 0)))
			return;
		pause(device, 0);
	}
	queue(device, data, length);
}

/* ---------------------------------------------------------------- the web: one thread does the waiting, the emulator's own thread gets the answers */
struct job {
	char *url, *post, *type, *body;
	size_t length;
	int status;
	rc_client_server_callback_t callback;
	void *data;
	struct job *next;
};
static struct job *l_todo, *l_done;
static pthread_mutex_t l_lock = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t l_wake = PTHREAD_COND_INITIALIZER;
static pthread_t l_thread;
static int l_running, l_waiting;

static void append(struct job **list, struct job *job)
{
	while (*list)
		list = &(*list)->next;
	job->next = NULL;
	*list = job;
}

static size_t collect(char *data, size_t size, size_t count, void *user)
{
	struct job *job = user;
	size_t n = size * count;
	char *more = realloc(job->body, job->length + n + 1);

	if (!more)
		return 0;
	job->body = more;
	memcpy(more + job->length, data, n);
	job->length += n;
	more[job->length] = 0;
	return n;
}

static void fetch(struct job *job)
{
	/* libcurl's numbers for its options never change */
	enum { WRITEDATA = 10001, URL = 10002, POSTFIELDS = 10015, USERAGENT = 10018, HTTPHEADER = 10023, WRITEFUNCTION = 20011, FOLLOWLOCATION = 52, NOSIGNAL = 99, TIMEOUT = 13,
		RESPONSE_CODE = 0x200002 };
	static void *curl;
	static void *(*easyInit)(void);
	static int (*setopt)(void *, int, ...), (*perform)(void *), (*getinfo)(void *, int, ...);
	static void (*cleanup)(void *), *(*addHeader)(void *, const char *), (*freeHeaders)(void *);
	char header[256];
	void *h, *headers = NULL;
	long status = 0;

	job->status = RC_API_SERVER_RESPONSE_CLIENT_ERROR;
	if (!curl && (curl = dlopen("libcurl.so.4", RTLD_NOW))) {
		easyInit = dlsym(curl, "curl_easy_init");
		setopt = dlsym(curl, "curl_easy_setopt");
		perform = dlsym(curl, "curl_easy_perform");
		getinfo = dlsym(curl, "curl_easy_getinfo");
		cleanup = dlsym(curl, "curl_easy_cleanup");
		addHeader = dlsym(curl, "curl_slist_append");
		freeHeaders = dlsym(curl, "curl_slist_free_all");
	}
	if (!curl || !easyInit || !setopt || !perform || !getinfo || !cleanup || !addHeader || !freeHeaders || !(h = easyInit())) {
		say("PROBLEM This Batocera has no libcurl, so achievements can't go online.");
		return;
	}
	setopt(h, URL, job->url);
	setopt(h, USERAGENT, c_agent ? c_agent : "TPak2Game/0.0.0");
	setopt(h, WRITEFUNCTION, collect);
	setopt(h, WRITEDATA, job);
	setopt(h, NOSIGNAL, 1L);
	setopt(h, FOLLOWLOCATION, 1L);
	setopt(h, TIMEOUT, 30L);
	if (job->post) {
		setopt(h, POSTFIELDS, job->post);
		if (job->type) {
			snprintf(header, sizeof(header), "Content-Type: %s", job->type);
			headers = addHeader(NULL, header);
			setopt(h, HTTPHEADER, headers);
		}
	}
	if (perform(h) == 0 && getinfo(h, RESPONSE_CODE, &status) == 0 && status)
		job->status = (int)status;
	else
		job->status = RC_API_SERVER_RESPONSE_RETRYABLE_CLIENT_ERROR;
	if (headers)
		freeHeaders(headers);
	cleanup(h);
}

static void *webThread(void *unused)
{
	(void)unused;
	pthread_mutex_lock(&l_lock);
	while (l_running || l_todo) {
		struct job *job = l_todo;

		if (!job) {
			pthread_cond_wait(&l_wake, &l_lock);
			continue;
		}
		l_todo = job->next;
		pthread_mutex_unlock(&l_lock);
		fetch(job);
		pthread_mutex_lock(&l_lock);
		append(&l_done, job);
	}
	pthread_mutex_unlock(&l_lock);
	return NULL;
}

static void serverCall(const rc_api_request_t *request, rc_client_server_callback_t callback, void *data, rc_client_t *client)
{
	struct job *job = calloc(1, sizeof(*job));

	(void)client;
	if (!job)
		return;
	job->url = strdup(request->url);
	job->post = request->post_data ? strdup(request->post_data) : NULL;
	job->type = request->content_type ? strdup(request->content_type) : NULL;
	job->callback = callback;
	job->data = data;
	pthread_mutex_lock(&l_lock);
	l_waiting++;
	append(&l_todo, job);
	pthread_cond_signal(&l_wake);
	pthread_mutex_unlock(&l_lock);
}

static void takeAnswers(void)
{
	for (;;) {
		rc_api_server_response_t response;
		struct job *job;

		pthread_mutex_lock(&l_lock);
		if ((job = l_done)) {
			l_done = job->next;
			l_waiting--;
		}
		pthread_mutex_unlock(&l_lock);
		if (!job)
			return;
		memset(&response, 0, sizeof(response));
		response.body = job->body ? job->body : "";
		response.body_length = job->length;
		response.http_status_code = job->status;
		job->callback(&response, job->data);
		free(job->url);
		free(job->post);
		free(job->type);
		free(job->body);
		free(job);
	}
}

/* ---------------------------------------------------------------- the achievements */
static uint32_t readMemory(uint32_t address, uint8_t *buffer, uint32_t count, rc_client_t *client)
{
	(void)client;
	if (!l_memory || address >= RDRAM_SIZE)
		return 0;
	if (count > RDRAM_SIZE - address)
		count = RDRAM_SIZE - address;
	memcpy(buffer, l_memory + address, count);       /* in the order RetroArch's N64 emulators have it, which the site goes by */
	return count;
}

static void onEvent(const rc_client_event_t *event, rc_client_t *client)
{
	(void)client;
	if (event->type == RC_CLIENT_EVENT_ACHIEVEMENT_TRIGGERED && event->achievement->id < WARNING_IDS) {
		say("EARNED %u %s", event->achievement->points, event->achievement->title);
		playSound();
	} else if (event->type == RC_CLIENT_EVENT_GAME_COMPLETED) {
		say("COMPLETE");
	} else if (event->type == RC_CLIENT_EVENT_SERVER_ERROR) {
		say("PROBLEM %s", event->server_error->error_message);
	}
}

static void onLoaded(int result, const char *error, rc_client_t *client, void *unused)
{
	rc_client_user_game_summary_t summary;

	(void)unused;
	if (result == RC_NO_GAME_LOADED) {
		say("UNKNOWN");
		return;
	}
	if (result != RC_OK) {
		say("PROBLEM %s", error && *error ? error : "The game's achievements didn't load.");
		return;
	}
	rc_client_get_user_game_summary(client, &summary);
	say("READY %u %u", summary.num_unlocked_achievements, summary.num_core_achievements);
}

static void onLogin(int result, const char *error, rc_client_t *client, void *unused)
{
	(void)unused;
	if (result != RC_OK) {
		say("PROBLEM %s", error && *error ? error : "The site couldn't be reached.");
		return;
	}
	rc_client_begin_identify_and_load_game(client, RC_CONSOLE_NINTENDO_64, c_rom, NULL, 0, onLoaded, NULL);
}

static void eachVi(void)
{
	if (!l_client)
		return;
	if (!l_memory && l_getMemory)
		l_memory = l_getMemory(M64P_DBG_PTR_RDRAM);
	takeAnswers();
	rc_client_do_frame(l_client);
}

static void start(void)
{
	if (l_client || !l_onEachVi || !c_user || !c_token || !c_rom || !*c_user || !*c_token)
		return;
	l_running = 1;
	if (pthread_create(&l_thread, NULL, webThread, NULL)) {
		l_running = 0;
		return;
	}
	l_client = rc_client_create(readMemory, serverCall);
	if (c_host && *c_host)
		rc_client_set_host(l_client, c_host);
	rc_client_set_hardcore_enabled(l_client, 0);     /* hardcore is for emulators that the site has checked */
	rc_client_set_event_handler(l_client, onEvent);
	rc_client_begin_login_with_token(l_client, c_user, c_token, onLogin, NULL);
	l_onEachVi(eachVi);
}

static void stop(void)
{
	int tries, waiting = 1;

	if (!l_client)
		return;
	l_onEachVi(NULL);
	for (tries = 0; waiting && tries < 60; tries++) {        /* an unlock that's on its way gets 6 seconds */
		takeAnswers();
		pthread_mutex_lock(&l_lock);
		waiting = l_waiting;
		pthread_mutex_unlock(&l_lock);
		if (waiting)
			usleep(100000);
	}
	pthread_mutex_lock(&l_lock);
	l_running = 0;
	pthread_cond_signal(&l_wake);
	pthread_mutex_unlock(&l_lock);
	if (waiting)
		pthread_detach(l_thread);
	else
		pthread_join(l_thread, NULL);
	if (!waiting)
		rc_client_destroy(l_client);
	l_client = NULL;
	l_memory = NULL;
}

/* ---------------------------------------------------------------- being an input plugin */
#define REAL(name) ptr_##name real = l_real ? (ptr_##name)dlsym(l_real, #name) : NULL

EXPORT m64p_error CALL PluginStartup(m64p_dynlib_handle core, void *context, void (*debug)(void *, int, const char *))
{
	if (!l_real)
		readSettings();
	if (!l_real && c_input)
		l_real = dlopen(c_input, RTLD_NOW);
	REAL(PluginStartup);
	if (!real)
		return M64ERR_PLUGIN_FAIL;
	l_getMemory = dlsym(core, "DebugMemGetPointer");
	l_onEachVi = dlsym(core, "TPakOnEachVi");
	return real(core, context, debug);
}

EXPORT m64p_error CALL PluginShutdown(void)
{
	REAL(PluginShutdown);
	stop();
	return real ? real() : M64ERR_SUCCESS;
}

EXPORT m64p_error CALL PluginGetVersion(m64p_plugin_type *type, int *version, int *api, const char **name, int *caps)
{
	if (type)
		*type = M64PLUGIN_INPUT;
	if (version)
		*version = 0x010000;
	if (api)
		*api = 0x020101;
	if (name)
		*name = "TPak2Game achievements";
	if (caps)
		*caps = 0;
	return M64ERR_SUCCESS;
}

EXPORT int CALL RomOpen(void)
{
	REAL(RomOpen);
	int ok = real ? real() : 1;

	if (ok)
		start();
	return ok;
}

EXPORT void CALL RomClosed(void)
{
	REAL(RomClosed);
	stop();
	if (real)
		real();
}

EXPORT void CALL ControllerCommand(int control, unsigned char *command) { REAL(ControllerCommand); if (real) real(control, command); }
EXPORT void CALL InitiateControllers(CONTROL_INFO info) { REAL(InitiateControllers); if (real) real(info); }
EXPORT void CALL SDL_KeyDown(int mod, int key) { REAL(SDL_KeyDown); if (real) real(mod, key); }
EXPORT void CALL SDL_KeyUp(int mod, int key) { REAL(SDL_KeyUp); if (real) real(mod, key); }

EXPORT void CALL GetKeys(int control, BUTTONS *keys)
{
	static ptr_GetKeys real;
	if (!real && l_real)
		real = (ptr_GetKeys)dlsym(l_real, "GetKeys");
	if (real)
		real(control, keys);
}

EXPORT void CALL ReadController(int control, unsigned char *command)
{
	static ptr_ReadController real;
	if (!real && l_real)
		real = (ptr_ReadController)dlsym(l_real, "ReadController");
	if (real)
		real(control, command);
}
