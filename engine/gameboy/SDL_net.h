/* SPDX-License-Identifier: GPL-2.0-or-later
   The few SDL_net calls that GBE+ makes, over sockets that only this computer can reach. The linked Game Boys here are
   processes of their own that talk to each other this way, so nothing has to be open to the network. Once two are connected, the
   bytes go through shared memory: a Game Boy looks for them millions of times a second, which is too often for a socket. */
#pragma once
#include <arpa/inet.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <fcntl.h>
#include <poll.h>
#include <sched.h>
#include <stdio.h>
#include <sys/mman.h>
#include <sys/socket.h>
#include <unistd.h>
#include <atomic>
#include <SDL.h>

typedef struct { Uint32 host; Uint16 port; } IPaddress;           /* both in network byte order */
struct tpak_ring { std::atomic<Uint32> in; char gap[60]; std::atomic<Uint32> out; char gap2[60]; Uint8 data[4096]; };
struct tpak_socket { int fd; bool listens, ready; tpak_ring *to, *from; };
struct tpak_set { tpak_socket *of[4]; };
typedef tpak_socket *TCPsocket;
typedef tpak_set *SDLNet_SocketSet;
typedef tpak_socket *SDLNet_GenericSocket;

static inline int SDLNet_Init() { return 0; }
static inline void SDLNet_Quit() {}
static inline const char *SDLNet_GetError() { return "no connection"; }
static inline Uint16 SDLNet_Read16(const void *p) { return ntohs(*(const Uint16 *)p); }

static inline int SDLNet_ResolveHost(IPaddress *at, const char *host, Uint16 port) {
    at->host = host ? htonl(INADDR_LOOPBACK) : 0;
    at->port = htons(port);
    return 0;
}

bool tpak_over();                                                 /* the player quits: see gameboy.cpp */

/* Waiting for another Game Boy: at first without giving up the processor for long, then in short naps */
static inline void tpak_wait(Uint32 &times) { if (++times < 64) return; if (times < 2000) sched_yield(); else usleep(50); }

/* Both ends know the numbers of the connection, so that's the memory's name */
static inline TCPsocket tpak_connected(int fd, bool first) {
    sockaddr_in a = {}, b = {};
    socklen_t n = sizeof a, m = sizeof b;
    getsockname(fd, (sockaddr *)&a, &n);
    getpeername(fd, (sockaddr *)&b, &m);
    char name[80];
    int low = ntohs(first ? a.sin_port : b.sin_port), high = ntohs(first ? b.sin_port : a.sin_port);
    snprintf(name, sizeof name, "/dev/shm/tpak2game-%d-%d-%d", (int)getuid(), low, high);
    /* The one that calls makes the memory and says so with one byte. The one that's called takes the name away again */
    char one = 1;
    pollfd p = {fd, POLLIN, 0};
    if (!first && (poll(&p, 1, 3000) != 1 || recv(fd, &one, 1, 0) != 1)) { close(fd); return nullptr; }
    int f = open(name, O_RDWR | O_CLOEXEC | O_NOFOLLOW | (first ? O_CREAT | O_TRUNC : 0), 0600);
    void *at = f < 0 || (first && ftruncate(f, 2 * sizeof(tpak_ring))) ? MAP_FAILED : mmap(nullptr, 2 * sizeof(tpak_ring), PROT_READ | PROT_WRITE, MAP_SHARED, f, 0);
    if (f >= 0) close(f);
    if (!first) unlink(name);
    if (at == MAP_FAILED || (first && send(fd, &one, 1, MSG_NOSIGNAL) != 1)) { close(fd); return nullptr; }
    tpak_ring *r = (tpak_ring *)at;
    return new tpak_socket{fd, false, false, r + (first ? 0 : 1), r + (first ? 1 : 0)};
}

static inline TCPsocket SDLNet_TCP_Open(IPaddress *at) {
    sockaddr_in a = {};
    a.sin_family = AF_INET;
    a.sin_port = at->port;
    a.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    int one = 1, fd = socket(AF_INET, SOCK_STREAM | SOCK_CLOEXEC, 0);
    if (fd < 0) return nullptr;
    setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, &one, sizeof one);
    setsockopt(fd, IPPROTO_TCP, TCP_NODELAY, &one, sizeof one);
    bool listens = !at->host;
    if (listens ? bind(fd, (sockaddr *)&a, sizeof a) || listen(fd, 4) : connect(fd, (sockaddr *)&a, sizeof a)) {
        close(fd);
        return nullptr;
    }
    return listens ? new tpak_socket{fd, true, false, nullptr, nullptr} : tpak_connected(fd, true);
}

static inline TCPsocket SDLNet_TCP_Accept(TCPsocket s) {
    pollfd p = {s->fd, POLLIN, 0};
    if (!s->listens || poll(&p, 1, 0) != 1) return nullptr;
    int one = 1, fd = accept4(s->fd, nullptr, nullptr, SOCK_CLOEXEC);
    if (fd < 0) return nullptr;
    setsockopt(fd, IPPROTO_TCP, TCP_NODELAY, &one, sizeof one);
    return tpak_connected(fd, false);
}

static inline bool tpak_gone(TCPsocket s) {
    char c;
    return recv(s->fd, &c, 1, MSG_PEEK | MSG_DONTWAIT) == 0;
}
static inline int SDLNet_TCP_Send(TCPsocket s, const void *data, int n) {
    if (!s->to) return -1;
    Uint32 in = s->to->in;
    if (in - s->to->out > sizeof s->to->data - n) return -1;
    for (int i = 0; i < n; i++) s->to->data[(in + i) % sizeof s->to->data] = ((const Uint8 *)data)[i];
    s->to->in = in + n;
    return n;
}
static inline int SDLNet_TCP_Recv(TCPsocket s, void *data, int n) {
    s->ready = false;
    if (!s->from) return -1;
    Uint32 out = s->from->out;
    for (Uint32 times = 0; s->from->in - out < (Uint32)n;) {
        tpak_wait(times);
        if (tpak_over() || (times % 2048 == 0 && tpak_gone(s))) return 0;
    }
    for (int i = 0; i < n; i++) ((Uint8 *)data)[i] = s->from->data[(out + i) % sizeof s->from->data];
    s->from->out = out + n;
    return n;
}
static inline void SDLNet_TCP_Close(TCPsocket s) { if (s) { shutdown(s->fd, SHUT_RDWR); close(s->fd); delete s; } }
static inline IPaddress *SDLNet_TCP_GetPeerAddress(TCPsocket) { return nullptr; }

static inline SDLNet_SocketSet SDLNet_AllocSocketSet(int) { return new tpak_set(); }
static inline void SDLNet_FreeSocketSet(SDLNet_SocketSet set) { delete set; }
static inline int SDLNet_TCP_AddSocket(SDLNet_SocketSet set, TCPsocket s) {
    for (auto &x : set->of) if (!x) { x = s; return 1; }
    return -1;
}
static inline int SDLNet_TCP_DelSocket(SDLNet_SocketSet set, TCPsocket s) {
    for (auto &x : set->of) if (x == s) x = nullptr;
    return 0;
}
static inline int SDLNet_CheckSockets(SDLNet_SocketSet set, Uint32 ms) {
    int found = 0;
    if (!set) return 0;
    static Uint32 looks;
    for (auto x : set->of) if (x && x->from) {
        x->ready = x->from->in != x->from->out || (!(++looks % 262144) && tpak_gone(x));
        found += x->ready;
    }
    return found;
}
static inline int SDLNet_SocketReady(TCPsocket s) { return s && s->ready; }
