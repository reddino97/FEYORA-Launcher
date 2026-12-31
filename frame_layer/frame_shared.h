/* Cio' che i due ganci (Vulkan e OpenGL) hanno in comune: il collegamento con l'overlay di
 * FEYORA, che disegna l'HUD in memoria condivisa. Dall'altra parte c'e' legacy_frame.py.
 *
 * Questo codice gira dentro i giochi: niente C++, niente thread, niente attese. Se qualcosa
 * non va il fotogramma passa com'era e FEYORA mostra l'HUD in una finestra.
 */
#ifndef FEYORA_FRAME_SHARED_H
#define FEYORA_FRAME_SHARED_H

#ifndef _GNU_SOURCE
#define _GNU_SOURCE
#endif
#include <errno.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/un.h>
#include <time.h>
#include <unistd.h>

enum {
    FEYORA_MAGIC = 0x52465946, FEYORA_VERSION = 1,
    FEYORA_PLANES = 2,          /* pannello e avvisi; contatore delle prestazioni */
    FEYORA_TIMES = 256, FEYORA_HEADER = 4096,
    FEYORA_MIN_WIDTH = 320, FEYORA_MIN_HEIGHT = 200, FEYORA_MAX_SIDE = 16384,
    FEYORA_RETRY_MS = 2000,
};

struct feyora_hello {           /* dal gioco a FEYORA, una volta per superficie */
    uint32_t magic, version;
    uint64_t window;            /* risorsa X11 del gioco, 0 se non si conosce */
    uint32_t pid, width, height, api;
};

struct feyora_image { int32_t x, y; uint32_t width, height; };

/* Due immagini per piano: `sequence` cresce a ogni disegno e il suo ultimo bit dice quale
 * delle due e' completa. FEYORA scrive sempre sull'altra. */
struct feyora_plane {
    uint32_t sequence, opacity; /* opacity e' un float; 0 = niente da mostrare */
    uint32_t drawn;             /* scritto dal gioco: l'ultima `sequence` finita nel fotogramma */
    uint32_t offset, capacity;  /* della prima immagine; la seconda la segue */
    struct feyora_image images[2];
};

struct feyora_header {
    uint32_t magic, version, width, height;
    uint32_t hidden;            /* durante una cattura */
    uint32_t fps_limit;
    uint32_t presented, presented_at;       /* dal gioco: quanti fotogrammi, e quando (ms) */
    uint32_t times[FEYORA_TIMES];           /* dal gioco: durata di ciascuno (us) */
    struct feyora_plane planes[FEYORA_PLANES];
};

_Static_assert(sizeof(struct feyora_hello) == 32, "uguale a 32 e 64 bit");
_Static_assert(sizeof(struct feyora_header) == 1160, "uguale a legacy_frame.py");

struct feyora_link {
    int fd;                     /* -1 = non collegato */
    struct feyora_header *header;
    size_t size;
    struct feyora_hello hello;
    uint64_t retry_at, last, next;          /* ms, ns, ns */
};

static uint64_t feyora_now(void) {
    struct timespec now;
    clock_gettime(CLOCK_MONOTONIC, &now);
    return (uint64_t)now.tv_sec * 1000000000u + (uint64_t)now.tv_nsec;
}

/* Un piano non supera meta' del precedente per lato: il contatore e' piccolo. */
static uint32_t feyora_side(uint32_t side, unsigned plane) { return side >> plane; }

/* I processi figli di Chromium (Electron, il client di Steam) hanno le chiamate al sistema
 * contate: aprire un socket li farebbe chiudere. Si riconoscono da --type=... */
static bool feyora_restricted(void) {
    static int known = -1;
    if (known < 0) {
        char line[8192];
        FILE *file = fopen("/proc/self/cmdline", "re");
        size_t size = file ? fread(line, 1, sizeof(line) - 1, file) : 0;
        if (file)
            fclose(file);
        line[size] = 0;
        known = 0;
        for (size_t at = 0; at < size; at += strlen(line + at) + 1)
            known |= !strncmp(line + at, "--type=", 7);
    }
    return known;
}

static bool feyora_connect(struct feyora_link *link) {
    struct sockaddr_un address = {.sun_family = AF_UNIX};
    /* Il primo byte resta zero: nome astratto, visibile anche dai contenitori di Steam. */
    int length = snprintf(address.sun_path + 1, sizeof(address.sun_path) - 1,
                          "feyora-frame-%u", (unsigned)getuid());
    link->fd = socket(AF_UNIX, SOCK_SEQPACKET | SOCK_CLOEXEC | SOCK_NONBLOCK, 0);
    if (link->fd < 0)
        return false;
    struct ucred peer = {0};
    socklen_t size = sizeof(peer);
    if (connect(link->fd, (struct sockaddr *)&address,
                (socklen_t)(offsetof(struct sockaddr_un, sun_path) + 1 + (size_t)length)) == 0 &&
        getsockopt(link->fd, SOL_SOCKET, SO_PEERCRED, &peer, &size) == 0 && peer.uid == getuid() &&
        (!link->hello.magic || send(link->fd, &link->hello, sizeof(link->hello),
                                    MSG_NOSIGNAL) == (ssize_t)sizeof(link->hello)))
        return true;
    close(link->fd);
    link->fd = -1;
    return false;
}

static void feyora_disconnect(struct feyora_link *link) {
    if (link->header)
        munmap(link->header, link->size);
    if (link->fd >= 0)
        close(link->fd);
    link->header = NULL;
    link->fd = -1;
}

static void feyora_open(struct feyora_link *link, uint64_t window, uint32_t width,
                        uint32_t height, uint32_t api) {
    memset(link, 0, sizeof(*link));
    link->fd = -1;
    if (width < FEYORA_MIN_WIDTH || height < FEYORA_MIN_HEIGHT || width > FEYORA_MAX_SIDE ||
        height > FEYORA_MAX_SIDE)
        return;                 /* hello resta vuoto: non ci si collega */
    link->hello = (struct feyora_hello){FEYORA_MAGIC, FEYORA_VERSION, window, (uint32_t)getpid(),
                                        width, height, api};
}

static bool feyora_accept(struct feyora_link *link, int memory) {
    struct stat info;
    if (fstat(memory, &info) || info.st_size < FEYORA_HEADER || info.st_size > (off_t)1 << 30)
        return false;
    struct feyora_header *header = mmap(NULL, (size_t)info.st_size, PROT_READ | PROT_WRITE,
                                        MAP_SHARED, memory, 0);
    if (header == MAP_FAILED)
        return false;
    link->header = header;
    link->size = (size_t)info.st_size;
    return header->magic == FEYORA_MAGIC && header->version == FEYORA_VERSION &&
           header->width == link->hello.width && header->height == link->hello.height;
}

/* Riceve la memoria condivisa, e si accorge se FEYORA e' stato chiuso. Non aspetta mai. */
static struct feyora_header *feyora_poll(struct feyora_link *link) {
    if (!link->hello.magic)
        return NULL;
    if (link->fd < 0) {
        uint64_t now = feyora_now() / 1000000;
        if (now < link->retry_at)
            return NULL;
        link->retry_at = now + FEYORA_RETRY_MS;
        if (!feyora_connect(link))
            return NULL;
    }
    char byte;
    union { struct cmsghdr header; char data[CMSG_SPACE(sizeof(int))]; } control;
    struct iovec part = {&byte, 1};
    struct msghdr message = {.msg_iov = &part, .msg_iovlen = 1, .msg_control = &control,
                             .msg_controllen = sizeof(control)};
    ssize_t received = recvmsg(link->fd, &message, MSG_DONTWAIT | MSG_CMSG_CLOEXEC);
    if (received < 0 && (errno == EAGAIN || errno == EWOULDBLOCK || errno == EINTR))
        return link->header;
    struct cmsghdr *extra = received > 0 ? CMSG_FIRSTHDR(&message) : NULL;
    if (extra && extra->cmsg_level == SOL_SOCKET && extra->cmsg_type == SCM_RIGHTS) {
        int memory;
        memcpy(&memory, CMSG_DATA(extra), sizeof(memory));
        bool fine = !link->header && feyora_accept(link, memory);
        close(memory);
        if (fine)
            return link->header;
    }
    feyora_disconnect(link);
    return NULL;
}

/* A ogni fotogramma: rispetta il limite FPS e annota quanto e' durato. */
static void feyora_frame(struct feyora_link *link, struct feyora_header *header) {
    uint32_t limit = __atomic_load_n(&header->fps_limit, __ATOMIC_RELAXED);
    uint64_t now = feyora_now();
    if (limit >= 10 && limit <= 1000) {
        uint64_t interval = 1000000000u / limit;
        if (link->next > now && link->next - now <= interval) {
            struct timespec until = {(time_t)(link->next / 1000000000u),
                                     (long)(link->next % 1000000000u)};
            clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME, &until, NULL);
            now = feyora_now();
            link->next += interval;
        } else {                /* in ritardo: si riparte da adesso, senza rincorrere */
            link->next = now + interval;
        }
    }
    uint32_t count = header->presented;
    if (link->last) {
        header->times[count % FEYORA_TIMES] = (uint32_t)((now - link->last) / 1000);
        __atomic_store_n(&header->presented, count + 1, __ATOMIC_RELEASE);
    }
    link->last = now;
    __atomic_store_n(&header->presented_at, (uint32_t)(now / 1000000), __ATOMIC_RELEASE);
}

static float feyora_opacity(struct feyora_header *header, unsigned plane) {
    uint32_t bits = __atomic_load_n(&header->planes[plane].opacity, __ATOMIC_ACQUIRE);
    float value;
    memcpy(&value, &bits, sizeof(value));
    if (__atomic_load_n(&header->hidden, __ATOMIC_ACQUIRE) ||
        !__atomic_load_n(&header->planes[plane].sequence, __ATOMIC_ACQUIRE) || !(value > 0))
        return 0;
    return value < 1 ? value : 1;
}

/* L'immagine completa piu' recente, o NULL. `sequence` va ricontrollata con feyora_whole
 * dopo averla copiata: intanto FEYORA puo' averne disegnate altre. */
static const void *feyora_picture(struct feyora_link *link, unsigned index, uint32_t *sequence,
                                  struct feyora_image *image) {
    struct feyora_plane *plane = &link->header->planes[index];
    *sequence = __atomic_load_n(&plane->sequence, __ATOMIC_ACQUIRE);
    *image = plane->images[*sequence & 1];
    uint64_t offset = plane->offset, capacity = plane->capacity;
    if (!image->width || !image->height ||
        image->width > feyora_side(link->hello.width, index) ||
        image->height > feyora_side(link->hello.height, index) ||
        (uint64_t)image->width * image->height * 4 > capacity || offset < FEYORA_HEADER ||
        offset + capacity * 2 > link->size)
        return NULL;
    return (const char *)link->header + offset + capacity * (*sequence & 1);
}

static bool feyora_whole(struct feyora_header *header, unsigned index, uint32_t sequence) {
    __atomic_thread_fence(__ATOMIC_ACQUIRE);
    return __atomic_load_n(&header->planes[index].sequence, __ATOMIC_RELAXED) == sequence;
}

#endif
