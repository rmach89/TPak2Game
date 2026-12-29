// SPDX-License-Identifier: GPL-2.0-or-later
// One Game Boy with an accessory, run by GBE+ (https://github.com/shonumi/gbe-plus). It has no window: the app shows the
// picture and passes on the buttons, through a piece of shared memory. Linked Game Boys are processes of their own.
#include <fcntl.h>
#include <linux/videodev2.h>
#include <poll.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <sys/prctl.h>
#include <sys/stat.h>
#include <signal.h>
#include <time.h>
#include <unistd.h>
#include <atomic>
#include <cstring>
#include <thread>
#include "dmg/core.h"
#include "common/config.h"
#include "common/util.h"

// app/gbplay.py has the same list
struct Shared {
    u32 version;                         // 1
    std::atomic<u32> state;              // 1 starting, 2 playing, 3 finished, 4 not possible
    std::atomic<u32> frame, width, height, rumble, prints, swipes;
    std::atomic<u32> buttons;            // bits: A B Select Start Right Left Up Down
    std::atomic<u32> use, stop, pause;   // use counts up each time the accessory's button is pressed
    std::atomic<s32> tilt_x, tilt_y;     // -1000 to 1000
    std::atomic<u32> keys_in, keys[32];  // WorkBoy: SDL keys, and 0x80000000 when let go
    std::atomic<u32> move, reload;       // the sewing machine: Left Right Up Down Sew Menu; and a new card is in the reader
    std::atomic<u32> camera, linked, photo_ready;
    u32 device, infrared, item, huc, players, player, port_mine, port_theirs, finger_pad, sonar, volume, rom_ok;
    char rom[512], save[512], folder[512], card[512], picture[512], webcam[64], message[64];
    u8 photo[128 * 112];                 // what the camera sees, from the app when there's no webcam
    u32 pixels[288 * 240];
};

static Shared *S;
static DMG_core *core;
static u8 seen[128 * 112];
static std::atomic<bool> still;                 // still: a picture that was picked, instead of the webcam

bool tpak_over() { return S->stop; }
static void on_signal(int) { if (S) S->stop = 1; }

static u64 now_ns() {
    timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec * 1000000000ull + t.tv_nsec;
}

// ---- the save: written next to the old one and then put in its place, so it's never half there
static void save() {
    if (!core->core_mmu.cart.battery) return;
    std::string final = S->save, temp = final + ".new";
    config::save_export_path = temp;
    if (core->core_mmu.save_backup(final)) rename(temp.c_str(), final.c_str());            // the app then puts it on the drive
}

static u64 look_at_save() {
    u64 h = 1469598103934665603ull;
    auto add = [&](const u8 *p, size_t n) { for (size_t i = 0; i < n; i++) h = (h ^ p[i]) * 1099511628211ull; };
    for (auto &bank : core->core_mmu.random_access_bank) add(bank.data(), bank.size());
    add(&core->core_mmu.memory_map[0xA000], 0x2000);
    return h;
}

// ---- the Game Boy Printer: each print is added to a file, which the app turns into a picture
void tpak_print(const u8 *dots, u32 height, u8 before, u8 after, u8 exposure) {
    u32 n = S->prints + 1;
    std::string path = std::string(S->folder) + "print" + util::to_str(S->player) + "-" + util::to_str(n) + ".dots";
    if (FILE *f = fopen(path.c_str(), "wb")) {
        u8 head[8] = {'T', 'P', 'R', 'T', before, after, exposure, u8(height / 16)};
        fwrite(head, 1, sizeof head, f);
        fwrite(dots, 1, 160 * height, f);
        fclose(f);
        S->prints = n;
    }
}

// ---- the Game Boy Camera: what the sensor sees, with the game's own brightness and dots
void tpak_take_picture(const u8 *set, u8 *tiles) {
    int light = (set[2] << 8) | set[3], shade[128 * 112];
    bool inverted = set[4] & 8;
    for (int y = 0; y < 112; y++) for (int x = 0; x < 128; x++) {
        // The sensor is noisy and doesn't see pure black. The game sets how long it looks from how bright the last picture was
        int v = 8 + seen[y * 128 + x] * 225 / 255;
        v = v * light / 0x600;
        shade[y * 128 + x] = v > 255 ? 255 : v;
    }
    memset(tiles, 0, 0xE00);
    for (int y = 0; y < 112; y++) for (int x = 0; x < 128; x++) {
        auto at = [&](int xx, int yy) { return shade[(yy < 0 ? 0 : yy > 111 ? 111 : yy) * 128 + (xx < 0 ? 0 : xx > 127 ? 127 : xx)]; };
        int v = at(x, y);
        if ((set[1] & 0xE0) == 0xE0) v += (4 * v - at(x - 1, y) - at(x + 1, y) - at(x, y - 1) - at(x, y + 1)) / 2;   // sharper edges
        if (inverted) v = 255 - v;
        const u8 *m = set + 6 + ((y & 3) * 4 + (x & 3)) * 3;
        int dot = v < m[0] ? 3 : v < m[1] ? 2 : v < m[2] ? 1 : 0;
        u8 *t = tiles + ((y >> 3) * 16 + (x >> 3)) * 16 + (y & 7) * 2;
        t[0] |= (dot & 1) << (7 - (x & 7));
        t[1] |= (dot >> 1) << (7 - (x & 7));
    }
}

// Webcams that only send compressed pictures aren't understood; nearly all can send plain ones when they're small
static bool watch_webcam() {
    int fd = open(S->webcam, O_RDWR | O_NONBLOCK | O_CLOEXEC);
    if (fd < 0) return false;
    v4l2_format f = {};
    f.type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
    f.fmt.pix.width = 320;
    f.fmt.pix.height = 240;
    f.fmt.pix.pixelformat = V4L2_PIX_FMT_YUYV;
    f.fmt.pix.field = V4L2_FIELD_ANY;
    v4l2_requestbuffers r = {};
    r.count = 3;
    r.type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
    r.memory = V4L2_MEMORY_MMAP;
    if (ioctl(fd, VIDIOC_S_FMT, &f) || f.fmt.pix.pixelformat != V4L2_PIX_FMT_YUYV || ioctl(fd, VIDIOC_REQBUFS, &r) || !r.count) { close(fd); return false; }
    static u8 *at[4];
    static size_t size[4];
    for (u32 i = 0; i < r.count && i < 4; i++) {
        v4l2_buffer b = {};
        b.type = r.type; b.memory = r.memory; b.index = i;
        if (ioctl(fd, VIDIOC_QUERYBUF, &b)) { close(fd); return false; }
        size[i] = b.length;
        at[i] = (u8 *)mmap(nullptr, b.length, PROT_READ, MAP_SHARED, fd, b.m.offset);
        if (at[i] == MAP_FAILED || ioctl(fd, VIDIOC_QBUF, &b)) { close(fd); return false; }
    }
    int on = V4L2_BUF_TYPE_VIDEO_CAPTURE;
    if (ioctl(fd, VIDIOC_STREAMON, &on)) { close(fd); return false; }
    int w = f.fmt.pix.width, h = f.fmt.pix.height, line = f.fmt.pix.bytesperline;
    std::thread([=] {
        while (!S->stop) {
            pollfd p = {fd, POLLIN, 0};
            if (poll(&p, 1, 200) < 1) continue;
            v4l2_buffer b = {};
            b.type = V4L2_BUF_TYPE_VIDEO_CAPTURE; b.memory = V4L2_MEMORY_MMAP;
            if (ioctl(fd, VIDIOC_DQBUF, &b)) { if (errno == EAGAIN) continue; break; }
            const u8 *data = at[b.index];
            int side = w * 7 < h * 8 ? w * 7 : h * 8, cw = side / 7, ch = side / 8;    // the middle, 8 wide and 7 high
            if (b.index < 4 && size[b.index] >= (size_t)line * h)
                if (!still) for (int y = 0; y < 112; y++) for (int x = 0; x < 128; x++)
                    seen[y * 128 + x] = data[((h - ch) / 2 + y * ch / 112) * line + ((w - cw) / 2 + x * cw / 128) * 2];
            S->camera = 2;
            ioctl(fd, VIDIOC_QBUF, &b);
        }
        close(fd);
    }).detach();
    return true;
}

// ---- 60 times a second: show the picture, then see what the player does
static void each_frame(std::vector<u32> &screen) {
    static u64 next = now_ns(), last_save = now_ns(), saved = look_at_save();
    static u32 before, moved, used = S->use, keys = S->keys_in, cards = S->reload;
    static const int key[8] = {'z', 'x', ' ', 13, 0x4000004F, 0x40000050, 0x40000052, 0x40000051};
    u32 w = config::sys_width, h = config::sys_height;
    if (w * h <= 288 * 240 && screen.size() >= w * h) {
        memcpy(S->pixels, screen.data(), w * h * 4);
        S->width = w;
        S->height = h;
    }
    S->frame++;
    S->state = 2;
    S->rumble = core->core_pad.is_rumbling;
    S->linked = core->core_cpu.controllers.serial_io.sio_stat.connected;

    while (S->pause && !S->stop) { usleep(10000); next = now_ns(); }
    u32 buttons = S->buttons;
    for (int i = 0; i < 8; i++) if ((buttons ^ before) >> i & 1) core->feed_key_input(key[i], buttons >> i & 1);
    if (buttons & ~before) core->core_mmu.memory_map[IF_FLAG] |= 0x10;
    before = buttons;
    if (S->device == SIO_SEWING_MACHINE) {
        u32 move = S->move, con[6] = {config::con_key_left, config::con_key_right, config::con_key_up, config::con_key_down, config::con_key_1, config::con_key_2};
        for (int i = 0; i < 6; i++) if ((move ^ moved) >> i & 1) core->core_pad.process_keyboard(con[i], move >> i & 1);
        moved = move;
        if (S->frame == 2) core->core_pad.process_keyboard(config::gbe_key_l_trigger, true);   // the cloth, below the game
        if (core->core_pad.con_update) core->core_cpu.controllers.serial_io.singer_izek_update();
    }
    if (cards != S->reload) { cards = S->reload; core->get_core_data(1); }
    config::ir_db_index = S->item;
    while (keys != S->keys_in) {
        u32 k = S->keys[keys++ % 32];
        core->core_pad.process_keyboard(k & 0x7FFFFFFF, !(k >> 31));
    }
    if (used != S->use) { used++; core->handle_hotkey(SDLK_F3, true); S->swipes++; }
    if (core->core_mmu.cart.mbc_type == DMG_MMU::MBC7) {                                   // tilted as far as the stick is
        core->core_pad.sensor_x = 2047 - S->tilt_x * 150 / 1000;
        core->core_pad.sensor_y = 2047 - S->tilt_y * 150 / 1000;
    }
    if (S->photo_ready) { still = true; memcpy(seen, S->photo, sizeof seen); S->photo_ready = 0; }

    u64 now = now_ns();
    if (now - last_save > 3000000000ull) {                                                 // so little is lost in a power cut
        last_save = now;
        u64 look = look_at_save();
        if (look != saved) { saved = look; save(); }
    }
    next += 16742706;                                                                      // 59.7275 a second
    if (now > next + 100000000) next = now;
    if (next > now) { timespec t = {0, (long)(next - now)}; nanosleep(&t, nullptr); }
}

static bool connect_all() {
    auto &sio = core->core_cpu.controllers.serial_io;
    if (S->huc) {
        core->core_mmu.ir_stat.network_id = 1 - S->player;
        sio.set_huc_ir_connection();
    }
    for (int i = 0; i < 1000 && !S->stop; i++) {
        sio.process_network_communication();
        if (sio.sio_stat.connected && (S->device != SIO_4_PLAYER_ADAPTER || !sio.is_master || sio.max_clients >= S->players - 1)) return true;
        usleep(10000);
    }
    return false;
}

extern "C" __attribute__((visibility("default"))) int play(const char *shared) {
    int fd = open(shared, O_RDWR | O_CLOEXEC);
    struct stat st;
    if (fd < 0 || fstat(fd, &st) || (size_t)st.st_size < sizeof(Shared)) return 2;
    S = (Shared *)mmap(nullptr, sizeof(Shared), PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    close(fd);
    if (S == MAP_FAILED || S->version != 1) return 2;
    prctl(PR_SET_PDEATHSIG, SIGTERM);                                                      // the app is gone: save and stop
    signal(SIGTERM, on_signal);
    signal(SIGINT, on_signal);
    signal(SIGHUP, on_signal);
    signal(SIGPIPE, SIG_IGN);
    S->state = 1;

    config::rom_file = S->rom;
    config::save_file = S->save;
    config::data_path = S->folder;
    config::cfg_path = S->folder;
    config::ss_path = S->folder;
    config::external_card_file = S->card;
    config::external_image_file = S->picture;
    config::sio_device = S->device;
    config::ir_device = S->infrared;
    config::ir_db_index = S->item;
    config::use_ddr_mapping = S->finger_pad;
    config::cart_type = S->huc ? DMG_HUC_IR : S->sonar ? DMG_MBC1S : NORMAL_CART;
    config::netplay_id = S->player;
    config::use_netplay = S->players > 1;
    config::netplay_hard_sync = true;
    config::netplay_sync_threshold = S->device == SIO_4_PLAYER_ADAPTER ? 512 : S->infrared || S->huc ? S->huc ? 40 : 4 : 64;
    config::netplay_server_port = S->port_mine;
    config::netplay_client_port = S->port_theirs;
    config::netplay_client_ip = "127.0.0.1";
    config::volume = config::old_volume = S->volume;
    config::sample_size = 512;
    config::sample_rate = 48000;
    config::use_stereo = true;
    config::sdl_render = config::use_opengl = config::use_osd = config::use_haptics = config::use_motion = config::use_cheats = false;
    config::use_external_interfaces = true;
    config::turbo = true;                                                                  // each_frame keeps the time
    config::render_external_sw = each_frame;
    config::gb_type = 0;
    config::resize_mode = 0;
    config::scaling_factor = 1;

    if (!getenv("TPAK_SOUND_TEST")) SDL_Init(0);
    core = new DMG_core();
    config::gb_type = get_system_type_from_file(config::rom_file);
    if (!core->read_file(config::rom_file)) { S->state = 4; return 3; }
    S->rom_ok = 1;
    if (S->webcam[0] && !watch_webcam()) S->camera = 3;
    core->start();
    if (!core->running) {                                                                  // no sound here: play on without it
        core->running = true;
        core->core_cpu.running = true;
        core->core_cpu.controllers.serial_io.init();
        core->core_pad.init();
    }
    if (config::use_netplay && !connect_all()) {
        if (S->stop) { S->state = 3; _exit(0); }                                           // changed their mind
        S->state = 4; strcpy(S->message, "link");
        return 4;
    }
    if (config::gb_type == SYS_GBC) core->core_cpu.reg.a = 0x11;
    while (!S->stop && core->running) core->step();
    save();
    if (config::sio_device == SIO_TURBO_FILE) core->core_cpu.controllers.serial_io.turbo_file_save_data(config::data_path + "turbo_file_gb.sav");
    S->state = 3;
    fflush(stdout);
    _exit(0);                                                                              // GBE+ would write everything again
}
