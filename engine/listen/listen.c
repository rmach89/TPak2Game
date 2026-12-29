/* SPDX-License-Identifier: GPL-2.0-or-later
 * listen.so: the Voice Recognition Unit of Hey You, Pikachu!, with this computer's microphone.
 *
 * To the emulator this is an input plugin. It passes everything on to the real one, and is itself the voice unit in port 4.
 * The game hands the unit its words as sounds, in a code of Nintendo's own. Those sounds become PocketSphinx's word list, so
 * no list of words is needed here. Everything is heard and forgotten on this computer; nothing is stored or sent.
 *
 * TPAK_LISTEN names a file with key=value lines: input, model, log. It's deleted once read. */
#include <dlfcn.h>
#include <pthread.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

#define M64P_PLUGIN_PROTOTYPES 1
#include "m64p_common.h"
#include "m64p_plugin.h"
#include "m64p_types.h"
#include <pocketsphinx.h>

#define PORT 3                           /* the unit goes in the fourth controller port */
#define RATE 16000
#define MAX_WORDS 256
#define MAX_SOUNDS 48
#define TALK_MS 3500                     /* the longest that it listens */
#define QUIET_MS 450                     /* this much silence after a word ends it */

static char *c_input, *c_model, *c_log;
static void *l_real;

/* ---------------------------------------------------------------- the game's sounds: the first code of each, in order */
static const struct { uint16_t from; const char *sound; } SOUNDS[] = {
	{ 0x000, "" }, { 0x009, "IY" }, { 0x02A, "IH" }, { 0x04B, "EH" }, { 0x06C, "AE" }, { 0x099, "AH" }, { 0x0CF, "UW" }, { 0x0FF, "UH" },
	{ 0x123, "AO" }, { 0x14A, "AA" }, { 0x165, "EY" }, { 0x195, "AY" }, { 0x1CE, "OY" }, { 0x1DD, "AW" }, { 0x1F8, "OW" }, { 0x219, "ER" },
	{ 0x23A, "AA R" }, { 0x273, "ER" }, { 0x276, "UH R" }, { 0x297, "IH R" }, { 0x29D, "EH R" }, { 0x2AC, "ER" }, { 0x2B8, "EH R" },
	{ 0x2BE, "AA R" }, { 0x2D6, "AO R" }, { 0x2DF, "L" }, { 0x2EE, "AH L" }, { 0x2F1, "R" }, { 0x300, "ER" }, { 0x303, "Y" }, { 0x30F, "W" },
	{ 0x327, "M" }, { 0x339, "N" }, { 0x34B, "NG" }, { 0x35D, "CH" }, { 0x363, "JH" }, { 0x369, "DH" }, { 0x36F, "B" }, { 0x381, "D" },
	{ 0x393, "G" }, { 0x3A5, "P" }, { 0x3B7, "T" }, { 0x3C9, "K" }, { 0x3DB, "Z" }, { 0x3E4, "ZH" }, { 0x3E7, "V" }, { 0x3ED, "F" },
	{ 0x3F6, "TH" }, { 0x3F9, "S" }, { 0x3FF, "SH" }, { 0x405, "HH" }, { 0x414, "" }, { 0x448, NULL },
};

/* "P IY K AH CH UW" for the codes of a word. 0 when a code isn't one of these. */
static int soundsOf(const uint16_t *codes, int count, char *out, size_t size)
{
	int i, k, vowel = 0;

	*out = 0;
	for (i = 0; i < count; i++) {
		const char *s;

		if (codes[i] >= 0x448)
			return 0;
		for (k = 0; SOUNDS[k + 1].from <= codes[i]; k++)
			;
		s = SOUNDS[k].sound;
		if (!*s)
			continue;
		if (!strcmp(s, "AH L") && vowel)
			s = "L";
		if (strlen(out) + strlen(s) + 2 > size)
			return 0;
		if (*out)
			strcat(out, " ");
		strcat(out, s);
		vowel = (codes[i] < 0x23A || codes[i] == 0x273) && codes[i] >= 9;
	}
	return *out != 0;
}

/* ---------------------------------------------------------------- the settings, and the log */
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
	const char *path = getenv("TPAK_LISTEN");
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
		TAKE(input) TAKE(model) TAKE(log)
#undef TAKE
	}
	fclose(f);
	unlink(path);
	unsetenv("TPAK_LISTEN");
}

/* ---------------------------------------------------------------- the microphone, through the SDL that's loaded already */
struct spec { int freq; unsigned short format; unsigned char channels, silence; unsigned short samples, padding; unsigned int size; void *callback, *userdata; };
static unsigned int l_mic;
static unsigned int (*sdl_take)(unsigned int, void *, unsigned int);
static void (*sdl_pause)(unsigned int, int), (*sdl_clear)(unsigned int), (*sdl_close)(unsigned int);

static int openMic(void)
{
	unsigned int (*open)(const char *, int, const struct spec *, struct spec *, int) = dlsym(RTLD_DEFAULT, "SDL_OpenAudioDevice");
	int (*init)(unsigned int) = dlsym(RTLD_DEFAULT, "SDL_InitSubSystem");
	const char *(*error)(void) = dlsym(RTLD_DEFAULT, "SDL_GetError");
	struct spec spec = { .freq = RATE, .format = 0x8010, .channels = 1, .samples = 512 };

	sdl_take = dlsym(RTLD_DEFAULT, "SDL_DequeueAudio");
	sdl_pause = dlsym(RTLD_DEFAULT, "SDL_PauseAudioDevice");
	sdl_clear = dlsym(RTLD_DEFAULT, "SDL_ClearQueuedAudio");
	sdl_close = dlsym(RTLD_DEFAULT, "SDL_CloseAudioDevice");
	if (l_mic)
		return 1;
	if (!open || !init || !sdl_take || !sdl_pause || !sdl_clear || !sdl_close || init(0x10) || !(l_mic = open(NULL, 1, &spec, NULL, 0))) {
		say("PROBLEM No microphone: %s", error ? error() : "SDL is missing");
		return 0;
	}
	return 1;
}

/* ---------------------------------------------------------------- hearing words */
static ps_decoder_t *l_ear;
static char l_words[MAX_WORDS][256];     /* each word's sounds; empty when it couldn't be read */
static char l_known[MAX_WORDS][256];     /* those that the decoder has been taught */
static int l_count, l_changed;

static int openEar(void)
{
	ps_config_t *config;

	if (l_ear)
		return 1;
	memset(l_known, 0, sizeof(l_known));
	err_set_loglevel(ERR_FATAL);
	config = ps_config_init(NULL);
	ps_config_set_str(config, "hmm", c_model);
	ps_config_set_str(config, "dict", NULL);
	ps_config_set_str(config, "lm", NULL);
	ps_config_set_int(config, "samprate", RATE);
	l_ear = ps_init(config);
	ps_config_free(config);
	if (!l_ear)
		say("PROBLEM The speech files couldn't be read.");
	return l_ear != NULL;
}

/* The words that can be heard now, as a choice between them all */
static int learnWords(void)
{
	size_t size = 100 + MAX_WORDS * 24;
	char *grammar = malloc(size), name[24];
	int i, n = 0, ok;

	if (!grammar)
		return 0;
	strcpy(grammar, "#JSGF V1.0; grammar words; public <word> = ");
	for (i = 0; i < l_count; i++) {
		if (!*l_words[i])
			continue;
		snprintf(name, sizeof(name), "%sw%d", n++ ? " | " : "", i);
		strcat(grammar, name);
	}
	strcat(grammar, " ;");
	ok = n && ps_add_jsgf_string(l_ear, "words", grammar) == 0 && ps_activate_search(l_ear, "words") == 0;
	free(grammar);
	return ok;
}

static void teachSounds(void)
{
	char name[24];
	int i, update = 0;

	for (i = 0; i < l_count; i++) {
		if (*l_words[i] && strcmp(l_words[i], l_known[i]))
			update = 1;
	}
	if (!update)
		return;
	/* a word can't be taught twice, so start over with an empty dictionary */
	ps_free(l_ear);
	l_ear = NULL;
	if (!openEar())
		return;
	for (i = 0; i < l_count; i++) {
		snprintf(name, sizeof(name), "w%d", i);
		if (*l_words[i] && ps_add_word(l_ear, name, l_words[i], 0) < 0)
			*l_words[i] = 0;
		strcpy(l_known[i], l_words[i]);
	}
}

/* ---------------------------------------------------------------- the thread that listens */
static pthread_t l_thread;
static pthread_mutex_t l_lock = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t l_wake = PTHREAD_COND_INITIALIZER;
static int l_running, l_wanted;          /* wanted: the game has switched the unit's microphone on */
static volatile int l_busy;                       /* the thread is hearing, or working out what it heard */
static unsigned int l_turn, l_mine;      /* which time it was switched on, and which one the thread is at */
static volatile int l_talking, l_result = -1, l_loud;

static int loudness(const int16_t *data, int n)
{
	int64_t sum = 0, mean = 0;
	int i;

	for (i = 0; i < n; i++)
		mean += data[i];
	mean /= n ? n : 1;
	for (i = 0; i < n; i++)
		sum += llabs(data[i] - mean);
	return n ? (int)(sum / n) : 0;
}

static long now(void)
{
	struct timespec t;
	clock_gettime(CLOCK_MONOTONIC, &t);
	return t.tv_sec * 1000 + t.tv_nsec / 1000000;
}

/* One time that someone may talk: which word it was, or -1 */
static int hear(int (*stop)(void))
{
	static int16_t all[RATE / 1000 * (TALK_MS + 500)];         /* understood in one go: that works out how the room sounds first */
	int16_t data[RATE / 50];
	int total = 0;
	int filled = 0, heard = 0, quiet = 0, floor = 0, blocks = 0, word = -1, score;
	long until = now() + TALK_MS;
	const char *text;

	sdl_clear(l_mic);
	sdl_pause(l_mic, 0);
	while (now() < until && !stop()) {
		unsigned int got = sdl_take(l_mic, (char *)data + filled, sizeof(data) - filled);
		int loud;

		filled += got;
		if (filled < (int)sizeof(data)) {
			usleep(5000);
			continue;
		}
		filled = 0;
		loud = loudness(data, RATE / 50);
		if (loud > l_loud)
			l_loud = loud;
		if (blocks++ < 5)                                  /* what this room sounds like */
			floor = loud > floor ? loud : floor;
		if (total + RATE / 50 <= (int)(sizeof(all) / sizeof(*all))) {
			memcpy(all + total, data, sizeof(data));
			total += RATE / 50;
		}
		if (loud > 120 && loud > floor * 2 + 40)
			heard++, quiet = 0;
		else if (heard)
			quiet++;
		if (heard > 5 && quiet * 20 >= QUIET_MS)
			break;
	}
	sdl_pause(l_mic, 1);
	if (heard > 5 && l_running) {                              /* also when the talk button was let go early */
		ps_start_utt(l_ear);
		ps_process_raw(l_ear, all, total, 0, 1);
		ps_end_utt(l_ear);
		text = ps_get_hyp(l_ear, &score);
		if (text && *text == 'w')
			word = atoi(text + 1);
	}
	say("HEARD %s (loudness %d)", word >= 0 && word < l_count ? l_words[word] : heard > 5 ? "nothing it knows" : "nobody", l_loud);
	return word < l_count ? word : -1;
}

static int stopped(void)
{
	return !l_wanted || !l_running || l_turn != l_mine;
}

static void *listening(void *unused)
{
	(void)unused;
	pthread_mutex_lock(&l_lock);
	while (l_running) {
		int word = -1;

		if (!l_wanted || l_turn == l_mine) {
			pthread_cond_wait(&l_wake, &l_lock);
			continue;
		}
		l_mine = l_turn;
		l_busy = 1;
		if (l_changed) {
			l_changed = 0;
			teachSounds();
		}
		if (l_ear && learnWords()) {
			pthread_mutex_unlock(&l_lock);
			word = hear(stopped);
			pthread_mutex_lock(&l_lock);
		}
		l_busy = 0;
		if (l_turn != l_mine)
			continue;                                  /* switched on again meanwhile */
		l_result = word;
		l_wanted = 0;
		l_talking = 0;                                     /* tells the game that there's an answer */
	}
	pthread_mutex_unlock(&l_lock);
	return NULL;
}

static void start(void)
{
	if (l_running || !c_model || !openEar() || !openMic())
		return;
	l_running = 1;
	if (pthread_create(&l_thread, NULL, listening, NULL))
		l_running = 0;
	else
		say("READY");
}

static void stop(void)
{
	if (l_running) {
		pthread_mutex_lock(&l_lock);
		l_running = l_wanted = 0;
		pthread_cond_signal(&l_wake);
		pthread_mutex_unlock(&l_lock);
		pthread_join(l_thread, NULL);
	}
	if (l_mic)
		sdl_close(l_mic);
	l_mic = 0;
	if (l_ear)
		ps_free(l_ear);
	l_ear = NULL;
	l_count = 0;
	l_talking = 0;
}

/* ---------------------------------------------------------------- the voice unit, as the emulator asks for it */
EXPORT void CALL SendVRUWord(uint16_t length, uint16_t *word, uint8_t lang)
{
	(void)lang;
	pthread_mutex_lock(&l_lock);
	if (l_count < MAX_WORDS) {
		if (length > MAX_SOUNDS || !soundsOf(word, length, l_words[l_count], sizeof(l_words[0]))) {
			l_words[l_count][0] = 0;
			say("a word that can't be read, of %d sounds", length);
		}
		l_count++;
		l_changed = 1;
	}
	pthread_mutex_unlock(&l_lock);
}

EXPORT void CALL ClearVRUWords(uint8_t length)
{
	(void)length;
	pthread_mutex_lock(&l_lock);
	l_count = 0;
	pthread_mutex_unlock(&l_lock);
}

EXPORT void CALL SetVRUWordMask(uint8_t length, uint8_t *mask) { (void)length; (void)mask; }

EXPORT void CALL SetMicState(int state)
{
	pthread_mutex_lock(&l_lock);
	if (state && l_running && !l_wanted) {
		l_result = -1;
		l_wanted = l_talking = 1;
		l_turn++;
		pthread_cond_signal(&l_wake);
	} else if (!state) {
		l_wanted = 0;
		if (!l_busy)
			l_talking = 0;
	}
	pthread_mutex_unlock(&l_lock);
}

EXPORT void CALL ReadVRUResults(uint16_t *errors, uint16_t *results, uint16_t *mic, uint16_t *voice, uint16_t *length, uint16_t *matches)
{
	int i;

	for (i = 0; i < 80 && l_busy && !l_wanted; i++)            /* let go of the button just now: nearly there */
		usleep(5000);
	*errors = 0;
	*results = l_result >= 0;
	*mic = *voice = 0xBB8;
	*length = 0x8004;
	for (i = 0; i < 5; i++) {
		matches[i * 2] = i == 0 && l_result >= 0 ? (uint16_t)l_result : 0x7FFF;
		matches[i * 2 + 1] = 0;
	}
	l_result = -1;
}

/* ---------------------------------------------------------------- trying the microphone from the app */
static int never(void) { return 0; }

/* Listens once for one of the words in sounds, one per line. Returns which one, -1 for none of them, -2 when it can't listen. */
EXPORT int CALL TryMicrophone(const char *model, const char *log, const char *sounds, int *loud)
{
	char *copy = strdup(sounds), *line, *rest = copy;
	int word = -2;

	c_model = strdup(model);
	c_log = strdup(log);
	while ((line = strsep(&rest, "\n")) && l_count < MAX_WORDS)
		snprintf(l_words[l_count++], sizeof(l_words[0]), "%s", line);
	free(copy);
	l_running = 1;
	if (openEar() && openMic()) {
		teachSounds();
		if (learnWords())
			word = hear(never);
	}
	l_running = 0;
	*loud = l_loud;
	stop();
	return word;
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
	return real ? real(core, context, debug) : M64ERR_PLUGIN_FAIL;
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
		*name = "TPak2Game voice unit";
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

EXPORT void CALL InitiateControllers(CONTROL_INFO info)
{
	REAL(InitiateControllers);
	if (real)
		real(info);
	info.Controls[PORT].Present = 1;
	info.Controls[PORT].RawData = 0;
	info.Controls[PORT].Plugin = PLUGIN_NONE;
	info.Controls[PORT].Type = CONT_TYPE_VRU;
}

EXPORT void CALL GetKeys(int control, BUTTONS *keys)
{
	static ptr_GetKeys real;

	if (control == PORT) {
		keys->Value = l_talking ? 0x0020 : 0;              /* how the emulator is told that someone is talking */
		return;
	}
	if (!real && l_real)
		real = (ptr_GetKeys)dlsym(l_real, "GetKeys");
	if (real)
		real(control, keys);
}

EXPORT void CALL ReadController(int control, unsigned char *command)
{
	static ptr_ReadController real;

	if (control == PORT)
		return;
	if (!real && l_real)
		real = (ptr_ReadController)dlsym(l_real, "ReadController");
	if (real)
		real(control, command);
}

EXPORT void CALL ControllerCommand(int control, unsigned char *command) { REAL(ControllerCommand); if (real && control != PORT) real(control, command); }
EXPORT void CALL SDL_KeyDown(int mod, int key) { REAL(SDL_KeyDown); if (real) real(mod, key); }
EXPORT void CALL SDL_KeyUp(int mod, int key) { REAL(SDL_KeyUp); if (real) real(mod, key); }
